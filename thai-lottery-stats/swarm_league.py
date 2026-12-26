"""GOD League honesty helpers: leaderboard, PBO/CSCV and the family-wise null.

Pure stdlib functions over already-frozen per-draw scores — no DB, no
network, no real data.  Four helpers:

* ``binomial_upper`` — exact one-sided binomial tail (no normal
  approximation), the same tail as ``llm_god_v7._binomial_tail``
  (llm_god_v7.py:51-63).
* ``leaderboard`` — one table across entrants, ordered by proper score
  (per-draw log loss, lower = better; uniform digit log loss is ln 10)
  and never by prize-1 hits ("rank by proper score, not by luck",
  IDEAS-RANKED.md Top-10 #10 / idea 26-2).  Hits stay on the row with
  their expected value and a family-deflated exact p-value; the expected
  per-draw hit rate is ``swarm_stats.EXPECTED_PER_DRAW`` (swarm_stats.py:5:
  5 distinct tickets vs a 6-digit first prize = 5/1,000,000).
* ``pbo`` — probability of backtest overfitting via combinatorially
  symmetric cross-validation (idea 20-2: Bailey/Borwein/Lopez de Prado/Zhu).
  It measures whether the in-sample winner is a stable choice, not
  whether any entrant beats uniform.
* ``family_any_pass_prob`` — what the current "any hit passes the gate"
  rule costs when ``family`` entrants are tried on the same draws.
"""
import itertools
import math
import operator
from collections.abc import Mapping

from swarm_stats import EXPECTED_PER_DRAW

# 5 distinct tickets against a six-digit first prize (swarm_stats.py:5).
DEFAULT_HIT_PROB = EXPECTED_PER_DRAW


def _clamp_prob(p):
    p = float(p)
    if math.isnan(p):
        raise ValueError(f'p must be a number, got {p!r}')
    return min(1.0, max(0.0, p))


def _finite_or_none(value):
    """Coerce to a finite float; None/NaN/inf become None (missing)."""
    if value is None:
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def binomial_upper(k, n, p) -> float:
    """Exact one-sided binomial upper tail P(X >= k) for X ~ Binomial(n, p).

    Sum_{j=k..n} C(n, j) * p**j * (1-p)**(n-j), evaluated in log space
    with lgamma so large n does not overflow (mirrors the tail already in
    llm_god_v7._binomial_tail, llm_god_v7.py:51-63; same exact tail as the
    t13 data_audit helper).

    Edge contract: k <= 0 -> 1.0; n <= 0 or k > n -> 0.0; p is clamped to
    [0, 1] (p == 0 -> 0.0 for k >= 1, p == 1 -> 1.0 for k <= n).
    """
    if isinstance(k, bool) or isinstance(n, bool):
        raise ValueError('k and n must be integers')
    try:
        k = operator.index(k)
        n = operator.index(n)
    except TypeError:
        raise ValueError('k and n must be integers') from None
    if k <= 0:
        return 1.0
    if n <= 0 or k > n:
        return 0.0
    p = _clamp_prob(p)
    if p <= 0.0:
        return 0.0
    if p >= 1.0:
        return 1.0
    log_p, log_q = math.log(p), math.log1p(-p)
    logs = [math.lgamma(n + 1) - math.lgamma(j + 1) - math.lgamma(n - j + 1)
            + j * log_p + (n - j) * log_q for j in range(k, n + 1)]
    peak = max(logs)
    tail = math.fsum(math.exp(value - peak) for value in logs)
    return min(1.0, math.exp(peak) * tail)


def _leaderboard_key(row):
    """Sort: log_loss rows first (ascending), then p_value, then name."""
    log_loss = row.get('log_loss')
    p_value = row.get('p_value')
    return (
        0 if log_loss is not None else 1,
        log_loss if log_loss is not None else 0.0,
        p_value if p_value is not None else math.inf,
        row.get('name', ''),
    )


