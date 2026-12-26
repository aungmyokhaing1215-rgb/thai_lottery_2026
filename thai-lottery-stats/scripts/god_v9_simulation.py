import argparse, hashlib, inspect, json, os, sqlite3
import numpy as np
import god_v9_models

_C1 = np.uint64(0x9E3779B97F4A7C15); _C2 = np.uint64(0xBF58476D1CE4E5B9)
_C3 = np.uint64(0x94D049BB133111EB); _C4 = np.uint64(0xD1B54A32D192ED03)
_PERM = np.array([11, 3, 19, 7, 0, 15, 22, 5, 12, 1, 18, 9, 23, 6, 14, 2, 20, 10, 4, 17, 8, 21, 13, 16], dtype=np.int64)
_MAX_BATCH = 2048


def _mix(z):
    z = z + _C1
    z = (z ^ (z >> np.uint64(30))) * _C2
    z = (z ^ (z >> np.uint64(27))) * _C3
    return z ^ (z >> np.uint64(31))


def _sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _hashes():
    exp = _sha_file(os.path.abspath(__file__))
    mf = getattr(god_v9_models, "__file__", None)
    h = hashlib.sha256()
    if mf and os.path.exists(mf):
        h.update(_sha_file(mf).encode())
    try:
        h.update(inspect.getsource(god_v9_models).encode())
        h.update(inspect.getsource(god_v9_models.batch).encode())
    except Exception:
        h.update(repr(getattr(god_v9_models, "batch", None)).encode())
    return exp, h.hexdigest()


def _u2(ids, t, salt):
    z = np.array([(int(i) * int(_C1)) & 0xFFFFFFFFFFFFFFFF for i in ids], dtype=np.uint64)[:, None]
    z = z ^ np.uint64(((t + 1) * int(_C4)) & 0xFFFFFFFFFFFFFFFF) ^ (np.arange(6, dtype=np.uint64)[None, :] * _C3) ^ np.uint64(salt)
    z = _mix(z)
    return (z >> np.uint64(11)).astype(np.float64) * (1.0 / 9007199254740992.0)


def _u3(ids, salt):
    z = ids.astype(np.uint64)[:, None, None] * _C1
    z = z ^ (np.arange(25, dtype=np.uint64)[None, :, None] * _C4)
    z = z ^ (np.arange(6, dtype=np.uint64)[None, None, :] * _C3) ^ np.uint64(salt)
    z = _mix(z)
    return (z >> np.uint64(11)).astype(np.float64) * (1.0 / 9007199254740992.0)


def _gen(ids):
    B = len(ids); arr = np.zeros((B, 25, 6), np.int64); g = ids % 20; u = _u3(ids, 101)
    idx = np.flatnonzero(g < 4)
    if len(idx):
        arr[idx] = np.floor(u[idx] * 10.0).astype(np.int64)
    idx = np.flatnonzero((g >= 4) & (g < 8))
    if len(idx):
        qs = 0.1 + np.array([0.001, 0.005, 0.01, 0.001], dtype=np.float64)[g[idx] - 4][:, None, None]
        uu = u[idx]
        arr[idx] = np.where(uu < qs, 0, 1 + np.floor((uu - qs) / (1.0 - qs) * 9.0).astype(np.int64))
    idx = np.flatnonzero((g >= 8) & (g < 11))
    if len(idx):
        ii, gg = ids[idx], g[idx] - 8; j = np.arange(6)[None, :]
        a = 1 + ((ii[:, None] * 3 + gg[:, None] + j) % 3); b = (ii[:, None] + j * 2 + gg[:, None]) % 3
        c = (ii[:, None] * 7 + j * 3 + gg[:, None] * 5) % 10
        d = np.zeros((len(ii), 6), np.int64); d2 = d.copy()
        for t in range(25):
            v, w = _u2(ii, t, 201), _u2(ii, t, 203); rnd = np.floor(w * 10.0).astype(np.int64)
            det = rnd if t == 0 else ((a * d + c) % 10 if t == 1 else (a * d + b * d2 + c) % 10)
            out = np.where(v < 0.85, det, rnd); arr[idx, t, :] = out; d2, d = d, out
    idx = np.flatnonzero((g >= 11) & (g < 14))
    if len(idx):
        ii, gg = ids[idx], g[idx] - 11; j = np.arange(6)[None, :]; change = 8 + (ii % 5)
        ta = (ii[:, None] * 3 + j + gg[:, None] + 1) % 10; tb = (ta + 5 + ii[:, None] + gg[:, None]) % 10
        tt = np.arange(25)[None, :, None]
        target = np.where(tt < change[:, None, None], ta[:, None, :], tb[:, None, :])
        arr[idx] = np.where(u[idx] < 0.62, target, np.floor(_u3(ii, 301) * 10.0).astype(np.int64))
    idx = np.flatnonzero((g >= 14) & (g < 17))
    if len(idx):
        ii = ids[idx]
        start = np.floor(_u2(ii, 0, 501) * 10.0).astype(np.int64)
        step = 1 + np.floor(_u2(ii, 0, 503) * 3.0).astype(np.int64)
        tt = np.arange(25)[None, :, None]; arr[idx] = (start[:, None, :] + tt * step[:, None, :]) % 10
        arr[idx, 24, :] = (start + 22 * step) % 10
    idx = np.flatnonzero(g >= 17)
    if len(idx):
        ii, gg = ids[idx], g[idx] - 17; j = np.arange(6)[None, :]
        offset = 1 + ((ii[:, None] + j + gg[:, None]) % 3); d = np.zeros((len(ii), 6), np.int64)
        for t in range(25):
            v, w = _u2(ii, t, 401), _u2(ii, t, 403); rnd = np.floor(w * 10.0).astype(np.int64)
            if t == 0:
                out = rnd
            else:
                out = np.where(v < max(0.0, 1.0 - t / 23.0), (d + offset) % 10, rnd)
            arr[idx, t, :] = out; d = out
    return arr


