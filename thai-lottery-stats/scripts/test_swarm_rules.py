"""Synthetic tests for the selection-rule registry (`swarm_rules`). No network, no DB."""
import math
import unittest

import numpy as np

import llm_god_v10
import llm_god_v5
import swarm_rules
import swarm_select

UNIFORM = np.full((6, 10), 0.1)


def peaked():
    """Peaked 6x10 probs: col 0 favours 7, col 3 favours 2, col 5 favours 9."""
    p = np.full((6, 10), 0.05)
    p[0, 7] += 0.5
    p[0, 3] += 0.2
    p[3, 2] += 0.4
    p[5, 9] += 0.3
    return p / p.sum(1, keepdims=True)


def top_digits(p, col, n):
    """Per-column digits by (probability desc, digit asc)."""
    return sorted(range(10), key=lambda d: (-float(p[col][d]), d))[:n]


class RulesTupleTest(unittest.TestCase):
    def test_rules_registry_exact(self):
        self.assertEqual(
            swarm_rules.RULES,
            ('spread-v1', 'argmax-v1', 'marginal-latin', 'spread-k'),
        )


class SpreadKTest(unittest.TestCase):
    def test_k5_equals_llm_god_spread_uniform(self):
        for seed in (0, 42, 2 ** 40):
            with self.subTest(seed=seed):
                self.assertEqual(
                    swarm_rules.spread_k(UNIFORM, seed, 5),
                    list(llm_god_v10.spread(UNIFORM, seed)),
                )

    def test_k5_equals_llm_god_spread_peaked(self):
        p = peaked()
        for seed in (0, 7, 999, 2 ** 33 + 5):
            with self.subTest(seed=seed):
                self.assertEqual(
                    swarm_rules.spread_k(p, seed, 5),
                    list(llm_god_v10.spread(p, seed)),
                )

    def test_k3_returns_three_distinct_tickets(self):
        numbers = swarm_rules.spread_k(UNIFORM, 11, 3)
        self.assertEqual(len(numbers), 3)
        self.assertEqual(len(set(numbers)), 3)
        for n in numbers:
            self.assertRegex(n, r'^[0-9]{6}$')

    def test_greedy_prefix_property(self):
        # stopping earlier must not change which tickets the greedy walk already took
        for seed in (0, 3, 21):
            full = swarm_rules.spread_k(UNIFORM, seed, 5)
            self.assertEqual(swarm_rules.spread_k(UNIFORM, seed, 1), full[:1])
            self.assertEqual(swarm_rules.spread_k(UNIFORM, seed, 3), full[:3])
            self.assertEqual(swarm_rules.spread_k(UNIFORM, seed, 4), full[:4])

    def test_k10_covers_all_ten_digits_per_column(self):
        numbers = swarm_rules.spread_k(UNIFORM, 5, 10)
        self.assertEqual(len(numbers), 10)
        self.assertEqual(len(set(numbers)), 10)
        for col in range(6):
            self.assertEqual({int(n[col]) for n in numbers}, set(range(10)))

    def test_k6_first_five_match_spread_v1(self):
        numbers = swarm_rules.spread_k(peaked(), 8, 6)
        self.assertEqual(numbers[:5], list(llm_god_v10.spread(peaked(), 8)))

    def test_deterministic_from_probs_and_seed(self):
        p = peaked()
        self.assertEqual(swarm_rules.spread_k(p, 123, 4), swarm_rules.spread_k(p, 123, 4))
        self.assertNotEqual(swarm_rules.spread_k(UNIFORM, 0, 5), swarm_rules.spread_k(UNIFORM, 1, 5))

    def test_rejects_bad_k(self):
        for k in (0, 11, -1, 1.5, 2.0, '3', None, True):
            with self.subTest(k=k):
                with self.assertRaises(ValueError) as ctx:
                    swarm_rules.spread_k(UNIFORM, 0, k)
                self.assertEqual(str(ctx.exception), 'k must be an integer in 1..10')

    def test_rejects_bad_probs(self):
        cases = [
            np.full((5, 10), 0.1),
            np.full((6, 9), 0.1),
            np.full((6, 10), 0.11),
            np.zeros((6, 10)),
        ]
        for p in cases:
            with self.subTest(shape=p.shape):
                with self.assertRaises(ValueError) as ctx:
                    swarm_rules.spread_k(p, 0, 5)
                self.assertEqual(str(ctx.exception), 'invalid digit probabilities')


