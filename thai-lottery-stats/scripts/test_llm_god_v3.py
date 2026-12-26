"""V3 integration exercises only synthetic SQLite records, never the lottery cache."""
import random
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import draw_history
import llm_god as god
import llm_god_v3 as v3


def parent(day):
    numbers = [f'{i:06}' for i in range(30)]
    return dict(target_date=day, numbers=numbers[:5], candidates=numbers,
                protocol=god.PROTOCOL, status='ok', arm=god.ARM_ORDER[0],
                critique=dict(rejected=['000029'], scored=[
                    dict(number=x, score=i%11) for i,x in enumerate(numbers)]))


class Challenger(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for mock in (patch.object(god,'DB',Path(tmp.name)/'db.sqlite'),
                     patch.object(draw_history,'load_existing_history',side_effect=AssertionError('cache')),
                     patch.object(god,'_call_model',side_effect=AssertionError('provider'))):
            mock.start()
            self.addCleanup(mock.stop)
        self.now = datetime.now(draw_history.THAILAND_TZ)
        self.day = (self.now.date()+timedelta(days=10)).isoformat()

    def test_panels(self):
        a = v3.predict(self.day,parent(self.day),[])
        self.assertEqual(a,v3.predict(self.day,parent(self.day),[]))
        self.assertEqual(len(a['models']),5)
        self.assertEqual(a['diagnostics']['trials'],0)
        for numbers in [a['numbers'],*a['models'].values(),a['baseline']]:
            self.assertEqual(len(set(numbers)),5)
            self.assertTrue(all(len(x)==6 and x.isdigit() for x in numbers))
            self.assertNotIn('000029',numbers)

    def test_closed_and_cutoff_during_work(self):
        day = '2031-01-01'
        start = datetime(2031,1,1,15,59,tzinfo=draw_history.THAILAND_TZ)
        cutoff = start+timedelta(minutes=1)
        with god.connection() as db:
            times = iter((start,cutoff))
            self.assertIsNone(v3.attach(db,parent(day),lambda:next(times),god._target_is_open))
            self.assertIsNone(v3.attach(db,parent(day),lambda:cutoff,god._target_is_open))
            self.assertEqual(db.execute('SELECT count(*) FROM god_v3_pairs').fetchone()[0],0)

    def test_forward_sweep(self):
        with god.connection() as db:
            god._store_record(db,self.day,parent(self.day))
        response = god.ensure_precomputed(self.day)
        forecast = response['v3']
        self.assertEqual(response['numbers'],parent(self.day)['numbers'])
        self.assertEqual(forecast,god.ensure_precomputed(self.day)['v3'])
        actual = forecast['numbers'][0]
        history = [dict(date=self.day,prize1=actual)]
        finish = self.now+timedelta(days=11)
        class Clock(datetime):
            @classmethod
            def now(cls,tz=None):
                return finish
        with patch.object(god,'datetime',Clock):
            god.resolve_pending(history,dry_run=True)
            self.assertIsNone(god.ensure_precomputed(self.day)['v3']['result'])
            god.resolve_pending(history)
            god.resolve_pending(history)
            final = god.ensure_precomputed(self.day)['v3']
            self.assertEqual(final['numbers'],forecast['numbers'])
            self.assertEqual(final['comparison']['draws'],1)
            self.assertEqual(final['comparison']['v3'],1)
            self.assertEqual(final['comparison']['v2'],int(actual in response['numbers']))
            self.assertEqual(final['result']['v3_positions'],6)
            with god.connection() as db:
                self.assertEqual(v3.history(db,self.day),[])
                day2 = (finish.date()+timedelta(days=1)).isoformat()
                following = v3.attach(db,parent(day2),lambda:finish,god._target_is_open)
                self.assertEqual(following['training_draws'],1)
                self.assertEqual(following['comparison']['draws'],1)

    def test_no_premature_learning(self):
        with god.connection() as db:
            p = parent(self.day)
            v3.attach(db,p,lambda:self.now,god._target_is_open)
            v3.settle(db,self.day,'123456',p,self.now,god._target_is_open)
            self.assertEqual(v3.history(db),[])

    def test_change_and_entropy(self):
        report = v3.diagnostics(['000000']*12+['999999']*12,random.Random(13))
        self.assertEqual(report['split'],12)
        self.assertEqual(report['entropy'],1)
        self.assertTrue(report['flag'])
        self.assertEqual(report['trials'],999)
        self.assertTrue(all(0<p<=1 for p in report['adjusted_p']))

    def test_outside_pool_and_rejected(self):
        for actual, inside, rejected in [('000029',True,True),('999999',False,False)]:
            with self.subTest(actual=actual), god.connection() as db:
                offset = 3 if inside else 4
                day = (self.now.date()+timedelta(days=offset)).isoformat()
                p = parent(day)
                v3.attach(db,p,lambda:self.now,god._target_is_open)
                v3.settle(db,day,actual,p,self.now+timedelta(days=8),god._target_is_open)
                result = v3.history(db)[-1]
                self.assertEqual((result['in_candidates'], result['rejected']), (inside,rejected))
                self.assertFalse(result['v3'])

    def test_replay_does_not_rewrite_first_result(self):
        with god.connection() as db:
            p = parent(self.day)
            old = v3.attach(db,p,lambda:self.now,god._target_is_open)
            p['candidates'] = []
            cached = v3.attach(db,p,lambda:self.now,god._target_is_open)
            self.assertEqual(cached,old)
            for value in ('000000','999999'):
                v3.settle(db,self.day,value,parent(self.day),self.now+timedelta(days=11),god._target_is_open)
            self.assertEqual(v3.history(db)[0]['actual'],'000000')

    def test_model_update(self):
        f = v3.predict(self.day,parent(self.day),[dict(actual='000000',winning_models=['bayes'])])
        self.assertGreater(f['weights']['bayes'],f['weights']['recent'])


if __name__ == '__main__':
    unittest.main()
