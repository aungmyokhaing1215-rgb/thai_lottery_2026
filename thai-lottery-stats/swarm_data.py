"""Super Swarm data inspection (work item 1) — history rows, leakage filtering, fingerprint.

Pure functions only: no network, no database, no clock. `inspect_history()` keeps only rows that
were knowable before the prediction (date <= generation_day and date < target_date), reports the
dropped rows as issues, and hashes the kept rows through `swarm_store.dumps`.
"""

from collections.abc import Mapping
from datetime import date, datetime
import hashlib
import re

import swarm_store

ISSUE_KINDS = ('invalid_date', 'future_row', 'incomplete_number', 'leading_zero')

_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
_PRIZE_RE = re.compile(r'[0-9]{6}')


class SwarmDataError(ValueError):
    """ข้อมูลประวัติไม่ผ่านการตรวจ (เช่น วันที่ซ้ำ หรือวันทำนายไม่ใช่วันที่)"""


def _as_date(value, name):
    """Normalize a date or YYYY-MM-DD string to datetime.date; raise SwarmDataError otherwise."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and _DATE_RE.fullmatch(value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise SwarmDataError(f'{name} ต้องเป็นวันที่รูปแบบ YYYY-MM-DD หรือ datetime.date: {value!r}')


def _looks_like_mapping(row):
    return isinstance(row, Mapping) or (hasattr(row, 'keys') and hasattr(row, '__getitem__'))


def _field(row, key):
    if isinstance(row, Mapping):
        return row.get(key)
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return None


def _issue_date(raw):
    return raw if isinstance(raw, str) else None


def inspect_history(rows, *, generation_day, target_date):
    """ตรวจประวัติก่อนวันตัดข้อมูล: คัดเฉพาะแถวที่ใช้ได้ คืน fingerprint และ issues

    rows: iterable ของ mapping ที่มี 'date' (YYYY-MM-DD) และ 'prize1' (เลข 6 หลัก)
    กติกา: วันที่ซ้ำทั้งชุด -> SwarmDataError; วันที่ผิดรูปแบบ / วันที่ >= target_date หรือ
    > generation_day / prize1 ไม่ใช่ str 6 หลัก ASCII -> drop แล้วบันทึกใน issues;
    prize1 ที่ขึ้นต้นด้วย '0' ใช้ได้และนับใน leading_zero_rows + counts['leading_zero'];
    used เรียงจากเก่าไปใหม่ และ fingerprint = sha256(swarm_store.dumps(used)).
    """
    cutoff = _as_date(generation_day, 'generation_day')
    target = _as_date(target_date, 'target_date')
    used = []
    seen = set()
    issues = []
    counts = {'invalid_date': 0, 'future_row': 0, 'incomplete_number': 0, 'leading_zero': 0}
    leading_zero_rows = 0

    for index, row in enumerate(rows):
        if not _looks_like_mapping(row):
            raise SwarmDataError(f'แถวประวัติลำดับที่ {index} ต้องเป็น mapping')
        raw_date = _field(row, 'date')
        day = None
        if isinstance(raw_date, str) and _DATE_RE.fullmatch(raw_date):
            try:
                day = date.fromisoformat(raw_date)
            except ValueError:
                day = None
        if day is None:
            counts['invalid_date'] += 1
            issues.append({'kind': 'invalid_date', 'date': _issue_date(raw_date)})
            continue
        if day in seen:
            raise SwarmDataError(f'พบวันที่ซ้ำในประวัติ: {raw_date}')
        seen.add(day)
        # ข้อมูลรั่ว: ห้ามใช้แถวหลังวันตัดข้อมูล หรือแถวของวันเป้าหมายเอง
        if day > cutoff or day >= target:
            counts['future_row'] += 1
            issues.append({'kind': 'future_row', 'date': raw_date})
            continue
        prize1 = _field(row, 'prize1')
        if not isinstance(prize1, str) or not _PRIZE_RE.fullmatch(prize1):
            counts['incomplete_number'] += 1
            issues.append({'kind': 'incomplete_number', 'date': raw_date})
            continue
        if prize1.startswith('0'):
            leading_zero_rows += 1
        used.append({'date': raw_date, 'prize1': prize1})

    counts['leading_zero'] = leading_zero_rows
    used.sort(key=lambda item: item['date'])
    fingerprint = hashlib.sha256(swarm_store.dumps(used).encode()).hexdigest()
    return {
        'ok': True,
        'draws': len(used),
        'fingerprint': fingerprint,
        'issues': issues,
        'counts': counts,
        'leading_zero_rows': leading_zero_rows,
        'generation_day': cutoff.isoformat(),
        'target_date': target.isoformat(),
        'used': used,
    }
