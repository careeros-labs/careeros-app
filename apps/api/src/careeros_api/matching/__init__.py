"""Fit: how well a job matches a profile, with reasons. Weights live in rules/weights.json."""

from careeros_api.matching.fit import FitPart, FitResult, score

__all__ = ["FitPart", "FitResult", "score"]
