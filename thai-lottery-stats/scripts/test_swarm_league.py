"""Synthetic tests for the GOD League / PBO helpers (`swarm_league`).

No network, no DB, no real data — pure functions on synthetic fixtures.
Run from the sandbox root with PYTHONPATH=. and the project venv python:

    PYTHONPATH=. <venv>/Scripts/python.exe scripts/test_swarm_league.py
"""
import math
import random
import unittest

import swarm_league
import swarm_stats

# 5 distinct tickets vs one six-digit first prize (swarm_stats.py:5).
HIT = swarm_stats.EXPECTED_PER_DRAW


def closed_form_tail(k, n, p):
    """Independent reference: direct math.comb sum (no lgamma log space)."""
    return math.fsum(math.comb(n, j) * p ** j * (1 - p) ** (n - j)
                     for j in range(k, n + 1))


def dominant_matrix(rows=16):
    """Column 1 is always the best performer."""
    return [[i * 0.01, 10.0 + i * 0.001, -i * 0.02] for i in range(rows)]


def noise_matrix(rows, cols, seed):
    """iid uniform noise: no planted edge for any column."""
    rng = random.Random(seed)
    return [[rng.random() for _ in range(cols)] for _ in range(rows)]


def entry(name, draws, hits, expected=HIT, log_loss=None):
    return {
        'name': name,
        'draws': draws,
        'hits': hits,
        'expected': None if expected is None else draws * expected,
        'log_loss': log_loss,
    }


class ConstantsTest(unittest.TestCase):
    def test_hit_prob_is_the_repo_constant(self):
        # swarm_stats.EXPECTED_PER_DRAW = 5/1_000_000 (swarm_stats.py:5)
        self.assertEqual(swarm_league.DEFAULT_HIT_PROB, HIT)
        self.assertEqual(HIT, 5 / 1_000_000)


class BinomialUpperTest(unittest.TestCase):
    def test_single_draw_single_ticket(self):
        self.assertAlmostEqual(swarm_league.binomial_upper(1, 1, 5e-6), 5e-6,
                               delta=1e-18)

    def test_matches_closed_form_sum(self):
        cases = [(1, 1, 5e-6), (1, 100, 5e-6), (1, 452, 5e-6), (2, 4, 0.5),
                 (3, 10, 0.3), (5, 40, 0.1), (10, 20, 0.5), (40, 40, 0.1),
                 (1, 10, 1e-4), (7, 9, 0.9)]
        for k, n, p in cases:
            with self.subTest(k=k, n=n, p=p):
                got = swarm_league.binomial_upper(k, n, p)
                self.assertAlmostEqual(got, closed_form_tail(k, n, p), delta=1e-12)
                self.assertGreaterEqual(got, 0.0)
                self.assertLessEqual(got, 1.0)

    def test_any_hit_tail_matches_the_complement(self):
        # P(X >= 1) = 1 - (1-p)^n  (n = 452 draws, p = 5/1,000,000)
        self.assertAlmostEqual(swarm_league.binomial_upper(1, 452, HIT),
                               -math.expm1(452 * math.log1p(-HIT)), delta=1e-12)
        self.assertAlmostEqual(swarm_league.binomial_upper(1, 452, HIT),
                               0.0022574537600403, delta=1e-12)

    def test_k_at_or_below_zero_is_one(self):
        self.assertEqual(swarm_league.binomial_upper(0, 10, 0.1), 1.0)
        self.assertEqual(swarm_league.binomial_upper(-3, 10, 0.1), 1.0)

    def test_k_above_n_is_zero(self):
        self.assertEqual(swarm_league.binomial_upper(11, 10, 0.1), 0.0)
        self.assertEqual(swarm_league.binomial_upper(1, 0, 0.1), 0.0)

    def test_k_equal_n_is_p_to_the_n(self):
        self.assertAlmostEqual(swarm_league.binomial_upper(5, 5, 0.3), 0.3 ** 5,
                               delta=1e-15)

    def test_probability_boundaries(self):
        self.assertEqual(swarm_league.binomial_upper(1, 10, 0.0), 0.0)
        self.assertEqual(swarm_league.binomial_upper(3, 10, 0.0), 0.0)
        self.assertEqual(swarm_league.binomial_upper(1, 10, 1.0), 1.0)
        self.assertEqual(swarm_league.binomial_upper(10, 10, 1.0), 1.0)
        # out-of-range p is clamped to [0, 1]
        self.assertEqual(swarm_league.binomial_upper(1, 10, 1.5), 1.0)
        self.assertEqual(swarm_league.binomial_upper(1, 10, -0.5), 0.0)

    def test_tail_is_non_increasing_in_k(self):
        values = [swarm_league.binomial_upper(k, 30, 0.2) for k in range(1, 31)]
        for earlier, later in zip(values, values[1:]):
            self.assertGreaterEqual(earlier, later)
        self.assertAlmostEqual(values[0], -math.expm1(30 * math.log1p(-0.2)),
                               delta=1e-12)

    def test_rejects_non_integer_and_nan_inputs(self):
        with self.assertRaises(ValueError):
            swarm_league.binomial_upper(True, 4, 0.5)
        with self.assertRaises(ValueError):
            swarm_league.binomial_upper(1.5, 4, 0.5)
        with self.assertRaises(ValueError):
            swarm_league.binomial_upper(1, 4, float('nan'))