class SelectRuleTest(unittest.TestCase):
    def test_every_rule_returns_five_valid_tickets(self):
        for p in (UNIFORM, peaked()):
            for rule in swarm_rules.RULES:
                with self.subTest(rule=rule, peaked=p is not UNIFORM):
                    numbers = swarm_rules.select_rule(rule, p, 17)
                    self.assertEqual(swarm_select.validate_numbers(numbers), numbers)
                    self.assertEqual(len(numbers), 5)
                    self.assertEqual(numbers, swarm_rules.select_rule(rule, p, 17))

    def test_spread_v1_delegates_to_spread_or_spread_k(self):
        p = peaked()
        self.assertEqual(
            swarm_rules.select_rule('spread-v1', p, 4),
            list(llm_god_v10.spread(p, 4)),
        )
        self.assertEqual(
            swarm_rules.select_rule('spread-v1', p, 4, 3),
            swarm_rules.spread_k(p, 4, 3),
        )
        self.assertEqual(
            swarm_rules.select_rule('spread-v1', p, 4, 7),
            swarm_rules.spread_k(p, 4, 7),
        )

    def test_spread_k_rule_matches_spread_v1_at_five(self):
        p = peaked()
        self.assertEqual(
            swarm_rules.select_rule('spread-k', p, 6),
            swarm_rules.select_rule('spread-v1', p, 6),
        )
        self.assertEqual(
            swarm_rules.select_rule('spread-k', p, 6, 3),
            swarm_rules.spread_k(p, 6, 3),
        )

    def test_argmax_v1_matches_llm_god_replay_at_five(self):
        for p in (UNIFORM, peaked()):
            for seed in (0, 123456):
                with self.subTest(peaked=p is not UNIFORM, seed=seed):
                    self.assertEqual(
                        swarm_rules.select_rule('argmax-v1', p, seed),
                        list(llm_god_v10._replay(p, seed, 'argmax-v1')),
                    )
                    self.assertEqual(
                        swarm_rules.select_rule('argmax-v1', p, seed),
                        list(llm_god_v5.search(p, seed)),
                    )

    def test_argmax_v1_takes_top_k_with_seeded_tiebreak(self):
        p = peaked()
        numbers = swarm_rules.select_rule('argmax-v1', p, 5, 3)
        self.assertEqual(len(numbers), 3)
        self.assertEqual(len(set(numbers)), 3)
        # verify the emitted tickets are the first k of the seeded product-score ranking
        rank = swarm_rules._ranking(p, 5)
        self.assertEqual(numbers, [f'{int(i):06d}' for i in rank[:3]])
        # the first argmax ticket attains the maximum product score of all 1e6 tickets
        s = np.array([1.0])
        for col in p:
            s = np.multiply.outer(s, col).ravel()
        first_score = math.prod(float(p[col][int(c)]) for col, c in enumerate(numbers[0]))
        self.assertAlmostEqual(first_score, float(s.max()), delta=1e-15)
        # argmax set allows digit reuse: with uniform probs it is just the seeded first k
        uniform_argmax = swarm_rules.select_rule('argmax-v1', UNIFORM, 2, 5)
        self.assertEqual(len(set(uniform_argmax)), 5)

    def test_marginal_latin_uniform_expected_rows(self):
        # all digits tie at 0.1 -> top-5 per column = 0,1,2,3,4
        expected = [
            '012340', '123401', '234012', '340123', '401234',
        ]
        self.assertEqual(swarm_rules.select_rule('marginal-latin', UNIFORM, 0), expected)
        for col in range(6):
            self.assertEqual(
                {int(n[col]) for n in expected}, {0, 1, 2, 3, 4}
            )

    def test_marginal_latin_peaked_uses_top_five_by_marginal(self):
        p = peaked()
        numbers = swarm_rules.select_rule('marginal-latin', p, 9)
        self.assertEqual(len(numbers), 5)
        self.assertEqual(len(set(numbers)), 5)
        tops = [top_digits(p, col, 5) for col in range(6)]
        for col in range(6):
            self.assertEqual({int(n[col]) for n in numbers}, set(tops[col]))
        for i, ticket in enumerate(numbers):
            for col in range(6):
                self.assertEqual(int(ticket[col]), tops[col][(i + col) % 5])
        # column 0 favours digit 7 strongly -> row 0 begins with 7
        self.assertEqual(numbers[0][0], '7')

    def test_marginal_latin_k3_slices_first_three_rows(self):
        p = peaked()
        five = swarm_rules.select_rule('marginal-latin', p, 0, 5)
        three = swarm_rules.select_rule('marginal-latin', p, 0, 3)
        self.assertEqual(three, five[:3])
        self.assertEqual(len(three), 3)

    def test_marginal_latin_k10_is_full_latin(self):
        p = peaked()
        numbers = swarm_rules.select_rule('marginal-latin', p, 0, 10)
        self.assertEqual(len(numbers), 10)
        self.assertEqual(len(set(numbers)), 10)
        for col in range(6):
            self.assertEqual({int(n[col]) for n in numbers}, set(range(10)))

    def test_unknown_rule_raises(self):
        for rule in ('nope', '', None, 'spread', 'SPREAD-V1'):
            with self.subTest(rule=rule):
                with self.assertRaises(ValueError) as ctx:
                    swarm_rules.select_rule(rule, UNIFORM, 0)
                self.assertEqual(str(ctx.exception), 'unknown selection rule: ' + str(rule))

    def test_invalid_probs_raise_for_every_rule(self):
        bad = np.full((6, 10), 0.1)
        bad[0, 0] = 0.0
        bad[0, 1] = 0.2
        for rule in swarm_rules.RULES:
            with self.subTest(rule=rule):
                with self.assertRaises(ValueError) as ctx:
                    swarm_rules.select_rule(rule, bad, 0)
                self.assertEqual(str(ctx.exception), 'invalid digit probabilities')

    def test_bad_k_raises_for_every_rule(self):
        for rule in swarm_rules.RULES:
            with self.subTest(rule=rule):
                with self.assertRaises(ValueError):
                    swarm_rules.select_rule(rule, UNIFORM, 0, 0)
                with self.assertRaises(ValueError):
                    swarm_rules.select_rule(rule, UNIFORM, 0, 11)


