import math, random
import numpy as np

_P, _D, _K, _EPS = 6, 10, 8, 1e-7
_p = np.arange(_P); _f = np.arange(_D); _h = np.arange(6); _mp = np.arange(3); _k = np.arange(_K)
_pe = np.sin(_k[:, None] / (10.0 ** (np.arange(4) / 4.0)))
_q = np.cos((_p[:, None] + 1) * np.array([0.35, 0.75, 1.15, 1.65]))
_kd = np.sin((_f[:, None] + 1) * np.array([0.5, 0.9, 1.3, 1.9]))
_att = (np.einsum("pj,kj,dj->pkd", _q, _pe, _kd) * 2.2 - 0.12 * _k[None, :, None]
        + 0.15 * np.cos(_p[:, None, None] + _f[None, None, :]))
_w1 = 0.6 * np.sin((_p[:, None, None] + 1) * 0.6 + (_f[None, :, None] + 1) * 0.55 + (_h[None, None, :] + 1) * 1.1)
_w2 = 0.7 * np.cos((_p[:, None, None] + 1) * 0.4 + (_h[None, :, None] + 1) * 0.9 + (_f[None, None, :] + 1) * 1.3)
_b2 = 0.1 * np.cos(_p[:, None] + _f[None, :])
_mask = ((((_mp[:, None, None] + 1) * (_p[None, :, None] + 1) * (_h[None, None, :] + 1)) % 4) != 0)
_GP_RULES = [(1, 0, 1.4), (1, 1, 0.6), (2, -1, 0.5), (2, 0, 0.8), (3, 1, 0.45), (4, 0, 0.35), (6, 0, 0.3)]
_KEYS = ("attention", "bayes", "hsmm", "gp", "ensemble"); _CAND = _KEYS[:4]


def _uniform(b):
    return np.full((b, _P, _D), 1.0 / _D, dtype=np.float32)


def _softmax(z):
    z = z - z.max(axis=-1, keepdims=True); e = np.exp(z)
    return (e / e.sum(axis=-1, keepdims=True)).astype(np.float32, copy=False)


def _dist(s):
    s = s + np.float32(_EPS)
    return (s / s.sum(axis=-1, keepdims=True)).astype(np.float32, copy=False)


