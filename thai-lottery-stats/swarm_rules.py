"""Selection-rule registry for Super Swarm / V10 ticket sets (Top #4).

All rules are pure functions of ``(probs, seed)`` so a frozen row can be replayed
exactly.  ``spread-v1`` is the production rule (``llm_god_v10.spread``); the other
entries exist so selection changes can be compared on identical inputs without
mutating any registered ``god_v10`` row.

Rules
-----
spread-v1      ``llm_god_v10.spread(probs, seed)`` for ``k == 5``; any other ``k``
               delegates to ``spread_k``.
spread-k       same greedy walk as ``llm_god_v10.spread`` (rank every ticket by
               product score with the seeded PCG64 tie-break, accept only tickets
               whose digits are unused in all six columns) stopped after ``k``
               tickets, ``1 <= k <= 10``.  ``k == 5`` is byte-identical to
               ``llm_god_v10.spread``.
argmax-v1      top-``k`` tickets by product score with the SAME seeded tie-break as
               spread (``np.random.Generator(PCG64(seed)).permutation(1_000_000)``),
               no digit-uniqueness constraint.  For ``k == 5`` this matches
               ``llm_god_v10._replay(probs, seed, 'argmax-v1')`` (= ``llm_god_v5.search``).
marginal-latin per column take the top-5 digits by marginal probability (ties ->
               smallest digit); row ``i`` = ``''.join(top[col][(i + col) % 5])``;
               ``k < 5`` slices the first ``k`` rows.  Generalised for ``k > 5`` to
               the top-``k`` digits per column with ``(i + col) % k`` so every rule
               returns ``k`` distinct 6-digit tickets for any supported ``k``.

``probs`` must be a positive 6x10 table whose rows sum to 1 (same contract as
``llm_god_v10.spread``; ``ValueError('invalid digit probabilities')`` otherwise).
"""

import math

import numpy as np

import llm_god_v10

RULES = ('spread-v1', 'argmax-v1', 'marginal-latin', 'spread-k')

_PROB_ERROR = 'invalid digit probabilities'
_K_ERROR = 'k must be an integer in 1..10'
_TICKET_ERROR = 'tickets must be 6-digit strings'


def _probs(probs) -> np.ndarray:
    """Validate and return ``probs`` as a float 6x10 array (mirrors llm_god_v10.spread)."""
    p = np.asarray(probs, dtype=float)
    if p.shape != (6, 10) or not np.all(p > 0) or not np.allclose(p.sum(1), 1):
        raise ValueError(_PROB_ERROR)
    return p


def _check_k(k) -> int:
    if isinstance(k, bool) or not isinstance(k, (int, np.integer)):
        raise ValueError(_K_ERROR)
    k = int(k)
    if not 1 <= k <= 10:
        raise ValueError(_K_ERROR)
    return k


def _scores(p: np.ndarray) -> np.ndarray:
    """Product score of every ticket 000000..999999 in lexicographic digit order."""
    scores = np.array([1.0])
    for col in p:
        scores = np.multiply.outer(scores, col).ravel()
    return scores


def _ranking(p: np.ndarray, seed: int) -> np.ndarray:
    """Ticket indices sorted by (-product score, seeded PCG64 permutation tie-break)."""
    scores = _scores(p)
    ties = np.random.Generator(np.random.PCG64(int(seed))).permutation(len(scores))
    return np.lexsort((ties, -scores))


def spread_k(probs, seed: int, k: int) -> list[str]:
    """Greedy spread-v1 walk stopped after ``k`` tickets; ``k == 5`` == llm_god_v10.spread."""
    p = _probs(probs)
    k = _check_k(k)
    if k == 5:
        return list(llm_god_v10.spread(p, int(seed)))
    used = [set() for _ in range(6)]
    picked = []
    for i in _ranking(p, seed):
        ticket = f'{int(i):06d}'
        if any(int(d) in used[col] for col, d in enumerate(ticket)):
            continue
        picked.append(ticket)
        for col, d in enumerate(ticket):
            used[col].add(int(d))
        if len(picked) == k:
            return picked
    raise ValueError(f'fewer than {k} spread tickets')


def _argmax_k(p: np.ndarray, seed: int, k: int) -> list[str]:
    return [f'{int(i):06d}' for i in _ranking(p, seed)[:k]]


def _marginal_latin(p: np.ndarray, k: int) -> list[str]:
    n = max(5, k)
    top = [
        sorted(range(10), key=lambda d: (-float(p[col][d]), d))[:n]
        for col in range(6)
    ]
    return [
        ''.join(str(top[col][(row + col) % n]) for col in range(6))
        for row in range(k)
    ]


def select_rule(rule: str, probs, seed: int, k: int = 5) -> list[str]:
    """Return ``k`` distinct 6-digit tickets from the named selection rule."""
    if rule not in RULES:
        raise ValueError('unknown selection rule: ' + str(rule))
    p = _probs(probs)
    k = _check_k(k)
    if rule == 'spread-v1':
        return list(llm_god_v10.spread(p, int(seed))) if k == 5 else spread_k(p, seed, k)
    if rule == 'spread-k':
        return spread_k(p, seed, k)
    if rule == 'argmax-v1':
        return _argmax_k(p, seed, k)
    return _marginal_latin(p, k)


def score(probs, tickets) -> float:
    """Sum over ``tickets`` of the product score ``prod_col p[col][digit]``."""
    p = _probs(probs)
    total = 0.0
    for ticket in tickets:
        if not isinstance(ticket, str) or len(ticket) != 6 or any(c not in '0123456789' for c in ticket):
            raise ValueError(_TICKET_ERROR)
        total += math.prod(float(p[col][int(c)]) for col, c in enumerate(ticket))
    return float(total)


def compare_rules(probs, seed: int) -> dict:
    """Score every rule on identical ``(probs, seed)`` with ``k = 5``.

    Returns ``{rule: {'numbers', 'score_sum', 'digit_coverage', 'digit_mass'}}`` where
    ``digit_coverage`` is the number of distinct digits used in each of the six columns
    and ``digit_mass`` is the mean over columns of the summed probability mass of the
    distinct digits used in that column (a coverage measure, not a win probability).
    """
    p = _probs(probs)
    out = {}
    for rule in RULES:
        numbers = select_rule(rule, p, seed, 5)
        columns = [[int(ticket[col]) for ticket in numbers] for col in range(6)]
        coverage = [len(set(digits)) for digits in columns]
        mass = sum(
            sum(float(p[col][d]) for d in set(digits))
            for col, digits in enumerate(columns)
        ) / 6.0
        out[rule] = {
            'numbers': numbers,
            'score_sum': score(p, numbers),
            'digit_coverage': coverage,
            'digit_mass': float(mass),
        }
    return out
