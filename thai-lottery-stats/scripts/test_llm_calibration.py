"""Synthetic tests for LLM GOD V10 calibration audits (`llm_calibration`).

No network, no LLM, no DB and no real draw data: every fixture is built here.
"""
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import llm_calibration as cal

LOG2_10 = math.log2(10)
BRIER_UNIFORM = 6 * ((0.1 - 1) ** 2 + 9 * 0.1 ** 2)  # == 5.4


def uniform_probs():
    return [[0.1] * 10 for _ in range(6)]


def skewed_probs(weights=(1, 2, 3, 4, 5, 6, 7, 8, 9, 10)):
    total = float(sum(weights))
    return [[w / total for w in weights] for _ in range(6)]


def one_hot_probs(actual):
    return [[1.0 if digit == int(ch) else 0.0 for digit in range(10)] for ch in actual]


def row(actual, probs):
    return {'probs': probs, 'actual': actual}


def row_with_p(actual, p_at_actual):
    """6x10 table where the actual digit at position i has p_at_actual[i] and the
    other nine digits share (1 - p) evenly."""
    table = []
    for pos, ch in enumerate(actual):
        want = int(ch)
        p = float(p_at_actual[pos])
        rest = (1.0 - p) / 9.0
        table.append([p if digit == want else rest for digit in range(10)])
    return {'probs': table, 'actual': actual}


def alpha_formula(counts):
    """Independent restatement of the method-of-moments formula used by the test."""
    n = sum(counts)
    k = len(counts)
    p_bar = 1.0 / k
    probs = [count / n for count in counts]
    var = sum((p - p_bar) ** 2 for p in probs) / k
    return p_bar * (1.0 - p_bar) / var - 1.0 - n


class ValidateRowsTest(unittest.TestCase):
    def test_accepts_valid_rows_and_returns_them(self):
        rows = [row('123456', uniform_probs()), row('000000', skewed_probs())]
        self.assertIs(cal.validate_rows(rows), rows)
        result = cal.validate_rows(tuple(rows))
        self.assertEqual(result, rows)
        self.assertIsInstance(result, list)
        self.assertEqual(cal.validate_rows([]), [])

    def test_extra_frozen_payload_keys_are_ignored(self):
        frozen = {
            'protocol': 'llm-god-v10',
            'target_date': '2027-01-01',
            'probs': uniform_probs(),
            'actual': '123456',
            'weights': {'v2': 1.0},
        }
        rows = cal.validate_rows([frozen])
        self.assertIs(rows[0], frozen)

    def test_sum_tolerance_is_one_in_a_million(self):
        inside = uniform_probs()
        inside[5][9] += 5e-7
        cal.validate_rows([row('123456', inside)])  # accepted
        outside = uniform_probs()
        outside[5][9] += 2e-6
        with self.assertRaises(ValueError):
            cal.validate_rows([row('123456', outside)])

    def test_rejects_bad_prob_shapes(self):
        good = uniform_probs()
        cases = [
            None, 123, 'x', [1, 2, 3],
            {'probs': good},
            {'actual': '123456'},
            row('123456', good[:5]),
            row('123456', good + [good[0]]),
            row('123456', [r[:9] for r in good]),
            row('123456', [r + [0.0] for r in good]),
            row('123456', ['x' * 10] * 6),
            row('123456', [[0.1] * 9 + ['a']] * 6),
        ]
        for case in cases:
            with self.subTest(case=case):
                with self.assertRaises(ValueError):
                    cal.validate_rows([case])

    def test_rejects_bad_prob_values_and_row_sums(self):
        bad_rows = [
            row('123456', [[0.2] * 10 for _ in range(6)]),  # rows sum 2
            row('123456', uniform_probs()[:5] + [[0.1] * 9 + [0.0]]),
            row('123456', [[-0.1] + [0.1] * 9] + uniform_probs()[1:]),
            row('123456', [[float('nan')] * 10] * 6),
            row('123456', [[float('inf')] * 10] * 6),
            row('123456', [[True] + [0.1] * 9] + uniform_probs()[1:]),
        ]
        for case in bad_rows:
            with self.subTest(case=case):
                with self.assertRaises(ValueError):
                    cal.validate_rows([case])

    def test_rejects_bad_actual(self):
        good = uniform_probs()
        for actual in ('12345', '1234567', '12345a', '12 456', '', 123456, None, ['1', '2', '3', '4', '5', '6']):
            with self.subTest(actual=actual):
                with self.assertRaises(ValueError):
                    cal.validate_rows([row(actual, good)])

    def test_error_names_the_bad_row(self):
        rows = [row('123456', uniform_probs()), row('12345', uniform_probs())]
        with self.assertRaises(ValueError) as ctx:
            cal.validate_rows(rows)
        self.assertIn('row 1', str(ctx.exception))


