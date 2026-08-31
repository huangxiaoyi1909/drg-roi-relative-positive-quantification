import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from roi_colocalization import assign_pairs, export_entries, load_c3_run, pair_metric, qualifies, selected_c3_indices


def c3_rows(source_zip: Path) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"source_roi_zip": str(source_zip), "roi_index": 2, "included_in_threshold": True, "positive_relative": True},
            {"source_roi_zip": str(source_zip), "roi_index": 0, "included_in_threshold": True, "positive_relative": True},
            {"source_roi_zip": str(source_zip), "roi_index": 1, "included_in_threshold": False, "positive_relative": True},
        ]
    )


def test_selected_indices_require_included_and_positive_and_preserve_zero_based_order(tmp_path):
    source_zip = tmp_path / "sample_rois.zip"

    assert selected_c3_indices(c3_rows(source_zip), source_zip, 3) == [0, 2]


@pytest.mark.parametrize(
    "rows, roi_count, error",
    [
        (lambda source: pd.concat([c3_rows(source), c3_rows(source).iloc[[0]]], ignore_index=True), 3, "duplicate_c3_result_row"),
        (lambda source: pd.DataFrame([{"source_roi_zip": str(source), "roi_index": 3, "included_in_threshold": True, "positive_relative": True}]), 3, "c3_result_roi_index_out_of_range"),
    ],
)
def test_selected_indices_reject_duplicate_or_out_of_range_rows(tmp_path, rows, roi_count, error):
    source_zip = tmp_path / "sample_rois.zip"

    with pytest.raises(ValueError, match=error):
        selected_c3_indices(rows(source_zip), source_zip, roi_count)


def test_export_entries_copies_only_selected_roi_bytes_in_source_order(tmp_path):
    source_zip = tmp_path / "sample_rois.zip"
    target_zip = tmp_path / "C3-sample_positive_rois.zip"
    with zipfile.ZipFile(source_zip, "w") as archive:
        archive.writestr("000.roi", b"zero")
        archive.writestr("001.roi", b"one")
        archive.writestr("002.roi", b"two")
        archive.writestr("notes.txt", b"ignore")

    export_entries(source_zip, target_zip, [2, 0])

    with zipfile.ZipFile(target_zip) as archive:
        assert archive.namelist() == ["000.roi", "002.roi"]
        assert archive.read("000.roi") == b"zero"
        assert archive.read("002.roi") == b"two"


def test_load_c3_run_requires_adjacent_metadata_and_records_both_hashes(tmp_path):
    result_csv = tmp_path / "per_roi_c3_relative_positivity.csv"
    c3_rows(tmp_path / "sample_rois.zip").to_csv(result_csv, index=False)

    with pytest.raises(FileNotFoundError, match="missing_c3_run_metadata"):
        load_c3_run(result_csv)

    (tmp_path / "run_metadata.json").write_text(json.dumps({"target_channel": "C3"}), encoding="utf-8")
    table, provenance = load_c3_run(result_csv)

    assert len(table) == 3
    assert provenance["c3_results_csv_sha256"]
    assert provenance["c3_run_metadata_sha256"]


def test_pair_is_accepted_only_when_both_coverages_are_strictly_above_point8():
    assert qualifies(0.81, 0.81, threshold=0.80)
    assert not qualifies(0.80, 0.95, threshold=0.80)
    assert not qualifies(0.95, 0.80, threshold=0.80)


def test_pair_metric_returns_nonzero_intersection_and_all_coverage_fields():
    c3 = np.array([[1, 1, 0], [1, 1, 0]], dtype=bool)
    other = np.array([[1, 1, 1], [1, 1, 0]], dtype=bool)

    metric = pair_metric(c3, other, c3_index=7, other_index=4)

    assert metric == {
        "c3_original_roi_index": 7,
        "other_original_roi_index": 4,
        "c3_area_pixels": 4,
        "other_area_pixels": 5,
        "intersection_pixels": 4,
        "union_pixels": 5,
        "c3_coverage": 1.0,
        "other_coverage": 0.8,
        "iou": 0.8,
    }


def test_assignment_is_one_to_one_and_breaks_exact_ties_by_c3_then_other_index():
    pairs = [
        {"c3_original_roi_index": c3, "other_original_roi_index": other, "c3_coverage": 0.9, "other_coverage": 0.9, "iou": 0.81}
        for c3 in (0, 1)
        for other in (0, 1)
    ]

    assignments = assign_pairs(pairs)

    assert [(row["c3_original_roi_index"], row["other_original_roi_index"]) for row in assignments] == [(0, 0), (1, 1)]
