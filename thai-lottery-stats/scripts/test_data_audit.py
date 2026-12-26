"""Synthetic-only tests for data_audit (slice t13): temp sqlite only, no real CSV or DB.

Run from the sandbox root with PYTHONPATH=. (the script also inserts the repo root itself):
    python scripts/test_data_audit.py
"""
from datetime import datetime, timedelta
import json
import math
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import data_audit
import swarm_store
from thai_time import THAILAND_TZ


def row(day, prize1='123456'):
    return {'date': day, 'prize1': prize1}


def exact_binomial_upper(k, n, p):
    """Independent reference sum for the exact binomial tail."""
    if k <= 0:
        return 1.0
    if k > n:
        return 0.0
    return math.fsum(math.comb(n, j) * p ** j * (1.0 - p) ** (n - j)
                     for j in range(k, n + 1))


def by_kind(result):
    return {item['kind']: item for item in result['anomalies']}


def clean_rows(count=100):
    """`count` valid rows on draw days 1/16, unique non-palindromic prize1, unique tails."""
    rows = []
    for i in range(count):
        month_index = i // 2
        year = 2020 + month_index // 12
        month = month_index % 12 + 1
        day = 1 if i % 2 == 0 else 16
        prize = f'{100 + i:03d}{200 + i:03d}'
        rows.append(row(f'{year:04d}-{month:02d}-{day:02d}', prize))
    return rows


# 8 valid rows: 3 palindromic prize1, tail '321' and '789' tied at 2 (tie -> '321'),
# 1 off-schedule date (day 5), 1 duplicated date, 2 duplicated prize1 values.
ANOMALY_VALID = [
    row('2026-12-01', '123321'),  # palindrome, tail 321
    row('2026-12-16', '111111'),  # palindrome, tail 111
    row('2027-01-01', '123321'),  # palindrome + duplicate prize1, tail 321
    row('2027-01-01', '456789'),  # duplicate date, tail 789
    row('2027-01-16', '456789'),  # duplicate prize1, tail 789
    row('2027-02-05', '987654'),  # off schedule (day 5), tail 654
    row('2027-02-16', '246802'),  # tail 802
    row('2027-03-01', '135791'),  # tail 791
]
ANOMALY_INVALID = [
    {'date': '2027-13-01', 'prize1': '123456'},   # month 13
    {'date': '2027-02-30', 'prize1': '123321'},   # impossible day (would add a palindrome)
    {'date': '2027-04-05', 'prize1': '12345'},    # off-schedule date but 5-digit prize1
    {'date': '2027-04-16', 'prize1': None},
    {'date': '2027-04-16', 'prize1': '1234567'},  # 7 digits
    {'date': '2027-04-16', 'prize1': '12345\n'},
    {'date': '2027-05-01'},                       # missing prize1
    {'prize1': '123456'},                         # missing date
    {'date': '2027-05-16', 'prize1': 123456},     # int prize1
    {'date': 20270101, 'prize1': '123456'},       # int date
    'not a mapping',
    None,
]


