"""Synthetic-only tests for swarm_sweep (v10 idea #9: 336-cell grid sweep + permutation null)
and for the additive `gap_position` kind in swarm_hypotheses.

No network, no LLM, no real data: all record fixtures are generated here, the only database
is a temp sqlite under tempfile.TemporaryDirectory(prefix='t15-').
"""
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import swarm_hypotheses as hyp
import swarm_store
import swarm_sweep as sweep


def make_records(count=30, seed=42):
    rng = random.Random(seed)
    return [f'{rng.randrange(1_000_000):06d}' for _ in range(count)]


# Column 0 repeats in two long runs ('0' x15 then '5' x15): a freq_position rule on
# position 0 with a short window can lock onto the run; a within-column permutation
# destroys the runs, so this world separates the observed max from its null.
def make_signal_records():
    rng = random.Random(7)
    others = [[str(rng.randrange(10)) for _ in range(30)] for _ in range(5)]
    col0 = ['0'] * 15 + ['5'] * 15
    return [col0[i] + ''.join(others[p][i] for p in range(5)) for i in range(30)]


CYCLE = [f'{d}' * 6 for d in range(10)]
# 10 rows so every digit is seen at position 0; the oldest one is '5' (age 9), not '0'.
GAP_REORDER = ['555555', '000000', '111111', '222222', '333333', '444444',
               '666666', '777777', '888888', '999999']
GAP_RECORDS = GAP_REORDER + ['555555']
GAP_UNSEEN = [f'{d}' * 6 for d in range(1, 9)]  # 0 and 9 never seen in the lookback


class ConstantsTests(unittest.TestCase):
    def test_windows_family_size(self):
        self.assertEqual(sweep.WINDOWS, tuple(range(5, 61)))
        self.assertEqual(len(sweep.WINDOWS), 56)
        self.assertEqual(sweep.POSITIONS, 6)
        self.assertEqual(sweep.POSITIONS * len(sweep.WINDOWS), 336)
        self.assertEqual(sweep.CHANCE, 0.10)
        # chance line mirrors swarm_hypotheses.evaluate's `passed = accuracy > 0.10`
        self.assertEqual(hyp.DEFAULTS['fail_if'], 'digit_accuracy <= 0.10')


class PredictDigitTests(unittest.TestCase):
    def test_predict_digit_most_frequent_tie_and_window(self):
        self.assertEqual(sweep._predict_digit(['111111', '122222', '133333'], 0, 5), '1')
        # tie 5 vs 3 -> smallest digit
        self.assertEqual(sweep._predict_digit(['500000', '300000'], 0, 5), '3')
        # only the last `window` rows count
        history = ['900000', '800000', '777777']
        self.assertEqual(sweep._predict_digit(history, 0, 1), '7')
        self.assertEqual(sweep._predict_digit(history, 0, 2), '7')  # 8 vs 7 tie -> '7'
        self.assertEqual(sweep._predict_digit(history, 0, 3), '7')  # 9/8/7 tie -> '7'
        # empty history: all counts zero, tie rule returns smallest digit
        self.assertEqual(sweep._predict_digit([], 3, 5), '0')


