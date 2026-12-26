"""Append-only result cache, shared legacy writer lock and tiny poll sidecar.

The old automation database and its snapshots are never read, written, deleted
or migrated here. Only the legacy cache.lock path is retained so old and new
workers exclude each other while touching the CSV cache.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
import csv
import io
import json
import os
import re
import tempfile

from draw_cache_source import validate_draw
from draw_history import history_date


class StorageError(RuntimeError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


@contextmanager
def writer_lock(path):
    """Nonblocking OS lock, released on normal exit or process death."""
    path = Path(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        stream = path.open('a+b')
    except OSError:
        raise StorageError('storage_unavailable') from None
    acquired = False
    try:
        stream.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
        except OSError as error:
            import errno
            if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise StorageError('storage_unavailable') from None
        yield acquired
    finally:
        if acquired:
            stream.seek(0)
            if os.name == 'nt':
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        stream.close()


ERRORS = frozenset(('cache_missing', 'cache_invalid', 'cache_changed', 'storage_unavailable',
                    'storage_invalid', 'source_unavailable', 'source_invalid', 'results_pending',
                    'calendar_invalid', 'calendar_unavailable', 'internal_error'))
PHASES = frozenset(('idle', 'checking', 'waiting', 'waiting_results', 'waiting_calendar',
                    'catching_up', 'error', 'disabled', 'stopped'))
STATE_DEFAULTS = {'phase': 'idle', 'last_check_at': None, 'next_check_at': None,
                  'latest_source_date': None, 'error': None}


def runtime_dir(cache_path):
    return Path(cache_path).parent / 'astra_runtime'


def cache_lock_path(cache_path):
    """Legacy lock location shared with the retired automation worker."""
    return runtime_dir(cache_path) / 'cache.lock'


def state_path(cache_path):
    """Tiny durable sidecar next to the legacy lock; never the old automation DB."""
    return runtime_dir(cache_path) / 'draw_cache_state.json'


def canonical_date(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value):
        raise ValueError
    return date.fromisoformat(value)


def timestamp(value):
    if not isinstance(value, str) or not re.fullmatch(
            r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}'
            r'(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})', value):
        raise ValueError
    # fromisoformat normalizes invalid offset minutes; the UI does not.
    if not value.endswith('Z') and (int(value[-5:-3]) > 23 or int(value[-2:]) > 59):
        raise ValueError
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError
    return parsed


def _validate_state(state):
    try:
        if (not isinstance(state, dict) or not set(state).issubset(STATE_DEFAULTS)
                or state.get('phase', 'idle') not in PHASES
                or state.get('error') not in ERRORS | {None}):
            raise ValueError
        for key in ('last_check_at', 'next_check_at'):
            if state.get(key) is not None:
                timestamp(state[key])
        if state.get('latest_source_date') is not None:
            canonical_date(state['latest_source_date'])
        return state
    except (ValueError, TypeError, KeyError):
        raise StorageError('storage_invalid') from None


def _atomic_write(path, payload):
    path = Path(path)
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.draw-cache-state-',
                                         suffix='.tmp', delete=False) as target:
            temporary = Path(target.name)
            target.write(payload)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary, path)
        temporary = None
        try:
            directory = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        except OSError:
            pass
    except OSError:
        raise StorageError('storage_unavailable') from None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def read_state(path):
    """Read the tiny poll sidecar. Missing means no previous poll."""
    path = Path(path)
    if not path.exists():
        return {}
    try:
        raw = path.read_bytes()
        if not raw or len(raw) > 100_000:
            raise ValueError
        return _validate_state(json.loads(raw.decode('utf-8')))
    except (OSError, ValueError, UnicodeError, TypeError):
        raise StorageError('storage_invalid') from None


def write_state(path, state):
    payload = json.dumps(_validate_state(state), ensure_ascii=False, allow_nan=False,
                         separators=(',', ':')).encode('utf-8')
    _atomic_write(path, payload)


@dataclass(frozen=True)
class CacheView:
    raw: bytes
    header: tuple
    rows: list
    latest: date

    @property
    def digest(self):
        return sha256(self.raw).hexdigest()


def read_cache(path, today):
    try:
        raw = Path(path).read_bytes()
        if not raw or not raw.endswith(b'\n') or len(raw) > 20_000_000:
            raise ValueError
        parsed = list(csv.reader(io.StringIO(raw.decode('utf-8-sig'), newline=''), strict=True))
        header = parsed[0]
        required = {'date', 'prize1', 'bottom2', 'prize4'} | {
            f'{key}_{i}' for key, count in (('front3', 2), ('back3', 2), ('prize2', 5), ('prize3', 10))
            for i in range(1, count + 1)}
        if (not required.issubset(header) or len(header) != len(set(header))
                or any(not k or k != k.strip() or '\x00' in k for k in header)):
            raise ValueError
        rows, previous = [], None
        for values in parsed[1:]:
            if len(values) != len(header) or any('\x00' in value for value in values):
                raise ValueError
            row = dict(zip(header, values))
            day = history_date(row['date'])
            if day > today or (previous is not None and day <= previous):
                raise ValueError
            rows.append(row)
            previous = day
        if previous is None:
            raise ValueError
        return CacheView(raw, tuple(header), rows, previous)
    except FileNotFoundError:
        raise StorageError('cache_missing') from None
    except (OSError, ValueError, UnicodeError, csv.Error, IndexError):
        raise StorageError('cache_invalid') from None


def append_draw(path, before, row, today):
    """Caller holds the shared writer lock. Existing bytes are never reserialized."""
    path = Path(path)
    try:
        day = date.fromisoformat(row['date'])
        validate_draw(row, day)
        if day <= before.latest or day > today:
            raise StorageError('cache_invalid')
        stream = io.StringIO(newline='')
        writer = csv.DictWriter(stream, fieldnames=before.header, extrasaction='ignore', lineterminator='\n')
        writer.writerow(row)
        after = before.raw + stream.getvalue().encode('utf-8')
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.astra-cache-', suffix='.tmp', delete=False) as target:
                temporary = Path(target.name)
                target.write(after)
                target.flush()
                os.fsync(target.fileno())
            if path.read_bytes() != before.raw:
                raise StorageError('cache_changed')
            os.replace(temporary, path)
            if path.read_bytes() != after:
                raise StorageError('cache_changed')
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    except (KeyError, ValueError, TypeError):
        raise StorageError('cache_invalid') from None
    except OSError:
        raise StorageError('storage_unavailable') from None
