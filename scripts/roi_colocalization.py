"""Export C3-positive ImageJ ROIs and support strict ROI colocalization."""

from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from datetime import datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import tifffile
from roifile import roiread
from skimage.draw import polygon
from skimage.segmentation import find_boundaries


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


def source_base(source_zip: Path) -> str:
    suffix = "_rois.zip"
    if not source_zip.name.casefold().endswith(suffix):
        raise ValueError("invalid_source_roi_zip_name")
    return source_zip.name[: -len(suffix)]


def assert_within_input_root(path: Path, input_root: Path) -> Path:
    resolved = path.resolve()
    try:
        resolved.relative_to(input_root.resolve())
    except ValueError as exc:
        raise ValueError("source_outside_input_root") from exc
    return resolved


def source_tiff_for_zip(source_zip: Path) -> Path:
    base = source_base(source_zip)
    candidates = [path for path in (source_zip.parent / f"{base}.tif", source_zip.parent / f"{base}.tiff") if path.exists()]
    if not candidates:
        raise ValueError("missing_source_tiff")
    if len(candidates) != 1:
        raise ValueError("ambiguous_source_tiff")
    return candidates[0].resolve()


def tiff_canvas(path: Path) -> tuple[int, int]:
    with tifffile.TiffFile(path) as tif:
        if len(tif.series) != 1:
            raise ValueError("multiple_tiff_series")
        series = tif.series[0]
        if series.axes != "CYX":
            raise ValueError(f"unsupported_source_tiff_axes:{series.axes}")
        if len(series.shape) != 3:
            raise ValueError("invalid_source_tiff_shape")
        return int(series.shape[-2]), int(series.shape[-1])


def roi_mask_on_canvas(roi, yx_shape: tuple[int, int]) -> np.ndarray:
    """Rasterize one ordinary ImageJ polygon ROI without allowing clipping."""
    coordinates = roi.coordinates()
    if coordinates is None or len(coordinates) < 3:
        raise ValueError("unsupported_or_empty_roi")
    x_values, y_values = coordinates[:, 0], coordinates[:, 1]
    height, width = yx_shape
    if (x_values < 0).any() or (y_values < 0).any() or (x_values >= width).any() or (y_values >= height).any():
        raise ValueError("roi_coordinate_outside_canvas")
    rr, cc = polygon(y_values, x_values, shape=yx_shape)
    mask = np.zeros(yx_shape, dtype=bool)
    mask[rr, cc] = True
    if not mask.any():
        raise ValueError("empty_roi_mask")
    return mask


def output_run_dir(output_root: Path) -> Path:
    output_root.mkdir(parents=True, exist_ok=True)
    run_dir = output_root / f"run_{datetime.now():%Y%m%d_%H%M%S}"
    if run_dir.exists():
        raise FileExistsError("output_run_directory_exists")
    run_dir.mkdir()
    return run_dir


def empty_frame(columns: list[str]) -> pd.DataFrame:
    return pd.DataFrame(columns=columns)


PAIR_COLUMNS = [
    "source_roi_zip", "source_tiff", "other_roi_zip", "c3_original_roi_index", "other_original_roi_index",
    "c3_area_pixels", "other_area_pixels", "intersection_pixels", "union_pixels", "c3_coverage", "other_coverage", "iou",
]
SUMMARY_COLUMNS = [
    "source_roi_zip", "source_tiff", "other_roi_zip", "status", "detail", "c3_positive_roi_count",
    "c3_valid_roi_count", "c3_colocalized_roi_count", "c3_unmatched_roi_count", "other_roi_count",
    "other_valid_roi_count", "other_matched_roi_count", "candidate_pair_count",
]
MANIFEST_COLUMNS = [
    "source_roi_zip", "other_roi_zip", "c3_original_roi_index", "c3_positive_exported_roi_index",
    "other_original_roi_index", "colocalized", "c3_positive_zip", "colocalized_c3_positive_zip",
]
AUDIT_COLUMNS = ["source_roi_zip", "source_tiff", "other_roi_zip", "status", "detail"]


