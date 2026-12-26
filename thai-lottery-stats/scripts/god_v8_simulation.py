"""Offline synthetic simulation harness for god_v8_models.batch.

Usage:
    python -m scripts.god_v8_simulation --db PATH --worlds 100000 --batch 32

The module is import-safe: it performs no I/O or argument parsing at import time.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import inspect
import json
import math
import sqlite3
import sys
from pathlib import Path

import numpy as np

GROUP_NAMES = ("uniform", "weak", "serial", "shift", "adversarial")
N_GROUPS = len(GROUP_NAMES)
TRAIN_ROWS = 32
TOTAL_ROWS = TRAIN_ROWS + 1
DIGITS = 6
NUM_OUTCOMES = 10
EVIDENCE_THRESHOLD = math.log(2880.0 / 0.05)
EXPERIMENT_TAG = "god_v8_simulation-v1"


def _world_seed(world_id: int, stream: str) -> int:
    """Deterministic 128-bit seed derived only from the world id and stream."""
    payload = f"{EXPERIMENT_TAG}|{stream}|{int(world_id)}".encode("ascii")
    digest = hashlib.sha256(payload).digest()
    return int.from_bytes(digest[:16], "little")


def _group_for_id(world_id: int) -> str:
    # Rotating group ids: every group receives equal ids when worlds is a multiple of 5.
    return GROUP_NAMES[int(world_id) % N_GROUPS]


def _make_world(world_id: int):
    """Return (history[32,6], shuffled_history[32,6], outcome[6]) for one world."""
    group_index = int(world_id) % N_GROUPS
    group = GROUP_NAMES[group_index]
    rng = np.random.Generator(np.random.PCG64(_world_seed(world_id, "data")))

    if group == "uniform":
        digits = rng.integers(0, NUM_OUTCOMES, size=(TOTAL_ROWS, DIGITS), dtype=np.int64)

    elif group == "weak":
        # Equal representation of the three weak force-zero biases.
        biases = (0.001, 0.005, 0.01)
        bias = biases[(int(world_id) // N_GROUPS) % len(biases)]
        digits = rng.integers(0, NUM_OUTCOMES, size=(TOTAL_ROWS, DIGITS), dtype=np.int64)
        force_zero = rng.random((TOTAL_ROWS, DIGITS)) < bias
        digits[force_zero] = 0

    elif group == "serial":
        # Each digit repeats the same position from the previous row with prob 0.3.
        digits = np.empty((TOTAL_ROWS, DIGITS), dtype=np.int64)
        digits[0] = rng.integers(0, NUM_OUTCOMES, size=DIGITS, dtype=np.int64)
        for row in range(1, TOTAL_ROWS):
            repeat = rng.random(DIGITS) < 0.3
            fresh = rng.integers(0, NUM_OUTCOMES, size=DIGITS, dtype=np.int64)
            digits[row] = np.where(repeat, digits[row - 1], fresh)

    elif group == "shift":
        # A learnable per-position baseline shifts by +5 (mod 10) at the midpoint.
        base = rng.integers(0, NUM_OUTCOMES, size=DIGITS, dtype=np.int64)
        shifted_base = (base + 5) % NUM_OUTCOMES
        rows = np.arange(TOTAL_ROWS)[:, None]
        active_base = np.where(rows < (TOTAL_ROWS // 2), base[None, :], shifted_base[None, :])
        digits = rng.integers(0, NUM_OUTCOMES, size=(TOTAL_ROWS, DIGITS), dtype=np.int64)
        follow_base = rng.random((TOTAL_ROWS, DIGITS)) < 0.6
        digits = np.where(follow_base, active_base, digits)

    else:  # adversarial: a clear training trend reverses on the unseen outcome.
        base = rng.integers(0, NUM_OUTCOMES, size=DIGITS, dtype=np.int64)
        directions = rng.choice(np.array([-1, 1], dtype=np.int64), size=DIGITS)
        rows = np.arange(TRAIN_ROWS, dtype=np.int64)[:, None]
        trend = (base[None, :] + directions[None, :] * rows) % NUM_OUTCOMES
        noise = rng.integers(0, NUM_OUTCOMES, size=(TRAIN_ROWS, DIGITS), dtype=np.int64)
        keep_trend = rng.random((TRAIN_ROWS, DIGITS)) < 0.8
        history = np.where(keep_trend, trend, noise)
        reversed_row = TRAIN_ROWS - 1 - 6
        reversed_outcome = (base + directions * reversed_row) % NUM_OUTCOMES
        digits = np.empty((TOTAL_ROWS, DIGITS), dtype=np.int64)
        digits[:TRAIN_ROWS] = history
        digits[TRAIN_ROWS] = reversed_outcome

    history = np.ascontiguousarray(digits[:TRAIN_ROWS], dtype=np.int64)

    # Shuffle training rows only, using a per-world RNG independent of batch size.
    shuffle_rng = np.random.Generator(np.random.PCG64(_world_seed(world_id, "shuffle")))
    order = shuffle_rng.permutation(TRAIN_ROWS)
    shuffled_history = np.ascontiguousarray(history[order], dtype=np.int64)
    outcome = np.ascontiguousarray(digits[TRAIN_ROWS], dtype=np.int64)
    return history, shuffled_history, outcome


def _score_ensemble(models, batch_size: int, outcomes: np.ndarray) -> np.ndarray:
    ensemble = np.asarray(models["ensemble"], dtype=np.float64)
    if ensemble.shape != (batch_size, DIGITS, NUM_OUTCOMES):
        raise ValueError(
            f"unexpected ensemble shape {ensemble.shape}, "
            f"expected {(batch_size, DIGITS, NUM_OUTCOMES)}"
        )
    row_index = np.arange(batch_size)[:, None]
    position_index = np.arange(DIGITS)[None, :]
    probabilities = ensemble[row_index, position_index, outcomes]
    probabilities = np.maximum(probabilities, 1e-300)
    gains = np.log(10.0 * probabilities).sum(axis=1)
    return gains


def _source_hash(models_module) -> str:
    experiment_bytes = Path(__file__).resolve().read_bytes()
    model_file = getattr(models_module, "__file__", None)
    model_bytes = None
    if model_file:
        try:
            model_bytes = Path(model_file).resolve().read_bytes()
        except OSError:
            model_bytes = None
    if model_bytes is None:
        try:
            model_bytes = inspect.getsource(models_module).encode("utf-8")
        except (OSError, TypeError):
            model_bytes = repr(models_module).encode("utf-8")
    model_hash = hashlib.sha256(model_bytes).hexdigest()
    experiment_hash = hashlib.sha256(experiment_bytes).hexdigest()
    combined = hashlib.sha256(
        ("model:" + model_hash + "|experiment:" + experiment_hash).encode("ascii")
    ).hexdigest()
    return combined


def _load_models_module():
    try:
        return importlib.import_module("god_v8_models")
    except ModuleNotFoundError as exc:
        if exc.name != "god_v8_models":
            raise
    try:
        return importlib.import_module("scripts.god_v8_models")
    except ModuleNotFoundError as exc:
        if exc.name not in ("scripts.god_v8_models", "scripts"):
            raise
    here = Path(__file__).resolve().parent
    for candidate_dir in (here, here.parent):
        if (candidate_dir / "god_v8_models.py").is_file():
            candidate = str(candidate_dir)
            if candidate not in sys.path:
                sys.path.insert(0, candidate)
            importlib.invalidate_caches()
            return importlib.import_module("god_v8_models")
    raise ImportError("could not locate god_v8_models.py")


def _open_db(db_path: str, source_hash: str):
    path = Path(db_path)
    if path.parent and str(path.parent) not in ("", "."):
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.execute(
        "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS results ("
        "id INTEGER PRIMARY KEY, "
        "group_name TEXT NOT NULL, "
        "gain REAL NOT NULL, "
        "shuffled_gain REAL NOT NULL, "
        "flag INTEGER NOT NULL, "
        "shuffled_flag INTEGER NOT NULL)"
    )
    stored = conn.execute(
        "SELECT value FROM meta WHERE key = 'source_hash'"
    ).fetchone()
    if stored is None:
        has_results = conn.execute("SELECT 1 FROM results LIMIT 1").fetchone() is not None
        if has_results:
            conn.close()
            raise RuntimeError("existing results have no source hash guard")
        conn.execute(
            "INSERT INTO meta(key, value) VALUES ('source_hash', ?)", (source_hash,)
        )
        conn.commit()
    elif stored[0] != source_hash:
        conn.close()
        raise RuntimeError("database source hash mismatch; refusing to mix results")
    return conn


def _process_ids(models_module, ids):
    histories = []
    shuffled_histories = []
    outcomes = []
    groups = []
    for world_id in ids:
        history, shuffled_history, outcome = _make_world(world_id)
        histories.append(history)
        shuffled_histories.append(shuffled_history)
        outcomes.append(outcome)
        groups.append(_group_for_id(world_id))

    original_x = np.stack(histories, axis=0).astype(np.int64, copy=False)
    shuffled_x = np.stack(shuffled_histories, axis=0).astype(np.int64, copy=False)
    outcome_array = np.stack(outcomes, axis=0).astype(np.int64, copy=False)

    original_models, original_scores = models_module.batch(original_x)
    shuffled_models, shuffled_scores = models_module.batch(shuffled_x)

    original_gains = _score_ensemble(original_models, len(ids), outcome_array)
    shuffled_gains = _score_ensemble(shuffled_models, len(ids), outcome_array)

    rows = []
    for index, world_id in enumerate(ids):
        gain = float(original_gains[index])
        shuffled_gain = float(shuffled_gains[index])
        if not (math.isfinite(gain) and math.isfinite(shuffled_gain)):
            raise ValueError("non-finite ensemble score")
        rows.append(
            (
                int(world_id),
                groups[index],
                gain,
                shuffled_gain,
                int(original_scores[index].max() >= EVIDENCE_THRESHOLD),
                int(shuffled_scores[index].max() >= EVIDENCE_THRESHOLD),
            )
        )
    return rows


def run(db_path: str, worlds: int, batch_size: int, limit):
    if worlds < 0:
        raise ValueError("worlds must be non-negative")
    if batch_size < 1:
        raise ValueError("batch must be at least 1")
    if limit is not None and limit < 0:
        raise ValueError("limit must be non-negative")

    models_module = _load_models_module()
    source_hash = _source_hash(models_module)
    conn = _open_db(db_path, source_hash)
    try:
        done = {
            int(row[0])
            for row in conn.execute(
                "SELECT id FROM results WHERE id >= 0 AND id < ?", (worlds,)
            )
        }
        remaining_new = None if limit is None else int(limit)
        next_id = 0
        while next_id < worlds and (remaining_new is None or remaining_new > 0):
            chunk_ids = []
            while (
                next_id < worlds
                and len(chunk_ids) < batch_size
                and (remaining_new is None or len(chunk_ids) < remaining_new)
            ):
                if next_id not in done:
                    chunk_ids.append(next_id)
                next_id += 1
            if not chunk_ids:
                break
            rows = _process_ids(models_module, chunk_ids)
            with conn:
                conn.executemany(
                    "INSERT OR REPLACE INTO results "
                    "(id, group_name, gain, shuffled_gain, flag, shuffled_flag) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    rows,
                )
            for row in rows:
                done.add(row[0])
            if remaining_new is not None:
                remaining_new -= len(chunk_ids)

        aggregates = {
            name: {
                "n": 0,
                "flags": 0,
                "gain_sum": 0.0,
                "shuffled_flags": 0,
                "shuffled_gain_sum": 0.0,
            }
            for name in GROUP_NAMES
        }
        total_rows = 0
        cursor = conn.execute(
            "SELECT group_name, gain, shuffled_gain, flag, shuffled_flag "
            "FROM results WHERE id >= 0 AND id < ? ORDER BY id",
            (worlds,),
        )
        for group_name, gain, shuffled_gain, flag, shuffled_flag in cursor:
            entry = aggregates.get(group_name)
            if entry is None:
                continue
            total_rows += 1
            entry["n"] += 1
            entry["flags"] += int(flag)
            entry["gain_sum"] += float(gain)
            entry["shuffled_flags"] += int(shuffled_flag)
            entry["shuffled_gain_sum"] += float(shuffled_gain)
    finally:
        conn.close()

    groups_output = {}
    for name in GROUP_NAMES:
        entry = aggregates[name]
        n = entry["n"]
        groups_output[name] = {
            "n": n,
            "flags": entry["flags"],
            "mean_gain": (entry["gain_sum"] / n) if n else 0.0,
            "shuffled_flags": entry["shuffled_flags"],
            "mean_shuffled_gain": (entry["shuffled_gain_sum"] / n) if n else 0.0,
        }
    return {
        "worlds": total_rows,
        "groups": groups_output,
    }


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(prog="scripts.god_v8_simulation")
    parser.add_argument("--db", required=True)
    parser.add_argument("--worlds", type=int, default=100000)
    parser.add_argument("--batch", type=int, default=32)
    parser.add_argument("--limit", type=int, default=None)
    return parser.parse_args(argv)


def main(argv=None):
    args = _parse_args(argv)
    result = run(args.db, args.worlds, args.batch, args.limit)
    print(json.dumps(result, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
