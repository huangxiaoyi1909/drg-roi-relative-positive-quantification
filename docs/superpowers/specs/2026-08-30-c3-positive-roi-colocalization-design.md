# C3-positive ROI export and strict ROI colocalization

## Goal

Extend the DRG ROI workflow so that an original neuron ROI ZIP is first filtered
by its C3 relative-positivity calls, then the retained ROIs are exported with a
stable channel-based name.  A second command will compare those C3-positive
ROIs against an independently segmented ROI ZIP from another channel and call
co-innervation only when the pair has strict, reciprocal area overlap above
80%.

## Input contract

For every image, the workflow requires an exact same-directory input pair:

```text
<base>.tif[f]
<base>_rois.zip
```

The C3 positivity run supplies `per_roi_c3_relative_positivity.csv`, including
the source ROI ZIP path, ROI index, inclusion status, and C3 positive flag.
The optional second ROI set must be an exact, explicit same-directory filename
template such as:

```text
C4-<base>_rois.zip
```

The other ROI channel/template is a required command-line setting; it is never
guessed.  Missing, duplicate, unreadable, or shape-incompatible inputs produce
auditable status rows and no biological result.

## C3-positive ROI export

For each source `<base>_rois.zip`, select only the ROI entries flagged positive
in the supplied C3 result table.  Preserve ImageJ ROI byte content and order.
Write the result under a caller-selected output root while mirroring the source
folder structure:

```text
<output-root>/<relative-source-directory>/C3-<base>_positive_rois.zip
```

This channel-based convention is deliberately stable and readable.  Mirroring
the source directory prevents same-basename images in different samples from
overwriting each other.  An export manifest records each original ROI index and
its exported C3-positive ROI index.

## Strict colocalization rule

Rasterize each candidate C3-positive ROI and each other-channel ROI using the
original TIFF YX dimensions.  Do not resize, dilate, erode, or otherwise alter
ROI geometry.

For each pair calculate:

```text
intersection_pixels = |C3-positive ROI ∩ other-channel ROI|
C3_coverage          = intersection_pixels / |C3-positive ROI|
other_coverage       = intersection_pixels / |other-channel ROI|
IoU                  = intersection_pixels / |union|
```

A pair is colocalized only if both `C3_coverage > 0.80` **and**
`other_coverage > 0.80`.  The strict greater-than operation follows the user's
wording “超过 80%”; a value exactly equal to 80% is not accepted.  IoU is
exported for review but is not the calling criterion.

If duplicate segmentations yield multiple qualifying pairs, use a deterministic
one-to-one greedy assignment in descending order of: (1) the lower of the two
coverage fractions, (2) IoU, then (3) source ROI indices.  This prevents one
ROI from inflating counts through duplicate matches.

## Outputs

The colocalization command creates only new output files:

```text
colocalization_pair_metrics.csv       # all candidate pair metrics
colocalization_assignments.csv        # final one-to-one qualifying pairs
colocalization_image_summary.csv      # denominators and counts per image
colocalized_c3_positive_rois.zip      # per-image, under mirrored source folders
colocalization_review_overlay.png     # C3-positive / other / accepted outlines
colocalization_audit.csv              # missing or invalid inputs and reasons
```

The accepted C3-positive ROI ZIP uses the same mirrored-directory and
channel-based naming convention:

```text
<output-root>/<relative-source-directory>/C3-<base>_colocalized_positive_rois.zip
```

No TIFF or source ROI ZIP is modified.

## Tests and acceptance criteria

Unit tests will verify that the feature:

1. exports only selected original ROI entries while retaining the correct index
   mapping;
2. accepts reciprocal overlap strictly above 80%;
3. rejects a pair at exactly 80% and a pair meeting only one directional
   coverage threshold;
4. selects one deterministic best match from duplicate qualifying candidates;
5. does not create a biological result for missing/ambiguous other-channel ZIPs.

An integration fixture with small synthetic ImageJ ROI ZIPs will verify the
exported ZIP, metrics CSV, assignments CSV, and summary counts together.
