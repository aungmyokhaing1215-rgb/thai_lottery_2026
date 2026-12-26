"""Super Swarm orchestrator — selection gate, immutable prediction lock, settlement, reporting.

Pipeline (`run`): inspect history → baselines → walk-forward + negative controls →
hypotheses → AI debate → select → lock → store `swarm_runs` row.  Model access is
injected through `call(role_id, prompt, round)`; nothing here performs network calls.

Predictions are locked once per `target_date` and never updated: a repeated
`lock_prediction` returns the stored record (`created=False`) even after the cutoff.
"""

from contextlib import contextmanager
from datetime import date, datetime
import hashlib
import os
import re

import numpy as np

import draw_history
import llm_god
import llm_god_v10
import swarm_baseline
import swarm_controls
import swarm_data
import swarm_debate
import swarm_hypotheses
import swarm_select
import swarm_stats
import swarm_store
import swarm_walkforward
from thai_time import THAILAND_TZ

ENV_FLAG = 'SUPER_SWARM_ENABLED'
TRUTHY = ('1', 'true', 'yes')
WINDOW_RECORDS = 60
_TICKET = re.compile(r'[0-9]{6}')
_TARGET = re.compile(r'\d{4}-\d{2}-\d{2}')

_PREDICTION_COLUMNS = (
    'target_date, locked_at, numbers, control, control_seeds, '
    'pipeline_version, data_fingerprint, source, rationale, run_id'
)


class SwarmLockError(ValueError):
    """งวดนี้ปิดรับการล็อกคำทำนายแล้ว (เลยเวลาออกผลหรือเป็นงวดก่อนหน้า)"""


def enabled() -> bool:
    """ธงเปิดใช้ Super Swarm จาก env SUPER_SWARM_ENABLED (1/true/yes, ไม่สนตัวพิมพ์)."""
    return os.environ.get(ENV_FLAG, '').lower() in TRUTHY


@contextmanager
def _db_connection(db):
    """ใช้ connection ที่ส่งมา (ถ้าเป็น connection จริง) หรือเปิดไฟล์/พาธผ่าน swarm_store."""
    if db is not None and hasattr(db, 'execute'):
        swarm_store.ensure_schema(db)
        yield db
    else:
        with swarm_store.connection(db) as conn:
            yield conn


def _parse_target(value):
    if not isinstance(value, str) or not _TARGET.fullmatch(value):
        raise ValueError(f'target_date must be YYYY-MM-DD: {value!r}')
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError(f'target_date is not a valid date: {value!r}') from None


def _pipeline_seed(target_date: str) -> int:
    return int(hashlib.sha256(f'super-swarm:{target_date}'.encode()).hexdigest()[:12], 16)


def _run_id(target_date: str, now) -> str:
    stamp = f'super-swarm-run:{target_date}:{swarm_store.now_iso(now)}'.encode()
    return 'ssw-' + hashlib.sha256(stamp).hexdigest()[:16]


def _prediction(row):
    if row is None:
        return None
    return {
        'target_date': row['target_date'],
        'locked_at': row['locked_at'],
        'numbers': list(swarm_store.loads(row['numbers'], []) or []),
        'control': list(swarm_store.loads(row['control'], []) or []),
        'control_seeds': list(swarm_store.loads(row['control_seeds'], []) or []),
        'pipeline_version': row['pipeline_version'],
        'data_fingerprint': row['data_fingerprint'],
        'source': row['source'],
        'rationale': row['rationale'],
        'run_id': row['run_id'],
    }


def _fetch_prediction(conn, target_date):
    row = conn.execute(
        f'SELECT {_PREDICTION_COLUMNS} FROM swarm_predictions WHERE target_date=?',
        (target_date,)).fetchone()
    return _prediction(row)


def get_prediction(target_date, *, db=None) -> dict | None:
    """อ่านคำทำนายที่ล็อกไว้ของงวด; คืน dict หรือ None ถ้ายังไม่มีการล็อก."""
    with _db_connection(db) as conn:
        return _fetch_prediction(conn, str(target_date))


def _valid_seeds(control_seeds):
    if isinstance(control_seeds, (str, bytes)):
        raise ValueError('control_seeds must be a non-empty list of str or int')
    try:
        seeds = list(control_seeds)
    except TypeError:
        raise ValueError('control_seeds must be a non-empty list of str or int') from None
    if not seeds or any(isinstance(s, bool) or not isinstance(s, (str, int)) for s in seeds):
        raise ValueError('control_seeds must be a non-empty list of str or int')
    return seeds


