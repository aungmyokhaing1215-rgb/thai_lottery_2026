import csv
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from ui.main_window import MainWindow
from ui.workers import ConnectionTestWorker, ImportWorker


APPLICATION = QApplication.instance() or QApplication([])


class FakeRepository:
    def __init__(self):
        self.saved = []
        self.connection_tested = False
        self.setup_requested = False

    def test_connection(self, create_database=False, create_table=False):
        self.connection_tested = True
        self.setup_requested = create_database and create_table
        return True

    def stats(self):
        return {
            "records": 1,
            "distinct_years": 1,
            "latest_draw": date(2024, 1, 16),
            "latest_3up": "007",
        }

    def fetch_available_years(self):
        return [2024]

    def fetch_records(self, year=None, search_3up=None, limit=1000, offset=0):
        return [
            {
                "draw_date": date(2024, 1, 16),
                "first_prize_6d": "000007",
                "prize_3up": "007",
                "source_ref": "vicha-w/thai-lotto-archive",
            }
        ]

    def upsert_3up_records(self, records, batch_size=500):
        self.saved.extend(records)
        return len(records), 0

    def export_3up_csv(self, filepath):
        return 1

    def export_3up_json(self, filepath):
        return 1


class UiWorkerTests(unittest.TestCase):
    def test_window_renders_filters_kpis_and_requested_theme(self):
        repository = FakeRepository()
        window = MainWindow(repository)

        self.assertIn("#0b1120", window.styleSheet())
        self.assertIn("#111c33", window.styleSheet())
        self.assertIn("#1e293b", window.styleSheet())
        self.assertIn("#38bdf8", window.styleSheet())
        self.assertEqual(window.table.columnCount(), 4)
        self.assertEqual(
            [
                window.table.horizontalHeaderItem(index).text()
                for index in range(window.table.columnCount())
            ],
            ["Draw Date", "First Prize (6D)", "3UP", "Source"],
        )

        window.refresh_data()
        self.assertEqual(window.total_kpi.value_label.text(), "1")
        self.assertEqual(window.years_kpi.value_label.text(), "1")
        self.assertEqual(
            window.latest_kpi.value_label.text(),
            "2024-01-16  ·  007",
        )
        self.assertEqual(window.year_filter.itemData(1), 2024)
        self.assertEqual(window.table.item(0, 2).text(), "007")
        self.assertEqual(window.table.item(0, 1).text(), "000007")
        for column in (1, 2):
            self.assertTrue(
                bool(
                    window.table.item(0, column).textAlignment()
                    & Qt.AlignmentFlag.AlignRight
                )
            )
        self.assertTrue(window.table.isSortingEnabled())
        self.assertTrue(window.table.alternatingRowColors())
        self.assertTrue(window.table.showGrid())
        window.close()

    def test_import_worker_scans_parses_and_upserts_offline(self):
        repository = FakeRepository()
        with tempfile.TemporaryDirectory() as temporary_directory:
            archive_file = Path(temporary_directory) / "draws.csv"
            with archive_file.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=["date", "first_prize"])
                writer.writeheader()
                writer.writerow({"date": "2024-01-16", "first_prize": "000007"})

            worker = ImportWorker(str(archive_file), repository)
            completed = []
            progress = []
            worker.completed.connect(
                lambda inserted, skipped: completed.append((inserted, skipped))
            )
            worker.progress.connect(
                lambda current, total, draw_date: progress.append(
                    (current, total, draw_date)
                )
            )
            worker.run()

        self.assertEqual(completed, [(1, 0)])
        self.assertEqual(progress, [(1, 1, "2024-01-16")])
        self.assertEqual(repository.saved[0]["prize_3up"], "007")

    def test_connection_worker_reports_success(self):
        repository = FakeRepository()
        worker = ConnectionTestWorker(repository)
        results = []
        worker.result.connect(lambda success, message: results.append((success, message)))

        worker.run()

        self.assertTrue(repository.connection_tested)
        self.assertFalse(repository.setup_requested)
        self.assertTrue(results[0][0])

    def test_connection_worker_can_request_database_setup(self):
        repository = FakeRepository()
        worker = ConnectionTestWorker(
            repository,
            create_database=True,
            create_table=True,
        )
        results = []
        worker.result.connect(lambda success, message: results.append((success, message)))

        worker.run()

        self.assertTrue(repository.connection_tested)
        self.assertTrue(repository.setup_requested)
        self.assertTrue(results[0][0])


if __name__ == "__main__":
    unittest.main()
