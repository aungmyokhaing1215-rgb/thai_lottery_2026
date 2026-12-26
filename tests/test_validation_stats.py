import math
import unittest
from types import SimpleNamespace

from services.validation_stats import (
    block_bootstrap_hit_summary,
    block_sign_flip_loss_summary,
    drift_stability_summary,
    format_drift_stability,
    format_validation_diagnostics,
)


class ValidationStatsTests(unittest.TestCase):
    def _report(self, ranks, losses=None):
        audits = []
        for index, rank in enumerate(ranks):
            per_loss = {}
            if losses is not None:
                per_loss = {"heuristic": losses[index]}
            audits.append(
                SimpleNamespace(
                    heuristic_rank=rank,
                    ml_rank=rank,
                    logistic_rank=rank,
                    random_forest_rank=rank,
                    xgboost_rank=rank,
                    catboost_rank=rank,
                    per_model_log_loss=per_loss,
                )
            )
        return SimpleNamespace(audit_rows=tuple(audits))

    def test_block_bootstrap_flags_all_hits_as_above_chance(self):
        report = self._report([1] * 40)
        summary = block_bootstrap_hit_summary(
            report,
            "heuristic",
            k=10,
            resamples=100,
            seed=0,
        )
        self.assertEqual(summary["observed"], 1.0)
        self.assertEqual(summary["expected"], 0.01)
        self.assertLess(summary["p_value"], 0.05)
        self.assertEqual(summary["ci_low"], 1.0)
        self.assertEqual(summary["blocks"], 4)

    def test_block_bootstrap_empty_report_returns_none(self):
        summary = block_bootstrap_hit_summary(
            SimpleNamespace(audit_rows=()),
            "heuristic",
            resamples=20,
        )
        self.assertEqual(summary["observations"], 0)
        self.assertIsNone(summary["observed"])
        self.assertIsNone(summary["p_value"])

    def test_block_sign_flip_uses_per_draw_log_loss(self):
        uniform = math.log(1000.0)
        improvements = [uniform - (uniform - 0.5)] * 40
        report = self._report(
            [500] * 40,
            [uniform - value for value in improvements],
        )
        summary = block_sign_flip_loss_summary(
            report,
            "heuristic",
            resamples=100,
            seed=0,
        )
        self.assertAlmostEqual(summary["mean_improvement"], 0.5)
        self.assertLess(summary["p_value"], 0.05)
        self.assertLess(summary["model_log_loss"], uniform)

    def test_drift_stability_summary_and_format(self):
        rows = [
            SimpleNamespace(
                status="evaluated",
                heuristic_hit_10=0.01,
                heuristic_log_loss=6.9,
                heuristic_brier=0.99,
                ml_hit_10=0.02,
                ml_log_loss=7.1,
                ml_brier=1.02,
                logistic_hit_10=0.01,
                logistic_log_loss=6.95,
                logistic_brier=0.995,
                random_forest_hit_10=0.03,
                random_forest_log_loss=8.0,
                random_forest_brier=1.01,
                xgboost_hit_10=0.02,
                xgboost_log_loss=7.4,
                xgboost_brier=1.0,
                catboost_hit_10=0.01,
                catboost_log_loss=7.9,
                catboost_brier=1.01,
            ),
            SimpleNamespace(
                status="evaluated",
                heuristic_hit_10=0.03,
                heuristic_log_loss=7.2,
                heuristic_brier=1.01,
                ml_hit_10=0.01,
                ml_log_loss=7.3,
                ml_brier=1.0,
                logistic_hit_10=0.02,
                logistic_log_loss=7.0,
                logistic_brier=1.0,
                random_forest_hit_10=0.01,
                random_forest_log_loss=8.2,
                random_forest_brier=1.02,
                xgboost_hit_10=0.04,
                xgboost_log_loss=7.3,
                xgboost_brier=1.0,
                catboost_hit_10=0.02,
                catboost_log_loss=7.7,
                catboost_brier=1.03,
            ),
            SimpleNamespace(
                status="insufficient_data",
                heuristic_hit_10=0.99,
                heuristic_log_loss=0.1,
                heuristic_brier=0.0,
                ml_hit_10=None,
                ml_log_loss=None,
                ml_brier=None,
                logistic_hit_10=None,
                logistic_log_loss=None,
                logistic_brier=None,
                random_forest_hit_10=None,
                random_forest_log_loss=None,
                random_forest_brier=None,
                xgboost_hit_10=None,
                xgboost_log_loss=None,
                xgboost_brier=None,
                catboost_hit_10=None,
                catboost_log_loss=None,
                catboost_brier=None,
            ),
        ]
        summary = drift_stability_summary(rows)
        self.assertEqual(summary["heuristic"]["evaluated_periods"], 2)
        self.assertAlmostEqual(summary["heuristic"]["hit_10_min"], 0.01)
        self.assertAlmostEqual(summary["heuristic"]["hit_10_max"], 0.03)
        self.assertAlmostEqual(summary["heuristic"]["hit_10_range"], 0.02)
        self.assertAlmostEqual(summary["xgboost"]["log_loss_min"], 7.3)
        self.assertAlmostEqual(summary["xgboost"]["log_loss_max"], 7.4)
        text = format_drift_stability(rows)
        self.assertIn("DRIFT STABILITY SUMMARY", text)
        self.assertIn("heuristic", text)
        empty = drift_stability_summary([])
        self.assertEqual(empty["heuristic"]["evaluated_periods"], 0)

    def test_format_validation_diagnostics_contains_all_rankers(self):
        uniform = math.log(1000.0)
        report = self._report(
            [5] * 40,
            [uniform] * 40,
        )
        text = format_validation_diagnostics(
            report,
            block_size=10,
            resamples=50,
        )
        self.assertIn("BOOTSTRAP / PERMUTATION DIAGNOSTICS", text)
        for name in (
            "heuristic",
            "statistical_ml",
            "logistic_ml",
            "random_forest",
            "xgboost",
            "catboost",
        ):
            self.assertIn(name, text)
        self.assertIn("hit@10", text.lower())


if __name__ == "__main__":
    unittest.main()
