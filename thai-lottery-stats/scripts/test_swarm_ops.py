"""Synthetic tests for swarm_ops (draw calendar, cutoff, status snapshot, catch-up settle).

Temp sqlite only (patched `swarm_store.DB` and `llm_god.DB`); no network, no LLM calls,
no real draw data. `draw_history.load_existing_history` is patched whenever the default
path is exercised, so the real CSV is never read.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import draw_history  # noqa: E402
import llm_god  # noqa: E402
import llm_god_v10  # noqa: E402
import swarm_ops  # noqa: E402
import swarm_stats  # noqa: E402
import swarm_store  # noqa: E402
import super_swarm  # noqa: E402
from thai_time import THAILAND_TZ  # noqa: E402

NUMBERS = ['123456', '234567', '345678', '456789', '567890']
CONTROL = ['012345', '023456', '034567', '045678', '056789']
SEEDS = ['101', '202']
NOW = datetime(2026, 12, 25, 10, 0, tzinfo=THAILAND_TZ)
LOCK_NOW = datetime(2026, 12, 25, 9, 0, tzinfo=THAILAND_TZ)
SETTLE_NOW = datetime(2027, 1, 1, 16, 30, tzinfo=THAILAND_TZ)
UPCOMING_FROM_NOW = ['2027-01-01', '2027-01-16', '2027-02-01']


class TempDbCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='t8-swarm-ops-')
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.swarm_db = root / 'super_swarm.sqlite3'
        self.god_db = root / 'llm_god.sqlite3'
        for module, value in ((swarm_store, self.swarm_db), (llm_god, self.god_db)):
            patcher = mock.patch.object(module, 'DB', value)
            patcher.start()
            self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('SUPER_SWARM_ENABLED', None)

    def lock(self, target='2027-01-01', numbers=NUMBERS, control=CONTROL, now=LOCK_NOW):
        return super_swarm.lock_prediction(
            target, numbers, control=control, control_seeds=SEEDS,
            source='random_control', rationale='test', run_id='run-1', now=now)

    def results_rows(self):
        with swarm_store.connection() as conn:
            return [dict(row) for row in conn.execute(
                'SELECT * FROM swarm_results ORDER BY target_date')]

    def seed_god_row(self, day, forecast, result=None):
        with llm_god.connection() as conn:
            llm_god_v10.setup(conn)
            conn.execute('INSERT INTO god_v10(day, forecast, result) VALUES (?,?,?)',
                         (day, forecast if isinstance(forecast, str) else json.dumps(forecast),
                          result))
            conn.commit()


class UpcomingDrawsTest(unittest.TestCase):
    def test_contract_example_from_2026_12_25(self):
        self.assertEqual(swarm_ops.upcoming_draws(date(2026, 12, 25)),
                         ['2027-01-01', '2027-01-16', '2027-02-01'])

    def test_draw_day_today_is_skipped(self):
        self.assertEqual(swarm_ops.upcoming_draws(date(2027, 1, 1)),
                         ['2027-01-16', '2027-02-01', '2027-02-16'])
        self.assertEqual(swarm_ops.upcoming_draws(date(2027, 1, 16)),
                         ['2027-02-01', '2027-02-16', '2027-03-01'])
        self.assertEqual(swarm_ops.upcoming_draws(date(2026, 12, 31)),
                         ['2027-01-01', '2027-01-16', '2027-02-01'])

    def test_count_and_datetime_input(self):
        self.assertEqual(swarm_ops.upcoming_draws(date(2026, 12, 25), 1), ['2027-01-01'])
        self.assertEqual(swarm_ops.upcoming_draws(date(2026, 12, 25), 4),
                         ['2027-01-01', '2027-01-16', '2027-02-01', '2027-02-16'])
        self.assertEqual(swarm_ops.upcoming_draws(date(2026, 12, 25), 0), [])
        self.assertEqual(swarm_ops.upcoming_draws(NOW), UPCOMING_FROM_NOW)

    def test_year_rollover(self):
        self.assertEqual(swarm_ops.upcoming_draws(date(2026, 11, 16), 4),
                         ['2026-12-01', '2026-12-16', '2027-01-01', '2027-01-16'])

    def test_invalid_inputs_raise_value_error(self):
        bad = [
            (date(2026, 12, 25), -1),
            (date(2026, 12, 25), True),
            (date(2026, 12, 25), '3'),
            (date(2026, 12, 25), 1.5),
            ('2026-12-25', 3),
            (None, 3),
        ]
        for today, count in bad:
            with self.subTest(today=today, count=count):
                with self.assertRaises(ValueError):
                    swarm_ops.upcoming_draws(today, count)


class CutoffTest(unittest.TestCase):
    def test_cutoff_string_is_1600_bangkok(self):
        self.assertEqual(swarm_ops.cutoff_at('2027-01-01'), '2027-01-01T16:00:00+07:00')
        self.assertEqual(swarm_ops.cutoff_at('2027-01-16'), '2027-01-16T16:00:00+07:00')
        parsed = datetime.fromisoformat(swarm_ops.cutoff_at('2027-02-01'))
        self.assertEqual(parsed.hour, 16)
        self.assertEqual(parsed.utcoffset(), timedelta(hours=7))
        self.assertEqual(parsed.hour, llm_god.DRAW_CUTOFF_HOUR)

    def test_invalid_target_raises_value_error(self):
        for bad in ('2027-1-1', '20270101', '2027-02-30', '2027-13-01', '', None,
                    20270101):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    swarm_ops.cutoff_at(bad)


class StatusTest(TempDbCase):
    def test_empty_db_reports_zeros(self):
        result = swarm_ops.status(now=NOW)
        self.assertEqual(set(result), {'ok', 'now', 'upcoming', 'super_swarm', 'v10',
                                       'flag', 'checks'})
        self.assertIs(result['ok'], True)
        self.assertEqual(result['now'], NOW.isoformat())
        self.assertEqual(result['super_swarm'], {
            'locked': 0, 'settled': 0, 'pending': 0, 'pending_targets': [],
            'latest_locked_at': None})
        self.assertEqual(result['v10'], {
            'rows': 0, 'unsettled': 0, 'latest_target': None, 'latest_registered_at': None})
        self.assertEqual(result['flag'], {'SUPER_SWARM_ENABLED': False})

        upcoming = result['upcoming']
        self.assertEqual([item['target_date'] for item in upcoming], UPCOMING_FROM_NOW)
        for item in upcoming:
            self.assertEqual(set(item), {'target_date', 'cutoff', 'hours_to_cutoff'})
            self.assertEqual(item['cutoff'], swarm_ops.cutoff_at(item['target_date']))
            self.assertIsInstance(item['hours_to_cutoff'], float)
            self.assertGreater(item['hours_to_cutoff'], 0.0)
        self.assertAlmostEqual(upcoming[0]['hours_to_cutoff'], 174.0, places=9)
        self.assertAlmostEqual(upcoming[1]['hours_to_cutoff'], 534.0, places=9)
        self.assertAlmostEqual(upcoming[2]['hours_to_cutoff'], 918.0, places=9)

        self.assert_checks(result['checks'], pending_nonempty=False, all_settled=True,
                           no_overdue_pending=True, v10_no_overdue=True)

    def assert_checks(self, checks, *, pending_nonempty, all_settled, no_overdue_pending,
                      v10_no_overdue):
        self.assertGreaterEqual(len(checks), 2)
        by_name = {}
        for check in checks:
            self.assertEqual(set(check), {'name', 'ok'})
            self.assertIsInstance(check['name'], str)
            self.assertIsInstance(check['ok'], bool)
            by_name[check['name']] = check['ok']
        self.assertEqual(by_name['super_swarm_pending_nonempty'], pending_nonempty)
        self.assertEqual(by_name['super_swarm_all_settled'], all_settled)
        self.assertEqual(by_name['super_swarm_no_overdue_pending'], no_overdue_pending)
        self.assertEqual(by_name['v10_no_overdue_unsettled'], v10_no_overdue)

    def test_default_now_is_bangkok_timezone(self):
        result = swarm_ops.status()
        self.assertIs(result['ok'], True)
        moment = datetime.fromisoformat(result['now'])
        self.assertIsNotNone(moment.tzinfo)
        self.assertEqual(moment.utcoffset(), timedelta(hours=7))
        self.assertEqual([item['target_date'] for item in result['upcoming']],
                         swarm_ops.upcoming_draws(moment.date()))
        self.assertGreater(result['upcoming'][0]['hours_to_cutoff'], 0.0)

    def test_flag_reflects_env(self):
        for value, expected in (('1', True), ('true', True), ('YES', True),
                                ('0', False), ('', False)):
            with self.subTest(value=value):
                with mock.patch.dict(os.environ, {'SUPER_SWARM_ENABLED': value}):
                    self.assertIs(
                        swarm_ops.status(now=NOW)['flag']['SUPER_SWARM_ENABLED'], expected)

    def test_locked_prediction_shows_pending_then_settled(self):
        locked = self.lock('2027-01-01')
        self.assertTrue(locked['created'])
        pending = swarm_ops.status(now=NOW)
        self.assertEqual(pending['super_swarm'], {
            'locked': 1, 'settled': 0, 'pending': 1, 'pending_targets': ['2027-01-01'],
            'latest_locked_at': LOCK_NOW.isoformat()})
        self.assertEqual(swarm_ops.status(now=NOW)['v10'], {
            'rows': 0, 'unsettled': 0, 'latest_target': None, 'latest_registered_at': None})
        self.assert_checks(pending['checks'], pending_nonempty=True, all_settled=False,
                           no_overdue_pending=True, v10_no_overdue=True)

        super_swarm.settle('2027-01-01', '999999', now=SETTLE_NOW)
        settled = swarm_ops.status(now=NOW)
        self.assertEqual(settled['super_swarm'], {
            'locked': 1, 'settled': 1, 'pending': 0, 'pending_targets': [],
            'latest_locked_at': LOCK_NOW.isoformat()})
        self.assert_checks(settled['checks'], pending_nonempty=False, all_settled=True,
                           no_overdue_pending=True, v10_no_overdue=True)

    def test_latest_locked_at_tracks_newest_lock(self):
        self.lock('2027-01-01', now=LOCK_NOW)
        later = datetime(2026, 12, 26, 8, 30, tzinfo=THAILAND_TZ)
        self.lock('2027-01-16', now=later)
        snapshot = swarm_ops.status(now=NOW)['super_swarm']
        self.assertEqual(snapshot['locked'], 2)
        self.assertEqual(snapshot['pending'], 2)
        self.assertEqual(snapshot['pending_targets'], ['2027-01-01', '2027-01-16'])
        self.assertEqual(snapshot['latest_locked_at'], later.isoformat())

    def test_overdue_pending_check_tracks_cutoff(self):
        self.lock('2027-01-01')
        just_before = datetime(2027, 1, 1, 15, 59, tzinfo=THAILAND_TZ)
        at_cutoff = datetime(2027, 1, 1, 16, 0, tzinfo=THAILAND_TZ)
        before = swarm_ops.status(now=just_before)
        after = swarm_ops.status(now=at_cutoff)
        self.assertEqual(before['super_swarm']['pending_targets'], ['2027-01-01'])
        self.assertEqual(after['super_swarm']['pending_targets'], ['2027-01-01'])
        self.assert_checks(before['checks'], pending_nonempty=True, all_settled=False,
                           no_overdue_pending=True, v10_no_overdue=True)
        self.assert_checks(after['checks'], pending_nonempty=True, all_settled=False,
                           no_overdue_pending=False, v10_no_overdue=True)
        self.assertEqual(after['upcoming'][0]['target_date'], '2027-01-16')

    def test_v10_fake_row_is_counted(self):
        self.seed_god_row('2027-01-01', {
            'target_date': '2027-01-01',
            'registered_at': '2026-12-24T09:15:00+07:00',
        })
        result = swarm_ops.status(now=NOW)
        self.assertEqual(result['v10'], {
            'rows': 1, 'unsettled': 1, 'latest_target': '2027-01-01',
            'latest_registered_at': '2026-12-24T09:15:00+07:00'})
        self.assert_checks(result['checks'], pending_nonempty=False, all_settled=True,
                           no_overdue_pending=True, v10_no_overdue=True)

    def test_v10_multiple_rows_settled_and_latest(self):
        self.seed_god_row('2027-01-01', {
            'target_date': '2027-01-01',
            'registered_at': '2026-12-24T09:15:00+07:00',
        }, result=json.dumps({'actual': '123456', 'hit': False, 'rank': 3}))
        self.seed_god_row('2027-01-16', {
            'target_date': '2027-01-16',
            'registered_at': '2026-12-25T08:00:00+07:00',
        })
        result = swarm_ops.status(now=NOW)
        self.assertEqual(result['v10'], {
            'rows': 2, 'unsettled': 1, 'latest_target': '2027-01-16',
            'latest_registered_at': '2026-12-25T08:00:00+07:00'})
        self.assert_checks(result['checks'], pending_nonempty=False, all_settled=True,
                           no_overdue_pending=True, v10_no_overdue=True)

    def test_v10_overdue_unsettled_row_fails_check(self):
        self.seed_god_row('2026-12-24', {
            'target_date': '2026-12-24',
            'registered_at': '2026-12-20T09:00:00+07:00',
        })
        result = swarm_ops.status(now=NOW)
        self.assertEqual(result['v10']['unsettled'], 1)
        self.assert_checks(result['checks'], pending_nonempty=False, all_settled=True,
                           no_overdue_pending=True, v10_no_overdue=False)

    def test_v10_malformed_forecast_does_not_break_status(self):
        self.seed_god_row('2027-01-01', 'not-json', result='{}')
        result = swarm_ops.status(now=NOW)
        self.assertEqual(result['v10'], {
            'rows': 1, 'unsettled': 0, 'latest_target': '2027-01-01',
            'latest_registered_at': None})
        self.assert_checks(result['checks'], pending_nonempty=False, all_settled=True,
                           no_overdue_pending=True, v10_no_overdue=True)

    def test_status_accepts_path_and_connection_for_db(self):
        self.lock('2027-01-01')
        expected = swarm_ops.status(now=NOW)
        self.assertEqual(swarm_ops.status(now=NOW, db=self.swarm_db), expected)
        with swarm_store.connection() as conn:
            self.assertEqual(swarm_ops.status(now=NOW, db=conn), expected)


class SettleFromHistoryTest(TempDbCase):
    def test_settles_locked_prediction_with_hit(self):
        self.lock('2027-01-01')
        result = swarm_ops.settle_from_history(
            now=SETTLE_NOW, rows=[{'date': '2027-01-01', 'prize1': NUMBERS[2]}])
        self.assertEqual(result, {
            'settled': [{
                'target_date': '2027-01-01', 'actual': NUMBERS[2], 'hit': True,
                'matched_positions': 6, 'control_hit': False}],
            'pending': []})
        rows = self.results_rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['target_date'], '2027-01-01')
        self.assertEqual(rows[0]['actual'], NUMBERS[2])
        self.assertEqual(rows[0]['settled_at'], SETTLE_NOW.isoformat())
        self.assertEqual(rows[0]['hit'], 1)
        self.assertEqual(rows[0]['matched_positions'], 6)
        self.assertEqual(rows[0]['control_hit'], 0)

    def test_miss_with_control_hit(self):
        self.lock('2027-01-01')
        actual = CONTROL[1]
        result = swarm_ops.settle_from_history(
            now=SETTLE_NOW, rows=[{'date': '2027-01-01', 'prize1': actual}])
        expected_matched = max(swarm_stats.matched_positions(actual, ticket)
                               for ticket in NUMBERS)
        self.assertEqual(result, {
            'settled': [{
                'target_date': '2027-01-01', 'actual': actual, 'hit': False,
                'matched_positions': expected_matched, 'control_hit': True}],
            'pending': []})

    def test_no_predictions_is_empty_noop(self):
        result = swarm_ops.settle_from_history(
            now=SETTLE_NOW, rows=[{'date': '2027-01-01', 'prize1': NUMBERS[0]}])
        self.assertEqual(result, {'settled': [], 'pending': []})
        self.assertEqual(self.results_rows(), [])

    def test_second_call_does_not_double_settle(self):
        self.lock('2027-01-01')
        first = swarm_ops.settle_from_history(
            now=SETTLE_NOW, rows=[{'date': '2027-01-01', 'prize1': NUMBERS[2]}])
        self.assertEqual(len(first['settled']), 1)
        later = datetime(2027, 1, 2, 9, 0, tzinfo=THAILAND_TZ)
        second = swarm_ops.settle_from_history(
            now=later, rows=[{'date': '2027-01-01', 'prize1': '999999'}])
        self.assertEqual(second, {'settled': [], 'pending': []})
        rows = self.results_rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['actual'], NUMBERS[2])
        self.assertEqual(rows[0]['settled_at'], SETTLE_NOW.isoformat())

    def test_missing_or_invalid_prize1_leaves_pending(self):
        self.lock('2027-01-16')
        cases = [
            ('no_rows', []),
            ('no_prize_field', [{'date': '2027-01-16'}]),
            ('empty_prize', [{'date': '2027-01-16', 'prize1': ''}]),
            ('short_prize', [{'date': '2027-01-16', 'prize1': '12345'}]),
            ('long_prize', [{'date': '2027-01-16', 'prize1': '1234567'}]),
            ('none_prize', [{'date': '2027-01-16', 'prize1': None}]),
            ('int_prize', [{'date': '2027-01-16', 'prize1': 123456}]),
            ('text_prize', [{'date': '2027-01-16', 'prize1': 'abcdef'}]),
            ('padded_prize', [{'date': '2027-01-16', 'prize1': ' 123456'}]),
            ('wrong_date', [{'date': '2027-01-15', 'prize1': '123456'}]),
            ('midnight_wrong_day', [{'date': '2027-01-15 00:00:00', 'prize1': '123456'}]),
        ]
        for label, rows in cases:
            with self.subTest(case=label):
                result = swarm_ops.settle_from_history(now=SETTLE_NOW, rows=rows)
                self.assertEqual(result, {'settled': [], 'pending': ['2027-01-16']})
                self.assertEqual(self.results_rows(), [])

    def test_multiple_targets_ascending_and_unrelated_rows_ignored(self):
        self.lock('2027-01-16')
        self.lock('2027-01-01')
        rows = [
            {'date': '2027-02-01', 'prize1': '111111'},
            {'date': '2027-01-16', 'prize1': NUMBERS[1]},
        ]
        result = swarm_ops.settle_from_history(now=SETTLE_NOW, rows=rows)
        self.assertEqual(result['settled'], [{
            'target_date': '2027-01-16', 'actual': NUMBERS[1], 'hit': True,
            'matched_positions': 6, 'control_hit': False}])
        self.assertEqual(result['pending'], ['2027-01-01'])
        stored = self.results_rows()
        self.assertEqual([row['target_date'] for row in stored], ['2027-01-16'])

    def test_midnight_date_suffix_and_duplicate_rows(self):
        self.lock('2027-01-01')
        self.lock('2027-01-16')
        rows = [
            {'date': '2027-01-01 00:00:00', 'prize1': ''},
            {'date': '2027-01-01 00:00:00', 'prize1': NUMBERS[3]},
            {'date': '2027-01-01', 'prize1': NUMBERS[4]},
            {'date': '2027-01-16T00:00:00', 'prize1': NUMBERS[0]},
        ]
        result = swarm_ops.settle_from_history(now=SETTLE_NOW, rows=rows)
        self.assertEqual([item['target_date'] for item in result['settled']],
                         ['2027-01-01', '2027-01-16'])
        self.assertEqual([item['actual'] for item in result['settled']],
                         [NUMBERS[3], NUMBERS[0]])
        self.assertEqual(result['pending'], [])
        self.assertEqual(len(self.results_rows()), 2)

    def test_non_mapping_history_rows_are_ignored(self):
        self.lock('2027-01-01')
        rows = [None, 'x', 42, {}, {'date': None, 'prize1': NUMBERS[0]},
                {'date': '2027-01-01', 'prize1': NUMBERS[1]}]
        result = swarm_ops.settle_from_history(now=SETTLE_NOW, rows=rows)
        self.assertEqual(result['settled'], [{
            'target_date': '2027-01-01', 'actual': NUMBERS[1], 'hit': True,
            'matched_positions': 6, 'control_hit': False}])
        self.assertEqual(result['pending'], [])

    def test_rows_default_calls_draw_history_loader(self):
        self.lock('2027-01-01')
        synthetic = [{'date': '2027-01-01', 'prize1': NUMBERS[0]}]
        with mock.patch.object(draw_history, 'load_existing_history',
                               return_value=synthetic) as loader:
            result = swarm_ops.settle_from_history(now=SETTLE_NOW)
        loader.assert_called_once_with()
        self.assertEqual(result['settled'], [{
            'target_date': '2027-01-01', 'actual': NUMBERS[0], 'hit': True,
            'matched_positions': 6, 'control_hit': False}])
        self.assertEqual(result['pending'], [])

    def test_explicit_empty_rows_never_reads_the_csv(self):
        self.lock('2027-01-01')
        with mock.patch.object(draw_history, 'load_existing_history',
                               side_effect=AssertionError('must not read CSV')):
            result = swarm_ops.settle_from_history(now=SETTLE_NOW, rows=[])
        self.assertEqual(result, {'settled': [], 'pending': ['2027-01-01']})
        self.assertEqual(self.results_rows(), [])

    def test_db_path_argument(self):
        self.lock('2027-01-01')
        result = swarm_ops.settle_from_history(
            now=SETTLE_NOW, db=self.swarm_db,
            rows=[{'date': '2027-01-01', 'prize1': NUMBERS[3]}])
        self.assertEqual(len(result['settled']), 1)
        self.assertEqual(result['settled'][0]['actual'], NUMBERS[3])
        self.assertEqual(self.results_rows()[0]['actual'], NUMBERS[3])

    def test_db_connection_argument(self):
        self.lock('2027-01-01')
        self.lock('2027-01-16')
        rows = [{'date': '2027-01-01', 'prize1': NUMBERS[0]},
                {'date': '2027-01-16', 'prize1': NUMBERS[1]}]
        with swarm_store.connection() as conn:
            result = swarm_ops.settle_from_history(now=SETTLE_NOW, db=conn, rows=rows)
        self.assertEqual([item['target_date'] for item in result['settled']],
                         ['2027-01-01', '2027-01-16'])
        self.assertEqual(result['pending'], [])
        snapshot = swarm_ops.status(now=SETTLE_NOW)
        self.assertEqual(snapshot['super_swarm']['settled'], 2)
        self.assertEqual(snapshot['super_swarm']['pending'], 0)
        by_name = {check['name']: check['ok'] for check in snapshot['checks']}
        self.assertIs(by_name['super_swarm_all_settled'], True)
        self.assertIs(by_name['super_swarm_pending_nonempty'], False)


if __name__ == '__main__':
    unittest.main()
