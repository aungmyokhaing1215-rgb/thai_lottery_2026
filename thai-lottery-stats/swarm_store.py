"""Super Swarm storage — its own SQLite file (`astra_runtime/super_swarm.sqlite3`).

Never the production tables of llm_god.sqlite3 / omega_* / first_prize.sqlite3. Every helper
opens its connection through `connection()`, which reads the module-level `DB` at call time, so
tests patch `swarm_store.DB` to a temp path (see `scripts/test_super_swarm_*.py`).

Schema v1 is documented in `docs/llm-god-v10-super-swarm.md` (ticket 07 of the wayfinder map).
"""

from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
import json
import sqlite3

from thai_time import THAILAND_TZ

ROOT = Path(__file__).resolve().parent
DB = ROOT / 'astra_runtime' / 'super_swarm.sqlite3'
SCHEMA_VERSION = 'super-swarm-v1'
PIPELINE_VERSION = 'super-swarm-v1'

DDL = """
CREATE TABLE IF NOT EXISTS swarm_runs(
    target_date TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    finished_at TEXT,
    payload TEXT
);
CREATE TABLE IF NOT EXISTS swarm_team_events(
    target_date TEXT NOT NULL,
    team_id TEXT NOT NULL,
    role_id TEXT NOT NULL,
    status TEXT NOT NULL,
    summary TEXT,
    payload TEXT,
    PRIMARY KEY(target_date, team_id, role_id)
);
CREATE TABLE IF NOT EXISTS swarm_hypotheses(
    target_date TEXT NOT NULL,
    hid TEXT NOT NULL,
    statement TEXT NOT NULL,
    kind TEXT NOT NULL,
    params TEXT NOT NULL,
    data_used TEXT,
    rationale TEXT,
    metric TEXT,
    fail_if TEXT,
    status TEXT NOT NULL,
    result TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY(target_date, hid)
);
CREATE TABLE IF NOT EXISTS swarm_tests(
    target_date TEXT NOT NULL,
    tid TEXT NOT NULL,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    summary TEXT,
    detail TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY(target_date, tid)
);
CREATE TABLE IF NOT EXISTS swarm_debate_votes(
    target_date TEXT NOT NULL,
    round INTEGER NOT NULL,
    role_id TEXT NOT NULL,
    vote TEXT NOT NULL,
    reason TEXT,
    evidence_code TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY(target_date, round, role_id)
);
CREATE TABLE IF NOT EXISTS swarm_predictions(
    target_date TEXT PRIMARY KEY,
    locked_at TEXT NOT NULL,
    numbers TEXT NOT NULL,
    control TEXT NOT NULL,
    control_seeds TEXT NOT NULL,
    pipeline_version TEXT NOT NULL,
    data_fingerprint TEXT,
    source TEXT NOT NULL,
    rationale TEXT,
    run_id TEXT
);
CREATE TABLE IF NOT EXISTS swarm_baselines(
    target_date TEXT NOT NULL,
    seed_idx INTEGER NOT NULL,
    seed TEXT NOT NULL,
    numbers TEXT NOT NULL,
    PRIMARY KEY(target_date, seed_idx)
);
CREATE TABLE IF NOT EXISTS swarm_results(
    target_date TEXT PRIMARY KEY,
    actual TEXT NOT NULL,
    settled_at TEXT NOT NULL,
    hit INTEGER NOT NULL,
    matched_positions INTEGER NOT NULL,
    control_hit INTEGER NOT NULL,
    payload TEXT
);
"""


def ensure_schema(db):
    db.executescript(DDL)


@contextmanager
def connection(db_path=None):
    """Open the Super Swarm sqlite file (defaults to the module-level DB at call time)."""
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
    return (now or datetime.now(THAILAND_TZ)).isoformat()


def dumps(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def loads(raw, default=None):
    if raw is None:
        return default
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default