class ScoreTest(unittest.TestCase):
    def test_uniform_five_tickets_score(self):
        tickets = ['012345', '123456', '234567', '345678', '456789']
        self.assertAlmostEqual(swarm_rules.score(UNIFORM, tickets), 5e-6, delta=1e-15)
        self.assertAlmostEqual(swarm_rules.score(UNIFORM, tickets[:1]), 1e-6, delta=1e-15)

    def test_single_ticket_matches_math_prod(self):
        p = peaked()
        ticket = '702123'
        expected = math.prod(float(p[col][int(c)]) for col, c in enumerate(ticket))
        self.assertAlmostEqual(swarm_rules.score(p, [ticket]), expected, delta=1e-18)

    def test_empty_tickets_zero(self):
        self.assertEqual(swarm_rules.score(UNIFORM, []), 0.0)

    def test_rejects_bad_tickets(self):
        for ticket in ('12345', '1234567', 'abcdef', '123 56', 123456, None):
            with self.subTest(ticket=ticket):
                with self.assertRaises(ValueError) as ctx:
                    swarm_rules.score(UNIFORM, [ticket])
                self.assertEqual(str(ctx.exception), 'tickets must be 6-digit strings')

    def test_rejects_bad_probs(self):
        with self.assertRaises(ValueError):
            swarm_rules.score(np.full((6, 10), 0.05), ['123456'])


class CompareRulesTest(unittest.TestCase):
    def test_shape_and_fields_for_all_rules(self):
        for p in (UNIFORM, peaked()):
            with self.subTest(peaked=p is not UNIFORM):
                result = swarm_rules.compare_rules(p, 31)
                self.assertEqual(set(result), set(swarm_rules.RULES))
                for rule in swarm_rules.RULES:
                    row = result[rule]
                    with self.subTest(rule=rule):
                        self.assertEqual(swarm_select.validate_numbers(row['numbers']), row['numbers'])
                        self.assertIsInstance(row['score_sum'], float)
                        self.assertGreater(row['score_sum'], 0.0)
                        self.assertEqual(len(row['digit_coverage']), 6)
                        self.assertTrue(all(1 <= c <= 5 for c in row['digit_coverage']))
                        self.assertIsInstance(row['digit_mass'], float)
                        self.assertTrue(0.0 < row['digit_mass'] <= 1.0 + 1e-12)

    def test_deterministic(self):
        p = peaked()
        self.assertEqual(swarm_rules.compare_rules(p, 77), swarm_rules.compare_rules(p, 77))

    def test_uniform_values(self):
        result = swarm_rules.compare_rules(UNIFORM, 0)
        spread = result['spread-v1']
        self.assertEqual(spread['numbers'], list(llm_god_v10.spread(UNIFORM, 0)))
        self.assertEqual(spread['numbers'], result['spread-k']['numbers'])
        self.assertEqual(spread['digit_coverage'], [5] * 6)
        self.assertAlmostEqual(spread['digit_mass'], 0.5, delta=1e-12)
        self.assertAlmostEqual(spread['score_sum'], 5e-6, delta=1e-15)
        latin = result['marginal-latin']
        self.assertEqual(latin['digit_coverage'], [5] * 6)
        self.assertAlmostEqual(latin['digit_mass'], 0.5, delta=1e-12)
        self.assertAlmostEqual(latin['score_sum'], 5e-6, delta=1e-15)

    def test_argmax_score_sum_beats_spread(self):
        for p in (UNIFORM, peaked()):
            for seed in (0, 88):
                with self.subTest(peaked=p is not UNIFORM, seed=seed):
                    result = swarm_rules.compare_rules(p, seed)
                    self.assertGreaterEqual(
                        result['argmax-v1']['score_sum'] + 1e-15,
                        result['spread-v1']['score_sum'],
                    )

    def test_marginal_latin_maximises_covered_mass(self):
        p = peaked()
        result = swarm_rules.compare_rules(p, 5)
        self.assertEqual(result['marginal-latin']['digit_coverage'], [5] * 6)
        self.assertEqual(result['spread-v1']['digit_coverage'], [5] * 6)
        self.assertGreaterEqual(
            result['marginal-latin']['digit_mass'] + 1e-12,
            result['spread-v1']['digit_mass'],
        )
        # marginal-latin covers exactly the top-5 mass in each column
        oracle = sum(sum(float(p[col][d]) for d in top_digits(p, col, 5)) for col in range(6)) / 6.0
        self.assertAlmostEqual(result['marginal-latin']['digit_mass'], oracle, delta=1e-12)


if __name__ == '__main__':
    unittest.main(verbosity=2)
