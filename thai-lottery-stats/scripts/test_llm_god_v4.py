"""No historical fixtures, live model or server lifespan."""
import json
import unittest
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import numpy as np
import draw_history
import llm_god as god
import llm_god_v3 as v3
import llm_god_v4 as v4
from god_v4_genetic import evolve


class Research(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for m in (patch.object(god,'DB',Path(tmp.name)/'test.db'),
                  patch.object(draw_history,'load_existing_history',side_effect=AssertionError('cache')),
                  patch.object(god,'_call_model',side_effect=AssertionError('provider'))):
            m.start()
            self.addCleanup(m.stop)
        self.now = datetime(2031,1,1,12,tzinfo=draw_history.THAILAND_TZ)
        self.day = '2031-01-01'

    def test_genetic(self):
        self.assertEqual(evolve([],1),[.25]*4)
        rows = [[-1000.,-1300.,-1300.,-1300.]]*16
        weights = evolve(rows,123)
        self.assertEqual(weights,evolve(rows,123))
        self.assertAlmostEqual(sum(weights),1)
        self.assertGreater(weights[0],.6)
        self.assertGreaterEqual(min(weights),0)

    def test_neural_and_veto(self):
        rows = [dict(actual='123456',logs=[-17.]*5+[np.log(1e-6)]) for _ in range(18)]
        p = v4.parameters(rows)
        self.assertTrue(p['audit']['veto'])
        self.assertEqual(p['weights'][4],0)
        self.assertAlmostEqual(sum(p['weights']),1)
        self.assertTrue(np.allclose(np.asarray(p['tables']).sum(axis=2),1))
        self.assertGreater(p['tables'][3][0][1],.1)

    def test_review_rejects_bad_normalization(self):
        p = v4.parameters([])
        self.assertTrue(v4.review(p)['mass_checked'])
        p['tables'][0][0][0] += .0001
        with self.assertRaises(ValueError):
            v4.review(p)

    def test_adversarial_disagreement(self):
        p = v4.parameters([])
        for k, digit in enumerate([0, 9, 9, 9]):
            for row in p['tables'][k]:
                row[:] = [.01]*10
                row[digit] = .91
        p['weights'] = [.000001,.999999,0,0,0,0]
        result = v4.scan(p,27,'000000')
        self.assertEqual(result['ranks']['bayes'],1)
        self.assertTrue(result['lost_in_blend'])
        self.assertFalse(result['hit'])

    def test_independent_full_sort(self):
        # Brute force all six marginal factors, without chunking or using the scan helpers.
        p = v4.parameters([])
        rng = np.random.default_rng(455)
        probs = rng.dirichlet(np.ones(10),size=(4,6))
        p['tables'] = probs.tolist()
        values = np.zeros(1000000)
        for j in range(4):
            block = np.array([1.])
            for col in probs[j]:
                block = np.kron(block,col)
            values += block*(p['weights'][j]+p['weights'][4]*p['genes'][j])
        values += p['weights'][5]*1e-6
        self.assertAlmostEqual(values.sum(),1)
        order = np.argsort(-values)
        self.assertEqual(v4.scan(p,78),[f'{x:06}' for x in order[:5]])
        for x in (0,999999,int(order[4])):
            rank = int(np.where(order==x)[0][0])+1
            self.assertEqual(v4.scan(p,78,f'{x:06}')['ranks']['ensemble'],rank)

    def test_closed_and_boundary(self):
        end = self.now.replace(hour=16)
        for readings in ((end,), (self.now,end)):
            with self.assertRaises(god.ClosedTarget):
                v4.forecast(self.day,iter(readings).__next__)
        with god.connection() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM god_v4').fetchone()[0],0)

    def test_matching_only(self):
        f = v4.forecast(self.day,lambda:self.now)
        actual = f['numbers'][0]
        self.assertEqual(len(set(f['numbers'])),5)
        mapping = {self.now.date():(actual,None)}
        v4.settle(mapping,self.now)
        self.assertIsNone(v4.forecast(self.day,lambda:self.now)['result'])
        end = self.now.replace(hour=17)
        v4.settle(mapping,end)
        v4.settle({self.now.date():('123456',None)},end)
        with patch.object(v4,'scan',side_effect=AssertionError('reroll')):
            replay = v4.forecast(self.day,lambda:end)
        self.assertEqual(f['numbers'],replay['numbers'])
        self.assertEqual(replay['result']['actual'],actual)
        self.assertEqual(replay['result']['ranks']['ensemble'],1)
        self.assertEqual(replay['comparison']['common'],0)
        with god.connection() as db:
            v3.setup(db)
            for day in (self.day,'2030-12-16'):
                db.execute('INSERT INTO god_v3_pairs VALUES (?,?,?)',
                           (day,'{}',json.dumps(dict(actual=actual,v2=False,v3=True,random=False))))
        next_draw = v4.forecast('2031-01-16',lambda:end)
        self.assertEqual(next_draw['training'],1)
        c = next_draw['comparison']
        self.assertEqual(c['common'],1)
        self.assertEqual(c['wins'],dict(v2=0,v3=1,v4=1,control=0))
        self.assertTrue(0<c['rank_p']<=1)

    def test_cache_event_without_v2(self):
        now = datetime.now(draw_history.THAILAND_TZ)-timedelta(days=6)
        day = (now.date()+timedelta(days=1)).isoformat()
        v4.forecast(day,lambda:now)
        synthetic = [dict(date=day,prize1='000001')]
        god.resolve_pending(synthetic,dry_run=True)
        self.assertIsNone(v4.forecast(day)['result'])
        god.resolve_pending(synthetic)
        self.assertEqual(v4.forecast(day)['result']['actual'],'000001')

    def test_api_without_lifespan(self):
        from fastapi.testclient import TestClient
        from main import app
        client = TestClient(app)
        self.addCleanup(client.close)
        day = (datetime.now(draw_history.THAILAND_TZ).date()+timedelta(days=10)).isoformat()
        res = client.get('/api/llm-god/v4',params={'date':day})
        self.assertEqual(res.status_code,200,res.text)
        self.assertEqual(res.json()['protocol'],'llm-god-v4')
        self.assertEqual(client.get('/api/llm-god/v4?date=bad').status_code,422)
        self.assertEqual(client.get('/api/llm-god/v4?date=2000-01-01').status_code,422)
