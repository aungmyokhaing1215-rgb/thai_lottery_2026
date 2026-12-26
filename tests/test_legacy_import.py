import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from db.repository import (
    DEFAULT_SOURCE_REF,
    LEGACY_MAX_DRAW_DATE,
    LEGACY_SOURCE_REF,
    LotteryRepository,
)
from services.feature_ablation import ablation_walk_forward
from services.ml_benchmark import (
    build_next_draw_watchlist,
    ranker_top_k,
    subperiod_drift_check,
    walk_forward_benchmark,
)


ROOT = Path(__file__).resolve().parents[1]
REQUESTED_LEGACY_CSV = ROOT / "db" / "thai_lottery_3up_1969_2006_2.csv"
ACTUAL_LEGACY_CSV = ROOT / "db" / "thai_lottery_3up_1969_2006.csv"
LEGACY_CSV = (
    REQUESTED_LEGACY_CSV
    if REQUESTED_LEGACY_CSV.exists()
    else ACTUAL_LEGACY_CSV
)


class FakeLegacyCursor:
    def __init__(self, connection):
        self.connection = connection
        self.rowcount = 0

    def executemany(self, statement, rows):
        self.connection.executemany_calls.append((statement, list(rows)))
        self.connection.executed.append((statement, list(rows)))
        if "INSERT IGNORE" not in statement:
            self.rowcount = 0
            return
        inserted = 0
        for draw_date, first_prize, prize_3up, source_ref in rows:
            if draw_date not in self.connection.rows_by_date:
                self.connection.rows_by_date[draw_date] = {
                    "draw_date": draw_date,
                    "first_prize_6d": first_prize,
                    "prize_3up": prize_3up,
                    "source_ref": source_ref,
                }
                inserted += 1
        self.rowcount = inserted
        self.connection.batch_inserts.append(inserted)

    def execute(self, statement, params=None):
        self.connection.executed.append((statement, params))

    def close(self):
        self.connection.cursor_closed = True


class FakeLegacyConnection:
    def __init__(self, initial_rows=None):
        self.rows_by_date = dict(initial_rows or {})
        self.executed = []
        self.executemany_calls = []
        self.batch_inserts = []
        self.committed = False
        self.rolled_back = False
        self.closed = False
        self.cursor_closed = False

    def cursor(self, dictionary=False):
        self.dictionary_cursor = dictionary
        return FakeLegacyCursor(self)

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