def write_review_overlay(
    source_tiff: Path,
    c3_masks: dict[int, np.ndarray],
    other_masks: dict[int, np.ndarray],
    assignments: list[dict[str, int | float]],
    output_path: Path,
) -> None:
    with tifffile.TiffFile(source_tiff) as tif:
        data = tif.series[0].asarray()
    plane = data[2] if data.shape[0] >= 3 else data[0]
    low, high = np.percentile(plane, (1, 99.8))
    base = np.clip((plane.astype(float) - low) / max(1.0, high - low), 0, 1)
    rgb = np.stack([base, base, base], axis=-1)
    c3_union = np.logical_or.reduce(list(c3_masks.values())) if c3_masks else np.zeros(plane.shape, dtype=bool)
    other_union = np.logical_or.reduce(list(other_masks.values())) if other_masks else np.zeros(plane.shape, dtype=bool)
    accepted = np.zeros(plane.shape, dtype=bool)
    for row in assignments:
        accepted |= c3_masks[int(row["c3_original_roi_index"])]
    rgb[find_boundaries(c3_union)] = [1, 0, 0]
    rgb[find_boundaries(other_union)] = [0, 1, 0]
    rgb[find_boundaries(accepted)] = [1, 1, 0]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    plt.imsave(output_path, rgb)


