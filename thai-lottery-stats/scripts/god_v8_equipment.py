"""Offline Oracle 8 equipment CSV validator and digit summarizer."""
import argparse, csv, json, math, sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlparse
REQUIRED=("machine_id","ball_set_id","draw_date","source_url","announced_at","draw_at"); FORECAST=("forecast","forecast_input","forecast_numbers","prediction","predicted","predicted_digits"); RESULTS=("result","results","actual","prize","prize1","outcome","outcomes"); BANNED=set(FORECAST)|set(RESULTS); BKK=timezone(timedelta(hours=7)); DIGITS="0123456789"; GROUPS=("machine_id","ball_set_id","maintenance","temperature_band","humidity_band")
def _https(v,n):
    u=urlparse(v.strip())
    if u.scheme!="https" or not u.netloc: raise ValueError(f"{n} must be HTTPS")
    return v.strip()
def _when(v,n):
    d=datetime.fromisoformat(v.strip().replace("Z","+00:00"))
    if d.tzinfo is None or d.utcoffset() is None: raise ValueError(f"{n} must be timezone-aware")
    return d
def _num(v,n,lo=None,hi=None):
    x=float(v)
    if not math.isfinite(x) or (lo is not None and x<lo) or (hi is not None and x>hi): raise ValueError(f"bad {n}")
    return x
def _banned(name):
    low=name.strip().lower()
    return low in BANNED or "forecast" in low or "outcome" in low
def _tband(r):
    v=r.get("temperature","")
    if not v: return "unknown"
    x=float(v)
    return "<20" if x<20 else "20-30" if x<30 else ">=30"
def _hband(r):
    v=r.get("humidity","")
    if not v: return "unknown"
    x=float(v)
    return "<40" if x<40 else "40-60" if x<60 else ">=60"
def _gkey(r,name):
    if name=="machine_id": return r["machine_id"]
    if name=="ball_set_id": return r["ball_set_id"]
    if name=="maintenance": return r.get("maintenance") or "unknown"
    if name=="temperature_band": return _tband(r)
    return _hband(r)
def load_rows(path,has_outcomes=False):
    # has_outcomes is kept for API compatibility; forecast/outcome columns are always rejected.
    with open(path,newline="",encoding="utf-8-sig") as f:
        rd=csv.DictReader(f); names=[c for c in (rd.fieldnames or ()) if c is not None]; fields=set(names)
        if (bad:=[c for c in names if _banned(c)]): raise ValueError("forecast/outcome columns are not allowed: "+", ".join(bad))
        if (miss:=[c for c in REQUIRED if c not in fields]): raise ValueError("missing columns: "+", ".join(miss))
        rows,dates=[],set()
        for line,raw in enumerate(rd,2):
            row={k:(v or "").strip() for k,v in raw.items() if k is not None}
            try:
                d=date.fromisoformat(row["draw_date"])
                if not row["machine_id"] or not row["ball_set_id"]: raise ValueError("machine_id and ball_set_id required")
                if d in dates: raise ValueError("duplicate draw_date")
                dates.add(d); _https(row["source_url"],"source_url")
                ann=_when(row["announced_at"],"announced_at"); draw=_when(row["draw_at"],"draw_at")
                if ann>=draw: raise ValueError("announced_at must be before draw_at")
                if draw.astimezone(BKK).date()!=d: raise ValueError("draw_at Bangkok local date must equal draw_date")
                if row.get("video_url"): _https(row["video_url"],"video_url")
                if row.get("timestamp_seconds"): _num(row["timestamp_seconds"],"timestamp_seconds",0)
                if row.get("temperature"): _num(row["temperature"],"temperature")
                if row.get("humidity"): _num(row["humidity"],"humidity",0,100)
            except ValueError as e: raise ValueError(f"line {line}: {e}") from e
            row["_date"]=d; rows.append(row)
        return rows
def _stats(st):
    n=st["n"]
    return {"n":n,"standard_error":None if n==0 else math.sqrt(0.09/n),"positions":{str(i):{"n":n,"counts":{d:st["positions"][str(i)].get(d,0) for d in DIGITS}} for i in range(1,7)}}
def summarize(rows,path):
    out={}
    with open(path,newline="",encoding="utf-8-sig") as f:
        rd=csv.DictReader(f)
        if not {"date","prize1"}<=set(rd.fieldnames or ()): raise ValueError("outcomes need date,prize1")
        for line,raw in enumerate(rd,2):
            try:
                d=date.fromisoformat((raw.get("date") or "").strip()); p=(raw.get("prize1") or "").strip()
                if d in out: raise ValueError("duplicate outcome date")
                if len(p)!=6 or any(c not in DIGITS for c in p): raise ValueError("prize1 must be exactly 6 ASCII digits")
            except ValueError as e: raise ValueError(f"outcomes line {line}: {e}") from e
            out[d]=p
    cnt=defaultdict(Counter); matched=set()
    for r in rows:
        p=out.get(r["_date"])
        if p is not None: cnt[r["machine_id"]].update(p); matched.add(r["_date"])
    eq={m:{str(i):cnt[m].get(str(i),0) for i in range(10)} for m in sorted({r["machine_id"] for r in rows})}
    known={r["_date"] for r in rows}; dates=set(out)
    unc={"draws":len(rows),"outcomes":len(out),"matched":len(matched),"draws_without_outcome":len(known-dates),"outcomes_without_draw":len(dates-known)}
    groups={name:{} for name in GROUPS}
    for r in rows:
        for name in GROUPS:
            groups[name].setdefault(_gkey(r,name),{"n":0,"positions":{str(i):Counter() for i in range(1,7)}})
    for r in rows:
        p=out.get(r["_date"])
        if p is None: continue
        for name in GROUPS:
            st=groups[name][_gkey(r,name)]; st["n"]+=1
            for i,c in enumerate(p,1): st["positions"][str(i)].update(c)
    grouped={name:{k:_stats(st) for k,st in sorted(groups[name].items())} for name in GROUPS}
    return {"equipment":eq,"uncertainty":unc,"groups":grouped}
def main(argv=None):
    p=argparse.ArgumentParser(description="Validate Oracle 8 equipment CSV offline.")
    p.add_argument("csv"); p.add_argument("--outcomes",help="separate date,prize1 CSV")
    a=p.parse_args(argv)
    try:
        rows=load_rows(a.csv,a.outcomes is not None); res={"valid":True,"draws":len(rows)}
        if a.outcomes: res.update(summarize(rows,a.outcomes))
        print(json.dumps(res,ensure_ascii=False,sort_keys=True)); return 0
    except (OSError,csv.Error,ValueError) as e:
        print(f"error: {e}",file=sys.stderr); return 2
if __name__=="__main__": raise SystemExit(main())
