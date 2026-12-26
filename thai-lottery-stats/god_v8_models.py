"""Vectorised V8 independent model suite: 2880 lagged offset hypotheses + predictive models (numpy + stdlib only)."""
import math
from functools import lru_cache
import numpy as np

LAGS, POS, DIG = 8, 6, 10
NH = LAGS * POS * POS * DIG
EPS = 1e-12
LM = math.log(0.25 / 0.1)
LX = math.log((0.75 / 9.0) / 0.1)
THRESH = math.log(NH / 0.05)
Z_A = 1.959963984540054
Z_B = 0.8416212335729143
KEYS = ("uniform", "pool", "hmm", "gp", "mi", "entropy", "ensemble")
NAMES = [f"lag{l}-src{s}-dst{d}-off{o}" for l in range(1, LAGS + 1)
         for s in range(POS) for d in range(POS) for o in range(DIG)]


def _norm(p):
    p = np.maximum(p, EPS)
    return p / p.sum(axis=-1, keepdims=True)


def _scores(x):
    B, T, _ = x.shape
    scores = np.zeros((B, NH), dtype=np.float64)
    world = (np.arange(B, dtype=np.int32) * (POS * POS * DIG))[:, None, None, None]
    pair = (np.arange(POS * POS, dtype=np.int32) * DIG).reshape(1, 1, POS, POS)
    for lag in range(1, LAGS + 1):
        n = T - lag
        if n <= 0:
            continue
        a, b = x[:, :n, :], x[:, lag:, :]
        d = ((b[:, :, None, :] - a[:, :, :, None]) % DIG).astype(np.int32)  # (B,n,src,dst)
        idx = world + pair + d
        c = np.bincount(idx.ravel(), minlength=B * POS * POS * DIG)
        c = c.reshape(B, POS * POS * DIG).astype(np.float64)
        base = (lag - 1) * POS * POS * DIG
        scores[:, base:base + POS * POS * DIG] = c * LM + (n - c) * LX
    return scores


def _mi_model(x):
    B, T, _ = x.shape
    n = T - 1
    p = np.full((B, POS, DIG), 0.1, dtype=np.float64)
    best_mi = np.zeros(B, dtype=np.float64)
    if n <= 0:
        return p, best_mi
    rows = np.arange(B)
    dig = np.arange(DIG)
    for dst in range(POS):
        b_oh = (x[:, 1:, dst][:, :, None] == dig).astype(np.float32)
        log_pb = np.log(b_oh.mean(axis=1) + 1e-12)
        mi_best = np.full(B, -np.inf, dtype=np.float32)
        J_best = np.zeros((B, DIG, DIG), dtype=np.float32)
        src_best = np.zeros(B, dtype=np.intp)
        for src in range(POS):
            a_oh = (x[:, :-1, src][:, :, None] == dig).astype(np.float32)
            log_pa = np.log(a_oh.mean(axis=1) + 1e-12)
            J = np.matmul(a_oh.transpose(0, 2, 1), b_oh)
            q = J / n + 1e-12
            mi = (q * (np.log(q) - log_pa[:, :, None] - log_pb[:, None, :])).sum(axis=(1, 2))
            better = mi > mi_best
            mi_best = np.where(better, mi, mi_best)
            J_best = np.where(better[:, None, None], J, J_best)
            src_best = np.where(better, src, src_best)
        cond = (J_best + 1.0) / (J_best.sum(axis=-1, keepdims=True) + DIG)
        a_last = x[rows, T - 1, src_best].astype(np.intp)
        p[:, dst, :] = 0.5 * 0.1 + 0.5 * cond[rows, a_last, :]
        best_mi = np.maximum(best_mi, mi_best)
    return _norm(p), best_mi


@lru_cache(maxsize=None)
def _gp_weights(T):
    t = np.arange(T, dtype=np.float64)
    diff = t[:, None] - t[None, :]
    K = np.exp(-0.5 * (diff / 4.0) ** 2) + np.eye(T)
    k = np.exp(-0.5 * ((T - t) / 4.0) ** 2)
    return np.linalg.solve(K, k)


