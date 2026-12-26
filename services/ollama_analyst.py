"""Optional local Ollama analyst layer with a deterministic Burmese fallback."""

import json
import os
import re
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from services.ml_benchmark import (
    CODE_COUNT,
    MIN_BENCHMARK_OBSERVATIONS,
    MODEL_NAMES,
    TOP_K_VALUES,
    BenchmarkReport,
)


DEFAULT_BASE_URL = "http://127.0.0.1:11434"
BASE_URL_ENV_VAR = "OLLAMA_BASE_URL"
MODEL_ENV_VAR = "OLLAMA_MODEL"
MIN_AUTO_MODEL_PARAMETERS_B = 0.5
_EXCLUDED_MODEL_KEYWORDS = ("ocr", "surya", "vision", "embed", "nomic")
_RANKER_LABELS = {
    "heuristic": "Heuristic",
    "statistical_ml": "Statistical ML",
    "logistic_ml": "Logistic ML",
    "random_forest": "Random Forest",
    "xgboost": "XGBoost",
    "catboost": "CatBoost",
}

_PROMPT_TEMPLATE = """You are a cautious data analyst writing for a Thai 3UP desktop app.
Read the benchmark JSON and write a concise Burmese (Myanmar language) analysis for the user.

Rules:
- Use ONLY numbers from the JSON; never invent numbers.
- If sample_sufficient is false, say clearly that too few held-out draws exist to judge any model; do not issue a model verdict.
- Clearly state this is historical exploratory analysis, not a prediction, not gambling advice, and not a win probability.
- State that p-values are uncorrected for multiple comparisons.
- If nothing beats the uniform baseline, say so plainly.
- If there is a nominal deviation, say whether it is above chance or below chance; a below-chance result has no edge.
- Do not recommend lottery numbers and do not make forecasts.
- Write 4 to 6 short bullet points in Burmese.

Benchmark JSON:
{payload}
"""


@dataclass(frozen=True)
class AnalystResult:
    text: str
    source: str
    model: Optional[str] = None
    warning: Optional[str] = None


def _metrics_payload(metrics: Any) -> Dict[str, Any]:
    return {
        "hit_rates_pct": {
            str(k): round(100 * metrics.hit_rates[k], 4) for k in TOP_K_VALUES
        },
        "log_loss": round(metrics.log_loss, 6),
        "brier_score": round(metrics.brier_score, 6),
        "mrr": round(metrics.mrr, 6),
        "z_scores": {
            str(k): round(metrics.z_scores[k], 4) for k in TOP_K_VALUES
        },
        "p_values": {
            str(k): round(metrics.p_values[k], 6) for k in TOP_K_VALUES
        },
        "pos_match2_pct": {
            str(k): round(
                100 * metrics.best_pos_match_at_k.get(k, 0.0),
                4,
            )
            for k in TOP_K_VALUES
        },
        "set_match2_pct": {
            str(k): round(
                100 * metrics.best_multiset_match_at_k.get(k, 0.0),
                4,
            )
            for k in TOP_K_VALUES
        },
    }


def _nominal_flags(report: BenchmarkReport) -> Dict[str, List[Dict[str, Any]]]:
    above: List[Dict[str, Any]] = []
    below: List[Dict[str, Any]] = []
    for name in MODEL_NAMES[1:]:
        metrics = report.results[name]
        for k in TOP_K_VALUES:
            if metrics.p_values[k] < 0.05:
                entry = {
                    "ranker": name,
                    "k": k,
                    "z": round(metrics.z_scores[k], 4),
                    "p": round(metrics.p_values[k], 6),
                }
                if metrics.z_scores[k] > 0:
                    above.append(entry)
                else:
                    below.append(entry)
    return {"above": above, "below": below}


def benchmark_report_payload(report: BenchmarkReport) -> Dict[str, Any]:
    sample_sufficient = report.observations >= MIN_BENCHMARK_OBSERVATIONS
    flags = (
        _nominal_flags(report)
        if sample_sufficient
        else {"above": [], "below": []}
    )
    if not sample_sufficient:
        conclusion = "insufficient_draws"
    elif flags["above"]:
        conclusion = "nominal_above_chance_uncorrected"
    elif flags["below"]:
        conclusion = "nominal_below_chance_no_edge"
    else:
        conclusion = "inconclusive"
    return {
        "title": "Thai 3UP historical walk-forward benchmark (exploratory only)",
        "observations": report.observations,
        "minimum_held_out_draws": MIN_BENCHMARK_OBSERVATIONS,
        "sample_sufficient": sample_sufficient,
        "first_test_date": report.first_test_date.isoformat(),
        "last_test_date": report.last_test_date.isoformat(),
        "top_k_values": list(TOP_K_VALUES),
        "code_count": CODE_COUNT,
        "conclusion": conclusion,
        "nominal_above_chance": flags["above"],
        "nominal_below_chance": flags["below"],
        "models": {
            name: _metrics_payload(report.results[name])
            for name in MODEL_NAMES
        },
        "caveats": [
            "Historical exploratory baseline comparison only.",
            "Not a prediction, not gambling advice, and not a win probability.",
            "Nominal p-values are uncorrected for multiple comparisons.",
            (
                f"A model must be tested across many prior draws before it can "
                f"be judged; at least {MIN_BENCHMARK_OBSERVATIONS} held-out "
                "draws are required for any verdict."
            ),
        ],
    }


