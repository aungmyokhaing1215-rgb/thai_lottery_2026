import csv
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QAbstractItemView, QApplication

from services.ml_benchmark import (
    MODEL_NAMES,
    TOP_K_VALUES,
    build_next_draw_watchlist,
    format_report,
    walk_forward_benchmark,
)
from ui.benchmark_tab import BenchmarkTab
from ui.main_window import MainWindow
from ui.workers import BenchmarkWorker


APPLICATION = QApplication.instance() or QApplication([])


class BenchmarkRepository:
    def __init__(self, count=14):
        first_date = date(2024, 1, 1)
        codes = ("007", "041", "203", "007", "110")
        self.rows = [
            {
                "draw_date": first_date + timedelta(days=index),
                "prize_3up": codes[index % len(codes)],
            }
            for index in range(count)
        ]

    def fetch_benchmark_records(self):
        return self.rows


class BenchmarkUiTests(unittest.TestCase):
    def test_main_window_keeps_import_tab_and_adds_benchmark_tab(self):
        window = MainWindow()

        self.assertEqual(window.tabs.count(), 2)
        self.assertEqual(window.tabs.tabText(0), "Import & Data")
        self.assertEqual(window.tabs.tabText(1), "Walk-Forward Benchmark")
        self.assertEqual(window.benchmark_tab.views.count(), 7)
        self.assertEqual(window.table.columnCount(), 4)
        window.close()

    def test_benchmark_layout_keeps_date_range_and_table_content_visible(self):
        window = MainWindow()
        benchmark_tab = window.benchmark_tab
        report = walk_forward_benchmark(
            BenchmarkRepository().rows,
            min_history=10,
            rolling_window=10,
        )
        benchmark_tab.display_report(report, format_report(report), (10, 10))
        window.resize(1240, 900)
        window.tabs.setCurrentIndex(1)
        window.show()
        APPLICATION.processEvents()

        date_label = benchmark_tab.date_range_kpi.value_label
        self.assertFalse(date_label.wordWrap())
        self.assertIn(" → ", date_label.text())
        self.assertLessEqual(
            QFontMetrics(date_label.font()).horizontalAdvance(date_label.text()),
            date_label.width(),
        )
        self.assertGreaterEqual(
            benchmark_tab.comparison_table.columnWidth(1),
            140,
        )
        self.assertGreaterEqual(
            benchmark_tab.audit_table.columnWidth(2),
            130,
        )
        self.assertGreaterEqual(
            benchmark_tab.audit_table.columnWidth(6),
            550,
        )
        self.assertGreaterEqual(
            benchmark_tab.comparison_table.columnWidth(1),
            QFontMetrics(
                benchmark_tab.comparison_table.item(0, 1).font()
            ).horizontalAdvance("uniform_random")
            + 16,
        )
        preview_item = benchmark_tab.audit_table.item(0, 6)
        self.assertLessEqual(
            QFontMetrics(preview_item.font()).horizontalAdvance(preview_item.text())
            + 16,
            benchmark_tab.audit_table.columnWidth(6),
        )
        self.assertEqual(
            benchmark_tab.audit_table.horizontalScrollBarPolicy(),
            Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        self.assertIn(
            "QTableWidget#runHistoryTable::item:selected",
            window.styleSheet(),
        )
        self.assertIn("color: #f8fafc;", window.styleSheet())
        benchmark_tab.views.setCurrentIndex(2)
        APPLICATION.processEvents()
        self.assertGreater(benchmark_tab.audit_table.horizontalScrollBar().maximum(), 0)
        window.close()

    def test_benchmark_controls_and_report_table_are_populated(self):
        tab = BenchmarkTab()
        repository = BenchmarkRepository()
        worker = BenchmarkWorker(repository, min_history=10, rolling_window=10)
        results = []
        run_results = []
        watchlists = []
        loop = QEventLoop()
        worker.finished.connect(
            lambda report, text, params_key: results.append(
                (report, text, params_key)
            )
        )

        def capture_run_result(run_id, report, text, key):
            run_results.append((run_id, report, text, key))
            loop.quit()

        worker.finished_for_run.connect(capture_run_result)
        worker.watchlist_ready.connect(
            lambda run_id, watchlist: watchlists.append((run_id, watchlist))
        )
        worker.error.connect(lambda message: (results.append(message), loop.quit()))
        worker.start()
        QTimer.singleShot(10000, loop.quit)
        loop.exec()
        worker.wait()

        self.assertEqual(tab.min_history.value(), 100)
        self.assertEqual(tab.min_history.minimum(), 10)
        self.assertEqual(tab.min_history.maximum(), 5000)
        self.assertEqual(tab.rolling_window.value(), 100)
        self.assertEqual(
            tab.disclaimer_label.text(),
            tab.DISCLAIMER,
        )
        self.assertEqual(tab.comparison_table.rowCount(), len(TOP_K_VALUES) * len(MODEL_NAMES))
        self.assertEqual(
            [
                tab.comparison_table.horizontalHeaderItem(index).text()
                for index in range(tab.comparison_table.columnCount())
            ],
            tab.COMPARISON_COLUMNS,
        )
        self.assertEqual(len(results), 1)
        report, formatted_text, params_key = results[0]
        self.assertEqual(len(run_results), 1)
        self.assertEqual(run_results[0][0], 0)
        self.assertEqual(len(watchlists), 1)
        self.assertEqual(watchlists[0][0], 0)
        self.assertEqual(watchlists[0][1].latest_draw_date, date(2024, 1, 14))
        self.assertEqual(params_key, (10, 10))
        tab.set_running(True)
        self.assertFalse(tab.run_button.isEnabled())
        self.assertTrue(tab.min_history.isEnabled())
        tab.set_running(False)
        tab.display_report(report, formatted_text, params_key)
        self.assertEqual(tab.evaluated_kpi.value_label.text(), "4")
        self.assertEqual(tab.report_console.toPlainText(), formatted_text)
        self.assertTrue(tab.export_button.isEnabled())
        self.assertEqual(tab.audit_table.rowCount(), report.observations)
        self.assertEqual(
            tab.comparison_table.editTriggers(),
            QAbstractItemView.EditTrigger.NoEditTriggers,
        )
        tab.close()

    def test_watchlist_view_copy_top_k_and_csv_export(self):
        tab = BenchmarkTab()
        watchlist = build_next_draw_watchlist(
            BenchmarkRepository().rows,
            rolling_window=10,
            top_k=50,
        )
        tab.display_watchlist(watchlist)

        self.assertEqual(tab.views.tabText(6), "Next-Draw Watchlist")
        self.assertIn("INCONCLUSIVE", tab.watchlist_warning.text())
        self.assertIn("verify official GLO schedule", tab.watchlist_target_label.text())
        self.assertEqual(tab.heuristic_watchlist_table.rowCount(), 10)
        self.assertEqual(tab.statistical_watchlist_table.rowCount(), 10)
        tab.watchlist_top_k.setCurrentIndex(tab.watchlist_top_k.findData(25))
        self.assertEqual(tab.heuristic_watchlist_table.rowCount(), 25)
        self.assertEqual(tab.statistical_watchlist_table.rowCount(), 25)

        tab.copy_watchlist()
        clipboard_text = QApplication.clipboard().text()
        self.assertIn("Historical heuristic only", clipboard_text)
        self.assertIn("Statistical ML", clipboard_text)
        self.assertIn("3UP", clipboard_text)

        with tempfile.TemporaryDirectory() as temporary_directory:
            export_path = Path(temporary_directory) / "watchlist.csv"
            with patch(
                "ui.benchmark_tab.QFileDialog.getSaveFileName",
                return_value=(str(export_path), "CSV files (*.csv)"),
            ):
                tab.export_watchlist_csv()
            with export_path.open(encoding="utf-8-sig", newline="") as stream:
                exported = list(csv.DictReader(stream))
        self.assertEqual(len(exported), 50)
        self.assertEqual(
            {row["Ranker"] for row in exported},
            {"Heuristic", "Statistical ML"},
        )
        self.assertIn("Rolling Freq", exported[0])
        self.assertIn("Tentative Target Date", exported[0])
        self.assertIn("Notice", exported[0])
        tab.close()

    def test_run_history_restores_results_and_audit_filters(self):
        repository = BenchmarkRepository()
        first_report = walk_forward_benchmark(
            repository.rows,
            min_history=10,
            rolling_window=10,
        )
        second_report = walk_forward_benchmark(
            repository.rows,
            min_history=11,
            rolling_window=10,
        )
        tab = BenchmarkTab()
        tab.display_report(first_report, format_report(first_report), (10, 10))
        tab.display_report(second_report, format_report(second_report), (11, 10))

        self.assertEqual(tab.run_history_table.rowCount(), 2)
        self.assertEqual(tab.evaluated_kpi.value_label.text(), "3")
        tab._load_run_row(0)
        self.assertEqual(tab.evaluated_kpi.value_label.text(), "4")
        self.assertEqual(
            tab.report_console.toPlainText(),
            format_report(first_report),
        )
        self.assertIn("multiple comparisons", tab.conclusion_kpi.value_label.toolTip())

        tab.audit_k.setCurrentIndex(tab.audit_k.findData(100))
        tab.audit_hits_only.setChecked(True)
        self.assertTrue(
            all(
                any(
                    tab.audit_table.item(row, column).text() == "Yes"
                    for column in (3, 5)
                )
                for row in range(tab.audit_table.rowCount())
            )
        )
        tab.audit_filter.setText("2024-01-0")
        self.assertLessEqual(tab.audit_table.rowCount(), first_report.observations)
        self.assertIn("Expected Random:", tab.audit_summary.text())
        self.assertFalse(tab.auto_run.isChecked())
        self.assertFalse(tab.auto_run_timer.isActive())

        tab.audit_filter.clear()
        tab.audit_hits_only.setChecked(False)
        with tempfile.TemporaryDirectory() as temporary_directory:
            export_path = Path(temporary_directory) / "audit.csv"
            with patch(
                "ui.benchmark_tab.QFileDialog.getSaveFileName",
                return_value=(str(export_path), "CSV files (*.csv)"),
            ):
                tab.export_audit_csv()
            with export_path.open(encoding="utf-8-sig", newline="") as stream:
                exported = list(csv.DictReader(stream))
        self.assertEqual(len(exported), first_report.observations)
        self.assertIn("heuristic_top_10", exported[0])

        tab.auto_run.setChecked(True)
        tab.min_history.setValue(101)
        self.assertTrue(tab.auto_run_timer.isActive())
        self.assertEqual(tab.auto_run_timer.interval(), 400)
        tab.auto_run_timer.stop()

        tab.clear_history()
        self.assertEqual(tab.run_history_table.rowCount(), 0)
        self.assertEqual(tab.audit_table.rowCount(), 0)
        self.assertEqual(tab.evaluated_kpi.value_label.text(), "—")
        tab.close()

    def test_stale_run_result_is_ignored(self):
        window = MainWindow()
        report = walk_forward_benchmark(
            BenchmarkRepository().rows,
            min_history=10,
            rolling_window=10,
        )
        window._benchmark_run_id = 2

        window._on_benchmark_finished(
            1,
            report,
            format_report(report),
            (10, 10),
        )
        window._on_watchlist_ready(
            1,
            build_next_draw_watchlist(BenchmarkRepository().rows, top_k=10),
        )

        self.assertEqual(window.benchmark_tab.run_history_table.rowCount(), 0)
        self.assertIsNone(window.benchmark_tab._watchlist)
        current_watchlist = build_next_draw_watchlist(
            BenchmarkRepository().rows,
            top_k=10,
        )
        window._on_watchlist_ready(2, current_watchlist)
        self.assertIs(window.benchmark_tab._watchlist, current_watchlist)
        window.close()


if __name__ == "__main__":
    unittest.main()
