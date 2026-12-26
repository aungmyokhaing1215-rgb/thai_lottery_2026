"""Walk-forward benchmark controls, run history, audit and report views."""

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from services.ml_benchmark import (
    CODE_COUNT,
    MIN_BENCHMARK_OBSERVATIONS,
    MODEL_NAMES,
    PARTIAL_MATCH_THRESHOLD,
    TOP_K_VALUES,
    AuditRow,
    BenchmarkReport,
    CoverageGap,
    CoverageReport,
    NextDrawWatchlist,
    PeriodDriftRow,
    WatchlistCandidate,
)
from ui.workers import AnalystWorker


@dataclass(frozen=True)
class _StoredRun:
    run_number: int
    params_key: Tuple[int, int]
    report: BenchmarkReport
    formatted_text: str
    coverage_report: Optional[CoverageReport] = None
    drift_rows: Tuple[PeriodDriftRow, ...] = ()


class BenchmarkTab(QWidget):
    run_requested = Signal(int, int)
    clear_history_requested = Signal()

    DISCLAIMER = (
        "Experimental historical ranking test only — not a prediction or "
        "gambling advice."
    )
    COMPARISON_COLUMNS = [
        "K",
        "Ranker",
        "Hit@K (%)",
        "PosMatch@2 (%)",
        "SetMatch@2 (%)",
        "Expected (%)",
        "Δ vs Random",
        "Log-loss",
        "Brier",
        "MRR",
        "Z-score",
        "p-value",
        "Status",
    ]
    COMPARISON_COLUMN_TOOLTIPS = {
        "PosMatch@2 (%)": (
            "Baseline comparison only: share of draws where any Top-K code "
            "matches the actual 3UP in at least 2 digit positions. The "
            "uniform_random row shows the approximate reference."
        ),
        "SetMatch@2 (%)": (
            "Baseline comparison only: share of draws where any Top-K code "
            "shares at least 2 digits regardless of position (multiset "
            "overlap). The uniform_random row shows the approximate reference."
        ),
        "MRR": (
            "Mean Reciprocal Rank across all evaluated draws: mean of 1/rank "
            "(higher is better). Descriptive historical metric only."
        ),
    }
    COMPARISON_MRR_DEFAULT = (
        "Run a benchmark to compare MRR with the uniform baseline."
    )
    RUN_COLUMNS = [
        "#",
        "Min History",
        "Window",
        "Draws",
        "H@10",
        "ML@10",
        "H@50",
        "ML@50",
        "H Log-loss",
        "ML Log-loss",
        "Conclusion",
    ]
    AUDIT_COLUMNS = [
        "Draw Date",
        "Actual 3UP",
        "Heuristic Rank",
        "Hit@K (H)",
        "H Max Pos",
        "H Max Set",
        "ML Rank",
        "Hit@K (ML)",
        "ML Max Pos",
        "ML Max Set",
        "Heuristic Top-10 Preview",
        "ML Top-10 Preview",
    ]
    AUDIT_COLUMN_TOOLTIPS = {
        "H Max Pos": (
            "Heuristic Top-K best positional match (0–3): digits matching the "
            "actual 3UP in the same position. Baseline comparison only."
        ),
        "H Max Set": (
            "Heuristic Top-K best unordered multiset overlap (0–3): shared "
            "digits regardless of position. Baseline comparison only."
        ),
        "ML Max Pos": (
            "Statistical ML Top-K best positional match (0–3): digits matching "
            "the actual 3UP in the same position. Baseline comparison only."
        ),
        "ML Max Set": (
            "Statistical ML Top-K best unordered multiset overlap (0–3): shared "
            "digits regardless of position. Baseline comparison only."
        ),
    }
    PARTIAL_MATCH_SUMMARY_DEFAULT = (
        "Run a benchmark to compare PartialMatch@2 rates with the uniform baseline."
    )
    WATCHLIST_COLUMNS = [
        "Rank",
        "3UP",
        "Ranker Score",
        "Ranker Probability",
        "Gap (draws)",
        "Rolling Freq",
        "Digit Sum",
        "Pattern",
        "Reason",
    ]
    WATCHLIST_RANKER_TABS = (
        ("Heuristic", "heuristic", "heuristic_watchlist_table"),
        (
            "Statistical ML",
            "statistical_ml",
            "statistical_watchlist_table",
        ),
        ("Logistic ML", "logistic_ml", "logistic_watchlist_table"),
        (
            "Random Forest",
            "random_forest",
            "random_forest_watchlist_table",
        ),
        ("XGBoost", "xgboost", "xgboost_watchlist_table"),
        ("CatBoost", "catboost", "catboost_watchlist_table"),
    )
    RANKER_LABELS = {
        "uniform_random": "Uniform",
        "heuristic": "Heuristic",
        "statistical_ml": "Statistical ML",
        "logistic_ml": "Logistic ML",
        "random_forest": "Random Forest",
        "xgboost": "XGBoost",
        "catboost": "CatBoost",
    }
    COVERAGE_COLUMNS = [
        "Previous Draw",
        "Next Draw",
        "Gap (Days)",
        "Est. Missing Slots",
        "Severity",
    ]
    DRIFT_COLUMNS = [
        "Period",
        "Date Range",
        "Draws",
        "Heuristic Hit@10 (%)",
        "ML Hit@10 (%)",
        "Expected Hit@10 (%)",
        "Heuristic Log-loss",
        "ML Log-loss",
        "Heuristic Brier",
        "ML Brier",
        "Status",
        "RF Hit@10 (%)",
        "RF Log-loss",
        "RF Brier",
        "XGB Hit@10 (%)",
        "XGB Log-loss",
        "XGB Brier",
        "CatBoost Hit@10 (%)",
        "CatBoost Log-loss",
        "CatBoost Brier",
    ]

    def __init__(self) -> None:
        super().__init__()
        self._runs: List[_StoredRun] = []
        self._current_run: Optional[_StoredRun] = None
        self._visible_audit_rows: List[Tuple[int, AuditRow]] = []
        self._watchlist: Optional[NextDrawWatchlist] = None
        self._coverage_report: Optional[CoverageReport] = None
        self._drift_rows: Tuple[PeriodDriftRow, ...] = ()
        self._analyst_worker: Optional[AnalystWorker] = None
        self._analysis_run_id = 0
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 20)
        layout.setSpacing(14)

        disclaimer = QFrame()
        disclaimer.setObjectName("disclaimerBanner")
        disclaimer_layout = QHBoxLayout(disclaimer)
        disclaimer_layout.setContentsMargins(16, 11, 16, 11)
        self.disclaimer_label = QLabel(self.DISCLAIMER)
        self.disclaimer_label.setObjectName("disclaimerText")
        self.disclaimer_label.setWordWrap(True)
        disclaimer_layout.addWidget(self.disclaimer_label)
        layout.addWidget(disclaimer)

        controls = QFrame()
        controls.setObjectName("panel")
        controls_layout = QHBoxLayout(controls)
        controls_layout.setContentsMargins(16, 12, 16, 12)
        controls_layout.setSpacing(10)

        self.min_history = QSpinBox()
        self.min_history.setRange(10, 5000)
        self.min_history.setValue(100)
        self.rolling_window = QSpinBox()
        self.rolling_window.setRange(10, 5000)
        self.rolling_window.setValue(100)
        self.audit_k = QComboBox()
        for k in TOP_K_VALUES:
            self.audit_k.addItem(str(k), k)
        controls_layout.addWidget(QLabel("Min history"))
        controls_layout.addWidget(self.min_history)
        controls_layout.addWidget(QLabel("Rolling window"))
        controls_layout.addWidget(self.rolling_window)
        controls_layout.addWidget(QLabel("Audit K"))
        controls_layout.addWidget(self.audit_k)
        self.auto_run = QCheckBox("Auto-run on parameter change")
        controls_layout.addWidget(self.auto_run)
        controls_layout.addStretch(1)

        self.run_button = QPushButton("Run Benchmark")
        self.run_button.setObjectName("primaryButton")
        self.run_button.clicked.connect(self._request_run)
        self.clear_button = QPushButton("Clear History")
        self.clear_button.clicked.connect(self.clear_history)
        self.export_button = QPushButton("Export Report (.txt)")
        self.export_button.clicked.connect(self.export_report)
        self.export_button.setEnabled(False)
        controls_layout.addWidget(self.run_button)
        controls_layout.addWidget(self.clear_button)
        controls_layout.addWidget(self.export_button)
        layout.addWidget(controls)

        self.auto_run_timer = QTimer(self)
        self.auto_run_timer.setSingleShot(True)
        self.auto_run_timer.setInterval(400)
        self.auto_run_timer.timeout.connect(self._request_run)
        self.min_history.valueChanged.connect(self._schedule_auto_run)
        self.rolling_window.valueChanged.connect(self._schedule_auto_run)
        self.audit_k.currentIndexChanged.connect(self._audit_k_changed)

        kpi_row = QHBoxLayout()
        self.evaluated_kpi = self._kpi_card("EVALUATED DRAWS", "—")
        self.date_range_kpi = self._kpi_card("DATE RANGE", "—")
        self.date_range_kpi.value_label.setObjectName("dateRangeValue")
        self.date_range_kpi.value_label.setWordWrap(False)
        self.date_range_kpi.setMinimumWidth(290)
        self.date_range_kpi.layout().setContentsMargins(8, 8, 8, 8)
        self.heuristic_kpi = self._kpi_card("HEURISTIC BEST HIT@K", "—")
        self.ml_kpi = self._kpi_card("ML BEST HIT@K", "—")
        self.conclusion_kpi = self._kpi_card("CONCLUSION", "NOT RUN")
        self.conclusion_kpi.value_label.setObjectName("conclusionBadge")
        self.conclusion_kpi.value_label.setProperty("state", "unknown")
        self.conclusion_kpi.value_label.setToolTip(
            "Nominal p-values are not corrected for multiple comparisons; "
            "results are exploratory, not predictive."
        )
        for card in (
            self.evaluated_kpi,
            self.date_range_kpi,
            self.heuristic_kpi,
            self.ml_kpi,
            self.conclusion_kpi,
        ):
            kpi_row.addWidget(card, 1)
        layout.addLayout(kpi_row)

        self.views = QTabWidget()
        self._build_comparison_view()
        self._build_run_history_view()
        self._build_audit_view()
        self._build_report_view()
        self._build_coverage_view()
        self._build_drift_view()
        self._build_watchlist_view()
        self._build_analyst_view()
        layout.addWidget(self.views, 1)

    def _build_comparison_view(self) -> None:
        page = QWidget()
        page_layout = QVBoxLayout(page)
        self.comparison_mrr_label = QLabel(self.COMPARISON_MRR_DEFAULT)
        self.comparison_mrr_label.setObjectName("muted")
        self.comparison_mrr_label.setWordWrap(True)
        self.comparison_mrr_label.setToolTip(
            "MRR is descriptive only. PosMatch@2 and SetMatch@2 are baseline "
            "comparisons, not prediction claims; uniform_random rows show the "
            "approximate uniform reference."
        )
        page_layout.addWidget(self.comparison_mrr_label)
        self.comparison_table = self._new_table(
            self.COMPARISON_COLUMNS,
            row_count=len(TOP_K_VALUES) * len(MODEL_NAMES),
            object_name="benchmarkTable",
        )
        self._set_column_widths(
            self.comparison_table,
            (55, 200, 95, 115, 115, 105, 105, 90, 95, 85, 90, 95, 255),
            fixed_columns=(1,),
        )
        for column, title in enumerate(self.COMPARISON_COLUMNS):
            tooltip = self.COMPARISON_COLUMN_TOOLTIPS.get(title)
            header_item = self.comparison_table.horizontalHeaderItem(column)
            if tooltip and header_item is not None:
                header_item.setToolTip(tooltip)
        page_layout.addWidget(self.comparison_table)
        self.comparison_note = QLabel(
            "PartialMatch@2 columns are baseline comparisons only — not "
            "prediction claims. Uniform rows show approximate references. "
            f"A model verdict requires at least {MIN_BENCHMARK_OBSERVATIONS} "
            "held-out draws; single or few draws are never a verdict."
        )
        self.comparison_note.setObjectName("muted")
        self.comparison_note.setWordWrap(True)
        page_layout.addWidget(self.comparison_note)
        self.views.addTab(page, "Comparison")

    def _build_run_history_view(self) -> None:
        page = QWidget()
        page_layout = QVBoxLayout(page)
        self.run_history_table = self._new_table(
            self.RUN_COLUMNS,
            row_count=0,
            object_name="runHistoryTable",
        )
        self.run_history_table.cellClicked.connect(self._load_run_row)
        page_layout.addWidget(self.run_history_table)
        self.views.addTab(page, "Parameter Runs")

    def _build_audit_view(self) -> None:
        page = QWidget()
        page_layout = QVBoxLayout(page)
        filters = QHBoxLayout()
        self.audit_filter = QLineEdit()
        self.audit_filter.setPlaceholderText("Filter Draw Date or 3UP")
        self.audit_hits_only = QCheckBox("Hits only")
        self.audit_summary = QLabel("Run a benchmark to inspect historical draws.")
        self.audit_summary.setObjectName("muted")
        self.partial_match_summary = QLabel(self.PARTIAL_MATCH_SUMMARY_DEFAULT)
        self.partial_match_summary.setObjectName("muted")
        self.partial_match_summary.setWordWrap(True)
        self.partial_match_summary.setToolTip(
            "Baseline comparison only, not a prediction claim: share of draws "
            "where any Top-K code shares at least 2 digits with the actual 3UP. "
            "Positional requires the same digit position; unordered compares "
            "digit multisets. The uniform reference is approximate."
        )
        filters.addWidget(self.audit_filter, 1)
        filters.addWidget(self.audit_hits_only)
        page_layout.addLayout(filters)
        page_layout.addWidget(self.audit_summary)
        page_layout.addWidget(self.partial_match_summary)
        self.audit_table = self._new_table(
            self.AUDIT_COLUMNS,
            row_count=0,
            object_name="auditTable",
        )
        self._set_column_widths(
            self.audit_table,
            (110, 100, 150, 95, 95, 95, 110, 95, 95, 95, 550, 550),
            fixed_columns=(2, 4, 5, 6, 8, 9, 10, 11),
        )
        for column, title in enumerate(self.AUDIT_COLUMNS):
            tooltip = self.AUDIT_COLUMN_TOOLTIPS.get(title)
            header_item = self.audit_table.horizontalHeaderItem(column)
            if tooltip and header_item is not None:
                header_item.setToolTip(tooltip)
        self.audit_table.cellDoubleClicked.connect(self._show_audit_detail)
        page_layout.addWidget(self.audit_table)
        self.audit_filter.textChanged.connect(self._populate_audit_table)
        self.audit_hits_only.toggled.connect(self._populate_audit_table)
        self.views.addTab(page, "Actual vs. Ranker Audit (အရင်ထွက်ခဲ့တာတွေ မှန်/မှား စစ်ဆေးရန်)")

    def _build_report_view(self) -> None:
        page = QWidget()
        page_layout = QVBoxLayout(page)
        toolbar = QHBoxLayout()
        report_label = QLabel("RAW REPORT")
        report_label.setObjectName("sectionLabel")
        self.status_label = QLabel("No benchmark run yet")
        self.status_label.setObjectName("muted")
        toolbar.addWidget(report_label)
        toolbar.addStretch(1)
        toolbar.addWidget(self.status_label)
        self.export_audit_button = QPushButton("Export Audit CSV")
        self.export_audit_button.clicked.connect(self.export_audit_csv)
        self.export_audit_button.setEnabled(False)
        toolbar.addWidget(self.export_audit_button)
        page_layout.addLayout(toolbar)
        self.report_console = QPlainTextEdit()
        self.report_console.setObjectName("benchmarkConsole")
        self.report_console.setReadOnly(True)
        self.report_console.setFont(QFont("Consolas", 10))
        self.report_console.setPlaceholderText(
            "Run the benchmark to display its formatted report."
        )
        page_layout.addWidget(self.report_console)
        self.views.addTab(page, "Raw Report")

    def _build_coverage_view(self) -> None:
        page = QWidget()
        page_layout = QVBoxLayout(page)
        kpi_row = QHBoxLayout()
        self.coverage_rows_kpi = self._kpi_card("TOTAL ROWS", "—")
        self.coverage_span_kpi = self._kpi_card("DATE SPAN", "—")
        self.coverage_span_kpi.value_label.setObjectName("dateRangeValue")
        self.coverage_span_kpi.value_label.setWordWrap(False)
        self.coverage_gaps_kpi = self._kpi_card("GAP WINDOWS", "—")
        self.coverage_missing_kpi = self._kpi_card("EST. MISSING SLOTS", "—")
        for card in (
            self.coverage_rows_kpi,
            self.coverage_span_kpi,
            self.coverage_gaps_kpi,
            self.coverage_missing_kpi,
        ):
            kpi_row.addWidget(card, 1)
        page_layout.addLayout(kpi_row)

        self.coverage_note = QLabel(
            "Intervals over 20 days and estimated 1st/16th slots are advisory "
            "review signals. Thai GLO holiday shifts (including Dec 30, Jan 1, "
            "May 2 and Dec 17) are not necessarily missing imports."
        )
        self.coverage_note.setObjectName("coverageNote")
        self.coverage_note.setWordWrap(True)
        page_layout.addWidget(self.coverage_note)
        self.coverage_anomalies = QLabel(
            "Run a benchmark to scan date anomalies."
        )
        self.coverage_anomalies.setObjectName("muted")
        self.coverage_anomalies.setWordWrap(True)
        page_layout.addWidget(self.coverage_anomalies)

        self.coverage_table = self._new_table(
            self.COVERAGE_COLUMNS,
            row_count=0,
            object_name="coverageTable",
        )
        self._set_column_widths(
            self.coverage_table,
            (140, 140, 110, 170, 120),
            fixed_columns=(0, 1, 2, 3, 4),
        )
        page_layout.addWidget(self.coverage_table, 1)
        self.views.addTab(page, "Coverage && Gaps")

    def _build_drift_view(self) -> None:
        page = QWidget()
        page_layout = QVBoxLayout(page)
        self.drift_note = QLabel(
            "Each held-out draw is scored using only strictly earlier draws. "
            "Periods with fewer than 10 held-out draws are marked insufficient_data; "
            "all estimates are exploratory."
        )
        self.drift_note.setObjectName("coverageNote")
        self.drift_note.setWordWrap(True)
        page_layout.addWidget(self.drift_note)
        self.drift_status_label = QLabel(
            "Run a benchmark to calculate sub-period metrics."
        )
        self.drift_status_label.setObjectName("muted")
        page_layout.addWidget(self.drift_status_label)
        self.drift_table = self._new_table(
            self.DRIFT_COLUMNS,
            row_count=0,
            object_name="driftTable",
        )
        self._set_column_widths(
            self.drift_table,
            (
                115,
                230,
                85,
                165,
                145,
                165,
                155,
                140,
                135,
                120,
                175,
                115,
                105,
                95,
                115,
                105,
                95,
                135,
                105,
                95,
            ),
            fixed_columns=tuple(range(len(self.DRIFT_COLUMNS))),
        )
        page_layout.addWidget(self.drift_table, 1)
        self.views.addTab(page, "Sub-Period Drift")

    def _build_watchlist_view(self) -> None:
        page = QWidget()
        page_layout = QVBoxLayout(page)
        card = QFrame()
        card.setObjectName("panel")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 13, 16, 13)
        card_layout.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("Next-Draw Candidate Watchlist (Desk-Research)")
        title.setObjectName("sectionLabel")
        header.addWidget(title)
        header.addStretch(1)
        self.watchlist_latest_label = QLabel("Latest recorded draw: —")
        self.watchlist_latest_label.setObjectName("muted")
        header.addWidget(self.watchlist_latest_label)
        card_layout.addLayout(header)

        self.watchlist_target_label = QLabel(
            "Tentative next draw date; verify official GLO schedule: —"
        )
        self.watchlist_target_label.setObjectName("muted")
        card_layout.addWidget(self.watchlist_target_label)
        refresh_hint = QLabel(
            "Run Benchmark to refresh this list from the latest stored MySQL history."
        )
        refresh_hint.setObjectName("muted")
        card_layout.addWidget(refresh_hint)
        self.watchlist_probability_note = QLabel(
            "Ranker Probability = softmax over all 1,000 codes from the raw "
            "ranker score. It is uncalibrated and not a prediction or "
            "gambling advice."
        )
        self.watchlist_probability_note.setObjectName("muted")
        self.watchlist_probability_note.setWordWrap(True)
        card_layout.addWidget(self.watchlist_probability_note)
        self.watchlist_warning = QLabel(
            "Historical heuristic only — benchmark is currently INCONCLUSIVE "
            "vs. uniform random."
        )
        self.watchlist_warning.setObjectName("watchlistWarning")
        self.watchlist_warning.setToolTip(
            "Desk-research ranking from historical records only; not a prediction."
        )
        card_layout.addWidget(self.watchlist_warning)

        toolbar = QHBoxLayout()
        toolbar.addWidget(QLabel("Top-K"))
        self.watchlist_top_k = QComboBox()
        for k in (10, 25, 50):
            self.watchlist_top_k.addItem(str(k), k)
        self.watchlist_top_k.currentIndexChanged.connect(
            self._render_watchlist_tables
        )
        toolbar.addWidget(self.watchlist_top_k)
        toolbar.addStretch(1)
        self.copy_watchlist_button = QPushButton("Copy Watchlist")
        self.copy_watchlist_button.clicked.connect(self.copy_watchlist)
        self.copy_watchlist_button.setEnabled(False)
        self.export_watchlist_button = QPushButton("Export Watchlist (.csv)")
        self.export_watchlist_button.clicked.connect(self.export_watchlist_csv)
        self.export_watchlist_button.setEnabled(False)
        toolbar.addWidget(self.copy_watchlist_button)
        toolbar.addWidget(self.export_watchlist_button)
        card_layout.addLayout(toolbar)

        self.watchlist_ranker_views = QTabWidget()
        self.watchlist_tables = {}
        widths = (65, 75, 115, 150, 110, 120, 85, 110, 430)
        for label, attribute, table_attribute in self.WATCHLIST_RANKER_TABS:
            table = self._new_table(
                self.WATCHLIST_COLUMNS,
                row_count=0,
                object_name="watchlistTable",
            )
            self._set_column_widths(
                table,
                widths,
                fixed_columns=(0, 1, 2, 3, 4, 5, 6, 7),
            )
            self.watchlist_ranker_views.addTab(table, label)
            setattr(self, table_attribute, table)
            self.watchlist_tables[attribute] = table
        card_layout.addWidget(self.watchlist_ranker_views, 1)
        page_layout.addWidget(card, 1)

        self.watchlist_ranker_views.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        self.watchlist_ranker_views.setMinimumHeight(320)
        for table in self.watchlist_tables.values():
            table.setSizePolicy(
                QSizePolicy.Policy.Expanding,
                QSizePolicy.Policy.Expanding,
            )
            table.setMinimumHeight(260)
        for container in (page, card):
            container.setSizePolicy(
                QSizePolicy.Policy.Expanding,
                QSizePolicy.Policy.Expanding,
            )
        page_layout.setStretchFactor(card, 1)
        self.views.addTab(page, "Next-Draw Watchlist")

    def _build_analyst_view(self) -> None:
        page = QWidget()
        page_layout = QVBoxLayout(page)
        note = QLabel(
            "Optional local Ollama analyst layer. Sends the benchmark summary "
            "JSON to your local Ollama service and asks for a Burmese "
            "explanation. If Ollama is unavailable or no suitable "
            "Burmese-capable model is installed, a deterministic Burmese "
            "summary is shown instead. Exploratory analysis only — not a "
            "prediction or gambling advice."
        )
        note.setObjectName("coverageNote")
        note.setWordWrap(True)
        page_layout.addWidget(note)
        toolbar = QHBoxLayout()
        self.analyze_button = QPushButton("Analyze with Local Ollama")
        self.analyze_button.setEnabled(False)
        self.analyze_button.clicked.connect(self._start_analysis)
        toolbar.addWidget(self.analyze_button)
        toolbar.addStretch(1)
        page_layout.addLayout(toolbar)
        self.analyst_status_label = QLabel(
            "Run a benchmark, then run the local analyst to generate a "
            "Burmese summary."
        )
        self.analyst_status_label.setObjectName("muted")
        self.analyst_status_label.setWordWrap(True)
        page_layout.addWidget(self.analyst_status_label)
        self.analyst_output = QPlainTextEdit()
        self.analyst_output.setReadOnly(True)
        self.analyst_output.setPlaceholderText(
            "Deterministic Burmese summary and optional Ollama commentary "
            "will appear here."
        )
        page_layout.addWidget(self.analyst_output, 1)
        self.views.addTab(page, "Analyst (Ollama)")

    def _start_analysis(self) -> None:
        if self._current_run is None:
            return
        if (
            self._analyst_worker is not None
            and self._analyst_worker.isRunning()
        ):
            return
        self._analysis_run_id += 1
        analysis_run_id = self._analysis_run_id
        self.analyze_button.setEnabled(False)
        self.analyst_status_label.setText(
            "Asking local Ollama / preparing deterministic Burmese summary…"
        )
        worker = AnalystWorker(self._current_run.report)
        self._analyst_worker = worker

        def on_completed(result) -> None:
            if self._analyst_worker is worker:
                self._analyst_worker = None
            if analysis_run_id != self._analysis_run_id:
                return
            self._display_analyst_result(result)
            self.analyze_button.setEnabled(self._current_run is not None)

        worker.completed.connect(on_completed)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _display_analyst_result(self, result) -> None:
        self.analyst_output.setPlainText(result.text)
        if result.source == "ollama" and result.model:
            status = f"Generated by local Ollama model: {result.model}"
            if result.warning:
                status += f" ({result.warning})"
        else:
            status = "Deterministic fallback summary (local Ollama not used)."
            if result.warning:
                status += f" {result.warning}"
        self.analyst_status_label.setText(status)

    def _reset_analyst(self) -> None:
        self._analysis_run_id += 1
        self.analyze_button.setEnabled(self._current_run is not None)
        self.analyst_output.clear()
        if self._current_run is None:
            self.analyst_status_label.setText(
                "Run a benchmark, then run the local analyst to generate a "
                "Burmese summary."
            )
        else:
            self.analyst_status_label.setText(
                "Run the local analyst to generate a Burmese summary for this run."
            )

    def background_workers(self) -> List[AnalystWorker]:
        if self._analyst_worker is not None and self._analyst_worker.isRunning():
            return [self._analyst_worker]
        return []

    @staticmethod
    def _new_table(
        columns: List[str],
        row_count: int,
        object_name: str,
    ) -> QTableWidget:
        table = QTableWidget(row_count, len(columns))
        table.setObjectName(object_name)
        table.setHorizontalHeaderLabels(columns)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setAlternatingRowColors(True)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setMinimumSectionSize(28)
        table.verticalHeader().setDefaultSectionSize(30)
        table.setSortingEnabled(False)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        header = table.horizontalHeader()
        header.setMinimumSectionSize(80)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(False)
        return table

    @staticmethod
    def _set_column_widths(
        table: QTableWidget,
        widths: Tuple[int, ...],
        fixed_columns: Tuple[int, ...] = (),
    ) -> None:
        header = table.horizontalHeader()
        for column in fixed_columns:
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
        for column, width in enumerate(widths):
            table.setColumnWidth(column, width)

    @staticmethod
    def _kpi_card(title: str, value: str) -> QFrame:
        card = QFrame()
        card.setObjectName("kpiCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(14, 10, 14, 10)
        title_label = QLabel(title)
        title_label.setObjectName("kpiTitle")
        value_label = QLabel(value)
        value_label.setObjectName("kpiValue")
        value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        value_label.setWordWrap(True)
        card_layout.addWidget(title_label)
        card_layout.addWidget(value_label)
        card.title_label = title_label
        card.value_label = value_label
        return card

    def _schedule_auto_run(self) -> None:
        if self.auto_run.isChecked():
            self.auto_run_timer.start()

    def _request_run(self) -> None:
        self.auto_run_timer.stop()
        self.run_requested.emit(
            self.min_history.value(),
            self.rolling_window.value(),
        )

    def set_running(self, running: bool) -> None:
        self.run_button.setEnabled(not running)
        self.run_button.setText("Running…" if running else "Run Benchmark")
        self.status_label.setText("Benchmark running…" if running else "Ready")

    def display_report(
        self,
        report: BenchmarkReport,
        formatted_text: str,
        params_key: Tuple[int, int],
        coverage_report: Optional[CoverageReport] = None,
        drift_rows: Tuple[PeriodDriftRow, ...] = (),
    ) -> None:
        stored_run = _StoredRun(
            len(self._runs) + 1,
            params_key,
            report,
            formatted_text,
            coverage_report,
            drift_rows,
        )
        self._runs.append(stored_run)
        row = self.run_history_table.rowCount()
        self.run_history_table.insertRow(row)
        metrics_h = report.results["heuristic"]
        metrics_ml = report.results["statistical_ml"]
        conclusion = self._conclusion_label(report)
        values = (
            str(len(self._runs)),
            str(params_key[0]),
            str(params_key[1]),
            str(report.observations),
            f"{100 * metrics_h.hit_rates[10]:.2f}",
            f"{100 * metrics_ml.hit_rates[10]:.2f}",
            f"{100 * metrics_h.hit_rates[50]:.2f}",
            f"{100 * metrics_ml.hit_rates[50]:.2f}",
            f"{metrics_h.log_loss:.4f}",
            f"{metrics_ml.log_loss:.4f}",
            conclusion,
        )
        for column, value in enumerate(values):
            item = QTableWidgetItem(value)
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if column not in (0, 10):
                item.setFont(QFont("Consolas", 9))
            if column == 0:
                item.setData(Qt.ItemDataRole.UserRole, len(self._runs) - 1)
            self.run_history_table.setItem(row, column, item)
        self.run_history_table.selectRow(row)
        self._show_run(stored_run)

    def display_analysis(
        self,
        coverage_report: CoverageReport,
        drift_rows: Tuple[PeriodDriftRow, ...],
    ) -> None:
        self._coverage_report = coverage_report
        self._drift_rows = drift_rows
        self._render_coverage_report(coverage_report)
        self._render_drift_rows(drift_rows)

    def clear_analysis(self) -> None:
        self._coverage_report = None
        self._drift_rows = ()
        self.coverage_rows_kpi.value_label.setText("—")
        self.coverage_span_kpi.value_label.setText("—")
        self.coverage_gaps_kpi.value_label.setText("—")
        self.coverage_missing_kpi.value_label.setText("—")
        self.coverage_table.setRowCount(0)
        self.coverage_anomalies.setText("Run a benchmark to scan date anomalies.")
        self.drift_table.setRowCount(0)
        self.drift_status_label.setText(
            "Run a benchmark to calculate sub-period metrics."
        )

    def _render_coverage_report(self, report: CoverageReport) -> None:
        self.coverage_rows_kpi.value_label.setText(f"{report.total_rows:,}")
        if report.min_date is None or report.max_date is None:
            date_span = "—"
        else:
            date_span = f"{report.min_date.isoformat()} → {report.max_date.isoformat()}"
        self.coverage_span_kpi.value_label.setText(date_span)
        self.coverage_gaps_kpi.value_label.setText(str(len(report.gaps)))
        self.coverage_missing_kpi.value_label.setText(
            str(report.missing_slot_estimate)
        )
        self.coverage_table.setRowCount(len(report.gaps))
        for row_index, gap in enumerate(report.gaps):
            values = (
                gap.prev_date.isoformat(),
                gap.next_date.isoformat(),
                str(gap.gap_days),
                str(gap.expected_missing_slots),
                gap.severity,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if column != 4:
                    item.setFont(QFont("Consolas", 9))
                if column == 4 and gap.severity == "high":
                    item.setForeground(QColor("#fbbf24"))
                self.coverage_table.setItem(row_index, column, item)

        if report.date_anomalies:
            notes = "\n".join(f"• {note}" for note in report.date_anomalies)
        else:
            notes = "No additional date anomalies detected."
        if not report.gaps:
            notes += "\nNo intervals over 20 days were detected."
        self.coverage_anomalies.setText(notes)

    def _render_drift_rows(
        self,
        drift_rows: Tuple[PeriodDriftRow, ...],
    ) -> None:
        self.drift_table.setRowCount(len(drift_rows))
        for row_index, drift in enumerate(drift_rows):
            if drift.observations:
                date_range = (
                    f"{drift.start_date.isoformat()} → "
                    f"{drift.end_date.isoformat()}"
                )
            else:
                date_range = (
                    f"{drift.start_date.year}–{drift.end_date.year}"
                )

            def percentage(value: Optional[float]) -> str:
                return "—" if value is None else f"{100 * value:.2f}"

            def metric(value: Optional[float]) -> str:
                return "—" if value is None else f"{value:.4f}"

            values = (
                drift.period_label,
                date_range,
                str(drift.observations),
                percentage(drift.heuristic_hit_10),
                percentage(drift.ml_hit_10),
                f"{100 * drift.expected_hit_10:.2f}",
                metric(drift.heuristic_log_loss),
                metric(drift.ml_log_loss),
                metric(drift.heuristic_brier),
                metric(drift.ml_brier),
                drift.status,
                percentage(drift.random_forest_hit_10),
                metric(drift.random_forest_log_loss),
                metric(drift.random_forest_brier),
                percentage(drift.xgboost_hit_10),
                metric(drift.xgboost_log_loss),
                metric(drift.xgboost_brier),
                percentage(drift.catboost_hit_10),
                metric(drift.catboost_log_loss),
                metric(drift.catboost_brier),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if column not in (0, 1, 10):
                    item.setFont(QFont("Consolas", 9))
                if column == 10 and drift.status == "insufficient_data":
                    item.setForeground(QColor("#fbbf24"))
                self.drift_table.setItem(row_index, column, item)
        self.drift_status_label.setText(
            f"{len(drift_rows)} chronological period(s); "
            "Hit@10 is compared with the uniform 1.00% reference. "
            "Tree/boosting columns use the same strictly prior-only periods."
        )

    def display_watchlist(self, watchlist: NextDrawWatchlist) -> None:
        self._watchlist = watchlist
        self.watchlist_latest_label.setText(
            f"Latest recorded draw: {watchlist.latest_draw_date.isoformat()}"
        )
        self.watchlist_target_label.setText(
            "Tentative next draw date; verify official GLO schedule: "
            f"{watchlist.tentative_target_date.isoformat()}"
        )
        self._render_watchlist_tables()
        self.copy_watchlist_button.setEnabled(True)
        self.export_watchlist_button.setEnabled(True)

    def _render_watchlist_tables(self) -> None:
        if self._watchlist is None:
            return
        top_k = int(self.watchlist_top_k.currentData())
        for _, attribute, _ in self.WATCHLIST_RANKER_TABS:
            candidates = getattr(self._watchlist, attribute, ())
            self._populate_watchlist_table(
                self.watchlist_tables[attribute],
                candidates[:top_k],
            )

    def _populate_watchlist_table(
        self,
        table: QTableWidget,
        candidates: Tuple[WatchlistCandidate, ...],
    ) -> None:
        reason_column = len(self.WATCHLIST_COLUMNS) - 1
        probability_column = self.WATCHLIST_COLUMNS.index("Ranker Probability")
        table.setRowCount(len(candidates))
        for row_index, candidate in enumerate(candidates):
            values = self._watchlist_candidate_values(candidate)
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                    if column == reason_column
                    else Qt.AlignmentFlag.AlignCenter
                )
                if column != reason_column:
                    item.setFont(QFont("Consolas", 9))
                item.setToolTip(value)
                if column == probability_column:
                    item.setToolTip(
                        "Softmax over all 1,000 codes from the raw ranker "
                        "score. Uncalibrated and not a prediction or "
                        "gambling advice."
                    )
                table.setItem(row_index, column, item)

    def _watchlist_candidate_values(
        self,
        candidate: WatchlistCandidate,
    ) -> Tuple[str, ...]:
        if self._watchlist is None:
            return ()
        gap = "Not seen" if candidate.gap_draws is None else str(candidate.gap_draws)
        return (
            str(candidate.rank),
            candidate.code,
            f"{candidate.ranker_score:.4f}",
            f"{100 * candidate.ranker_probability:.2f}%",
            gap,
            (
                f"{candidate.rolling_frequency}/"
                f"{self._watchlist.rolling_observations}"
            ),
            str(candidate.digit_sum),
            candidate.pattern,
            candidate.reason,
        )

    def copy_watchlist(self) -> None:
        if self._watchlist is None:
            return
        top_k = int(self.watchlist_top_k.currentData())
        lines = [
            "Historical heuristic only — benchmark is currently INCONCLUSIVE "
            "vs. uniform random.",
            "Ranker Probability = softmax over all 1,000 codes; uncalibrated "
            "and not a prediction.",
            (
                f"Latest draw: {self._watchlist.latest_draw_date.isoformat()} | "
                "Tentative next draw date; verify official GLO schedule: "
                f"{self._watchlist.tentative_target_date.isoformat()}"
            ),
        ]
        for name, attribute, _ in self.WATCHLIST_RANKER_TABS:
            candidates = getattr(self._watchlist, attribute, ())
            lines.append("")
            lines.append(name)
            lines.append("\t".join(self.WATCHLIST_COLUMNS))
            lines.extend(
                "\t".join(self._watchlist_candidate_values(candidate))
                for candidate in candidates[:top_k]
            )
        QApplication.clipboard().setText("\n".join(lines))

    def export_watchlist_csv(self) -> None:
        if self._watchlist is None:
            return
        filepath, _ = QFileDialog.getSaveFileName(
            self,
            "Export next-draw watchlist",
            "thai_3up_next_draw_watchlist.csv",
            "CSV files (*.csv)",
        )
        if not filepath:
            return
        fields = (
            "Latest Draw Date",
            "Tentative Target Date",
            "Rolling Window",
            "Notice",
            "Ranker",
            *self.WATCHLIST_COLUMNS,
        )
        top_k = int(self.watchlist_top_k.currentData())
        notice = (
            "Historical heuristic only — benchmark is currently INCONCLUSIVE "
            "vs. uniform random. Ranker Probability is uncalibrated softmax "
            "over all 1,000 codes; not a prediction."
        )
        try:
            with Path(filepath).open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=fields)
                writer.writeheader()
                for name, attribute, _ in self.WATCHLIST_RANKER_TABS:
                    candidates = getattr(self._watchlist, attribute, ())
                    for candidate in candidates[:top_k]:
                        writer.writerow(
                            dict(
                                zip(
                                    fields,
                                    (
                                        self._watchlist.latest_draw_date.isoformat(),
                                        self._watchlist.tentative_target_date.isoformat(),
                                        self._watchlist.rolling_window,
                                        notice,
                                        name,
                                        *self._watchlist_candidate_values(candidate),
                                    ),
                                )
                            )
                        )
        except OSError as error:
            QMessageBox.critical(self, "Watchlist export failed", str(error))

    def _load_run_row(self, row: int) -> None:
        item = self.run_history_table.item(row, 0)
        if item is None:
            return
        run_index = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(run_index, int) and 0 <= run_index < len(self._runs):
            self._show_run(self._runs[run_index])

    def _show_run(self, run: _StoredRun) -> None:
        self._current_run = run
        report = run.report
        if run.coverage_report is not None:
            self.display_analysis(run.coverage_report, run.drift_rows)
        self._render_comparison(report)
        self._render_audit(report)
        self.report_console.setPlainText(run.formatted_text)
        self.evaluated_kpi.value_label.setText(f"{report.observations:,}")
        self.date_range_kpi.value_label.setText(
            f"{report.first_test_date.isoformat()} → {report.last_test_date.isoformat()}"
        )
        self._update_selected_k_kpis()
        self._set_conclusion(report)
        self.export_button.setEnabled(True)
        self.export_audit_button.setEnabled(bool(report.audit_rows))
        self.status_label.setText(
            f"Showing run #{run.run_number} "
            f"(min history {run.params_key[0]}, window {run.params_key[1]})"
        )
        self._reset_analyst()

    @staticmethod
    def _has_sufficient_sample(report: BenchmarkReport) -> bool:
        return report.observations >= MIN_BENCHMARK_OBSERVATIONS

    @staticmethod
    def _nominal_direction(report: BenchmarkReport) -> Optional[str]:
        if report.observations < MIN_BENCHMARK_OBSERVATIONS:
            return None
        has_above = False
        has_below = False
        for model_name in MODEL_NAMES[1:]:
            metrics = report.results[model_name]
            for k in TOP_K_VALUES:
                if metrics.p_values[k] < 0.05:
                    if metrics.z_scores[k] > 0:
                        has_above = True
                    else:
                        has_below = True
        if has_above:
            return "above"
        if has_below:
            return "below"
        return None

    @classmethod
    def _has_nominal_deviation(cls, report: BenchmarkReport) -> bool:
        return cls._nominal_direction(report) is not None

    @classmethod
    def _conclusion_label(cls, report: BenchmarkReport) -> str:
        if not cls._has_sufficient_sample(report):
            return "INSUFFICIENT DRAWS"
        direction = cls._nominal_direction(report)
        if direction == "above":
            return "NOMINAL ABOVE"
        if direction == "below":
            return "NOMINAL BELOW"
        return "INCONCLUSIVE"

    def _set_conclusion(self, report: BenchmarkReport) -> None:
        base_tooltip = (
            "Nominal p-values are not corrected for multiple comparisons; "
            "results are exploratory, not predictive."
        )
        if not self._has_sufficient_sample(report):
            text = "INSUFFICIENT DRAWS"
            state = "inconclusive"
            self.conclusion_kpi.value_label.setToolTip(
                f"{base_tooltip} Need at least {MIN_BENCHMARK_OBSERVATIONS} "
                "held-out draws before judging any model."
            )
        else:
            direction = self._nominal_direction(report)
            if direction == "above":
                text = "NOMINAL ABOVE CHANCE"
                state = "nominal"
            elif direction == "below":
                text = "NOMINAL BELOW CHANCE"
                state = "inconclusive"
            else:
                text = "INCONCLUSIVE"
                state = "inconclusive"
            self.conclusion_kpi.value_label.setToolTip(base_tooltip)
        self.conclusion_kpi.value_label.setText(text)
        self.conclusion_kpi.value_label.setProperty("state", state)
        self.conclusion_kpi.value_label.style().unpolish(
            self.conclusion_kpi.value_label
        )
        self.conclusion_kpi.value_label.style().polish(
            self.conclusion_kpi.value_label
        )

    def _render_comparison(self, report: BenchmarkReport) -> None:
        mrr_parts = " · ".join(
            f"{self.RANKER_LABELS.get(name, name)} "
            f"{report.results[name].mrr:.4f}"
            for name in MODEL_NAMES[1:]
        )
        self.comparison_mrr_label.setText(
            "MRR (higher is better; uniform baseline ≈ "
            f"{report.results['uniform_random'].mrr:.4f}): {mrr_parts}. "
            "Descriptive baseline comparison only — not a prediction claim."
        )
        row = 0
        sample_sufficient = self._has_sufficient_sample(report)
        for k in TOP_K_VALUES:
            expected = 100 * k / CODE_COUNT
            for model_name in MODEL_NAMES:
                metrics = report.results[model_name]
                hit = 100 * metrics.hit_rates[k]
                delta = hit - expected
                if model_name == "uniform_random":
                    status = "UNIFORM REFERENCE"
                elif not sample_sufficient:
                    status = "INSUFFICIENT DRAWS"
                elif metrics.p_values[k] < 0.05:
                    if metrics.z_scores[k] > 0:
                        status = "NOMINAL ABOVE CHANCE (uncorrected)"
                    else:
                        status = "NOMINAL BELOW CHANCE (no edge)"
                else:
                    status = "INCONCLUSIVE"
                values = (
                    str(k),
                    model_name,
                    f"{hit:.2f}",
                    f"{100 * metrics.best_pos_match_at_k[k]:.2f}",
                    f"{100 * metrics.best_multiset_match_at_k[k]:.2f}",
                    f"{expected:.2f}",
                    f"{delta:+.2f}",
                    f"{metrics.log_loss:.4f}",
                    f"{metrics.brier_score:.4f}",
                    f"{metrics.mrr:.4f}",
                    f"{metrics.z_scores[k]:.3f}",
                    f"{metrics.p_values[k]:.4f}",
                    status,
                )
                for column, value in enumerate(values):
                    item = QTableWidgetItem(value)
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                        if column in (1, 12)
                        else Qt.AlignmentFlag.AlignCenter
                    )
                    if column not in (1, 12):
                        item.setFont(QFont("Consolas", 9))
                    if delta > 0 and model_name != "uniform_random" and column in (2, 6):
                        item.setBackground(QColor("#15352f"))
                        item.setToolTip(
                            "Above the uniform reference in this historical sample "
                            "only; this does not imply predictive power."
                        )
                    if (
                        column == 12
                        and model_name != "uniform_random"
                        and not sample_sufficient
                    ):
                        item.setToolTip(
                            f"Only {report.observations} held-out draws "
                            f"(< {MIN_BENCHMARK_OBSERVATIONS}); no model "
                            "verdict yet. Test across many draws before "
                            "judging a model."
                        )
                    if (
                        column == 12
                        and model_name != "uniform_random"
                        and sample_sufficient
                        and metrics.p_values[k] < 0.05
                    ):
                        item.setToolTip(
                            "Uncorrected nominal p<0.05; exploratory, not "
                            "adjusted for multiple comparisons and not a "
                            "prediction claim."
                        )
                    self.comparison_table.setItem(row, column, item)
                row += 1

    def _audit_k_changed(self) -> None:
        if self._current_run is not None:
            self._update_selected_k_kpis()
            self._render_audit(self._current_run.report)

    def _selected_k(self) -> int:
        return int(self.audit_k.currentData())

    def _update_selected_k_kpis(self) -> None:
        if self._current_run is None:
            return
        k = self._selected_k()
        self.heuristic_kpi.title_label.setText(f"HEURISTIC BEST HIT@{k}")
        self.ml_kpi.title_label.setText(f"ML BEST HIT@{k}")
        self.heuristic_kpi.value_label.setText(
            f"{100 * self._current_run.report.results['heuristic'].hit_rates[k]:.2f}%"
        )
        self.ml_kpi.value_label.setText(
            f"{100 * self._current_run.report.results['statistical_ml'].hit_rates[k]:.2f}%"
        )

    def _render_audit(self, report: BenchmarkReport) -> None:
        k = self._selected_k()
        rows = report.audit_rows
        heuristic_hits = sum(row.heuristic_hit_k[k] for row in rows)
        ml_hits = sum(row.ml_hit_k[k] for row in rows)
        expected = len(rows) * k / CODE_COUNT
        self.audit_summary.setText(
            f"Heuristic Hits@{k}: {heuristic_hits} / {len(rows)}  ·  "
            f"Statistical ML Hits@{k}: {ml_hits} / {len(rows)}  ·  "
            f"Expected Random: {expected:.3f}"
        )
        self._render_partial_match_summary(report, rows, k)

        query = self.audit_filter.text().strip().casefold()
        hits_only = self.audit_hits_only.isChecked()
        visible: List[Tuple[int, AuditRow]] = []
        for audit_index, audit_row in enumerate(rows):
            date_text = audit_row.draw_date.isoformat()
            if query and query not in date_text.casefold() and query not in audit_row.actual_3up:
                continue
            if hits_only and not (
                audit_row.heuristic_hit_k[k] or audit_row.ml_hit_k[k]
            ):
                continue
            visible.append((audit_index, audit_row))

        self._visible_audit_rows = visible
        self.audit_table.setRowCount(len(visible))
        for table_row, (audit_index, audit_row) in enumerate(visible):
            values = (
                audit_row.draw_date.isoformat(),
                audit_row.actual_3up,
                str(audit_row.heuristic_rank),
                "Yes" if audit_row.heuristic_hit_k[k] else "No",
                str(audit_row.heuristic_max_pos_match[k]),
                str(audit_row.heuristic_max_multiset_match[k]),
                str(audit_row.ml_rank),
                "Yes" if audit_row.ml_hit_k[k] else "No",
                str(audit_row.ml_max_pos_match[k]),
                str(audit_row.ml_max_multiset_match[k]),
                ", ".join(audit_row.heuristic_top_10),
                ", ".join(audit_row.ml_top_10),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                    if column in (10, 11)
                    else Qt.AlignmentFlag.AlignCenter
                )
                if column in (10, 11):
                    item.setFont(QFont("Consolas", 8))
                else:
                    item.setFont(QFont("Consolas", 9))
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, audit_index)
                self.audit_table.setItem(table_row, column, item)

    def _render_partial_match_summary(
        self,
        report: BenchmarkReport,
        rows,
        k: int,
    ) -> None:
        if rows:
            count = len(rows)
            heuristic_pos = (
                sum(
                    row.heuristic_max_pos_match[k] >= PARTIAL_MATCH_THRESHOLD
                    for row in rows
                )
                / count
            )
            heuristic_set = (
                sum(
                    row.heuristic_max_multiset_match[k]
                    >= PARTIAL_MATCH_THRESHOLD
                    for row in rows
                )
                / count
            )
            ml_pos = (
                sum(
                    row.ml_max_pos_match[k] >= PARTIAL_MATCH_THRESHOLD
                    for row in rows
                )
                / count
            )
            ml_set = (
                sum(
                    row.ml_max_multiset_match[k] >= PARTIAL_MATCH_THRESHOLD
                    for row in rows
                )
                / count
            )
        else:
            heuristic_pos = heuristic_set = ml_pos = ml_set = 0.0
        uniform_metrics = report.results["uniform_random"]
        self.partial_match_summary.setText(
            f"PartialMatch@2 (K={k}) vs uniform baseline — Positional: "
            f"Heuristic {100 * heuristic_pos:.2f}% · Statistical ML "
            f"{100 * ml_pos:.2f}% · Random approx {100 * uniform_metrics.best_pos_match_at_k[k]:.2f}%"
            f"  |  Unordered multiset: Heuristic {100 * heuristic_set:.2f}% · "
            f"Statistical ML {100 * ml_set:.2f}% · Random approx "
            f"{100 * uniform_metrics.best_multiset_match_at_k[k]:.2f}%"
        )

    def _populate_audit_table(self) -> None:
        if self._current_run is not None:
            self._render_audit(self._current_run.report)

    def _show_audit_detail(self, table_row: int) -> None:
        item = self.audit_table.item(table_row, 0)
        if item is None or self._current_run is None:
            return
        audit_index = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(audit_index, int):
            return
        audit_row = self._current_run.report.audit_rows[audit_index]
        k = self._selected_k()
        prior_count = self._current_run.report.min_history + audit_index
        details = (
            f"Draw date: {audit_row.draw_date.isoformat()}\n"
            f"Actual 3UP: {audit_row.actual_3up}\n"
            f"Historical draws available before this draw: {prior_count}\n\n"
            f"Heuristic rank: {audit_row.heuristic_rank}\n"
            f"Heuristic Hit@{k}: {'Yes' if audit_row.heuristic_hit_k[k] else 'No'}\n"
            f"Heuristic Max Pos/Set match: {audit_row.heuristic_max_pos_match[k]} / {audit_row.heuristic_max_multiset_match[k]}\n"
            f"Heuristic Top-10: {', '.join(audit_row.heuristic_top_10)}\n\n"
            f"Statistical ML rank: {audit_row.ml_rank}\n"
            f"Statistical ML Hit@{k}: {'Yes' if audit_row.ml_hit_k[k] else 'No'}\n"
            f"Statistical ML Max Pos/Set match: {audit_row.ml_max_pos_match[k]} / {audit_row.ml_max_multiset_match[k]}\n"
            f"Statistical ML Top-10: {', '.join(audit_row.ml_top_10)}\n\n"
            f"Logistic ML rank: {audit_row.logistic_rank}\n"
            f"Logistic ML Hit@{k}: {'Yes' if audit_row.logistic_hit_k[k] else 'No'}\n"
            f"Logistic ML Top-10: {', '.join(audit_row.logistic_top_10)}\n\n"
            f"Random Forest rank: {audit_row.random_forest_rank} | "
            f"Hit@{k}: {'Yes' if audit_row.random_forest_hit_k[k] else 'No'} | "
            f"Max Pos/Set: {audit_row.random_forest_max_pos_match[k]} / "
            f"{audit_row.random_forest_max_multiset_match[k]}\n"
            f"Random Forest Top-10: {', '.join(audit_row.random_forest_top_10)}\n\n"
            f"XGBoost rank: {audit_row.xgboost_rank} | "
            f"Hit@{k}: {'Yes' if audit_row.xgboost_hit_k[k] else 'No'} | "
            f"Max Pos/Set: {audit_row.xgboost_max_pos_match[k]} / "
            f"{audit_row.xgboost_max_multiset_match[k]}\n"
            f"XGBoost Top-10: {', '.join(audit_row.xgboost_top_10)}\n\n"
            f"CatBoost rank: {audit_row.catboost_rank} | "
            f"Hit@{k}: {'Yes' if audit_row.catboost_hit_k[k] else 'No'} | "
            f"Max Pos/Set: {audit_row.catboost_max_pos_match[k]} / "
            f"{audit_row.catboost_max_multiset_match[k]}\n"
            f"CatBoost Top-10: {', '.join(audit_row.catboost_top_10)}\n\n"
            "Strict prior-only context: only records with "
            "draw_date < target_date were used to score this draw."
        )
        dialog = QDialog(self)
        dialog.setWindowTitle("Historical draw audit")
        dialog.resize(620, 620)
        dialog_layout = QVBoxLayout(dialog)
        details_view = QPlainTextEdit()
        details_view.setReadOnly(True)
        details_view.setFont(QFont("Consolas", 10))
        details_view.setPlainText(details)
        dialog_layout.addWidget(details_view)
        close_button = QPushButton("Close")
        close_button.clicked.connect(dialog.accept)
        dialog_layout.addWidget(close_button, 0, Qt.AlignmentFlag.AlignRight)
        dialog.exec()

    def clear_history(self) -> None:
        self.auto_run_timer.stop()
        self.clear_history_requested.emit()
        self._runs.clear()
        self._current_run = None
        self._visible_audit_rows.clear()
        self.run_history_table.setRowCount(0)
        self.comparison_table.clearContents()
        self.comparison_mrr_label.setText(self.COMPARISON_MRR_DEFAULT)
        self.audit_table.setRowCount(0)
        self.audit_summary.setText("Run a benchmark to inspect historical draws.")
        self.partial_match_summary.setText(self.PARTIAL_MATCH_SUMMARY_DEFAULT)
        self.audit_filter.clear()
        self.audit_hits_only.setChecked(False)
        self.report_console.clear()
        self.evaluated_kpi.value_label.setText("—")
        self.date_range_kpi.value_label.setText("—")
        self.heuristic_kpi.value_label.setText("—")
        self.ml_kpi.value_label.setText("—")
        self.conclusion_kpi.value_label.setText("NOT RUN")
        self.conclusion_kpi.value_label.setProperty("state", "unknown")
        self.conclusion_kpi.value_label.style().unpolish(
            self.conclusion_kpi.value_label
        )
        self.conclusion_kpi.value_label.style().polish(
            self.conclusion_kpi.value_label
        )
        self.export_button.setEnabled(False)
        self.export_audit_button.setEnabled(False)
        self.status_label.setText("No benchmark run yet")
        self.clear_analysis()
        self._reset_analyst()

    def show_error(self, message: str) -> None:
        self.status_label.setText(f"Benchmark failed: {message}")
        if self._current_run is None:
            self.report_console.setPlainText(f"Benchmark failed:\n{message}")
        QMessageBox.critical(self, "Benchmark failed", message)

    def export_report(self) -> None:
        if self._current_run is None:
            return
        filepath, _ = QFileDialog.getSaveFileName(
            self,
            "Export benchmark report",
            "thai_3up_benchmark.txt",
            "Text files (*.txt)",
        )
        if not filepath:
            return
        try:
            Path(filepath).write_text(
                self._current_run.formatted_text,
                encoding="utf-8",
            )
        except OSError as error:
            QMessageBox.critical(self, "Report export failed", str(error))
        else:
            self.status_label.setText(f"Report exported: {filepath}")

    def export_audit_csv(self) -> None:
        if self._current_run is None or not self._visible_audit_rows:
            return
        filepath, _ = QFileDialog.getSaveFileName(
            self,
            "Export visible audit rows",
            "thai_3up_audit.csv",
            "CSV files (*.csv)",
        )
        if not filepath:
            return
        k = self._selected_k()
        fields = (
            "draw_date",
            "actual_3up",
            "heuristic_rank",
            f"heuristic_hit_at_{k}",
            "heuristic_max_pos_match",
            "heuristic_max_multiset_match",
            "ml_rank",
            f"ml_hit_at_{k}",
            "ml_max_pos_match",
            "ml_max_multiset_match",
            "heuristic_top_10",
            "ml_top_10",
        )
        try:
            with Path(filepath).open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=fields)
                writer.writeheader()
                for _, row in self._visible_audit_rows:
                    writer.writerow(
                        {
                            "draw_date": row.draw_date.isoformat(),
                            "actual_3up": row.actual_3up,
                            "heuristic_rank": row.heuristic_rank,
                            f"heuristic_hit_at_{k}": row.heuristic_hit_k[k],
                            "heuristic_max_pos_match": row.heuristic_max_pos_match[k],
                            "heuristic_max_multiset_match": row.heuristic_max_multiset_match[k],
                            "ml_rank": row.ml_rank,
                            f"ml_hit_at_{k}": row.ml_hit_k[k],
                            "ml_max_pos_match": row.ml_max_pos_match[k],
                            "ml_max_multiset_match": row.ml_max_multiset_match[k],
                            "heuristic_top_10": ", ".join(row.heuristic_top_10),
                            "ml_top_10": ", ".join(row.ml_top_10),
                        }
                    )
        except OSError as error:
            QMessageBox.critical(self, "Audit export failed", str(error))
        else:
            self.status_label.setText(f"Audit CSV exported: {filepath}")
