/*
DRG relative-positive batch macro -- setup, pairing, and input snapshot only.

Expected pairing (same directory):
    L1-1.tif  <->  C4-L1-1_rois.zip
where C4 identifies the Cellpose segmentation channel, not the target channel
whose signal will later be quantified.  With segmentationChannel=4, this macro
removes the C4- prefix and _rois.zip suffix to obtain the raw-image base name.

Pairing acceptance cases:
    C4-L1-1_rois.zip + L1-1.tif   -> matched
    C4-L1-1_rois.zip + L1-1.tiff  -> matched
    C4-L1-1_rois.zip + no raw TIFF -> missing_tiff
    more than one matching TIFF or ROI ZIP -> ambiguous_* (not copied)

Files called C<number>-*.tif/.tiff are treated as single-channel exports and
are never used as raw multi-channel inputs.  Files/directories containing map,
thumb, preview, or output_relative_positive are skipped.

Manual acceptance checklist for this setup stage:
  1. Choose a root folder and set target channel, segmentation channel, ROI ZIP
     suffix, k, and minimum pixel area.
  2. Confirm that only output_relative_positive/run_<timestamp>/ is created
     beneath the selected root; source TIFFs and ROI ZIPs stay unchanged.
  3. Confirm that header-only CSV files exist before pairing starts.
  4. Confirm that matched TIFF/ZIP pairs are copied into input_snapshot/ with
     their source-relative directory layout preserved.
  5. Confirm missing and ambiguous pairs receive manifest and summary status
     rows.  Measurement/classification is intentionally deferred.
*/

macro "DRG Relative Positive - Batch Setup and Snapshot" {
    root = getDirectory("Select root folder containing TIFF images and Cellpose ROI ZIPs");
    if (root == "") exit("No root folder was selected.");
    root = ensureTrailingSeparator(root);

    Dialog.create("Relative-positive batch parameters");
    Dialog.addNumber("Target channel (measurement; used later):", 2, 0);
    Dialog.addNumber("Segmentation channel (ROI ZIP C# prefix):", 4, 0);
    Dialog.addString("ROI ZIP suffix:", "_rois.zip", 20);
    Dialog.addNumber("k (median + k * MAD; used later):", 3, 2);
    Dialog.addNumber("Minimum ROI area in pixels (used later):", 0, 0);
    Dialog.show();

    targetChannel = Dialog.getNumber();
    segmentationChannel = Dialog.getNumber();
    roiSuffix = Dialog.getString();
    k = Dialog.getNumber();
    minAreaPixels = Dialog.getNumber();

    if (targetChannel < 1 || floor(targetChannel) != targetChannel)
        exit("Target channel must be a positive whole number.");
    if (segmentationChannel < 1 || floor(segmentationChannel) != segmentationChannel)
        exit("Segmentation channel must be a positive whole number.");
    if (roiSuffix == "") exit("ROI ZIP suffix cannot be empty.");
    if (k < 0) exit("k must be zero or greater.");
    if (minAreaPixels < 0) exit("Minimum ROI area must be zero or greater.");

    outputRoot = root + "output_relative_positive/";
    File.makeDirectory(outputRoot);
    timestamp = "" + getTime();
    runFolder = outputRoot + "run_" + timestamp + "/";
    while (File.exists(runFolder)) {
        timestamp = "" + getTime() + "_" + random();
        runFolder = outputRoot + "run_" + timestamp + "/";
    }
    File.makeDirectory(runFolder);
    snapshotRoot = runFolder + "input_snapshot/";
    File.makeDirectory(snapshotRoot);

    summaryCsv = runFolder + "per_image_summary.csv";
    perRoiCsv = runFolder + "per_roi.csv";
    manifestCsv = runFolder + "pairing_manifest.csv";
    File.saveString("image_name,status,roi_zip,source_tiff,snapshot_tiff,snapshot_roi_zip,target_channel,segmentation_channel,k,min_area_pixels\n", summaryCsv);
    File.saveString("image_name,roi_index,roi_name,area_pixels,raw_mean,background_mean,corrected_mean,included_in_threshold,exclusion_reason,image_threshold,positive\n", perRoiCsv);
    File.saveString("status,source_folder,roi_zip,raw_base,source_tiff,snapshot_roi_zip,snapshot_tiff,detail\n", manifestCsv);

    // Results and ROI Manager are reset for every candidate by resetState().
    // This phase does not open images or import ROIs, so source pixels stay untouched.
    roiPrefix = "C" + segmentationChannel + "-";
    scanFolderForPairs(root, snapshotRoot, roiPrefix, roiSuffix, targetChannel,
        segmentationChannel, k, minAreaPixels, summaryCsv, manifestCsv);

    resetState();
    print("Relative-positive setup complete. Snapshot and CSV files: " + runFolder);
}

