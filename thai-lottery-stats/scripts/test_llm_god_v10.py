"""Synthetic tests for LLM GOD V10 spread-v1 selection, replay and migration."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import draw_history
import llm_god as god
import llm_god_v5 as v5
import llm_god_v10 as v10
import omega_memory

TZ = draw_history.THAILAND_TZ
DAYS = ('2027-01-01', '2027-01-16', '2027-02-01', '2027-02-16', '2027-03-01')
UNIFORM = np.full((6, 10), 0.1)


def at(day, hour):
    y, m, d = map(int, day.split('-')); return datetime(y, m, d, hour, 0, 0, tzinfo=TZ)


def inputs():
    """Synthetic V2..V9 records: five distinct six-digit tickets per source."""
    return {name: ['%06d' % (200000 + i * 10000 + j * 1013) for j in range(5)] for i, name in enumerate(v10.NAMES)}


def skewed():
    w = np.array([10, 8, 6, 5, 4, 3, 2.5, 2, 1.5, 1], float)
    return np.tile(w / w.sum(), (6, 1))


def score(probs, ticket):
    return float(np.prod([probs[k, int(ch)] for k, ch in enumerate(ticket)]))


def all_scores(probs):
    scores = np.array([1.])
    for col in probs:
        scores = np.multiply.outer(scores, col).ravel()
    return scores


def missing(numbers):
    return next('%06d' % k for k in range(1000000) if '%06d' % k not in numbers)


class V10Test(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.db = Path(self._tmp.name) / 't1-v10.sqlite'

    def test_spread_skewed(self):
        p = skewed(); seed = 424242
        picked = v10.spread(p, seed)
        self.assertEqual(picked, ['000000', '111111', '222222', '333333', '444444'])
        self.assertEqual(len(set(picked)), 5)
        for ticket in picked:
            self.assertEqual(len(ticket), 6); self.assertTrue(all(ch in '0123456789' for ch in ticket))
        for i in range(5):
            for j in range(i + 1, 5):
                self.assertTrue(all(a != b for a, b in zip(picked[i], picked[j])))
        values = [score(p, ticket) for ticket in picked]
        self.assertEqual(values, sorted(values, reverse=True))
        self.assertEqual(int(picked[0]), int(np.argmax(all_scores(p))))
        self.assertEqual(picked[0], v5.search(p, seed)[0])

    def test_spread_validation(self):
        self.assertEqual(v10.SELECTION, 'spread-v1')
        for bad in (np.zeros((6, 10)), np.full((5, 10), 0.1), np.full((6, 10), 0.2)):
            with self.assertRaises(ValueError) as cm:
                v10.spread(bad, 1)
            self.assertEqual(str(cm.exception), 'invalid digit probabilities')
        zero = skewed(); zero[3, 7] = 0.0
        with self.assertRaises(ValueError) as cm:
            v10.spread(zero, 1)
        self.assertEqual(str(cm.exception), 'invalid digit probabilities')

    def test_spread_determinism_and_ties(self):
        p = skewed()
        self.assertEqual(v10.spread(p, 99), v10.spread(p, 99))
        self.assertEqual(v10.spread(p, 99)[0], v5.search(p, 99)[0])
        self.assertEqual(v10.spread(UNIFORM, 7)[0], v5.search(UNIFORM, 7)[0])
        ties = np.random.Generator(np.random.PCG64(7)).permutation(10 ** 6)
        self.assertEqual(v10.spread(UNIFORM, 7)[0], '%06d' % int(np.argmin(ties)))

    def test_forecast_registers_spread(self):
        day = DAYS[0]
        with mock.patch.object(god, 'DB', self.db), mock.patch.object(v10, '_load', return_value=(inputs(), None)):
            r = v10.forecast(day, lambda: at(day, 15))
            with god.connection() as db:
                row = db.execute('SELECT forecast,result FROM god_v10 WHERE day=?', (day,)).fetchone()
        frozen = json.loads(row[0]); p = np.asarray(frozen['probs'], float)
        self.assertTrue(r['ok']); self.assertEqual(r['protocol'], 'llm-god-v10'); self.assertEqual(r['status'], 'ok')
        self.assertIsNone(r['result']); self.assertIsNone(row[1])
        self.assertEqual(frozen['numbers'], v10.spread(p, frozen['seed']))
        self.assertEqual(r['numbers'], frozen['numbers'])
        self.assertEqual(frozen['control'], v10.spread(UNIFORM, frozen['control_seed']))
        self.assertEqual(frozen['selection'], 'spread-v1'); self.assertEqual(frozen['control_selection'], 'spread-v1')
        for key in ('protocol', 'target_date', 'registered_at', 'seed', 'control_seed', 'training', 'sources',
                    'inputs', 'probs', 'weights', 'control', 'numbers'):
            self.assertIn(key, frozen)
        self.assertEqual(frozen['target_date'], day); self.assertEqual(frozen['sources'], 8)
        self.assertEqual(frozen['training'], 0); self.assertEqual(sorted(frozen['inputs']), sorted(v10.NAMES))
        self.assertEqual(frozen['seed'], int(hashlib.sha256(('llm-god-v10' + day).encode()).hexdigest()[:12], 16))
        self.assertEqual(frozen['control_seed'], int(hashlib.sha256(('llm-god-v10control' + day).encode()).hexdigest()[:12], 16))
        self.assertEqual(p.shape, (6, 10)); self.assertTrue(np.allclose(p.sum(1), 1))
        self.assertTrue(np.allclose(sum(frozen['weights'].values()), 1.0))
        self.assertEqual(len(set(frozen['numbers'])), 5)

    def test_settle_membership_rank_audit(self):
        d1, d2 = DAYS[0], DAYS[1]
        with mock.patch.object(god, 'DB', self.db), mock.patch.object(v10, '_load', return_value=(inputs(), None)):
            r1 = v10.forecast(d1, lambda: at(d1, 15)); r2 = v10.forecast(d2, lambda: at(d2, 15))
            with god.connection() as db:
                f1 = json.loads(db.execute('SELECT forecast FROM god_v10 WHERE day=?', (d1,)).fetchone()[0])
                f2 = json.loads(db.execute('SELECT forecast FROM god_v10 WHERE day=?', (d2,)).fetchone()[0])
            p1 = np.asarray(f1['probs'], float); p2 = np.asarray(f2['probs'], float)
            ranks1 = [(int(v5.search(p1, f1['seed'], t)), t) for t in r1['numbers']]
            over = [t for rank, t in ranks1 if rank > 5]
            hit_actual = over[0] if over else r1['numbers'][0]
            miss_actual = missing(r2['numbers'])
            v10.settle({datetime.fromisoformat(d1).date(): (hit_actual,),
                        datetime.fromisoformat(d2).date(): (miss_actual,)}, at(d2, 17))
            with god.connection() as db:
                res = {day: json.loads(row) for day, row in db.execute('SELECT day,result FROM god_v10 WHERE result IS NOT NULL')}
                summary = omega_memory.summary(db); comparison = v10.comparison(db)
        self.assertEqual(sorted(res), [d1, d2])
        self.assertEqual(sorted(res[d1]), ['actual', 'audit', 'hit', 'rank'])
        self.assertEqual(res[d1]['actual'], hit_actual); self.assertEqual(res[d2]['actual'], miss_actual)
        self.assertIs(res[d1]['hit'], True); self.assertIs(res[d2]['hit'], False)
        self.assertEqual(res[d1]['hit'], hit_actual in f1['numbers'])
        self.assertEqual(res[d2]['hit'], miss_actual in f2['numbers'])
        self.assertEqual(res[d1]['rank'], int(v5.search(p1, f1['seed'], hit_actual)))
        self.assertEqual(res[d2]['rank'], int(v5.search(p2, f2['seed'], miss_actual)))
        if over:
            self.assertGreater(res[d1]['rank'], 5)  # membership, not rank <= 5
        for day, wins in ((d1, res[d1]), (d2, res[d2])):
            self.assertEqual(wins['audit']['hit'], wins['hit'])
            self.assertEqual(wins['audit']['number_hit'], wins['hit'])
            self.assertEqual(wins['audit']['rank'], wins['rank'])
        self.assertEqual((summary['draws'], summary['hits']), (2, 1))
        self.assertEqual((comparison['draws'], comparison['hits']), (2, 1))

    def test_settle_tampered_and_unknown_rule(self):
        day = DAYS[0]
        with mock.patch.object(god, 'DB', self.db), mock.patch.object(v10, '_load', return_value=(inputs(), None)):
            r = v10.forecast(day, lambda: at(day, 15))
            with god.connection() as db:
                raw = json.loads(db.execute('SELECT forecast FROM god_v10 WHERE day=?', (day,)).fetchone()[0])
            swapped = dict(raw, numbers=list(reversed(raw['numbers'])))
            self.assertNotEqual(swapped['numbers'], raw['numbers'])
            with god.connection() as db:
                db.execute('UPDATE god_v10 SET forecast=? WHERE day=?', (json.dumps(swapped), day))
            with self.assertRaises(ValueError) as cm:
                v10.settle({datetime.fromisoformat(day).date(): (raw['numbers'][0],)}, at(day, 17))
            self.assertEqual(str(cm.exception), 'V10 replay mismatch')
            unknown = dict(raw, selection='bogus-v1')
            with god.connection() as db:
                db.execute('UPDATE god_v10 SET forecast=? WHERE day=?', (json.dumps(unknown), day))
            with self.assertRaises(ValueError) as cm:
                v10.settle({datetime.fromisoformat(day).date(): (raw['numbers'][0],)}, at(day, 17))
            self.assertEqual(str(cm.exception), 'unknown selection rule: bogus-v1')
            with god.connection() as db:
                db.execute('UPDATE god_v10 SET forecast=? WHERE day=?', (json.dumps(dict(raw, control=list(reversed(raw['control'])))), day))
            with self.assertRaises(ValueError) as cm:
                v10.settle({datetime.fromisoformat(day).date(): (raw['numbers'][0],)}, at(day, 17))
            self.assertEqual(str(cm.exception), 'V10 replay mismatch')
            with god.connection() as db:
                self.assertIsNone(db.execute('SELECT result FROM god_v10 WHERE day=?', (day,)).fetchone()[0])

    def test_legacy_argmax_rows_settle(self):
        d1, d2 = DAYS[0], DAYS[1]
        inputs_ = inputs()
        with mock.patch.object(god, 'DB', self.db):
            with god.connection() as db:
                v10.setup(db)
                weights = v10._weights(db, d1, inputs_); probs = v10._mixed(inputs_, weights)
                rows = {}
                for day, seed, cseed in ((d1, 111, 222), (d2, 333, 444)):
                    frozen = dict(protocol='llm-god-v10', target_date=day, registered_at='2026-12-01T10:00:00+07:00',
                                  seed=seed, control_seed=cseed, training=0, sources=8, inputs=inputs_,
                                  probs=probs.tolist(), weights=weights, control=v5.search(UNIFORM, cseed),
                                  numbers=v5.search(probs, seed))
                    self.assertNotIn('selection', frozen); self.assertNotIn('control_selection', frozen)
                    db.execute('INSERT INTO god_v10(day,forecast) VALUES (?,?)', (day, json.dumps(frozen)))
                    rows[day] = frozen
            actual_in = rows[d1]['numbers'][0]; actual_out = missing(rows[d2]['numbers'])
            v10.settle({datetime.fromisoformat(d1).date(): (actual_in,),
                        datetime.fromisoformat(d2).date(): (actual_out,)}, at(d2, 17))
            with god.connection() as db:
                res = {day: json.loads(row) for day, row in db.execute('SELECT day,result FROM god_v10 WHERE result IS NOT NULL')}
        self.assertEqual(sorted(res), [d1, d2])
        self.assertIs(res[d1]['hit'], True); self.assertIs(res[d2]['hit'], False)
        self.assertEqual(res[d1]['hit'], rows[d1]['numbers'][0] in rows[d1]['numbers'])
        self.assertEqual(res[d2]['hit'], actual_out in rows[d2]['numbers'])
        self.assertEqual(res[d1]['rank'], int(v5.search(probs, rows[d1]['seed'], actual_in)))
        self.assertEqual(res[d2]['rank'], int(v5.search(probs, rows[d2]['seed'], actual_out)))
        self.assertEqual(res[d1]['audit']['hit'], res[d1]['hit'])
        self.assertEqual(res[d2]['audit']['hit'], res[d2]['hit'])

    def test_reselect_pending_migration(self):
        legacy_day, settled_day, spread_day = DAYS[0], DAYS[1], DAYS[2]
        now = at('2027-03-02', 9); inputs_ = inputs()
        with mock.patch.object(god, 'DB', self.db):
            with god.connection() as db:
                v10.setup(db)
                weights = v10._weights(db, legacy_day, inputs_); probs = v10._mixed(inputs_, weights)
                def frozen(day, seed, cseed):
                    return dict(protocol='llm-god-v10', target_date=day, registered_at='2026-12-01T10:00:00+07:00',
                                seed=seed, control_seed=cseed, training=0, sources=8, inputs=inputs_,
                                probs=probs.tolist(), weights=weights, control=v5.search(UNIFORM, cseed),
                                numbers=v5.search(probs, seed))
                f1 = frozen(legacy_day, 111, 222); f2 = frozen(settled_day, 333, 444)
                f3 = dict(frozen(spread_day, 555, 666), selection='spread-v1', control_selection='spread-v1',
                          numbers=v10.spread(probs, 555), control=v10.spread(UNIFORM, 666))
                result2 = dict(actual='123456', hit=False, rank=7, audit={})
                db.execute('INSERT INTO god_v10(day,forecast,result) VALUES (?,?,?)', (legacy_day, json.dumps(f1), None))
                db.execute('INSERT INTO god_v10(day,forecast,result) VALUES (?,?,?)', (settled_day, json.dumps(f2), json.dumps(result2)))
                db.execute('INSERT INTO god_v10(day,forecast,result) VALUES (?,?,?)', (spread_day, json.dumps(f3), None))
            with god.connection() as db:
                changed = v10.reselect_pending(db, now=now)
            with god.connection() as db:
                rows = {day: (json.loads(f), json.loads(r) if r else None)
                        for day, f, r in db.execute('SELECT day,forecast,result FROM god_v10')}
                changed2 = v10.reselect_pending(db, now=now)
            with god.connection() as db:
                rows_after = {day: (json.loads(f), json.loads(r) if r else None)
                              for day, f, r in db.execute('SELECT day,forecast,result FROM god_v10')}
        self.assertEqual(changed, [legacy_day]); self.assertEqual(changed2, []); self.assertEqual(rows_after, rows)
        f1_new, r1_new = rows[legacy_day]
        self.assertIsNone(r1_new)
        self.assertEqual(f1_new['numbers'], v10.spread(probs, 111))
        self.assertEqual(f1_new['control'], v10.spread(UNIFORM, 222))
        self.assertEqual(f1_new['selection'], 'spread-v1'); self.assertEqual(f1_new['control_selection'], 'spread-v1')
        self.assertEqual(f1_new['prior_numbers'], f1['numbers']); self.assertEqual(f1_new['prior_control'], f1['control'])
        self.assertEqual(f1_new['reselected_at'], now.isoformat())
        for key in ('protocol', 'target_date', 'registered_at', 'seed', 'control_seed', 'training', 'sources',
                    'inputs', 'probs', 'weights'):
            self.assertEqual(f1_new[key], f1[key])
        self.assertEqual(rows[settled_day], (f2, result2))
        self.assertEqual(rows[spread_day], (f3, None))

    def test_reselect_cli_script(self):
        day = DAYS[0]; inputs_ = inputs()
        with mock.patch.object(god, 'DB', self.db):
            with god.connection() as db:
                v10.setup(db)
                weights = v10._weights(db, day, inputs_); probs = v10._mixed(inputs_, weights)
                frozen = dict(protocol='llm-god-v10', target_date=day, registered_at='2026-12-01T10:00:00+07:00',
                              seed=111, control_seed=222, training=0, sources=8, inputs=inputs_,
                              probs=probs.tolist(), weights=weights, control=v5.search(UNIFORM, 222),
                              numbers=v5.search(probs, 111))
                db.execute('INSERT INTO god_v10(day,forecast) VALUES (?,?)', (day, json.dumps(frozen)))
        script = str(ROOT / 'scripts' / 'reselect_god_v10.py')
        env = dict(os.environ, LLM_GOD_DB=str(self.db))
        out = subprocess.run([sys.executable, script], cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(len(out.stdout.strip().splitlines()), 1)
        self.assertEqual(json.loads(out.stdout), {'changed': [day]})
        again = subprocess.run([sys.executable, script], cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertEqual(json.loads(again.stdout), {'changed': []})
        with mock.patch.object(god, 'DB', self.db), god.connection() as db:
            saved = json.loads(db.execute('SELECT forecast FROM god_v10 WHERE day=?', (day,)).fetchone()[0])
        self.assertEqual(saved['selection'], 'spread-v1'); self.assertEqual(saved['numbers'], v10.spread(probs, 111))

    def test_audit_hit_is_membership(self):
        w = np.array([1, 20, 2, 1, 1, 1, 1, 1, 1, 1], float); p = np.tile(w / w.sum(), (6, 1)); seed = 7
        rank_zero = int(v5.search(p, seed, '000000'))
        self.assertGreater(rank_zero, 5)
        numbers = ['000000', '111111', '222222', '333333', '444444']
        frozen = dict(protocol='llm-god-v10', probs=p.tolist(), seed=seed, numbers=numbers)
        a = omega_memory.audit(frozen, '000000')
        self.assertEqual(a['rank'], rank_zero); self.assertGreater(a['rank'], 5)
        self.assertIs(a['hit'], True); self.assertIs(a['full_hit'], True); self.assertIs(a['number_hit'], True)
        other = omega_memory.audit(dict(frozen, numbers=['111111', '222222', '333333', '444444', '555555']), '000000')
        self.assertEqual(other['rank'], rank_zero); self.assertIs(other['hit'], False)
        self.assertIs(other['number_hit'], False)
        legacy = dict(protocol='llm-god-v10', probs=p.tolist(), seed=seed)
        top = omega_memory.audit(legacy, '111111')
        self.assertEqual(top['rank'], int(v5.search(p, seed, '111111'))); self.assertLessEqual(top['rank'], 5)
        self.assertIs(top['hit'], True); self.assertIs(top['number_hit'], True)
        low = omega_memory.audit(legacy, '000000')
        self.assertEqual(low['rank'], rank_zero); self.assertIs(low['hit'], False); self.assertIs(low['full_hit'], False)
        self.assertIs(low['number_hit'], False)
        bad = omega_memory.audit(dict(legacy, numbers=['000000', '111111', '222222', '333333']), '000000')
        self.assertEqual(bad['rank'], rank_zero); self.assertIs(bad['hit'], False); self.assertIs(bad['number_hit'], False)
        bad2 = omega_memory.audit(dict(legacy, numbers=['000000', '111111', '222222', '333333', '44444']), '111111')
        self.assertIs(bad2['hit'], True); self.assertIs(bad2['number_hit'], True)  # invalid numbers fall back to rank


if __name__ == '__main__':
    unittest.main()
