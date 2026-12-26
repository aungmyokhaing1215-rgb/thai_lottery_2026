"""Local prospective V8. Models are fitted only from earlier settled V8 rows."""
from datetime import datetime
import hashlib, json, math
from pathlib import Path
import numpy as np
from thai_time import THAILAND_TZ
import llm_god as god, llm_god_v5 as v5, llm_god_v7 as v7, god_v8_models
VERSION = 'llm-god-v8'
REPORT = Path(__file__).with_name('docs') / 'god-v8-simulation.json'
NULL_HIT_PROB = 5e-6

def _fitted(history):
    fit = god_v8_models.fit(list(history))
    if not isinstance(fit, dict): raise ValueError('invalid V8 model fit')
    models, trials, diagnostics = fit.get('models'), fit.get('trials'), fit.get('diagnostics')
    if (not isinstance(models, dict) or 'ensemble' not in models or not isinstance(trials, list)
            or not isinstance(diagnostics, dict)): raise ValueError('invalid V8 model fit')
    clean = {}
    for name, probs in models.items():
        p = np.asarray(probs, float)
        if (p.shape != (6, 10) or not np.all(np.isfinite(p)) or not np.all(p > 0)
                or not np.allclose(p.sum(1), 1)): raise ValueError('invalid V8 model probabilities')
        clean[str(name)] = p.tolist()
    return clean, trials, diagnostics, bool(fit.get('evidence'))
def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS god_v8(day TEXT PRIMARY KEY, forecast TEXT NOT NULL, result TEXT)')

def _nums(record):
    if isinstance(record, (list, tuple)):
        if record and all(isinstance(x, str) for x in record): return list(record)
        for item in record:
            found = _nums(item)
            if found is not None: return found
        return None
    if isinstance(record, dict):
        if isinstance(record.get('numbers'), (list, tuple)): return list(record['numbers'])
        record = record.get('forecast')
    if isinstance(record, str):
        try: record = json.loads(record)
        except ValueError: return None
        return _nums(record)
def _prior(db, tables, table, day):
    if table not in tables: return None
    row = db.execute(f'SELECT forecast FROM {table} WHERE day=?', (day,)).fetchone()
    if not row: return None
    try: data = json.loads(row[0])
    except (TypeError, ValueError): return None
    return data.get('numbers') if isinstance(data, dict) else None

def _valid_numbers(value):
    if not isinstance(value, (list, tuple)) or len(value) != 5: return None
    if not all(isinstance(x, str) and len(x) == 6 and x.isdigit() for x in value): return None
    if len(set(value)) != 5: return None
    return set(value)

def _agreement(db, day, numbers):
    own = set(map(str, numbers)); found = {}
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    try:
        record = god._load_record(db, day)
        if isinstance(record, dict) and record.get('status') == 'ok':
            found['v2'] = _nums(record)
    except Exception: pass
    for key, table in (('v3','god_v3_pairs'),('v4','god_v4'),('v5','god_v5'),('v6','god_v6'),('v7','god_v7')):
        found[key] = _prior(db, tables, table, day)
    agreement = {}
    for key, value in found.items():
        valid = _valid_numbers(value)
        if valid is not None:
            agreement[key] = len(own & valid)
    return agreement

def _comparison(db):
    rows = {}
    for day, ensemble, result in db.execute("SELECT day,json_extract(forecast,'$.models.ensemble'),result FROM god_v8 WHERE result IS NOT NULL ORDER BY day"):
        rows[day] = (json.loads(ensemble), json.loads(result))
    settled = [(day, ensemble, result) for day, (ensemble, result) in rows.items()]
    wins = {key: 0 for key in ('v2','v3','v4','v5','v6','v7','v8','control')}; common = 0
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if {'god_v3_pairs','god_v4','god_v5','god_v6','god_v7','god_v8'} <= tables:
        query = ('SELECT a.day,a.result,b.result,c.result,d.result,e.result,f.result FROM god_v3_pairs a '
                 'JOIN god_v4 b ON a.day=b.day JOIN god_v5 c ON a.day=c.day JOIN god_v6 d ON a.day=d.day '
                 'JOIN god_v7 e ON a.day=e.day JOIN god_v8 f ON a.day=f.day WHERE a.result IS NOT NULL AND '
                 'b.result IS NOT NULL AND c.result IS NOT NULL AND d.result IS NOT NULL AND e.result IS NOT NULL AND f.result IS NOT NULL')
        for day, a, b, c, d, e, f in db.execute(query):
            r, s, t, u, w, x = (json.loads(raw) for raw in (a,b,c,d,e,f)); own = rows.get(day)
            if own is None: continue
            if len({r['actual'],s['actual'],t['actual'],u['actual'],w['actual'],x['actual'],own[1]['actual']}) != 1: continue
            common += 1; wins['v2'] += int(r['v2']); wins['v3'] += int(r['v3']); wins['v4'] += int(s['hit'])
            wins['v5'] += int(t['hit']); wins['v6'] += int(u['hit']); wins['v7'] += int(w['hit'])
            wins['v8'] += int(x['hit']); wins['control'] += int(r['random'])
    n = len(settled); hits = sum(int(result['hit']) for _, _, result in settled)
    mrr = log_loss = brier = ece = p_value = None; ci = [None, None]
    if n:
        mrrs, losses, briers, confs, correct = [], [], [], [], []
        for _, ensemble, result in settled:
            digits = [int(ch) for ch in str(result['actual'])]; probs = np.asarray(ensemble, float)
            rank = result.get('rank')
            if rank and rank > 0: mrrs.append(1.0 / rank)
            row_loss = row_brier = 0.0
            for i, digit in enumerate(digits):
                p = probs[i]; row_loss -= math.log(float(p[digit])); row_brier += float(np.sum(p*p) - 2.0*p[digit] + 1.0)
                confs.append(float(np.max(p))); correct.append(1.0 if int(np.argmax(p)) == digit else 0.0)
            losses.append(row_loss); briers.append(row_brier / len(digits))
        mrr = v7._finite(sum(mrrs) / len(mrrs)) if mrrs else None
        log_loss = v7._finite(sum(losses) / len(losses)); brier = v7._finite(sum(briers) / len(briers))
        if confs:
            bins = [[0.0, 0.0, 0] for _ in range(10)]
            for confidence, hit in zip(confs, correct):
                b = min(9, int(confidence * 10)); bins[b][0] += hit; bins[b][1] += confidence; bins[b][2] += 1
            total = len(confs); ece = v7._finite(sum(abs(cs/ct - cf/ct)*(ct/total) for cs, cf, ct in bins if ct))
        p_value = v7._binomial_tail(n, hits); ci = v7._wilson(hits, n)
    return dict(draws=n, hits=hits, common=common, wins=wins, mrr=mrr, log_loss=log_loss, brier=brier, ece=ece, p_value=p_value, ci=ci)

