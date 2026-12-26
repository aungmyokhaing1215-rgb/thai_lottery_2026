"""Synthetic offline tests for god_v9_causal."""
import csv
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

if __package__:
    from .god_v8_equipment import load_rows
    from .god_v9_causal import InsufficientGroups, analyze, parse_outcomes
else:
    from god_v8_equipment import load_rows
    from god_v9_causal import InsufficientGroups, analyze, parse_outcomes

FIELDS = [
    "machine_id", "ball_set_id", "draw_date", "source_url", "announced_at",
    "draw_at", "maintenance", "temperature", "humidity",
]


def _write_dataset(directory, *, per=8, zero_exposed=6, zero_control=2,
                   include_controls=True, merged=False, announced_after=False):
    equipment_rows, outcome_rows = [], []
    index = 0
    for ball_set, temperature in (("A", "10"), ("B", "35")):
        arms = [("yes", zero_exposed)]
        if include_controls:
            arms.append(("no", zero_control))
        for maintenance, zeros in arms:
            for offset in range(per):
                day = date(2026, 1, 1) + timedelta(days=index)
                index += 1
                drew = f"{day.isoformat()}T12:00:00+07:00"
                announced = f"{day.isoformat()}T08:00:00+07:00"
                if announced_after:
                    announced = f"{day.isoformat()}T13:00:00+07:00"
                prize = ("0" if offset < zeros else str(1 + offset % 9)) + "12345"
                equipment_rows.append([
                    "M1", ball_set, day.isoformat(), f"https://example.test/{index}",
                    announced, drew, maintenance, temperature, "50",
                ])
                outcome_rows.append([day.isoformat(), prize])
    eq_path = Path(directory) / ("equipment_merged.csv" if merged else "equipment.csv")
    out_path = Path(directory) / "outcomes.csv"
    with eq_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(FIELDS + (["prize1"] if merged else []))
        for row in equipment_rows:
            writer.writerow(row + (["012345"] if merged else []))
    with out_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["date", "prize1"])
        writer.writerows(outcome_rows)
    return eq_path, out_path


class GodV9CausalTest(unittest.TestCase):
    def test_association_is_stratified_deterministic_and_observational(self):
        with tempfile.TemporaryDirectory() as tmp:
            eq_path, out_path = _write_dataset(tmp)
            rows = load_rows(eq_path)
            first = analyze(rows, parse_outcomes(out_path), min_group=5, permutations=499, seed=7)
            second = analyze(rows, out_path, min_group=5, permutations=499, seed=7)
            self.assertEqual(first, second)
            self.assertFalse(first["causal_claim"])
            self.assertTrue(first["observational"])
            self.assertEqual(first["strata"]["used"], 2)
            self.assertEqual(first["matched"], 32)
            self.assertGreater(
                first["association"]["risk_difference_exposed_minus_unexposed"], 0.0
            )
            self.assertGreater(
                first["association"]["risk_ratio_exposed_vs_unexposed"], 1.0
            )
            pvalue = first["association"]["permutation_pvalue"]
            self.assertTrue(0.0 <= pvalue <= 1.0)
            self.assertIn("no causal claim", first["note"])

    def test_guard_rejects_merged_or_post_draw_or_extra_outcome_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            merged_eq, _ = _write_dataset(tmp, merged=True)
            with self.assertRaises(ValueError):
                load_rows(merged_eq)
        with tempfile.TemporaryDirectory() as tmp:
            eq_path, _ = _write_dataset(tmp, announced_after=True)
            with self.assertRaises(ValueError):
                load_rows(eq_path)
        with tempfile.TemporaryDirectory() as tmp:
            eq_path, out_path = _write_dataset(tmp)
            bad_out = Path(tmp) / "bad_outcomes.csv"
            with bad_out.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(["date", "prize1", "machine_id"])
                writer.writerow(["2026-01-01", "012345", "M1"])
            with self.assertRaises(ValueError):
                parse_outcomes(bad_out)
            rows = load_rows(eq_path)
            rows[0]["prize1"] = "012345"
            with self.assertRaises(ValueError):
                analyze(rows, out_path)

    def test_fail_closed_when_groups_are_insufficient(self):
        with tempfile.TemporaryDirectory() as tmp:
            eq_path, out_path = _write_dataset(tmp, include_controls=False)
            with self.assertRaises(InsufficientGroups):
                analyze(load_rows(eq_path), out_path)
        with tempfile.TemporaryDirectory() as tmp:
            eq_path, out_path = _write_dataset(tmp, per=2)
            with self.assertRaises(InsufficientGroups):
                analyze(load_rows(eq_path), out_path, min_group=5)

    def test_unknown_maintenance_value_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            eq_path, _ = _write_dataset(tmp)
            rows = load_rows(eq_path)
            rows[0]["maintenance"] = "maybe"
            with self.assertRaises(ValueError):
                analyze(rows, {r["_date"]: "123456" for r in rows}, min_group=1,
                        permutations=1)

    def test_blank_or_missing_maintenance_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            eq_path, _ = _write_dataset(tmp)
            rows = load_rows(eq_path)
            rows[0]["maintenance"] = ""
            with self.assertRaises(ValueError):
                analyze(rows, {r["_date"]: "123456" for r in rows}, min_group=1,
                        permutations=1)
        with tempfile.TemporaryDirectory() as tmp:
            eq_path, _ = _write_dataset(tmp)
            rows = load_rows(eq_path)
            del rows[0]["maintenance"]
            with self.assertRaises(ValueError):
                analyze(rows, {r["_date"]: "123456" for r in rows}, min_group=1,
                        permutations=1)

    def test_duplicate_draw_dates_in_rows_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            eq_path, _ = _write_dataset(tmp)
            rows = load_rows(eq_path)
            rows.append(dict(rows[0]))
            with self.assertRaises(ValueError):
                analyze(rows, {r["_date"]: "123456" for r in rows}, min_group=1,
                        permutations=1)

    def test_parse_outcomes_rejects_duplicate_headers_and_extra_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            duplicate_header = Path(tmp) / "duplicate_header.csv"
            with duplicate_header.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(["date", "prize1", "date"])
                writer.writerow(["2026-01-01", "012345", "2026-01-02"])
            with self.assertRaises(ValueError):
                parse_outcomes(duplicate_header)
        with tempfile.TemporaryDirectory() as tmp:
            extra_values = Path(tmp) / "extra_values.csv"
            with extra_values.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(["date", "prize1"])
                writer.writerow(["2026-01-01", "012345", "extra"])
            with self.assertRaises(ValueError):
                parse_outcomes(extra_values)


if __name__ == "__main__":
    unittest.main()
