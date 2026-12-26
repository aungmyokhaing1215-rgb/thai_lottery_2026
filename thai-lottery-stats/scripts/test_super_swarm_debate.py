"""Synthetic-only tests for swarm_debate (work item 7): fake callables, temp sqlite only."""
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import omega_council
import swarm_debate as deb
import swarm_roster
import swarm_store

TARGET = '2026-12-25'
EVIDENCE = {'summary': 'ข้อมูลสรุปทดสอบ', 'codes': ['T-1', 'T-2']}
TWO_ROLES = ('data_quality_inspector', 'chronology_inspector')
NOW = datetime(2026, 12, 23, 9, 30)


class FakeCall:
    def __init__(self, responder):
        self.calls = []
        self.responder = responder

    def __call__(self, role_id, prompt, round_no):
        self.calls.append({'role_id': role_id, 'prompt': prompt, 'round': round_no})
        return self.responder(role_id, prompt, round_no)


class VoteParsingTests(unittest.TestCase):
    def test_tally_counts_strings_and_dicts_and_ignores_unknowns(self):
        votes = ['support', {'vote': 'support'}, {'vote': 'reject'}, {'vote': 'abstain'},
                 'abstain', {'vote': 'bogus'}, 'support', 'nonsense', None]
        self.assertEqual(deb.tally(votes), {'support': 3, 'reject': 1, 'abstain': 2})
        self.assertEqual(deb.tally([]), {'support': 0, 'reject': 0, 'abstain': 0})
        self.assertEqual(deb.tally(['SUPPORT', {'vote': ' Reject '}]),
                         {'support': 1, 'reject': 1, 'abstain': 0})

    def test_parse_vote_valid_payload_and_reason_truncation(self):
        raw = json.dumps({'vote': 'support', 'reason': 'ก' * 200, 'evidence_code': 'T-1'})
        parsed = deb.parse_vote(raw, ('T-1', 'T-2'))
        self.assertEqual(parsed['vote'], 'support')
        self.assertEqual(parsed['evidence_code'], 'T-1')
        self.assertEqual(len(parsed['reason']), 140)
        fenced = '```json\n' + json.dumps(
            {'vote': 'reject', 'reason': 'หลักฐานยังไม่พอ', 'evidence_code': 'T-2'},
            ensure_ascii=False) + '\n```'
        parsed = deb.parse_vote(fenced, ('T-1', 'T-2'))
        self.assertEqual(parsed, {'vote': 'reject', 'reason': 'หลักฐานยังไม่พอ',
                                  'evidence_code': 'T-2'})
        prose = 'ผลลัพธ์: ' + json.dumps(
            {'vote': 'abstain', 'reason': 'ไม่แน่ใจ', 'evidence_code': 'T-1'},
            ensure_ascii=False) + ' จบ'
        self.assertEqual(deb.parse_vote(prose, ('T-1',))['vote'], 'abstain')
        missing_reason = deb.parse_vote(
            json.dumps({'vote': 'support', 'evidence_code': 'T-1'}), ('T-1',))
        self.assertEqual(missing_reason['reason'], '')

    def test_parse_vote_invalid_json_becomes_abstain_invalid_response(self):
        for raw in ('not json', '{"vote": "support"', '', None, '[1, 2, 3]'):
            parsed = deb.parse_vote(raw, ('T-1',))
            self.assertEqual(parsed['vote'], 'abstain', msg=repr(raw))
            self.assertEqual(parsed['reason'], 'invalid_response', msg=repr(raw))
            self.assertIsNone(parsed['evidence_code'])

    def test_parse_vote_bad_vote_value_is_invalid_response(self):
        for payload in ({'vote': 'confirm', 'reason': 'ok', 'evidence_code': 'T-1'},
                        {'reason': 'ok', 'evidence_code': 'T-1'}):
            parsed = deb.parse_vote(json.dumps(payload), ('T-1',))
            self.assertEqual(parsed['vote'], 'abstain')
            self.assertEqual(parsed['reason'], 'invalid_response')
            self.assertEqual(parsed['evidence_code'], 'T-1')

    def test_parse_vote_bad_or_missing_evidence_code_is_invalid_evidence(self):
        cases = [
            ({'vote': 'support', 'reason': 'ok', 'evidence_code': 'X-9'}, 'X-9'),
            ({'vote': 'support', 'reason': 'ok'}, None),
            ({'vote': 'support', 'reason': 'ok', 'evidence_code': ''}, ''),
            ({'vote': 'support', 'reason': 'ok', 'evidence_code': 123}, None),
        ]
        for payload, code in cases:
            parsed = deb.parse_vote(json.dumps(payload), ('T-1',))
            self.assertEqual(parsed['vote'], 'abstain', msg=payload)
            self.assertEqual(parsed['reason'], 'invalid_evidence', msg=payload)
            self.assertEqual(parsed['evidence_code'], code, msg=payload)
        # default valid_codes=() accepts no evidence code
        parsed = deb.parse_vote(json.dumps({'vote': 'support', 'reason': 'ok',
                                            'evidence_code': 'T-1'}))
        self.assertEqual(parsed['vote'], 'abstain')
        self.assertEqual(parsed['reason'], 'invalid_evidence')