class GridSweepTests(unittest.TestCase):
    def test_shape_bounds_and_max_cell_on_random_30(self):
        records = make_records()
        out = sweep.grid_sweep(records)
        self.assertEqual(out['draws'], 10)
        self.assertEqual(out['n_cells'], 336)
        self.assertEqual(len(out['cells']), 336)
        self.assertEqual(out['cells'][0], {'position': 0, 'window': 5, 'trials': 10,
                                           'correct': out['cells'][0]['correct'],
                                           'accuracy': out['cells'][0]['accuracy']})
        self.assertEqual(out['cells'][55]['position'], 0)
        self.assertEqual(out['cells'][55]['window'], 60)
        self.assertEqual(out['cells'][56]['position'], 1)
        self.assertEqual(out['cells'][56]['window'], 5)
        self.assertEqual({cell['position'] for cell in out['cells']}, set(range(6)))
        for position in range(6):
            block = out['cells'][position * 56:(position + 1) * 56]
            self.assertEqual(tuple(cell['window'] for cell in block), sweep.WINDOWS)
        for cell in out['cells']:
            self.assertEqual(set(cell), {'position', 'window', 'trials', 'correct', 'accuracy'})
            self.assertEqual(cell['trials'], 10)
            self.assertGreaterEqual(cell['correct'], 0)
            self.assertLessEqual(cell['correct'], cell['trials'])
            self.assertAlmostEqual(cell['accuracy'], cell['correct'] / cell['trials'])
            self.assertGreaterEqual(cell['accuracy'], 0.0)
            self.assertLessEqual(cell['accuracy'], 1.0)
        best_accuracy = max(cell['accuracy'] for cell in out['cells'])
        self.assertEqual(set(out['max']), {'position', 'window', 'trials', 'correct', 'accuracy'})
        self.assertEqual(out['max']['accuracy'], best_accuracy)
        self.assertEqual(out['max']['correct'],
                         max(cell['correct'] for cell in out['cells']))
        self.assertAlmostEqual(
            out['mean_accuracy'],
            sum(cell['accuracy'] for cell in out['cells']) / 336)

    def test_grid_sweep_is_deterministic(self):
        records = make_records(seed=11)
        self.assertEqual(sweep.grid_sweep(records), sweep.grid_sweep(records))

    def test_grid_sweep_matches_swarm_hypotheses_evaluate_for_every_cell(self):
        records = make_records()
        out = sweep.grid_sweep(records)
        for cell in out['cells']:
            rule = hyp.validate({
                'statement': 'parity',
                'kind': 'freq_position',
                'params': {'position': cell['position'], 'window': cell['window']},
            })
            result = hyp.evaluate(rule, records, min_history=20)
            self.assertEqual(result['trials'], cell['trials'], msg=repr(cell))
            self.assertEqual(result['correct'], cell['correct'], msg=repr(cell))
            self.assertAlmostEqual(result['digit_accuracy'], cell['accuracy'], msg=repr(cell))

    def test_grid_sweep_custom_windows_and_edge_shapes(self):
        records = make_records()
        out = sweep.grid_sweep(records, windows=(5, 10))
        self.assertEqual(out['n_cells'], 12)
        self.assertEqual(len(out['cells']), 12)
        self.assertEqual([cell['window'] for cell in out['cells'][:2]], [5, 10])
        self.assertEqual(out['draws'], 10)

        short = sweep.grid_sweep(records[:5], min_history=20)
        self.assertEqual(short['draws'], 0)
        self.assertEqual(short['n_cells'], 336)
        self.assertTrue(all(cell['trials'] == 0 and cell['accuracy'] == 0.0
                            for cell in short['cells']))
        self.assertEqual(short['max']['accuracy'], 0.0)
        self.assertEqual(short['max']['correct'], 0)
        self.assertEqual(short['mean_accuracy'], 0.0)

        empty_records = sweep.grid_sweep([])
        self.assertEqual(empty_records['draws'], 0)
        self.assertEqual(empty_records['n_cells'], 336)

        no_windows = sweep.grid_sweep(records, windows=())
        self.assertEqual(no_windows['n_cells'], 0)
        self.assertEqual(no_windows['cells'], [])
        self.assertIsNone(no_windows['max'])
        self.assertEqual(no_windows['mean_accuracy'], 0.0)

    def test_grid_sweep_signal_world_reaches_full_accuracy(self):
        out = sweep.grid_sweep(make_signal_records())
        self.assertEqual(out['max']['position'], 0)
        self.assertEqual(out['max']['window'], 5)
        self.assertEqual(out['max']['correct'], 10)
        self.assertEqual(out['max']['accuracy'], 1.0)
        self.assertLess(out['mean_accuracy'], 0.5)  # only the planted cells are good

        ones = sweep.grid_sweep(['111111'] * 30)
        self.assertEqual(ones['max']['accuracy'], 1.0)
        self.assertTrue(all(cell['accuracy'] == 1.0 for cell in ones['cells']))

    def test_grid_sweep_rejects_bad_inputs(self):
        records = make_records()
        for bad in (['12345'], ['abcdef'], [123456], ['123456', None], ['123456', '12345a'],
                    '123456', None, 42):
            with self.assertRaises(ValueError, msg=repr(bad)):
                sweep.grid_sweep(bad)
        for bad_min in (-1, True, 1.0, '20', None):
            with self.assertRaises(ValueError, msg=repr(bad_min)):
                sweep.grid_sweep(records, min_history=bad_min)
        for bad_windows in ((0,), (-5,), (True,), ('5',), (5.0,), None, '5', 42):
            with self.assertRaises(ValueError, msg=repr(bad_windows)):
                sweep.grid_sweep(records, windows=bad_windows)


