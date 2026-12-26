import json, math, tempfile, unittest
from datetime import datetime
from pathlib import Path
from unittest import mock
import numpy as np
import draw_history, llm_god as god, llm_god_v5 as v5, llm_god_v7 as v7, llm_god_v9 as v9
TZ = draw_history.THAILAND_TZ

def at(day, hour):
    y, m, d = map(int, day.split('-')); return datetime(y, m, d, hour, 0, 0, tzinfo=TZ)

class V9Test(unittest.TestCase):
    def test_flow_replay_metrics_tournament(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(god, 'DB', Path(tmp) / 'v9.sqlite'), \
                 mock.patch.object(v9, 'REPORT', Path(tmp) / 'blocked.json'):
                days = ['2026-01-01','2026-01-16','2026-02-01','2026-02-16']
                with self.assertRaises(god.ClosedTarget): v9.forecast(days[0], lambda: at(days[0], 16))
                for day in days[:3]:
                    r = v9.forecast(day, lambda day=day: at(day, 15))
                    self.assertTrue(r['ok']); self.assertEqual(r['protocol'], 'llm-god-v9')
                    self.assertIsNone(r['result']); self.assertIsNone(r['simulation']); self.assertEqual(r['agreement'], {})
                    self.assertIsInstance(r['trial_count'], int); self.assertIsInstance(r['diagnostics'], dict)
                    self.assertIsInstance(r['evidence'], bool)
                    v9.settle({datetime.fromisoformat(day).date(): (r['numbers'][0],)}, at(day, 17))
                r4 = v9.forecast(days[3], lambda: at(days[3], 15))
                self.assertEqual((r4['comparison']['draws'], r4['comparison']['hits'], r4['comparison']['common']), (3, 3, 0))
                with god.connection() as db:
                    raw = json.loads(db.execute('SELECT forecast FROM god_v9 WHERE day=?', (days[3],)).fetchone()[0])
                for p in raw['models'].values():
                    arr = np.asarray(p, float); self.assertEqual(arr.shape, (6, 10))
                    self.assertTrue(np.all(arr > 0)); self.assertTrue(np.allclose(arr.sum(1), 1))
                actual = raw['numbers'][0]; seed = raw['seed']
                expected = {name: int(v5.search(np.asarray(p, float), seed, actual)) for name, p in raw['models'].items()}
                v9.settle({datetime.fromisoformat(days[3]).date(): (actual,)}, at(days[3], 17))
                with god.connection() as db:
                    res = json.loads(db.execute('SELECT result FROM god_v9 WHERE day=?', (days[3],)).fetchone()[0])
                self.assertEqual(res['ranks'], expected); self.assertEqual(res['rank'], expected['ensemble'])
                self.assertEqual(res['hit'], res['rank'] <= 5); self.assertEqual(res['hit'], actual in raw['numbers'])
                p = np.asarray(raw['models']['ensemble'], float); digits = [int(c) for c in actual]
                loss = -sum(math.log(float(p[i, d])) for i, d in enumerate(digits))
                brier = sum(float(np.sum(p[i] * p[i]) - 2.0 * p[i, d] + 1.0) for i, d in enumerate(digits)) / 6
                self.assertAlmostEqual(res['log_loss'], loss, places=6)
                self.assertAlmostEqual(res['brier'], brier, places=6)
                after = v9.forecast(days[3]); self.assertEqual(after['result']['actual'], actual)
                rows = []
                with god.connection() as db:
                    for f, r in db.execute('SELECT forecast,result FROM god_v9 WHERE result IS NOT NULL ORDER BY day'):
                        rows.append((json.loads(f), json.loads(r)))
                losses, briers, mrrs, confs, correct = [], [], [], [], []
                for f, r in rows:
                    pp = np.asarray(f['models']['ensemble'], float); ds = [int(c) for c in r['actual']]; rl = rb = 0.0
                    for i, d in enumerate(ds):
                        rl -= math.log(float(pp[i, d])); rb += float(np.sum(pp[i] * pp[i]) - 2.0 * pp[i, d] + 1.0)
                        confs.append(float(np.max(pp[i]))); correct.append(1.0 if int(np.argmax(pp[i])) == d else 0.0)
                    losses.append(rl); briers.append(rb / len(ds)); mrrs.append(1.0 / r['rank'])
                n = len(rows); hits = sum(int(r['hit']) for _, r in rows)
                bins = [[0.0, 0.0, 0] for _ in range(10)]
                for c, h in zip(confs, correct):
                    b = min(9, int(c * 10)); bins[b][0] += h; bins[b][1] += c; bins[b][2] += 1
                ece = sum(abs(cs / ct - cf / ct) * (ct / len(confs)) for cs, cf, ct in bins if ct)
                cmp = after['comparison']
                self.assertEqual((cmp['draws'], cmp['hits']), (n, hits))
                self.assertAlmostEqual(cmp['log_loss'], sum(losses) / n, places=6)
                self.assertAlmostEqual(cmp['brier'], sum(briers) / n, places=6)
                self.assertAlmostEqual(cmp['mrr'], sum(mrrs) / len(mrrs), places=6)
                self.assertAlmostEqual(cmp['ece'], ece, places=6)
                self.assertAlmostEqual(cmp['p_value'], v7._binomial_tail(n, hits), places=6)
                self.assertEqual(list(cmp['ci']), list(v7._wilson(hits, n)))
                a1, a2 = rows[0][1]['actual'], rows[1][1]['actual']; bad = '000000' if a2 != '000000' else '000001'
                with god.connection() as db:
                    for t in ('god_v3_pairs', 'god_v4', 'god_v5', 'god_v6', 'god_v7', 'god_v8'):
                        db.execute(f'CREATE TABLE IF NOT EXISTS {t}(day TEXT PRIMARY KEY, forecast TEXT, result TEXT)')
                    for t in ('god_v3_pairs', 'god_v4', 'god_v5', 'god_v6', 'god_v7', 'god_v8'):
                        for d, act in ((days[0], a1), (days[1], a2 if t != 'god_v8' else bad)):
                            resj = {'actual': act, 'v2': 1, 'v3': 1, 'random': 0} if t == 'god_v3_pairs' else {'actual': act, 'hit': 1}
                            db.execute(f'INSERT OR REPLACE INTO {t}(day,result) VALUES (?,?)', (d, json.dumps(resj)))
                    over = list(raw['numbers'][:2]); filler = []; k = 0
                    while len(over) + len(filler) < 5:
                        cand = '%06d' % k
                        if cand not in raw['numbers'] and cand not in filler: filler.append(cand)
                        k += 1
                    db.execute('INSERT OR REPLACE INTO god_v8(day,forecast,result) VALUES (?,?,?)',
                               (days[3], json.dumps({'numbers': over + filler}), None))
                final = v9.forecast(days[3]); c = final['comparison']
                self.assertEqual(c['common'], 1)
                self.assertEqual(c['wins'], {'v2': 1, 'v3': 1, 'v4': 1, 'v5': 1, 'v6': 1, 'v7': 1, 'v8': 1, 'v9': 1, 'control': 0})
                self.assertEqual(final['agreement'].get('v8'), 2)
