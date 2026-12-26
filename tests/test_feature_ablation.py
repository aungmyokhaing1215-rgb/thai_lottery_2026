import math
import unittest
from datetime import date, timedelta

from services.feature_ablation import (
    BASELINE_GROUPS,
    NEW_GROUPS,
    _AblationHistory,
    ablation_walk_forward,
    build_ablation_features,
    format_feature_ablation_report,
    run_feature_ablation,
)
from services.ml_benchmark import TOP_K_VALUES


def _rows(count=40):
    first = date(2024, 1, 1)
    return [
        {
            "draw_date": first + timedelta(days=3 * index),
            "prize_3up": f"{(index * 37 + 11) % 1000:03d}",
        }
        for index in range(count)
    ]


class FeatureAblationTests(unittest.TestCase):
    def test_feature_groups_produce_expected_feature_dims(self):
        parsed = _rows(12)
        history = _AblationHistory(rolling_window=5)
        for row in parsed[:10]:
            history.add(row["draw_date"], int(row["prize_3up"]))
        target = parsed[10]["draw_date"]

        baseline = build_ablation_features(history, target, BASELINE_GROUPS)
        with_recency = build_ablation_features(
            history,
            target,
            BASELINE_GROUPS + ("exp_recency",),
        )
        with_prev = build_ablation_features(
            history,
            target,
            BASELINE_GROUPS + ("prev_digits",),
        )
        with_gap = build_ablation_features(
            history,
            target,
            BASELINE_GROUPS + ("digit_gap",),
        )

        self.assertEqual(baseline.shape, (3, 34))
        self.assertEqual(with_recency.shape, (3, 44))
        self.assertEqual(with_prev.shape, (3, 44))
        self.assertEqual(with_gap.shape, (3, 44))
        self.assertTrue(all(math.isfinite(value) for value in baseline.ravel()))

    def test_run_feature_ablation_uses_same_outer_folds(self):
        results = run_feature_ablation(
            _rows(40),
            min_history=10,
            rolling_window=10,
        )

        labels = [result.label for result in results]
        self.assertEqual(labels[0], "baseline")
        self.assertEqual(
            labels[1:],
            [
                "baseline+exp_recency",
                "baseline+prev_digits",
                "baseline+digit_gap",
                "all_new",
            ],
        )
        self.assertTrue(all(result.observations == 30 for result in results))
        for result in results:
            self.assertEqual(set(result.hit_rates), set(TOP_K_VALUES))
            self.assertGreaterEqual(result.hit_rates[10], 0.0)
            self.assertLessEqual(result.hit_rates[10], 1.0)
            self.assertTrue(0.0 < result.mrr <= 1.0)
            self.assertGreaterEqual(result.log_loss, 0.0)
            self.assertGreaterEqual(result.brier_score, 0.0)

        text = format_feature_ablation_report(results)
        self.assertIn("FEATURE ABLATION", text)
        self.assertIn("Uniform reference", text)
        self.assertIn("baseline+exp_recency", text)
        self.assertIn("not a prediction", text)

    def test_ablation_rejects_unknown_group_and_short_history(self):
        with self.assertRaisesRegex(ValueError, "Unknown feature group"):
            ablation_walk_forward(
                _rows(20),
                min_history=5,
                rolling_window=5,
                feature_groups=("global", "not_a_feature"),
            )
        with self.assertRaisesRegex(ValueError, "Need more than"):
            ablation_walk_forward(
                _rows(5),
                min_history=5,
                rolling_window=5,
            )


if __name__ == "__main__":
    unittest.main()
