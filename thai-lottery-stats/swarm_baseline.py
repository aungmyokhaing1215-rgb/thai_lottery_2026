"""Super Swarm uniform baseline — ชุดควบคุมเลขสุ่มสม่ำเสมอ (งาน 5).

32 seed ต่องวด × 5 เลขไม่ซ้ำ 6 หลัก (llm_god_v10.spread บน uniform 0.1) เก็บลงตาราง
swarm_baselines; summarise() เทียบผลทำนายจริงกับชุดควบคุมพร้อม Wilson 95% CI และคะแนน
ตรงบางหลัก (matched positions / ท้าย 3 / ท้าย 2). รับ/คืนเป็น dict ล้วน ไม่เปิด DB เอง.
"""

from functools import lru_cache
from hashlib import sha256

import numpy as np

import llm_god_v10
import swarm_stats
import swarm_store

SEEDS = 32
PREFIX = 'super-swarm-control'


def control_seed(target_date: str, i: int) -> int:
    """seed 48 บิตของชุดควบคุมงวด target_date ลำดับที่ i."""
    return int(sha256(f'{PREFIX}:{target_date}:{i}'.encode()).hexdigest()[:12], 16)


@lru_cache(maxsize=512)
def _tickets(seed: int) -> tuple:
    return tuple(llm_god_v10.spread(np.full((6, 10), 0.1), int(seed)))


def control_numbers(seed: int) -> list[str]:
    """เลข 5 ชุดไม่ซ้ำ 6 หลักจาก uniform distribution ตาม seed."""
    return list(_tickets(int(seed)))


def baseline_rows(target_date: str, n: int = SEEDS) -> list[dict]:
    """แถว baseline จำนวน n seed (seed_idx 0..n-1) ของงวด target_date."""
    target_date, rows = str(target_date), []
    for i in range(int(n)):
        seed = control_seed(target_date, i)
        rows.append({'target_date': target_date, 'seed_idx': i, 'seed': str(seed),
                     'numbers': control_numbers(seed)})
    return rows


def ensure_baselines(db, target_date: str, n: int = SEEDS) -> list[dict]:
    """สร้าง baseline แล้ว INSERT OR IGNORE ลง swarm_baselines; คืนแถวจริงที่อยู่ใน DB."""
    target_date = str(target_date)
    for row in baseline_rows(target_date, n):
        db.execute(
            'INSERT OR IGNORE INTO swarm_baselines(target_date, seed_idx, seed, numbers) VALUES (?,?,?,?)',
            (row['target_date'], row['seed_idx'], row['seed'], swarm_store.dumps(row['numbers'])),
        )
    stored = []
    for r in db.execute(
        'SELECT target_date, seed_idx, seed, numbers FROM swarm_baselines WHERE target_date=? ORDER BY seed_idx',
        (target_date,),
    ):
        stored.append({'target_date': r[0], 'seed_idx': int(r[1]), 'seed': str(r[2]),
                       'numbers': list(swarm_store.loads(r[3], []) or [])})
    return stored


def _by_target(rows) -> dict:
    out = {}
    for row in rows or ():
        if isinstance(row, dict) and row.get('target_date') is not None:
            out[str(row['target_date'])] = row
    return out


def summarise(predictions, results, baselines=None) -> dict:
    """สรุปผลเทียบ uniform baseline; นับเฉพาะ target_date ที่มีทั้งใน predictions และ results.

    control = None ถ้าไม่มี baselines; ไม่งั้น {'seeds': จำนวน seed_idx ที่ไม่ซ้ำ,
    'per_seed': [[seed_idx, จำนวนงวดที่ชุดนั้นมีเลขถูก], ...] เรียงตาม seed_idx,
    'mean_draw_hits': ค่าเฉลี่ย hits ต่อ seed, 'any_hit_draws': จำนวนงวดที่ seed ใดก็ตามถูก}.
    """
    preds, acts = _by_target(predictions), _by_target(results)
    days = sorted(set(preds) & set(acts))
    actual_by_day = {day: str(acts[day].get('actual')) for day in days}

    ticket_hits = draw_hits = tail3_hits = bottom2_hits = 0
    matched_counts = [0] * 7
    for day in days:
        actual = actual_by_day[day]
        numbers = [str(n) for n in (preds[day].get('numbers') or ())]
        ticket_hits += sum(1 for n in numbers if n == actual)
        draw_hits += int(any(n == actual for n in numbers))
        matched = max((swarm_stats.matched_positions(actual, n) for n in numbers), default=0)
        matched_counts[min(6, max(0, matched))] += 1
        tail3_hits += int(any(n[-3:] == actual[-3:] for n in numbers))
        bottom2_hits += int(any(n[-2:] == actual[-2:] for n in numbers))

    control = None
    if baselines:
        hits, hit_days = {}, set()
        for row in baselines:
            if not isinstance(row, dict):
                continue
            day = str(row.get('target_date'))
            if day not in actual_by_day:
                continue
            idx = int(row.get('seed_idx'))
            hits.setdefault(idx, 0)
            if any(str(t) == actual_by_day[day] for t in (row.get('numbers') or ())):
                hits[idx] += 1
                hit_days.add(day)
        per_seed = sorted([idx, n] for idx, n in hits.items())
        control = {'seeds': len(per_seed), 'per_seed': per_seed,
                   'mean_draw_hits': (sum(hits.values()) / len(hits)) if hits else 0.0,
                   'any_hit_draws': len(hit_days)}

    draws = len(days)
    ci = swarm_stats.wilson(draw_hits, draws)
    return {
        'draws': draws,
        'ticket_hits': ticket_hits,
        'draw_hits': draw_hits,
        'hit_rate': (draw_hits / draws) if draws else None,
        'expected': draws * swarm_stats.EXPECTED_PER_DRAW,
        'ci95': list(ci) if ci else None,
        'control': control,
        'partial': {'matched_counts': matched_counts, 'tail3_hits': tail3_hits, 'bottom2_hits': bottom2_hits},
    }
