"""Background archive scan, parse, and MySQL import worker."""

from threading import Event
from typing import Optional, Tuple

from PySide6.QtCore import QThread, Signal

from db.repository import LotteryRepository
from services.archive_extractor import extract_archive
from services.ml_benchmark import (
    BenchmarkReport,
    CoverageReport,
    NextDrawWatchlist,
    PeriodDriftRow,
    build_next_draw_watchlist,
    format_report,
    scan_draw_coverage,
    subperiod_drift_check,
    walk_forward_benchmark,
)
from services.ollama_analyst import (
    AnalystResult,
    deterministic_analysis,
    generate_analysis,
)


class ImportWorker(QThread):
    progress = Signal(int, int, str)
    status = Signal(str)
    log_message = Signal(str)
    completed = Signal(int, int)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(
        self,
        source_path: str,
        repository: LotteryRepository,
        source_ref: str = "vicha-w/thai-lotto-archive",
        batch_size: int = 500,
    ) -> None:
        super().__init__()
        self.source_path = source_path
        self.repository = repository
        self.source_ref = source_ref
        self.batch_size = batch_size
        self._cancel_requested = Event()

    def cancel(self) -> None:
        self._cancel_requested.set()

    def run(self) -> None:
        try:
            if self._cancel_requested.is_set():
                self.cancelled.emit()
                return

            self.status.emit("Scanning and parsing archive files…")
            self.log_message.emit(f"Scanning source: {self.source_path}")
            summary = extract_archive(self.source_path, self.source_ref)
            records = summary["records"]
            skipped = summary["skipped_count"]
            self.log_message.emit(
                f"Archive parsed: {summary['parsed_count']} valid, {skipped} skipped."
            )
            for warning in summary["warnings"][:20]:
                self.log_message.emit(f"Warning: {warning}")
            if len(summary["warnings"]) > 20:
                self.log_message.emit(
                    f"Additional warnings omitted: {len(summary['warnings']) - 20}"
                )

            if self._cancel_requested.is_set():
                self.status.emit("Import cancelled before database writes.")
                self.cancelled.emit()
                return

            total = len(records)
            if total == 0:
                self.status.emit("No valid First Prize records found.")
                self.completed.emit(0, skipped)
                return

            self.status.emit(f"Importing {total} 3UP records to MySQL…")
            imported = 0
            for offset in range(0, total, self.batch_size):
                if self._cancel_requested.is_set():
                    self.status.emit("Import cancelled.")
                    self.cancelled.emit()
                    return

                batch = records[offset : offset + self.batch_size]
                inserted_or_updated, batch_skipped = self.repository.upsert_3up_records(
                    batch,
                    batch_size=self.batch_size,
                )
                imported += inserted_or_updated
                skipped += batch_skipped
                current = min(offset + len(batch), total)
                self.progress.emit(current, total, batch[-1]["draw_date"])
                self.log_message.emit(
                    f"Saved {current}/{total} records; skipped {skipped} total."
                )

            self.status.emit(f"Import complete: {imported} inserted or updated.")
            self.completed.emit(imported, skipped)
        except Exception as error:
            self.status.emit("Import failed.")
            self.failed.emit(str(error))


class ConnectionTestWorker(QThread):
    result = Signal(bool, str)

    def __init__(
        self,
        repository: LotteryRepository,
        create_database: bool = False,
        create_table: bool = False,
    ) -> None:
        super().__init__()
        self.repository = repository
        self.create_database = create_database
        self.create_table = create_table

    def run(self) -> None:
        try:
            if self.create_database or self.create_table:
                self.repository.test_connection(
                    create_database=self.create_database,
                    create_table=self.create_table,
                )
            else:
                self.repository.test_connection()
        except Exception as error:
            self.result.emit(False, str(error))
            return
        self.result.emit(True, "MySQL connection verified.")


class BenchmarkWorker(QThread):
    finished = Signal(object, str, object)
    error = Signal(str)
    finished_for_run = Signal(int, object, str, object)
    error_for_run = Signal(int, str)
    watchlist_ready = Signal(int, object)
    analysis_ready = Signal(int, object, object)

    def __init__(
        self,
        repository: Optional[LotteryRepository] = None,
        min_history: int = 100,
        rolling_window: int = 100,
        run_id: int = 0,
    ) -> None:
        super().__init__()
        self.repository = repository or LotteryRepository()
        self.min_history = min_history
        self.rolling_window = rolling_window
        self.run_id = run_id
        self.params_key = (min_history, rolling_window)
        self._cancel_requested = Event()

    def cancel(self) -> None:
        self._cancel_requested.set()

    def run(self) -> None:
        try:
            if self._cancel_requested.is_set():
                return
            rows = self.repository.fetch_benchmark_records()
            if self._cancel_requested.is_set():
                return
            coverage_report: CoverageReport = scan_draw_coverage(rows)
            drift_rows: Tuple[PeriodDriftRow, ...] = subperiod_drift_check(
                rows,
                min_history=self.min_history,
                rolling_window=self.rolling_window,
            )
            if self._cancel_requested.is_set():
                return
            self.analysis_ready.emit(self.run_id, coverage_report, drift_rows)
            watchlist: NextDrawWatchlist = build_next_draw_watchlist(
                rows,
                rolling_window=self.rolling_window,
                top_k=50,
            )
            if self._cancel_requested.is_set():
                return
            self.watchlist_ready.emit(self.run_id, watchlist)
            report = walk_forward_benchmark(
                rows,
                min_history=self.min_history,
                rolling_window=self.rolling_window,
            )
            if self._cancel_requested.is_set():
                return
            formatted_text = format_report(report)
            if self._cancel_requested.is_set():
                return
            self.finished.emit(report, formatted_text, self.params_key)
            self.finished_for_run.emit(
                self.run_id,
                report,
                formatted_text,
                self.params_key,
            )
        except Exception as error:
            if not self._cancel_requested.is_set():
                self.error.emit(str(error))
                self.error_for_run.emit(self.run_id, str(error))


class AnalystWorker(QThread):
    completed = Signal(object)

    def __init__(
        self,
        report: BenchmarkReport,
        model: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: float = 60.0,
    ) -> None:
        super().__init__()
        self.report = report
        self.model = model
        self.base_url = base_url
        self.timeout = timeout

    def run(self) -> None:
        try:
            result = generate_analysis(
                self.report,
                model=self.model,
                base_url=self.base_url,
                timeout=self.timeout,
            )
        except Exception as error:
            result = AnalystResult(
                text=deterministic_analysis(self.report),
                source="fallback",
                warning=f"Analyst error: {error}",
            )
        self.completed.emit(result)
