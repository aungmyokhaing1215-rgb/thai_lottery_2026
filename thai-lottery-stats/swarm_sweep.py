"""Exhaustive `freq_position` grid sweep (6 positions x 56 windows = 336 cells) + permutation null.

v10 idea #9 (`.scratch/v10-brainstorm/ideas/09-hypothesis-search.md`, Idea 2): enumerate the
whole bounded `freq_position` family instead of letting the LLM pick 2-4 arbitrary cells, and
gate the best cell against the sweep's own permutation null.

Grounding in this repo:
- `swarm_hypotheses._freq_params` (`swarm_hypotheses.py:35-44`) bounds `params.position` to
  int 0..5 and `params.window` to int 5..60 -> 6 x 56 = 336 cells (`WINDOWS` below).
- `swarm_hypotheses.evaluate` (`swarm_hypotheses.py:174-212`) walks forward
  `history = records[max(0, index - window):index]`, counts the digit at `position`, takes
  `max(counts)` and `counts.index(top)` (ties -> smallest digit), and reports
  `passed = digit_accuracy > 0.10` (`swarm_hypotheses.py:206-211`) — the fair per-digit chance
  line, not a selection-adjusted threshold. `grid_sweep` mirrors that loop exactly; see
  `scripts/test_swarm_sweep.py` for the parity check against `swarm_hypotheses.evaluate`.
- ADR-0010 / `docs/research/2026-11-rll-hypothesis-search.md`: a fixed threshold is not a gate
  for a searched family; the gate must be the null of the same search. `max_stat_null` builds
  that null by permuting the digit values inside each position column independently, which
  destroys per-position temporal order while keeping each column's digit marginal.

Pure stdlib; no DB, no network, no LLM. Records are 6-digit strings (synthetic in tests).
"""

import random
import re

# `swarm_hypotheses._freq_params` (`swarm_hypotheses.py:42`): window is int 5..60 inclusive.
WINDOWS = tuple(range(5, 61))  # 56 windows -> 6 positions x 56 = 336 cells
POSITIONS = 6
CHANCE = 0.10  # per-digit chance line, `swarm_hypotheses.py:206-211`
CANARY_SEED = 0  # fixed seed of the deterministic canary world

_TICKET = re.compile(r'^[0-9]{6}$')


def _clean_records(records):
    if isinstance(records, (str, bytes)) or records is None:
        raise ValueError('records must be a sequence of 6-digit strings')
    try:
        items = list(records)
    except TypeError:
        raise ValueError('records must be a sequence of 6-digit strings') from None
    clean = []
    for record in items:
        if not isinstance(record, str) or not _TICKET.fullmatch(record):
            raise ValueError(f'invalid record: {record!r}')
        clean.append(record)
    return clean


def _clean_min_history(min_history):
    if type(min_history) is not int or min_history < 0:
        raise ValueError('min_history must be a non-negative int')
    return min_history


def _clean_windows(windows):
    if isinstance(windows, (str, bytes)) or windows is None:
        raise ValueError('windows must be an iterable of positive ints')
    try:
        items = list(windows)
    except TypeError:
        raise ValueError('windows must be an iterable of positive ints') from None
    cleaned = []
    for window in items:
        if type(window) is not int or window < 1:
            raise ValueError(f'invalid window: {window!r}')
        cleaned.append(window)
    return tuple(cleaned)


def _predict_digit(history, position, window):
    """Most frequent digit at `position` in the last `window` rows of `history`; ties -> smallest digit.

    Mirrors `swarm_hypotheses.evaluate` (`counts.index(max(counts))`, line 200): an empty
    history gives all-zero counts, so the tie rule returns '0'.
    """
    counts = [0] * 10
    for record in history[-window:]:
        counts[ord(record[position]) - 48] += 1
    top = max(counts)
    return str(counts.index(top))