class LogLossTest(unittest.TestCase):
    def test_uniform_rows_equal_log2_10(self):
        rows = [row('123456', uniform_probs()), row('654321', uniform_probs())]
        self.assertAlmostEqual(cal.log_loss_bits(rows), LOG2_10, delta=1e-9)
        self.assertAlmostEqual(cal.log_loss_bits(rows), 3.321928094887362, delta=1e-12)

    def test_perfect_one_hot_row_is_zero(self):
        rows = [row('123456', one_hot_probs('123456'))]
        self.assertAlmostEqual(cal.log_loss_bits(rows), 0.0, delta=1e-12)

    def test_mixed_rows_match_manual_formula(self):
        p_values = [0.5, 0.25, 0.2, 0.125, 0.5, 0.0625]
        rows = [row_with_p('123456', p_values), row('654321', uniform_probs())]
        expected = (sum(-math.log2(p) for p in p_values) + 6 * LOG2_10) / (2 * 6)
        self.assertAlmostEqual(cal.log_loss_bits(rows), expected, delta=1e-12)

    def test_zero_probability_is_floored_like_repo(self):
        self.assertEqual(cal.PROB_FLOOR, 1e-12)
        table = uniform_probs()
        table[0][1] = 0.0  # actual[0] == '1'
        table[0][0] += 0.1
        rows = [row('123456', table)]
        expected = (-math.log2(1e-12) + 5 * LOG2_10) / 6
        self.assertAlmostEqual(cal.log_loss_bits(rows), expected, delta=1e-12)

    def test_nats_parity_with_repo_comparison_units(self):
        rows = [row_with_p('123456', [0.5, 0.25, 0.2, 0.125, 0.5, 0.0625]), row('654321', uniform_probs())]
        nats = 0.0
        for item in rows:
            for pos, ch in enumerate(item['actual']):
                nats += -math.log(max(item['probs'][pos][int(ch)], 1e-12))
        nats /= len(rows) * 6
        self.assertAlmostEqual(cal.log_loss_bits(rows) * math.log(2), nats, delta=1e-12)

    def test_rejects_empty_and_invalid(self):
        with self.assertRaises(ValueError):
            cal.log_loss_bits([])
        with self.assertRaises(ValueError):
            cal.log_loss_bits([{'probs': uniform_probs(), 'actual': '12345'}])


class BrierTest(unittest.TestCase):
    def test_uniform_rows_equal_5_4(self):
        rows = [row('123456', uniform_probs()), row('654321', uniform_probs())]
        self.assertAlmostEqual(cal.brier(rows), 5.4, delta=1e-9)
        self.assertAlmostEqual(cal.brier(rows), BRIER_UNIFORM, delta=1e-12)
        self.assertAlmostEqual(BRIER_UNIFORM, 5.4, delta=1e-12)

    def test_perfect_one_hot_row_is_zero(self):
        rows = [row('123456', one_hot_probs('123456'))]
        self.assertAlmostEqual(cal.brier(rows), 0.0, delta=1e-12)

    def test_mixed_rows_match_manual_formula(self):
        rows = [
            row('123456', skewed_probs()),
            row_with_p('654321', [0.5, 0.25, 0.2, 0.125, 0.5, 0.0625]),
        ]
        expected = 0.0
        for item in rows:
            for pos, ch in enumerate(item['actual']):
                want = int(ch)
                for digit, p in enumerate(item['probs'][pos]):
                    expected += (p - (1.0 if digit == want else 0.0)) ** 2
        expected /= len(rows)
        self.assertAlmostEqual(cal.brier(rows), expected, delta=1e-12)

    def test_rejects_empty_and_invalid(self):
        with self.assertRaises(ValueError):
            cal.brier([])
        with self.assertRaises(ValueError):
            cal.brier([{'probs': uniform_probs(), 'actual': '12345x'}])


