"""Evaluation rigor helpers for the Super Swarm layer.

Pure statistics (permutation p-value, Benjamini-Hochberg FDR), an append-only
hash-chained pre-registration ledger in the Super Swarm sqlite DB, and a
null-world simulation of the current selection gate's false-pass rate.

No network, no LLM calls, no production data. Tests use synthetic temp sqlite.
"""

import hashlib

import numpy as np

import swarm_stats
import swarm_store

# Derived from the repo constant `swarm_stats.EXPECTED_PER_DRAW = 5 / 1_000_000`
# (swarm_stats.py:5) — five distinct tickets vs a 6-digit first prize.
EXPECTED_PER_DRAW = swarm_stats.EXPECTED_PER_DRAW

PREREG_DDL = """
CREATE TABLE IF NOT EXISTS swarm_prereg(
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    payload TEXT NOT NULL,
    prev_hash TEXT,
    hash TEXT NOT NULL,
    created_at TEXT NOT NULL
)
"""

GENESIS = 'genesis'


def permutation_p(observed: float, null_samples) -> float:
    """Empirical one-sided permutation p-value.

    p = (1 + #{x >= observed}) / (1 + len(null_samples)); an empty null sample
    cannot falsify anything and returns 1.0.
    """
    samples = list(null_samples)
    if not samples:
        return 1.0
    at_least = sum(1 for x in samples if x >= observed)
    return (1 + at_least) / (1 + len(samples))


def bh_fdr(pvalues: dict, q: float = 0.05) -> dict:
    """Benjamini-Hochberg FDR over a name -> p-value mapping.

    Sorts p-values ascending and gives rank r (1-based) out of m tests a
    threshold of (r / m) * q. Returns {name: {'p', 'q', 'pass'}} where 'q' is
    the per-test value p * m / r capped at 1.0 and pass is p <= (r / m) * q.
    Empty input returns {}. Ties are ordered by name so the result is stable.
    """
    if not pvalues:
        return {}
    m = len(pvalues)
    ordered = sorted(pvalues.items(), key=lambda item: (float(item[1]), str(item[0])))
    result = {}
    for rank, (name, p) in enumerate(ordered, start=1):
        p = float(p)
        q_value = min(1.0, p * m / rank)
        result[name] = {
            'p': p,
            'q': q_value,
            'pass': bool(p <= (rank / m) * q),
        }
    return result


def ensure_schema(db) -> None:
    """Create the pre-registration ledger table if it does not exist."""
    db.execute(PREREG_DDL)


def _chain_hash(prev_hash: str, name: str, canonical: str) -> str:
    return hashlib.sha256(f'{prev_hash}\n{name}\n{canonical}'.encode('utf-8')).hexdigest()


def preregister(db, name: str, payload, *, now=None) -> dict:
    """Append a pre-registration row and return its chain link.

    The hash covers the previous row's hash (or 'genesis' for the first row),
    the name, and the canonical JSON (`swarm_store.dumps`) of the payload.
    Append-only: this module exposes no update/delete helper.
    """
    if not isinstance(name, str) or not name:
        raise ValueError('name must be a non-empty string')
    ensure_schema(db)
    row = db.execute('SELECT hash FROM swarm_prereg ORDER BY seq DESC LIMIT 1').fetchone()
    prev_hash = row[0] if row is not None else GENESIS
    canonical = swarm_store.dumps(payload)
    digest = _chain_hash(prev_hash, name, canonical)
    cursor = db.execute(
        'INSERT INTO swarm_prereg(name, payload, prev_hash, hash, created_at) VALUES (?, ?, ?, ?, ?)',
        (name, canonical, prev_hash, digest, swarm_store.now_iso(now)),
    )
    return {
        'seq': int(cursor.lastrowid),
        'name': name,
        'hash': digest,
        'prev_hash': prev_hash,
    }


def verify_prereg(db) -> dict:
    """Recompute the hash chain over every stored row.

    Each row's hash is rebuilt from its stored prev_hash, name and payload
    text; the prev_hash links must also run genesis -> h1 -> h2 -> ... Returns
    {'ok': bool, 'count': int, 'broken_at': first seq that fails | None}.
    """
    ensure_schema(db)
    rows = db.execute(
        'SELECT seq, name, payload, prev_hash, hash FROM swarm_prereg ORDER BY seq ASC'
    ).fetchall()
    expected_prev = GENESIS
    broken_at = None
    for row in rows:
        seq, name, payload, prev_hash, stored_hash = row[0], row[1], row[2], row[3], row[4]
        recomputed = _chain_hash(prev_hash, name, payload)
        if broken_at is None and (prev_hash != expected_prev or recomputed != stored_hash):
            broken_at = int(seq)
        expected_prev = stored_hash
    return {'ok': broken_at is None, 'count': len(rows), 'broken_at': broken_at}


def null_gate_sim(draws: int = 40, sims: int = 2000, *,
                  hit_prob: float = EXPECTED_PER_DRAW, seed: int = 0) -> dict:
    """Simulate null worlds and measure how often the current gate passes.

    Mirrors the Super Swarm gate's `walkforward.draw_hits > 0` requirement
    (swarm_select.py:51-55) on iid null worlds: each world draws
    `draws` independent Bernoulli hits with probability `hit_prob` (default
    = five tickets * 1/1,000,000, swarm_stats.py:5). A world passes iff
    draw_hits > 0. Returns {'sims','draws','hit_prob','passes',
    'false_pass_rate','expected_pass_rate'} with
    expected_pass_rate = 1 - (1 - hit_prob) ** draws.
    """
    draws = int(draws)
    sims = int(sims)
    if draws < 0 or sims < 0:
        raise ValueError('draws and sims must be non-negative')
    expected = 1 - (1 - hit_prob) ** draws
    if sims == 0 or draws == 0:
        return {
            'sims': sims,
            'draws': draws,
            'hit_prob': float(hit_prob),
            'passes': 0,
            'false_pass_rate': 0.0,
            'expected_pass_rate': float(expected),
        }
    rng = np.random.default_rng(int(seed))
    hits = rng.binomial(draws, hit_prob, sims)
    passes = int(np.count_nonzero(hits > 0))
    return {
        'sims': sims,
        'draws': draws,
        'hit_prob': float(hit_prob),
        'passes': passes,
        'false_pass_rate': passes / sims,
        'expected_pass_rate': float(expected),
    }
