import unittest

import numpy as np

import god_v9_models


class TestGodV9Models(unittest.TestCase):
    KEYS = ("attention", "bayes", "hsmm", "gp", "ensemble")

    def assert_distribution(self, dist, shape=(6, 10), atol=1e-5):
        arr = np.asarray(dist)
        self.assertEqual(arr.shape, shape)
        self.assertTrue(np.all(np.isfinite(arr)))
        self.assertTrue(np.all(arr >= 0.0))
        np.testing.assert_allclose(arr.sum(axis=-1), 1.0, rtol=0.0, atol=atol)

    def assert_models(self, models, batch_size, atol=1e-5):
        self.assertEqual(set(models), set(self.KEYS))
        for key in self.KEYS:
            arr = np.asarray(models[key])
            self.assertEqual(arr.shape, (batch_size, 6, 10))
            self.assertTrue(np.all(np.isfinite(arr)))
            self.assertTrue(np.all(arr >= 0.0))
            np.testing.assert_allclose(arr.sum(axis=-1), 1.0, rtol=0.0, atol=atol)

    def test_fit_twelve_entries(self):
        result = god_v9_models.fit(["123456"] * 12)
        self.assertEqual(set(result), {"models", "trials", "diagnostics", "evidence"})
        self.assertEqual(set(result["models"]), set(self.KEYS))
        for key in self.KEYS:
            self.assertEqual(np.asarray(result["models"][key]).shape, (6, 10))
            self.assert_distribution(result["models"][key], shape=(6, 10), atol=1e-6)
        self.assertIsInstance(result["evidence"], bool)
        self.assertEqual(result["diagnostics"]["n"], 12)
        self.assertEqual(result["diagnostics"]["validation_rows"], 6)
        self.assertEqual(set(result["diagnostics"]["meta_weights"]), set(god_v9_models._CAND))
        self.assertIsInstance(result["trials"], list)
        self.assertGreaterEqual(len(result["trials"]), len(god_v9_models._CAND))
        for trial in result["trials"]:
            self.assertIsInstance(trial["name"], str)
            self.assertTrue(np.isfinite(trial["score"]))

    def test_fit_fallback_for_short_histories(self):
        for n in range(12):
            with self.subTest(n=n):
                result = god_v9_models.fit(["123456"] * n)
                self.assertFalse(result["evidence"])
                self.assertEqual(result["diagnostics"]["n"], n)
                self.assertEqual(result["diagnostics"]["validation_rows"], 0)
                for key in god_v9_models._CAND:
                    self.assertEqual(result["diagnostics"]["meta_weights"][key], 0.25)
                for key in self.KEYS:
                    arr = np.asarray(result["models"][key])
                    self.assertEqual(arr.shape, (6, 10))
                    np.testing.assert_allclose(arr, 0.1, rtol=0.0, atol=1e-12)
                self.assertEqual([t["name"] for t in result["trials"][:4]], list(god_v9_models._CAND))
                for trial in result["trials"][:4]:
                    self.assertEqual(trial["score"], 0.0)

    def test_batch_fallback_for_short_sequences(self):
        rng = np.random.default_rng(1234)
        for t in range(12):
            with self.subTest(t=t):
                x = rng.integers(0, 10, size=(2, t, 6), dtype=np.int16)
                models, flags = god_v9_models.batch(x)
                self.assertEqual(np.asarray(flags).shape, (2,))
                self.assertFalse(np.any(flags))
                self.assertEqual(set(models), set(self.KEYS))
                for key in self.KEYS:
                    arr = np.asarray(models[key])
                    self.assertEqual(arr.shape, (2, 6, 10))
                    np.testing.assert_allclose(arr, 0.1, rtol=0.0, atol=1e-12)

    def test_all_ten_last_digits(self):
        for digit in range(10):
            with self.subTest(digit=digit):
                x = np.zeros((2, 12, 6), dtype=np.int16)
                for t in range(11):
                    x[:, t, :] = (t + np.arange(6)) % 10
                x[:, -1, :] = digit
                raw = god_v9_models._raw(x)
                self.assert_models(raw, batch_size=2)
                models, flags = god_v9_models.batch(x)
                self.assertEqual(np.asarray(flags).shape, (2,))
                self.assert_models(models, batch_size=2)
                result = god_v9_models.fit(["12345" + str(digit)] * 12)
                for key in self.KEYS:
                    self.assert_distribution(result["models"][key], shape=(6, 10), atol=1e-6)

    def test_batched_matches_single(self):
        rng = np.random.default_rng(9876)
        x_raw = rng.integers(0, 10, size=(3, 15, 6), dtype=np.int16)
        batched_raw = god_v9_models._raw(x_raw)
        for i in range(x_raw.shape[0]):
            single_raw = god_v9_models._raw(x_raw[i:i + 1])
            for key in self.KEYS:
                np.testing.assert_allclose(
                    batched_raw[key][i], single_raw[key][0], rtol=1e-5, atol=1e-6
                )

        x_batch = rng.integers(0, 10, size=(3, 20, 6), dtype=np.int16)
        batched_models, batched_flags = god_v9_models.batch(x_batch)
        for i in range(x_batch.shape[0]):
            single_models, single_flags = god_v9_models.batch(x_batch[i:i + 1])
            self.assertEqual(bool(batched_flags[i]), bool(single_flags[0]))
            for key in self.KEYS:
                np.testing.assert_allclose(
                    batched_models[key][i], single_models[key][0], rtol=1e-5, atol=1e-6
                )

    def test_probability_sums(self):
        rng = np.random.default_rng(2468)
        for t in (1, 2, 7, 12, 20):
            with self.subTest(t=t):
                x = rng.integers(0, 10, size=(2, t, 6), dtype=np.int16)
                self.assert_models(god_v9_models._raw(x), batch_size=2)
                models, _ = god_v9_models.batch(x)
                self.assert_models(models, batch_size=2)

    def test_invalid_history_input(self):
        bad_histories = [
            "12345",
            "1234567",
            "12345a",
            "",
            123456,
            None,
            b"123456",
            bytearray(b"123456"),
            ["12345"],
            ["123456", "12345x"],
            [123456],
            [b"123456"],
            ["123456", None],
        ]
        for bad in bad_histories:
            with self.subTest(bad=repr(bad)):
                with self.assertRaises(ValueError):
                    god_v9_models.fit(bad)

    def test_invalid_model_input_shape(self):
        bad_inputs = [
            np.zeros((6,), dtype=np.int16),
            np.zeros((1, 6), dtype=np.int16),
            np.zeros((1, 6, 5), dtype=np.int16),
            np.zeros((1, 2, 6, 1), dtype=np.int16),
        ]
        for x in bad_inputs:
            with self.subTest(shape=x.shape):
                with self.assertRaises(ValueError):
                    god_v9_models._raw(x)
                with self.assertRaises(ValueError):
                    god_v9_models.batch(x)


if __name__ == "__main__":
    unittest.main()
