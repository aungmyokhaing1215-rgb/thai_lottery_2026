import hashlib
import re
import unittest

import swarm_controls as controls
import swarm_walkforward as wf
from swarm_stats import EXPECTED_PER_DRAW, wilson

TICKET_RE = re.compile(r'^[0-9]{6}$')
FIXED = ['900001', '900002', '900003', '900004', '900005']
REPORT_KEYS = {
    'draws', 'ticket_hits', 'draw_hits', 'hit_rate', 'expected', 'ci95',
    'matched_counts', 'seed', 'settings', 'records_count',
}


def _digest_tickets(*parts, count=5):
    tickets = []
    block = 0
    prefix = '|'.join(str(part) for part in parts)
    while len(tickets) < count:
        digest = hashlib.sha256(f'{prefix}#{block}'.encode()).hexdigest()
        for k in range(0, len(digest), 8):
            ticket = f'{int(digest[k:k + 8], 16) % 1_000_000:06d}'
            if ticket not in tickets:
                tickets.append(ticket)
                if len(tickets) == count:
                    break
        block += 1
    return tickets


def digest_predictor(history, seed):
    return _digest_tickets('pred', seed, ','.join(history))


def fixed_predictor(tickets):
    def predict(history, seed):
        return list(tickets)
    return predict


