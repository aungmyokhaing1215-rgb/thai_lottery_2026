"""Audit prospective V10 forecasts and summarize settled V10 outcomes.

This module deliberately only reads frozen forecasts/results.  It never opens a
connection, writes a table, or touches anything outside the database handle
passed to :func:`summary`.
"""
import json
import math

import numpy as np

try:
    import llm_god_v5 as v5
except Exception:  # a lazy import below keeps audit() usable with stubs
    v5 = None

VERSION = "llm-god-v10"
ABLATED = ("v2", "v3")
_EPS = 1e-12


def _decode(raw):
    if isinstance(raw, (tuple, list)):
        raw = raw[0] if raw else None
    if isinstance(raw, bytes):
        raw = raw.decode("utf8", "replace")
    if raw is not None and not isinstance(raw, dict) and hasattr(raw, "keys"):
        try:
            raw = dict(raw)
        except Exception:
            pass
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except ValueError:
            return None
    return raw


def _actual(value):
    if isinstance(value, (tuple, list)):
        if len(value) == 1:
            value = value[0]
        else:
            value = "".join(str(part) for part in value)
    if isinstance(value, bytes):
        value = value.decode("utf8", "replace")
    if value is None:
        return None
    value = str(value)
    if len(value) == 6 and all(ch in "0123456789" for ch in value):
        return value
    return None


def _numbers(nums):
    if (isinstance(nums, (list, tuple)) and len(nums) == 5
            and all(isinstance(n, str) and len(n) == 6
                    and all(ch in "0123456789" for ch in n) for n in nums)):
        return list(nums)
    return None


def _laplace(nums):
    """The V10 source smoothing model: one count per digit plus observed."""
    p = np.ones((6, 10), float)
    for n in nums:
        for i, ch in enumerate(n):
            p[i, int(ch)] += 1.0
    return p / p.sum(axis=1, keepdims=True)


def _probs(value):
    if isinstance(value, str):
        value = _decode(value)
    try:
        p = np.asarray(value, float)
    except (TypeError, ValueError):
        return None
    if p.shape != (6, 10) or not np.all(np.isfinite(p)):
        return None
    return p


def _inputs(frozen):
    raw = frozen.get("inputs") if isinstance(frozen, dict) else None
    if isinstance(raw, str):
        raw = _decode(raw)
    if not isinstance(raw, dict):
        return None
    out = {}
    for name, nums in raw.items():
        nums = _numbers(nums)
        if nums is not None:
            out[str(name)] = nums
    return out


def _weight_map(frozen):
    raw = frozen.get("weights") if isinstance(frozen, dict) else None
    if isinstance(raw, str):
        raw = _decode(raw)
    if not isinstance(raw, dict):
        return {}
    out = {}
    for name, weight in raw.items():
        try:
            w = float(weight)
        except (TypeError, ValueError):
            continue
        if math.isfinite(w) and w > 0:
            out[str(name)] = w
    return out


def _normalized_weights(weight_map, names):
    names = list(names)
    raw = {k: float(weight_map.get(k, 0.0)) for k in names}
    total = sum(raw.values())
    if not math.isfinite(total) or total <= 0:
        return {k: 1.0 / len(names) for k in names}
    return {k: raw[k] / total for k in names}


def _mixture(inputs, weights):
    out = np.zeros((6, 10), float)
    for name, weight in weights.items():
        if name in inputs and weight:
            out += weight * _laplace(inputs[name])
    total = out.sum(axis=1, keepdims=True)
    return out / total


def _log_loss(probs, digits):
    return float(-sum(math.log(max(float(probs[i, int(ch)]), _EPS))
                      for i, ch in enumerate(digits)))


def _brier(probs, digits):
    onehot = np.zeros((6, 10), float)
    for i, ch in enumerate(digits):
        onehot[i, int(ch)] = 1.0
    # Mean over the six independent digit predictions, summed over classes.
    return float(np.mean(np.sum((probs - onehot) ** 2, axis=1)))


def _confidence(probs, digits):
    conf = np.max(probs, axis=1)
    correct = np.argmax(probs, axis=1) == np.asarray([int(c) for c in digits])
    return conf.astype(float), correct.astype(bool)


def _ece(confidences, correct, bins=10):
    conf = np.asarray(confidences, float)
    good = np.asarray(correct, bool).astype(float)
    if conf.size == 0:
        return None
    bins = int(bins)
    ece = 0.0
    for b in range(bins):
        idx = np.minimum((conf * bins).astype(int), bins - 1)
        mask = idx == b
        count = int(mask.sum())
        if count:
            gap = abs(float(good[mask].mean()) - float(conf[mask].mean()))
            ece += (count / float(conf.size)) * gap
    return float(ece)


def _rank(probs, seed, actual):
    global v5
    if v5 is None:
        import importlib
        v5 = importlib.import_module("llm_god_v5")
    return int(v5.search(probs, seed, actual))