def benchmark_report_json(report: BenchmarkReport) -> str:
    return json.dumps(
        benchmark_report_payload(report),
        ensure_ascii=False,
        indent=2,
    )


def deterministic_analysis(report: BenchmarkReport) -> str:
    payload = benchmark_report_payload(report)
    uniform = report.results["uniform_random"]
    lines = [
        "Historical benchmark အနှစ်ချုပ် (Ollama မလိုအပ်သော deterministic summary)",
        (
            f"• စမ်းသပ်ထားသည့် held-out draw: {report.observations} ခု "
            f"({report.first_test_date.isoformat()} → "
            f"{report.last_test_date.isoformat()}); K = 10/25/50/100"
        ),
        (
            "• Uniform baseline: "
            f"log-loss {uniform.log_loss:.4f}, "
            f"Brier {uniform.brier_score:.4f}, "
            f"MRR {uniform.mrr:.4f}"
        ),
    ]
    sample_sufficient = report.observations >= MIN_BENCHMARK_OBSERVATIONS
    if not sample_sufficient:
        lines.append(
            f"• သတိပြုရန်: held-out draw {report.observations} ခုသာ ရှိသေးသဖြင့် "
            f"(အနည်းဆုံး {MIN_BENCHMARK_OBSERVATIONS} ခု လိုအပ်သည်) "
            "မည်သည့် model ကိုမျှ အကဲမဖြတ်ရသေးပါ။"
        )
    for name in MODEL_NAMES[1:]:
        metrics = report.results[name]
        label = _RANKER_LABELS.get(name, name)
        above = (
            [
                k
                for k in TOP_K_VALUES
                if metrics.p_values[k] < 0.05 and metrics.z_scores[k] > 0
            ]
            if sample_sufficient
            else []
        )
        below = (
            [
                k
                for k in TOP_K_VALUES
                if metrics.p_values[k] < 0.05 and metrics.z_scores[k] < 0
            ]
            if sample_sufficient
            else []
        )
        notes = []
        if not sample_sufficient:
            notes.append(
                "verdict unavailable: insufficient held-out draws"
            )
        if above:
            notes.append(
                "nominal above chance at K="
                + ",".join(str(k) for k in above)
                + " (uncorrected)"
            )
        if below:
            notes.append(
                "nominal below chance at K="
                + ",".join(str(k) for k in below)
                + " (no edge)"
            )
        if not notes:
            notes.append("no nominal deviation (p≥0.05)")
        lines.append(
            f"• {label}: "
            f"Hit@10 {100 * metrics.hit_rates[10]:.2f}%, "
            f"Hit@50 {100 * metrics.hit_rates[50]:.2f}%, "
            f"log-loss {metrics.log_loss:.4f}, "
            f"Brier {metrics.brier_score:.4f}, "
            f"MRR {metrics.mrr:.4f}; "
            + "; ".join(notes)
        )
    if payload["conclusion"] == "insufficient_draws":
        verdict = (
            f"အကျဉ်းချုပ်: နမူနာအရေအတွက် မလုံလောက်သေးပါ — draw "
            f"{report.observations} ခုသာ ရှိသေးသဖြင့် (အနည်းဆုံး "
            f"{MIN_BENCHMARK_OBSERVATIONS} ခု လိုအပ်သည်) model များကို "
            "အကဲမဖြတ်ရသေးပါ။ draw များစွာပေါ်တွင် စမ်းသပ်ပြီးမှသာ "
            "ဆုံးဖြတ်သင့်သည်။"
        )
    elif payload["conclusion"] == "nominal_above_chance_uncorrected":
        verdict = (
            "အကျဉ်းချုပ်: nominal above-chance deviation ရှိသော်လည်း "
            "multiple comparisons မပြုပြင်ရသေးသဖြင့် exploratory သာဖြစ်ပြီး "
            "independent validation လိုအပ်သည်။"
        )
    elif payload["conclusion"] == "nominal_below_chance_no_edge":
        verdict = (
            "အကျဉ်းချုပ်: above-chance edge မရှိပါ; တစ်ချို့ရလဒ်များသည် "
            "nominal below chance သာဖြစ်သည် (no edge)။"
        )
    else:
        verdict = (
            "အကျဉ်းချုပ်: မည်သည့် ranker မျှ uniform baseline ကို "
            "သိသိသာသာ မဖြတ်နိုင်ပါ — INCONCLUSIVE။"
        )
    lines.append(verdict)
    lines.append(
        "ဤစာသားသည် သမိုင်းဒေတာကို လေ့လာသည့် baseline comparison သာဖြစ်ပြီး "
        "prediction သို့မဟုတ် ထီကစားရန် အကြံပြုချက် မဟုတ်ပါ။"
    )
    return "\n".join(lines)


