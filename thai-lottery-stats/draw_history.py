"""Read-only helpers for dated draw history, CSV loading, and target dates."""

from collections.abc import Mapping
from datetime import date, datetime
from pathlib import Path
import csv
import re
from thai_time import THAILAND_TZ

DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class DrawInputError(ValueError):
    """Invalid prediction target, generation time, or supplied history."""


class DrawCacheError(RuntimeError):
    """The existing local CSV cannot be safely read."""


def _generation_time(generated_at):
    if generated_at is None:
        return datetime.now(THAILAND_TZ)
    if not isinstance(generated_at, datetime) or generated_at.utcoffset() is None:
        raise DrawInputError("เวลาสร้างรายงานต้องระบุเขตเวลา")
    return generated_at.astimezone(THAILAND_TZ)


def validate_future_target_date(
    target_date: str, *, generated_at: datetime | None = None
) -> date:
    """Require canonical YYYY-MM-DD strictly after the Thailand generation day."""
    generated = _generation_time(generated_at)
    if not isinstance(target_date, str) or not DATE_PATTERN.fullmatch(target_date):
        raise DrawInputError("วันที่เป้าหมายต้องอยู่ในรูป YYYY-MM-DD")
    try:
        target = date.fromisoformat(target_date)
    except ValueError:
        raise DrawInputError("วันที่เป้าหมายไม่ถูกต้อง") from None
    if target <= generated.date():
        raise DrawInputError("วันที่เป้าหมายต้องอยู่หลังวันปัจจุบันของประเทศไทย")
    return target


CATEGORIES = (
    ("prize1", "รางวัลที่ 1", 6, 5),
    ("front3", "เลขหน้า 3 ตัว", 3, 2),
    ("back3", "เลขท้าย 3 ตัวทางการ", 3, 2),
    ("bottom2", "เลขท้าย 2 ตัว", 2, 1),
    ("prize2", "รางวัลที่ 2", 6, 5),
    ("prize3", "รางวัลที่ 3", 6, 5),
    ("prize4", "รางวัลที่ 4", 6, 5),
)


def history_date(value):
    # Accept the cache's date and timezone-naive ISO midnight spellings only.
    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?:[ T]00:00:00)?", value
    ):
        raise DrawInputError("รูปแบบวันที่ในประวัติไม่ถูกต้อง")
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        raise DrawInputError("วันที่ในประวัติไม่ถูกต้อง") from None


def history_window(history, target, generation_day, *, max_draws=None):
    if isinstance(history, (str, bytes, Mapping)):
        raise DrawInputError("ประวัติต้องเป็นรายการข้อมูลงวด")
    try:
        rows = iter(history)
    except TypeError:
        raise DrawInputError("ประวัติต้องเป็นรายการข้อมูลงวด") from None
    dated, seen = [], set()
    for row in rows:
        if not isinstance(row, Mapping):
            raise DrawInputError("รายการประวัติไม่ถูกต้อง")
        draw_date = history_date(row.get("date"))
        if draw_date in seen:
            raise DrawInputError("ประวัติมีวันที่งวดซ้ำ")
        if draw_date > generation_day:
            raise DrawInputError("ประวัติมีวันที่ในอนาคต")
        seen.add(draw_date)
        if draw_date < target:
            dated.append((draw_date, dict(row)))
    ordered = sorted(dated, key=lambda item: item[0], reverse=True)
    return ordered if max_draws is None else ordered[:max_draws]


def category_values(row, key, digits):
    if key in ("prize1", "bottom2"):
        values = [row.get(key)]
    elif key in ("front3", "back3"):
        values = [row.get(f"{key}_{i}") for i in range(1, 3)]
    elif key in ("prize2", "prize3"):
        slots = 5 if key == "prize2" else 10
        values = [row.get(f"{key}_{i}") for i in range(1, slots + 1)]
    else:  # prize4 is a whitespace-separated complete fifty-result list.
        field = row.get("prize4")
        if not isinstance(field, str):
            return None
        values = field.split()
        if len(values) != 50:
            return None
    if not all(isinstance(value, str) and re.fullmatch(rf"[0-9]{{{digits}}}", value)
               for value in values):
        return None
    if key in ("prize2", "prize3", "prize4") and len(set(values)) != len(values):
        return None
    return tuple(values)


def load_existing_history(cache_path: Path | str | None = None) -> list[dict]:
    """Read strings from the existing CSV only; never fetch, create, or repair it."""
    try:
        path = (Path(cache_path) if cache_path is not None
                else Path(__file__).with_name("lottery_cache.csv"))
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            header = next(reader, None)
            if (not header or "date" not in header or len(header) != len(set(header))
                    or any(not name or name != name.strip() or "\x00" in name for name in header)):
                raise DrawCacheError("โครงสร้างหัวตารางข้อมูลไม่ถูกต้อง")
            rows = []
            for values in reader:
                if len(values) != len(header) or any("\x00" in value for value in values):
                    raise DrawCacheError("โครงสร้างแถวข้อมูลไม่ถูกต้อง")
                rows.append(dict(zip(header, values)))
            return rows
    except (OSError, UnicodeError, csv.Error, TypeError, ValueError):
        # No path contents or OS error text is exposed by the API/CLI.
        raise DrawCacheError("ไม่สามารถอ่านไฟล์ข้อมูลเดิมได้ หรือไฟล์ CSV ไม่ถูกต้อง") from None