def _source_metrics(inputs, digits, actual):
    result = {}
    for name, nums in inputs.items():
        probs = _laplace(nums)
        loss = _log_loss(probs, digits)
        hit = actual in set(nums)
        actual_probability = float(np.prod([
            max(float(probs[i, int(ch)]), _EPS)
            for i, ch in enumerate(digits)
        ]))
        result[name] = {
            "log_loss": loss,
            "logloss": loss,
            "loss": loss,
            "hit": bool(hit),
            "hits": int(bool(hit)),
            "actual_probability": actual_probability,
            "probability": actual_probability,
        }
    return result


def audit(frozen, actual):
    """Audit one frozen V10 forecast against a six-digit actual result.

    Full probabilities are taken from the frozen V10 forecast.  The noLLM
    ablation removes v2/v3, renormalizes the remaining frozen source weights,
    and rebuilds their Laplace mixture from the frozen inputs.
    """
    frozen = _decode(frozen)
    if not isinstance(frozen, dict):
        raise ValueError("invalid frozen V10 forecast")
    actual_text = _actual(actual)
    if actual_text is None:
        raise ValueError("actual must be a six-digit string")
    digits = [int(ch) for ch in actual_text]

    inputs = _inputs(frozen) or {}
    weights = _weight_map(frozen)
    all_names = list(inputs.keys())

    full_probs = _probs(frozen.get("probs"))
    if full_probs is None:
        if not all_names:
            raise ValueError("frozen V10 forecast has no probabilities or inputs")
        full_probs = _mixture(inputs, _normalized_weights(weights, all_names))

    kept = [name for name in all_names if name not in ABLATED]
    if kept:
        no_weights = _normalized_weights(weights, kept)
        no_probs = _mixture({k: inputs[k] for k in kept}, no_weights)
    else:
        no_weights = {}
        no_probs = full_probs.copy()

    full_loss = _log_loss(full_probs, digits)
    no_loss = _log_loss(no_probs, digits)
    gain = float(no_loss - full_loss)

    full_conf, full_correct = _confidence(full_probs, digits)
    no_conf, no_correct = _confidence(no_probs, digits)
    confidence = float(np.mean(full_conf))
    accuracy = float(np.mean(full_correct))
    gap = float(abs(confidence - accuracy))
    draw_ece = _ece(full_conf, full_correct)
    brier = _brier(full_probs, digits)
    no_brier = _brier(no_probs, digits)

    seed = frozen.get("seed")
    rank = _rank(full_probs, seed, actual_text)
    numbers = _numbers(frozen.get("numbers"))
    hit = bool(actual_text in numbers) if numbers is not None else bool(rank <= 5)

    sources = _source_metrics(inputs, digits, actual_text)
    source_losses = {name: metrics["log_loss"] for name, metrics in sources.items()}
    source_hits = {name: metrics["hit"] for name, metrics in sources.items()}

    return {
        "version": VERSION,
        "actual": actual_text,
        "full_log_loss": full_loss,
        "full_logloss": full_loss,
        "log_loss": full_loss,
        "noLLM_log_loss": no_loss,
        "no_llm_log_loss": no_loss,
        "noLLM_logloss": no_loss,
        "no_llm_logloss": no_loss,
        "gain": gain,
        "paired_gain": gain,
        "log_loss_gain": gain,
        "brier": brier,
        "full_brier": brier,
        "brier_full": brier,
        "noLLM_brier": no_brier,
        "no_llm_brier": no_brier,
        "confidence": confidence,
        "accuracy": accuracy,
        "calibration": gap,
        "calibration_error": draw_ece,
        "confidence_gap": gap,
        "overconfidence": float(confidence - accuracy),
        "ece": draw_ece,
        "rank": rank,
        "hit": hit,
        "full_hit": hit,
        "number_hit": hit,
        "sources": sources,
        "per_source": sources,
        "source_metrics": sources,
        "source_losses": source_losses,
        "source_hits": source_hits,
        "per_source_loss": source_losses,
        "per_source_hits": source_hits,
        "confidence_calibration": draw_ece,
        "noLLM_confidence": float(np.mean(no_conf)),
        "noLLM_accuracy": float(np.mean(no_correct)),
        "_confidences": [float(x) for x in full_conf],
        "_correct": [bool(x) for x in full_correct],
        "noLLM_weights": dict(no_weights),
    }


def _metric(audit_row, names):
    if not isinstance(audit_row, dict):
        return None
    for name in names:
        if name in audit_row:
            try:
                value = float(audit_row[name])
            except (TypeError, ValueError):
                continue
            if math.isfinite(value):
                return value
    return None


def _mean(values):
    return float(sum(values) / len(values)) if values else None


