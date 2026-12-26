"""Offline observational maintenance association analysis.

Uses the V8 equipment CSV format, keeps pre-draw metadata separate from
outcomes, and reports a stratified association (never a causal claim).
"""
from __future__ import annotations

import csv, random
from collections import defaultdict
from datetime import date
from pathlib import Path

try:
    from .god_v8_equipment import BKK, _tband, _when, load_rows
except ImportError:  # direct execution from the project root
    from god_v8_equipment import BKK, _tband, _when, load_rows

DIGITS = "0123456789"
_YES = {"yes", "true", "1", "y", "scheduled", "maintenance", "done", "performed"}
_NO = {"no", "false", "0", "n", "none", "normal", "no maintenance"}
_FORBIDDEN = {"result", "results", "actual", "prize", "prize1", "outcome", "outcomes",
              "forecast", "prediction", "predicted", "predicted_digits"}


class InsufficientGroups(ValueError):
    """Raised when a stratum lacks enough observations in either arm."""


def maintenance_flag(row):
    raw = row.get("maintenance") if "maintenance" in row else None
    if raw is None or str(raw).strip() == "":
        raise ValueError("missing or blank maintenance value (unknown)")
    value = str(raw).strip().lower()
    if value in _NO:
        return False
    if value in _YES:
        return True
    raise ValueError(f"unrecognized maintenance value: {value!r}")


def parse_outcomes(path):
    """Load a separate date,prize1 outcomes CSV; reject extra columns."""
    out = {}
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames or ()
        names = [name for name in fieldnames if name is not None]
        if len(names) != len(fieldnames) or len(names) != len(set(names)):
            raise ValueError("outcomes header has empty or duplicate columns")
        if set(names) != {"date", "prize1"}:
            raise ValueError("outcomes must be a separate date,prize1 CSV")
        for line, raw in enumerate(reader, 2):
            try:
                if None in raw:
                    raise ValueError("extra values in outcomes row")
                draw_date = date.fromisoformat((raw.get("date") or "").strip())
                prize = (raw.get("prize1") or "").strip()
                if draw_date in out:
                    raise ValueError("duplicate outcome date")
                if len(prize) != 6 or any(ch not in DIGITS for ch in prize):
                    raise ValueError("prize1 must be exactly 6 ASCII digits")
            except ValueError as exc:
                raise ValueError(f"outcomes line {line}: {exc}") from exc
            out[draw_date] = prize
    return out


def _guard_pre_draw(rows):
    """Ensure grouping metadata predates the draw and has no outcomes."""
    seen_dates = set()
    for row in rows:
        for key in row:
            if key.startswith("_"):
                continue
            low = str(key).strip().lower()
            if low in _FORBIDDEN or "forecast" in low or "outcome" in low:
                raise ValueError("outcome/forecast data must stay separate from metadata")
        announced = _when(row["announced_at"], "announced_at")
        drawn = _when(row["draw_at"], "draw_at")
        if announced >= drawn:
            raise ValueError("announced_at must be before draw_at")
        day = row.get("_date")
        if not isinstance(day, date):
            day = date.fromisoformat(row["draw_date"])
        if day in seen_dates:
            raise ValueError("duplicate draw date in rows")
        seen_dates.add(day)
        if drawn.astimezone(BKK).date() != day:
            raise ValueError("draw_at Bangkok local date must equal draw_date")


def _stratum(row):
    return (row["ball_set_id"], _tband(row))


def _summary(strata):
    weighted = total_weight = 0.0
    for exposed, control in strata:
        ne, nc = len(exposed), len(control)
        weight = ne * nc / (ne + nc)
        weighted += weight * (sum(exposed) / ne - sum(control) / nc)
        total_weight += weight
    return weighted / total_weight


def analyze(rows, outcomes, *, min_group=5, permutations=2000, seed=12345):
    """Return a matched, stratified observational association summary."""
    if min_group < 1 or permutations < 1:
        raise ValueError("min_group and permutations must be positive")
    if isinstance(outcomes, (str, Path)):
        outcomes = parse_outcomes(outcomes)
    clean = {}
    for day, prize in outcomes.items():
        if isinstance(day, str):
            day = date.fromisoformat(day)
        prize = str(prize).strip()
        if len(prize) != 6 or any(ch not in DIGITS for ch in prize):
            raise ValueError("prize1 must be exactly 6 ASCII digits")
        clean[day] = prize
    _guard_pre_draw(rows)

    data = defaultdict(list)
    matched = 0
    for row in rows:
        day = row.get("_date")
        if not isinstance(day, date):
            day = date.fromisoformat(row["draw_date"])
        prize = clean.get(day)
        if prize is None:
            continue
        data[_stratum(row)].append((maintenance_flag(row), prize[0] == "0"))
        matched += 1
    if not data:
        raise InsufficientGroups("no matched draws with outcomes")

    strata = []
    for key in sorted(data):
        exposed = [z for m, z in data[key] if m]
        control = [z for m, z in data[key] if not m]
        if len(exposed) < min_group or len(control) < min_group:
            raise InsufficientGroups(
                f"insufficient groups in stratum {key}: exposed={len(exposed)}, "
                f"unexposed={len(control)}, min_group={min_group}")
        strata.append((exposed, control))

    observed = _summary(strata)
    rng = random.Random(seed)
    exceed = 0
    for _ in range(permutations):
        permuted = []
        for exposed, control in strata:
            combined = exposed + control
            rng.shuffle(combined)
            k = len(exposed)
            permuted.append((combined[:k], combined[k:]))
        if abs(_summary(permuted)) >= abs(observed):
            exceed += 1
    pvalue = (1 + exceed) / (permutations + 1)

    ex_n = sum(len(e) for e, _ in strata)
    ex_zero = sum(sum(e) for e, _ in strata)
    un_n = sum(len(c) for _, c in strata)
    un_zero = sum(sum(c) for _, c in strata)
    ex_rate, un_rate = ex_zero / ex_n, un_zero / un_n
    ratio = None if un_rate == 0 else ex_rate / un_rate
    return {
        "observational": True,
        "causal_claim": False,
        "note": "Stratified observational association only; no causal claim is made.",
        "draws": len(rows),
        "outcomes": len(clean),
        "matched": matched,
        "strata": {"used": len(strata),
                   "confounders": ["ball_set_id", "temperature_band"]},
        "counts": {
            "exposed": {"n": ex_n, "first_zero": ex_zero, "rate": ex_rate},
            "unexposed": {"n": un_n, "first_zero": un_zero, "rate": un_rate},
        },
        "association": {
            "risk_difference_exposed_minus_unexposed": observed,
            "risk_ratio_exposed_vs_unexposed": ratio,
            "permutation_pvalue": pvalue,
            "permutations": permutations, "seed": seed,
            "matched_within_strata": True, "two_sided": True,
        },
    }

