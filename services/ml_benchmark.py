"""Experimental walk-forward benchmarks for historical Thai 3UP draws.

This module evaluates ranking methods only. Its scores are not predictions or
advice, and past draws do not establish that future lottery outcomes are learnable.
"""

import argparse
import math
import re
from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Deque, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import numpy as np
from sklearn.linear_model import SGDClassifier

from db.repository import (
    DEFAULT_SOURCE_REF,
    LEGACY_SOURCE_REF,
    LotteryRepository,
)
from models import (
    CATBOOST_AVAILABLE,
    CatBoostDigitRanker,
    RandomForestDigitRanker,
    XGBoostDigitRanker,
)
from services.calibration import distribution_entropy, fit_temperature
from services.validation_stats import (
    format_drift_stability,
    format_validation_diagnostics,
)


TOP_K_VALUES = (10, 25, 50, 100)
CODE_COUNT = 1000
EXTRA_MODEL_NAMES = ("random_forest", "xgboost", "catboost")
MODEL_NAMES = (
    "uniform_random",
    "heuristic",
    "statistical_ml",
    "logistic_ml",
    *EXTRA_MODEL_NAMES,
)
DIGIT_RANKER_FACTORIES = {
    "random_forest": RandomForestDigitRanker,
    "xgboost": XGBoostDigitRanker,
    "catboost": CatBoostDigitRanker,
}
MIN_SUBPERIOD_OBSERVATIONS = 10
MIN_BENCHMARK_OBSERVATIONS = 30
WATCHLIST_CALIBRATION_WINDOW = 60
PARTIAL_MATCH_THRESHOLD = 2
UNIFORM_POSITIONAL_MATCH2_PROBABILITY = 0.028
UNIFORM_MULTISET_MATCH2_PROBABILITY = 0.17713
UNIFORM_MRR = sum(1.0 / rank for rank in range(1, CODE_COUNT + 1)) / CODE_COUNT
LOGISTIC_ALPHA = 0.1
LOGISTIC_ETA0 = 0.001
LOGISTIC_BATCH_SIZE = 10
LOGISTIC_FEATURE_COUNT = 34
RecordValue = Tuple[date, int]


def _row_source_ref(row: Mapping[str, object]) -> str:
    value = row.get("source_ref")
    if value is None:
        return DEFAULT_SOURCE_REF
    text = str(value).strip()
    return text or DEFAULT_SOURCE_REF


def filter_rows_by_source_ref(
    rows: Iterable[Mapping[str, object]],
    source_ref: Optional[str] = None,
    include_legacy: bool = False,
) -> List[Mapping[str, object]]:
    """Filter in-memory rows by source_ref; missing source_ref means verified.

    source_ref=None (the default) includes every source. Passing a specific
    source_ref restricts rows to that source; include_legacy=True additionally
    allows the legacy estimated-date source.
    """
    row_list = list(rows)
    if source_ref is None:
        return row_list
    allowed = {source_ref}
    if include_legacy:
        allowed.add(LEGACY_SOURCE_REF)
    return [
        row for row in row_list
        if _row_source_ref(row) in allowed
    ]

_CODE_DIGITS = np.array(
    [[int(digit) for digit in f"{code:03d}"] for code in range(CODE_COUNT)],
    dtype=int,
)


@dataclass(frozen=True)
class ModelMetrics:
    hit_rates: Dict[int, float]
    log_loss: float
    brier_score: float
    z_scores: Dict[int, float]
    p_values: Dict[int, float]
    best_pos_match_at_k: Dict[int, float] = field(default_factory=dict)
    best_multiset_match_at_k: Dict[int, float] = field(default_factory=dict)
    mrr: float = 0.0


@dataclass(frozen=True)
class AuditRow:
    draw_date: date
    actual_3up: str
    heuristic_rank: int
    heuristic_hit_k: Dict[int, bool]
    ml_rank: int
    ml_hit_k: Dict[int, bool]
    heuristic_top_10: Tuple[str, ...]
    ml_top_10: Tuple[str, ...]
    heuristic_max_pos_match: Dict[int, int] = field(default_factory=dict)
    heuristic_max_multiset_match: Dict[int, int] = field(default_factory=dict)
    ml_max_pos_match: Dict[int, int] = field(default_factory=dict)
    ml_max_multiset_match: Dict[int, int] = field(default_factory=dict)
    logistic_rank: int = 0
    logistic_hit_k: Dict[int, bool] = field(default_factory=dict)
    logistic_max_pos_match: Dict[int, int] = field(default_factory=dict)
    logistic_max_multiset_match: Dict[int, int] = field(default_factory=dict)
    logistic_top_10: Tuple[str, ...] = ()
    random_forest_rank: int = 0
    random_forest_hit_k: Dict[int, bool] = field(default_factory=dict)
    random_forest_max_pos_match: Dict[int, int] = field(default_factory=dict)
    random_forest_max_multiset_match: Dict[int, int] = field(
        default_factory=dict
    )
    random_forest_top_10: Tuple[str, ...] = ()
    xgboost_rank: int = 0
    xgboost_hit_k: Dict[int, bool] = field(default_factory=dict)
    xgboost_max_pos_match: Dict[int, int] = field(default_factory=dict)
    xgboost_max_multiset_match: Dict[int, int] = field(default_factory=dict)
    xgboost_top_10: Tuple[str, ...] = ()
    catboost_rank: int = 0
    catboost_hit_k: Dict[int, bool] = field(default_factory=dict)
    catboost_max_pos_match: Dict[int, int] = field(default_factory=dict)
    catboost_max_multiset_match: Dict[int, int] = field(default_factory=dict)
    catboost_top_10: Tuple[str, ...] = ()
    per_model_log_loss: Dict[str, float] = field(default_factory=dict)
    per_model_brier: Dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class BenchmarkReport:
    observations: int
    min_history: int
    first_test_date: date
    last_test_date: date
    results: Dict[str, ModelMetrics]
    audit_rows: Tuple[AuditRow, ...] = ()


@dataclass(frozen=True)
class WatchlistCandidate:
    rank: int
    code: str
    ranker_score: float
    gap_draws: Optional[int]
    rolling_frequency: int
    digit_sum: int
    pattern: str
    reason: str
    ranker_probability: float = 0.0


@dataclass(frozen=True)
class NextDrawWatchlist:
    latest_draw_date: date
    tentative_target_date: date
    rolling_window: int
    rolling_observations: int
    heuristic: Tuple[WatchlistCandidate, ...]
    statistical_ml: Tuple[WatchlistCandidate, ...]
    logistic_ml: Tuple[WatchlistCandidate, ...] = ()
    random_forest: Tuple[WatchlistCandidate, ...] = ()
    xgboost: Tuple[WatchlistCandidate, ...] = ()
    catboost: Tuple[WatchlistCandidate, ...] = ()
    temperatures: Dict[str, float] = field(default_factory=dict)
    model_entropy: Dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class CoverageGap:
    prev_date: date
    next_date: date
    gap_days: int
    expected_missing_slots: int
    severity: str


@dataclass(frozen=True)
class CoverageReport:
    total_rows: int
    min_date: Optional[date]
    max_date: Optional[date]
    duplicate_count: int
    gaps: Tuple[CoverageGap, ...]
    missing_slot_estimate: int
    date_anomalies: Tuple[str, ...] = ()


@dataclass(frozen=True)
class PeriodDriftRow:
    period_label: str
    start_date: date
    end_date: date
    observations: int
    heuristic_hit_10: Optional[float]
    ml_hit_10: Optional[float]
    expected_hit_10: float
    heuristic_log_loss: Optional[float]
    ml_log_loss: Optional[float]
    heuristic_brier: Optional[float]
    ml_brier: Optional[float]
    status: str
    logistic_hit_10: Optional[float] = None
    logistic_log_loss: Optional[float] = None
    logistic_brier: Optional[float] = None
    random_forest_hit_10: Optional[float] = None
    random_forest_log_loss: Optional[float] = None
    random_forest_brier: Optional[float] = None
    xgboost_hit_10: Optional[float] = None
    xgboost_log_loss: Optional[float] = None
    xgboost_brier: Optional[float] = None
    catboost_hit_10: Optional[float] = None
    catboost_log_loss: Optional[float] = None
    catboost_brier: Optional[float] = None