class WalkForwardTest(unittest.TestCase):
    def test_records_must_be_six_digit_strings(self):
        bad_inputs = [
            ['11111'],
            ['1111111'],
            ['abcdef'],
            [123456],
            [None],
            ['111111', '22222'],
        ]
        for records in bad_inputs:
            with self.subTest(records=records):
                with self.assertRaises(ValueError):
                    wf.walk_forward(records, fixed_predictor(FIXED), seed=1, min_history=1)
        report = wf.walk_forward(('111111', '222222', '333333'),
                                 fixed_predictor(FIXED), seed=1, min_history=1)
        self.assertEqual(report['draws'], 2)
        self.assertEqual(report['records_count'], 3)

    def test_predictor_output_is_validated(self):
        records = ['111111', '222222', '333333']
        bad = {
            'four': ['000001', '000002', '000003', '000004'],
            'six': ['000001', '000002', '000003', '000004', '000005', '000006'],
            'duplicate': ['000001', '000001', '000002', '000003', '000004'],
            'short-ticket': ['00001', '000002', '000003', '000004', '000005'],
            'alpha-ticket': ['00000a', '000002', '000003', '000004', '000005'],
            'int-ticket': [1, '000002', '000003', '000004', '000005'],
            'none': None,
            'raw-string': '000001000002000003000004000005',
        }
        for name, tickets in bad.items():
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    wf.walk_forward(records, lambda h, s, t=tickets: t,
                                    seed=1, min_history=1)

    def test_same_inputs_give_identical_report(self):
        records = _digest_tickets('records', 1, count=10)
        settings = {'model': 'synthetic', 'window': 5}
        first = wf.walk_forward(records, digest_predictor, seed=7,
                                settings=settings, min_history=3)
        second = wf.walk_forward(records, digest_predictor, seed=7,
                                 settings=settings, min_history=3)
        self.assertEqual(first, second)
        self.assertEqual(set(first), REPORT_KEYS)
        self.assertEqual(first['draws'], 7)
        self.assertEqual(first['records_count'], 10)
        self.assertEqual(first['seed'], 7)
        self.assertEqual(first['settings'], settings)
        self.assertEqual(sum(first['matched_counts']), first['draws'])
        self.assertEqual(len(first['matched_counts']), 7)
        self.assertIsNone(wf.walk_forward(records, digest_predictor, seed=7)['settings'])

    def test_predictor_sees_only_earlier_records(self):
        records = ['100001', '100002', '100003', '100004', '100005', '100006']
        seen = []

        def spy(history, seed):
            seen.append((list(history), seed))
            return list(FIXED)

        report = wf.walk_forward(records, spy, seed=55, min_history=2)
        self.assertEqual(report['draws'], 4)
        self.assertEqual([len(history) for history, _ in seen], [2, 3, 4, 5])
        for i, (history, seed) in enumerate(seen, start=2):
            self.assertEqual(history, records[:i])
            self.assertNotIn(records[i], history)
            self.assertEqual(seed, 55)

    def test_previous_outcome_predictor_hits_repeated_record(self):
        records = ['123456'] * 6

        def previous(history, seed):
            return [history[-1], '999990', '999991', '999992', '999993']

        report = wf.walk_forward(records, previous, seed=3, min_history=1)
        self.assertEqual(report['draws'], 5)
        self.assertEqual(report['draw_hits'], 5)
        self.assertEqual(report['ticket_hits'], 5)
        self.assertEqual(report['hit_rate'], 1.0)
        self.assertEqual(report['expected'], 5 * EXPECTED_PER_DRAW)
        self.assertEqual(report['ci95'], list(wilson(5, 5)))
        self.assertEqual(report['matched_counts'], [0, 0, 0, 0, 0, 0, 5])

    def test_hit_metrics_and_matched_counts(self):
        records = ['000000', '111111', '222222', '333333', '444444']
        table = {
            1: ['111111', '200000', '300000', '400000', '500000'],
            2: ['222221', '322222', '000000', '900000', '800000'],
            3: ['333300', '130000', '003330', '000000', '999999'],
            4: ['000000', '111111', '222222', '333333', '555555'],
        }

        def predictor(history, seed):
            return table[len(history)]

        report = wf.walk_forward(records, predictor, seed=9, min_history=1)
        self.assertEqual(report['draws'], 4)
        self.assertEqual(report['draw_hits'], 1)
        self.assertEqual(report['ticket_hits'], 1)
        self.assertEqual(report['hit_rate'], 0.25)
        self.assertEqual(report['expected'], 4 * EXPECTED_PER_DRAW)
        self.assertEqual(report['ci95'], list(wilson(1, 4)))
        self.assertEqual(report['matched_counts'], [1, 0, 0, 0, 1, 1, 1])
        self.assertEqual(sum(report['matched_counts']), report['draws'])

    def test_empty_targets_and_no_history(self):
        calls = []

        def spy(history, seed):
            calls.append(history)
            return list(FIXED)

        records = ['111111', '222222', '333333']
        for kwargs in ({'min_history': 3}, {'min_history': 20}, {'targets': []}):
            with self.subTest(kwargs=kwargs):
                report = wf.walk_forward(records, spy, seed=1, **kwargs)
                self.assertEqual(report['draws'], 0)
                self.assertIsNone(report['hit_rate'])
                self.assertIsNone(report['ci95'])
                self.assertEqual(report['expected'], 0.0)
                self.assertEqual(report['draw_hits'], 0)
                self.assertEqual(report['ticket_hits'], 0)
                self.assertEqual(report['matched_counts'], [0] * 7)
                self.assertEqual(report['records_count'], 3)
        self.assertEqual(calls, [])

    def test_explicit_targets_and_bounds(self):
        records = ['100001', '100002', '100003', '100004', '100005', '100006']
        seen = []

        def spy(history, seed):
            seen.append(len(history))
            return list(FIXED)

        report = wf.walk_forward(records, spy, seed=4, min_history=1, targets=[2, 4])
        self.assertEqual(seen, [2, 4])
        self.assertEqual(report['draws'], 2)
        self.assertEqual(report['records_count'], 6)
        first = wf.walk_forward(records, fixed_predictor(FIXED), seed=4, targets=[0])
        self.assertEqual(first['draws'], 1)
        for bad in ([-1], [6], ['2'], [None], [True]):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    wf.walk_forward(records, fixed_predictor(FIXED), seed=4, targets=bad)


