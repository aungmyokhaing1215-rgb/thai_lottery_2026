"""Offline synthetic tests for the prospective V6 protocol."""
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import numpy as np
import draw_history
import llm_god as god
import llm_god_v3 as v3
import llm_god_v4 as v4
import llm_god_v5 as v5
import llm_god_v6 as v


def synthetic_trials(history):
    return [dict(round=i, training=len(history), last=history[-1] if history else None)
            for i in range(3)]


def synthetic_models(history):
    uniform = np.full((6, 10), .1)
    left = np.full((6, 10), .05)
    left[:, 0] = .55
    right = np.full((6, 10), .05)
    right[:, 9] = .55
    ensemble = .5 * left + .5 * right
    return dict(models=dict(ensemble=ensemble.tolist(), left=left.tolist(),
                            right=right.tolist(), uniform=uniform.tolist()),
                trials=synthetic_trials(history), evidence=bool(history))


class Oracle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.report = self.tmp / 'missing-simulation.json'
        self.calls = []

        def fit(history):
            history = list(history)
            self.calls.append(history)
            return synthetic_models(history)

        for m in (patch.object(god, 'DB', self.tmp / 'test.db'),
                  patch.object(v, 'REPORT', self.report),
                  patch.object(v.god_v6_models, 'fit', side_effect=fit),
                  patch.object(draw_history, 'load_existing_history',
                               side_effect=AssertionError('cache')),
                  patch.object(god, '_call_model', side_effect=AssertionError('provider'))):
            m.start()
            self.addCleanup(m.stop)
        self.now = datetime(2031, 1, 1, 12, tzinfo=draw_history.THAILAND_TZ)
        self.day = '2031-01-01'

    def test_idempotence_and_contract(self):
        first = v.forecast(self.day, lambda: self.now)
        self.assertEqual(first['protocol'], v.VERSION)
        self.assertEqual(first['protocol'], 'llm-god-v6')
        self.assertEqual(first['target_date'], self.day)
        self.assertEqual(first['training'], 0)
        self.assertFalse(first['evidence'])
        self.assertEqual(first['trials'], synthetic_trials([]))
        self.assertIsNone(first['result'])
        self.assertIsNone(first['simulation'])
        self.assertEqual(first['comparison'],
                         dict(draws=0, hits=0, common=0,
                              wins=dict(v2=0, v3=0, v4=0, v5=0, v6=0, control=0)))
        second = v.forecast(self.day, lambda: self.now.replace(hour=2))
        self.assertEqual(second['numbers'], first['numbers'])
        self.assertEqual(second['trials'], first['trials'])
        self.assertEqual(second['evidence'], first['evidence'])
        self.assertEqual(len(self.calls), 1)
        with god.connection() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM god_v6').fetchone()[0], 1)
            frozen = json.loads(db.execute(
                'SELECT forecast FROM god_v6 WHERE day=?', (self.day,)).fetchone()[0])
            self.assertEqual(frozen['models'], synthetic_models([])['models'])

    def test_rank_replay_and_settlement(self):
        first = v.forecast(self.day, lambda: self.now)
        actual = first['numbers'][0]
        results = {self.now.date(): (actual, None)}
        v.settle(results, self.now)
        self.assertIsNone(v.forecast(self.day, lambda: self.now)['result'])
        after = self.now.replace(hour=17)
        v.settle(results, after)
        replay = v.forecast(self.day, lambda: after)
        self.assertEqual(replay['numbers'], first['numbers'])
        self.assertEqual(replay['trials'], first['trials'])
        self.assertEqual(replay['training'], 0)
        result = replay['result']
        self.assertEqual(result['actual'], actual)
        self.assertTrue(result['hit'])
        self.assertEqual(result['rank'], 1)
        with god.connection() as db:
            frozen = json.loads(db.execute(
                'SELECT forecast FROM god_v6 WHERE day=?', (self.day,)).fetchone()[0])
        self.assertEqual(set(result['ranks']), set(frozen['models']))
        for name, probs in frozen['models'].items():
            self.assertEqual(result['ranks'][name],
                             v5.search(np.asarray(probs), frozen['seed'], actual))
        self.assertEqual(result['rank'], result['ranks']['ensemble'])
        v.settle({self.now.date(): ('999999', None)}, after)
        self.assertEqual(v.forecast(self.day, lambda: after)['result']['actual'], actual)

    def test_comparison_and_history(self):
        first = v.forecast(self.day, lambda: self.now)
        actual = first['numbers'][0]
        after = self.now.replace(hour=17)
        v.settle({self.now.date(): (actual, None)}, after)
        replay = v.forecast(self.day, lambda: after)
        self.assertEqual(replay['comparison']['draws'], 1)
        self.assertEqual(replay['comparison']['hits'], 1)
        self.assertEqual(replay['comparison']['common'], 0)
        self.assertEqual(replay['comparison']['wins'],
                         dict(v2=0, v3=0, v4=0, v5=0, v6=0, control=0))
        with god.connection() as db:
            v3.setup(db)
            v4.setup(db)
            v5.setup(db)
            db.execute('INSERT INTO god_v3_pairs VALUES (?,?,?)',
                       (self.day, '{}', json.dumps(
                           dict(actual=actual, v2=True, v3=False, random=False))))
            db.execute('INSERT INTO god_v4 VALUES (?,?,?)',
                       (self.day, '{}', json.dumps(dict(actual='bad', hit=True))))
            db.execute('INSERT INTO god_v5 VALUES (?,?,?)',
                       (self.day, '{}', json.dumps(dict(actual=actual, hit=False))))
            self.assertEqual(v.comparison(db)['common'], 0)
            db.execute('UPDATE god_v4 SET result=?', (
                json.dumps(dict(actual=actual, hit=True)),))
        compared = v.forecast(self.day, lambda: after)
        self.assertEqual(compared['comparison']['common'], 1)
        self.assertEqual(compared['comparison']['wins'],
                         dict(v2=1, v3=0, v4=1, v5=0, v6=1, control=0))
        second = v.forecast('2031-01-16', lambda: after)
        self.assertEqual(second['training'], 1)
        self.assertTrue(second['evidence'])
        self.assertEqual(self.calls[-1], [actual])
        self.assertEqual(second['trials'], synthetic_trials([actual]))

    def test_simulation_optional(self):
        first = v.forecast(self.day, lambda: self.now)
        self.assertIsNone(first['simulation'])
        self.report.write_text(json.dumps(dict(worlds=10)), 'utf8')
        second = v.forecast(self.day, lambda: self.now)
        self.assertEqual(second['simulation'], dict(worlds=10))
        self.assertEqual(second['numbers'], first['numbers'])

    def test_cutoff(self):
        times = iter([self.now, self.now.replace(hour=16)])
        with self.assertRaises(god.ClosedTarget):
            v.forecast(self.day, times.__next__)
        with self.assertRaises(god.ClosedTarget):
            v.forecast(self.day, lambda: self.now.replace(hour=17))
        with god.connection() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM god_v6').fetchone()[0], 0)
        self.assertEqual(len(self.calls), 1)


if __name__ == '__main__':
    unittest.main()
