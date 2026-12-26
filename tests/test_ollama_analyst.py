import json
import unittest
from dataclasses import replace
from datetime import date, timedelta
from unittest.mock import patch

from services.ml_benchmark import (
    MIN_BENCHMARK_OBSERVATIONS,
    MODEL_NAMES,
    walk_forward_benchmark,
)
from services.ollama_analyst import (
    AnalystResult,
    benchmark_report_json,
    benchmark_report_payload,
    deterministic_analysis,
    generate_analysis,
    select_ollama_model,
)


def _sample_report():
    first_date = date(2024, 1, 1)
    codes = ["007", "041", "203", "007", "110"]
    rows = [
        {
            "draw_date": first_date + timedelta(days=index),
            "prize_3up": codes[index % len(codes)],
        }
        for index in range(18)
    ]
    return walk_forward_benchmark(rows, min_history=4, rolling_window=3)


GOOD_MODEL = {
    "name": "qwen2.5:1.5b",
    "capabilities": ["completion"],
    "details": {"parameter_size": "1.5B"},
}
SMALL_MODEL = {
    "name": "smollm2:135m",
    "capabilities": ["completion"],
    "details": {"parameter_size": "134.52M"},
}
OCR_MODEL = {
    "name": "hf.co/pndaza/surya-ocr-burmese-8bit-GGUF:Q8_0",
    "capabilities": ["completion", "vision"],
    "details": {"parameter_size": "632M"},
}


