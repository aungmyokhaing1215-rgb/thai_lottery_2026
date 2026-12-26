"""Parameterized MySQL repository for imported Thai lottery results."""

import csv
import json
import logging
import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Tuple, Union

import mysql.connector
from mysql.connector import MySQLConnection

from config import get_db_config


DEFAULT_SOURCE_REF = "vicha-w/thai-lotto-archive"
LEGACY_SOURCE_REF = "calendar_1969_2006_estimated_date"
LEGACY_MAX_DRAW_DATE = date(2006, 12, 16)
DATABASE_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_]+$")
Record = Dict[str, object]
LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class LegacyImportSummary:
    total_rows: int
    valid_rows: int
    inserted: int
    ignored: int
    duplicates: int
    invalid: int

    @property
    def skipped(self) -> int:
        return self.ignored + self.duplicates + self.invalid

    def as_dict(self) -> Dict[str, int]:
        return {
            "total_rows": self.total_rows,
            "valid_rows": self.valid_rows,
            "inserted": self.inserted,
            "ignored": self.ignored,
            "duplicates": self.duplicates,
            "invalid": self.invalid,
            "skipped": self.skipped,
        }


class LotteryRepository:
    """Opens a fresh connection per operation for simple reconnect safety."""

    def __init__(self, connection_config: Optional[Dict[str, object]] = None) -> None:
        self._connection_config = connection_config or get_db_config()

    def _connect(self, include_database: bool = True) -> MySQLConnection:
        config = dict(self._connection_config)
        if not include_database:
            config.pop("database", None)
        return mysql.connector.connect(**config)

    @property
    def _database_name(self) -> str:
        database = self._connection_config.get("database")
        if not isinstance(database, str) or not DATABASE_NAME_PATTERN.fullmatch(database):
            raise ValueError(
                "MYSQL_DATABASE must contain only ASCII letters, digits, or underscores "
                "when automatic database creation is enabled."
            )
        return database

    def test_connection(
        self,
        create_database: bool = False,
        create_table: bool = False,
    ) -> bool:
        """Verify connectivity and optionally create the configured database/table."""
        if create_database:
            connection = self._connect(include_database=False)
            cursor = None
            try:
                cursor = connection.cursor()
                cursor.execute(
                    f"CREATE DATABASE IF NOT EXISTS `{self._database_name}` "
                    "CHARACTER SET utf8mb4"
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            finally:
                if cursor is not None:
                    cursor.close()
                connection.close()

        connection = self._connect()
        cursor = None
        try:
            cursor = connection.cursor()
            cursor.execute("SELECT 1")
            cursor.fetchone()
        finally:
            if cursor is not None:
                cursor.close()
            connection.close()

        if create_table:
            self.initialize_schema()
        return True

    def initialize_schema(self) -> None:
        schema_path = Path(__file__).with_name("schema.sql")
        statements = [
            statement.strip()
            for statement in schema_path.read_text(encoding="utf-8").split(";")
            if statement.strip()
        ]
        connection = self._connect()
        cursor = None
        try:
            cursor = connection.cursor()
            for statement in statements:
                cursor.execute(statement)
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            if cursor is not None:
                cursor.close()
            connection.close()

    @staticmethod
    def _validated_record(
        record: Mapping[str, object],
    ) -> Optional[Tuple[str, str, str, str]]:
        try:
            raw_date = record["draw_date"]
            if isinstance(raw_date, datetime):
                draw_date = raw_date.date().isoformat()
            elif isinstance(raw_date, date):
                draw_date = raw_date.isoformat()
            else:
                draw_date = str(raw_date)
                parsed_date = datetime.strptime(draw_date, "%Y-%m-%d").date()
                if parsed_date.isoformat() != draw_date:
                    return None

            first_prize = str(record["first_prize_6d"])
            prize_3up = str(record["prize_3up"])
            source_ref = str(record.get("source_ref", DEFAULT_SOURCE_REF))
        except (KeyError, TypeError, ValueError):
            return None

        if not re.fullmatch(r"[0-9]{6}", first_prize):
            return None
        if not re.fullmatch(r"[0-9]{3}", prize_3up):
            return None
        if first_prize[-3:] != prize_3up or len(source_ref) > 120:
            return None
        return draw_date, first_prize, prize_3up, source_ref

    @staticmethod
    def _validated_legacy_record(
        record: Mapping[str, object],
    ) -> Optional[Tuple[str, str, str, str]]:
        try:
            raw_date = record["draw_date"]
            if isinstance(raw_date, datetime):
                parsed_date = raw_date.date()
            elif isinstance(raw_date, date):
                parsed_date = raw_date
            else:
                date_text = str(raw_date).strip()
                parsed_date = datetime.strptime(date_text, "%Y-%m-%d").date()
                if parsed_date.isoformat() != date_text:
                    return None
            if parsed_date > LEGACY_MAX_DRAW_DATE:
                return None
            raw_source_ref = record["source_ref"]
            if raw_source_ref is None:
                return None
            first_prize = str(record["first_prize_6d"]).strip()
            prize_3up = str(record["prize_3up"]).strip()
            source_ref = str(raw_source_ref).strip()
        except (KeyError, TypeError, ValueError):
            return None

        if not re.fullmatch(r"[0-9]{6}", first_prize):
            return None
        if not re.fullmatch(r"[0-9]{3}", prize_3up):
            return None
        if first_prize[-3:] != prize_3up:
            return None
        if not source_ref or len(source_ref) > 120:
            return None
        return parsed_date.isoformat(), first_prize, prize_3up, source_ref

    def import_legacy_csv(
        self,
        csv_path: Union[str, Path],
        batch_size: int = 500,
    ) -> LegacyImportSummary:
        """Insert legacy rows with INSERT IGNORE; existing rows are never updated."""
        if (
            isinstance(batch_size, bool)
            or not isinstance(batch_size, int)
            or batch_size < 1
        ):
            raise ValueError("batch_size must be a positive integer.")
        path = Path(csv_path)
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            fieldnames = set(reader.fieldnames or ())
            required = {"draw_date", "first_prize_6d", "prize_3up", "source_ref"}
            if not required.issubset(fieldnames):
                raise ValueError(
                    "CSV must contain draw_date, first_prize_6d, prize_3up, source_ref."
                )
            total_rows = 0
            invalid = 0
            duplicates = 0
            seen_dates = set()
            values: List[Tuple[str, str, str, str]] = []
            for record in reader:
                total_rows += 1
                validated = self._validated_legacy_record(record)
                if validated is None:
                    invalid += 1
                    continue
                if validated[0] in seen_dates:
                    duplicates += 1
                    continue
                seen_dates.add(validated[0])
                values.append(validated)

        inserted = 0
        if values:
            statement = """
                INSERT IGNORE INTO thai_lottery_3up
                    (draw_date, first_prize_6d, prize_3up, source_ref)
                VALUES (%s, %s, %s, %s)
            """
            connection = self._connect()
            cursor = None
            try:
                cursor = connection.cursor()
                for offset in range(0, len(values), batch_size):
                    cursor.executemany(
                        statement,
                        values[offset : offset + batch_size],
                    )
                    if isinstance(cursor.rowcount, int) and cursor.rowcount >= 0:
                        inserted += cursor.rowcount
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            finally:
                if cursor is not None:
                    cursor.close()
                connection.close()
        inserted = min(inserted, len(values))
        ignored = len(values) - inserted
        summary = LegacyImportSummary(
            total_rows=total_rows,
            valid_rows=len(values),
            inserted=inserted,
            ignored=ignored,
            duplicates=duplicates,
            invalid=invalid,
        )
        LOGGER.info("Legacy CSV import summary: %s", summary.as_dict())
        return summary

    def upsert_3up_records(
        self,
        records: Iterable[Mapping[str, object]],
        batch_size: int = 500,
    ) -> Tuple[int, int]:
        """Upsert valid records by draw_date and count malformed/duplicate inputs as skipped."""
        if (
            isinstance(batch_size, bool)
            or not isinstance(batch_size, int)
            or batch_size < 1
        ):
            raise ValueError("batch_size must be a positive integer.")

        values: List[Tuple[str, str, str, str]] = []
        seen_dates = set()
        skipped = 0
        for record in records:
            validated = self._validated_record(record)
            if validated is None or validated[0] in seen_dates:
                skipped += 1
                continue
            seen_dates.add(validated[0])
            values.append(validated)

        if not values:
            return 0, skipped

        statement = """
            INSERT INTO thai_lottery_3up
                (draw_date, first_prize_6d, prize_3up, source_ref)
            VALUES (%s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                first_prize_6d = VALUES(first_prize_6d),
                prize_3up = VALUES(prize_3up),
                source_ref = VALUES(source_ref)
        """
        connection = self._connect()
        cursor = None
        try:
            cursor = connection.cursor()
            for offset in range(0, len(values), batch_size):
                cursor.executemany(statement, values[offset : offset + batch_size])
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            if cursor is not None:
                cursor.close()
            connection.close()
        return len(values), skipped

    def fetch_records(
        self,
        year: Optional[int] = None,
        search_3up: Optional[str] = None,
        limit: int = 1000,
        offset: int = 0,
        source_ref: Optional[str] = None,
    ) -> List[Record]:
        """Fetch matching records, newest first, with parameterized filters and paging."""
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ValueError("limit must be a positive integer.")
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            raise ValueError("offset must be a non-negative integer.")

        conditions = []
        parameters: List[object] = []
        if year is not None:
            if isinstance(year, bool) or not isinstance(year, int) or year < 1 or year > 9998:
                raise ValueError("year must be an integer between 1 and 9998.")
            conditions.append("draw_date >= %s AND draw_date < %s")
            parameters.extend((f"{year:04d}-01-01", f"{year + 1:04d}-01-01"))
        if search_3up:
            search_text = str(search_3up).strip()
            if search_text:
                conditions.append("prize_3up LIKE %s")
                parameters.append(f"%{search_text}%")
        if source_ref is not None:
            conditions.append("source_ref = %s")
            parameters.append(source_ref)

        query = """
            SELECT draw_date, first_prize_6d, prize_3up, source_ref
            FROM thai_lottery_3up
        """
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY draw_date DESC LIMIT %s OFFSET %s"
        parameters.extend((limit, offset))

        connection = self._connect()
        cursor = None
        try:
            cursor = connection.cursor(dictionary=True)
            cursor.execute(query, tuple(parameters))
            return cursor.fetchall()
        finally:
            if cursor is not None:
                cursor.close()
            connection.close()

    def fetch_benchmark_records(
        self,
        source_ref: Optional[str] = None,
    ) -> List[Record]:
        """Fetch chronological 3UP records from all stored sources by default.

        Pass source_ref to filter to a specific source (for example the
        verified archive source or the legacy estimated-date source).
        """
        query = (
            "SELECT draw_date, prize_3up, source_ref "
            "FROM thai_lottery_3up"
        )
        parameters: Tuple[object, ...] = ()
        if source_ref is not None:
            query += " WHERE source_ref = %s"
            parameters = (source_ref,)
        query += " ORDER BY draw_date ASC"
        connection = self._connect()
        cursor = None
        try:
            cursor = connection.cursor(dictionary=True)
            cursor.execute(query, parameters)
            return cursor.fetchall()
        finally:
            if cursor is not None:
                cursor.close()
            connection.close()

    def fetch_3up_frequency(self) -> Dict[str, List[Record]]:
        """Return the ten most and least frequent 3UP values with their counts."""
        connection = self._connect()
        cursor = None
        try:
            cursor = connection.cursor(dictionary=True)
            cursor.execute(
                """
                SELECT prize_3up, COUNT(*) AS frequency
                FROM thai_lottery_3up
                GROUP BY prize_3up
                ORDER BY frequency DESC, prize_3up ASC
                LIMIT %s
                """,
                (10,),
            )
            top = cursor.fetchall()
            cursor.execute(
                """
                SELECT prize_3up, COUNT(*) AS frequency
                FROM thai_lottery_3up
                GROUP BY prize_3up
                ORDER BY frequency ASC, prize_3up ASC
                LIMIT %s
                """,
                (10,),
            )
            bottom = cursor.fetchall()
            return {"top": top, "bottom": bottom}
        finally:
            if cursor is not None:
                cursor.close()
            connection.close()

    def _export_records(self) -> List[Record]:
        connection = self._connect()
        cursor = None
        try:
            cursor = connection.cursor(dictionary=True)
            cursor.execute(
                """
                SELECT draw_date, first_prize_6d, prize_3up
                FROM thai_lottery_3up
                ORDER BY draw_date
                """
            )
            return cursor.fetchall()
        finally:
            if cursor is not None:
                cursor.close()
            connection.close()

    @staticmethod
    def _export_value(value: object) -> object:
        return value.isoformat() if isinstance(value, (date, datetime)) else value

    def export_3up_csv(self, filepath: Union[str, Path]) -> int:
        """Export all records to CSV with only the three requested data columns."""
        rows = self._export_records()
        with Path(filepath).open("w", encoding="utf-8-sig", newline="") as output:
            writer = csv.DictWriter(
                output,
                fieldnames=["draw_date", "first_prize_6d", "prize_3up"],
            )
            writer.writeheader()
            for row in rows:
                writer.writerow(
                    {key: self._export_value(row[key]) for key in writer.fieldnames}
                )
        return len(rows)

    def export_3up_json(self, filepath: Union[str, Path]) -> int:
        """Export all records to JSON with only the three requested data fields."""
        rows = self._export_records()
        export_rows = [
            {
                key: self._export_value(row[key])
                for key in ("draw_date", "first_prize_6d", "prize_3up")
            }
            for row in rows
        ]
        with Path(filepath).open("w", encoding="utf-8") as output:
            json.dump(export_rows, output, ensure_ascii=False, indent=2)
            output.write("\n")
        return len(rows)

    def upsert(self, row: Dict[str, str]) -> None:
        self.upsert_3up_records([row])

    def upsert_many(self, rows: Iterable[Mapping[str, object]]) -> int:
        inserted_or_updated, _ = self.upsert_3up_records(rows)
        return inserted_or_updated

    def query(
        self, limit: int = 500, search: str = ""
    ) -> List[Tuple[object, ...]]:
        rows = self.fetch_records(search_3up=search or None, limit=limit)
        return [
            (
                row["draw_date"],
                row["first_prize_6d"],
                row["prize_3up"],
                row["source_ref"],
            )
            for row in rows
        ]

    def stats(self) -> Dict[str, object]:
        connection = self._connect()
        cursor = None
        try:
            cursor = connection.cursor()
            cursor.execute(
                """
                SELECT COUNT(*), COUNT(DISTINCT YEAR(draw_date)),
                       MAX(draw_date), COUNT(DISTINCT prize_3up)
                FROM thai_lottery_3up
                """
            )
            count, distinct_years, latest, unique_3up = cursor.fetchone()
            cursor.execute(
                """
                SELECT prize_3up FROM thai_lottery_3up
                ORDER BY draw_date DESC LIMIT %s
                """,
                (1,),
            )
            latest_row = cursor.fetchone()
            return {
                "records": count or 0,
                "distinct_years": distinct_years or 0,
                "latest_draw": latest,
                "latest_3up": latest_row[0] if latest_row else None,
                "unique_3up": unique_3up or 0,
            }
        finally:
            if cursor is not None:
                cursor.close()
            connection.close()

    def fetch_available_years(self) -> List[int]:
        """Return draw years in descending order for the year filter."""
        connection = self._connect()
        cursor = None
        try:
            cursor = connection.cursor()
            cursor.execute(
                """
                SELECT DISTINCT YEAR(draw_date) AS draw_year
                FROM thai_lottery_3up
                ORDER BY draw_year DESC
                """
            )
            return [int(row[0]) for row in cursor.fetchall()]
        finally:
            if cursor is not None:
                cursor.close()
            connection.close()

    def export_rows(self) -> List[Tuple[object, ...]]:
        """Return all records including source_ref for the existing UI CSV export."""
        connection = self._connect()
        cursor = None
        try:
            cursor = connection.cursor()
            cursor.execute(
                """
                SELECT draw_date, first_prize_6d, prize_3up, source_ref
                FROM thai_lottery_3up ORDER BY draw_date
                """
            )
            return cursor.fetchall()
        finally:
            if cursor is not None:
                cursor.close()
            connection.close()
