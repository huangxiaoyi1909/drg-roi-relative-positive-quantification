# DRG ROI relative-positive quantification: design

## Goal

Provide a reproducible Fiji/ImageJ workflow for estimating the proportion of relatively high-signal DRG cells from Cellpose-generated ROI Manager ZIP files. It is designed for datasets acquired across non-identical staining and imaging batches, so it reports within-image relative positivity rather than an absolute, cross-batch biological positivity call.

## Scope: version 1

The workflow accepts a root folder where each multi-channel TIFF is paired with a Cellpose ROI ZIP using the convention:

```text
L1-1.tif
C4-L1-1_rois.zip
```

The ROI ZIP prefix identifies the segmentation channel (`C4-` in this example); it is not the channel used for positivity measurement. The user supplies one target-channel number before the batch begins (for example, `2` for WGA in C2). V1 accepts single-plane images and multi-channel images with exactly one Z slice and one time point. It must reject images with more than one Z slice or time point rather than silently choosing a plane or projection. For each matched pair, the macro asks the user to draw one cell-free background region on the target channel. It then measures every imported Cellpose ROI and applies one identical decision rule:

```text
corrected_mean = roi_mean - image_background_mean
positive_threshold = median(corrected_mean across ROIs) + k * MAD(corrected_mean across ROIs)
positive = corrected_mean > positive_threshold
```

`MAD` is the unscaled `median(abs(corrected_mean - median(corrected_mean)))`. The default is `k = 3`; the user may change it before the batch begins. Median and MAD are selected instead of mean-based thresholds because a small number of very bright cells has much less influence on them. If `MAD = 0`, the macro records `zero_mad` and applies a strict `corrected_mean > median` call; this edge case must be reviewed manually because it may classify many cells as positive.

## Inputs and constraints

- Input images: `.tif` or `.tiff`, including multi-channel TIFF hyperstacks.
- ROI input: ImageJ ROI Manager ZIP files exported from Cellpose. V1 does not read Cellpose outline text files.
- Pairing: recursively scan subdirectories. For `sample.tif`, locate a ZIP in the same directory matching `C<segmentationChannel>-sample_rois.zip`; the segmentation-channel number is a run parameter. The default ZIP suffix is `_rois.zip`.
- Quantification image: raw target-channel pixel values only. The macro uses Fiji's `getRawStatistics` for ROI/background mean values and `nPixels` for the `area >= minAreaPixels` filter, so image calibration cannot change either quantity. It must not apply contrast normalization, LUT changes, blur, thresholding, or other signal-changing operations before measurement.
- Background: one manually drawn, cell-free area per image. Its raw mean is subtracted from every ROI measurement in that image. The macro accepts only an area selection, rejects point/line/empty selections, and measures it directly without adding it to ROI Manager.
- Area filter: `area >= minAreaPixels` using pixel squared, regardless of image calibration. The default minimum is `0` so every Cellpose ROI is accepted. Excluded ROIs remain in `per_roi.csv` with `included_in_threshold=0`, `positive=0`, and `exclusion_reason=below_min_area`; they do not affect median, MAD, threshold, numerator, or denominator.

## Processing flow

1. The user chooses the analysis folder and enters target channel, ROI suffix, `k`, and a minimum accepted ROI area.
2. The macro scans top-level TIFF files, skips generated outputs, and finds their corresponding ROI ZIPs.
3. It opens an image, isolates the requested channel without modifying its values, imports the matching ROI ZIP, and rejects invalid/empty ROI sets with an explicit status.
4. The user draws a background ROI and confirms it. The macro measures its mean intensity.
5. The macro measures area and mean intensity for every cell ROI, derives background-corrected means, median, MAD, threshold, and positive calls.
6. The macro saves output records, a ZIP containing only positive ROIs, and a flattened RGB review TIFF containing positive ROI outlines for review. The raw target-channel image is never overwritten.
7. Image windows, Results, and ROI Manager are reset before the next pair.

## Outputs

All outputs are written beneath `output_relative_positive/` inside the selected folder. Source TIFF and ROI ZIP files are never overwritten.

- `per_roi.csv`: image name, ROI index/name, area, raw ROI mean, background mean, corrected mean, inclusion flag/exclusion reason, image threshold, and positive flag.
- `per_image_summary.csv`: image name, status, ROI count, accepted ROI count, positive count, positive fraction, background mean, corrected median, MAD, threshold, and parameters.
- `<sample>_positive_rois.zip`: only retained positive ROIs; for a zero-positive image it is deterministically omitted and the summary records `positive_roi_zip_not_created`.
- `<sample>_positive_overlay.tif`: target-channel review image with positive ROI outlines.

At the start of every run the macro creates a timestamped subfolder under `output_relative_positive/`. It creates each CSV once with a header and appends one properly CSV-quoted row per result; it never appends to CSVs from a previous run. Status values include `ok`, `missing_roi_zip`, `empty_roi_zip`, `unsupported_zt_dimensions`, `missing_channel`, `invalid_background_roi`, `no_accepted_rois`, and `zero_mad`.

## Interpretation and QC

The positive fraction is a within-image relative-high-signal measurement. It must not be presented as an absolute staining-positive fraction across non-standardized batches. Results should be summarized by animal (not pooled ROI) and accompanied by a continuous image/animal-level signal summary such as corrected median intensity. Users should inspect saved overlays, especially cells near the threshold.

## Repository layout

```text
macros/       Fiji macro entry point
docs/         protocol, parameters, limitations, and naming rules
examples/     non-image example input/output tables only
tests/        macro-independent tests for robust-statistic expectations
```

## Error handling

The macro records a status row rather than silently skipping failures. It validates the requested channel, supported Z/T dimensions, paired ROI ZIP, non-empty imported ROI set, manually drawn background selection, and nonzero accepted ROI count. It keeps all ROI-level measurements even when no cell is classified positive.

## Testing strategy

Core statistic behavior is specified with small synthetic inputs: background subtraction, median calculation, MAD calculation, strict greater-than threshold behavior, and empty/invalid input handling. A representative TIFF/ROI pair will also be processed manually in Fiji before full experimental use.
