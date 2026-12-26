import argparse, hashlib, json, math, sqlite3, numpy as np
W, GENS, POP, ALPHA = 5000, 100, 1000, 0.05

def council_seed(path):
    with open(path, encoding="utf-8") as f: obj = json.load(f)
    hs = obj.get("hypotheses", []) if isinstance(obj, dict) else obj
    out = []
    for h in hs:
        if isinstance(h, dict):
            lag, off = int(h.get("lag", h.get("Lag", 1))), int(h.get("offset", h.get("Offset", 0)))
        elif isinstance(h, (list, tuple)) and len(h) >= 2:
            lag, off = int(h[0]), int(h[1])
        else:
            continue
        if 1 <= lag <= 20 and 0 <= off <= 9: out.append((lag, off))
    return out

def council_seed_hash(seeds):
    payload = json.dumps(seeds, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()

def count_matrix(a, maxlag):
    out = np.zeros((maxlag + 1, 10), dtype=np.int32)
    target = a[maxlag:maxlag + W]
    for lag in range(1, maxlag + 1):
        d = np.mod(target - a[maxlag - lag:maxlag - lag + W], 10)
        out[lag] = np.bincount(d, minlength=10)[:10]
    return out

def binom_tail(n, p=0.1):
    pmf = np.zeros(n + 1); m = int((n + 1) * p)
    lp = math.lgamma(n + 1) - math.lgamma(m + 1) - math.lgamma(n - m + 1) + m * math.log(p) + (n - m) * math.log1p(-p)
    pmf[m] = math.exp(lp)
    for k in range(m + 1, n + 1): pmf[k] = pmf[k - 1] * (n - k + 1) / k * p / (1 - p)
    for k in range(m, 0, -1): pmf[k - 1] = pmf[k] * k / (n - k + 1) * (1 - p) / p
    pmf /= pmf.sum()
    return np.clip(np.cumsum(pmf[::-1])[::-1], 0.0, 1.0)

def accept_mask(p, alpha=ALPHA):
    m = len(p); order = np.argsort(p); ps = p[order]
    bonf = ps <= alpha / m
    bh = ps <= alpha * np.arange(1, m + 1) / m
    nz = np.nonzero(bh)[0]; k = int(nz[-1]) + 1 if len(nz) else 0
    acc = np.zeros(m, dtype=bool); acc[order] = bonf & (np.arange(m) < k)
    return acc

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True); ap.add_argument("--council", required=True)
    args = ap.parse_args(); seeds = council_seed(args.council); seed_hash = council_seed_hash(seeds)
    maxlag = max([12000] + [lag for lag, _ in seeds]); total = maxlag + W
    rng = np.random.default_rng(12345)
    train = rng.integers(0, 10, total, dtype=np.int16)
    valid = np.random.default_rng(54321).integers(0, 10, total, dtype=np.int16)
    shuf = train.copy(); np.random.default_rng(999).shuffle(shuf)
    ct, cv, cc = count_matrix(train, maxlag), count_matrix(valid, maxlag), count_matrix(shuf, maxlag)
    tail = binom_tail(W)
    used, pop = set(), []
    for lag, off in seeds:
        if lag <= maxlag and (lag, off) not in used:
            pop.append((lag, off)); used.add((lag, off))
            if len(pop) == POP: break
    while len(pop) < POP:
        rule = (int(rng.integers(1, maxlag + 1)), int(rng.integers(0, 10)))
        if rule not in used: pop.append(rule); used.add(rule)
    gl, go, gg, gt, gv, gc, gp, gcp = ([], [], [], [], [], [], [], [])
    for gen in range(GENS):
        lags = np.array([r[0] for r in pop]); offs = np.array([r[1] for r in pop])
        tc, vc, ctl = ct[lags, offs], cv[lags, offs], cc[lags, offs]
        gl.append(lags); go.append(offs); gg.append(np.full(POP, gen))
        gt.append(tc / W); gv.append(vc / W); gc.append(ctl / W); gp.append(tail[vc]); gcp.append(tail[ctl])
        if gen < GENS - 1:
            elites = [pop[i] for i in np.argsort(-tc)[:80]]; nxt, seen = [], set()
            while len(nxt) < POP:
                p0 = elites[int(rng.integers(len(elites)))]
                if rng.random() < 0.7:
                    lag = int(np.clip(p0[0] + int(rng.integers(-500, 501)), 1, maxlag))
                    off = p0[1] if rng.random() < 0.5 else (p0[1] + int(rng.integers(-1, 2))) % 10
                else:
                    lag, off = int(rng.integers(1, maxlag + 1)), int(rng.integers(0, 10))
                cand = (lag, off)
                if cand not in used and cand not in seen:
                    nxt.append(cand); seen.add(cand); used.add(cand)
            pop = nxt
    lags, offs, gens = np.concatenate(gl), np.concatenate(go), np.concatenate(gg)
    p, cp = np.concatenate(gp), np.concatenate(gcp)
    acc, cacc = accept_mask(p), accept_mask(cp)
    rows = list(zip(gens.tolist(), lags.tolist(), offs.tolist(), np.concatenate(gt).tolist(),
                    np.concatenate(gv).tolist(), np.concatenate(gc).tolist(), p.tolist(),
                    acc.astype(int).tolist(), cacc.astype(int).tolist()))
    db = sqlite3.connect(args.db)
    try:
        db.executescript(
            "CREATE TABLE IF NOT EXISTS rules(generation INTEGER,lag INTEGER,offset INTEGER,score REAL,"
            "validation REAL,control REAL,p REAL,accepted INTEGER,control_accepted INTEGER);"
            "CREATE TABLE IF NOT EXISTS run_metadata(id INTEGER PRIMARY KEY, seed_hash TEXT NOT NULL);"
            "CREATE VIEW IF NOT EXISTS scores AS SELECT * FROM rules;"
        )
        count = db.execute("SELECT COUNT(*) FROM rules").fetchone()[0]
        meta = db.execute("SELECT seed_hash FROM run_metadata WHERE id = 1").fetchone()
        stored_hash = meta[0] if meta is not None else None
        if count == len(rows) and stored_hash == seed_hash:
            pass
        elif count == 0 and stored_hash in (None, seed_hash):
            db.executemany("INSERT INTO rules VALUES(?,?,?,?,?,?,?,?,?)", rows)
            if stored_hash is None:
                db.execute("INSERT INTO run_metadata(id, seed_hash) VALUES(1, ?)", (seed_hash,))
            db.commit()
        else:
            raise RuntimeError("rules table is not empty or has a mismatched council seed hash")
    finally:
        db.close()
    print(json.dumps({"tested": len(rows), "generations": GENS, "accepted": int(acc.sum()),
                      "negative_controls": len(rows), "control_accepted": int(cacc.sum())}))

if __name__ == "__main__":
    main()
