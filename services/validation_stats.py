"""Exploratory block-bootstrap, sign-flip and drift-stability diagnostics."""

import math
import random
from typing import Any, Dict, List, Optional, Sequence, Tuple


MODEL_RANK_ATTRS = {
    "heuristic": "heuristic_rank",
    "statistical_ml": "ml_rank",
    "logistic_ml": "logistic_rank",
    "random_forest": "random_forest_rank",
    "xgboost": "xgboost_rank",
    "catboost": "catboost_rank",
}

DRIFT_FIELD_PREFIXES = {
    "heuristic": "heuristic",
    "statistical_ml": "ml",
    "logistic_ml": "logistic",
    "random_forest": "random_forest",
    "xgboost": "xgboost",
    "catboost": "catboost",
}


def _percentile(sorted_values: Sequence[float], fraction: float) -> float:
    if not sorted_values:
        return 0.0
    index = min(
        len(sorted_values) - 1,
        max(0, int(round(fraction * (len(sorted_values) - 1)))),
    )
    return float(sorted_values[index])


def _block_resample_means(
    values: Sequence[float],
    block_size: int,
    resamples: int,
    seed: int,
) -> Tuple[List[float], int]:
    count = len(values)
    if count == 0:
        return [], 0
    size = max(1, min(block_size, count))
    blocks = [list(values[index : index + size]) for index in range(0, count, size)]
    generator = random.Random(seed)
    means: List[float] = []
    for _ in range(resamples):
        sample: List[float] = []
        while len(sample) < count:
            sample.extend(generator.choice(blocks))
        means.append(sum(sample[:count]) / count)
    return means, len(blocks)


def block_bootstrap_hit_summary(
    report: Any,
    model_name: str,
    k: int = 10,
    block_size: int = 10,
    resamples: int = 300,
    seed: int = 0,
) -> Dict[str, Any]:
    rank_attr = MODEL_RANK_ATTRS[model_name]
    audits = list(getattr(report, "audit_rows", ()))
    observations = len(audits)
    expected = k / 1000.0
    if observations == 0:
        return {
            "model": model_name,
            "k": k,
            "observations": 0,
            "observed": None,
            "expected": expected,
            "ci_low": None,
            "ci_high": None,
            "p_value": None,
            "blocks": 0,
            "resamples": resamples,
        }
    hits = [1.0 if getattr(row, rank_attr) <= k else 0.0 for row in audits]
    observed = sum(hits) / observations
    means, blocks = _block_resample_means(
        hits,
        block_size=block_size,
        resamples=resamples,
        seed=seed,
    )
    ordered = sorted(means)
    if observed >= expected:
        tail = sum(1 for mean in means if mean <= expected)
    else:
        tail = sum(1 for mean in means if mean >= expected)
    p_value = (1 + tail) / (1 + resamples)
    return {
        "model": model_name,
        "k": k,
        "observations": observations,
        "observed": observed,
        "expected": expected,
        "ci_low": _percentile(ordered, 0.025),
        "ci_high": _percentile(ordered, 0.975),
        "p_value": min(1.0, p_value),
        "blocks": blocks,
        "resamples": resamples,
    }


def block_sign_flip_loss_summary(
    report: Any,
    model_name: str,
    block_size: int = 10,
    resamples: int = 300,
    seed: int = 0,
) -> Dict[str, Any]:
    audits = list(getattr(report, "audit_rows", ()))
    uniform_loss = math.log(1000.0)
    improvements = []
    for row in audits:
        losses = getattr(row, "per_model_log_loss", {})
        if model_name in losses:
            improvements.append(uniform_loss - float(losses[model_name]))
    observations = len(improvements)
    if observations == 0:
        return {
            "model": model_name,
            "observations": 0,
            "uniform_log_loss": uniform_loss,
            "model_log_loss": None,
            "mean_improvement": None,
            "ci_low": None,
            "ci_high": None,
            "p_value": None,
            "blocks": 0,
            "resamples": resamples,
        }
    observed = sum(improvements) / observations
    size = max(1, min(block_size, observations))
    blocks = [
        improvements[index : index + size]
        for index in range(0, observations, size)
    ]
    generator = random.Random(seed)
    sampled_means: List[float] = []
    for _ in range(resamples):
        signs = [1.0 if generator.random() < 0.5 else -1.0 for _ in blocks]
        total = 0.0
        count = 0
        for block, sign in zip(blocks, signs):
            for value in block:
                total += value * sign
                count += 1
        sampled_means.append(total / count)
    ordered = sorted(sampled_means)
    model_log_loss = uniform_loss - observed
    if observed >= 0:
        tail = sum(1 for mean in sampled_means if mean >= observed)
    else:
        tail = sum(1 for mean in sampled_means if mean <= observed)
    p_value = (1 + tail) / (1 + resamples)
    return {
        "model": model_name,
        "observations": observations,
        "uniform_log_loss": uniform_loss,
        "model_log_loss": model_log_loss,
        "mean_improvement": observed,
        "ci_low": _percentile(ordered, 0.025),
        "ci_high": _percentile(ordered, 0.975),
        "p_value": min(1.0, p_value),
        "blocks": len(blocks),
        "resamples": resamples,
    }


