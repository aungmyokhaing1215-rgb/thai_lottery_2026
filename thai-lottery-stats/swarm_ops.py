"""Operations helpers for the Super Swarm + V10 forecast stack.

Read-mostly ops layer: the upcoming GLO draw calendar, draw-day cutoff timestamps, a
combined status snapshot (Super Swarm lock/settle state + god_v10 registration state),
and a catch-up settlement helper that applies draw history rows to pending predictions.

Safety: no network, no LLM calls, no writes to the production data paths. `status()`
only reads; the only write path is `super_swarm.settle()` called by
`settle_from_history()` (INSERT OR IGNORE into swarm_results — first settlement wins).

Calendar facts (sourced, not invented):
  * GLO draws fall on day 1 and 16 of each month (`llm_god.py:161`, `_target_is_open`).
  * A draw-day forecast window closes at 16:00 Bangkok time (`llm_god.py:41`,
    `DRAW_CUTOFF_HOUR = 16`).
  * `THAILAND_TZ` is UTC+07:00 (`thai_time.py:5`).
"""

from collections.abc import Mapping
from contextlib import contextmanager
from datetime import date, datetime
import json
import re

import draw_history
import llm_god
import swarm_store
import super_swarm
from thai_time import THAILAND_TZ

DRAW_DAYS = (1, 16)                        # llm_god.py:161 `target.day in (1, 16)`
CUTOFF_HOUR = llm_god.DRAW_CUTOFF_HOUR    # llm_god.py:41 (16:00 Bangkok roll-over)
DEFAULT_UPCOMING = 3

_TICKET = re.compile(r'[0-9]{6}')
_DAY = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}')
_HISTORY_DAY = re.compile(r'([0-9]{4}-[0-9]{2}-[0-9]{2})(?:[ T]00:00:00)?')


def _parse_day(target_date):
    if not isinstance(target_date, str) or not _DAY.fullmatch(target_date):
        raise ValueError(f'target_date must be YYYY-MM-DD: {target_date!r}')
    try:
        return date.fromisoformat(target_date)
    except ValueError:
        raise ValueError(f'target_date is not a valid date: {target_date!r}') from None


def _moment(now):
    """Evaluation instant: default now in Bangkok; a naive datetime is Bangkok wall time."""
    if now is None:
        return datetime.now(THAILAND_TZ)
    if not isinstance(now, datetime):
        raise ValueError('now must be a datetime or None')
    if now.tzinfo is None:
        return now.replace(tzinfo=THAILAND_TZ)
    return now


def upcoming_draws(today: date, count: int = DEFAULT_UPCOMING) -> list[str]:
    """ISO dates of the next `count` GLO draws strictly after `today`.

    Draws fall on day 1 and 16 of every month (`llm_god.py:161`); `today` itself is
    never returned, even when it is a draw day. A `datetime` is accepted and reduced
    to its date. `count=0` returns `[]`; a negative or non-int count raises ValueError.
    """
    if isinstance(today, datetime):
        today = today.date()
    if not isinstance(today, date):
        raise ValueError('today must be a date')
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        raise ValueError('count must be a non-negative int')
    out = []
    year, month = today.year, today.month
    while len(out) < count:
        for day in DRAW_DAYS:
            candidate = date(year, month, day)
            if candidate > today:
                out.append(candidate.isoformat())
                if len(out) == count:
                    break
        month += 1
        if month == 13:
            month, year = 1, year + 1
    return out


def cutoff_at(target_date: str) -> str:
    """ISO timestamp of the draw-day forecast cutoff in Bangkok time.

    Returns `f"{target_date}T16:00:00+07:00"`: 16:00 on the draw date in UTC+07:00
    (`llm_god.DRAW_CUTOFF_HOUR`, `llm_god.py:41`; `THAILAND_TZ`, `thai_time.py:5`).
    `target_date` must be a canonical YYYY-MM-DD calendar date.
    """
    target = _parse_day(target_date)
    return datetime(target.year, target.month, target.day, CUTOFF_HOUR, 0, 0,
                    tzinfo=THAILAND_TZ).isoformat()


