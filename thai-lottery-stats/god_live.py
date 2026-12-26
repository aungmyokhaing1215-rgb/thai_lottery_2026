"""In-memory live pipeline status with a read-only database fallback."""
import importlib, json, sqlite3, threading, time
from datetime import datetime, timezone
for _name in ('llm_god', 'omega_status'):
    try: globals()[_name] = importlib.import_module(_name)
    except Exception: globals()[_name] = None
STAGES = ('analyse', 'propose', 'critique', 'select')
_tls, _lock, _snaps = threading.local(), threading.Lock(), {}
def _iso(): return datetime.now(timezone.utc).isoformat()
def _blank(): return [{'stage': s, 'status': 'waiting', 'attempt': 0, 'elapsed_ms': 0, 'tokens': None} for s in STAGES]
def _stage_status(s): return 'done' if s in ('ok', 'ok_on_retry', 'done') else 'running' if s in ('running', 'retried') else 'failed'
def _tokens(u):
    if isinstance(u, str):
        try: u = json.loads(u)
        except Exception: return None
    if isinstance(u, int): return u
    if not isinstance(u, dict): return None
    if isinstance(u.get('total_tokens'), int): return u['total_tokens']
    pair = next(((u.get(a) or 0) + (u.get(b) or 0) for a, b in (('prompt_tokens', 'completion_tokens'), ('input_tokens', 'output_tokens')) if isinstance(u.get(a), int) or isinstance(u.get(b), int)), None)
    return pair if pair is not None else u.get('tokens') if isinstance(u.get('tokens'), int) else None
def _lg(attr, default=None):
    if llm_god is not None: return getattr(llm_god, attr, default)
    try: return getattr(importlib.import_module('llm_god'), attr, default)
    except Exception: return default
def _omega():
    try: return (omega_status if omega_status is not None else importlib.import_module('omega_status')).snapshot() or {}
    except Exception: return {'council': {'roles': 0, 'rounds': 0, 'calls': 0, 'tokens': 0, 'completed': False}, 'dream': {'worlds': 0}, 'lab': {'tested': 0}}
def _prune():
    while len(_snaps) > 32:
        del _snaps[next(iter(_snaps))]
def _publish():
    date = getattr(_tls, 'date', None)
    if not date: return
    snap = {'date': date, 'status': _tls.status, 'stages': [dict(s) for s in _tls.stages], 'events': [dict(e) for e in _tls.events], '_started': dict(_tls.started)}
    with _lock: _snaps[date] = snap; _prune()
def begin(key):
    _tls.date, _tls.status, _tls.stages, _tls.events, _tls.started = str(key), 'running', _blank(), [], {}
    _publish()
def start(stage, attempt):
    if not getattr(_tls, 'date', None): return
    attempt = int(attempt); _tls.started.setdefault(stage, time.monotonic())
    for item in _tls.stages:
        if item['stage'] == stage: item.update(status='running', attempt=attempt); break
    _tls.events.append({'time': _iso(), 'stage': stage, 'status': 'running', 'attempt': attempt}); _publish()
def finish(record):
    if not getattr(_tls, 'date', None) or not isinstance(record, dict): return
    stage = record.get('stage'); item = next((s for s in _tls.stages if s['stage'] == stage), None)
    if item is None: return
    raw = record.get('status'); attempt = int(record.get('attempts') or record.get('attempt') or item['attempt'] or 1); elapsed = record.get('latency_ms')
    if not isinstance(elapsed, (int, float)) or elapsed <= 0:
        begun = _tls.started.get(stage); elapsed = round((time.monotonic() - begun) * 1000) if begun else 0
    for a in (a for a in range(1, attempt + 1) if not any(e['stage'] == stage and e['attempt'] == a and e['status'] == 'running' for e in _tls.events)): _tls.events.append({'time': _iso(), 'stage': stage, 'status': 'running', 'attempt': a})
    item.update(status='done' if raw in ('ok', 'ok_on_retry', 'done') else 'failed', attempt=attempt, elapsed_ms=int(elapsed), tokens=_tokens(record.get('usage')))
    _tls.events.append({'time': _iso(), 'stage': stage, 'status': _stage_status(raw or item['status']), 'attempt': attempt}); _publish()
def end():
    date = getattr(_tls, 'date', None)
    if not date: return
    for item in _tls.stages:
        if item['status'] == 'running': item['status'] = 'failed'
    _tls.status = 'done' if all(s['status'] == 'done' for s in _tls.stages) else 'failed'; _publish()
    _tls.date = None
def _fallback(date):
    db, protocol = _lg('DB'), _lg('PROTOCOL'); empty = {'date': date, 'status': 'idle', 'stages': _blank(), 'events': []}
    if not db or protocol is None: return empty
    try:
        con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
        try:
            if date is None:
                row = con.execute('SELECT target_date FROM llm_god_stages WHERE protocol=? ORDER BY target_date DESC, rowid DESC LIMIT 1', (protocol,)).fetchone()
                if row is None: return empty
                date = row[0]
            cols = {r[1] for r in con.execute('PRAGMA table_info(llm_god_stages)')}; extra = 'attempts' if 'attempts' in cols else 'NULL'
            rows = con.execute('SELECT stage, status, latency_ms, usage, ' + extra + ' FROM llm_god_stages WHERE target_date=? AND protocol=? ORDER BY rowid', (date, protocol)).fetchall()
        finally: con.close()
    except Exception: return empty
    if not rows: return {**empty, 'date': date}
    stages, events, counts = _blank(), [], {}; by = {s['stage']: s for s in stages}
    for stage, status, latency, usage, attempts in rows:
        if stage not in by: continue
        count = max(counts.get(stage, 0) + 1, int(attempts or 0), 2 if status == 'ok_on_retry' else 1)
        counts[stage] = count; item = by[stage]
        item.update(status=_stage_status(status), attempt=count, elapsed_ms=item['elapsed_ms'] + int(latency or 0), tokens=_tokens(usage))
        events.append({'time': None, 'stage': str(stage), 'status': _stage_status(status), 'attempt': count})
    overall = 'done' if all(s['status'] == 'done' for s in stages) else 'running' if any(s['status'] == 'running' for s in stages) else 'failed' if any(s['status'] != 'waiting' for s in stages) else 'idle'
    return {'date': date, 'status': overall, 'stages': stages, 'events': events}
def snapshot(date=None):
    with _lock:
        if date is not None:
            key = str(date)
        elif _snaps:
            running = [k for k, s in _snaps.items() if s.get('status') == 'running']
            key = running[-1] if running else next(reversed(_snaps))
        else:
            key = None
        snap = _snaps.get(key) if key is not None else None
        if snap is not None:
            starts = snap.get('_started') or {}; now = None; stages = []
            for stage in snap['stages']:
                item = dict(stage)
                if item.get('status') == 'running' and item.get('stage') in starts:
                    if now is None: now = time.monotonic()
                    item['elapsed_ms'] = round((now - starts[item['stage']]) * 1000)
                stages.append(item)
            snap = {'date': snap['date'], 'status': snap['status'], 'stages': stages, 'events': [dict(e) for e in snap['events']]}
    if snap is None: snap = _fallback(key)
    return {'date': snap['date'], 'model': _lg('MODEL', '') or '', 'status': snap['status'], 'stages': snap['stages'], 'events': snap['events'], 'omega': _omega()}
