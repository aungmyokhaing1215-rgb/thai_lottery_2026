"""Tests for swarm_data.inspect_history — synthetic rows only (no real draw data, no DB, no network)."""
from datetime import date
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import swarm_data
import swarm_store
from swarm_data import SwarmDataError, inspect_history

GEN = '2026-12-15'
TARGET = '2026-12-16'


def row(day, prize1='123456', **extra):
    return {'date': day, 'prize1': prize1, **extra}


def issue_kinds(report):
    return [item['kind'] for item in report['issues']]


class InspectHistoryCleanTests(unittest.TestCase):
    def test_clean_rows_are_sorted_into_used_and_reported(self):
        report = inspect_history([row('2026-12-10', '111111'), row('2026-12-01', '222222'),
                                  row('2026-12-15', '333333')],
                                 generation_day=GEN, target_date=TARGET)
        self.assertTrue(report['ok'])
        self.assertEqual(report['draws'], 3)
        self.assertEqual(report['used'], [
            {'date': '2026-12-01', 'prize1': '222222'},
            {'date': '2026-12-10', 'prize1': '111111'},
            {'date': '2026-12-15', 'prize1': '333333'},
        ])
        self.assertEqual(report['issues'], [])
        self.assertEqual(report['counts'], {'invalid_date': 0, 'future_row': 0,
                                            'incomplete_number': 0, 'leading_zero': 0})
        self.assertEqual(report['leading_zero_rows'], 0)
        self.assertEqual(report['generation_day'], GEN)
        self.assertEqual(report['target_date'], TARGET)

    def test_report_has_exact_contract_keys_and_is_json_serializable(self):
        report = inspect_history([row('2026-12-10')], generation_day=GEN, target_date=TARGET)
        self.assertEqual(set(report), {'ok', 'draws', 'fingerprint', 'issues', 'counts',
                                       'leading_zero_rows', 'generation_day', 'target_date', 'used'})
        self.assertEqual(set(report['counts']), {'invalid_date', 'future_row',
                                                 'incomplete_number', 'leading_zero'})
        self.assertEqual(len(report['fingerprint']), 64)
        self.assertEqual(json.loads(json.dumps(report)), report)

    def test_date_objects_are_normalized_to_iso_strings(self):
        report = inspect_history([row('2026-12-14'), row('2026-12-15')],
                                 generation_day=date(2026, 12, 15),
                                 target_date=date(2026, 12, 16))
        self.assertEqual(report['generation_day'], GEN)
        self.assertEqual(report['target_date'], TARGET)
        self.assertEqual([r['date'] for r in report['used']], ['2026-12-14', '2026-12-15'])
        self.assertEqual(report['draws'], 2)

    def test_empty_history_is_valid(self):
        report = inspect_history([], generation_day=GEN, target_date=TARGET)
        self.assertEqual(report['draws'], 0)
        self.assertEqual(report['used'], [])
        self.assertEqual(report['issues'], [])
        self.assertEqual(report['fingerprint'],
                         hashlib.sha256(swarm_store.dumps([]).encode()).hexdigest())

    def test_rows_may_be_any_iterable_and_extra_keys_are_ignored(self):
        rows = (row(day, '123456', prize2='999999', note='synthetic')
                for day in ('2026-12-12', '2026-12-11'))
        report = inspect_history(rows, generation_day=GEN, target_date=TARGET)
        self.assertEqual(report['draws'], 2)
        for item in report['used']:
            self.assertEqual(set(item), {'date', 'prize1'})

    def test_swarm_data_error_is_a_value_error(self):
        self.assertTrue(issubclass(SwarmDataError, ValueError))


