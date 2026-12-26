import json, re, sqlite3, threading
from concurrent.futures import ThreadPoolExecutor, as_completed

DEFAULT_MODEL = "deepseek/deepseek-v4.1-flash"
PROMPT_VERSION = "2"
TASK = ("Vote on evidence of advantage for a fair iid lottery from synthetic mean log gains; "
        "hypothesis only exploratory, never confirmatory.")

SPECIALISTS = (
    ("frequentist_statistician",
     "Compare synthetic mean log gains with an iid fair-lottery null, quantify sampling uncertainty, "
     "and avoid claiming confirmatory support for an exploratory hypothesis."),
    ("bayesian_statistician",
     "Apply a skeptical prior to any edge over fair iid lottery draws and update from synthetic mean log "
     "gains; support only if the posterior shift is substantial despite exploratory status."),
    ("experimental_designer",
     "Audit seeds, sample sizes, and synthetic draw construction for confounds that could manufacture an "
     "advantage over a fair iid lottery; label every inference exploratory."),
    ("multiple_testing_analyst",
     "Check whether scanning many lags and offsets inflates apparent mean log gains; account for "
     "multiplicity before voting on advantage over fair iid synthetic draws."),
    ("power_and_effect_analyst",
     "Estimate detectable effect sizes for synthetic mean log gains against a fair iid baseline; abstain "
     "when power is too low to distinguish a real edge from noise."),
    ("ml_theorist",
     "Separate in-sample pattern fitting from generalization when judging whether a model beats fair iid "
     "lottery expectation on synthetic mean log gains."),
    ("sequence_modeler",
     "Look for exploitable serial dependence in synthetic log outcomes; reject support if the sequence "
     "behaves like a fair iid lottery or the apparent edge is unstable."),
    ("feature_and_signal_engineer",
     "Assess whether engineered lag and offset features create genuine mean log gain advantage over fair "
     "iid draws or merely encode synthetic noise."),
    ("calibration_specialist",
     "Verify probability calibration and baseline-rate assumptions for fair iid synthetic lotteries before "
     "accepting evidence of advantage in mean log gains."),
    ("leakage_auditor",
     "Hunt for data leakage, lookahead, or target contamination in the synthetic mean log gain evaluation; "
     "reject support when advantage may come from an unfair setup."),
    ("pattern_miner",
     "Search synthetic log-gain sequences for repeatable motifs beyond fair iid expectation, discount "
     "cherry-picked patterns, and keep conclusions exploratory."),
    ("time_series_analyst",
     "Evaluate autocorrelation, drift, and regime stability in synthetic log gains relative to fair iid "
     "draws; support only if advantage persists across segments."),
    ("regime_detector",
     "Test whether an apparent lottery advantage is confined to one synthetic regime or parameter choice; "
     "abstain or reject when evidence is not stable."),
    ("anomaly_hunter",
     "Inspect outliers and rare synthetic paths driving mean log gains; decide whether they reveal genuine "
     "edge over a fair iid lottery or small-sample artifacts."),
    ("null_hypothesis_critic",
     "Steelman the fair iid lottery null for synthetic mean log gains and require strong counterevidence "
     "before supporting any exploratory advantage claim."),
    ("p_hacking_critic",
     "Detect selective reporting, optional stopping, and lag/offset fishing in the evidence; withdraw "
     "support unless the fair iid comparison is corrected or pre-specified."),
    ("selection_bias_critic",
     "Check survivor, seed, and sample selection in synthetic lottery trials; reject advantage claims that "
     "could arise from biased filtering rather than a fair iid process."),
    ("replication_judge",
     "Judge whether synthetic mean log gain advantage replicates across independent seeds and splits "
     "against fair iid draws; support only consistent replication."),
    ("evidence_synthesizer",
     "Weigh the anonymous votes from the preceding round together with quantitative signals, integrate "
     "disagreement without following roles, and vote on exploratory advantage."),
    ("exploratory_verdict_judge",
     "Act as final exploratory judge comparing fair iid lottery baseline with synthetic mean log gains; "
     "honor uncertainty and cast a conservative verdict on advantage."),
)
ROLES = tuple(role for role, _ in SPECIALISTS)
SPECIALIST_INSTRUCTIONS = dict(SPECIALISTS)

