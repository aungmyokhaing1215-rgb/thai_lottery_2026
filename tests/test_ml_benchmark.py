import io
import math
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from datetime import date, timedelta
from unittest.mock import patch

from services.ml_benchmark import (
    MIN_BENCHMARK_OBSERVATIONS,
    MODEL_NAMES,
    PARTIAL_MATCH_THRESHOLD,
    TOP_K_VALUES,
    UNIFORM_MULTISET_MATCH2_PROBABILITY,
    UNIFORM_POSITIONAL_MATCH2_PROBABILITY,
    build_next_draw_watchlist,
    format_coverage_report,
    format_drift_report,
    format_report,
    main,
    multiset_overlap_count,
    next_standard_draw_date,
    positional_match_count,
    ranker_top_k,
    scan_draw_coverage,
    score_3up_candidates,
    score_logistic_ml_candidates,
    score_statistical_ml_candidates,
    subperiod_drift_check,
    walk_forward_benchmark,
)


def _draws(count=18):
    first_date = date(2024, 1, 1)
    codes = ["007", "007", "041", "203", "007", "041"]
    return [
        {
            "draw_date": first_date + timedelta(days=index),
            "prize_3up": codes[index % len(codes)],
        }
        for index in range(count)
    ]


def _monthly_draws(start_year, start_month, count):
    dates = []
    year, month = start_year, start_month
    for _ in range(count):
        dates.append(date(year, month, 1))
        dates.append(date(year, month, 16))
        month += 1
        if month > 12:
            month = 1
            year += 1
    return dates


def _rows_for_dates(dates):
    codes = ["007", "041", "203", "007", "110", "512"]
    return [
        {"draw_date": draw_date, "prize_3up": codes[index % len(codes)]}
        for index, draw_date in enumerate(dates)
    ]


def _sparse_period_rows():
    dates = [date(2011, 1, 1) + timedelta(days=60 * index) for index in range(15)]
    dates.extend(
        date(2016, 1, 1) + timedelta(days=120 * index) for index in range(10)
    )
    for year in range(2021, 2027):
        dates.append(date(year, 6, 1))
        dates.append(date(year, 12, 16))
    return _rows_for_dates(dates)


