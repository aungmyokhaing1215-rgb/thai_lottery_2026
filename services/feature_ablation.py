"""Walk-forward feature ablation for the digit-position logistic ranker.

All configurations use the same chronological outer folds. New feature groups
are added one at a time to the baseline and all together; each run is strictly
prior-only. This is an exploratory comparison, not a prediction claim.
"""

import argparse
import math
from collections import deque
from dataclasses import dataclass
from typing import Deque, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import numpy as np

from db.repository import DEFAULT_SOURCE_REF, LotteryRepository
from services.ml_benchmark import (
    CODE_COUNT,
    PARTIAL_MATCH_THRESHOLD,
    TOP_K_VALUES,
    UNIFORM_MRR,
    _OnlineLogisticRanker,
    _best_partial_matches,
    _ordered_records,
    _probabilities,
    filter_rows_by_source_ref,
)


BASELINE_GROUPS = ("global", "recent", "transition", "calendar")
NEW_GROUPS = ("exp_recency", "prev_digits", "digit_gap")
DIGIT_GROUPS = ("global", "recent", "transition", "exp_recency", "prev_digits", "digit_gap")


@dataclass(frozen=True)
class FeatureAblationResult:
    label: str
    groups: Tuple[str, ...]
    observations: int
    hit_rates: Dict[int, float]
    log_loss: float
    brier_score: float
    mrr: float
    best_pos_match_at_k: Dict[int, float]
    best_multiset_match_at_k: Dict[int, float]


class _AblationHistory:
    def __init__(self, rolling_window: int) -> None:
        self.rolling_window = rolling_window
        self.total = 0
        self.draws: List[Tuple[date, int]] = []
        self.global_counts = np.zeros((3, 10), dtype=float)
        self.recent_counts = np.zeros((3, 10), dtype=float)
        self.transition_counts = np.zeros((3, 10, 10), dtype=float)
        self.last_seen_digit = np.full((3, 10), -1, dtype=int)
        self.exp_counts = np.zeros((3, 10), dtype=float)
        self.decay = 0.5 ** (1.0 / 30.0)
        self.recent: Deque[Tuple[date, int]] = deque()

    def add(self, draw_date: date, code: int) -> None:
        digits = [int(digit) for digit in f"{code:03d}"]
        if self.draws:
            previous_code = self.draws[-1][1]
            previous_digits = [int(digit) for digit in f"{previous_code:03d}"]
            for position in range(3):
                self.transition_counts[
                    position,
                    previous_digits[position],
                    digits[position],
                ] += 1
        for position, digit in enumerate(digits):
            self.global_counts[position, digit] += 1
            self.last_seen_digit[position, digit] = self.total
        self.exp_counts *= self.decay
        for position, digit in enumerate(digits):
            self.exp_counts[position, digit] += 1.0

        if len(self.recent) == self.rolling_window:
            _, old_code = self.recent.popleft()
            old_digits = [int(digit) for digit in f"{old_code:03d}"]
            for position, digit in enumerate(old_digits):
                self.recent_counts[position, digit] -= 1.0
        self.recent.append((draw_date, code))
        for position, digit in enumerate(digits):
            self.recent_counts[position, digit] += 1.0

        self.draws.append((draw_date, code))
        self.total += 1


def _log_lift(probabilities: np.ndarray, baseline: float = 0.1) -> np.ndarray:
    return np.log(np.clip(probabilities / baseline, 1e-12, None))


