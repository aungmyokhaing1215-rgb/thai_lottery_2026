"""Bounded seeded CPU benchmark for god_v7_models on synthetic surrogates.

No physical draw data, providers, or power claims. Each world is an independent
synthetic six-digit categorical draw history followed by one unseen draw. Default:
6 groups x 3 lengths (12/32/64) x 4 replicates = 72 worlds.
Run: python -m god_v7_simulation
"""
import argparse
import json
import numpy as np
from god_v7_models import fit

GROUPS = ("uniform", "bias001", "bias005", "bias01", "serial", "shift")
LENGTHS = (12, 32, 64)
BIASES = {"bias001": 0.001, "bias005": 0.005, "bias01": 0.01}
BASE_SEED = 20261222
UNIFORM = np.full((6, 10), 0.1)


def _weighted(rng, m, probs):
    """Draw m rows of six weighted categorical digits from probs (6x10)."""
    c = np.cumsum(probs, axis=1)
    u = rng.random((m, 6, 1))
    return (u > c[None]).sum(axis=2).astype(int)


def _biased(eps, target):
    p = np.full((6, 10), (1.0 - eps) / 10.0)
    p[np.arange(6), target] += eps
    return p


def _serial_rows(rng, m, rho=0.65):
    rows = np.empty((m, 6), dtype=int)
    rows[0] = rng.integers(0, 10, 6)
    for i in range(1, m):
        keep = rng.random(6) < rho
        fresh = rng.integers(0, 10, 6)
        rows[i] = np.where(keep, rows[i - 1], fresh)
    return rows


def _rows_for(rng, group, length):
    m = length + 1
    target = rng.integers(0, 10, size=6)
    if group == "serial":
        return _serial_rows(rng, m)
    if group == "shift":
        cut = max(1, m // 2)
        shifted = _biased(0.35, target)
        return np.vstack([_weighted(rng, cut, UNIFORM),
                          _weighted(rng, m - cut, shifted)])
    return _weighted(rng, m, _biased(BIASES.get(group, 0.0), target))


def _gain(p, outcome):
    return float(np.log(10.0 * np.asarray(p)[np.arange(6), outcome]).sum())


def evaluate_world(group, gi, length, li, replicate):
    """Return one world's V7 fit, next-draw gain, and per-model diagnostics."""
    seed = np.random.SeedSequence([BASE_SEED, gi, li, replicate])
    rng = np.random.default_rng(seed)
    rows = _rows_for(rng, group, length)
    history = ["".join(str(int(d)) for d in row) for row in rows[:-1]]
    outcome = rows[-1]
    out = fit(history)
    p = out["models"]["ensemble"]
    gain = _gain(p, outcome)
    model_stats = {}
    for name, probs in out["models"].items():
        probs = np.asarray(probs, dtype=float)
        true_p = probs[np.arange(6), outcome]
        conf = probs.max(axis=1)
        hit = probs.argmax(axis=1) == outcome
        model_stats[name] = {
            "log_loss": float(-np.mean(np.log(np.clip(true_p, 1e-12, 1.0)))),
            "calibration_gap": float(abs(conf.mean() - hit.mean())),
        }
    # Shuffled history control breaks serial order while retaining marginals.
    shuffled = list(history)
    order = rng.permutation(len(shuffled))
    shuffled = [shuffled[i] for i in order]
    control = fit(shuffled)
    control_gain = _gain(control["models"]["ensemble"], outcome)
    return {
        "group": group, "length": length, "replicate": replicate,
        "gain": gain, "evidence": bool(out["evidence"]),
        "models": model_stats,
        "control": {"gain": control_gain, "evidence": bool(control["evidence"])},
    }


def run(replicates=4, details=False):
    groups = {g: {"n": 0, "flags": 0, "mean_gain": 0.0,
                  "shuffled_flags": 0, "mean_shuffled_gain": 0.0,
                  "models": {}} for g in GROUPS}
    records = []
    for gi, group in enumerate(GROUPS):
        for li, length in enumerate(LENGTHS):
            for r in range(replicates):
                record = evaluate_world(group, gi, length, li, r)
                g = groups[group]
                g["n"] += 1
                g["flags"] += int(record["evidence"])
                g["mean_gain"] += record["gain"]
                g["shuffled_flags"] += int(record["control"]["evidence"])
                g["mean_shuffled_gain"] += record["control"]["gain"]
                for name, stats in record["models"].items():
                    acc = g["models"].setdefault(
                        name, {"log_loss": 0.0, "calibration_gap": 0.0})
                    acc["log_loss"] += stats["log_loss"]
                    acc["calibration_gap"] += stats["calibration_gap"]
                if details:
                    records.append(record)
    for g in GROUPS:
        n = groups[g]["n"]
        groups[g]["mean_gain"] = groups[g]["mean_gain"] / n if n else 0.0
        groups[g]["mean_shuffled_gain"] = (
            groups[g]["mean_shuffled_gain"] / n if n else 0.0)
        for acc in groups[g]["models"].values():
            acc["log_loss"] = acc["log_loss"] / n if n else 0.0
            acc["calibration_gap"] = acc["calibration_gap"] / n if n else 0.0
    result = {"worlds": sum(g["n"] for g in groups.values()), "groups": groups}
    if details:
        result["details"] = records
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replicates", type=int, default=4,
                        help="independent replicates per group and length (default 4)")
    parser.add_argument("--details", action="store_true",
                        help="include per-world model and shuffled-control diagnostics")
    args = parser.parse_args(argv)
    if args.replicates < 1:
        parser.error("--replicates must be positive")
    print(json.dumps(run(args.replicates, args.details), sort_keys=True))


if __name__ == "__main__":
    main()