class LeaderboardTest(unittest.TestCase):
    def test_empty_entries(self):
        self.assertEqual(swarm_league.leaderboard([]),
                         {'n': 0, 'rows': [], 'best_by_log_loss': None})

    def test_proper_score_orders_first_and_fields_are_filled(self):
        entries = [
            entry('first_prize_rule', 100, 0, HIT, log_loss=None),
            entry('uniform', 100, 0, HIT, log_loss=2.302585),
            entry('v10', 100, 1, HIT, log_loss=2.30),
        ]
        result = swarm_league.leaderboard(entries)
        self.assertEqual(result['n'], 3)
        self.assertEqual(result['best_by_log_loss'], 'v10')
        self.assertEqual([row['name'] for row in result['rows']],
                         ['v10', 'uniform', 'first_prize_rule'])
        self.assertEqual([row['rank'] for row in result['rows']], [1, 2, 3])

        v10, uniform, rule = result['rows']
        expected_p = closed_form_tail(1, 100, 5e-6)
        self.assertAlmostEqual(v10['p_value'], expected_p, delta=1e-12)
        self.assertAlmostEqual(v10['excess'], 1 - 100 * HIT, delta=1e-15)
        self.assertAlmostEqual(v10['family_p'], min(1.0, v10['p_value'] * 3),
                               delta=1e-15)
        self.assertLess(v10['family_p'], 1.0)

        self.assertEqual(uniform['p_value'], 1.0)
        self.assertEqual(uniform['family_p'], 1.0)
        self.assertAlmostEqual(uniform['excess'], -100 * HIT, delta=1e-15)
        self.assertEqual(rule['p_value'], 1.0)
        self.assertEqual(rule['family_p'], 1.0)
        self.assertIsNone(rule['log_loss'])
        self.assertAlmostEqual(rule['excess'], -100 * HIT, delta=1e-15)

        for row in result['rows']:
            self.assertLessEqual(
                {'name', 'draws', 'hits', 'expected', 'log_loss', 'excess',
                 'p_value', 'family_p', 'rank'}, set(row))

    def test_input_entries_are_not_mutated(self):
        entries = [entry('v10', 100, 1, HIT, log_loss=2.30)]
        result = swarm_league.leaderboard(entries)
        self.assertNotIn('rank', entries[0])
        self.assertNotIn('p_value', entries[0])
        self.assertEqual(result['rows'][0]['rank'], 1)

    def test_entries_without_log_loss_sort_by_p_value_then_name(self):
        entries = [
            entry('a_unlucky', 50, 0, HIT),
            entry('b_lucky', 50, 2, HIT),
            entry('c_no_expectation', 50, 1, expected=None),
        ]
        result = swarm_league.leaderboard(entries)
        self.assertIsNone(result['best_by_log_loss'])
        self.assertEqual([row['name'] for row in result['rows']],
                         ['b_lucky', 'a_unlucky', 'c_no_expectation'])
        self.assertEqual([row['rank'] for row in result['rows']], [1, 2, 3])

        lucky, unlucky, no_exp = result['rows']
        expected_p = closed_form_tail(2, 50, 5e-6)
        self.assertAlmostEqual(lucky['p_value'], expected_p, delta=1e-12)
        self.assertAlmostEqual(lucky['family_p'], min(1.0, lucky['p_value'] * 3),
                               delta=1e-15)
        self.assertAlmostEqual(lucky['excess'], 2 - 50 * HIT, delta=1e-15)
        self.assertEqual(unlucky['p_value'], 1.0)
        self.assertEqual(unlucky['family_p'], 1.0)

        self.assertIsNone(no_exp['p_value'])
        self.assertIsNone(no_exp['excess'])
        self.assertIsNone(no_exp['family_p'])

    def test_log_loss_tie_breaks_on_p_value_then_name(self):
        entries = [
            entry('zeta', 10, 1, HIT, log_loss=2.3),
            entry('alpha', 10, 0, HIT, log_loss=2.3),
            entry('beta', 10, 1, HIT, log_loss=2.3),
        ]
        result = swarm_league.leaderboard(entries)
        self.assertEqual([row['name'] for row in result['rows']],
                         ['beta', 'zeta', 'alpha'])
        self.assertEqual([row['rank'] for row in result['rows']], [1, 2, 3])
        self.assertEqual(result['best_by_log_loss'], 'beta')
        self.assertAlmostEqual(result['rows'][0]['p_value'], closed_form_tail(1, 10, 5e-6),
                               delta=1e-15)
        self.assertEqual(result['rows'][-1]['p_value'], 1.0)

    def test_hits_never_drive_the_order(self):
        entries = [
            entry('lucky_dull', 20, 4, HIT, log_loss=2.31),
            entry('miss_sharp', 20, 0, HIT, log_loss=2.29),
        ]
        result = swarm_league.leaderboard(entries)
        self.assertEqual([row['name'] for row in result['rows']],
                         ['miss_sharp', 'lucky_dull'])
        self.assertEqual(result['best_by_log_loss'], 'miss_sharp')
        # 4 hits vs 0 hits: the proper score still orders the sharper row first.
        self.assertEqual(result['rows'][0]['hits'], 0)
        self.assertEqual(result['rows'][1]['hits'], 4)
        self.assertLess(result['rows'][0]['log_loss'], result['rows'][1]['log_loss'])

    def test_missing_or_zero_expectation_leaves_p_value_none(self):
        no_expected = entry('no_expected', 20, 1, expected=None, log_loss=2.3)
        zero_expected = entry('zero_expected', 20, 1, expected=None, log_loss=2.31)
        zero_expected['expected'] = 0.0
        no_draws = entry('no_draws', 0, 0, expected=0.0)
        no_draws_expected = entry('no_draws_expected', 0, 0)
        no_draws_expected['expected'] = 0.5
        result = swarm_league.leaderboard(
            [no_expected, zero_expected, no_draws, no_draws_expected])
        by_name = {row['name']: row for row in result['rows']}
        self.assertIsNone(by_name['no_expected']['p_value'])
        self.assertIsNone(by_name['no_expected']['excess'])
        self.assertIsNone(by_name['no_expected']['family_p'])
        self.assertIsNone(by_name['zero_expected']['p_value'])
        self.assertIsNone(by_name['zero_expected']['family_p'])
        self.assertAlmostEqual(by_name['zero_expected']['excess'], 1.0, delta=1e-15)
        for name in ('no_draws', 'no_draws_expected'):
            self.assertIsNone(by_name[name]['p_value'])
            self.assertIsNone(by_name[name]['family_p'])
        self.assertAlmostEqual(by_name['no_draws']['excess'], 0.0, delta=1e-15)
        self.assertAlmostEqual(by_name['no_draws_expected']['excess'], -0.5,
                               delta=1e-15)

    def test_expected_larger_than_draws_clips_probability_to_one(self):
        result = swarm_league.leaderboard(
            [{'name': 'dense', 'draws': 2, 'hits': 1, 'expected': 10.0,
              'log_loss': None}])
        out = result['rows'][0]
        # min(1, 10/2) = 1 -> binomial_upper(1, 2, 1.0) = 1.0
        self.assertEqual(out['p_value'], 1.0)
        self.assertAlmostEqual(out['excess'], -9.0, delta=1e-15)
        self.assertEqual(out['family_p'], 1.0)

    def test_family_p_uses_the_whole_entry_family_and_is_capped(self):
        entries = [
            entry('a', 10, 1, HIT),
            entry('b', 10, 0, expected=None),
        ]
        result = swarm_league.leaderboard(entries)
        row = {r['name']: r for r in result['rows']}['a']
        p_x = closed_form_tail(1, 10, 5e-6)
        self.assertAlmostEqual(row['p_value'], p_x, delta=1e-15)
        self.assertAlmostEqual(row['family_p'], min(1.0, p_x * 2), delta=1e-15)
        self.assertEqual(result['n'], 2)

        single = swarm_league.leaderboard([entry('solo', 10, 1, HIT)])['rows'][0]
        self.assertAlmostEqual(single['family_p'], single['p_value'], delta=1e-15)
        self.assertLess(single['family_p'], 1.0)

        capped = swarm_league.leaderboard([entry('miss', 10, 0, HIT)])['rows'][0]
        self.assertEqual(capped['p_value'], 1.0)
        self.assertEqual(capped['family_p'], 1.0)

    def test_rejects_bad_entries(self):
        bad_cases = [
            ['not-a-mapping'],
            [{'draws': 10, 'hits': 0, 'expected': 0.0, 'log_loss': None}],
            [{'name': 'x', 'draws': 10, 'log_loss': None}],
            [{'name': '', 'draws': 10, 'hits': 0, 'log_loss': None}],
            [{'name': 'x', 'draws': -1, 'hits': 0, 'log_loss': None}],
            [{'name': 'x', 'draws': 10, 'hits': -2, 'log_loss': None}],
        ]
        for case in bad_cases:
            with self.subTest(case=case):
                with self.assertRaises(ValueError):
                    swarm_league.leaderboard(case)


