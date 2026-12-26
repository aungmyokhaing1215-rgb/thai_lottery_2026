import unittest

import numpy as np

from models import (
    CATBOOST_AVAILABLE,
    CatBoostDigitRanker,
    RandomForestDigitRanker,
    XGBoostDigitRanker,
)
from models.base import DIGIT_TABLE


FEATURE_COUNT = 34


def _feature_rows(code: str):
    rows = np.zeros((3, FEATURE_COUNT), dtype=float)
    for position, character in enumerate(code):
        rows[position, int(character)] = 1.0
        rows[position, 30] = 0.1
    return rows


class DigitRankerTests(unittest.TestCase):
    def test_all_tree_rankers_preserve_zero_padded_top_code(self):
        target = "042"
        features = _feature_rows(target)
        for ranker_class in (
            RandomForestDigitRanker,
            XGBoostDigitRanker,
            CatBoostDigitRanker,
        ):
            with self.subTest(ranker=ranker_class.__name__):
                ranker = ranker_class(retrain_interval=5)
                for _ in range(12):
                    ranker.update(features, int(target))
                ranker.flush()

                scores = ranker.decision_scores(features)
                ordered = sorted(
                    range(1000),
                    key=lambda code: (-scores[code], code),
                )

                self.assertEqual(len(scores), 1000)
                self.assertEqual(f"{ordered[0]:03d}", target)
                self.assertAlmostEqual(
                    max(scores),
                    scores[int(target)],
                    places=9,
                )

    def test_all_tree_rankers_fit_multiclass_features_and_match_batch_scoring(self):
        codes = ["012", "345", "678", "111", "222", "999"]
        samples = [
            (_feature_rows(code), int(code))
            for code in codes * 3
        ]
        for ranker_class in (
            RandomForestDigitRanker,
            XGBoostDigitRanker,
            CatBoostDigitRanker,
        ):
            with self.subTest(ranker=ranker_class.__name__):
                ranker = ranker_class(retrain_interval=6)
                for features, code in samples:
                    ranker.update(features, code)
                ranker.flush()

                batch = ranker.decision_scores_batch(
                    [features for features, _ in samples[:3]]
                )
                self.assertEqual(len(batch), 3)
                for row_scores, (features, _) in zip(batch, samples[:3]):
                    self.assertEqual(len(row_scores), 1000)
                    self.assertTrue(
                        all(np.isfinite(value) for value in row_scores)
                    )
                    individual = ranker.decision_scores(features)
                    self.assertEqual(row_scores, individual)

    def test_untrained_tree_ranker_returns_uniform_zero_scores(self):
        features = _feature_rows("007")
        for ranker_class in (
            RandomForestDigitRanker,
            XGBoostDigitRanker,
            CatBoostDigitRanker,
        ):
            with self.subTest(ranker=ranker_class.__name__):
                ranker = ranker_class()
                self.assertEqual(ranker.decision_scores(features), [0.0] * 1000)
                self.assertEqual(ranker.retrain_interval, 100)

    def test_catboost_availability_matches_digit_table_and_backend(self):
        self.assertEqual(DIGIT_TABLE.shape, (1000, 3))
        self.assertEqual(tuple(DIGIT_TABLE[42]), (0, 4, 2))
        expected = "catboost" if CATBOOST_AVAILABLE else "hist_gradient_boosting"
        self.assertEqual(CatBoostDigitRanker.backend_name, expected)


if __name__ == "__main__":
    unittest.main()
