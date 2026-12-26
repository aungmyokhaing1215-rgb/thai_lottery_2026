"""Calibration audit for frozen LLM GOD V10 probability forecasts (stdlib only).

A calibration row has the shape of the frozen payload written by
``llm_god_v10.forecast`` (llm_god_v10.py:104) — ``probs`` is the 6x10 digit
probability table produced by ``_laplace``/``_mixed`` (rows sum to 1; see
llm_god_v10.py:37-41) and ``actual`` is the settled 6-digit first prize:
``{'probs': 6x10 nested list (rows sum 1), 'actual': '123456'}``.

The proper scoring rules here are the calibration half of the
adversarial-skeptic brief: log loss in bits, the Brier score, a reliability
diagram, a Dirichlet-multinomial concentration estimate, probability stacking
and a stacking-weight entropy audit. None of these touch a database, the
network or real draw history.

Null conventions (computed, not repo statistics): uniform probs (every digit
0.1) give log loss log2(10) = 3.321928094887362 bits per position and Brier
6 * ((0.1 - 1)^2 + 9 * 0.1^2) = 5.4 per draw.

Unit parity with the repo: ``llm_god_v10._comparison`` averages the same
log loss in nats and floors p at 1e-12 (llm_god_v10.py:87-88), so
``log_loss_bits(rows) * ln(2)`` equals that nats figure for the same rows.
"""
import math

__all__ = (
    'validate_rows',
    'log_loss_bits',
    'brier',
    'reliability_bins',
    'dirichlet_alpha',
    'stack',
    'weight_audit',
)

POSITIONS = 6
DIGITS = 10
TOLERANCE = 1e-6
PROB_FLOOR = 1e-12  # same floor as llm_god_v10._comparison (llm_god_v10.py:87)
ALPHA_MIN, ALPHA_MAX = 1e-3, 1e4


def _is_number(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _probs_matrix(table, label):
    """Validate one 6x10 probability table and return it as list[list[float]]."""
    if not isinstance(table, (list, tuple)) or len(table) != POSITIONS:
        raise ValueError(f'{label}: expected {POSITIONS} rows of {DIGITS} probabilities')
    out = []
    for pos, row in enumerate(table):
        if not isinstance(row, (list, tuple)) or len(row) != DIGITS:
            raise ValueError(f'{label}[{pos}]: expected {DIGITS} probabilities')
        values = []
        for digit, p in enumerate(row):
            if not _is_number(p) or p < 0:
                raise ValueError(f'{label}[{pos}][{digit}]: not a probability: {p!r}')
            values.append(float(p))
        total = sum(values)
        if abs(total - 1.0) > TOLERANCE:
            raise ValueError(f'{label}[{pos}]: row sums to {total!r}, expected 1 +- {TOLERANCE}')
        out.append(values)
    return out


def _actual_digits(value, label='actual'):
    if (
        not isinstance(value, str)
        or len(value) != POSITIONS
        or any(ch not in '0123456789' for ch in value)
    ):
        raise ValueError(f'{label}: must be a {POSITIONS}-digit string, got {value!r}')
    return value


def _parsed(rows):
    """Validate rows and return [(probs_as_floats, actual_str), ...]."""
    if not isinstance(rows, (list, tuple)):
        raise ValueError('rows must be a list of {probs, actual} dicts')
    parsed = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f'row {index}: expected a dict, got {type(row).__name__}')
        probs = _probs_matrix(row.get('probs'), f'row {index}.probs')
        actual = _actual_digits(row.get('actual'), f'row {index}.actual')
        parsed.append((probs, actual))
    return parsed


def validate_rows(rows):
    """Validate calibration rows and return them unchanged.

    Each row must be a dict carrying:
    - ``probs``: 6 rows of 10 non-negative finite probabilities, every row
      summing to 1 within 1e-6 (the frozen V10 payload layout,
      llm_god_v10.py:104);
    - ``actual``: a 6-digit string.
    Extra keys are ignored. Raises ValueError naming the first bad row.
    A list is returned as the same object; a tuple comes back as a list.
    """
    _parsed(rows)
    return rows if isinstance(rows, list) else list(rows)


def log_loss_bits(rows):
    """Mean log loss in bits: mean over rows and 6 positions of -log2 p[pos][digit].

    Lower is better; uniform probs give log2(10) = 3.321928... and a one-hot
    row on the actual digits gives 0. Probabilities are floored at 1e-12, the
    same clamp as llm_god_v10._comparison (llm_god_v10.py:87); that function
    reports the identical loss in nats (llm_god_v10.py:88), so
    ``log_loss_bits(rows) * ln(2)`` equals its ``log_loss`` for these rows.
    Raises ValueError for invalid rows or an empty list.
    """
    parsed = _parsed(rows)
    if not parsed:
        raise ValueError('log_loss_bits needs at least one row')
    total = 0.0
    for probs, actual in parsed:
        for pos, ch in enumerate(actual):
            total += -math.log2(max(probs[pos][int(ch)], PROB_FLOOR))
    return total / (len(parsed) * POSITIONS)