PHASES = (
    "Phase 1 blind review: form your own view from the shared context before considering any council votes.",
    "Phase 2 evidence audit: challenge baselines, assumptions, and synthetic data construction in prior opinions.",
    "Phase 3 quantitative cross-check: compare lag and offset choices with the fair iid null and revisit weak claims.",
    "Phase 4 devil's advocate: argue the strongest case that no advantage exists and test whether supporters answer it.",
    "Phase 5 replication: emphasize stability across seeds, segments, and independent samples before supporting.",
    "Phase 6 multiplicity: penalize scanning over many lags and offsets and demand corrected exploratory evidence.",
    "Phase 7 mechanism: ask whether a plausible mechanism or only noise explains synthetic mean log gain advantage.",
    "Phase 8 risk: weigh false-positive cost against missed exploratory signal and abstain when evidence is thin.",
    "Phase 9 convergence: identify where anonymous preceding-round votes agree or conflict and refine your position.",
    "Phase 10 final exploratory ballot: cast your final vote knowing the analysis is exploratory only and not confirmatory.",
)
ROUNDS = len(PHASES)
ATTEMPTS = 3
MODES = {"quick": 10, "deep": 50, "ultra": 200, "omega": 1000, "research": 1000}
PLANS = {"quick": (10, 1), "deep": (10, 5), "ultra": (20, 10), "omega": (20, 10), "research": (20, 10)}


def _context(context):
    return context if isinstance(context, str) else json.dumps(context, sort_keys=True, default=str)


def _anonymous_previous(prev, rnd):
    out = []
    for item in prev or []:
        if not isinstance(item, dict):
            continue
        if "round" in item and item["round"] != rnd - 1:
            continue
        entry = {key: item[key] for key in ("vote", "lag", "offset", "reason") if key in item}
        if "vote" in entry:
            out.append(entry)
    out.sort(key=lambda vote: (str(vote.get("vote", "")), vote.get("lag", 0),
                               vote.get("offset", 0), str(vote.get("reason", ""))))
    return out


def _prompt(role, ctx, rnd, prev):
    instruction = SPECIALIST_INSTRUCTIONS.get(role, "Evaluate evidence of advantage over a fair iid lottery.")
    phase = PHASES[(rnd - 1) % len(PHASES)]
    prior = _anonymous_previous(prev, rnd)
    return (f"Omega council prompt v{PROMPT_VERSION}, round {rnd}. Specialist {role}: {instruction} "
            f"Shared task: {TASK} Phase instruction: {phase} "
            f"Context: {ctx}. "
            f"Only anonymized votes from the immediately preceding round: "
            f"{json.dumps(prior, sort_keys=True, separators=(',', ':'))}. "
            "Never use older rounds or role identifiers. Return JSON only: "
            '{"vote":"support|reject|abstain","lag":1..20,"offset":0..9,"reason":"<=120 chars"}')


def _total(resp):
    try: return max(0, int(resp.get("usage", {}).get("total_tokens", 0)))
    except Exception: return 0


def _invoke(call, prompt):
    if call is None:
        import llm_god
        if llm_god.MODEL != DEFAULT_MODEL:
            raise RuntimeError(f"llm_god.MODEL must equal {DEFAULT_MODEL!r}, got {llm_god.MODEL!r}")
        return llm_god._call_model(prompt, stage="omega", max_tokens=12000)
    try: return call(prompt, stage="omega", max_tokens=3000)
    except TypeError as exc:
        if "unexpected keyword" in str(exc): return call(prompt)
        raise


def _vote(resp):
    try:
        content = resp["content"]
        if isinstance(content, str):
            try: obj = json.loads(content)
            except Exception:
                match = re.search(r"\{.*\}", content, re.S)
                if not match: return None
                obj = json.loads(match.group())
        else: obj = content
        if not isinstance(obj, dict): return None
        vote, lag, offset, reason = str(obj.get("vote", "")).lower(), obj.get("lag"), obj.get("offset"), obj.get("reason")
        if vote not in ("support", "reject", "abstain"): return None
        if type(lag) is not int or type(offset) is not int: return None
        if not 1 <= lag <= 20 or not 0 <= offset <= 9: return None
        if not isinstance(reason, str): return None
        reason = reason.strip()
        if not reason or len(reason) > 120: return None
        return {"vote": vote, "lag": lag, "offset": offset, "reason": reason}
    except Exception: return None


def _tally_verdict(counts):
    top = max(counts.values())
    winners = [name for name, count in counts.items() if count == top]
    return winners[0] if len(winners) == 1 else "abstain"


