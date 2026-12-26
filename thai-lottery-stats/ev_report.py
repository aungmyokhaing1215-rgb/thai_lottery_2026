"""Baht expected-value report for Thai government lottery tickets (Top #2).

The prize table mirrors ``static/buyplan-ui.js:90`` (``BP_TICKET_PRIZES``); the
expected return mirrors ``static/buyplan-ui.js:91``
(``BP_TICKET_EXPECTED_RETURN = 48``) and the derivation in
``static/buyplan-ui.js:86-89``::

    6,000,000 + 2×100,000 + 5×200,000 + 10×80,000 + 50×40,000 + 100×20,000
      + 2×1,000×4,000 [เลขหน้า 3 ตัว] + 2×1,000×4,000 [เลขท้าย 3 ตัว]
      + 10,000×2,000 [เลขท้าย 2 ตัว] = 48,000,000 / 1,000,000 = 48 baht per ticket

at an 80-baht ticket price (``static/buyplan-ui.js:6`` ``ticketPrice:80``), i.e.
−40% expected per ticket.  Every function is pure: nothing here reads real draw
data, a database, the network, or an LLM.

Settlement mirrors ``bpResolveTicket`` in ``static/buyplan-ui.js:161-196``:
prizes stack across independent categories, only exact digit strings of the
required width count as present, and missing columns are misses (the JS
``unverifiable`` flag is intentionally outside this slice's return shape).
"""

import math
import re
from collections.abc import Mapping

# static/buyplan-ui.js:6  BP_DEFAULT_CONFIG.ticketPrice = 80
TICKET_PRICE = 80.0
# static/buyplan-ui.js:91 BP_TICKET_EXPECTED_RETURN = 48 (derivation at lines 86-89)
EXPECTED_RETURN = 48.0

# static/buyplan-ui.js:90 BP_TICKET_PRIZES — (tier, Thai label, baht prize, per-ticket probability).
# Probabilities come from the government lottery structure: 1,000,000 six-digit numbers;
# หน้า3/ท้าย3 have 2 winning triples out of 1,000 each; ท้าย2 has 1 winning pair out of 100.
TIERS = (
    ('prize1', 'รางวัลที่ 1', 6_000_000, 1 / 1_000_000),
    ('near1', 'ข้างเคียงที่ 1', 100_000, 2 / 1_000_000),
    ('prize2', 'รางวัลที่ 2', 200_000, 5 / 1_000_000),
    ('prize3', 'รางวัลที่ 3', 80_000, 10 / 1_000_000),
    ('prize4', 'รางวัลที่ 4', 40_000, 50 / 1_000_000),
    ('prize5', 'รางวัลที่ 5', 20_000, 100 / 1_000_000),
    ('front3', 'เลขหน้า 3 ตัว', 4_000, 2 / 1_000),
    ('back3', 'เลขท้าย 3 ตัว', 4_000, 2 / 1_000),
    ('bottom2', 'เลขท้าย 2 ตัว', 2_000, 1 / 100),
)

_TIER_BY_KEY = {tier: (label, amount) for tier, label, amount, _prob in TIERS}
_DIGITS = {width: re.compile(rf'[0-9]{{{width}}}') for width in (2, 3, 6)}


def ticket_ev(price=TICKET_PRICE) -> float:
    """Gross expected payout per ticket: Σ probability × prize == 48.0 baht.

    ``price`` is accepted to mirror the JS ``bpComputeTicketEv`` ticket-price
    call shape; the prize-table expectation is independent of the stake (the
    price enters the net figure in ``edge_required`` and ``portfolio_summary``).
    """
    return float(sum(prize * prob for _tier, _label, prize, prob in TIERS))


def tier_breakdown() -> list[dict]:
    """Per-tier rows: tier key, Thai label, prize baht, probability, expected baht."""
    return [
        {
            'tier': tier,
            'label': label,
            'prize': prize,
            'probability': prob,
            'expected': prize * prob,
        }
        for tier, label, prize, prob in TIERS
    ]


def edge_required(price=TICKET_PRICE) -> dict:
    """Likelihood-ratio edge a ticket must have over uniform to break even.

    At 80 baht: lr = price / 48 ≈ 1.6667, bits = log2(lr) ≈ 0.7370 per ticket.
    """
    if price <= 0:
        raise ValueError('price must be positive')
    expected = ticket_ev(price)
    lr = float(price) / expected
    return {
        'price': float(price),
        'expected_return': EXPECTED_RETURN,
        'ticket_ev': expected,
        'lr': lr,
        'bits': math.log2(lr),
    }


def _ticket_list(numbers) -> list[str]:
    """Validate a draw's ticket iterable (6-digit strings only)."""
    if numbers is None or isinstance(numbers, (str, bytes)):
        raise ValueError('numbers must be an iterable of 6-digit ticket strings')
    try:
        items = list(numbers)
    except TypeError:
        raise ValueError('numbers must be an iterable of 6-digit ticket strings') from None
    for item in items:
        if not isinstance(item, str) or _DIGITS[6].fullmatch(item) is None:
            raise ValueError('numbers must be an iterable of 6-digit ticket strings')
    return items