def lock_prediction(target_date, numbers, *, control, control_seeds, data_fingerprint=None,
                    source, rationale='', run_id=None, now=None, db=None) -> dict:
    """ล็อกคำทำนายครั้งแรกของงวด (idempotent, ไม่มีทางแก้เลขหลังล็อก).

    คืน {'created': bool, 'record': dict}. ถ้ามีแถวอยู่แล้วคืนแถวเดิมแม้เลยเวลาตัดข้อมูล;
    งวดใหม่ที่ยังไม่เคยล็อกและปิดรับแล้ว -> SwarmLockError('target closed').
    """
    numbers = swarm_select.validate_numbers(numbers)
    control = swarm_select.validate_numbers(control)
    seeds = _valid_seeds(control_seeds)
    target = _parse_target(target_date)
    with _db_connection(db) as conn:
        existing = _fetch_prediction(conn, target_date)
        if existing is not None:
            return {'created': False, 'record': existing}
        moment = now or datetime.now(THAILAND_TZ)
        if not llm_god._target_is_open(target, moment):
            raise SwarmLockError('target closed')
        cur = conn.execute(
            'INSERT OR IGNORE INTO swarm_predictions('
            'target_date, locked_at, numbers, control, control_seeds, pipeline_version, '
            'data_fingerprint, source, rationale, run_id) VALUES (?,?,?,?,?,?,?,?,?,?)',
            (target.isoformat(), swarm_store.now_iso(moment), swarm_store.dumps(numbers),
             swarm_store.dumps(control), swarm_store.dumps(seeds),
             swarm_store.PIPELINE_VERSION, data_fingerprint, source, rationale or '', run_id))
        created = cur.rowcount == 1
        record = _fetch_prediction(conn, target.isoformat())
        conn.commit()
    return {'created': created, 'record': record}


def settle(target_date, actual, *, now=None, db=None) -> dict:
    """บันทึกผลรางวัลจริงของงวดที่ล็อกไว้ (ครั้งแรกเท่านั้น) และคืนผลการเทียบกับเลขที่ล็อก."""
    if not isinstance(actual, str) or not _TICKET.fullmatch(actual):
        raise ValueError('actual must be a 6-digit string')
    key = str(target_date)
    moment = now or datetime.now(THAILAND_TZ)
    with _db_connection(db) as conn:
        prediction = _fetch_prediction(conn, key)
        if prediction is None:
            raise ValueError(f'no locked prediction for {key}')
        numbers, control = prediction['numbers'], prediction['control']
        hit = actual in numbers
        matched = max((swarm_stats.matched_positions(actual, ticket) for ticket in numbers),
                      default=0)
        control_hit = actual in control
        payload = swarm_store.dumps({'source': prediction.get('source'),
                                     'hit_ticket': actual if hit else None})
        cur = conn.execute(
            'INSERT OR IGNORE INTO swarm_results('
            'target_date, actual, settled_at, hit, matched_positions, control_hit, payload) '
            'VALUES (?,?,?,?,?,?,?)',
            (key, actual, swarm_store.now_iso(moment), int(hit), int(matched),
             int(control_hit), payload))
        settled = cur.rowcount == 1
        row = conn.execute(
            'SELECT actual, hit, matched_positions, control_hit FROM swarm_results '
            'WHERE target_date=?', (key,)).fetchone()
        conn.commit()
    return {'settled': settled, 'target_date': key, 'actual': row['actual'],
            'hit': bool(row['hit']), 'matched_positions': int(row['matched_positions']),
            'control_hit': bool(row['control_hit'])}


