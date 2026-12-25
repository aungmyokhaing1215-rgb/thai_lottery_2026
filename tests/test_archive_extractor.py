import csv
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from services.archive_extractor import (
    extract_archive,
    normalize_draw_date,
    normalize_first_prize,
    parse_first_prize_record,
)


class ArchiveExtractorTests(unittest.TestCase):
    def test_normalizes_iso_thai_and_buddhist_era_dates(self):
        self.assertEqual(normalize_draw_date("2024-01-16"), "2024-01-16")
        self.assertEqual(normalize_draw_date("16/01/2567"), "2024-01-16")
        self.assertEqual(normalize_draw_date("16 มกราคม 2567"), "2024-01-16")
        self.assertEqual(normalize_draw_date("BE 2567-01-16"), "2024-01-16")
        self.assertEqual(normalize_draw_date("25670116"), "2024-01-16")
        self.assertEqual(normalize_draw_date(date(2567, 1, 16)), "2024-01-16")
        self.assertIsNone(normalize_draw_date("31/02/2567"))

    def test_first_prize_is_strictly_validated_and_zero_padded(self):
        self.assertEqual(normalize_first_prize("41"), "000041")
        self.assertIsNone(normalize_first_prize("THREE_LAST 041"))
        self.assertIsNone(normalize_first_prize("1234567"))
        self.assertEqual(
            parse_first_prize_record(
                {
                    "date": "2024-01-16",
                    "FIRST": "000203",
                    "THREE_LAST": "041",
                }
            ),
            {
                "draw_date": "2024-01-16",
                "first_prize_6d": "000203",
                "prize_3up": "203",
                "source_ref": "vicha-w/thai-lotto-archive",
            },
        )
        self.assertEqual(
            parse_first_prize_record({"date": "2024-01-16", "THREE_LAST": "041"}),
            None,
        )

    def test_recursively_discovers_files_and_skips_malformed_and_duplicate_rows(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            nested = root / "nested"
            nested.mkdir()
            with (root / "draws.csv").open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=["draw_date", "first_prize"])
                writer.writeheader()
                writer.writerow({"draw_date": "2024-01-16", "first_prize": "7"})
                writer.writerow({"draw_date": "bad-date", "first_prize": "123456"})
            (nested / "draw.json").write_text(
                json.dumps(
                    [
                        {"date": "16/01/2567", "FIRST": "000041"},
                        {"date": "2024-02-01", "FIRST": "123456"},
                    ]
                ),
                encoding="utf-8",
            )

            summary = extract_archive(root)

        self.assertEqual(summary["parsed_count"], 2)
        self.assertEqual(summary["skipped_count"], 2)
        self.assertEqual(len(summary["warnings"]), 2)
        self.assertEqual(
            summary["records"],
            [
                {
                    "draw_date": "2024-01-16",
                    "first_prize_6d": "000007",
                    "prize_3up": "007",
                    "source_ref": "vicha-w/thai-lotto-archive",
                },
                {
                    "draw_date": "2024-02-01",
                    "first_prize_6d": "123456",
                    "prize_3up": "456",
                    "source_ref": "vicha-w/thai-lotto-archive",
                },
            ],
        )

    def test_reads_archive_first_line_and_uses_filename_date(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            archive_file = Path(temporary_directory) / "2007-01-16.txt"
            archive_file.write_text(
                "https://example.test/draw\n"
                "THREE 123 456 789 012\n"
                "FIRST 000007\n"
                "TWO 11\n",
                encoding="utf-8",
            )

            summary = extract_archive(temporary_directory)

        self.assertEqual(summary["parsed_count"], 1)
        self.assertEqual(summary["skipped_count"], 0)
        self.assertEqual(summary["records"][0]["prize_3up"], "007")

    def test_bad_jsonl_row_does_not_hide_following_records(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "draws.jsonl"
            path.write_text(
                '{"date":"2024-01-16","FIRST":"000041"}\n'
                '{"malformed":\n'
                '{"date":"2024-02-01","FIRST":"000203"}\n',
                encoding="utf-8",
            )

            summary = extract_archive(temporary_directory)

        self.assertEqual(summary["parsed_count"], 2)
        self.assertEqual(summary["skipped_count"], 1)
        self.assertEqual(len(summary["warnings"]), 1)
        self.assertEqual(
            [record["prize_3up"] for record in summary["records"]],
            ["041", "203"],
        )

    def test_nested_json_inherits_draw_date_and_uses_only_first_prize(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "draws.json"
            path.write_text(
                json.dumps(
                    {
                        "draw_date": "2024-01-16",
                        "prizes": {"FIRST": "000203", "THREE_LAST": "041"},
                    }
                ),
                encoding="utf-8",
            )

            summary = extract_archive(temporary_directory)

        self.assertEqual(summary["parsed_count"], 1)
        self.assertEqual(summary["records"][0]["prize_3up"], "203")


if __name__ == "__main__":
    unittest.main()