class ReliabilityBinsTest(unittest.TestCase):
    def test_uniform_rows_give_one_bin_at_tenth(self):
        rows = [row('123456', uniform_probs()), row('654321', uniform_probs())]
        bins = cal.reliability_bins(rows)
        self.assertEqual(len(bins), 1)
        b = bins[0]
        self.assertAlmostEqual(b['lo'], 0.1, delta=1e-12)
        self.assertAlmostEqual(b['hi'], 0.2, delta=1e-12)
        self.assertEqual(b['n'], 2 * 6 * 10)
        self.assertAlmostEqual(b['mean_p'], 0.1, delta=1e-12)
        self.assertAlmostEqual(b['mean_y'], 0.1, delta=1e-12)
        self.assertAlmostEqual(b['gap'], 0.0, delta=1e-12)

    def test_perfect_rows_land_in_first_and_last_bins(self):
        rows = [row('123456', one_hot_probs('123456'))]
        bins = cal.reliability_bins(rows)
        self.assertEqual([(b['lo'], b['hi'], b['n']) for b in bins],
                         [(0.0, 0.1, 54), (0.9, 1.0, 6)])
        self.assertEqual(bins[0]['mean_p'], 0.0)
        self.assertEqual(bins[0]['mean_y'], 0.0)
        self.assertEqual(bins[0]['gap'], 0.0)
        self.assertEqual(bins[1]['mean_p'], 1.0)
        self.assertEqual(bins[1]['mean_y'], 1.0)
        self.assertEqual(bins[1]['gap'], 0.0)

    def test_mixed_fixture_sums_cells_and_matches_manual_histogram(self):
        rows = [
            row('123456', one_hot_probs('123456')),
            row('654321', uniform_probs()),
            row('012345', skewed_probs()),
        ]
        bins = cal.reliability_bins(rows)
        self.assertEqual(sum(b['n'] for b in bins), len(rows) * cal.POSITIONS * cal.DIGITS)
        expected = {}
        for item in rows:
            for pos, ch in enumerate(item['actual']):
                want = int(ch)
                for digit, p in enumerate(item['probs'][pos]):
                    k = min(9, int(p * 10 + 1e-12))
                    cell = expected.setdefault(k, [0, 0.0, 0.0])
                    cell[0] += 1
                    cell[1] += p
                    cell[2] += 1.0 if digit == want else 0.0
        self.assertEqual([int(round(b['lo'] * 10)) for b in bins], sorted(expected))
        for b in bins:
            k = int(round(b['lo'] * 10))
            n, total_p, total_y = expected[k]
            self.assertEqual(b['n'], n)
            self.assertAlmostEqual(b['lo'], k / 10, delta=1e-12)
            self.assertAlmostEqual(b['hi'], (k + 1) / 10, delta=1e-12)
            self.assertAlmostEqual(b['mean_p'], total_p / n, delta=1e-12)
            self.assertAlmostEqual(b['mean_y'], total_y / n, delta=1e-12)
            self.assertAlmostEqual(b['gap'], total_y / n - total_p / n, delta=1e-12)
            self.assertGreaterEqual(b['mean_p'], b['lo'])
            self.assertLessEqual(b['mean_p'], b['hi'])
            self.assertGreaterEqual(b['mean_y'], 0.0)
            self.assertLessEqual(b['mean_y'], 1.0)

    def test_bins_are_ascending_non_empty_and_equal_width(self):
        rows = [row('123456', skewed_probs()), row('654321', uniform_probs())]
        bins = cal.reliability_bins(rows, n_bins=5)
        for left, right in zip(bins, bins[1:]):
            self.assertLess(left['lo'], right['lo'])
        for b in bins:
            self.assertGreater(b['n'], 0)
            self.assertAlmostEqual(b['hi'] - b['lo'], 0.2, delta=1e-12)

    def test_boundary_probability_belongs_to_upper_bin(self):
        rows = [row_with_p('123456', [0.3] * 6)]
        bins = cal.reliability_bins(rows)
        b = next(item for item in bins if abs(item['lo'] - 0.3) < 1e-12)
        self.assertEqual(b['n'], 6)
        self.assertAlmostEqual(b['mean_p'], 0.3, delta=1e-12)
        self.assertEqual(b['mean_y'], 1.0)
        self.assertAlmostEqual(b['gap'], 0.7, delta=1e-12)

    def test_empty_rows_and_single_bin(self):
        self.assertEqual(cal.reliability_bins([], 10), [])
        whole = cal.reliability_bins([row('123456', uniform_probs())], n_bins=1)
        self.assertEqual(len(whole), 1)
        self.assertEqual((whole[0]['lo'], whole[0]['hi'], whole[0]['n']), (0.0, 1.0, 60))
        self.assertAlmostEqual(whole[0]['mean_p'], 0.1, delta=1e-12)

    def test_rejects_bad_n_bins(self):
        rows = [row('123456', uniform_probs())]
        for bad in (0, -1, 2.5, 10.0, '10', None, True):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    cal.reliability_bins(rows, bad)

    def test_rejects_invalid_rows(self):
        with self.assertRaises(ValueError):
            cal.reliability_bins([{'probs': uniform_probs(), 'actual': '12345'}])


