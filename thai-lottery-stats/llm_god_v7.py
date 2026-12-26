"""Local prospective V7. Models are fitted only from earlier settled V7 rows."""
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from thai_time import THAILAND_TZ
import llm_god as god
import llm_god_v5 as v5
import god_v7_models

VERSION = 'llm-god-v7'
REPORT = Path(__file__).with_name('docs') / 'god-v7-simulation.json'
NULL_HIT_PROB = 5e-6
Z95 = 1.959963984540054


def _finite(value):
    if value is None:
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _fitted(history):
    fit = god_v7_models.fit(list(history))
    if not isinstance(fit, dict):
        raise ValueError('invalid V7 model fit')
    models = fit.get('models')
    trials = fit.get('trials')
    if not isinstance(models, dict) or not isinstance(trials, list) or 'ensemble' not in models:
        raise ValueError('invalid V7 model fit')
    clean = {}
    for name, probs in models.items():
        p = np.asarray(probs, float)
        if (p.shape != (6, 10) or not np.all(np.isfinite(p)) or
                not np.all(p > 0) or not np.allclose(p.sum(1), 1) or
                np.any(p.sum(1) <= 0)):
            raise ValueError('invalid V7 model probabilities')
        clean[str(name)] = p.tolist()
    return clean, trials, bool(fit.get('evidence'))


def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS god_v7('
               'day TEXT PRIMARY KEY, forecast TEXT NOT NULL, result TEXT)')


def _binomial_tail(n, k, p=NULL_HIT_PROB):
    if n <= 0:
        return None
    if k <= 0:
        return 1.0
    if k > n:
        return 0.0
    lp, lq = math.log(p), math.log1p(-p)
    logs = [math.lgamma(n + 1) - math.lgamma(j + 1) - math.lgamma(n - j + 1)
            + j * lp + (n - j) * lq for j in range(k, n + 1)]
    peak = max(logs)
    tail = sum(math.exp(x - peak) for x in logs)
    return _finite(min(1.0, math.exp(peak) * tail))


def _wilson(hits, n):
    if n <= 0:
        return [None, None]
    ph = hits / n
    den = 1.0 + Z95 * Z95 / n
    centre = (ph + Z95 * Z95 / (2.0 * n)) / den
    margin = (Z95 * math.sqrt(max(0.0, ph * (1.0 - ph) / n +
                                  Z95 * Z95 / (4.0 * n * n))) / den)
    return [max(0.0, centre - margin), min(1.0, centre + margin)]


def _comparison(db):
    settled = []
    for day, raw_f, raw_r in db.execute(
            'SELECT day,forecast,result FROM god_v7 WHERE result IS NOT NULL ORDER BY day'):
        settled.append((day, json.loads(raw_f), json.loads(raw_r)))
    wins = dict(v2=0, v3=0, v4=0, v5=0, v6=0, v7=0, control=0)
    common = 0
    rows = {day: result for day, _, result in settled}
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if {'god_v3_pairs', 'god_v4', 'god_v5', 'god_v6', 'god_v7'} <= tables:
        query = ('SELECT a.day,a.result,b.result,c.result,d.result,e.result '
                 'FROM god_v3_pairs a JOIN god_v4 b ON a.day=b.day '
                 'JOIN god_v5 c ON a.day=c.day JOIN god_v6 d ON a.day=d.day '
                 'JOIN god_v7 e ON a.day=e.day WHERE a.result IS NOT NULL '
                 'AND b.result IS NOT NULL AND c.result IS NOT NULL '
                 'AND d.result IS NOT NULL AND e.result IS NOT NULL')
        for day, a, b, c, d, e in db.execute(query):
            r, s, t, u, w = (json.loads(raw) for raw in (a, b, c, d, e))
            own = rows.get(day)
            if own is None or not (
                    r['actual'] == s['actual'] == t['actual'] ==
                    u['actual'] == w['actual'] == own['actual']):
                continue
            common += 1
            wins['v2'] += int(r['v2'])
            wins['v3'] += int(r['v3'])
            wins['v4'] += int(s['hit'])
            wins['v5'] += int(t['hit'])
            wins['v6'] += int(u['hit'])
            wins['v7'] += int(w['hit'])
            wins['control'] += int(r['random'])
    n = len(settled)
    hits = sum(int(result['hit']) for _, _, result in settled)
    mrr = log_loss = brier = ece = p_value = None
    ci = [None, None]
    if n:
        mrrs, losses, briers, confs, correct = [], [], [], [], []
        for _, frozen, result in settled:
            digits = [int(ch) for ch in str(result['actual'])]
            probs = np.asarray(frozen['models']['ensemble'], float)
            rank = result.get('rank')
            if rank and rank > 0:
                mrrs.append(1.0 / rank)
            row_loss = row_brier = 0.0
            for i, digit in enumerate(digits):
                p = probs[i]
                row_loss -= math.log(float(p[digit]))
                row_brier += float(np.sum(p * p) - 2.0 * p[digit] + 1.0)
                confs.append(float(np.max(p)))
                correct.append(1.0 if int(np.argmax(p)) == digit else 0.0)
            losses.append(row_loss)
            briers.append(row_brier / len(digits))
        mrr = _finite(sum(mrrs) / len(mrrs)) if mrrs else None
        log_loss = _finite(sum(losses) / len(losses))
        brier = _finite(sum(briers) / len(briers))
        if confs:
            bins = [[0.0, 0.0, 0] for _ in range(10)]
            for confidence, hit in zip(confs, correct):
                b = min(9, int(confidence * 10))
                bins[b][0] += hit
                bins[b][1] += confidence
                bins[b][2] += 1
            total = len(confs)
            ece = _finite(sum(abs(cs / ct - cf / ct) * (ct / total)
                              for cs, cf, ct in bins if ct))
        p_value = _binomial_tail(n, hits)
        ci = _wilson(hits, n)
    return dict(draws=n, hits=hits, common=common, wins=wins, mrr=mrr,
                log_loss=log_loss, brier=brier, ece=ece,
                p_value=p_value, ci=ci)