class _History:
    def __init__(self) -> None:
        self.codes: Counter = Counter()
        self.total = 0
        self.month_codes: Dict[int, Counter] = {}
        self.day_codes: Dict[int, Counter] = {}
        self.position_digits = [Counter(), Counter(), Counter()]
        self.transition_codes: Dict[int, Counter] = {}
        self.transition_totals: Counter = Counter()
        self.recent: Deque[RecordValue] = deque()
        self.recent_position_digits = [Counter(), Counter(), Counter()]
        self.recent_codes: Counter = Counter()
        self.last_seen: Dict[int, int] = {}
        self.position_transition_counts = np.zeros((3, 10, 10), dtype=float)

    def add(self, record: RecordValue, rolling_window: int) -> None:
        draw_date, code = record
        if self.recent:
            previous_code = self.recent[-1][1]
            following = self.transition_codes.setdefault(previous_code, Counter())
            following[code] += 1
            self.transition_totals[previous_code] += 1
            previous_digits = f"{previous_code:03d}"
            for position, digit in enumerate(f"{code:03d}"):
                self.position_transition_counts[
                    position,
                    int(previous_digits[position]),
                    int(digit),
                ] += 1

        self.codes[code] += 1
        self.total += 1
        self.month_codes.setdefault(draw_date.month, Counter())[code] += 1
        self.day_codes.setdefault(draw_date.day, Counter())[code] += 1
        for position, digit in enumerate(f"{code:03d}"):
            self.position_digits[position][digit] += 1

        if len(self.recent) == rolling_window:
            _, old_code = self.recent.popleft()
            self.recent_codes[old_code] -= 1
            if self.recent_codes[old_code] == 0:
                del self.recent_codes[old_code]
            for position, digit in enumerate(f"{old_code:03d}"):
                self.recent_position_digits[position][digit] -= 1
                if self.recent_position_digits[position][digit] == 0:
                    del self.recent_position_digits[position][digit]

        self.recent.append(record)
        self.recent_codes[code] += 1
        self.last_seen[code] = self.total - 1
        for position, digit in enumerate(f"{code:03d}"):
            self.recent_position_digits[position][digit] += 1


def _require_3up_code(code: object) -> str:
    if not isinstance(code, str) or not re.fullmatch(r"[0-9]{3}", code):
        raise ValueError("3UP codes must be three decimal digits.")
    return code


def positional_match_count(code_a: str, code_b: str) -> int:
    """Count same-position digit matches (0..3) between two 3UP codes."""
    left = _require_3up_code(code_a)
    right = _require_3up_code(code_b)
    return sum(a == b for a, b in zip(left, right))


def multiset_overlap_count(code_a: str, code_b: str) -> int:
    """Count unordered digit overlap (0..3) via Counter intersection sum."""
    left = _require_3up_code(code_a)
    right = _require_3up_code(code_b)
    return sum((Counter(left) & Counter(right)).values())


def _best_partial_matches(
    ranked_codes: Sequence[int],
    actual_code: int,
) -> Tuple[Dict[int, int], Dict[int, int]]:
    actual_text = f"{actual_code:03d}"
    max_k = max(TOP_K_VALUES)
    best_pos_match: Dict[int, int] = {}
    best_multiset_match: Dict[int, int] = {}
    running_pos = 0
    running_multiset = 0
    for rank_index, code in enumerate(ranked_codes[:max_k], start=1):
        code_text = f"{code:03d}"
        running_pos = max(
            running_pos,
            positional_match_count(code_text, actual_text),
        )
        running_multiset = max(
            running_multiset,
            multiset_overlap_count(code_text, actual_text),
        )
        if rank_index in TOP_K_VALUES:
            best_pos_match[rank_index] = running_pos
            best_multiset_match[rank_index] = running_multiset
    return best_pos_match, best_multiset_match


def _uniform_partial_match_rate(
    k: int,
    single_candidate_probability: float,
) -> float:
    return 1.0 - (1.0 - single_candidate_probability) ** k


def _as_record(row: Mapping[str, object]) -> RecordValue:
    raw_date = row["draw_date"]
    if isinstance(raw_date, datetime):
        draw_date = raw_date.date()
    elif isinstance(raw_date, date):
        draw_date = raw_date
    else:
        draw_date = date.fromisoformat(str(raw_date))

    raw_code = row["prize_3up"]
    if isinstance(raw_code, bool):
        raise ValueError("3UP codes must be three decimal digits.")
    code = str(raw_code).strip()
    if not re.fullmatch(r"[0-9]{1,3}", code):
        raise ValueError("3UP codes must be three decimal digits.")
    return draw_date, int(code)


def _ordered_records(rows: Iterable[Mapping[str, object]]) -> List[RecordValue]:
    records = sorted((_as_record(row) for row in rows), key=lambda item: item[0])
    for previous, current in zip(records, records[1:]):
        if previous[0] == current[0]:
            raise ValueError(f"Duplicate draw date in benchmark data: {current[0]}")
    return records


def _draw_date_from_row(row: Mapping[str, object]) -> date:
    raw_date = row["draw_date"]
    if isinstance(raw_date, datetime):
        return raw_date.date()
    if isinstance(raw_date, date):
        return raw_date
    return date.fromisoformat(str(raw_date))


def _next_standard_slot(slot: date) -> date:
    if slot.day == 1:
        return date(slot.year, slot.month, 16)
    if slot.month == 12:
        return date(slot.year + 1, 1, 1)
    return date(slot.year, slot.month + 1, 1)


def _expected_missing_slots(prev_date: date, next_date: date) -> int:
    if prev_date.day < 16:
        slot = date(prev_date.year, prev_date.month, 16)
    elif prev_date.month == 12:
        slot = date(prev_date.year + 1, 1, 1)
    else:
        slot = date(prev_date.year, prev_date.month + 1, 1)

    missing = 0
    while slot < next_date:
        if (
            (slot - prev_date).days > 3
            and (next_date - slot).days > 3
        ):
            missing += 1
        slot = _next_standard_slot(slot)
    return missing


def scan_draw_coverage(
    rows: Iterable[Mapping[str, object]],
    today: Optional[date] = None,
    source_ref: Optional[str] = None,
    include_legacy: bool = False,
) -> CoverageReport:
    """Summarize duplicate dates, long intervals and advisory date anomalies."""
    row_list = filter_rows_by_source_ref(rows, source_ref, include_legacy)
    as_of = today or date.today()
    dates: List[date] = []
    anomalies: List[str] = []
    for row_index, row in enumerate(row_list, start=1):
        try:
            dates.append(_draw_date_from_row(row))
        except (KeyError, TypeError, ValueError):
            anomalies.append(f"Unparseable draw date at input row {row_index}.")

    if not dates:
        if row_list and not anomalies:
            anomalies.append("No parseable draw dates were found.")
        return CoverageReport(
            total_rows=len(row_list),
            min_date=None,
            max_date=None,
            duplicate_count=0,
            gaps=(),
            missing_slot_estimate=0,
            date_anomalies=tuple(anomalies),
        )

    date_counts = Counter(dates)
    duplicate_count = sum(count - 1 for count in date_counts.values())
    unique_dates = sorted(date_counts)
    min_date = unique_dates[0]
    max_date = unique_dates[-1]

    for draw_date in unique_dates:
        if draw_date.year < 1900:
            anomalies.append(
                f"Out-of-range year {draw_date.year} on {draw_date.isoformat()}."
            )
        elif draw_date.year >= 2400:
            anomalies.append(
                f"Possible unconverted Buddhist Era year on {draw_date.isoformat()}."
            )
        if draw_date > as_of:
            anomalies.append(f"Future draw date: {draw_date.isoformat()}.")

    recognized_shift_dates = {
        draw_date
        for draw_date in unique_dates
        if (draw_date.month, draw_date.day)
        in {(1, 1), (5, 2), (12, 17), (12, 30)}
    }
    if recognized_shift_dates:
        examples = ", ".join(
            draw_date.isoformat()
            for draw_date in sorted(recognized_shift_dates)[:6]
        )
        anomalies.append(
            "Recognized holiday-shift date pattern(s), not automatically "
            f"counted as anomalies or missing slots: {examples}."
        )

    nonstandard_day_counts = Counter(
        draw_date.day
        for draw_date in unique_dates
        if draw_date.day not in (1, 16)
        and draw_date not in recognized_shift_dates
    )
    if nonstandard_day_counts:
        day_summary = ", ".join(
            f"day {day} ({count} draw{'s' if count != 1 else ''})"
            for day, count in sorted(nonstandard_day_counts.items())
        )
        anomalies.append(
            "Non-standard day-of-month cluster(s) require schedule review: "
            f"{day_summary}."
        )

    gaps: List[CoverageGap] = []
    for prev_date, next_date in zip(unique_dates, unique_dates[1:]):
        gap_days = (next_date - prev_date).days
        if gap_days <= 20:
            continue
        expected_slots = _expected_missing_slots(prev_date, next_date)
        severity = (
            "high"
            if gap_days > 45 or expected_slots >= 2
            else "moderate"
        )
        gaps.append(
            CoverageGap(
                prev_date=prev_date,
                next_date=next_date,
                gap_days=gap_days,
                expected_missing_slots=expected_slots,
                severity=severity,
            )
        )

    return CoverageReport(
        total_rows=len(row_list),
        min_date=min_date,
        max_date=max_date,
        duplicate_count=duplicate_count,
        gaps=tuple(gaps),
        missing_slot_estimate=sum(gap.expected_missing_slots for gap in gaps),
        date_anomalies=tuple(anomalies),
    )