class DirichletAlphaTest(unittest.TestCase):
    def test_equal_counts_return_ceiling(self):
        for counts in ([10] * 10, [0] * 10, [5] * 10, [0] * 60):
            with self.subTest(counts=counts[:10]):
                self.assertEqual(cal.dirichlet_alpha(counts), 1e4)

    def test_moderate_skew_matches_method_of_moments(self):
        counts = [4, 1, 1, 1, 1, 1, 1, 1, 1, 1]
        expected = alpha_formula(counts)
        self.assertTrue(cal.ALPHA_MIN < expected < cal.ALPHA_MAX)
        self.assertAlmostEqual(cal.dirichlet_alpha(counts), expected, delta=1e-9)

    def test_strong_skew_clamps_to_floor(self):
        counts = [91] + [1] * 9
        self.assertLess(alpha_formula(counts), cal.ALPHA_MIN)
        self.assertEqual(cal.dirichlet_alpha(counts), 1e-3)

    def test_tiny_variance_clamps_to_ceiling(self):
        counts = [1000001] + [1000000] * 9
        self.assertGreater(alpha_formula(counts), cal.ALPHA_MAX)
        self.assertEqual(cal.dirichlet_alpha(counts), 1e4)

    def test_flattened_counts_use_length_as_categories(self):
        counts = [3] * 20 + [1] * 40
        expected = alpha_formula(counts)
        self.assertTrue(cal.ALPHA_MIN < expected < cal.ALPHA_MAX)
        self.assertAlmostEqual(cal.dirichlet_alpha(counts), expected, delta=1e-9)
        self.assertEqual(cal.dirichlet_alpha(tuple(counts)), cal.dirichlet_alpha(counts))

    def test_rejects_bad_counts(self):
        cases = ([], 'abc', [-1] * 10, ['a'] * 10, [None] * 10,
                 [float('nan')] * 10, [float('inf')] * 10, [True] * 10, None)
        for bad in cases:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    cal.dirichlet_alpha(bad)


