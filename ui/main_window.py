"""Dark-blue PySide6 interface for importing and exploring Thai 3UP results."""

from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QRegularExpression, Qt, QTimer
from PySide6.QtGui import QCloseEvent, QFont, QRegularExpressionValidator
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QStatusBar,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from db.repository import LotteryRepository
from services.ml_benchmark import CoverageReport, PeriodDriftRow
from ui.benchmark_tab import BenchmarkTab
from ui.table_utils import (
    begin_table_update,
    configure_excel_table,
    copy_table_to_clipboard,
    end_table_update,
    install_copy_shortcut,
    make_item,
)
from ui.workers import BenchmarkWorker, ConnectionTestWorker, ImportWorker


class MainWindow(QMainWindow):
    def __init__(self, repository: Optional[LotteryRepository] = None) -> None:
        super().__init__()
        self.repository = repository or LotteryRepository()
        self.worker: Optional[ImportWorker] = None
        self.connection_worker: Optional[ConnectionTestWorker] = None
        self.benchmark_worker: Optional[BenchmarkWorker] = None
        self._benchmark_workers: List[BenchmarkWorker] = []
        self._benchmark_run_id = 0
        self._benchmark_analysis: Dict[
            int,
            Tuple[CoverageReport, Tuple[PeriodDriftRow, ...]],
        ] = {}
        self._setup_requested = False

        self.setWindowTitle("Thai 3UP Importer")
        self.resize(1240, 900)
        self.setMinimumSize(980, 720)
        self._build_ui()
        self._apply_theme()

    def _build_ui(self) -> None:
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(26, 22, 26, 20)
        layout.setSpacing(14)

        header = QHBoxLayout()
        title_block = QVBoxLayout()
        title = QLabel("Thai 3UP Importer")
        title.setObjectName("title")
        subtitle = QLabel("First Prize archive · extract, import and explore")
        subtitle.setObjectName("subtitle")
        title_block.addWidget(title)
        title_block.addWidget(subtitle)
        header.addLayout(title_block)
        header.addStretch(1)
        self.test_mysql_button = QPushButton("Test MySQL")
        self.test_mysql_button.clicked.connect(self.test_mysql)
        self.setup_mysql_button = QPushButton("Setup database")
        self.setup_mysql_button.clicked.connect(self.setup_mysql)
        self.connection_badge = QLabel("●  Not tested")
        self.connection_badge.setObjectName("connectionBadge")
        self.connection_badge.setProperty("state", "unknown")
        header.addWidget(self.test_mysql_button)
        header.addWidget(self.setup_mysql_button)
        header.addWidget(self.connection_badge)
        layout.addLayout(header)

        source_card, source_layout = self._card()
        source_title = QLabel("ARCHIVE SOURCE")
        source_title.setObjectName("sectionLabel")
        source_layout.addWidget(source_title)

        source_row = QHBoxLayout()
        self.source_input = QLineEdit()
        self.source_input.setPlaceholderText(
            "Choose a local vicha-w/thai-lotto-archive clone or data file"
        )
        self.folder_button = QPushButton("Choose folder")
        self.folder_button.clicked.connect(self.choose_folder)
        self.file_button = QPushButton("Choose file")
        self.file_button.clicked.connect(self.choose_file)
        source_row.addWidget(self.source_input, 1)
        source_row.addWidget(self.folder_button)
        source_row.addWidget(self.file_button)
        source_layout.addLayout(source_row)

        action_row = QHBoxLayout()
        self.source_hint = QLabel("Supported: CSV, JSON, JSONL and archive TXT files")
        self.source_hint.setObjectName("muted")
        action_row.addWidget(self.source_hint)
        action_row.addStretch(1)
        self.import_button = QPushButton("Extract & Import 3UP")
        self.import_button.setObjectName("primaryButton")
        self.import_button.clicked.connect(self.start_import)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self.cancel_import)
        action_row.addWidget(self.import_button)
        action_row.addWidget(self.cancel_button)
        source_layout.addLayout(action_row)
        layout.addWidget(source_card)

        progress_card, progress_layout = self._card()
        progress_header = QHBoxLayout()
        progress_title = QLabel("IMPORT PROGRESS")
        progress_title.setObjectName("sectionLabel")
        self.live_status = QLabel("Ready")
        self.live_status.setObjectName("liveStatus")
        progress_header.addWidget(progress_title)
        progress_header.addStretch(1)
        progress_header.addWidget(self.live_status)
        progress_layout.addLayout(progress_header)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setFormat("Ready")
        progress_layout.addWidget(self.progress)
        self.log_console = QPlainTextEdit()
        self.log_console.setObjectName("logConsole")
        self.log_console.setReadOnly(True)
        self.log_console.setMaximumBlockCount(1000)
        self.log_console.setPlaceholderText("Import activity and warnings will appear here.")
        self.log_console.setFixedHeight(104)
        progress_layout.addWidget(self.log_console)
        layout.addWidget(progress_card)

        kpi_row = QHBoxLayout()
        self.total_kpi = self._kpi_card("TOTAL 3UP ROWS", "—")
        self.years_kpi = self._kpi_card("DISTINCT YEARS", "—")
        self.latest_kpi = self._kpi_card("LATEST DRAW · 3UP", "—")
        kpi_row.addWidget(self.total_kpi, 1)
        kpi_row.addWidget(self.years_kpi, 1)
        kpi_row.addWidget(self.latest_kpi, 1)
        layout.addLayout(kpi_row)

        filter_card, filter_layout = self._card()
        filter_row = QHBoxLayout()
        filter_label = QLabel("FILTER RESULTS")
        filter_label.setObjectName("sectionLabel")
        filter_row.addWidget(filter_label)
        filter_row.addSpacing(10)
        self.year_filter = QComboBox()
        self.year_filter.addItem("All years", None)
        self.year_filter.setMinimumWidth(140)
        self.year_filter.currentIndexChanged.connect(self.refresh_records)
        filter_row.addWidget(self.year_filter)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("3UP (000–999)")
        self.search_input.setMaximumWidth(180)
        self.search_input.setValidator(
            QRegularExpressionValidator(QRegularExpression(r"^[0-9]{0,3}$"))
        )
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(250)
        self._search_timer.timeout.connect(self.refresh_records)
        self.search_input.textChanged.connect(self._schedule_search)
        filter_row.addWidget(self.search_input)
        filter_row.addStretch(1)
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self.refresh_data)
        self.export_csv_button = QPushButton("Export CSV")
        self.export_csv_button.clicked.connect(self.export_csv)
        self.export_json_button = QPushButton("Export JSON")
        self.export_json_button.clicked.connect(self.export_json)
        filter_row.addWidget(self.refresh_button)
        filter_row.addWidget(self.export_csv_button)
        filter_row.addWidget(self.export_json_button)
        filter_layout.addLayout(filter_row)
        layout.addWidget(filter_card)

        table_card, table_layout = self._card()
        self.table = QTableWidget(0, 4)
        self.table.setObjectName("resultsTable")
        self.table.setHorizontalHeaderLabels(
            ["Draw Date", "First Prize (6D)", "3UP", "Source"]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(True)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(30)
        configure_excel_table(
            self.table,
            (135, 175, 115, 360),
        )
        install_copy_shortcut(
            self.table,
            lambda: copy_table_to_clipboard(self.table),
        )
        table_layout.addWidget(self.table)
        layout.addWidget(table_card, 1)

        self.tabs = QTabWidget()
        self.benchmark_tab = BenchmarkTab()
        self.benchmark_tab.run_requested.connect(self.start_benchmark)
        self.benchmark_tab.clear_history_requested.connect(
            self._cancel_benchmark_runs
        )
        self.tabs.addTab(root, "Import && Data")
        self.tabs.addTab(self.benchmark_tab, "Walk-Forward Benchmark")
        self.setCentralWidget(self.tabs)
        self.setStatusBar(QStatusBar())
        self.statusBar().showMessage("Ready")
        self._populate_empty_kpis()

    @staticmethod
    def _card():
        card = QFrame()
        card.setObjectName("panel")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 13, 16, 13)
        card_layout.setSpacing(10)
        return card, card_layout

    @staticmethod
    def _kpi_card(title: str, value: str) -> QFrame:
        card = QFrame()
        card.setObjectName("kpiCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(17, 12, 17, 12)
        label = QLabel(title)
        label.setObjectName("kpiTitle")
        value_label = QLabel(value)
        value_label.setObjectName("kpiValue")
        value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        card_layout.addWidget(label)
        card_layout.addWidget(value_label)
        card.value_label = value_label
        return card

    def _populate_empty_kpis(self) -> None:
        self.total_kpi.value_label.setText("—")
        self.years_kpi.value_label.setText("—")
        self.latest_kpi.value_label.setText("—")

    def _apply_theme(self) -> None:
        self.setStyleSheet(
            """
            QMainWindow, QWidget {
                background: #0b1120;
                color: #e7eefb;
                font-family: "Segoe UI";
                font-size: 13px;
            }
            QTabWidget::pane {
                background: #0b1120;
                border: 1px solid #1e293b;
                border-radius: 9px;
                top: -1px;
            }
            QTabBar::tab {
                background: #111c33;
                border: 1px solid #1e293b;
                border-bottom: 0;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
                color: #97a8c2;
                padding: 10px 18px;
                margin-right: 4px;
            }
            QTabBar::tab:selected {
                color: #38bdf8;
                background: #0b1120;
                font-weight: 700;
            }
            QFrame#panel, QFrame#kpiCard {
                background: #111c33;
                border: 1px solid #1e293b;
                border-radius: 12px;
            }
            QFrame#disclaimerBanner {
                background: #10243a;
                border: 1px solid #1e4968;
                border-radius: 9px;
            }
            QLabel#disclaimerText { color: #bae6fd; font-weight: 650; }
            QLabel#coverageNote {
                background: #10243a;
                border: 1px solid #1e4968;
                border-radius: 8px;
                color: #bae6fd;
                padding: 8px 11px;
            }
            QLabel#watchlistWarning {
                background: #2b2416;
                border: 1px solid #854d0e;
                border-radius: 8px;
                color: #fbbf24;
                font-weight: 700;
                padding: 8px 11px;
            }
            QLabel#watchlistWarning[state="nominal"] {
                background: #10243a;
                border: 1px solid #075985;
                color: #38bdf8;
            }
            QLabel#watchlistWarning[state="inconclusive"] {
                background: #2b2416;
                border: 1px solid #854d0e;
                color: #fbbf24;
            }
            QScrollArea#watchlistScroll, QScrollArea#diagnosticsScroll {
                background: transparent;
                border: none;
            }
            QScrollArea#watchlistScroll > QWidget > QWidget,
            QScrollArea#diagnosticsScroll > QWidget > QWidget {
                background: transparent;
            }
            QLabel#title { color: #f5f8ff; font-size: 26px; font-weight: 700; }
            QLabel#subtitle, QLabel#muted { color: #97a8c2; }
            QLabel#sectionLabel, QLabel#kpiTitle {
                color: #9eb0ca;
                font-size: 10px;
                font-weight: 700;
                letter-spacing: 1px;
            }
            QLabel#liveStatus { color: #bae6fd; font-weight: 600; }
            QLabel#connectionBadge {
                background: #17243b;
                border: 1px solid #334155;
                border-radius: 12px;
                color: #cbd5e1;
                font-weight: 650;
                padding: 7px 11px;
            }
            QLabel#connectionBadge[state="connected"] {
                color: #22c55e;
                border-color: #166534;
                background: #102b2a;
            }
            QLabel#connectionBadge[state="failed"] {
                color: #fecaca;
                border-color: #7f1d1d;
                background: #311a29;
            }
            QLabel#kpiValue {
                color: #f8fafc;
                font-family: "Consolas";
                font-size: 23px;
                font-weight: 700;
                font-variant-numeric: tabular-nums;
            }
            QLabel#dateRangeValue {
                color: #f8fafc;
                font-family: "Consolas";
                font-size: 11px;
                font-weight: 700;
                font-variant-numeric: tabular-nums;
            }
            QLabel#conclusionBadge {
                background: #17243b;
                border: 1px solid #334155;
                border-radius: 8px;
                color: #cbd5e1;
                font-family: "Segoe UI";
                font-size: 14px;
                padding: 4px 8px;
            }
            QLabel#conclusionBadge[state="inconclusive"] {
                color: #fbbf24;
                border-color: #854d0e;
                background: #2b2416;
            }
            QLabel#conclusionBadge[state="nominal"] {
                color: #38bdf8;
                border-color: #075985;
                background: #10243a;
            }
            QLineEdit, QComboBox, QSpinBox {
                background: #0b1426;
                border: 1px solid #1e293b;
                border-radius: 8px;
                color: #f1f5f9;
                padding: 9px 11px;
                selection-background-color: #0369a1;
            }
            QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
                border-color: #38bdf8;
            }
            QComboBox QAbstractItemView {
                background: #111c33;
                color: #f1f5f9;
                selection-background-color: #075985;
            }
            QPushButton {
                background: #17243b;
                border: 1px solid #334155;
                border-radius: 8px;
                color: #e2e8f0;
                font-weight: 600;
                padding: 9px 14px;
            }
            QPushButton:hover { background: #20304c; border-color: #475569; }
            QPushButton:disabled {
                color: #64748b;
                background: #111827;
                border-color: #1e293b;
            }
            QPushButton#primaryButton {
                background: #0369a1;
                border-color: #0ea5e9;
                color: #f0f9ff;
                font-weight: 700;
            }
            QPushButton#primaryButton:hover { background: #0284c7; }
            QProgressBar {
                background: #0b1426;
                border: 1px solid #1e293b;
                border-radius: 6px;
                color: #e0f2fe;
                height: 15px;
                text-align: center;
            }
            QProgressBar::chunk { background: #38bdf8; border-radius: 5px; }
            QPlainTextEdit#logConsole {
                background: #09101d;
                border: 1px solid #1e293b;
                border-radius: 7px;
                color: #b6c7dd;
                font-family: "Consolas";
                font-size: 11px;
                padding: 7px;
            }
            QPlainTextEdit#benchmarkConsole {
                background: #09101d;
                border: 1px solid #1e293b;
                border-radius: 7px;
                color: #b6c7dd;
                font-family: "Consolas";
                font-size: 11px;
                padding: 7px;
            }
            QTableWidget#resultsTable, QTableWidget#benchmarkTable,
            QTableWidget#runHistoryTable, QTableWidget#auditTable,
            QTableWidget#watchlistTable, QTableWidget#coverageTable,
            QTableWidget#driftTable {
                background: #0b1426;
                alternate-background-color: #101b30;
                border: 1px solid #1e293b;
                border-radius: 8px;
                gridline-color: #1e293b;
                selection-color: #f8fafc;
                selection-background-color: #164e63;
            }
            QLabel#diagnosticSummary {
                color: #b6c7dd;
                background: #09101d;
                border: 1px solid #1e293b;
                border-radius: 7px;
                padding: 10px 12px;
            }
            QTableWidget#runHistoryTable {
                selection-color: #f8fafc;
                selection-background-color: #164e63;
            }
            QTableWidget#runHistoryTable::item:selected,
            QTableWidget#runHistoryTable::item:selected:!active {
                color: #f8fafc;
                background: #164e63;
            }
            QTableWidget#watchlistTable {
                selection-color: #f8fafc;
                selection-background-color: #164e63;
            }
            QTableWidget#watchlistTable::item:selected,
            QTableWidget#watchlistTable::item:selected:!active {
                color: #f8fafc;
                background: #164e63;
            }
            QTableWidget#driftTable::item:selected,
            QTableWidget#driftTable::item:selected:!active {
                color: #f8fafc;
                background: #164e63;
            }
            QHeaderView::section {
                background: #111c33;
                border: 0;
                border-bottom: 1px solid #1e293b;
                color: #b6c7dd;
                font-weight: 700;
                padding: 10px;
            }
            QTableWidget::item {
                border: 0;
                border-bottom: 1px solid #16233d;
                padding: 7px 9px;
            }
            QStatusBar { background: #080e19; color: #94a3b8; }
            """
        )

    def choose_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(
            self, "Select vicha-w/thai-lotto-archive clone"
        )
        if path:
            self.source_input.setText(path)

    def choose_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select pre-downloaded archive data",
            "",
            "Archive data (*.csv *.json *.jsonl *.txt);;All files (*)",
        )
        if path:
            self.source_input.setText(path)

    def _set_connection_badge(self, text: str, state: str) -> None:
        self.connection_badge.setText(text)
        self.connection_badge.setProperty("state", state)
        self.connection_badge.style().unpolish(self.connection_badge)
        self.connection_badge.style().polish(self.connection_badge)

    def test_mysql(self) -> None:
        if self.connection_worker and self.connection_worker.isRunning():
            return
        self.test_mysql_button.setEnabled(False)
        self.setup_mysql_button.setEnabled(False)
        self._set_connection_badge("●  Testing…", "unknown")
        self.live_status.setText("Testing MySQL connection…")
        self.connection_worker = ConnectionTestWorker(self.repository)
        self._setup_requested = False
        self.connection_worker.result.connect(self._on_connection_result)
        self.connection_worker.start()

    def setup_mysql(self) -> None:
        if self.connection_worker and self.connection_worker.isRunning():
            return
        answer = QMessageBox.question(
            self,
            "Setup MySQL database",
            "Create the configured database and thai_lottery_3up table if needed?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self.test_mysql_button.setEnabled(False)
        self.setup_mysql_button.setEnabled(False)
        self._set_connection_badge("●  Setting up…", "unknown")
        self.live_status.setText("Creating MySQL database and table…")
        self.connection_worker = ConnectionTestWorker(
            self.repository,
            create_database=True,
            create_table=True,
        )
        self._setup_requested = True
        self.connection_worker.result.connect(self._on_connection_result)
        self.connection_worker.start()

    def _on_connection_result(self, success: bool, message: str) -> None:
        self.test_mysql_button.setEnabled(True)
        self.setup_mysql_button.setEnabled(True)
        if success:
            setup_requested = getattr(self, "_setup_requested", False)
            if setup_requested:
                self._set_connection_badge("●  MySQL ready", "connected")
                self.live_status.setText("Database and table ready")
                self.statusBar().showMessage("MySQL database and table initialized")
                self._append_log("MySQL setup complete.")
            else:
                self._set_connection_badge("●  MySQL connected", "connected")
                self.live_status.setText("MySQL connection verified")
                self.statusBar().showMessage("MySQL connection verified")
            self.refresh_data()
        else:
            self._set_connection_badge("●  MySQL unavailable", "failed")
            if getattr(self, "_setup_requested", False):
                self.live_status.setText("MySQL setup failed")
                self.statusBar().showMessage(message)
                self._append_log(f"MySQL setup failed: {message}")
            else:
                self.live_status.setText("MySQL connection failed")
                self.statusBar().showMessage(message)
                self._append_log(f"MySQL connection failed: {message}")

    def refresh_data(self) -> None:
        try:
            stats = self.repository.stats()
            years = self.repository.fetch_available_years()
            self._update_year_filter(years)
        except Exception as error:
            self._populate_empty_kpis()
            self.statusBar().showMessage(f"Could not load database summary: {error}")
            self._append_log(f"Database summary unavailable: {error}")
            return

        self.total_kpi.value_label.setText(str(stats.get("records", 0)))
        self.years_kpi.value_label.setText(str(stats.get("distinct_years", 0)))
        latest_date = self._format_date(stats.get("latest_draw"))
        latest_3up = stats.get("latest_3up")
        self.latest_kpi.value_label.setText(
            f"{latest_date}  ·  {latest_3up}" if latest_date != "—" else "—"
        )
        self.refresh_records()

    def _update_year_filter(self, years) -> None:
        selected_year = self.year_filter.currentData()
        self.year_filter.blockSignals(True)
        self.year_filter.clear()
        self.year_filter.addItem("All years", None)
        for year in years:
            self.year_filter.addItem(str(year), year)
        selected_index = self.year_filter.findData(selected_year)
        if selected_index >= 0:
            self.year_filter.setCurrentIndex(selected_index)
        self.year_filter.blockSignals(False)

    def _schedule_search(self, text: str) -> None:
        self._search_timer.start(0 if not text else 250)

    def refresh_records(self) -> None:
        try:
            rows = self.repository.fetch_records(
                year=self.year_filter.currentData(),
                search_3up=self.search_input.text() or None,
                limit=1000,
            )
        except Exception as error:
            self.statusBar().showMessage(f"Could not load records: {error}")
            self._append_log(f"Record query failed: {error}")
            return

        sort_state = begin_table_update(self.table)
        self.table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            values = (
                self._format_date(row.get("draw_date")),
                str(row.get("first_prize_6d", "")),
                str(row.get("prize_3up", "")),
                str(row.get("source_ref") or ""),
            )
            raw_draw_date = row.get("draw_date")
            date_sort = (
                raw_draw_date.isoformat()
                if hasattr(raw_draw_date, "isoformat")
                else str(raw_draw_date or "")
            )
            first_prize = values[1]
            three_up = values[2]
            sort_values = (
                date_sort,
                int(first_prize) if first_prize.isdigit() else -1,
                int(three_up) if three_up.isdigit() else -1,
                values[3].casefold(),
            )
            for column, value in enumerate(values):
                numeric = column in (1, 2)
                item = make_item(
                    value,
                    sort_value=sort_values[column],
                    numeric=numeric,
                    monospace=column in (0, 1, 2),
                    font_size=10,
                )
                self.table.setItem(row_index, column, item)
        end_table_update(self.table, sort_state)
        self.statusBar().showMessage(f"Showing {len(rows)} matching records")

    def start_benchmark(self, min_history: int, rolling_window: int) -> None:
        self._benchmark_run_id += 1
        run_id = self._benchmark_run_id
        self._benchmark_analysis.clear()
        for previous_worker in self._benchmark_workers:
            if previous_worker.isRunning():
                previous_worker.cancel()
        self._benchmark_workers = [
            worker for worker in self._benchmark_workers if worker.isRunning()
        ]
        self.benchmark_tab.set_running(True)
        self.statusBar().showMessage("Running experimental walk-forward benchmark…")
        self.benchmark_worker = BenchmarkWorker(
            self.repository,
            min_history=min_history,
            rolling_window=rolling_window,
            run_id=run_id,
        )
        self._benchmark_workers.append(self.benchmark_worker)
        self.benchmark_worker.finished_for_run.connect(
            self._on_benchmark_finished
        )
        self.benchmark_worker.error_for_run.connect(self._on_benchmark_error)
        self.benchmark_worker.watchlist_ready.connect(
            self._on_watchlist_ready
        )
        self.benchmark_worker.analysis_ready.connect(
            self._on_analysis_ready
        )
        self.benchmark_worker.start()

    def _on_analysis_ready(
        self,
        run_id: int,
        coverage_report: CoverageReport,
        drift_rows: Tuple[PeriodDriftRow, ...],
    ) -> None:
        if run_id != self._benchmark_run_id:
            return
        self._benchmark_analysis[run_id] = (coverage_report, drift_rows)
        self.benchmark_tab.display_analysis(coverage_report, drift_rows)

    def _on_watchlist_ready(self, run_id: int, watchlist) -> None:
        if run_id != self._benchmark_run_id:
            return
        self.benchmark_tab.display_watchlist(watchlist)

    def _on_benchmark_finished(
        self,
        run_id: int,
        report,
        formatted_text: str,
        params_key,
    ) -> None:
        if run_id != self._benchmark_run_id:
            return
        analysis = self._benchmark_analysis.pop(run_id, None)
        coverage_report, drift_rows = analysis or (None, ())
        self.benchmark_tab.set_running(False)
        self.benchmark_tab.display_report(
            report,
            formatted_text,
            params_key,
            coverage_report=coverage_report,
            drift_rows=drift_rows,
        )
        self.statusBar().showMessage(
            f"Benchmark complete: {report.observations:,} held-out draws evaluated"
        )

    def _on_benchmark_error(self, run_id: int, message: str) -> None:
        if run_id != self._benchmark_run_id:
            return
        self._benchmark_analysis.pop(run_id, None)
        self.benchmark_tab.set_running(False)
        self.benchmark_tab.clear_analysis()
        self.benchmark_tab.show_error(message)
        self.statusBar().showMessage(f"Benchmark failed: {message}")

    def _cancel_benchmark_runs(self) -> None:
        self._benchmark_run_id += 1
        self._benchmark_analysis.clear()
        for worker in self._benchmark_workers:
            if worker.isRunning():
                worker.cancel()
        self.benchmark_tab.set_running(False)
        self.statusBar().showMessage("Benchmark run history cleared")

    def closeEvent(self, event: QCloseEvent) -> None:
        workers = (
            self.worker,
            self.connection_worker,
            *self._benchmark_workers,
            *self.benchmark_tab.background_workers(),
        )
        if any(worker is not None and worker.isRunning() for worker in workers):
            self.statusBar().showMessage(
                "Wait for the active background operation to finish before closing."
            )
            event.ignore()
            return
        super().closeEvent(event)

    @staticmethod
    def _format_date(value) -> str:
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        return str(value) if value else "—"

    def start_import(self) -> None:
        source = self.source_input.text().strip()
        if not source:
            QMessageBox.information(
                self,
                "Choose an archive",
                "Choose a local archive folder or a CSV, JSON, JSONL, or TXT file.",
            )
            return
        if self.worker and self.worker.isRunning():
            return

        self.worker = ImportWorker(source, self.repository)
        self.worker.status.connect(self._on_worker_status)
        self.worker.log_message.connect(self._append_log)
        self.worker.progress.connect(self._on_progress)
        self.worker.completed.connect(self._on_import_complete)
        self.worker.failed.connect(self._on_import_failed)
        self.worker.cancelled.connect(self._on_import_cancelled)
        self.worker.finished.connect(self._on_worker_finished)
        self.import_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.progress.setRange(0, 0)
        self.progress.setFormat("Scanning archive…")
        self._append_log("Import started.")
        self.worker.start()

    def cancel_import(self) -> None:
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.cancel_button.setEnabled(False)
            self.live_status.setText("Cancellation requested…")
            self.progress.setFormat("Cancelling…")
            self._append_log("Cancellation requested.")

    def _on_worker_status(self, message: str) -> None:
        self.live_status.setText(message)

    def _on_progress(self, current: int, total: int, draw_date: str) -> None:
        self.progress.setRange(0, total)
        self.progress.setValue(current)
        self.progress.setFormat(f"{current:,} / {total:,}")
        self.live_status.setText(f"Imported through {draw_date}")

    def _on_import_complete(self, imported: int, skipped: int) -> None:
        self.progress.setRange(0, max(imported, 1))
        self.progress.setValue(imported)
        self.progress.setFormat(f"Complete · {imported:,} imported · {skipped:,} skipped")
        self.live_status.setText("Import complete")
        self.statusBar().showMessage(
            f"Imported or updated {imported} records; skipped {skipped}."
        )
        self.refresh_data()

    def _on_import_failed(self, message: str) -> None:
        self.progress.setFormat("Import failed")
        self.live_status.setText("Import failed")
        self._append_log(f"Import error: {message}")
        QMessageBox.critical(self, "Import failed", message)

    def _on_import_cancelled(self) -> None:
        self.progress.setFormat("Cancelled")
        self.live_status.setText("Import cancelled")
        self.statusBar().showMessage("Import cancelled; completed batches remain saved.")
        self._append_log("Import cancelled.")
        self.refresh_data()

    def _on_worker_finished(self) -> None:
        self.import_button.setEnabled(True)
        self.cancel_button.setEnabled(False)

    def _append_log(self, message: str) -> None:
        self.log_console.appendPlainText(message)

    def export_csv(self) -> None:
        filepath, _ = QFileDialog.getSaveFileName(
            self,
            "Export 3UP results to CSV",
            f"thai_3up_{date.today().isoformat()}.csv",
            "CSV files (*.csv)",
        )
        if not filepath:
            return
        try:
            count = self.repository.export_3up_csv(Path(filepath))
            self.statusBar().showMessage(f"Exported {count} rows to CSV")
        except Exception as error:
            QMessageBox.critical(self, "CSV export failed", str(error))

    def export_json(self) -> None:
        filepath, _ = QFileDialog.getSaveFileName(
            self,
            "Export 3UP results to JSON",
            f"thai_3up_{date.today().isoformat()}.json",
            "JSON files (*.json)",
        )
        if not filepath:
            return
        try:
            count = self.repository.export_3up_json(Path(filepath))
            self.statusBar().showMessage(f"Exported {count} rows to JSON")
        except Exception as error:
            QMessageBox.critical(self, "JSON export failed", str(error))