def _global_probability(history: _History, code: int, alpha: float) -> float:
    return (history.codes[code] + alpha) / (
        history.total + alpha * CODE_COUNT
    )


def _smoothed_group_probability(
    group: Counter,
    group_size: int,
    global_probability: float,
    code: int,
    alpha: float,
) -> float:
    return (group[code] + alpha * global_probability) / (group_size + alpha)


def _heuristic_log_scores(
    history: _History,
    target_date: date,
    alpha: float = 1.0,
) -> List[float]:
    recent_total = len(history.recent)
    month_group = history.month_codes.get(target_date.month, Counter())
    day_group = history.day_codes.get(target_date.day, Counter())
    month_total = sum(month_group.values())
    day_total = sum(day_group.values())
    previous_code = history.recent[-1][1]
    scores = []

    for code in range(CODE_COUNT):
        global_probability = _global_probability(history, code, alpha)
        score = 0.25 * math.log(global_probability)
        score += 0.20 * math.log(
            _smoothed_group_probability(
                month_group, month_total, global_probability, code, alpha
            )
        )
        score += 0.15 * math.log(
            _smoothed_group_probability(
                day_group, day_total, global_probability, code, alpha
            )
        )
        for position, digit in enumerate(f"{code:03d}"):
            digit_probability = (
                history.recent_position_digits[position][digit] + alpha
            ) / (recent_total + 10 * alpha)
            score += (0.40 / 3) * math.log(digit_probability)
        if code == previous_code:
            score += 0.15
        scores.append(score)
    return scores


def _statistical_log_scores(history: _History, alpha: float = 1.0) -> List[float]:
    previous_code = history.recent[-1][1]
    transitions = history.transition_codes.get(previous_code, Counter())
    transition_total = history.transition_totals[previous_code]
    total = history.total
    scores = []

    for code in range(CODE_COUNT):
        global_probability = _global_probability(history, code, alpha)
        transition_probability = (
            transitions[code] + alpha * global_probability
        ) / (transition_total + alpha)
        score = 0.30 * math.log(global_probability)
        score += 0.45 * math.log(transition_probability)
        for position, digit in enumerate(f"{code:03d}"):
            digit_probability = (
                history.position_digits[position][digit] + alpha
            ) / (total + 10 * alpha)
            score += (0.25 / 3) * math.log(digit_probability)
        scores.append(score)
    return scores


def _probabilities(log_scores: Sequence[float]) -> List[float]:
    maximum = max(log_scores)
    weights = [math.exp(score - maximum) for score in log_scores]
    denominator = sum(weights)
    return [weight / denominator for weight in weights]


def _score_probabilities(scores: Mapping[str, float]) -> Dict[str, float]:
    ordered_codes = [f"{code:03d}" for code in range(CODE_COUNT)]
    probabilities = _probabilities([scores[code] for code in ordered_codes])
    return dict(zip(ordered_codes, probabilities))


def _build_logistic_features(
    history: _History,
    target_date: date,
    alpha: float = 1.0,
) -> np.ndarray:
    total = history.total
    if total == 0:
        return np.zeros((3, LOGISTIC_FEATURE_COUNT), dtype=float)

    recent_total = len(history.recent)
    previous_code = history.recent[-1][1]
    previous_digits = f"{previous_code:03d}"
    month = target_date.month
    day = target_date.day
    calendar = [
        math.sin(2.0 * math.pi * month / 12.0),
        math.cos(2.0 * math.pi * month / 12.0),
        math.sin(2.0 * math.pi * day / 31.0),
        math.cos(2.0 * math.pi * day / 31.0),
    ]
    features = np.empty((3, LOGISTIC_FEATURE_COUNT), dtype=float)
    for position in range(3):
        global_counts = np.array(
            [
                history.position_digits[position].get(str(digit), 0)
                for digit in range(10)
            ],
            dtype=float,
        )
        recent_counts = np.array(
            [
                history.recent_position_digits[position].get(str(digit), 0)
                for digit in range(10)
            ],
            dtype=float,
        )
        previous_digit = int(previous_digits[position])
        transition_counts = history.position_transition_counts[
            position, previous_digit
        ]
        transition_total = float(transition_counts.sum())
        global_probabilities = (global_counts + alpha) / (total + 10 * alpha)
        recent_probabilities = (
            recent_counts + alpha * 0.1
        ) / (recent_total + alpha)
        transition_probabilities = (
            transition_counts + alpha * 0.1
        ) / (transition_total + alpha)
        features[position, 0:10] = np.log(global_probabilities / 0.1)
        features[position, 10:20] = np.log(recent_probabilities / 0.1)
        features[position, 20:30] = np.log(transition_probabilities / 0.1)
        features[position, 30:34] = calendar
    return features


class _OnlineLogisticRanker:
    def __init__(
        self,
        alpha: float = LOGISTIC_ALPHA,
        eta0: float = LOGISTIC_ETA0,
        batch_size: int = LOGISTIC_BATCH_SIZE,
    ) -> None:
        self._models = [
            SGDClassifier(
                loss="log_loss",
                penalty="l2",
                alpha=alpha,
                random_state=0,
                shuffle=False,
                learning_rate="constant",
                eta0=eta0,
            )
            for _ in range(3)
        ]
        self._batch_size = batch_size
        self._pending_features: List[List[np.ndarray]] = [[], [], []]
        self._pending_labels: List[List[int]] = [[], [], []]

    def _flush(self) -> None:
        for position in range(3):
            pending = self._pending_features[position]
            if not pending:
                continue
            rows = np.vstack(pending)
            labels = list(self._pending_labels[position])
            model = self._models[position]
            if hasattr(model, "classes_"):
                model.partial_fit(rows, labels)
            else:
                model.partial_fit(rows, labels, classes=list(range(10)))
            pending.clear()
            self._pending_labels[position].clear()

    def flush(self) -> None:
        self._flush()

    def decision_scores(self, features: np.ndarray) -> List[float]:
        if not hasattr(self._models[0], "classes_"):
            return [0.0] * CODE_COUNT
        position_logits = [
            self._models[position]
            .decision_function(features[position].reshape(1, -1))[0]
            for position in range(3)
        ]
        scores = (
            position_logits[0][_CODE_DIGITS[:, 0]]
            + position_logits[1][_CODE_DIGITS[:, 1]]
            + position_logits[2][_CODE_DIGITS[:, 2]]
        )
        return scores.tolist()

    def update(self, features: np.ndarray, actual_code: int) -> None:
        digits = [int(digit) for digit in f"{actual_code:03d}"]
        for position in range(3):
            self._pending_features[position].append(features[position])
            self._pending_labels[position].append(digits[position])
        if len(self._pending_labels[0]) >= self._batch_size:
            self._flush()


def _train_online_logistic(
    records: Sequence[RecordValue],
    rolling_window: int,
) -> Tuple[_History, _OnlineLogisticRanker]:
    state = _History()
    model = _OnlineLogisticRanker()
    for draw_date, code in records:
        if state.total:
            model.update(_build_logistic_features(state, draw_date), code)
        state.add((draw_date, code), rolling_window)
    return state, model


def _new_extra_rankers(
    retrain_interval: Optional[int] = None,
) -> Dict[str, object]:
    if retrain_interval is None:
        return {
            name: factory()
            for name, factory in DIGIT_RANKER_FACTORIES.items()
        }
    return {
        name: factory(retrain_interval=retrain_interval)
        for name, factory in DIGIT_RANKER_FACTORIES.items()
    }