def comparison(db):
    return _comparison(db)

def forecast(day, clock=None):
    target = god._canonical_target(day); clock = clock or (lambda: datetime.now(THAILAND_TZ))
    with god.connection() as db:
        setup(db)
        def read(): return db.execute('SELECT forecast,result FROM god_v8 WHERE day=?', (day,)).fetchone()
        row = read()
        if not row:
            if not god._target_is_open(target, clock()): raise god.ClosedTarget(day)
            history = [json.loads(r[0])['actual'] for r in db.execute('SELECT result FROM god_v8 WHERE result IS NOT NULL AND day<? ORDER BY day', (day,))]
            models, trials, diagnostics, evidence = _fitted(history)
            seed = int(hashlib.sha256((VERSION + day).encode()).hexdigest()[:12], 16)
            numbers = v5.search(np.asarray(models['ensemble'], float), seed); now = clock()
            if not god._target_is_open(target, now): raise god.ClosedTarget(day)
            frozen = dict(protocol=VERSION, target_date=day, registered_at=now.isoformat(), seed=seed, training=len(history),
                          evidence=evidence, trials=trials, diagnostics=diagnostics, models=models, numbers=numbers)
            db.execute('INSERT OR IGNORE INTO god_v8(day,forecast) VALUES (?,?)', (day, json.dumps(frozen))); row = read()
        payload = json.loads(row[0])
        try: report = json.loads(REPORT.read_text('utf8'))
        except (OSError, ValueError): report = None
        return dict(ok=True, protocol=payload['protocol'], target_date=payload['target_date'], numbers=payload['numbers'],
                    training=payload['training'], trial_count=len(payload.get('trials', [])), evidence=payload['evidence'],
                    diagnostics=payload.get('diagnostics', {}), agreement=_agreement(db, day, payload['numbers']),
                    result=json.loads(row[1]) if row[1] else None, comparison=_comparison(db), simulation=report)

def settle(results, now=None):
    now = now or datetime.now(THAILAND_TZ)
    with god.connection() as db:
        setup(db); pending = db.execute('SELECT day,forecast FROM god_v8 WHERE result IS NULL').fetchall()
        for day, raw in pending:
            date = god._canonical_target(day)
            if date not in results or god._target_is_open(date, now): continue
            frozen = json.loads(raw); actual = results[date][0]; models = frozen['models']; seed = frozen['seed']
            ranks = {name: int(v5.search(np.asarray(probs, float), seed, actual)) for name, probs in models.items()}
            rank = ranks['ensemble']; hit = rank <= 5
            if hit != (actual in frozen['numbers']): raise ValueError('V8 replay mismatch')
            probs = np.asarray(models['ensemble'], float); digits = [int(ch) for ch in str(actual)]
            row_loss = -sum(math.log(float(probs[i, d])) for i, d in enumerate(digits))
            row_brier = sum(float(np.sum(probs[i]*probs[i]) - 2.0*probs[i, d] + 1.0) for i, d in enumerate(digits)) / len(digits)
            result = dict(actual=actual, hit=hit, rank=rank, ranks=ranks, log_loss=v7._finite(row_loss), brier=v7._finite(row_brier))
            db.execute('UPDATE god_v8 SET result=? WHERE day=? AND result IS NULL', (json.dumps(result), day))
