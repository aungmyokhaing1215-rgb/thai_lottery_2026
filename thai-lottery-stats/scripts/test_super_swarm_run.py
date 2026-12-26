"""Synthetic end-to-end tests for the Super Swarm `run` pipeline.

30 fake history rows + temp sqlite (patched `swarm_store.DB`); `call=None` unless a test
injects a fake callable. No network, no LLM/API calls, no real draw data.
"""
import hashlib
import json
import random
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import numpy as np

import swarm_data
import swarm_debate
import swarm_roster
import swarm_select
import swarm_stats
import swarm_store
import super_swarm
from thai_time import THAILAND_TZ

NOW = datetime(2026, 12, 23, 9, 30, tzinfo=THAILAND_TZ)
TARGET = '2027-01-02'
OTHER_TARGET = '2027-01-16'
FAILING_TARGET = '2027-02-01'
SHORT_TARGET = '2027-03-01'
ALL_ROLE_PAIRS = {(team['id'], role_id) for team in swarm_roster.TEAMS for role_id in team['roles']}


def synthetic_rows(count=30, start='2026-01-01', seed=20261223):
    rng = random.Random(seed)
    first = datetime.fromisoformat(start).date()
    return [{'date': (first + timedelta(days=i)).isoformat(),
             'prize1': f'{rng.randrange(1_000_000):06d}'} for i in range(count)]


def fake_call(role_id, prompt, round_no):
    """One fake model: round 0 -> a hypothesis array, every debate round -> one valid vote."""
    if round_no == 0:
        return json.dumps([{
            'statement': 'หลักแรกมักเป็นเลขที่พบบ่อยในช่วงสิบงวดก่อน',
            'kind': 'freq_position',
            'params': {'position': 0, 'window': 10},
            'data_used': '30 งวด',
            'rationale': 'ทดสอบ',
            'metric': 'digit_accuracy',
            'fail_if': 'digit_accuracy <= 0.10',
        }], ensure_ascii=False)
    return json.dumps({'vote': 'support', 'reason': 'ok', 'evidence_code': 'T-walkforward'})


class RunCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='t5-swarm-run-')
        self.addCleanup(self._tmp.cleanup)
        self.db_path = Path(self._tmp.name) / 'super_swarm.sqlite3'
        patcher = mock.patch.object(swarm_store, 'DB', self.db_path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _run(self, target=TARGET, **overrides):
        kwargs = dict(rows=synthetic_rows(), now=NOW, min_history=20, wf_window=25,
                      n_shuffles=1, n_no_signal=1)
        kwargs.update(overrides)
        return super_swarm.run(target, **kwargs)

    def _query(self, sql, params=()):
        with swarm_store.connection() as db:
            return [tuple(row) for row in db.execute(sql, params).fetchall()]


class RunWithoutCallTest(RunCase):
    def test_run_without_call_uses_random_control_and_skips_llm_steps(self):
        report = self._run()
        self.assertTrue(report['ok'])
        self.assertEqual(report['target_date'], TARGET)
        self.assertTrue(report['run_id'])
        self.assertEqual(report['data']['draws'], 30)
        self.assertEqual(len(report['data']['fingerprint']), 64)

        selection = report['selection']
        self.assertEqual(set(selection), {'numbers', 'source', 'rationale', 'gate_pass'})
        self.assertEqual(selection['source'], 'random_control')
        self.assertFalse(selection['gate_pass'])
        self.assertEqual(selection['rationale'], swarm_select.FALLBACK_RATIONALe)
        self.assertEqual(swarm_select.validate_numbers(selection['numbers']), selection['numbers'])
        self.assertEqual(selection['numbers'], swarm_select.select(TARGET)['numbers'])

        self.assertIsNone(report['hypotheses'])
        self.assertIsNone(report['debate'])

        lock = report['lock']
        self.assertTrue(lock['created'])
        record = lock['record']
        self.assertEqual(record['target_date'], TARGET)
        self.assertEqual(record['numbers'], selection['numbers'])
        self.assertEqual(record['source'], 'random_control')
        self.assertEqual(record['rationale'], swarm_select.FALLBACK_RATIONALe)
        self.assertEqual(record['run_id'], report['run_id'])
        self.assertEqual(record['data_fingerprint'], report['data']['fingerprint'])
        self.assertEqual(record['pipeline_version'], swarm_store.PIPELINE_VERSION)
        self.assertEqual(len(record['control']), 5)
        self.assertEqual(len(record['control_seeds']), 32)
        self.assertTrue(all(isinstance(seed, str) for seed in record['control_seeds']))

        seed = int(hashlib.sha256(f'super-swarm:{TARGET}'.encode()).hexdigest()[:12], 16)
        wf = report['walkforward']
        self.assertEqual(wf['seed'], seed)
        self.assertEqual(wf['draws'], 5)
        self.assertEqual(wf['records_count'], 25)
        self.assertEqual(wf['settings'], {'min_history': 20, 'window': 25})
        self.assertEqual(sum(wf['matched_counts']), 5)
        self.assertAlmostEqual(wf['expected'], 5 * swarm_stats.EXPECTED_PER_DRAW)
        ctl = report['negative_control']
        self.assertEqual(ctl['n_shuffles'], 1)
        self.assertEqual(ctl['n_no_signal'], 1)
        self.assertEqual(len(ctl['control_draw_hits']['shuffle']), 1)
        self.assertEqual(len(ctl['control_draw_hits']['no_signal']), 1)
        self.assertEqual(ctl['main_draw_hits'], wf['draw_hits'])
        self.assertIn(ctl['verdict'], ('controls_do_not_show_signal', 'cannot_support_superiority'))

        results = report['results']
        self.assertEqual(results['draws'], 0)
        self.assertEqual(results['pending'], 1)
        self.assertEqual(results['control_hit_draws'], 0)
        self.assertIsNone(results['hit_rate'])
        self.assertIsNone(results['ci95'])

        events = self._query(
            'SELECT team_id, role_id, status, summary FROM swarm_team_events WHERE target_date=?',
            (TARGET,))
        self.assertEqual(len(events), 20)
        self.assertEqual({(team, role) for team, role, _, _ in events}, ALL_ROLE_PAIRS)
        statuses = {(team, role): status for team, role, status, _ in events}
        self.assertEqual(statuses[('data', 'data_quality_inspector')], 'ok')
        self.assertEqual(statuses[('data', 'chronology_inspector')], 'ok')
        self.assertEqual(statuses[('leakage', 'feature_leakage_auditor')], 'ok')
        self.assertEqual(statuses[('walkforward', 'backtest_engineer')], 'ok')
        self.assertEqual(statuses[('comparison', 'uniform_baseline_statistician')], 'ok')
        self.assertEqual(statuses[('challenge', 'false_positive_tester')], 'ok')
        self.assertEqual(statuses[('selection', 'result_combiner')], 'ok')
        self.assertEqual(statuses[('lock', 'storage_engineer')], 'ok')
        self.assertEqual(statuses[('live_results', 'ui_engineer')], 'ok')
        for team_id, role_id in (('hypothesis', 'pattern_explorer'),
                                 ('hypothesis', 'experiment_designer'),
                                 ('debate', 'debate_moderator'),
                                 ('debate', 'evidence_inspector')):
            self.assertEqual(statuses[(team_id, role_id)], 'skipped')
        summaries = {(team, role): summary for team, role, _, summary in events}
        self.assertEqual(summaries[('hypothesis', 'pattern_explorer')], 'skipped_no_call')
        self.assertEqual(summaries[('debate', 'debate_moderator')], 'skipped_no_call')
        self.assertTrue(all(summary for _, _, _, summary in events))

        tests = {tid: (kind, status, summary) for tid, kind, status, summary in self._query(
            'SELECT tid, kind, status, summary FROM swarm_tests WHERE target_date=?', (TARGET,))}
        self.assertEqual(set(tests), {'T-data', 'T-baseline', 'T-walkforward', 'T-controls',
                                      'T-hypotheses', 'T-debate'})
        self.assertEqual(tests['T-data'][:2], ('data', 'ok'))
        self.assertEqual(tests['T-data'][2],
                         f"30 งวด · fingerprint {report['data']['fingerprint'][:12]}")
        self.assertEqual(tests['T-baseline'], ('baseline', 'ok', '32 seeds'))
        self.assertEqual(tests['T-walkforward'][:2], ('walkforward', 'ok'))
        self.assertEqual(tests['T-walkforward'][2],
                         f"draw_hits {wf['draw_hits']}/{wf['draws']} · expected {wf['expected']:.6g}")
        self.assertEqual(tests['T-controls'], ('negative_control', 'ok', ctl['verdict']))
        self.assertEqual(tests['T-hypotheses'], ('hypothesis', 'skipped', 'skipped_no_call'))
        self.assertEqual(tests['T-debate'], ('debate', 'skipped', 'skipped_no_call'))

        runs = self._query('SELECT target_date, run_id, status FROM swarm_runs')
        self.assertEqual(runs, [(TARGET, report['run_id'], 'done')])

    def test_second_run_same_target_returns_existing_lock(self):
        first = self._run()
        second = self._run()
        self.assertTrue(first['lock']['created'])
        self.assertFalse(second['lock']['created'])
        self.assertEqual(second['lock']['record'], first['lock']['record'])
        self.assertEqual(second['selection']['numbers'], first['selection']['numbers'])
        self.assertEqual(second['lock']['record']['locked_at'], first['lock']['record']['locked_at'])
        self.assertEqual(second['lock']['record']['run_id'], first['run_id'])
        self.assertEqual(super_swarm.get_prediction(TARGET), first['lock']['record'])
        self.assertEqual(self._query('SELECT COUNT(*) FROM swarm_predictions')[0][0], 1)
        self.assertEqual(self._query('SELECT COUNT(*) FROM swarm_team_events')[0][0], 20)
        self.assertEqual(self._query('SELECT COUNT(*) FROM swarm_tests')[0][0], 6)
        self.assertEqual(self._query('SELECT COUNT(*) FROM swarm_runs')[0][0], 1)


class RunWithCallTest(RunCase):
    def test_run_with_fake_call_records_hypotheses_and_debate(self):
        report = self._run(target=OTHER_TARGET, call=fake_call, rows=synthetic_rows(seed=777))
        self.assertTrue(report['ok'])
        self.assertEqual(report['target_date'], OTHER_TARGET)

        hypotheses = report['hypotheses']
        self.assertIsNotNone(hypotheses)
        self.assertEqual(len(hypotheses), 1)
        item = hypotheses[0]
        self.assertEqual(item['hid'], 'H-1')
        self.assertEqual(item['kind'], 'freq_position')
        self.assertIn(item['status'], ('passed', 'failed'))
        self.assertEqual(item['status'], 'passed' if item['result']['passed'] else 'failed')
        self.assertIsInstance(item['result']['digit_accuracy'], float)

        debate = report['debate']
        self.assertIsNotNone(debate)
        self.assertEqual(len(debate['rounds']), swarm_debate.ROUNDS)
        self.assertEqual([entry['round'] for entry in debate['rounds']],
                         list(range(1, swarm_debate.ROUNDS + 1)))
        self.assertEqual(debate['tally'], {'support': 200, 'reject': 0, 'abstain': 0})
        self.assertEqual(debate['verdict'], 'support')
        first_votes = debate['rounds'][0]['votes']
        self.assertEqual(len(first_votes), len(swarm_roster.ROLE_IDS))
        self.assertTrue(all(vote['vote'] == 'support' for vote in first_votes))
        self.assertTrue(all(vote['evidence_code'] == 'T-walkforward' for vote in first_votes))

        votes = self._query(
            'SELECT COUNT(*), MIN(round), MAX(round) FROM swarm_debate_votes WHERE target_date=?',
            (OTHER_TARGET,))
        self.assertEqual(votes, [(200, 1, 10)])
        self.assertEqual(self._query(
            'SELECT DISTINCT vote FROM swarm_debate_votes WHERE target_date=?', (OTHER_TARGET,)),
            [('support',)])

        saved = self._query(
            'SELECT hid, status FROM swarm_hypotheses WHERE target_date=?', (OTHER_TARGET,))
        self.assertEqual(saved, [('H-1', item['status'])])

        tests = {tid: (kind, status, summary) for tid, kind, status, summary in self._query(
            'SELECT tid, kind, status, summary FROM swarm_tests WHERE target_date=?', (OTHER_TARGET,))}
        self.assertEqual(tests['T-hypotheses'][:2], ('hypothesis', 'ok'))
        passed = 1 if item['status'] == 'passed' else 0
        self.assertEqual(tests['T-hypotheses'][2], f'{passed}/1 ผ่าน')
        self.assertEqual(tests['T-debate'][:2], ('debate', 'ok'))
        self.assertTrue(tests['T-debate'][2].startswith('support · '))

        events = {(team, role): status for team, role, status in self._query(
            'SELECT team_id, role_id, status FROM swarm_team_events WHERE target_date=?',
            (OTHER_TARGET,))}
        self.assertEqual(events[('hypothesis', 'pattern_explorer')], 'ok')
        self.assertEqual(events[('hypothesis', 'experiment_designer')], 'ok')
        self.assertEqual(events[('debate', 'debate_moderator')], 'ok')
        self.assertEqual(events[('debate', 'evidence_inspector')], 'ok')

        wf, ctl = report['walkforward'], report['negative_control']
        expected_gate = bool(wf['draw_hits'] > 0 and ctl['verdict'] != 'cannot_support_superiority')
        self.assertEqual(report['selection']['gate_pass'], expected_gate)
        if not expected_gate:
            self.assertEqual(report['selection']['source'], 'random_control')
        self.assertTrue(report['lock']['created'])

    def test_call_failure_is_recorded_as_failed(self):
        def broken_call(role_id, prompt, round_no):
            raise RuntimeError('model down')

        report = self._run(target=FAILING_TARGET, call=broken_call, rows=synthetic_rows(seed=99))
        self.assertTrue(report['ok'])
        self.assertIsNone(report['hypotheses'])
        self.assertIsNone(report['debate'])
        tests = {tid: (status, summary) for tid, status, summary in self._query(
            'SELECT tid, status, summary FROM swarm_tests WHERE target_date=?', (FAILING_TARGET,))}
        self.assertEqual(tests['T-hypotheses'], ('failed', 'ล้มเหลว: RuntimeError'))
        self.assertEqual(tests['T-debate'], ('failed', 'ล้มเหลว: RuntimeError'))
        events = {(team, role): status for team, role, status in self._query(
            'SELECT team_id, role_id, status FROM swarm_team_events WHERE target_date=?',
            (FAILING_TARGET,))}
        self.assertEqual(events[('hypothesis', 'pattern_explorer')], 'failed')
        self.assertEqual(events[('hypothesis', 'experiment_designer')], 'failed')
        self.assertEqual(events[('debate', 'debate_moderator')], 'failed')
        self.assertEqual(events[('debate', 'evidence_inspector')], 'failed')
        self.assertEqual(self._query('SELECT COUNT(*) FROM swarm_debate_votes')[0][0], 0)
        self.assertTrue(report['lock']['created'])


class RunEdgeCaseTest(RunCase):
    def test_short_history_skips_walk_forward_and_controls(self):
        report = self._run(target=SHORT_TARGET, rows=synthetic_rows(10))
        self.assertTrue(report['ok'])
        self.assertEqual(report['data']['draws'], 10)
        self.assertIsNone(report['walkforward'])
        self.assertIsNone(report['negative_control'])
        self.assertEqual(report['selection']['source'], 'random_control')
        self.assertEqual(report['selection']['numbers'], swarm_select.select(SHORT_TARGET)['numbers'])

        tests = {tid: (status, summary) for tid, status, summary in self._query(
            'SELECT tid, status, summary FROM swarm_tests WHERE target_date=?', (SHORT_TARGET,))}
        self.assertEqual(tests['T-walkforward'], ('skipped', 'ข้อมูลไม่พอสำหรับ walk-forward'))
        self.assertEqual(tests['T-controls'], ('skipped', 'ข้อมูลไม่พอสำหรับ walk-forward'))
        self.assertEqual(tests['T-hypotheses'], ('skipped', 'skipped_no_call'))
        self.assertEqual(tests['T-debate'], ('skipped', 'skipped_no_call'))

        events = {(team, role): status for team, role, status in self._query(
            'SELECT team_id, role_id, status FROM swarm_team_events WHERE target_date=?',
            (SHORT_TARGET,))}
        self.assertEqual(events[('walkforward', 'backtest_engineer')], 'skipped')
        self.assertEqual(events[('walkforward', 'replication_inspector')], 'skipped')
        self.assertEqual(events[('challenge', 'false_positive_tester')], 'skipped')
        self.assertEqual(events[('comparison', 'uniform_baseline_statistician')], 'ok')
        self.assertEqual(events[('comparison', 'metrics_inspector')], 'skipped')
        self.assertEqual(events[('data', 'data_quality_inspector')], 'ok')
        self.assertEqual(len(events), 20)

    def test_run_accepts_explicit_db_connection(self):
        with swarm_store.connection(self.db_path) as conn:
            report = super_swarm.run(SHORT_TARGET, rows=synthetic_rows(12), now=NOW, db=conn)
        self.assertTrue(report['ok'])
        self.assertEqual(report['data']['draws'], 12)
        self.assertEqual(super_swarm.get_prediction(SHORT_TARGET)['numbers'],
                         report['selection']['numbers'])

    def test_invalid_target_raises_value_error(self):
        for bad in ('2027-1-2', 'bad', '2027-02-30', '', None, 20270102):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    super_swarm.run(bad, rows=synthetic_rows(5), now=NOW)
        self.assertEqual(self._query('SELECT COUNT(*) FROM swarm_predictions')[0][0], 0)

    def test_duplicate_dates_propagate_data_error(self):
        rows = synthetic_rows(5)
        rows.append(dict(rows[0]))
        with self.assertRaises(swarm_data.SwarmDataError):
            self._run(target=SHORT_TARGET, rows=rows)
        self.assertIsNone(super_swarm.get_prediction(SHORT_TARGET))

    def test_default_row_loader_is_used_and_errors_become_empty_history(self):
        with mock.patch.object(super_swarm.draw_history, 'load_existing_history',
                               return_value=synthetic_rows(10)) as loader:
            report = super_swarm.run(SHORT_TARGET, now=NOW)
        loader.assert_called_once_with()
        self.assertEqual(report['data']['draws'], 10)

        with mock.patch.object(super_swarm.draw_history, 'load_existing_history',
                               side_effect=OSError('no cache')):
            report = super_swarm.run(FAILING_TARGET, now=NOW)
        self.assertTrue(report['ok'])
        self.assertEqual(report['data']['draws'], 0)
        self.assertIsNone(report['walkforward'])
        self.assertEqual(report['selection']['source'], 'random_control')


class FrequencyProbsTest(unittest.TestCase):
    def test_shape_and_laplace_smoothing(self):
        probs = super_swarm.frequency_probs(['123456', '654321'])
        self.assertEqual(probs.shape, (6, 10))
        self.assertTrue(np.allclose(probs.sum(axis=1), 1.0))
        self.assertTrue(np.all(probs > 0))
        self.assertAlmostEqual(float(probs[0, 1]), 2 / 12)
        self.assertAlmostEqual(float(probs[0, 6]), 2 / 12)
        self.assertAlmostEqual(float(probs[0, 0]), 1 / 12)
        self.assertAlmostEqual(float(probs[5, 1]), 2 / 12)
        self.assertAlmostEqual(float(probs[5, 6]), 2 / 12)

    def test_empty_history_is_uniform(self):
        probs = super_swarm.frequency_probs([])
        self.assertTrue(np.allclose(probs, np.full((6, 10), 0.1)))

    def test_uses_only_last_sixty_records(self):
        records = ['000000'] * 10 + ['111111'] * 60
        probs = super_swarm.frequency_probs(records)
        self.assertTrue(np.allclose(probs, super_swarm.frequency_probs(['111111'] * 60)))
        self.assertAlmostEqual(float(probs[0, 1]), 61 / 70)

    def test_rejects_bad_records(self):
        for bad in (['12345'], ['abcdef'], [123456], [None], None, '123456'):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    super_swarm.frequency_probs(bad)

    def test_predictor_returns_five_distinct_tickets_deterministically(self):
        history = ['123456', '654321'] * 6
        tickets = super_swarm.predictor(history, 99)
        self.assertEqual(len(tickets), 5)
        self.assertEqual(swarm_select.validate_numbers(tickets), tickets)
        self.assertEqual(tickets, super_swarm.predictor(history, 99))


if __name__ == '__main__':
    unittest.main(verbosity=2)
