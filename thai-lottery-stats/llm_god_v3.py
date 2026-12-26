"""Prospective LLM GOD challenger. No file, cache, model or network access."""
import hashlib
import json
import math
import random
import re
from collections import Counter
from datetime import datetime

PROTOCOL = 'llm-god-v3'
TRIALS = 999
MODELS = ('bayes', 'recent', 'transition', 'pair', 'critic')


def _stats(rows):
    """Maximum deviations over all positions. Scan possible splits with >=5 on each side."""
    n = len(rows)
    entropy, bias, shift, split = [], 0., 0., None
    for column in zip(*rows):
        counts = Counter(column)
        entropy.append(-sum(c/n * math.log2(c/n) for c in counts.values()))
        bias = max(bias, 10 * sum(c*c for c in counts.values()) / n - n)
        left = Counter()
        for k, digit in enumerate(column, 1):
            left[digit] += 1
            if 5 <= k <= n-5:
                # Also check digits absent in the newest observation.
                score = max(abs(left[d]*n-k*c) for d, c in counts.items()) / math.sqrt(n*k*(n-k))
                if score > shift:
                    shift, split = score, k
    return bias, min(entropy), shift, split


def diagnostics(rows, rng):
    # A fixed trailing window bounds CPU. Simulate the whole search, including the split scan.
    rows = rows[-48:]
    result = dict(n=len(rows), trials=0, flag=False)
    if len(rows) < 10:
        return result
    bias, entropy, shift, split = _stats(rows)
    extreme = [0, 0, 0]
    for _ in range(TRIALS):
        b, e, s, _ = _stats([f'{rng.randrange(1000000):06}' for _ in rows])
        for i, event in enumerate((b >= bias, e <= entropy+1e-12, s >= shift)):
            extreme[i] += event
    # Bonferroni across three diagnostics, per draw only. Never a promotion test.
    p = [min(1., 3*(x+1)/(TRIALS+1)) for x in extreme]
    return dict(n=len(rows), trials=TRIALS, entropy=round(entropy, 4), bias=round(bias, 4),
                shift=round(shift, 4), split=split, adjusted_p=p, flag=min(p)<.05)


def predict(day, parent, pairs):
    # pairs are chronological and contain only resolved V3 targets strictly before this draw.
    rows = [item['actual'] for item in pairs]
    seed = hashlib.sha256(f'{PROTOCOL}|{day}'.encode()).hexdigest()
    diag = diagnostics(rows, random.Random(seed))
    rejected = set(map(str, parent['critique'].get('rejected', [])))
    candidates = sorted(set(parent['candidates']) - rejected)
    if len(candidates)<5 or not all(re.fullmatch('[0-9]{6}', x) for x in candidates):
        raise ValueError('invalid candidate pool')
    # Use only within-set comparisons. These scores are not probabilities of winning.
    columns = list(zip(*rows))
    critique = {item['number']:float(item['score']) for item in parent['critique'].get('scored', [])
                if isinstance(item,dict) and isinstance(item.get('number'),str)
                and isinstance(item.get('score'),(int,float)) and 0<=item['score']<=10}
    scores = {key: {} for key in MODELS}
    for x in candidates:
        scores['bayes'][x] = sum(math.log(2+col.count(d)) for col,d in zip(columns,x))
        scores['recent'][x] = sum(.94**i * sum(a==b for a,b in zip(x,r))
                                  for i,r in enumerate(reversed(rows)))
        scores['transition'][x] = sum(math.log(2+sum(a==col[-1] and b==d for a,b in zip(col,col[1:])))
                                      for col,d in zip(columns,x))
        scores['pair'][x] = sum(math.log(5+sum(x[i:i+2]==r[i:i+2] for r in rows)) for i in range(5))
        scores['critic'][x] = critique.get(x, 5.)
    # Stable per-draw tie breaking. Prior successes update weights using exact hits only.
    tie = {x: hashlib.sha256((seed+x).encode()).digest() for x in candidates}
    weights, panels, points = {}, {}, Counter()
    contributions = {}
    for key, values in scores.items():
        wins = sum(key in r['winning_models'] for r in pairs)
        weights[key] = (1+wins)/(200000+len(pairs))
        panels[key] = sorted(candidates, key=lambda x:(-values[x],tie[x]))[:5]
        levels = {v:i for i,v in enumerate(sorted(set(values.values())))}
        contributions[key] = {x: weights[key]*levels[v]/max(1,len(levels)-1)
                              for x, v in values.items()}
        points.update(contributions[key])
    # Adversarial review: identify choices sensitive to leaving one model out.
    chosen = sorted(candidates, key=lambda x:(-points[x],tie[x]))[:5]
    unstable = set()
    for omitted in MODELS:
        def rank(x):
            return (-sum(contributions[k][x] for k in MODELS if k != omitted), tie[x])
        without = sorted(candidates, key=rank)[:5]
        unstable.update(set(chosen)-set(without))
    return dict(protocol=PROTOCOL, target_date=day, numbers=chosen, models=panels,
                weights=weights, training_draws=len(rows), diagnostics=diag,
                unstable=sorted(unstable), overlap=len(set(chosen)&set(parent['numbers'])),
                candidate_count=len(candidates), baseline=[f'{x:06}' for x in random.Random(seed+'control').sample(range(1000000),5)])


def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS god_v3_pairs (day TEXT PRIMARY KEY, '
               'forecast TEXT NOT NULL, result TEXT)')


def history(db, before='9999-12-31'):
    return [json.loads(r[0]) for r in db.execute(
        'SELECT result FROM god_v3_pairs WHERE day<? AND result IS NOT NULL ORDER BY day', (before,))]


def attach(db, parent, clock, is_open):
    day = parent['target_date']
    target = datetime.fromisoformat(day).date()
    setup(db)
    def existing():
        return db.execute('SELECT forecast,result FROM god_v3_pairs WHERE day=?',(day,)).fetchone()
    row = existing()
    if not row and is_open(target, clock()) and not parent.get('reward'):
        forecast = predict(day, parent, history(db,day))
        now = clock()
        if is_open(target, now):
            forecast['registered_at'] = now.isoformat()
            db.execute('INSERT OR IGNORE INTO god_v3_pairs(day,forecast) VALUES (?,?)',
                       (day,json.dumps(forecast)))
            row = existing()
    if not row:
        return None
    payload = json.loads(row[0])
    payload['result'] = json.loads(row[1]) if row[1] else None
    pairs = history(db)
    payload['comparison'] = dict(draws=len(pairs), expected=len(pairs)*5/1e6,
        **{key:sum(r[key] for r in pairs) for key in ('v2','v3','random')})
    return payload


def settle(db, day, actual, parent, now, is_open):
    setup(db)
    if is_open(datetime.fromisoformat(day).date(), now):
        return
    row = db.execute('SELECT forecast FROM god_v3_pairs WHERE day=? AND result IS NULL',(day,)).fetchone()
    if not row:
        return
    f = json.loads(row[0])
    def matches(nums):
        return max(sum(a==b for a,b in zip(x,actual)) for x in nums)
    result = dict(day=day, actual=actual, v2=actual in parent['numbers'], v3=actual in f['numbers'],
                  in_candidates=actual in parent['candidates'],
                  rejected=actual in parent['critique'].get('rejected', []),
                  random=actual in f['baseline'], v2_positions=matches(parent['numbers']),
                  v3_positions=matches(f['numbers']),
                  winning_models=[k for k,v in f['models'].items() if actual in v])
    db.execute('UPDATE god_v3_pairs SET result=? WHERE day=? AND result IS NULL',(json.dumps(result),day))
