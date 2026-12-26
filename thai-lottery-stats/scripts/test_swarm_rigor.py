"""Synthetic tests for `swarm_rigor` (permutation p, BH-FDR, prereg chain, null gate).

Temp sqlite only, no network, no real data, no LLM calls.
"""
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np

import swarm_rigor
import swarm_stats
import swarm_store


class PermutationPTest(unittest.TestCase):
    def test_empty_null_returns_one(self):
        self.assertEqual(swarm_rigor.permutation_p(3.0, []), 1.0)
        self.assertEqual(swarm_rigor.permutation_p(3.0, ()), 1.0)

    def test_counts_greater_or_equal_and_adds_one(self):
        # 3 of 7 samples >= 5 (5, 6, 7) -> (1 + 3) / (1 + 7)
        p = swarm_rigor.permutation_p(5, [1, 2, 3, 4, 5, 6, 7])
        self.assertAlmostEqual(p, 4 / 8)
        # none >= observed -> 1 / (1 + n)
        self.assertAlmostEqual(swarm_rigor.permutation_p(10, [1, 2, 3]), 0.25)
        # all >= observed -> 1.0
        self.assertEqual(swarm_rigor.permutation_p(-1, [1, 2, 3]), 1.0)

    def test_accepts_numpy_samples_and_bounds(self):
        # 3 of 4 samples >= 2.5 (2.5, 3.0, 9.9) -> (1 + 3) / (1 + 4)
        p = swarm_rigor.permutation_p(2.5, np.array([0.0, 2.5, 3.0, 9.9]))
        self.assertAlmostEqual(p, 4 / 5)
        for observed, samples in [(0, []), (1, [0, 2]), (5, [-1, 0]), (0.5, [0.5])]:
            value = swarm_rigor.permutation_p(observed, samples)
            self.assertGreater(value, 0.0)
            self.assertLessEqual(value, 1.0)


class BhFdrTest(unittest.TestCase):
    def test_known_three_test_set(self):
        result = swarm_rigor.bh_fdr({'a': 0.01, 'b': 0.04, 'c': 0.2}, q=0.05)
        # m=3 thresholds: rank1 0.01667, rank2 0.03333, rank3 0.05
        self.assertEqual(set(result), {'a', 'b', 'c'})
        self.assertTrue(result['a']['pass'])
        self.assertFalse(result['b']['pass'])
        self.assertFalse(result['c']['pass'])
        self.assertAlmostEqual(result['a']['q'], 0.03)
        self.assertAlmostEqual(result['b']['q'], 0.06)
        self.assertAlmostEqual(result['c']['q'], 0.2)
        self.assertAlmostEqual(result['a']['p'], 0.01)

    def test_empty_and_all_pass(self):
        self.assertEqual(swarm_rigor.bh_fdr({}), {})
        result = swarm_rigor.bh_fdr({'x': 0.001, 'y': 0.002}, q=0.05)
        self.assertEqual(list(result), ['x', 'y'])
        self.assertTrue(result['x']['pass'])
        self.assertTrue(result['y']['pass'])
        self.assertAlmostEqual(result['x']['q'], 0.002)
        self.assertAlmostEqual(result['y']['q'], 0.002)

    def test_q_capped_at_one_and_input_untouched(self):
        source = {'a': 0.9, 'b': 0.95, 'c': 0.99}
        result = swarm_rigor.bh_fdr(source, q=0.05)
        # rank1: 0.9 * 3 / 1 = 2.7 -> capped at 1.0
        self.assertEqual(result['a']['q'], 1.0)
        self.assertFalse(result['a']['pass'])
        self.assertEqual(source, {'a': 0.9, 'b': 0.95, 'c': 0.99})

    def test_ties_are_deterministic(self):
        result = swarm_rigor.bh_fdr({'b': 0.01, 'a': 0.01}, q=0.05)
        self.assertEqual(list(result), ['a', 'b'])
        # a rank1: 0.01 * 2 / 1 = 0.02; b rank2: 0.01 * 2 / 2 = 0.01
        self.assertAlmostEqual(result['a']['q'], 0.02)
        self.assertAlmostEqual(result['b']['q'], 0.01)
        self.assertTrue(result['a']['pass'] and result['b']['pass'])


class PreregisterChainTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='t10-')
        self.db_path = Path(self.tmp) / 'swarm.sqlite'
        self.patcher = mock.patch.object(swarm_store, 'DB', self.db_path)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def test_empty_ledger_verifies(self):
        with swarm_store.connection() as db:
            swarm_rigor.ensure_schema(db)
            result = swarm_rigor.verify_prereg(db)
        self.assertEqual(result, {'ok': True, 'count': 0, 'broken_at': None})

    def test_three_rows_chain_links_and_verifies(self):
        with swarm_store.connection() as db:
            links = [
                swarm_rigor.preregister(db, 'plan-a', {'metric': 'draw_hits', 'alpha': 0.05}),
                swarm_rigor.preregister(db, 'plan-b', {'metric': 'log_loss', 'draws': 40}),
                swarm_rigor.preregister(db, 'plan-c', {'metric': 'digits', 'thai': 'ทดสอบ'}),
            ]
            verified = swarm_rigor.verify_prereg(db)
        self.assertEqual(verified, {'ok': True, 'count': 3, 'broken_at': None})
        self.assertEqual([link['seq'] for link in links], [1, 2, 3])
        self.assertEqual(links[0]['prev_hash'], 'genesis')
        self.assertEqual(links[1]['prev_hash'], links[0]['hash'])
        self.assertEqual(links[2]['prev_hash'], links[1]['hash'])
        self.assertEqual(len(links[0]['hash']), 64)
        canonical = swarm_store.dumps({'metric': 'draw_hits', 'alpha': 0.05})
        expected = hashlib.sha256(
            f"genesis\nplan-a\n{canonical}".encode('utf-8')
        ).hexdigest()
        self.assertEqual(links[0]['hash'], expected)

    def test_payload_tamper_breaks_at_that_row(self):
        with swarm_store.connection() as db:
            for i in range(1, 4):
                swarm_rigor.preregister(db, f'plan-{i}', {'step': i})
            db.execute(
                "UPDATE swarm_prereg SET payload = ? WHERE seq = 2",
                (swarm_store.dumps({'step': 999}),),
            )
            result = swarm_rigor.verify_prereg(db)
        self.assertFalse(result['ok'])
        self.assertEqual(result['count'], 3)
        self.assertEqual(result['broken_at'], 2)

    def test_deleted_row_breaks_chain_link(self):
        with swarm_store.connection() as db:
            for i in range(1, 4):
                swarm_rigor.preregister(db, f'plan-{i}', {'step': i})
            db.execute('DELETE FROM swarm_prereg WHERE seq = 2')
            result = swarm_rigor.verify_prereg(db)
        self.assertFalse(result['ok'])
        self.assertEqual(result['count'], 2)
        self.assertEqual(result['broken_at'], 3)

    def test_repreregister_appends_new_seq(self):
        with swarm_store.connection() as db:
            first = swarm_rigor.preregister(db, 'same', {'v': 1})
            second = swarm_rigor.preregister(db, 'same', {'v': 1})
            result = swarm_rigor.verify_prereg(db)
        self.assertEqual(first['seq'], 1)
        self.assertEqual(second['seq'], 2)
        self.assertNotEqual(first['hash'], second['hash'])
        self.assertEqual(result, {'ok': True, 'count': 2, 'broken_at': None})

    def test_empty_name_rejected(self):
        with swarm_store.connection() as db:
            with self.assertRaises(ValueError):
                swarm_rigor.preregister(db, '', {'x': 1})


class NullGateSimTest(unittest.TestCase):
    def test_contract_fixture_matches_expected_within_tolerance(self):
        result = swarm_rigor.null_gate_sim(draws=40, sims=200, hit_prob=1 / 100, seed=1)
        self.assertEqual(set(result), {
            'sims', 'draws', 'hit_prob', 'passes', 'false_pass_rate', 'expected_pass_rate',
        })
        self.assertEqual(result['sims'], 200)
        self.assertEqual(result['draws'], 40)
        self.assertAlmostEqual(result['hit_prob'], 0.01)
        self.assertIsInstance(result['passes'], int)
        expected = 1 - (1 - 0.01) ** 40
        self.assertAlmostEqual(result['expected_pass_rate'], expected, places=12)
        self.assertAlmostEqual(result['false_pass_rate'], result['passes'] / 200)
        self.assertLess(abs(result['false_pass_rate'] - expected), 0.05)

    def test_seed_determinism(self):
        first = swarm_rigor.null_gate_sim(draws=40, sims=200, hit_prob=1 / 100, seed=7)
        second = swarm_rigor.null_gate_sim(draws=40, sims=200, hit_prob=1 / 100, seed=7)
        self.assertEqual(first, second)

    def test_default_hit_prob_comes_from_repo_constant(self):
        self.assertEqual(swarm_rigor.EXPECTED_PER_DRAW, swarm_stats.EXPECTED_PER_DRAW)
        self.assertEqual(swarm_rigor.EXPECTED_PER_DRAW, 5 / 1_000_000)
        result = swarm_rigor.null_gate_sim(draws=40, sims=2000, seed=0)
        self.assertAlmostEqual(result['hit_prob'], 5 / 1_000_000)
        self.assertAlmostEqual(result['expected_pass_rate'], 1 - (1 - 5 / 1_000_000) ** 40)
        self.assertGreaterEqual(result['false_pass_rate'], 0.0)
        self.assertLessEqual(result['false_pass_rate'], 1.0)

    def test_zero_hit_prob_never_passes(self):
        result = swarm_rigor.null_gate_sim(draws=40, sims=100, hit_prob=0.0, seed=3)
        self.assertEqual(result['passes'], 0)
        self.assertEqual(result['false_pass_rate'], 0.0)
        self.assertEqual(result['expected_pass_rate'], 0.0)

    def test_higher_hit_prob_raises_expected_rate(self):
        low = swarm_rigor.null_gate_sim(draws=40, sims=200, hit_prob=0.01, seed=4)
        high = swarm_rigor.null_gate_sim(draws=40, sims=200, hit_prob=0.10, seed=4)
        self.assertGreater(high['expected_pass_rate'], low['expected_pass_rate'])
        self.assertGreater(high['false_pass_rate'], low['false_pass_rate'])


if __name__ == '__main__':
    unittest.main()
