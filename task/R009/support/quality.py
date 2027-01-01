"""Offline C5 judge. Supply sealed decisions, never feed this module into a router."""
from collections import Counter, defaultdict
from math import expm1, log
from random import Random
from unicodedata import category, normalize

ARMS = ("T", "R", "M", "RM")
KEYS = {"slot", "page", "source"}


def need(ok, message):
    if not ok:
        raise ValueError(message)


def _valid(s):
    if type(s) is not str or not s.strip() or "\x00" in s or "\ufffd" in s:
        return False
    try:
        s.encode("utf-8")
    except UnicodeError:
        return False
    return True


def canonical(s):
    need(_valid(s), "empty, invalid or ambiguous transcription")
    return normalize("NFC", s.replace("\r\n", "\n"))


def critical(s):
    """Preserve order, repetition and spelling. Exact text remains the main judge."""
    return "".join(ch for ch in s if ch in "\r\n" or category(ch)[0] in "NPS")


def distance(a, b):
    """Unicode codepoint Levenshtein, retaining all spaces and punctuation."""
    if a == b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    start = 0
    while start < len(b) and a[start] == b[start]:
        start += 1
    a, b = a[start:], b[start:]
    end = 0
    while end < len(b) and a[-1-end] == b[-1-end]:
        end += 1
    if end:
        a, b = a[:-end], b[:-end]
    if not b:
        return len(a)
    prev = list(range(len(b)+1))
    for i, x in enumerate(a, 1):
        curr = [i]
        for j, y in enumerate(b, 1):
            curr.append(min(prev[j]+1, curr[-1]+1, prev[j-1]+(x != y)))
        prev = curr
    return prev[-1]


def _index(rows, extra):
    result = {}
    for r in rows:
        need(type(r) is dict and set(r) == KEYS | extra, "row schema mismatch")
        need(all(_valid(r[k]) and r[k] == r[k].strip() for k in KEYS), "invalid key")
        need(r["slot"] not in result, "duplicate slot")
        result[r["slot"]] = r
    need(result, "empty audit set")
    return result


def _decision(r, name):
    if r["state"] == "accept":
        need(r["producer"] == name, "wrong producer or teacher fallback")
        return canonical(r["text"])
    need(r["state"] == "error" or (name != "T" and r["state"] == "abstain"),
         "invalid decision state")
    need(r["text"] is None and r["producer"] is None, "non-accept has an output")
    return ""


def _ratio(a, b):
    return a/b if b else None


def _risk(by_source, prefix, eligible, event):
    m = sum(c[eligible] > 0 for c in by_source.values())
    k = sum(c[event] > 0 for c in by_source.values())
    return {prefix+"_eligible_sources": m, prefix+"_affected_sources": k,
            prefix+"_zero_event_source_upper95_iid":
                -expm1(log(.05)/m) if m and not k else None}


def _metrics(name, by_source):
    c = Counter()
    for v in by_source.values():
        c.update(v)
    n, a, good = c["n"], c["accept"], c["correct"]
    report = dict(counts=dict(c), own_em=good/n, own_cer=c["own_edits"]/c["chars"],
                  accepted_em=_ratio(good, a),
                  accepted_cer=_ratio(c["accepted_edits"], c["accepted_chars"]),
                  replay_em=c["final_correct"]/n, replay_cer=c["final_edits"]/c["chars"])
    if name == "T":
        return report
    report.update(takeover=a/n, effective_takeover=good/n, fallback=(n-a)/n,
                  regression=_ratio(c["lost"], c["t_correct"]),
                  accepted_regression=_ratio(c["lost"], c["accepted_t_correct"]),
                  repair=_ratio(c["fixed"], c["t_incorrect_text"]),
                  critical_regression=_ratio(c["critical_lost"], c["t_critical_correct"]),
                  **_risk(by_source, "lost", "t_correct", "lost"),
                  **_risk(by_source, "accepted_lost", "accepted_t_correct", "lost"),
                  **_risk(by_source, "critical_lost", "t_critical_correct", "critical_lost"))
    return report


def _interval(values, draws, reason=None):
    xs = sorted(v for v in values if v is not None)
    if not reason:
        if not xs:
            reason = "no_valid_draws"
        elif xs[0] == xs[-1]:
            reason = "degenerate_draws"
    def q(f):
        pos = (len(xs)-1)*f
        k = int(pos)
        return xs[k] + (pos-k)*(xs[min(k+1,len(xs)-1)]-xs[k])
    return dict(valid=len(xs), invalid=draws-len(xs),
                ci95=None if reason else [q(.025), q(.975)], reason=reason)