def _train_digit_rankers(
    records: Sequence[RecordValue],
    rolling_window: int,
    final_only: bool = False,
) -> Tuple[_History, _OnlineLogisticRanker, Dict[str, object]]:
    state = _History()
    logistic_model = _OnlineLogisticRanker()
    extra_rankers = _new_extra_rankers(
        retrain_interval=len(records) + 1 if final_only else None
    )
    for draw_date, code in records:
        if state.total:
            features = _build_logistic_features(state, draw_date)
            logistic_model.update(features, code)
            for ranker in extra_rankers.values():
                ranker.update(features, code)
        state.add((draw_date, code), rolling_window)
    return state, logistic_model, extra_rankers


def _precompute_extra_ranker_scores(
    records: Sequence[RecordValue],
    min_history: int,
    rolling_window: int,
) -> Dict[str, List[List[float]]]:
    state = _History()
    samples: List[Tuple[np.ndarray, int]] = []
    for draw_date, code in records:
        if state.total:
            samples.append((_build_logistic_features(state, draw_date), code))
        state.add((draw_date, code), rolling_window)
    first_test_sample = min_history - 1
    scores_by_ranker: Dict[str, List[List[float]]] = {}
    for name, factory in DIGIT_RANKER_FACTORIES.items():
        ranker = factory()
        interval = ranker.retrain_interval
        for features, code in samples[:first_test_sample]:
            ranker.update(features, code)
        ranker.flush()
        target_scores: List[List[float]] = []
        block_start = first_test_sample
        while block_start < len(samples):
            block_end = min(block_start + interval, len(samples))
            block = samples[block_start:block_end]
            target_scores.extend(
                ranker.decision_scores_batch(
                    [features for features, _ in block]
                )
            )
            for features, code in block:
                ranker.update(features, code)
            ranker.flush()
            block_start = block_end
        scores_by_ranker[name] = target_scores
    return scores_by_ranker


def _code_score_dict(scores: Sequence[float]) -> Dict[str, float]:
    return {f"{code:03d}": score for code, score in enumerate(scores)}


def _watchlist_validation_temperatures(
    records: Sequence[RecordValue],
    rolling_window: int,
) -> Dict[str, float]:
    validation_count = min(
        WATCHLIST_CALIBRATION_WINDOW,
        max(0, len(records) - 10),
    )
    if validation_count < MIN_BENCHMARK_OBSERVATIONS:
        return {}
    start = len(records) - validation_count
    state, logistic_model, extra_rankers = _train_digit_rankers(
        records[:start],
        rolling_window,
        final_only=True,
    )
    logistic_model.flush()
    for ranker in extra_rankers.values():
        ranker.flush()
    score_vectors: Dict[str, List[List[float]]] = {
        name: [] for name in MODEL_NAMES[1:]
    }
    actual_codes: List[int] = []
    tree_features: List[np.ndarray] = []
    for draw_date, code in records[start:]:
        features = _build_logistic_features(state, draw_date)
        score_vectors["heuristic"].append(
            _heuristic_log_scores(state, draw_date)
        )
        score_vectors["statistical_ml"].append(
            _statistical_log_scores(state)
        )
        score_vectors["logistic_ml"].append(
            logistic_model.decision_scores(features)
        )
        tree_features.append(features)
        actual_codes.append(code)
        logistic_model.update(features, code)
        state.add((draw_date, code), rolling_window)
    for name, ranker in extra_rankers.items():
        score_vectors[name] = ranker.decision_scores_batch(tree_features)
    return {
        name: fit_temperature(rows, actual_codes)
        for name, rows in score_vectors.items()
    }


def score_3up_candidates(
    history: Iterable[Mapping[str, object]],
    target_date: date,
    rolling_window: int = 100,
) -> Dict[str, float]:
    """Return heuristic ranking scores based only on draws before target_date."""
    if rolling_window < 1:
        raise ValueError("rolling_window must be a positive integer.")
    records = _ordered_records(history)
    if not records:
        raise ValueError("At least one historical draw is required.")
    if records[-1][0] >= target_date:
        raise ValueError("target_date must be later than every historical draw.")

    state = _History()
    for record in records:
        state.add(record, rolling_window)
    return {
        f"{code:03d}": score
        for code, score in enumerate(_heuristic_log_scores(state, target_date))
    }


def score_statistical_ml_candidates(
    history: Iterable[Mapping[str, object]],
    target_date: date,
    rolling_window: int = 100,
) -> Dict[str, float]:
    """Return smoothed lag-1/digit-class scores using only prior draws."""
    if isinstance(rolling_window, bool) or not isinstance(rolling_window, int) or rolling_window < 1:
        raise ValueError("rolling_window must be a positive integer.")
    records = _ordered_records(history)
    if not records:
        raise ValueError("At least one historical draw is required.")
    if records[-1][0] >= target_date:
        raise ValueError("target_date must be later than every historical draw.")

    state = _History()
    for record in records:
        state.add(record, rolling_window)
    return {
        f"{code:03d}": score
        for code, score in enumerate(_statistical_log_scores(state))
    }


def score_logistic_ml_candidates(
    history: Iterable[Mapping[str, object]],
    target_date: date,
    rolling_window: int = 100,
) -> Dict[str, float]:
    """Return online L2-regularized logistic scores using only prior draws."""
    if (
        isinstance(rolling_window, bool)
        or not isinstance(rolling_window, int)
        or rolling_window < 1
    ):
        raise ValueError("rolling_window must be a positive integer.")
    records = _ordered_records(history)
    if not records:
        raise ValueError("At least one historical draw is required.")
    if isinstance(target_date, datetime):
        target_day = target_date.date()
    elif isinstance(target_date, date):
        target_day = target_date
    else:
        target_day = date.fromisoformat(str(target_date))
    if records[-1][0] >= target_day:
        raise ValueError("target_date must be later than every historical draw.")
    state, model = _train_online_logistic(records, rolling_window)
    model.flush()
    features = _build_logistic_features(state, target_day)
    return {
        f"{code:03d}": score
        for code, score in enumerate(model.decision_scores(features))
    }


def next_standard_draw_date(latest_draw_date: date) -> date:
    """Return the next tentative standard 1st/16th date after the latest draw."""
    if latest_draw_date.day < 16:
        return date(latest_draw_date.year, latest_draw_date.month, 16)
    if latest_draw_date.month == 12:
        return date(latest_draw_date.year + 1, 1, 1)
    return date(latest_draw_date.year, latest_draw_date.month + 1, 1)