@contextmanager
def _swarm_connection(db):
    """Super Swarm DB: an open sqlite connection is used as-is; else the path/None
    goes through `swarm_store.connection()` (reads the module-level DB at call time)."""
    if db is not None and hasattr(db, 'execute'):
        swarm_store.ensure_schema(db)
        yield db
    else:
        with swarm_store.connection(db) as conn:
            yield conn


def _forecast_open(target_date, moment):
    """True while a new forecast may still be registered for this draw (same rule as
    `llm_god._target_is_open`). Unparseable dates cannot be judged overdue."""
    try:
        return llm_god._target_is_open(date.fromisoformat(target_date), moment)
    except (TypeError, ValueError):
        return True


def _v10_rows():
    """Rows of god_v10 through `llm_god.connection()`; [] when the table does not exist
    (this read never creates the table)."""
    with llm_god.connection() as conn:
        found = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='god_v10'").fetchone()
        if found is None:
            return []
        return [{'day': row[0], 'forecast': row[1], 'result': row[2]}
                for row in conn.execute('SELECT day, forecast, result FROM god_v10')]


def status(*, now=None, db=None) -> dict:
    """Combined operational snapshot of Super Swarm and V10.

    `now` defaults to `datetime.now(THAILAND_TZ)` (a naive datetime is read as Bangkok
    wall time). `db` is the Super Swarm database: a path or None is opened through
    `swarm_store.connection()`; an open sqlite connection is used as-is. The god_v10
    table is read through `llm_god.connection()`; when the table is absent the v10
    block reports zeros.

    Returned shape:
      ok           always True on success; read errors propagate as exceptions
      now          ISO timestamp of the evaluation instant
      upcoming     next 3 draws: {'target_date', 'cutoff', 'hours_to_cutoff'}
                   (hours_to_cutoff = cutoff - now in hours, float)
      super_swarm  {'locked', 'settled', 'pending', 'pending_targets',
                   'latest_locked_at'} from swarm_predictions / swarm_results;
                   pending_targets ascending; settled = locked - pending
      v10          {'rows', 'unsettled', 'latest_target', 'latest_registered_at'}
                   unsettled = rows with result IS NULL; latest_target = max day;
                   latest_registered_at = max registered_at inside the forecast JSON
      flag         {'SUPER_SWARM_ENABLED': super_swarm.enabled()}

    checks (each {'name': str, 'ok': bool}) — independent operational signals:
      super_swarm_pending_nonempty    ok = pending > 0: at least one locked prediction
                                      is still waiting for its draw result (work in flight).
      super_swarm_all_settled         ok = settled == locked: every locked prediction has
                                      a swarm_results row (vacuously True when locked = 0).
      super_swarm_no_overdue_pending  ok = every pending target is still open, i.e. no
                                      unsettled prediction has already passed its 16:00
                                      Bangkok cutoff (otherwise settlement is overdue).
      v10_no_overdue_unsettled        ok = every god_v10 row with result IS NULL targets
                                      a draw whose cutoff has not passed yet.
    """
    moment = _moment(now)

    upcoming = []
    for target in upcoming_draws(moment.date(), DEFAULT_UPCOMING):
        cutoff = cutoff_at(target)
        hours = (datetime.fromisoformat(cutoff) - moment).total_seconds() / 3600.0
        upcoming.append({'target_date': target, 'cutoff': cutoff, 'hours_to_cutoff': hours})

    with _swarm_connection(db) as conn:
        locked = int(conn.execute('SELECT COUNT(*) FROM swarm_predictions').fetchone()[0])
        pending_targets = [row['target_date'] for row in conn.execute(
            'SELECT p.target_date FROM swarm_predictions p WHERE NOT EXISTS ('
            'SELECT 1 FROM swarm_results r WHERE r.target_date = p.target_date) '
            'ORDER BY p.target_date')]
        latest_locked_at = conn.execute(
            'SELECT MAX(locked_at) FROM swarm_predictions').fetchone()[0]
    pending = len(pending_targets)
    settled = locked - pending

    rows = _v10_rows()
    unsettled_rows = [row for row in rows if row['result'] is None]
    latest_target = max((row['day'] for row in rows if isinstance(row['day'], str)),
                        default=None)
    registered = []
    for row in rows:
        try:
            forecast = json.loads(row['forecast'])
        except (TypeError, ValueError):
            continue
        if isinstance(forecast, dict) and isinstance(forecast.get('registered_at'), str):
            registered.append(forecast['registered_at'])
    latest_registered_at = max(registered) if registered else None

    overdue_pending = [target for target in pending_targets
                       if not _forecast_open(target, moment)]
    overdue_v10 = [row['day'] for row in unsettled_rows
                   if isinstance(row['day'], str) and not _forecast_open(row['day'], moment)]

    checks = [
        {'name': 'super_swarm_pending_nonempty', 'ok': pending > 0},
        {'name': 'super_swarm_all_settled', 'ok': settled == locked},
        {'name': 'super_swarm_no_overdue_pending', 'ok': not overdue_pending},
        {'name': 'v10_no_overdue_unsettled', 'ok': not overdue_v10},
    ]

    return {
        'ok': True,
        'now': moment.isoformat(),
        'upcoming': upcoming,
        'super_swarm': {
            'locked': locked,
            'settled': settled,
            'pending': pending,
            'pending_targets': pending_targets,
            'latest_locked_at': latest_locked_at,
        },
        'v10': {
            'rows': len(rows),
            'unsettled': len(unsettled_rows),
            'latest_target': latest_target,
            'latest_registered_at': latest_registered_at,
        },
        'flag': {'SUPER_SWARM_ENABLED': bool(super_swarm.enabled())},
        'checks': checks,
    }