class InspectHistoryDateTests(unittest.TestCase):
    def test_invalid_dates_are_dropped_and_counted(self):
        bad_dates = ['2026-13-01', '2026-02-30', '16/12/2026', '2026-12-1', '', '20261210', None, 20261210]
        rows = [row(day, '123456') for day in bad_dates] + [row('2026-12-10', '654321')]
        report = inspect_history(rows, generation_day=GEN, target_date=TARGET)
        self.assertEqual(report['counts']['invalid_date'], len(bad_dates))
        self.assertEqual(report['draws'], 1)
        self.assertEqual(report['used'], [{'date': '2026-12-10', 'prize1': '654321'}])
        self.assertEqual(issue_kinds(report), ['invalid_date'] * len(bad_dates))
        for item, raw in zip(report['issues'], bad_dates):
            self.assertEqual(item, {'kind': 'invalid_date',
                                    'date': raw if isinstance(raw, str) else None})

    def test_repeated_invalid_dates_do_not_raise(self):
        report = inspect_history([row('bad', '111111'), row('bad', '222222')],
                                 generation_day=GEN, target_date=TARGET)
        self.assertEqual(report['counts']['invalid_date'], 2)
        self.assertEqual(report['draws'], 0)

    def test_duplicate_dates_raise_with_the_date_in_the_message(self):
        with self.assertRaises(SwarmDataError) as ctx:
            inspect_history([row('2026-12-10', '111111'), row('2026-12-10', '222222')],
                            generation_day=GEN, target_date=TARGET)
        self.assertIn('2026-12-10', str(ctx.exception))

    def test_duplicate_future_dates_also_raise(self):
        with self.assertRaises(SwarmDataError) as ctx:
            inspect_history([row(TARGET, '111111'), row(TARGET, '222222')],
                            generation_day=GEN, target_date=TARGET)
        self.assertIn(TARGET, str(ctx.exception))

    def test_future_row_on_target_date_is_dropped(self):
        report = inspect_history([row(TARGET, '111111'), row('2026-12-14', '222222')],
                                 generation_day=GEN, target_date=TARGET)
        self.assertEqual(report['counts']['future_row'], 1)
        self.assertEqual(report['issues'], [{'kind': 'future_row', 'date': TARGET}])
        self.assertEqual([r['date'] for r in report['used']], ['2026-12-14'])

    def test_future_row_after_generation_day_but_before_target_is_dropped(self):
        report = inspect_history([row('2026-12-16', '111111')],
                                 generation_day='2026-12-15', target_date='2026-12-20')
        self.assertEqual(report['counts']['future_row'], 1)
        self.assertEqual(report['issues'], [{'kind': 'future_row', 'date': '2026-12-16'}])
        self.assertEqual(report['used'], [])

    def test_row_on_generation_day_is_kept(self):
        report = inspect_history([row(GEN, '111111')], generation_day=GEN, target_date=TARGET)
        self.assertEqual(report['counts']['future_row'], 0)
        self.assertEqual(report['used'], [{'date': GEN, 'prize1': '111111'}])

    def test_row_one_day_before_target_is_allowed_when_not_after_generation_day(self):
        report = inspect_history([row('2026-12-15', '111111')],
                                 generation_day='2026-12-20', target_date='2026-12-16')
        self.assertEqual(report['draws'], 1)
        self.assertEqual(report['counts']['future_row'], 0)
        report = inspect_history([row('2026-12-15', '111111'), row('2026-12-16', '222222')],
                                 generation_day='2026-12-15', target_date='2026-12-16')
        self.assertEqual([r['date'] for r in report['used']], ['2026-12-15'])
        self.assertEqual(report['counts']['future_row'], 1)

    def test_generation_day_equal_to_target_still_excludes_target_date(self):
        report = inspect_history([row('2026-12-15', '111111'), row('2026-12-16', '222222')],
                                 generation_day='2026-12-16', target_date='2026-12-16')
        self.assertEqual([r['date'] for r in report['used']], ['2026-12-15'])
        self.assertEqual(report['counts']['future_row'], 1)

    def test_bad_generation_day_or_target_date_raises(self):
        for kwargs in ({'generation_day': '2026-13-01', 'target_date': TARGET},
                       {'generation_day': GEN, 'target_date': '16/12/2026'},
                       {'generation_day': None, 'target_date': TARGET},
                       {'generation_day': GEN, 'target_date': 20261216}):
            with self.subTest(kwargs=kwargs), self.assertRaises(SwarmDataError):
                inspect_history([], **kwargs)


class InspectHistoryPrizeTests(unittest.TestCase):
    def test_incomplete_prize1_values_are_dropped(self):
        bad_prizes = [None, '12345', '1234567', 'abcdef', 123456, '', '123 45', '12345\n', '１２３４５６']
        rows = [row('2026-12-%02d' % (1 + i), prize) for i, prize in enumerate(bad_prizes)]
        report = inspect_history(rows, generation_day=GEN, target_date=TARGET)
        self.assertEqual(report['counts']['incomplete_number'], len(bad_prizes))
        self.assertEqual(report['draws'], 0)
        self.assertEqual(issue_kinds(report), ['incomplete_number'] * len(bad_prizes))
        self.assertEqual([item['date'] for item in report['issues']],
                         ['2026-12-%02d' % (1 + i) for i in range(len(bad_prizes))])

    def test_leading_zero_prize_is_kept_counted_and_string_typed(self):
        report = inspect_history([row('2026-12-10', '012345'), row('2026-12-11', '123456')],
                                 generation_day=GEN, target_date=TARGET)
        self.assertEqual(report['leading_zero_rows'], 1)
        self.assertEqual(report['counts']['leading_zero'], 1)
        self.assertEqual(report['counts']['incomplete_number'], 0)
        self.assertEqual(issue_kinds(report), [])
        self.assertEqual(report['used'][0], {'date': '2026-12-10', 'prize1': '012345'})
        self.assertIsInstance(report['used'][0]['prize1'], str)

    def test_leading_zero_on_dropped_rows_is_not_counted(self):
        report = inspect_history([row(TARGET, '001234'), row('2026-12-10', '01234'),
                                  row('2026-12-11', '000000')],
                                 generation_day=GEN, target_date=TARGET)
        self.assertEqual(report['leading_zero_rows'], 1)
        self.assertEqual(report['counts']['leading_zero'], 1)
        self.assertEqual(report['counts']['future_row'], 1)
        self.assertEqual(report['counts']['incomplete_number'], 1)
        self.assertEqual([r['prize1'] for r in report['used']], ['000000'])

    def test_used_excludes_rejected_rows(self):
        rows = [
            row('2026-12-01', '012345'),
            row('2026-12-02', '999999'),
            row('bad-date', '111111'),
            row(TARGET, '222222'),
            row('2026-12-03', '12345'),
        ]
        report = inspect_history(rows, generation_day=GEN, target_date=TARGET)
        self.assertEqual(report['used'], [{'date': '2026-12-01', 'prize1': '012345'},
                                          {'date': '2026-12-02', 'prize1': '999999'}])
        self.assertEqual(report['draws'], 2)
        self.assertEqual(report['counts'], {'invalid_date': 1, 'future_row': 1,
                                            'incomplete_number': 1, 'leading_zero': 1})

    def test_non_mapping_rows_raise(self):
        for bad in (None, 'row', ['2026-12-10', '123456'], 7):
            with self.subTest(bad=bad), self.assertRaises(SwarmDataError):
                inspect_history([bad], generation_day=GEN, target_date=TARGET)