def _resolve_base_url(base_url: Optional[str]) -> str:
    return (
        base_url
        or os.environ.get(BASE_URL_ENV_VAR)
        or DEFAULT_BASE_URL
    ).rstrip("/")


def _request_json(
    url: str,
    payload: Optional[Dict[str, Any]] = None,
    timeout: float = 3.0,
) -> Dict[str, Any]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"} if data is not None else {}
    request = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def list_ollama_models(
    base_url: Optional[str] = None,
    timeout: float = 3.0,
) -> List[Dict[str, Any]]:
    base = _resolve_base_url(base_url)
    try:
        body = _request_json(f"{base}/api/tags", timeout=timeout)
    except Exception:
        return []
    models = body.get("models", [])
    if not isinstance(models, list):
        return []
    return [model for model in models if isinstance(model, dict)]


def _parameter_size_billions(model_info: Dict[str, Any]) -> float:
    details = model_info.get("details") or {}
    size = str(details.get("parameter_size", "")).strip().upper()
    match = re.match(r"([0-9]+(?:\.[0-9]+)?)\s*([MB])", size)
    if not match:
        return 0.0
    value = float(match.group(1))
    return value / 1000.0 if match.group(2) == "M" else value


def select_ollama_model(
    models: List[Dict[str, Any]],
) -> Optional[str]:
    for info in models:
        name = str(info.get("name") or info.get("model") or "")
        lower_name = name.lower()
        capabilities = info.get("capabilities") or []
        if "completion" not in capabilities:
            continue
        if any(keyword in lower_name for keyword in _EXCLUDED_MODEL_KEYWORDS):
            continue
        if _parameter_size_billions(info) < MIN_AUTO_MODEL_PARAMETERS_B:
            continue
        return name
    return None


def _contains_burmese(text: str, minimum: int = 5) -> bool:
    count = sum(1 for character in text if "\u1000" <= character <= "\u109f")
    return count >= minimum


def _ollama_generate(
    model: str,
    prompt: str,
    base_url: str,
    timeout: float,
) -> str:
    body = _request_json(
        f"{base_url}/api/generate",
        {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.2, "num_predict": 400},
        },
        timeout=timeout,
    )
    return str(body.get("response", ""))


def generate_analysis(
    report: BenchmarkReport,
    *,
    model: Optional[str] = None,
    base_url: Optional[str] = None,
    timeout: float = 60.0,
    use_ollama: bool = True,
) -> AnalystResult:
    fallback = deterministic_analysis(report)
    if not use_ollama:
        return AnalystResult(
            fallback,
            "fallback",
            None,
            "Ollama analysis disabled; showing deterministic summary.",
        )
    base = _resolve_base_url(base_url)
    models = list_ollama_models(base, timeout=3.0)
    if not models:
        return AnalystResult(
            fallback,
            "fallback",
            None,
            f"Local Ollama service is not reachable at {base}; "
            "showing deterministic summary.",
        )
    requested = model or os.environ.get(MODEL_ENV_VAR)
    if requested:
        available_names = {
            str(info.get("name") or info.get("model") or "")
            for info in models
        }
        if requested not in available_names:
            return AnalystResult(
                fallback,
                "fallback",
                None,
                f"Configured Ollama model '{requested}' was not found at "
                f"{base}; showing deterministic summary.",
            )
        selected = requested
    else:
        selected = select_ollama_model(models)
        if not selected:
            return AnalystResult(
                fallback,
                "fallback",
                None,
                "Ollama is running, but no suitable completion model "
                "(>=0.5B parameters, non-OCR) was found. Set OLLAMA_MODEL to "
                "a chat-capable model; showing deterministic summary.",
            )
    prompt = _PROMPT_TEMPLATE.format(
        payload=benchmark_report_json(report)
    )
    try:
        response = _ollama_generate(selected, prompt, base, timeout)
    except Exception as error:
        return AnalystResult(
            fallback,
            "fallback",
            None,
            f"Ollama request failed ({error}); showing deterministic summary.",
        )
    response = response.strip()
    if not response:
        return AnalystResult(
            fallback,
            "fallback",
            None,
            "Ollama returned an empty response; showing deterministic summary.",
        )
    if not _contains_burmese(response):
        return AnalystResult(
            fallback,
            "fallback",
            None,
            "Ollama response was not usable Burmese text; showing "
            "deterministic summary. Try a larger Burmese-capable model via "
            "OLLAMA_MODEL.",
        )
    return AnalystResult(response, "ollama", selected, None)