class BinomialUpperTests(unittest.TestCase):
    def assertClose(self, actual, expected, tol=1e-12):
        self.assertLessEqual(abs(actual - expected), tol + tol * abs(expected))

    def test_edge_bounds(self):
        self.assertEqual(data_audit.binomial_upper(0, 10, 0.5), 1.0)
        self.assertEqual(data_audit.binomial_upper(-3, 10, 0.5), 1.0)
        self.assertEqual(data_audit.binomial_upper(0, 0, 0.001), 1.0)
        self.assertEqual(data_audit.binomial_upper(11, 10, 0.5), 0.0)
        self.assertEqual(data_audit.binomial_upper(1, 0, 0.001), 0.0)
        self.assertEqual(data_audit.binomial_upper(5, 5, 0.5), 0.5 ** 5)

    def test_single_trial_and_p_edges(self):
        self.assertClose(data_audit.binomial_upper(1, 1, 5e-6), 5e-6)
        self.assertEqual(data_audit.binomial_upper(1, 10, 0.0), 0.0)
        self.assertEqual(data_audit.binomial_upper(0, 10, 0.0), 1.0)
        self.assertEqual(data_audit.binomial_upper(1, 10, 1.0), 1.0)
        self.assertEqual(data_audit.binomial_upper(11, 10, 1.0), 0.0)

    def test_matches_manual_comb_sum(self):
        cases = [(2, 10, 0.1), (3, 50, 0.01), (1, 764, 0.001), (4, 764, 0.001),
                 (38, 100, 0.5), (5, 6, 0.999)]
        for k, n, p in cases:
            with self.subTest(k=k, n=n, p=p):
                expected = exact_binomial_upper(k, n, p)
                self.assertClose(data_audit.binomial_upper(k, n, p), expected)

    def test_known_values(self):
        # P(X >= 1) = 1 - (1-p)**n
        self.assertClose(data_audit.binomial_upper(1, 10, 0.1), 1 - 0.9 ** 10)
        self.assertClose(data_audit.binomial_upper(1, 764, 0.001), 1 - 0.999 ** 764)
        # All-success tail is p**n exactly.
        self.assertClose(data_audit.binomial_upper(10, 10, 0.1), 0.1 ** 10)

    def test_non_increasing_in_k_and_complements_lower_tail(self):
        previous = 1.0
        for k in range(0, 12):
            current = data_audit.binomial_upper(k, 10, 0.2)
            self.assertLessEqual(current, previous + 1e-15)
            previous = current
        lower = math.fsum(math.comb(10, j) * 0.2 ** j * 0.8 ** (10 - j)
                          for j in range(0, 3))
        self.assertClose(data_audit.binomial_upper(3, 10, 0.2), 1.0 - lower)

    def test_large_n_log_space_fallback(self):
        with self.assertRaises(OverflowError):
            math.comb(2000, 1000) * 0.5 ** 1000  # the direct path cannot fit a float
        upper = data_audit.binomial_upper(1000, 2000, 0.5)
        self.assertGreater(upper, 0.5)
        self.assertLess(upper, 0.52)
        mirrored = 1.0 - data_audit.binomial_upper(1001, 2000, 0.5)
        self.assertLess(abs(upper - mirrored), 1e-9)

    def test_invalid_arguments_raise_value_error(self):
        bad_calls = [
            (1, -1, 0.5), (1, 1.5, 0.5), (1, 10.0, 0.5), (1.5, 10, 0.5),
            (True, 10, 0.5), (1, True, 0.5),
            (1, 10, -0.01), (1, 10, 1.01), (1, 10, '0.5'), (1, 10, True),
            (1, 10, None), (1, None, 0.5),
        ]
        for k, n, p in bad_calls:
            with self.subTest(k=k, n=n, p=p), self.assertRaises(ValueError):
                data_audit.binomial_upper(k, n, p)


