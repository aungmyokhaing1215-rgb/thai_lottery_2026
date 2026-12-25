"""Extract dated First Prize numbers from local Thai lottery archive files."""

import csv
import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Dict, Iterator, List, Optional, TypedDict, Union


DEFAULT_SOURCE_REF = "vicha-w/thai-lotto-archive"
SUPPORTED_SUFFIXES = {".csv", ".json", ".jsonl", ".txt"}

DATE_KEYS = {
    "date",
    "drawdate",
    "draw_date",
    "lotterydate",
    "lottery_date",
    "วันที่",
    "งวดวันที่",
    "วันออกรางวัล",
}
FIRST_PRIZE_KEYS = {
    "first",
    "first_prize",
    "firstprize",
    "first_prize_6d",
    "firstprize6d",
    "prize1",
    "prize_1",
    "รางวัลที่1",
    "รางวัลที่หนึ่ง",
}
THAI_MONTHS = {
    "มกราคม": 1,
    "ม.ค.": 1,
    "กุมภาพันธ์": 2,
    "ก.พ.": 2,
    "มีนาคม": 3,
    "มี.ค.": 3,
    "เมษายน": 4,
    "เม.ย.": 4,
    "พฤษภาคม": 5,
    "พ.ค.": 5,
    "มิถุนายน": 6,
    "มิ.ย.": 6,
    "กรกฎาคม": 7,
    "ก.ค.": 7,
    "สิงหาคม": 8,
    "ส.ค.": 8,
    "กันยายน": 9,
    "ก.ย.": 9,
    "ตุลาคม": 10,
    "ต.ค.": 10,
    "พฤศจิกายน": 11,
    "พ.ย.": 11,
    "ธันวาคม": 12,
    "ธ.ค.": 12,
}


class LotteryRecord(TypedDict):
    draw_date: str
    first_prize_6d: str
    prize_3up: str
    source_ref: str


class ArchiveSummary(TypedDict):
    parsed_count: int
    skipped_count: int
    warnings: List[str]
    records: List[LotteryRecord]


def _normalized_key(value: object) -> str:
    return re.sub(r"[\s\-./]+", "_", str(value).strip().lower())


def _find_value(record: Dict[str, object], keys: set) -> Optional[object]:
    normalized = {_normalized_key(key): value for key, value in record.items()}
    for key in keys:
        if key in normalized and normalized[key] not in (None, ""):
            return normalized[key]
    return None


def _convert_year(year: int) -> int:
    return year - 543 if year > 2400 else year