class BenchmarkTests(unittest.TestCase):
    def test_expanding_window_uses_chronological_draws_and_uniform_expectations(self):
        rows = _draws()
        report = walk_forward_benchmark(rows, min_history=4, rolling_window=3)
        shuffled_report = walk_forward_benchmark(
            list(reversed(rows)),
            min_history=4,
            rolling_window=3,
        )

        self.assertEqual(report.observations, 14)
        self.assertEqual(report.first_test_date, rows[4]["draw_date"])
        self.assertEqual(report.last_test_date, rows[-1]["draw_date"])
        self.assertEqual(len(report.audit_rows), report.observations)
        first_audit = report.audit_rows[0]
        self.assertEqual(first_audit.draw_date, rows[4]["draw_date"])
        self.assertEqual(first_audit.actual_3up, rows[4]["prize_3up"])
        top_k = ranker_top_k(
            rows,
            first_audit.draw_date,
            rolling_window=3,
            k=10,
        )
        self.assertEqual(top_k["heuristic"], first_audit.heuristic_top_10)
        self.assertEqual(top_k["statistical_ml"], first_audit.ml_top_10)
        self.assertEqual(top_k["logistic_ml"], first_audit.logistic_top_10)
        self.assertEqual(top_k["random_forest"], first_audit.random_forest_top_10)
        self.assertEqual(top_k["xgboost"], first_audit.xgboost_top_10)
        self.assertEqual(top_k["catboost"], first_audit.catboost_top_10)
        for k in TOP_K_VALUES:
            self.assertEqual(
                first_audit.heuristic_hit_k[k],
                first_audit.heuristic_rank <= k,
            )
            self.assertEqual(first_audit.ml_hit_k[k], first_audit.ml_rank <= k)
        self.assertEqual(report.results, shuffled_report.results)
        self.assertEqual(
            set(report.results),
            {
                "uniform_random",
                "heuristic",
                "statistical_ml",
                "logistic_ml",
                "random_forest",
                "xgboost",
                "catboost",
            },
        )
        for k in TOP_K_VALUES:
            self.assertAlmostEqual(
                report.results["uniform_random"].hit_rates[k],
                k / 1000,
            )
        for result in report.results.values():
            self.assertTrue(0 <= result.log_loss)
            self.assertTrue(0 <= result.brier_score <= 2)

    def test_ranker_top_k_ignores_target_and_future_draw_values(self):
        rows = _draws()
        target_date = rows[8]["draw_date"]
        expected = ranker_top_k(rows, target_date, rolling_window=4, k=10)
        changed_future = [
            {
                **row,
                "prize_3up": "999",
            }
            if row["draw_date"] >= target_date
            else row
            for row in rows
        ]

        self.assertEqual(
            ranker_top_k(changed_future, target_date, rolling_window=4, k=10),
            expected,
        )

    def test_heuristic_scores_all_codes_and_refuses_future_history(self):
        history = _draws(5)
        scores = score_3up_candidates(
            history,
            target_date=history[-1]["draw_date"] + timedelta(days=1),
            rolling_window=3,
        )

        self.assertEqual(len(scores), 1000)
        self.assertIn("007", scores)
        with self.assertRaisesRegex(ValueError, "later"):
            score_3up_candidates(history, target_date=history[-1]["draw_date"])

    def test_next_draw_date_helper_uses_strictly_later_standard_dates(self):
        self.assertEqual(
            next_standard_draw_date(date(2026, 12, 1)),
            date(2026, 12, 16),
        )
        self.assertEqual(
            next_standard_draw_date(date(2026, 12, 16)),
            date(2027, 1, 1),
        )
        self.assertEqual(
            next_standard_draw_date(date(2026, 12, 17)),
            date(2027, 1, 1),
        )

    def test_watchlist_ranks_all_codes_and_reports_prior_history_metadata(self):
        rows = list(reversed(_draws(18)))
        watchlist = build_next_draw_watchlist(
            rows,
            rolling_window=4,
            top_k=10,
        )

        self.assertEqual(watchlist.latest_draw_date, date(2024, 1, 18))
        self.assertEqual(watchlist.tentative_target_date, date(2024, 2, 1))
        self.assertEqual(watchlist.rolling_observations, 4)
        self.assertEqual(len(watchlist.heuristic), 10)
        self.assertEqual(len(watchlist.statistical_ml), 10)
        for candidates in (
            watchlist.heuristic,
            watchlist.statistical_ml,
            watchlist.logistic_ml,
            watchlist.random_forest,
            watchlist.xgboost,
            watchlist.catboost,
        ):
            self.assertEqual([item.rank for item in candidates], list(range(1, 11)))
            self.assertTrue(all(len(item.code) == 3 for item in candidates))
            self.assertTrue(all(item.rolling_frequency <= 4 for item in candidates))
            self.assertTrue(all(item.digit_sum <= 27 for item in candidates))
        self.assertIn("prior-only", watchlist.statistical_ml[0].reason)
        self.assertIn("prior-only", watchlist.logistic_ml[0].reason)
        self.assertIn("logistic regression", watchlist.logistic_ml[0].reason.lower())
        self.assertIn("random forest", watchlist.random_forest[0].reason.lower())
        self.assertIn("xgboost", watchlist.xgboost[0].reason.lower())
        self.assertIn("catboost", watchlist.catboost[0].reason.lower())

    def test_statistical_watchlist_ranker_rejects_target_draw_and_future_history(self):
        rows = _draws(5)
        for target in (rows[-1]["draw_date"], rows[-1]["draw_date"] - timedelta(days=1)):
            with self.assertRaisesRegex(ValueError, "later"):
                score_statistical_ml_candidates(rows, target_date=target)

    def test_benchmark_rejects_duplicate_dates_and_insufficient_history(self):
        rows = _draws(5)
        with self.assertRaisesRegex(ValueError, "Duplicate draw date"):
            walk_forward_benchmark(rows + [rows[-1]], min_history=2)
        with self.assertRaisesRegex(ValueError, "Need more than"):
            walk_forward_benchmark(rows, min_history=5)

    def test_report_contains_calibration_and_conclusion_caveats(self):
        report = walk_forward_benchmark(_draws(), min_history=4)
        text = format_report(report)

        self.assertIn("Log-loss", text)
        self.assertIn("Brier", text)
        self.assertNotIn("two-sided p", text)
        self.assertIn("not a prediction", text)
        self.assertIn("PartialMatch@2", text)
        self.assertIn("baseline comparison only", text)
        self.assertIn("Positional", text)
        self.assertIn("multiset", text)
        self.assertIn("MRR", text)
        self.assertIn("mean reciprocal rank", text.lower())
        self.assertIn("INSUFFICIENT EVALUATION DRAWS", text)
        self.assertIn(
            "verdict unavailable: insufficient held-out draws",
            text,
        )
        self.assertIn(
            f"insufficient held-out draws ({report.observations} < "
            f"{MIN_BENCHMARK_OBSERVATIONS})",
            text,
        )
        self.assertNotIn("nominal deviation above chance", text)

    def test_report_issues_nominal_labels_only_with_enough_held_out_draws(self):
        report = walk_forward_benchmark(_draws(), min_history=4)
        sufficient = replace(
            report,
            observations=MIN_BENCHMARK_OBSERVATIONS,
        )

        text = format_report(sufficient)

        self.assertNotIn("INSUFFICIENT EVALUATION DRAWS", text)
        self.assertNotIn("verdict unavailable", text)
        self.assertIn("two-sided p", text)
        for name in (
            "heuristic",
            "statistical_ml",
            "logistic_ml",
            "random_forest",
            "xgboost",
            "catboost",
        ):
            result = report.results[name]
            for k in TOP_K_VALUES:
                if abs(result.z_scores[k]) <= 1.96:
                    status = "inconclusive: within approx. 95% random variance"
                elif result.z_scores[k] > 0:
                    status = "nominal deviation above chance (uncorrected)"
                else:
                    status = "nominal deviation below chance (no edge)"
                self.assertIn(status, text)


