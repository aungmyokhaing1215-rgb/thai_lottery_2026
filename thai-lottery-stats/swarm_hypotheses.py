"""Super Swarm hypotheses — work item 2: propose, store, and evaluate `freq_position` / `gap_position` rules.

Model access is injected through `call`; nothing here performs network calls or touches a
production database. Storage goes through `swarm_store.connection`.
"""

from contextlib import contextmanager
import json
import re

import swarm_roster
import swarm_store

KINDS = ('freq_position', 'gap_position')
DEFAULTS = {
    'metric': 'digit_accuracy',
    'fail_if': 'digit_accuracy <= 0.10',
    'data_used': '',
    'rationale': '',
}

PROPOSE_ROLE = 'pattern_explorer'
_TICKET = re.compile(r'^[0-9]{6}$')


def _strip_fences(text):
    text = text.strip()
    if text.startswith('```'):
        text = re.sub(r'^```[A-Za-z0-9_-]*\s*', '', text)
        if text.endswith('```'):
            text = text[:-3].rstrip()
    return text.strip()


def _freq_params(params):
    if not isinstance(params, dict):
        raise ValueError('params must be an object')
    position = params.get('position')
    window = params.get('window')
    if type(position) is not int or not 0 <= position <= 5:
        raise ValueError('params.position must be an int 0..5')
    if type(window) is not int or not 5 <= window <= 60:
        raise ValueError('params.window must be an int 5..60')
    return position, window


def _gap_params(params):
    if not isinstance(params, dict):
        raise ValueError('params must be an object')
    position = params.get('position')
    max_gap = params.get('max_gap')
    if type(position) is not int or not 0 <= position <= 5:
        raise ValueError('params.position must be an int 0..5')
    if type(max_gap) is not int or not 5 <= max_gap <= 200:
        raise ValueError('params.max_gap must be an int 5..200')
    return position, max_gap


def validate(item):
    """Validate one hypothesis object, filling DEFAULTS; raise ValueError on a bad shape."""
    if not isinstance(item, dict):
        raise ValueError('hypothesis must be a JSON object')
    out = dict(item)
    statement = out.get('statement')
    if not isinstance(statement, str) or not statement.strip():
        raise ValueError('statement must be a non-empty string')
    out['statement'] = statement.strip()
    kind = out.get('kind')
    if not isinstance(kind, str) or kind not in KINDS:
        raise ValueError(f'unknown hypothesis kind: {kind!r}')
    for key, default in DEFAULTS.items():
        value = out.get(key)
        if value is None:
            value = default
        if not isinstance(value, str):
            raise ValueError(f'{key} must be a string')
        out[key] = value
    params = out.get('params')
    if kind == 'gap_position':
        _gap_params(params)
    else:
        _freq_params(params)
    out['params'] = dict(params)
    if 'hid' in out:
        hid = out['hid']
        if hid is None or (isinstance(hid, str) and not hid.strip()):
            out.pop('hid')
        elif not isinstance(hid, str):
            raise ValueError('hid must be a string')
        else:
            out['hid'] = hid.strip()
    return out


def parse(raw):
    """Tolerant JSON array parser: strip code fences, require a list of objects."""
    if not isinstance(raw, str):
        raise ValueError('empty response')
    text = _strip_fences(raw)
    if not text:
        raise ValueError('empty response')
    obj = None
    try:
        obj = json.loads(text)
    except (TypeError, ValueError):
        start, end = text.find('['), text.rfind(']')
        if start != -1 and end > start:
            try:
                obj = json.loads(text[start:end + 1])
            except ValueError:
                obj = None
    if not isinstance(obj, list):
        raise ValueError('response must be a JSON array')
    if not all(isinstance(entry, dict) for entry in obj):
        raise ValueError('every hypothesis must be a JSON object')
    return obj


def _assign_hids(items):
    items = [dict(item) for item in items]
    used = {item['hid'] for item in items if item.get('hid')}
    for index, item in enumerate(items, 1):
        if item.get('hid'):
            continue
        candidate = f'H-{index}'
        suffix = index
        while candidate in used:
            suffix += 1
            candidate = f'H-{suffix}'
        item['hid'] = candidate
        used.add(candidate)
    return items


def _propose_prompt(target_date, stats):
    role = swarm_roster.ROLE_BY_ID.get(PROPOSE_ROLE, {
        'label_th': 'นักสำรวจรูปแบบ', 'instruction': ''})
    stats_text = stats.strip() if isinstance(stats, str) and stats.strip() else '(ไม่มี)'
    return (
        f"คุณคือ {role['label_th']}: {role['instruction']}. "
        f"เป้าหมาย: งวดวันที่ {target_date}. "
        "เสนอสมมติฐานรูปแบบที่แปลงเป็นกฎคำนวณได้ 2–4 ข้อ เป็น JSON array เท่านั้น "
        "แต่ละข้อเป็น object ที่มี keys: statement, kind, params, data_used, rationale, metric, fail_if. "
        f"kind ที่รองรับตอนนี้: {', '.join(KINDS)}. "
        "สำหรับ kind='freq_position' ให้ params = {\"position\": เลขหลัก 0..5, \"window\": จำนวนงวด 5..60} "
        "หมายถึงทำนายว่าหลักที่ position ในงวดถัดไปจะเป็นเลขที่พบบ่อยที่สุดในหน้าต่าง window งวดก่อนหน้า "
        "(เสมอกันเลือกเลขน้อย). "
        "สำหรับ kind='gap_position' ให้ params = {\"position\": เลขหลัก 0..5, \"max_gap\": จำนวนงวดย้อนหลัง 5..200} "
        "หมายถึงทำนายว่าหลักที่ position ในงวดถัดไปจะเป็นเลขที่ไม่ได้ออกมานานที่สุดในหน้าต่าง max_gap งวดก่อนหน้า "
        "(เสมอกันเลือกเลขน้อย). "
        "metric เริ่มต้น 'digit_accuracy' และ fail_if เริ่มต้น 'digit_accuracy <= 0.10'. "
        f"สถิติย่อ: {stats_text}. "
        "ตอบ JSON array เท่านั้น"
    )


