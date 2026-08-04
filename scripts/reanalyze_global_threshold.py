"""Reanalyze a completed run using one global robust threshold and export plots."""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


def segment_name(image: str) -> str | None:
    match = re.match(r"^(L[1-6])(?:-|$)", str(image), flags=re.I)
    return match.group(1).upper() if match else None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--k", type=float, default=3)
    args = parser.parse_args()
    out = args.run_dir / "global_threshold_reanalysis"
    out.mkdir(exist_ok=True)
    df = pd.read_csv(args.run_dir / "per_roi.csv", encoding="utf-8-sig")
    df["corrected_mean"] = pd.to_numeric(df["corrected_mean"], errors="coerce")
    included = df[df["included_in_threshold"].astype(bool)].copy()
    values = included["corrected_mean"].dropna().to_numpy()
    median = float(np.median(values)); mad = float(np.median(np.abs(values - median)))
    cutoff = median + args.k * mad
    df["global_threshold"] = cutoff
    df["positive_global"] = df["corrected_mean"] > cutoff
    df["segment"] = df["image_name"].map(segment_name)
    df.to_csv(out / "per_roi_global_threshold.csv", index=False, encoding="utf-8-sig")
    segment = df.dropna(subset=["segment"]).groupby("segment", sort=True).agg(
        roi_count=("positive_global", "size"), positive_count=("positive_global", "sum"),
        positive_fraction=("positive_global", "mean"), corrected_median=("corrected_mean", "median"),
    ).reset_index()
    image = df.dropna(subset=["segment"]).groupby(["segment", "image_name"], sort=True).agg(
        roi_count=("positive_global", "size"), positive_count=("positive_global", "sum"),
        positive_fraction=("positive_global", "mean"), corrected_median=("corrected_mean", "median"),
    ).reset_index()
    segment.to_csv(out / "segment_global_threshold_summary.csv", index=False, encoding="utf-8-sig")
    image.to_csv(out / "image_global_threshold_summary.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame([{"threshold_rule": f"pooled median + {args.k} x MAD", "pooled_median": median, "pooled_mad": mad, "global_threshold": cutoff, "roi_count": len(values)}]).to_csv(out / "threshold_definition.csv", index=False, encoding="utf-8-sig")
    labels = segment["segment"].tolist()
    plt.style.use("seaborn-v0_8-whitegrid")
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), constrained_layout=True)
    axes[0].bar(labels, segment["positive_fraction"] * 100, color="#3973ac")
    for x, row in enumerate(segment.itertuples()): axes[0].text(x, row.positive_fraction * 100 + .35, f"{row.positive_fraction*100:.1f}%\nn={row.roi_count}", ha="center", fontsize=8)
    axes[0].set(ylabel="Global-threshold positive cells (%)", xlabel="Segment", ylim=(0, max(17, (segment.positive_fraction.max()*100)+4),), title="Fixed global threshold")
    for seg, sub in image.groupby("segment", sort=True): axes[1].scatter([seg] * len(sub), sub["corrected_median"], s=45, label=seg)
    axes[1].axhline(cutoff, color="#cc3333", linestyle="--", label=f"threshold = {cutoff:.1f}")
    axes[1].set(ylabel="Image median corrected C2 intensity", xlabel="Segment", title="Continuous C2 signal")
    axes[1].legend(fontsize=7, ncol=2)
    fig.savefig(out / "global_threshold_segment_results.png", dpi=300, bbox_inches="tight")


if __name__ == "__main__":
    main()