class MaxStatNullTests(unittest.TestCase):
    def test_max_stat_null_deterministic_bounded_and_formula(self):
        records = make_records()
        out = sweep.grid_sweep(records)
        first = sweep.max_stat_null(records, permutations=5, seed=0)
        second = sweep.max_stat_null(records, permutations=5, seed=0)
        self.assertEqual(first, second)
        self.assertEqual(set(first), {'null_max', 'observed_max', 'p_value'})
        self.assertEqual(len(first['null_max']), 5)
        self.assertEqual(first['observed_max'], out['max']['accuracy'])
        for value in first['null_max']:
            self.assertGreaterEqual(value, 0.0)
            self.assertLessEqual(value, 1.0)
        exceed = sum(1 for value in first['null_max'] if value >= first['observed_max'])
        self.assertAlmostEqual(first['p_value'], (1 + exceed) / (1 + 5))
        self.assertGreater(first['p_value'], 0.0)
        self.assertLessEqual(first['p_value'], 1.0)

    def test_max_stat_null_zero_permutations(self):
        records = make_records()
        out = sweep.max_stat_null(records, permutations=0)
        self.assertEqual(out['null_max'], [])
        self.assertEqual(out['p_value'], 1.0)
        self.assertEqual(out['observed_max'], sweep.grid_sweep(records)['max']['accuracy'])

    def test_max_stat_null_planted_signal_beats_the_null(self):
        records = make_signal_records()
        out = sweep.max_stat_null(records, permutations=20, seed=0)
        self.assertEqual(out['observed_max'], 1.0)
        self.assertEqual(len(out['null_max']), 20)
        self.assertEqual(out['p_value'], 1 / 21)
        self.assertLess(out['p_value'], 0.05)
        self.assertTrue(sweep.pass_rule(out['observed_max'], out['p_value']))
        self.assertEqual(sweep.max_stat_null(records, permutations=20, seed=0), out)

    def test_max_stat_null_constant_column_is_permutation_invariant(self):
        # a constant column survives any within-column shuffle: the null cannot flag it
        ones = ['111111'] * 30
        out = sweep.max_stat_null(ones, permutations=5, seed=0)
        self.assertEqual(out['observed_max'], 1.0)
        self.assertEqual(out['null_max'], [1.0] * 5)
        self.assertEqual(out['p_value'], 1.0)
        self.assertFalse(sweep.pass_rule(out['observed_max'], out['p_value']))

    def test_max_stat_null_rejects_bad_inputs(self):
        records = make_records()
        for bad in (-1, True, 1.0, '20', None):
            with self.assertRaises(ValueError, msg=repr(bad)):
                sweep.max_stat_null(records, permutations=bad, windows=(5,))
        with self.assertRaises(ValueError):
            sweep.max_stat_null(['12345'], windows=(5,))
        with self.assertRaises(ValueError):
            sweep.max_stat_null(records, min_history=-1, windows=(5,))
        with self.assertRaises(ValueError):
            sweep.max_stat_null(records, windows=(0,))
        self.assertEqual(sweep.max_stat_null(records, min_history=50, windows=(5,))['p_value'], 1.0)


class CanaryTests(unittest.TestCase):
    def test_canary_on_permuted_random_world_sits_near_chance(self):
        records = make_records()
        out = sweep.canaries(records)
        self.assertEqual(set(out), {'permuted_accuracy', 'ok'})
        self.assertGreaterEqual(out['permuted_accuracy'], 0.05)
        self.assertLessEqual(out['permuted_accuracy'], 0.20)
        self.assertTrue(out['ok'])
        self.assertEqual(sweep.canaries(records), out)  # fixed CANARY_SEED -> deterministic

    def test_canary_flags_a_leaky_world(self):
        out = sweep.canaries(['111111'] * 30)
        self.assertEqual(out['permuted_accuracy'], 1.0)
        self.assertFalse(out['ok'])

    def test_canary_rejects_bad_inputs(self):
        for bad in (['12345'], [None], None, '123456'):
            with self.assertRaises(ValueError, msg=repr(bad)):
                sweep.canaries(bad)
        with self.assertRaises(ValueError):
            sweep.canaries(make_records(), min_history=True)


class PassRuleTests(unittest.TestCase):
    def test_pass_rule_boundaries(self):
        self.assertTrue(sweep.pass_rule(0.11, 0.01))
        self.assertFalse(sweep.pass_rule(0.10, 0.01))        # chance line is strict >
        self.assertFalse(sweep.pass_rule(0.09, 0.01))
        self.assertFalse(sweep.pass_rule(0.15, 0.05))        # alpha is strict <
        self.assertFalse(sweep.pass_rule(0.15, 0.06))
        self.assertTrue(sweep.pass_rule(0.15, 0.049))
        self.assertTrue(sweep.pass_rule(0.20, 0.08, alpha=0.10))
        self.assertFalse(sweep.pass_rule(0.20, 0.10, alpha=0.10))
        self.assertFalse(sweep.pass_rule(1.0, 1.0))