def run_colocalization(
    *,
    input_root: Path,
    c3_results_csv: Path,
    other_roi_template: str,
    other_channel: str,
    output_root: Path,
    threshold: float = 0.80,
) -> Path:
    """Export C3-positive ROIs then strictly match them to another ROI channel."""
    input_root = Path(input_root).resolve()
    table, input_provenance = load_c3_run(Path(c3_results_csv))
    run_dir = output_run_dir(Path(output_root))
    pair_rows: list[dict] = []
    assignment_rows: list[dict] = []
    summary_rows: list[dict] = []
    manifest_rows: list[dict] = []
    audit_rows: list[dict] = []
    source_keys = sorted({canonical_path(path) for path in table["source_roi_zip"].dropna()})
    for source_key in source_keys:
        source_zip = Path(source_key)
        context = {"source_roi_zip": str(source_zip), "source_tiff": "", "other_roi_zip": ""}
        try:
            source_zip = assert_within_input_root(source_zip, input_root)
            source_tiff = source_tiff_for_zip(source_zip)
            assert_within_input_root(source_tiff, input_root)
            context["source_roi_zip"] = str(source_zip)
            context["source_tiff"] = str(source_tiff)
            base = source_base(source_zip)
            relative_dir = source_zip.parent.relative_to(input_root)
            output_dir = run_dir / relative_dir
            positive_zip = output_dir / f"C3-{base}_positive_rois.zip"
            coloc_zip = output_dir / f"C3-{base}_colocalized_positive_rois.zip"
            image_shape = tiff_canvas(source_tiff)
            source_rois = roiread(source_zip)
            c3_indices = selected_c3_indices(table, source_zip, len(source_rois))
            export_entries(source_zip, positive_zip, c3_indices)
            c3_masks = {index: roi_mask_on_canvas(source_rois[index], image_shape) for index in c3_indices}
            other_zip = source_zip.parent / other_roi_template.format(base=base)
            context["other_roi_zip"] = str(other_zip)
            if not other_zip.exists():
                export_entries(source_zip, coloc_zip, [])
                summary_rows.append({**context, "status": "missing_other_roi_zip", "detail": "", "c3_positive_roi_count": len(c3_indices), "c3_valid_roi_count": len(c3_masks), "c3_colocalized_roi_count": 0, "c3_unmatched_roi_count": len(c3_indices), "other_roi_count": 0, "other_valid_roi_count": 0, "other_matched_roi_count": 0, "candidate_pair_count": 0})
                audit_rows.append({**context, "status": "missing_other_roi_zip", "detail": ""})
                continue
            other_rois = roiread(other_zip)
            other_masks = {index: roi_mask_on_canvas(roi, image_shape) for index, roi in enumerate(other_rois)}
            metrics = []
            for c3_index, c3_mask in c3_masks.items():
                for other_index, other_mask in other_masks.items():
                    metric = pair_metric(c3_mask, other_mask, c3_index, other_index)
                    if metric is not None:
                        metrics.append({**context, **metric})
            assignments = assign_pairs(metrics, threshold=threshold)
            assignment_rows.extend(assignments)
            pair_rows.extend(metrics)
            accepted_indices = [int(row["c3_original_roi_index"]) for row in assignments]
            export_entries(source_zip, coloc_zip, accepted_indices)
            accepted_by_c3 = {int(row["c3_original_roi_index"]): int(row["other_original_roi_index"]) for row in assignments}
            for export_index, c3_index in enumerate(c3_indices):
                manifest_rows.append({**context, "c3_original_roi_index": c3_index, "c3_positive_exported_roi_index": export_index, "other_original_roi_index": accepted_by_c3.get(c3_index, ""), "colocalized": c3_index in accepted_by_c3, "c3_positive_zip": str(positive_zip), "colocalized_c3_positive_zip": str(coloc_zip)})
            write_review_overlay(source_tiff, c3_masks, other_masks, assignments, output_dir / f"C3-{base}_{other_channel}_colocalization_review_overlay.png")
            summary_rows.append({**context, "status": "ok", "detail": "", "c3_positive_roi_count": len(c3_indices), "c3_valid_roi_count": len(c3_masks), "c3_colocalized_roi_count": len(accepted_indices), "c3_unmatched_roi_count": len(c3_indices) - len(accepted_indices), "other_roi_count": len(other_rois), "other_valid_roi_count": len(other_masks), "other_matched_roi_count": len({int(row["other_original_roi_index"]) for row in assignments}), "candidate_pair_count": len(metrics)})
            audit_rows.append({**context, "status": "ok", "detail": ""})
        except Exception as exc:
            summary_rows.append({**context, "status": "invalid_input", "detail": str(exc), "c3_positive_roi_count": 0, "c3_valid_roi_count": 0, "c3_colocalized_roi_count": 0, "c3_unmatched_roi_count": 0, "other_roi_count": 0, "other_valid_roi_count": 0, "other_matched_roi_count": 0, "candidate_pair_count": 0})
            audit_rows.append({**context, "status": "invalid_input", "detail": str(exc)})
    pd.DataFrame(pair_rows, columns=PAIR_COLUMNS).to_csv(run_dir / "colocalization_pair_metrics.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(assignment_rows, columns=PAIR_COLUMNS).to_csv(run_dir / "colocalization_assignments.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(summary_rows, columns=SUMMARY_COLUMNS).to_csv(run_dir / "colocalization_image_summary.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(manifest_rows, columns=MANIFEST_COLUMNS).to_csv(run_dir / "colocalization_manifest.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(audit_rows, columns=AUDIT_COLUMNS).to_csv(run_dir / "colocalization_audit.csv", index=False, encoding="utf-8-sig")
    provenance = {
        **input_provenance,
        "input_root": str(input_root),
        "other_roi_template": other_roi_template,
        "other_channel": other_channel,
        "strict_overlap_rule": f"c3_coverage > {threshold} and other_coverage > {threshold}",
        "rasterizer": "skimage.draw.polygon",
        "numpy_version": np.__version__,
        "pandas_version": pd.__version__,
    }
    (run_dir / "run_metadata.json").write_text(json.dumps(provenance, ensure_ascii=False, indent=2), encoding="utf-8")
    return run_dir


def main() -> None:
    parser = argparse.ArgumentParser(description="Export C3-positive ROIs and calculate strict ROI colocalization.")
    parser.add_argument("input_root", type=Path)
    parser.add_argument("c3_results_csv", type=Path)
    parser.add_argument("--other-roi-template", required=True)
    parser.add_argument("--other-channel", required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--threshold", type=float, default=0.80)
    args = parser.parse_args()
    print(run_colocalization(**vars(args)))


if __name__ == "__main__":
    main()
