# DRG ROI relative-positive quantification

Reproducible batch quantification of a target fluorescence channel in Cellpose/ImageJ ROI sets. The workflow pairs a raw multi-channel TIFF such as `L1-1.tif` with a segmentation ROI ZIP such as `C4-L1-1_rois.zip`, measures raw target-channel signal for every ROI, and exports auditable cell- and image-level results.

## What it does

- Recursively discovers legacy pairs named `C<segmentation channel>-<image>_rois.zip` and `<image>.tif`.
- Makes a read-only input snapshot before analysis; source images and ROI ZIPs are not changed.
- Quantifies a selected target channel (C2 by default).
- Estimates background as the median of the lowest 10% of raw target-channel pixels.
- Supports two complementary analyses:
  - image-relative high-signal calls: image median + `k × MAD`;
  - fixed global calls: pooled median + `k × MAD` across a completed run.
- Saves ROI-level CSV, image-level CSV, positive ROI ZIPs, review overlays, and publication-ready segment summaries.

## Quick start

Create a Python environment with the dependencies:

```bash
python -m pip install -r requirements.txt
```

Run a batch. The root path must contain raw TIFFs and C4 ROI ZIPs in the same directories:

```bash
python scripts/run_relative_positive.py <root-folder> \
  --target-channel 2 --segmentation-channel 4 --k 3
```

Then create a fixed-threshold reanalysis and segment figures:

```bash
python scripts/reanalyze_global_threshold.py <root-folder>/output_relative_positive/run_<timestamp>
```

## Strict C3-positive ROI colocalization

Use this second step after a completed C3 relative-positivity run. It never
recalculates C3 thresholds: it reads the existing
`per_roi_c3_relative_positivity.csv` and adjacent `run_metadata.json`, keeps
only rows with both `included_in_threshold=true` and
`positive_relative=true`, and exports a readable per-image ZIP named:

```text
C3-<base>_positive_rois.zip
```

To test whether those C3-positive ROIs colocalize with another independently
segmented ROI set, place that ROI ZIP alongside the original image using an
explicit template, for example `C4-<base>_rois.zip`. Run:

```bash
python scripts/roi_colocalization.py <input-root> <c3-run>/per_roi_c3_relative_positivity.csv \
  --other-roi-template "C4-{base}_rois.zip" \
  --other-channel C4 \
  --output-root <new-output-parent>
```

A C3-positive ROI and an other-channel ROI are called colocalized only when
both directional coverages are strictly greater than 80%:

```text
intersection / C3-positive ROI area > 0.80
intersection / other-channel ROI area > 0.80
```

Pairs exactly at 80% are rejected. Qualifying pairs are assigned one-to-one,
ranked by their weaker coverage, then IoU, then ROI indices. The workflow does
not resize or morphologically alter ROIs; invalid geometry, missing files, and
ambiguous TIFFs are reported in the audit instead of being guessed.

Each timestamped output run includes per-image mirrored folders containing:

```text
C3-<base>_positive_rois.zip
C3-<base>_colocalized_positive_rois.zip
C3-<base>_C4_colocalization_review_overlay.png
```

The run root also contains all nonzero pair metrics, final assignments, image
summaries, source/export index manifest, audit, and provenance hashes.

## Interpretation

Do not use a separately calculated threshold for every image to test whether anatomical segments differ in overall expression: that procedure can compress real between-segment changes. For segment comparisons, use the global-threshold reanalysis together with continuous image/animal-level corrected intensity. Treat the animal, not individual ROIs, as the biological replicate.

Raw intensity thresholds are only comparable within an acquisition/staining batch. Analyze independently acquired batches separately unless an appropriate calibration reference is available.

## Fiji macro

`macros/drg_relative_positive_batch.ijm` provides the matching ImageJ/Fiji workflow. Some Fiji installations have issues with non-interactive launcher mode; `scripts/run_relative_positive.py` is the unattended reference implementation and is used for batch execution.

## Output layout

```text
output_relative_positive/run_<timestamp>/
  input_snapshot/
  per_roi.csv
  per_image_summary.csv
  overlays_and_positive_rois/
  global_threshold_reanalysis/
```

No source TIFF, ROI ZIP, or raw microscope data is written to or overwritten.