class LegacyCsvImportTests(unittest.TestCase):
    def setUp(self):
        self.config = {
            "host": "localhost",
            "port": 3306,
            "user": "test",
            "password": "test",
            "database": "thai_lottery",
        }
        self.repository = LotteryRepository(self.config)

    def test_legacy_csv_shape_and_values(self):
        self.assertTrue(LEGACY_CSV.exists())

        import csv

        with LEGACY_CSV.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            rows = list(reader)

        self.assertEqual(
            reader.fieldnames,
            ["draw_date", "first_prize_6d", "prize_3up", "source_ref"],
        )
        self.assertEqual(len(rows), 912)
        self.assertEqual(rows[0]["draw_date"], "1969-01-01")
        self.assertEqual(rows[-1]["draw_date"], "2006-12-16")
        self.assertEqual(
            {row["source_ref"] for row in rows},
            {LEGACY_SOURCE_REF},
        )
        self.assertTrue(all(len(row["first_prize_6d"]) == 6 for row in rows))
        self.assertTrue(all(len(row["prize_3up"]) == 3 for row in rows))

    def test_reimport_legacy_csv_is_idempotent_and_preserves_existing_rows(self):
        connection = FakeLegacyConnection()
        with patch(
            "db.repository.mysql.connector.connect",
            return_value=connection,
        ):
            first = self.repository.import_legacy_csv(LEGACY_CSV)
            self.assertEqual(first.total_rows, 912)
            self.assertEqual(first.valid_rows, 912)
            self.assertEqual(first.inserted, 912)
            self.assertEqual(first.ignored, 0)
            self.assertEqual(first.duplicates, 0)
            self.assertEqual(first.invalid, 0)
            self.assertEqual(first.skipped, 0)
            self.assertTrue(connection.committed)
            self.assertTrue(connection.closed)

            statement = connection.executemany_calls[0][0]
            self.assertIn("INSERT IGNORE", statement)
            self.assertNotIn("ON DUPLICATE KEY UPDATE", statement)

            verified_existing = {
                "draw_date": "2006-12-16",
                "first_prize_6d": "999999",
                "prize_3up": "999",
                "source_ref": DEFAULT_SOURCE_REF,
            }
            connection.rows_by_date["2006-12-16"] = dict(verified_existing)

            second = self.repository.import_legacy_csv(LEGACY_CSV)
            self.assertEqual(second.total_rows, 912)
            self.assertEqual(second.valid_rows, 912)
            self.assertEqual(second.inserted, 0)
            self.assertEqual(second.ignored, 912)
            self.assertEqual(second.skipped, 912)
            self.assertEqual(
                connection.rows_by_date["2006-12-16"],
                verified_existing,
            )
            self.assertTrue(connection.committed)

    def test_import_rejects_rows_after_cutoff_and_malformed_rows(self):
        content = "\n".join(
            [
                "draw_date,first_prize_6d,prize_3up,source_ref",
                "2006-12-16,123456,456,calendar_1969_2006_estimated_date",
                "2006-12-17,123457,457,calendar_1969_2006_estimated_date",
                "2007-01-01,123458,458,calendar_1969_2006_estimated_date",
                "2006-1-1,123459,459,calendar_1969_2006_estimated_date",
                "2006-11-01,12345,345,calendar_1969_2006_estimated_date",
                "2006-11-02,123456,12,calendar_1969_2006_estimated_date",
                "2006-11-03,123456,789,calendar_1969_2006_estimated_date",
                "2006-11-04,123456,456,",
                "2006-12-16,654321,321,calendar_1969_2006_estimated_date",
            ]
        ) + "\n"
        with tempfile.TemporaryDirectory() as temporary_directory:
            csv_path = Path(temporary_directory) / "guarded.csv"
            csv_path.write_text(content, encoding="utf-8")
            connection = FakeLegacyConnection()
            with patch(
                "db.repository.mysql.connector.connect",
                return_value=connection,
            ):
                summary = self.repository.import_legacy_csv(csv_path)

        self.assertEqual(summary.total_rows, 9)
        self.assertEqual(summary.valid_rows, 1)
        self.assertEqual(summary.inserted, 1)
        self.assertEqual(summary.ignored, 0)
        self.assertEqual(summary.duplicates, 1)
        self.assertEqual(summary.invalid, 7)
        self.assertEqual(summary.skipped, 8)
        inserted_rows = connection.executemany_calls[0][1]
        self.assertEqual(
            inserted_rows,
            [
                (
                    LEGACY_MAX_DRAW_DATE.isoformat(),
                    "123456",
                    "456",
                    LEGACY_SOURCE_REF,
                )
            ],
        )

    def test_import_header_validation(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            csv_path = Path(temporary_directory) / "bad-header.csv"
            csv_path.write_text(
                "draw_date,first_prize_6d\n2006-12-16,123456\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "source_ref"):
                self.repository.import_legacy_csv(csv_path)


class SourceRefFilteringTests(unittest.TestCase):
    def _mixed_rows(self):
        verified = [
            {
                "draw_date": date(2024, 1, 1) + timedelta(days=3 * index),
                "prize_3up": f"{(index * 37 + 11) % 1000:03d}",
                "source_ref": DEFAULT_SOURCE_REF,
            }
            for index in range(25)
        ]
        legacy = [
            {
                "draw_date": date(2024, 5, 1) + timedelta(days=3 * index),
                "prize_3up": f"{(index * 53 + 7) % 1000:03d}",
                "source_ref": LEGACY_SOURCE_REF,
            }
            for index in range(10)
        ]
        return verified, legacy, verified + legacy

    def test_walk_forward_defaults_to_all_rows_and_supports_source_ref_filter(self):
        verified, legacy, mixed = self._mixed_rows()

        verified_report = walk_forward_benchmark(
            verified,
            min_history=10,
            rolling_window=10,
        )
        default_report = walk_forward_benchmark(
            mixed,
            min_history=10,
            rolling_window=10,
        )
        verified_filtered = walk_forward_benchmark(
            mixed,
            min_history=10,
            rolling_window=10,
            source_ref=DEFAULT_SOURCE_REF,
        )
        legacy_report = walk_forward_benchmark(
            mixed,
            min_history=5,
            rolling_window=10,
            source_ref=LEGACY_SOURCE_REF,
        )
        all_report = walk_forward_benchmark(
            mixed,
            min_history=10,
            rolling_window=10,
            source_ref=None,
        )
        included_report = walk_forward_benchmark(
            mixed,
            min_history=10,
            rolling_window=10,
            include_legacy=True,
        )

        self.assertEqual(default_report.observations, 25)
        self.assertEqual(default_report, all_report)
        self.assertEqual(default_report, included_report)
        self.assertEqual(verified_filtered, verified_report)
        self.assertEqual(verified_filtered.observations, 15)
        self.assertEqual(legacy_report.observations, 5)
        self.assertEqual(
            default_report.last_test_date,
            legacy[-1]["draw_date"],
        )
        self.assertEqual(
            verified_filtered.last_test_date,
            verified[-1]["draw_date"],
        )

    def test_drift_watchlist_rankers_and_ablation_source_ref_filtering(self):
        verified, legacy, mixed = self._mixed_rows()
        target = legacy[-1]["draw_date"] + timedelta(days=1)

        default_drift = subperiod_drift_check(
            mixed,
            min_history=10,
            rolling_window=10,
        )
        self.assertEqual(
            default_drift,
            subperiod_drift_check(
                mixed,
                min_history=10,
                rolling_window=10,
                include_legacy=True,
            ),
        )
        verified_drift = subperiod_drift_check(
            mixed,
            min_history=10,
            rolling_window=10,
            source_ref=DEFAULT_SOURCE_REF,
        )
        self.assertEqual(
            verified_drift,
            subperiod_drift_check(
                verified,
                min_history=10,
                rolling_window=10,
            ),
        )
        legacy_drift = subperiod_drift_check(
            mixed,
            min_history=5,
            rolling_window=10,
            source_ref=LEGACY_SOURCE_REF,
        )
        self.assertNotEqual(default_drift, verified_drift)
        self.assertNotEqual(verified_drift, legacy_drift)

        default_watchlist = build_next_draw_watchlist(
            mixed,
            rolling_window=10,
            top_k=5,
        )
        self.assertEqual(
            default_watchlist.latest_draw_date,
            legacy[-1]["draw_date"],
        )
        verified_watchlist = build_next_draw_watchlist(
            mixed,
            rolling_window=10,
            top_k=5,
            source_ref=DEFAULT_SOURCE_REF,
        )
        self.assertEqual(
            verified_watchlist.latest_draw_date,
            verified[-1]["draw_date"],
        )

        default_top = ranker_top_k(
            mixed,
            target,
            rolling_window=10,
            k=5,
        )
        self.assertEqual(
            default_top,
            ranker_top_k(
                mixed,
                target,
                rolling_window=10,
                k=5,
                include_legacy=True,
            ),
        )
        self.assertEqual(
            ranker_top_k(
                mixed,
                target,
                rolling_window=10,
                k=5,
                source_ref=DEFAULT_SOURCE_REF,
            ),
            ranker_top_k(
                verified,
                target,
                rolling_window=10,
                k=5,
            ),
        )

        default_ablation = ablation_walk_forward(
            mixed,
            min_history=10,
            rolling_window=10,
        )
        self.assertEqual(default_ablation.observations, 25)
        verified_ablation = ablation_walk_forward(
            mixed,
            min_history=10,
            rolling_window=10,
            source_ref=DEFAULT_SOURCE_REF,
        )
        self.assertEqual(verified_ablation.observations, 15)


if __name__ == "__main__":
    unittest.main()