def _score(p, y):
    p = np.asarray(p, dtype=np.float64); rows, cols = np.arange(p.shape[0])[:, None], np.arange(6)[None, :]
    return np.log(10.0 * np.maximum(p[rows, cols, y], 1e-300)).sum(axis=1)


def _run_chunk(ids, conn):
    arr = _gen(ids); hist, y = np.ascontiguousarray(arr[:, :24, :]), arr[:, 24, :]
    models, flags = god_v9_models.batch(hist)
    gain, flags = _score(models["ensemble"], y), np.asarray(flags, dtype=bool).reshape(-1)
    hist_s = np.ascontiguousarray(hist[:, _PERM, :])
    models_s, flags_s = god_v9_models.batch(hist_s)
    gain_s, flags_s = _score(models_s["ensemble"], y), np.asarray(flags_s, dtype=bool).reshape(-1)
    rows = [(int(ids[i]), float(gain[i]), float(gain_s[i]), int(bool(flags[i])), int(bool(flags_s[i]))) for i in range(len(ids))]
    conn.executemany("INSERT INTO worlds(id,gain,shuffled_gain,flags,shuffled_flags) VALUES(?,?,?,?,?)", rows)
    conn.commit()


def _open_db(path, eh, mh):
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute("CREATE TABLE IF NOT EXISTS worlds(id INTEGER PRIMARY KEY, gain REAL NOT NULL, shuffled_gain REAL NOT NULL, flags INTEGER NOT NULL, shuffled_flags INTEGER NOT NULL)")
    meta = dict(conn.execute("SELECT key,value FROM meta").fetchall())
    if not meta:
        conn.executemany("INSERT INTO meta(key,value) VALUES(?,?)", [("experiment_sha", eh), ("model_sha", mh)])
        conn.commit()
    elif meta.get("experiment_sha") != eh or meta.get("model_sha") != mh:
        conn.close(); raise RuntimeError("database source hash mismatch")
    return conn


def _summary(conn, worlds):
    names = ["uniform", "weak", "serial", "shift", "adversarial", "decay"]
    edges = [(0, 4), (4, 8), (8, 11), (11, 14), (14, 17), (17, 20)]
    rows = conn.execute("SELECT id%20,COUNT(*),SUM(flags),AVG(gain),SUM(shuffled_flags),AVG(shuffled_gain) FROM worlds WHERE id<? GROUP BY id%20", (worlds,)).fetchall()
    stats = {int(r[0]): (int(r[1]), int(r[2] or 0), float(r[3] or 0.0), int(r[4] or 0), float(r[5] or 0.0)) for r in rows}
    groups, total = {}, 0
    for name, (lo, hi) in zip(names, edges):
        n = flags = sflags = 0; gsum = sgsum = 0.0
        for r in range(lo, hi):
            if r in stats:
                c, f, g, sf, sg = stats[r]; n += c; flags += f; gsum += g * c; sflags += sf; sgsum += sg * c
        groups[name] = {"n": n, "flags": flags, "mean_gain": float(gsum / n if n else 0.0),
                        "shuffled_flags": sflags, "mean_shuffled_gain": float(sgsum / n if n else 0.0)}
        total += n
    return {"worlds": int(total), "groups": groups}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--worlds", type=int, default=1_000_000)
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()
    if args.worlds < 0 or args.batch <= 0:
        ap.error("worlds must be >=0 and batch >0")
    eh, mh = _hashes(); conn = _open_db(args.db, eh, mh)
    try:
        eff = min(int(args.batch), _MAX_BATCH)
        max_new = args.worlds if args.limit is None else max(0, min(args.limit, args.worlds))
        done = 0
        if max_new > 0 and args.worlds > 0:
            block = max(4096, eff * 8)
            for s in range(0, args.worlds, block):
                e = min(args.worlds, s + block)
                ex = [r[0] for r in conn.execute("SELECT id FROM worlds WHERE id>=? AND id<?", (s, e))]
                mask = np.ones(e - s, dtype=bool)
                if ex:
                    mask[np.asarray(ex, dtype=np.int64) - s] = False
                missing = np.flatnonzero(mask) + s
                for pos in range(0, len(missing), eff):
                    if done >= max_new:
                        break
                    take = missing[pos:pos + eff][:max_new - done]
                    if not len(take):
                        break
                    _run_chunk(take, conn); done += len(take)
                if done >= max_new:
                    break
        out = _summary(conn, args.worlds)
    finally:
        conn.close()
    print(json.dumps(out, separators=(",", ":")))


if __name__ == "__main__":
    main()
