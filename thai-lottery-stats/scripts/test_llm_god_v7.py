import json
import math
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import draw_history
import llm_god as god
import llm_god_v7 as v7


class V7Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.now = datetime(2031, 1, 1, 12, tzinfo=draw_history.THAILAND_TZ)
        patches = [
            patch.object(god, 'DB', Path(self.tmp.name) / 'god.db'),
            patch.object(draw_history, 'load_existing_history',
                         side_effect=AssertionError('cache read')),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    def insert_league(self, db, day, actual, hit=0):
        for name in ('god_v3_pairs', 'god_v4', 'god_v5', 'god_v6'):
            db.execute('CREATE TABLE IF NOT EXISTS %s(day TEXT, result TEXT)' % name)
        db.execute('INSERT INTO god_v3_pairs VALUES (?,?)', (
            day, json.dumps({'actual': actual, 'v2': 1, 'v3': 0, 'random': 0})))
        for name in ('god_v4', 'god_v5', 'god_v6'):
            db.execute('INSERT INTO %s VALUES (?,?)' % name, (
                day, json.dumps({'actual': actual, 'hit': hit})))

    def test_forecast_settle_and_comparison(self):
        out = v7.forecast('2031-01-01', clock=lambda: self.now)
        self.assertEqual(out['protocol'], 'llm-god-v7')
        actual = out['numbers'][0]
        self.assertIn(actual, out['numbers'])
        self.assertIsNone(out['result'])

        v7.settle({self.now.date(): (actual, None)}, self.now.replace(hour=17))
        decoy = '999999' if actual != '999999' else '000000'
        v7.settle({self.now.date(): (decoy, None)}, self.now.replace(hour=18))
        out = v7.forecast('2031-01-01', clock=lambda: self.now)
        result = out['result']
        self.assertEqual(result['actual'], actual)
        self.assertEqual(result['rank'], 1)
        self.assertTrue(result['hit'])
        self.assertAlmostEqual(result['log_loss'], math.log(1e6))
        self.assertAlmostEqual(result['brier'], 0.9)

        c = out['comparison']
        self.assertEqual((c['draws'], c['hits'], c['common']), (1, 1, 0))
        self.assertAlmostEqual(c['mrr'], 1.0)
        self.assertAlmostEqual(c['log_loss'], math.log(1e6))
        self.assertAlmostEqual(c['brier'], 0.9)
        self.assertAlmostEqual(c['ece'], abs(actual.count('0') / 6 - 0.1))
        self.assertAlmostEqual(c['p_value'], 5e-6)
        lo, hi = c['ci']
        self.assertTrue(0 <= lo <= hi <= 1)

        nxt = v7.forecast('2031-01-02', clock=lambda: self.now)
        second = nxt['numbers'][0]
        v7.settle({self.now.replace(day=2).date(): (second, None)},
                  self.now.replace(day=2, hour=17))
        with god.connection() as db:
            self.insert_league(db, '2031-01-01', actual)
            mismatch = '000000' if second != '000000' else '111111'
            self.insert_league(db, '2031-01-02', mismatch)
            c = v7.comparison(db)
        self.assertEqual((c['draws'], c['hits'], c['common']), (2, 2, 1))
        self.assertEqual(c['wins']['v2'], 1)
        self.assertEqual(c['wins']['v7'], 1)
        self.assertEqual(c['wins']['v4'], 0)

    def test_cutoff_16h_rule(self):
        with self.assertRaises(god.ClosedTarget):
            v7.forecast('2031-01-16',
                        clock=lambda: datetime(2031, 1, 16, 16, 1,
                                               tzinfo=draw_history.THAILAND_TZ))
        with god.connection() as db:
            count = db.execute(
                "SELECT count(*) FROM god_v7 WHERE day='2031-01-16'").fetchone()[0]
        self.assertEqual(count, 0)
        opened = v7.forecast(
            '2031-01-16',
            clock=lambda: datetime(2031, 1, 16, 15, 59, tzinfo=draw_history.THAILAND_TZ))
        self.assertEqual(opened['target_date'], '2031-01-16')


if __name__ == '__main__':
    unittest.main()
