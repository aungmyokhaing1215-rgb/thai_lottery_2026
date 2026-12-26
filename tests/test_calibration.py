import math
import unittest

from services.calibration import (
    distribution_entropy,
    fit_temperature,
    uniform_top_k_mass,
)


class CalibrationTests(unittest.TestCase):
    def test_fit_temperature_softens_overconfident_scores(self):
        score_rows = []
        labels = []
        for index in range(40):
            actual = index % 10
            scores = [5.0] * 1000
            scores[actual] = 0.0
            score_rows.append(scores)
            labels.append(actual)

        temperature = fit_temperature(score_rows, labels)

        self.assertGreater(temperature, 1.0)
        self.assertLessEqual(temperature, 50.0)
        raw_loss = self._mean_nll(score_rows, labels, 1.0)
        calibrated_loss = self._mean_nll(score_rows, labels, temperature)
        self.assertLess(calibrated_loss, raw_loss)

    @staticmethod
    def _mean_nll(score_rows, labels, scale):
        total = 0.0
        for scores, actual in zip(score_rows, labels):
            scaled = [score / scale for score in scores]
            maximum = max(scaled)
            weights = [math.exp(value - maximum) for value in scaled]
            z = sum(weights)
            total -= math.log(weights[actual] / z)
        return total / len(score_rows)

    def test_fit_temperature_fallback_for_invalid_inputs(self):
        self.assertEqual(fit_temperature([], []), 1.0)
        self.assertEqual(fit_temperature([[1.0, 2.0]], [0]), 1.0)

    def test_entropy_and_uniform_mass_helpers(self):
        self.assertAlmostEqual(distribution_entropy([1.0]), 0.0)
        self.assertAlmostEqual(
            distribution_entropy([0.25, 0.25, 0.25, 0.25]),
            math.log(4),
        )
        self.assertEqual(distribution_entropy([1.0, 0.0]), 0.0)
        self.assertAlmostEqual(uniform_top_k_mass(10, 1000), 0.01)
        self.assertAlmostEqual(uniform_top_k_mass(50, 1000), 0.05)


if __name__ == "__main__":
    unittest.main()
