"""CatBoost digit-position ranker with a HistGradientBoosting fallback."""

import numpy as np

from models.base import DigitRanker


try:
    from catboost import CatBoostClassifier

    CATBOOST_AVAILABLE = True
except Exception:
    CatBoostClassifier = None
    CATBOOST_AVAILABLE = False


class CatBoostDigitRanker(DigitRanker):
    backend_name = "catboost" if CATBOOST_AVAILABLE else "hist_gradient_boosting"

    def __init__(
        self,
        retrain_interval: int = 100,
        iterations: int = 8,
        random_state: int = 0,
    ) -> None:
        super().__init__(retrain_interval=retrain_interval)
        self._iterations = iterations
        self._random_state = random_state

    def _fit_model(self, features: np.ndarray, labels: np.ndarray):
        if CATBOOST_AVAILABLE:
            model = CatBoostClassifier(
                iterations=self._iterations,
                depth=2,
                learning_rate=0.2,
                loss_function="MultiClass",
                random_seed=self._random_state,
                verbose=False,
                allow_writing_files=False,
                thread_count=1,
            )
            try:
                model.fit(features, labels)
                return model
            except Exception:
                pass
        from sklearn.ensemble import HistGradientBoostingClassifier

        model = HistGradientBoostingClassifier(
            max_iter=self._iterations,
            max_depth=2,
            learning_rate=0.2,
            random_state=self._random_state,
        )
        model.fit(features, labels)
        return model
