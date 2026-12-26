"""Leakage canary tests: prove the pipeline detects an oracle leak while extra row
fields and future draws cannot influence earlier walk-forward decisions.

Production code is not modified; the canary is injected only via test patches.
"""

import unittest
from datetime import date, timedelta
from unittest.mock import patch

import services.ml_benchmark as benchmark
from services.ml_benchmark import (
    MODEL_NAMES,
    TOP_K_VALUES,
    format_report,
    ranker_top_k,
    walk_forward_benchmark,
)
from services.ollama_analyst import benchmark_report_payload


def _canary_rows(count: int):
    first_date = date(2024, 1, 1)
    return [
        {
            "draw_date": first_date + timedelta(days=3 * index),
            "prize_3up": f"{(index * 37 + 11) % 1000:03d}",
        }
        for index in range(count)
    ]


class LeakageCanaryTests(unittest.TestCase):
    def test_oracle_leak_jumps_metrics_and_verdict_wiring(self):
        rows = _canary_rows(60)
        labels = {
            row["draw_date"]: int(row["prize_3up"])
            for row in rows
        }
        original = benchmark._heuristic_log_scores

        def leaky_heuristic(state, target_date, alpha=1.0):
            scores = list(original(state, target_date, alpha=alpha))
            scores[labels[target_date]] += 50.0
            return scores

        clean = walk_forward_benchmark(
            rows,
            min_history=10,
            rolling_window=10,
        )
        with patch(
            "services.ml_benchmark._heuristic_log_scores",
            side_effect=leaky_heuristic,
        ):
            leaked = walk_forward_benchmark(
                rows,
                min_history=10,
                rolling_window=10,
            )
            target_date = rows[30]["draw_date"]
            top_k = ranker_top_k(
                rows,
                target_date,
                rolling_window=10,
                k=10,
            )

        self.assertEqual(leaked.observations, 50)
        leaked_metrics = leaked.results["heuristic"]
        for k in TOP_K_VALUES:
            self.assertEqual(leaked_metrics.hit_rates[k], 1.0)
            self.assertEqual(leaked_metrics.best_pos_match_at_k[k], 1.0)
            self.assertEqual(leaked_metrics.best_multiset_match_at_k[k], 1.0)
            self.assertGreater(leaked_metrics.z_scores[k], 5.0)
            self.assertLess(leaked_metrics.p_values[k], 1e-6)
        self.assertEqual(leaked_metrics.mrr, 1.0)
        self.assertLess(leaked_metrics.log_loss, 1e-6)
        self.assertLess(leaked_metrics.brier_score, 1e-6)
        self.assertTrue(
            all(row.heuristic_rank == 1 for row in leaked.audit_rows)
        )
        self.assertTrue(
            all(
                row.heuristic_top_10[0] == row.actual_3up
                for row in leaked.audit_rows
            )
        )
        self.assertEqual(top_k["heuristic"][0], rows[30]["prize_3up"])

        for name in MODEL_NAMES:
            if name == "heuristic":
                continue
            self.assertEqual(leaked.results[name], clean.results[name])
        self.assertLess(clean.results["heuristic"].hit_rates[10], 1.0)

        report_text = format_report(leaked)
        self.assertIn("nominal deviation above chance (uncorrected)", report_text)
        self.assertIn(
            "at least one ranker shows a nominal uncorrected above-chance deviation",
            report_text,
        )
        self.assertNotIn("verdict unavailable", report_text)

        payload = benchmark_report_payload(leaked)
        self.assertTrue(payload["sample_sufficient"])
        self.assertEqual(
            payload["conclusion"],
            "nominal_above_chance_uncorrected",
        )
        self.assertTrue(
            any(
                entry["ranker"] == "heuristic"
                for entry in payload["nominal_above_chance"]
            )
        )

    def test_extra_row_fields_and_future_changes_do_not_leak_backwards(self):
        rows = _canary_rows(45)
        cutoff_date = rows[22]["draw_date"]
        last_code = rows[-1]["prize_3up"]

        clean = walk_forward_benchmark(
            rows,
            min_history=5,
            rolling_window=5,
        )
        mutated = []
        for row in rows:
            item = dict(row)
            item["canary_target_label"] = row["prize_3up"]
            item["canary_future_hint"] = last_code
            if row["draw_date"] >= cutoff_date:
                item["prize_3up"] = "999"
            mutated.append(item)
        changed = walk_forward_benchmark(
            mutated,
            min_history=5,
            rolling_window=5,
        )

        prefix_clean = [
            row for row in clean.audit_rows if row.draw_date < cutoff_date
        ]
        prefix_changed = [
            row for row in changed.audit_rows if row.draw_date < cutoff_date
        ]
        self.assertTrue(prefix_clean)
        self.assertEqual(prefix_clean, prefix_changed)


if __name__ == "__main__":
    unittest.main()