def leaderboard(entries) -> dict:
    """Score and rank league entrants measured on the same settled draws.

    ``entries``: list of mappings
    ``{'name': str, 'draws': int, 'hits': int, 'expected': float|None,
    'log_loss': float|None}`` where ``expected`` is the null expectation
    ``draws * EXPECTED_PER_DRAW`` (swarm_stats.py:5) and ``log_loss`` is
    the mean per-draw digit log loss (lower = better; uniform = ln 10).

    For every entry the returned row copy gains:
      * ``p_value``  = ``binomial_upper(hits, draws, min(1, expected/draws))``
        when ``expected`` is present and > 0 and ``draws`` > 0, else None;
      * ``excess``   = ``hits - expected`` (None when expected is missing);
      * ``family_p`` = ``min(1, p_value * len(entries))`` — a Bonferroni
        deflation over the whole entrant family (None when p_value is None);
      * ``rank``     = 1-based position after sorting.

    Sort order (idea 26-2: hits are displayed, never used to order):
    entries carrying a ``log_loss`` (finite) come first ascending, then by
    ``p_value`` ascending (None last), then by ``name``; entries without a
    ``log_loss`` follow ordered by ``p_value`` ascending (None last), then
    ``name``.

    Returns ``{'n': len(entries), 'rows': [...],
    'best_by_log_loss': name | None}`` (``None`` when no row has a
    log_loss).  Non-finite ``expected``/``log_loss`` are treated as missing;
    negative draws/hits raise ValueError.
    """
    items = list(entries)
    family = len(items)
    rows = []
    for index, entry in enumerate(items):
        if not isinstance(entry, Mapping):
            raise ValueError(f'entry {index} must be a mapping: {entry!r}')
        for field in ('name', 'draws', 'hits'):
            if field not in entry:
                raise ValueError(f'entry {index} is missing {field!r}')
        name = entry['name']
        if not isinstance(name, str) or not name:
            raise ValueError(f'entry {index} name must be a non-empty string')
        if isinstance(entry['draws'], bool) or isinstance(entry['hits'], bool):
            raise ValueError(f'entry {name!r}: draws and hits must be integers')
        draws = int(entry['draws'])
        hits = int(entry['hits'])
        if draws < 0 or hits < 0:
            raise ValueError(f'entry {name!r}: draws and hits must be >= 0')
        expected = _finite_or_none(entry.get('expected'))
        log_loss = _finite_or_none(entry.get('log_loss'))
        if expected is None:
            excess = None
            p_value = None
        else:
            excess = hits - expected
            if expected > 0 and draws > 0:
                p_value = binomial_upper(hits, draws, min(1.0, expected / draws))
            else:
                p_value = None
        family_p = min(1.0, p_value * family) if p_value is not None else None
        row = dict(entry)
        row.update(name=name, draws=draws, hits=hits, expected=expected,
                   log_loss=log_loss, excess=excess, p_value=p_value,
                   family_p=family_p)
        rows.append(row)

    rows.sort(key=_leaderboard_key)
    for rank, row in enumerate(rows, start=1):
        row['rank'] = rank
    best_by_log_loss = next(
        (row['name'] for row in rows if row['log_loss'] is not None), None)
    return {'n': family, 'rows': rows, 'best_by_log_loss': best_by_log_loss}


def _oos_rank(oos_means, best):
    """Rank of column `best` among all columns, 1 = highest OOS mean.

    Ties count as half: 1 + #{strictly higher} + 0.5 * #{other ties}.
    """
    target = oos_means[best]
    strictly_better = sum(1 for value in oos_means if value > target)
    tied = sum(1 for index, value in enumerate(oos_means)
               if index != best and value == target)
    return 1.0 + strictly_better + 0.5 * tied


