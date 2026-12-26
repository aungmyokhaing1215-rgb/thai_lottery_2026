"""Data provenance + anomaly audit (Top #7 / slice t13).

Pure, read-only audit over `draw_history`-style rows (dicts with `date` = YYYY-MM-DD and a
six-digit `prize1`) plus one append-only provenance table:

1. `anomaly_catalogue(rows)` counts structural/calendar anomalies and attaches exact
   uniform-null p-values where the null is simple combinatorics. The p-values are
   UNCORRECTED for the number of families/tails scanned — the `tail3_most_common` entry
   says so in its `note`. Design background:
   `.scratch/v10-brainstorm/ideas/23-edges-and-anomalies.md` (idea 1, anomaly catalogue)
   and `ideas/10-data-acquisition-quality.md` (idea 7, first-seen provenance).
2. `record_first_seen(db, rows, now=...)` / `first_seen_map(db)` — append-only
   `swarm_draw_first_seen` table recording when a draw date first entered the cache.
   INSERT OR IGNORE only: an existing date keeps its original `first_seen_at` forever.
   Historical rows recorded after the fact are "first seen by this ledger", not proof of
   when the result was published.

Validity rule (shared by the catalogue and the first-seen tracker): a row is valid iff it
is a mapping with `date` matching YYYY-MM-DD (a real calendar date) and `prize1` matching
exactly six ASCII digits. Invalid rows are ignored — never counted, never stored.

No network, no LLM, no real database: every `db` argument is an explicit sqlite3
connection or a path (tests pass temporary files only).
"""

from collections import Counter
from collections.abc import Mapping
from contextlib import contextmanager
from datetime import date
import math
import re

import swarm_store

ANOMALY_KINDS = (
    'palindromic_prize1',
    'tail3_most_common',
    'off_schedule_rows',
    'duplicate_dates',
    'duplicate_prize1',
)

# A 6-digit prize1 is palindromic iff d1 == d6, d2 == d5, d3 == d4: 10 choices for the
# first three digits -> 10**3 palindromes out of 10**6 six-digit strings = 1/1000.
PALINDROME_PROB = 1 / 1000
# Tail3 test scans every 3-digit suffix 000..999; a fixed suffix of a uniform 6-digit
# number has probability 1/1000.
TAIL3_TESTS = 1000
TAIL3_PROB = 1 / TAIL3_TESTS

_DATE_RE = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}')
_PRIZE_RE = re.compile(r'[0-9]{6}')

FIRST_SEEN_DDL = """
CREATE TABLE IF NOT EXISTS swarm_draw_first_seen(
    date TEXT PRIMARY KEY,
    first_seen_at TEXT NOT NULL
);
"""


def _binomial_tail_log(k, n, p):
    """Upper tail summed in log space — fallback when math.comb() overflows a float."""
    lp, lq = math.log(p), math.log(1.0 - p)
    log_terms = [
        math.lgamma(n + 1) - math.lgamma(j + 1) - math.lgamma(n - j + 1)
        + j * lp + (n - j) * lq
        for j in range(k, n + 1)
    ]
    peak = max(log_terms)
    return math.exp(peak) * math.fsum(math.exp(value - peak) for value in log_terms)


def binomial_upper(k: int, n: int, p: float) -> float:
    """Exact upper-tail P(X >= k) for X ~ Binomial(n, p).

    P(X >= k) = sum_{j=k..n} C(n, j) * p**j * (1-p)**(n-j), with the documented edges:
    k <= 0 -> 1.0 ; k > n -> 0.0 ; p outside [0, 1] or n < 0 -> ValueError.
    Terms use exact integer math.comb() and are added with math.fsum(); for n so large
    that C(n, j) cannot convert to a float the same sum is evaluated in log space.
    """
    if type(n) is not int or n < 0:
        raise ValueError(f'n must be a non-negative int, got {n!r}')
    if type(k) is not int:
        raise ValueError(f'k must be an int, got {k!r}')
    if isinstance(p, bool) or not isinstance(p, (int, float)) or not 0.0 <= p <= 1.0:
        raise ValueError(f'p must be a probability in [0, 1], got {p!r}')
    p = float(p)
    if k <= 0:
        return 1.0
    if k > n:
        return 0.0
    q = 1.0 - p
    try:
        total = math.fsum(
            math.comb(n, j) * (p ** j) * (q ** (n - j)) for j in range(k, n + 1)
        )
    except OverflowError:
        total = _binomial_tail_log(k, n, p)
    return min(1.0, max(0.0, total))


