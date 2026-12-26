import csv
import os
import tempfile
import unittest
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QAbstractItemView, QApplication, QSizePolicy

from services.ml_benchmark import (
    MIN_BENCHMARK_OBSERVATIONS,
    MODEL_NAMES,
    TOP_K_VALUES,
    build_next_draw_watchlist,
    format_report,
    scan_draw_coverage,
    subperiod_drift_check,
    walk_forward_benchmark,
)
from ui.benchmark_tab import BenchmarkTab
from ui.main_window import MainWindow
from ui.workers import AnalystWorker, BenchmarkWorker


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
        self.assertEqual(window.tabs.tabText(0), "Import && Data")
        self.assertEqual(window.tabs.tabText(1), "Walk-Forward Benchmark")
        self.assertEqual(window.benchmark_tab.views.count(), 9)
        self.assertEqual(window.benchmark_tab.views.tabText(4), "Coverage && Gaps")
        self.assertEqual(window.benchmark_tab.views.tabText(7), "Analyst (Ollama)")
        self.assertEqual(
            window.benchmark_tab.views.tabText(8),
            "Watchlist Diagnostics",
        )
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
            benchmark_tab.audit_table.columnWidth(10),
            550,
        )
        self.assertGreaterEqual(
            benchmark_tab.comparison_table.columnWidth(1),
            QFontMetrics(
                benchmark_tab.comparison_table.item(0, 1).font()
            ).horizontalAdvance("uniform_random")
            + 16,
        )
        preview_item = benchmark_tab.audit_table.item(0, 10)
        self.assertLessEqual(
            QFontMetrics(preview_item.font()).horizontalAdvance(preview_item.text())
            + 16,
            benchmark_tab.audit_table.columnWidth(10),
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
        self.assertIn("uncalibrated", tab.watchlist_probability_note.text().lower())
        self.assertIn("not a prediction", tab.watchlist_probability_note.text().lower())
        self.assertEqual(
            tab.heuristic_watchlist_table.horizontalHeaderItem(3).text(),
            "Ranker Probability",
        )
        first_candidate = tab._watchlist.heuristic[0]
        self.assertEqual(
            tab.heuristic_watchlist_table.item(0, 3).text(),
            f"{100 * first_candidate.ranker_probability:.2f}%",
        )
        self.assertIn(
            "uncalibrated",
            tab.heuristic_watchlist_table.item(0, 3).toolTip().lower(),
        )
        self.assertEqual(tab.heuristic_watchlist_table.rowCount(), 10)
        self.assertEqual(tab.statistical_watchlist_table.rowCount(), 10)
        self.assertEqual(tab.logistic_watchlist_table.rowCount(), 10)
        self.assertEqual(tab.random_forest_watchlist_table.rowCount(), 10)
        self.assertEqual(tab.xgboost_watchlist_table.rowCount(), 10)
        self.assertEqual(tab.catboost_watchlist_table.rowCount(), 10)
        self.assertEqual(tab.watchlist_ranker_views.count(), 6)
        self.assertEqual(tab.watchlist_ranker_views.tabText(2), "Logistic ML")
        self.assertEqual(tab.watchlist_ranker_views.tabText(3), "Random Forest")
        self.assertEqual(tab.watchlist_ranker_views.tabText(4), "XGBoost")
        self.assertEqual(tab.watchlist_ranker_views.tabText(5), "CatBoost")
        tab.watchlist_top_k.setCurrentIndex(tab.watchlist_top_k.findData(25))
        for table in (
            tab.heuristic_watchlist_table,
            tab.statistical_watchlist_table,
            tab.logistic_watchlist_table,
            tab.random_forest_watchlist_table,
            tab.xgboost_watchlist_table,
            tab.catboost_watchlist_table,
        ):
            self.assertEqual(table.rowCount(), 25)

        tab.copy_watchlist()
        clipboard_text = QApplication.clipboard().text()
        self.assertIn("Historical heuristic only", clipboard_text)
        self.assertIn("Statistical ML", clipboard_text)
        self.assertIn("Logistic ML", clipboard_text)
        self.assertIn("Random Forest", clipboard_text)
        self.assertIn("XGBoost", clipboard_text)
        self.assertIn("CatBoost", clipboard_text)
        self.assertIn("3UP", clipboard_text)
        self.assertIn("Ranker Probability", clipboard_text)
        self.assertIn("uncalibrated", clipboard_text.lower())

        with tempfile.TemporaryDirectory() as temporary_directory:
            export_path = Path(temporary_directory) / "watchlist.csv"
            with patch(
                "ui.benchmark_tab.QFileDialog.getSaveFileName",
                return_value=(str(export_path), "CSV files (*.csv)"),
            ):
                tab.export_watchlist_csv()
            with export_path.open(encoding="utf-8-sig", newline="") as stream:
                exported = list(csv.DictReader(stream))
        self.assertEqual(len(exported), 150)
        self.assertEqual(
            {row["Ranker"] for row in exported},
            {
                "Heuristic",
                "Statistical ML",
                "Logistic ML",
                "Random Forest",
                "XGBoost",
                "CatBoost",
            },
        )
        self.assertIn("Rolling Freq", exported[0])
        self.assertIn("Ranker Probability", exported[0])
        self.assertIn("uncalibrated", exported[0]["Notice"].lower())
        self.assertIn("Tentative Target Date", exported[0])
        self.assertIn("Notice", exported[0])
        tab.close()

    def test_comparison_view_shows_mrr_and_partial_match_baselines(self):
        tab = BenchmarkTab()
        repository = BenchmarkRepository()
        report = walk_forward_benchmark(
            repository.rows,
            min_history=10,
            rolling_window=10,
        )
        tab.display_report(report, format_report(report), (10, 10))

        headers = [
            tab.comparison_table.horizontalHeaderItem(index).text()
            for index in range(tab.comparison_table.columnCount())
        ]
        self.assertEqual(headers, tab.COMPARISON_COLUMNS)
        for column_name in ("PosMatch@2 (%)", "SetMatch@2 (%)", "MRR"):
            self.assertIn(column_name, headers)
            header_item = tab.comparison_table.horizontalHeaderItem(
                headers.index(column_name)
            )
            self.assertTrue(header_item.toolTip())
        self.assertIn(
            "baseline comparison only",
            tab.comparison_table.horizontalHeaderItem(
                headers.index("PosMatch@2 (%)")
            ).toolTip().lower(),
        )
        self.assertIn(
            "multiset",
            tab.comparison_table.horizontalHeaderItem(
                headers.index("SetMatch@2 (%)")
            ).toolTip().lower(),
        )

        uniform_metrics = report.results["uniform_random"]
        heuristic_metrics = report.results["heuristic"]
        self.assertEqual(
            tab.comparison_table.item(0, headers.index("Ranker")).text(),
            "uniform_random",
        )
        self.assertEqual(
            tab.comparison_table.item(0, headers.index("PosMatch@2 (%)")).text(),
            f"{100 * uniform_metrics.best_pos_match_at_k[10]:.2f}",
        )
        self.assertEqual(
            tab.comparison_table.item(0, headers.index("SetMatch@2 (%)")).text(),
            f"{100 * uniform_metrics.best_multiset_match_at_k[10]:.2f}",
        )
        self.assertEqual(
            tab.comparison_table.item(0, headers.index("MRR")).text(),
            f"{uniform_metrics.mrr:.4f}",
        )

        self.assertEqual(
            tab.comparison_table.item(1, headers.index("Ranker")).text(),
            "heuristic",
        )
        self.assertEqual(
            tab.comparison_table.item(1, headers.index("PosMatch@2 (%)")).text(),
            f"{100 * heuristic_metrics.best_pos_match_at_k[10]:.2f}",
        )
        self.assertEqual(
            tab.comparison_table.item(1, headers.index("SetMatch@2 (%)")).text(),
            f"{100 * heuristic_metrics.best_multiset_match_at_k[10]:.2f}",
        )
        self.assertEqual(
            tab.comparison_table.item(1, headers.index("MRR")).text(),
            f"{heuristic_metrics.mrr:.4f}",
        )

        mrr_label = tab.comparison_mrr_label.text()
        self.assertIn("MRR", mrr_label)
        self.assertIn("uniform baseline", mrr_label.lower())
        self.assertIn(f"{uniform_metrics.mrr:.4f}", mrr_label)
        self.assertIn(f"{heuristic_metrics.mrr:.4f}", mrr_label)
        self.assertIn(
            f"{report.results['statistical_ml'].mrr:.4f}", mrr_label
        )
        self.assertIn(f"{report.results['logistic_ml'].mrr:.4f}", mrr_label)
        self.assertIn("not a prediction claim", mrr_label.lower())
        self.assertIn(
            "baseline comparisons only",
            tab.comparison_note.text().lower(),
        )

        tab.clear_history()
        self.assertEqual(
            tab.comparison_mrr_label.text(),
            tab.COMPARISON_MRR_DEFAULT,
        )
        self.assertEqual(
            tab.comparison_table.item(0, 0),
            None,
        )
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
                    for column in (3, 7)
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
        for column in (
            "heuristic_max_pos_match",
            "heuristic_max_multiset_match",
            "ml_max_pos_match",
            "ml_max_multiset_match",
        ):
            self.assertIn(column, exported[0])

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

    def test_main_window_watchlist_update_populates_all_three_tables(self):
        window = MainWindow()
        window._benchmark_run_id = 4
        watchlist = build_next_draw_watchlist(
            BenchmarkRepository().rows,
            rolling_window=10,
            top_k=50,
        )

        window._on_watchlist_ready(4, watchlist)

        benchmark_tab = window.benchmark_tab
        self.assertIs(benchmark_tab._watchlist, watchlist)
        self.assertEqual(
            benchmark_tab.views.tabText(6),
            "Next-Draw Watchlist",
        )
        self.assertEqual(benchmark_tab.watchlist_ranker_views.count(), 6)
        self.assertGreaterEqual(
            benchmark_tab.watchlist_ranker_views.minimumHeight(),
            260,
        )
        self.assertEqual(
            benchmark_tab.watchlist_ranker_views.sizePolicy().horizontalPolicy(),
            QSizePolicy.Policy.Expanding,
        )
        self.assertEqual(
            benchmark_tab.watchlist_ranker_views.sizePolicy().verticalPolicy(),
            QSizePolicy.Policy.Expanding,
        )

        tables = (
            benchmark_tab.heuristic_watchlist_table,
            benchmark_tab.statistical_watchlist_table,
            benchmark_tab.logistic_watchlist_table,
            benchmark_tab.random_forest_watchlist_table,
            benchmark_tab.xgboost_watchlist_table,
            benchmark_tab.catboost_watchlist_table,
        )
        expected_codes = (
            watchlist.heuristic[0].code,
            watchlist.statistical_ml[0].code,
            watchlist.logistic_ml[0].code,
            watchlist.random_forest[0].code,
            watchlist.xgboost[0].code,
            watchlist.catboost[0].code,
        )
        for table, expected_code in zip(tables, expected_codes):
            self.assertGreaterEqual(table.minimumHeight(), 260)
            self.assertEqual(
                table.sizePolicy().horizontalPolicy(),
                QSizePolicy.Policy.Expanding,
            )
            self.assertEqual(
                table.sizePolicy().verticalPolicy(),
                QSizePolicy.Policy.Expanding,
            )
            self.assertEqual(table.rowCount(), 10)
            self.assertTrue(table.verticalHeader().isHidden())
            self.assertGreaterEqual(table.verticalHeader().defaultSectionSize(), 28)
            self.assertEqual(table.item(0, 1).text(), expected_code)

        benchmark_tab.watchlist_top_k.setCurrentIndex(
            benchmark_tab.watchlist_top_k.findData(25)
        )
        for table in tables:
            self.assertEqual(table.rowCount(), 25)

        benchmark_tab.watchlist_top_k.setCurrentIndex(
            benchmark_tab.watchlist_top_k.findData(50)
        )
        for table in tables:
            self.assertEqual(table.rowCount(), 50)

        self.assertIn(
            "QTableWidget#watchlistTable::item:selected",
            window.styleSheet(),
        )
        self.assertIn(
            "selection-color: #f8fafc;",
            window.styleSheet(),
        )
        window.close()

    def test_coverage_and_drift_views_render_restore_and_clear(self):
        tab = BenchmarkTab()
        analysis_rows = [
            {"draw_date": date(2024, 1, 1), "prize_3up": "007"},
            {"draw_date": date(2024, 2, 16), "prize_3up": "041"},
            {"draw_date": date(2024, 3, 1), "prize_3up": "203"},
        ]
        coverage = scan_draw_coverage(analysis_rows, today=date(2024, 12, 31))
        drift = subperiod_drift_check(
            analysis_rows,
            min_history=1,
            rolling_window=2,
        )

        tab.display_analysis(coverage, drift)

        self.assertEqual(tab.coverage_rows_kpi.value_label.text(), "3")
        self.assertEqual(
            tab.coverage_span_kpi.value_label.text(),
            "2024-01-01 → 2024-03-01",
        )
        self.assertEqual(tab.coverage_gaps_kpi.value_label.text(), "1")
        self.assertEqual(tab.coverage_missing_kpi.value_label.text(), "2")
        self.assertEqual(tab.coverage_table.rowCount(), 1)
        self.assertEqual(
            [tab.coverage_table.item(0, column).text() for column in range(5)],
            ["2024-01-01", "2024-02-16", "46", "2", "high"],
        )
        self.assertEqual(
            tab.coverage_table.item(0, 4).foreground().color().name(),
            "#fbbf24",
        )
        self.assertIn("Recognized holiday-shift", tab.coverage_anomalies.text())
        self.assertIn("holiday shifts", tab.coverage_note.text())

        self.assertEqual(tab.drift_table.rowCount(), 1)
        self.assertEqual(tab.drift_table.columnCount(), len(tab.DRIFT_COLUMNS))
        self.assertEqual(tab.drift_table.item(0, 0).text(), "2024–2024")
        self.assertEqual(tab.drift_table.item(0, 2).text(), "2")
        self.assertEqual(tab.drift_table.item(0, 5).text(), "1.00")
        self.assertEqual(tab.drift_table.item(0, 10).text(), "insufficient_data")
        self.assertEqual(
            tab.drift_table.item(0, 10).foreground().color().name(),
            "#fbbf24",
        )
        self.assertEqual(tab.drift_table.columnCount(), 23)
        for column in range(11, 23):
            self.assertNotEqual(tab.drift_table.item(0, column).text(), "")
        self.assertIn("1 chronological period", tab.drift_status_label.text())
        self.assertEqual(
            tab.drift_table.horizontalScrollBarPolicy(),
            Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        theme_window = MainWindow()
        self.assertIn(
            "QTableWidget#driftTable::item:selected",
            theme_window.styleSheet(),
        )
        theme_window.close()

        repository = BenchmarkRepository()
        report = walk_forward_benchmark(
            repository.rows,
            min_history=10,
            rolling_window=10,
        )
        tab.display_report(
            report,
            format_report(report),
            (10, 10),
            coverage_report=coverage,
            drift_rows=drift,
        )
        tab.display_analysis(
            scan_draw_coverage(
                [{"draw_date": date(2024, 5, 1), "prize_3up": "007"}],
                today=date(2024, 12, 31),
            ),
            (),
        )
        self.assertEqual(tab.coverage_rows_kpi.value_label.text(), "1")
        self.assertEqual(tab.drift_table.rowCount(), 0)

        tab._load_run_row(0)
        self.assertEqual(tab.coverage_rows_kpi.value_label.text(), "3")
        self.assertEqual(tab.coverage_table.rowCount(), 1)
        self.assertEqual(tab.drift_table.rowCount(), 1)

        tab.clear_history()

        self.assertIsNone(tab._coverage_report)
        self.assertEqual(tab._drift_rows, ())
        self.assertEqual(tab.coverage_table.rowCount(), 0)
        self.assertEqual(tab.drift_table.rowCount(), 0)
        self.assertEqual(tab.coverage_rows_kpi.value_label.text(), "—")
        self.assertEqual(tab.coverage_span_kpi.value_label.text(), "—")
        self.assertEqual(tab.coverage_gaps_kpi.value_label.text(), "—")
        self.assertEqual(tab.coverage_missing_kpi.value_label.text(), "—")
        self.assertEqual(
            tab.coverage_anomalies.text(),
            "Run a benchmark to scan date anomalies.",
        )
        self.assertEqual(
            tab.drift_status_label.text(),
            "Run a benchmark to calculate sub-period metrics.",
        )
        tab.close()

    def test_benchmark_error_clears_previous_analysis_views(self):
        window = MainWindow()
        window._benchmark_run_id = 1
        analysis_rows = [
            {"draw_date": date(2024, 1, 1), "prize_3up": "007"},
            {"draw_date": date(2024, 2, 16), "prize_3up": "041"},
        ]
        window._on_analysis_ready(
            1,
            scan_draw_coverage(analysis_rows, today=date(2024, 12, 31)),
            subperiod_drift_check(
                analysis_rows,
                min_history=1,
                rolling_window=2,
            ),
        )
        self.assertEqual(window.benchmark_tab.coverage_table.rowCount(), 1)
        self.assertEqual(window.benchmark_tab.drift_table.rowCount(), 1)

        with patch("ui.benchmark_tab.QMessageBox.critical"):
            window._on_benchmark_error(1, "Need more than 100 draws; found 2.")

        self.assertEqual(window.benchmark_tab.coverage_table.rowCount(), 0)
        self.assertEqual(window.benchmark_tab.drift_table.rowCount(), 0)
        self.assertEqual(
            window.benchmark_tab.coverage_rows_kpi.value_label.text(),
            "—",
        )
        self.assertEqual(
            window.benchmark_tab.drift_status_label.text(),
            "Run a benchmark to calculate sub-period metrics.",
        )
        self.assertIn("Benchmark failed", window.benchmark_tab.status_label.text())
        window.close()

    def test_audit_partial_match_columns_and_summary(self):
        tab = BenchmarkTab()
        repository = BenchmarkRepository()
        report = walk_forward_benchmark(
            repository.rows,
            min_history=10,
            rolling_window=10,
        )
        tab.display_report(report, format_report(report), (10, 10))

        headers = [
            tab.audit_table.horizontalHeaderItem(index).text()
            for index in range(tab.audit_table.columnCount())
        ]
        for column_name in ("H Max Pos", "H Max Set", "ML Max Pos", "ML Max Set"):
            self.assertIn(column_name, headers)
            header_item = tab.audit_table.horizontalHeaderItem(
                headers.index(column_name)
            )
            self.assertTrue(header_item.toolTip())
        self.assertIn(
            "positional",
            tab.audit_table.horizontalHeaderItem(
                headers.index("H Max Pos")
            ).toolTip().lower(),
        )
        self.assertIn(
            "unordered",
            tab.audit_table.horizontalHeaderItem(
                headers.index("H Max Set")
            ).toolTip().lower(),
        )
        self.assertIn(
            "positional",
            tab.audit_table.horizontalHeaderItem(
                headers.index("ML Max Pos")
            ).toolTip().lower(),
        )
        self.assertIn(
            "unordered",
            tab.audit_table.horizontalHeaderItem(
                headers.index("ML Max Set")
            ).toolTip().lower(),
        )

        first_audit = report.audit_rows[0]
        self.assertEqual(
            tab.audit_table.item(0, headers.index("H Max Pos")).text(),
            str(first_audit.heuristic_max_pos_match[10]),
        )
        self.assertEqual(
            tab.audit_table.item(0, headers.index("H Max Set")).text(),
            str(first_audit.heuristic_max_multiset_match[10]),
        )
        self.assertEqual(
            tab.audit_table.item(0, headers.index("ML Max Pos")).text(),
            str(first_audit.ml_max_pos_match[10]),
        )
        self.assertEqual(
            tab.audit_table.item(0, headers.index("ML Max Set")).text(),
            str(first_audit.ml_max_multiset_match[10]),
        )

        summary = tab.partial_match_summary.text()
        self.assertIn("PartialMatch@2", summary)
        self.assertIn("K=10", summary)
        self.assertIn("uniform baseline", summary.lower())
        self.assertIn("Positional", summary)
        self.assertIn("Unordered", summary)
        self.assertIn("%", summary)
        self.assertIn("not a prediction", tab.partial_match_summary.toolTip().lower())
        self.assertIn(
            f"{100 * report.results['uniform_random'].best_pos_match_at_k[10]:.2f}%",
            summary,
        )
        self.assertIn(
            f"{100 * report.results['uniform_random'].best_multiset_match_at_k[10]:.2f}%",
            summary,
        )

        tab.audit_k.setCurrentIndex(tab.audit_k.findData(100))
        self.assertIn("K=100", tab.partial_match_summary.text())
        self.assertEqual(
            tab.audit_table.item(0, headers.index("ML Max Set")).text(),
            str(first_audit.ml_max_multiset_match[100]),
        )

        tab.clear_history()
        self.assertIn("Run a benchmark", tab.partial_match_summary.text())
        tab.close()

    def test_nominal_status_distinguishes_above_and_below_chance(self):
        tab = BenchmarkTab()
        repository = BenchmarkRepository()
        report = walk_forward_benchmark(
            repository.rows,
            min_history=10,
            rolling_window=10,
        )
        headers = [
            tab.comparison_table.horizontalHeaderItem(index).text()
            for index in range(tab.comparison_table.columnCount())
        ]
        ranker_col = headers.index("Ranker")
        k_col = headers.index("K")
        status_col = headers.index("Status")

        neutral_results = {
            name: replace(
                metrics,
                z_scores={k: 0.0 for k in metrics.z_scores},
                p_values={k: 1.0 for k in metrics.p_values},
            )
            for name, metrics in report.results.items()
        }
        insufficient_report = replace(report, results=neutral_results)
        tab.display_report(
            insufficient_report,
            format_report(insufficient_report),
            (10, 10),
        )
        self.assertEqual(
            tab.conclusion_kpi.value_label.text(),
            "INSUFFICIENT DRAWS",
        )
        heuristic_status = None
        for row in range(tab.comparison_table.rowCount()):
            if (
                tab.comparison_table.item(row, ranker_col).text()
                == "heuristic"
                and tab.comparison_table.item(row, k_col).text() == "10"
            ):
                heuristic_status = tab.comparison_table.item(row, status_col)
                break
        self.assertIsNotNone(heuristic_status)
        self.assertEqual(heuristic_status.text(), "INSUFFICIENT DRAWS")
        self.assertIn("no model verdict", heuristic_status.toolTip().lower())
        self.assertIn(
            f"insufficient held-out draws ({report.observations} < "
            f"{MIN_BENCHMARK_OBSERVATIONS})",
            format_report(insufficient_report),
        )

        base_report = replace(
            report,
            observations=100,
            results=neutral_results,
        )
        below_metrics = replace(
            base_report.results["logistic_ml"],
            z_scores={
                **base_report.results["logistic_ml"].z_scores,
                50: -2.2,
            },
            p_values={
                **base_report.results["logistic_ml"].p_values,
                50: 0.028,
            },
        )
        below_report = replace(
            base_report,
            results={
                **base_report.results,
                "logistic_ml": below_metrics,
            },
        )
        tab.display_report(
            below_report,
            format_report(below_report),
            (10, 10),
        )

        self.assertEqual(
            tab.conclusion_kpi.value_label.text(),
            "NOMINAL BELOW CHANCE",
        )
        below_status = None
        for row in range(tab.comparison_table.rowCount()):
            if (
                tab.comparison_table.item(row, ranker_col).text()
                == "logistic_ml"
                and tab.comparison_table.item(row, k_col).text() == "50"
            ):
                below_status = tab.comparison_table.item(row, status_col)
                break
        self.assertIsNotNone(below_status)
        self.assertEqual(
            below_status.text(),
            "NOMINAL BELOW CHANCE (no edge)",
        )
        self.assertIn("uncorrected", below_status.toolTip().lower())
        below_text = format_report(below_report)
        self.assertIn("nominal deviation below chance (no edge)", below_text)
        self.assertIn("no useful predictability is supported", below_text)
        self.assertNotIn(
            "nominal uncorrected above-chance deviation",
            below_text,
        )

        above_metrics = replace(
            base_report.results["heuristic"],
            z_scores={
                **base_report.results["heuristic"].z_scores,
                10: 2.5,
            },
            p_values={
                **base_report.results["heuristic"].p_values,
                10: 0.012,
            },
        )
        above_report = replace(
            base_report,
            results={
                **base_report.results,
                "heuristic": above_metrics,
            },
        )
        tab.display_report(
            above_report,
            format_report(above_report),
            (10, 10),
        )

        self.assertEqual(
            tab.conclusion_kpi.value_label.text(),
            "NOMINAL ABOVE CHANCE",
        )
        above_status = None
        for row in range(tab.comparison_table.rowCount()):
            if (
                tab.comparison_table.item(row, ranker_col).text()
                == "heuristic"
                and tab.comparison_table.item(row, k_col).text() == "10"
            ):
                above_status = tab.comparison_table.item(row, status_col)
                break
        self.assertIsNotNone(above_status)
        self.assertEqual(
            above_status.text(),
            "NOMINAL ABOVE CHANCE (uncorrected)",
        )
        above_text = format_report(above_report)
        self.assertIn(
            "nominal uncorrected above-chance deviation",
            above_text,
        )
        self.assertIn("requires independent validation", above_text)
        tab.close()

    def test_analyst_view_and_worker_display_burmese_summary(self):
        from services.ollama_analyst import AnalystResult, deterministic_analysis

        tab = BenchmarkTab()
        repository = BenchmarkRepository()
        report = walk_forward_benchmark(
            repository.rows,
            min_history=10,
            rolling_window=10,
        )
        tab.display_report(report, format_report(report), (10, 10))

        self.assertEqual(tab.views.count(), 9)
        self.assertEqual(tab.views.tabText(7), "Analyst (Ollama)")
        self.assertEqual(tab.views.tabText(8), "Watchlist Diagnostics")
        self.assertTrue(tab.analyze_button.isEnabled())
        self.assertTrue(tab.analyst_output.isReadOnly())

        fallback_text = deterministic_analysis(report)
        tab._display_analyst_result(
            AnalystResult(
                text=fallback_text,
                source="fallback",
                warning="Local Ollama service is not reachable.",
            )
        )
        self.assertEqual(tab.analyst_output.toPlainText(), fallback_text)
        self.assertIn("Deterministic fallback", tab.analyst_status_label.text())
        self.assertIn("not reachable", tab.analyst_status_label.text())

        worker = AnalystWorker(report)
        results = []
        loop = QEventLoop()

        def capture(result):
            results.append(result)
            loop.quit()

        worker.completed.connect(capture)
        with patch(
            "ui.workers.generate_analysis",
            return_value=AnalystResult(
                text="• မြန်မာ သုံးသပ်ချက် — historical only, not a prediction.",
                source="ollama",
                model="qwen2.5:1.5b",
            ),
        ):
            worker.start()
            QTimer.singleShot(5000, loop.quit)
            loop.exec()
            worker.wait()

        self.assertEqual(len(results), 1)
        tab._display_analyst_result(results[0])
        self.assertIn("qwen2.5:1.5b", tab.analyst_status_label.text())
        self.assertIn("Ollama", tab.analyst_status_label.text())
        self.assertIn("historical only", tab.analyst_output.toPlainText())

        tab.clear_history()
        self.assertFalse(tab.analyze_button.isEnabled())
        self.assertEqual(tab.analyst_output.toPlainText(), "")
        self.assertIn("Run a benchmark", tab.analyst_status_label.text())
        tab.close()

    def test_watchlist_diagnostics_consensus_calibration_and_benchmarks(self):
        tab = BenchmarkTab()
        repository = BenchmarkRepository()
        watchlist = build_next_draw_watchlist(
            repository.rows,
            rolling_window=10,
            top_k=50,
        )
        report = walk_forward_benchmark(
            repository.rows,
            min_history=10,
            rolling_window=10,
        )
        tab.display_watchlist(watchlist)
        tab.display_report(
            report,
            format_report(report),
            (10, 10),
        )

        self.assertEqual(tab.views.count(), 9)
        self.assertEqual(tab.views.tabText(8), "Watchlist Diagnostics")
        self.assertIn("INSUFFICIENT DRAWS", tab.watchlist_diag_badge.text())
        self.assertEqual(tab.watchlist_consensus_table.rowCount(), 10)
        self.assertEqual(
            tab.watchlist_consensus_table.columnCount(),
            len(tab.CONSENSUS_COLUMNS),
        )
        summary = tab.watchlist_diag_summary.text()
        self.assertIn("T=", summary)
        self.assertIn("H=", summary)
        self.assertIn("uniform 6.908", summary)
        self.assertIn("Top-10 mass", summary)
        self.assertIn("vs uniform 1.00%", summary)
        self.assertEqual(
            tab.watchlist_benchmark_table.rowCount(),
            len(MODEL_NAMES) - 1,
        )
        benchmark_headers = [
            tab.watchlist_benchmark_table.horizontalHeaderItem(index).text()
            for index in range(tab.watchlist_benchmark_table.columnCount())
        ]
        self.assertIn("Bootstrap p@10", benchmark_headers)
        self.assertIn("Loss sign-flip p", benchmark_headers)
        self.assertIn("Status", benchmark_headers)

        tab.watchlist_top_k.setCurrentIndex(
            tab.watchlist_top_k.findData(25)
        )
        self.assertEqual(tab.watchlist_consensus_table.rowCount(), 25)
        self.assertIn("Top-25 mass", tab.watchlist_diag_summary.text())
        self.assertIn("vs uniform 2.50%", tab.watchlist_diag_summary.text())

        neutral_results = {
            name: replace(
                metrics,
                z_scores={k: 0.0 for k in metrics.z_scores},
                p_values={k: 1.0 for k in metrics.p_values},
            )
            for name, metrics in report.results.items()
        }
        sufficient_report = replace(
            report,
            observations=100,
            results=neutral_results,
        )
        tab.display_report(
            sufficient_report,
            format_report(sufficient_report),
            (10, 10),
        )
        self.assertIn("INCONCLUSIVE", tab.watchlist_diag_badge.text())
        status_col = benchmark_headers.index("Status")
        self.assertTrue(
            all(
                tab.watchlist_benchmark_table.item(row, status_col).text()
                == "INCONCLUSIVE"
                for row in range(tab.watchlist_benchmark_table.rowCount())
            )
        )

        tab.clear_history()
        self.assertEqual(tab.watchlist_consensus_table.rowCount(), 0)
        self.assertEqual(tab.watchlist_benchmark_table.rowCount(), 0)
        self.assertIn("INCONCLUSIVE", tab.watchlist_diag_badge.text())
        self.assertIn(
            "Run a benchmark/watchlist",
            tab.watchlist_diag_summary.text(),
        )
        tab.close()

    def test_spreadsheet_alignment_sorting_copy_and_diagnostics_exports(self):
        tab = BenchmarkTab()
        repository = BenchmarkRepository()
        watchlist = build_next_draw_watchlist(
            repository.rows,
            rolling_window=10,
            top_k=50,
        )
        report = walk_forward_benchmark(
            repository.rows,
            min_history=10,
            rolling_window=10,
        )
        tab.display_watchlist(watchlist)
        tab.display_report(
            report,
            format_report(report),
            (10, 10),
        )

        consensus = tab.watchlist_consensus_table
        benchmark = tab.watchlist_benchmark_table
        for table, text_columns in (
            (consensus, (8,)),
            (benchmark, (0, 8)),
            (tab.comparison_table, (1, 12)),
            (tab.drift_table, (0, 1, 10)),
            (tab.coverage_table, (0, 1, 4)),
            (tab.run_history_table, (10,)),
            (tab.audit_table, (0, 3, 7, 10, 11)),
            (
                tab.heuristic_watchlist_table,
                (7, 8),
            ),
        ):
            self.assertTrue(table.isSortingEnabled())
            self.assertTrue(table.alternatingRowColors())
            self.assertTrue(table.showGrid())
            self.assertEqual(
                table.horizontalScrollBarPolicy(),
                Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            )
            self.assertIsNotNone(table.textElideMode())
            if table.rowCount() and table.columnCount():
                for column in range(table.columnCount()):
                    item = table.item(0, column)
                    self.assertIsNotNone(item)
                    self.assertTrue(item.toolTip())
                    right = bool(
                        item.textAlignment()
                        & Qt.AlignmentFlag.AlignRight
                    )
                    left = bool(
                        item.textAlignment()
                        & Qt.AlignmentFlag.AlignLeft
                    )
                    if column in text_columns:
                        self.assertTrue(left, (table.objectName(), column))
                    else:
                        self.assertTrue(right, (table.objectName(), column))
        self.assertEqual(
            consensus.textElideMode(),
            Qt.TextElideMode.ElideRight,
        )
        self.assertEqual(consensus.horizontalHeader().minimumSectionSize(), 90)
        header_metrics = QFontMetrics(consensus.horizontalHeader().font())
        for column, title in enumerate(tab.CONSENSUS_COLUMNS):
            if column != 8:
                self.assertGreaterEqual(
                    consensus.columnWidth(column),
                    header_metrics.horizontalAdvance(title) + 30,
                )
        self.assertEqual(
            consensus.horizontalHeader().sectionResizeMode(8),
            consensus.horizontalHeader().ResizeMode.ResizeToContents,
        )
        model_text_item = consensus.item(0, 8)
        self.assertEqual(model_text_item.text(), model_text_item.toolTip())
        self.assertGreaterEqual(
            consensus.columnWidth(8),
            QFontMetrics(model_text_item.font()).horizontalAdvance(
                model_text_item.text()
            ),
        )
        self.assertIn("Heuristic #", model_text_item.text())

        for table in (
            tab.heuristic_watchlist_table,
            tab.watchlist_consensus_table,
            tab.watchlist_benchmark_table,
            tab.comparison_table,
        ):
            self.assertIsNotNone(getattr(table, "_copy_shortcut", None))

        consensus._copy_shortcut.activated.emit()
        consensus_tsv = QApplication.clipboard().text()
        self.assertTrue(
            consensus_tsv.startswith("\t".join(tab.CONSENSUS_COLUMNS))
        )
        self.assertEqual(
            len(consensus_tsv.splitlines()),
            consensus.rowCount() + 1,
        )
        self.assertEqual(
            len(consensus_tsv.splitlines()[1].split("\t")),
            len(tab.CONSENSUS_COLUMNS),
        )

        benchmark.sortItems(3, Qt.SortOrder.AscendingOrder)
        sorted_log_loss = [
            float(benchmark.item(row, 3).text())
            for row in range(benchmark.rowCount())
        ]
        self.assertEqual(sorted_log_loss, sorted(sorted_log_loss))
        consensus.sortItems(3, Qt.SortOrder.AscendingOrder)
        sorted_agreement = [
            float(consensus.item(row, 3).text())
            for row in range(consensus.rowCount())
        ]
        self.assertEqual(sorted_agreement, sorted(sorted_agreement))
        tab.heuristic_watchlist_table.sortItems(1, Qt.SortOrder.DescendingOrder)
        codes = [
            tab.heuristic_watchlist_table.item(row, 1).text()
            for row in range(tab.heuristic_watchlist_table.rowCount())
        ]
        self.assertTrue(all(len(code) == 3 for code in codes))
        self.assertEqual(codes, sorted(codes, key=int, reverse=True))

        with tempfile.TemporaryDirectory() as temporary_directory:
            consensus_path = Path(temporary_directory) / "consensus.csv"
            benchmark_path = Path(temporary_directory) / "benchmark.csv"
            with patch(
                "ui.benchmark_tab.QFileDialog.getSaveFileName",
                side_effect=[
                    (str(consensus_path), "CSV files (*.csv)"),
                    (str(benchmark_path), "CSV files (*.csv)"),
                ],
            ):
                tab.export_consensus_csv()
                tab.export_benchmark_csv()
            with consensus_path.open(
                encoding="utf-8-sig",
                newline="",
            ) as stream:
                consensus_rows = list(csv.reader(stream))
            with benchmark_path.open(
                encoding="utf-8-sig",
                newline="",
            ) as stream:
                benchmark_rows = list(csv.reader(stream))

        self.assertEqual(
            consensus_rows[0],
            tab.CONSENSUS_COLUMNS,
        )
        self.assertEqual(len(consensus_rows), consensus.rowCount() + 1)
        self.assertTrue(all(len(row[1]) == 3 for row in consensus_rows[1:]))
        self.assertEqual(
            benchmark_rows[0],
            tab.WATCHLIST_BENCHMARK_COLUMNS,
        )
        self.assertEqual(len(benchmark_rows), benchmark.rowCount() + 1)
        self.assertIn(
            "Heuristic",
            {row[0] for row in benchmark_rows[1:]},
        )

        summary_label = tab.watchlist_diag_summary
        self.assertTrue(summary_label.wordWrap())
        self.assertEqual(summary_label.objectName(), "diagnosticSummary")
        self.assertGreaterEqual(summary_label.minimumHeight(), 150)
        self.assertEqual(len(summary_label.text().splitlines()), 6)
        self.assertIn("vs uniform", summary_label.text())
        tab.close()

    def test_watchlist_and_diagnostics_viewports_have_visible_table_heights(self):
        window = MainWindow()
        benchmark_tab = window.benchmark_tab
        watchlist = build_next_draw_watchlist(
            BenchmarkRepository().rows,
            rolling_window=10,
            top_k=50,
        )
        report = walk_forward_benchmark(
            BenchmarkRepository().rows,
            min_history=10,
            rolling_window=10,
        )
        benchmark_tab.display_watchlist(watchlist)
        benchmark_tab.display_report(
            report,
            format_report(report),
            (10, 10),
        )
        window.resize(1240, 900)
        window.tabs.setCurrentIndex(1)
        benchmark_tab.views.setCurrentIndex(6)
        window.show()
        APPLICATION.processEvents()

        self.assertEqual(
            benchmark_tab.watchlist_scroll.objectName(),
            "watchlistScroll",
        )
        self.assertTrue(benchmark_tab.watchlist_scroll.widgetResizable())
        self.assertGreaterEqual(
            benchmark_tab.watchlist_ranker_views.minimumHeight(),
            300,
        )
        for table in benchmark_tab.watchlist_tables.values():
            self.assertGreaterEqual(table.minimumHeight(), 260)
            self.assertEqual(
                table.sizePolicy().verticalPolicy(),
                QSizePolicy.Policy.Expanding,
            )
            visible_rows = (
                table.viewport().height()
                // table.verticalHeader().defaultSectionSize()
            )
            self.assertGreaterEqual(visible_rows, 5)

        self.assertEqual(
            benchmark_tab.watchlist_diagnostics_scroll.objectName(),
            "diagnosticsScroll",
        )
        self.assertTrue(
            benchmark_tab.watchlist_diagnostics_scroll.widgetResizable()
        )
        for table in (
            benchmark_tab.watchlist_consensus_table,
            benchmark_tab.watchlist_benchmark_table,
        ):
            self.assertGreaterEqual(table.minimumHeight(), 260)
            self.assertEqual(
                table.sizePolicy().verticalPolicy(),
                QSizePolicy.Policy.Expanding,
            )
        self.assertIn(
            'QLabel#watchlistWarning[state="nominal"]',
            window.styleSheet(),
        )
        window.close()

    def test_watchlist_warning_banner_syncs_with_benchmark_conclusion(self):
        tab = BenchmarkTab()
        repository = BenchmarkRepository()
        watchlist = build_next_draw_watchlist(
            repository.rows,
            rolling_window=10,
            top_k=50,
        )
        report = walk_forward_benchmark(
            repository.rows,
            min_history=10,
            rolling_window=10,
        )
        neutral_results = {
            name: replace(
                metrics,
                z_scores={k: 0.0 for k in metrics.z_scores},
                p_values={k: 1.0 for k in metrics.p_values},
            )
            for name, metrics in report.results.items()
        }
        tab.display_watchlist(watchlist)
        self.assertIn("INCONCLUSIVE", tab.watchlist_warning.text())
        self.assertEqual(
            tab.watchlist_warning.property("state"),
            "inconclusive",
        )

        insufficient = replace(report, results=neutral_results)
        tab.display_report(
            insufficient,
            format_report(insufficient),
            (10, 10),
        )
        self.assertEqual(
            tab.conclusion_kpi.value_label.text(),
            "INSUFFICIENT DRAWS",
        )
        self.assertIn("INSUFFICIENT DRAWS", tab.watchlist_warning.text())
        self.assertIn("not a prediction", tab.watchlist_warning.text().lower())

        base_report = replace(
            report,
            observations=100,
            results=neutral_results,
        )
        above_metrics = replace(
            base_report.results["heuristic"],
            z_scores={
                **base_report.results["heuristic"].z_scores,
                10: 2.5,
            },
            p_values={
                **base_report.results["heuristic"].p_values,
                10: 0.012,
            },
        )
        above_report = replace(
            base_report,
            results={
                **base_report.results,
                "heuristic": above_metrics,
            },
        )
        tab.display_report(
            above_report,
            format_report(above_report),
            (10, 10),
        )
        self.assertEqual(
            tab.conclusion_kpi.value_label.text(),
            "NOMINAL ABOVE CHANCE",
        )
        self.assertIn("NOMINAL ABOVE CHANCE", tab.watchlist_warning.text())
        self.assertEqual(
            tab.watchlist_warning.property("state"),
            "nominal",
        )
        tab.copy_watchlist()
        self.assertIn(
            "NOMINAL ABOVE CHANCE",
            QApplication.clipboard().text().splitlines()[0],
        )

        below_metrics = replace(
            base_report.results["logistic_ml"],
            z_scores={
                **base_report.results["logistic_ml"].z_scores,
                50: -2.2,
            },
            p_values={
                **base_report.results["logistic_ml"].p_values,
                50: 0.028,
            },
        )
        below_report = replace(
            base_report,
            results={
                **base_report.results,
                "logistic_ml": below_metrics,
            },
        )
        tab.display_report(
            below_report,
            format_report(below_report),
            (10, 10),
        )
        self.assertEqual(
            tab.conclusion_kpi.value_label.text(),
            "NOMINAL BELOW CHANCE",
        )
        self.assertIn("NOMINAL BELOW CHANCE", tab.watchlist_warning.text())
        self.assertEqual(
            tab.watchlist_warning.property("state"),
            "inconclusive",
        )

        tab.clear_history()
        self.assertEqual(tab.conclusion_kpi.value_label.text(), "NOT RUN")
        self.assertIn("INCONCLUSIVE", tab.watchlist_warning.text())
        self.assertIn("not a prediction", tab.watchlist_warning.text().lower())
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