def pbo(matrix, *, s=8) -> dict:
    """Probability of backtest overfitting (CSCV) over a T x N score matrix.

    ``matrix``: T chronological observations (rows) x N competing configs
    (columns); higher value = better for that observation (e.g. -log loss
    or matched-digit counts).  Build it from frozen pre-draw records; this
    function is read-only.

    Procedure (idea 20-2, Bailey/Borwein/Lopez de Prado/Zhu CSCV):
      1. split the first floor(T/s)*s rows into ``s`` contiguous blocks
         (the trailing T % s rows are dropped, never reshuffled);
      2. for each combination of ``s//2`` blocks as the in-sample (IS) half
         and the remaining blocks as out-of-sample (OOS): pick the column
         with the highest IS mean;
      3. its OOS rank among all N columns: 1 + #(strictly higher OOS mean)
         + 0.5 * #(tied OOS mean) (midrank; 1 = best);
      4. relative rank ``omega = (N + 1 - rank) / (N + 1)`` (1 = worst,
         the CSCV convention so that ``logit(omega) <= 0`` means the IS
         winner landed at or below the OOS median); the split overfits
         when ``omega <= 0.5``;
      5. PBO = share of splits that overfit.

    Note on the wording of the W4 contract: it sketches
    ``omega = rank/(N+1); PBO = mean(omega <= 0.5)`` with "1 = best".
    Taken literally that counts a dominant column as overfitting, which
    contradicts both the idea spec ("the share of splits where the
    in-sample winner falls below the out-of-sample median") and the
    contract's own expected test (dominant column -> 0.0).  With
    ``omega = (N + 1 - rank)/(N + 1)`` the formula ``mean(omega <= 0.5)``
    is the same quantity after relabelling the rank direction.

    Pure noise gives PBO ~ 0.5 (for even N exactly half the ranks qualify,
    so E[PBO] = 0.5; for odd N the median rank counts as a failure, so
    E[PBO] = (N+1)/(2N)); a genuinely dominant config gives ~ 0.  PBO
    answers "is the winner a stable choice?", never "does anyone beat
    uniform?".

    Returns ``{'pbo': float, 'splits': int, 'n_configs': int,
    'n_observations': int}`` — ``splits`` = C(s, s//2) evaluated splits,
    ``n_configs`` = N, ``n_observations`` = T (rows supplied, including
    any dropped remainder).  Raises ValueError when ``s`` is odd or < 2,
    T < 2*s, N < 2, or the matrix is empty/ragged.
    """
    if isinstance(s, bool):
        raise ValueError(f's must be an even integer >= 2, got {s!r}')
    try:
        s = operator.index(s)
    except TypeError:
        raise ValueError(f's must be an even integer >= 2, got {s!r}') from None
    if s < 2 or s % 2:
        raise ValueError(f's must be an even integer >= 2, got {s!r}')
    rows = [[float(value) for value in row] for row in matrix]
    total = len(rows)
    if total == 0:
        raise ValueError('matrix is empty')
    widths = {len(row) for row in rows}
    if len(widths) != 1:
        raise ValueError('matrix rows must all have the same length')
    n_configs = widths.pop()
    if n_configs < 2:
        raise ValueError(f'need at least 2 configs (columns), got {n_configs}')
    if total < s * 2:
        raise ValueError(
            f'need at least {s * 2} observations for {s} blocks, got {total}')

    block_size = total // s
    blocks = [rows[index * block_size:(index + 1) * block_size]
              for index in range(s)]

    splits = 0
    overfit = 0
    for combo in itertools.combinations(range(s), s // 2):
        in_sample = set(combo)
        is_rows, oos_rows = [], []
        for index in range(s):
            (is_rows if index in in_sample else oos_rows).extend(blocks[index])
        is_means = [math.fsum(row[column] for row in is_rows) / len(is_rows)
                    for column in range(n_configs)]
        oos_means = [math.fsum(row[column] for row in oos_rows) / len(oos_rows)
                     for column in range(n_configs)]
        best = max(range(n_configs), key=lambda column: (is_means[column], -column))
        rank = _oos_rank(oos_means, best)
        omega = (n_configs + 1 - rank) / (n_configs + 1)
        splits += 1
        if omega <= 0.5:
            overfit += 1
    return {
        'pbo': overfit / splits,
        'splits': splits,
        'n_configs': n_configs,
        'n_observations': total,
    }


def family_any_pass_prob(draws, family=20, *, hit_prob=DEFAULT_HIT_PROB) -> float:
    """P(at least one entrant 'passes') across `family` entrants on `draws` draws.

    The current Super Swarm gate passes an entrant as soon as one draw has
    a hit (``draw_hits > 0``, swarm_select.py:55).  With ``family``
    independent entrants the number of independent draw-chances is
    ``draws * family``, each hitting with probability ``hit_prob``, so

        family_any_pass_prob = 1 - (1 - hit_prob) ** (draws * family)

    evaluated as ``-expm1(draws * family * log1p(-hit_prob))`` for
    precision.  ``hit_prob`` defaults to EXPECTED_PER_DRAW = 5/1,000,000
    (swarm_stats.py:5).  Negative ``draws``/``family`` or a ``hit_prob``
    outside [0, 1] raise ValueError.
    """
    if isinstance(draws, bool) or isinstance(family, bool):
        raise ValueError('draws and family must be integers')
    try:
        draws = operator.index(draws)
        family = operator.index(family)
    except TypeError:
        raise ValueError('draws and family must be integers') from None
    if draws < 0:
        raise ValueError(f'draws must be >= 0, got {draws}')
    if family < 0:
        raise ValueError(f'family must be >= 0, got {family}')
    p = float(hit_prob)
    if math.isnan(p) or not 0.0 <= p <= 1.0:
        raise ValueError(f'hit_prob must be in [0, 1], got {hit_prob!r}')
    attempts = draws * family
    if attempts == 0 or p == 0.0:
        return 0.0
    if p == 1.0:
        return 1.0
    return min(1.0, -math.expm1(attempts * math.log1p(-p)))
