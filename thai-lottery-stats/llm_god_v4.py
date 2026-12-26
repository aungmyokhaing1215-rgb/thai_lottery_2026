"""Prospective local V4. Only previously settled V4 draws enter model fitting."""
import hashlib
import json
import math
import random
from datetime import datetime

import numpy as np

from thai_time import THAILAND_TZ
import llm_god as god
from god_v4_genetic import evolve

VERSION = 'llm-god-v4'
N = 1_000_000
KEYS = ('bayes', 'recent', 'transition', 'neural', 'genetic', 'uniform')
MIN_TRAIN = 12


def neural(x):
    """One-step sequence MLP: previous six one-hot digits -> 12 tanh -> six softmaxes."""
    if len(x) < MIN_TRAIN:
        return np.full((6,10), .1)
    enc = np.eye(10)[x].reshape(len(x),60)
    rng = np.random.default_rng(418)
    w = rng.normal(0,.08,(60,12))
    v = np.zeros((12,60))
    def forward(inputs):
        h = np.tanh(inputs @ w)
        z = (h @ v).reshape(-1,6,10)
        p = np.exp(z-z.max(axis=2,keepdims=True))
        return h, p/p.sum(axis=2,keepdims=True)
    for _ in range(32):
        h,p = forward(enc[:-1])
        err = (p.reshape(-1,60)-enc[1:])/len(h)
        dw = enc[:-1].T @ ((err @ v.T)*(1-h*h))
        v -= .4*(h.T @ err + .03*v)
        w -= .4*(dw + .03*w)
    return .8*forward(enc[-1:])[1][0]+.02


def parameters(rows):
    x = np.array([list(map(int,r['actual'])) for r in rows[-96:]],dtype=int).reshape(-1,6)
    obs = np.eye(10)[x]
    def smooth(counts):
        return (counts+3)/(counts.sum(axis=1,keepdims=True)+30)
    recency = .92**np.arange(len(x))[::-1]
    transition = np.zeros((6,10))
    if len(x)>1:
        transition = (obs[1:]*(x[:-1]==x[-1])[:,:,None]).sum(axis=0)
    tables = [smooth(obs.sum(axis=0)), smooth((obs*recency[:,None,None]).sum(axis=0)),
              smooth(transition), neural(x)]
    logs = [r['logs'] for r in rows[-64:]]
    # Keep the last quarter out of the genetic search for a forward diagnostic.
    cut = 3*len(logs)//4
    genes = evolve([r[:4] for r in logs[:cut]], 418)
    def gain(part):
        return sum(math.log(sum(a*math.exp(b) for a,b in zip(genes,r))*N) for r in part)
    fit, check = gain(logs[:cut]), gain(logs[cut:])
    # Posterior model probabilities from frozen, pre-draw likelihoods.
    evidence = np.sum(np.asarray(logs).reshape(-1,6),axis=0)
    posterior = np.exp(np.maximum(evidence-evidence.max(), -500))
    posterior /= posterior.sum()
    # Skeptic excludes the genetic expert on a failed forward diagnostic.
    veto = bool(len(logs)>=MIN_TRAIN and check<0)
    if veto:
        posterior[4] = 0
        posterior /= posterior.sum()
    return dict(tables=np.asarray(tables).tolist(), genes=genes, weights=posterior.tolist(),
                audit=dict(train=fit, validation=check, veto=veto, n=len(logs)-cut))


def review(params):
    # A product distribution's mass is the product of its six marginal sums.
    tables = np.asarray(params['tables'])
    if tables.shape != (4,6,10) or np.any(tables < 0) or not np.allclose(
            tables.sum(axis=2),1,rtol=0,atol=1e-10):
        raise ValueError('invalid V4 marginals')
    for name, size in (('genes',4), ('weights',6)):
        vector = params[name]
        if len(vector)!=size or min(vector)<0 or not math.isclose(sum(vector),1,abs_tol=1e-10):
            raise ValueError('invalid V4 mixture')
    return dict(mass_checked=True, neural_active=not np.allclose(tables[3],.1),
                effective_models=round(1/sum(w*w for w in params['weights']),3),
                dominant=KEYS[int(np.argmax(params['weights']))],
                overfit_warning=params['audit']['train']>0 and params['audit']['validation']<0)


