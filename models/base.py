"""Shared base for per-digit tree/boosting rankers used by the benchmark."""

from abc import ABC, abstractmethod
from typing import List, Sequence

import numpy as np


CODE_COUNT = 1000
CLASS_COUNT = 10
DIGIT_TABLE = np.array(
    [[int(digit) for digit in f"{code:03d}"] for code in range(CODE_COUNT)],
    dtype=int,
)


class _ConstantModel:
    def __init__(self, label: int) -> None:
        self.classes_ = np.array([label], dtype=int)

    def predict_proba(self, features: np.ndarray) -> np.ndarray:
        return np.ones((features.shape[0], 1), dtype=float)


class _EncodedModel:
    def __init__(self, model, classes: np.ndarray) -> None:
        self._model = model
        self.classes_ = np.asarray(classes, dtype=int)

    def predict_proba(self, features: np.ndarray) -> np.ndarray:
        return self._model.predict_proba(features)


class DigitRanker(ABC):
    def __init__(
        self,
        retrain_interval: int = 100,
        max_training_rows: int = 150,
    ) -> None:
        self._retrain_interval = retrain_interval
        self._max_training_rows = max_training_rows
        self._features: List[List[np.ndarray]] = [[], [], []]
        self._labels: List[List[int]] = [[], [], []]
        self._models: List[object] = [None, None, None]
        self._pending_count = 0
        self._fitted = False

    @property
    def retrain_interval(self) -> int:
        return self._retrain_interval

    @abstractmethod
    def _fit_model(self, features: np.ndarray, labels: np.ndarray):
        raise NotImplementedError

    def _retrain(self) -> None:
        for position in range(3):
            rows = self._features[position]
            if not rows:
                continue
            if len(rows) > self._max_training_rows:
                rows = rows[-self._max_training_rows :]
                label_rows = self._labels[position][-self._max_training_rows :]
            else:
                label_rows = self._labels[position]
            features = np.vstack(rows)
            labels = np.asarray(label_rows, dtype=int)
            unique = np.unique(labels)
            if len(unique) < 2:
                self._models[position] = _ConstantModel(int(unique[0]))
            else:
                encoded = np.searchsorted(unique, labels)
                self._models[position] = _EncodedModel(
                    self._fit_model(features, encoded),
                    unique,
                )
        self._fitted = True
        self._pending_count = 0

    def update(self, feature_rows: np.ndarray, actual_code: int) -> None:
        digits = [int(digit) for digit in f"{actual_code:03d}"]
        for position in range(3):
            self._features[position].append(feature_rows[position])
            self._labels[position].append(digits[position])
        self._pending_count += 1
        if self._pending_count >= self._retrain_interval:
            self._retrain()

    def flush(self) -> None:
        if self._pending_count > 0:
            self._retrain()

    def _predict_probabilities_batch(
        self,
        model,
        features_stack: np.ndarray,
    ) -> np.ndarray:
        probabilities = model.predict_proba(features_stack)
        full = np.zeros(
            (features_stack.shape[0], CLASS_COUNT),
            dtype=float,
        )
        for column, label in enumerate(model.classes_):
            full[:, int(label)] = probabilities[:, column]
        return full

    def _predict_probabilities(self, model, feature: np.ndarray) -> np.ndarray:
        return self._predict_probabilities_batch(
            model,
            feature.reshape(1, -1),
        )[0]

    def _normalized_log_probs(self, probabilities: np.ndarray) -> np.ndarray:
        clipped = np.clip(probabilities, 1e-12, 1.0)
        totals = clipped.sum(axis=-1, keepdims=True)
        normalized = np.divide(
            clipped,
            totals,
            out=np.full_like(clipped, 0.1),
            where=totals > 0,
        )
        return np.log(normalized)

    def decision_scores(self, feature_rows: np.ndarray) -> List[float]:
        return self.decision_scores_batch([feature_rows])[0]

    def decision_scores_batch(
        self,
        feature_rows: Sequence[np.ndarray],
    ) -> List[List[float]]:
        if not self._fitted or not feature_rows:
            return [[0.0] * CODE_COUNT for _ in feature_rows]
        log_probs = []
        for position in range(3):
            stack = np.vstack([rows[position] for rows in feature_rows])
            probabilities = self._predict_probabilities_batch(
                self._models[position],
                stack,
            )
            log_probs.append(self._normalized_log_probs(probabilities))
        scores = (
            log_probs[0][:, DIGIT_TABLE[:, 0]]
            + log_probs[1][:, DIGIT_TABLE[:, 1]]
            + log_probs[2][:, DIGIT_TABLE[:, 2]]
        )
        return scores.tolist()
