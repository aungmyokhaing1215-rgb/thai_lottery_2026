"""Negative controls for the Super Swarm walk-forward evaluation.

Runs the same predictor/walk-forward on shuffled outcomes and on uniform
no-signal outcomes, then reports whether the real run beats every control.
"""
import random

from swarm_walkforward import walk_forward

SHUFFLE_SEED_OFFSET = 1000
NO_SIGNAL_SEED_OFFSET = 2000


def shuffle(records, seed):
    """Return a deterministic permutation of the same multiset of records."""
    items = list(records)
    random.Random(seed).shuffle(items)
    return items


def no_signal(n, seed):
    """Return n uniform random 6-digit strings (deterministic per seed)."""
    count = int(n)
    if count < 0:
        raise ValueError('n must be >= 0')
    rng = random.Random(seed)
    return [f'{rng.randrange(1_000_000):06d}' for _ in range(count)]


def run_controls(records, predictor, *, seed, settings=None, min_history=20,
                 n_shuffles=8, n_no_signal=8):
    """Compare the real walk-forward run against shuffled and no-signal controls."""
    records = list(records)
    if int(n_shuffles) < 0 or int(n_no_signal) < 0:
        raise ValueError('control counts must be >= 0')

    main = walk_forward(records, predictor, seed=seed, settings=settings,
                        min_history=min_history)

    shuffle_hits = []
    for k in range(int(n_shuffles)):
        control_seed = seed + SHUFFLE_SEED_OFFSET + k
        report = walk_forward(shuffle(records, control_seed), predictor, seed=seed,
                              settings=settings, min_history=min_history)
        shuffle_hits.append(report['draw_hits'])

    no_signal_hits = []
    for k in range(int(n_no_signal)):
        control_seed = seed + NO_SIGNAL_SEED_OFFSET + k
        report = walk_forward(no_signal(len(records), control_seed), predictor,
                              seed=seed, settings=settings, min_history=min_history)
        no_signal_hits.append(report['draw_hits'])

    flat = shuffle_hits + no_signal_hits
    max_control_hits = max(flat, default=0)
    if not flat:
        verdict = 'controls_do_not_show_signal'
    elif max_control_hits >= main['draw_hits']:
        verdict = 'cannot_support_superiority'
    else:
        verdict = 'controls_do_not_show_signal'

    return {
        'n_shuffles': int(n_shuffles),
        'n_no_signal': int(n_no_signal),
        'main_draw_hits': main['draw_hits'],
        'control_draw_hits': {'shuffle': shuffle_hits, 'no_signal': no_signal_hits},
        'max_control_hits': max_control_hits,
        'verdict': verdict,
    }
