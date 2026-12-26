"""Local prospective V5. The synthetic benchmark calls the same model as live forecasts."""
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from thai_time import THAILAND_TZ
import llm_god as god

VERSION = 'llm-god-v5'
NAMES = ('uniform','bayes','recent','transition','repeat','change','tanh','relu')
REPORT = Path(__file__).with_name('docs') / 'god-v5-simulation.json'


def _network(x, deep):
    """Random-feature neural nets. Fit the softmax head by full-batch gradient descent."""
    rng = np.random.default_rng(51 if deep else 50)
    a = x.reshape(len(x), x.shape[1], 60)
    h = np.tanh(a @ rng.normal(0,.35,(60,16)))
    if deep:
        h = np.maximum(0,h @ rng.normal(0,.32,(16,12)))
    train = h[:,:-1]
    weights = np.zeros((len(x),h.shape[-1],60))
    def predict(features):
        z = (features @ weights).reshape(len(x),-1,6,10)
        p = np.exp(z-z.max(-1,keepdims=True))
        return p/p.sum(-1,keepdims=True)
    for _ in range(4):
        residual = (x[:,1:]-predict(train)).reshape(len(x),len(x[0])-1,60)
        weights += .25*(train.swapaxes(1,2) @ residual)/(x.shape[1]-1)
    return .9*predict(h[:,-1:])[:,0]+.01