class PboTest(unittest.TestCase):
    def test_dominant_column_matrix(self):
        # T=16, N=3, s=4 -> 4 blocks of 4 rows -> C(4,2) = 6 splits
        result = swarm_league.pbo(dominant_matrix(16), s=4)
        self.assertEqual(result, {'pbo': 0.0, 'splits': 6, 'n_configs': 3,
                                  'n_observations': 16})

    def test_dominant_column_works_for_other_block_counts(self):
        self.assertEqual(swarm_league.pbo(dominant_matrix(16), s=2)['splits'], 2)
        self.assertEqual(swarm_league.pbo(dominant_matrix(16), s=2)['pbo'], 0.0)

    def test_pure_noise_matrix(self):
        # iid uniform noise, T=64, N=4, s=8 -> C(8,4) = 70 splits.
        # PBO is 0.5 in expectation under pure noise (Monte-Carlo over seeds
        # is checked below); this fixed fixture lands at 20/70.
        result = swarm_league.pbo(noise_matrix(64, 4, seed=1), s=8)
        self.assertEqual(result['splits'], 70)
        self.assertEqual(result['n_configs'], 4)
        self.assertEqual(result['n_observations'], 64)
        self.assertGreaterEqual(result['pbo'], 0.0)
        self.assertLessEqual(result['pbo'], 0.5)
        self.assertAlmostEqual(result['pbo'], 20 / 70, delta=1e-12)

    def test_pure_noise_expectation_is_near_one_half(self):
        # 60 independent noise worlds, T=32, N=4, s=4 -> 6 splits each.
        values = [swarm_league.pbo(noise_matrix(32, 4, seed), s=4)['pbo']
                  for seed in range(60)]
        self.assertAlmostEqual(sum(values) / len(values), 0.49444444444444446,
                               delta=1e-12)
        self.assertAlmostEqual(sum(values) / len(values), 0.5, delta=0.15)
        for value in values:
            self.assertTrue(0.0 <= value <= 1.0)

    def test_remainder_rows_are_dropped_not_reshuffled(self):
        # T=19, s=4 -> block of 4 rows -> 16 rows used, the last 3 dropped.
        matrix = dominant_matrix(16) + [[100.0, 0.0, 0.0]] * 3
        result = swarm_league.pbo(matrix, s=4)
        self.assertEqual(result, {'pbo': 0.0, 'splits': 6, 'n_configs': 3,
                                  'n_observations': 19})
        # The dropped rows cannot influence the answer.
        other = dominant_matrix(16) + [[-50.0, 0.0, 0.0]] * 3
        self.assertEqual(swarm_league.pbo(other, s=4), result)

    def test_all_tied_columns_use_midrank(self):
        # Every column identical: OOS midrank = (N+1)/2 -> omega = 0.5 ->
        # counts as overfitting (conservative).
        matrix = [[1.0, 1.0, 1.0] for _ in range(16)]
        self.assertEqual(swarm_league.pbo(matrix, s=4)['pbo'], 1.0)

    def test_alternating_blocks_flag_an_unstable_winner(self):
        # N=2, T=16, s=4: col 0 owns blocks 1-2, col 1 owns blocks 3-4, so
        # every in-sample winner is the out-of-sample loser -> PBO = 1.0.
        block_pairs = [(1.0, 0.0), (1.0, 0.0), (0.0, 1.0), (0.0, 1.0)]
        matrix = [[col0, col1] for col0, col1 in block_pairs for _ in range(4)]
        result = swarm_league.pbo(matrix, s=4)
        self.assertEqual(result, {'pbo': 1.0, 'splits': 6, 'n_configs': 2,
                                  'n_observations': 16})

    def test_invalid_block_counts_raise_value_error(self):
        for bad in (1, 3, 5, 7, 0, -2):
            with self.subTest(s=bad):
                with self.assertRaises(ValueError):
                    swarm_league.pbo(dominant_matrix(16), s=bad)

    def test_rejects_float_or_bool_block_count(self):
        for bad in (4.0, True):
            with self.subTest(s=bad):
                with self.assertRaises(ValueError):
                    swarm_league.pbo(dominant_matrix(16), s=bad)

    def test_invalid_matrix_shapes_raise_value_error(self):
        cases = [
            ([], 4),
            (dominant_matrix(7), 4),           # T=7 < 2*s=8
            ([[i] for i in range(16)], 4),     # N=1 < 2
            ([[1.0, 2.0, 3.0], [1.0, 2.0]] + [[1.0, 2.0, 3.0]] * 14, 4),  # ragged
        ]
        for matrix, blocks in cases:
            with self.subTest(blocks=blocks, rows=len(matrix)):
                with self.assertRaises(ValueError):
                    swarm_league.pbo(matrix, s=blocks)


