"""Random Forest digit-position ranker."""

import numpy as np
from sklearn.ensemble import RandomForestClassifier

from models.base import DigitRanker


class RandomForestDigitRanker(DigitRanker):
    def __init__(
        self,
        retrain_interval: int = 100,
        n_estimators: int = 20,
        random_state: int = 0,
    ) -> None:
        super().__init__(retrain_interval=retrain_interval)
        self._n_estimators = n_estimators
        self._random_state = random_state

    def _fit_model(self, features: np.ndarray, labels: np.ndarray):
        model = RandomForestClassifier(
            n_estimators=self._n_estimators,
            max_depth=6,
            min_samples_leaf=4,
            random_state=self._random_state,
            n_jobs=1,
        )
        model.fit(features, labels)
        return model
