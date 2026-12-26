"""Route tests for the Super Swarm API — FastAPI `TestClient` (available in the runtime venv).

Temp sqlite only (patched `swarm_store.DB`), `super_swarm.run` stubbed where needed so
nothing reads `lottery_cache.csv`, no network, no real data. `TestClient` is used without
a `with` block, so the app lifespan (draw cache worker) never starts.
"""
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from fastapi.testclient import TestClient
except Exception:  # pragma: no cover - fallback documented in the module docstring
    TestClient = None

import main  # noqa: E402
import swarm_baseline  # noqa: E402
import swarm_roster  # noqa: E402
import swarm_stats  # noqa: E402
import swarm_store  # noqa: E402
import super_swarm  # noqa: E402
from thai_time import THAILAND_TZ  # noqa: E402

NUMBERS = ['123456', '234567', '345678', '456789', '567890']
CONTROL = ['012345', '023456', '034567', '045678', '056789']
CREATED_AT = '2026-12-23T09:30:00+07:00'
SIGNAL_NOW = datetime(2026, 12, 23, 9, 30, tzinfo=THAILAND_TZ)
FUTURE_TARGET = '2999-12-31'


class SuperSwarmApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if TestClient is None:
            raise unittest.SkipTest('fastapi.testclient TestClient is not importable')
        cls.client = TestClient(main.app)

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='t5-swarm-api-')
        self.addCleanup(self._tmp.cleanup)
        self.db_path = Path(self._tmp.name) / 'super_swarm.sqlite3'
        patcher = mock.patch.object(swarm_store, 'DB', self.db_path)
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('SUPER_SWARM_ENABLED', None)

    # ── routes ────────────────────────────────────────────────────────────

    def test_testclient_is_available(self):
        self.assertIsNotNone(TestClient)

    def test_routes_registered_in_openapi(self):
        paths = main.app.openapi()['paths']
        self.assertIn('/api/super-swarm/live', paths)
        self.assertIn('get', paths['/api/super-swarm/live'])
        self.assertIn('/api/super-swarm/results', paths)
        self.assertIn('get', paths['/api/super-swarm/results'])
        self.assertIn('/api/super-swarm/run', paths)
        self.assertIn('post', paths['/api/super-swarm/run'])

    # ── POST /api/super-swarm/run ─────────────────────────────────────────

    def test_run_forbidden_when_flag_disabled(self):
        response = self.client.post('/api/super-swarm/run', json={'date': '2027-01-02'})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json(), {'ok': False, 'error': 'super-swarm disabled'})

    def test_run_forbidden_when_flag_false_even_with_pipeline_stub(self):
        os.environ['SUPER_SWARM_ENABLED'] = '0'
        with mock.patch.object(super_swarm, 'run') as run_mock:
            response = self.client.post('/api/super-swarm/run', json={'date': '2027-01-02'})
        self.assertEqual(response.status_code, 403)
        run_mock.assert_not_called()

    def test_run_enabled_returns_report_from_stub(self):
        os.environ['SUPER_SWARM_ENABLED'] = '1'
        stub = {'ok': True, 'target_date': '2027-01-02', 'run_id': 'stub-run'}
        with mock.patch.object(super_swarm, 'run', return_value=stub) as run_mock:
            response = self.client.post('/api/super-swarm/run', json={'date': '2027-01-02'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'ok': True, 'report': stub})
        run_mock.assert_called_once_with('2027-01-02')

    def test_run_value_error_becomes_422(self):
        os.environ['SUPER_SWARM_ENABLED'] = 'yes'
        with mock.patch.object(super_swarm, 'run', side_effect=ValueError('bad target')):
            response = self.client.post('/api/super-swarm/run', json={'date': 'bad'})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()['detail'], 'bad target')

    def test_run_unexpected_error_uses_api_failure(self):
        os.environ['SUPER_SWARM_ENABLED'] = 'true'
        with mock.patch.object(super_swarm, 'run', side_effect=RuntimeError('boom')):
            response = self.client.post('/api/super-swarm/run', json={'date': '2027-01-02'})
        self.assertEqual(response.status_code, 500)
        body = response.json()
        self.assertFalse(body['ok'])
        self.assertEqual(body['error_code'], 'calculation_failed')
        self.assertTrue(body['retryable'])

    def test_run_rejects_body_without_date_string(self):
        os.environ['SUPER_SWARM_ENABLED'] = '1'
        with mock.patch.object(super_swarm, 'run') as run_mock:
            for payload in ({}, {'date': 20270102}, {'date': None}, ['2027-01-02'], '2027-01-02'):
                with self.subTest(payload=payload):
                    response = self.client.post('/api/super-swarm/run', json=payload)
                    self.assertEqual(response.status_code, 422)
        run_mock.assert_not_called()

    # ── GET /api/super-swarm/live ─────────────────────────────────────────

    def test_live_empty_database_returns_ten_pending_teams(self):
        response = self.client.get('/api/super-swarm/live', params={'date': FUTURE_TARGET})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(set(body), {'ok', 'protocol', 'target_date', 'is_prior', 'flag', 'teams',
                                     'debate', 'tests', 'selection'})
        self.assertTrue(body['ok'])
        self.assertEqual(body['protocol'], 'super-swarm-v1')
        self.assertEqual(body['target_date'], FUTURE_TARGET)
        self.assertFalse(body['is_prior'])
        self.assertEqual(body['flag'], {'enabled': False})
        self.assertEqual(len(body['teams']), 10)
        self.assertEqual([team['team_id'] for team in body['teams']],
                         [team['id'] for team in swarm_roster.TEAMS])
        for team, expected in zip(body['teams'], swarm_roster.TEAMS):
            self.assertEqual(team['name_th'], expected['name_th'])
            self.assertEqual(team['work_item'], expected['work_item'])
            self.assertEqual(team['status'], 'not_run')
            self.assertEqual(len(team['roles']), 2)
            for role, role_id in zip(team['roles'], expected['roles']):
                self.assertEqual(role['role_id'], role_id)
                self.assertEqual(role['label_th'], swarm_roster.ROLE_BY_ID[role_id]['label_th'])
                self.assertEqual(role['status'], 'pending')
                self.assertEqual(role['summary'], '')
        self.assertEqual(body['debate'], {'rounds': []})
        self.assertEqual(body['tests'], [])
        self.assertIsNone(body['selection'])

    def test_live_marks_past_targets_as_prior(self):
        body = self.client.get('/api/super-swarm/live', params={'date': '2020-01-01'}).json()
        self.assertTrue(body['is_prior'])
        self.assertEqual(body['target_date'], '2020-01-01')

    def test_live_flag_reflects_environment(self):
        os.environ['SUPER_SWARM_ENABLED'] = 'YES'
        body = self.client.get('/api/super-swarm/live', params={'date': FUTURE_TARGET}).json()
        self.assertEqual(body['flag'], {'enabled': True})

    def test_live_rejects_bad_date(self):
        for bad in ('2027-1-2', '2027-13-01', 'nope', '2027-02-30'):
            with self.subTest(bad=bad):
                response = self.client.get('/api/super-swarm/live', params={'date': bad})
                self.assertEqual(response.status_code, 422)
        missing = self.client.get('/api/super-swarm/live')
        self.assertEqual(missing.status_code, 422)

    def test_live_reflects_events_tests_debate_and_selection(self):
        target = FUTURE_TARGET
        event_rows = [
            (target, 'data', 'data_quality_inspector', 'ok', 'ใช้ 30 งวด · ตัดออก 0 แถว', None),
            (target, 'data', 'chronology_inspector', 'ok', 'ถึงวันตัดข้อมูล 2026-12-23', None),
            (target, 'hypothesis', 'pattern_explorer', 'ok', 'เสนอ 1 สมมติฐาน', None),
            (target, 'hypothesis', 'experiment_designer', 'failed', 'ล้มเหลว', None),
            (target, 'walkforward', 'backtest_engineer', 'skipped', 'ข้อมูลไม่พอสำหรับ walk-forward', None),
            (target, 'walkforward', 'replication_inspector', 'skipped', 'ข้อมูลไม่พอสำหรับ walk-forward', None),
            (target, 'comparison', 'uniform_baseline_statistician', 'ok', '32 seeds', None),
            (target, 'comparison', 'metrics_inspector', 'skipped', 'ข้อมูลไม่พอสำหรับ walk-forward', None),
            (target, 'challenge', 'false_positive_tester', 'skipped', 'ข้อมูลไม่พอ', None),
            (target, 'challenge', 'multiple_attempts_inspector', 'skipped', 'ข้อมูลไม่พอ', None),
        ]
        test_rows = [
            (target, 'T-data', 'data', 'ok', '30 งวด · fingerprint abc', None, CREATED_AT),
            (target, 'T-baseline', 'baseline', 'ok', '32 seeds', None, CREATED_AT),
            (target, 'T-walkforward', 'walkforward', 'skipped',
             'ข้อมูลไม่พอสำหรับ walk-forward', None, CREATED_AT),
        ]
        roles = swarm_roster.ROLE_IDS
        vote_rows = [
            (target, 2, roles[5], 'reject', 'r2-b', 'T-data', CREATED_AT),
            (target, 1, roles[3], 'abstain', 'r1-b', 'T-baseline', CREATED_AT),
            (target, 2, roles[0], 'support', 'r2-a', 'T-data', CREATED_AT),
            (target, 1, roles[19], 'support', 'r1-z', 'T-baseline', CREATED_AT),
            (target, 1, roles[0], 'support', 'r1-a', 'T-data', CREATED_AT),
        ]
        with swarm_store.connection() as db:
            db.executemany(
                'INSERT OR REPLACE INTO swarm_team_events('
                'target_date, team_id, role_id, status, summary, payload) VALUES (?,?,?,?,?,?)',
                event_rows)
            db.executemany(
                'INSERT OR REPLACE INTO swarm_tests('
                'target_date, tid, kind, status, summary, detail, created_at) VALUES (?,?,?,?,?,?,?)',
                test_rows)
            db.executemany(
                'INSERT OR REPLACE INTO swarm_debate_votes('
                'target_date, round, role_id, vote, reason, evidence_code, created_at) '
                'VALUES (?,?,?,?,?,?,?)', vote_rows)
            db.commit()
        locked = super_swarm.lock_prediction(
            target, NUMBERS, control=CONTROL, control_seeds=['1', '2'],
            data_fingerprint='deadbeef', source='signal',
            rationale='gate passed — สัญญาณผ่านเกณฑ์', run_id='run-api', now=SIGNAL_NOW)

        body = self.client.get('/api/super-swarm/live', params={'date': target}).json()
        teams = {team['team_id']: team for team in body['teams']}
        self.assertEqual(len(body['teams']), 10)
        self.assertEqual(teams['data']['status'], 'ok')
        self.assertEqual(teams['hypothesis']['status'], 'failed')
        self.assertEqual(teams['walkforward']['status'], 'skipped')
        self.assertEqual(teams['comparison']['status'], 'ok')
        self.assertEqual(teams['challenge']['status'], 'skipped')
        self.assertEqual(teams['leakage']['status'], 'not_run')
        self.assertEqual(teams['leakage']['roles'][0]['status'], 'pending')
        self.assertEqual(teams['data']['roles'][0]['summary'], 'ใช้ 30 งวด · ตัดออก 0 แถว')
        self.assertEqual(teams['hypothesis']['roles'][0]['status'], 'ok')
        self.assertEqual(teams['hypothesis']['roles'][1]['status'], 'failed')
        self.assertEqual(teams['comparison']['roles'][1]['status'], 'skipped')

        self.assertEqual([row['tid'] for row in body['tests']],
                         ['T-baseline', 'T-data', 'T-walkforward'])
        self.assertEqual(body['tests'][0], {'tid': 'T-baseline', 'kind': 'baseline',
                                            'status': 'ok', 'summary': '32 seeds'})

        rounds = body['debate']['rounds']
        self.assertEqual([entry['round'] for entry in rounds], [1, 2])
        order = {role_id: index for index, role_id in enumerate(swarm_roster.ROLE_IDS)}
        first = rounds[0]['votes']
        self.assertEqual([vote['role_id'] for vote in first], [roles[0], roles[3], roles[19]])
        self.assertEqual([order[vote['role_id']] for vote in first],
                         sorted(order[vote['role_id']] for vote in first))
        self.assertEqual([vote['role_id'] for vote in rounds[1]['votes']], [roles[0], roles[5]])
        self.assertEqual(set(first[0]), {'role_id', 'vote', 'reason', 'evidence_code'})
        self.assertEqual(first[0], {'role_id': roles[0], 'vote': 'support', 'reason': 'r1-a',
                                    'evidence_code': 'T-data'})
        self.assertEqual(rounds[1]['votes'][1]['vote'], 'reject')

        selection = body['selection']
        self.assertEqual(selection, {'locked': True, 'numbers': NUMBERS, 'source': 'signal',
                                     'rationale': 'gate passed — สัญญาณผ่านเกณฑ์',
                                     'locked_at': locked['record']['locked_at'],
                                     'data_fingerprint': 'deadbeef'})

    def test_live_db_error_uses_api_failure(self):
        with mock.patch.object(swarm_store, 'connection', side_effect=RuntimeError('db down')):
            response = self.client.get('/api/super-swarm/live', params={'date': FUTURE_TARGET})
        self.assertEqual(response.status_code, 500)
        body = response.json()
        self.assertFalse(body['ok'])
        self.assertEqual(body['error_code'], 'calculation_failed')

    # ── GET /api/super-swarm/results ──────────────────────────────────────

    def test_results_on_empty_database(self):
        response = self.client.get('/api/super-swarm/results')
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body['ok'])
        self.assertEqual(body['draws'], 0)
        self.assertEqual(body['ticket_hits'], 0)
        self.assertEqual(body['draw_hits'], 0)
        self.assertIsNone(body['hit_rate'])
        self.assertEqual(body['expected'], 0)
        self.assertIsNone(body['ci95'])
        self.assertIsNone(body['control'])
        self.assertEqual(body['partial']['matched_counts'], [0] * 7)
        self.assertEqual(body['pending'], 0)
        self.assertEqual(body['control_hit_draws'], 0)

    def test_results_summarises_settled_draws(self):
        days = ('2027-01-02', '2027-01-16')
        with swarm_store.connection() as db:
            for day in days:
                swarm_baseline.ensure_baselines(db, day)
            db.commit()
        for day in days:
            result = super_swarm.lock_prediction(
                day, NUMBERS, control=CONTROL, control_seeds=['1'], data_fingerprint='ff',
                source='signal', rationale='gate passed — สัญญาณผ่านเกณฑ์', now=SIGNAL_NOW)
            self.assertTrue(result['created'])
        self.assertTrue(super_swarm.settle(days[0], '234567')['hit'])
        self.assertFalse(super_swarm.settle(days[1], '999999')['hit'])

        response = self.client.get('/api/super-swarm/results')
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body['ok'])
        self.assertEqual(body['draws'], 2)
        self.assertEqual(body['ticket_hits'], 1)
        self.assertEqual(body['draw_hits'], 1)
        self.assertAlmostEqual(body['hit_rate'], 0.5)
        self.assertAlmostEqual(body['expected'], 2 * swarm_stats.EXPECTED_PER_DRAW)
        self.assertEqual(len(body['ci95']), 2)
        self.assertLessEqual(body['ci95'][0], 0.5)
        self.assertGreaterEqual(body['ci95'][1], 0.5)
        self.assertEqual(body['control']['seeds'], 32)
        self.assertEqual(len(body['control']['per_seed']), 32)
        self.assertEqual(body['pending'], 0)
        self.assertEqual(body['control_hit_draws'], 0)
        self.assertEqual(sum(body['partial']['matched_counts']), 2)

    def test_results_db_error_uses_api_failure(self):
        with mock.patch.object(super_swarm, 'results_summary', side_effect=RuntimeError('db down')):
            response = self.client.get('/api/super-swarm/results')
        self.assertEqual(response.status_code, 500)
        body = response.json()
        self.assertFalse(body['ok'])
        self.assertEqual(body['error_code'], 'calculation_failed')


if __name__ == '__main__':
    unittest.main(verbosity=2)