class ControlsTest(unittest.TestCase):
    def test_shuffle_is_deterministic_permutation(self):
        records = ['000001', '000002', '000003', '000004',
                   '000005', '000006', '000007', '000008']
        original = list(records)
        once = controls.shuffle(records, 42)
        twice = controls.shuffle(records, 42)
        self.assertEqual(once, twice)
        self.assertEqual(sorted(once), sorted(records))
        self.assertEqual(len(once), len(records))
        self.assertIsNot(once, records)
        self.assertEqual(records, original)
        self.assertNotEqual(controls.shuffle(records, 42), controls.shuffle(records, 43))
        self.assertEqual(controls.shuffle([], 1), [])
        self.assertEqual(controls.shuffle(tuple(records), 42), once)

    def test_no_signal_format_length_determinism(self):
        out = controls.no_signal(40, 99)
        self.assertEqual(len(out), 40)
        for value in out:
            self.assertIsInstance(value, str)
            self.assertRegex(value, TICKET_RE)
        self.assertEqual(out, controls.no_signal(40, 99))
        self.assertNotEqual(out, controls.no_signal(40, 100))
        self.assertEqual(controls.no_signal(0, 99), [])
        self.assertEqual(len(controls.no_signal(123, 5)), 123)

    def test_run_controls_main_zero_hits_cannot_support_superiority(self):
        records = ['123456'] * 6
        report = controls.run_controls(
            records, fixed_predictor(['000001', '000002', '000003', '000004', '000005']),
            seed=11, min_history=2, n_shuffles=8, n_no_signal=8)
        self.assertEqual(set(report), {
            'n_shuffles', 'n_no_signal', 'main_draw_hits', 'control_draw_hits',
            'max_control_hits', 'verdict'})
        self.assertEqual(report['n_shuffles'], 8)
        self.assertEqual(report['n_no_signal'], 8)
        self.assertEqual(report['main_draw_hits'], 0)
        self.assertEqual(len(report['control_draw_hits']['shuffle']), 8)
        self.assertEqual(len(report['control_draw_hits']['no_signal']), 8)
        flat = report['control_draw_hits']['shuffle'] + report['control_draw_hits']['no_signal']
        self.assertEqual(report['max_control_hits'], max(flat))
        self.assertEqual(report['verdict'], 'cannot_support_superiority')

    def test_run_controls_without_controls_cannot_support(self):
        records = ['123456'] * 4
        report = controls.run_controls(
            records, fixed_predictor(FIXED), seed=3, min_history=1,
            n_shuffles=0, n_no_signal=0)
        self.assertEqual(report['n_shuffles'], 0)
        self.assertEqual(report['n_no_signal'], 0)
        self.assertEqual(report['control_draw_hits'], {'shuffle': [], 'no_signal': []})
        self.assertEqual(report['verdict'], 'controls_do_not_show_signal')

    def test_run_controls_main_hits_all_controls_miss(self):
        seed = 12345
        records = ['000000']
        for _ in range(9):
            records.append(digest_predictor(records, seed)[0])
        report = controls.run_controls(
            records, digest_predictor, seed=seed, min_history=2,
            n_shuffles=8, n_no_signal=8)
        self.assertEqual(report['main_draw_hits'], 8)
        self.assertEqual(report['control_draw_hits']['shuffle'], [0] * 8)
        self.assertEqual(report['control_draw_hits']['no_signal'], [0] * 8)
        self.assertEqual(report['max_control_hits'], 0)
        self.assertEqual(report['verdict'], 'controls_do_not_show_signal')

    def test_run_controls_uses_specified_control_seeds(self):
        seed = 77
        records = ['100001', '100002', '100003', '100004', '100005', '100006']
        calls = []

        def spy(history, seed_arg):
            calls.append(list(history))
            return list(FIXED)

        report = controls.run_controls(
            records, spy, seed=seed, min_history=2, n_shuffles=2, n_no_signal=2)
        self.assertEqual(len(calls), (1 + 2 + 2) * 4)
        self.assertEqual(report['n_shuffles'], 2)
        self.assertEqual(report['n_no_signal'], 2)
        self.assertEqual(calls[:4], [records[:2], records[:3], records[:4], records[:5]])
        shuffled0 = controls.shuffle(records, seed + 1000)
        self.assertEqual(calls[4:8], [shuffled0[:2], shuffled0[:3], shuffled0[:4], shuffled0[:5]])
        shuffled1 = controls.shuffle(records, seed + 1001)
        self.assertEqual(calls[8:12], [shuffled1[:2], shuffled1[:3], shuffled1[:4], shuffled1[:5]])
        nosig0 = controls.no_signal(len(records), seed + 2000)
        self.assertEqual(calls[12:16], [nosig0[:2], nosig0[:3], nosig0[:4], nosig0[:5]])
        nosig1 = controls.no_signal(len(records), seed + 2001)
        self.assertEqual(calls[16:20], [nosig1[:2], nosig1[:3], nosig1[:4], nosig1[:5]])

    def test_run_controls_rejects_negative_counts(self):
        records = ['123456'] * 4
        for kwargs in ({'n_shuffles': -1}, {'n_no_signal': -1}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    controls.run_controls(records, fixed_predictor(FIXED), seed=1,
                                          min_history=1, **kwargs)


if __name__ == '__main__':
    unittest.main()
