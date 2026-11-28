"""Export a frozen fixed e-mail policy and separate randomized holdout labels."""

import argparse
import hashlib
from pathlib import Path

import pandas as pd
from sklearn.model_selection import train_test_split


SOURCE_SHA256 = "bab6578f60db5d792f1c2372c502f029152a5249cf5ea84390f3b7f885d7234f"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    data = args.source.read_bytes()
    if hashlib.sha256(data).hexdigest() != SOURCE_SHA256:
        raise ValueError("Hillstrom 源文件哈希与首轮报告不一致")
    frame = pd.read_csv(args.source, compression="gzip")
    train, test = train_test_split(frame, test_size=0.25, random_state=42, stratify=frame["segment"])
    selected = train.groupby("segment")["conversion"].mean().idxmax()
    if selected != "Mens E-Mail":
        raise ValueError("训练集最优固定方案与首轮报告不一致")
    binary_test = test[test["segment"].isin(["No E-Mail", "Mens E-Mail"])]
    args.output_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"id": binary_test.index, "choice": 1}).to_csv(args.output_dir / "predictions.csv", index=False)
    pd.DataFrame({
        "id": binary_test.index,
        "treatment": (binary_test["segment"] == "Mens E-Mail").astype(int),
        "outcome": binary_test["conversion"].astype(int),
        "propensity": 0.5,
    }).to_csv(args.output_dir / "labels.csv", index=False)
    print(f"{len(binary_test)} randomized holdout units; fixed policy: {selected}")


if __name__ == "__main__":
    main()
