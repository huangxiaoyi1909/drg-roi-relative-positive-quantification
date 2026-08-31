"""Export C3-positive ImageJ ROIs and support strict ROI colocalization."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd


REQUIRED_C3_COLUMNS = {
    "source_roi_zip",
    "roi_index",
    "included_in_threshold",
    "positive_relative",
}


def canonical_path(path: Path | str) -> str:
    """Return a stable Windows-safe identifier for a filesystem path."""
    return str(Path(path).resolve()).casefold()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_c3_run(results_csv: Path) -> tuple[pd.DataFrame, dict[str, str]]:
    """Load a C3 ROI result table and its required adjacent provenance sidecar."""
    results_csv = Path(results_csv)
    metadata_path = results_csv.parent / "run_metadata.json"
    if not metadata_path.exists():
        raise FileNotFoundError("missing_c3_run_metadata")
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("invalid_c3_run_metadata") from exc
    table = pd.read_csv(results_csv, encoding="utf-8-sig")
    missing = REQUIRED_C3_COLUMNS - set(table.columns)
    if missing:
        raise ValueError(f"missing_c3_result_columns:{','.join(sorted(missing))}")
    return table, {
        "c3_results_csv": str(results_csv.resolve()),
        "c3_results_csv_sha256": sha256_file(results_csv),
        "c3_run_metadata": str(metadata_path.resolve()),
        "c3_run_metadata_sha256": sha256_file(metadata_path),
        "c3_run_metadata_target_channel": str(metadata.get("target_channel", "")),
    }


def is_true(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if pd.isna(value):
        return False
    return str(value).strip().casefold() in {"1", "true", "yes"}


def selected_c3_indices(table: pd.DataFrame, source_zip: Path, roi_count: int) -> list[int]:
    """Validate result rows and return positive, included original ROI indices."""
    missing = REQUIRED_C3_COLUMNS - set(table.columns)
    if missing:
        raise ValueError(f"missing_c3_result_columns:{','.join(sorted(missing))}")
    source_key = canonical_path(source_zip)
    rows = table[table["source_roi_zip"].map(canonical_path) == source_key].copy()
    if rows.empty:
        raise ValueError("missing_c3_result_rows")
    try:
        numeric_indices = pd.to_numeric(rows["roi_index"], errors="raise")
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid_c3_result_roi_index") from exc
    if not (numeric_indices % 1 == 0).all():
        raise ValueError("invalid_c3_result_roi_index")
    rows["roi_index"] = numeric_indices.astype(int)
    if rows["roi_index"].duplicated().any():
        raise ValueError("duplicate_c3_result_row")
    if ((rows["roi_index"] < 0) | (rows["roi_index"] >= roi_count)).any():
        raise ValueError("c3_result_roi_index_out_of_range")
    selected = rows[
        rows["included_in_threshold"].map(is_true)
        & rows["positive_relative"].map(is_true)
    ]
    return sorted(selected["roi_index"].tolist())


def export_entries(source_zip: Path, target_zip: Path, indices: list[int]) -> None:
    """Copy requested ImageJ ROI entry bytes in ascending original index order."""
    source_zip, target_zip = Path(source_zip), Path(target_zip)
    target_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(source_zip) as source:
        names = [name for name in source.namelist() if name.lower().endswith(".roi")]
        invalid = [index for index in indices if index < 0 or index >= len(names)]
        if invalid:
            raise ValueError("export_roi_index_out_of_range")
        with zipfile.ZipFile(target_zip, "w", compression=zipfile.ZIP_DEFLATED) as target:
            for index in sorted(set(indices)):
                target.writestr(names[index], source.read(names[index]))


def qualifies(c3_coverage: float, other_coverage: float, threshold: float = 0.80) -> bool:
    """Return true only for reciprocal coverage strictly above the threshold."""
    return c3_coverage > threshold and other_coverage > threshold


def pair_metric(
    c3_mask: np.ndarray,
    other_mask: np.ndarray,
    c3_index: int,
    other_index: int,
) -> dict[str, int | float] | None:
    """Calculate pixel overlap for one C3-positive and one other ROI."""
    if c3_mask.shape != other_mask.shape:
        raise ValueError("roi_mask_shape_mismatch")
    c3_area = int(c3_mask.sum())
    other_area = int(other_mask.sum())
    if not c3_area or not other_area:
        raise ValueError("empty_roi_mask")
    intersection = int(np.logical_and(c3_mask, other_mask).sum())
    if not intersection:
        return None
    union = int(np.logical_or(c3_mask, other_mask).sum())
    return {
        "c3_original_roi_index": c3_index,
        "other_original_roi_index": other_index,
        "c3_area_pixels": c3_area,
        "other_area_pixels": other_area,
        "intersection_pixels": intersection,
        "union_pixels": union,
        "c3_coverage": intersection / c3_area,
        "other_coverage": intersection / other_area,
        "iou": intersection / union,
    }


def assign_pairs(metrics: list[dict[str, int | float]], threshold: float = 0.80) -> list[dict[str, int | float]]:
    """Choose deterministic one-to-one matches from qualifying ROI pairs."""
    qualified = [
        metric
        for metric in metrics
        if qualifies(float(metric["c3_coverage"]), float(metric["other_coverage"]), threshold)
    ]
    qualified.sort(
        key=lambda metric: (
            -min(float(metric["c3_coverage"]), float(metric["other_coverage"])),
            -float(metric["iou"]),
            int(metric["c3_original_roi_index"]),
            int(metric["other_original_roi_index"]),
        )
    )
    used_c3, used_other, assignments = set(), set(), []
    for metric in qualified:
        c3_index = int(metric["c3_original_roi_index"])
        other_index = int(metric["other_original_roi_index"])
        if c3_index in used_c3 or other_index in used_other:
            continue
        used_c3.add(c3_index)
        used_other.add(other_index)
        assignments.append(metric)
    return assignments
