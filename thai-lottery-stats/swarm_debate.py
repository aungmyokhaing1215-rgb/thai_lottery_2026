"""Super Swarm AI debate — work item 7: 10 rounds, evidence codes, anonymous prior summary."""

from contextlib import contextmanager
import json
import re

import omega_council
import swarm_roster
import swarm_store

VOTES = ('support', 'reject', 'abstain')
ROUNDS = 10
REASON_LIMIT = 140
SHORT_REASON_LIMIT = 80


def tally(votes):
    """Count vote strings or dicts into {'support', 'reject', 'abstain'}; ignore unknowns."""
    counts = {vote: 0 for vote in VOTES}
    for entry in votes or ():
        vote = entry.get('vote') if isinstance(entry, dict) else entry
        if isinstance(vote, str):
            vote = vote.strip().lower()
            if vote in counts:
                counts[vote] += 1
    return counts


def _strip_fences(text):
    text = text.strip()
    if text.startswith('```'):
        text = re.sub(r'^```[A-Za-z0-9_-]*\s*', '', text)
        if text.endswith('```'):
            text = text[:-3].rstrip()
    return text.strip()


def _invalid(reason, evidence_code=None):
    return {'vote': 'abstain', 'reason': reason, 'evidence_code': evidence_code}


def parse_vote(raw, valid_codes=()):
    """Parse one model vote; bad JSON/vote → abstain/invalid_response, bad code → invalid_evidence."""
    text = _strip_fences(raw) if isinstance(raw, str) else ''
    obj = None
    if text:
        try:
            obj = json.loads(text)
        except (TypeError, ValueError):
            match = re.search(r'\{.*\}', text, re.S)
            if match:
                try:
                    obj = json.loads(match.group())
                except ValueError:
                    obj = None
    if not isinstance(obj, dict):
        return _invalid('invalid_response')
    vote = obj.get('vote')
    if isinstance(vote, str):
        vote = vote.strip().lower()
    code = obj.get('evidence_code')
    safe_code = code if isinstance(code, str) else None
    if vote not in VOTES:
        return _invalid('invalid_response', safe_code)
    codes = tuple(valid_codes or ())
    if not isinstance(code, str) or not code.strip() or code not in codes:
        return _invalid('invalid_evidence', safe_code)
    reason = obj.get('reason')
    reason = reason.strip() if isinstance(reason, str) else ''
    return {'vote': vote, 'reason': reason[:REASON_LIMIT], 'evidence_code': code}


@contextmanager
def _db_connection(db):
    if db is None:
        yield None
    elif hasattr(db, 'execute'):
        swarm_store.ensure_schema(db)
        yield db
    else:
        with swarm_store.connection(db) as conn:
            yield conn


def _phase(round_no):
    phases = getattr(omega_council, 'PHASES', ())
    if not phases:
        return ''
    return phases[(round_no - 1) % len(phases)]


def _prompt(role_id, summary, codes, round_no, prior_tally=None, prior_reasons=()):
    role = swarm_roster.ROLE_BY_ID.get(role_id, {'label_th': role_id, 'instruction': ''})
    lines = [
        f"รอบที่ {round_no} — {role['label_th']}: {role['instruction']}",
        f"หลักฐาน: {summary}",
    ]
    if codes:
        lines.append("รหัสหลักฐานที่ใช้ได้: " + ", ".join(str(code) for code in codes))
    if prior_tally is not None:
        lines.append(
            "รอบก่อน: support {support} / reject {reject} / abstain {abstain}".format(
                **prior_tally))
        if prior_reasons:
            lines.append("เหตุผลย่อจากรอบก่อน: " + " | ".join(prior_reasons))
        phase = _phase(round_no)
        if phase:
            lines.append(f"Phase: {phase}")
    lines.append("ตอบ JSON เดียว {vote, reason, evidence_code}")
    return "\n".join(lines)


def run_debate(target_date, *, call, evidence, roles=None, db=None, now=None):
    """Run ROUNDS sequential rounds over roles; each round sees only anonymous prior totals."""
    if not isinstance(evidence, dict):
        raise ValueError('evidence must be a dict')
    summary = evidence.get('summary', '')
    summary = summary if isinstance(summary, str) else str(summary)
    codes = tuple(evidence.get('codes') or ())
    if roles is None:
        role_list = tuple(swarm_roster.ROLE_IDS)
    elif isinstance(roles, str):
        role_list = (roles,)
    else:
        role_list = tuple(roles)
    created_at = swarm_store.now_iso(now)
    rounds = []
    all_votes = []
    with _db_connection(db) as conn:
        for round_no in range(1, ROUNDS + 1):
            prior_tally = None
            prior_reasons = ()
            if rounds:
                prior_tally = tally(rounds[-1]['votes'])
                seen = []
                for vote in rounds[-1]['votes']:
                    text = (vote.get('reason') or '').strip()[:SHORT_REASON_LIMIT]
                    if text and text not in seen:
                        seen.append(text)
                prior_reasons = seen[:3]
            round_votes = []
            for role_id in role_list:
                prompt = _prompt(role_id, summary, codes, round_no,
                                 prior_tally, prior_reasons)
                raw = call(role_id, prompt, round_no)
                parsed = parse_vote(raw, codes)
                entry = {'role_id': role_id, 'vote': parsed['vote'],
                         'reason': parsed['reason'], 'evidence_code': parsed['evidence_code']}
                round_votes.append(entry)
                if conn is not None:
                    conn.execute(
                        'INSERT OR IGNORE INTO swarm_debate_votes('
                        'target_date, round, role_id, vote, reason, evidence_code, created_at) '
                        'VALUES(?,?,?,?,?,?,?)',
                        (target_date, round_no, role_id, parsed['vote'], parsed['reason'],
                         parsed['evidence_code'], created_at))
            rounds.append({'round': round_no, 'tally': tally(round_votes),
                           'votes': round_votes})
            all_votes.extend(round_votes)
        if conn is not None:
            conn.commit()
    overall = tally(all_votes)
    if overall['support'] > overall['reject']:
        verdict = 'support'
    elif overall['reject'] > overall['support']:
        verdict = 'reject'
    else:
        verdict = 'split'
    return {'target_date': target_date, 'rounds': rounds, 'tally': overall,
            'verdict': verdict}
