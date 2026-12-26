"""Local prospective V10. Fits only from earlier settled V10 rows; inputs come from V2..V9.

`spread-v1` selects five tickets greedily from the product-score ranking so no digit
repeats in any position across the set (pairwise Hamming distance 6)."""
from datetime import datetime
import hashlib, json, math
import numpy as np
from thai_time import THAILAND_TZ
import llm_god as god, llm_god_v5 as v5
import omega_memory
VERSION = 'llm-god-v10'; NAMES = ('v2', 'v3', 'v4', 'v5', 'v6', 'v7', 'v8', 'v9'); TABLES = ('god_v3_pairs', 'god_v4', 'god_v5', 'god_v6', 'god_v7', 'god_v8', 'god_v9')
SELECTION = 'spread-v1'
def setup(db): db.execute('CREATE TABLE IF NOT EXISTS god_v10(day TEXT PRIMARY KEY, forecast TEXT NOT NULL, result TEXT)')
def _decode(raw):
    if isinstance(raw, (tuple, list)): raw = raw[0] if raw else None
    if isinstance(raw, bytes): raw = raw.decode('utf8', 'replace')
    if raw is not None and not isinstance(raw, dict) and hasattr(raw, 'keys'): raw = dict(raw)
    try: return json.loads(raw) if isinstance(raw, str) else raw
    except ValueError: return None
def _numbers(nums):
    return list(nums) if isinstance(nums, (list, tuple)) and len(nums) == 5 and all(isinstance(n, str) and len(n) == 6 and all(c in '0123456789' for c in n) for n in nums) and len(set(nums)) == 5 else None
def _record(raw, target, proto):
    raw = _decode(raw)
    return _numbers(raw.get('numbers')) if isinstance(raw, dict) and raw.get('target_date') == target and raw.get('protocol') == proto and (proto != 'llm-god-v2' or raw.get('status') == 'ok') else None
def _load(db, target):
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}; missing = [t for t in TABLES if t not in tables]
    if missing: return None, 'missing tables: ' + ','.join(missing)
    try: nums = _record(god._load_record(db, target), target, 'llm-god-v2')
    except Exception: return None, 'missing v2 record'
    if nums is None: return None, 'missing v2 record'
    inputs = {'v2': nums}
    for i, name in enumerate(NAMES[1:]):
        row = db.execute('SELECT forecast FROM ' + TABLES[i] + ' WHERE day=?', (target,)).fetchone()
        if (nums := _record(row[0] if row else None, target, 'llm-god-' + name)) is None: return None, 'missing ' + name + ' record'
        inputs[name] = nums
    return inputs, None
def _laplace(nums):
    p = np.ones((6, 10), float)
    for n in nums:
        for i, ch in enumerate(n): p[i, int(ch)] += 1.0
    return p / p.sum(1, keepdims=True)
def _weights(db, target, inputs):
    names = list(inputs); scores = {k: [] for k in names}
    for raw, res in db.execute('SELECT forecast,result FROM god_v10 WHERE result IS NOT NULL AND day<? ORDER BY day', (target,)):
        try: prior, settled = json.loads(raw), json.loads(res); actual = str(settled['actual'])
        except (TypeError, ValueError, KeyError): continue
        if len(actual) == 6 and all(c in '0123456789' for c in actual):
            for k in names:
                if (nums := prior.get('inputs', {}).get(k)) and _numbers(nums):
                    p = _laplace(nums); scores[k].append(-sum(math.log(float(p[i, int(ch)])) for i, ch in enumerate(actual)))
    raw_weights = {k: math.exp(-sum(scores[k]) / (len(scores[k]) + 8)) / (1 + sum(len(set(inputs[k]) & set(inputs[j])) / 5 for j in names if j != k)) for k in names}
    total = sum(raw_weights.values())
    if not math.isfinite(total) or total <= 0: return {k: 1.0 / len(names) for k in names}
    return {k: raw_weights[k] / total for k in names}
def _mixed(inputs, weights):
    out = sum(weights[k] * _laplace(inputs[k]) for k in NAMES); return out / out.sum(1, keepdims=True)
def spread(probs, seed):
    """Greedy spread-v1: rank every ticket by product score (seeded tie-break, same order as
    v5.search) and accept only tickets whose digit is unused in all six positions; stop at five."""
    p = np.asarray(probs)
    if p.shape != (6, 10) or not np.all(p > 0) or not np.allclose(p.sum(1), 1): raise ValueError('invalid digit probabilities')
    scores = np.array([1.])
    for col in p: scores = np.multiply.outer(scores, col).ravel()
    ties = np.random.Generator(np.random.PCG64(seed)).permutation(len(scores))
    used = [set() for _ in range(6)]; picked = []
    for i in np.lexsort((ties, -scores)):
        ticket = f'{int(i):06d}'
        if any(int(d) in used[k] for k, d in enumerate(ticket)): continue
        picked.append(ticket)
        for k, d in enumerate(ticket): used[k].add(int(d))
        if len(picked) == 5: return picked
    raise ValueError('fewer than five spread tickets')
def _replay(probs, seed, rule):
    if rule == 'argmax-v1': return list(v5.search(probs, seed))
    if rule == SELECTION: return spread(probs, seed)
    raise ValueError('unknown selection rule: ' + str(rule))
