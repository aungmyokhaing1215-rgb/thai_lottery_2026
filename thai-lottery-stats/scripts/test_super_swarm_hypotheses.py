"""Synthetic-only tests for swarm_hypotheses (work item 2): fake callables, temp sqlite only."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import swarm_hypotheses as hyp
import swarm_store


def base_item(**overrides):
    item = {
        'statement': 'หลักแรกออกบ่อยกว่าหลักอื่นใน 10 งวดล่าสุด',
        'kind': 'freq_position',
        'params': {'position': 0, 'window': 10},
    }
    item.update(overrides)
    return item


# position 0: predictable digit; position 5: ties resolve to 0 and never match
RECORDS = ['123450', '123451', '123452', '723453', '723454', '723455']


class ValidateAndParseTests(unittest.TestCase):
    def test_validate_fills_defaults_and_keeps_custom_texts(self):
        out = hyp.validate(base_item())
        self.assertEqual(out['metric'], 'digit_accuracy')
        self.assertEqual(out['fail_if'], 'digit_accuracy <= 0.10')
        self.assertEqual(out['data_used'], '')
        self.assertEqual(out['rationale'], '')
        self.assertEqual(out['params'], {'position': 0, 'window': 10})
        self.assertNotIn('hid', out)
        custom = hyp.validate(base_item(metric='digit_accuracy', fail_if='digit_accuracy <= 0.05',
                                        data_used='synthetic', rationale='เหตุผล'))
        self.assertEqual(custom['fail_if'], 'digit_accuracy <= 0.05')
        self.assertEqual(custom['data_used'], 'synthetic')
        self.assertEqual(custom['rationale'], 'เหตุผล')

    def test_validate_accepts_boundaries_and_rejects_bad_shape(self):
        for position in (0, 5):
            for window in (5, 60):
                hyp.validate(base_item(params={'position': position, 'window': window}))
        bad_items = [
            ['not', 'a', 'dict'],
            base_item(statement=''),
            base_item(statement='   '),
            base_item(statement=123),
            base_item(kind='markov_chain'),
            base_item(kind=None),
            base_item(params=None),
            base_item(params=['position', 'window']),
            base_item(params={'position': -1, 'window': 10}),
            base_item(params={'position': 6, 'window': 10}),
            base_item(params={'position': True, 'window': 10}),
            base_item(params={'position': 1.0, 'window': 10}),
            base_item(params={'position': '1', 'window': 10}),
            base_item(params={'position': 0, 'window': 4}),
            base_item(params={'position': 0, 'window': 61}),
            base_item(params={'position': 0, 'window': True}),
            base_item(params={'position': 0}),
            base_item(params={'window': 10}),
            base_item(rationale=['bad']),
            base_item(hid=7),
        ]
        for item in bad_items:
            with self.assertRaises(ValueError, msg=repr(item)):
                hyp.validate(item)

    def test_validate_strips_blank_hid_and_keeps_real_hid(self):
        self.assertNotIn('hid', hyp.validate(base_item(hid='  ')))
        self.assertNotIn('hid', hyp.validate(base_item(hid=None)))
        self.assertEqual(hyp.validate(base_item(hid=' H-4 '))['hid'], 'H-4')

    def test_parse_accepts_plain_fenced_and_prose_wrapped_arrays(self):
        payload = [base_item()]
        plain = json.dumps(payload, ensure_ascii=False)
        for raw in (
            plain,
            '```json\n' + plain + '\n```',
            '```\n' + plain + '\n```',
            'นี่คือสมมติฐาน: ' + plain + ' จบ',
        ):
            self.assertEqual(hyp.parse(raw), payload, msg=raw[:40])

    def test_parse_rejects_empty_invalid_and_non_array(self):
        for raw in ('', '   ', None, 'not json', '{"statement": "x"}',
                    '[{"statement": "x"}, 2]', '[1, 2, 3]', '{"broken": '):
            with self.assertRaises(ValueError, msg=repr(raw)):
                hyp.parse(raw)
        self.assertEqual(hyp.parse('[]'), [])


class ProposeTests(unittest.TestCase):
    def test_propose_calls_pattern_explorer_and_assigns_hids(self):
        calls = []

        def fake_call(role, prompt, round_no):
            calls.append((role, prompt, round_no))
            return json.dumps([
                base_item(),
                base_item(statement='หลักสุดท้าย', params={'position': 5, 'window': 60},
                          data_used='synthetic', rationale='ทดสอบ'),
            ], ensure_ascii=False)

        items = hyp.propose('2026-12-25', call=fake_call, stats='10 งวดล่าสุด')
        self.assertEqual(len(items), 2)
        self.assertEqual([item['hid'] for item in items], ['H-1', 'H-2'])
        self.assertEqual([item['statement'] for item in items],
                         ['หลักแรกออกบ่อยกว่าหลักอื่นใน 10 งวดล่าสุด', 'หลักสุดท้าย'])
        self.assertEqual(items[1]['data_used'], 'synthetic')
        self.assertEqual(len(calls), 1)
        role, prompt, round_no = calls[0]
        self.assertEqual(role, 'pattern_explorer')
        self.assertEqual(round_no, 0)
        for needle in ('2026-12-25', 'freq_position', 'JSON array', '2–4', '10 งวดล่าสุด',
                       'position', 'window', 'fail_if'):
            self.assertIn(needle, prompt)

    def test_propose_keeps_explicit_hids_and_avoids_collisions(self):
        def fake_call(role, prompt, round_no):
            return json.dumps([
                base_item(hid='H-2'),
                base_item(),
                base_item(),
            ], ensure_ascii=False)

        items = hyp.propose('2026-12-25', call=fake_call)
        self.assertEqual([item['hid'] for item in items], ['H-2', 'H-3', 'H-4'])
        self.assertEqual(len({item['hid'] for item in items}), 3)

    def test_propose_rejects_invalid_model_output(self):
        with self.assertRaises(ValueError):
            hyp.propose('2026-12-25', call=lambda role, prompt, round_no: 'not json')
        with self.assertRaises(ValueError):
            hyp.propose('2026-12-25',
                        call=lambda role, prompt, round_no: json.dumps([base_item(kind='bad')]))


class StoreAndEvaluateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='t4-')
        self.addCleanup(tmp.cleanup)
        self.db_path = Path(tmp.name) / 't4-hypotheses.sqlite3'
        self.target = '2026-12-25'
        self.items = [
            hyp.validate(base_item()),
            hyp.validate(base_item(statement='หลักสุดท้าย',
                                   params={'position': 5, 'window': 5})),
        ]

    def test_save_inserts_once_and_stores_defaults(self):
        with swarm_store.connection(self.db_path) as db:
            self.assertEqual(hyp.save(db, self.target, self.items), 2)
            self.assertEqual(hyp.save(db, self.target, self.items), 0)
            rows = db.execute(
                'SELECT hid, statement, kind, params, data_used, rationale, metric, fail_if, '
                'status, result, created_at FROM swarm_hypotheses WHERE target_date=? '
                'ORDER BY hid', (self.target,)).fetchall()
        self.assertEqual(len(rows), 2)
        first = rows[0]
        self.assertEqual(first['hid'], 'H-1')
        self.assertEqual(first['kind'], 'freq_position')
        self.assertEqual(json.loads(first['params']), {'position': 0, 'window': 10})
        self.assertEqual(first['data_used'], '')
        self.assertEqual(first['rationale'], '')
        self.assertEqual(first['metric'], 'digit_accuracy')
        self.assertEqual(first['fail_if'], 'digit_accuracy <= 0.10')
        self.assertEqual(first['status'], 'proposed')
        self.assertIsNone(first['result'])
        self.assertTrue(first['created_at'])
        self.assertEqual(rows[1]['hid'], 'H-2')

    def test_save_accepts_db_path_directly(self):
        self.assertEqual(hyp.save(self.db_path, self.target, self.items), 2)
        with swarm_store.connection(self.db_path) as db:
            count = db.execute(
                'SELECT COUNT(*) FROM swarm_hypotheses WHERE target_date=?',
                (self.target,)).fetchone()[0]
        self.assertEqual(count, 2)

    def test_evaluate_freq_position_counts_ties_and_threshold(self):
        passing = hyp.validate(base_item(params={'position': 0, 'window': 5}))
        result = hyp.evaluate(passing, RECORDS, min_history=2)
        self.assertEqual(result['trials'], 4)
        self.assertEqual(result['correct'], 1)
        self.assertAlmostEqual(result['digit_accuracy'], 0.25)
        self.assertTrue(result['passed'])
        self.assertEqual(result['measure'], 'digit_accuracy')
        self.assertEqual(result['fail_if'], 'digit_accuracy <= 0.10')

        failing = hyp.validate(base_item(params={'position': 5, 'window': 5}))
        failed = hyp.evaluate(failing, RECORDS, min_history=2)
        self.assertEqual(failed['trials'], 4)
        self.assertEqual(failed['correct'], 0)
        self.assertEqual(failed['digit_accuracy'], 0.0)
        self.assertFalse(failed['passed'])

        tie_records = ['500000', '300000', '300000']
        tie_rule = hyp.validate(base_item(params={'position': 0, 'window': 5}))
        tie = hyp.evaluate(tie_rule, tie_records, min_history=2)
        self.assertEqual(tie['trials'], 1)
        self.assertEqual(tie['correct'], 1)  # tie 5 vs 3 picks smallest digit 3
        self.assertEqual(tie['digit_accuracy'], 1.0)
        self.assertTrue(tie['passed'])

    def test_evaluate_handles_no_trials_and_json_params(self):
        rule = hyp.validate(base_item(params={'position': 0, 'window': 5}))
        empty = hyp.evaluate(rule, RECORDS[:2], min_history=2)
        self.assertEqual(empty['trials'], 0)
        self.assertEqual(empty['correct'], 0)
        self.assertEqual(empty['digit_accuracy'], 0.0)
        self.assertFalse(empty['passed'])
        as_json = {'kind': 'freq_position', 'params': json.dumps({'position': 0, 'window': 5}),
                   'fail_if': rule['fail_if']}
        result = hyp.evaluate(as_json, RECORDS, min_history=2)
        self.assertEqual(result['correct'], 1)
        self.assertEqual(result['fail_if'], 'digit_accuracy <= 0.10')

    def test_evaluate_rejects_bad_records_kind_and_min_history(self):
        rule = hyp.validate(base_item(params={'position': 0, 'window': 5}))
        for records in (['12345'], ['abcdef'], [123456], ['123456', None]):
            with self.assertRaises(ValueError):
                hyp.evaluate(rule, records, min_history=1)
        with self.assertRaises(ValueError):
            hyp.evaluate({'kind': 'unknown', 'params': {'position': 0, 'window': 5}}, RECORDS)
        with self.assertRaises(ValueError):
            hyp.evaluate(rule, RECORDS, min_history=-1)

    def test_evaluate_saved_flips_status_failed_and_passed(self):
        other = '2026-12-26'
        with swarm_store.connection(self.db_path) as db:
            self.assertEqual(hyp.save(db, self.target, self.items), 2)
            self.assertEqual(hyp.save(db, other, self.items), 2)
            rows = hyp.evaluate_saved(db, self.target, RECORDS, min_history=2)
            self.assertEqual(len(rows), 2)
            by_hid = {row['hid']: row for row in rows}
            self.assertEqual(by_hid['H-1']['status'], 'passed')
            self.assertTrue(by_hid['H-1']['result']['passed'])
            self.assertEqual(by_hid['H-1']['result']['correct'], 1)
            self.assertEqual(by_hid['H-1']['params'], {'position': 0, 'window': 10})
            self.assertEqual(by_hid['H-2']['status'], 'failed')
            self.assertFalse(by_hid['H-2']['result']['passed'])
            self.assertEqual(by_hid['H-2']['result']['correct'], 0)

            stored = db.execute(
                'SELECT hid, status, result FROM swarm_hypotheses WHERE target_date=? '
                'ORDER BY hid', (self.target,)).fetchall()
            self.assertEqual([row['status'] for row in stored], ['passed', 'failed'])
            self.assertEqual(json.loads(stored[0]['result'])['correct'], 1)
            self.assertFalse(json.loads(stored[1]['result'])['passed'])

            untouched = db.execute(
                'SELECT status, result FROM swarm_hypotheses WHERE target_date=?',
                (other,)).fetchall()
            self.assertEqual([row['status'] for row in untouched], ['proposed', 'proposed'])
            self.assertTrue(all(row['result'] is None for row in untouched))

            again = hyp.evaluate_saved(db, self.target, RECORDS, min_history=2)
            self.assertEqual([row['status'] for row in again], ['passed', 'failed'])

    def test_evaluate_saved_without_rows_returns_empty(self):
        with swarm_store.connection(self.db_path) as db:
            self.assertEqual(hyp.evaluate_saved(db, '2026-01-01', RECORDS, min_history=2), [])


if __name__ == '__main__':
    unittest.main()