class OllamaAnalystTests(unittest.TestCase):
    def test_payload_is_json_serializable_and_excludes_audit_rows(self):
        report = _sample_report()

        payload = benchmark_report_payload(report)
        serialized = benchmark_report_json(report)

        self.assertEqual(payload["observations"], report.observations)
        self.assertEqual(
            payload["minimum_held_out_draws"],
            MIN_BENCHMARK_OBSERVATIONS,
        )
        self.assertFalse(payload["sample_sufficient"])
        self.assertEqual(payload["conclusion"], "insufficient_draws")
        self.assertEqual(payload["nominal_above_chance"], [])
        self.assertEqual(payload["nominal_below_chance"], [])
        self.assertEqual(
            payload["first_test_date"],
            report.first_test_date.isoformat(),
        )
        self.assertEqual(
            payload["last_test_date"],
            report.last_test_date.isoformat(),
        )
        self.assertEqual(set(payload["models"]), set(MODEL_NAMES))
        self.assertEqual(payload["top_k_values"], [10, 25, 50, 100])
        self.assertIn(
            payload["conclusion"],
            {
                "inconclusive",
                "nominal_above_chance_uncorrected",
                "nominal_below_chance_no_edge",
                "insufficient_draws",
            },
        )
        self.assertNotIn("audit_rows", payload)
        self.assertTrue(
            any(
                "not a prediction" in caveat.lower()
                for caveat in payload["caveats"]
            )
        )
        self.assertTrue(
            any(
                "at least 30 held-out draws" in caveat
                for caveat in payload["caveats"]
            )
        )
        decoded = json.loads(serialized)
        self.assertEqual(decoded["models"]["uniform_random"]["mrr"], 0.007485)

    def test_deterministic_analysis_is_burmese_and_uses_only_report_data(self):
        report = _sample_report()

        text = deterministic_analysis(report)

        self.assertIn("Uniform baseline", text)
        self.assertIn("Heuristic", text)
        self.assertIn("Statistical ML", text)
        self.assertIn("Logistic ML", text)
        self.assertIn("prediction", text)
        self.assertIn("အကဲမဖြတ်ရသေးပါ", text)
        self.assertIn("verdict unavailable: insufficient held-out draws", text)
        self.assertIn(f"{report.results['uniform_random'].log_loss:.4f}", text)
        self.assertTrue(any("\u1000" <= ch <= "\u109f" for ch in text))

    def test_deterministic_analysis_labels_below_chance_no_edge(self):
        report = replace(
            _sample_report(),
            observations=MIN_BENCHMARK_OBSERVATIONS,
        )
        neutral_results = {
            name: replace(
                metrics,
                z_scores={k: 0.0 for k in metrics.z_scores},
                p_values={k: 1.0 for k in metrics.p_values},
            )
            for name, metrics in report.results.items()
        }
        below_metrics = replace(
            neutral_results["logistic_ml"],
            z_scores={
                **neutral_results["logistic_ml"].z_scores,
                50: -2.2,
            },
            p_values={
                **neutral_results["logistic_ml"].p_values,
                50: 0.028,
            },
        )
        below_report = replace(
            report,
            results={
                **neutral_results,
                "logistic_ml": below_metrics,
            },
        )

        text = deterministic_analysis(below_report)

        self.assertIn("nominal below chance at K=50 (no edge)", text)
        self.assertIn("above-chance edge မရှိပါ", text)
        self.assertNotIn("nominal above chance", text)

    def test_select_model_rejects_tiny_and_ocr_models(self):
        self.assertIsNone(select_ollama_model([SMALL_MODEL, OCR_MODEL]))
        self.assertEqual(select_ollama_model([OCR_MODEL, GOOD_MODEL]), "qwen2.5:1.5b")
        self.assertIsNone(select_ollama_model([]))

    def test_generate_analysis_falls_back_when_ollama_unreachable(self):
        report = _sample_report()

        with patch(
            "services.ollama_analyst.list_ollama_models",
            return_value=[],
        ):
            result = generate_analysis(report)

        self.assertIsInstance(result, AnalystResult)
        self.assertEqual(result.source, "fallback")
        self.assertIsNone(result.model)
        self.assertEqual(result.text, deterministic_analysis(report))
        self.assertIn("not reachable", result.warning)
        self.assertIn("deterministic summary", result.warning)

    def test_generate_analysis_falls_back_when_no_suitable_model(self):
        report = _sample_report()

        with patch(
            "services.ollama_analyst.list_ollama_models",
            return_value=[SMALL_MODEL, OCR_MODEL],
        ):
            result = generate_analysis(report)

        self.assertEqual(result.source, "fallback")
        self.assertEqual(result.text, deterministic_analysis(report))
        self.assertIn("no suitable completion model", result.warning)
        self.assertIn("OLLAMA_MODEL", result.warning)

    def test_generate_analysis_uses_selected_model_for_burmese_output(self):
        report = _sample_report()
        burmese = (
            "• ဤရလဒ်သည် သမိုင်းဒေတာကို လေ့လာသည့် baseline comparison "
            "သာဖြစ်ပြီး prediction မဟုတ်ပါ။"
        )

        with (
            patch(
                "services.ollama_analyst.list_ollama_models",
                return_value=[SMALL_MODEL, GOOD_MODEL],
            ),
            patch(
                "services.ollama_analyst._ollama_generate",
                return_value=burmese,
            ) as generate,
        ):
            result = generate_analysis(report, base_url="http://localhost:11434")

        self.assertEqual(result.source, "ollama")
        self.assertEqual(result.model, "qwen2.5:1.5b")
        self.assertEqual(result.text, burmese)
        self.assertIsNone(result.warning)
        generate.assert_called_once()
        args = generate.call_args.args
        self.assertEqual(args[0], "qwen2.5:1.5b")
        self.assertIn('"observations"', args[1])
        self.assertIn("Burmese", args[1])
        self.assertIn("not a prediction", args[1])

    def test_generate_analysis_falls_back_on_non_burmese_response(self):
        report = _sample_report()

        with (
            patch(
                "services.ollama_analyst.list_ollama_models",
                return_value=[GOOD_MODEL],
            ),
            patch(
                "services.ollama_analyst._ollama_generate",
                return_value="kya kya kya kya",
            ),
        ):
            result = generate_analysis(report)

        self.assertEqual(result.source, "fallback")
        self.assertEqual(result.text, deterministic_analysis(report))
        self.assertIn("not usable Burmese text", result.warning)

    def test_generate_analysis_falls_back_on_request_error(self):
        report = _sample_report()

        with (
            patch(
                "services.ollama_analyst.list_ollama_models",
                return_value=[GOOD_MODEL],
            ),
            patch(
                "services.ollama_analyst._ollama_generate",
                side_effect=RuntimeError("connection refused"),
            ),
        ):
            result = generate_analysis(report)

        self.assertEqual(result.source, "fallback")
        self.assertIn("Ollama request failed", result.warning)

    def test_generate_analysis_respects_explicit_model_and_disable_switch(self):
        report = _sample_report()

        with patch(
            "services.ollama_analyst.list_ollama_models",
            return_value=[GOOD_MODEL],
        ):
            missing = generate_analysis(report, model="not-installed:7b")

        self.assertEqual(missing.source, "fallback")
        self.assertIn("was not found", missing.warning)

        disabled = generate_analysis(report, use_ollama=False)
        self.assertEqual(disabled.source, "fallback")
        self.assertIn("disabled", disabled.warning)


if __name__ == "__main__":
    unittest.main()