def brier(rows):
    """Mean Brier score: mean over rows of sum_pos sum_digit (p - y)^2.

    y is 1 at the actual digit of that position and 0 at the other nine.
    Lower is better; uniform probs give 6 * ((0.1 - 1)^2 + 9 * 0.1^2) = 5.4
    and a one-hot row on the actual digits gives 0. Raises ValueError for
    invalid rows or an empty list.
    """
    parsed = _parsed(rows)
    if not parsed:
        raise ValueError('brier needs at least one row')
    total = 0.0
    for probs, actual in parsed:
        for pos, ch in enumerate(actual):
            want = int(ch)
            for digit, p in enumerate(probs[pos]):
                total += (p - (1.0 if digit == want else 0.0)) ** 2
    return total / len(parsed)


def reliability_bins(rows, n_bins=10):
    """Reliability-diagram bins over every (row, position, digit) cell.

    Each cell is p = probs[row][pos][digit] with y = 1 when digit equals
    actual[pos]. Cells are bucketed by p into ``n_bins`` equal-width bins
    spanning [0, 1]: bin k covers [k/n_bins, (k+1)/n_bins) and p == 1.0 joins
    the last bin. Empty bins are dropped. Returns ascending dicts
    ``{'lo', 'hi', 'n', 'mean_p', 'mean_y', 'gap'}`` where
    ``gap = mean_y - mean_p`` (observed frequency minus forecast; negative is
    over-confident, positive is under-confident). The ``n`` values sum to
    rows * 6 * 10. Raises ValueError for invalid rows or a bad n_bins; an
    empty row list yields [].
    """
    if isinstance(n_bins, bool) or not isinstance(n_bins, int) or n_bins < 1:
        raise ValueError('n_bins must be a positive integer')
    parsed = _parsed(rows)
    buckets = [[] for _ in range(n_bins)]
    for probs, actual in parsed:
        for pos, ch in enumerate(actual):
            want = int(ch)
            for digit, p in enumerate(probs[pos]):
                k = min(n_bins - 1, max(0, int(p * n_bins + 1e-12)))
                buckets[k].append((p, 1.0 if digit == want else 0.0))
    out = []
    for k, cells in enumerate(buckets):
        if not cells:
            continue
        n = len(cells)
        mean_p = sum(p for p, _ in cells) / n
        mean_y = sum(y for _, y in cells) / n
        out.append({
            'lo': k / n_bins,
            'hi': (k + 1) / n_bins,
            'n': n,
            'mean_p': mean_p,
            'mean_y': mean_y,
            'gap': mean_y - mean_p,
        })
    return out


def dirichlet_alpha(counts):
    """Method-of-moments Dirichlet concentration for digit counts.

    ``counts`` is a list of non-negative numbers: one position's 10 digit
    counts, or a flattened list (K = len(counts)). With n = sum(counts),
    p_i = count_i / n, p_bar = 1 / K and var = the population variance of the
    p_i over the K categories:
        alpha = p_bar * (1 - p_bar) / var - 1 - n
    clamped to [1e-3, 1e4]. All-equal counts (var == 0) or n == 0 mean pure
    uniform and return 1e4. Raises ValueError for an empty list or negative
    / non-numeric counts.
    """
    if not isinstance(counts, (list, tuple)) or not counts:
        raise ValueError('counts must be a non-empty list of non-negative numbers')
    values = []
    for index, count in enumerate(counts):
        if not _is_number(count) or count < 0:
            raise ValueError(f'counts[{index}]: expected a non-negative number, got {count!r}')
        values.append(float(count))
    n = sum(values)
    if n <= 0:
        return float(ALPHA_MAX)
    k = len(values)
    p_bar = 1.0 / k
    probs = [value / n for value in values]
    var = sum((p - p_bar) ** 2 for p in probs) / k
    if var == 0.0:
        return float(ALPHA_MAX)
    alpha = p_bar * (1.0 - p_bar) / var - 1.0 - n
    return max(float(ALPHA_MIN), min(float(ALPHA_MAX), alpha))


def _weight_index(key):
    if isinstance(key, bool):
        return None
    if isinstance(key, int):
        return key
    if isinstance(key, str):
        text = key.strip()
        if text.isdigit():
            return int(text)
    return None


