"""Tests for swarm_baseline — synthetic dates/numbers only, temp sqlite only, no network."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
import llm_god_v10
import swarm_baseline
import swarm_stats
import swarm_store

DATE = '2026-12-30'
DATE2 = '2027-01-01'
DIGITS = '0123456789'
REPORT_KEYS = {'draws', 'ticket_hits', 'draw_hits', 'hit_rate', 'expected', 'ci95', 'control', 'partial'}


def tickets_ok(tickets):
    return (isinstance(tickets, list) and len(tickets) == 5
            and all(isinstance(t, str) and len(t) == 6 and all(c in DIGITS for c in t) for t in tickets)
            and len(set(tickets)) == 5)


def pred(day, numbers):
    return {'target_date': day, 'numbers': list(numbers)}


def res(day, actual):
    return {'target_date': day, 'actual': actual}


class SeedTests(unittest.TestCase):
    def test_control_seed_matches_sha256_formula_and_varies(self):
        expected = int(hashlib.sha256(f'super-swarm-control:{DATE}:0'.encode()).hexdigest()[:12], 16)
        self.assertEqual(swarm_baseline.control_seed(DATE, 0), expected)
        self.assertEqual(swarm_baseline.control_seed(DATE, 0), swarm_baseline.control_seed(DATE, 0))
        seeds = [swarm_baseline.control_seed(DATE, i) for i in range(32)]
        self.assertEqual(len(set(seeds)), 32)
        self.assertTrue(all(isinstance(s, int) and 0 <= s < 16 ** 12 for s in seeds))
        self.assertNotEqual(swarm_baseline.control_seed(DATE, 0), swarm_baseline.control_seed(DATE2, 0))
        self.assertNotEqual(swarm_baseline.control_seed(DATE, 0), swarm_baseline.control_seed(DATE, 1))

    def test_control_numbers_matches_uniform_spread_and_is_deterministic(self):
        seed = swarm_baseline.control_seed(DATE, 3)
        numbers = swarm_baseline.control_numbers(seed)
        self.assertTrue(tickets_ok(numbers))
        self.assertEqual(numbers, llm_god_v10.spread(np.full((6, 10), 0.1), seed))
        self.assertEqual(swarm_baseline.control_numbers(seed), numbers)
        other = swarm_baseline.control_numbers(swarm_baseline.control_seed(DATE, 4))
        self.assertTrue(tickets_ok(other))
        self.assertNotEqual(numbers, other)
        # returned list is a copy: mutating it must not poison later calls
        numbers.append('000000')
        self.assertEqual(len(numbers), 6)
        self.assertEqual(swarm_baseline.control_numbers(seed), numbers[:5])

    def test_control_numbers_accepts_boundary_seeds(self):
        for seed in (0, 1, 16 ** 12 - 1):
            self.assertTrue(tickets_ok(swarm_baseline.control_numbers(seed)))


class BaselineRowsTests(unittest.TestCase):
    def test_baseline_rows_default_32_unique_seeds_and_numbers(self):
        rows = swarm_baseline.baseline_rows(DATE)
        self.assertEqual(swarm_baseline.SEEDS, 32)
        self.assertEqual(len(rows), 32)
        self.assertEqual([r['seed_idx'] for r in rows], list(range(32)))
        for row in rows:
            self.assertEqual(set(row), {'target_date', 'seed_idx', 'seed', 'numbers'})
            self.assertEqual(row['target_date'], DATE)
            self.assertIsInstance(row['seed'], str)
            self.assertEqual(int(row['seed']), swarm_baseline.control_seed(DATE, row['seed_idx']))
            self.assertTrue(tickets_ok(row['numbers']))
        self.assertEqual(len({r['seed'] for r in rows}), 32)
        self.assertEqual(len({tuple(r['numbers']) for r in rows}), 32)
        self.assertEqual(rows, swarm_baseline.baseline_rows(DATE))

    def test_baseline_rows_respects_n_and_is_prefix_of_full(self):
        full = swarm_baseline.baseline_rows(DATE)
        three = swarm_baseline.baseline_rows(DATE, n=3)
        self.assertEqual(three, full[:3])
        self.assertEqual(swarm_baseline.baseline_rows(DATE, n=0), [])
        one = swarm_baseline.baseline_rows(DATE, n=1)
        self.assertEqual(len(one), 1)
        self.assertEqual(one[0]['seed_idx'], 0)


class EnsureBaselinesTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='t2-')
        self.addCleanup(self._tmp.cleanup)
        self.db_path = Path(self._tmp.name) / 't2-super-swarm.sqlite3'

    def test_ensure_baselines_writes_32_json_rows_and_is_idempotent(self):
        with swarm_store.connection(self.db_path) as db:
            first = swarm_baseline.ensure_baselines(db, DATE)
            self.assertEqual(len(first), 32)
            raw = db.execute('SELECT target_date, seed_idx, seed, numbers FROM swarm_baselines ORDER BY seed_idx').fetchall()
            self.assertEqual(len(raw), 32)
            self.assertEqual([r[1] for r in raw], list(range(32)))
            self.assertEqual(json.loads(raw[0][3]), first[0]['numbers'])
            self.assertEqual(first, swarm_baseline.baseline_rows(DATE))
            for row in first:
                self.assertIsInstance(row['target_date'], str)
                self.assertIsInstance(row['seed_idx'], int)
                self.assertIsInstance(row['seed'], str)
                self.assertIsInstance(row['numbers'], list)
                self.assertTrue(tickets_ok(row['numbers']))
            second = swarm_baseline.ensure_baselines(db, DATE)
            self.assertEqual(second, first)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM swarm_baselines').fetchone()[0], 32)

    def test_ensure_baselines_keeps_existing_rows_and_other_dates(self):
        with swarm_store.connection(self.db_path) as db:
            self.assertEqual(len(swarm_baseline.ensure_baselines(db, DATE, n=3)), 3)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM swarm_baselines').fetchone()[0], 3)
            full = swarm_baseline.ensure_baselines(db, DATE)
            self.assertEqual([r['seed_idx'] for r in full], list(range(32)))
            self.assertEqual(db.execute('SELECT COUNT(*) FROM swarm_baselines').fetchone()[0], 32)
            # stored rows win: INSERT OR IGNORE never overwrites, SELECT returns what is on disk
            injected = ['000000', '000001', '000002', '000003', '000004']
            db.execute('UPDATE swarm_baselines SET numbers=? WHERE target_date=? AND seed_idx=0',
                       (swarm_store.dumps(injected), DATE))
            again = swarm_baseline.ensure_baselines(db, DATE)
            self.assertEqual(len(again), 32)
            self.assertEqual(again[0]['numbers'], injected)
            other = swarm_baseline.ensure_baselines(db, DATE2, n=2)
            self.assertEqual(len(other), 2)
            self.assertEqual([r['seed_idx'] for r in other], [0, 1])
            self.assertEqual({r['target_date'] for r in other}, {DATE2})
            self.assertEqual(db.execute('SELECT COUNT(*) FROM swarm_baselines').fetchone()[0], 34)

    def test_ensure_baselines_uses_patched_store_db_and_survives_reopen(self):
        with mock.patch.object(swarm_store, 'DB', self.db_path):
            with swarm_store.connection() as db:
                stored = swarm_baseline.ensure_baselines(db, DATE, n=4)
        self.assertTrue(self.db_path.exists())
        with mock.patch.object(swarm_store, 'DB', self.db_path):
            with swarm_store.connection() as db:
                again = swarm_baseline.ensure_baselines(db, DATE, n=4)
        self.assertEqual([r['numbers'] for r in again], [r['numbers'] for r in stored])
        actual = stored[1]['numbers'][0]
        report = swarm_baseline.summarise([pred(DATE, stored[1]['numbers'])], [res(DATE, actual)], stored)
        self.assertEqual(report['draw_hits'], 1)
        self.assertEqual(report['ticket_hits'], 1)
        control = report['control']
        self.assertEqual(control['seeds'], 4)
        self.assertEqual(control['per_seed'][1], [1, 1])
        self.assertEqual(control['any_hit_draws'], 1)


class SummariseEmptyTests(unittest.TestCase):
    def test_summarise_zero_draws_returns_none_rates(self):
        cases = [
            ([], []),
            ([pred(DATE, ['111111'] * 5)], []),
            ([], [res(DATE, '111111')]),
            ([pred(DATE, ['111111'] * 5)], [res(DATE2, '111111')]),
        ]
        for predictions, results in cases:
            report = swarm_baseline.summarise(predictions, results)
            self.assertEqual(set(report), REPORT_KEYS)
            self.assertEqual(report['draws'], 0)
            self.assertEqual(report['ticket_hits'], 0)
            self.assertEqual(report['draw_hits'], 0)
            self.assertIsNone(report['hit_rate'])
            self.assertIsInstance(report['expected'], float)
            self.assertEqual(report['expected'], 0.0)
            self.assertIsNone(report['ci95'])
            self.assertIsNone(report['control'])
            self.assertEqual(report['partial'],
                             {'matched_counts': [0] * 7, 'tail3_hits': 0, 'bottom2_hits': 0})


class SummariseHitTests(unittest.TestCase):
    def test_summarise_counts_direct_hits_and_ticket_hits(self):
        predictions = [
            pred('2026-12-01', ['111111', '900001', '900002', '900003', '900004']),
            pred('2026-12-16', ['222222', '222222', '900001', '900002', '900003']),
            pred('2026-12-30', ['900001', '900002', '900003', '900004', '900005']),
            pred('2027-01-15', ['900005', '900006', '900007', '900008', '900009']),
        ]
        results = [res('2026-12-01', '111111'), res('2026-12-16', '222222'),
                   res('2026-12-30', '123456'), res('2027-01-15', '654321')]
        report = swarm_baseline.summarise(predictions, results)
        self.assertEqual(set(report), REPORT_KEYS)
        self.assertEqual(report['draws'], 4)
        self.assertEqual(report['ticket_hits'], 3)  # 1 + 2 duplicate tickets on the second draw
        self.assertEqual(report['draw_hits'], 2)
        self.assertAlmostEqual(report['hit_rate'], 0.5)
        self.assertAlmostEqual(report['expected'], 4 * swarm_stats.EXPECTED_PER_DRAW)
        self.assertEqual(report['ci95'], list(swarm_stats.wilson(2, 4)))
        self.assertIsNone(report['control'])

    def test_summarise_counts_only_dates_in_both_predictions_and_results(self):
        predictions = [
            pred('2026-12-01', ['111111', '900001', '900002', '900003', '900004']),
            pred('2026-12-30', ['900001', '900002', '900003', '900004', '900005']),
            pred('2027-02-01', ['111111', '900001', '900002', '900003', '900004']),
        ]
        results = [res('2026-12-01', '111111'), res('2026-12-30', '123456'), res('2027-03-01', '111111')]
        report = swarm_baseline.summarise(predictions, results)
        self.assertEqual(report['draws'], 2)
        self.assertEqual(report['draw_hits'], 1)
        self.assertEqual(report['ticket_hits'], 1)
        self.assertAlmostEqual(report['hit_rate'], 0.5)
        reversed_report = swarm_baseline.summarise(list(reversed(predictions)), list(reversed(results)))
        self.assertEqual(reversed_report, report)


class SummarisePartialTests(unittest.TestCase):
    def test_summarise_matched_counts_bins_and_sum(self):
        actual = '123456'
        cases = [
            ('2026-12-01', ['123456', '900001', '900002', '900003', '900004']),  # 6 matched (hit)
            ('2026-12-02', ['900001', '123450', '900002', '900003', '900004']),  # 5, not the first ticket
            ('2026-12-03', ['900001', '900002', '123400', '900003', '900004']),  # 4
            ('2026-12-04', ['900001', '900002', '900003', '123000', '900004']),  # 3
            ('2026-12-05', ['900001', '900002', '900003', '900004', '120000']),  # 2
            ('2026-12-06', ['100000', '900001', '900002', '900003', '900004']),  # 1
            ('2026-12-07', ['000000', '900001', '900002', '900003', '900004']),  # 0
        ]
        predictions = [pred(day, numbers) for day, numbers in cases]
        results = [res(day, actual) for day, _ in cases]
        report = swarm_baseline.summarise(predictions, results)
        self.assertEqual(report['draws'], 7)
        self.assertEqual(report['draw_hits'], 1)
        self.assertEqual(report['ticket_hits'], 1)
        self.assertEqual(report['partial']['matched_counts'], [1, 1, 1, 1, 1, 1, 1])
        self.assertEqual(sum(report['partial']['matched_counts']), report['draws'])
        self.assertEqual(report['partial']['tail3_hits'], 1)
        self.assertEqual(report['partial']['bottom2_hits'], 1)

    def test_summarise_tail3_and_bottom2_hits(self):
        actual = '123456'
        predictions = [
            pred('2026-12-01', ['999456', '900001', '900002', '900003', '900004']),  # tail3 + bottom2
            pred('2026-12-02', ['000056', '900001', '900002', '900003', '900004']),  # bottom2 only
            pred('2026-12-03', ['900001', '900002', '900003', '900004', '900005']),  # neither
            pred('2026-12-04', ['000456', '900001', '900002', '900003', '900004']),  # tail3 + bottom2
        ]
        days = ['2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04']
        report = swarm_baseline.summarise(predictions, [res(day, actual) for day in days])
        self.assertEqual(report['draw_hits'], 0)
        self.assertEqual(report['ticket_hits'], 0)
        self.assertEqual(report['partial']['tail3_hits'], 2)
        self.assertEqual(report['partial']['bottom2_hits'], 3)
        self.assertEqual(report['partial']['matched_counts'], [1, 0, 1, 2, 0, 0, 0])
        self.assertEqual(sum(report['partial']['matched_counts']), report['draws'])


class SummariseMathTests(unittest.TestCase):
    def test_summarise_expected_and_wilson_ci_math(self):
        predictions, results = [], []
        for i in range(10):
            day = f'2026-11-{i + 1:02d}'
            numbers = (['111111', '900001', '900002', '900003', '900004'] if i == 0
                       else ['900001', '900002', '900003', '900004', '900005'])
            predictions.append(pred(day, numbers))
            results.append(res(day, '111111'))
        report = swarm_baseline.summarise(predictions, results)
        self.assertEqual(report['draws'], 10)
        self.assertEqual(report['draw_hits'], 1)
        self.assertAlmostEqual(report['hit_rate'], 0.1)
        self.assertEqual(report['expected'], 10 * 5 / 1_000_000)
        self.assertAlmostEqual(report['expected'], 5e-05, places=12)
        lo, hi = swarm_stats.wilson(1, 10)
        self.assertEqual(report['ci95'], [lo, hi])
        self.assertAlmostEqual(report['ci95'][0], 0.0178757495, places=9)
        self.assertAlmostEqual(report['ci95'][1], 0.4041563855, places=9)
        self.assertTrue(0.0 <= report['ci95'][0] < report['hit_rate'] < report['ci95'][1] <= 1.0)


class SummariseControlTests(unittest.TestCase):
    def setUp(self):
        self.d1, self.d2 = '2026-12-03', '2026-12-16'
        self.predictions = [
            pred(self.d1, ['000000', '000001', '000002', '000003', '000004']),
            pred(self.d2, ['000000', '000001', '000002', '000003', '000004']),
        ]
        self.results = [res(self.d1, '111111'), res(self.d2, '222222')]
        fillers = ['900001', '900002', '900003', '900004']
        self.baselines = [
            {'target_date': self.d1, 'seed_idx': 0, 'seed': '10', 'numbers': ['111111'] + fillers},
            {'target_date': self.d2, 'seed_idx': 0, 'seed': '20', 'numbers': ['900005'] + fillers},
            {'target_date': self.d1, 'seed_idx': 1, 'seed': '11', 'numbers': ['900005'] + fillers},
            {'target_date': self.d2, 'seed_idx': 1, 'seed': '21', 'numbers': ['900005'] + fillers},
            {'target_date': self.d1, 'seed_idx': 2, 'seed': '12', 'numbers': ['900005'] + fillers},
            {'target_date': self.d2, 'seed_idx': 2, 'seed': '22', 'numbers': ['222222'] + fillers},
            {'target_date': self.d1, 'seed_idx': 3, 'seed': '13', 'numbers': ['111111'] + fillers},
            {'target_date': self.d2, 'seed_idx': 3, 'seed': '23', 'numbers': ['900005'] + fillers},
            {'target_date': DATE2, 'seed_idx': 9, 'seed': '99', 'numbers': ['111111'] + fillers},
        ]

    def test_summarise_control_per_seed_mean_and_any_hit_draws(self):
        report = swarm_baseline.summarise(self.predictions, self.results, self.baselines)
        self.assertEqual(report['draws'], 2)
        self.assertEqual(report['draw_hits'], 0)
        self.assertEqual(report['ticket_hits'], 0)
        self.assertEqual(report['control'], {
            'seeds': 4,  # seed_idx 9 only exists on a date that is not counted
            'per_seed': [[0, 1], [1, 0], [2, 1], [3, 1]],
            'mean_draw_hits': 0.75,
            'any_hit_draws': 2,  # d1 hit by seeds 0 and 3 (counted once), d2 hit by seed 2
        })
        self.assertEqual(report['control']['per_seed'], sorted(report['control']['per_seed']))
        # predictions '000000'..'000004' share only the final digit with '111111' / '222222'
        self.assertEqual(report['partial']['matched_counts'], [0, 2, 0, 0, 0, 0, 0])

    def test_summarise_control_is_none_without_baselines(self):
        self.assertIsNone(swarm_baseline.summarise(self.predictions, self.results)['control'])
        self.assertIsNone(swarm_baseline.summarise(self.predictions, self.results, None)['control'])
        self.assertIsNone(swarm_baseline.summarise(self.predictions, self.results, [])['control'])

    def test_summarise_control_zero_when_no_shared_draws(self):
        report = swarm_baseline.summarise(self.predictions, [], self.baselines)
        self.assertEqual(report['draws'], 0)
        self.assertIsNone(report['hit_rate'])
        self.assertIsNone(report['ci95'])
        self.assertEqual(report['control'], {'seeds': 0, 'per_seed': [], 'mean_draw_hits': 0.0, 'any_hit_draws': 0})

    def test_summarise_does_not_mutate_inputs(self):
        predictions = copy.deepcopy(self.predictions)
        results = copy.deepcopy(self.results)
        baselines = copy.deepcopy(self.baselines)
        swarm_baseline.summarise(predictions, results, baselines)
        self.assertEqual(predictions, self.predictions)
        self.assertEqual(results, self.results)
        self.assertEqual(baselines, self.baselines)


class EndToEndTests(unittest.TestCase):
    def test_generated_baselines_drive_summarise(self):
        rows = swarm_baseline.baseline_rows(DATE)
        chosen = rows[7]
        actual = chosen['numbers'][2]
        report = swarm_baseline.summarise([pred(DATE, chosen['numbers'])], [res(DATE, actual)], rows)
        self.assertEqual(report['draws'], 1)
        self.assertEqual(report['draw_hits'], 1)
        self.assertEqual(report['ticket_hits'], 1)
        self.assertEqual(report['hit_rate'], 1.0)
        self.assertEqual(report['ci95'], list(swarm_stats.wilson(1, 1)))
        self.assertEqual(report['partial']['matched_counts'], [0, 0, 0, 0, 0, 0, 1])
        self.assertEqual(report['partial']['tail3_hits'], 1)
        self.assertEqual(report['partial']['bottom2_hits'], 1)
        hits = {row['seed_idx']: int(actual in row['numbers']) for row in rows}
        self.assertEqual(hits[7], 1)
        control = report['control']
        self.assertEqual(control['seeds'], 32)
        self.assertEqual(control['per_seed'], sorted([idx, n] for idx, n in hits.items()))
        self.assertAlmostEqual(control['mean_draw_hits'], sum(hits.values()) / 32)
        self.assertEqual(control['any_hit_draws'], 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
