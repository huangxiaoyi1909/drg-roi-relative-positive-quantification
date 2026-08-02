from dataclasses import dataclass
from statistics import median


@dataclass
class ClassificationResult:
    median: float
    mad: float
    threshold: float
    positive_flags: list[bool]


def corrected_values(raw_values, background_mean):
    return [value - background_mean for value in raw_values]


def classify(values, k):
    center = median(values)
    mad = median([abs(value - center) for value in values])
    threshold = center + k * mad
    return ClassificationResult(
        median=center,
        mad=mad,
        threshold=threshold,
        positive_flags=[value > threshold for value in values],
    )
