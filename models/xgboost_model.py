"""XGBoost digit-position ranker."""

import numpy as np
from xgboost import XGBClassifier

from models.base import DigitRanker


class XGBoostDigitRanker(DigitRanker):
    def __init__(
        self,
        retrain_interval: int = 100,
        n_estimators: int = 8,
        random_state: int = 0,
    ) -> None:
        super().__init__(retrain_interval=retrain_interval)
        self._n_estimators = n_estimators
        self._random_state = random_state

    def _fit_model(self, features: np.ndarray, labels: np.ndarray):
        model = XGBClassifier(
            n_estimators=self._n_estimators,
            max_depth=2,
            learning_rate=0.2,
            subsample=0.9,
            colsample_bytree=0.9,
            reg_lambda=1.0,
            tree_method="hist",
            n_jobs=1,
            random_state=self._random_state,
            verbosity=0,
        )
        model.fit(features, labels)
        return model
