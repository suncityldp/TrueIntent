(function () {
  "use strict";

  const STAGE_OPTIONS = [
    { value: "entry_feed", label: "信息流/入口" },
    { value: "pdp_above_fold", label: "商详首屏" },
    { value: "pdp_scroll", label: "商详下滑" },
    { value: "coupon_or_subsidy_modal", label: "领券/补贴弹窗" },
    { value: "sku_picker", label: "选SKU/规格" },
    { value: "cart_or_bundle", label: "加购/凑单" },
    { value: "checkout_confirm", label: "提交订单/结算" },
    { value: "other", label: "其他步骤" },
  ];

  const PLATFORM_LABELS = {
    taobao: "淘宝 App",
    tmall: "天猫 App",
    douyin: "抖音商城 App",
    pdd: "拼多多 App",
    jd: "京东 App",
    xiaohongshu: "小红书 App",
    other: "其他 App / 网页链路",
  };

  let initialized = false;
  let journeyState = {
    mode: "single",
    platformA: "douyin",
    nameA: "主链路 A",
    stepsA: [],
    platformB: "taobao",
    nameB: "对照链路 B",
    stepsB: [],
  };
  let activeQrSession = null;
  let qrPollTimer = null;
  let activeHostPacket = null;

  function el(id) {
    return window.TI?.$(id) || document.getElementById(id);
  }

  function serverUrl() {
    return window.TI ? window.TI.getServerUrl() : "http://127.0.0.1:8000";
  }

  function setStatus(msg) {
    if (window.TI?.setStatus) {
      window.TI.setStatus(msg);
    }
  }

  function setIngestStatus(msg) {
    const box = el("journeyIngestStatus");
    if (box) box.textContent = msg;
  }

  function saveJourneyState() {
    const countEl = el("journeyTabCount");
    const count = journeyState.stepsA.length + (journeyState.mode === "compare" ? journeyState.stepsB.length : 0);
    if (countEl) countEl.textContent = String(count);
    if (chrome.storage?.local) {
      chrome.storage.local.set({ journeyState });
    }
  }

  function buildBannerNotice(cls, text) {
    const div = document.createElement("div");
    div.className = cls;
    div.textContent = text;
    return div;
  }

  function addKpi(grid, label, value) {
    const cell = document.createElement("div");
    cell.className = "kpi-cell";
    const lbl = document.createElement("span");
    lbl.className = "muted";
    lbl.style.margin = "0";
    lbl.textContent = label;
    const val = document.createElement("strong");
    val.textContent = value;
    cell.appendChild(lbl);
    cell.appendChild(val);
    grid.appendChild(cell);
  }

  function onPageGrabbed(grabbed) {
    if (!grabbed || grabbed.ok === false) return;
    const pTitle = el("pricingTitle");
    const pDesc = el("pricingDesc");
    const pLadder = el("pricingLadderInput");
    if (pTitle) {
      pTitle.value = grabbed.title;
    }
    if (pDesc) {
      pDesc.value = grabbed.copyA;
    }
    if (pLadder) pLadder.value = "";
    if (pLadder && grabbed.price > 0) {
      const base = Math.round(grabbed.price);
      const pts = [0.75, 0.9, 1.0, 1.2].map((r) => Math.max(1, Math.round((base * r) / 10) * 10 || Math.round(base * r)));
      pLadder.value = Array.from(new Set(pts)).join(", ");
    }
  }

  // -------------------- Tab 4: Concept & Pricing --------------------
  function syncPricingModeUi() {
    const mode = el("pricingMode")?.value || "van_westendorp";
    const wrap = el("pricingLadderWrap");
    if (wrap) wrap.classList.toggle("hidden", mode !== "price_ladder");
  }

  function buildPricingPayload() {
    const mode = el("pricingMode")?.value || "van_westendorp";
    const title = (el("pricingTitle")?.value || el("title")?.value || "").trim();
    const desc = (el("pricingDesc")?.value || el("copyA")?.value || "").trim();
    if (!title || !desc) {
      return { error: "请填写产品/概念名称与核心卖点说明（或先点击顶部「一键抓取当前页面」）。" };
    }
    const benefits = desc
      .split(/\r?\n+/)
      .map((s) => s.trim())
      .filter(Boolean)
      .slice(0, 5)
      .map((s) => s.slice(0, 100));
    const payload = {
      mode,
      concept_title: title,
      concept_description: desc,
      core_benefits: benefits,
      cautious_prior: true,
      seed: 42,
    };
    if (mode === "price_ladder") {
      const rawPts = (el("pricingLadderInput")?.value || "")
        .split(/[,，\s]+/)
        .map((s) => Number(s.trim()))
        .filter((n) => Number.isFinite(n) && n > 0);
      const uniquePts = Array.from(new Set(rawPts.map((n) => Math.round(n * 100) / 100))).sort((a, b) => a - b);
      if (uniquePts.length < 2 || uniquePts.length > 6) {
        return { error: "阶梯价格阻力需要 2 到 6 个不重复的正数价格档位（英文逗号分隔）。" };
      }
      payload.price_points = uniquePts;
    }
    return payload;
  }

  function renderPricingResult(data, containerEl = el("pricingResultBox")) {
    const box = containerEl;
    if (!box) return;
    box.replaceChildren();
    box.classList.remove("hidden");

    const mode = data.mode || "van_westendorp";
    box.appendChild(
      buildBannerNotice(
        "notice",
        `探索性定价初筛（人群 WTP 模拟，非真实价格弹性实测）· 模式：${mode} · ESS ${Number(data.effective_sample_size || 0).toFixed(1)}`,
      ),
    );

    if (mode === "van_westendorp") {
      const vw = data.van_westendorp || {};
      const grid = document.createElement("div");
      grid.className = "kpi-grid";
      addKpi(grid, "过便宜怀疑门槛 PMC", vw.pmc != null ? `¥${vw.pmc}` : "-");
      addKpi(grid, "过高放弃门槛 PME", vw.pme != null ? `¥${vw.pme}` : "-");
      addKpi(grid, "最优定价点 OPP", vw.optimal_price_point_opp != null ? `¥${vw.optimal_price_point_opp}` : "-");
      addKpi(grid, "无差异价格 IDP", vw.indifference_price_point_idp != null ? `¥${vw.indifference_price_point_idp}` : "-");
      box.appendChild(grid);

      if (data.mean_concept_appeal_0_100 != null) {
        const appeal = document.createElement("div");
        appeal.className = "muted";
        appeal.textContent = `概念净吸引力均值：${Number(data.mean_concept_appeal_0_100).toFixed(1)} / 100 · 可接受价带：${Array.isArray(vw.acceptable_price_range) ? `¥${vw.acceptable_price_range[0]} – ¥${vw.acceptable_price_range[1]}` : "未形成闭环"}`;
        box.appendChild(appeal);
      }
      if (vw.diagnostic_note) {
        box.appendChild(buildBannerNotice("notice warn", vw.diagnostic_note));
      }
      const drivers = (data.top_value_drivers || []).map((x) => `${x[0]}(${x[1]})`).join(" · ");
      const concerns = (data.top_concerns || []).map((x) => `${x[0]}(${x[1]})`).join(" · ");
      if (drivers) {
        const p = document.createElement("p");
        p.className = "muted";
        p.textContent = `正向卖点吸引：${drivers}`;
        box.appendChild(p);
      }
      if (concerns) {
        const p = document.createElement("p");
        p.className = "muted";
        p.textContent = `价格/产品疑虑：${concerns}`;
        box.appendChild(p);
      }
      return;
    }

    if (data.steepest_price_cliff) {
      const c = data.steepest_price_cliff;
      box.appendChild(
        buildBannerNotice(
          "notice warn",
          `最陡需求断崖：¥${c.from_price} → ¥${c.to_price}（高意向下降 ${(Number(c.drop_top_two_box || 0) * 100).toFixed(1)}pp，均值降 ${c.drop_score_0_100} 分）`,
        ),
      );
    }

    (data.price_points || []).forEach((pt) => {
      const card = document.createElement("div");
      card.className = "variant-box";
      card.style.marginTop = "6px";
      const head = document.createElement("div");
      head.className = "row-between";
      head.style.marginBottom = "4px";
      const left = document.createElement("strong");
      left.textContent = `¥${pt.price}`;
      const right = document.createElement("span");
      right.className = "score";
      right.style.fontSize = "14px";
      right.textContent = `${Number(pt.mean_score_0_100 || 0).toFixed(1)}/100`;
      head.appendChild(left);
      head.appendChild(right);

      const stat = document.createElement("div");
      stat.textContent = `Top-2-Box ${(Number(pt.top_two_box_probability || 0) * 100).toFixed(1)}% · 超预算硬否决 ${(Number(pt.over_budget_veto_rate || 0) * 100).toFixed(1)}% · 探索收益指数 ${pt.exploratory_revenue_index}`;

      const barriers = document.createElement("div");
      barriers.className = "muted";
      barriers.textContent = `主要阻力：${(pt.top_barriers || []).map((x) => `${x[0]}(${x[1]})`).join(" · ") || "无明显阻力"}`;

      card.appendChild(head);
      card.appendChild(stat);
      card.appendChild(barriers);
      box.appendChild(card);
    });
  }

  async function runPricingProbe() {
    window.TI?.saveNonSecretConfig();
    const payload = buildPricingPayload();
    if (payload.error) {
      setStatus(payload.error);
      return;
    }
    const provider = window.TI?.buildProvider();
    if (!provider?.chat_model) {
      window.TI?.openConnPanel();
      setStatus("请先填写聊天模型，或切换「免Key盲评」使用零 API Key 模式。");
      return;
    }

    const btn = el("runPricingBtn");
    if (btn) btn.disabled = true;
    setStatus("正在生成 6 位挑刺顾客并试探价格/概念接受度…");
    try {
      const priceHint = payload.price_points?.[Math.floor(payload.price_points.length / 2)] ?? (el("price")?.value ? el("price").valueAsNumber : null);
      const genRes = await fetch(`${serverUrl()}/api/personas/generate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scenario: payload.concept_title, count: 6, product_price: priceHint, use_llm: false }),
      });
      const genData = await genRes.json();
      if (!genRes.ok) throw new Error(genData.detail || genRes.statusText);

      const res = await fetch(`${serverUrl()}/api/concept-pricing/evaluate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...payload, personas: genData.personas, provider }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || res.statusText);

      renderPricingResult(data, el("pricingResultBox"));
      setStatus("定价试探完成（WTP 探索性初筛，不可等同真实需求曲线）。");
    } catch (err) {
      setStatus(`定价试探失败：${err}`);
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  // -------------------- Tab 5: Mobile App & Multi-Step Journey --------------------
  function setJourneyMode(mode) {
    journeyState.mode = mode === "compare" ? "compare" : "single";
    el("journeyModeSingleBtn")?.classList.toggle("active", journeyState.mode === "single");
    el("journeyModeCompareBtn")?.classList.toggle("active", journeyState.mode === "compare");
    el("journeyCompareBCard")?.classList.toggle("hidden", journeyState.mode !== "compare");
    el("journeyImportQrBBtn")?.classList.toggle("hidden", journeyState.mode !== "compare");
    const runBtn = el("runJourneyBtn");
    if (runBtn) {
      runBtn.textContent = journeyState.mode === "compare"
        ? "运行 6 人跨平台双链路对照（A vs B）"
        : "运行 6 人防剧透购买链路排雷";
    }
    saveJourneyState();
  }

  function guessStageForIndex(idx) {
    if (idx === 0) return "pdp_above_fold";
    if (idx === 1) return "coupon_or_subsidy_modal";
    if (idx === 2) return "sku_picker";
    return "checkout_confirm";
  }

  function getStepsArray(target) {
    return target === "B" ? journeyState.stepsB : journeyState.stepsA;
  }

  function setStepsArray(target, nextSteps) {
    if(el("journeyReviewed")) el("journeyReviewed").checked=false;
    const normalized = nextSteps.map((st, idx) => ({ ...st, step_index: idx + 1 }));
    if (target === "B") {
      journeyState.stepsB = normalized;
    } else {
      journeyState.stepsA = normalized;
    }
    renderJourneySteps(target);
    saveJourneyState();
  }

  function renderJourneySteps(target) {
    const listEl = el(target === "B" ? "journeyStepsListB" : "journeyStepsListA");
    if (!listEl) return;
    const steps = getStepsArray(target);
    listEl.replaceChildren();

    if (steps.length === 0) {
      const empty = document.createElement("p");
      empty.className = "muted";
      empty.textContent = `链路 ${target} 暂无步骤：点击上方按钮抓当前页、手机扫码或上传录屏/长截图（至少 2 步）。`;
      listEl.appendChild(empty);
      return;
    }

    steps.forEach((step, idx) => {
      const card = document.createElement("div");
      card.className = "step-card";

      if (step.material_id) {
        const img = document.createElement("img");
        img.className = "step-thumb";
        img.alt = `步骤 ${idx + 1}`;
        img.src = `${serverUrl()}/api/materials/images/${encodeURIComponent(step.material_id)}/raw`;
        card.appendChild(img);
      }

      const fields = document.createElement("div");
      fields.className = "step-fields";

      const head = document.createElement("div");
      head.className = "step-card-head";
      const title = document.createElement("strong");
      title.style.fontSize = "12px";
      title.textContent = `第 ${idx + 1} 步${step.elapsed_seconds != null ? ` (${step.elapsed_seconds}s)` : ""}`;

      const btns = document.createElement("div");
      btns.style.cssText = "display:flex;gap:3px;";
      if (idx > 0) {
        const upBtn = document.createElement("button");
        upBtn.className = "btn subtle mini";
        upBtn.type = "button";
        upBtn.textContent = "↑";
        upBtn.addEventListener("click", () => {
          const arr = [...steps];
          [arr[idx - 1], arr[idx]] = [arr[idx], arr[idx - 1]];
          setStepsArray(target, arr);
        });
        btns.appendChild(upBtn);
      }
      if (idx < steps.length - 1) {
        const downBtn = document.createElement("button");
        downBtn.className = "btn subtle mini";
        downBtn.type = "button";
        downBtn.textContent = "↓";
        downBtn.addEventListener("click", () => {
          const arr = [...steps];
          [arr[idx], arr[idx + 1]] = [arr[idx + 1], arr[idx]];
          setStepsArray(target, arr);
        });
        btns.appendChild(downBtn);
      }
      const delBtn = document.createElement("button");
      delBtn.className = "btn subtle mini";
      delBtn.type = "button";
      delBtn.textContent = "删";
      delBtn.addEventListener("click", () => {
        setStepsArray(target, steps.filter((_, i) => i !== idx));
      });
      btns.appendChild(delBtn);

      head.appendChild(title);
      head.appendChild(btns);
      fields.appendChild(head);

      const stageSel = document.createElement("select");
      STAGE_OPTIONS.forEach((opt) => {
        const o = document.createElement("option");
        o.value = opt.value;
        o.textContent = opt.label;
        if ((step.stage_type || "other") === opt.value) o.selected = true;
        stageSel.appendChild(o);
      });
      stageSel.addEventListener("change", () => {
        step.stage_type = stageSel.value;
        saveJourneyState();
      });

      const actionInput = document.createElement("input");
      actionInput.placeholder = "本步触发动作（如：点击领补贴 / 选 1.5 匹）";
      actionInput.value = step.user_action_taken || "";
      actionInput.addEventListener("input", () => {
        step.user_action_taken = actionInput.value;
        saveJourneyState();
      });

      const priceInput = document.createElement("input");
      priceInput.placeholder = "当前屏幕可见价格（如：补贴后 ¥1999 起）";
      priceInput.value = step.visible_price_text || "";
      priceInput.addEventListener("input", () => {
        step.visible_price_text = priceInput.value;
        saveJourneyState();
      });

      const summaryInput = document.createElement("input");
      summaryInput.placeholder = "补充描述（无文字图或无视觉模型时必填）";
      summaryInput.value = step.visible_summary || "";
      summaryInput.addEventListener("input", () => {
        step.visible_summary = summaryInput.value;
        saveJourneyState();
      });

      fields.appendChild(stageSel);
      fields.appendChild(actionInput);
      fields.appendChild(priceInput);
      fields.appendChild(summaryInput);
      card.appendChild(fields);
      listEl.appendChild(card);
    });
  }

  async function appendCurrentTabAsStep(target) {
    if (!window.TI?.grabCurrentPage) return;
    setIngestStatus(`正在抓取当前页面并加入链路 ${target}…`);
    const grabbed = await window.TI.grabCurrentPage();
    if (!grabbed || grabbed.ok === false) return;
    const prev = getStepsArray(target);
    if (prev.length >= 12) {
      setIngestStatus(`链路 ${target} 最多支持 12 步，请先删除旧步骤。`);
      return;
    }
    const nextStep = {
      step_index: prev.length + 1,
      stage_type: guessStageForIndex(prev.length),
      user_action_taken: `浏览「${(grabbed.title || "当前页面").slice(0, 28)}」`,
      elapsed_seconds: null,
      material_id: grabbed.capturedViewportMaterialId || null,
      visible_price_text: grabbed.capturedPriceBanner || (grabbed.price > 0 ? `¥${grabbed.price}` : ""),
      visible_summary: (grabbed.copyA || "").slice(0, 180),
    };
    setStepsArray(target, [...prev, nextStep]);
    setIngestStatus(`已将当前页面加为链路 ${target} 第 ${prev.length + 1} 步（含视口截图与浮层价格）。`);
  }

  function addManualStep(target) {
    const prev = getStepsArray(target);
    if (prev.length >= 12) {
      setIngestStatus(`链路 ${target} 最多支持 12 步。`);
      return;
    }
    const idx = prev.length;
    setStepsArray(target, [
      ...prev,
      {
        step_index: idx + 1,
        stage_type: guessStageForIndex(idx),
        user_action_taken: `第 ${idx + 1} 步操作`,
        elapsed_seconds: null,
        material_id: null,
        visible_price_text: "",
        visible_summary: "",
      },
    ]);
  }

  function applyExtractedSteps(rawSteps, target) {
    const mapped = (rawSteps || []).filter(it=>it.selected!==false).map((it, idx) => ({
      ...it,
      step_index: idx + 1,
      stage_type: it.stage_type || it.stage_type_guess || "other",
      user_action_taken: it.user_action_taken || it.user_action_guess || `第 ${idx + 1} 步操作`,
      elapsed_seconds: it.elapsed_seconds ?? null,
      material_id: it.material_id || null,
      visible_price_text: it.visible_price_text || "",
      visible_summary: it.visible_summary || "",
    }));
    setStepsArray(target, mapped);
  }

  function extractVideoFramesInBrowser(file, maxFrames = 90, maxWidth = 1080) {
    return new Promise((resolve, reject) => {
      const video = document.createElement("video");
      video.muted = true;
      video.playsInline = true;
      video.preload = "auto";
      const objUrl = URL.createObjectURL(file);
      let settled = false;

      const fail = (err) => {
        if (settled) return;
        settled = true;
        URL.revokeObjectURL(objUrl);
        reject(err instanceof Error ? err : new Error(String(err)));
      };

      video.onerror = () => fail("浏览器视频解码失败");
      video.onloadedmetadata = async () => {
        try {
          const duration = Number(video.duration);
          if (!Number.isFinite(duration) || duration <= 0) {
            throw new Error("无法读取视频时长");
          }
          const count = Math.max(2, Math.min(maxFrames, Math.ceil(duration * 1.1)));
          const width = Math.min(maxWidth, video.videoWidth || maxWidth);
          const scale = width / (video.videoWidth || width);
          const height = Math.max(64, Math.round((video.videoHeight || 1280) * scale));

          const canvas = document.createElement("canvas");
          canvas.width = width;
          canvas.height = height;
          const ctx = canvas.getContext("2d");
          if (!ctx) throw new Error("Canvas 2D 不可用");

          const files = [];
          const timestamps = [];
          for (let i = 0; i < count; i++) {
            const t = count === 1 ? 0 : Math.min(duration - 0.05, (duration * i) / Math.max(1, count - 1));
            await new Promise((seekDone, seekErr) => {
              const timer = window.setTimeout(() => seekErr(new Error("抽帧超时")), 5000);
              video.onseeked = () => {
                window.clearTimeout(timer);
                seekDone();
              };
              video.currentTime = Math.max(0, t);
            });
            ctx.drawImage(video, 0, 0, width, height);
            const blob = await new Promise((resBlob) => canvas.toBlob(resBlob, "image/jpeg", 0.82));
            if (blob) {
              files.push(new File([blob], `frame_${String(i + 1).padStart(2, "0")}.jpg`, { type: "image/jpeg" }));
              timestamps.push(Math.round(t * 100) / 100);
            }
          }
          if (files.length < 2) throw new Error("提取有效帧数不足 2 帧");
          settled = true;
          URL.revokeObjectURL(objUrl);
          resolve({ files, timestamps });
        } catch (err) {
          fail(err);
        }
      };
      video.src = objUrl;
    });
  }

  async function ingestVideoFile(file, target) {
    if (!file) return;
    setIngestStatus(`正在为链路 ${target} 抽取录屏关键画面并感知去重…`);
    try {
      let resData;
      try {
        const { files, timestamps } = await extractVideoFramesInBrowser(file, 90, 1080);
        const form = new FormData();
        form.append("timestamps_json", JSON.stringify(timestamps));
        files.forEach((f) => form.append("files", f));
        const r = await fetch(`${serverUrl()}/api/materials/dedup-sequence`, { method: "POST", body: form });
        resData = await r.json();
        if (!r.ok) throw new Error(resData.detail || r.statusText);
      } catch {
        setIngestStatus("浏览器端抽帧受限，尝试使用本机后端 ffmpeg 拆帧…");
        const form = new FormData();
        form.append("file", file);
        const r = await fetch(`${serverUrl()}/api/materials/ingest-video`, { method: "POST", body: form });
        resData = await r.json();
        if (!r.ok) throw new Error(resData.detail || r.statusText);
      }
      applyExtractedSteps(resData.steps || [], target);
      setIngestStatus(`已从录屏提取 ${(resData.steps || []).length} 个关键转场步骤到链路 ${target}（过滤重复 ${resData.dropped_duplicate_count || 0} 帧）。`);
    } catch (err) {
      setIngestStatus(`录屏处理失败：${err}`);
    }
  }

  async function ingestLongScreenshot(file, target) {
    if (!file) return;
    setIngestStatus(`正在切分长截图到链路 ${target}…`);
    try {
      const form = new FormData();
      form.append("file", file);
      const r = await fetch(`${serverUrl()}/api/materials/slice-long`, { method: "POST", body: form });
      const data = await r.json();
      if (!r.ok) throw new Error(data.detail || r.statusText);
      applyExtractedSteps(data.slices || [], target);
      setIngestStatus(`长截图已切分为 ${(data.slices || []).length} 个顺序步骤并导入链路 ${target}。`);
    } catch (err) {
      setIngestStatus(`长截图切分失败：${err}`);
    }
  }

  async function ingestMultiScreenshots(fileList, target) {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    setIngestStatus(`正在对 ${files.length} 张截图按序去重并导入链路 ${target}…`);
    try {
      const form = new FormData();
      form.append("timestamps_json", "[]");
      files.forEach((f) => form.append("files", f));
      const r = await fetch(`${serverUrl()}/api/materials/dedup-sequence`, { method: "POST", body: form });
      const data = await r.json();
      if (!r.ok) throw new Error(data.detail || r.statusText);
      applyExtractedSteps(data.steps || [], target);
      setIngestStatus(`已导入 ${(data.steps || []).length} 个非重复关键截图步骤到链路 ${target}。`);
    } catch (err) {
      setIngestStatus(`多截图导入失败：${err}`);
    }
  }

  function stopQrPolling() {
    if (qrPollTimer !== null) {
      window.clearInterval(qrPollTimer);
      qrPollTimer = null;
    }
  }

  async function openQrSession() {
    el("journeyQrPanel")?.classList.remove("hidden");
    const metaEl = el("journeyQrMeta");
    if (metaEl) metaEl.textContent = "正在创建同 Wi-Fi 扫码传图会话…";
    try {
      const resp = await fetch(`${serverUrl()}/api/mobile-capture/sessions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          report_schema_version:2,
        app_platform: el("journeyPlatformA")?.value || "douyin",
          journey_name: (el("journeyNameA")?.value || "移动端购买链路").trim(),
        }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || resp.statusText);
      activeQrSession = data;
      const img = el("journeyQrImg");
      if (img && data.qr_svg) {
        img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(data.qr_svg)}`;
      }
      if (metaEl) {
        metaEl.textContent = `手机连同一 Wi-Fi 扫码（局域网地址：${data.mobile_url}）· 已收 ${(data.items || []).length} 步`;
      }
      stopQrPolling();
      const sid = data.session_id || data.id;
      qrPollTimer = window.setInterval(async () => {
        if (!activeQrSession) return;
        try {
          const poll = await fetch(
            `${serverUrl()}/api/mobile-capture/sessions/${encodeURIComponent(sid)}?token=${encodeURIComponent(data.token)}`,
          );
          if (!poll.ok) return;
          const updated = await poll.json();
          activeQrSession = { ...activeQrSession, items: updated.items || [] };
          if (metaEl) {
            metaEl.textContent = `手机地址：${data.mobile_url} · 已收 ${(updated.items || []).length} 步`;
          }
        } catch {
          // ignore transient poll failures
        }
      }, 2500);
    } catch (err) {
      if (metaEl) metaEl.textContent = `扫码会话创建失败（确保后端已带 -Lan 启动）：${err}`;
    }
  }

  async function loadJourneyPreset() {
    try {
      const resp = await fetch(`${serverUrl()}/api/presets`);
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || resp.statusText);
      const presets = data.journey_presets || [];
      if (!presets.length) {
        setIngestStatus("后端未返回示例购买链路预设。");
        return;
      }
      const pA = presets[0];
      journeyState.platformA = pA.app_platform || "douyin";
      journeyState.nameA = pA.journey_name || "示例链路 A";
      if (el("journeyPlatformA")) el("journeyPlatformA").value = journeyState.platformA;
      if (el("journeyNameA")) el("journeyNameA").value = journeyState.nameA;
      setStepsArray("A", pA.steps || []);
      if (pA.ground_truth_ledger) {
        if (el("journeyUseLedgerA")) el("journeyUseLedgerA").checked = true;
        if (el("journeyNetPriceA")) el("journeyNetPriceA").value = String(pA.ground_truth_ledger.true_net_price ?? "");
        if (el("journeyListPriceA")) el("journeyListPriceA").value = String(pA.ground_truth_ledger.true_list_price ?? "");
        if (el("journeyConditionsA")) el("journeyConditionsA").value = (pA.ground_truth_ledger.mandatory_conditions || []).join("\n");
      }

      if (journeyState.mode === "compare" && presets[1]) {
        const pB = presets[1];
        journeyState.platformB = pB.app_platform || "taobao";
        journeyState.nameB = pB.journey_name || "示例链路 B";
        if (el("journeyPlatformB")) el("journeyPlatformB").value = journeyState.platformB;
        if (el("journeyNameB")) el("journeyNameB").value = journeyState.nameB;
        setStepsArray("B", pB.steps || []);
        if (pB.ground_truth_ledger) {
          if (el("journeyUseLedgerB")) el("journeyUseLedgerB").checked = true;
          if (el("journeyNetPriceB")) el("journeyNetPriceB").value = String(pB.ground_truth_ledger.true_net_price ?? "");
          if (el("journeyListPriceB")) el("journeyListPriceB").value = String(pB.ground_truth_ledger.true_list_price ?? "");
          if (el("journeyConditionsB")) el("journeyConditionsB").value = (pB.ground_truth_ledger.mandatory_conditions || []).join("\n");
        }
      }
      setIngestStatus("已载入空调多步购买链路示例，可直接点下方按钮开跑或替换任意步骤。");
    } catch (err) {
      setIngestStatus(`载入示例失败：${err}`);
    }
  }

  function buildJourneyLedger(target) {
    const suffix = target === "B" ? "B" : "A";
    const checked = el(`journeyUseLedger${suffix}`)?.checked;
    if (!checked) return null;
    const amount = Capture.money(el(`journeyNetPrice${suffix}`).value);
    if (amount == null) { setStatus("核价留空，不使用该链路账本。"); return null; }
    const net = amount / 100;
    const listRaw = (Capture.money(el(`journeyListPrice${suffix}`).value) ?? amount) / 100;
    const conditions = (el(`journeyConditions${suffix}`)?.value || "")
      .split(/\r?\n+/)
      .map((s) => s.trim())
      .filter(Boolean);
    return {
      true_list_price: listRaw >= net ? listRaw : net,
      true_net_price: net,
      subsidy_cap_amount: null,
      mandatory_conditions: conditions,
      included_services: [],
    };
  }

  function validateSteps(steps, label) {
    if (!Array.isArray(steps) || steps.length < 2) {
      return `「${label}」至少需要 2 个顺序步骤（当前仅 ${steps?.length || 0} 步）。`;
    }
    for (let i = 0; i < steps.length; i++) {
      const s = steps[i];
      if (!s.material_id && !(s.visible_price_text || "").trim() && !(s.visible_summary || "").trim()) {
        return `「${label}」第 ${i + 1} 步缺少截图、价格或文案说明，请至少填一项或上传截图。`;
      }
    }
    return null;
  }

  function renderJourneySingleResult(data, box, headingLabel = "") {
    if (!box) return;
    const platLabel = PLATFORM_LABELS[data.app_platform] || data.app_platform || "App";
    if (!headingLabel) {
      box.replaceChildren();
      box.classList.remove("hidden");
    }

    if(data.report_schema_version===2){
      const link=document.createElement("a");
      link.href=serverUrl()+"/?journey="+encodeURIComponent(data.id);
      link.textContent="打开同一份 Web 详情";link.target="_blank";link.rel="noopener";
      box.appendChild(link);
      for(const line of [data.demo,...data.warnings,...data.findings.slice(0,3).map(x=>x.fact+x.concern+x.suggestion)].filter(Boolean)){
        box.appendChild(buildBannerNotice("notice",line));
      }
      const states = {rankable:"可比较", individual_only:"仅个例", low_coverage:"覆盖或有效人数不足", unavailable:"无法估计"};
      for(const step of data.steps){
        const d=step.vs_previous;
        const row=document.createElement("p");
        row.textContent="第 "+step.step_index+" 屏 · "+step.time_label+" · "+(d?("同人差 "+(d.delta??"无法估计")+" · "+d.pair_count+" 对 · 覆盖 "+(100*d.weighted_coverage).toFixed(1)+"% · "+states[d.display_state]):"首屏偏差 "+(step.mean_signed_gap??"未知"));
        row.dataset.evidence=step.evidence_ids.join(",");
        box.appendChild(row);
      }
    }
    const headTitle = headingLabel ? `${headingLabel}（${platLabel} · ${data.journey_name}）` : `${platLabel} · ${data.journey_name}`;
    box.appendChild(
      buildBannerNotice(
        "notice",
        `探索性 App 链路防剧透诊断（非真实漏斗 CVR）· ${headTitle} · ESS ${Number(data.effective_sample_size || 0).toFixed(1)}`,
      ),
    );

    const grid = document.createElement("div");
    grid.className = "kpi-grid";
    if (data.unknown_share != null) addKpi(grid, "结果未知", (data.unknown_share * 100).toFixed(1) + "%");
    addKpi(grid, "模拟完成占比", `${(Number(data.terminal_completion_share || 0) * 100).toFixed(1)}%`);
    addKpi(grid, "主动退出占比", `${(Number(data.overall_abandon_share || 0) * 100).toFixed(1)}%`);
    addKpi(
      grid,
      "主动退出最多",
      data.top_dropoff_step ? `第 ${data.top_dropoff_step.step_index} 步` : "未观察到主动退出",
    );
    addKpi(
      grid,
      "最大累计上调",
      data.max_price_shock_step ? `第 ${data.max_price_shock_step.step_index} 步 (+¥${data.max_price_shock_step.price_shock_vs_step1})` : "未排名，查看配对覆盖",
    );
    box.appendChild(grid);

    if (data.ground_truth_price_gap) {
      const gap = data.ground_truth_price_gap;
      box.appendChild(
        buildBannerNotice(
          "notice warn",
          `真值账本对账：真实到手 ¥${gap.true_net_price} · 首屏感知均价 ${gap.step1_mean_perceived_price != null ? `¥${gap.step1_mean_perceived_price}` : "-"} · 首屏乐观缺口 ${gap.initial_optimism_gap != null ? `¥${gap.initial_optimism_gap}` : "-"}`,
        ),
      );
    }

    (data.steps || []).forEach((st) => {
      const card = document.createElement("div");
      card.className = "funnel-step-card";

      const row = document.createElement("div");
      row.className = "row-between";
      row.style.marginBottom = "3px";
      const left = document.createElement("strong");
      const stageTxt = STAGE_OPTIONS.find((x) => x.value === st.stage_type)?.label || st.stage_type;
      left.textContent = `第 ${st.step_index} 步 · ${stageTxt}`;
      const right = document.createElement("span");
      right.textContent = `留存进入 ${(Number(st.entered_share || 0) * 100).toFixed(0)}% · 主动退出 ${st.step_dropoff_rate==null?"未知":(st.step_dropoff_rate*100).toFixed(0)+"%"}`;
      row.appendChild(left);
      row.appendChild(right);
      card.appendChild(row);

      const track = document.createElement("div");
      track.className = "funnel-bar-track";
      const fill = document.createElement("div");
      fill.className = "funnel-bar-fill";
      fill.style.width = `${Math.max(4, Math.min(100, Math.round(Number(st.entered_share || 0) * 100)))}%`;
      track.appendChild(fill);
      card.appendChild(track);

      const meta = document.createElement("div");
      meta.className = "muted";
      meta.style.marginTop = "2px";
      const shockTxt = st.price_shock_vs_step1 != null ? ` · 同人较首屏落差 ${st.price_shock_vs_step1 >= 0 ? "+" : ""}¥${st.price_shock_vs_step1}` : "";
      meta.textContent = `${st.user_action_taken || ""} · 感知均价 ${st.mean_perceived_price != null ? `¥${st.mean_perceived_price}` : "-"}${shockTxt}`;
      card.appendChild(meta);

      if (Array.isArray(st.top_friction_tags) && st.top_friction_tags.length) {
        const fric = document.createElement("div");
        fric.className = "muted";
        fric.textContent = `摩擦标签：${st.top_friction_tags.map((p) => `${p[0]}(${p[1]})`).join(" · ")}`;
        card.appendChild(fric);
      }

      (st.sample_quotes || []).slice(0, 2).forEach((q) => {
        const qEl = document.createElement("div");
        qEl.className = "quote-line";
        qEl.textContent = `[${q.segment} · ${q.step_action}] “${q.quote}”`;
        card.appendChild(qEl);
      });

      box.appendChild(card);
    });
  }

  function renderJourneyCompareResult(data, box = el("journeyResultBox")) {
    if (!box) return;
    box.replaceChildren();
    box.classList.remove("hidden");

    const cmp = data.comparison || {};
    if (cmp.paired_weight_share != null) {
      box.appendChild(buildBannerNotice("notice", "有效配对 " + cmp.paired_count + " 人 · 权重覆盖 " + (cmp.paired_weight_share * 100).toFixed(1) + "%"));
    }
    const aboveNoise = cmp.noise_verdict === "signal_above_noise";
    const diffPct = cmp.terminal_completion_diff_b_minus_a_pp != null
      ? `${Number(cmp.terminal_completion_diff_b_minus_a_pp).toFixed(2)} 个百分点`
      : "-";
    const sePct = cmp.terminal_completion_paired_se != null
      ? `${(Number(cmp.terminal_completion_paired_se) * 100).toFixed(1)}%`
      : "-";
    box.appendChild(
      buildBannerNotice(
        aboveNoise ? "notice" : "notice warn",
        `跨平台双链路配对对照（探索性初筛）· ${cmp.summary_zh || ""}（模拟完成差 B-A: ${diffPct}，配对 SE: ${sePct}，ESS ${Number(data.effective_sample_size || 0).toFixed(1)}）`,
      ),
    );

    if (data.journey_a) {
      renderJourneySingleResult(data.journey_a, box, "链路 A");
    }
    if (data.journey_b) {
      const div = document.createElement("div");
      div.className = "divider";
      box.appendChild(div);
      renderJourneySingleResult(data.journey_b, box, "链路 B");
    }
  }

  async function runJourneyEval() {
    window.TI?.saveNonSecretConfig();
    const errA = validateSteps(journeyState.stepsA, "链路 A");
    if (errA) {
      setStatus(errA);
      return;
    }
    if (journeyState.mode === "compare") {
      const errB = validateSteps(journeyState.stepsB, "链路 B");
      if (errB) {
        setStatus(errB);
        return;
      }
    }

    const provider = window.TI?.buildProvider();
    if (!provider?.chat_model) {
      window.TI?.openConnPanel();
      setStatus("请先填写聊天模型，或切换到「免Key盲评」选择『App 购买链路』做零 API 逐轮盲评。");
      return;
    }

    const allSteps = [...journeyState.stepsA, ...(journeyState.mode === "compare" ? journeyState.stepsB : [])];
    provider.enable_vision = allSteps.some((s) => Boolean(s.material_id));

    const platformA = el("journeyPlatformA")?.value || journeyState.platformA || "douyin";
    const nameA = (el("journeyNameA")?.value || journeyState.nameA || "主链路 A").trim();
    const ledgerA = buildJourneyLedger("A");

    const btn = el("runJourneyBtn");
    if (btn) btn.disabled = true;
    setStatus(
      journeyState.mode === "compare"
        ? "正在对同一组 6 位挑刺顾客依次进行双链路防剧透对照…"
        : "正在让 6 位挑刺顾客从第 1 步开始逐屏防剧透体验链路…",
    );

    try {
      if(!el("journeyReviewed").checked) throw new Error("请先复核并遮挡隐私");
      const genRes = await fetch(`${serverUrl()}/api/personas/generate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scenario: "移动购物", count: 6, use_llm: false }),
      });
      const genData = await genRes.json();
      if (!genRes.ok) throw new Error(genData.detail || genRes.statusText);

      const cleanStep = (s, idx) => ({
        step_id:s.step_id, timestamp_ms:s.timestamp_ms,source_id:s.source_id,sku_id:s.sku_id, reviewed:true,
        step_index: idx + 1,
        stage_type: s.stage_type || "other",
        user_action_taken: (s.user_action_taken || `第 ${idx + 1} 步`).trim(),
        elapsed_seconds: s.elapsed_seconds ?? null,
        material_id: s.material_id || null,
        visible_price_text: (s.visible_price_text || "").trim(),
        visible_summary: (s.visible_summary || "").trim(),
      });

      if (journeyState.mode === "compare") {
        const platformB = el("journeyPlatformB")?.value || journeyState.platformB || "taobao";
        const nameB = (el("journeyNameB")?.value || journeyState.nameB || "对照链路 B").trim();
        const ledgerB = buildJourneyLedger("B");
        const cmpRes = await fetch(`${serverUrl()}/api/journey/compare`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            report_schema_version:2,
            journey_a: {
              id: "journey_a",
              name: nameA,
              app_platform: platformA,
              steps: journeyState.stepsA.map(cleanStep),
              ground_truth_ledger: ledgerA,
            },
            journey_b: {
              id: "journey_b",
              name: nameB,
              app_platform: platformB,
              steps: journeyState.stepsB.map(cleanStep),
              ground_truth_ledger: ledgerB,
            },
            personas: genData.personas,
            provider,
            cautious_prior: true,
            seed: 42,
          }),
        });
        const cmpData = await cmpRes.json();
        if (!cmpRes.ok) throw new Error(cmpData.detail || cmpRes.statusText);
        renderJourneyCompareResult(cmpData, el("journeyResultBox"));
        setStatus("跨平台双链路对照完成（探索性防剧透诊断）。");
      } else {
        const evalRes = await fetch(`${serverUrl()}/api/journey/evaluate`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            app_platform: platformA,
            report_schema_version:2,
            journey_name: nameA,
            steps: journeyState.stepsA.map(cleanStep),
            ground_truth_ledger: ledgerA,
            personas: genData.personas,
            provider,
            cautious_prior: true,
            seed: 42,
          }),
        });
        const evalData = await evalRes.json();
        if (!evalRes.ok) throw new Error(evalData.detail || evalRes.statusText);
        renderJourneySingleResult(evalData, el("journeyResultBox"));
        setStatus("购买链路防剧透排雷完成。");
      }
    } catch (err) {
      setStatus(`购买链路运行失败：${err}`);
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  // -------------------- Tab 6: Zero-API Host Judging --------------------
  const usesCapture = scenario => scenario === "ab_compare" || scenario === "promo_compliance";
  function invalidateCopyPacket() {
    if (!usesCapture(activeHostPacket?.scenario)) return;
    activeHostPacket = null;
    el("hostPacketBox").classList.add("hidden");
    el("hostResultBox").classList.add("hidden");
    el("hostSingleTask").onchange = null;
    el("hostPromptPreview").value = "";
    el("hostJudgmentsInput").value = "";
  }
  function showHostTask(packet) {
    const select = el("hostSingleTask");
    el("hostSingleLabel").hidden = !packet.copy_tasks;
    select.replaceChildren();
    if (packet.copy_tasks) {
      packet.tasks.forEach((task, i) => select.add(new Option(task.task_id, String(i))));
    }
    select.onchange = () => {
      el("hostPromptPreview").value = formatHostPrompt(packet, select.selectedIndex);
    };
    select.onchange();
  }

  function formatHostPrompt(packet, i) {
    if (packet.copy_tasks) return JSON.stringify({...packet.copy_tasks[i], task_id: packet.tasks[i].task_id});
    const hasImages = (packet.tasks || []).some((t) => Array.isArray(t.image_paths) && t.image_paths.length > 0);
    const lines = [
      `# TrueIntent 零 API 盲评任务包（packet_id: ${packet.packet_id} · scenario: ${packet.scenario}）`,
      "",
      "## 评测纪律",
      typeof packet.system_instructions === "string"
        ? packet.system_instructions
        : JSON.stringify(packet.system_instructions, null, 2),
      "",
      "## 操作要求",
      "1. 严格依次独立扮演下方 `tasks` 中每一位消费者的画像与预算进行评估，严禁跨题记忆串味或提前脑补未揭示信息。",
      hasImages
        ? "2. 部分任务附带本地截图 `image_paths`（如在网页端对话且步骤仅有截图，请顺手将截图一并上传给对话 AI）。"
        : "2. 按每个任务给定的页面内容严格打分，切勿脑补未写明的优惠或退换条款。",
      "3. 全部完成后，**只输出一个合法 JSON 数组**，格式为 `[{\"task_id\": \"T001\", \"response\": {...}}, ...]`。",
      "",
      "## 返回字段结构 `expected_response_schema`",
      "```json",
      JSON.stringify(packet.expected_response_schema || {}, null, 2),
      "```",
      "",
      `## 待评任务列表（共 ${(packet.tasks || []).length} 题）`,
      "```json",
      JSON.stringify(packet.tasks || [], null, 2),
      "```",
    ];
    return lines.join("\n");
  }

  function buildHostScenarioPayload(scenario) {
    if (scenario === "ab_compare") {
      return window.TI?.buildAbExperimentPayload(false) || { error: "无法读取 A/B 文案" };
    }
    if (scenario === "shelf_compare") {
      const pool = window.TI?.getShelfPool() || [];
      if (pool.length < 2 || pool.length > 6) {
        return { error: "请先在「货架比价」标签页加入 2–6 个商品后再生成盲评包。" };
      }
      return {
        category_context: "电商品类货架多品对比（免Key宿主盲评）",
        items: pool.map((x) => ({
          ...x,
          highlights: Array.isArray(x.highlights) ? x.highlights : [],
        })),
        cautious_prior: true,
        randomize_shelf_order: true,
      };
    }
    if (scenario === "concept_pricing") {
      return buildPricingPayload();
    }
    if (scenario === "promo_compliance") {
      const ledger = Capture.verifiedLedger();
      if (!ledger) return {error:"请先完成独立核价。"};
      return {visible_stimulus:Capture.inputs().visible_stimulus,ground_truth_ledger:ledger};
    }
    if (scenario === "journey_funnel") {
      if(!el("journeyReviewed").checked)return {error:"请复核画面及文字后再生成宿主任务"};
      const err = validateSteps(journeyState.stepsA, "链路 A");
      if (err) return { error: err };
      return {
        app_platform: el("journeyPlatformA")?.value || journeyState.platformA || "douyin",
        journey_name: (el("journeyNameA")?.value || journeyState.nameA || "主链路 A").trim(),
        steps: journeyState.stepsA.map((s, idx) => ({
          step_index: idx + 1,
          stage_type: s.stage_type || "other",
          user_action_taken: (s.user_action_taken || `第 ${idx + 1} 步`).trim(),
          elapsed_seconds: s.elapsed_seconds ?? null,
          material_id: s.material_id || null,
          visible_price_text: (s.visible_price_text || "").trim(),
          visible_summary: (s.visible_summary || "").trim(),
        })),
        ground_truth_ledger: buildJourneyLedger("A"),
        cautious_prior: true,
      };
    }
    return { error: `暂不支持的盲评场景：${scenario}` };
  }

  async function prepareHostPacket() {
    const scenario = el("hostScenario")?.value || "ab_compare";
    const seq = Capture.current();
    const payload = buildHostScenarioPayload(scenario);
    if (payload.error) {
      setStatus(payload.error);
      return;
    }
    const count = Math.max(3, Math.min(24, Number(el("hostPersonaCount")?.value || 6) || 6));
    const hostModel = (el("hostModelLabel")?.value || "web-ai-host").trim() || "web-ai-host";

    const btn = el("hostPrepareBtn");
    if (btn) btn.disabled = true;
    setStatus("正在打生成零 API 真值隔离盲评任务包…");
    try {
      const resp = await fetch(`${serverUrl()}/api/host-judging/prepare`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          scenario,
          payload,
          persona_count: count,
          host_model: hostModel,
          seed: 42,
        }),
      });
      const data = await resp.json();
      if (usesCapture(scenario) && Capture.current() !== seq) return;
      if (!resp.ok) throw new Error(data.detail || resp.statusText);

      activeHostPacket = data;
      el("hostPacketBox")?.classList.remove("hidden");
      const summaryEl = el("hostPacketSummary");
      if (summaryEl) {
        const roundNote = data.round_status === "awaiting_step_judgments"
          ? ` · 第 ${data.current_step}/${data.total_steps} 步（防剧透逐轮）`
          : "";
        summaryEl.textContent = (data.isolation_warning||"")+`已生成任务包 ${data.packet_id} · 场景 ${data.scenario}${roundNote} · 共 ${data.total_tasks} 题。复制下方提示词给任意 AI，把返回的 JSON 贴入下方。`;
      }
      showHostTask(data);
      const jInput = el("hostJudgmentsInput");
      if (jInput) jInput.value = "";
      el("hostResultBox")?.classList.add("hidden");
      setStatus(`盲评任务包就绪（共 ${data.total_tasks} 题，未消耗任何本地或云端付费 API）。`);
    } catch (err) {
      setStatus(`生成盲评任务包失败：${err}`);
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function copyHostPrompt() {
    const txt = el("hostPromptPreview")?.value || "";
    if (!txt) return;
    try {
      await navigator.clipboard.writeText(txt);
      setStatus("已复制完整盲评提示词到剪贴板！可直接粘贴到任意 AI 对话框。");
    } catch {
      const ta = el("hostPromptPreview");
      if (ta) {
        ta.select();
        document.execCommand("copy");
        setStatus("已选中提示词文本并尝试复制，如未成功请 Ctrl+C 手动复制。");
      }
    }
  }

  function parseJudgmentsText(rawText) {
    const cleaned = String(rawText || "")
      .trim()
      .replace(/^```(?:json)?\s*/i, "")
      .replace(/\s*```$/i, "")
      .trim();
    if (!cleaned) {
      throw new Error("请先粘贴 AI 返回的 JSON 评判结果");
    }
    return JSON.parse(cleaned);
  }

  async function aggregateHostPacket() {
    if (!activeHostPacket?.packet_id) {
      setStatus("请先点击「1. 生成盲评任务包」。");
      return;
    }
    const packet = activeHostPacket;
    let parsed;
    try {
      parsed = parseJudgmentsText(el("hostJudgmentsInput")?.value || "");
    } catch (err) {
      setStatus(`JSON 解析失败，请确认粘贴内容为合法 JSON 数组或对象：${err}`);
      return;
    }

    const hostModel = (el("hostModelLabel")?.value || "web-ai-host").trim() || "web-ai-host";
    const btn = el("hostAggregateBtn");
    if (btn) btn.disabled = true;
    setStatus("正在回放宿主/外接 AI 盲评 JSON 并计算精确统计指标…");
    try {
      const resp = await fetch(`${serverUrl()}/api/host-judging/aggregate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          packet_id: activeHostPacket.packet_id,
          judgments: parsed,
          host_model: hostModel,
          save: true,
        }),
      });
      const data = await resp.json();
      if (packet !== activeHostPacket) return;
      if (!resp.ok) throw new Error(data.detail || resp.statusText);

      if (data.round_status === "next_step_required") {
        activeHostPacket = {
          ...activeHostPacket,
          tasks: data.tasks,copy_tasks:data.copy_tasks,
          system_instructions: data.system_instructions,
          expected_response_schema: data.expected_response_schema,
        };
        showHostTask(activeHostPacket);
        const jInput = el("hostJudgmentsInput");
        if (jInput) jInput.value = "";
        const summaryEl = el("hostPacketSummary");
        if (summaryEl) {
          summaryEl.textContent = `第 ${data.completed_step} 步已聚合（本步退出 ${data.abandoned_this_step} 人，留存 ${data.remaining_active_personas} 人）→ 请复制第 ${data.next_step}/${data.total_steps} 步新提示词继续盲评（本轮 ${data.total_tasks} 题）！`;
        }
        setStatus(`第 ${data.completed_step} 步已完成，已生成第 ${data.next_step} 步防剧透任务，请复制上方最新提示词继续！`);
        return;
      }

      const box = el("hostResultBox");
      if (!box) return;
      box.replaceChildren();
      box.classList.remove("hidden");

      const missing = Array.isArray(data.missing_task_ids) && data.missing_task_ids.length
        ? ` · 缺失题号：${data.missing_task_ids.join(", ")}`
        : "";
      box.appendChild(
        buildBannerNotice(
          "notice",
          `零 API 宿主代评结果（模式：${data.judging_mode} · 模型：${data.host_model} · 提交 ${data.submitted_tasks}/${data.total_tasks}${missing}）。${data.blinding_caveat || ""}`,
        ),
      );

      const bodyBox = document.createElement("div");
      box.appendChild(bodyBox);

      const sc = activeHostPacket.scenario;
      if (sc === "ab_compare") {
        window.TI?.setLastExperimentId?.(data.id || null);
        window.TI?.renderAbResultInto?.(data, bodyBox);
      } else if (sc === "shelf_compare") {
        window.TI?.renderShelfResult?.(data, bodyBox);
      } else if (sc === "concept_pricing") {
        renderPricingResult(data, bodyBox);
      } else if (sc === "promo_compliance") {
        window.TI?.renderComplianceResult?.(data, bodyBox);
      } else if (sc === "journey_funnel") {
        renderJourneySingleResult(data, bodyBox);
      }
      setStatus("免Key盲评结果聚合完成！");
    } catch (err) {
      setStatus(`盲评结果回放失败：${err}`);
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function bindEvents() {
    el("pricingMode")?.addEventListener("change", syncPricingModeUi);
    el("runPricingBtn")?.addEventListener("click", () => void runPricingProbe());

    el("journeyModeSingleBtn")?.addEventListener("click", () => setJourneyMode("single"));
    el("journeyModeCompareBtn")?.addEventListener("click", () => setJourneyMode("compare"));
    el("journeyPresetBtn")?.addEventListener("click", () => void loadJourneyPreset());

    el("journeyPlatformA")?.addEventListener("change", () => {
      journeyState.platformA = el("journeyPlatformA")?.value || "douyin";
      saveJourneyState();
    });
    el("journeyNameA")?.addEventListener("input", () => {
      journeyState.nameA = el("journeyNameA")?.value || "主链路 A";
      saveJourneyState();
    });
    el("journeyPlatformB")?.addEventListener("change", () => {
      journeyState.platformB = el("journeyPlatformB")?.value || "taobao";
      saveJourneyState();
    });
    el("journeyNameB")?.addEventListener("input", () => {
      journeyState.nameB = el("journeyNameB")?.value || "对照链路 B";
      saveJourneyState();
    });

    el("journeyAppendTabA")?.addEventListener("click", () => void appendCurrentTabAsStep("A"));
    el("journeyAppendTabB")?.addEventListener("click", () => void appendCurrentTabAsStep("B"));
    el("journeyAddManualA")?.addEventListener("click", () => addManualStep("A"));
    el("journeyAddManualB")?.addEventListener("click", () => addManualStep("B"));
    el("journeyClearA")?.addEventListener("click", () => {
      setStepsArray("A", []);
      setIngestStatus("已清空链路 A。");
    });
    el("journeyClearB")?.addEventListener("click", () => {
      setStepsArray("B", []);
      setIngestStatus("已清空链路 B。");
    });

    el("journeyVideoBtnA")?.addEventListener("click", () => el("journeyVideoInputA")?.click());
    el("journeyLongBtnA")?.addEventListener("click", () => el("journeyLongInputA")?.click());
    el("journeyShotsBtnA")?.addEventListener("click", () => el("journeyShotsInputA")?.click());
    el("journeyVideoInputA")?.addEventListener("change", (e) => {
      void ingestVideoFile(e.target.files?.[0], "A");
      e.target.value = "";
    });
    el("journeyLongInputA")?.addEventListener("change", (e) => {
      void ingestLongScreenshot(e.target.files?.[0], "A");
      e.target.value = "";
    });
    el("journeyShotsInputA")?.addEventListener("change", (e) => {
      void ingestMultiScreenshots(e.target.files, "A");
      e.target.value = "";
    });

    el("journeyVideoBtnB")?.addEventListener("click", () => el("journeyVideoInputB")?.click());
    el("journeyLongBtnB")?.addEventListener("click", () => el("journeyLongInputB")?.click());
    el("journeyShotsBtnB")?.addEventListener("click", () => el("journeyShotsInputB")?.click());
    el("journeyVideoInputB")?.addEventListener("change", (e) => {
      void ingestVideoFile(e.target.files?.[0], "B");
      e.target.value = "";
    });
    el("journeyLongInputB")?.addEventListener("change", (e) => {
      void ingestLongScreenshot(e.target.files?.[0], "B");
      e.target.value = "";
    });
    el("journeyShotsInputB")?.addEventListener("change", (e) => {
      void ingestMultiScreenshots(e.target.files, "B");
      e.target.value = "";
    });

    el("journeyQrBtn")?.addEventListener("click", () => void openQrSession());
    el("journeyCloseQrBtn")?.addEventListener("click", () => {
      stopQrPolling();
      el("journeyQrPanel")?.classList.add("hidden");
    });
    el("journeyCopyQrUrlBtn")?.addEventListener("click", async () => {
      if (!activeQrSession?.mobile_url) return;
      try {
        await navigator.clipboard.writeText(activeQrSession.mobile_url);
        setIngestStatus("已复制手机扫码传图链接。");
      } catch {
        setIngestStatus(`手机链接：${activeQrSession.mobile_url}`);
      }
    });
    el("journeyImportQrABtn")?.addEventListener("click", () => {
      const items = activeQrSession?.items || [];
      if (!items.length) {
        setIngestStatus("手机端尚未上传任何截图/录屏，请先扫码上传后再导入。");
        return;
      }
      applyExtractedSteps(items, "A");
      stopQrPolling();
      el("journeyQrPanel")?.classList.add("hidden");
      setIngestStatus(`已从手机扫码会话导入 ${items.length} 步到链路 A。`);
    });
    el("journeyImportQrBBtn")?.addEventListener("click", () => {
      const items = activeQrSession?.items || [];
      if (!items.length) {
        setIngestStatus("手机端尚未上传任何截图/录屏，请先扫码上传后再导入。");
        return;
      }
      applyExtractedSteps(items, "B");
      stopQrPolling();
      el("journeyQrPanel")?.classList.add("hidden");
      setIngestStatus(`已从手机扫码会话导入 ${items.length} 步到链路 B。`);
    });

    el("journeyDemo")?.addEventListener("click",async()=>{
      try{
        const draft=await (await fetch(serverUrl()+"/api/journey/demo")).json();
        const res=await fetch(serverUrl()+"/api/journey/demo/run",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(draft)});
        const report=await res.json();
        if(!res.ok)throw new Error(JSON.stringify(report.detail));
        renderJourneySingleResult(report,el("journeyResultBox"));
      }catch(e){setStatus(String(e));}
    });
    el("runJourneyBtn")?.addEventListener("click", () => void runJourneyEval());
    el("hostPrepareBtn")?.addEventListener("click", () => void prepareHostPacket());
    el("hostCopyPromptBtn")?.addEventListener("click", () => void copyHostPrompt());
    el("hostAggregateBtn")?.addEventListener("click", () => void aggregateHostPacket());
    window.addEventListener("beforeunload", stopQrPolling);
  }

  function hydrateJourneyState(saved) {
    if (saved && typeof saved === "object") {
      journeyState = {
        mode: saved.mode === "compare" ? "compare" : "single",
        platformA: saved.platformA || "douyin",
        nameA: saved.nameA || "主链路 A",
        stepsA: Array.isArray(saved.stepsA) ? saved.stepsA : [],
        platformB: saved.platformB || "taobao",
        nameB: saved.nameB || "对照链路 B",
        stepsB: Array.isArray(saved.stepsB) ? saved.stepsB : [],
      };
    }
    if (el("journeyPlatformA")) el("journeyPlatformA").value = journeyState.platformA;
    if (el("journeyNameA")) el("journeyNameA").value = journeyState.nameA;
    if (el("journeyPlatformB")) el("journeyPlatformB").value = journeyState.platformB;
    if (el("journeyNameB")) el("journeyNameB").value = journeyState.nameB;
    setJourneyMode(journeyState.mode);
    renderJourneySteps("A");
    renderJourneySteps("B");
  }

  function init() {
    if (initialized) return;
    initialized = true;
    syncPricingModeUi();
    bindEvents();
    if (chrome.storage?.local) {
      chrome.storage.local.get(["journeyState"], (res) => {
        hydrateJourneyState(res?.journeyState);
      });
    } else {
      hydrateJourneyState(null);
    }
  }

  window.TI_V08 = { init, onPageGrabbed, invalidateCopyPacket };
})();