def summary(db):
    """Aggregate settled, current-protocol god_v10 rows.

    Rows without a settled result, legacy/non-V10 protocol rows, and malformed
    rows are not included.  Pairwise gain uses noLLM minus full log loss, so a
    positive value means the full V10 mixture was better.
    """
    rows = db.execute(
        "SELECT forecast,result FROM god_v10 WHERE result IS NOT NULL ORDER BY day"
    ).fetchall()

    draws = 0
    full_losses = []
    no_losses = []
    paired_gains = []
    briers = []
    no_briers = []
    hits = 0
    ranks = []
    confidences = []
    correctness = []
    source_losses = {}
    source_hits = {}

    for raw, res in rows:
        frozen = _decode(raw)
        result = _decode(res)
        if not isinstance(frozen, dict) or not isinstance(result, dict):
            continue
        if frozen.get("protocol") != VERSION:
            continue
        actual_text = _actual(result.get("actual"))
        if actual_text is None:
            continue
        digits = [int(ch) for ch in actual_text]

        stored = result.get("audit")
        if not isinstance(stored, dict):
            # Rows settled before the audit hook are legacy and are ignored.
            continue
        a = stored

        full = _metric(a, ("full_log_loss", "full_logloss", "log_loss"))
        if full is None and isinstance(a.get("full"), dict):
            full = _metric(a["full"], ("log_loss", "logloss", "loss"))
        no = _metric(a, ("noLLM_log_loss", "no_llm_log_loss",
                         "noLLM_logloss", "no_llm_logloss"))
        brier = _metric(a, ("brier", "full_brier", "brier_full"))
        no_brier = _metric(a, ("noLLM_brier", "no_llm_brier"))

        # Confidence calibration is aggregated at digit granularity from the
        # frozen full probabilities whenever they are present.
        full_probs = _probs(frozen.get("probs"))
        if full_probs is not None:
            conf, correct = _confidence(full_probs, digits)
            confidences.extend(float(x) for x in conf)
            correctness.extend(bool(x) for x in correct)
            if brier is None:
                brier = _brier(full_probs, digits)
            if full is None:
                full = _log_loss(full_probs, digits)
        else:
            for c in a.get("_confidences", []) if isinstance(a, dict) else []:
                try:
                    confidences.append(float(c))
                except (TypeError, ValueError):
                    pass
            for c in a.get("_correct", []) if isinstance(a, dict) else []:
                correctness.append(bool(c))

        if no is None and a is not None:
            # A stored audit may use a nested noLLM object.
            for key in ("noLLM", "no_llm", "ablation"):
                nested = a.get(key)
                if isinstance(nested, dict):
                    no = _metric(nested, ("log_loss", "logloss", "loss"))
                    if no is not None:
                        break

        draws += 1
        hit = a.get("hit", result.get("hit")) if isinstance(a, dict) else result.get("hit")
        hits += int(bool(hit))
        rank = a.get("rank", result.get("rank")) if isinstance(a, dict) else result.get("rank")
        if isinstance(rank, (int, float)) and int(rank) > 0:
            ranks.append(int(rank))
        if full is not None:
            full_losses.append(full)
        if no is not None:
            no_losses.append(no)
        if full is not None and no is not None:
            paired_gains.append(float(no - full))
        if brier is not None:
            briers.append(brier)
        if no_brier is not None:
            no_briers.append(no_brier)

        sources = a.get("sources", a.get("per_source", {})) if isinstance(a, dict) else {}
        if isinstance(sources, dict):
            for name, metrics in sources.items():
                if not isinstance(metrics, dict):
                    continue
                loss = _metric(metrics, ("log_loss", "logloss", "loss"))
                if loss is not None:
                    source_losses.setdefault(str(name), []).append(loss)
                    source_hits.setdefault(str(name), []).append(int(bool(metrics.get("hit"))))

    source_summary = {}
    for name in sorted(set(source_losses) | set(source_hits)):
        losses = source_losses.get(name, [])
        hits_list = source_hits.get(name, [])
        source_summary[name] = {
            "draws": len(losses),
            "log_loss": _mean(losses),
            "logloss": _mean(losses),
            "loss": _mean(losses),
            "hits": int(sum(hits_list)),
            "hit_rate": (float(sum(hits_list)) / len(hits_list)
                         if hits_list else None),
        }

    ece = _ece(confidences, correctness)
    mean_full = _mean(full_losses)
    mean_no = _mean(no_losses)
    mean_brier = _mean(briers)
    paired_gain = _mean(paired_gains)
    hit_rate = (float(hits) / draws) if draws else None
    mrr = (float(sum(1.0 / rank for rank in ranks) / len(ranks))
           if ranks else None)

    return {
        "version": VERSION,
        "draws": draws,
        "n": draws,
        "rows": draws,
        "settled": draws,
        "full_log_loss": mean_full,
        "full_logloss": mean_full,
        "log_loss": mean_full,
        "noLLM_log_loss": mean_no,
        "no_llm_log_loss": mean_no,
        "noLLM_logloss": mean_no,
        "no_llm_logloss": mean_no,
        "paired_gain": paired_gain,
        "gain": paired_gain,
        "log_loss_gain": paired_gain,
        "ece": ece,
        "calibration": ece,
        "calibration_error": ece,
        "brier": mean_brier,
        "full_brier": mean_brier,
        "noLLM_brier": _mean(no_briers),
        "confidence": _mean(confidences),
        "accuracy": _mean(correctness),
        "hits": hits,
        "hit_rate": hit_rate,
        "mrr": mrr,
        "sources": source_summary,
        "per_source": source_summary,
    }
