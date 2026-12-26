"""Synthetic tests for the Super Swarm prediction lock, settlement and results summary.

Temp sqlite only (patched `swarm_store.DB`); no network, no real draw data.
"""
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from unittest import mock

import swarm_baseline
import swarm_select
import swarm_stats
import swarm_store
import super_swarm
from thai_time import THAILAND_TZ

LOCK_NOW = datetime(2026, 12, 23, 10, 0, tzinfo=THAILAND_TZ)
NUMBERS_A = ['123456', '234567', '345678', '456789', '567890']
NUMBERS_B = ['111111', '222222', '333333', '444444', '555555']
CONTROL = ['012345', '023456', '034567', '045678', '056789']
SEEDS = ['101', '202']
RECORD_KEYS = {'target_date', 'locked_at', 'numbers', 'control', 'control_seeds',
               'pipeline_version', 'data_fingerprint', 'source', 'rationale', 'run_id'}


class TempDbCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='t5-swarm-lock-')
        self.addCleanup(self._tmp.cleanup)
        self.db_path = Path(self._tmp.name) / 'super_swarm.sqlite3'
        patcher = mock.patch.object(swarm_store, 'DB', self.db_path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _lock(self, target='2027-01-02', numbers=NUMBERS_A, **overrides):
        kwargs = dict(
            control=CONTROL, control_seeds=SEEDS, data_fingerprint='abc123',
            source='random_control', rationale=swarm_select.FALLBACK_RATIONALe,
            run_id='run-1', now=LOCK_NOW,
        )
        kwargs.update(overrides)
        return super_swarm.lock_prediction(target, numbers, **kwargs)


class LockPredictionTest(TempDbCase):
    def test_lock_creates_then_returns_existing_record(self):
        first = self._lock()
        self.assertEqual(set(first), {'created', 'record'})
        self.assertTrue(first['created'])
        record = first['record']
        self.assertEqual(set(record), RECORD_KEYS)
        self.assertEqual(record['target_date'], '2027-01-02')
        self.assertEqual(record['locked_at'], LOCK_NOW.isoformat())
        self.assertEqual(record['numbers'], NUMBERS_A)
        self.assertEqual(record['control'], CONTROL)
        self.assertEqual(record['control_seeds'], SEEDS)
        self.assertEqual(record['pipeline_version'], swarm_store.PIPELINE_VERSION)
        self.assertEqual(record['data_fingerprint'], 'abc123')
        self.assertEqual(record['source'], 'random_control')
        self.assertEqual(record['rationale'], swarm_select.FALLBACK_RATIONALe)
        self.assertEqual(record['run_id'], 'run-1')

        second = self._lock(numbers=NUMBERS_B, control=CONTROL, data_fingerprint='zzz',
                            source='signal', rationale='other', run_id='run-2',
                            now=datetime(2026, 12, 24, 8, 0, tzinfo=THAILAND_TZ))
        self.assertFalse(second['created'])
        self.assertEqual(second['record'], record)
        self.assertEqual(super_swarm.get_prediction('2027-01-02'), record)

    def test_lock_accepts_int_control_seeds_and_defaults(self):
        result = super_swarm.lock_prediction(
            '2027-01-02', NUMBERS_A, control=CONTROL, control_seeds=[7, 8],
            source='signal', now=LOCK_NOW)
        self.assertTrue(result['created'])
        self.assertEqual(result['record']['control_seeds'], [7, 8])
        self.assertIsNone(result['record']['data_fingerprint'])
        self.assertEqual(result['record']['rationale'], '')
        self.assertIsNone(result['record']['run_id'])

    def test_lock_validates_inputs(self):
        bad_calls = [
            dict(numbers=NUMBERS_A[:4]),
            dict(numbers=NUMBERS_A[:4] + [NUMBERS_A[0]]),
            dict(control=CONTROL[:4]),
            dict(control=CONTROL[:4] + [CONTROL[0]]),
            dict(control_seeds=[]),
            dict(control_seeds='123'),
            dict(control_seeds=[None]),
            dict(control_seeds=[True]),
            dict(control_seeds=[3.5]),
        ]
        for overrides in bad_calls:
            with self.subTest(overrides=overrides):
                with self.assertRaises(ValueError):
                    self._lock(**overrides)
        self.assertIsNone(super_swarm.get_prediction('2027-01-02'))

    def test_invalid_target_format_raises_value_error(self):
        for bad in ('2027-1-2', '20270102', '2027-13-01', '2027-02-30', '', None, 20270102):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    self._lock(target=bad)

    def test_closed_target_raises_lock_error(self):
        closed = [
            ('2026-12-22', LOCK_NOW),
            ('2026-12-23', LOCK_NOW),
            ('2026-01-16', datetime(2026, 1, 16, 16, 0, tzinfo=THAILAND_TZ)),
            ('2026-01-01', datetime(2026, 1, 2, 9, 0, tzinfo=THAILAND_TZ)),
        ]
        for target, now in closed:
            with self.subTest(target=target, now=now):
                with self.assertRaises(super_swarm.SwarmLockError) as ctx:
                    self._lock(target=target, now=now)
                self.assertEqual(str(ctx.exception), 'target closed')
                self.assertIsNone(super_swarm.get_prediction(target))

    def test_open_on_draw_day_before_cutoff_and_idempotent_after_cutoff(self):
        opened = self._lock(target='2026-01-16',
                            now=datetime(2026, 1, 16, 15, 59, tzinfo=THAILAND_TZ))
        self.assertTrue(opened['created'])
        self.assertEqual(opened['record']['locked_at'],
                         datetime(2026, 1, 16, 15, 59, tzinfo=THAILAND_TZ).isoformat())
        again = self._lock(target='2026-01-16', numbers=NUMBERS_B,
                           now=datetime(2026, 1, 16, 20, 0, tzinfo=THAILAND_TZ))
        self.assertFalse(again['created'])
        self.assertEqual(again['record']['numbers'], NUMBERS_A)
        self.assertEqual(again['record']['locked_at'], opened['record']['locked_at'])

    def test_get_prediction_returns_none_for_unknown_target(self):
        self.assertIsNone(super_swarm.get_prediction('2027-01-02'))
        self._lock()
        self.assertEqual(set(super_swarm.get_prediction('2027-01-02')), RECORD_KEYS)
        self.assertIsNone(super_swarm.get_prediction('2027-01-16'))


class SettleAndSummaryTest(TempDbCase):
    def test_settle_validation_and_idempotence(self):
        with self.assertRaises(ValueError):
            super_swarm.settle('2027-01-02', '123456')
        self._lock()
        for bad in ('12345', '1234567', 'abcdef', 123456, None, ''):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    super_swarm.settle('2027-01-02', bad)
        done = super_swarm.settle('2027-01-02', '123456')
        self.assertEqual(done, {'settled': True, 'target_date': '2027-01-02', 'actual': '123456',
                                'hit': True, 'matched_positions': 6, 'control_hit': False})
        again = super_swarm.settle('2027-01-02', '654321')
        self.assertFalse(again['settled'])
        self.assertEqual(again['actual'], '123456')
        self.assertTrue(again['hit'])
        self.assertEqual(again['matched_positions'], 6)

    def test_settle_and_results_summary_roundtrip(self):
        day_hit, day_miss, day_open = '2027-01-02', '2027-01-16', '2027-02-01'
        for day in (day_hit, day_miss, day_open):
            self._lock(target=day, numbers=NUMBERS_A, control=CONTROL)
        with swarm_store.connection() as db:
            swarm_baseline.ensure_baselines(db, day_hit)
            swarm_baseline.ensure_baselines(db, day_miss)

        hit = super_swarm.settle(day_hit, '234567', now=LOCK_NOW)
        self.assertTrue(hit['settled'])
        self.assertTrue(hit['hit'])
        self.assertEqual(hit['matched_positions'], 6)
        self.assertFalse(hit['control_hit'])

        miss = super_swarm.settle(day_miss, '999999', now=LOCK_NOW)
        self.assertTrue(miss['settled'])
        self.assertFalse(miss['hit'])
        self.assertFalse(miss['control_hit'])
        self.assertEqual(miss['matched_positions'],
                         max(swarm_stats.matched_positions('999999', t) for t in NUMBERS_A))

        summary = super_swarm.results_summary()
        self.assertEqual(summary['draws'], 2)
        self.assertEqual(summary['ticket_hits'], 1)
        self.assertEqual(summary['draw_hits'], 1)
        self.assertAlmostEqual(summary['hit_rate'], 0.5)
        self.assertAlmostEqual(summary['expected'], 2 * swarm_stats.EXPECTED_PER_DRAW)
        self.assertEqual(len(summary['ci95']), 2)
        self.assertLessEqual(summary['ci95'][0], 0.5)
        self.assertGreaterEqual(summary['ci95'][1], 0.5)
        self.assertEqual(summary['pending'], 1)
        self.assertEqual(summary['control_hit_draws'], 0)
        self.assertEqual(sum(summary['partial']['matched_counts']), 2)
        self.assertEqual(len(summary['partial']['matched_counts']), 7)
        self.assertIn('tail3_hits', summary['partial'])
        self.assertIn('bottom2_hits', summary['partial'])
        control = summary['control']
        self.assertEqual(control['seeds'], 32)
        self.assertEqual(len(control['per_seed']), 32)
        self.assertEqual([idx for idx, _ in control['per_seed']], list(range(32)))
        self.assertAlmostEqual(control['mean_draw_hits'],
                               sum(hits for _, hits in control['per_seed']) / 32)
        self.assertGreaterEqual(control['mean_draw_hits'], 0.0)
        self.assertLessEqual(control['mean_draw_hits'], 2.0)
        self.assertEqual(control['any_hit_draws'], 0)
        stored = super_swarm.settle(day_hit, '234567')
        self.assertFalse(stored['settled'])

    def test_results_summary_on_empty_database(self):
        summary = super_swarm.results_summary()
        self.assertEqual(summary['draws'], 0)
        self.assertEqual(summary['ticket_hits'], 0)
        self.assertEqual(summary['draw_hits'], 0)
        self.assertIsNone(summary['hit_rate'])
        self.assertIsNone(summary['ci95'])
        self.assertEqual(summary['expected'], 0)
        self.assertIsNone(summary['control'])
        self.assertEqual(summary['pending'], 0)
        self.assertEqual(summary['control_hit_draws'], 0)
        self.assertEqual(summary['partial']['matched_counts'], [0] * 7)


class ConcurrentLockTest(TempDbCase):
    def test_eight_threads_only_one_creates(self):
        with swarm_store.connection():
            pass  # schema ready before the race
        barrier = threading.Barrier(8)

        def worker(index):
            numbers = [f'{index}{str(j) * 5}' for j in range(5)]
            barrier.wait(timeout=30)
            return super_swarm.lock_prediction(
                '2027-01-02', numbers, control=CONTROL, control_seeds=SEEDS,
                data_fingerprint='race', source='random_control',
                rationale=swarm_select.FALLBACK_RATIONALe, now=LOCK_NOW)

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(worker, range(8)))

        created = [item for item in results if item['created']]
        self.assertEqual(len(created), 1)
        numbers = created[0]['record']['numbers']
        self.assertEqual(swarm_select.validate_numbers(numbers), numbers)
        for item in results:
            self.assertEqual(item['record']['numbers'], numbers)
            self.assertEqual(item['record']['data_fingerprint'], 'race')
        self.assertEqual(super_swarm.get_prediction('2027-01-02')['numbers'], numbers)
        with swarm_store.connection() as db:
            count = db.execute('SELECT COUNT(*) FROM swarm_predictions').fetchone()[0]
        self.assertEqual(count, 1)


class EnabledFlagTest(unittest.TestCase):
    VAR = 'SUPER_SWARM_ENABLED'

    def test_default_is_false(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(self.VAR, None)
            self.assertFalse(super_swarm.enabled())

    def test_truthy_values(self):
        for value in ('1', 'true', 'TRUE', 'True', 'yes', 'YES', 'Yes'):
            with self.subTest(value=value), mock.patch.dict(os.environ, {self.VAR: value}):
                self.assertTrue(super_swarm.enabled())

    def test_other_values_are_false(self):
        for value in ('0', 'false', 'no', '', 'on', '2', 'y'):
            with self.subTest(value=value), mock.patch.dict(os.environ, {self.VAR: value}):
                self.assertFalse(super_swarm.enabled())


if __name__ == '__main__':
    unittest.main(verbosity=2)
