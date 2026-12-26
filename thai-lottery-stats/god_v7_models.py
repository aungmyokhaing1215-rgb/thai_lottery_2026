"""V7: V6 ensemble plus generated lag hypotheses chosen by prefix-only validation.

Synthetic research code only; no real draw data, provider calls, or physical claims.
The returned schema matches god_v6_models.fit: models (6x10 probabilities, incl
ensemble), trials (every attempted fit/hypothesis, including failures), evidence bool.
"""
import numpy as np
import god_v6_models

_MAX_LAG = 8
_PRIOR = 12.0
_UNIFORM = np.full((6, 10), 0.1)


def _rows(history):
    out = []
    for s in history or []:
        if isinstance(s, str) and len(s) == 6 and s.isdigit():
            out.append([ord(c) - 48 for c in s])
    return np.asarray(out[-64:], dtype=int)


def _norm(p):
    p = np.asarray(p, dtype=float)
    if p.shape != (6, 10) or not np.isfinite(p).all():
        return _UNIFORM.copy()
    p = np.clip(p, 1e-6, None)
    return p / p.sum(axis=1, keepdims=True)


def _lag_probs(prefix, lag):
    """Predict each position from the same position `lag` rows earlier.

    Repeat probability is estimated from the prefix only, shrunk toward 0.1.
    """
    n = len(prefix)
    if n <= lag:
        return _UNIFORM.copy()
    hits = int((prefix[lag:] == prefix[:-lag]).sum())
    total = int(prefix[lag:].size)
    r = (hits + _PRIOR * 0.1) / (total + _PRIOR)
    p = np.full((6, 10), (1.0 - r) / 9.0)
    p[np.arange(6), prefix[-lag]] = r
    return p


def _lag_trials(rows, val_idx):
    max_lag = min(_MAX_LAG, len(rows) - 1)
    if max_lag < 1:
        return [], []
    trials, scored = [], []
    for lag in range(1, max_lag + 1):
        try:
            score = 0.0
            for t in val_idx:
                p = _lag_probs(rows[:t], lag)  # prefix-only forward validation
                if p.shape != (6, 10) or not np.isfinite(p).all() or (p <= 0).any():
                    raise ValueError('invalid probabilities')
                score += float(np.log(10.0 * p[np.arange(6), rows[t]]).sum())
            trials.append({'name': 'lag_%d' % lag, 'score': score, 'failed': False})
            scored.append((lag, score))
        except Exception as exc:
            trials.append({'name': 'lag_%d' % lag, 'score': None,
                           'failed': True, 'error': str(exc)[:80]})
    return trials, scored


def _lag_mix(rows, passed):
    mix, weight = np.zeros((6, 10)), 0.0
    for lag, score in passed:
        w = max(float(score), 1e-9)
        mix += w * _lag_probs(rows, lag)
        weight += w
    return None if weight <= 0.0 else _norm(mix / weight)


def _combine(base, lag, base_evidence, lag_evidence):
    """Skeptically shrink toward uniform when validation evidence is weak."""
    if lag is not None:
        if base_evidence:
            p = 0.55 * base + 0.30 * lag + 0.15 * _UNIFORM
        else:
            p = 0.40 * base + 0.45 * lag + 0.15 * _UNIFORM
    elif base_evidence:
        p = 0.85 * base + 0.15 * _UNIFORM
    else:
        p = 0.50 * base + 0.50 * _UNIFORM
    return _norm(p)


def fit(history):
    hist = history if isinstance(history, list) else list(history or [])
    base = god_v6_models.fit(hist)
    models = {k: _norm(v) for k, v in base.get('models', {}).items()}
    if 'ensemble' not in models:
        models['ensemble'] = _UNIFORM.copy()
    models['v6_ensemble'] = models['ensemble'].copy()
    base_trials = [dict(t) for t in base.get('trials', [])]
    trials = list(base_trials)
    rows = _rows(hist)

    if len(rows) < 2:  # cold start: strict uniform schema, failures logged
        models = {k: _UNIFORM.copy() for k in models}
        trials.append({'name': 'lag_challenger', 'score': None,
                       'failed': True, 'error': 'cold_start'})
        return {'models': {k: v.tolist() for k, v in models.items()},
                'trials': trials, 'evidence': False}

    val_size = max(1, min(8, len(rows) // 4))
    val_idx = range(len(rows) - val_size, len(rows))
    lag_trials, lag_scores = _lag_trials(rows, val_idx)
    trials.extend(lag_trials)
    threshold = float(np.log(20.0 * len(trials)))
    base_evidence = any((not t.get('failed')) and t.get('score') is not None
                        and t['score'] >= threshold for t in base_trials)
    passed = [(lag, score) for lag, score in lag_scores if score >= threshold]
    lag = _lag_mix(rows, passed)
    lag_evidence = bool(passed and lag is not None)
    evidence = bool(base_evidence or lag_evidence)
    models['ensemble'] = _combine(models['v6_ensemble'], lag, base_evidence, lag_evidence)
    return {'models': {k: v.tolist() for k, v in models.items()},
            'trials': trials, 'evidence': evidence}