def models(digits):
    """Batch x time x six positions -> batch x eight models x six x ten."""
    batch,n,_ = digits.shape
    flat = np.full((batch,6,10),.1)
    if n == 0:
        return np.repeat(flat[:,None],len(NAMES),axis=1), np.zeros(batch)
    x = np.eye(10)[digits]
    counts = x.sum(1)
    def smooth(c):
        return (c+2)/(c.sum(-1,keepdims=True)+20)
    bayes = smooth(counts)
    recent = smooth((x*.84**np.arange(n)[::-1,None,None]).sum(1))
    mask = (digits[:,:-1]==digits[:,-1:])
    transition = smooth((x[:,1:]*mask[...,None]).sum(1))
    repeat = .75*flat+.25*x[:,-1]
    change, odds = bayes,np.zeros(batch)
    if n>=12:
        # Dirichlet(2,...,2) integrated sequence likelihood. Equal prior odds for a midpoint break.
        cumulative = np.cumsum(np.log(np.arange(1,n+21)))
        def marginal(c,m):
            return cumulative[c.astype(int)].sum((1,2))+6*(math.lgamma(20)-math.lgamma(20+m))
        left = x[:,:n//2].sum(1)
        right = counts-left
        logbf = marginal(left,n//2)+marginal(right,n-n//2)-marginal(counts,n)
        odds = 1/(1+np.exp(-np.clip(logbf,-60,60)))
        change = bayes+(smooth(right)-bayes)*odds[:,None,None]
    nets = [_network(x,d) for d in (False,True)] if n>=12 else [flat,flat]
    return np.stack([flat,bayes,recent,transition,repeat,change,*nets],axis=1),odds


def ensemble(pred, evidence):
    # Half the mass stays on the uniform control. Weights use only earlier realized outcomes.
    w = np.exp(np.clip(evidence-evidence.max(1,keepdims=True),-80,0))
    w /= w.sum(1,keepdims=True)
    w *= .5
    w[:,0] += .5
    return (pred*w[:,:,None,None]).sum(1), w


def evaluate(pred, probs, actual):
    idx = actual[:,None,:,None]
    gains = np.log(10*np.take_along_axis(pred,idx,axis=3)[...,0]).sum(2)
    observed = np.take_along_axis(probs,actual[...,None],axis=2)[...,0]
    brier = (1-2*observed+(probs**2).sum(2)).mean(1)
    return gains,np.log(10*observed).sum(1),brier


def search(probs, seed, actual=None):
    """Exact factorized score over all tickets. A seeded permutation resolves ties."""
    p = np.asarray(probs)
    if p.shape!=(6,10) or not np.all(p>0) or not np.allclose(p.sum(1),1):
        raise ValueError('invalid digit probabilities')
    scores = np.array([1.])
    for col in p:
        scores = np.multiply.outer(scores,col).ravel()
    ties = np.random.Generator(np.random.PCG64(seed)).permutation(len(scores))
    if actual is not None:
        i = int(actual)
        return 1+int(np.count_nonzero((scores>scores[i])|((scores==scores[i])&(ties<ties[i]))))
    pool = np.flatnonzero(scores>=np.partition(scores,-5)[-5])
    best = pool[np.lexsort((ties[pool],-scores[pool]))[:5]]
    return [f'{i:06}' for i in best]


def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS god_v5(day TEXT PRIMARY KEY, forecast TEXT NOT NULL, result TEXT)')


def comparison(db):
    rows = {day:json.loads(raw) for day,raw in db.execute(
        'SELECT day,result FROM god_v5 WHERE result IS NOT NULL ORDER BY day')}
    wins = dict(v2=0,v3=0,v4=0,v5=0,control=0)
    common = 0
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if {'god_v3_pairs','god_v4'}<=tables:
        for day,a,b in db.execute('SELECT a.day,a.result,b.result FROM god_v3_pairs a JOIN god_v4 b '
                                  'ON a.day=b.day WHERE a.result IS NOT NULL AND b.result IS NOT NULL'):
            r,s = json.loads(a),json.loads(b)
            if day not in rows or not (r['actual']==s['actual']==rows[day]['actual']):
                continue
            common += 1
            wins['v2'] += int(r['v2'])
            wins['v3'] += int(r['v3'])
            wins['v4'] += int(s['hit'])
            wins['v5'] += int(rows[day]['hit'])
            wins['control'] += int(r['random'])
    n = len(rows)
    stats = list(rows.values())
    return dict(common=common,wins=wins,draws=n,hits=sum(r['hit'] for r in stats),
                brier=sum(r['brier'] for r in stats)/n if n else None,
                calibration=calibration(stats), log_gain=sum(r['gain'] for r in stats))


def calibration(rows):
    bins = np.zeros((10,3))
    for r in rows:
        bins += np.array(r['bins'])
    return dict(n=int(bins[:,0].sum()), bins=bins.tolist(),
                ece=float(np.abs(bins[:,1]-bins[:,2]).sum()/max(1,bins[:,0].sum())))


def forecast(day, clock=None):
    target = god._canonical_target(day)
    clock = clock or (lambda:datetime.now(THAILAND_TZ))
    with god.connection() as db:
        setup(db)
        def read():
            return db.execute('SELECT forecast,result FROM god_v5 WHERE day=?',(day,)).fetchone()
        row = read()
        if not row:
            if not god._target_is_open(target,clock()):
                raise god.ClosedTarget(day)
            rows = [json.loads(r[0]) for r in db.execute(
                'SELECT result FROM god_v5 WHERE result IS NOT NULL AND day<? ORDER BY day',(day,))]
            x = np.array([list(map(int,r['actual'])) for r in rows[-64:]],int).reshape(1,-1,6)
            pred,change = models(x)
            evidence = np.asarray([r['gains'] for r in rows[-32:]]).reshape(-1,8).sum(0)
            p,w = ensemble(pred,evidence[None])
            seed = int(hashlib.sha256((VERSION+day).encode()).hexdigest()[:12],16)
            numbers = search(p[0],seed)
            now = clock()
            if not god._target_is_open(target,now):
                raise god.ClosedTarget(day)
            f = dict(protocol=VERSION,target_date=day,registered_at=now.isoformat(),seed=seed,
                     training=len(rows),pred=pred[0].tolist(),probs=p[0].tolist(),numbers=numbers,
                     weights=dict(zip(NAMES,w[0].tolist())),change=float(change[0]) if len(rows)>=12 else None)
            db.execute('INSERT OR IGNORE INTO god_v5(day,forecast) VALUES (?,?)',(day,json.dumps(f)))
            row = read()
        payload = json.loads(row[0])
        del payload['pred'],payload['probs']
        try:
            report = json.loads(REPORT.read_text('utf8'))
        except (OSError,ValueError):
            report = None
        return dict(**payload,ok=True,comparison=comparison(db),simulation=report,
                    result=json.loads(row[1]) if row[1] else None)


def settle(results, now=None):
    now = now or datetime.now(THAILAND_TZ)
    with god.connection() as db:
        setup(db)
        for day,raw in db.execute('SELECT day,forecast FROM god_v5 WHERE result IS NULL').fetchall():
            date = god._canonical_target(day)
            if date not in results or god._target_is_open(date,now):
                continue
            f = json.loads(raw)
            actual = results[date][0]
            y = np.array(list(map(int,actual)))
            p = np.asarray(f['probs'])
            gains,gain,brier = evaluate(np.array([f['pred']]),p[None],y[None])
            rank = search(p,f['seed'],actual)
            if (rank<=5)!=(actual in f['numbers']):
                raise ValueError('V5 replay mismatch')
            bins = np.zeros((10,3))
            for col,digit in zip(p,y):
                bins[min(9,int(col.max()*10))] += [1,col.max(),int(col.argmax()==digit)]
            r = dict(actual=actual,hit=rank<=5,rank=rank,gains=gains[0].tolist(),
                     gain=float(gain[0]),brier=float(brier[0]),bins=bins.tolist())
            db.execute('UPDATE god_v5 SET result=? WHERE day=? AND result IS NULL',(json.dumps(r),day))