def drift_stability_summary(rows: Sequence[Any]) -> Dict[str, Dict[str, Any]]:
    summary: Dict[str, Dict[str, Any]] = {}
    for model_name, prefix in DRIFT_FIELD_PREFIXES.items():
        evaluated = [
            row
            for row in rows
            if getattr(row, "status", "") == "evaluated"
            and getattr(row, f"{prefix}_hit_10", None) is not None
        ]
        hit_values = [getattr(row, f"{prefix}_hit_10") for row in evaluated]
        loss_values = [
            getattr(row, f"{prefix}_log_loss")
            for row in evaluated
            if getattr(row, f"{prefix}_log_loss", None) is not None
        ]
        brier_values = [
            getattr(row, f"{prefix}_brier")
            for row in evaluated
            if getattr(row, f"{prefix}_brier", None) is not None
        ]
        if evaluated:
            summary[model_name] = {
                "evaluated_periods": len(evaluated),
                "hit_10_min": min(hit_values),
                "hit_10_max": max(hit_values),
                "hit_10_range": max(hit_values) - min(hit_values),
                "hit_10_mean": sum(hit_values) / len(hit_values),
                "log_loss_min": min(loss_values) if loss_values else None,
                "log_loss_max": max(loss_values) if loss_values else None,
                "brier_min": min(brier_values) if brier_values else None,
                "brier_max": max(brier_values) if brier_values else None,
            }
        else:
            summary[model_name] = {
                "evaluated_periods": 0,
                "hit_10_min": None,
                "hit_10_max": None,
                "hit_10_range": None,
                "hit_10_mean": None,
                "log_loss_min": None,
                "log_loss_max": None,
                "brier_min": None,
                "brier_max": None,
            }
    return summary


def format_validation_diagnostics(
    report: Any,
    block_size: int = 10,
    resamples: int = 300,
) -> str:
    lines = [
        "",
        (
            "BOOTSTRAP / PERMUTATION DIAGNOSTICS (exploratory; "
            f"block size={block_size}, resamples={resamples})"
        ),
        (
            "  Block bootstrap: resample contiguous Hit@10 blocks against the "
            "uniform expectation; block sign-flip: paired log-loss improvement "
            "over uniform (positive = lower loss than uniform)."
        ),
    ]
    for model_name in MODEL_RANK_ATTRS:
        hit = block_bootstrap_hit_summary(
            report,
            model_name,
            k=10,
            block_size=block_size,
            resamples=resamples,
            seed=0,
        )
        loss = block_sign_flip_loss_summary(
            report,
            model_name,
            block_size=block_size,
            resamples=resamples,
            seed=0,
        )
        if hit["observed"] is None:
            lines.append(f"  {model_name}: no audit rows")
            continue
        if loss["mean_improvement"] is None:
            loss_text = "log-loss improvement=n/a"
        else:
            loss_text = (
                f"log-loss improvement={loss['mean_improvement']:+.4f} "
                f"(block sign-flip p≈{loss['p_value']:.3f})"
            )
        lines.append(
            f"  {model_name}: Hit@10={100 * hit['observed']:.2f}% "
            f"(expected {100 * hit['expected']:.2f}%, "
            f"bootstrap 95% CI {100 * hit['ci_low']:.2f}–"
            f"{100 * hit['ci_high']:.2f}%, p≈{hit['p_value']:.3f}) | "
            f"{loss_text}"
        )
    lines.append(
        "  These resampling diagnostics are exploratory and not multiple-"
        "comparison corrected; they do not establish predictive edge."
    )
    return "\n".join(lines)


def format_drift_stability(rows: Sequence[Any]) -> str:
    summary = drift_stability_summary(rows)
    lines = ["", "DRIFT STABILITY SUMMARY (evaluated periods only)"]
    for model_name, values in summary.items():
        if not values["evaluated_periods"]:
            lines.append(f"  {model_name}: no evaluated period")
            continue
        lines.append(
            f"  {model_name}: periods={values['evaluated_periods']} | "
            f"Hit@10 min={100 * values['hit_10_min']:.2f}% "
            f"max={100 * values['hit_10_max']:.2f}% "
            f"range={100 * values['hit_10_range']:.2f}pp | "
            f"log-loss {values['log_loss_min']:.4f}–"
            f"{values['log_loss_max']:.4f} | "
            f"Brier {values['brier_min']:.4f}–{values['brier_max']:.4f}"
        )
    return "\n".join(lines)