def _history_day(value):
    """YYYY-MM-DD from a draw_history `date` cell (accepts the midnight ISO spellings)."""
    if isinstance(value, datetime):
        value = value.date().isoformat()
    elif isinstance(value, date):
        value = value.isoformat()
    if not isinstance(value, str):
        return None
    match = _HISTORY_DAY.fullmatch(value)
    return match.group(1) if match else None


def settle_from_history(*, now=None, db=None, rows=None) -> dict:
    """Settle every locked prediction that has a matching draw result in `rows`.

    `rows` defaults to `draw_history.load_existing_history()`; tests must pass synthetic
    rows so the real CSV is never read. A row matches a pending `swarm_predictions`
    target when its `date` equals the target and its `prize1` is a 6-digit string. Each
    match calls `super_swarm.settle(target, prize1, now=now, db=db)` (first settlement
    wins; already-settled targets are skipped because they have a swarm_results row).

    Returns {'settled': [{'target_date', 'actual', 'hit', 'matched_positions',
    'control_hit'}, ...] in ascending target order, 'pending': [targets] left unsettled}.
    """
    if rows is None:
        rows = draw_history.load_existing_history()
    history = list(rows)

    prizes = {}
    for row in history:
        if not isinstance(row, Mapping):
            continue
        day = _history_day(row.get('date'))
        if day is None or day in prizes:
            continue
        prize = row.get('prize1')
        if isinstance(prize, str) and _TICKET.fullmatch(prize):
            prizes[day] = prize

    with _swarm_connection(db) as conn:
        targets = [row['target_date'] for row in conn.execute(
            'SELECT p.target_date FROM swarm_predictions p WHERE NOT EXISTS ('
            'SELECT 1 FROM swarm_results r WHERE r.target_date = p.target_date) '
            'ORDER BY p.target_date')]

    settled, pending = [], []
    for target in targets:
        actual = prizes.get(target)
        if actual is None:
            pending.append(target)
            continue
        outcome = super_swarm.settle(target, actual, now=now, db=db)
        settled.append({
            'target_date': outcome['target_date'],
            'actual': outcome['actual'],
            'hit': bool(outcome['hit']),
            'matched_positions': int(outcome['matched_positions']),
            'control_hit': bool(outcome['control_hit']),
        })
    return {'settled': settled, 'pending': pending}
