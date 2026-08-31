---
name: drg-roi-positive-quantification
description: Use when quantifying DRG fluorescence positivity from multichannel TIFF images plus Cellpose or ImageJ ROI ZIP files; when comparing T/L/S segments; when selecting C2/C3 measurement channels; or when C3 and C4 ROI masks, batch effects, robust thresholds, overlays, and reproducible CSV/figure outputs need handling.
---

# DRG ROI Positive Quantification

Use the Python workflow in the project repository. Preserve source TIFF and
ROI ZIP files; write timestamped output directories only.

## Configure before running

Record the batch root, target channel, ROI/mask channel, acquisition batch,
`k` (default 3), minimum ROI area, biological unit, and whether a shared
negative reference exists. Require exact TIFF–ROI pairs; write missing or
ambiguous pairs as status rows, never guessed matches. Keep C3 and C4 masks
separate unless a biological rationale prespecifies otherwise.

## Quantify C3 positivity

Measure every ROI in the pre-specified raw target channel. Calculate background
as the median of the lowest 10% target-channel pixels, then
`corrected_mean = roi_mean - background`. For between-segment comparisons in
one batch/mask definition, define positives by pooled
`median(corrected_mean) + k × unscaled MAD`, with strict `>`; image-level
thresholds are QC only. Without a negative reference, report relative,
batch-specific positivity and do not transfer raw cutoffs across batches.

Export per-ROI and per-image tables, threshold definition, status/exclusion
records, positive ROI ZIPs, review overlays, and image-level segment summaries.
Use image dots with descriptive mean ± SEM; use animal-level aggregation or a
hierarchical model for inference.

## Strict ROI-to-ROI colocalization

Use `scripts/roi_colocalization.py` only after a completed C3
relative-positivity run. It reads the existing C3 table; it does not calculate
a new C3 threshold.

1. Select only entries where both `included_in_threshold` and
   `positive_relative` are true. Join using canonical `source_roi_zip` and the
   zero-based original ROI index. Missing, duplicate, conflicting, or
   out-of-range rows fail closed for that image.
2. Export retained entries in original ROI order as
   `C3-<base>_positive_rois.zip`, under a new timestamped run that mirrors the
   source path relative to the declared input root. Do not flatten paths or
   reuse a run.
3. Require an explicit same-directory other-ROI template, e.g.
   `C4-<base>_rois.zip`; never infer it from a TIFF name or use an exported
   channel plane as geometry.
4. Rasterize both ROI sets on the original CYX TIFF canvas without resizing,
   dilation, erosion, or clipping. Call co-innervation only if both
   `intersection / C3-positive ROI area > 0.80` and
   `intersection / other ROI area > 0.80`; exactly 80% is negative. IoU is an
   audit metric, not the calling rule.
5. Enforce one-to-one matches: sort qualifying pairs by lower coverage, then
   IoU, then `(C3 original index, other original index)` and never count a
   shared other-channel ROI twice.

Export all nonzero pair metrics, final assignments, index manifest, image
summary, audit, C3-positive and colocalized C3-positive ROI ZIPs, and an
overlay (red C3-positive, green other ROI, yellow accepted pair).