class CoverageScanTests(unittest.TestCase):
    def test_standard_first_and_sixteenth_schedule_has_no_gaps(self):
        report = scan_draw_coverage(
            _rows_for_dates(_monthly_draws(2024, 2, 11)),
            today=date(2024, 12, 31),
        )

        self.assertEqual(report.total_rows, 22)
        self.assertEqual(report.min_date, date(2024, 2, 1))
        self.assertEqual(report.max_date, date(2024, 12, 16))
        self.assertEqual(report.duplicate_count, 0)
        self.assertEqual(report.gaps, ())
        self.assertEqual(report.missing_slot_estimate, 0)
        self.assertEqual(report.date_anomalies, ())

    def test_recognized_holiday_shift_dates_are_not_flagged_as_nonstandard(self):
        rows = _rows_for_dates(
            [
                date(2023, 12, 16),
                date(2023, 12, 30),
                date(2024, 1, 1),
                date(2024, 1, 16),
                date(2024, 5, 1),
                date(2024, 5, 2),
                date(2024, 5, 16),
                date(2024, 12, 16),
                date(2024, 12, 17),
                date(2025, 1, 1),
            ]
        )

        report = scan_draw_coverage(rows, today=date(2025, 1, 31))

        self.assertTrue(
            any(
                "Recognized holiday-shift" in note
                for note in report.date_anomalies
            )
        )
        self.assertFalse(
            any(
                "Non-standard day-of-month" in note
                for note in report.date_anomalies
            )
        )

    def test_gap_over_twenty_days_estimates_missing_slots_and_severity(self):
        report = scan_draw_coverage(
            _rows_for_dates([date(2024, 1, 1), date(2024, 2, 16)]),
            today=date(2024, 3, 1),
        )

        self.assertEqual(len(report.gaps), 1)
        gap = report.gaps[0]
        self.assertEqual(gap.prev_date, date(2024, 1, 1))
        self.assertEqual(gap.next_date, date(2024, 2, 16))
        self.assertEqual(gap.gap_days, 46)
        self.assertEqual(gap.expected_missing_slots, 2)
        self.assertEqual(gap.severity, "high")
        self.assertEqual(report.missing_slot_estimate, 2)

        moderate = scan_draw_coverage(
            _rows_for_dates([date(2024, 1, 2), date(2024, 1, 23)]),
            today=date(2024, 3, 1),
        )
        self.assertEqual(len(moderate.gaps), 1)
        self.assertEqual(moderate.gaps[0].gap_days, 21)
        self.assertEqual(moderate.gaps[0].expected_missing_slots, 1)
        self.assertEqual(moderate.gaps[0].severity, "moderate")

    def test_slot_estimate_tolerates_slots_near_gap_endpoints(self):
        near_slot = scan_draw_coverage(
            _rows_for_dates([date(2024, 1, 1), date(2024, 2, 19)]),
            today=date(2024, 3, 1),
        )
        past_slot = scan_draw_coverage(
            _rows_for_dates([date(2024, 1, 1), date(2024, 2, 20)]),
            today=date(2024, 3, 1),
        )

        self.assertEqual(near_slot.gaps[0].expected_missing_slots, 2)
        self.assertEqual(past_slot.gaps[0].expected_missing_slots, 3)

    def test_duplicates_and_unsorted_rows_are_handled(self):
        report = scan_draw_coverage(
            _rows_for_dates(
                [date(2024, 2, 16), date(2024, 1, 16), date(2024, 1, 16)]
            ),
            today=date(2024, 3, 1),
        )

        self.assertEqual(report.total_rows, 3)
        self.assertEqual(report.duplicate_count, 1)
        self.assertEqual(report.min_date, date(2024, 1, 16))
        self.assertEqual(report.max_date, date(2024, 2, 16))
        self.assertEqual(len(report.gaps), 1)
        gap = report.gaps[0]
        self.assertEqual(
            (gap.prev_date, gap.next_date, gap.gap_days),
            (date(2024, 1, 16), date(2024, 2, 16), 31),
        )
        self.assertEqual(gap.expected_missing_slots, 1)
        self.assertEqual(gap.severity, "moderate")

    def test_suspicious_dates_are_flagged_without_hard_failure(self):
        rows = _rows_for_dates(
            [
                date(1899, 12, 16),
                date(2567, 1, 16),
                date(2024, 3, 17),
                date(2024, 4, 17),
                date(2026, 2, 1),
            ]
        )
        rows.append({"draw_date": "not-a-date", "prize_3up": "007"})

        report = scan_draw_coverage(rows, today=date(2026, 1, 1))
        notes = "\n".join(report.date_anomalies)

        self.assertEqual(report.total_rows, 6)
        self.assertEqual(report.min_date, date(1899, 12, 16))
        self.assertEqual(report.max_date, date(2567, 1, 16))
        self.assertIn("Out-of-range year 1899", notes)
        self.assertIn("Possible unconverted Buddhist Era year on 2567-01-16", notes)
        self.assertIn("Future draw date: 2026-02-01", notes)
        self.assertIn("Non-standard day-of-month cluster(s)", notes)
        self.assertIn("day 17 (2 draws)", notes)
        self.assertIn("Unparseable draw date at input row 6", notes)

    def test_no_parseable_dates_returns_empty_span(self):
        report = scan_draw_coverage(
            [{"draw_date": "bad", "prize_3up": "007"}],
            today=date(2024, 1, 1),
        )
        empty = scan_draw_coverage([], today=date(2024, 1, 1))

        self.assertEqual(report.total_rows, 1)
        self.assertIsNone(report.min_date)
        self.assertIsNone(report.max_date)
        self.assertEqual(report.gaps, ())
        self.assertEqual(report.missing_slot_estimate, 0)
        self.assertIn("Unparseable draw date", report.date_anomalies[0])
        self.assertEqual(empty.total_rows, 0)
        self.assertEqual(empty.date_anomalies, ())

    def test_coverage_report_formats_summary_and_advisory_note(self):
        report = scan_draw_coverage(
            _rows_for_dates([date(2024, 1, 1), date(2024, 2, 16)]),
            today=date(2024, 3, 1),
        )

        text = format_coverage_report(report)

        self.assertIn("DRAW COVERAGE CHECK (ADVISORY)", text)
        self.assertIn("2024-01-01 through 2024-02-16", text)
        self.assertIn("Gap windows (>20 days): 1", text)
        self.assertIn("Estimated missing 1st/16th slots: 2", text)
        self.assertIn("holiday shifts", text)
        self.assertIn("2024-01-01 → 2024-02-16: 46 days", text)
        self.assertIn("high", text)


