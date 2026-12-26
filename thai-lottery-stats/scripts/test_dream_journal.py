"""Synthetic tests for the dream journal (`dream_journal`). Temp sqlite only — no real DB/network."""
from datetime import datetime
import hashlib
import math
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

import numpy as np

import dream_journal
import llm_god_v10
from thai_time import THAILAND_TZ

UNIFORM = np.full((6, 10), 0.1)
NOW = datetime(2026, 12, 25, 10, 30, 0, tzinfo=THAILAND_TZ)


def _tail(m, positions=6):
    """Reference tail from the contract: Sum_{k=m..positions} C(positions,k) 0.1^k 0.9^(n-k)."""
    return sum(math.comb(positions, k) * 0.1 ** k * 0.9 ** (positions - k)
               for k in range(m, positions + 1))


class DreamJournalBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='t12-'))
        self.db_path = self.tmp / 'dream_journal.sqlite3'
        self._patch = mock.patch.object(dream_journal, 'DB', self.db_path)
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)


class SchemaConnectionTest(DreamJournalBase):
    def test_connection_creates_schema_and_row_factory(self):
        with dream_journal.connection() as conn:
            cols = {row['name'] for row in conn.execute('PRAGMA table_info(dream_entries)')}
            self.assertEqual(cols, {'id', 'created_at', 'target_date', 'text', 'numbers', 'locked_at'})
            self.assertIsNotNone(conn.row_factory)

    def test_connection_explicit_db_path(self):
        other = self.tmp / 'sub' / 'other.sqlite3'
        with dream_journal.connection(other) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM dream_entries').fetchone()[0], 0)
        self.assertTrue(other.exists())

    def test_module_db_untouched_real_path(self):
        # the patched module DB points at the temp dir; the repo default is never created by tests
        self.assertEqual(dream_journal.DB, self.db_path)


class LogEntriesTest(DreamJournalBase):
    def test_roundtrip_with_numbers_from_mixed_digits(self):
        stored = dream_journal.log_dream(
            'ฝันเห็นงูเลื้อยผ่านเลข 4 8 2 กับ 9 1 7', [4, '8', 2, '9', 1, '7'],
            target_date='2027-01-16', now=NOW)
        self.assertEqual(stored['text'], 'ฝันเห็นงูเลื้อยผ่านเลข 4 8 2 กับ 9 1 7')
        self.assertEqual(stored['numbers'], ['4', '8', '2', '9', '1', '7'])
        self.assertEqual(stored['target_date'], '2027-01-16')
        self.assertEqual(stored['locked_at'], NOW.isoformat())
        self.assertEqual(stored['created_at'], NOW.isoformat())
        self.assertEqual(stored['id'], 1)

        rows = dream_journal.entries()
        self.assertEqual(rows, [stored])

    def test_six_digit_string_is_read_as_six_single_digits(self):
        stored = dream_journal.log_dream(' dreamed 482917 ', '482917', now=NOW)
        self.assertEqual(stored['numbers'], ['4', '8', '2', '9', '1', '7'])
        self.assertIsNone(stored['target_date'])
        self.assertEqual(dream_journal.entries()[0]['numbers'], ['4', '8', '2', '9', '1', '7'])

    def test_numbers_none_stores_empty_list(self):
        stored = dream_journal.log_dream('no digits here', None, target_date='2027-01-01', now=NOW)
        self.assertEqual(stored['numbers'], [])
        self.assertEqual(dream_journal.entries()[0]['numbers'], [])

    def test_entries_ascending_id_and_target_filter(self):
        first = dream_journal.log_dream('one', ['1'], target_date='2027-01-01', now=NOW)
        second = dream_journal.log_dream('two', ['2', '3'], target_date='2027-01-16', now=NOW)
        third = dream_journal.log_dream('three', ['4'], target_date='2027-01-01', now=NOW)
        self.assertEqual([first['id'], second['id'], third['id']], [1, 2, 3])
        all_rows = dream_journal.entries()
        self.assertEqual([row['id'] for row in all_rows], [1, 2, 3])
        jan1 = dream_journal.entries(target_date='2027-01-01')
        self.assertEqual([row['text'] for row in jan1], ['one', 'three'])
        self.assertEqual(dream_journal.entries(target_date='2027-02-01'), [])

    def test_explicit_db_path_and_open_connection(self):
        path = self.tmp / 'direct.sqlite3'
        row = dream_journal.log_dream('via path', ['7'], db=path, now=NOW)
        self.assertEqual(dream_journal.entries(db=path), [row])
        with dream_journal.connection(path) as conn:
            again = dream_journal.entries(db=conn)
            self.assertEqual(again, [row])
            log_via_conn = dream_journal.log_dream('via conn', ['9'], db=conn, now=NOW)
            self.assertEqual(log_via_conn['id'], 2)
        self.assertEqual(dream_journal.DB, self.db_path)

    def test_validation_rejects_bad_input(self):
        bad_texts = ['', '   ', None, 123]
        for text in bad_texts:
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    dream_journal.log_dream(text)
        bad_numbers = [
            ['10'], [12], [10], [-1], [1.5], [None], [True],
            [], list(range(13)),
            '12345', '1234567', 'abcdef', 123456,
            '01234567',
        ]
        for numbers in bad_numbers:
            with self.subTest(numbers=numbers):
                with self.assertRaises(ValueError):
                    dream_journal.log_dream('bad digits', numbers)
        for target in ('2027/01/01', '01012027', 20270101):
            with self.subTest(target=target):
                with self.assertRaises(ValueError):
                    dream_journal.log_dream('bad target', ['1'], target_date=target)
        self.assertEqual(dream_journal.entries(), [])

    def test_accepts_twelve_digits_boundary(self):
        stored = dream_journal.log_dream('twelve', list('012345678901'), now=NOW)
        self.assertEqual(len(stored['numbers']), 12)


