"""Deterministic NumPy-only V6 hypothesis zoo (last 64 rows, no V5/cache imports)."""
import numpy as np

UNIFORM = 0.1
NAMES = ('freq_baseline', 'copy_baseline', 'transformer', 'lstm', 'gru', 'bnn', 'symbolic')
_R = np.random.default_rng(60606)


def _arr(history):
    out = []
    for s in history or []:
        if isinstance(s, str) and len(s) == 6 and s.isdigit():
            out.append(np.array([ord(c) - 48 for c in s], dtype=int))
    return out[-64:]


def _uniform():
    return np.full((6, 10), UNIFORM, dtype=float)


def _norm(p):
    p = np.clip(np.asarray(p, dtype=float), 1e-6, None)
    return p / p.sum(axis=1, keepdims=True)


def _softmax(z):
    z = np.asarray(z, dtype=float)
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


def _probs(logits):
    p = _softmax(np.asarray(logits, dtype=float).reshape(6, 10))
    return _norm(0.95 * p + 0.05 * UNIFORM)


def _onehot(rows):
    r = np.asarray(rows, dtype=int)
    single = r.ndim == 1
    if single:
        r = r[None]
    out = np.zeros(r.shape + (10,), dtype=float)
    np.put_along_axis(out, r[..., None], 1.0, axis=-1)
    out = out.reshape(len(r), 60)
    return out[0] if single else out