class SubperiodDriftTests(unittest.TestCase):
    def test_period_buckets_cover_calendar_years_and_merge_trailing_year(self):
        rows = _sparse_period_rows()

        drift = subperiod_drift_check(
            rows,
            min_history=5,
            rolling_window=10,
            period_years=5,
        )

        self.assertEqual(
            [row.period_label for row in drift],
            ["2011–2015", "2016–2020", "2021–2026"],
        )
        self.assertEqual(drift[0].start_date, date(2011, 1, 1))
        self.assertEqual(drift[0].end_date, date(2015, 12, 31))
        self.assertEqual(drift[-1].start_date, date(2021, 1, 1))
        self.assertEqual(drift[-1].end_date, date(2026, 12, 31))
        self.assertEqual([row.observations for row in drift], [10, 10, 12])
        self.assertEqual(sum(row.observations for row in drift), len(rows) - 5)
        for row in drift:
            self.assertEqual(row.status, "evaluated")
            self.assertAlmostEqual(row.expected_hit_10, 0.01)
            self.assertIsNotNone(row.heuristic_hit_10)
            self.assertIsNotNone(row.ml_hit_10)
            self.assertIsNotNone(row.heuristic_log_loss)
            self.assertIsNotNone(row.ml_log_loss)
            self.assertIsNotNone(row.heuristic_brier)
            self.assertIsNotNone(row.ml_brier)
            self.assertIsNotNone(row.random_forest_hit_10)
            self.assertIsNotNone(row.random_forest_log_loss)
            self.assertIsNotNone(row.random_forest_brier)
            self.assertIsNotNone(row.xgboost_hit_10)
            self.assertIsNotNone(row.xgboost_log_loss)
            self.assertIsNotNone(row.xgboost_brier)
            self.assertIsNotNone(row.catboost_hit_10)
            self.assertIsNotNone(row.catboost_log_loss)
            self.assertIsNotNone(row.catboost_brier)

    def test_drift_is_strictly_prior_only(self):
        rows = _sparse_period_rows()
        cutoff = date(2021, 1, 1)
        changed_rows = [
            {**row, "prize_3up": "999"}
            if row["draw_date"] >= cutoff
            else row
            for row in rows
        ]

        original = subperiod_drift_check(
            rows,
            min_history=5,
            rolling_window=10,
            period_years=5,
        )
        changed = subperiod_drift_check(
            changed_rows,
            min_history=5,
            rolling_window=10,
            period_years=5,
        )

        self.assertEqual(
            [row.observations for row in original],
            [row.observations for row in changed],
        )
        self.assertEqual(original[:2], changed[:2])
        self.assertNotEqual(original[2], changed[2])

    def test_periods_with_too_few_held_out_draws_are_insufficient_data(self):
        dates = [date(2011, 1, 1) + timedelta(days=90 * index) for index in range(8)]
        dates.extend(
            date(2016, 1, 1) + timedelta(days=90 * index) for index in range(12)
        )
        dates.extend(
            [date(2021, 1, 1), date(2021, 6, 1), date(2026, 1, 1)]
        )
        rows = _rows_for_dates(dates)

        evaluated_mix = subperiod_drift_check(
            rows,
            min_history=5,
            rolling_window=10,
            period_years=5,
        )
        insufficient = subperiod_drift_check(
            rows,
            min_history=12,
            rolling_window=10,
            period_years=5,
        )

        self.assertEqual(
            [row.observations for row in evaluated_mix], [3, 12, 3]
        )
        self.assertEqual(
            [row.period_label for row in evaluated_mix],
            ["2011–2015", "2016–2020", "2021–2026"],
        )
        self.assertEqual(
            [row.status for row in evaluated_mix],
            ["insufficient_data", "evaluated", "insufficient_data"],
        )
        self.assertEqual(
            [row.observations for row in insufficient], [0, 8, 3]
        )
        self.assertEqual(
            [row.status for row in insufficient],
            ["insufficient_data"] * 3,
        )
        self.assertIsNone(insufficient[0].heuristic_hit_10)
        self.assertIsNone(insufficient[0].ml_hit_10)
        self.assertIsNone(insufficient[0].heuristic_log_loss)
        self.assertIsNone(insufficient[0].ml_log_loss)
        self.assertIsNone(insufficient[0].heuristic_brier)
        self.assertIsNone(insufficient[0].ml_brier)
        self.assertIsNone(insufficient[0].random_forest_hit_10)
        self.assertIsNone(insufficient[0].xgboost_log_loss)
        self.assertIsNone(insufficient[0].catboost_brier)
        self.assertIsNotNone(insufficient[1].heuristic_hit_10)
        self.assertIsNotNone(insufficient[1].random_forest_hit_10)

        text = format_drift_report(insufficient)
        self.assertIn("EXPLORATORY SUB-PERIOD DRIFT CHECK", text)
        self.assertIn("insufficient_data", text)
        self.assertIn("—", text)

    def test_custom_period_years_and_validation(self):
        rows = _sparse_period_rows()

        drift = subperiod_drift_check(
            rows,
            min_history=5,
            rolling_window=10,
            period_years=10,
        )
        self.assertEqual(
            [row.period_label for row in drift],
            ["2011–2020", "2021–2026"],
        )
        text = format_drift_report(drift)
        self.assertIn("2011–2020", text)
        self.assertIn("2021–2026", text)

        with self.assertRaisesRegex(ValueError, "min_history"):
            subperiod_drift_check(rows, min_history=0)
        with self.assertRaisesRegex(ValueError, "rolling_window"):
            subperiod_drift_check(rows, rolling_window=0)
        with self.assertRaisesRegex(ValueError, "period_years"):
            subperiod_drift_check(rows, period_years=0)
        with self.assertRaisesRegex(ValueError, "At least one historical draw"):
            subperiod_drift_check([])


