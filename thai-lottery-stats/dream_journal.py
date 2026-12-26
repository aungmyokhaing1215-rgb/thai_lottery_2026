"""Dream journal — append-only, pre-draw-locked dream-number diary (own SQLite file).

This is deliberately separate from `omega_dream.py` (the 100M-world synthetic stress test)
and from every model input: nothing here feeds `llm_god_v10`, `super_swarm` or
`swarm_hypotheses`. A dream is independent of a draw by construction, so this module only
records what the dreamer wrote and when, plus the honest arithmetic (expected 5/1,000,000
per draw for five distinct tickets — see `swarm_stats.EXPECTED_PER_DRAW`).

Storage: `astra_runtime/dream_journal.sqlite3` (`DB`, patched in tests or overridden with
`db_path`). The journal is append-only: the module exposes INSERT and SELECT statements
only — no update or delete path. `locked_at` is set at insert time in Asia/Bangkok (`thai_time`).
"""
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
import hashlib
import json
import math
import re
import sqlite3

import numpy as np

from thai_time import THAILAND_TZ
from swarm_stats import matched_positions
import llm_god_v10

ROOT = Path(__file__).resolve().parent
DB = ROOT / 'astra_runtime' / 'dream_journal.sqlite3'

DDL = """
CREATE TABLE IF NOT EXISTS dream_entries(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    target_date TEXT,
    text TEXT NOT NULL,
    numbers TEXT NOT NULL,
    locked_at TEXT NOT NULL
)
"""

_DATE_RE = re.compile(r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
_SIX_RE = re.compile(r'^[0-9]{6}$')
_MIN_NUMBERS, _MAX_NUMBERS = 1, 12


def ensure_schema(db):
    """Create the dream_entries table if it does not exist."""
    db.executescript(DDL)


@contextmanager
def connection(db_path=None):
    """Open the dream journal sqlite file (defaults to the module-level DB at call time)."""
    path = Path(db_path if db_path is not None else DB)
    if str(path) != ':memory:':
        path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(path), timeout=15)
    db.row_factory = sqlite3.Row
    try:
        ensure_schema(db)
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def now_iso(now=None):
    """ISO timestamp in Asia/Bangkok (same convention as swarm_store.now_iso)."""
    return (now or datetime.now(THAILAND_TZ)).isoformat()


@contextmanager
def _open(db=None):
    """Yield a connection from a path, an already-open sqlite connection, or the module DB."""
    if db is None:
        with connection() as conn:
            yield conn
    elif hasattr(db, 'execute'):
        ensure_schema(db)
        yield db
    else:
        with connection(db) as conn:
            yield conn


def _dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def _loads(raw, default=None):
    if raw is None:
        return default
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


def _col(row, name, index):
    """Read a column from a sqlite3.Row or a plain tuple row."""
    try:
        return row[name]
    except (TypeError, IndexError, KeyError):
        return row[index]


def _row_dict(row):
    numbers = _loads(_col(row, 'numbers', 4), [])
    if not isinstance(numbers, list):
        numbers = []
    return {
        'id': _col(row, 'id', 0),
        'created_at': _col(row, 'created_at', 1),
        'target_date': _col(row, 'target_date', 2),
        'text': _col(row, 'text', 3),
        'numbers': [str(n) for n in numbers],
        'locked_at': _col(row, 'locked_at', 5),
    }


def _normalise_numbers(numbers):
    """Validate dream digits -> list of single-digit strings (or None -> []).

    Accepts None, a 6-digit string (read as six single digits), or a list/tuple of
    1..12 items that are each an int 0-9 or a single-character str '0'-'9'.
    """
    if numbers is None:
        return []
    if isinstance(numbers, str):
        if _SIX_RE.match(numbers):
            return list(numbers)
        raise ValueError('numbers must be a 6-digit string or a list of 1..12 single digits')
    if not isinstance(numbers, (list, tuple)):
        raise ValueError('numbers must be a 6-digit string or a list of 1..12 single digits')
    if not (_MIN_NUMBERS <= len(numbers) <= _MAX_NUMBERS):
        raise ValueError('numbers must contain 1..12 single digits')
    digits = []
    for item in numbers:
        if isinstance(item, bool):
            raise ValueError('numbers must be single digits 0-9')
        if isinstance(item, int):
            if not 0 <= item <= 9:
                raise ValueError('numbers must be single digits 0-9')
            digits.append(str(item))
        elif isinstance(item, str) and len(item) == 1 and item in '0123456789':
            digits.append(item)
        else:
            raise ValueError('numbers must be single digits 0-9')
    return digits


