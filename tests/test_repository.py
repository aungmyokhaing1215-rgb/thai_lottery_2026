import csv
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from db.repository import (
    DEFAULT_SOURCE_REF,
    LEGACY_SOURCE_REF,
    LotteryRepository,
)


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, statement, params=None):
        self.connection.executed.append((statement, params))

    def executemany(self, statement, rows):
        self.connection.executemany_calls.append((statement, list(rows)))

    def fetchall(self):
        return self.connection.rows

    def fetchone(self):
        if self.connection.fetchone_values:
            return self.connection.fetchone_values.pop(0)
        return self.connection.fetchone_value

    def close(self):
        self.connection.cursor_closed = True


class FakeConnection:
    def __init__(self, rows=None, fetchone_value=(1,), fetchone_values=None):
        self.rows = rows or []
        self.fetchone_value = fetchone_value
        self.fetchone_values = list(fetchone_values or [])
        self.executed = []
        self.executemany_calls = []
        self.committed = False
        self.rolled_back = False
        self.closed = False
        self.cursor_closed = False

    def cursor(self, dictionary=False):
        self.dictionary_cursor = dictionary
        return FakeCursor(self)

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


class LotteryRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.config = {
            "host": "localhost",
            "port": 3306,
            "user": "test",
            "password": "test",
            "database": "thai_lottery",
        }

    def test_upsert_batches_valid_rows_and_counts_duplicates_or_invalid_rows(self):
        connection = FakeConnection()
        repository = LotteryRepository(self.config)
        records = [
            {
                "draw_date": "2024-01-16",
                "first_prize_6d": "000007",
                "prize_3up": "007",
            },
            {
                "draw_date": "2024-01-16",
                "first_prize_6d": "000041",
                "prize_3up": "041",
            },
            {
                "draw_date": "2024-02-01",
                "first_prize_6d": "000203",
                "prize_3up": "203",
            },
            {
                "draw_date": "2024-02-16",
                "first_prize_6d": "000123",
                "prize_3up": "456",
            },
        ]

        with patch("db.repository.mysql.connector.connect", return_value=connection):
            inserted_or_updated, skipped = repository.upsert_3up_records(
                records, batch_size=1
            )

        self.assertEqual((inserted_or_updated, skipped), (2, 2))
        self.assertEqual(len(connection.executemany_calls), 2)
        statement, first_batch = connection.executemany_calls[0]
        self.assertIn("ON DUPLICATE KEY UPDATE", statement)
        self.assertIn("VALUES (%s, %s, %s, %s)", statement)
        self.assertEqual(first_batch[0][:3], ("2024-01-16", "000007", "007"))
        self.assertTrue(connection.committed)
        self.assertTrue(connection.closed)

    def test_fetch_records_parameterizes_filters_and_pagination(self):
        connection = FakeConnection(rows=[{"draw_date": date(2024, 1, 16)}])
        repository = LotteryRepository(self.config)

        with patch("db.repository.mysql.connector.connect", return_value=connection):
            rows = repository.fetch_records(
                year=2024,
                search_3up="04",
                limit=25,
                offset=50,
            )

        statement, parameters = connection.executed[0]
        self.assertIn("draw_date >= %s AND draw_date < %s", statement)
        self.assertIn("prize_3up LIKE %s", statement)
        self.assertEqual(
            parameters,
            ("2024-01-01", "2025-01-01", "%04%", 25, 50),
        )
        self.assertEqual(len(rows), 1)
        self.assertTrue(connection.closed)

    def test_fetch_benchmark_records_is_ordered_chronologically(self):
        connection = FakeConnection(
            rows=[
                {"draw_date": date(2024, 1, 1), "prize_3up": "007"},
                {"draw_date": date(2024, 1, 2), "prize_3up": "041"},
            ]
        )
        repository = LotteryRepository(self.config)

        with patch("db.repository.mysql.connector.connect", return_value=connection):
            rows = repository.fetch_benchmark_records()

        self.assertIn("ORDER BY draw_date ASC", connection.executed[0][0])
        self.assertNotIn("WHERE", connection.executed[0][0])
        self.assertEqual(connection.executed[0][1], ())
        self.assertEqual(len(rows), 2)
        self.assertTrue(connection.closed)

    def test_benchmark_and_query_layers_support_source_ref_filters(self):
        connection = FakeConnection(rows=[])
        repository = LotteryRepository(self.config)

        with patch("db.repository.mysql.connector.connect", return_value=connection):
            repository.fetch_benchmark_records()
            repository.fetch_benchmark_records(source_ref=LEGACY_SOURCE_REF)
            repository.fetch_benchmark_records(source_ref=DEFAULT_SOURCE_REF)
            repository.fetch_records(
                source_ref=LEGACY_SOURCE_REF,
                limit=5,
            )

        default_query, default_params = connection.executed[0]
        self.assertNotIn("WHERE", default_query)
        self.assertEqual(default_params, ())

        legacy_query, legacy_params = connection.executed[1]
        self.assertIn("WHERE source_ref = %s", legacy_query)
        self.assertEqual(legacy_params, (LEGACY_SOURCE_REF,))

        verified_query, verified_params = connection.executed[2]
        self.assertIn("WHERE source_ref = %s", verified_query)
        self.assertEqual(verified_params, (DEFAULT_SOURCE_REF,))

        records_query, records_params = connection.executed[3]
        self.assertIn("source_ref = %s", records_query)
        self.assertEqual(records_params, (LEGACY_SOURCE_REF, 5, 0))

    def test_connection_can_create_database_and_table_on_request(self):
        server_connection = FakeConnection()
        database_connection = FakeConnection()
        repository = LotteryRepository(self.config)

        with (
            patch(
                "db.repository.mysql.connector.connect",
                side_effect=[server_connection, database_connection],
            ) as connect,
            patch.object(repository, "initialize_schema") as initialize_schema,
        ):
            self.assertTrue(
                repository.test_connection(
                    create_database=True,
                    create_table=True,
                )
            )

        self.assertIn("CREATE DATABASE IF NOT EXISTS `thai_lottery`", server_connection.executed[0][0])
        self.assertNotIn("database", connect.call_args_list[0].kwargs)
        initialize_schema.assert_called_once_with()
        self.assertTrue(server_connection.closed)
        self.assertTrue(database_connection.closed)

    def test_exports_contain_only_the_requested_columns(self):
        records = [
            {
                "draw_date": date(2024, 1, 16),
                "first_prize_6d": "000007",
                "prize_3up": "007",
            }
        ]
        repository = LotteryRepository(self.config)

        with tempfile.TemporaryDirectory() as temporary_directory:
            csv_path = Path(temporary_directory) / "results.csv"
            json_path = Path(temporary_directory) / "results.json"
            with patch.object(repository, "_export_records", return_value=records):
                self.assertEqual(repository.export_3up_csv(csv_path), 1)
                self.assertEqual(repository.export_3up_json(json_path), 1)

            with csv_path.open(encoding="utf-8-sig", newline="") as stream:
                csv_rows = list(csv.DictReader(stream))
            json_rows = json.loads(json_path.read_text(encoding="utf-8"))

        expected_keys = ["draw_date", "first_prize_6d", "prize_3up"]
        self.assertEqual(list(csv_rows[0].keys()), expected_keys)
        self.assertEqual(list(json_rows[0].keys()), expected_keys)
        self.assertEqual(csv_rows[0]["prize_3up"], "007")
        self.assertEqual(json_rows[0]["prize_3up"], "007")

    def test_stats_and_available_years_supply_dashboard_kpis_and_filter_options(self):
        stats_connection = FakeConnection(
            fetchone_values=[
                (420, 20, date(2026, 12, 17), 310),
                ("203",),
            ]
        )
        years_connection = FakeConnection(rows=[(2026,), (2025,), (2024,)])
        repository = LotteryRepository(self.config)

        with patch(
            "db.repository.mysql.connector.connect",
            side_effect=[stats_connection, years_connection],
        ):
            stats = repository.stats()
            years = repository.fetch_available_years()

        self.assertEqual(stats["records"], 420)
        self.assertEqual(stats["distinct_years"], 20)
        self.assertEqual(stats["latest_draw"], date(2026, 12, 17))
        self.assertEqual(stats["latest_3up"], "203")
        self.assertEqual(stats["unique_3up"], 310)
        self.assertEqual(years, [2026, 2025, 2024])


if __name__ == "__main__":
    unittest.main()