def scan(params, seed, actual=None):
    """Scan each index once. Stable permuted tie order, bounded working memory."""
    review(params)
    tables = np.asarray(params['tables'])
    digits = np.arange(1000)[:,None]//[100,10,1]%10
    left,right = [tables[:,np.arange(i,i+3),digits].prod(axis=2) for i in (0,3)]
    def scores(idx):
        raw = left[:,idx//1000]*right[:,idx%1000]
        mix = lambda a,w: sum(t*b for t,b in zip(a,w))
        experts = [*raw,mix(raw,params['genes']),np.full(len(idx),1/N)]
        return np.asarray([*experts,mix(experts,params['weights'])])
    permutation = np.random.Generator(np.random.PCG64(seed)).permutation(N)
    def tie(idx):
        return permutation[idx]
    if actual is not None:
        target = scores(np.array([int(actual)]))[:,0]
        ranks = np.ones(7,dtype=int)
    best = []
    for start in range(0,N,25000):
        idx = np.arange(start,start+25000,dtype=np.int64)
        values = scores(idx)
        order = tie(idx)
        if actual is not None:
            ranks += ((values>target[:,None]) | ((values==target[:,None]) &
                      (order<tie(int(actual))))).sum(axis=1)
        else:
            final = values[-1]
            threshold = np.partition(final,-5)[-5]
            pool = np.flatnonzero(final>=threshold)
            top = pool[np.lexsort((order[pool],-final[pool]))[:5]]
            best.extend((-float(final[i]),int(order[i]),f'{idx[i]:06}') for i in top)
    if actual is not None:
        # Distinguish ensemble rejection from a miss shared by all active experts.
        active = [k for i,k in enumerate(KEYS[:-1]) if params['weights'][i]>0 and ranks[i]<=5]
        return dict(actual=actual, ranks=dict(zip((*KEYS,'ensemble'),ranks.tolist())),
                    expert_hits=active, lost_in_blend=bool(active and ranks[-1]>5),
                    logs=np.log(target[:-1]).tolist(), hit=bool(ranks[-1]<=5))
    return [item[2] for item in sorted(best)[:5]]


def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS god_v4(day TEXT PRIMARY KEY, forecast TEXT NOT NULL, result TEXT)')


def report(db):
    results = {d:json.loads(r) for d,r in db.execute(
        'SELECT day,result FROM god_v4 WHERE result IS NOT NULL ORDER BY day')}
    wins = dict(v2=0,v3=0,v4=0,control=0)
    common = 0
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='god_v3_pairs'").fetchone():
        for day,raw in db.execute('SELECT day,result FROM god_v3_pairs WHERE result IS NOT NULL'):
            p = json.loads(raw)
            if day in results and results[day]['actual']==p['actual']:
                common += 1
                for key in ('v2','v3'):
                    wins[key] += int(p[key])
                wins['control'] += int(p['random'])
                wins['v4'] += int(results[day]['hit'])
    ranks = [r['ranks']['ensemble'] for r in results.values()]
    # Monte Carlo under independent uniform winning ranks. Exploratory, not a promotion gate.
    p = None
    if ranks:
        rng = np.random.default_rng(418)
        simulated = np.zeros(9999,dtype=np.int64)
        for _ in ranks:
            simulated += rng.integers(1,N+1,size=len(simulated))
        p = (1+int((simulated<=sum(ranks)).sum()))/10000
    return dict(common=common, wins=wins, draws=len(ranks), hits=sum(r<=5 for r in ranks),
                mean_rank=sum(ranks)/len(ranks) if ranks else None, rank_p=p)


def forecast(day, clock=None):
    target = god._canonical_target(day)
    clock = clock or (lambda:datetime.now(THAILAND_TZ))
    with god.connection() as db:
        setup(db)
        def read():
            return db.execute('SELECT forecast,result FROM god_v4 WHERE day=?',(day,)).fetchone()
        row = read()
        if not row:
            if not god._target_is_open(target,clock()):
                raise god.ClosedTarget(day)
            rows = [json.loads(r[0]) for r in db.execute(
                'SELECT result FROM god_v4 WHERE day<? AND result IS NOT NULL ORDER BY day',(day,))]
            seed = random.Random(hashlib.sha256((VERSION+day).encode()).digest()).randrange(N)
            params = parameters(rows)
            numbers = scan(params,seed)
            now = clock()
            if not god._target_is_open(target,now):
                raise god.ClosedTarget(day)
            payload = dict(protocol=VERSION,target_date=day,registered_at=now.isoformat(),
                           numbers=numbers, training=len(rows), seed=seed, params=params)
            db.execute('INSERT OR IGNORE INTO god_v4(day,forecast) VALUES (?,?)',(day,json.dumps(payload)))
            row = read()
        f = json.loads(row[0])
        params = f.pop('params')
        return dict(**f,ok=True, review=review(params), audit=params['audit'], weights=dict(zip(KEYS,params['weights'])),
                    result=json.loads(row[1]) if row[1] else None, comparison=report(db))


def settle(results, now=None):
    """Consume only registered dates from the existing cache-update event."""
    now = now or datetime.now(THAILAND_TZ)
    with god.connection() as db:
        setup(db)
        for day,raw in db.execute('SELECT day,forecast FROM god_v4 WHERE result IS NULL').fetchall():
            target = god._canonical_target(day)
            if target not in results or god._target_is_open(target,now):
                continue
            actual = results[target][0]
            f = json.loads(raw)
            result = scan(f['params'],f['seed'],actual)
            if result['hit'] != (actual in f['numbers']):
                raise ValueError('V4 rank replay mismatch')
            db.execute('UPDATE god_v4 SET result=? WHERE day=? AND result IS NULL',(json.dumps(result),day))