def build_ablation_features(
    history: _AblationHistory,
    target_date: date,
    groups: Sequence[str],
) -> np.ndarray:
    if history.total == 0:
        dim = 10 * sum(1 for group in groups if group in DIGIT_GROUPS)
        if "calendar" in groups:
            dim += 4
        return np.zeros((3, dim), dtype=float)

    total = history.total
    alpha = 1.0
    position_blocks: List[np.ndarray] = []
    previous_code = history.draws[-1][1]
    previous_digits = [int(digit) for digit in f"{previous_code:03d}"]
    recent_total = len(history.recent)

    for position in range(3):
        blocks: List[np.ndarray] = []
        if "global" in groups:
            probabilities = (history.global_counts[position] + alpha) / (
                total + 10 * alpha
            )
            blocks.append(_log_lift(probabilities))
        if "recent" in groups:
            probabilities = (
                history.recent_counts[position] + alpha * 0.1
            ) / (recent_total + alpha)
            blocks.append(_log_lift(probabilities))
        if "transition" in groups:
            row = history.transition_counts[
                position,
                previous_digits[position],
            ]
            probabilities = (row + alpha * 0.1) / (row.sum() + alpha)
            blocks.append(_log_lift(probabilities))
        if "exp_recency" in groups:
            probabilities = (history.exp_counts[position] + alpha * 0.1) / (
                history.exp_counts[position].sum() + alpha
            )
            blocks.append(_log_lift(probabilities))
        if "prev_digits" in groups:
            one_hot = np.zeros(10, dtype=float)
            one_hot[previous_digits[position]] = 1.0
            blocks.append(one_hot)
        if "digit_gap" in groups:
            gaps = np.zeros(10, dtype=float)
            for digit in range(10):
                last_index = int(history.last_seen_digit[position, digit])
                if last_index >= 0:
                    gaps[digit] = 1.0 / (
                        1.0 + (total - 1 - last_index)
                    )
            blocks.append(gaps)
        if blocks:
            position_blocks.append(np.concatenate(blocks))
        else:
            position_blocks.append(np.zeros(0, dtype=float))

    if "calendar" in groups:
        month = target_date.month
        day = target_date.day
        calendar = np.array(
            [
                math.sin(2.0 * math.pi * month / 12.0),
                math.cos(2.0 * math.pi * month / 12.0),
                math.sin(2.0 * math.pi * day / 31.0),
                math.cos(2.0 * math.pi * day / 31.0),
            ],
            dtype=float,
        )
        position_blocks = [
            np.concatenate([block, calendar]) for block in position_blocks
        ]
    return np.vstack(position_blocks)


def ablation_walk_forward(
    rows: Iterable[Mapping[str, object]],
    min_history: int = 100,
    rolling_window: int = 100,
    feature_groups: Sequence[str] = BASELINE_GROUPS,
    label: Optional[str] = None,
    source_ref: Optional[str] = None,
    include_legacy: bool = False,
) -> FeatureAblationResult:
    if isinstance(min_history, bool) or not isinstance(min_history, int) or min_history < 1:
        raise ValueError("min_history must be a positive integer.")
    if isinstance(rolling_window, bool) or not isinstance(rolling_window, int) or rolling_window < 1:
        raise ValueError("rolling_window must be a positive integer.")
    groups = tuple(feature_groups)
    unknown = [group for group in groups if group not in (*DIGIT_GROUPS, "calendar")]
    if unknown:
        raise ValueError(f"Unknown feature group(s): {', '.join(unknown)}")
    records = _ordered_records(
        filter_rows_by_source_ref(rows, source_ref, include_legacy)
    )
    if len(records) <= min_history:
        raise ValueError(
            f"Need more than {min_history} draws; found {len(records)}."
        )

    state = _AblationHistory(rolling_window)
    model = _OnlineLogisticRanker()
    for record in records[:min_history]:
        if state.total:
            features = build_ablation_features(state, record[0], groups)
            model.update(features, record[1])
        state.add(record[0], record[1])

    observations = len(records) - min_history
    hits = {k: 0 for k in TOP_K_VALUES}
    pos_match_hits = {k: 0 for k in TOP_K_VALUES}
    multiset_match_hits = {k: 0 for k in TOP_K_VALUES}
    log_loss = 0.0
    brier_score = 0.0
    reciprocal_rank_sum = 0.0
    for target_date, target_code in records[min_history:]:
        features = build_ablation_features(state, target_date, groups)
        probabilities = _probabilities(model.decision_scores(features))
        ranked = sorted(
            range(CODE_COUNT),
            key=lambda code: (-probabilities[code], code),
        )
        target_rank = ranked.index(target_code)
        reciprocal_rank_sum += 1.0 / (target_rank + 1)
        for k in TOP_K_VALUES:
            hits[k] += int(target_rank < k)
        best_pos, best_multiset = _best_partial_matches(ranked, target_code)
        for k in TOP_K_VALUES:
            pos_match_hits[k] += int(best_pos[k] >= PARTIAL_MATCH_THRESHOLD)
            multiset_match_hits[k] += int(
                best_multiset[k] >= PARTIAL_MATCH_THRESHOLD
            )
        actual_probability = probabilities[target_code]
        log_loss -= math.log(actual_probability)
        brier_score += (
            sum(probability * probability for probability in probabilities)
            - 2 * actual_probability
            + 1
        )
        state.add(target_date, target_code)
        model.update(features, target_code)
    model.flush()

    return FeatureAblationResult(
        label=label or "+".join(groups),
        groups=groups,
        observations=observations,
        hit_rates={k: hits[k] / observations for k in TOP_K_VALUES},
        log_loss=log_loss / observations,
        brier_score=brier_score / observations,
        mrr=reciprocal_rank_sum / observations,
        best_pos_match_at_k={
            k: pos_match_hits[k] / observations for k in TOP_K_VALUES
        },
        best_multiset_match_at_k={
            k: multiset_match_hits[k] / observations for k in TOP_K_VALUES
        },
    )