class AppendOnlyTest(DreamJournalBase):
    def test_no_update_or_delete_api(self):
        names = [name for name in dir(dream_journal)
                 if 'update' in name.lower() or 'delete' in name.lower()]
        self.assertEqual(names, [])
        source = Path(dream_journal.__file__).read_text(encoding='utf-8')
        self.assertNotIn('UPDATE ', source)
        self.assertNotIn('DELETE ', source)

    def test_re_log_creates_new_id_and_keeps_old_row(self):
        first = dream_journal.log_dream('first dream', ['1', '2'], target_date='2027-01-16', now=NOW)
        second = dream_journal.log_dream('first dream', ['1', '2'], target_date='2027-01-16', now=NOW)
        self.assertNotEqual(first['id'], second['id'])
        rows = dream_journal.entries()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0], first)
        self.assertEqual(rows[1], second)
        self.assertEqual(rows[0]['locked_at'], rows[1]['locked_at'])


class DreamTicketsTest(unittest.TestCase):
    NUMBERS = ['4', '8', '2', '9', '1', '7']
    TARGET = '2027-01-16'

    def test_default_seed_formula(self):
        expected = int(hashlib.sha256(f'dream:{self.TARGET}:{"-".join(self.NUMBERS)}'.encode())
                       .hexdigest()[:12], 16)
        self.assertEqual(dream_journal.dream_seed(self.NUMBERS, self.TARGET), expected)

    def test_tickets_deterministic_five_distinct_six_digit(self):
        tickets = dream_journal.dream_tickets(self.NUMBERS, target_date=self.TARGET)
        self.assertEqual(len(tickets), 5)
        self.assertEqual(len(set(tickets)), 5)
        for ticket in tickets:
            self.assertIsInstance(ticket, str)
            self.assertRegex(ticket, r'^[0-9]{6}$')
        # per-position no-repeat (same invariant as spread-v1)
        for pos in range(6):
            self.assertEqual(len({ticket[pos] for ticket in tickets}), 5)
        self.assertEqual(tickets, dream_journal.dream_tickets(self.NUMBERS, target_date=self.TARGET))
        seed = int(hashlib.sha256(f'dream:{self.TARGET}:4-8-2-9-1-7'.encode()).hexdigest()[:12], 16)
        self.assertEqual(tickets, llm_god_v10.spread(UNIFORM, seed))

    def test_six_digit_string_input_matches_digit_list(self):
        a = dream_journal.dream_tickets('482917', target_date=self.TARGET)
        b = dream_journal.dream_tickets(self.NUMBERS, target_date=self.TARGET)
        self.assertEqual(a, b)

    def test_explicit_seed_and_target_sensitivity(self):
        explicit = dream_journal.dream_tickets(self.NUMBERS, target_date=self.TARGET, seed=12345)
        self.assertEqual(explicit, llm_god_v10.spread(UNIFORM, 12345))
        other = dream_journal.dream_tickets(self.NUMBERS, target_date='2027-02-01')
        self.assertNotEqual(dream_journal.dream_tickets(self.NUMBERS, target_date=self.TARGET), other)