class RunDebateTests(unittest.TestCase):
    def test_default_roles_uses_roster_and_supports(self):
        fake = FakeCall(lambda role, prompt, rnd: json.dumps(
            {'vote': 'support', 'reason': f'เหตุผลรอบ {rnd}', 'evidence_code': 'T-1'},
            ensure_ascii=False))
        result = deb.run_debate(TARGET, call=fake, evidence=EVIDENCE)
        self.assertEqual(deb.ROUNDS, 10)
        self.assertEqual(len(result['rounds']), 10)
        self.assertEqual(len(fake.calls), 10 * len(swarm_roster.ROLE_IDS))
        self.assertEqual(tuple(v['role_id'] for v in result['rounds'][0]['votes']),
                         swarm_roster.ROLE_IDS)
        self.assertEqual(result['target_date'], TARGET)
        self.assertEqual(result['tally'], {'support': 200, 'reject': 0, 'abstain': 0})
        self.assertEqual(result['verdict'], 'support')

    def test_round_one_is_blind_round_two_has_prior_tally_phase_and_no_role_ids(self):
        def responder(role, prompt, rnd):
            letter = 'A' if role == 'data_quality_inspector' else 'B'
            vote = 'support' if role == 'data_quality_inspector' else 'reject'
            return json.dumps({'vote': vote, 'reason': f'เหตุผล {letter} รอบ {rnd}',
                               'evidence_code': 'T-1'}, ensure_ascii=False)

        fake = FakeCall(responder)
        result = deb.run_debate(TARGET, call=fake, evidence=EVIDENCE, roles=TWO_ROLES)
        self.assertEqual(len(fake.calls), 20)
        prompt1 = next(c['prompt'] for c in fake.calls
                       if c['round'] == 1 and c['role_id'] == TWO_ROLES[0])
        prompt2 = next(c['prompt'] for c in fake.calls
                       if c['round'] == 2 and c['role_id'] == TWO_ROLES[0])
        role_info = swarm_roster.ROLE_BY_ID[TWO_ROLES[0]]
        self.assertIn(role_info['label_th'], prompt1)
        self.assertIn(role_info['instruction'], prompt1)
        self.assertIn(EVIDENCE['summary'], prompt1)
        self.assertIn('ตอบ JSON เดียว {vote, reason, evidence_code}', prompt1)
        for forbidden in ('รอบก่อน', 'support', 'reject', 'abstain', 'เหตุผล A รอบ',
                          omega_council.PHASES[1]):
            self.assertNotIn(forbidden, prompt1)
        self.assertIn('รอบก่อน: support 1 / reject 1 / abstain 0', prompt2)
        self.assertIn(omega_council.PHASES[1], prompt2)
        self.assertIn('เหตุผล A รอบ 1', prompt2)
        self.assertIn('เหตุผล B รอบ 1', prompt2)
        for call in fake.calls:
            for role_id in TWO_ROLES:
                self.assertNotIn(role_id, call['prompt'])
        for round_entry in result['rounds']:
            self.assertEqual(round_entry['tally'],
                             {'support': 1, 'reject': 1, 'abstain': 0})
        self.assertEqual(result['tally'], {'support': 10, 'reject': 10, 'abstain': 0})
        self.assertEqual(result['verdict'], 'split')

    def test_prior_reasons_are_capped_at_three(self):
        roles = tuple(swarm_roster.ROLE_IDS[:4])
        reasons = ('เหตุผลหนึ่ง', 'เหตุผลสอง', 'เหตุผลสาม', 'เหตุผลสี่')
        mapping = dict(zip(roles, reasons))

        def responder(role, prompt, rnd):
            return json.dumps({'vote': 'support', 'reason': mapping[role],
                               'evidence_code': 'T-1'}, ensure_ascii=False)

        fake = FakeCall(responder)
        deb.run_debate(TARGET, call=fake, evidence=EVIDENCE, roles=roles)
        prompt2 = next(c['prompt'] for c in fake.calls
                       if c['round'] == 2 and c['role_id'] == roles[0])
        self.assertIn('เหตุผลหนึ่ง', prompt2)
        self.assertIn('เหตุผลสอง', prompt2)
        self.assertIn('เหตุผลสาม', prompt2)
        self.assertNotIn('เหตุผลสี่', prompt2)

    def test_ten_rounds_two_roles_store_twenty_rows_in_temp_db(self):
        tmp = tempfile.TemporaryDirectory(prefix='t4-')
        self.addCleanup(tmp.cleanup)
        db_path = Path(tmp.name) / 't4-debate.sqlite3'

        def responder(role, prompt, rnd):
            vote = 'support' if role == 'data_quality_inspector' else 'reject'
            return json.dumps({'vote': vote, 'reason': f'ความเห็นรอบ {rnd}',
                               'evidence_code': 'T-1'}, ensure_ascii=False)

        fake = FakeCall(responder)
        with swarm_store.connection(db_path) as db:
            result = deb.run_debate(TARGET, call=fake, evidence=EVIDENCE, roles=TWO_ROLES,
                                    db=db, now=NOW)
            rows = db.execute(
                'SELECT round, role_id, vote, reason, evidence_code, created_at '
                'FROM swarm_debate_votes WHERE target_date=? ORDER BY round, role_id',
                (TARGET,)).fetchall()
            self.assertEqual(len(rows), 20)
            self.assertEqual({row['vote'] for row in rows}, {'support', 'reject'})
            self.assertTrue(all(row['evidence_code'] == 'T-1' for row in rows))
            self.assertTrue(all(row['created_at'] == NOW.isoformat() for row in rows))
            self.assertEqual(result['verdict'], 'split')
            # rerun with same db keeps 20 rows (INSERT OR IGNORE)
            deb.run_debate(TARGET, call=fake, evidence=EVIDENCE, roles=TWO_ROLES,
                           db=db, now=NOW)
            count = db.execute(
                'SELECT COUNT(*) FROM swarm_debate_votes WHERE target_date=?',
                (TARGET,)).fetchone()[0]
            self.assertEqual(count, 20)
        self.assertEqual(len(fake.calls), 40)
        self.assertEqual(len(result['rounds']), 10)
        self.assertEqual(result['tally'], {'support': 10, 'reject': 10, 'abstain': 0})
        for round_entry in result['rounds']:
            self.assertEqual(set(round_entry), {'round', 'tally', 'votes'})
            self.assertEqual(len(round_entry['votes']), 2)
            self.assertEqual(round_entry['tally'],
                             {'support': 1, 'reject': 1, 'abstain': 0})
            for vote in round_entry['votes']:
                self.assertEqual(set(vote), {'role_id', 'vote', 'reason', 'evidence_code'})

    def test_run_debate_accepts_db_path_directly(self):
        tmp = tempfile.TemporaryDirectory(prefix='t4-')
        self.addCleanup(tmp.cleanup)
        db_path = Path(tmp.name) / 't4-debate-path.sqlite3'
        fake = FakeCall(lambda role, prompt, rnd: json.dumps(
            {'vote': 'support', 'reason': 'ok', 'evidence_code': 'T-1'}))
        run = deb.run_debate(TARGET, call=fake, evidence=EVIDENCE,
                             roles=('data_quality_inspector',), db=db_path)
        self.assertEqual(run['verdict'], 'support')
        with swarm_store.connection(db_path) as db:
            count = db.execute(
                'SELECT COUNT(*) FROM swarm_debate_votes WHERE target_date=?',
                (TARGET,)).fetchone()[0]
        self.assertEqual(count, 10)

    def test_verdict_support_and_reject(self):
        support = FakeCall(lambda role, prompt, rnd: json.dumps(
            {'vote': 'support', 'reason': 'เห็นด้วย', 'evidence_code': 'T-1'},
            ensure_ascii=False))
        result = deb.run_debate(TARGET, call=support, evidence=EVIDENCE,
                                roles=('data_quality_inspector',))
        self.assertEqual(result['tally'], {'support': 10, 'reject': 0, 'abstain': 0})
        self.assertEqual(result['verdict'], 'support')
        reject = FakeCall(lambda role, prompt, rnd: json.dumps(
            {'vote': 'reject', 'reason': 'ไม่เห็นด้วย', 'evidence_code': 'T-2'},
            ensure_ascii=False))
        result = deb.run_debate(TARGET, call=reject, evidence=EVIDENCE,
                                roles=('chronology_inspector',))
        self.assertEqual(result['tally'], {'support': 0, 'reject': 10, 'abstain': 0})
        self.assertEqual(result['verdict'], 'reject')

    def test_invalid_json_and_invalid_code_become_abstain(self):
        def responder(role, prompt, rnd):
            if role == 'data_quality_inspector':
                return 'not json'
            return json.dumps({'vote': 'support', 'reason': 'ok', 'evidence_code': 'X-9'})

        fake = FakeCall(responder)
        result = deb.run_debate(TARGET, call=fake, evidence=EVIDENCE, roles=TWO_ROLES)
        self.assertEqual(result['tally'], {'support': 0, 'reject': 0, 'abstain': 20})
        self.assertEqual(result['verdict'], 'split')
        first = result['rounds'][0]['votes']
        self.assertEqual(first[0], {'role_id': 'data_quality_inspector', 'vote': 'abstain',
                                    'reason': 'invalid_response', 'evidence_code': None})
        self.assertEqual(first[1], {'role_id': 'chronology_inspector', 'vote': 'abstain',
                                    'reason': 'invalid_evidence', 'evidence_code': 'X-9'})
        for round_entry in result['rounds']:
            self.assertEqual(round_entry['tally'],
                             {'support': 0, 'reject': 0, 'abstain': 2})

    def test_run_debate_without_db_leaves_default_db_untouched(self):
        default_db = Path(swarm_store.DB)
        existed = default_db.exists()
        fake = FakeCall(lambda role, prompt, rnd: json.dumps(
            {'vote': 'abstain', 'reason': 'ยังไม่พอ', 'evidence_code': 'T-1'},
            ensure_ascii=False))
        deb.run_debate(TARGET, call=fake, evidence=EVIDENCE,
                       roles=('data_quality_inspector',))
        self.assertEqual(default_db.exists(), existed)

    def test_run_debate_rejects_non_dict_evidence(self):
        for evidence in (None, 'text', ['T-1']):
            with self.assertRaises(ValueError):
                deb.run_debate(TARGET, call=lambda *args: '{}', evidence=evidence,
                               roles=('data_quality_inspector',))


if __name__ == '__main__':
    unittest.main()