def default_ablation_configs() -> List[Tuple[str, Tuple[str, ...]]]:
    configs: List[Tuple[str, Tuple[str, ...]]] = [
        ("baseline", BASELINE_GROUPS),
    ]
    for group in NEW_GROUPS:
        configs.append((f"baseline+{group}", BASELINE_GROUPS + (group,)))
    configs.append(("all_new", BASELINE_GROUPS + NEW_GROUPS))
    return configs


def run_feature_ablation(
    rows: Iterable[Mapping[str, object]],
    min_history: int = 100,
    rolling_window: int = 100,
    configs: Optional[Sequence[Tuple[str, Tuple[str, ...]]]] = None,
    source_ref: Optional[str] = None,
    include_legacy: bool = False,
) -> List[FeatureAblationResult]:
    row_list = list(rows)
    chosen = list(configs) if configs is not None else default_ablation_configs()
    results = []
    for label, groups in chosen:
        results.append(
            ablation_walk_forward(
                row_list,
                min_history=min_history,
                rolling_window=rolling_window,
                feature_groups=groups,
                label=label,
                source_ref=source_ref,
                include_legacy=include_legacy,
            )
        )
    if results:
        observations = results[0].observations
        if any(result.observations != observations for result in results):
            raise RuntimeError("Ablation configurations did not share outer folds.")
    return results


def format_feature_ablation_report(
    results: Sequence[FeatureAblationResult],
) -> str:
    lines = [
        "FEATURE ABLATION — WALK-FORWARD (SAME OUTER FOLDS)",
        "Exploratory historical comparison only; not a prediction or gambling advice.",
    ]
    if not results:
        lines.append("No ablation results.")
        return "\n".join(lines)
    baseline = results[0]
    uniform_log_loss = math.log(CODE_COUNT)
    uniform_brier = 1.0 - 1.0 / CODE_COUNT
    lines.extend(
        [
            (
                f"Observations per configuration: {baseline.observations} "
                "held-out draws (chronological, strict prior-only)."
            ),
            (
                "Uniform reference: Hit@10 1.00% · Hit@50 5.00% · "
                f"Log-loss {uniform_log_loss:.4f} · "
                f"Brier {uniform_brier:.4f} · MRR {UNIFORM_MRR:.4f}"
            ),
            "",
            (
                "Config | Hit@10 | Hit@50 | Log-loss | Brier | MRR | "
                "Pos2@10 | Set2@10 | ΔHit@10 vs baseline | ΔLog-loss vs baseline"
            ),
        ]
    )
    for result in results:
        delta_hit = result.hit_rates[10] - baseline.hit_rates[10]
        delta_log_loss = result.log_loss - baseline.log_loss
        lines.append(
            f"{result.label} | {100 * result.hit_rates[10]:.2f}% | "
            f"{100 * result.hit_rates[50]:.2f}% | "
            f"{result.log_loss:.4f} | {result.brier_score:.4f} | "
            f"{result.mrr:.4f} | "
            f"{100 * result.best_pos_match_at_k[10]:.2f}% | "
            f"{100 * result.best_multiset_match_at_k[10]:.2f}% | "
            f"{100 * delta_hit:+.2f}pp | {delta_log_loss:+.4f}"
        )
    lines.append(
        "Feature groups: baseline = global + recent + transition + calendar; "
        "new = exp_recency, prev_digits, digit_gap. Feature ablation does not "
        "change production defaults and cannot establish predictive edge."
    )
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Run strictly prior-only walk-forward feature ablation on the "
            "fetched chronological draws."
        )
    )
    parser.add_argument("--min-history", type=int, default=100)
    parser.add_argument("--rolling-window", type=int, default=100)
    parser.add_argument("--source-ref", default=None)
    parser.add_argument(
        "--include-legacy",
        action="store_true",
        help="compatibility flag; all stored sources are included by default",
    )
    arguments = parser.parse_args(argv)
    repository = LotteryRepository()
    if arguments.source_ref:
        rows = repository.fetch_benchmark_records(
            source_ref=arguments.source_ref
        )
        source_ref_filter: Optional[str] = arguments.source_ref
    else:
        rows = repository.fetch_benchmark_records()
        source_ref_filter = None
    results = run_feature_ablation(
        rows,
        min_history=arguments.min_history,
        rolling_window=arguments.rolling_window,
        source_ref=source_ref_filter,
    )
    print(format_feature_ablation_report(results))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