class PartialMatchTests(unittest.TestCase):
    def test_positional_and_multiset_match_helpers(self):
        self.assertEqual(positional_match_count("007", "007"), 3)
        self.assertEqual(positional_match_count("007", "027"), 2)
        self.assertEqual(positional_match_count("007", "070"), 1)
        self.assertEqual(positional_match_count("007", "123"), 0)

        self.assertEqual(multiset_overlap_count("123", "321"), 3)
        self.assertEqual(multiset_overlap_count("007", "070"), 3)
        self.assertEqual(multiset_overlap_count("112", "123"), 2)
        self.assertEqual(multiset_overlap_count("111", "122"), 1)
        self.assertEqual(multiset_overlap_count("123", "456"), 0)

        with self.assertRaisesRegex(ValueError, "three decimal digits"):
            positional_match_count("07", "007")
        with self.assertRaisesRegex(ValueError, "three decimal digits"):
            positional_match_count("00a", "007")
        with self.assertRaisesRegex(ValueError, "three decimal digits"):
            multiset_overlap_count("007", "77")

    def test_walk_forward_reports_partial_match_rates_and_audit_maxima(self):
        report = walk_forward_benchmark(_draws(), min_history=4, rolling_window=3)
        observations = report.observations

        for k in TOP_K_VALUES:
            uniform = report.results["uniform_random"]
            self.assertAlmostEqual(
                uniform.best_pos_match_at_k[k],
                1 - (1 - UNIFORM_POSITIONAL_MATCH2_PROBABILITY) ** k,
            )
            self.assertAlmostEqual(
                uniform.best_multiset_match_at_k[k],
                1 - (1 - UNIFORM_MULTISET_MATCH2_PROBABILITY) ** k,
            )
            for name, pos_attr, set_attr in (
                (
                    "heuristic",
                    "heuristic_max_pos_match",
                    "heuristic_max_multiset_match",
                ),
                (
                    "statistical_ml",
                    "ml_max_pos_match",
                    "ml_max_multiset_match",
                ),
                (
                    "logistic_ml",
                    "logistic_max_pos_match",
                    "logistic_max_multiset_match",
                ),
            ):
                metrics = report.results[name]
                pos_values = [
                    getattr(row, pos_attr)[k] for row in report.audit_rows
                ]
                set_values = [
                    getattr(row, set_attr)[k] for row in report.audit_rows
                ]
                self.assertTrue(all(0 <= value <= 3 for value in pos_values))
                self.assertTrue(all(0 <= value <= 3 for value in set_values))
                self.assertAlmostEqual(
                    metrics.best_pos_match_at_k[k],
                    sum(
                        value >= PARTIAL_MATCH_THRESHOLD for value in pos_values
                    )
                    / observations,
                )
                self.assertAlmostEqual(
                    metrics.best_multiset_match_at_k[k],
                    sum(
                        value >= PARTIAL_MATCH_THRESHOLD for value in set_values
                    )
                    / observations,
                )
                self.assertGreaterEqual(metrics.best_pos_match_at_k[k], 0.0)
                self.assertLessEqual(metrics.best_pos_match_at_k[k], 1.0)
                self.assertGreaterEqual(
                    metrics.best_multiset_match_at_k[k], 0.0
                )
                self.assertLessEqual(metrics.best_multiset_match_at_k[k], 1.0)

        for row in report.audit_rows:
            for pos_attr, set_attr in (
                ("heuristic_max_pos_match", "heuristic_max_multiset_match"),
                ("ml_max_pos_match", "ml_max_multiset_match"),
            ):
                pos_series = [getattr(row, pos_attr)[k] for k in TOP_K_VALUES]
                set_series = [getattr(row, set_attr)[k] for k in TOP_K_VALUES]
                self.assertEqual(pos_series, sorted(pos_series))
                self.assertEqual(set_series, sorted(set_series))
                for pos_value, set_value in zip(pos_series, set_series):
                    self.assertLessEqual(pos_value, set_value)

            self.assertEqual(
                row.heuristic_max_pos_match[10],
                max(
                    positional_match_count(code, row.actual_3up)
                    for code in row.heuristic_top_10
                ),
            )
            self.assertEqual(
                row.heuristic_max_multiset_match[10],
                max(
                    multiset_overlap_count(code, row.actual_3up)
                    for code in row.heuristic_top_10
                ),
            )
            self.assertEqual(
                row.ml_max_pos_match[10],
                max(
                    positional_match_count(code, row.actual_3up)
                    for code in row.ml_top_10
                ),
            )
            self.assertEqual(
                row.ml_max_multiset_match[10],
                max(
                    multiset_overlap_count(code, row.actual_3up)
                    for code in row.ml_top_10
                ),
            )

    def test_walk_forward_reports_mrr_and_uniform_reference(self):
        report = walk_forward_benchmark(_draws(), min_history=4, rolling_window=3)
        uniform_expected = (
            sum(1.0 / rank for rank in range(1, 1001)) / 1000
        )

        self.assertAlmostEqual(
            report.results["uniform_random"].mrr,
            uniform_expected,
        )
        self.assertAlmostEqual(
            report.results["uniform_random"].mrr,
            0.00748547,
            places=7,
        )
        for name, rank_attr in (
            ("heuristic", "heuristic_rank"),
            ("statistical_ml", "ml_rank"),
            ("logistic_ml", "logistic_rank"),
        ):
            metrics = report.results[name]
            expected = (
                sum(
                    1.0 / getattr(row, rank_attr)
                    for row in report.audit_rows
                )
                / report.observations
            )
            self.assertAlmostEqual(metrics.mrr, expected, places=12)
            self.assertGreater(metrics.mrr, 0.0)
            self.assertLessEqual(metrics.mrr, 1.0)
        for name in ("random_forest", "xgboost", "catboost"):
            metrics = report.results[name]
            self.assertGreater(metrics.mrr, 0.0)
            self.assertLessEqual(metrics.mrr, 1.0)
            for k in TOP_K_VALUES:
                self.assertGreaterEqual(metrics.best_pos_match_at_k[k], 0.0)
                self.assertLessEqual(metrics.best_pos_match_at_k[k], 1.0)
                self.assertGreaterEqual(
                    metrics.best_multiset_match_at_k[k], 0.0
                )
                self.assertLessEqual(metrics.best_multiset_match_at_k[k], 1.0)

        shuffled_report = walk_forward_benchmark(
            list(reversed(_draws())),
            min_history=4,
            rolling_window=3,
        )
        self.assertEqual(report.results, shuffled_report.results)

    def test_watchlist_candidates_include_softmax_probability(self):
        rows = _draws(18)
        top_ten = build_next_draw_watchlist(rows, rolling_window=4, top_k=10)
        full = build_next_draw_watchlist(rows, rolling_window=4, top_k=1000)

        for name in (
            "heuristic",
            "statistical_ml",
            "logistic_ml",
            "random_forest",
            "xgboost",
            "catboost",
        ):
            candidates = getattr(full, name)
            self.assertEqual(len(candidates), 1000)
            self.assertAlmostEqual(
                sum(candidate.ranker_probability for candidate in candidates),
                1.0,
                places=9,
            )
            probabilities = [
                candidate.ranker_probability for candidate in candidates
            ]
            self.assertTrue(all(0.0 < value <= 1.0 for value in probabilities))
            self.assertEqual(probabilities, sorted(probabilities, reverse=True))
            self.assertEqual(
                getattr(top_ten, name)[0].ranker_probability,
                candidates[0].ranker_probability,
            )
            self.assertAlmostEqual(
                math.log(
                    candidates[0].ranker_probability
                    / candidates[-1].ranker_probability
                ),
                candidates[0].ranker_score - candidates[-1].ranker_score,
                places=6,
            )

    def test_logistic_ml_candidates_are_strictly_prior_only(self):
        rows = _draws(18)
        target_date = rows[9]["draw_date"]
        history_before = [row for row in rows if row["draw_date"] < target_date]
        expected = score_logistic_ml_candidates(
            history_before,
            target_date,
            rolling_window=4,
        )
        self.assertEqual(
            score_logistic_ml_candidates(
                list(reversed(history_before)),
                target_date,
                rolling_window=4,
            ),
            expected,
        )
        self.assertEqual(len(expected), 1000)
        self.assertIn("007", expected)
        self.assertTrue(all(math.isfinite(value) for value in expected.values()))
        with self.assertRaisesRegex(ValueError, "later"):
            score_logistic_ml_candidates(rows, target_date)
        with self.assertRaisesRegex(ValueError, "later"):
            score_logistic_ml_candidates(rows, rows[-1]["draw_date"])
        with self.assertRaisesRegex(ValueError, "rolling_window"):
            score_logistic_ml_candidates(history_before, target_date, rolling_window=0)
        with self.assertRaisesRegex(ValueError, "At least one historical draw"):
            score_logistic_ml_candidates([], target_date)

        report = walk_forward_benchmark(rows, min_history=4, rolling_window=3)
        cutoff = rows[10]["draw_date"]
        changed_rows = [
            {**row, "prize_3up": "999"}
            if row["draw_date"] >= cutoff
            else row
            for row in rows
        ]
        changed_report = walk_forward_benchmark(
            changed_rows,
            min_history=4,
            rolling_window=3,
        )
        prefix_a = [
            row for row in report.audit_rows if row.draw_date < cutoff
        ]
        prefix_b = [
            row for row in changed_report.audit_rows if row.draw_date < cutoff
        ]
        self.assertEqual(prefix_a, prefix_b)

    def test_logistic_ml_learns_repeated_digit_pattern(self):
        rows = [
            {
                "draw_date": date(2020, 1, 1) + timedelta(days=15 * index),
                "prize_3up": "123",
            }
            for index in range(60)
        ]

        report = walk_forward_benchmark(
            rows,
            min_history=10,
            rolling_window=10,
        )
        logistic = report.results["logistic_ml"]

        self.assertGreater(logistic.hit_rates[10], 0.5)
        self.assertGreater(logistic.mrr, 0.1)
        self.assertLess(logistic.log_loss, 6.0)

    def test_watchlist_prior_only_calibration_and_entropy(self):
        rows = _rows_for_dates(
            date(2024, 1, 1) + timedelta(days=3 * index)
            for index in range(70)
        )

        watchlist = build_next_draw_watchlist(
            rows,
            rolling_window=10,
            top_k=10,
        )

        self.assertEqual(
            set(watchlist.temperatures),
            set(MODEL_NAMES) - {"uniform_random"},
        )
        self.assertTrue(
            all(
                0.0 < temperature <= 50.0
                for temperature in watchlist.temperatures.values()
            )
        )
        self.assertEqual(
            set(watchlist.model_entropy),
            set(MODEL_NAMES) - {"uniform_random"},
        )
        for entropy in watchlist.model_entropy.values():
            self.assertGreaterEqual(entropy, 0.0)
            self.assertLessEqual(entropy, math.log(1000.0) + 1e-6)
        for attribute in (
            "heuristic",
            "statistical_ml",
            "logistic_ml",
            "random_forest",
            "xgboost",
            "catboost",
        ):
            candidates = getattr(watchlist, attribute)
            self.assertEqual(len(candidates), 10)
            self.assertTrue(
                all(0.0 < candidate.ranker_probability <= 1.0 for candidate in candidates)
            )
            self.assertEqual(
                [candidate.ranker_score for candidate in candidates],
                sorted(
                    (candidate.ranker_score for candidate in candidates),
                    reverse=True,
                ),
            )

    def test_partial_match_rates_are_deterministic_and_order_independent(self):
        rows = _draws()
        report = walk_forward_benchmark(rows, min_history=4, rolling_window=3)
        reversed_report = walk_forward_benchmark(
            list(reversed(rows)),
            min_history=4,
            rolling_window=3,
        )

        self.assertEqual(
            report.audit_rows[0].heuristic_max_pos_match,
            reversed_report.audit_rows[0].heuristic_max_pos_match,
        )
        self.assertEqual(
            report.audit_rows[0].ml_max_multiset_match,
            reversed_report.audit_rows[0].ml_max_multiset_match,
        )
        self.assertEqual(
            report.results["heuristic"].best_pos_match_at_k,
            reversed_report.results["heuristic"].best_pos_match_at_k,
        )
        self.assertEqual(
            report.results["statistical_ml"].best_multiset_match_at_k,
            reversed_report.results["statistical_ml"].best_multiset_match_at_k,
        )


