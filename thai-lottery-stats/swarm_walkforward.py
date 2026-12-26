"""Walk-forward evaluation for the Super Swarm predictor.

Each target draw is predicted using only the records strictly before it
(`records[:i]`) - no peeking at the outcome being scored.
"""
import operator
import re

from swarm_stats import EXPECTED_PER_DRAW, matched_positions, wilson

TICKETS_PER_DRAW = 5
_TICKET = re.compile(r'[0-9]{6}')


def _is_ticket(value):
    return isinstance(value, str) and _TICKET.fullmatch(value) is not None


def _check_records(records):
    items = list(records)
    for index, value in enumerate(items):
        if not _is_ticket(value):
            raise ValueError(f'record {index} is not a 6-digit string: {value!r}')
    return items


def _check_predictions(preds):
    if isinstance(preds, (str, bytes)):
        raise ValueError('predictor must return a list of five 6-digit tickets')
    try:
        tickets = list(preds)
    except TypeError:
        raise ValueError('predictor must return a list of five 6-digit tickets')
    if len(tickets) != TICKETS_PER_DRAW:
        raise ValueError(f'predictor must return {TICKETS_PER_DRAW} tickets, got {len(tickets)}')
    for value in tickets:
        if not _is_ticket(value):
            raise ValueError(f'predictor returned an invalid ticket: {value!r}')
    if len(set(tickets)) != len(tickets):
        raise ValueError('predictor tickets must be distinct')
    return tickets


def _check_targets(targets, count):
    indices = []
    for raw in targets:
        if isinstance(raw, bool):
            raise ValueError(f'target index is not an integer: {raw!r}')
        try:
            index = operator.index(raw)
        except TypeError:
            raise ValueError(f'target index is not an integer: {raw!r}')
        if not 0 <= index < count:
            raise ValueError(f'target index out of range: {raw!r}')
        indices.append(index)
    return indices


def walk_forward(records, predictor, *, seed, settings=None, min_history=20, targets=None):
    """Score `predictor` on each target index against actual `records`.

    `records` are chronological 6-digit strings; `predictor(history, seed)`
    receives only `records[:i]` plus `seed` and must return five distinct
    6-digit tickets per draw.
    """
    records = _check_records(records)
    count = len(records)
    if targets is None:
        indices = _check_targets(range(int(min_history), count), count)
    else:
        indices = _check_targets(targets, count)

    draws = 0
    ticket_hits = 0
    draw_hits = 0
    matched_counts = [0] * 7
    for index in indices:
        tickets = _check_predictions(predictor(list(records[:index]), seed))
        actual = records[index]
        if actual in tickets:
            draw_hits += 1
            ticket_hits += sum(1 for ticket in tickets if ticket == actual)
        matched = max(matched_positions(actual, ticket) for ticket in tickets)
        matched_counts[matched] += 1
        draws += 1

    ci = wilson(draw_hits, draws)
    return {
        'draws': draws,
        'ticket_hits': ticket_hits,
        'draw_hits': draw_hits,
        'hit_rate': (draw_hits / draws) if draws else None,
        'expected': draws * EXPECTED_PER_DRAW,
        'ci95': list(ci) if ci is not None else None,
        'matched_counts': matched_counts,
        'seed': seed,
        'settings': settings,
        'records_count': count,
    }