def results_summary(*, db=None) -> dict:
    """สรุปผลทุกงวดที่ล็อกและตัดสินแล้ว เทียบกับ baseline ที่ลงทะเบียนไว้."""
    with _db_connection(db) as conn:
        predictions = [
            {'target_date': row['target_date'],
             'numbers': list(swarm_store.loads(row['numbers'], []) or []),
             'control': list(swarm_store.loads(row['control'], []) or [])}
            for row in conn.execute(
                'SELECT target_date, numbers, control FROM swarm_predictions ORDER BY target_date')]
        results = [
            {'target_date': row['target_date'], 'actual': row['actual'],
             'control_hit': int(row['control_hit'] or 0)}
            for row in conn.execute(
                'SELECT target_date, actual, control_hit FROM swarm_results ORDER BY target_date')]
        baselines = [
            {'target_date': row['target_date'], 'seed_idx': int(row['seed_idx']),
             'seed': str(row['seed']),
             'numbers': list(swarm_store.loads(row['numbers'], []) or [])}
            for row in conn.execute(
                'SELECT target_date, seed_idx, seed, numbers FROM swarm_baselines '
                'ORDER BY target_date, seed_idx')]
    out = swarm_baseline.summarise(predictions, results, baselines)
    settled = {row['target_date'] for row in results}
    out['pending'] = sum(1 for item in predictions if item['target_date'] not in settled)
    out['control_hit_draws'] = sum(row['control_hit'] for row in results)
    return out


def frequency_probs(records) -> np.ndarray:
    """ความน่าจะเป็นรายหลัก (6x10) แบบ Laplace +1 จาก records ล่าสุดไม่เกิน 60 งวด."""
    if isinstance(records, (str, bytes)):
        raise ValueError('records must be an iterable of 6-digit strings')
    try:
        items = list(records)
    except TypeError:
        raise ValueError('records must be an iterable of 6-digit strings') from None
    for record in items:
        if not isinstance(record, str) or not _TICKET.fullmatch(record):
            raise ValueError(f'record is not a 6-digit string: {record!r}')
    limit = min(WINDOW_RECORDS, len(items))
    counts = np.ones((6, 10), dtype=float)
    for record in items[len(items) - limit:]:
        for position, digit in enumerate(record):
            counts[position, int(digit)] += 1.0
    return counts / counts.sum(axis=1, keepdims=True)


def predictor(history, seed) -> list[str]:
    """ทำนาย 5 เลข 6 หลักจากความถี่หลักในประวัติ (ใช้เป็น predictor ของ walk-forward)."""
    return llm_god_v10.spread(frequency_probs(history), int(seed))


def _evidence_summary(data, wf, ctl, evaluated) -> str:
    parts = [f"ข้อมูล {data['draws']} งวด fingerprint {data['fingerprint'][:12]}"]
    if wf is not None:
        parts.append(f"walk-forward {wf['draw_hits']}/{wf['draws']} expected {wf['expected']:.6g}")
    else:
        parts.append('walk-forward ไม่ได้รัน (ข้อมูลไม่พอ)')
    if ctl is not None:
        parts.append(f"negative controls: {ctl['verdict']}")
    if evaluated is not None:
        passed = sum(1 for item in evaluated if item.get('status') == 'passed')
        parts.append(f"สมมติฐานผ่าน {passed}/{len(evaluated)}")
    return ' · '.join(parts)