class BenchmarkCliTests(unittest.TestCase):
    def test_cli_prints_coverage_benchmark_and_drift_reports(self):
        rows = _rows_for_dates(_monthly_draws(2020, 1, 18))
        stdout = io.StringIO()

        with patch("services.ml_benchmark.LotteryRepository") as repository_class:
            repository_class.return_value.fetch_benchmark_records.return_value = rows
            with redirect_stdout(stdout):
                exit_code = main(
                    [
                        "--min-history",
                        "4",
                        "--rolling-window",
                        "10",
                        "--check-coverage",
                        "--drift-years",
                        "5",
                    ]
                )

        output = stdout.getvalue()
        self.assertEqual(exit_code, 0)
        self.assertIn("DRAW COVERAGE CHECK (ADVISORY)", output)
        self.assertIn("EXPERIMENTAL 3UP WALK-FORWARD BENCHMARK", output)
        self.assertIn("EXPLORATORY SUB-PERIOD DRIFT CHECK", output)
        self.assertIn("2020–2021", output)
        repository_class.return_value.fetch_benchmark_records.assert_called_once_with()

    def test_cli_rejects_non_positive_drift_years_before_database_access(self):
        with patch("services.ml_benchmark.LotteryRepository") as repository_class:
            with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit):
                    main(["--drift-years", "0"])

        repository_class.assert_not_called()


if __name__ == "__main__":
    unittest.main()
