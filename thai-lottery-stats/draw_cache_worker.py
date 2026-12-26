"""Draw cache refresh worker. Importing this module starts no work.

Only start() runs the cooperative background loop. The legacy shared writer
lock, the tiny persistent poll sidecar and exact-byte cache appends cover all
processes. No Astra inference, snapshots or old automation database access.
"""
from datetime import datetime, timedelta
from pathlib import Path
import threading

from draw_cache_source import OnlineSource, SourceError, validate_draw
from draw_cache_storage import (ERRORS, STATE_DEFAULTS, StorageError, append_draw,
                                cache_lock_path, read_cache, read_state, state_path,
                                timestamp, write_state, writer_lock)
from draw_history import THAILAND_TZ

POLL_SECONDS = 900
MAX_CATCHUP = 4


def _generation_time(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError('timezone-aware datetime required')
    return value.astimezone(THAILAND_TZ)


class DrawCacheWorker:
    def __init__(self, cache_path, *, source=None, clock=None, on_cache_change=None, enabled=True):
        self.cache_path = Path(cache_path)
        self.lock_path = cache_lock_path(self.cache_path)
        self.state_path = state_path(self.cache_path)
        self.source = source if source is not None else OnlineSource()
        self.clock = clock if clock is not None else lambda: datetime.now(THAILAND_TZ)
        self.on_cache_change = on_cache_change if on_cache_change is not None else lambda: None
        self.enabled = enabled
        self._stop = threading.Event()
        self._thread = None
        self._runtime_error = None

    def start(self):
        if not self.enabled or self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name='draw-cache-worker', daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=45)
        return not self.running

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def _run(self):
        while not self._stop.is_set():
            delay = POLL_SECONDS
            try:
                self.tick()
                next_check = read_state(self.state_path).get('next_check_at')
                if next_check:
                    delay = max(1, min(POLL_SECONDS, (timestamp(next_check) - self.clock()).total_seconds()))
            except Exception:
                self._runtime_error = 'internal_error'
            self._stop.wait(delay)

    def tick(self):
        if not self.enabled or self._stop.is_set():
            return False
        try:
            with writer_lock(self.lock_path) as acquired:
                if not acquired:
                    return False
                state = {**STATE_DEFAULTS, **read_state(self.state_path)}
                now = _generation_time(self.clock())
                if state['next_check_at'] and now < timestamp(state['next_check_at']):
                    return False
                state.update(phase='checking', error=None, last_check_at=now.isoformat(),
                             next_check_at=(now + timedelta(seconds=POLL_SECONDS)).isoformat())
                write_state(self.state_path, state)  # Persist rate limit before touching the source, even on crash.
                self._runtime_error = None
                try:
                    self._cycle(state, now)
                except (StorageError, SourceError) as error:
                    code = error.code if error.code in ERRORS else 'internal_error'
                    phase = ('waiting_results' if code == 'results_pending' else
                             'waiting_calendar' if code == 'calendar_unavailable' else 'error')
                    state.update(phase=phase, error=code)
                except Exception:
                    state.update(phase='error', error='internal_error')
                write_state(self.state_path, state)
                return True
        except StorageError as error:
            self._runtime_error = error.code if error.code in ERRORS else 'storage_unavailable'
            return False

    def _cycle(self, state, now):
        view = read_cache(self.cache_path, now.date())
        state['latest_source_date'] = view.latest.isoformat()
        calendar = self.source.calendar()
        if view.latest not in calendar:
            raise SourceError('calendar_invalid')  # Never jump across an unlisted historical gap.
        pending = [day for day in calendar if view.latest < day <= now.date()]
        for day in pending[:MAX_CATCHUP]:
            if self._stop.is_set():
                return
            row = self.source.draw(day)
            validate_draw(row, day)
            if self._stop.is_set():
                return
            append_draw(self.cache_path, view, row, now.date())
            view = read_cache(self.cache_path, now.date())
            state['latest_source_date'] = view.latest.isoformat()
            self.on_cache_change()
        if len(pending) > MAX_CATCHUP:
            state['phase'] = 'catching_up'
            return
        state['phase'] = 'idle'