def build_next_draw_watchlist(
    rows: Iterable[Mapping[str, object]],
    rolling_window: int = 100,
    top_k: int = 50,
    source_ref: Optional[str] = None,
    include_legacy: bool = False,
) -> NextDrawWatchlist:
    """Build two historical-only candidate lists from all supplied prior draws."""
    if isinstance(rolling_window, bool) or not isinstance(rolling_window, int) or rolling_window < 1:
        raise ValueError("rolling_window must be a positive integer.")
    if isinstance(top_k, bool) or not isinstance(top_k, int) or not 1 <= top_k <= CODE_COUNT:
        raise ValueError(f"top_k must be an integer between 1 and {CODE_COUNT}.")

    history_rows = filter_rows_by_source_ref(
        rows,
        source_ref,
        include_legacy,
    )
    records = _ordered_records(history_rows)
    if not records:
        raise ValueError("At least one historical draw is required.")
    latest_draw_date = records[-1][0]
    target_date = next_standard_draw_date(latest_draw_date)

    digit_state, logistic_model, extra_rankers = _train_digit_rankers(
        records,
        rolling_window,
        final_only=True,
    )
    logistic_model.flush()
    for ranker in extra_rankers.values():
        ranker.flush()
    digit_features = _build_logistic_features(digit_state, target_date)
    score_sets = {
        "heuristic": score_3up_candidates(
            history_rows,
            target_date,
            rolling_window=rolling_window,
        ),
        "statistical_ml": score_statistical_ml_candidates(
            history_rows,
            target_date,
            rolling_window=rolling_window,
        ),
        "logistic_ml": _code_score_dict(
            logistic_model.decision_scores(digit_features)
        ),
    }
    for ranker_name, ranker in extra_rankers.items():
        score_sets[ranker_name] = _code_score_dict(
            ranker.decision_scores(digit_features)
        )
    recent_records = records[-rolling_window:]
    rolling_counts: Counter = Counter(code for _, code in recent_records)
    last_seen: Dict[int, int] = {}
    for index, (_, code) in enumerate(records):
        last_seen[code] = index
    temperatures = _watchlist_validation_temperatures(records, rolling_window)

    ranked_candidates: Dict[str, Tuple[WatchlistCandidate, ...]] = {}
    model_entropy: Dict[str, float] = {}
    for ranker_name, scores in score_sets.items():
        temperature = temperatures.get(ranker_name, 1.0)
        if temperature != 1.0:
            calibrated_scores = {
                code: score / temperature for code, score in scores.items()
            }
        else:
            calibrated_scores = scores
        probabilities_by_code = _score_probabilities(calibrated_scores)
        model_entropy[ranker_name] = distribution_entropy(
            list(probabilities_by_code.values())
        )
        ranked_scores = sorted(
            scores.items(),
            key=lambda item: (-item[1], item[0]),
        )[:top_k]
        candidates = []
        for rank, (code_text, ranker_score) in enumerate(ranked_scores, start=1):
            code = int(code_text)
            digits = f"{code:03d}"
            gap = (
                len(records) - 1 - last_seen[code]
                if code in last_seen
                else None
            )
            frequency = rolling_counts[code]
            if len(set(digits)) == 1:
                pattern = "Triple"
            elif len(set(digits)) == 2:
                pattern = "One pair"
            else:
                pattern = "All distinct"
            if ranker_name == "heuristic":
                reason = (
                    "Prior frequency, lag, month/day and rolling digits; "
                    f"recent {frequency}/{len(recent_records)}."
                )
            elif ranker_name == "statistical_ml":
                reason = (
                    "Smoothed prior-only lag-1 transition and positional "
                    "digit-class score."
                )
            elif ranker_name == "logistic_ml":
                reason = (
                    "Online L2-regularized multinomial logistic regression "
                    "over prior-only global, rolling and transition digit "
                    "distributions."
                )
            elif ranker_name == "random_forest":
                reason = (
                    "Random Forest digit-position model over prior-only "
                    "global, rolling, transition and calendar features."
                )
            elif ranker_name == "xgboost":
                reason = (
                    "XGBoost gradient-boosting digit-position model over "
                    "prior-only global, rolling, transition and calendar "
                    "features."
                )
            else:
                backend = (
                    "CatBoost"
                    if CATBOOST_AVAILABLE
                    else "CatBoost (HistGradientBoosting fallback)"
                )
                reason = (
                    f"{backend} digit-position model over prior-only global, "
                    "rolling, transition and calendar features."
                )
            candidates.append(
                WatchlistCandidate(
                    rank=rank,
                    code=code_text,
                    ranker_score=ranker_score,
                    gap_draws=gap,
                    rolling_frequency=frequency,
                    digit_sum=sum(int(digit) for digit in digits),
                    pattern=pattern,
                    reason=reason,
                    ranker_probability=probabilities_by_code[code_text],
                )
            )
        ranked_candidates[ranker_name] = tuple(candidates)

    return NextDrawWatchlist(
        latest_draw_date=latest_draw_date,
        tentative_target_date=target_date,
        rolling_window=rolling_window,
        rolling_observations=len(recent_records),
        heuristic=ranked_candidates["heuristic"],
        statistical_ml=ranked_candidates["statistical_ml"],
        logistic_ml=ranked_candidates["logistic_ml"],
        random_forest=ranked_candidates["random_forest"],
        xgboost=ranked_candidates["xgboost"],
        catboost=ranked_candidates["catboost"],
        temperatures=temperatures,
        model_entropy=model_entropy,
    )


def ranker_top_k(
    history_rows: Iterable[Mapping[str, object]],
    target_date: date,
    rolling_window: int = 100,
    k: int = 10,
    source_ref: Optional[str] = None,
    include_legacy: bool = False,
) -> Dict[str, Tuple[str, ...]]:
    """Return each ranker's top-K codes using only rows before target_date."""
    if isinstance(rolling_window, bool) or not isinstance(rolling_window, int) or rolling_window < 1:
        raise ValueError("rolling_window must be a positive integer.")
    if isinstance(k, bool) or not isinstance(k, int) or not 1 <= k <= CODE_COUNT:
        raise ValueError(f"k must be an integer between 1 and {CODE_COUNT}.")
    if isinstance(target_date, datetime):
        target_day = target_date.date()
    elif isinstance(target_date, date):
        target_day = target_date
    else:
        target_day = date.fromisoformat(str(target_date))

    filtered_rows = filter_rows_by_source_ref(
        history_rows,
        source_ref,
        include_legacy,
    )
    prior_records = [
        record
        for record in _ordered_records(filtered_rows)
        if record[0] < target_day
    ]
    if not prior_records:
        raise ValueError("At least one draw before target_date is required.")

    state, logistic_model, extra_rankers = _train_digit_rankers(
        prior_records,
        rolling_window,
        final_only=True,
    )
    for ranker in extra_rankers.values():
        ranker.flush()
    logistic_features = _build_logistic_features(state, target_day)
    ranked_scores = {
        "heuristic": _probabilities(_heuristic_log_scores(state, target_day)),
        "statistical_ml": _probabilities(_statistical_log_scores(state)),
        "logistic_ml": _probabilities(
            logistic_model.decision_scores(logistic_features)
        ),
    }
    for name, ranker in extra_rankers.items():
        ranked_scores[name] = _probabilities(
            ranker.decision_scores(logistic_features)
        )
    return {
        name: tuple(
            f"{code:03d}"
            for code in sorted(
                range(CODE_COUNT),
                key=lambda candidate: (-scores[candidate], candidate),
            )[:k]
        )
        for name, scores in ranked_scores.items()
    }