class FamilyAnyPassProbTest(unittest.TestCase):
    def test_single_entrant_single_draw(self):
        self.assertAlmostEqual(swarm_league.family_any_pass_prob(1, 1), 5e-6,
                               delta=1e-18)

    def test_matches_the_closed_form(self):
        for draws, family in [(452, 8), (40, 20), (1, 20), (10, 3)]:
            with self.subTest(draws=draws, family=family):
                got = swarm_league.family_any_pass_prob(draws, family)
                want = -math.expm1(draws * family * math.log1p(-HIT))
                self.assertAlmostEqual(got, want, delta=1e-15)
                self.assertAlmostEqual(got, 1 - (1 - HIT) ** (draws * family),
                                       delta=1e-12)
                self.assertTrue(0.0 <= got <= 1.0)

    def test_default_hit_prob_is_repo_constant(self):
        self.assertAlmostEqual(
            swarm_league.family_any_pass_prob(30, 12),
            -math.expm1(30 * 12 * math.log1p(-swarm_stats.EXPECTED_PER_DRAW)),
            delta=1e-15)

    def test_custom_hit_prob(self):
        self.assertAlmostEqual(swarm_league.family_any_pass_prob(40, 20, hit_prob=0.1),
                               1 - 0.9 ** 800, delta=1e-12)

    def test_zero_chances_is_zero(self):
        self.assertEqual(swarm_league.family_any_pass_prob(0, 20), 0.0)
        self.assertEqual(swarm_league.family_any_pass_prob(40, 0), 0.0)
        self.assertEqual(swarm_league.family_any_pass_prob(0, 0), 0.0)

    def test_probability_edges(self):
        self.assertEqual(swarm_league.family_any_pass_prob(40, 20, hit_prob=0.0), 0.0)
        self.assertEqual(swarm_league.family_any_pass_prob(40, 20, hit_prob=1.0), 1.0)

    def test_monotone_in_draws_and_family(self):
        base = swarm_league.family_any_pass_prob(40, 20)
        self.assertLess(base, swarm_league.family_any_pass_prob(41, 20))
        self.assertLess(base, swarm_league.family_any_pass_prob(40, 21))
        self.assertGreater(swarm_league.family_any_pass_prob(400, 8), base)

    def test_rejects_bad_inputs(self):
        cases = [
            (-1, 20, HIT), (40, -1, HIT), (40, 20, -0.1), (40, 20, 1.5),
            (40, 20, float('nan')), (True, 20, HIT), (40.0, 20, HIT),
        ]
        for draws, family, hit_prob in cases:
            with self.subTest(draws=draws, family=family, hit_prob=hit_prob):
                with self.assertRaises(ValueError):
                    swarm_league.family_any_pass_prob(draws, family, hit_prob=hit_prob)


if __name__ == '__main__':
    unittest.main(verbosity=2)