function scanFolderForPairs(sourceFolder, snapshotFolder, roiPrefix, roiSuffix,
    targetChannel, segmentationChannel, k, minAreaPixels, summaryCsv, manifestCsv) {
    sourceFolder = ensureTrailingSeparator(sourceFolder);
    snapshotFolder = ensureTrailingSeparator(snapshotFolder);
    entries = getFileList(sourceFolder);

    // Create child snapshot folders while descending, preserving paths relative to root.
    for (i = 0; i < entries.length; i++) {
        entry = entries[i];
        sourcePath = sourceFolder + entry;
        if (!File.isDirectory(sourcePath)) continue;
        if (shouldSkipName(entry)) continue;
        childSnapshot = snapshotFolder + entry;
        File.makeDirectory(childSnapshot);
        scanFolderForPairs(sourcePath, childSnapshot, roiPrefix, roiSuffix,
            targetChannel, segmentationChannel, k, minAreaPixels, summaryCsv, manifestCsv);
    }

    for (i = 0; i < entries.length; i++) {
        roiName = entries[i];
        sourceRoiPath = sourceFolder + roiName;
        if (File.isDirectory(sourceRoiPath)) continue;
        if (shouldSkipName(roiName)) continue;
        if (!isExpectedRoiZip(roiName, roiPrefix, roiSuffix)) continue;

        resetState();
        rawBase = stripRoiNaming(roiName, roiPrefix, roiSuffix);
        roiMatches = countMatchingRoiZips(entries, rawBase, roiPrefix, roiSuffix);
        tiffInfo = findRawTiff(entries, sourceFolder, rawBase);
        tiffCount = tiffInfo[0];
        sourceTiffPath = tiffInfo[1];

        if (roiMatches != 1) {
            appendManifest(manifestCsv, "ambiguous_roi_zip", sourceFolder, roiName, rawBase,
                "", "", "", "multiple ROI ZIP files map to the same raw base");
            appendSummary(summaryCsv, rawBase, "ambiguous_roi_zip", roiName, "", "", "",
                targetChannel, segmentationChannel, k, minAreaPixels);
        } else if (tiffCount == 0) {
            appendManifest(manifestCsv, "missing_tiff", sourceFolder, roiName, rawBase,
                "", "", "", "no matching multi-channel TIFF was found");
            appendSummary(summaryCsv, rawBase, "missing_tiff", roiName, "", "", "",
                targetChannel, segmentationChannel, k, minAreaPixels);
        } else if (tiffCount > 1) {
            appendManifest(manifestCsv, "ambiguous_tiff", sourceFolder, roiName, rawBase,
                "", "", "", "more than one matching TIFF was found");
            appendSummary(summaryCsv, rawBase, "ambiguous_tiff", roiName, "", "", "",
                targetChannel, segmentationChannel, k, minAreaPixels);
        } else {
            snapshotRoiPath = snapshotFolder + roiName;
            snapshotTiffPath = snapshotFolder + File.getName(sourceTiffPath);
            roiCopied = File.copy(sourceRoiPath, snapshotRoiPath);
            tiffCopied = File.copy(sourceTiffPath, snapshotTiffPath);
            if (roiCopied && tiffCopied) {
                appendManifest(manifestCsv, "matched", sourceFolder, roiName, rawBase,
                    sourceTiffPath, snapshotRoiPath, snapshotTiffPath, "snapshot created");
                appendSummary(summaryCsv, rawBase, "matched_snapshot_pending", roiName,
                    sourceTiffPath, snapshotTiffPath, snapshotRoiPath,
                    targetChannel, segmentationChannel, k, minAreaPixels);
            } else {
                appendManifest(manifestCsv, "snapshot_copy_failed", sourceFolder, roiName, rawBase,
                    sourceTiffPath, snapshotRoiPath, snapshotTiffPath,
                    "one or both source files could not be copied");
                appendSummary(summaryCsv, rawBase, "snapshot_copy_failed", roiName,
                    sourceTiffPath, snapshotTiffPath, snapshotRoiPath,
                    targetChannel, segmentationChannel, k, minAreaPixels);
            }
        }
        resetState();
    }

    // Preserve the original TIFF-driven missing-ROI status as well. Matched
    // TIFFs were already handled by their ROI ZIP above; only unpaired TIFFs
    // need an additional manifest/summary record here.
    for (i = 0; i < entries.length; i++) {
        tiffName = entries[i];
        tiffPath = sourceFolder + tiffName;
        if (File.isDirectory(tiffPath)) continue;
        if (shouldSkipName(tiffName)) continue;
        lowerTiffName = toLowerCase(tiffName);
        if (!(endsWith(lowerTiffName, ".tif") || endsWith(lowerTiffName, ".tiff"))) continue;
        if (isSingleChannelExport(tiffName)) continue;
        tiffBase = stripExtension(tiffName);
        matchingRois = countMatchingRoiZips(entries, tiffBase, roiPrefix, roiSuffix);
        if (matchingRois == 0) {
            appendManifest(manifestCsv, "missing_roi_zip", sourceFolder, "", tiffBase,
                tiffPath, "", "", "no expected Cellpose ROI ZIP was found");
            appendSummary(summaryCsv, tiffBase, "missing_roi_zip", "", tiffPath, "", "",
                targetChannel, segmentationChannel, k, minAreaPixels);
        }
        resetState();
    }
}