class StackTest(unittest.TestCase):
    def assertTableAlmostEqual(self, left, right, delta=1e-12):
        self.assertEqual(len(left), 6)
        self.assertEqual(len(right), 6)
        for lrow, rrow in zip(left, right):
            self.assertEqual(len(lrow), 10)
            self.assertEqual(len(rrow), 10)
            for a, b in zip(lrow, rrow):
                self.assertAlmostEqual(a, b, delta=delta)

    def test_half_half_equals_elementwise_mean(self):
        t1, t2 = uniform_probs(), skewed_probs()
        stacked = cal.stack([t1, t2], [0.5, 0.05 * 10])
        expected = [[(t1[p][d] + t2[p][d]) / 2.0 for d in range(10)] for p in range(6)]
        self.assertTableAlmostEqual(stacked, expected)
        for pos, prow in enumerate(stacked):
            self.assertIsInstance(prow, list)
            self.assertAlmostEqual(sum(prow), 1.0, delta=1e-12)
            self.assertTrue(all(isinstance(value, float) for value in prow))

    def test_weights_are_normalised(self):
        t1, t2 = uniform_probs(), skewed_probs()
        base = cal.stack([t1, t2], [0.5, 0.5])
        for weights in ([2, 2], (1, 1), (0.25, 0.25), {0: 1, 1: 1}, {'0': 2, '1': 2}, {'0': 0.5, '1': 0.5}):
            with self.subTest(weights=weights):
                self.assertTableAlmostEqual(cal.stack([t1, t2], weights), base)

    def test_three_tables_weighted_average(self):
        t1, t2, t3 = uniform_probs(), skewed_probs(), one_hot_probs('123456')
        stacked = cal.stack([t1, t2, t3], [1, 2, 1])
        expected = [[(t1[p][d] + 2 * t2[p][d] + t3[p][d]) / 4.0 for d in range(10)] for p in range(6)]
        self.assertTableAlmostEqual(stacked, expected)
        self.assertTableAlmostEqual(cal.stack([t1, t2, t3], {0: 1, 1: 2, 2: 1}), stacked)

    def test_zero_weight_and_omitted_dict_index(self):
        t1, t2 = uniform_probs(), skewed_probs()
        self.assertTableAlmostEqual(cal.stack([t1, t2], [1, 0]), t1)
        self.assertTableAlmostEqual(cal.stack([t1, t2], {0: 3}), t1)
        self.assertTableAlmostEqual(cal.stack([t1, t2], {1: 3}), t2)

    def test_rejects_bad_weights(self):
        t1, t2 = uniform_probs(), skewed_probs()
        cases = [
            [1],
            [1, 2, 3],
            [],
            [0, 0],
            [-1, 1],
            [float('nan'), 1],
            [float('inf'), 1],
            [True, 1],
            {0: -1, 1: 2},
            {0: 0},
            {0: 1, 2: 1},
            {0: 1, '0': 1},
            {0: 1, 'x': 1},
            {0: 1, True: 1},
            None,
            'ab',
            3,
        ]
        for weights in cases:
            with self.subTest(weights=weights):
                with self.assertRaises(ValueError):
                    cal.stack([t1, t2], weights)

    def test_rejects_bad_tables(self):
        t1 = uniform_probs()
        cases = [
            [t1],
            [],
            [t1, [[0.1] * 10] * 5],
            [t1, [[0.1] * 9 for _ in range(6)]],
            [t1, [[0.2] * 10 for _ in range(6)]],
            [t1, [[-0.1] + [0.1] * 9 for _ in range(6)]],
            [t1, 'not a table'],
            [t1, None],
        ]
        for tables in cases:
            weights = [1] * max(1, len(tables))
            with self.subTest(tables=tables):
                with self.assertRaises(ValueError):
                    cal.stack(tables, weights)