def _gp_model(x):
    B, T, _ = x.shape
    dig = np.arange(DIG)
    Y = (x[:, :, :, None] == dig).astype(np.float64)
    centered = Y - 0.1
    w = _gp_weights(T)
    pred = np.tensordot(centered, w, axes=([1], [0])) + 0.1
    pred = np.clip(pred, 0.0, None)
    return _norm(pred)


def _lag_model(x, scores):
    B, T, _ = x.shape
    p = np.full((B, POS, DIG), 0.1, dtype=np.float64)
    S = scores.reshape(B, LAGS, POS, POS, DIG)
    for dst in range(POS):
        sub = S[:, :, :, dst, :].reshape(B, LAGS * POS * DIG)
        ok = sub >= THRESH
        has = ok.any(axis=1)
        idx = np.argmax(np.where(ok, sub, -np.inf), axis=1)
        for b in range(B):
            if not has[b]:
                continue
            li = int(idx[b])
            lag = li // (POS * DIG) + 1
            rem = li % (POS * DIG)
            src = rem // DIG
            off = rem % DIG
            pred_digit = (int(x[b, T - lag, src]) + off) % DIG
            p[b, dst, :] = 0.75 / 9.0
            p[b, dst, pred_digit] = 0.25
    return p


def _sprt(x):
    T = x.shape[1]
    log19 = math.log(19.0)
    if T <= 1:
        return 0.0, 0, 0, []
    a = x[0, :-1, 0].astype(np.intp)
    b = x[0, 1:, 0].astype(np.intp)
    llr = np.where((b - a) % DIG == 0, LM, LX)
    cum = np.cumsum(llr)
    seq = [float(v) for v in cum]
    stat = float(cum[-1])
    decision = 0
    stop_time = int(cum.shape[0])
    for i in range(cum.shape[0]):
        val = float(cum[i])
        if val >= log19:
            decision = 1
            stop_time = i + 1
            stat = val
            break
        if val <= -log19:
            decision = -1
            stop_time = i + 1
            stat = val
            break
    return stat, decision, stop_time, seq


def batch(x):
    x = np.asarray(x)
    if x.ndim != 3 or x.shape[-1] != POS:
        raise ValueError("x must have shape (B, T, 6)")
    if not np.issubdtype(x.dtype, np.integer):
        raise ValueError("x must contain integer digits 0..9")
    if x.size and (int(x.min()) < 0 or int(x.max()) >= DIG):
        raise ValueError("x must contain integer digits 0..9")
    x = x.astype(np.int16, copy=False)
    B, T, _ = x.shape
    uniform = np.full((B, POS, DIG), 0.1, dtype=np.float64)
    if T <= 1:
        return {k: uniform.copy() for k in KEYS}, np.zeros((B, NH), dtype=np.float64)
    scores = _scores(x)
    cnt = np.empty((B, POS, DIG), dtype=np.float64)
    for dgt in range(DIG):
        cnt[:, :, dgt] = (x == dgt).sum(axis=1)
    glob = (cnt.sum(axis=1) + 0.5) / (POS * T + 5.0)
    pool = _norm((cnt + 20.0 * glob[:, None, :]) / (T + 20.0))
    pemp = (cnt + 0.5) / (T + 5.0)
    H = -(pemp * np.log(pemp)).sum(axis=-1, keepdims=True)
    shr = np.clip(1.0 - H / math.log(DIG), 0.0, 1.0)
    ent = _norm(uniform + shr * (pemp - uniform))
    r = 0.35
    oth = (1.0 - r) / (DIG - 1)
    A = np.array([[0.9, 0.1], [0.1, 0.9]])
    alpha = np.full((B, POS, 2), 0.5)
    for t in range(1, T):
        rep = np.where(x[:, t, :] == x[:, t - 1, :], r, oth)
        lik = np.stack((rep, np.full((B, POS), 0.1)), axis=-1)
        alpha = (alpha @ A.T) * lik
        alpha /= alpha.sum(axis=-1, keepdims=True)
    ps = alpha @ A.T
    pred_rep = np.full((B, POS, DIG), oth)
    pred_rep[np.arange(B)[:, None], np.arange(POS)[None, :], x[:, -1, :].astype(np.intp)] = r
    hmm = _norm(ps[:, :, 0:1] * pred_rep + ps[:, :, 1:2] * 0.1)
    gp = _gp_model(x)
    mi, _ = _mi_model(x)
    lagp = _lag_model(x, scores)
    avg = (pool + hmm + gp + mi + ent + lagp) / 6.0
    ev = (scores.max(axis=1) >= THRESH)[:, None, None]
    wgt = np.where(ev, 0.15, 0.0)
    ens = _norm((1.0 - wgt) * uniform + wgt * avg)
    models = {"uniform": uniform, "pool": pool, "hmm": hmm, "gp": gp,
              "mi": mi, "entropy": ent, "ensemble": ens}
    return models, scores


