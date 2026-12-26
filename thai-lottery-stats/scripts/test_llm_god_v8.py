import contextlib
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import draw_history
import llm_god as god
import llm_god_v8 as v8


class TestLLMGodV8(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = Path(self.tmp.name) / 'god-v8-test.db'
        self.report_path = Path(self.tmp.name) / 'god-v8-simulation.json'
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(god, 'DB', self.db_path))
        self.stack.enter_context(patch.object(
            draw_history, 'load_existing_history',
            side_effect=AssertionError('unexpected draw_history load')))
        self.stack.enter_context(patch.object(v8, 'REPORT', self.report_path))

    def _create_tables(self, db, names):
        for name in names:
            db.execute(f'CREATE TABLE {name}(day TEXT PRIMARY KEY, forecast TEXT NOT NULL, result TEXT)')

    def test_forecast_settle_replay_and_cutoff(self):
        now = datetime(2031, 1, 1, 15, 59, tzinfo=draw_history.THAILAND_TZ)
        day = '2031-01-01'
        out = v8.forecast(day, clock=lambda: now)
        self.assertEqual(out['protocol'], 'llm-god-v8')
        self.assertEqual(out['training'], 0)
        self.assertEqual(out['trial_count'], 2880)
        self.assertEqual(len(out['numbers']), 5)
        self.assertNotIn('trials', out)
        with god.connection() as db:
            row = db.execute('SELECT forecast,result FROM god_v8 WHERE day=?', (day,)).fetchone()
        stored = json.loads(row[0])
        self.assertEqual(len(stored['trials']), 2880)
        self.assertIsNone(row[1])

        replayed = v8.forecast(day, clock=lambda: now)
        self.assertEqual(replayed['numbers'], out['numbers'])
        self.assertEqual(replayed['trial_count'], 2880)

        actual = out['numbers'][0]
        v8.settle({now.date(): (actual, None)}, now.replace(hour=17))
        settled = v8.forecast(day, clock=lambda: now.replace(hour=17))
        self.assertEqual(settled['numbers'], out['numbers'])
        self.assertIsNotNone(settled['result'])
        self.assertTrue(settled['result']['hit'])
        self.assertEqual(settled['result']['rank'], 1)
        self.assertEqual(settled['result']['ranks']['ensemble'], 1)
        comparison = settled['comparison']
        self.assertEqual(comparison['draws'], 1)
        self.assertEqual(comparison['hits'], 1)
        self.assertEqual(v8.NULL_HIT_PROB, 5e-6)
        self.assertAlmostEqual(comparison['p_value'], 5e-6, delta=1e-15)

        cutoff = datetime(2031, 1, 16, 16, 0, tzinfo=draw_history.THAILAND_TZ)
        with self.assertRaises(god.ClosedTarget):
            v8.forecast('2031-01-16', clock=lambda: cutoff)

        before_cutoff = cutoff.replace(hour=15, minute=59)
        next_out = v8.forecast('2031-01-16', clock=lambda: before_cutoff)
        self.assertEqual(next_out['training'], 1)
        self.assertEqual(next_out['trial_count'], 2880)
        with god.connection() as db:
            next_row = db.execute(
                'SELECT forecast,result FROM god_v8 WHERE day=?', ('2031-01-16',)).fetchone()
        next_stored = json.loads(next_row[0])
        self.assertEqual(len(next_stored['trials']), 2880)
        self.assertIsNone(next_row[1])

    def test_agreement_validates_sets_and_v2_status(self):
        day = '2031-02-01'
        own = ['123456', '234567', '345678', '456789', '567890']
        numbers = {
            'god_v3_pairs': ['123456', '234567', '999999', '888888', '777777'],
            'god_v4': [],
            'god_v5': ['123456', '123456', '234567', '345678', '456789'],
            'god_v6': [123456, 234567, 345678, 456789, 567890],
            'god_v7': ['000000', '111111', '222222', '333333', '444444'],
        }
        with god.connection() as db:
            self._create_tables(db, numbers)
            for table, values in numbers.items():
                db.execute(f'INSERT INTO {table}(day,forecast,result) VALUES (?,?,?)',
                           (day, json.dumps({'numbers': values}), None))

            with patch.object(god, '_load_record', return_value={
                    'status': 'error',
                    'numbers': ['123456', '345678', '999999', '888888', '777777']}):
                self.assertEqual(v8._agreement(db, day, own), {'v3': 2, 'v7': 0})
            with patch.object(god, '_load_record', return_value={
                    'status': 'ok',
                    'numbers': ['123456', '345678', '999999', '888888', '777777']}):
                self.assertEqual(v8._agreement(db, day, own), {'v2': 2, 'v3': 2, 'v7': 0})
            with patch.object(god, '_load_record', return_value={
                    'status': 'ok',
                    'numbers': ['123456']}):
                self.assertEqual(v8._agreement(db, day, own), {'v3': 2, 'v7': 0})

    def test_league_comparison_excludes_mismatched_actual(self):
        probs = [[0.1] * 10 for _ in range(6)]
        forecast = json.dumps({'models': {'ensemble': probs}})
        match_day, match_actual = '2031-01-02', '123456'
        bad_day, bad_actual = '2031-01-03', '234567'
        rows = [
            (match_day, match_actual, match_actual, match_actual, match_actual,
             match_actual, match_actual, 1, 1, 0, 1),
            (bad_day, bad_actual, bad_actual, bad_actual, '345678',
             bad_actual, bad_actual, 1, 1, 1, 0),
        ]
        with god.connection() as db:
            v8.setup(db)
            self._create_tables(db, (
                'god_v3_pairs', 'god_v4', 'god_v5', 'god_v6', 'god_v7'))
            for (day, a_actual, b_actual, c_actual, d_actual, e_actual,
                 f_actual, v2, v3, control, hit) in rows:
                db.execute('INSERT INTO god_v3_pairs(day,forecast,result) VALUES (?,?,?)',
                           (day, json.dumps({'numbers': []}),
                            json.dumps({'actual': a_actual, 'v2': v2,
                                        'v3': v3, 'random': control})))
                for table, actual in (('god_v4', b_actual), ('god_v5', c_actual),
                                      ('god_v6', d_actual), ('god_v7', e_actual)):
                    db.execute(f'INSERT INTO {table}(day,forecast,result) VALUES (?,?,?)',
                               (day, json.dumps({'numbers': []}),
                                json.dumps({'actual': actual, 'hit': hit})))
                db.execute('INSERT INTO god_v8(day,forecast,result) VALUES (?,?,?)',
                           (day, forecast, json.dumps({
                               'actual': f_actual, 'hit': hit, 'rank': 1 if hit else 7})))
            comparison = v8.comparison(db)
        self.assertEqual(comparison['draws'], 2)
        self.assertEqual(comparison['hits'], 1)
        self.assertEqual(comparison['common'], 1)
        self.assertEqual(comparison['wins'], {
            'v2': 1, 'v3': 1, 'v4': 1, 'v5': 1, 'v6': 1, 'v7': 1,
            'v8': 1, 'control': 0})


if __name__ == '__main__':
    unittest.main()
