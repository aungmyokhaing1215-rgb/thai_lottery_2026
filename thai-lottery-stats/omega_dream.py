"""Synthetic 100M-world stress test for V10 cold-start equal-weight Laplace mix."""
import argparse, hashlib, json, sqlite3
from pathlib import Path
import numpy as np

CHUNK = 20000
VERSION = "omega-dream-v1"
GROUPS = ("uniform", "weak", "serial", "shift", "adversarial", "decay")
PATTERN = np.array([0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 3, 3, 3, 4, 4, 4, 5, 5, 5], dtype=np.uint8)
SOURCE = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:32]

# Mixture uniform(0..9) + delta at a favoured digit: P(fav) = 0.1 + 0.9*alpha.
# Thresholds use 0..254 so every scale exceeds 1.0.
TICKET_THR = np.array([0, 1, 64, 56, 45, 0], dtype=np.uint8)
TARGET_THR = np.array([0, 1, 64, 56, 0, 0], dtype=np.uint8)
DECAY_THR = np.array([82, 61, 41, 20, 0], dtype=np.uint8)

def _seed(cid):
    digest = hashlib.sha256((VERSION + ":" + str(cid)).encode()).digest()
    return int.from_bytes(digest[:8], "big")

def _gain(tickets, target):
    matches = (tickets == target[:, :, None, None]).sum(axis=(2, 3), dtype=np.uint8)
    # V10 cold start: 8 experts * (1 Laplace count)/15 / 8 = (8 + matches)/120.
    return np.log((8.0 + matches) / 12.0).sum(axis=1)

def _simulate(cid, n):
    rng = np.random.default_rng(_seed(cid))
    world_ids = cid * CHUNK + np.arange(n, dtype=np.int64)
    gid = PATTERN[world_ids % 20]
    fav = rng.integers(0, 10, size=(n, 6), dtype=np.uint8)
    fav2 = (fav + rng.integers(1, 10, size=(n, 6), dtype=np.uint8)) % 10
    serial = np.flatnonzero(gid == 2)
    if serial.size:
        past = np.empty((serial.size, 5, 6), dtype=np.uint8)
        past[:, 0] = rng.integers(0, 10, size=(serial.size, 6), dtype=np.uint8)
        for t in range(1, 5):
            fresh = rng.integers(0, 10, size=(serial.size, 6), dtype=np.uint8)
            copy = rng.random(serial.size) < 0.65
            past[:, t] = np.where(copy[:, None], past[:, t - 1], fresh)
        fav[serial] = past[:, -1]
    shape = (n, 6, 8, 5)
    thr = np.zeros(shape, dtype=np.uint8)
    for g in range(6):
        mask = gid == g
        if not mask.any():
            continue
        if g == 5:
            thr[mask] = DECAY_THR
        else:
            thr[mask] = TICKET_THR[g]
    base = rng.integers(0, 10, size=shape, dtype=np.uint8)
    noise = rng.integers(0, 255, size=shape, dtype=np.uint8)
    tickets = np.where(noise < thr, fav[:, :, None, None], base)

    # Target is held out: it never feeds back into expert ticket construction.
    target_fav = fav.copy()
    shift = gid == 3
    target_fav[shift] = fav2[shift]
    tbase = rng.integers(0, 10, size=(n, 6), dtype=np.uint8)
    tnoise = rng.integers(0, 255, size=(n, 6), dtype=np.uint8)
    target = np.where(tnoise < TARGET_THR[gid][:, None], target_fav, tbase)

    # Adversarial truth picks each position's least-predicted digit.
    adv = np.flatnonzero(gid == 4)
    if adv.size:
        flat = tickets[adv].reshape(adv.size, 6, 40)
        counts = np.zeros((adv.size, 6, 10), dtype=np.uint8)
        for digit in range(10):
            counts[..., digit] = (flat == digit).sum(axis=2, dtype=np.uint8)
        target[adv] = counts.argmin(axis=2).astype(np.uint8)

    # Paired negative control: permute truth across worlds inside each group.
    control = target.copy()
    for g in range(6):
        idx = np.flatnonzero(gid == g)
        if idx.size > 1:
            control[idx] = np.roll(target[idx], 1, axis=0)

    actual_gain = _gain(tickets, target)
    control_gain = _gain(tickets, control)
    stats = {}
    for g in range(6):
        mask = gid == g
        cnt = int(mask.sum())
        stats[g] = (cnt, float(actual_gain[mask].sum()), float(control_gain[mask].sum()))
    return n, stats

