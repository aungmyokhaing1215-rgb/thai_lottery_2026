"""Idempotent seeder for legacy estimated-date 3UP CSV rows."""

import argparse
from pathlib import Path
from typing import Optional, Sequence

from db.repository import LotteryRepository


DEFAULT_CSV_PATH = Path(__file__).with_name("thai_lottery_3up_1969_2006.csv")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Insert legacy 1969-2006 estimated-date rows with INSERT IGNORE; "
            "existing verified rows are never overwritten."
        )
    )
    parser.add_argument(
        "csv_path",
        nargs="?",
        default=str(DEFAULT_CSV_PATH),
        help="path to the legacy CSV file",
    )
    parser.add_argument("--batch-size", type=int, default=500)
    arguments = parser.parse_args(argv)
    repository = LotteryRepository()
    summary = repository.import_legacy_csv(
        Path(arguments.csv_path),
        batch_size=arguments.batch_size,
    )
    print(
        "legacy import: "
        f"total={summary.total_rows} "
        f"valid={summary.valid_rows} "
        f"inserted={summary.inserted} "
        f"ignored={summary.ignored} "
        f"duplicates={summary.duplicates} "
        f"invalid={summary.invalid} "
        f"skipped={summary.skipped}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