def _valid_date(value):
    """Return datetime.date for a strict YYYY-MM-DD string, else None."""
    if not isinstance(value, str) or not _DATE_RE.fullmatch(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _valid_prize(value):
    return isinstance(value, str) and _PRIZE_RE.fullmatch(value) is not None


def _looks_like_mapping(value):
    """dict/Mapping or sqlite3.Row-like object (same duck type as swarm_data)."""
    return isinstance(value, Mapping) or (hasattr(value, 'keys') and hasattr(value, '__getitem__'))


def _field(row, key):
    if isinstance(row, Mapping):
        return row.get(key)
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return None


def _valid_rows(rows):
    """Materialize [(date_str, date_obj, prize1)] for valid rows; ignore invalid ones."""
    if isinstance(rows, (str, bytes)) or _looks_like_mapping(rows):
        raise ValueError('rows must be an iterable of draw-history mappings')
    try:
        iterator = iter(rows)
    except TypeError:
        raise ValueError('rows must be an iterable of draw-history mappings') from None
    valid = []
    for row in iterator:
        if not _looks_like_mapping(row):
            continue
        date_value = _field(row, 'date')
        parsed = _valid_date(date_value)
        prize = _field(row, 'prize1')
        if parsed is None or not _valid_prize(prize):
            continue
        valid.append((date_value, parsed, prize))
    return valid


def _anomaly(kind, count, expected, p_value):
    return {
        'kind': kind,
        'count': count,
        'expected': expected,
        'p_value': p_value,
        # p_value None means "no statistical null" -> never flagged significant.
        'significant': p_value is not None and p_value < 0.05,
    }


def anomaly_catalogue(rows) -> dict:
    """Count structural/calendar anomalies over valid draw-history rows.

    Returns {'rows': n, 'anomalies': [...]} with one entry per kind in ANOMALY_KINDS,
    each carrying {'kind', 'count', 'expected', 'p_value', 'significant'}. Invalid rows
    (bad/missing date or prize1, non-mappings) are ignored and excluded from n.

    Kinds (all expectations derive from uniform combinatorics, never from data):
      palindromic_prize1 : prize1 == prize1[::-1]. Null P = 1/1000, expected n/1000,
                           p_value = binomial_upper(count, n, 1/1000).
      tail3_most_common  : the most frequent last-3 suffix; ties resolve to the
                           lexicographically smallest suffix. Extra keys 'value' (suffix)
                           and 'note' == 'uncorrected'. Null P = 1/1000 for that fixed
                           suffix, expected n/1000, p_value = binomial_upper(count, n,
                           1/1000). Because all 1000 possible tails are scanned, this raw
                           p-value is UNCORRECTED (Bonferroni factor ~1000).
      off_schedule_rows  : valid rows whose day-of-month is not 1 or 16; expected 0,
                           p_value None.
      duplicate_dates    : number of distinct date strings appearing more than once;
                           expected None, p_value None.
      duplicate_prize1   : number of distinct prize1 values appearing more than once;
                           expected None, p_value None.

    'significant' is (p_value is not None and p_value < 0.05), uncorrected — it flags
    "worth a look", never evidence that the draw is non-random. With n = 0 every
    statistical count is 0 and binomial_upper(0, 0, p) == 1.0 (not significant).
    """
    valid = _valid_rows(rows)
    n = len(valid)
    dates = [item[0] for item in valid]
    prizes = [item[2] for item in valid]

    palindromes = sum(1 for prize in prizes if prize == prize[::-1])
    palindrome_p = binomial_upper(palindromes, n, PALINDROME_PROB)

    tails = Counter(prize[-3:] for prize in prizes)
    if tails:
        # Most frequent suffix; equal counts -> smallest suffix (deterministic).
        tail_value, tail_count = min(tails.items(), key=lambda item: (-item[1], item[0]))
    else:
        tail_value, tail_count = None, 0
    tail_p = binomial_upper(tail_count, n, TAIL3_PROB)

    off_schedule = sum(1 for item in valid if item[1].day not in (1, 16))
    duplicate_dates = sum(1 for count in Counter(dates).values() if count > 1)
    duplicate_prizes = sum(1 for count in Counter(prizes).values() if count > 1)

    tail_entry = _anomaly('tail3_most_common', tail_count, n / 1000, tail_p)
    tail_entry['value'] = tail_value
    tail_entry['note'] = 'uncorrected'
    anomalies = [
        _anomaly('palindromic_prize1', palindromes, n / 1000, palindrome_p),
        tail_entry,
        {'kind': 'off_schedule_rows', 'count': off_schedule, 'expected': 0,
         'p_value': None, 'significant': False},
        {'kind': 'duplicate_dates', 'count': duplicate_dates, 'expected': None,
         'p_value': None, 'significant': False},
        {'kind': 'duplicate_prize1', 'count': duplicate_prizes, 'expected': None,
         'p_value': None, 'significant': False},
    ]
    return {'rows': n, 'anomalies': anomalies}


def ensure_schema(db) -> None:
    """Create the append-only first-seen table if it does not exist (db: sqlite3 connection)."""
    db.executescript(FIRST_SEEN_DDL)


@contextmanager
def _db_connection(db):
    """Accept either a live sqlite3 connection or a path (mirrors swarm_hypotheses._db_connection)."""
    if db is None:
        # Explicit db only: never fall back to swarm_store.DB (the production sqlite file).
        raise ValueError('db is required: a sqlite3 connection or a database path')
    if hasattr(db, 'execute'):
        ensure_schema(db)
        yield db
    else:
        with swarm_store.connection(db) as conn:
            ensure_schema(conn)
            yield conn


def record_first_seen(db, rows, *, now=None) -> dict:
    """Append-only first-seen ledger: INSERT OR IGNORE (date, first_seen_at) per valid row.

    Only the date key is stored; valid rows follow the module validity rule (real
    YYYY-MM-DD date and six-digit prize1). `first_seen_at` = swarm_store.now_iso(now)
    (Thailand +07:00 when now is None). A date already in the table is left untouched,
    so the first observation timestamp is immutable.
    Returns {'new': [dates inserted by this call, first-encounter order],
             'total': number of dates now stored in swarm_draw_first_seen}.
    """
    seen_at = swarm_store.now_iso(now)
    ordered, seen = [], set()
    for date_value, _parsed, _prize in _valid_rows(rows):
        if date_value not in seen:
            seen.add(date_value)
            ordered.append(date_value)
    with _db_connection(db) as conn:
        existing = {row[0] for row in conn.execute('SELECT date FROM swarm_draw_first_seen')}
        new = [date_value for date_value in ordered if date_value not in existing]
        for date_value in new:
            conn.execute(
                'INSERT OR IGNORE INTO swarm_draw_first_seen(date, first_seen_at) VALUES(?, ?)',
                (date_value, seen_at))
        conn.commit()
        total = conn.execute('SELECT COUNT(*) FROM swarm_draw_first_seen').fetchone()[0]
    return {'new': new, 'total': total}


def first_seen_map(db) -> dict:
    """Return {date: first_seen_at} for every date in swarm_draw_first_seen (ascending date)."""
    with _db_connection(db) as conn:
        rows = conn.execute(
            'SELECT date, first_seen_at FROM swarm_draw_first_seen ORDER BY date').fetchall()
    return {row[0]: row[1] for row in rows}
