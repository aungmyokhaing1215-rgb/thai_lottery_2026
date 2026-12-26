"""Separate negative-control diagnostic for god_v5_worlds; not the V6 model suite."""
import json
import numpy as np

try:
    from god_v5_worlds import worlds
except ImportError:
    from scripts.god_v5_worlds import worlds

TRAIN, VAL, WIN, CHUNK = 32, 16, 8, 4096
HYPOTHESES = ('bias', 'copy', 'recent')
THRESHOLD = float(np.log(len(HYPOTHESES) / 0.05))  # familywise Bonferroni, Markov LLR bound


def _screen(x):
    b = x.shape[0]
    train, val = x[:, :TRAIN], x[:, TRAIN:TRAIN + VAL]
    out = {}
    counts = np.stack([(train == d).sum(axis=(1, 2)) for d in range(10)], axis=1).astype(float)
    p = (counts + 1.0) / (train.shape[1] * train.shape[2] + 10.0)
    out['bias'] = np.log(10.0 * p[np.arange(b)[:, None, None], val]).sum(axis=(1, 2))
    same = (train[:, 1:] == train[:, :-1]).sum(axis=(1, 2))
    r = (same + 1.0) / ((train.shape[1] - 1) * train.shape[2] + 2.0)
    r = r[:, None, None]
    prev = x[:, TRAIN - 1:TRAIN + VAL - 1]
    prob = np.where(val == prev, r + (1.0 - r) * 0.1, (1.0 - r) * 0.1)
    out['copy'] = np.log(10.0 * prob).sum(axis=(1, 2))
    recent = train[:, -WIN:]
    counts = np.stack([(recent == d).sum(axis=(1, 2)) for d in range(10)], axis=1).astype(float)
    p = (counts + 1.0) / (WIN * train.shape[2] + 10.0)
    out['recent'] = np.log(10.0 * p[np.arange(b)[:, None, None], val]).sum(axis=(1, 2))
    return out


def _run(x, seed):
    n = x.shape[0]
    flags = {h: 0 for h in HYPOTHESES}
    failed = {h: 0 for h in HYPOTHESES}
    sflags = {h: 0 for h in HYPOTHESES}
    sfailed = {h: 0 for h in HYPOTHESES}
    any_flags, any_sflags = 0, 0
    rng = np.random.default_rng(seed)
    for start in range(0, n, CHUNK):
        xb = np.asarray(x[start:start + CHUNK], dtype=np.int16)
        passed = None
        for name, llr in _screen(xb).items():
            ok = np.isfinite(llr)
            hit = ok & (llr > THRESHOLD)
            flags[name] += int(hit.sum())
            failed[name] += int((~ok).sum())
            passed = hit if passed is None else (passed | hit)
        if passed is not None:
            any_flags += int(passed.sum())
        perm = np.argsort(rng.random((xb.shape[0], xb.shape[1])), axis=1)
        perm = np.broadcast_to(perm[:, :, None], xb.shape)
        xs = np.take_along_axis(xb, perm, axis=1)
        passed = None
        for name, llr in _screen(xs).items():
            ok = np.isfinite(llr)
            hit = ok & (llr > THRESHOLD)
            sflags[name] += int(hit.sum())
            sfailed[name] += int((~ok).sum())
            passed = hit if passed is None else (passed | hit)
        if passed is not None:
            any_sflags += int(passed.sum())
    return flags, failed, sflags, sfailed, any_flags, any_sflags


def main():
    w = worlds(per_kind=25000)
    groups = {}
    total = 0
    for idx, kind in enumerate(('uniform', 'bias', 'serial', 'shift')):
        x = np.asarray(w[kind])
        n = int(x.shape[0])
        total += n
        flags, failed, sflags, sfailed, any_flags, any_sflags = _run(x, 6060 + idx)
        groups[kind] = {'n': n, 'flags': any_flags, 'by_hypothesis': flags,
                        'failures': failed, 'shuffled_flags': any_sflags,
                        'shuffled_by_hypothesis': sflags, 'shuffled_failures': sfailed}
    print(json.dumps({'worlds': total, 'groups': groups}, sort_keys=True))


if __name__ == '__main__':
    main()