def _open(db_path, worlds=None):
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute("CREATE TABLE IF NOT EXISTS chunks(chunk INTEGER PRIMARY KEY, source TEXT NOT NULL, n INTEGER NOT NULL)")
    conn.execute("CREATE TABLE IF NOT EXISTS chunk_groups(chunk INTEGER NOT NULL, gid INTEGER NOT NULL, n INTEGER NOT NULL, gain REAL NOT NULL, control REAL NOT NULL, PRIMARY KEY(chunk, gid))")
    row = conn.execute("SELECT value FROM meta WHERE key='source'").fetchone()
    if row is None:
        if conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]:
            raise SystemExit("omega_dream: source hash missing for existing chunks")
        conn.execute("INSERT INTO meta(key, value) VALUES('source', ?)", (SOURCE,))
        conn.commit()
    elif row[0] != SOURCE:
        raise SystemExit("omega_dream: source hash mismatch")
    if conn.execute("SELECT 1 FROM chunks WHERE source<>? LIMIT 1", (SOURCE,)).fetchone():
        raise SystemExit("omega_dream: source hash mismatch")
    if worlds is not None:
        row = conn.execute("SELECT value FROM meta WHERE key='worlds'").fetchone()
        if row is None:
            if conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]:
                raise SystemExit("omega_dream: worlds missing for existing chunks")
            conn.execute("INSERT INTO meta(key, value) VALUES('worlds', ?)", (str(worlds),))
            conn.commit()
        elif row[0] != str(worlds):
            raise SystemExit("omega_dream: worlds mismatch")
    return conn

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--worlds", type=int, default=100000000)
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()
    if args.worlds < 0 or (args.limit is not None and args.limit < 0):
        ap.error("worlds and limit must be non-negative")
    conn = _open(args.db, args.worlds)
    n_chunks = (args.worlds + CHUNK - 1) // CHUNK if args.worlds else 0
    done = {row[0] for row in conn.execute("SELECT chunk FROM chunks WHERE chunk<?", (n_chunks,))}
    missing = [cid for cid in range(n_chunks) if cid not in done]
    if args.limit is not None:
        missing = missing[:args.limit // CHUNK]
    for cid in missing:
        n = min(CHUNK, args.worlds - cid * CHUNK)
        n, stats = _simulate(cid, n)
        with conn:
            conn.execute("INSERT INTO chunks(chunk, source, n) VALUES(?, ?, ?)", (cid, SOURCE, n))
            for g, (cnt, gain_sum, control_sum) in stats.items():
                conn.execute("INSERT INTO chunk_groups(chunk, gid, n, gain, control) VALUES(?, ?, ?, ?, ?)",
                             (cid, g, cnt, gain_sum, control_sum))
    rows = conn.execute(
        "SELECT g.gid, SUM(g.n), SUM(g.gain), SUM(g.control) FROM chunk_groups AS g "
        "JOIN chunks AS c ON c.chunk=g.chunk WHERE c.chunk<? GROUP BY g.gid", (n_chunks,)).fetchall()
    agg = {gid: (int(cnt), float(gsum), float(csum)) for gid, cnt, gsum, csum in rows}
    result = {"worlds": 0, "groups": {}}
    for g, name in enumerate(GROUPS):
        cnt, gsum, csum = agg.get(g, (0, 0.0, 0.0))
        result["worlds"] += cnt
        result["groups"][name] = {
            "n": cnt,
            "mean_gain": (gsum / cnt if cnt else 0.0),
            "control_gain": (csum / cnt if cnt else 0.0),
        }
    conn.close()
    print(json.dumps(result, separators=(",", ":")))

if __name__ == "__main__":
    main()