def _weight(value, label):
    if not _is_number(value) or value < 0:
        raise ValueError(f'{label}: expected a non-negative finite weight, got {value!r}')
    return float(value)


def stack(probs_list, weights):
    """Weighted average of two or more 6x10 probability tables.

    ``weights`` is a list/tuple parallel to ``probs_list``, or a dict mapping
    table index -> weight (integer or digit-string keys; an omitted index
    counts as weight 0). Weights are normalised to sum 1. Raises ValueError
    for fewer than two tables, a weight length/shape mismatch, unknown or
    duplicate dict indices, negative/non-finite weights, all-zero weights, or
    a table that is not 6x10 probabilities (rows summing to 1 within 1e-6).
    Returns a 6x10 nested list of floats whose rows sum to 1.
    """
    if not isinstance(probs_list, (list, tuple)) or len(probs_list) < 2:
        raise ValueError('stack needs at least two probability tables')
    count = len(probs_list)
    if isinstance(weights, dict):
        raw = [0.0] * count
        seen = set()
        for key, value in weights.items():
            index = _weight_index(key)
            if index is None or not 0 <= index < count:
                raise ValueError(f'weights: index {key!r} out of range for {count} tables')
            if index in seen:
                raise ValueError(f'weights: duplicate index {key!r}')
            seen.add(index)
            raw[index] = _weight(value, f'weights[{key!r}]')
    elif isinstance(weights, (list, tuple)):
        if len(weights) != count:
            raise ValueError(f'weights: expected {count} values, got {len(weights)}')
        raw = [_weight(value, f'weights[{i}]') for i, value in enumerate(weights)]
    else:
        raise ValueError('weights must be a list/tuple or a dict of index -> weight')
    total = sum(raw)
    if total == 0.0:
        raise ValueError('weights sum to 0')
    norm = [value / total for value in raw]
    tables = [_probs_matrix(table, f'probs_list[{i}]') for i, table in enumerate(probs_list)]
    out = [[0.0] * DIGITS for _ in range(POSITIONS)]
    for table, weight in zip(tables, norm):
        if weight == 0.0:
            continue
        for pos in range(POSITIONS):
            for digit in range(DIGITS):
                out[pos][digit] += weight * table[pos][digit]
    return out


def weight_audit(rows):
    """Summarise frozen stacking weights across rows.

    ``rows`` are frozen forecast dicts (the god_v10.forecast payload,
    llm_god_v10.py:104) each carrying ``weights`` = {source: float}; sources
    V10 itself uses are ``llm_god_v10.NAMES``. A source absent from a row
    counts as weight 0 in that row. Returns:
      - ``rows``: number of rows;
      - ``mean_weights``: {source: mean raw weight};
      - ``share``: mean weights normalised to sum 1;
      - ``top``: source with the largest share (ties -> lexicographically
        smallest name);
      - ``entropy_bits``: -sum share * log2 share over positive shares
        (0.0 for one source, 1.0 for two sources at 0.5/0.5).
    No rows gives {'rows': 0, 'mean_weights': {}, 'share': {}, 'top': None,
    'entropy_bits': 0.0}. Raises ValueError for a non-dict row, a missing or
    empty ``weights`` mapping, a bad source name or weight, or mean weights
    summing to 0.
    """
    if not isinstance(rows, (list, tuple)):
        raise ValueError('rows must be a list of frozen forecast dicts')
    if not rows:
        return {'rows': 0, 'mean_weights': {}, 'share': {}, 'top': None, 'entropy_bits': 0.0}
    sources = []
    totals = {}
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f'row {index}: expected a dict')
        weights = row.get('weights')
        if not isinstance(weights, dict) or not weights:
            raise ValueError(f'row {index}: weights must be a non-empty dict of source -> weight')
        for source, value in weights.items():
            if not isinstance(source, str) or not source:
                raise ValueError(f'row {index}: weight source must be a non-empty string, got {source!r}')
            weight = _weight(value, f'row {index} weights[{source!r}]')
            if source not in totals:
                sources.append(source)
                totals[source] = 0.0
            totals[source] += weight
    n = len(rows)
    mean_weights = {source: totals[source] / n for source in sources}
    grand = sum(mean_weights.values())
    if grand <= 0.0:
        raise ValueError('mean weights sum to 0')
    share = {source: mean_weights[source] / grand for source in sources}
    top = max(sorted(sources), key=lambda source: share[source])
    entropy_bits = -sum(value * math.log2(value) for value in share.values() if value > 0)
    if entropy_bits == 0.0:
        entropy_bits = 0.0  # normalise -0.0 from a single source at share 1.0
    return {
        'rows': n,
        'mean_weights': mean_weights,
        'share': share,
        'top': top,
        'entropy_bits': entropy_bits,
    }