def walk_forward_benchmark(
    rows: Iterable[Mapping[str, object]],
    min_history: int = 100,
    rolling_window: int = 100,
    source_ref: Optional[str] = None,
    include_legacy: bool = False,
) -> BenchmarkReport:
    """Evaluate every later draw using only strictly earlier chronological draws."""
    if isinstance(min_history, bool) or not isinstance(min_history, int) or min_history < 1:
        raise ValueError("min_history must be a positive integer.")
    if isinstance(rolling_window, bool) or not isinstance(rolling_window, int) or rolling_window < 1:
        raise ValueError("rolling_window must be a positive integer.")
    records = _ordered_records(
        filter_rows_by_source_ref(rows, source_ref, include_legacy)
    )
    if len(records) <= min_history:
        raise ValueError(
            f"Need more than {min_history} draws; found {len(records)}."
        )

    state = _History()
    logistic_model = _OnlineLogisticRanker()
    extra_scores = _precompute_extra_ranker_scores(
        records,
        min_history,
        rolling_window,
    )
    for record in records[:min_history]:
        if state.total:
            logistic_model.update(
                _build_logistic_features(state, record[0]),
                record[1],
            )
        state.add(record, rolling_window)

    observations = len(records) - min_history
    hits: Dict[str, Dict[int, int]] = {
        name: {k: 0 for k in TOP_K_VALUES} for name in MODEL_NAMES[1:]
    }
    log_loss = {name: 0.0 for name in MODEL_NAMES[1:]}
    brier_score = {name: 0.0 for name in MODEL_NAMES[1:]}
    pos_match_hits: Dict[str, Dict[int, int]] = {
        name: {k: 0 for k in TOP_K_VALUES} for name in MODEL_NAMES[1:]
    }
    multiset_match_hits: Dict[str, Dict[int, int]] = {
        name: {k: 0 for k in TOP_K_VALUES} for name in MODEL_NAMES[1:]
    }
    reciprocal_rank_sum = {name: 0.0 for name in MODEL_NAMES[1:]}
    audit_rows: List[AuditRow] = []

    for target_offset, (target_date, target_code) in enumerate(
        records[min_history:]
    ):
        logistic_features = _build_logistic_features(state, target_date)
        distributions = {
            "heuristic": _probabilities(
                _heuristic_log_scores(state, target_date)
            ),
            "statistical_ml": _probabilities(_statistical_log_scores(state)),
            "logistic_ml": _probabilities(
                logistic_model.decision_scores(logistic_features)
            ),
        }
        for name, score_sequence in extra_scores.items():
            distributions[name] = _probabilities(
                score_sequence[target_offset]
            )
        ranked_codes: Dict[str, List[int]] = {}
        partial_matches: Dict[str, Tuple[Dict[int, int], Dict[int, int]]] = {}
        target_log_losses: Dict[str, float] = {}
        target_briers: Dict[str, float] = {}
        for name, probabilities in distributions.items():
            ranked = sorted(
                range(CODE_COUNT),
                key=lambda code: (-probabilities[code], code),
            )
            ranked_codes[name] = ranked
            target_rank = ranked.index(target_code)
            reciprocal_rank_sum[name] += 1.0 / (target_rank + 1)
            for k in TOP_K_VALUES:
                hits[name][k] += int(target_rank < k)
            best_pos_match, best_multiset_match = _best_partial_matches(
                ranked,
                target_code,
            )
            partial_matches[name] = (best_pos_match, best_multiset_match)
            for k in TOP_K_VALUES:
                pos_match_hits[name][k] += int(
                    best_pos_match[k] >= PARTIAL_MATCH_THRESHOLD
                )
                multiset_match_hits[name][k] += int(
                    best_multiset_match[k] >= PARTIAL_MATCH_THRESHOLD
                )
            actual_probability = probabilities[target_code]
            target_loss = -math.log(actual_probability)
            target_brier = (
                sum(probability * probability for probability in probabilities)
                - 2 * actual_probability
                + 1
            )
            log_loss[name] += target_loss
            brier_score[name] += target_brier
            target_log_losses[name] = target_loss
            target_briers[name] = target_brier
        heuristic_rank = ranked_codes["heuristic"].index(target_code) + 1
        ml_rank = ranked_codes["statistical_ml"].index(target_code) + 1
        heuristic_max_pos_match, heuristic_max_multiset_match = partial_matches[
            "heuristic"
        ]
        ml_max_pos_match, ml_max_multiset_match = partial_matches["statistical_ml"]
        logistic_rank = ranked_codes["logistic_ml"].index(target_code) + 1
        logistic_max_pos_match, logistic_max_multiset_match = partial_matches[
            "logistic_ml"
        ]
        extra_audit_fields: Dict[str, object] = {}
        for name in EXTRA_MODEL_NAMES:
            extra_rank = ranked_codes[name].index(target_code) + 1
            extra_pos, extra_multiset = partial_matches[name]
            extra_audit_fields[f"{name}_rank"] = extra_rank
            extra_audit_fields[f"{name}_hit_k"] = {
                k: extra_rank <= k for k in TOP_K_VALUES
            }
            extra_audit_fields[f"{name}_max_pos_match"] = extra_pos
            extra_audit_fields[f"{name}_max_multiset_match"] = extra_multiset
            extra_audit_fields[f"{name}_top_10"] = tuple(
                f"{code:03d}" for code in ranked_codes[name][:10]
            )
        audit_rows.append(
            AuditRow(
                draw_date=target_date,
                actual_3up=f"{target_code:03d}",
                heuristic_rank=heuristic_rank,
                heuristic_hit_k={
                    k: heuristic_rank <= k for k in TOP_K_VALUES
                },
                ml_rank=ml_rank,
                ml_hit_k={k: ml_rank <= k for k in TOP_K_VALUES},
                heuristic_top_10=tuple(
                    f"{code:03d}" for code in ranked_codes["heuristic"][:10]
                ),
                ml_top_10=tuple(
                    f"{code:03d}" for code in ranked_codes["statistical_ml"][:10]
                ),
                heuristic_max_pos_match=heuristic_max_pos_match,
                heuristic_max_multiset_match=heuristic_max_multiset_match,
                ml_max_pos_match=ml_max_pos_match,
                ml_max_multiset_match=ml_max_multiset_match,
                logistic_rank=logistic_rank,
                logistic_hit_k={
                    k: logistic_rank <= k for k in TOP_K_VALUES
                },
                logistic_max_pos_match=logistic_max_pos_match,
                logistic_max_multiset_match=logistic_max_multiset_match,
                logistic_top_10=tuple(
                    f"{code:03d}" for code in ranked_codes["logistic_ml"][:10]
                ),
                per_model_log_loss=target_log_losses,
                per_model_brier=target_briers,
                **extra_audit_fields,
            )
        )
        state.add((target_date, target_code), rolling_window)
        logistic_model.update(logistic_features, target_code)
    logistic_model.flush()

    results: Dict[str, ModelMetrics] = {}
    uniform_log_loss = math.log(CODE_COUNT)
    uniform_brier = 1 - 1 / CODE_COUNT
    results["uniform_random"] = ModelMetrics(
        hit_rates={k: k / CODE_COUNT for k in TOP_K_VALUES},
        log_loss=uniform_log_loss,
        brier_score=uniform_brier,
        z_scores={k: 0.0 for k in TOP_K_VALUES},
        p_values={k: 1.0 for k in TOP_K_VALUES},
        best_pos_match_at_k={
            k: _uniform_partial_match_rate(
                k,
                UNIFORM_POSITIONAL_MATCH2_PROBABILITY,
            )
            for k in TOP_K_VALUES
        },
        best_multiset_match_at_k={
            k: _uniform_partial_match_rate(
                k,
                UNIFORM_MULTISET_MATCH2_PROBABILITY,
            )
            for k in TOP_K_VALUES
        },
        mrr=UNIFORM_MRR,
    )
    for name in MODEL_NAMES[1:]:
        rates = {k: hits[name][k] / observations for k in TOP_K_VALUES}
        z_scores: Dict[int, float] = {}
        p_values: Dict[int, float] = {}
        for k in TOP_K_VALUES:
            chance = k / CODE_COUNT
            standard_deviation = math.sqrt(
                observations * chance * (1 - chance)
            )
            z_score = (hits[name][k] - observations * chance) / standard_deviation
            z_scores[k] = z_score
            p_values[k] = math.erfc(abs(z_score) / math.sqrt(2))
        results[name] = ModelMetrics(
            hit_rates=rates,
            log_loss=log_loss[name] / observations,
            brier_score=brier_score[name] / observations,
            z_scores=z_scores,
            p_values=p_values,
            best_pos_match_at_k={
                k: pos_match_hits[name][k] / observations
                for k in TOP_K_VALUES
            },
            best_multiset_match_at_k={
                k: multiset_match_hits[name][k] / observations
                for k in TOP_K_VALUES
            },
            mrr=reciprocal_rank_sum[name] / observations,
        )

    return BenchmarkReport(
        observations=observations,
        min_history=min_history,
        first_test_date=records[min_history][0],
        last_test_date=records[-1][0],
        results=results,
        audit_rows=tuple(audit_rows),
    )


