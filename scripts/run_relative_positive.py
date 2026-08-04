"""Unattended relative-positive quantification for TIFF + ImageJ ROI ZIP pairs."""
from __future__ import annotations

import argparse
import csv
import shutil
import zipfile
from datetime import datetime
from pathlib import Path

import numpy as np
import tifffile
from roifile import roiread
from skimage.draw import polygon
from skimage.segmentation import find_boundaries


def target_plane(path: Path, channel: int) -> np.ndarray:
    with tifffile.TiffFile(path) as tif:
        series = tif.series[0]
        data = tif.asarray()
        if series.axes != "CYX":
            raise ValueError(f"unsupported_axes:{series.axes}")
    if channel < 1 or channel > data.shape[0]:
        raise ValueError(f"target_channel_unavailable:{data.shape[0]}")
    return data[channel - 1]


def roi_mask(roi, shape: tuple[int, int]) -> np.ndarray:
    coordinates = roi.coordinates()
    if coordinates is None or len(coordinates) < 3:
        raise ValueError("unsupported_roi")
    mask = np.zeros(shape, dtype=bool)
    rr, cc = polygon(coordinates[:, 1], coordinates[:, 0], shape=shape)
    mask[rr, cc] = True
    return mask


def median_mad(values: np.ndarray) -> tuple[float, float]:
    center = float(np.median(values))
    return center, float(np.median(np.abs(values - center)))


def copy_positive_entries(source_zip: Path, output_zip: Path, positive: list[int]) -> None:
    with zipfile.ZipFile(source_zip) as source, zipfile.ZipFile(output_zip, "w", zipfile.ZIP_DEFLATED) as target:
        names = [n for n in source.namelist() if n.lower().endswith(".roi")]
        for index in positive:
            target.writestr(names[index], source.read(names[index]))


def process_pair(raw_path: Path, roi_path: Path, out: Path, args, roi_writer, summary_writer) -> None:
    image_name = raw_path.stem
    try:
        image = target_plane(raw_path, args.target_channel)
        background = float(np.median(np.partition(image.ravel(), max(0, int(image.size * 0.1) - 1))[:max(1, int(image.size * 0.1))]))
        rois = roiread(roi_path)
        records, accepted = [], []
        for index, roi in enumerate(rois):
            mask = roi_mask(roi, image.shape)
            area = int(mask.sum())
            raw_mean = float(image[mask].mean()) if area else float("nan")
            corrected = raw_mean - background
            included = area >= args.min_area_pixels
            record = dict(index=index, name=str(getattr(roi, "name", "")), area=area, raw=raw_mean, corrected=corrected, included=included)
            records.append(record)
            if included:
                accepted.append(corrected)
        if not accepted:
            status, center, mad, threshold = "no_accepted_rois", "", "", ""
        else:
            center, mad = median_mad(np.asarray(accepted))
            threshold = center + args.k * mad
            status = "zero_mad" if mad == 0 else "ok"
        positive = []
        for record in records:
            is_positive = bool(record["included"] and accepted and record["corrected"] > threshold)
            if is_positive:
                positive.append(record["index"])
            roi_writer.writerow([image_name, status, roi_path.name, str(raw_path), record["index"], record["name"], record["area"], record["raw"], "lowest10pct_median", background, record["corrected"], int(record["included"]), "" if record["included"] else "below_min_area", threshold, int(is_positive)])
        artifact_dir = out / "overlays_and_positive_rois"
        if positive:
            copy_positive_entries(roi_path, artifact_dir / f"{image_name}_positive_rois.zip", positive)
        labels = np.zeros(image.shape, dtype=bool)
        for index in positive:
            labels |= roi_mask(rois[index], image.shape)
        base = image.astype(np.float32)
        base = ((base - base.min()) / max(1, base.max() - base.min()) * 255).astype(np.uint8)
        overlay = np.stack([base, base, base], axis=-1)
        overlay[find_boundaries(labels), :] = [0, 255, 255]
        tifffile.imwrite(artifact_dir / f"{image_name}_positive_overlay.tif", overlay)
        summary_writer.writerow([image_name, status, roi_path.name, str(raw_path), args.target_channel, args.segmentation_channel, args.k, args.min_area_pixels, "lowest10pct_median", background, len(records), len(accepted), center, mad, threshold, len(positive), ""])
    except Exception as exc:
        summary_writer.writerow([image_name, "error", roi_path.name, str(raw_path), args.target_channel, args.segmentation_channel, args.k, args.min_area_pixels, "lowest10pct_median", "", 0, 0, "", "", "", 0, repr(exc)])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--target-channel", type=int, default=2)
    parser.add_argument("--segmentation-channel", type=int, default=4)
    parser.add_argument("--k", type=float, default=3)
    parser.add_argument("--min-area-pixels", type=int, default=0)
    args = parser.parse_args()
    out = args.root / "output_relative_positive" / f"run_{datetime.now():%Y%m%d_%H%M%S}"
    snapshot, artifacts = out / "input_snapshot", out / "overlays_and_positive_rois"
    snapshot.mkdir(parents=True); artifacts.mkdir()
    with (out / "per_roi.csv").open("w", newline="", encoding="utf-8-sig") as roi_file, (out / "per_image_summary.csv").open("w", newline="", encoding="utf-8-sig") as summary_file:
        roi_writer, summary_writer = csv.writer(roi_file), csv.writer(summary_file)
        roi_writer.writerow(["image_name","status","roi_zip","source_tiff","roi_index","roi_name","area_pixels","raw_mean","background_method","background_mean","corrected_mean","included_in_threshold","exclusion_reason","image_threshold","positive"])
        summary_writer.writerow(["image_name","status","roi_zip","source_tiff","target_channel","segmentation_channel","k","min_area_pixels","background_method","background_mean","roi_count","accepted_roi_count","median_corrected_mean","mad_unscaled","image_threshold","positive_roi_count","detail"])
        prefix = f"C{args.segmentation_channel}-"
        for roi_path in args.root.rglob(f"{prefix}*_rois.zip"):
            if "output_relative_positive" in roi_path.parts:
                continue
            base = roi_path.name[len(prefix):-len("_rois.zip")]
            raw_path = next((p for p in (roi_path.parent / f"{base}.tif", roi_path.parent / f"{base}.tiff") if p.exists()), None)
            if raw_path is None:
                summary_writer.writerow([base,"missing_tiff",roi_path.name,"",args.target_channel,args.segmentation_channel,args.k,args.min_area_pixels,"lowest10pct_median","",0,0,"","","",0,""])
                continue
            rel = raw_path.parent.relative_to(args.root); target_dir = snapshot / rel; target_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(raw_path, target_dir / raw_path.name); shutil.copy2(roi_path, target_dir / roi_path.name)
            process_pair(raw_path, roi_path, out, args, roi_writer, summary_writer)
    print(out)


if __name__ == "__main__":
    main()