def _team_event_rows(data, baselines, wf, ctl, evaluated, hypothesis_state, deb, debate_state,
                     sel, lock, results, ok_codes):
    """แถว swarm_team_events ทั้ง 10 ทีม × 2 บทบาท ตามลำดับ swarm_roster.TEAMS."""
    rows = []

    def add(team_id, role_id, status, summary, payload=None):
        rows.append((team_id, role_id, status, summary, payload))

    issues = len(data.get('issues') or ())
    add('data', 'data_quality_inspector', 'ok',
        f"ใช้ {data['draws']} งวด · ตัดออก {issues} แถว",
        {'draws': data['draws'], 'fingerprint': data['fingerprint'], 'issues': issues,
         'counts': data.get('counts')})
    add('data', 'chronology_inspector', 'ok',
        f"ถึงวันตัดข้อมูล {data['generation_day']} · เป้าหมาย {data['target_date']}",
        {'generation_day': data['generation_day'], 'target_date': data['target_date']})

    passed = sum(1 for item in evaluated or () if item.get('status') == 'passed')
    total = len(evaluated or ())
    if hypothesis_state == 'ok':
        add('hypothesis', 'pattern_explorer', 'ok', f"เสนอ {total} สมมติฐาน",
            {'hypotheses': total})
        add('hypothesis', 'experiment_designer', 'ok', f"ผ่าน {passed}/{total}",
            {'passed': passed, 'total': total, 'metric': 'digit_accuracy'})
    elif hypothesis_state == 'failed':
        add('hypothesis', 'pattern_explorer', 'failed', 'ล้มเหลว', None)
        add('hypothesis', 'experiment_designer', 'failed', 'ล้มเหลว', None)
    else:
        add('hypothesis', 'pattern_explorer', 'skipped', 'skipped_no_call', None)
        add('hypothesis', 'experiment_designer', 'skipped', 'skipped_no_call', None)

    add('leakage', 'feature_leakage_auditor', 'ok', 'ใช้เฉพาะงวดก่อนวันทำนาย',
        {'generation_day': data['generation_day'], 'target_date': data['target_date']})
    add('leakage', 'selection_leakage_auditor', 'ok', 'คัดเลขจาก fingerprint ก่อนงวดเป้าหมาย',
        {'fingerprint': data['fingerprint']})

    if wf is not None:
        add('walkforward', 'backtest_engineer', 'ok',
            f"walk-forward {wf['draws']} งวด · draw_hits {wf['draw_hits']}",
            {'draws': wf['draws'], 'draw_hits': wf['draw_hits'], 'expected': wf['expected'],
             'seed': wf['seed']})
        add('walkforward', 'replication_inspector', 'ok', f"seed {wf['seed']}",
            {'seed': wf['seed'], 'settings': wf.get('settings'),
             'records_count': wf.get('records_count')})
    else:
        add('walkforward', 'backtest_engineer', 'skipped', 'ข้อมูลไม่พอสำหรับ walk-forward', None)
        add('walkforward', 'replication_inspector', 'skipped', 'ข้อมูลไม่พอสำหรับ walk-forward', None)

    add('comparison', 'uniform_baseline_statistician', 'ok', f"{len(baselines)} seeds",
        {'seeds': len(baselines)})
    if wf is not None:
        add('comparison', 'metrics_inspector', 'ok', f"expected {wf['expected']:.6g}",
            {'expected': wf['expected'], 'ci95': wf.get('ci95'),
             'matched_counts': wf.get('matched_counts')})
    else:
        add('comparison', 'metrics_inspector', 'skipped', 'ข้อมูลไม่พอสำหรับ walk-forward', None)

    if ctl is not None:
        add('challenge', 'false_positive_tester', 'ok', ctl['verdict'],
            {'main_draw_hits': ctl['main_draw_hits'], 'max_control_hits': ctl['max_control_hits']})
        add('challenge', 'multiple_attempts_inspector', 'ok',
            f"control สูงสุด {ctl['max_control_hits']}",
            {'control_draw_hits': ctl['control_draw_hits']})
    else:
        add('challenge', 'false_positive_tester', 'skipped',
            'ข้อมูลไม่พอสำหรับ negative controls', None)
        add('challenge', 'multiple_attempts_inspector', 'skipped',
            'ข้อมูลไม่พอสำหรับ negative controls', None)

    if debate_state == 'ok' and deb is not None:
        add('debate', 'debate_moderator', 'ok', f"{len(deb['rounds'])} รอบ",
            {'verdict': deb['verdict'], 'tally': deb['tally']})
        add('debate', 'evidence_inspector', 'ok', f"หลักฐาน {len(ok_codes)} รหัส",
            {'codes': ok_codes})
    elif debate_state == 'failed':
        add('debate', 'debate_moderator', 'failed', 'ล้มเหลว', None)
        add('debate', 'evidence_inspector', 'failed', 'ล้มเหลว', None)
    else:
        add('debate', 'debate_moderator', 'skipped', 'skipped_no_call', None)
        add('debate', 'evidence_inspector', 'skipped', 'skipped_no_call', None)

    add('selection', 'result_combiner', 'ok', sel['rationale'] or sel['source'],
        {'source': sel['source'], 'gate_pass': sel['gate_pass'], 'rationale': sel['rationale']})
    add('selection', 'ticket_set_inspector', 'ok', f"{len(sel['numbers'])} ชุด 6 หลักไม่ซ้ำ",
        {'numbers': sel['numbers']})

    record = lock['record']
    add('lock', 'storage_engineer', 'ok', f"ล็อกเมื่อ {record['locked_at']}",
        {'created': lock['created'], 'locked_at': record['locked_at'],
         'run_id': record.get('run_id')})
    add('lock', 'registration_time_inspector', 'ok',
        'สร้างใหม่' if lock['created'] else 'คืนรายการเดิม (retry)',
        {'created': lock['created'], 'pipeline_version': record.get('pipeline_version')})

    add('live_results', 'ui_engineer', 'ok', 'Live Feed พร้อมแสดงสถานะทีมและผลทดสอบ', None)
    add('live_results', 'post_draw_results_inspector', 'ok',
        f"ผลแล้ว {results['draws']} งวด · ค้าง {results['pending']} งวด",
        {'draws': results['draws'], 'pending': results['pending'],
         'control_hit_draws': results['control_hit_draws']})
    return rows