class InspectHistoryFingerprintTests(unittest.TestCase):
    def test_fingerprint_is_sha256_of_dumps_of_used(self):
        report = inspect_history([row('2026-12-05', '012345'), row('2026-12-01', '654321')],
                                 generation_day=GEN, target_date=TARGET)
        expected = hashlib.sha256(swarm_store.dumps(report['used']).encode()).hexdigest()
        self.assertEqual(report['fingerprint'], expected)

    def test_fingerprint_is_deterministic_and_input_order_independent(self):
        first = inspect_history([row('2026-12-01', '111111'), row('2026-12-02', '222222')],
                                generation_day=GEN, target_date=TARGET)
        again = inspect_history([row('2026-12-01', '111111'), row('2026-12-02', '222222')],
                                generation_day=GEN, target_date=TARGET)
        shuffled = inspect_history([{'date': '2026-12-02', 'prize1': '222222'},
                                    {'date': '2026-12-01', 'prize1': '111111'}],
                                   generation_day=GEN, target_date=TARGET)
        self.assertEqual(first['fingerprint'], again['fingerprint'])
        self.assertEqual(first['fingerprint'], shuffled['fingerprint'])

    def test_fingerprint_changes_when_a_used_row_changes(self):
        base = inspect_history([row('2026-12-01', '111111'), row('2026-12-02', '222222')],
                               generation_day=GEN, target_date=TARGET)
        changed_prize = inspect_history([row('2026-12-01', '111111'), row('2026-12-02', '222223')],
                                        generation_day=GEN, target_date=TARGET)
        changed_date = inspect_history([row('2026-12-01', '111111'), row('2026-12-03', '222222')],
                                       generation_day=GEN, target_date=TARGET)
        added_row = inspect_history([row('2026-12-01', '111111'), row('2026-12-02', '222222'),
                                     row('2026-12-03', '333333')],
                                    generation_day=GEN, target_date=TARGET)
        fingerprints = {base['fingerprint'], changed_prize['fingerprint'],
                        changed_date['fingerprint'], added_row['fingerprint']}
        self.assertEqual(len(fingerprints), 4)

    def test_fingerprint_excludes_future_and_rejected_rows(self):
        kept = [row('2026-12-01', '111111'), row('2026-12-02', '222222')]
        clean = inspect_history(kept, generation_day=GEN, target_date=TARGET)
        noisy = inspect_history(kept + [row(TARGET, '999999'), row('2026-12-20', '888888'),
                                        row('bad-date', '777777'), row('2026-12-03', '12345')],
                                generation_day=GEN, target_date=TARGET)
        self.assertEqual(clean['fingerprint'], noisy['fingerprint'])
        self.assertEqual(clean['used'], noisy['used'])
        self.assertEqual(clean['draws'], noisy['draws'])
        self.assertEqual(len(noisy['issues']), 4)
        self.assertNotIn('999999', [r['prize1'] for r in noisy['used']])

    def test_rows_after_generation_day_never_enter_used_or_fingerprint(self):
        history = [row('2026-12-10', '111111'), row('2026-12-14', '222222')]
        leaked = history + [row('2026-12-16', '333333'), row('2026-12-19', '444444')]
        clean = inspect_history(history, generation_day=GEN, target_date='2026-12-20')
        cut = inspect_history(leaked, generation_day=GEN, target_date='2026-12-20')
        self.assertEqual(clean['fingerprint'], cut['fingerprint'])
        self.assertEqual(cut['counts']['future_row'], 2)
        self.assertEqual(cut['used'], clean['used'])


if __name__ == '__main__':
    unittest.main()
