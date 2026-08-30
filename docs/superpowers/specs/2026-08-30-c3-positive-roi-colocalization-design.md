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
The join key is the canonical, case-normalized resolved `source_roi_zip` path,
plus the C3 result run identifier (the hash of that CSV and its
`run_metadata.json`).  ROI indices are zero-based and correspond to the order
of `.roi` entries in the original ZIP.  An ROI is selected only when both
`included_in_threshold` and `positive_relative` are true.  Missing, duplicate,
conflicting, or out-of-range result rows fail closed for that entire source
image and are recorded in the audit; no partial biological result is exported.
The optional second ROI set must be an exact, explicit same-directory filename
template such as:

```text
C4-<base>_rois.zip
```

The other ROI channel/template is a required command-line setting; it is never
guessed.  Missing, duplicate, unreadable, or shape-incompatible inputs produce
auditable status rows and no biological result.

The first validation fixture is:

```text
Stitch_A01_G001_deal.tif              # 4-channel CYX original image; C3 is measured here
Stitch_A01_G001_deal_rois.zip         # original neuron ROI set
C4-Stitch_A01_G001_deal_rois.zip      # independently segmented C4 ROI set
```

`C4-Stitch_A01_G001_deal.tif` is not a geometry input: both ZIPs are compared
on the original TIFF's shared pixel canvas.  C3 positivity is read from the
previous C3 result table using its existing threshold definition; it is never
re-thresholded during colocalization.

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
its exported C3-positive ROI index.  Entries in every exported ZIP remain in
ascending original C3 ROI index order.

## Strict colocalization rule

Read the original TIFF only to establish the raster canvas.  It must have a
single `CYX` series; the final two dimensions define the YX canvas.  A different
axis convention, Z stack, mismatched shape, unsupported composite ROI, empty
ROI, or any ROI coordinate outside the canvas fails closed for that image and
is written to the audit.  Partial clipping is never allowed, so a denominator
cannot change silently at the 80% boundary.

Rasterize standard polygon/freehand ROI coordinates onto that full YX canvas
with the pinned `skimage.draw.polygon(y_coordinates, x_coordinates, shape=YX)`
implementation.  Its inclusive boundary behavior is the workflow's canonical
pixel convention and the package version is recorded in provenance.  Do not
resize, dilate, erode, offset, or otherwise alter ROI geometry.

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

The candidate-pair metrics table contains every C3-positive/other-channel pair
with nonzero intersection; an image with no candidates gets an explicit
image-level summary/audit row and an empty metrics section.  If duplicate
segmentations yield multiple qualifying pairs, use a deterministic one-to-one
greedy assignment in descending order of: (1) the lower of the two coverage
fractions, (2) IoU, then (3) lexicographic
`(c3_original_roi_index, other_original_roi_index)`.  This prevents one ROI
from inflating counts through duplicate matches.

## Outputs

The colocalization command creates only new output files:

```text
colocalization_pair_metrics.csv       # all candidate pair metrics
colocalization_assignments.csv        # final one-to-one qualifying pairs
colocalization_manifest.csv           # accepted/exported indices and both source ZIPs
colocalization_image_summary.csv      # C3-positive total/valid/matched/unmatched;
                                       # other ROI total/valid/matched; candidate count
colocalized_c3_positive_rois.zip      # per-image, under mirrored source folders
colocalization_review_overlay.png     # C3-positive / other / accepted outlines
colocalization_audit.csv              # missing or invalid inputs and reasons
```

The accepted C3-positive ROI ZIP uses the same mirrored-directory and
channel-based naming convention:

```text
<output-root>/<relative-source-directory>/C3-<base>_colocalized_positive_rois.zip
```

`relative-source-directory` is calculated as
`source_roi_zip.parent.relative_to(canonical_input_root)`; a source outside the
canonical input root is invalid.  Each overlay is written alongside its
per-image output with an explicit other-channel label:

```text
<output-root>/<relative-source-directory>/C3-<base>_C4_colocalization_review_overlay.png
```

No TIFF or source ROI ZIP is modified.

Every invocation writes to a new timestamped output directory and refuses to
reuse an existing directory.  The provenance file records canonical source
paths, source ZIP hashes, C3 result-table/run-metadata hashes, other-ROI
template/channel, `>0.80` rule, rasterizer/library versions, and the command
configuration.  Audit rows use a stable `status` and `detail` schema.

## Tests and acceptance criteria

Unit tests will verify that the feature:

1. exports only selected original ROI entries while retaining the correct index
   mapping;
2. accepts reciprocal overlap strictly above 80%;
3. rejects a pair at exactly 80% and a pair meeting only one directional
   coverage threshold;
4. selects one deterministic best match from duplicate qualifying candidates;
5. does not create a biological result for missing/ambiguous other-channel ZIPs;
6. fails closed for conflicting C3 result rows, zero/out-of-bounds/composite
   ROIs, non-CYX TIFFs, and output-directory collisions;
7. exports coherent empty results for no-positive and no-other-ROI images;
8. preserves deterministic output order for exact score ties and records all
   required denominators/provenance.

An integration fixture with small synthetic ImageJ ROI ZIPs will verify the
exported ZIP, metrics CSV, assignments CSV, and summary counts together.