def _bootstrap(by_arm, strata, draws, seed):
    """One paired draw of sources across all arms, including rejected slots."""
    pools = defaultdict(list)
    for source in sorted(strata):
        x = by_arm["T"][source]
        vec = [x["n"], x["chars"], x["correct"]]
        for arm in ARMS[1:]:
            a = by_arm[arm][source]
            vec.extend([a["final_correct"]-x["correct"], a["final_edits"]-x["own_edits"],
                        a["lost"], a["accepted_t_correct"], a["correct"]])
        pools[strata[source]].append(vec)
    rng = Random(seed)
    series = defaultdict(list)
    for _ in range(draws):
        batch = []
        for g in sorted(pools):
            pool = pools[g]
            batch.extend(pool[rng.randrange(len(pool))] for _ in pool)
        n, chars, tc, *totals = map(sum, zip(*batch))
        for i, arm in enumerate(ARMS[1:]):
            de, dc, losses, exposure, good = totals[5*i:5*i+5]
            series[arm+"_minus_T_replay_em"].append(de/n)
            series[arm+"_minus_T_replay_cer"].append(dc/chars)
            series[arm+"_regression"].append(_ratio(losses,tc))
            series[arm+"_accepted_regression"].append(_ratio(losses,exposure))
            series[arm+"_effective_takeover"].append(good/n)
        for j, name in ((0,"R"), (5,"M")):
            series["RM_minus_"+name+"_replay_em"].append((totals[10]-totals[j])/n)
            series["RM_minus_"+name+"_replay_cer"].append((totals[11]-totals[j+1])/chars)
            series["RM_minus_"+name+"_effective_takeover"].append((totals[14]-totals[j+4])/n)
    return {key:_interval(vals, draws, "single_source" if len(strata)<2 else None)
            for key,vals in series.items()}


def score(manifest, refs, arms, *, strata=None, draws=2000, seed=20270101):
    """Audit one frozen, independently referenced set. See QUALITY.md for the contract."""
    need(type(draws) is int and draws > 0 and type(seed) is int, "invalid bootstrap settings")
    need(type(arms) is dict and set(arms) == set(ARMS), "four independent arms required")
    index = _index(manifest, set())
    truth = _index(refs, {"gt"})
    decisions = {k:_index(arms[k], {"state","producer","text"}) for k in ARMS}
    for rows in (truth,*decisions.values()):
        need(rows.keys() == index.keys(), "missing or extra slots")
        need(all(all(rows[i][k] == r[k] for k in KEYS) for i,r in index.items()),
             "source or page mismatch")
    pages = {}
    for r in index.values():
        need(pages.setdefault(r["page"],r["source"]) == r["source"], "inconsistent page owner")
    sources = set(pages.values())
    if strata is None:
        strata = {s:"all" for s in sources}
    need(type(strata) is dict and strata.keys() == sources and all(_valid(g) for g in strata.values()),
         "source stratum mismatch")
    groups = {a:defaultdict(Counter) for a in ARMS}
    for i, r in index.items():
        gt = canonical(truth[i]["gt"])
        symbols = critical(gt)
        answers = {a:_decision(decisions[a][i],a) for a in ARMS}
        t = answers["T"]
        teacher_ok = t == gt
        t_sym_ok = bool(t) and critical(t) == symbols
        te = distance(gt,t)
        for a,v in answers.items():
            own = bool(v)
            final = v or t
            own_edits = te if a == "T" else distance(gt,v)
            symbol_ok = bool(final) and critical(final) == symbols
            state = decisions[a][i]["state"]
            groups[a][r["source"]].update(dict(
                n=1, chars=len(gt), accept=int(own), abstain=int(state=="abstain"),
                error=int(state=="error"), correct=int(v==gt),
                accepted_chars=len(gt)*own, accepted_edits=own_edits*own, own_edits=own_edits,
                final_correct=int(final==gt), final_edits=own_edits if own else te,
                final_missing=int(not final), t_correct=int(teacher_ok),
                t_incorrect_text=int(bool(t) and not teacher_ok), t_failed=int(not t),
                accepted_t_correct=int(own and teacher_ok), lost=int(teacher_ok and final!=gt),
                fixed=int(bool(t) and not teacher_ok and final==gt),
                recovered_failure=int(not t and final==gt),
                gt_has_critical=int(bool(symbols)), t_critical_correct=int(t_sym_ok),
                final_critical_correct=int(symbol_ok), critical_lost=int(t_sym_ok and not symbol_ok),
                lost_with_critical_change=int(teacher_ok and not symbol_ok)))
    reports = {name:_metrics(name, groups[name]) for name in ARMS}
    for name in ARMS[1:]:
        c = reports[name]["counts"]
        need(c["final_correct"] == c["t_correct"] - c["lost"] + c["fixed"] + c["recovered_failure"],
             "inconsistent paired counts")
    return dict(schema="R009.quality.1", slots=len(index), pages=len(pages), sources=len(sources),
                strata=len(set(strata.values())), arms=reports, draws=draws, seed=seed,
                paired=_bootstrap(groups,strata,draws,seed))