class MatchProbabilityTest(unittest.TestCase):
    def test_match_prob_at_least_six_equals_one_in_a_million(self):
        self.assertAlmostEqual(dream_journal.match_prob_at_least(6), 1e-6, places=15)
        self.assertAlmostEqual(dream_journal.match_prob_at_least(6), 0.1 ** 6, places=15)
        self.assertAlmostEqual(dream_journal.match_prob_at_least(6, 6), 1e-6, places=15)

    def test_match_prob_at_least_five_matches_exact_formula(self):
        self.assertEqual(dream_journal.match_prob_at_least(5), _tail(5))
        self.assertAlmostEqual(dream_journal.match_prob_at_least(5), 5.5e-5, places=10)
        self.assertAlmostEqual(dream_journal.match_prob_at_least(5) - _tail(6), 5.4e-5, places=10)

    def test_match_prob_bounds_and_other_positions(self):
        self.assertEqual(dream_journal.match_prob_at_least(0), 1.0)
        self.assertEqual(dream_journal.match_prob_at_least(-1), 1.0)
        self.assertEqual(dream_journal.match_prob_at_least(7), 0.0)
        self.assertEqual(dream_journal.match_prob_at_least(3), _tail(3))
        self.assertEqual(dream_journal.match_prob_at_least(2, positions=2), _tail(2, 2))
        self.assertAlmostEqual(dream_journal.match_prob_at_least(2, positions=2), 0.01, places=12)
        for bad in (('6',), (5, 0), (6, 'six')):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    dream_journal.match_prob_at_least(*bad)


class MalleabilityTest(unittest.TestCase):
    def test_exact_match_gives_one_in_a_million(self):
        report = dream_journal.malleability('123456', ['123456', '654321', '000000'])
        self.assertEqual(report, {
            'best_positions': 6,
            'p_at_least': dream_journal.match_prob_at_least(6),
            'note': 'post-hoc match probability — not evidence',
        })
        self.assertAlmostEqual(report['p_at_least'], 1e-6, places=15)

    def test_best_positions_is_max_over_tickets(self):
        report = dream_journal.malleability('123456', ['123400', '999999', '000000'])
        self.assertEqual(report['best_positions'], 4)
        self.assertEqual(report['p_at_least'], dream_journal.match_prob_at_least(4))
        self.assertAlmostEqual(report['p_at_least'], _tail(4), places=15)
        self.assertAlmostEqual(report['p_at_least'], 0.00127, places=12)
        self.assertEqual(report['note'], 'post-hoc match probability — not evidence')

    def test_no_matches_and_validation(self):
        report = dream_journal.malleability('123456', ['000000'])
        self.assertEqual(report['best_positions'], 0)
        self.assertEqual(report['p_at_least'], 1.0)
        for actual, tickets in (('12345', ['123456']), ('abcdef', ['123456']), ('123456', [])):
            with self.subTest(actual=actual, tickets=tickets):
                with self.assertRaises(ValueError):
                    dream_journal.malleability(actual, tickets)


if __name__ == '__main__':
    unittest.main(verbosity=2)
