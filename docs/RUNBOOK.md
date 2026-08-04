# DRG relative-positive quantification runbook

## Authorized test input

- Root: `H:\杨大平课题组\肠癌课题\WGA示踪实验\20251213hxy\WGA488-2`
- Fiji: `E:\software\Fiji\fiji-windows-x64.exe`
- Permission: create new output folders and copied input snapshots only. Never delete, move, overwrite, or rename source data.

## Confirmed image and ROI mapping

Example mapping:

```text
Raw multi-channel image: L1-1.tif
Cellpose ROI source:     C4-L1-1_rois.zip
Segmentation channel:    C4
WGA measurement channel: C2
```

For legacy inputs, parse `C<segmentation>-<base>_rois.zip` and find `<base>.tif` in the same folder. Ambiguous or missing pairs are status records, never guessed.

## Quantification rule

1. Measure all imported Cellpose ROIs in raw C2 values.
2. Automatically estimate per-image background as the median intensity of the lowest 10% of raw C2 pixels (`lowest10pct_median`).
3. `corrected_mean = roi_mean - background`.
4. Include ROIs where `nPixels >= minAreaPixels` (default 0).
5. Compute `threshold = median(corrected_mean) + k * MAD`, with default `k = 3` and unscaled `MAD = median(abs(x - median(x)))`.
6. Call a ROI positive only when `corrected_mean > threshold`.
7. If `MAD = 0`, record `zero_mad` and use strict `corrected_mean > median`.

## Required outputs

Create only:

```text
<root>/output_relative_positive/run_<timestamp>/
  input_snapshot/                 # copies of each matched TIFF and ROI ZIP
  per_roi.csv
  per_image_summary.csv
  overlays_and_positive_rois/
```

`per_roi.csv` includes source/snapshot paths, ROI identity, raw mean, background, corrected mean, area, threshold, status, and positive call. `per_image_summary.csv` includes matching/status data, counts, fraction positive, background method/value, median, MAD, threshold, and parameters.

## Implementation status

- Complete: robust-statistics Python reference and six unit tests.
- Complete: Fiji macro run directory, recursive legacy pairing, status rows, and safe input snapshot creation.
- Pending: C2 measurement, automatic background calculation, classification, CSV row export, positive ROI ZIP, flattened overlay, and Fiji execution on the test root.