def normalize_draw_date(value: object) -> Optional[str]:
    """Return a valid YYYY-MM-DD date, converting Buddhist Era years to CE."""
    if isinstance(value, datetime):
        parsed = value.date()
        try:
            return date(
                _convert_year(parsed.year), parsed.month, parsed.day
            ).isoformat()
        except ValueError:
            return None
    if isinstance(value, date):
        try:
            return date(
                _convert_year(value.year), value.month, value.day
            ).isoformat()
        except ValueError:
            return None

    text = str(value).strip()
    if not text:
        return None
    text = re.sub(r"^(?:พ\.?\s*ศ\.?|BE)\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*(?:พ\.?\s*ศ\.?|BE)$", "", text, flags=re.IGNORECASE)

    iso_match = re.fullmatch(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", text)
    if iso_match:
        year, month, day = map(int, iso_match.groups())
        try:
            return date(_convert_year(year), month, day).isoformat()
        except ValueError:
            return None

    compact_iso_match = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", text)
    if compact_iso_match:
        year, month, day = map(int, compact_iso_match.groups())
        try:
            return date(_convert_year(year), month, day).isoformat()
        except ValueError:
            return None

    dmy_match = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", text)
    if dmy_match:
        day, month, year = map(int, dmy_match.groups())
        try:
            return date(_convert_year(year), month, day).isoformat()
        except ValueError:
            return None

    thai_match = re.fullmatch(r"(\d{1,2})\s+([ก-๙.]+)\s+(\d{4})", text)
    if thai_match:
        day = int(thai_match.group(1))
        month = THAI_MONTHS.get(thai_match.group(2))
        year = _convert_year(int(thai_match.group(3)))
        if month is not None:
            try:
                return date(year, month, day).isoformat()
            except ValueError:
                return None
    return None


def normalize_first_prize(value: object) -> Optional[str]:
    """Validate a one-to-six digit First Prize value and retain zero padding."""
    if isinstance(value, bool) or value is None:
        return None
    text = str(value).strip()
    if not re.fullmatch(r"[0-9]{1,6}", text):
        return None
    return text.zfill(6)


def parse_first_prize_record(
    record: Dict[str, object],
    source_ref: str = DEFAULT_SOURCE_REF,
    fallback_date: Optional[object] = None,
) -> Optional[LotteryRecord]:
    """Parse one row containing a date and a First Prize value; other prizes are ignored."""
    raw_date = _find_value(record, DATE_KEYS)
    if raw_date is None:
        raw_date = fallback_date
    raw_prize = _find_value(record, FIRST_PRIZE_KEYS)
    draw_date = normalize_draw_date(raw_date) if raw_date is not None else None
    first_prize = normalize_first_prize(raw_prize)
    if draw_date is None or first_prize is None:
        return None
    return {
        "draw_date": draw_date,
        "first_prize_6d": first_prize,
        "prize_3up": first_prize[-3:],
        "source_ref": source_ref[:120],
    }


def _records_from_json(
    value: object,
    inherited_record: Optional[Dict[str, object]] = None,
) -> Iterator[Dict[str, object]]:
    if isinstance(value, dict):
        record = dict(inherited_record or {})
        record.update(value)
        if _find_value(record, FIRST_PRIZE_KEYS) is not None:
            yield record
        else:
            for nested in value.values():
                yield from _records_from_json(nested, record)
    elif isinstance(value, list):
        for item in value:
            yield from _records_from_json(item, inherited_record)


def _iter_file_records(path: Path) -> Iterator[Dict[str, object]]:
    suffix = path.suffix.lower()
    if suffix == ".json":
        with path.open("r", encoding="utf-8-sig") as stream:
            yield from _records_from_json(json.load(stream))
        return

    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as stream:
        if suffix == ".csv":
            yield from csv.DictReader(stream)
            return
        if suffix == ".jsonl":
            for line in stream:
                if line.strip():
                    try:
                        yield from _records_from_json(json.loads(line))
                    except json.JSONDecodeError:
                        yield {}
            return

        filename_date = normalize_draw_date(path.stem)
        for line in stream:
            # The upstream archive labels its single winning number as FIRST.
            first_match = re.match(r"^\s*FIRST\s+(\S+)", line, re.IGNORECASE)
            if first_match:
                yield {
                    "date": filename_date,
                    "first_prize": first_match.group(1),
                }


def _discover_files(source: Union[str, Path]) -> List[Path]:
    root = Path(source).expanduser()
    if not root.exists():
        raise FileNotFoundError(f"Archive path does not exist: {root}")
    if root.is_file():
        return [root] if root.suffix.lower() in SUPPORTED_SUFFIXES else []
    return sorted(
        path
        for path in root.rglob("*")
        if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES
    )


def extract_archive(
    source: Union[str, Path],
    source_ref: str = DEFAULT_SOURCE_REF,
) -> ArchiveSummary:
    """Parse all supported files, skipping malformed rows and duplicate draw dates."""
    summary: ArchiveSummary = {
        "parsed_count": 0,
        "skipped_count": 0,
        "warnings": [],
        "records": [],
    }
    seen_dates = set()

    for path in _discover_files(source):
        try:
            for row_number, row in enumerate(_iter_file_records(path), start=1):
                record = parse_first_prize_record(row, source_ref)
                if record is None:
                    summary["skipped_count"] += 1
                    summary["warnings"].append(
                        f"{path}:{row_number}: skipped malformed date or First Prize"
                    )
                    continue
                draw_date = record["draw_date"]
                if draw_date in seen_dates:
                    summary["skipped_count"] += 1
                    summary["warnings"].append(
                        f"{path}:{row_number}: skipped duplicate draw date {draw_date}"
                    )
                    continue
                seen_dates.add(draw_date)
                summary["records"].append(record)
                summary["parsed_count"] += 1
        except (OSError, UnicodeError, csv.Error, json.JSONDecodeError) as error:
            summary["skipped_count"] += 1
            summary["warnings"].append(f"{path}: could not parse file: {error}")

    summary["records"].sort(key=lambda record: record["draw_date"])
    return summary