def grid_sweep(records, *, min_history=20, windows=WINDOWS):
    """Score every (position, window) cell of the `freq_position` grid walk-forward.

    For each position 0..5 and each window in `windows`, for every index in
    range(min_history, len(records)): predict the most frequent digit at `position` in
    records[max(0, index - window):index] (ties -> smallest digit) and compare with
    records[index][position]. Only rows strictly before `index` are used (no peeking).

    Returns:
        {'draws': max(0, len(records) - min_history),      # trials per cell
         'n_cells': len(cells),                             # 336 for the default WINDOWS
         'cells': [{'position', 'window', 'trials', 'correct', 'accuracy'}, ...],
         'max': best cell by (accuracy, correct), or None when `windows` is empty,
         'mean_accuracy': mean of the cell accuracies (0.0 when `windows` is empty)}
    """
    clean = _clean_records(records)
    min_history = _clean_min_history(min_history)
    windows = _clean_windows(windows)
    cells = []
    for position in range(POSITIONS):
        for window in windows:
            trials = 0
            correct = 0
            for index in range(min_history, len(clean)):
                history = clean[max(0, index - window):index]
                if _predict_digit(history, position, window) == clean[index][position]:
                    correct += 1
                trials += 1
            accuracy = correct / trials if trials else 0.0
            cells.append({
                'position': position,
                'window': window,
                'trials': trials,
                'correct': correct,
                'accuracy': accuracy,
            })
    best = max(cells, key=lambda cell: (cell['accuracy'], cell['correct'])) if cells else None
    mean_accuracy = (sum(cell['accuracy'] for cell in cells) / len(cells)) if cells else 0.0
    return {
        'draws': max(0, len(clean) - min_history),
        'n_cells': len(cells),
        'cells': cells,
        'max': dict(best) if best is not None else None,
        'mean_accuracy': mean_accuracy,
    }


def _permute_columns(records, seed):
    """Shuffle the digit values within each position column independently across records."""
    rng = random.Random(seed)
    columns = [[record[position] for record in records] for position in range(POSITIONS)]
    for column in columns:
        rng.shuffle(column)
    return [''.join(column[index] for column in columns) for index in range(len(records))]


def max_stat_null(records, *, min_history=20, windows=WINDOWS, permutations=20, seed=0):
    """Permutation null for the sweep's maximum cell accuracy.

    Each null world keeps every position column's multiset of digits but shuffles that
    column's digits independently across records (`random.Random(seed + k)` for world
    k = 0..permutations-1), destroying per-position temporal structure. The whole sweep is
    rerun on each null world and its maximum cell accuracy is recorded, so the null is over
    the same family that produced the observed maximum (ADR-0010: the sweep's own null is
    the gate, not a fixed threshold). Note the null cannot break a column whose values are
    all identical, so a constant column is permutation-invariant by construction.

    p_value = (1 + #{null_max >= observed_max}) / (1 + permutations); 0 permutations -> 1.0.
    Returns {'null_max': [float, ...], 'observed_max': float, 'p_value': float}.
    """
    clean = _clean_records(records)
    if type(permutations) is not int or permutations < 0:
        raise ValueError('permutations must be a non-negative int')
    observed = grid_sweep(clean, min_history=min_history, windows=windows)
    observed_max = observed['max']['accuracy'] if observed['max'] is not None else 0.0
    null_max = []
    for k in range(permutations):
        permuted = _permute_columns(clean, seed + k)
        world = grid_sweep(permuted, min_history=min_history, windows=windows)
        null_max.append(world['max']['accuracy'] if world['max'] is not None else 0.0)
    exceed = sum(1 for value in null_max if value >= observed_max)
    return {
        'null_max': null_max,
        'observed_max': observed_max,
        'p_value': (1 + exceed) / (1 + permutations),
    }


def canaries(records, *, min_history=20):
    """Canary self-test: the sweep on a column-permuted world must sit near the 0.10 chance line.

    Builds one deterministic within-column permutation (random.Random(CANARY_SEED)), runs the
    full default sweep on it and returns the mean cell accuracy. If the indexing leaked labels
    (or the tie rule drifted) this accuracy would inflate far above chance; a wide band
    [0.05, 0.20] around 0.10 catches that while tolerating finite-sample noise.
    Returns {'permuted_accuracy': float, 'ok': bool}.
    """
    clean = _clean_records(records)
    permuted = _permute_columns(clean, CANARY_SEED)
    sweep = grid_sweep(permuted, min_history=min_history)
    accuracy = sweep['mean_accuracy']
    return {'permuted_accuracy': accuracy, 'ok': 0.05 <= accuracy <= 0.20}


def pass_rule(accuracy, null_p, *, alpha=0.05):
    """Selection-adjusted gate for a sweep max: beats the chance line AND the sweep's own null."""
    return accuracy > CHANCE and null_p < alpha
