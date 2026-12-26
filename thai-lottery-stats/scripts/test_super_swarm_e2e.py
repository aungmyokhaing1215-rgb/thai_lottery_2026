"""End-to-end tests for Super Swarm: pipeline run → DB → second run → settle → API.

Temp sqlite (patched `swarm_store.DB`) + 25 synthetic rows + one fake `call`; no network, no
LLM/API calls, no real draw data.  FastAPI `TestClient(main.app)` is driven without a `with`
block, so the app lifespan (draw cache worker) never starts.
"""
import json
import os
import shutil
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
import swarm_select  # noqa: E402
import swarm_store  # noqa: E402
import super_swarm  # noqa: E402
from thai_time import THAILAND_TZ  # noqa: E402

NOW = datetime(2026, 12, 23, tzinfo=THAILAND_TZ)
TARGET = '2027-01-02'
ENV_FLAG = 'SUPER_SWARM_ENABLED'
RUN_KWARGS = dict(min_history=20, wf_window=25, n_shuffles=1, n_no_signal=1)
ALL_TIDS = {'T-data', 'T-baseline', 'T-walkforward', 'T-controls', 'T-hypotheses', 'T-debate'}
HYPOTHESIS = [{
    'statement': 'digit 0 repeats', 'kind': 'freq_position',
    'params': {'position': 0, 'window': 10}, 'data_used': 'synthetic',
    'rationale': 't', 'metric': 'digit_accuracy', 'fail_if': 'digit_accuracy <= 0.10',
}]


def synthetic_rows(count=25):
    """`count` synthetic draws on distinct 2026-01 dates (all before generation day)."""
    return [{'date': f'2026-01-{day:02d}',
             'prize1': f'{(day * 7919 + 13) % 1_000_000:06d}'}
            for day in range(1, 1 + count)]


def fake_call(role_id, prompt, round_no):
    """One fake model: round 0 proposes a hypothesis, every debate round votes support."""
    if round_no == 0:
        return json.dumps(HYPOTHESIS, ensure_ascii=False)
    return json.dumps({'vote': 'support', 'reason': 'ok', 'evidence_code': 'T-walkforward'})