def _raw(x):
    a = np.asarray(x)
    if a.ndim != 3 or a.shape[2] != _P: raise ValueError("x must have shape (B,T,6)")
    b, t, _ = a.shape
    if b == 0:
        u = _uniform(0); return {k: u.copy() for k in _KEYS}
    if t == 0:
        u = _uniform(b); return {k: u.copy() for k in _KEYS}
    idx = np.asarray(a[:, -48:, :], dtype=np.int16) % 10; t = idx.shape[1]
    rows = np.arange(b)[:, None]; cols = np.arange(_P)[None, :]
    counts = np.zeros((b, _P, _D), dtype=np.float32)
    for ti in range(t): counts[rows, cols, idx[:, ti, :]] += np.float32(1.0)
    freq = (counts + np.float32(0.5)) / np.float32(t + 5.0)
    kk = min(t, _K); lg = np.empty((b, _P, kk), dtype=np.float32)
    for j in range(kk): lg[:, :, j] = _att[cols, j, idx[:, t - 1 - j, :]]
    aw = _softmax(lg); att = np.zeros((b, _P, _D), dtype=np.float32)
    for j in range(kk): att[rows, cols, idx[:, t - 1 - j, :]] += aw[:, :, j]
    att = _dist(att + np.float32(0.35) * freq)
    feat = counts / np.float32(t); hpre = np.tanh(np.einsum("bpf,pfh->bph", feat, _w1))
    ssum = np.zeros((b, _P, _D), dtype=np.float32); ssq = np.zeros_like(ssum)
    for m in range(_mp.shape[0]):
        hd = hpre * (_mask[m].astype(np.float32) / np.float32(0.75))
        lo = np.einsum("bph,phd->bpd", hd, _w2) + _b2; ssum += lo; ssq += lo * lo
    mean = ssum / np.float32(_mp.shape[0]); var = np.maximum(ssq / np.float32(_mp.shape[0]) - mean * mean, np.float32(0.0))
    bayes = _softmax(mean / (np.float32(1.0) + np.float32(0.15) * var))
    last = idx[:, t - 1, :]; rlen = np.ones((b, _P), dtype=np.int32); alive = np.ones((b, _P), dtype=bool)
    if t > 1:
        for lag in range(1, t):
            same = idx[:, t - 1 - lag, :] == last; rlen += (alive & same).astype(np.int32); alive &= same
    rep = np.zeros((b, _P), dtype=np.float32)
    if t > 1:
        for ti in range(1, t): rep += (idx[:, ti, :] == idx[:, ti - 1, :]).astype(np.float32)
        pr = (rep + np.float32(0.5)) / np.float32(t - 1 + 5.0)
        expc = np.float32(0.1 * (t - 1)); sd = np.float32(math.sqrt(0.09 * (t - 1)))
        z = np.abs((rep - expc) / sd); wrep = np.float32(1.0) / (np.float32(1.0) + np.exp(-(z - np.float32(1.5))))
        dur = np.float32(1.0) / np.maximum(np.float32(1e-3), np.float32(1.0) - pr)
        cont = np.clip(pr * (np.float32(1.0) - np.float32(0.15) * np.maximum(rlen - dur, 0.0)), np.float32(0.01), np.float32(0.99))
        bump = wrep * cont; hsmm = freq * (np.float32(1.0) - bump[:, :, None]); hsmm[rows, cols, last] += bump
    else: hsmm = freq.copy()
    pi = np.zeros((b, _P), dtype=np.float32); run = np.zeros((b, _P), dtype=np.int16)
    if t > 1:
        for ti in range(1, t):
            exit_p = np.clip(np.float32(0.05) + np.float32(0.15) * run, np.float32(0.05), np.float32(0.85))
            pi_pred = pi * (np.float32(1.0) - exit_p) + (np.float32(1.0) - pi) * np.float32(0.05)
            observed = idx[:, ti, :] == idx[:, ti - 1, :]
            lik_rep = np.where(observed, np.float32(0.9), np.float32(0.1))
            lik_iid = np.where(observed, np.float32(0.1), np.float32(0.9))
            num = pi_pred * lik_rep
            den = num + (np.float32(1.0) - pi_pred) * lik_iid
            pi = num / np.maximum(den, np.float32(_EPS))
            run = np.where(observed, run + np.int16(1), np.int16(0))
    exit_next = np.clip(np.float32(0.05) + np.float32(0.15) * run, np.float32(0.05), np.float32(0.85))
    pi_next = pi * (np.float32(1.0) - exit_next) + (np.float32(1.0) - pi) * np.float32(0.05)
    filt = np.array(np.broadcast_to(np.float32(0.1) * (np.float32(1.0) - pi_next[:, :, None]), (b, _P, _D)), dtype=np.float32, copy=True)
    filt[rows, cols, last] += pi_next
    hsmm = _dist(np.float32(0.5) * hsmm + np.float32(0.5) * filt)
    gp = np.float32(0.35) * freq
    for lag, off, wt in _GP_RULES:
        if lag < t:
            d = (idx[:, t - 1 - lag, :] + off) % 10; gp[rows, cols, d] += np.float32(wt)
    gp = _dist(gp)
    if t > 2:
        max_lag = min(8, t - 2)
        lags = np.arange(1, max_lag + 1, dtype=np.int16)
        offs = np.arange(_D, dtype=np.int16)
        grid_scores = np.full((b, lags.shape[0], _D), -1.0, dtype=np.float32)
        for li, lag in enumerate(lags):
            src = idx[:, :-lag - 1, :]; tgt = idx[:, lag + 1:, :]
            pred = (src[:, None, :, :] + offs[None, :, None, None]) % 10
            grid_scores[:, li, :] = (pred == tgt[:, None, :, :]).mean(axis=(2, 3)).astype(np.float32)
        order = np.argsort(-grid_scores.reshape(b, -1), axis=1, kind="stable")
        bi = np.arange(b)
        best_flat = order[:, 0]; second_flat = order[:, 1]
        lag_best = lags[best_flat // _D]; off_best = (best_flat % _D).astype(np.int16)
        off_second = (second_flat % _D).astype(np.int16)
        cand_lags = np.stack([lag_best, lag_best, lag_best, lag_best], axis=1)
        cand_offs = np.stack([off_best, off_second, (off_second + 1) % 10, (off_second - 1) % 10], axis=1)
        cand_scores = np.zeros((b, 4), dtype=np.float32)
        for lag in range(1, max_lag + 1):
            valid = cand_lags == lag
            if not valid.any(): continue
            src = idx[:, :-lag - 1, :]; tgt = idx[:, lag + 1:, :]
            pred = (src[:, None, :, :] + cand_offs[:, :, None, None]) % 10
            match = (pred == tgt[:, None, :, :]).mean(axis=(2, 3)).astype(np.float32)
            cand_scores = np.where(valid, match, cand_scores)
        win_col = np.argsort(-cand_scores, axis=1, kind="stable")[:, 0]
        win_lag = cand_lags[bi, win_col]; win_off = cand_offs[bi, win_col]
        source = idx[bi[:, None], (t - 1 - win_lag.astype(np.int64))[:, None], cols]
        next_digit = (source + win_off[:, None]) % 10
        onehot = np.zeros((b, _P, _D), dtype=np.float32)
        onehot[bi[:, None], cols, next_digit] = np.float32(1.0)
        gp = _dist(np.float32(0.5) * gp + np.float32(0.5) * onehot)
    ens = _dist(np.float32(0.25) * att + np.float32(0.20) * bayes + np.float32(0.30) * hsmm + np.float32(0.25) * gp)
    models = {"attention": att, "bayes": bayes, "hsmm": hsmm, "gp": gp, "ensemble": ens}
    return models


def _core(x):
    a = np.asarray(x)
    if a.ndim != 3 or a.shape[2] != _P: raise ValueError("x must have shape (B,T,6)")
    b, t, _ = a.shape
    u = np.full((b, _P, _D), 0.1, dtype=np.float64)
    if b == 0 or t < 12:
        return ({k: u.copy() for k in _KEYS}, np.zeros(b, dtype=bool),
                {k: np.zeros(b, dtype=np.float64) for k in _CAND},
                {k: np.full(b, 0.25, dtype=np.float64) for k in _CAND})
    pref = _raw(a[:, :-6, :]); full = _raw(a)
    held = (np.asarray(a[:, -6:, :], dtype=np.int16) % 10).transpose(0, 2, 1)
    br = np.arange(b)[:, None, None]; pr = np.arange(_P)[None, :, None]
    gains = {k: np.log(10.0 * pref[k].astype(np.float64)[br, pr, held]).sum(axis=(1, 2)) for k in _CAND}
    gm = np.stack([gains[k] for k in _CAND], axis=1)
    mx = gm.max(axis=1); gate = mx > math.log(400.0)
    we = np.exp(gm - mx[:, None]); w = we / we.sum(axis=1, keepdims=True)
    src = np.zeros((b, _P, _D), dtype=np.float64)
    for i, k in enumerate(_CAND): src += w[:, i, None, None] * full[k].astype(np.float64)
    mix = 0.85 * src + 0.10 * u + 0.05 * ((1.0 - src) / 9.0)
    s = gate[:, None, None]
    models = {k: np.where(s, full[k].astype(np.float64), u) for k in _CAND}
    models["ensemble"] = np.where(s, mix, u)
    return models, gate, gains, {k: w[:, i] for i, k in enumerate(_CAND)}


def batch(x):
    models, flags, _, _ = _core(x)
    return models, flags


def _parse(history):
    if isinstance(history, str): history = [history]
    elif isinstance(history, (bytes, bytearray)): raise ValueError("history entries must be six ASCII digits")
    else:
        try: history = list(history)
        except TypeError: raise ValueError("history entries must be six ASCII digits")
    out = []
    for s in history:
        if not isinstance(s, str) or len(s) != 6 or not all("0" <= c <= "9" for c in s):
            raise ValueError("history entries must be six ASCII digits")
        out.append([ord(c) - 48 for c in s])
    return np.asarray(out, dtype=np.int16).reshape(-1, 6) if out else np.zeros((0, 6), dtype=np.int16)


def _rule_fit(seg, lag, off):
    if seg.shape[0] <= lag + 1: return 0.0
    return float(((seg[:-lag - 1] + off) % 10 == seg[lag + 1:]).mean())


def fit(history):
    arr = _parse(history); n = arr.shape[0]
    win = arr[-48:] if n else np.zeros((0, 6), dtype=np.int16)
    m, fl, gains, weights = _core(win.reshape(1, -1, 6))
    model_lists = {k: np.asarray(m[k][0], dtype=np.float64).tolist() for k in m}
    evidence = bool(fl[0])
    trials = [{"name": k, "score": round(float(gains[k][0]), 6)} for k in _CAND]
    meta = {k: float(weights[k][0]) for k in _CAND}
    vstart = max(0, n - 6) if n > 6 else 0; train = arr[:vstart]
    diag = {"n": int(n), "validation_rows": int(6 if n >= 12 else 0), "meta_weights": {k: round(float(meta[k]), 6) for k in _CAND}}
    if train.shape[0] >= 4:
        rng = random.Random(0x9E3779B1); pop = list(_GP_RULES)
        best = max(pop, key=lambda r: _rule_fit(train, r[0], r[1]))
        for gen in range(5):
            scored = [(_rule_fit(train, l, o), (l, o, w)) for l, o, w in pop]
            scored.sort(key=lambda z: z[0], reverse=True)
            trials.append({"name": "gp_gen%d_best" % gen, "score": round(float(scored[0][0]), 6)})
            elite = [r for _, r in scored[:4]]; children = []
            while len(elite) + len(children) < len(pop):
                a = elite[rng.randrange(len(elite))]; c = elite[rng.randrange(len(elite))]
                l = a[0] if rng.random() < 0.5 else c[0]; o = a[1] if rng.random() < 0.5 else c[1]; w = a[2] if rng.random() < 0.5 else c[2]
                if rng.random() < 0.5: l = rng.randint(1, 8)
                if rng.random() < 0.5: o = rng.randint(-2, 2)
                if rng.random() < 0.3: w = rng.choice([0.3, 0.45, 0.6, 0.8, 1.0, 1.4])
                children.append((l, o, w))
            pop = elite + children; best = scored[0][1]
        diag["best_gp_rule"] = [best[0], best[1], round(float(best[2]), 4)]
        diag["best_gp_fitness"] = round(_rule_fit(train, best[0], best[1]), 6)
    return {"models": model_lists, "trials": trials, "diagnostics": diag, "evidence": evidence}