def subperiod_drift_check(
    rows: Iterable[Mapping[str, object]],
    min_history: int = 100,
    rolling_window: int = 100,
    period_years: int = 5,
    source_ref: Optional[str] = None,
    include_legacy: bool = False,
) -> Tuple[PeriodDriftRow, ...]:
    """Evaluate prior-only Hit@10 and calibration metrics in calendar buckets."""
    if isinstance(min_history, bool) or not isinstance(min_history, int) or min_history < 1:
        raise ValueError("min_history must be a positive integer.")
    if isinstance(rolling_window, bool) or not isinstance(rolling_window, int) or rolling_window < 1:
        raise ValueError("rolling_window must be a positive integer.")
    if isinstance(period_years, bool) or not isinstance(period_years, int) or period_years < 1:
        raise ValueError("period_years must be a positive integer.")

    records = _ordered_records(
        filter_rows_by_source_ref(rows, source_ref, include_legacy)
    )
    if not records:
        raise ValueError("At least one historical draw is required.")

    first_year = records[0][0].year
    last_year = records[-1][0].year
    period_bounds: List[Tuple[int, int]] = []
    period_start = first_year
    while period_start <= last_year:
        period_end = min(period_start + period_years - 1, last_year)
        if period_years > 1 and period_end == last_year - 1:
            period_end = last_year
        period_bounds.append((period_start, period_end))
        period_start = period_end + 1

    period_data: Dict[int, Dict[str, object]] = {
        start_year: {
            "observations": 0,
            "heuristic_hits": 0,
            "ml_hits": 0,
            "logistic_hits": 0,
            "heuristic_log_loss": 0.0,
            "statistical_ml_log_loss": 0.0,
            "logistic_log_loss": 0.0,
            "heuristic_brier": 0.0,
            "statistical_ml_brier": 0.0,
            "logistic_brier": 0.0,
            "extra": {
                name: {"hits": 0, "log_loss": 0.0, "brier": 0.0}
                for name in EXTRA_MODEL_NAMES
            },
        }
        for start_year, _ in period_bounds
    }
    year_to_period = {
        year: start_year
        for start_year, end_year in period_bounds
        for year in range(start_year, end_year + 1)
    }

    state = _History()
    initial_count = min(min_history, len(records))
    for record in records[:initial_count]:
        state.add(record, rolling_window)
    logistic_warmup_state = _History()
    logistic_model = _OnlineLogisticRanker()
    for record in records[:initial_count]:
        if logistic_warmup_state.total:
            logistic_model.update(
                _build_logistic_features(logistic_warmup_state, record[0]),
                record[1],
            )
        logistic_warmup_state.add(record, rolling_window)
    extra_scores = _precompute_extra_ranker_scores(
        records,
        initial_count,
        rolling_window,
    )

    for target_offset, (target_date, target_code) in enumerate(
        records[initial_count:]
    ):
        probabilities = {
            "heuristic": _probabilities(
                _heuristic_log_scores(state, target_date)
            ),
            "statistical_ml": _probabilities(_statistical_log_scores(state)),
        }
        logistic_features = _build_logistic_features(state, target_date)
        logistic_probabilities = _probabilities(
            logistic_model.decision_scores(logistic_features)
        )
        target_ranks = {
            name: sorted(
                range(CODE_COUNT),
                key=lambda code: (-model_probabilities[code], code),
            ).index(target_code)
            + 1
            for name, model_probabilities in probabilities.items()
        }
        logistic_rank = sorted(
            range(CODE_COUNT),
            key=lambda code: (-logistic_probabilities[code], code),
        ).index(target_code)
        target_period = period_data[year_to_period[target_date.year]]
        target_period["observations"] += 1
        target_period["heuristic_hits"] += int(target_ranks["heuristic"] <= 10)
        target_period["ml_hits"] += int(target_ranks["statistical_ml"] <= 10)
        target_period["logistic_hits"] += int(logistic_rank < 10)
        for name in ("heuristic", "statistical_ml"):
            probability = probabilities[name][target_code]
            metric_name = "heuristic" if name == "heuristic" else "statistical_ml"
            target_period[f"{metric_name}_log_loss"] += -math.log(probability)
            target_period[f"{name}_brier"] += (
                sum(value * value for value in probabilities[name])
                - 2 * probability
                + 1
            )
        logistic_probability = logistic_probabilities[target_code]
        target_period["logistic_log_loss"] += -math.log(logistic_probability)
        target_period["logistic_brier"] += (
            sum(value * value for value in logistic_probabilities)
            - 2 * logistic_probability
            + 1
        )
        for name in EXTRA_MODEL_NAMES:
            model_probabilities = _probabilities(
                extra_scores[name][target_offset]
            )
            target_rank = sorted(
                range(CODE_COUNT),
                key=lambda code: (-model_probabilities[code], code),
            ).index(target_code)
            probability = model_probabilities[target_code]
            bucket = target_period["extra"][name]
            bucket["hits"] += int(target_rank < 10)
            bucket["log_loss"] += -math.log(probability)
            bucket["brier"] += (
                sum(value * value for value in model_probabilities)
                - 2 * probability
                + 1
            )
        logistic_model.update(logistic_features, target_code)
        state.add((target_date, target_code), rolling_window)

    drift_rows: List[PeriodDriftRow] = []
    for start_year, end_year in period_bounds:
        data = period_data[start_year]
        observations = int(data["observations"])
        if observations:
            heuristic_hit_10 = data["heuristic_hits"] / observations
            ml_hit_10 = data["ml_hits"] / observations
            logistic_hit_10 = data["logistic_hits"] / observations
            heuristic_log_loss = data["heuristic_log_loss"] / observations
            ml_log_loss = data["statistical_ml_log_loss"] / observations
            logistic_log_loss = data["logistic_log_loss"] / observations
            heuristic_brier = data["heuristic_brier"] / observations
            ml_brier = data["statistical_ml_brier"] / observations
            logistic_brier = data["logistic_brier"] / observations
        else:
            heuristic_hit_10 = None
            ml_hit_10 = None
            logistic_hit_10 = None
            heuristic_log_loss = None
            ml_log_loss = None
            logistic_log_loss = None
            heuristic_brier = None
            ml_brier = None
            logistic_brier = None
        extra_kwargs: Dict[str, Optional[float]] = {}
        for name in EXTRA_MODEL_NAMES:
            bucket = data["extra"][name]
            if observations:
                extra_kwargs[f"{name}_hit_10"] = bucket["hits"] / observations
                extra_kwargs[f"{name}_log_loss"] = (
                    bucket["log_loss"] / observations
                )
                extra_kwargs[f"{name}_brier"] = bucket["brier"] / observations
            else:
                extra_kwargs[f"{name}_hit_10"] = None
                extra_kwargs[f"{name}_log_loss"] = None
                extra_kwargs[f"{name}_brier"] = None
        drift_rows.append(
            PeriodDriftRow(
                period_label=f"{start_year}–{end_year}",
                start_date=date(start_year, 1, 1),
                end_date=date(end_year, 12, 31),
                observations=observations,
                heuristic_hit_10=heuristic_hit_10,
                ml_hit_10=ml_hit_10,
                expected_hit_10=10 / CODE_COUNT,
                heuristic_log_loss=heuristic_log_loss,
                ml_log_loss=ml_log_loss,
                heuristic_brier=heuristic_brier,
                ml_brier=ml_brier,
                status=(
                    "evaluated"
                    if observations >= MIN_SUBPERIOD_OBSERVATIONS
                    else "insufficient_data"
                ),
                logistic_hit_10=logistic_hit_10,
                logistic_log_loss=logistic_log_loss,
                logistic_brier=logistic_brier,
                **extra_kwargs,
            )
        )
    return tuple(drift_rows)