def _hypotheses(votes):
    groups = {}
    for vote in votes:
        counts = groups.setdefault((vote["lag"], vote["offset"]), {"support": 0, "reject": 0, "abstain": 0})
        counts[vote["vote"]] += 1
    out = []
    for (lag, offset), counts in sorted(groups.items()):
        out.append({"lag": lag, "offset": offset, "verdict": _tally_verdict(counts)})
    return out


def _verdict(votes):
    counts = {"support": 0, "reject": 0, "abstain": 0}
    for vote in votes:
        if vote.get("vote") in counts:
            counts[vote["vote"]] += 1
    if not any(counts.values()):
        return "abstain"
    return _tally_verdict(counts)


def run(db_path, context, mode="omega", call=None):
    mode = str(mode).lower()
    if mode not in MODES: raise ValueError(f"unknown mode: {mode}")
    plan_roles_count, plan_rounds = PLANS[mode]
    plan_roles = ROLES[:plan_roles_count]
    ctx = _context({"context": context, "mode": mode, "prompt_version": PROMPT_VERSION})
    budget = MODES[mode]
    db = sqlite3.connect(db_path, check_same_thread=False)
    db.execute("CREATE TABLE IF NOT EXISTS omega_votes (context TEXT, round INTEGER, role TEXT, vote TEXT, "
               "lag INTEGER, offset INTEGER, reason TEXT, PRIMARY KEY(context, round, role))")
    db.execute("CREATE TABLE IF NOT EXISTS omega_usage (context TEXT PRIMARY KEY, calls INTEGER NOT NULL, "
               "tokens INTEGER NOT NULL)")
    db.commit()
    rows = db.execute("SELECT round,role,vote,lag,offset,reason FROM omega_votes WHERE context=? ORDER BY round,role",
                      (ctx,)).fetchall()
    votes, done = [], set()
    for rnd, role, vote, lag, offset, reason in rows:
        if rnd in range(1, plan_rounds + 1) and role in plan_roles:
            done.add((rnd, role))
            votes.append({"round": rnd, "role": role, "vote": vote, "lag": lag, "offset": offset, "reason": reason})
    usage = db.execute("SELECT calls,tokens FROM omega_usage WHERE context=?", (ctx,)).fetchone()
    calls, tokens = (int(usage[0]), int(usage[1])) if usage else (0, 0)
    lock = threading.Lock()

    def persist_usage():
        db.execute("INSERT OR REPLACE INTO omega_usage VALUES(?,?,?)", (ctx, calls, tokens))
        db.commit()

    def work(role, rnd, prompt):
        nonlocal calls, tokens
        for _ in range(ATTEMPTS):
            with lock:
                if calls >= budget: return None
                calls += 1
                persist_usage()
            try: resp = _invoke(call, prompt)
            except Exception: continue
            with lock:
                tokens += _total(resp)
                persist_usage()
            result = _vote(resp)
            if result: return result
        return None

    for rnd in range(1, plan_rounds + 1):
        pending = [role for role in plan_roles if (rnd, role) not in done]
        if not pending: continue
        if calls >= budget: break
        prev = [{"vote": vote["vote"], "lag": vote["lag"], "offset": vote["offset"], "reason": vote["reason"]}
                for vote in votes if vote["round"] == rnd - 1]
        with ThreadPoolExecutor(4) as executor:
            futures = {executor.submit(work, role, rnd, _prompt(role, ctx, rnd, prev)): role for role in pending}
            for future in as_completed(futures):
                role, result = futures[future], future.result()
                if not result: continue
                with lock:
                    db.execute("INSERT OR REPLACE INTO omega_votes VALUES(?,?,?,?,?,?,?)",
                               (ctx, rnd, role, result["vote"], result["lag"], result["offset"], result["reason"]))
                    db.commit()
                done.add((rnd, role))
                votes.append({"round": rnd, "role": role, **result})
        if any((rnd, role) not in done for role in plan_roles):
            break
    db.close()
    votes.sort(key=lambda item: (item["round"], item["role"]))
    planned = len(plan_roles) * plan_rounds
    completed = bool(len(done) == planned)
    fully_finished_rounds = sum(1 for rnd in range(1, plan_rounds + 1)
                                if all((rnd, role) in done for role in plan_roles))
    return {"roles": len({role for _, role in done}), "rounds": fully_finished_rounds,
            "fully_finished_rounds": fully_finished_rounds,
            "planned": planned, "calls": calls, "tokens": tokens, "completed": completed,
            "verdict": _verdict(votes), "votes": votes, "hypotheses": _hypotheses(votes)}
