"""Synthetic-only cache worker tests: fake OnlineSource, Bangkok clock, temp CSV."""
from datetime import date, datetime, timedelta, timezone
import csv
import importlib
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.astra_auto_fixtures import draw, history, write_cache

BANGKOK = timezone(timedelta(hours=7))


class FakeOnlineSource:
    """Offline stand-in for OnlineSource; never opens a connection."""

    def __init__(self, days, rows):
        self.calendar = Mock(return_value=tuple(days))
        self.draw = Mock(side_effect=lambda day: rows[day])


class DrawCacheWorkerTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec('draw_cache_worker'),
                             'missing draw cache worker')
        self.module = importlib.import_module('draw_cache_worker')
        self.assertIsNotNone(getattr(self.module, 'DrawCacheWorker', None),
                             'missing DrawCacheWorker API')
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cache = self.root / 'cache.csv'
        self.rows = history()
        write_cache(self.cache, self.rows)
        self.original = self.cache.read_bytes()
        self.now = datetime(2026, 10, 8, 12, 0, tzinfo=BANGKOK)
        self.clock = lambda: self.now
        pending_day = date(2026, 10, 1)
        self.pending = draw(pending_day)
        self.source = FakeOnlineSource(
            (date(2026, 9, 1), pending_day, date(2026, 10, 16)),
            {pending_day: self.pending})
        self.changed = Mock()
        self.worker = self.make_worker()

    def make_worker(self, **overrides):
        options = dict(source=self.source, clock=self.clock,
                       on_cache_change=self.changed, enabled=True)
        options.update(overrides)
        return self.module.DrawCacheWorker(self.cache, **options)

    def cached_rows(self):
        with self.cache.open(newline='', encoding='utf-8') as stream:
            return list(csv.DictReader(stream))

    def test_one_pending_draw_is_appended_in_order_after_the_original_prefix(self):
        self.worker.tick()
        updated = self.cache.read_bytes()
        self.assertTrue(updated.startswith(self.original))
        self.assertEqual(self.cached_rows(), self.rows + [self.pending])
        self.source.calendar.assert_called_once_with()
        self.source.draw.assert_called_once_with(date(2026, 10, 1))
        self.assertEqual(self.changed.call_count, 1)
        self.assertEqual(list(self.root.rglob('automation.sqlite3')), [])

    def test_repeated_ticks_are_rate_limited_then_idempotent(self):
        self.worker.tick()
        after_append = self.cache.read_bytes()
        self.worker.tick()
        self.source.calendar.assert_called_once_with()
        self.source.draw.assert_called_once_with(date(2026, 10, 1))
        self.assertEqual(self.changed.call_count, 1)
        self.assertEqual(self.cache.read_bytes(), after_append)

        poll = getattr(self.module, 'POLL_SECONDS', 900)
        self.now += timedelta(seconds=poll + 1)
        self.worker.tick()
        self.assertEqual(self.source.calendar.call_count, 2)
        self.source.draw.assert_called_once_with(date(2026, 10, 1))
        self.assertEqual(self.changed.call_count, 1)
        self.assertEqual(self.cache.read_bytes(), after_append)
        self.assertTrue(after_append.startswith(self.original))

    def test_disabled_worker_does_not_fetch_append_or_notify(self):
        worker = self.make_worker(enabled=False)
        worker.tick()
        self.source.calendar.assert_not_called()
        self.source.draw.assert_not_called()
        self.changed.assert_not_called()
        self.assertEqual(self.cache.read_bytes(), self.original)
        self.assertEqual(list(self.root.rglob('automation.sqlite3')), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