def propose(target_date, *, call, stats=''):
    """Ask the pattern_explorer role for 2–4 hypotheses and return validated items with hid."""
    raw = call(PROPOSE_ROLE, _propose_prompt(target_date, stats), 0)
    return _assign_hids([validate(item) for item in parse(raw)])


@contextmanager
def _db_connection(db):
    if hasattr(db, 'execute'):
        swarm_store.ensure_schema(db)
        yield db
    else:
        with swarm_store.connection(db) as conn:
            yield conn


def save(db, target_date, items):
    """INSERT OR IGNORE hypotheses as status='proposed'; return number of rows inserted."""
    rules = _assign_hids([validate(item) for item in items])
    created_at = swarm_store.now_iso()
    inserted = 0
    with _db_connection(db) as conn:
        for rule in rules:
            cur = conn.execute(
                'INSERT OR IGNORE INTO swarm_hypotheses('
                'target_date, hid, statement, kind, params, data_used, rationale, metric, '
                'fail_if, status, result, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                (target_date, rule['hid'], rule['statement'], rule['kind'],
                 swarm_store.dumps(rule['params']), rule['data_used'], rule['rationale'],
                 rule['metric'], rule['fail_if'], 'proposed', None, created_at))
            inserted += max(cur.rowcount, 0)
        conn.commit()
    return inserted


def _gap_predict(history, position):
    """Digit at `position` not seen for the longest time in `history`; ties -> smallest digit.

    Age = number of trailing rows since the digit last appeared at `position`; digits absent
    from the lookback all get age len(history), so never-seen digits tie and the smallest
    unseen digit wins. Empty history -> '0'.
    """
    unseen = len(history)
    age = [unseen] * 10
    for offset, row in enumerate(reversed(history)):
        digit = ord(row[position]) - 48
        if age[digit] == unseen:
            age[digit] = offset
    return str(age.index(max(age)))


def evaluate(rule, records, *, min_history=20):
    """Evaluate one rule against chronological 6-digit records (walk-forward, no peeking)."""
    if not isinstance(rule, dict):
        raise ValueError('rule must be a dict')
    kind = rule.get('kind')
    if kind not in KINDS:
        raise ValueError(f'unknown hypothesis kind: {kind!r}')
    params = rule.get('params')
    if isinstance(params, str):
        params = swarm_store.loads(params, default=None)
    if kind == 'freq_position':
        position, window = _freq_params(params)
    else:
        position, max_gap = _gap_params(params)
    if type(min_history) is not int or min_history < 0:
        raise ValueError('min_history must be a non-negative int')
    clean = []
    for record in records:
        if not isinstance(record, str) or not _TICKET.fullmatch(record):
            raise ValueError(f'invalid record: {record!r}')
        clean.append(record)
    trials = 0
    correct = 0
    for index in range(min_history, len(clean)):
        if kind == 'freq_position':
            history = clean[max(0, index - window):index]
            counts = [0] * 10
            for row in history:
                counts[ord(row[position]) - 48] += 1
            top = max(counts)
            predicted = str(counts.index(top))  # ties resolve to the smallest digit
        else:
            history = clean[max(0, index - max_gap):index]
            predicted = _gap_predict(history, position)
        if predicted == clean[index][position]:
            correct += 1
        trials += 1
    accuracy = correct / trials if trials else 0.0
    return {
        'trials': trials,
        'correct': correct,
        'digit_accuracy': accuracy,
        'passed': accuracy > 0.10,
        'measure': 'digit_accuracy',
        'fail_if': rule.get('fail_if'),
    }


def evaluate_saved(db, target_date, records, *, min_history=20):
    """Evaluate every saved hypothesis of target_date, updating status and result JSON."""
    out = []
    with _db_connection(db) as conn:
        rows = conn.execute(
            'SELECT target_date, hid, statement, kind, params, data_used, rationale, metric, '
            'fail_if, status, result, created_at FROM swarm_hypotheses '
            'WHERE target_date=? ORDER BY rowid', (target_date,)).fetchall()
        for row in rows:
            item = dict(row)
            params = swarm_store.loads(item.get('params'), default=None)
            result = evaluate(
                {'kind': item['kind'], 'params': params, 'fail_if': item.get('fail_if')},
                records, min_history=min_history)
            status = 'passed' if result['passed'] else 'failed'
            conn.execute(
                'UPDATE swarm_hypotheses SET status=?, result=? WHERE target_date=? AND hid=?',
                (status, swarm_store.dumps(result), target_date, item['hid']))
            item['params'] = params
            item['result'] = result
            item['status'] = status
            out.append(item)
        conn.commit()
    return out
