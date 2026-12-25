import unittest
from datetime import date, timedelta

from services.ml_benchmark import (
    TOP_K_VALUES,
    build_next_draw_watchlist,
    format_report,
    next_standard_draw_date,
    ranker_top_k,
    score_3up_candidates,
    score_statistical_ml_candidates,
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
        for k in TOP_K_VALUES:
            self.assertEqual(
                first_audit.heuristic_hit_k[k],
                first_audit.heuristic_rank <= k,
            )
            self.assertEqual(first_audit.ml_hit_k[k], first_audit.ml_rank <= k)
        self.assertEqual(report.results, shuffled_report.results)
        self.assertEqual(
            set(report.results),
            {"uniform_random", "heuristic", "statistical_ml"},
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
        for candidates in (watchlist.heuristic, watchlist.statistical_ml):
            self.assertEqual([item.rank for item in candidates], list(range(1, 11)))
            self.assertTrue(all(len(item.code) == 3 for item in candidates))
            self.assertTrue(all(item.rolling_frequency <= 4 for item in candidates))
            self.assertTrue(all(item.digit_sum <= 27 for item in candidates))
        self.assertIn("prior-only", watchlist.statistical_ml[0].reason)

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
        self.assertIn("two-sided p", text)
        self.assertIn("not a prediction", text)
        self.assertIn("multiple comparisons", text)
        for name in ("heuristic", "statistical_ml"):
            result = report.results[name]
            for k in TOP_K_VALUES:
                status = (
                    "inconclusive: within approx. 95% random variance"
                    if abs(result.z_scores[k]) <= 1.96
                    else "nominal deviation from chance"
                )
                self.assertIn(status, text)


if __name__ == "__main__":
    unittest.main()
