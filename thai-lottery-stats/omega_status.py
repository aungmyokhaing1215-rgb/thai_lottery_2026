"""Local-only OMEGA status snapshot for the exploratory dashboard."""
import json
import math
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OMEGA_DIR = Path("astra_runtime") / "omega"
COUNT_KEYS = {
    "worlds": "dream",
    "roles": "council",
    "rounds": "council",
    "calls": "council",
    "tokens": "council",
    "tested": "lab",
    "generations": "lab",
    "accepted": "lab",
    "negative_controls": "lab",
}


def _reject_constant(value):
    raise ValueError("non-finite JSON constant: " + value)


def _load(name):
    try:
        root = ROOT.resolve()
        base = (root / OMEGA_DIR).resolve()
        path = (base / (name + ".json")).resolve()
        base.relative_to(root)
        path.relative_to(base)
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle, parse_constant=_reject_constant)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _count(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float) and math.isfinite(value) and value >= 0 and value.is_integer():
        return int(value)
    return None


def _gain(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        if not math.isfinite(value):
            return None
    except (TypeError, ValueError, OverflowError):
        return None
    return value


def _live_connection(name):
    try:
        root = ROOT.resolve()
        base = (root / OMEGA_DIR).resolve()
        base.relative_to(root)
        path = (base / "omega_100000000" / (name + ".sqlite")).resolve()
        path.relative_to(base)
        if not path.is_file():
            return None
        return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=.1)
    except Exception:
        return None


def _live_council(result):
    conn = None
    try:
        conn = _live_connection("council")
        if conn is None:
            return
        row = conn.execute(
            "SELECT context,calls,tokens FROM omega_usage ORDER BY rowid DESC LIMIT 1"
        ).fetchone()
        if row is None:
            return
        context, calls, tokens = row
        calls = _count(calls)
        tokens = _count(tokens)
        if calls is not None:
            result["council"]["calls"] = calls
        if tokens is not None:
            result["council"]["tokens"] = tokens
        if context is None:
            return
        try:
            from omega_council import ROLES
        except Exception:
            return
        roles = frozenset(role for role in ROLES if isinstance(role, str))
        if not roles:
            return
        votes_by_round = {round_number: {} for round_number in range(1, 11)}
        rows = conn.execute(
            "SELECT round,role,vote FROM omega_votes WHERE context=?",
            (context,),
        ).fetchall()
        for item in rows:
            if len(item) < 3:
                continue
            round_number, role, vote = item
            if type(round_number) is not int or not 1 <= round_number <= 10:
                continue
            if not isinstance(role, str) or role not in roles:
                continue
            if not isinstance(vote, str) or vote not in ("support", "reject", "abstain"):
                continue
            votes_by_round[round_number][role] = vote
        debate = [
            {"round": round_number, "votes": votes_by_round[round_number]}
            for round_number in range(1, 11)
        ]
        result["council"]["debate"] = debate
        counts = [len(votes) for votes in votes_by_round.values() if votes]
        if not counts:
            return
        result["council"]["roles"] = max(counts)
        rounds = sum(1 for votes in votes_by_round.values() if len(votes) == len(roles))
        result["council"]["rounds"] = rounds
        result["council"]["completed"] = rounds >= 10
    except Exception:
        pass
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _live_dream(result):
    conn = None
    try:
        conn = _live_connection("dream")
        if conn is None:
            return
        row = conn.execute("SELECT sum(n) FROM chunks").fetchone()
        if row is not None:
            worlds = _count(row[0])
            if worlds is not None:
                result["dream"]["worlds"] = worlds
    except Exception:
        pass
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def snapshot():
    loaded = {name: _load(name) for name in ("dream", "council", "lab", "progress")}
    result = {"dream": {}, "council": {}, "lab": {}}
    for key, section in COUNT_KEYS.items():
        value = _count(loaded[section].get(key))
        if value is not None:
            result[section][key] = value
    progress = loaded["progress"]
    for key, section in COUNT_KEYS.items():
        if key in progress:
            value = _count(progress[key])
            if value is not None:
                result[section][key] = value
    completed = loaded["council"].get("completed")
    if type(completed) is not bool:
        completed = False
    if type(progress.get("completed")) is bool:
        completed = progress["completed"]
    result["council"]["completed"] = completed
    gain = None
    groups = loaded["dream"].get("groups")
    uniform = groups.get("uniform") if isinstance(groups, dict) else None
    dream_gain = _gain(uniform.get("mean_gain")) if isinstance(uniform, dict) else None
    for candidate in (dream_gain, _gain(progress.get("uniform_gain"))):
        if candidate is not None:
            gain = candidate
    if gain is not None:
        result["dream"]["uniform_gain"] = gain
    _live_council(result)
    _live_dream(result)
    return result
