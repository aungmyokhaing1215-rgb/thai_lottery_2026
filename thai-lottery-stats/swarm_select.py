"""Super Swarm selection gate (work item 8) — signal only when the gate passes.

`select()` takes the walk-forward report, the negative-control verdict and (optionally)
real digit probabilities plus a seed.  The gate passes only when the walk-forward run
has at least one hit, the controls do not claim superiority, the hit count beats the
baseline mean (when supplied) and `probs`/`seed` are present.  Anything else returns
the deterministic uniform control set keyed by `target_date`.
"""

import hashlib
import re

import numpy as np

import llm_god_v10

FALLBACK_RATIONALe = 'ยังไม่มีสูตรผ่านเกณฑ์ — ชุดสุ่มควบคุม'
SIGNAL_RATIONALE = 'gate passed — สัญญาณผ่านเกณฑ์'
FALLBACK_PREFIX = 'super-swarm-fallback'
FALLBACK_ERROR = 'numbers must be five distinct 6-digit strings'

_NUMBER = re.compile(r'[0-9]{6}')


def validate_numbers(numbers) -> list[str]:
    """ตรวจชุดเลข 5 ชุด 6 หลักไม่ซ้ำ; คืน list[str] หรือ raise ValueError."""
    if isinstance(numbers, (str, bytes)):
        raise ValueError(FALLBACK_ERROR)
    try:
        items = list(numbers)
    except TypeError:
        raise ValueError(FALLBACK_ERROR) from None
    if len(items) != 5:
        raise ValueError(FALLBACK_ERROR)
    if any(not isinstance(item, str) or not _NUMBER.fullmatch(item) for item in items):
        raise ValueError(FALLBACK_ERROR)
    if len(set(items)) != 5:
        raise ValueError(FALLBACK_ERROR)
    return items


def fallback_seed(target_date) -> int:
    """seed 48 บิตของชุดสุ่มควบคุมเมื่อไม่มีสูตรผ่านเกณฑ์ (ขึ้นกับงวดเท่านั้น)."""
    digest = hashlib.sha256(f'{FALLBACK_PREFIX}:{target_date}'.encode()).hexdigest()
    return int(digest[:12], 16)


def select(target_date, *, walkforward=None, negative_control=None, control_mean_draw_hits=None,
           probs=None, seed=None) -> dict:
    """เลือกชุดเลขตามประตูเกณฑ์; ไม่ผ่านเกณฑ์คืนชุดสุ่มควบคุมพร้อมเหตุผล."""
    hits = walkforward.get('draw_hits', 0) if isinstance(walkforward, dict) else 0
    verdict = negative_control.get('verdict') if isinstance(negative_control, dict) else None
    gate_pass = bool(
        walkforward
        and (hits or 0) > 0
        and verdict != 'cannot_support_superiority'
        and (control_mean_draw_hits is None or (hits or 0) > control_mean_draw_hits)
        and probs is not None
        and seed is not None
    )
    if gate_pass:
        numbers = list(llm_god_v10.spread(probs, int(seed)))
        source, rationale = 'signal', SIGNAL_RATIONALE
    else:
        numbers = list(llm_god_v10.spread(np.full((6, 10), 0.1), fallback_seed(target_date)))
        source, rationale = 'random_control', FALLBACK_RATIONALe
    return {'numbers': numbers, 'source': source, 'rationale': rationale, 'gate_pass': gate_pass}