def log_dream(text, numbers=None, *, target_date=None, now=None, db=None):
    """Append one dream entry (INSERT only) and return the stored row as a dict.

    `text` must be a non-empty string; `numbers` follow `_normalise_numbers`;
    `target_date` is optional YYYY-MM-DD; `locked_at`/`created_at` come from `now`.
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError('text must be a non-empty string')
    digits = _normalise_numbers(numbers)
    if target_date is not None and (not isinstance(target_date, str) or not _DATE_RE.match(target_date)):
        raise ValueError('target_date must be YYYY-MM-DD or None')
    stamp = now_iso(now)
    with _open(db) as conn:
        cur = conn.execute(
            'INSERT INTO dream_entries(created_at, target_date, text, numbers, locked_at) '
            'VALUES (?,?,?,?,?)',
            (stamp, target_date, text, _dumps(digits), stamp),
        )
        conn.commit()
        row = conn.execute('SELECT * FROM dream_entries WHERE id=?', (cur.lastrowid,)).fetchone()
    return _row_dict(row)


def entries(*, target_date=None, db=None):
    """All dream entries ascending id (optionally filtered by target_date); numbers as list[str]."""
    if target_date is not None and (not isinstance(target_date, str) or not _DATE_RE.match(target_date)):
        raise ValueError('target_date must be YYYY-MM-DD or None')
    with _open(db) as conn:
        if target_date is None:
            rows = conn.execute('SELECT * FROM dream_entries ORDER BY id ASC').fetchall()
        else:
            rows = conn.execute(
                'SELECT * FROM dream_entries WHERE target_date=? ORDER BY id ASC', (target_date,)
            ).fetchall()
    return [_row_dict(row) for row in rows]


def dream_seed(numbers, target_date):
    """Default ticket seed: sha256('dream:<target_date>:<digits joined by ->')[:12] as int."""
    digits = _normalise_numbers(numbers)
    joined = '-'.join(digits)
    return int(hashlib.sha256(f'dream:{target_date}:{joined}'.encode()).hexdigest()[:12], 16)


def dream_tickets(numbers, *, target_date, seed=None):
    """Five deterministic tickets from uniform 6x10 probabilities via llm_god_v10.spread.

    The dream digits only seed the tie-break; the probability matrix stays uniform so the
    set has exactly the same odds as any five tickets (5/1,000,000 per draw).
    """
    if seed is None:
        seed = dream_seed(numbers, target_date)
    probs = np.full((6, 10), 0.1, dtype=float)
    return llm_god_v10.spread(probs, seed)


def match_prob_at_least(m, positions=6):
    """Exact P(random 6-digit ticket matches at least m of `positions` positions).

    Sum_{k=m..positions} C(positions, k) * 0.1**k * 0.9**(positions-k); m=6 -> 1e-6.
    """
    if isinstance(positions, bool) or not isinstance(positions, int) or positions < 1:
        raise ValueError('positions must be a positive integer')
    if isinstance(m, bool) or not isinstance(m, int):
        raise ValueError('m must be an integer')
    if m <= 0:
        return 1.0
    if m > positions:
        return 0.0
    return sum(
        math.comb(positions, k) * 0.1 ** k * 0.9 ** (positions - k)
        for k in range(m, positions + 1)
    )


def malleability(actual, tickets):
    """Post-hoc dream match education: best positions matched and its tail probability.

    Always reports the chance of a match at least this good by pure luck; a dream described
    after a draw is elastic, so this number is not evidence.
    """
    if not isinstance(actual, str) or not _SIX_RE.match(actual):
        raise ValueError('actual must be a 6-digit string')
    if not isinstance(tickets, (list, tuple)) or not tickets:
        raise ValueError('tickets must be a non-empty list of 6-digit strings')
    best = max(matched_positions(actual, str(ticket)) for ticket in tickets)
    return {
        'best_positions': best,
        'p_at_least': match_prob_at_least(best),
        'note': 'post-hoc match probability — not evidence',
    }
