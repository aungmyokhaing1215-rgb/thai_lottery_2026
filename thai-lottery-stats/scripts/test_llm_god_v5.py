"""All tests run offline with an isolated SQLite database."""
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
import llm_god_v5 as v
from god_v5_worlds import worlds
from scripts.god_v5_simulation import run


class Oracle(unittest.TestCase):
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

    def test_worlds(self):
        data = worlds(per_kind=200)
        self.assertTrue(np.array_equal(data['uniform'],worlds(per_kind=200)['uniform']))
        self.assertTrue(.09<(data['uniform']==0).mean()<.11)
        self.assertTrue(.15<(data['bias']==0).mean()<.19)
        x = data['serial']
        self.assertGreater((x[:,1:]==x[:,:-1]).mean(),.30)
        self.assertGreater((data['shift'][:,24:]==9).mean(),.30)

    def test_eight_models(self):
        x = worlds(per_kind=8)['shift']
        pred,change = v.models(x)
        self.assertEqual(pred.shape,(8,8,6,10))
        self.assertTrue(np.allclose(pred.sum(-1),1))
        self.assertFalse(np.allclose(pred[:,6],pred[:,7]))
        self.assertTrue((change>=0).all() and (change<=1).all())
        self.assertTrue(np.allclose(run(x)[:2],run(x[:2])))

    def test_brier_and_calibration(self):
        pred,_ = v.models(np.zeros((1,0,6),int))
        p,w = v.ensemble(pred,np.zeros((1,8)))
        gains,gain,brier = v.evaluate(pred,p,np.zeros((1,6),int))
        self.assertTrue(np.allclose(gains,0))
        self.assertAlmostEqual(brier[0],.9)
        self.assertAlmostEqual(w.sum(),1)
        self.assertAlmostEqual(v.calibration([dict(bins=[[10,4,3]]+[[0,0,0]]*9)])['ece'],.1)

    def test_rank(self):
        p = np.full((6,10),.01)
        p[:,0] = .91
        numbers = v.search(p,12)
        self.assertEqual(numbers[0],'000000')
        self.assertEqual(len(set(numbers)),5)
        self.assertEqual(v.search(p,12,numbers[4]),5)
        # 9**6 tickets tie for last under the above distribution.
        self.assertGreater(v.search(p,12,'999999'),1000000-9**6)
        unique = np.tile(np.arange(10,0,-1)/55,(6,1))
        self.assertEqual(v.search(unique,12,'999999'),1000000)

    def test_close_during_scan(self):
        times = iter([self.now,self.now.replace(hour=16)])
        with self.assertRaises(god.ClosedTarget):
            v.forecast(self.day,times.__next__)
        with self.assertRaises(god.ClosedTarget):
            v.forecast(self.day,lambda:self.now.replace(hour=17))

    def test_independent_forward(self):
        f = v.forecast(self.day,lambda:self.now)
        actual = f['numbers'][0]
        results = {self.now.date():(actual,None)}
        v.settle(results,self.now)
        self.assertIsNone(v.forecast(self.day,lambda:self.now)['result'])
        after = self.now.replace(hour=17)
        v.settle(results,after)
        v.settle({self.now.date():('999999',None)},after)
        replay = v.forecast(self.day,lambda:after)
        self.assertEqual(replay['result']['rank'],1)
        self.assertEqual(replay['numbers'],f['numbers'])
        self.assertEqual(replay['comparison']['calibration']['n'],6)
        self.assertEqual(replay['comparison']['common'],0)
        with god.connection() as db:
            v3.setup(db)
            v4.setup(db)
            db.execute('INSERT INTO god_v3_pairs VALUES (?,?,?)',(self.day,'{}',
                       json.dumps(dict(actual=actual,v2=True,v3=False,random=False))))
            db.execute('INSERT INTO god_v4 VALUES (?,?,?)',(self.day,'{}',json.dumps(dict(actual='bad',hit=True))))
            self.assertEqual(v.comparison(db)['common'],0)
            db.execute('UPDATE god_v4 SET result=?',(json.dumps(dict(actual=actual,hit=False)),))
        second = v.forecast('2031-01-16',lambda:after)
        self.assertEqual(second['training'],1)
        self.assertEqual(second['comparison']['common'],1)
        self.assertEqual(second['comparison']['wins'],dict(v2=1,v3=0,v4=0,v5=1,control=0))

    def test_event(self):
        now = datetime.now(draw_history.THAILAND_TZ)-timedelta(days=7)
        day = (now.date()+timedelta(days=1)).isoformat()
        v.forecast(day,lambda:now)
        hist = [dict(date=day,prize1='000123')]
        god.resolve_pending(hist,dry_run=True)
        self.assertIsNone(v.forecast(day)['result'])
        god.resolve_pending(hist)
        self.assertEqual(v.forecast(day)['result']['actual'],'000123')

    def test_full_sequence(self):
        sample = worlds(per_kind=1)['shift'][0]
        for k in range(14):
            now = self.now+timedelta(days=15*k)
            day = (now.date()+timedelta(days=1)).isoformat()
            f = v.forecast(day,lambda:now)
            self.assertEqual(f['training'],k)
            self.assertEqual(f['change'] is None,k<12)
            actual = ''.join(map(str,sample[k]))
            v.settle({god._canonical_target(day):(actual,None)},now+timedelta(days=2))
        result = v.forecast(day,lambda:now+timedelta(days=3))
        self.assertEqual(result['comparison']['draws'],14)
        self.assertEqual(result['comparison']['calibration']['n'],84)
        self.assertTrue(np.isfinite(result['comparison']['log_gain']))

    def test_frozen_experiment(self):
        groups = json.loads(v.REPORT.read_text('utf8'))['groups']
        self.assertEqual(sum(g['original']['n'] for g in groups.values()),10000)
        for g in groups.values():
            for mode in ('original','shuffled'):
                record = g[mode]
                self.assertEqual(record['n'],2500)
                self.assertEqual(set(record['expert_gain']),set(v.NAMES))
                self.assertEqual(record['expert_gain']['uniform'],0)
                self.assertTrue(0<=record['flags']<=record['n'])

    def test_api(self):
        from main import app
        from fastapi.testclient import TestClient
        client = TestClient(app)
        self.addCleanup(client.close)
        day = (datetime.now(draw_history.THAILAND_TZ).date()+timedelta(days=5)).isoformat()
        payload = client.get('/api/llm-god/v5',params={'date':day}).json()
        self.assertEqual(payload['simulation']['worlds'],10000)
        self.assertEqual(payload['protocol'],v.VERSION)
        self.assertEqual(client.get('/api/llm-god/v5?date=bad').status_code,422)