def run(target_date, *, call=None, rows=None, now=None, db=None, min_history=20, wf_window=60,
        n_shuffles=1, n_no_signal=1) -> dict:
    """รัน pipeline ของงวด target_date แล้วคืนรายงานทั้งหมด (ดู docstring ของโมดูล)."""
    moment = now or datetime.now(THAILAND_TZ)
    target = _parse_target(target_date).isoformat()
    if rows is None:
        try:
            rows = draw_history.load_existing_history()
        except Exception:
            rows = []
    data = swarm_data.inspect_history(rows, generation_day=moment.date(), target_date=target)
    records = [item['prize1'] for item in data['used']]
    seed = _pipeline_seed(target)
    run_id = _run_id(target, moment)

    with _db_connection(db) as conn:
        baselines = swarm_baseline.ensure_baselines(conn, target)

        wf = ctl = None
        if len(records) > min_history:
            window_records = records[-wf_window:] if wf_window > 0 else []
            settings = {'min_history': min_history, 'window': wf_window}
            wf = swarm_walkforward.walk_forward(window_records, predictor, seed=seed,
                                                settings=settings, min_history=min_history)
            ctl = swarm_controls.run_controls(window_records, predictor, seed=seed,
                                              settings=settings, min_history=min_history,
                                              n_shuffles=n_shuffles, n_no_signal=n_no_signal)

        test_rows = [
            {'tid': 'T-data', 'kind': 'data', 'status': 'ok',
             'summary': f"{data['draws']} งวด · fingerprint {data['fingerprint'][:12]}",
             'detail': {'draws': data['draws'], 'fingerprint': data['fingerprint'],
                        'issues': len(data.get('issues') or ()), 'counts': data.get('counts')}},
            {'tid': 'T-baseline', 'kind': 'baseline', 'status': 'ok',
             'summary': f"{len(baselines)} seeds", 'detail': {'seeds': len(baselines)}},
        ]
        if wf is not None and ctl is not None:
            test_rows.append({
                'tid': 'T-walkforward', 'kind': 'walkforward', 'status': 'ok',
                'summary': f"draw_hits {wf['draw_hits']}/{wf['draws']} · expected {wf['expected']:.6g}",
                'detail': wf})
            test_rows.append({'tid': 'T-controls', 'kind': 'negative_control', 'status': 'ok',
                              'summary': ctl['verdict'], 'detail': ctl})
        else:
            test_rows.append({'tid': 'T-walkforward', 'kind': 'walkforward', 'status': 'skipped',
                              'summary': 'ข้อมูลไม่พอสำหรับ walk-forward', 'detail': None})
            test_rows.append({'tid': 'T-controls', 'kind': 'negative_control', 'status': 'skipped',
                              'summary': 'ข้อมูลไม่พอสำหรับ walk-forward', 'detail': None})

        hypothesis_state, evaluated = 'skipped', None
        if call is not None:
            try:
                items = swarm_hypotheses.propose(target, call=call,
                                                 stats=_evidence_summary(data, wf, ctl, None))
                swarm_hypotheses.save(conn, target, items)
                evaluated = swarm_hypotheses.evaluate_saved(conn, target, records,
                                                           min_history=min_history)
            except Exception as exc:
                evaluated, hypothesis_state = None, 'failed'
                test_rows.append({'tid': 'T-hypotheses', 'kind': 'hypothesis', 'status': 'failed',
                                  'summary': f'ล้มเหลว: {type(exc).__name__}', 'detail': None})
            else:
                hypothesis_state = 'ok'
                passed = sum(1 for item in evaluated if item.get('status') == 'passed')
                test_rows.append({
                    'tid': 'T-hypotheses', 'kind': 'hypothesis', 'status': 'ok',
                    'summary': f'{passed}/{len(evaluated)} ผ่าน',
                    'detail': [{'hid': item.get('hid'), 'status': item.get('status'),
                                'digit_accuracy': (item.get('result') or {}).get('digit_accuracy')}
                               for item in evaluated]})
        else:
            test_rows.append({'tid': 'T-hypotheses', 'kind': 'hypothesis', 'status': 'skipped',
                              'summary': 'skipped_no_call', 'detail': None})

        debate_state, deb = 'skipped', None
        if call is not None:
            evidence = {'summary': _evidence_summary(data, wf, ctl, evaluated),
                        'codes': [row['tid'] for row in test_rows if row['status'] == 'ok']}
            try:
                deb = swarm_debate.run_debate(target, call=call, evidence=evidence, db=conn,
                                              now=moment)
            except Exception as exc:
                deb, debate_state = None, 'failed'
                test_rows.append({'tid': 'T-debate', 'kind': 'debate', 'status': 'failed',
                                  'summary': f'ล้มเหลว: {type(exc).__name__}', 'detail': None})
            else:
                debate_state = 'ok'
                test_rows.append({'tid': 'T-debate', 'kind': 'debate', 'status': 'ok',
                                  'summary': f"{deb['verdict']} · {deb['tally']}",
                                  'detail': {'verdict': deb['verdict'], 'tally': deb['tally']}})
        else:
            test_rows.append({'tid': 'T-debate', 'kind': 'debate', 'status': 'skipped',
                              'summary': 'skipped_no_call', 'detail': None})

        probs = frequency_probs(records) if (call is not None and wf and wf['draw_hits'] > 0) else None
        sel = swarm_select.select(target, walkforward=wf, negative_control=ctl,
                                  control_mean_draw_hits=None, probs=probs, seed=seed)

        lock = lock_prediction(target, sel['numbers'], control=baselines[0]['numbers'],
                               control_seeds=[item['seed'] for item in baselines],
                               data_fingerprint=data['fingerprint'], source=sel['source'],
                               rationale=sel['rationale'], run_id=run_id, now=moment, db=conn)

        results = results_summary(db=conn)

        created_at = swarm_store.now_iso(moment)
        ok_codes = [row['tid'] for row in test_rows if row['status'] == 'ok']
        for team_id, role_id, status, summary, payload in _team_event_rows(
                data, baselines, wf, ctl, evaluated, hypothesis_state, deb, debate_state, sel,
                lock, results, ok_codes):
            conn.execute(
                'INSERT OR REPLACE INTO swarm_team_events('
                'target_date, team_id, role_id, status, summary, payload) VALUES (?,?,?,?,?,?)',
                (target, team_id, role_id, status, summary,
                 swarm_store.dumps(payload) if payload is not None else None))
        for row in test_rows:
            conn.execute(
                'INSERT OR REPLACE INTO swarm_tests('
                'target_date, tid, kind, status, summary, detail, created_at) VALUES (?,?,?,?,?,?,?)',
                (target, row['tid'], row['kind'], row['status'], row['summary'],
                 swarm_store.dumps(row['detail']) if row['detail'] is not None else None,
                 created_at))
        passed_count = sum(1 for item in evaluated or () if item.get('status') == 'passed')
        run_payload = {
            'draws': data['draws'],
            'fingerprint': data['fingerprint'],
            'selection': {'source': sel['source'], 'gate_pass': sel['gate_pass']},
            'walkforward': ({'draws': wf['draws'], 'draw_hits': wf['draw_hits']} if wf else None),
            'negative_control': ({'verdict': ctl['verdict']} if ctl else None),
            'hypotheses': ({'count': len(evaluated), 'passed': passed_count}
                           if evaluated is not None else None),
            'debate': ({'verdict': deb['verdict'], 'tally': deb['tally']} if deb else None),
            'lock': {'created': lock['created'], 'locked_at': lock['record']['locked_at']},
        }
        conn.execute(
            'INSERT OR REPLACE INTO swarm_runs(target_date, run_id, status, created_at, '
            'finished_at, payload) VALUES (?,?,?,?,?,?)',
            (target, run_id, 'done', created_at, created_at, swarm_store.dumps(run_payload)))
        conn.commit()

        report = {
            'ok': True,
            'target_date': target,
            'run_id': run_id,
            'data': {'draws': data['draws'], 'fingerprint': data['fingerprint']},
            'walkforward': wf,
            'negative_control': ctl,
            'hypotheses': evaluated or None,
            'debate': deb or None,
            'selection': sel,
            'lock': lock,
            'results': results,
        }
    return report