class SuperSwarmE2ETest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.mkdtemp(prefix='t7-')
        cls.db_path = Path(cls._tmp) / 'swarm.sqlite3'
        cls._db_patch = mock.patch.object(swarm_store, 'DB', cls.db_path)
        cls._db_patch.start()
        cls.addClassCleanup(cls._db_patch.stop)
        cls.addClassCleanup(shutil.rmtree, cls._tmp, True)
        cls.rows = synthetic_rows(25)
        cls.report = super_swarm.run(TARGET, call=fake_call, rows=cls.rows, now=NOW,
                                     **RUN_KWARGS)
        cls.client = TestClient(main.app) if TestClient is not None else None

    def setUp(self):
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop(ENV_FLAG, None)

    def _count(self, table):
        with swarm_store.connection() as db:
            return db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]

    def _require_client(self):
        if self.client is None:
            self.skipTest('fastapi.testclient TestClient is not importable')
        return self.client

    # ── pipeline ─────────────────────────────────────────────────────────

    def test_01_run_report_contract(self):
        report = self.report
        self.assertIs(report['ok'], True)
        self.assertEqual(report['target_date'], TARGET)
        numbers = report['selection']['numbers']
        self.assertEqual(swarm_select.validate_numbers(numbers), numbers)
        self.assertIs(report['lock']['created'], True)
        self.assertEqual(report['lock']['record']['numbers'], numbers)
        self.assertIsNotNone(report['walkforward'])
        self.assertIsNotNone(report['negative_control'])
        self.assertIsNotNone(report['debate'])
        self.assertEqual(len(report['debate']['rounds']), 10)
        self.assertTrue(report['hypotheses'])

    def test_02_database_rows_after_first_run(self):
        self.assertEqual(self._count('swarm_predictions'), 1)
        self.assertEqual(self._count('swarm_team_events'), 20)
        self.assertEqual(self._count('swarm_debate_votes'), 200)
        self.assertEqual(self._count('swarm_baselines'), 32)
        self.assertEqual(self._count('swarm_runs'), 1)
        self.assertGreaterEqual(self._count('swarm_hypotheses'), 1)
        self.assertEqual(self._count('swarm_results'), 0)
        with swarm_store.connection() as db:
            tids = {row['tid'] for row in db.execute('SELECT tid FROM swarm_tests').fetchall()}
        self.assertEqual(tids, ALL_TIDS)

    def test_03_second_run_returns_existing_lock(self):
        again = super_swarm.run(TARGET, call=None, rows=self.rows, now=NOW, **RUN_KWARGS)
        self.assertIs(again['ok'], True)
        self.assertIs(again['lock']['created'], False)
        self.assertEqual(again['lock']['record'], self.report['lock']['record'])
        self.assertEqual(again['selection']['numbers'], self.report['selection']['numbers'])
        self.assertEqual(again['lock']['record']['numbers'], self.report['lock']['record']['numbers'])

    def test_04_settle_and_results_summary(self):
        actual = self.report['lock']['record']['numbers'][0]
        res = super_swarm.settle(TARGET, actual)
        for key in ('settled', 'actual', 'hit', 'matched_positions', 'control_hit'):
            self.assertIn(key, res)
        self.assertIs(res['settled'], True)
        self.assertEqual(res['actual'], actual)
        self.assertIs(res['hit'], True)
        self.assertEqual(res['matched_positions'], 6)
        self.assertIsInstance(res['control_hit'], bool)

        summary = super_swarm.results_summary()
        self.assertEqual(summary['draws'], 1)
        self.assertEqual(summary['pending'], 0)
        self.assertIn(summary['hit_rate'], (0.0, 1.0))
        self.assertAlmostEqual(summary['expected'], 5e-6, places=12)
        self.assertIsNotNone(summary['control'])
        self.assertEqual(summary['control']['seeds'], 32)

    # ── API ──────────────────────────────────────────────────────────────

    def test_05_live_endpoint_shows_run_state(self):
        client = self._require_client()
        response = client.get('/api/super-swarm/live', params={'date': TARGET})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertIs(body['ok'], True)
        self.assertIs(body['is_prior'], False)
        self.assertEqual(body['flag'], {'enabled': False})
        teams = body['teams']
        self.assertEqual(len(teams), 10)
        for team in teams:
            self.assertEqual(len(team['roles']), 2)
            for role in team['roles']:
                self.assertNotEqual(role['status'], 'pending')
        rounds = body['debate']['rounds']
        self.assertEqual(len(rounds), 10)
        self.assertEqual(rounds[0]['round'], 1)
        self.assertEqual(len(rounds[0]['votes']), 20)
        self.assertEqual({row['tid'] for row in body['tests']}, ALL_TIDS)
        self.assertIn('T-data', [row['tid'] for row in body['tests']])
        selection = body['selection']
        self.assertIs(selection['locked'], True)
        self.assertEqual(selection['numbers'], self.report['lock']['record']['numbers'])

    def test_06_results_endpoint_after_settle(self):
        client = self._require_client()
        response = client.get('/api/super-swarm/results')
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertIs(body['ok'], True)
        self.assertEqual(body['draws'], 1)

    def test_07_run_endpoint_forbidden_when_flag_off(self):
        client = self._require_client()
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(ENV_FLAG, None)
            response = client.post('/api/super-swarm/run', json={'date': TARGET})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json(), {'ok': False, 'error': 'super-swarm disabled'})

    def test_08_run_endpoint_enabled_passes_report_through(self):
        client = self._require_client()
        stub = {'ok': True, 'stub': 1}
        with mock.patch.dict(os.environ, {ENV_FLAG: '1'}):
            with mock.patch.object(super_swarm, 'run', return_value=stub) as run_mock:
                response = client.post('/api/super-swarm/run', json={'date': TARGET})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'ok': True, 'report': stub})
        run_mock.assert_called_once_with(TARGET)


if __name__ == '__main__':
    unittest.main(verbosity=2)
