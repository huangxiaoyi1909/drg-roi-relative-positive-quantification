"""Combine C4-priority and C3-fallback ROI runs without double-counting images."""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


def segment(value: str) -> str | None:
    match = re.match(r"^(L\d+|S\d+|T\d+)", str(value), re.I)
    return match.group(1).upper() if match else None


def order_key(name: str) -> tuple[int, int]:
    match = re.match(r"([LST])(\d+)", name)
    return ("LST".index(match.group(1)), int(match.group(2))) if match else (9, 999)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("c4_run", type=Path)
    p.add_argument("c3_run", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--k", type=float, default=3)
    a = p.parse_args()
    c4 = pd.read_csv(a.c4_run / "per_roi.csv", encoding="utf-8-sig")
    c3 = pd.read_csv(a.c3_run / "per_roi.csv", encoding="utf-8-sig")
    c4["mask_source"] = "C4"; c3["mask_source"] = "C3"
    c4_sources = set(c4["source_tiff"].astype(str))
    c3_fallback = c3[~c3["source_tiff"].astype(str).isin(c4_sources)]
    df = pd.concat([c4, c3_fallback], ignore_index=True)
    df["corrected_mean"] = pd.to_numeric(df["corrected_mean"], errors="coerce")
    df["included_in_threshold"] = pd.to_numeric(df["included_in_threshold"], errors="coerce").fillna(0).astype(bool)
    values = df.loc[df.included_in_threshold, "corrected_mean"].dropna().to_numpy()
    center = float(np.median(values)); mad = float(np.median(np.abs(values-center))); threshold = center + a.k*mad
    df["global_threshold"] = threshold; df["positive_global"] = df.corrected_mean > threshold; df["segment"] = df.image_name.map(segment)
    a.out.mkdir(parents=True, exist_ok=True)
    df.to_csv(a.out / "per_roi_combined_mask.csv", index=False, encoding="utf-8-sig")
    image = df.groupby(["source_tiff","image_name","segment","mask_source"], dropna=False).agg(roi_count=("positive_global","size"), positive_count=("positive_global","sum"), positive_fraction=("positive_global","mean"), corrected_median=("corrected_mean","median")).reset_index()
    image.to_csv(a.out / "per_image_combined_mask.csv", index=False, encoding="utf-8-sig")
    summary = df.dropna(subset=["segment"]).groupby("segment").agg(roi_count=("positive_global","size"), positive_count=("positive_global","sum"), positive_fraction=("positive_global","mean"), image_count=("source_tiff","nunique")).reset_index()
    summary["sort"] = summary.segment.map(order_key); summary = summary.sort_values("sort").drop(columns="sort")
    summary.to_csv(a.out / "all_segments_combined_mask_summary.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame([{"c4_priority": True, "fallback": "C3 when no C4 ROI exists for source TIFF", "k": a.k, "pooled_median":center, "pooled_mad":mad, "global_threshold":threshold, "roi_count":len(values), "c4_images":len(c4_sources), "c3_fallback_images":c3_fallback.source_tiff.nunique()}]).to_csv(a.out / "combined_threshold_definition.csv", index=False, encoding="utf-8-sig")
    plt.style.use("seaborn-v0_8-whitegrid"); fig, ax = plt.subplots(figsize=(14,5)); ax.bar(summary.segment, summary.positive_fraction*100, color="#3973ac")
    for i,r in summary.reset_index(drop=True).iterrows(): ax.text(i,r.positive_fraction*100+.5,f"{r.positive_fraction*100:.1f}%\nROI={r.roi_count}\nimg={r.image_count}",ha="center",fontsize=7)
    ax.set(xlabel="Segment",ylabel="Fixed-global-threshold positive cells (%)",title=f"C4-priority, C3-fallback masks; C2 measurement; threshold={threshold:.1f}")
    ax.set_ylim(0,max(18,summary.positive_fraction.max()*100+7)); fig.savefig(a.out / "all_segments_combined_mask.png",dpi=300,bbox_inches="tight")


if __name__ == "__main__": main()
