"""Local prospective V6. Models are fitted only from earlier settled V6 rows."""
from datetime import datetime
import hashlib
import json
from pathlib import Path

import numpy as np
from thai_time import THAILAND_TZ
import llm_god as god
import llm_god_v5 as v5
import god_v6_models

VERSION = 'llm-god-v6'
REPORT = Path(__file__).with_name('docs') / 'god-v6-simulation.json'


def _fitted(history):
    fit = god_v6_models.fit(list(history))
    if not isinstance(fit, dict):
        raise ValueError('invalid V6 model fit')
    models = fit.get('models')
    trials = fit.get('trials')
    if not isinstance(models, dict) or not isinstance(trials, list) or 'ensemble' not in models:
        raise ValueError('invalid V6 model fit')
    clean = {}
    for name, probs in models.items():
        p = np.asarray(probs, float)
        if (p.shape != (6, 10) or not np.all(np.isfinite(p)) or
                not np.all(p > 0) or not np.allclose(p.sum(1), 1) or
                np.any(p.sum(1) <= 0)):
            raise ValueError('invalid V6 model probabilities')
        clean[str(name)] = p.tolist()
    return clean, trials, bool(fit.get('evidence'))


def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS god_v6('
               'day TEXT PRIMARY KEY, forecast TEXT NOT NULL, result TEXT)')


def _comparison(db):
    rows = {day: json.loads(raw) for day, raw in db.execute(
        'SELECT day,result FROM god_v6 WHERE result IS NOT NULL ORDER BY day')}
    wins = dict(v2=0, v3=0, v4=0, v5=0, v6=0, control=0)
    common = 0
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if {'god_v3_pairs', 'god_v4', 'god_v5'} <= tables:
        query = ('SELECT a.day,a.result,b.result,c.result,d.result FROM god_v3_pairs a '
                 'JOIN god_v4 b ON a.day=b.day JOIN god_v5 c ON a.day=c.day '
                 'JOIN god_v6 d ON a.day=d.day WHERE a.result IS NOT NULL '
                 'AND b.result IS NOT NULL AND c.result IS NOT NULL '
                 'AND d.result IS NOT NULL')
        for day, a, b, c, d in db.execute(query):
            r, s, t, u = (json.loads(raw) for raw in (a, b, c, d))
            own = rows.get(day)
            if own is None or not (
                    r['actual'] == s['actual'] == t['actual'] == u['actual'] == own['actual']):
                continue
            common += 1
            wins['v2'] += int(r['v2'])
            wins['v3'] += int(r['v3'])
            wins['v4'] += int(s['hit'])
            wins['v5'] += int(t['hit'])
            wins['v6'] += int(u['hit'])
            wins['control'] += int(r['random'])
    return dict(draws=len(rows),
                hits=sum(int(r['hit']) for r in rows.values()),
                common=common, wins=wins)


def comparison(db):
    return _comparison(db)


def forecast(day, clock=None):
    target = god._canonical_target(day)
    clock = clock or (lambda: datetime.now(THAILAND_TZ))
    with god.connection() as db:
        setup(db)

        def read():
            return db.execute('SELECT forecast,result FROM god_v6 WHERE day=?', (day,)).fetchone()

        row = read()
        if not row:
            if not god._target_is_open(target, clock()):
                raise god.ClosedTarget(day)
            history = [json.loads(r[0])['actual'] for r in db.execute(
                'SELECT result FROM god_v6 WHERE result IS NOT NULL AND day<? ORDER BY day',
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
            db.execute('INSERT OR IGNORE INTO god_v6(day,forecast) VALUES (?,?)',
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
            'SELECT day,forecast FROM god_v6 WHERE result IS NULL').fetchall()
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
                raise ValueError('V6 replay mismatch')
            result = dict(actual=actual, hit=hit, rank=rank, ranks=ranks)
            db.execute('UPDATE god_v6 SET result=? WHERE day=? AND result IS NULL',
                       (json.dumps(result), day))
