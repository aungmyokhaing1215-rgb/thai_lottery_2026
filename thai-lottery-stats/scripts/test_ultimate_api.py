"""Route tests for the V10 ULTIMATE API wiring (t18) — FastAPI `TestClient`.

Temp sqlite only (`swarm_store.DB`, `llm_god.DB`, `dream_journal.DB` patched per test),
synthetic fixtures, no network, no LLM, no real draw data. `TestClient` is built without
a `with` block so the app lifespan (draw cache worker) never starts.
"""
import json
import math
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from fastapi.testclient import TestClient
except Exception:  # pragma: no cover - mirrors scripts/test_super_swarm_api.py
    TestClient = None

import data_audit  # noqa: E402
import draw_history  # noqa: E402
import dream_journal  # noqa: E402
import first_prize  # noqa: E402
import llm_calibration  # noqa: E402
import llm_god  # noqa: E402
import llm_god_v10  # noqa: E402
import main  # noqa: E402
import swarm_league  # noqa: E402
import swarm_ops  # noqa: E402
import swarm_rules  # noqa: E402
import swarm_store  # noqa: E402
import super_swarm  # noqa: E402
from thai_time import THAILAND_TZ  # noqa: E402

NUMBERS = ['123456', '234567', '345678', '456789', '567890']
CONTROL = ['012345', '023456', '034567', '045678', '056789']
SIGNAL_NOW = datetime(2026, 12, 23, 9, 30, tzinfo=THAILAND_TZ)
TARGET = '2027-01-16'
UNIFORM = np.full((6, 10), 0.1).tolist()
REGISTERED_AT = '2026-12-20T10:00:00+07:00'


class UltimateApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if TestClient is None:
            raise unittest.SkipTest('fastapi.testclient TestClient is not importable')
        cls.client = TestClient(main.app)

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='t18-ultimate-api-')
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        for module, name, path in (
                (swarm_store, 'DB', base / 'super_swarm.sqlite3'),
                (llm_god, 'DB', base / 'llm_god.sqlite3'),
                (dream_journal, 'DB', base / 'dream_journal.sqlite3')):
            patcher = mock.patch.object(module, name, path)
            patcher.start()
            self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('SUPER_SWARM_ENABLED', None)

    # ── helpers ───────────────────────────────────────────────────────────

    def _seed_v10_row(self, day, *, probs=None, seed=424242, weights=None,
                      result=None, registered_at=REGISTERED_AT):
        """Insert one god_v10 row (frozen forecast payload + optional settled result)."""
        frozen = {
            'protocol': 'llm-god-v10', 'target_date': day, 'registered_at': registered_at,
            'seed': seed, 'control_seed': seed + 1, 'training': 0, 'sources': 8,
            'inputs': {'v2': NUMBERS},
            'probs': UNIFORM if probs is None else probs,
            'weights': {'v2': 0.6, 'v3': 0.4} if weights is None else weights,
            'control': CONTROL, 'numbers': NUMBERS, 'selection': 'spread-v1',
            'control_selection': 'spread-v1',
        }
        with llm_god.connection() as db:
            llm_god_v10.setup(db)
            db.execute(
                'INSERT OR REPLACE INTO god_v10(day, forecast, result) VALUES (?,?,?)',
                (day, json.dumps(frozen),
                 json.dumps(result) if result is not None else None))
        return frozen

    def _lock(self, target=TARGET, *, numbers=NUMBERS, control=CONTROL):
        return super_swarm.lock_prediction(
            target, numbers, control=control, control_seeds=['1', '2'],
            data_fingerprint='fingerprint', source='signal', rationale='test',
            now=SIGNAL_NOW)

    def _board(self):
        """Fixture matching first_prize.board()'s summaries shape."""
        return {
            'ok': True,
            'protocol': first_prize.PROTOCOL,
            'candidate_count': 5,
            'records': [],
            'summaries': [
                {'method': 'astra-v1', 'label': 'Astra', 'code_sha256': 'aaa', 'draws': 4,
                 'hits': 0, 'expected_hits': 4 * 5 / 1_000_000, 'pending': 1,
                 'log_loss_sum': 4 * 13.815510557964274, 'probability_draws': 4,
                 'model_expected_hits': 0.0001},
                {'method': 'luna-v1', 'label': 'Luna', 'code_sha256': 'bbb', 'draws': 0,
                 'hits': 0, 'expected_hits': 0, 'pending': 2, 'log_loss_sum': 0,
                 'probability_draws': 0, 'model_expected_hits': 0},
                {'method': 'broken-v1'},
                'not-a-summary',
            ],
            'baseline_probability': 5 / 1_000_000,
            'evidence': 'experimental; no demonstrated edge',
            'scoring': 'exact six-digit prize1 only',
            'probability_metrics': 'normalized joint log loss only',
        }

    def _assert_api_failure(self, response):
        self.assertEqual(response.status_code, 500)
        body = response.json()
        self.assertFalse(body['ok'])
        self.assertEqual(body['error_code'], 'calculation_failed')
        self.assertTrue(body['retryable'])
        return body

    # ── route registration ────────────────────────────────────────────────

    def test_routes_registered_in_openapi(self):
        paths = main.app.openapi()['paths']
        for path, method in (
                ('/api/ops/status', 'get'), ('/api/ops/settle', 'post'),
                ('/api/ev/summary', 'get'), ('/api/super-swarm/anomalies', 'get'),
                ('/api/super-swarm/rules', 'get'), ('/api/super-swarm/league', 'get'),
                ('/api/super-swarm/calibration', 'get'), ('/api/dream', 'post'),
                ('/api/dream', 'get')):
            with self.subTest(path=path, method=method):
                self.assertIn(path, paths)
                self.assertIn(method, paths[path])

    # ── GET /api/ops/status ───────────────────────────────────────────────

    def test_ops_status_on_empty_databases(self):
        response = self.client.get('/api/ops/status')
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body['ok'])
        self.assertEqual(set(body), {'ok', 'now', 'upcoming', 'super_swarm', 'v10', 'flag', 'checks'})
        self.assertEqual(len(body['upcoming']), 3)
        for item in body['upcoming']:
            self.assertEqual(set(item), {'target_date', 'cutoff', 'hours_to_cutoff'})
            self.assertTrue(item['cutoff'].endswith('T16:00:00+07:00'))
            self.assertIsInstance(item['hours_to_cutoff'], float)
        self.assertEqual(body['super_swarm'], {'locked': 0, 'settled': 0, 'pending': 0,
                                               'pending_targets': [], 'latest_locked_at': None})
        self.assertEqual(body['v10'], {'rows': 0, 'unsettled': 0, 'latest_target': None,
                                       'latest_registered_at': None})
        self.assertEqual(body['flag'], {'SUPER_SWARM_ENABLED': False})
        self.assertEqual([check['name'] for check in body['checks']],
                         ['super_swarm_pending_nonempty', 'super_swarm_all_settled',
                          'super_swarm_no_overdue_pending', 'v10_no_overdue_unsettled'])
        checks = {check['name']: check['ok'] for check in body['checks']}
        self.assertFalse(checks['super_swarm_pending_nonempty'])
        self.assertTrue(checks['super_swarm_all_settled'])
        self.assertTrue(checks['super_swarm_no_overdue_pending'])
        self.assertTrue(checks['v10_no_overdue_unsettled'])

    def test_ops_status_reports_locked_settled_and_v10_rows(self):
        self._seed_v10_row('2999-01-16')
        pending_lock = self._lock('2999-02-01')
        self._lock('2999-03-01')
        super_swarm.settle('2999-03-01', '234567')

        body = self.client.get('/api/ops/status').json()
        self.assertTrue(body['ok'])
        self.assertEqual(body['super_swarm'], {
            'locked': 2, 'settled': 1, 'pending': 1, 'pending_targets': ['2999-02-01'],
            'latest_locked_at': pending_lock['record']['locked_at']})
        self.assertEqual(body['v10'], {'rows': 1, 'unsettled': 1, 'latest_target': '2999-01-16',
                                       'latest_registered_at': REGISTERED_AT})
        checks = {check['name']: check['ok'] for check in body['checks']}
        self.assertTrue(checks['super_swarm_pending_nonempty'])
        self.assertFalse(checks['super_swarm_all_settled'])
        self.assertTrue(checks['super_swarm_no_overdue_pending'])
        self.assertTrue(checks['v10_no_overdue_unsettled'])

    def test_ops_status_error_uses_api_failure(self):
        with mock.patch.object(swarm_ops, 'status', side_effect=RuntimeError('db down')):
            response = self.client.get('/api/ops/status')
        self._assert_api_failure(response)

    # ── POST /api/ops/settle ──────────────────────────────────────────────

    def test_ops_settle_applies_history_row_to_locked_prediction(self):
        self._lock(TARGET)
        history = [{'date': f'{TARGET}T00:00:00', 'prize1': '234567'}]
        with mock.patch.object(draw_history, 'load_existing_history', return_value=history) as load:
            response = self.client.post('/api/ops/settle', json={})
        self.assertEqual(response.status_code, 200)
        load.assert_called_once_with()
        body = response.json()
        self.assertEqual(set(body), {'ok', 'settled', 'pending'})
        self.assertTrue(body['ok'])
        self.assertEqual(body['pending'], [])
        self.assertEqual(body['settled'], [{
            'target_date': TARGET, 'actual': '234567', 'hit': True,
            'matched_positions': 6, 'control_hit': False}])
        with swarm_store.connection() as db:
            row = db.execute(
                'SELECT actual, hit, matched_positions, control_hit FROM swarm_results '
                'WHERE target_date=?', (TARGET,)).fetchone()
        self.assertEqual((row['actual'], row['hit'], row['matched_positions'], row['control_hit']),
                         ('234567', 1, 6, 0))
        with mock.patch.object(draw_history, 'load_existing_history', return_value=history):
            again = self.client.post('/api/ops/settle', json={})
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.json(), {'ok': True, 'settled': [], 'pending': []})

    def test_ops_settle_accepts_missing_body_and_reports_pending(self):
        self._lock(TARGET)
        history = [{'date': '2027-02-01', 'prize1': '123456'}]
        with mock.patch.object(draw_history, 'load_existing_history', return_value=history):
            response = self.client.post('/api/ops/settle')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'ok': True, 'settled': [], 'pending': [TARGET]})

    def test_ops_settle_rejects_non_object_body(self):
        with mock.patch.object(swarm_ops, 'settle_from_history') as settle_mock:
            response = self.client.post('/api/ops/settle', json=['2027-01-16'])
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()['detail'], 'request body must be a JSON object')
        settle_mock.assert_not_called()

    def test_ops_settle_error_uses_api_failure(self):
        with mock.patch.object(draw_history, 'load_existing_history',
                               side_effect=RuntimeError('csv missing')):
            response = self.client.post('/api/ops/settle', json={})
        self._assert_api_failure(response)

    # ── GET /api/ev/summary ───────────────────────────────────────────────

    def test_ev_summary_with_locked_prediction(self):
        self._lock(TARGET)
        response = self.client.get('/api/ev/summary', params={'date': TARGET})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(set(body), {'ok', 'date', 'ticket_price', 'edge_required', 'tiers',
                                     'portfolio'})
        self.assertTrue(body['ok'])
        self.assertEqual(body['date'], TARGET)
        self.assertEqual(body['ticket_price'], 80.0)
        edge = body['edge_required']
        self.assertAlmostEqual(edge['lr'], 80.0 / 48.0, places=6)
        self.assertAlmostEqual(edge['lr'], 1.6667, places=4)
        self.assertAlmostEqual(edge['bits'], 0.7370, places=4)
        self.assertEqual(len(body['tiers']), 9)
        self.assertAlmostEqual(sum(tier['expected'] for tier in body['tiers']), 48.0, places=9)
        self.assertEqual(body['portfolio'], {
            'tickets': 5, 'spend': 400.0, 'expected_return': 240.0, 'expected_net': -160.0,
            'edge_needed_lr': 400.0 / 240.0})

    def test_ev_summary_unknown_date_has_no_portfolio(self):
        self._lock(TARGET)
        body = self.client.get('/api/ev/summary', params={'date': '2099-01-01'}).json()
        self.assertTrue(body['ok'])
        self.assertEqual(body['date'], '2099-01-01')
        self.assertIsNone(body['portfolio'])
        self.assertEqual(len(body['tiers']), 9)
        self.assertAlmostEqual(body['edge_required']['lr'], 1.6667, places=4)

    def test_ev_summary_rejects_bad_or_missing_date(self):
        for params in ({'date': 'nope'}, {'date': '2027-02-30'}, {'date': '2027-1-16'}, {}):
            with self.subTest(params=params):
                response = self.client.get('/api/ev/summary', params=params)
                self.assertEqual(response.status_code, 422)

    def test_ev_summary_error_uses_api_failure(self):
        with mock.patch.object(super_swarm, 'get_prediction', side_effect=RuntimeError('db down')):
            response = self.client.get('/api/ev/summary', params={'date': TARGET})
        self._assert_api_failure(response)

    # ── GET /api/super-swarm/anomalies ────────────────────────────────────

    def test_anomalies_returns_catalogue_for_history_rows(self):
        rows = [
            {'date': '2027-01-01', 'prize1': '123321'},
            {'date': '2027-01-16', 'prize1': '123321'},
            {'date': '2027-01-02', 'prize1': '000111'},
        ]
        with mock.patch.object(draw_history, 'load_existing_history', return_value=rows):
            response = self.client.get('/api/super-swarm/anomalies')
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body, {'ok': True, **data_audit.anomaly_catalogue(rows)})
        self.assertEqual(body['rows'], 3)
        self.assertEqual([item['kind'] for item in body['anomalies']],
                         list(data_audit.ANOMALY_KINDS))
        by_kind = {item['kind']: item for item in body['anomalies']}
        self.assertEqual(by_kind['palindromic_prize1']['count'], 2)
        self.assertEqual(by_kind['tail3_most_common']['value'], '321')
        self.assertEqual(by_kind['tail3_most_common']['count'], 2)
        self.assertEqual(by_kind['off_schedule_rows']['count'], 1)
        self.assertEqual(by_kind['duplicate_prize1']['count'], 1)

    def test_anomalies_error_uses_api_failure(self):
        with mock.patch.object(draw_history, 'load_existing_history',
                               side_effect=RuntimeError('csv missing')):
            response = self.client.get('/api/super-swarm/anomalies')
        self._assert_api_failure(response)

    # ── GET /api/super-swarm/rules ────────────────────────────────────────

    def test_rules_compares_selection_rules_for_frozen_row(self):
        self._seed_v10_row(TARGET, probs=UNIFORM, seed=424242)
        response = self.client.get('/api/super-swarm/rules', params={'date': TARGET})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(set(body), {'ok', 'target_date', 'rules'})
        self.assertTrue(body['ok'])
        self.assertEqual(body['target_date'], TARGET)
        expected = swarm_rules.compare_rules(np.asarray(UNIFORM, dtype=float), 424242)
        self.assertEqual(body['rules'], expected)
        self.assertEqual(set(body['rules']), set(swarm_rules.RULES))
        for rule, result in body['rules'].items():
            self.assertEqual(len(result['numbers']), 5, rule)
            self.assertTrue(all(isinstance(n, str) and len(n) == 6 for n in result['numbers']))
        self.assertEqual(body['rules']['spread-v1']['numbers'],
                         llm_god_v10.spread(np.asarray(UNIFORM, dtype=float), 424242))

    def test_rules_missing_row_returns_404(self):
        missing = self.client.get('/api/super-swarm/rules', params={'date': TARGET})
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json()['detail'], 'no frozen V10 row for this date')
        self._seed_v10_row('2027-02-01')
        other = self.client.get('/api/super-swarm/rules', params={'date': TARGET})
        self.assertEqual(other.status_code, 404)

    def test_rules_bad_date_returns_422(self):
        for bad in ('nope', '2027-02-30', '2027-1-16'):
            with self.subTest(bad=bad):
                response = self.client.get('/api/super-swarm/rules', params={'date': bad})
                self.assertEqual(response.status_code, 422)

    def test_rules_error_uses_api_failure(self):
        with mock.patch.object(llm_god, 'connection', side_effect=RuntimeError('db down')):
            response = self.client.get('/api/super-swarm/rules', params={'date': TARGET})
        self._assert_api_failure(response)

    # ── GET /api/super-swarm/league ───────────────────────────────────────

    def test_league_ranks_board_summaries(self):
        with mock.patch.object(first_prize, 'board', return_value=self._board()) as board_mock:
            response = self.client.get('/api/super-swarm/league')
        self.assertEqual(response.status_code, 200)
        board_mock.assert_called_once_with()
        body = response.json()
        self.assertTrue(body['ok'])
        self.assertEqual(body['n'], 2)
        self.assertEqual(body['best_by_log_loss'], 'astra-v1')
        rows = body['rows']
        self.assertEqual([row['rank'] for row in rows], [1, 2])
        self.assertEqual([row['name'] for row in rows], ['astra-v1', 'luna-v1'])
        astra, luna = rows
        self.assertEqual((astra['draws'], astra['hits']), (4, 0))
        self.assertAlmostEqual(astra['expected'], 2e-5, places=12)
        self.assertAlmostEqual(astra['log_loss'], 13.815510557964274, places=9)
        self.assertAlmostEqual(astra['excess'], -2e-5, places=12)
        self.assertEqual(astra['p_value'], 1.0)
        self.assertEqual(astra['family_p'], 1.0)
        self.assertEqual((luna['draws'], luna['hits']), (0, 0))
        self.assertIsNone(luna['log_loss'])
        self.assertEqual(luna['expected'], 0.0)
        self.assertEqual(luna['excess'], 0.0)
        self.assertIsNone(luna['p_value'])
        self.assertIsNone(luna['family_p'])

    def test_league_empty_board(self):
        with mock.patch.object(first_prize, 'board', return_value={'ok': True, 'summaries': []}):
            response = self.client.get('/api/super-swarm/league')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'ok': True, 'n': 0, 'rows': [], 'best_by_log_loss': None})

    def test_league_error_uses_api_failure(self):
        with mock.patch.object(first_prize, 'board', side_effect=RuntimeError('db down')):
            response = self.client.get('/api/super-swarm/league')
        self._assert_api_failure(response)

    # ── GET /api/super-swarm/calibration ──────────────────────────────────

    def test_calibration_on_empty_database_is_null_safe(self):
        response = self.client.get('/api/super-swarm/calibration')
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(set(body), {'ok', 'rows', 'log_loss_bits', 'brier',
                                     'reliability_bins', 'weight_audit'})
        self.assertTrue(body['ok'])
        self.assertEqual(body['rows'], 0)
        self.assertIsNone(body['log_loss_bits'])
        self.assertIsNone(body['brier'])
        self.assertEqual(body['reliability_bins'], [])
        self.assertEqual(body['weight_audit'], llm_calibration.weight_audit([]))

    def test_calibration_scores_settled_rows_and_skips_unusable(self):
        weights = {'v2': 0.6, 'v3': 0.4}
        self._seed_v10_row(TARGET, probs=UNIFORM, seed=1, weights=weights,
                           result={'actual': '123456', 'hit': False, 'rank': 12345, 'audit': {}})
        self._seed_v10_row('2027-02-01', probs=UNIFORM, seed=2, weights=weights)  # unsettled
        self._seed_v10_row('2027-02-16', probs='garbage', seed=3, weights=weights,
                           result={'actual': '123456', 'hit': False, 'rank': 1, 'audit': {}})
        self._seed_v10_row('2027-03-01', probs=UNIFORM, seed=4, weights=weights,
                           result={'actual': 'not-six', 'hit': False, 'rank': 1, 'audit': {}})

        response = self.client.get('/api/super-swarm/calibration')
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body['ok'])
        self.assertEqual(body['rows'], 1)
        expected_rows = [{'probs': UNIFORM, 'actual': '123456'}]
        self.assertEqual(body['log_loss_bits'], llm_calibration.log_loss_bits(expected_rows))
        self.assertAlmostEqual(body['log_loss_bits'], math.log2(10.0), places=9)
        self.assertEqual(body['brier'], llm_calibration.brier(expected_rows))
        self.assertAlmostEqual(body['brier'], 5.4, places=9)
        self.assertEqual(body['reliability_bins'],
                         llm_calibration.reliability_bins(expected_rows, 10))
        self.assertEqual(sum(bucket['n'] for bucket in body['reliability_bins']), 60)
        self.assertEqual(body['weight_audit'],
                         llm_calibration.weight_audit([{'weights': weights}]))
        self.assertEqual(body['weight_audit']['rows'], 1)
        self.assertEqual(body['weight_audit']['top'], 'v2')

    def test_calibration_error_uses_api_failure(self):
        with mock.patch.object(llm_god, 'connection', side_effect=RuntimeError('db down')):
            response = self.client.get('/api/super-swarm/calibration')
        self._assert_api_failure(response)

    # ── POST /api/dream + GET /api/dream ──────────────────────────────────

    def test_dream_post_then_list_roundtrip(self):
        payload = {'text': 'ฝันเห็นเลข 123456', 'numbers': [1, 2, 3, 4, 5, 6],
                   'target_date': TARGET}
        response = self.client.post('/api/dream', json=payload)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body['ok'])
        entry = body['entry']
        self.assertEqual(set(entry), {'id', 'created_at', 'target_date', 'text', 'numbers',
                                      'locked_at'})
        self.assertEqual(entry['target_date'], TARGET)
        self.assertEqual(entry['text'], payload['text'])
        self.assertEqual(entry['numbers'], ['1', '2', '3', '4', '5', '6'])
        self.assertEqual(entry['locked_at'], entry['created_at'])

        listing = self.client.get('/api/dream')
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.json(), {'ok': True, 'entries': [entry]})
        filtered = self.client.get('/api/dream', params={'target_date': TARGET})
        self.assertEqual(filtered.json(), {'ok': True, 'entries': [entry]})
        other = self.client.get('/api/dream', params={'target_date': '2027-02-01'})
        self.assertEqual(other.json(), {'ok': True, 'entries': []})

    def test_dream_post_rejects_bad_bodies(self):
        for payload in ({}, {'text': ''}, {'text': '   '}, {'text': 42}, {'numbers': [1, 2]},
                        {'text': 'ok', 'numbers': [10]}, {'text': 'ok', 'numbers': []},
                        {'text': 'ok', 'target_date': '2027-1-16'}, ['dream']):
            with self.subTest(payload=payload):
                response = self.client.post('/api/dream', json=payload)
                self.assertEqual(response.status_code, 422)
        self.assertEqual(self.client.get('/api/dream').json(), {'ok': True, 'entries': []})

    def test_dream_post_malformed_json_returns_422(self):
        response = self.client.post('/api/dream', content='not json',
                                    headers={'Content-Type': 'application/json'})
        self.assertEqual(response.status_code, 422)

    def test_dream_list_bad_target_date_returns_422(self):
        for bad in ('2027-1-16', 'nope', '2027-2-30'):
            with self.subTest(bad=bad):
                response = self.client.get('/api/dream', params={'target_date': bad})
                self.assertEqual(response.status_code, 422)

    def test_dream_errors_use_api_failure(self):
        with mock.patch.object(dream_journal, 'log_dream', side_effect=RuntimeError('disk full')):
            response = self.client.post('/api/dream', json={'text': 'hello'})
        self._assert_api_failure(response)
        with mock.patch.object(dream_journal, 'entries', side_effect=RuntimeError('disk gone')):
            listing = self.client.get('/api/dream')
        self._assert_api_failure(listing)


if __name__ == '__main__':
    unittest.main(verbosity=2)