function isExpectedRoiZip(name, roiPrefix, roiSuffix) {
    lowerName = toLowerCase(name);
    lowerPrefix = toLowerCase(roiPrefix);
    lowerSuffix = toLowerCase(roiSuffix);
    if (!startsWithText(lowerName, lowerPrefix)) return false;
    if (!endsWith(lowerName, lowerSuffix)) return false;
    return lengthOf(name) > lengthOf(roiPrefix) + lengthOf(roiSuffix);
}

function stripRoiNaming(roiName, roiPrefix, roiSuffix) {
    return substring(roiName, lengthOf(roiPrefix), lengthOf(roiName) - lengthOf(roiSuffix));
}

function countMatchingRoiZips(entries, rawBase, roiPrefix, roiSuffix) {
    count = 0;
    for (j = 0; j < entries.length; j++) {
        if (isExpectedRoiZip(entries[j], roiPrefix, roiSuffix)) {
            if (toLowerCase(stripRoiNaming(entries[j], roiPrefix, roiSuffix)) == toLowerCase(rawBase))
                count++;
        }
    }
    return count;
}

// Returns [number of eligible exact-base TIFFs, full path when exactly one].
function findRawTiff(entries, folder, rawBase) {
    count = 0;
    foundPath = "";
    lowerBase = toLowerCase(rawBase);
    for (j = 0; j < entries.length; j++) {
        candidate = entries[j];
        candidatePath = folder + candidate;
        if (File.isDirectory(candidatePath)) continue;
        if (shouldSkipName(candidate)) continue;
        lowerCandidate = toLowerCase(candidate);
        if (!(endsWith(lowerCandidate, ".tif") || endsWith(lowerCandidate, ".tiff"))) continue;
        if (isSingleChannelExport(candidate)) continue;
        if (toLowerCase(stripExtension(candidate)) == lowerBase) {
            count++;
            foundPath = candidatePath;
        }
    }
    return newArray(count, foundPath);
}

function isSingleChannelExport(name) {
    lowerName = toLowerCase(name);
    return matches(lowerName, "^c[0-9]+-.*\\.(tif|tiff)$");
}

function shouldSkipName(name) {
    lowerName = toLowerCase(name);
    return indexOf(lowerName, "output_relative_positive") != -1 ||
        indexOf(lowerName, "map") != -1 || indexOf(lowerName, "thumb") != -1 ||
        indexOf(lowerName, "preview") != -1;
}

function startsWithText(text, prefix) {
    if (lengthOf(text) < lengthOf(prefix)) return false;
    return substring(text, 0, lengthOf(prefix)) == prefix;
}

function stripExtension(name) {
    dot = lastIndexOf(name, ".");
    if (dot == -1) return name;
    return substring(name, 0, dot);
}

function ensureTrailingSeparator(path) {
    if (endsWith(path, "/") || endsWith(path, "\\")) return path;
    return path + "/";
}

function resetState() {
    run("Clear Results");
    run("ROI Manager...");
    roiManager("Reset");
}

function appendSummary(path, imageName, status, roiZip, sourceTiff, snapshotTiff,
    snapshotRoiZip, targetChannel, segmentationChannel, k, minAreaPixels) {
    row = csv(imageName) + "," + csv(status) + "," + csv(roiZip) + "," +
        csv(sourceTiff) + "," + csv(snapshotTiff) + "," + csv(snapshotRoiZip) + "," +
        targetChannel + "," + segmentationChannel + "," + k + "," + minAreaPixels + "\n";
    File.append(row, path);
}

function appendManifest(path, status, sourceFolder, roiZip, rawBase, sourceTiff,
    snapshotRoiZip, snapshotTiff, detail) {
    row = csv(status) + "," + csv(sourceFolder) + "," + csv(roiZip) + "," +
        csv(rawBase) + "," + csv(sourceTiff) + "," + csv(snapshotRoiZip) + "," +
        csv(snapshotTiff) + "," + csv(detail) + "\n";
    File.append(row, path);
}

function csv(value) {
    value = replace(value, "\"", "\"\"");
    return "\"" + value + "\"";
}
