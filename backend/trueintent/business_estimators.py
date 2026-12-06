"""Pickle-safe custom estimators for small-sample PairwiseDeltaGLM and two-tower Cascaded NetCVR."""

from __future__ import annotations

import math
from collections import defaultdict

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler


def expit(z: np.ndarray) -> np.ndarray:
    clipped = np.clip(z, -20.0, 20.0)
    return 1.0 / (1.0 + np.exp(-clipped))


def row_group_key(row: dict, mode: str) -> str:
    return row["sku_id"] if mode == "sku" else row["experiment_id"] or row["campaign_id"]


def row_target_counts(row: dict, target: str) -> tuple[float, float]:
    visitors = float(row["unique_visitors"])
    if target == "net_paid_rate":
        net_val = row.get("net_paid_users")
        if net_val is None and row.get("refund_or_cancel_users") is not None:
            net_val = int(row["paid_users"]) - int(row["refund_or_cancel_users"])
        if net_val is None:
            raise ValueError("net_paid_rate 目标要求每行包含 net_paid_users 或 refund_or_cancel_users")
        return float(net_val), visitors
    return float(row["paid_users"]), visitors


def delay_confidence_multiplier(row: dict) -> float:
    """Fast decisive payments receive slightly higher confidence weight (MAL/CASCADE insight)."""
    delay = row.get("median_pay_delay_minutes")
    if delay is None or not math.isfinite(float(delay)) or float(delay) < 0:
        return 1.0
    return float(0.75 + 0.50 / (1.0 + float(delay) / 60.0))


class PairwiseDeltaGLM:
    """Within-experiment demeaned L2-regularized GLM with Empirical Bayes segment baseline.

    Absorbs campaign/date/traffic baseline shifts via group demeaning (NMRL-style), estimating
    low-variance slopes on high-SNR numeric & AI features for small-to-medium sample regimes (G=15..80).
    """

    def __init__(self, numeric_cols: list[str], *, l2_alpha: float = 10.0, prior_strength: float = 20.0):
        self.numeric_cols = list(numeric_cols)
        self.l2_alpha = float(l2_alpha)
        self.prior_strength = float(prior_strength)
        self.global_rate_: float = 0.05
        self.segment_totals_: dict[tuple[str, str], tuple[float, float]] = {}
        self.scaler_: StandardScaler | None = None
        self.ridge_: Ridge | None = None
        self.active_cols_: list[str] = []

    def fit(self, frame: pd.DataFrame, rows: list[dict], *, mode: str = "experiment", target: str = "paid_rate"):
        successes = np.asarray([row_target_counts(r, target)[0] for r in rows], dtype=float)
        visitors = np.asarray([row_target_counts(r, target)[1] for r in rows], dtype=float)
        self.global_rate_ = float((successes.sum() + 1.0) / (visitors.sum() + 2.0))
        seg_totals: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0.0, 0.0])
        for row, s, n in zip(rows, successes, visitors):
            key = (row["channel"], row["audience_id"])
            seg_totals[key][0] += float(s)
            seg_totals[key][1] += float(n)
        self.segment_totals_ = {k: (v[0], v[1]) for k, v in seg_totals.items()}

        self.active_cols_ = [c for c in self.numeric_cols if c in frame.columns]
        if not self.active_cols_:
            return self

        X_raw = frame[self.active_cols_].astype(float).to_numpy()
        self.scaler_ = StandardScaler()
        X_scaled = self.scaler_.fit_transform(X_raw)
        smoothed_rates = (successes + 1.0 * self.global_rate_) / (visitors + 1.0)
        logits = np.log(np.clip(smoothed_rates, 1e-5, 1.0 - 1e-5) / np.clip(1.0 - smoothed_rates, 1e-5, 1.0 - 1e-5))

        by_group: dict[str, list[int]] = defaultdict(list)
        for idx, row in enumerate(rows):
            by_group[row_group_key(row, mode)].append(idx)

        X_delta_list = []
        y_delta_list = []
        w_list = []
        for indices in by_group.values():
            if len(indices) < 2:
                continue
            g_vis = visitors[indices]
            g_w = g_vis / max(1e-9, g_vis.sum())
            x_mean = np.sum(X_scaled[indices] * g_w[:, None], axis=0)
            y_mean = float(np.sum(logits[indices] * g_w))
            for i in indices:
                X_delta_list.append(X_scaled[i] - x_mean)
                y_delta_list.append(logits[i] - y_mean)
                w_list.append(math.sqrt(max(1.0, float(visitors[i]))) * delay_confidence_multiplier(rows[i]))

        if len(X_delta_list) >= 2 and float(np.std(X_delta_list)) > 1e-9:
            self.ridge_ = Ridge(alpha=self.l2_alpha, fit_intercept=False)
            self.ridge_.fit(np.asarray(X_delta_list), np.asarray(y_delta_list), sample_weight=np.asarray(w_list))
        else:
            base_logits = np.asarray([self._baseline_logit(r["channel"], r["audience_id"]) for r in rows])
            w_all = np.asarray([math.sqrt(max(1.0, float(v))) * delay_confidence_multiplier(r) for v, r in zip(visitors, rows)])
            self.ridge_ = Ridge(alpha=self.l2_alpha * 2.0, fit_intercept=False)
            self.ridge_.fit(X_scaled, logits - base_logits, sample_weight=w_all)
        return self

    def _baseline_logit(self, channel: str, audience_id: str) -> float:
        s, n = self.segment_totals_.get((channel, audience_id), (0.0, 0.0))
        rate = (s + self.prior_strength * self.global_rate_) / (n + self.prior_strength)
        rate = max(1e-5, min(1.0 - 1e-5, rate))
        return math.log(rate / (1.0 - rate))

    def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
        channels = frame["channel"].tolist() if "channel" in frame.columns else [""] * len(frame)
        audiences = frame["audience_id"].tolist() if "audience_id" in frame.columns else [""] * len(frame)
        base_logits = np.asarray([self._baseline_logit(ch, aud) for ch, aud in zip(channels, audiences)], dtype=float)
        if self.ridge_ is not None and self.scaler_ is not None and self.active_cols_:
            X_scaled = self.scaler_.transform(frame[self.active_cols_].astype(float).to_numpy())
            delta = np.clip(self.ridge_.predict(X_scaled), -3.0, 3.0)
            probs = expit(base_logits + delta)
        else:
            probs = expit(base_logits)
        return np.column_stack([1.0 - probs, probs])


class CascadedNetCVRModel:
    """Two-tower cascaded NetCVR predictor: NetCVR(x) = f_CVR(x) * (1 - f_RFR(x))."""

    def __init__(self, cvr_model, rfr_model, fallback_rfr: float):
        self.cvr_model = cvr_model
        self.rfr_model = rfr_model
        self.fallback_rfr = float(max(0.0, min(0.95, fallback_rfr)))

    def predict_components(self, frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        cvr = np.clip(self.cvr_model.predict_proba(frame)[:, 1], 1e-6, 1.0 - 1e-6)
        if self.rfr_model is not None:
            rfr = np.clip(self.rfr_model.predict_proba(frame)[:, 1], 0.0, 0.98)
        else:
            rfr = np.full(len(frame), self.fallback_rfr, dtype=float)
        net = np.clip(cvr * (1.0 - rfr), 1e-6, 1.0 - 1e-6)
        return cvr, rfr, net

    def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
        _, _, net = self.predict_components(frame)
        return np.column_stack([1.0 - net, net])