def _validate_digit(v):
    if isinstance(v, (bool, np.bool_)) or not isinstance(v, (int, np.integer)):
        raise ValueError("digits must be integers 0..9")
    iv = int(v)
    if iv < 0 or iv >= DIG:
        raise ValueError("digits must be integers 0..9")
    return iv


def fit(history):
    if isinstance(history, str):
        if any(not (("0" <= ch <= "9") or ch.isspace()) for ch in history):
            raise ValueError("history strings must contain only digits 0..9")
        flat = "".join(history.split())
        if len(flat) % POS != 0:
            raise ValueError("history string length must be a multiple of 6")
        items = [flat[i:i + POS] for i in range(0, len(flat), POS)]
    else:
        try:
            items = list(history)
        except TypeError:
            raise ValueError("history must be a string or sequence of rows")
    rows = []
    for item in items:
        if isinstance(item, str):
            s = item.strip()
            if len(s) != POS or any(not ("0" <= ch <= "9") for ch in s):
                raise ValueError("row strings must be 6 digits 0..9")
            row = [int(ch) for ch in s]
        else:
            try:
                vals = list(item)
            except TypeError:
                raise ValueError("each history row must be 6 digits 0..9")
            if len(vals) != POS:
                raise ValueError("each history row must be 6 digits 0..9")
            row = [_validate_digit(v) for v in vals]
        rows.append(row)
    rows = rows[-48:]
    x = (np.asarray(rows, dtype=np.int16).reshape(1, len(rows), POS)
         if rows else np.zeros((1, 0, POS), dtype=np.int16))
    models, scores = batch(x)
    sc = scores[0]
    trials = [{"name": NAMES[i], "score": float(sc[i])} for i in range(NH)]
    maxs = float(sc.max()) if NH else 0.0
    T = x.shape[1]
    _, mi_best = _mi_model(x)
    ens_p = np.maximum(models["ensemble"][0], EPS)
    log19 = math.log(19.0)
    sprt_stat, sprt_decision, sprt_stop_time, sprt_seq = _sprt(x)
    power_n = {}
    for inc in (0.001, 0.005, 0.01):
        p0 = 0.1
        p1 = p0 + inc
        n = ((Z_A * math.sqrt(p0 * (1.0 - p0))
              + Z_B * math.sqrt(p1 * (1.0 - p1))) / inc) ** 2
        power_n[f"{inc}"] = int(math.ceil(n))
    diag = {
        "rows": int(T), "available_lag1": int(max(0, T - 1)),
        "n_hypotheses": int(NH), "threshold": float(THRESH), "max_score": maxs,
        "mutual_information_max": max(0.0, float(mi_best.max())),
        "entropy_ensemble_mean": float(-(ens_p * np.log(ens_p)).sum(-1).mean()),
        "sprt_stat": float(sprt_stat), "sprt_upper": float(log19), "sprt_lower": float(-log19),
        "sprt_decision": int(sprt_decision), "sprt_stop_time": int(sprt_stop_time),
        "sprt_sequence": sprt_seq,
        "power_n": power_n,
        "power_n_0.001": int(power_n["0.001"]),
        "power_n_0.005": int(power_n["0.005"]),
        "power_n_0.01": int(power_n["0.01"]),
        "alpha": 0.05,
    }
    out = {k: [[float(v) for v in r] for r in models[k][0]] for k in KEYS}
    return {"models": out, "trials": trials, "evidence": bool(maxs >= THRESH), "diagnostics": diag}
