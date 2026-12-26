"""Walk-forward benchmark controls, run history, audit and report views."""

import csv
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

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
    QScrollArea,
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
from services.validation_stats import (
    block_bootstrap_hit_summary,
    block_sign_flip_loss_summary,
    drift_stability_summary,
)
from ui.table_utils import (
    ALIGN_LEFT,
    ALIGN_RIGHT,
    begin_table_update,
    configure_excel_table,
    copy_table_to_clipboard,
    end_table_update,
    export_table_csv,
    install_copy_shortcut,
    make_item,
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
        "Logistic Hit@10 (%)",
        "Logistic Log-loss",
        "Logistic Brier",
    ]
    CONSENSUS_COLUMNS = [
        "Consensus Rank",
        "3UP",
        "Models in Top-K",
        "Agreement (%)",
        "Consensus Score (%)",
        "Mean Probability (%)",
        "Mean Rank",
        "Rank Spread",
        "Models (rank)",
    ]
    WATCHLIST_BENCHMARK_COLUMNS = [
        "Ranker",
        "Hit@10 (%)",
        "Hit@50 (%)",
        "Log-loss",
        "Brier",
        "MRR",
        "Bootstrap p@10",
        "Loss sign-flip p",
        "Status",
    ]
    WATCHLIST_ROW_RIGHT_COLUMNS = (0, 1, 2, 3, 4, 5, 6)
    CONSENSUS_RIGHT_COLUMNS = (0, 1, 2, 3, 4, 5, 6, 7)
    BENCHMARK_RIGHT_COLUMNS = (1, 2, 3, 4, 5, 6, 7)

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
        self._build_watchlist_diagnostics_view()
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
            (65, 190, 105, 125, 125, 110, 110, 95, 100, 90, 95, 100, 255),
            header_tooltips=self.COMPARISON_COLUMN_TOOLTIPS,
        )
        self.comparison_table.setTextElideMode(Qt.TextElideMode.ElideRight)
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
        self._set_column_widths(
            self.run_history_table,
            (65, 115, 95, 90, 90, 90, 90, 90, 110, 110, 170),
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
            (115, 105, 155, 95, 100, 100, 115, 95, 100, 100, 560, 560),
            header_tooltips=self.AUDIT_COLUMN_TOOLTIPS,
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
            (145, 145, 130, 190, 130),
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
        self.drift_stability_label = QLabel(
            "Stability ranges will appear after drift evaluation."
        )
        self.drift_stability_label.setObjectName("muted")
        self.drift_stability_label.setWordWrap(True)
        page_layout.addWidget(self.drift_stability_label)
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
                140,
                120,
                110,
            ),
            fixed_columns=tuple(range(len(self.DRIFT_COLUMNS))),
        )
        page_layout.addWidget(self.drift_table, 1)
        self.views.addTab(page, "Sub-Period Drift")

    def _build_watchlist_view(self) -> None:
        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(0)
        scroll = QScrollArea()
        scroll.setObjectName("watchlistScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.watchlist_scroll = scroll
        content = QWidget()
        content.setObjectName("watchlistContent")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        self.watchlist_content = content

        card = QFrame()
        card.setObjectName("panel")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 10, 12, 10)
        card_layout.setSpacing(6)

        header = QHBoxLayout()
        title = QLabel("Next-Draw Candidate Watchlist (Desk-Research)")
        title.setObjectName("sectionLabel")
        title.setToolTip(
            "Run Benchmark to refresh this list from the latest stored MySQL history."
        )
        header.addWidget(title)
        header.addStretch(1)
        self.watchlist_latest_label = QLabel("Latest recorded draw: —")
        self.watchlist_latest_label.setObjectName("muted")
        header.addWidget(self.watchlist_latest_label)
        card_layout.addLayout(header)

        info_row = QHBoxLayout()
        info_row.setSpacing(10)
        self.watchlist_target_label = QLabel(
            "Tentative next draw date; verify official GLO schedule: —"
        )
        self.watchlist_target_label.setObjectName("muted")
        self.watchlist_target_label.setWordWrap(True)
        self.watchlist_target_label.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )
        info_row.addWidget(self.watchlist_target_label, 1)
        refresh_hint = QLabel(
            "Run Benchmark to refresh from latest MySQL history."
        )
        refresh_hint.setObjectName("muted")
        refresh_hint.setWordWrap(True)
        info_row.addWidget(refresh_hint)
        card_layout.addLayout(info_row)

        self.watchlist_probability_note = QLabel(
            "Ranker Probability: prior-only temperature-scaled softmax over "
            "1,000 codes; uncalibrated; not a prediction or gambling advice."
        )
        self.watchlist_probability_note.setObjectName("muted")
        self.watchlist_probability_note.setWordWrap(True)
        self.watchlist_probability_note.setToolTip(
            "Ranker Probability = softmax over all 1,000 codes from the raw "
            "ranker score, temperature-scaled on prior-only validation draws "
            "when at least 30 validation draws are available. It remains "
            "approximate and uncalibrated for future draws and is not a "
            "prediction or gambling advice."
        )
        card_layout.addWidget(self.watchlist_probability_note)
        self.watchlist_warning = QLabel(
            "Historical heuristic only — benchmark is currently INCONCLUSIVE "
            "vs. uniform random. Exploratory only; not a prediction."
        )
        self.watchlist_warning.setObjectName("watchlistWarning")
        self.watchlist_warning.setProperty("state", "inconclusive")
        self.watchlist_warning.setWordWrap(True)
        self.watchlist_warning.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )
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
        self.watchlist_ranker_views.setObjectName("watchlistRankerTabs")
        self.watchlist_tables = {}
        widths = (75, 85, 125, 165, 120, 130, 100, 120, 480)
        for label, attribute, table_attribute in self.WATCHLIST_RANKER_TABS:
            table = self._new_table(
                self.WATCHLIST_COLUMNS,
                row_count=0,
                object_name="watchlistTable",
            )
            self._set_column_widths(
                table,
                widths,
                content_columns=(8,),
            )
            table.setSizePolicy(
                QSizePolicy.Policy.Expanding,
                QSizePolicy.Policy.Expanding,
            )
            table.setMinimumHeight(300)
            self.watchlist_ranker_views.addTab(table, label)
            setattr(self, table_attribute, table)
            self.watchlist_tables[attribute] = table
        self.watchlist_ranker_views.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        self.watchlist_ranker_views.setMinimumHeight(340)
        card_layout.addWidget(self.watchlist_ranker_views, 1)
        content_layout.addWidget(card, 1)
        content.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        content.setMinimumHeight(540)
        scroll.setWidget(content)
        page_layout.addWidget(scroll, 1)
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

    def _build_watchlist_diagnostics_view(self) -> None:
        page = QWidget()
        outer_layout = QVBoxLayout(page)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)
        scroll = QScrollArea()
        scroll.setObjectName("diagnosticsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.watchlist_diagnostics_scroll = scroll
        content = QWidget()
        content.setObjectName("diagnosticsContent")
        page_layout = QVBoxLayout(content)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(8)
        top_row = QHBoxLayout()
        self.watchlist_diag_badge = QLabel(
            "INCONCLUSIVE — no validated edge"
        )
        self.watchlist_diag_badge.setObjectName("conclusionBadge")
        self.watchlist_diag_badge.setProperty("state", "inconclusive")
        top_row.addWidget(self.watchlist_diag_badge)
        top_row.addStretch(1)
        page_layout.addLayout(top_row)
        note = QLabel(
            "Prior-only calibration & diagnostics. Probabilities are "
            "temperature-scaled on validation draws before the latest target "
            "when at least 30 validation draws are available; entropy reference "
            "= ln(1000) ≈ 6.9078; uniform per-code probability = 0.10% "
            "(Top-K uniform mass = K × 0.10%). Consensus score = sum of "
            "calibrated probabilities across the six rankers. All exploratory, "
            "not predictions."
        )
        note.setObjectName("coverageNote")
        note.setWordWrap(True)
        page_layout.addWidget(note)
        self.watchlist_diag_summary = QLabel(
            "Run a benchmark/watchlist to compute calibrated probability "
            "mass and entropy."
        )
        self.watchlist_diag_summary.setObjectName("diagnosticSummary")
        self.watchlist_diag_summary.setWordWrap(True)
        self.watchlist_diag_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.watchlist_diag_summary.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
        )
        self.watchlist_diag_summary.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Minimum,
        )
        self.watchlist_diag_summary.setMinimumHeight(150)
        page_layout.addWidget(self.watchlist_diag_summary)
        diagnostics_toolbar = QHBoxLayout()
        self.copy_consensus_button = QPushButton("Copy Consensus (TSV)")
        self.copy_consensus_button.clicked.connect(
            lambda: copy_table_to_clipboard(self.watchlist_consensus_table)
        )
        self.export_consensus_button = QPushButton("Export Consensus CSV")
        self.export_consensus_button.clicked.connect(
            self.export_consensus_csv
        )
        self.export_benchmark_button = QPushButton(
            "Export Benchmark CSV"
        )
        self.export_benchmark_button.clicked.connect(
            self.export_benchmark_csv
        )
        diagnostics_toolbar.addWidget(self.copy_consensus_button)
        diagnostics_toolbar.addWidget(self.export_consensus_button)
        diagnostics_toolbar.addWidget(self.export_benchmark_button)
        diagnostics_toolbar.addStretch(1)
        page_layout.addLayout(diagnostics_toolbar)
        page_layout.addWidget(QLabel("Top-K Consensus & Overlap"))
        self.watchlist_consensus_table = self._new_table(
            self.CONSENSUS_COLUMNS,
            row_count=0,
            object_name="watchlistTable",
        )
        self._set_column_widths(
            self.watchlist_consensus_table,
            (160, 95, 145, 130, 160, 165, 115, 120, 560),
            content_columns=(8,),
        )
        self.watchlist_consensus_table.setMinimumHeight(260)
        self.watchlist_consensus_table.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        page_layout.addWidget(self.watchlist_consensus_table, 1)
        page_layout.addWidget(
            QLabel("Latest per-model benchmark & bootstrap diagnostics")
        )
        self.watchlist_benchmark_table = self._new_table(
            self.WATCHLIST_BENCHMARK_COLUMNS,
            row_count=0,
            object_name="benchmarkTable",
        )
        self._set_column_widths(
            self.watchlist_benchmark_table,
            (150, 115, 115, 110, 105, 100, 145, 155, 230),
        )
        self.watchlist_benchmark_table.setMinimumHeight(280)
        self.watchlist_benchmark_table.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        page_layout.addWidget(self.watchlist_benchmark_table, 1)
        content.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        content.setMinimumHeight(820)
        scroll.setWidget(content)
        outer_layout.addWidget(scroll, 1)
        self.views.addTab(page, "Watchlist Diagnostics")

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
        table.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        table.setAlternatingRowColors(True)
        table.setShowGrid(True)
        table.setWordWrap(False)
        table.setTextElideMode(Qt.TextElideMode.ElideRight)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setMinimumSectionSize(28)
        table.verticalHeader().setDefaultSectionSize(30)
        table.setSortingEnabled(True)
        table.horizontalHeader().setSortIndicator(
            -1,
            Qt.SortOrder.AscendingOrder,
        )
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        install_copy_shortcut(
            table,
            lambda table=table: copy_table_to_clipboard(table),
        )
        return table

    @staticmethod
    def _set_column_widths(
        table: QTableWidget,
        widths: Tuple[int, ...],
        fixed_columns: Tuple[int, ...] = (),
        content_columns: Tuple[int, ...] = (),
        header_tooltips: Optional[Dict[str, str]] = None,
    ) -> None:
        configure_excel_table(
            table,
            widths,
            content_columns=content_columns,
            header_tooltips=header_tooltips,
        )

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
        sort_state = begin_table_update(self.run_history_table)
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
        sort_values = (
            len(self._runs),
            params_key[0],
            params_key[1],
            report.observations,
            float(100 * metrics_h.hit_rates[10]),
            float(100 * metrics_ml.hit_rates[10]),
            float(100 * metrics_h.hit_rates[50]),
            float(100 * metrics_ml.hit_rates[50]),
            float(metrics_h.log_loss),
            float(metrics_ml.log_loss),
            conclusion.casefold(),
        )
        for column, value in enumerate(values):
            numeric = column in range(10)
            item = make_item(
                value,
                sort_value=sort_values[column],
                numeric=numeric,
            )
            if column == 0:
                item.setData(Qt.ItemDataRole.UserRole, len(self._runs) - 1)
            self.run_history_table.setItem(row, column, item)
        end_table_update(self.run_history_table, sort_state)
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
        sort_state = begin_table_update(self.coverage_table)
        self.coverage_table.setRowCount(len(report.gaps))
        for row_index, gap in enumerate(report.gaps):
            cells = (
                (gap.prev_date.isoformat(), gap.prev_date.isoformat(), False),
                (gap.next_date.isoformat(), gap.next_date.isoformat(), False),
                (str(gap.gap_days), gap.gap_days, True),
                (
                    str(gap.expected_missing_slots),
                    gap.expected_missing_slots,
                    True,
                ),
                (gap.severity, gap.severity.casefold(), False),
            )
            for column, (value, sort_value, numeric) in enumerate(cells):
                item = make_item(
                    value,
                    sort_value=sort_value,
                    numeric=numeric,
                )
                if column == 4:
                    item.setForeground(
                        QColor("#fbbf24")
                        if gap.severity == "high"
                        else QColor("#b6c7dd")
                    )
                self.coverage_table.setItem(row_index, column, item)
        end_table_update(self.coverage_table, sort_state)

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
        sort_state = begin_table_update(self.drift_table)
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

            def percentage_pair(
                value: Optional[float],
            ) -> Tuple[str, float]:
                if value is None:
                    return "—", -1.0
                return f"{100 * value:.2f}", float(value)

            def metric_pair(
                value: Optional[float],
            ) -> Tuple[str, float]:
                if value is None:
                    return "—", -1.0
                return f"{value:.4f}", float(value)

            cells: List[Tuple[str, float | int | str, bool]] = [
                (drift.period_label, drift.period_label.casefold(), False),
                (date_range, date_range.casefold(), False),
                (str(drift.observations), drift.observations, True),
                (*percentage_pair(drift.heuristic_hit_10), True),
                (*percentage_pair(drift.ml_hit_10), True),
                (f"{100 * drift.expected_hit_10:.2f}", drift.expected_hit_10, True),
                (*metric_pair(drift.heuristic_log_loss), True),
                (*metric_pair(drift.ml_log_loss), True),
                (*metric_pair(drift.heuristic_brier), True),
                (*metric_pair(drift.ml_brier), True),
                (drift.status, drift.status.casefold(), False),
                (*percentage_pair(drift.random_forest_hit_10), True),
                (*metric_pair(drift.random_forest_log_loss), True),
                (*metric_pair(drift.random_forest_brier), True),
                (*percentage_pair(drift.xgboost_hit_10), True),
                (*metric_pair(drift.xgboost_log_loss), True),
                (*metric_pair(drift.xgboost_brier), True),
                (*percentage_pair(drift.catboost_hit_10), True),
                (*metric_pair(drift.catboost_log_loss), True),
                (*metric_pair(drift.catboost_brier), True),
                (*percentage_pair(drift.logistic_hit_10), True),
                (*metric_pair(drift.logistic_log_loss), True),
                (*metric_pair(drift.logistic_brier), True),
            ]
            for column, (value, sort_value, numeric) in enumerate(cells):
                item = make_item(
                    value,
                    sort_value=sort_value,
                    numeric=numeric,
                    monospace=numeric,
                )
                if column == 10 and drift.status == "insufficient_data":
                    item.setForeground(QColor("#fbbf24"))
                self.drift_table.setItem(row_index, column, item)
        end_table_update(self.drift_table, sort_state)
        self.drift_status_label.setText(
            f"{len(drift_rows)} chronological period(s); "
            "Hit@10 is compared with the uniform 1.00% reference. "
            "Tree/boosting columns use the same strictly prior-only periods."
        )
        stability = drift_stability_summary(drift_rows)
        lines = []
        for model_name, values in stability.items():
            if not values["evaluated_periods"]:
                continue
            lines.append(
                f"{self.RANKER_LABELS.get(model_name, model_name)}: "
                f"Hit@10 {100 * values['hit_10_min']:.2f}–"
                f"{100 * values['hit_10_max']:.2f}% "
                f"(range {100 * values['hit_10_range']:.2f}pp), "
                f"log-loss {values['log_loss_min']:.3f}–"
                f"{values['log_loss_max']:.3f}"
            )
        self.drift_stability_label.setText(
            "\n".join(lines)
            if lines
            else "No evaluated drift periods (each needs >=10 held-out draws)."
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
        self._update_watchlist_warning(
            self._current_run.report if self._current_run else None
        )
        self._render_watchlist_tables()
        self.copy_watchlist_button.setEnabled(True)
        self.export_watchlist_button.setEnabled(True)

    def _render_watchlist_tables(self) -> None:
        if self._watchlist is None:
            return
        self._update_watchlist_warning(
            self._current_run.report if self._current_run else None
        )
        top_k = int(self.watchlist_top_k.currentData())
        for _, attribute, _ in self.WATCHLIST_RANKER_TABS:
            candidates = getattr(self._watchlist, attribute, ())
            self._populate_watchlist_table(
                self.watchlist_tables[attribute],
                candidates[:top_k],
            )
        self._render_watchlist_diagnostics()

    def _render_watchlist_diagnostics(self) -> None:
        if self._watchlist is None:
            self.watchlist_consensus_table.setRowCount(0)
            self.watchlist_diag_summary.setText(
                "Run a benchmark/watchlist to compute calibrated probability "
                "mass and entropy."
            )
            return
        top_k = int(self.watchlist_top_k.currentData())
        uniform_mass = top_k / CODE_COUNT
        uniform_entropy = math.log(CODE_COUNT)
        summary_lines = []
        candidates_by_ranker: Dict[str, Tuple[WatchlistCandidate, ...]] = {}
        for label, attribute, _ in self.WATCHLIST_RANKER_TABS:
            candidates = getattr(self._watchlist, attribute, ())[:top_k]
            candidates_by_ranker[attribute] = candidates
            mass = sum(candidate.ranker_probability for candidate in candidates)
            temperature = self._watchlist.temperatures.get(attribute, 1.0)
            entropy = self._watchlist.model_entropy.get(attribute)
            entropy_text = "—" if entropy is None else f"{entropy:.3f}"
            summary_lines.append(
                f"{label}: T={temperature:.2f} · H={entropy_text} "
                f"(uniform {uniform_entropy:.3f}) · Top-{top_k} mass "
                f"{100 * mass:.2f}% vs uniform {100 * uniform_mass:.2f}% "
                f"({100 * (mass - uniform_mass):+.2f}pp)"
            )
        self.watchlist_diag_summary.setText("\n".join(summary_lines))

        code_models: Dict[str, Dict[str, WatchlistCandidate]] = {}
        for _, attribute, _ in self.WATCHLIST_RANKER_TABS:
            for candidate in candidates_by_ranker[attribute]:
                code_models.setdefault(candidate.code, {})[attribute] = candidate
        ranked_codes = sorted(
            code_models.items(),
            key=lambda item: (
                -sum(candidate.ranker_probability for candidate in item[1].values()),
                item[0],
            ),
        )[:top_k]
        sort_state = begin_table_update(self.watchlist_consensus_table)
        self.watchlist_consensus_table.setRowCount(len(ranked_codes))
        ranker_count = len(self.WATCHLIST_RANKER_TABS)
        for row_index, (code, models) in enumerate(ranked_codes, start=1):
            consensus_score = sum(
                candidate.ranker_probability for candidate in models.values()
            )
            ranks = [candidate.rank for candidate in models.values()]
            agreement = 100 * len(models) / ranker_count
            model_text = ", ".join(
                f"{self.RANKER_LABELS.get(attribute, attribute)} "
                f"#{candidate.rank}"
                for attribute, candidate in sorted(models.items())
            )
            cells = (
                (str(row_index), row_index, True),
                (code, int(code), True),
                (
                    f"{len(models)}/{ranker_count}",
                    len(models),
                    True,
                ),
                (f"{agreement:.1f}", float(agreement), True),
                (
                    f"{100 * consensus_score:.3f}",
                    float(consensus_score),
                    True,
                ),
                (
                    f"{100 * consensus_score / ranker_count:.3f}",
                    float(consensus_score / ranker_count),
                    True,
                ),
                (
                    f"{sum(ranks) / len(ranks):.1f}",
                    float(sum(ranks) / len(ranks)),
                    True,
                ),
                (
                    str(max(ranks) - min(ranks)),
                    max(ranks) - min(ranks),
                    True,
                ),
                (model_text, model_text.casefold(), False),
            )
            for column, (value, sort_value, numeric) in enumerate(cells):
                item = make_item(
                    value,
                    sort_value=sort_value,
                    numeric=numeric,
                    tooltip=model_text if column == 8 else value,
                )
                self.watchlist_consensus_table.setItem(
                    row_index - 1,
                    column,
                    item,
                )
        end_table_update(
            self.watchlist_consensus_table,
            sort_state,
            content_columns=(8,),
        )

    def _model_verdict_label(
        self,
        report: BenchmarkReport,
        model_name: str,
    ) -> str:
        if not self._has_sufficient_sample(report):
            return "INSUFFICIENT DRAWS"
        metrics = report.results[model_name]
        above = [
            k
            for k in TOP_K_VALUES
            if metrics.p_values[k] < 0.05 and metrics.z_scores[k] > 0
        ]
        below = [
            k
            for k in TOP_K_VALUES
            if metrics.p_values[k] < 0.05 and metrics.z_scores[k] < 0
        ]
        if above:
            return "NOMINAL ABOVE K=" + ",".join(str(k) for k in above)
        if below:
            return "NOMINAL BELOW K=" + ",".join(str(k) for k in below)
        return "INCONCLUSIVE"

    def _watchlist_warning_content(
        self,
        report: Optional[BenchmarkReport],
    ) -> Tuple[str, str]:
        disclaimer = "Exploratory only; not a prediction or gambling advice."
        if report is None:
            return (
                "Historical heuristic only — benchmark is currently "
                f"INCONCLUSIVE vs. uniform random. {disclaimer}",
                "inconclusive",
            )
        if not self._has_sufficient_sample(report):
            return (
                "Historical heuristic only — benchmark shows INSUFFICIENT "
                f"DRAWS (no model verdict yet). {disclaimer}",
                "inconclusive",
            )
        direction = self._nominal_direction(report)
        if direction == "above":
            return (
                "Historical heuristic only — benchmark shows NOMINAL ABOVE "
                "CHANCE (uncorrected); exploratory, not a validated "
                f"prediction. {disclaimer}",
                "nominal",
            )
        if direction == "below":
            return (
                "Historical heuristic only — benchmark shows NOMINAL BELOW "
                f"CHANCE (no edge). {disclaimer}",
                "inconclusive",
            )
        return (
            "Historical heuristic only — benchmark is INCONCLUSIVE vs. "
            f"uniform random. {disclaimer}",
            "inconclusive",
        )

    def _update_watchlist_warning(
        self,
        report: Optional[BenchmarkReport],
    ) -> None:
        text, state = self._watchlist_warning_content(report)
        self.watchlist_warning.setText(text)
        self.watchlist_warning.setProperty("state", state)
        self.watchlist_warning.style().unpolish(self.watchlist_warning)
        self.watchlist_warning.style().polish(self.watchlist_warning)

    def _update_watchlist_verdict_badge(
        self,
        report: Optional[BenchmarkReport],
    ) -> None:
        if report is None:
            text = "INCONCLUSIVE — no validated edge"
            state = "inconclusive"
        elif not self._has_sufficient_sample(report):
            text = "INSUFFICIENT DRAWS — no verdict"
            state = "inconclusive"
        else:
            direction = self._nominal_direction(report)
            if direction == "above":
                text = "NOMINAL ABOVE CHANCE (uncorrected)"
                state = "nominal"
            elif direction == "below":
                text = "NOMINAL BELOW CHANCE (no edge)"
                state = "inconclusive"
            else:
                text = "INCONCLUSIVE — no validated edge"
                state = "inconclusive"
        self.watchlist_diag_badge.setText(text)
        self.watchlist_diag_badge.setProperty("state", state)
        self.watchlist_diag_badge.style().unpolish(self.watchlist_diag_badge)
        self.watchlist_diag_badge.style().polish(self.watchlist_diag_badge)

    def _render_watchlist_benchmark_table(self) -> None:
        if not self._runs:
            self.watchlist_benchmark_table.setRowCount(0)
            self._update_watchlist_verdict_badge(None)
            return
        report = self._runs[-1].report
        self._update_watchlist_verdict_badge(report)
        models = list(MODEL_NAMES[1:])
        sort_state = begin_table_update(self.watchlist_benchmark_table)
        self.watchlist_benchmark_table.setRowCount(len(models))
        for row_index, model_name in enumerate(models):
            metrics = report.results[model_name]
            hit_bootstrap = block_bootstrap_hit_summary(
                report,
                model_name,
                k=10,
                block_size=10,
                resamples=200,
                seed=0,
            )
            loss_permutation = block_sign_flip_loss_summary(
                report,
                model_name,
                block_size=10,
                resamples=200,
                seed=0,
            )
            hit_p = hit_bootstrap["p_value"]
            loss_p = loss_permutation["p_value"]
            ranker_label = self.RANKER_LABELS.get(model_name, model_name)
            verdict = self._model_verdict_label(report, model_name)
            cells = (
                (ranker_label, ranker_label.casefold(), False),
                (
                    f"{100 * metrics.hit_rates[10]:.2f}",
                    float(metrics.hit_rates[10]),
                    True,
                ),
                (
                    f"{100 * metrics.hit_rates[50]:.2f}",
                    float(metrics.hit_rates[50]),
                    True,
                ),
                (f"{metrics.log_loss:.4f}", float(metrics.log_loss), True),
                (f"{metrics.brier_score:.4f}", float(metrics.brier_score), True),
                (f"{metrics.mrr:.4f}", float(metrics.mrr), True),
                (
                    "—" if hit_p is None else f"{hit_p:.3f}",
                    -1.0 if hit_p is None else float(hit_p),
                    True,
                ),
                (
                    "—" if loss_p is None else f"{loss_p:.3f}",
                    -1.0 if loss_p is None else float(loss_p),
                    True,
                ),
                (verdict, verdict.casefold(), False),
            )
            for column, (value, sort_value, numeric) in enumerate(cells):
                item = make_item(
                    value,
                    sort_value=sort_value,
                    numeric=numeric,
                )
                self.watchlist_benchmark_table.setItem(
                    row_index,
                    column,
                    item,
                )
        end_table_update(self.watchlist_benchmark_table, sort_state)

    def _reset_watchlist_diagnostics(self) -> None:
        self.watchlist_diag_summary.setText(
            "Run a benchmark/watchlist to compute calibrated probability "
            "mass and entropy."
        )
        self.watchlist_consensus_table.setRowCount(0)
        self.watchlist_benchmark_table.setRowCount(0)
        self._update_watchlist_verdict_badge(None)
        self._update_watchlist_warning(None)

    def _export_table_with_dialog(
        self,
        table: QTableWidget,
        title: str,
        default_name: str,
    ) -> None:
        if table.rowCount() == 0:
            return
        filepath, _ = QFileDialog.getSaveFileName(
            self,
            title,
            default_name,
            "CSV files (*.csv)",
        )
        if not filepath:
            return
        try:
            export_table_csv(table, filepath)
        except Exception as error:
            QMessageBox.critical(
                self,
                "Table export failed",
                str(error),
            )

    def export_consensus_csv(self) -> None:
        self._export_table_with_dialog(
            self.watchlist_consensus_table,
            "Export consensus table",
            "thai_3up_watchlist_consensus.csv",
        )

    def export_benchmark_csv(self) -> None:
        self._export_table_with_dialog(
            self.watchlist_benchmark_table,
            "Export watchlist benchmark table",
            "thai_3up_watchlist_benchmark.csv",
        )

    def _populate_watchlist_table(
        self,
        table: QTableWidget,
        candidates: Tuple[WatchlistCandidate, ...],
    ) -> None:
        probability_column = self.WATCHLIST_COLUMNS.index("Ranker Probability")
        sort_state = begin_table_update(table)
        table.setRowCount(len(candidates))
        rolling_observations = (
            self._watchlist.rolling_observations if self._watchlist else 0
        )
        for row_index, candidate in enumerate(candidates):
            values = self._watchlist_candidate_values(candidate)
            gap_sort = (
                -1
                if candidate.gap_draws is None
                else int(candidate.gap_draws)
            )
            sort_values = (
                candidate.rank,
                int(candidate.code),
                float(candidate.ranker_score),
                float(candidate.ranker_probability),
                gap_sort,
                (
                    candidate.rolling_frequency / rolling_observations
                    if rolling_observations
                    else 0.0
                ),
                candidate.digit_sum,
                candidate.pattern.casefold(),
                candidate.reason.casefold(),
            )
            for column, value in enumerate(values):
                numeric = column in self.WATCHLIST_ROW_RIGHT_COLUMNS
                item = make_item(
                    value,
                    sort_value=sort_values[column],
                    numeric=numeric,
                )
                if column == probability_column:
                    item.setToolTip(
                        "Softmax over all 1,000 codes from the raw ranker "
                        "score. Uncalibrated and not a prediction or "
                        "gambling advice."
                    )
                table.setItem(row_index, column, item)
        end_table_update(table, sort_state, content_columns=(8,))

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
        calibration_line = (
            "Prior-only temperature: "
            + ", ".join(
                f"{label} T="
                f"{self._watchlist.temperatures.get(attribute, 1.0):.2f}"
                for label, attribute, _ in self.WATCHLIST_RANKER_TABS
            )
        )
        lines = [
            self.watchlist_warning.text(),
            "Ranker Probability = softmax over all 1,000 codes; uncalibrated "
            "and not a prediction.",
            calibration_line,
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
            f"{self.watchlist_warning.text()} Ranker Probability is "
            "uncalibrated softmax over all 1,000 codes with prior-only "
            "temperature scaling when available; not a prediction."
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
        self._update_watchlist_warning(report)
        self.export_button.setEnabled(True)
        self.export_audit_button.setEnabled(bool(report.audit_rows))
        self.status_label.setText(
            f"Showing run #{run.run_number} "
            f"(min history {run.params_key[0]}, window {run.params_key[1]})"
        )
        self._render_watchlist_benchmark_table()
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
        sort_state = begin_table_update(self.comparison_table)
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
                cells = (
                    (str(k), k, True),
                    (model_name, model_name, False),
                    (f"{hit:.2f}", float(hit), True),
                    (
                        f"{100 * metrics.best_pos_match_at_k[k]:.2f}",
                        float(metrics.best_pos_match_at_k[k]),
                        True,
                    ),
                    (
                        f"{100 * metrics.best_multiset_match_at_k[k]:.2f}",
                        float(metrics.best_multiset_match_at_k[k]),
                        True,
                    ),
                    (f"{expected:.2f}", float(expected), True),
                    (f"{delta:+.2f}", float(delta), True),
                    (f"{metrics.log_loss:.4f}", float(metrics.log_loss), True),
                    (f"{metrics.brier_score:.4f}", float(metrics.brier_score), True),
                    (f"{metrics.mrr:.4f}", float(metrics.mrr), True),
                    (
                        f"{metrics.z_scores[k]:.3f}",
                        float(metrics.z_scores[k]),
                        True,
                    ),
                    (
                        f"{metrics.p_values[k]:.4f}",
                        float(metrics.p_values[k]),
                        True,
                    ),
                    (status, status.casefold(), False),
                )
                for column, (value, sort_value, numeric) in enumerate(cells):
                    item = make_item(
                        value,
                        sort_value=sort_value,
                        numeric=numeric,
                    )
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
        end_table_update(self.comparison_table, sort_state)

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
        sort_state = begin_table_update(self.audit_table)
        self.audit_table.setRowCount(len(visible))
        for table_row, (audit_index, audit_row) in enumerate(visible):
            cells = (
                (audit_row.draw_date.isoformat(), audit_index, False),
                (audit_row.actual_3up, int(audit_row.actual_3up), True),
                (str(audit_row.heuristic_rank), audit_row.heuristic_rank, True),
                (
                    "Yes" if audit_row.heuristic_hit_k[k] else "No",
                    int(audit_row.heuristic_hit_k[k]),
                    False,
                ),
                (
                    str(audit_row.heuristic_max_pos_match[k]),
                    audit_row.heuristic_max_pos_match[k],
                    True,
                ),
                (
                    str(audit_row.heuristic_max_multiset_match[k]),
                    audit_row.heuristic_max_multiset_match[k],
                    True,
                ),
                (str(audit_row.ml_rank), audit_row.ml_rank, True),
                (
                    "Yes" if audit_row.ml_hit_k[k] else "No",
                    int(audit_row.ml_hit_k[k]),
                    False,
                ),
                (
                    str(audit_row.ml_max_pos_match[k]),
                    audit_row.ml_max_pos_match[k],
                    True,
                ),
                (
                    str(audit_row.ml_max_multiset_match[k]),
                    audit_row.ml_max_multiset_match[k],
                    True,
                ),
                (
                    ", ".join(audit_row.heuristic_top_10),
                    ", ".join(audit_row.heuristic_top_10).casefold(),
                    False,
                ),
                (
                    ", ".join(audit_row.ml_top_10),
                    ", ".join(audit_row.ml_top_10).casefold(),
                    False,
                ),
            )
            for column, (value, sort_value, numeric) in enumerate(cells):
                item = make_item(
                    value,
                    sort_value=sort_value,
                    numeric=numeric,
                    monospace=numeric or column in (10, 11),
                    font_size=8 if column in (10, 11) else 9,
                )
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, audit_index)
                self.audit_table.setItem(table_row, column, item)
        end_table_update(self.audit_table, sort_state)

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
        self._reset_watchlist_diagnostics()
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