class AnomalyCatalogueTests(unittest.TestCase):
    def test_clean_fixture_has_expected_zero_anomalies(self):
        rows = clean_rows(100)
        self.assertEqual(len(rows), 100)
        self.assertEqual(sum(1 for r in rows if r['prize1'] == r['prize1'][::-1]), 0)
        self.assertEqual(len({r['prize1'][-3:] for r in rows}), 100)

        result = data_audit.anomaly_catalogue(rows)
        self.assertEqual(set(result), {'rows', 'anomalies'})
        self.assertEqual(result['rows'], 100)
        self.assertEqual([a['kind'] for a in result['anomalies']],
                         list(data_audit.ANOMALY_KINDS))
        self.assertEqual(len(result['anomalies']), len(data_audit.ANOMALY_KINDS))
        for item in result['anomalies']:
            self.assertTrue({'kind', 'count', 'expected', 'p_value', 'significant'}
                            <= set(item))
        found = by_kind(result)

        pal = found['palindromic_prize1']
        self.assertEqual(pal['count'], 0)
        self.assertEqual(pal['expected'], 100 / 1000)
        self.assertEqual(pal['p_value'], 1.0)
        self.assertFalse(pal['significant'])

        tail = found['tail3_most_common']
        # All 100 tails are distinct: count 1, tie resolved to the smallest suffix.
        self.assertEqual(tail['value'], '200')
        self.assertEqual(tail['count'], 1)
        self.assertEqual(tail['expected'], 100 / 1000)
        self.assertEqual(tail['p_value'],
                         exact_binomial_upper(1, 100, data_audit.TAIL3_PROB))
        self.assertEqual(tail['note'], 'uncorrected')
        self.assertFalse(tail['significant'])  # 1 - 0.999**100 ~ 0.095 > 0.05

        self.assertEqual(found['off_schedule_rows'],
                         {'kind': 'off_schedule_rows', 'count': 0, 'expected': 0,
                          'p_value': None, 'significant': False})
        self.assertEqual(found['duplicate_dates'],
                         {'kind': 'duplicate_dates', 'count': 0, 'expected': None,
                          'p_value': None, 'significant': False})
        self.assertEqual(found['duplicate_prize1'],
                         {'kind': 'duplicate_prize1', 'count': 0, 'expected': None,
                          'p_value': None, 'significant': False})
        self.assertEqual(json.loads(json.dumps(result)), result)

    def test_mixed_anomaly_fixture_counts_and_p_values(self):
        result = data_audit.anomaly_catalogue(ANOMALY_VALID + ANOMALY_INVALID)
        self.assertEqual(result['rows'], 8)  # invalid rows ignored
        found = by_kind(result)
        n = 8

        pal = found['palindromic_prize1']
        self.assertEqual(pal['kind'], 'palindromic_prize1')
        self.assertEqual(pal['count'], 3)
        self.assertEqual(pal['expected'], n / 1000)
        self.assertEqual(pal['p_value'], exact_binomial_upper(3, n, 1 / 1000))
        self.assertLess(pal['p_value'], 0.05)
        self.assertTrue(pal['significant'])

        tail = found['tail3_most_common']
        self.assertEqual(tail['value'], '321')  # '321' ties '789' at 2; smaller suffix wins
        self.assertEqual(tail['count'], 2)
        self.assertEqual(tail['expected'], n / 1000)
        self.assertEqual(tail['p_value'], exact_binomial_upper(2, n, 1 / 1000))
        self.assertEqual(tail['note'], 'uncorrected')
        self.assertTrue(tail['significant'])

        self.assertEqual(found['off_schedule_rows'],
                         {'kind': 'off_schedule_rows', 'count': 1, 'expected': 0,
                          'p_value': None, 'significant': False})
        self.assertEqual(found['duplicate_dates'],
                         {'kind': 'duplicate_dates', 'count': 1, 'expected': None,
                          'p_value': None, 'significant': False})
        self.assertEqual(found['duplicate_prize1'],
                         {'kind': 'duplicate_prize1', 'count': 2, 'expected': None,
                          'p_value': None, 'significant': False})
        self.assertEqual(json.loads(json.dumps(result)), result)

    def test_palindrome_examples_counted(self):
        rows = [
            row('2027-01-01', '123321'),
            row('2027-01-16', '111111'),
            row('2027-02-01', '123456'),
            row('2027-02-16', '654321'),
            row('2027-03-01', '987654'),
        ]
        found = by_kind(data_audit.anomaly_catalogue(rows))
        self.assertEqual(found['palindromic_prize1']['count'], 2)
        self.assertEqual(found['palindromic_prize1']['expected'], 5 / 1000)
        self.assertEqual(found['palindromic_prize1']['p_value'],
                         exact_binomial_upper(2, 5, 1 / 1000))
        self.assertEqual(found['tail3_most_common']['value'], '321')
        self.assertEqual(found['tail3_most_common']['count'], 2)

    def test_off_schedule_days_counted(self):
        rows = [
            row('2027-01-02', '112233'),
            row('2027-01-30', '223344'),
            row('2027-01-15', '334455'),
            row('2027-02-01', '445566'),
            row('2027-02-16', '556677'),
        ]
        found = by_kind(data_audit.anomaly_catalogue(rows))
        self.assertEqual(found['off_schedule_rows']['count'], 3)
        self.assertEqual(data_audit.anomaly_catalogue(rows)['rows'], 5)

    def test_duplicates_count_distinct_values_not_rows(self):
        rows = [row('2027-01-01', '111111')] * 3
        found = by_kind(data_audit.anomaly_catalogue(rows))
        self.assertEqual(found['duplicate_dates']['count'], 1)
        self.assertEqual(found['duplicate_prize1']['count'], 1)
        self.assertEqual(found['palindromic_prize1']['count'], 3)
        self.assertEqual(found['off_schedule_rows']['count'], 0)

    def test_empty_and_invalid_only_inputs(self):
        for rows in ([], iter([]), ANOMALY_INVALID):
            with self.subTest(rows=rows if isinstance(rows, list) else 'iter'):
                result = data_audit.anomaly_catalogue(rows)
                self.assertEqual(result['rows'], 0)
                found = by_kind(result)
                self.assertEqual(found['palindromic_prize1']['count'], 0)
                self.assertEqual(found['palindromic_prize1']['expected'], 0.0)
                self.assertEqual(found['palindromic_prize1']['p_value'], 1.0)
                self.assertFalse(found['palindromic_prize1']['significant'])
                tail = found['tail3_most_common']
                self.assertEqual(tail['value'], None)
                self.assertEqual(tail['count'], 0)
                self.assertEqual(tail['expected'], 0.0)
                self.assertEqual(tail['p_value'], 1.0)
                self.assertEqual(tail['note'], 'uncorrected')
                self.assertFalse(tail['significant'])
                self.assertEqual(found['off_schedule_rows']['count'], 0)
                self.assertEqual(found['duplicate_dates']['count'], 0)
                self.assertEqual(found['duplicate_prize1']['count'], 0)
                self.assertEqual(json.loads(json.dumps(result)), result)

    def test_generator_input_equals_list_input_and_keys_are_stable(self):
        list_result = data_audit.anomaly_catalogue(ANOMALY_VALID)
        gen_result = data_audit.anomaly_catalogue(iter(dict(r) for r in ANOMALY_VALID))
        self.assertEqual(gen_result, list_result)
        self.assertEqual(set(list_result), {'rows', 'anomalies'})
        self.assertEqual([a['kind'] for a in list_result['anomalies']],
                         ['palindromic_prize1', 'tail3_most_common', 'off_schedule_rows',
                          'duplicate_dates', 'duplicate_prize1'])

    def test_bad_rows_container_raises_value_error(self):
        for bad in ('2027-01-01', b'bytes', {'date': '2027-01-01', 'prize1': '123456'},
                    None, 42, 3.5):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                data_audit.anomaly_catalogue(bad)

    def test_sqlite_row_objects_accepted_like_dicts(self):
        conn = sqlite3.connect(':memory:')
        try:
            conn.execute('CREATE TABLE draws(date TEXT, prize1 TEXT)')
            conn.executemany('INSERT INTO draws(date, prize1) VALUES(?, ?)',
                             [(r['date'], r['prize1']) for r in ANOMALY_VALID])
            conn.commit()
            conn.row_factory = sqlite3.Row
            rows = conn.execute('SELECT date, prize1 FROM draws').fetchall()
            self.assertIsInstance(rows[0], sqlite3.Row)
            self.assertEqual(data_audit.anomaly_catalogue(rows),
                             data_audit.anomaly_catalogue(ANOMALY_VALID))
        finally:
            conn.close()

    def test_validity_rule_rejects_non_ascii_digits_and_timestamps(self):
        rows = [
            {'date': '2027-01-01', 'prize1': '１２３４５６'},      # full-width digits
            {'date': '2027-01-16', 'prize1': '١٢٣٤٥٦'},          # Arabic-Indic digits
            {'date': '2027-02-01 00:00:00', 'prize1': '123456'},  # timestamp not accepted
            row('2027-02-16', '123456'),                          # the one valid row
        ]
        result = data_audit.anomaly_catalogue(rows)
        self.assertEqual(result['rows'], 1)
        found = by_kind(result)
        self.assertEqual(found['palindromic_prize1']['count'], 0)
        self.assertEqual(found['off_schedule_rows']['count'], 0)


class FirstSeenLedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='t13-'))
        self.db_path = self.tmp / 'first_seen.sqlite'
        self.now = datetime(2026, 12, 25, 9, 30, tzinfo=THAILAND_TZ)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_ensure_schema_creates_table_and_is_idempotent(self):
        with swarm_store.connection(self.db_path) as conn:
            data_audit.ensure_schema(conn)
            data_audit.ensure_schema(conn)
            info = conn.execute('PRAGMA table_info(swarm_draw_first_seen)').fetchall()
        columns = {r[1]: r for r in info}
        self.assertEqual(list(columns), ['date', 'first_seen_at'])
        self.assertEqual(columns['date'][5], 1)            # PRIMARY KEY
        self.assertEqual(columns['first_seen_at'][3], 1)    # NOT NULL
        self.assertEqual(columns['first_seen_at'][2], 'TEXT')

    def test_record_first_seen_new_total_and_map(self):
        rows = [
            row('2026-12-16', '111111'),
            row('2026-12-01', '123321'),
            row('2026-12-16', '222222'),   # same date again -> still one date
            row('bad-date', '123456'),
            row('2027-01-01', '12345'),
            'not a mapping',
            row('2027-01-01', '456789'),
        ]
        with swarm_store.connection(self.db_path) as conn:
            result = data_audit.record_first_seen(conn, rows, now=self.now)
            self.assertEqual(result, {'new': ['2026-12-16', '2026-12-01', '2027-01-01'],
                                      'total': 3})
            mapping = data_audit.first_seen_map(conn)
            self.assertEqual(list(mapping), ['2026-12-01', '2026-12-16', '2027-01-01'])
            self.assertEqual(mapping, {'2026-12-01': self.now.isoformat(),
                                       '2026-12-16': self.now.isoformat(),
                                       '2027-01-01': self.now.isoformat()})
            count = conn.execute('SELECT COUNT(*) FROM swarm_draw_first_seen').fetchone()[0]
            self.assertEqual(count, 3)

    def test_second_call_is_idempotent_and_keeps_first_timestamp(self):
        rows = [row('2026-12-01', '123321'), row('2026-12-16', '111111')]
        later = datetime(2027, 1, 2, 10, 0, tzinfo=THAILAND_TZ)
        with swarm_store.connection(self.db_path) as conn:
            first = data_audit.record_first_seen(conn, rows, now=self.now)
            self.assertEqual(first, {'new': ['2026-12-01', '2026-12-16'], 'total': 2})
            second = data_audit.record_first_seen(conn, rows, now=later)
            self.assertEqual(second, {'new': [], 'total': 2})
            mapping = data_audit.first_seen_map(conn)
            self.assertEqual(set(mapping.values()), {self.now.isoformat()})
            self.assertNotIn(later.isoformat(), set(mapping.values()))

    def test_later_call_adds_only_new_dates_and_preserves_old_timestamps(self):
        early = [row('2026-12-01', '123321')]
        later = datetime(2027, 1, 2, 10, 0, tzinfo=THAILAND_TZ)
        all_rows = early + [row('2026-12-16', '111111'), row('2027-01-01', '456789')]
        with swarm_store.connection(self.db_path) as conn:
            data_audit.record_first_seen(conn, early, now=self.now)
            second = data_audit.record_first_seen(conn, all_rows, now=later)
            self.assertEqual(second, {'new': ['2026-12-16', '2027-01-01'], 'total': 3})
            mapping = data_audit.first_seen_map(conn)
            self.assertEqual(mapping['2026-12-01'], self.now.isoformat())
            self.assertEqual(mapping['2026-12-16'], later.isoformat())
            self.assertEqual(mapping['2027-01-01'], later.isoformat())

    def test_default_now_is_thailand_aware_iso(self):
        with swarm_store.connection(self.db_path) as conn:
            result = data_audit.record_first_seen(conn, [row('2027-01-01', '123456')])
            self.assertEqual(result, {'new': ['2027-01-01'], 'total': 1})
            stamp = data_audit.first_seen_map(conn)['2027-01-01']
        self.assertIsInstance(stamp, str)
        parsed = datetime.fromisoformat(stamp)
        self.assertIsNotNone(parsed.tzinfo)
        self.assertEqual(parsed.utcoffset(), timedelta(hours=7))

    def test_invalid_rows_store_nothing(self):
        with swarm_store.connection(self.db_path) as conn:
            result = data_audit.record_first_seen(conn, ANOMALY_INVALID, now=self.now)
            self.assertEqual(result, {'new': [], 'total': 0})
            self.assertEqual(data_audit.first_seen_map(conn), {})

    def test_empty_and_generator_rows(self):
        with swarm_store.connection(self.db_path) as conn:
            self.assertEqual(data_audit.record_first_seen(conn, [], now=self.now),
                             {'new': [], 'total': 0})
            gen = (r for r in [row('2027-01-16', '111111'), row('2027-01-01', '222222')])
            self.assertEqual(data_audit.record_first_seen(conn, gen, now=self.now),
                             {'new': ['2027-01-16', '2027-01-01'], 'total': 2})
            self.assertEqual(data_audit.first_seen_map(conn),
                             {'2027-01-01': self.now.isoformat(),
                              '2027-01-16': self.now.isoformat()})

    def test_first_seen_map_on_empty_db(self):
        with swarm_store.connection(self.db_path) as conn:
            data_audit.ensure_schema(conn)
            self.assertEqual(data_audit.first_seen_map(conn), {})
        self.assertEqual(data_audit.first_seen_map(self.db_path), {})

    def test_path_argument_supported(self):
        other = self.tmp / 'via_path.sqlite'
        result = data_audit.record_first_seen(
            other, [row('2027-01-01', '123456')], now=self.now)
        self.assertEqual(result, {'new': ['2027-01-01'], 'total': 1})
        self.assertEqual(data_audit.first_seen_map(other),
                         {'2027-01-01': self.now.isoformat()})

    def test_raw_sqlite_connection_commits_and_persists(self):
        raw_path = self.tmp / 'raw.sqlite'
        conn = sqlite3.connect(str(raw_path))
        try:
            result = data_audit.record_first_seen(
                conn, [row('2027-01-01', '123456')], now=self.now)
            self.assertEqual(result, {'new': ['2027-01-01'], 'total': 1})
        finally:
            conn.close()
        check = sqlite3.connect(str(raw_path))
        try:
            rows = check.execute(
                'SELECT date, first_seen_at FROM swarm_draw_first_seen').fetchall()
        finally:
            check.close()
        self.assertEqual(rows, [('2027-01-01', self.now.isoformat())])

    def test_missing_db_raises_instead_of_touching_default(self):
        with self.assertRaises(ValueError):
            data_audit.record_first_seen(None, [row('2027-01-01', '123456')], now=self.now)
        with self.assertRaises(ValueError):
            data_audit.first_seen_map(None)

    def test_ledger_has_no_update_or_delete_api(self):
        for name in ('update_first_seen', 'delete_first_seen', 'update', 'delete'):
            self.assertFalse(hasattr(data_audit, name))
        with swarm_store.connection(self.db_path) as conn:
            data_audit.record_first_seen(conn, [row('2027-01-01', '123456')], now=self.now)
            # Re-recording with a later timestamp never changes the stored row.
            data_audit.record_first_seen(conn, [row('2027-01-01', '999999')],
                                         now=self.now.replace(year=2030))
            stored = conn.execute(
                'SELECT date, first_seen_at FROM swarm_draw_first_seen').fetchall()
        self.assertEqual([tuple(r) for r in stored],
                         [('2027-01-01', self.now.isoformat())])


if __name__ == '__main__':
    unittest.main()