class WeightAuditTest(unittest.TestCase):
    def test_symmetric_weights_give_equal_share_and_one_bit(self):
        rows = [
            {'weights': {'a': 0.5, 'b': 0.5}},
            {'weights': {'b': 0.5, 'a': 0.5}},
        ]
        out = cal.weight_audit(rows)
        self.assertEqual(out['rows'], 2)
        self.assertEqual(sorted(out['mean_weights']), ['a', 'b'])
        self.assertAlmostEqual(out['mean_weights']['a'], 0.5, delta=1e-12)
        self.assertAlmostEqual(out['mean_weights']['b'], 0.5, delta=1e-12)
        self.assertAlmostEqual(out['share']['a'], 0.5, delta=1e-12)
        self.assertAlmostEqual(out['share']['b'], 0.5, delta=1e-12)
        self.assertEqual(out['top'], 'a')  # tie -> lexicographically smallest
        self.assertAlmostEqual(out['entropy_bits'], 1.0, delta=1e-12)

    def test_asymmetric_rows_and_frozen_payload_extras(self):
        rows = [
            {'protocol': 'llm-god-v10', 'target_date': '2027-01-01', 'weights': {'a': 0.8, 'b': 0.2}},
            {'protocol': 'llm-god-v10', 'target_date': '2027-01-16', 'weights': {'b': 0.4, 'a': 0.6}},
        ]
        out = cal.weight_audit(rows)
        self.assertEqual(out['rows'], 2)
        self.assertAlmostEqual(out['mean_weights']['a'], 0.7, delta=1e-12)
        self.assertAlmostEqual(out['mean_weights']['b'], 0.3, delta=1e-12)
        self.assertAlmostEqual(out['share']['a'], 0.7, delta=1e-12)
        self.assertEqual(out['top'], 'a')
        expected = -(0.7 * math.log2(0.7) + 0.3 * math.log2(0.3))
        self.assertAlmostEqual(out['entropy_bits'], expected, delta=1e-12)
        self.assertAlmostEqual(sum(out['share'].values()), 1.0, delta=1e-12)

    def test_share_normalises_unnormalised_mean_weights(self):
        out = cal.weight_audit([{'weights': {'a': 2.0, 'b': 1.0, 'c': 1.0}}])
        self.assertAlmostEqual(out['mean_weights']['a'], 2.0, delta=1e-12)
        self.assertAlmostEqual(out['share']['a'], 0.5, delta=1e-12)
        self.assertAlmostEqual(out['share']['b'], 0.25, delta=1e-12)
        self.assertAlmostEqual(out['share']['c'], 0.25, delta=1e-12)
        self.assertEqual(out['top'], 'a')
        expected = -(0.5 * math.log2(0.5) + 2 * 0.25 * math.log2(0.25))
        self.assertAlmostEqual(expected, 1.5, delta=1e-12)
        self.assertAlmostEqual(out['entropy_bits'], expected, delta=1e-12)

    def test_missing_source_counts_as_zero(self):
        rows = [{'weights': {'a': 1.0}}, {'weights': {'a': 0.5, 'b': 0.5}}]
        out = cal.weight_audit(rows)
        self.assertAlmostEqual(out['mean_weights']['a'], 0.75, delta=1e-12)
        self.assertAlmostEqual(out['mean_weights']['b'], 0.25, delta=1e-12)
        self.assertAlmostEqual(out['share']['b'], 0.25, delta=1e-12)
        self.assertEqual(out['top'], 'a')

    def test_tie_top_is_lexicographically_smallest(self):
        out = cal.weight_audit([{'weights': {'b': 1.0, 'a': 1.0, 'c': 0.5}}])
        self.assertEqual(out['top'], 'a')
        out = cal.weight_audit([{'weights': {'v3': 0.5, 'v2': 0.5}}])
        self.assertEqual(out['top'], 'v2')

    def test_single_source_has_zero_entropy(self):
        out = cal.weight_audit([{'weights': {'only': 1.0}}])
        self.assertEqual(out['share'], {'only': 1.0})
        self.assertEqual(out['entropy_bits'], 0.0)
        self.assertEqual(out['top'], 'only')

    def test_empty_rows(self):
        self.assertEqual(cal.weight_audit([]), {
            'rows': 0, 'mean_weights': {}, 'share': {}, 'top': None, 'entropy_bits': 0.0,
        })

    def test_rejects_bad_rows(self):
        cases = [
            'nope',
            3,
            None,
            [None],
            [{}],
            [{'weights': {}}],
            [{'weights': 'x'}],
            [{'weights': {'a': -1}}],
            [{'weights': {'a': 0.0}}],
            [{'weights': {1: 0.5}}],
            [{'weights': {'': 0.5}}],
            [{'weights': {'a': float('nan')}}],
            [{'weights': {'a': float('inf')}}],
            [{'weights': {'a': True}}],
            [{'weights': {'a': '1'}}],
            [{'weights': {'a': 1.0}}, {'weights': {}}],
        ]
        for bad in cases:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    cal.weight_audit(bad)


class SurfaceTest(unittest.TestCase):
    def test_public_functions_exist(self):
        for name in ('validate_rows', 'log_loss_bits', 'brier', 'reliability_bins',
                     'dirichlet_alpha', 'stack', 'weight_audit'):
            with self.subTest(name=name):
                self.assertIn(name, cal.__all__)
                self.assertTrue(callable(getattr(cal, name)))
        self.assertEqual((cal.POSITIONS, cal.DIGITS), (6, 10))
        self.assertEqual(cal.TOLERANCE, 1e-6)
        self.assertEqual(cal.PROB_FLOOR, 1e-12)


class RepoPayloadParityTest(unittest.TestCase):
    def test_v10_laplace_probs_pass_validation_and_score_finite(self):
        import llm_god_v10 as v10
        tickets = ['123456', '234567', '345678', '456789', '567890']
        probs = v10._laplace(tickets).tolist()
        payload = {'protocol': 'llm-god-v10', 'probs': probs, 'actual': '123456'}
        rows = cal.validate_rows([payload])
        self.assertIs(rows[0], payload)
        # The actual ticket is in the Laplace training set, so the loss must beat uniform.
        self.assertLess(cal.log_loss_bits(rows), LOG2_10)
        self.assertGreater(cal.log_loss_bits(rows), 0.0)
        self.assertLess(cal.brier(rows), 5.4)
        bins = cal.reliability_bins(rows)
        self.assertEqual(sum(b['n'] for b in bins), 60)
        out = cal.stack([probs, uniform_probs()], [0.5, 0.5])
        self.assertEqual(len(out), 6)
        self.assertEqual(sum(b['n'] for b in cal.reliability_bins([{'probs': out, 'actual': '123456'}])), 60)


if __name__ == '__main__':
    unittest.main(verbosity=2)