def format_report(report: BenchmarkReport) -> str:
    sample_sufficient = report.observations >= MIN_BENCHMARK_OBSERVATIONS
    lines = [
        "EXPERIMENTAL 3UP WALK-FORWARD BENCHMARK",
        "Historical ranking test only; not a prediction or gambling advice.",
        (
            f"Evaluated {report.observations} draws "
            f"({report.first_test_date} through {report.last_test_date}); "
            f"each score used only earlier draws after an initial "
            f"{report.min_history}-draw history."
        ),
    ]
    if not sample_sufficient:
        lines.append(
            f"INSUFFICIENT EVALUATION DRAWS: {report.observations} held-out "
            f"draws (< {MIN_BENCHMARK_OBSERVATIONS}); no model verdict is "
            "issued. A model must be tested across many prior draws before it "
            "can be judged."
        )
    lines.extend(
        [
            (
                "Rankers: uniform random reference; heuristic using prior code "
                "frequency, rolling digit counts, lagged code, month and day; "
                "smoothed empirical lag-1 transitions plus positional digit "
                "classes; online logistic; Random Forest; XGBoost; CatBoost."
            ),
            (
                "Hit@K | Log-loss (lower is better) | Multiclass Brier "
                "(lower is better; uniform = 0.999)"
            ),
        ]
    )
    for k in TOP_K_VALUES:
        lines.append(f"\nK={k} (uniform expected Hit@K: {100 * k / CODE_COUNT:.2f}%)")
        for name in MODEL_NAMES:
            metrics = report.results[name]
            if name == "uniform_random":
                note = "reference"
            elif not sample_sufficient:
                note = (
                    "verdict unavailable: insufficient held-out draws "
                    f"(need >= {MIN_BENCHMARK_OBSERVATIONS})"
                )
            elif abs(metrics.z_scores[k]) <= 1.96:
                note = (
                    "inconclusive: within approx. 95% random variance "
                    f"(two-sided p≈{metrics.p_values[k]:.3f})"
                )
            elif metrics.z_scores[k] > 0:
                note = (
                    "nominal deviation above chance (uncorrected) "
                    f"(approx. two-sided p≈{metrics.p_values[k]:.3f})"
                )
            else:
                note = (
                    "nominal deviation below chance (no edge) "
                    f"(approx. two-sided p≈{metrics.p_values[k]:.3f})"
                )
            lines.append(
                f"  {name}: {100 * metrics.hit_rates[k]:.2f}% | "
                f"{metrics.log_loss:.4f} | {metrics.brier_score:.4f} | {note}"
            )

    lines.extend(
        [
            "",
            (
                "MRR (mean reciprocal rank; higher is better; uniform "
                f"reference = {report.results['uniform_random'].mrr:.4f})"
            ),
        ]
    )
    for name in MODEL_NAMES:
        lines.append(f"  {name}: {report.results[name].mrr:.4f}")

    lines.extend(
        [
            "",
            (
                "PartialMatch@2 (baseline comparison only; not a prediction claim): "
                "share of draws where any Top-K code shares at least 2 digits "
                "with the actual 3UP."
            ),
            (
                "Positional = same digit position; multiset = unordered digit "
                "overlap. The uniform reference is approximate and assumes "
                "independent random candidates."
            ),
        ]
    )
    uniform_metrics = report.results["uniform_random"]
    for k in TOP_K_VALUES:
        lines.append(
            f"  K={k} | uniform approx: positional "
            f"{100 * uniform_metrics.best_pos_match_at_k[k]:.2f}% | multiset "
            f"{100 * uniform_metrics.best_multiset_match_at_k[k]:.2f}%"
        )
        for name in MODEL_NAMES[1:]:
            metrics = report.results[name]
            lines.append(
                f"    {name}: positional "
                f"{100 * metrics.best_pos_match_at_k[k]:.2f}% | multiset "
                f"{100 * metrics.best_multiset_match_at_k[k]:.2f}%"
            )

    nominal_above = any(
        report.results[name].p_values[k] < 0.05
        and report.results[name].z_scores[k] > 0
        for name in MODEL_NAMES[1:]
        for k in TOP_K_VALUES
    )
    nominal_below = any(
        report.results[name].p_values[k] < 0.05
        and report.results[name].z_scores[k] < 0
        for name in MODEL_NAMES[1:]
        for k in TOP_K_VALUES
    )
    if not sample_sufficient:
        conclusion = (
            f"Conclusion: insufficient held-out draws ({report.observations} < "
            f"{MIN_BENCHMARK_OBSERVATIONS}); no model can be judged yet. "
            "Evaluate each model across many chronological draws before "
            "deciding."
        )
    elif nominal_above:
        conclusion = (
            "Conclusion: at least one ranker shows a nominal uncorrected "
            "above-chance deviation; this is exploratory, uncorrected for "
            "multiple comparisons, and requires independent validation."
        )
    elif nominal_below:
        conclusion = (
            "Conclusion: no ranker shows an above-chance nominal deviation; "
            "at least one result is nominally below chance (no edge), and no "
            "useful predictability is supported."
        )
    else:
        conclusion = (
            "Conclusion: no tested ranker shows a nominal hit-rate departure "
            "from chance; results are inconclusive and do not support a claim "
            "of useful predictability."
        )
    lines.extend(
        [
            "",
            conclusion,
            (
                "The p-value is a normal approximation to a binomial sanity check "
                "assuming independent trials; it is not a formal guarantee. "
                "Log-loss and Brier scores are walk-forward evaluation summaries, "
                "not evidence of future performance."
            ),
        ]
    )
    lines.append(format_validation_diagnostics(report))
    return "\n".join(lines)


def format_coverage_report(report: CoverageReport) -> str:
    if report.min_date is None or report.max_date is None:
        date_span = "no parseable dates"
    else:
        date_span = f"{report.min_date} through {report.max_date}"
    lines = [
        "DRAW COVERAGE CHECK (ADVISORY)",
        f"Rows: {report.total_rows} | Date span: {date_span}",
        (
            f"Duplicate dates: {report.duplicate_count} | "
            f"Gap windows (>20 days): {len(report.gaps)} | "
            f"Estimated missing 1st/16th slots: {report.missing_slot_estimate}"
        ),
        (
            "Long gaps and standard-slot estimates are review signals only; "
            "Thai GLO holiday shifts are not proof of missing imports."
        ),
    ]
    for gap in report.gaps:
        lines.append(
            f"  {gap.prev_date} → {gap.next_date}: {gap.gap_days} days, "
            f"{gap.expected_missing_slots} estimated slot(s), {gap.severity}"
        )
    if report.date_anomalies:
        lines.append("Date notes:")
        lines.extend(f"  - {note}" for note in report.date_anomalies[:6])
        if len(report.date_anomalies) > 6:
            lines.append(
                f"  - {len(report.date_anomalies) - 6} additional note(s) omitted."
            )
    return "\n".join(lines)


def format_drift_report(rows: Sequence[PeriodDriftRow]) -> str:
    lines = [
        "EXPLORATORY SUB-PERIOD DRIFT CHECK",
        (
            "Each held-out draw was scored using only strictly earlier draws. "
            f"Fewer than {MIN_SUBPERIOD_OBSERVATIONS} held-out draws is "
            "marked insufficient_data."
        ),
        (
            "Period | Draws | Heuristic Hit@10 | ML Hit@10 | Expected | "
            "H Log-loss | ML Log-loss | H Brier | ML Brier | Status"
        ),
    ]
    for row in rows:
        def display_rate(value: Optional[float]) -> str:
            return "—" if value is None else f"{100 * value:.2f}%"

        def display_metric(value: Optional[float]) -> str:
            return "—" if value is None else f"{value:.4f}"

        lines.append(
            f"{row.period_label} | {row.observations} | "
            f"{display_rate(row.heuristic_hit_10)} | "
            f"{display_rate(row.ml_hit_10)} | "
            f"{100 * row.expected_hit_10:.2f}% | "
            f"{display_metric(row.heuristic_log_loss)} | "
            f"{display_metric(row.ml_log_loss)} | "
            f"{display_metric(row.heuristic_brier)} | "
            f"{display_metric(row.ml_brier)} | {row.status}"
        )
        lines.append(
            "  Logistic ML: Hit@10="
            f"{display_rate(row.logistic_hit_10)} "
            f"Log-loss={display_metric(row.logistic_log_loss)} "
            f"Brier={display_metric(row.logistic_brier)} | "
            "Random Forest: Hit@10="
            f"{display_rate(row.random_forest_hit_10)} "
            f"Log-loss={display_metric(row.random_forest_log_loss)} "
            f"Brier={display_metric(row.random_forest_brier)} | "
            "XGBoost: Hit@10="
            f"{display_rate(row.xgboost_hit_10)} "
            f"Log-loss={display_metric(row.xgboost_log_loss)} "
            f"Brier={display_metric(row.xgboost_brier)} | "
            "CatBoost: Hit@10="
            f"{display_rate(row.catboost_hit_10)} "
            f"Log-loss={display_metric(row.catboost_log_loss)} "
            f"Brier={display_metric(row.catboost_brier)}"
        )
    lines.append(format_drift_stability(rows))
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Experimentally evaluate historical 3UP ranking methods with "
            "expanding-window walk-forward testing."
        )
    )
    parser.add_argument(
        "--min-history",
        type=int,
        default=100,
        help="number of initial chronological draws before testing (default: 100)",
    )
    parser.add_argument(
        "--rolling-window",
        type=int,
        default=100,
        help="prior draws used for rolling digit statistics (default: 100)",
    )
    parser.add_argument(
        "--check-coverage",
        action="store_true",
        help="print an advisory date coverage and missing-slot summary",
    )
    parser.add_argument(
        "--drift-years",
        type=int,
        default=5,
        help="calendar years per sub-period drift bucket (default: 5)",
    )
    parser.add_argument(
        "--source-ref",
        default=None,
        help=(
            "optional source_ref filter for benchmarks (default: all stored "
            "sources, including legacy rows)"
        ),
    )
    parser.add_argument(
        "--include-legacy",
        action="store_true",
        help="compatibility flag; all stored sources are included by default",
    )
    arguments = parser.parse_args(argv)
    if arguments.drift_years < 1:
        parser.error("--drift-years must be a positive integer.")
    repository = LotteryRepository()
    if arguments.source_ref:
        rows = repository.fetch_benchmark_records(
            source_ref=arguments.source_ref
        )
        source_ref_filter: Optional[str] = arguments.source_ref
    else:
        rows = repository.fetch_benchmark_records()
        source_ref_filter = None
    if arguments.check_coverage:
        print(
            format_coverage_report(
                scan_draw_coverage(
                    rows,
                    source_ref=source_ref_filter,
                )
            )
        )
    report = walk_forward_benchmark(
        rows,
        min_history=arguments.min_history,
        rolling_window=arguments.rolling_window,
        source_ref=source_ref_filter,
    )
    print(format_report(report))
    print(
        format_drift_report(
            subperiod_drift_check(
                rows,
                min_history=arguments.min_history,
                rolling_window=arguments.rolling_window,
                period_years=arguments.drift_years,
                source_ref=source_ref_filter,
            )
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
