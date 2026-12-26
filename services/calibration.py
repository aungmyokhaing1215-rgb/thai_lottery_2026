"""Prior-only temperature calibration and entropy helpers."""

import math
from typing import List, Sequence

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.special import logsumexp


def fit_temperature(
    score_rows: Sequence[Sequence[float]],
    actual_codes: Sequence[int],
    min_scale: float = 0.05,
    max_scale: float = 50.0,
) -> float:
    """Fit a temperature minimizing NLL on supplied out-of-sample score rows."""
    if not score_rows or len(score_rows) != len(actual_codes):
        return 1.0
    if len(score_rows) < 2:
        return 1.0
    scores = np.asarray(score_rows, dtype=float)
    labels = np.asarray(actual_codes, dtype=int)
    if scores.ndim != 2 or scores.shape[1] == 0:
        return 1.0
    if labels.min() < 0 or labels.max() >= scores.shape[1]:
        return 1.0
    row_indices = np.arange(scores.shape[0])

    def objective(log_scale: float) -> float:
        scale = math.exp(log_scale)
        scaled = scores / scale
        losses = logsumexp(scaled, axis=1) - scaled[row_indices, labels]
        return float(np.mean(losses))

    result = minimize_scalar(
        objective,
        bounds=(math.log(min_scale), math.log(max_scale)),
        method="bounded",
        options={"xatol": 1e-4},
    )
    if not result.success or not math.isfinite(result.fun):
        return 1.0
    return round(float(math.exp(result.x)), 4)


def distribution_entropy(probabilities: Sequence[float]) -> float:
    """Shannon entropy in nats for a probability vector."""
    total = 0.0
    for probability in probabilities:
        if probability > 0.0:
            total -= probability * math.log(probability)
    return float(total)


def uniform_top_k_mass(top_k: int, code_count: int = 1000) -> float:
    return top_k / code_count