class GapPositionKindTests(unittest.TestCase):
    def test_kinds_and_validate_gap_params(self):
        self.assertIn('freq_position', hyp.KINDS)
        self.assertIn('gap_position', hyp.KINDS)
        out = hyp.validate({'statement': 'gap', 'kind': 'gap_position',
                            'params': {'position': 3, 'max_gap': 200}})
        self.assertEqual(out['kind'], 'gap_position')
        self.assertEqual(out['params'], {'position': 3, 'max_gap': 200})
        self.assertEqual(out['metric'], 'digit_accuracy')
        self.assertEqual(out['fail_if'], 'digit_accuracy <= 0.10')
        self.assertEqual(out['data_used'], '')
        self.assertEqual(out['rationale'], '')
        for position in (0, 5):
            for max_gap in (5, 200):
                hyp.validate({'statement': 'gap', 'kind': 'gap_position',
                              'params': {'position': position, 'max_gap': max_gap}})
        bad_params = [
            None, ['position', 'max_gap'],
            {'position': 0}, {'max_gap': 10}, {},
            {'position': -1, 'max_gap': 10}, {'position': 6, 'max_gap': 10},
            {'position': True, 'max_gap': 10}, {'position': '0', 'max_gap': 10},
            {'position': 0, 'max_gap': 4}, {'position': 0, 'max_gap': 201},
            {'position': 0, 'max_gap': True}, {'position': 0, 'max_gap': '10'},
            {'position': 0, 'max_gap': 10.0},
            {'position': 0, 'window': 10},  # freq_position params are not gap params
        ]
        for params in bad_params:
            with self.assertRaises(ValueError, msg=repr(params)):
                hyp.validate({'statement': 'gap', 'kind': 'gap_position', 'params': params})

    def test_evaluate_gap_position_cycle_reorder_and_unseen_tie(self):
        rule = hyp.validate({'statement': 'gap', 'kind': 'gap_position',
                             'params': {'position': 0, 'max_gap': 10}})
        cycle = hyp.evaluate(rule, CYCLE * 2 + ['000000'], min_history=20)
        self.assertEqual(cycle['trials'], 1)
        self.assertEqual(cycle['correct'], 1)
        self.assertEqual(cycle['digit_accuracy'], 1.0)
        self.assertTrue(cycle['passed'])
        self.assertEqual(cycle['measure'], 'digit_accuracy')
        self.assertEqual(cycle['fail_if'], 'digit_accuracy <= 0.10')

        # with 10 distinct digits seen the oldest is '5' (age 9), not the smallest digit
        hit = hyp.evaluate(rule, GAP_RECORDS, min_history=10)
        self.assertEqual(hit['trials'], 1)
        self.assertEqual(hit['correct'], 1)
        self.assertEqual(hit['digit_accuracy'], 1.0)
        self.assertTrue(hit['passed'])
        miss = hyp.evaluate(rule, GAP_REORDER + ['000000'], min_history=10)
        self.assertEqual(miss['correct'], 0)
        self.assertEqual(miss['digit_accuracy'], 0.0)
        self.assertFalse(miss['passed'])

        # a shorter max_gap only sees '4','6','7','8','9' -> unseen tie -> '0' (not '5')
        gap5 = hyp.validate({'statement': 'gap5', 'kind': 'gap_position',
                             'params': {'position': 0, 'max_gap': 5}})
        short = hyp.evaluate(gap5, GAP_RECORDS, min_history=10)
        self.assertEqual(short['trials'], 1)
        self.assertEqual(short['correct'], 0)
        self.assertFalse(short['passed'])

        # never-seen digits tie at len(history) -> smallest unseen digit wins
        unseen_hit = hyp.evaluate(rule, GAP_UNSEEN + ['000000'], min_history=8)
        self.assertEqual(unseen_hit['correct'], 1)
        unseen_miss = hyp.evaluate(rule, GAP_UNSEEN + ['999999'], min_history=8)
        self.assertEqual(unseen_miss['correct'], 0)

    def test_evaluate_gap_json_params_no_trials_and_bad_params(self):
        as_json = {'kind': 'gap_position',
                   'params': json.dumps({'position': 1, 'max_gap': 10}),
                   'fail_if': 'digit_accuracy <= 0.10'}
        result = hyp.evaluate(as_json, CYCLE * 2 + ['000000'], min_history=20)
        self.assertEqual(result['trials'], 1)
        self.assertEqual(result['correct'], 1)  # every position carries the same digit per row
        self.assertEqual(result['fail_if'], 'digit_accuracy <= 0.10')
        no_trials = hyp.evaluate(
            {'kind': 'gap_position', 'params': {'position': 0, 'max_gap': 10}},
            GAP_REORDER[:5], min_history=20)
        self.assertEqual(no_trials['trials'], 0)
        self.assertEqual(no_trials['correct'], 0)
        self.assertEqual(no_trials['digit_accuracy'], 0.0)
        self.assertFalse(no_trials['passed'])
        for params in ({'position': 0, 'max_gap': 4}, {'position': 6, 'max_gap': 10},
                       {'position': 0, 'window': 10}, None):
            with self.assertRaises(ValueError, msg=repr(params)):
                hyp.evaluate({'kind': 'gap_position', 'params': params}, GAP_RECORDS, min_history=10)
        with self.assertRaises(ValueError):
            hyp.evaluate({'kind': 'gap_position', 'params': {'position': 0, 'max_gap': 10}},
                         ['12345'], min_history=1)
        with self.assertRaises(ValueError):
            hyp.evaluate({'kind': 'gap_position', 'params': {'position': 0, 'max_gap': 10}},
                         GAP_RECORDS, min_history=-1)

    def test_gap_position_save_and_evaluate_saved_roundtrip_temp_sqlite(self):
        tmp = tempfile.TemporaryDirectory(prefix='t15-')
        self.addCleanup(tmp.cleanup)
        db_path = Path(tmp.name) / 't15-hypotheses.sqlite3'
        target = '2027-01-01'
        items = [
            hyp.validate({'statement': 'longest unseen max_gap 10', 'kind': 'gap_position',
                          'params': {'position': 0, 'max_gap': 10}}),
            hyp.validate({'statement': 'longest unseen max_gap 5', 'kind': 'gap_position',
                          'params': {'position': 0, 'max_gap': 5}}),
        ]
        with swarm_store.connection(db_path) as db:
            self.assertEqual(hyp.save(db, target, items), 2)
            rows = hyp.evaluate_saved(db, target, GAP_RECORDS, min_history=10)
            self.assertEqual(len(rows), 2)
            by_hid = {row['hid']: row for row in rows}
            self.assertEqual(by_hid['H-1']['status'], 'passed')
            self.assertTrue(by_hid['H-1']['result']['passed'])
            self.assertEqual(by_hid['H-1']['result']['correct'], 1)
            self.assertEqual(by_hid['H-1']['params'], {'position': 0, 'max_gap': 10})
            self.assertEqual(by_hid['H-2']['status'], 'failed')
            self.assertFalse(by_hid['H-2']['result']['passed'])
            self.assertEqual(by_hid['H-2']['result']['correct'], 0)
            stored = db.execute(
                'SELECT hid, kind, status, params, result FROM swarm_hypotheses '
                'WHERE target_date=? ORDER BY hid', (target,)).fetchall()
        self.assertEqual([row['kind'] for row in stored], ['gap_position', 'gap_position'])
        self.assertEqual([row['status'] for row in stored], ['passed', 'failed'])
        self.assertEqual(json.loads(stored[0]['params']), {'position': 0, 'max_gap': 10})
        self.assertEqual(json.loads(stored[0]['result'])['correct'], 1)
        self.assertEqual(json.loads(stored[1]['result'])['correct'], 0)

    def test_propose_accepts_gap_position_and_prompt_advertises_it(self):
        calls = []

        def fake_call(role, prompt, round_no):
            calls.append((role, prompt, round_no))
            return json.dumps([{
                'statement': 'เลขที่ไม่ได้ออกนานสุดในหน้าต่าง',
                'kind': 'gap_position',
                'params': {'position': 0, 'max_gap': 10},
            }], ensure_ascii=False)

        items = hyp.propose('2027-01-01', call=fake_call)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['hid'], 'H-1')
        self.assertEqual(items[0]['kind'], 'gap_position')
        self.assertEqual(items[0]['params'], {'position': 0, 'max_gap': 10})
        self.assertEqual(calls[0][0], 'pattern_explorer')
        prompt = calls[0][1]
        for needle in ('gap_position', 'max_gap', 'freq_position', 'window', 'position',
                       'fail_if', 'JSON array', '2027-01-01'):
            self.assertIn(needle, prompt)

    def test_propose_rejects_bad_gap_params(self):
        with self.assertRaises(ValueError):
            hyp.propose('2027-01-01', call=lambda role, prompt, round_no: json.dumps([{
                'statement': 'bad gap', 'kind': 'gap_position',
                'params': {'position': 0, 'max_gap': 4},
            }]))


if __name__ == '__main__':
    unittest.main()
