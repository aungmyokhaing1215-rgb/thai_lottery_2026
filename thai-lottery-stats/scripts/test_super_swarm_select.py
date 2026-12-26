"""Synthetic tests for the Super Swarm selection gate (`swarm_select`). No network, no DB."""
import hashlib
import unittest

import numpy as np

import llm_god_v10
import swarm_select

VALID = ['123456', '234567', '345678', '456789', '567890']
UNIFORM = np.full((6, 10), 0.1)
ERROR = 'numbers must be five distinct 6-digit strings'


class ValidateNumbersTest(unittest.TestCase):
    def test_accepts_five_distinct_six_digit_strings(self):
        self.assertEqual(swarm_select.validate_numbers(VALID), VALID)
        self.assertEqual(swarm_select.validate_numbers(tuple(VALID)), VALID)
        self.assertIsInstance(swarm_select.validate_numbers(VALID), list)

    def test_allows_leading_zeros(self):
        numbers = ['012345', '023456', '034567', '045678', '056789']
        self.assertEqual(swarm_select.validate_numbers(numbers), numbers)

    def test_rejects_bad_shapes(self):
        cases = [
            None, 123456, '123456', '12345', '', [],
            VALID[:4], VALID + ['678901'],
            ['12345', '234567', '345678', '456789', '567890'],
            ['1234567', '234567', '345678', '456789', '567890'],
            ['abcdef', '234567', '345678', '456789', '567890'],
            ['123 56', '234567', '345678', '456789', '567890'],
            [123456, '234567', '345678', '456789', '567890'],
            [None, '234567', '345678', '456789', '567890'],
            VALID[:4] + [VALID[0]],
        ]
        for case in cases:
            with self.subTest(case=case):
                with self.assertRaises(ValueError) as ctx:
                    swarm_select.validate_numbers(case)
                self.assertEqual(str(ctx.exception), ERROR)


class FallbackConstantsTest(unittest.TestCase):
    def test_fallback_rationale_exact_text(self):
        self.assertEqual(swarm_select.FALLBACK_RATIONALe, 'ยังไม่มีสูตรผ่านเกณฑ์ — ชุดสุ่มควบคุม')

    def test_fallback_seed_formula_and_literal(self):
        expected = int(hashlib.sha256(b'super-swarm-fallback:2027-01-02').hexdigest()[:12], 16)
        self.assertEqual(swarm_select.fallback_seed('2027-01-02'), expected)
        self.assertEqual(swarm_select.fallback_seed('2027-01-02'), 127001129566658)
        self.assertNotEqual(swarm_select.fallback_seed('2027-01-02'),
                            swarm_select.fallback_seed('2027-01-16'))


class SelectGateTest(unittest.TestCase):
    def _select(self, target='2027-01-02', **overrides):
        kwargs = dict(
            walkforward={'draw_hits': 1, 'draws': 5},
            negative_control={'verdict': 'controls_do_not_show_signal'},
            control_mean_draw_hits=None,
            probs=UNIFORM,
            seed=424242,
        )
        kwargs.update(overrides)
        return swarm_select.select(target, **kwargs)

    def test_gate_passes_with_crafted_reports(self):
        result = self._select()
        self.assertEqual(set(result), {'numbers', 'source', 'rationale', 'gate_pass'})
        self.assertTrue(result['gate_pass'])
        self.assertEqual(result['source'], 'signal')
        self.assertEqual(result['rationale'], 'gate passed — สัญญาณผ่านเกณฑ์')
        self.assertEqual(len(result['numbers']), 5)
        self.assertEqual(swarm_select.validate_numbers(result['numbers']), result['numbers'])
        self.assertEqual(result['numbers'], llm_god_v10.spread(UNIFORM, 424242))

    def test_gate_fails_when_draw_hits_zero(self):
        result = self._select(walkforward={'draw_hits': 0, 'draws': 5})
        self.assertFalse(result['gate_pass'])
        self.assertEqual(result['source'], 'random_control')
        self.assertEqual(result['rationale'], swarm_select.FALLBACK_RATIONALe)

    def test_gate_fails_when_controls_support_superiority(self):
        result = self._select(negative_control={'verdict': 'cannot_support_superiority'})
        self.assertFalse(result['gate_pass'])
        self.assertEqual(result['source'], 'random_control')
        self.assertEqual(result['rationale'], swarm_select.FALLBACK_RATIONALe)

    def test_gate_fails_without_probs_or_seed(self):
        for overrides in ({'probs': None}, {'seed': None}, {'probs': None, 'seed': None}):
            with self.subTest(overrides=overrides):
                result = self._select(**overrides)
                self.assertFalse(result['gate_pass'])
                self.assertEqual(result['source'], 'random_control')
                self.assertEqual(result['rationale'], swarm_select.FALLBACK_RATIONALe)

    def test_gate_fails_without_walkforward(self):
        for overrides in ({'walkforward': None}, {'walkforward': {}},
                          {'walkforward': {'draws': 3}}):
            with self.subTest(overrides=overrides):
                result = self._select(**overrides)
                self.assertFalse(result['gate_pass'])
                self.assertEqual(result['source'], 'random_control')

    def test_gate_compares_against_control_mean(self):
        failing = self._select(control_mean_draw_hits=1.0)
        self.assertFalse(failing['gate_pass'])
        self.assertEqual(failing['source'], 'random_control')
        self.assertEqual(self._select(control_mean_draw_hits=1)['source'], 'random_control')
        passing = self._select(control_mean_draw_hits=0.25)
        self.assertTrue(passing['gate_pass'])
        self.assertEqual(passing['source'], 'signal')

    def test_missing_negative_control_does_not_block_the_gate(self):
        result = self._select(negative_control=None)
        self.assertTrue(result['gate_pass'])
        self.assertEqual(result['source'], 'signal')

    def test_signal_numbers_are_deterministic(self):
        first, second = self._select(), self._select()
        self.assertEqual(first['numbers'], second['numbers'])
        other = self._select(seed=424243)
        self.assertNotEqual(first['numbers'], other['numbers'])
        self.assertEqual(swarm_select.validate_numbers(other['numbers']), other['numbers'])

    def test_fallback_numbers_are_deterministic_per_target(self):
        first = self._select(walkforward={'draw_hits': 0})
        second = self._select(walkforward={'draw_hits': 0}, seed=999999, probs=np.full((6, 10), 0.1))
        self.assertEqual(first['numbers'], second['numbers'])
        self.assertEqual(first['numbers'],
                         llm_god_v10.spread(UNIFORM, swarm_select.fallback_seed('2027-01-02')))
        self.assertEqual(swarm_select.validate_numbers(first['numbers']), first['numbers'])
        other_target = self._select('2027-01-16', walkforward={'draw_hits': 0})
        self.assertNotEqual(first['numbers'], other_target['numbers'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