def _sig(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


# causal single-head transformer with sinusoidal positional encoding (fixed seeded maps)
_TWq, _TWk, _TWv = (_R.normal(0, 0.25, (60, 24)) for _ in range(3))
_TPE = np.zeros((16, 60))
_pos = np.arange(16)[:, None]
_ang = _pos / (10000.0 ** (np.arange(0, 60, 2)[None, :] / 60.0))
_TPE[:, 0::2] = np.sin(_ang)
_TPE[:, 1::2] = np.cos(_ang)


def _transformer_feat(ctx):
    if not ctx:
        return np.zeros(84)
    rows = np.asarray(ctx[-16:])
    oh = _onehot(rows)
    m = len(rows)
    tok = oh + _TPE[:m]
    scores = (tok @ _TWq) @ (tok @ _TWk).T / np.sqrt(24.0)
    scores[np.triu_indices(m, 1)] = -1e9
    att = _softmax(scores) @ (tok @ _TWv)
    return np.concatenate([att[-1], oh[-1]])


# fixed random LSTM and GRU reservoirs (fitted readouts only)
_LWx = _R.normal(0, 0.15, (60, 64))
_LWh = _R.normal(0, 0.15, (16, 64))
_Lb = _R.normal(0, 0.1, 64)
_GWxz = _R.normal(0, 0.15, (60, 32))
_GWhz = _R.normal(0, 0.15, (16, 32))
_GWxn = _R.normal(0, 0.15, (60, 16))
_GWhn = _R.normal(0, 0.15, (16, 16))
_Gb = _R.normal(0, 0.1, 48)


def _lstm_feat(ctx):
    if not ctx:
        return np.zeros(76)
    h, c = np.zeros(16), np.zeros(16)
    for r in ctx[-32:]:
        g = _onehot(r) @ _LWx + h @ _LWh + _Lb
        i, f, o, cand = _sig(g[:16]), _sig(g[16:32]), _sig(g[32:48]), np.tanh(g[48:])
        c = f * c + i * cand
        h = o * np.tanh(c)
    return np.concatenate([h, _onehot(ctx[-1])])


def _gru_feat(ctx):
    if not ctx:
        return np.zeros(76)
    h = np.zeros(16)
    for r in ctx[-32:]:
        x = _onehot(r)
        zr = x @ _GWxz + h @ _GWhz + _Gb[:32]
        z, rr = _sig(zr[:16]), _sig(zr[16:])
        n = np.tanh(x @ _GWxn + (rr * h) @ _GWhn + _Gb[32:])
        h = (1 - z) * n + z * h
    return np.concatenate([h, _onehot(ctx[-1])])


# approximate Bayesian neural net: MC dropout over one seeded random hidden layer
_BW1 = _R.normal(0, 0.2, (120, 32))
_Bb1 = _R.normal(0, 0.1, 32)


def _bnn_x(ctx):
    if not ctx:
        return np.zeros(120)
    rows = np.asarray(ctx[-8:])
    return np.concatenate([_onehot(rows[-1]), _onehot(rows).mean(axis=0)])


def _bnn_fit(train):
    xs, ys = [], []
    for t in range(1, len(train)):
        xs.append(_bnn_x(train[:t]))
        y = np.zeros(60)
        y[train[t] + 10 * np.arange(6)] = 1.0
        ys.append(y)
    if not xs:
        return None
    X, Y = np.asarray(xs), np.asarray(ys)
    H = np.tanh(X @ _BW1 + _Bb1)
    W = np.linalg.solve(H.T @ H + 2.0 * np.eye(32), H.T @ Y)

    def predict(ctx):
        if not ctx:
            return _uniform()
        h0 = np.tanh(_bnn_x(ctx) @ _BW1 + _Bb1)
        rng = np.random.default_rng(777)
        acc = np.zeros((6, 10))
        for _ in range(8):
            mask = (rng.random(32) >= 0.2) / 0.8
            acc += _softmax(((h0 * mask) @ W).reshape(6, 10))
        return _norm(acc / 8.0)
    return predict


def _ridge(feat, train, dim, lam=2.0):
    xs, ys = [], []
    for t in range(1, len(train)):
        xs.append(feat(train[:t]))
        y = np.zeros(60)
        y[train[t] + 10 * np.arange(6)] = 1.0
        ys.append(y)
    if not xs:
        return None
    X, Y = np.asarray(xs), np.asarray(ys)
    W = np.linalg.solve(X.T @ X + lam * np.eye(dim), X.T @ Y)

    def predict(ctx):
        return _probs((feat(ctx) @ W).reshape(6, 10))
    return predict


def _freq_pred(ctx):
    if not ctx:
        return _uniform()
    counts = _onehot(np.asarray(ctx[-64:])).sum(axis=0).reshape(6, 10)
    return _norm(counts + 0.5)


def _copy_pred(ctx):
    if len(ctx) < 2:
        return _uniform()
    rows = np.asarray(ctx[-64:])
    same = (rows[1:] == rows[:-1]).sum(axis=0)
    r = np.clip((same + 1.0) / (len(rows) - 1 + 2.0), 0.02, 0.95)
    p = (1.0 - r[:, None]) * UNIFORM * np.ones((6, 10))
    p[np.arange(6), rows[-1]] += r
    return _norm(p)


# symbolic regression over lagged digit indicators and positional digit frequency
def _sym_probs(ctx, w):
    if not ctx:
        return _uniform()
    rows = np.asarray(ctx[-64:])
    freq = _onehot(rows).sum(axis=0).reshape(6, 10)
    freq = (freq + 0.5) / (len(rows) + 5.0)
    logits = w[0] * np.log(freq)
    for lag in range(1, 5):
        if len(rows) >= lag:
            logits = logits + w[lag] * _onehot(rows[-lag]).reshape(6, 10)
    return _probs(logits)


def _sym_fit(rows):
    rng = np.random.default_rng(909 + len(rows))
    pop = rng.normal(0, 0.2, (8, 5))
    pop[:, 0] += 0.7

    def score(w):
        total, count = 0.0, 0
        for t in range(max(1, len(rows) - 24), len(rows)):
            p = _sym_probs(rows[:t], w)
            total += np.log(p[np.arange(6), rows[t]]).sum()
            count += 1
        return total / max(1, count)

    for _ in range(4):
        sc = np.array([score(w) for w in pop])
        order = np.argsort(-sc)
        new = [pop[order[0]].copy(), pop[order[1]].copy()]
        while len(new) < 8:
            a, b = pop[rng.integers(8)], pop[rng.integers(8)]
            child = np.where(rng.random(5) < 0.5, a, b)
            child = child + (rng.random(5) < 0.35) * rng.normal(0, 0.2, 5)
            child[0] = np.clip(child[0], 0.0, 2.0)
            child[1:] = np.clip(child[1:], -1.0, 1.0)
            new.append(child)
        pop = np.asarray(new)
    return pop[int(np.argmax([score(w) for w in pop]))]


def _make(name, train):
    if name == 'freq_baseline':
        return _freq_pred
    if name == 'copy_baseline':
        return _copy_pred
    if name == 'transformer':
        return _ridge(_transformer_feat, train, 84)
    if name == 'lstm':
        return _ridge(_lstm_feat, train, 76)
    if name == 'gru':
        return _ridge(_gru_feat, train, 76)
    if name == 'bnn':
        return _bnn_fit(train)
    if name == 'symbolic':
        if len(train) < 2:
            return None
        w = _sym_fit(train)
        return lambda ctx: _sym_probs(ctx, w)
    raise ValueError('unknown model: ' + str(name))


def fit(history):
    rows = _arr(history)
    if len(rows) < 2:
        return {'models': {n: _uniform().tolist() for n in NAMES + ('ensemble',)},
                'trials': [{'name': n, 'score': None, 'failed': True, 'error': 'cold_start'} for n in NAMES],
                'evidence': False}
    val_size = max(1, min(8, len(rows) // 4))
    train, val = rows[:-val_size], rows[-val_size:]
    trials, scores = [], {}
    for name in NAMES:
        try:
            pred = _make(name, train)
            if pred is None:
                raise ValueError('insufficient training rows')
            total = 0.0
            for j in range(len(val)):
                ctx = (train + val[:j])[-64:]
                p = pred(ctx)
                if p.shape != (6, 10) or not np.isfinite(p).all() or (p <= 0).any():
                    raise ValueError('invalid probabilities')
                total += float(np.log(10.0 * p[np.arange(6), val[j]]).sum())
            trials.append({'name': name, 'score': total, 'failed': False})
            scores[name] = total
        except Exception as exc:
            trials.append({'name': name, 'score': None, 'failed': True, 'error': str(exc)[:80]})
    threshold = float(np.log(20.0 * len(NAMES)))
    best = max(scores.values()) if scores else None
    evidence = bool(best is not None and best >= threshold)
    models = {}
    for name in NAMES:
        try:
            pred = _make(name, rows)
            models[name] = _uniform() if pred is None else _norm(pred(rows))
        except Exception:
            models[name] = _uniform()
    if scores:
        names = list(scores)
        z = np.clip(np.array([scores[n] for n in names]), -threshold, 2.0 * threshold)
        w = np.exp(0.2 * (z - z.max()))
        w /= w.sum()
        mix = sum(w[i] * models[names[i]] for i in range(len(names)))
        alpha = 0.15 if evidence else 0.5
        models['ensemble'] = _norm((1.0 - alpha) * mix + alpha * UNIFORM)
    else:
        models['ensemble'] = _uniform()
    return {'models': {k: np.asarray(v, dtype=float).tolist() for k, v in models.items()},
            'trials': trials, 'evidence': evidence}