def comparison(db):
    return _comparison(db)


def forecast(day, clock=None):
    target = god._canonical_target(day)
    clock = clock or (lambda: datetime.now(THAILAND_TZ))
    with god.connection() as db:
        setup(db)

        def read():
            return db.execute('SELECT forecast,result FROM god_v7 WHERE day=?', (day,)).fetchone()

        row = read()
        if not row:
            if not god._target_is_open(target, clock()):
                raise god.ClosedTarget(day)
            history = [json.loads(r[0])['actual'] for r in db.execute(
                'SELECT result FROM god_v7 WHERE result IS NOT NULL AND day<? ORDER BY day',
                (day,))]
            models, trials, evidence = _fitted(history)
            seed = int(hashlib.sha256((VERSION + day).encode()).hexdigest()[:12], 16)
            numbers = v5.search(np.asarray(models['ensemble'], float), seed)
            now = clock()
            if not god._target_is_open(target, now):
                raise god.ClosedTarget(day)
            frozen = dict(protocol=VERSION, target_date=day,
                          registered_at=now.isoformat(), seed=seed,
                          training=len(history), evidence=evidence,
                          trials=trials, models=models, numbers=numbers)
            db.execute('INSERT OR IGNORE INTO god_v7(day,forecast) VALUES (?,?)',
                       (day, json.dumps(frozen)))
            row = read()
        payload = json.loads(row[0])
        try:
            report = json.loads(REPORT.read_text('utf8'))
        except (OSError, ValueError):
            report = None
        return dict(ok=True, protocol=payload['protocol'],
                    target_date=payload['target_date'],
                    numbers=payload['numbers'], training=payload['training'],
                    evidence=payload['evidence'], trials=payload['trials'],
                    result=json.loads(row[1]) if row[1] else None,
                    comparison=_comparison(db), simulation=report)


def settle(results, now=None):
    now = now or datetime.now(THAILAND_TZ)
    with god.connection() as db:
        setup(db)
        pending = db.execute(
            'SELECT day,forecast FROM god_v7 WHERE result IS NULL').fetchall()
        for day, raw in pending:
            date = god._canonical_target(day)
            if date not in results or god._target_is_open(date, now):
                continue
            frozen = json.loads(raw)
            actual = results[date][0]
            models = frozen['models']
            seed = frozen['seed']
            ranks = {}
            for name, probs in models.items():
                ranks[name] = int(v5.search(np.asarray(probs, float), seed, actual))
            rank = ranks['ensemble']
            hit = rank <= 5
            if hit != (actual in frozen['numbers']):
                raise ValueError('V7 replay mismatch')
            probs = np.asarray(models['ensemble'], float)
            digits = [int(ch) for ch in str(actual)]
            row_loss = -sum(math.log(float(probs[i, d]))
                            for i, d in enumerate(digits))
            row_brier = sum(float(np.sum(probs[i] * probs[i]) -
                                  2.0 * probs[i, d] + 1.0)
                            for i, d in enumerate(digits)) / len(digits)
            result = dict(actual=actual, hit=hit, rank=rank, ranks=ranks,
                          log_loss=_finite(row_loss), brier=_finite(row_brier))
            db.execute('UPDATE god_v7 SET result=? WHERE day=? AND result IS NULL',
                       (json.dumps(result), day))
