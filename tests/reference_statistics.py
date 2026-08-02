from dataclasses import dataclass
from statistics import median


@dataclass
class ClassificationResult:
    median: float | None
    mad: float | None
    threshold: float | None
    positive_flags: list[bool]
    included_flags: list[bool]
    exclusion_reasons: list[str]
    status: str


def corrected_values(raw_values, background_mean):
    return [value - background_mean for value in raw_values]


def classify(values, k, areas=None, min_area_pixels=0):
    if areas is None:
        included_flags = [True] * len(values)
    else:
        included_flags = [area >= min_area_pixels for area in areas]
    exclusion_reasons = ["" if included else "below_min_area" for included in included_flags]
    accepted_values = [value for value, included in zip(values, included_flags) if included]

    if not accepted_values:
        return ClassificationResult(
            median=None,
            mad=None,
            threshold=None,
            positive_flags=[False] * len(values),
            included_flags=included_flags,
            exclusion_reasons=exclusion_reasons,
            status="no_accepted_rois",
        )

    center = median(accepted_values)
    mad = median([abs(value - center) for value in accepted_values])
    threshold = center + k * mad
    return ClassificationResult(
        median=center,
        mad=mad,
        threshold=threshold,
        positive_flags=[included and value > threshold for value, included in zip(values, included_flags)],
        included_flags=included_flags,
        exclusion_reasons=exclusion_reasons,
        status="zero_mad" if mad == 0 else "ok",
    )