def _comparison(db):
    rows = db.execute('SELECT forecast,result FROM god_v10 WHERE result IS NOT NULL ORDER BY day').fetchall()
    hits = control_hits = 0; mrrs = []; losses = []
    for raw, res in rows:
        try: frozen, result = json.loads(raw), json.loads(res); actual = str(result['actual'])
        except (TypeError, ValueError, KeyError): continue
        hits += int(bool(result.get('hit'))); control_hits += int(actual in frozen.get('control', []))
        if isinstance((rank := result.get('rank')), int) and rank > 0: mrrs.append(1.0 / rank)
        probs = np.asarray(frozen.get('probs'), float)
        if len(actual) == 6 and all(c in '0123456789' for c in actual) and probs.shape == (6, 10):
            losses.append(-sum(math.log(max(float(probs[i, int(ch)]), 1e-12)) for i, ch in enumerate(actual)))
    return dict(draws=len(rows), hits=hits, control_hits=control_hits, mrr=(sum(mrrs) / len(mrrs) if mrrs else None), log_loss=(sum(losses) / len(losses) if losses else None), summary=omega_memory.summary(db))
comparison = _comparison
def forecast(day, clock=None):
    date = god._canonical_target(day); target = date.isoformat(); now = clock() if clock else datetime.now(THAILAND_TZ)
    with god.connection() as db:
        setup(db); row = db.execute('SELECT forecast,result FROM god_v10 WHERE day=?', (target,)).fetchone()
        if row is None:
            if not god._target_is_open(date, now): raise god.ClosedTarget(day)
            inputs, reason = _load(db, target)
            if reason: return dict(ok=False, status='pending', reason=reason)
            training = db.execute('SELECT COUNT(*) FROM god_v10 WHERE result IS NOT NULL AND day<?', (target,)).fetchone()[0]
            weights = _weights(db, target, inputs); probs = _mixed(inputs, weights)
            seed = int(hashlib.sha256((VERSION + target).encode()).hexdigest()[:12], 16); control_seed = int(hashlib.sha256((VERSION + 'control' + target).encode()).hexdigest()[:12], 16)
            numbers = spread(probs, seed); control = spread(np.full((6, 10), 0.1), control_seed)
            now = clock() if clock else datetime.now(THAILAND_TZ)
            if not god._target_is_open(date, now): raise god.ClosedTarget(day)
            frozen = dict(protocol=VERSION, target_date=target, registered_at=now.isoformat(), seed=seed, control_seed=control_seed, training=training, sources=len(inputs), inputs=inputs, probs=probs.tolist(), weights=weights, control=control, numbers=numbers, selection=SELECTION, control_selection=SELECTION)
            db.execute('INSERT OR IGNORE INTO god_v10(day,forecast) VALUES (?,?)', (target, json.dumps(frozen)))
            row = db.execute('SELECT forecast,result FROM god_v10 WHERE day=?', (target,)).fetchone()
        payload = json.loads(row[0])
        from omega_status import snapshot
        return dict(ok=True, omega=snapshot(), status='ok', protocol=payload['protocol'], target_date=payload['target_date'], numbers=payload['numbers'], sources=payload.get('sources', len(payload.get('inputs', {}))), training=payload['training'], result=(json.loads(row[1]) if row[1] else None), comparison=_comparison(db))
def settle(results, now=None):
    now = now or datetime.now(THAILAND_TZ)
    with god.connection() as db:
        setup(db)
        for day, raw in db.execute('SELECT day,forecast FROM god_v10 WHERE result IS NULL').fetchall():
            date = god._canonical_target(day)
            if date not in results or god._target_is_open(date, now): continue
            frozen = json.loads(raw); actual = results[date][0]; probs = np.asarray(frozen['probs'], float); seed = frozen['seed']
            replayed = sum((weight * _laplace(frozen['inputs'][k]) for k, weight in frozen['weights'].items()), np.zeros((6, 10), float))
            if not np.allclose(replayed / replayed.sum(1, keepdims=True), probs): raise ValueError('V10 replay mismatch')
            rule = frozen.get('selection', 'argmax-v1'); control_rule = frozen.get('control_selection', frozen.get('selection', 'argmax-v1'))
            if _replay(probs, seed, rule) != list(frozen['numbers']) or _replay(np.full((6, 10), 0.1), frozen['control_seed'], control_rule) != list(frozen['control']): raise ValueError('V10 replay mismatch')
            rank = int(v5.search(probs, seed, actual)); hit = str(actual) in frozen['numbers']
            db.execute('UPDATE god_v10 SET result=? WHERE day=? AND result IS NULL', (json.dumps(dict(actual=actual, hit=hit, rank=rank, audit=omega_memory.audit(frozen, actual))), day))
def reselect_pending(db, now=None):
    """Migrate unsettled pre-spread-v1 rows to spread-v1 in place; old numbers stay as prior_*."""
    now = now or datetime.now(THAILAND_TZ)
    setup(db); changed = []
    for day, raw in db.execute('SELECT day,forecast FROM god_v10 WHERE result IS NULL ORDER BY day').fetchall():
        frozen = _decode(raw)
        if not isinstance(frozen, dict) or frozen.get('protocol') != VERSION or frozen.get('selection') == SELECTION: continue
        probs = np.asarray(frozen['probs'], float)
        numbers = spread(probs, frozen['seed']); control = spread(np.full((6, 10), 0.1), frozen['control_seed'])
        updated = dict(frozen, selection=SELECTION, control_selection=SELECTION, numbers=numbers, control=control,
                       prior_numbers=frozen.get('numbers'), prior_control=frozen.get('control'), reselected_at=now.isoformat())
        cur = db.execute('UPDATE god_v10 SET forecast=? WHERE day=? AND result IS NULL', (json.dumps(updated), day))
        if cur.rowcount: changed.append(day)
    return changed
