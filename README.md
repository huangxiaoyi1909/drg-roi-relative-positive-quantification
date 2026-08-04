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
