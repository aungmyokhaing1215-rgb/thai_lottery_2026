"""Synthetic digits only; no input files or shared random state."""
import numpy as np


def worlds(seed=505, per_kind=2500, length=48):
    if per_kind < 1 or length < 2:
        raise ValueError('positive world count and at least two draws required')
    rng = np.random.default_rng(seed)
    shape = (per_kind,length,6)
    uniform,bias,serial,shift = rng.integers(0,10,(4,*shape),dtype=np.uint8)
    bias[rng.random(shape)<.08] = 0
    for t in range(1,length):
        np.copyto(serial[:,t],serial[:,t-1],where=rng.random((per_kind,6))<.28)
    np.copyto(shift,np.where(np.arange(length)[:,None]<length//2,0,9).astype(np.uint8),
              where=rng.random(shape)<.25)
    return dict(uniform=uniform,bias=bias,serial=serial,shift=shift)
