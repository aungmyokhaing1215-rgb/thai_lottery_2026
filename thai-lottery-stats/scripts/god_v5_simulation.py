"""Run offline in a code-only workspace. No cache, DB, HTTP or provider calls."""
import json
import numpy as np
from god_v5_worlds import worlds
from llm_god_v5 import models, ensemble, evaluate, NAMES, VERSION


def run(x):
    evidence = np.zeros((len(x),8))
    total = np.zeros(len(x))
    brier = np.zeros(len(x))
    for t in range(40,48):
        pred,_ = models(x[:,:t])
        p,_ = ensemble(pred,evidence)
        gains,score,b = evaluate(pred,p,x[:,t])
        total += score
        evidence += gains
        brier += b/8
    return np.column_stack([total,brier,evidence])


def summarize(x):
    out = np.concatenate([run(x[i:i+128]) for i in range(0,len(x),128)])
    return dict(n=len(x), flags=int((out[:,0]>=np.log(20)).sum()),
                mean_gain=float(out[:,0].mean()), brier=float(out[:,1].mean()),
                expert_gain=dict(zip(NAMES,out[:,2:].mean(0).tolist())))


def experiment():
    rng = np.random.default_rng(517)
    report = dict(version=VERSION,seed=505,worlds=10000,steps=8,groups={})
    for name,x in worlds().items():
        original = summarize(x)
        shuffled = summarize(x[np.arange(len(x))[:,None],rng.random((len(x),48)).argsort(1)])
        report['groups'][name] = dict(original=original,shuffled=shuffled)
    return report


if __name__=='__main__':
    print(json.dumps(experiment(),indent=2))