def portfolio_summary(numbers, price=TICKET_PRICE) -> dict:
    """Aggregate one draw's tickets: spend, expected return, expected net, edge needed."""
    tickets = len(_ticket_list(numbers))
    spend = tickets * float(price)
    expected_return = tickets * EXPECTED_RETURN
    expected_net = tickets * (EXPECTED_RETURN - float(price))
    edge_needed_lr = (
        spend / expected_return if expected_return else float(price) / EXPECTED_RETURN
    )
    return {
        'tickets': tickets,
        'spend': spend,
        'expected_return': expected_return,
        'expected_net': expected_net,
        'edge_needed_lr': edge_needed_lr,
    }


def _exact(value, width: int) -> bool:
    """JS bpResolveTicket exact(v, width): a str of exactly ``width`` digits."""
    return isinstance(value, str) and _DIGITS[width].fullmatch(value) is not None


def _valid_values(actual: Mapping, fields, width: int) -> list[str]:
    """JS columnGroup(fields, width).valid: fields whose value is an exact digit string."""
    valid: list[str] = []
    for field in fields:
        value = actual.get(field)
        if isinstance(value, str) and _DIGITS[width].fullmatch(value) is not None:
            valid.append(value)
    return valid


def _parse_prize_list(value) -> list[str]:
    """JS parseList(...).valid: whitespace tokens that are 6-digit strings, de-duplicated."""
    if not isinstance(value, str):
        return []
    valid: list[str] = []
    for token in value.split():
        if _exact(token, 6) and token not in valid:
            valid.append(token)
    return valid


def _pad_ticket(value) -> str:
    """Mirror static/buyplan-ui.js:420 bpPad(v, 6): String(v).padStart(6, '0').slice(-6)."""
    text = '' if value is None else str(value)
    return text.rjust(6, '0')[-6:]


def settle_ticket(ticket: str, actual: dict) -> dict:
    """Resolve one ticket against a draw_history-style row (bpResolveTicket rules).

    ``actual`` keys: prize1, front3_1/2, back3_1/2, bottom2, near1_1/2,
    prize2_1..5, prize3_1..10, prize4 (whitespace-separated 50-ticket list), and
    prize5 (same, 100).  Returns ``{'wins': [{'tier', 'label', 'amount'}], 'total': float}``
    in the JS winning order: prize1, front3, back3, bottom2, near1, prize2,
    prize3, prize4, prize5.  Wins stack across independent categories.
    """
    if actual is None:
        actual = {}
    if not isinstance(actual, Mapping):
        raise ValueError('actual must be a draw row mapping')

    t = _pad_ticket(ticket)
    wins: list[dict] = []

    def add(tier: str) -> None:
        label, amount = _TIER_BY_KEY[tier]
        wins.append({'tier': tier, 'label': label, 'amount': amount})

    if _exact(actual.get('prize1'), 6) and t == actual.get('prize1'):
        add('prize1')
    if t[:3] in _valid_values(actual, ('front3_1', 'front3_2'), 3):
        add('front3')
    if t[-3:] in _valid_values(actual, ('back3_1', 'back3_2'), 3):
        add('back3')
    if _exact(actual.get('bottom2'), 2) and actual.get('bottom2') == t[-2:]:
        add('bottom2')
    if t in _valid_values(actual, ('near1_1', 'near1_2'), 6):
        add('near1')
    if t in _valid_values(actual, [f'prize2_{i}' for i in range(1, 6)], 6):
        add('prize2')
    if t in _valid_values(actual, [f'prize3_{i}' for i in range(1, 11)], 6):
        add('prize3')
    if t in _parse_prize_list(actual.get('prize4')):
        add('prize4')
    if t in _parse_prize_list(actual.get('prize5')):
        add('prize5')

    return {'wins': wins, 'total': float(sum(win['amount'] for win in wins))}


def realized_report(rows) -> dict:
    """Settle realised baht for rows ``[{'numbers': [...], 'actual': <row dict>}]``.

    expected_baht = tickets × 48; realized_baht = Σ settle_ticket(...)['total'];
    delta = realized_baht − expected_baht (negative = below the -40% table).
    """
    draws = 0
    tickets = 0
    realized = 0.0
    for row in rows or []:
        if not isinstance(row, Mapping):
            raise ValueError('each row must be a mapping with numbers and actual')
        draws += 1
        actual = row.get('actual') or {}
        numbers = row.get('numbers')
        for number in _ticket_list([] if numbers is None else numbers):
            tickets += 1
            realized += settle_ticket(number, actual)['total']
    spend = tickets * TICKET_PRICE
    expected = tickets * EXPECTED_RETURN
    return {
        'draws': draws,
        'tickets': tickets,
        'spend': float(spend),
        'realized_baht': float(realized),
        'expected_baht': float(expected),
        'delta': float(realized - expected),
    }
