#!/usr/bin/env python3
"""Measure how well replies answer the user's latest message: old checks vs the grounding layer.

    python3 tools/rp_eval.py            # the table
    python3 tools/rp_eval.py --json     # the same, machine readable
    python3 tools/rp_eval.py --live PATH_TO_GGUF [--rounds N]   # (not run in CI) generate with a real model and score what it writes

What the numbers are, and are not:
  * detection / false alarms:  the old pipeline's hard checks (identity guard, near-copy, repeated opening) vs the same plus the new validator,
    on the same replies in tests/rp_corpus.py. The corpus is hand-written by the author of the detectors, so treat it as a regression suite
    and an honest A/B of the two sets of checks, not as an independent benchmark.
  * interpretation accuracy:   does read() find the kind, targets, questions, thoughts, out-of-character asides, interruption and repetition.
  * scripted A/B through generate_reply: a stand-in model writes the BAD reply first and a GOOD one only when the retry prompt carries a corrective
    note. With the grounding switch off nothing catches the bad reply; on, it is caught and replaced. That measures the gate and the wiring of
    the feedback. It does NOT measure whether a real model follows the feedback. Use --live for that.
  * scores: relevance (did it react to what was said and done), compliance (no writing the user, leaked notes or thoughts, restarts, recaps),
    action_ack (physical actions were felt), agency (the character's own content, no controlling the user), repetition (meaning-level overlap
    with recent messages; lower is better).
"""
import json
import os
import re
import sys
import tempfile
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("CRUMBLE_HOME", tempfile.mkdtemp())

from crumble import director, identity, repeat                      # noqa: E402
from crumble.rp import interpret, validate                          # noqa: E402
from tests import rp_corpus as C                                    # noqa: E402

SCORES = ("relevance", "compliance", "action_ack", "agency", "repetition")
LEGACY_IDENTITY_HARD = {"speaks_for_user", "impersonation", "wrong_name", "contradiction", "invented", "ignored_fact", "premise"}


# ------------------------------------------------------------------ the case as the pipeline sees it
def _char(case):
    return {"id": case["char"].lower(), "name": case["char"], "personality": "reserved" if case["char"] == "Mira" else "bold"}


def _hist(case):
    return [{"role": r, "content": t, **({"cid": case["char"].lower()} if r == "assistant" else {})} for r, t in case["hist"]]


def interpret_case(case):
    h = _hist(case)
    cast = list(case["group"] or [])
    last = next((m["content"] for m in reversed(h) if m["role"] == "assistant"), "")
    return interpret.read(case["user"], user=C.U, char=case["char"], cast=cast, last_reply=last,
                          prior_users=[m["content"] for m in h if m["role"] == "user"][-4:], mode=case["mode"], group=bool(case["group"]))


def ctx_for(case):
    h = _hist(case)
    return dict(char=case["char"], user=[C.U], cast=list(case["group"] or []), own=[m["content"] for m in h if m["role"] == "assistant"][-6:], others=[],
                mode=case["mode"], ack_required=case["ack"], n_user=len([m for m in h if m["role"] == "user"]) + 1,
                prior_public=[interpret.public_text(m["content"]) for m in h if m["role"] == "user"][-6:])


# ------------------------------------------------------------------ the old checks (what could trigger a re-roll before this change)
def legacy_hard(text, case):
    full = _hist(case) + [{"role": "user", "content": case["user"]}]
    out = set()
    try:
        led = identity.build(_char(case), C.U, full)
        out |= {i.replace("identity_", "") for i in identity.check(text, led, case["mode"])["issues"]} & LEGACY_IDENTITY_HARD
    except Exception:
        pass
    own = [m["content"] for m in _hist(case) if m["role"] == "assistant"][-4:]
    if repeat.worst(text, own)[0] >= repeat.HARD:
        out.add("dup")
    if director.pattern_issue(text, own, case["mode"]):
        out.add("pattern_open")
    return out


def new_hard(text, case, itp=None):
    v = validate.check(text, itp or interpret_case(case), ctx_for(case), repair=False)
    return {i for i in v["issues"] if i in validate.HARD | validate.REPAIRABLE}, v


# ------------------------------------------------------------------ the three measurements
def eval_interpretation():
    fields, fails = defaultdict(lambda: [0, 0]), []
    for c in C.CASES:
        e, r = c["expect"], interpret_case(c)
        checks = {}
        if "kind" in e:
            checks["kind"] = r["kind"] == e["kind"]
        if "addressed" in e:
            checks["addressed"] = sorted(r["addressed"]) == sorted(e["addressed"])
        if "questions" in e:
            checks["questions"] = len(r["questions"]) == e["questions"]
        if "thoughts" in e:
            checks["thoughts"] = len(r["thoughts"]) == e["thoughts"]
        if "ooc" in e:
            checks["ooc"] = len(r["ooc"]) == e["ooc"]
        if "ooc_kind" in e:
            checks["ooc_kind"] = r["ooc_kind"] == e["ooc_kind"]
        if "ic_excludes" in e:
            checks["ic_excludes"] = not any(x.lower() in r["ic_text"].lower() for x in e["ic_excludes"])
        if e.get("interrupt"):
            checks["interrupt"] = bool(r["interrupt"] and r["interrupt"]["cut_off"])
        if "repeat" in e:
            checks["repeat"] = bool(r["repeat"] and r["repeat"]["what"] == e["repeat"])
        if e.get("impact"):
            checks["impact"] = any(s.get("impact") for s in r["segments"])
        # nothing invented: every word of every extracted segment is in the message
        src = set(re.findall(r"[a-z']+", c["user"].lower()))
        checks["no_invention"] = all(set(re.findall(r"[a-z']+", s["text"].lower())) <= src for s in r["segments"])
        for k, ok in checks.items():
            fields[k][0] += int(ok)
            fields[k][1] += 1
            if not ok:
                fails.append((c["id"], k, r["kind"]))
    return {k: {"pass": a, "of": b, "rate": round(a / b, 3)} for k, (a, b) in sorted(fields.items())}, fails


def eval_validation():
    per_defect = defaultdict(lambda: {"n": 0, "old": 0, "new": 0, "exact": 0})
    good_n = good_old = good_new = 0
    sums = {"good": defaultdict(float), "bad": defaultdict(float)}
    counts = {"good": 0, "bad": 0}
    cat = defaultdict(lambda: {"bad": 0, "bad_new": 0, "bad_old": 0, "good": 0, "good_new": 0})
    misses, false_alarms = [], []
    for c in C.CASES:
        itp = interpret_case(c)
        for g in c["good"]:
            hard, v = new_hard(g, c, itp)
            old = legacy_hard(g, c)
            good_n += 1
            good_old += bool(old)
            good_new += bool(hard | old)
            cat[c["cat"]]["good"] += 1
            cat[c["cat"]]["good_new"] += bool(hard | old)
            if hard | old:
                false_alarms.append((c["id"], sorted(hard | old), g[:80]))
            for k in SCORES:
                sums["good"][k] += v["scores"][k]
            counts["good"] += 1
        for defect, b in c["bad"]:
            hard, v = new_hard(b, c, itp)
            old = legacy_hard(b, c)
            d = per_defect[defect]
            d["n"] += 1
            d["old"] += bool(old)
            d["new"] += bool(hard | old)
            d["exact"] += defect in hard
            cat[c["cat"]]["bad"] += 1
            cat[c["cat"]]["bad_old"] += bool(old)
            cat[c["cat"]]["bad_new"] += bool(hard | old)
            if not (hard | old) or (defect not in hard and (c["id"], defect) not in C.KNOWN_MISSES and not old):
                misses.append((c["id"], defect, sorted(hard | old), b[:80]))
            for k in SCORES:
                sums["bad"][k] += v["scores"][k]
            counts["bad"] += 1
    nb = sum(d["n"] for d in per_defect.values())
    mean = {side: {k: round(sums[side][k] / max(1, counts[side]), 3) for k in SCORES} for side in sums}
    return {"bad_replies": nb, "good_replies": good_n,
            "detected_old": sum(d["old"] for d in per_defect.values()), "detected_new": sum(d["new"] for d in per_defect.values()),
            "recall_old": round(sum(d["old"] for d in per_defect.values()) / nb, 3), "recall_new": round(sum(d["new"] for d in per_defect.values()) / nb, 3),
            "false_alarm_old": round(good_old / good_n, 3), "false_alarm_new": round(good_new / good_n, 3),
            "by_defect": {k: dict(v, recall_old=round(v["old"] / v["n"], 2), recall_new=round(v["new"] / v["n"], 2), exact=v["exact"]) for k, v in sorted(per_defect.items())},
            "by_category": {k: dict(v) for k, v in sorted(cat.items())},
            "mean_scores": mean}, misses, false_alarms


def _install_scripted(case, bad):
    from tests import helpers as h
    good = case["good"][0]

    class Model(h.FakeLLM):
        def create_chat_completion(self, messages, stream=False, **kw):
            if stream:
                self.calls.append(messages)
                text = good if "Fix this:" in messages[-1]["content"] else bad
                return iter([{"choices": [{"delta": {"content": text}, "finish_reason": None}]}, {"choices": [{"delta": {}, "finish_reason": "stop"}]}])
            return super().create_chat_completion(messages, stream=stream, **kw)
    return h.install(Model())


def eval_pipeline():
    """Drive the real generate_reply. Stand-in model: bad reply first; the good one only if the retry prompt carries a corrective note."""
    from crumble import llm
    llm.RETRY_LOG = False
    res = {"on": {"delivered_bad": 0, "n": 0, "calls": 0}, "off": {"delivered_bad": 0, "n": 0, "calls": 0}}
    rows = []
    for c in C.CASES:
        if c["group"] or not c["ack"]:
            continue
        for defect, bad in c["bad"]:
            for arm, ground in (("off", False), ("on", True)):
                fake = _install_scripted(c, bad)
                b = {"char": _char(c), "user": C.U, "history": _hist(c) + [{"role": "user", "content": c["user"]}], "state": {},
                     "params": {"mode": c["mode"], "think": False, "max_tokens": 200, "ground": ground}}
                r = llm.generate_reply(b, None)
                itp = interpret_case(c)
                still_bad = bool(new_hard(r["text"], c, itp)[0]) or r["text"].strip() == bad.strip()
                res[arm]["delivered_bad"] += still_bad
                res[arm]["n"] += 1
                res[arm]["calls"] += len(fake.calls)
                rows.append((c["id"], defect, arm, still_bad))
    for arm in res:
        res[arm]["bad_rate"] = round(res[arm]["delivered_bad"] / max(1, res[arm]["n"]), 3)
        res[arm]["avg_calls"] = round(res[arm]["calls"] / max(1, res[arm]["n"]), 2)
    return res, rows


def eval_good_through_pipeline():
    """The cost side: replies that were already good, sent through the real loop. How many get a wasted second generation, or are altered?"""
    from crumble import llm
    from tests import helpers as h
    llm.RETRY_LOG = False
    n = retried = changed = 0
    for c in C.CASES:
        if c["group"] or not c["ack"]:
            continue
        for g in c["good"]:
            fake = h.install(h.FakeLLM([g]))
            b = {"char": _char(c), "user": C.U, "history": _hist(c) + [{"role": "user", "content": c["user"]}], "state": {},
                 "params": {"mode": c["mode"], "think": False, "max_tokens": 200, "ground": True}}
            r = llm.generate_reply(b, None)
            n += 1
            retried += len(fake.calls) > 1
            changed += r["text"].strip() != g.strip()
    return {"n": n, "retried": retried, "changed": changed, "retry_rate": round(retried / n, 3), "change_rate": round(changed / n, 3)}


def report():
    interp, ifails = eval_interpretation()
    val, misses, fas = eval_validation()
    pipe, _ = eval_pipeline()
    pipe["good"] = eval_good_through_pipeline()
    return {"interpretation": interp, "interpretation_failures": ifails, "validation": val, "misses": misses, "false_alarms": fas, "pipeline": pipe}


def _print(rep):
    v = rep["validation"]
    print("== interpretation: does read() find what the message is ==")
    for k, d in rep["interpretation"].items():
        print(f"  {k:13s} {d['pass']:3d}/{d['of']:<3d} {d['rate']:.0%}")
    print(f"\n== validation: {v['bad_replies']} faulty replies, {v['good_replies']} good replies (author-written corpus) ==")
    print(f"  faulty replies caught   old checks {v['recall_old']:.0%}   old+new {v['recall_new']:.0%}")
    print(f"  good replies flagged    old checks {v['false_alarm_old']:.0%}   old+new {v['false_alarm_new']:.0%}")
    print("  by defect               n   old   new  (named correctly)")
    for k, d in v["by_defect"].items():
        print(f"    {k:17s} {d['n']:3d}  {d['recall_old']:.0%}  {d['recall_new']:.0%}   {d['exact']}")
    print("  mean scores             good   faulty   (relevance, compliance, action_ack, agency: higher is better; repetition: lower)")
    for k in SCORES:
        print(f"    {k:15s} {v['mean_scores']['good'][k]:.2f}   {v['mean_scores']['bad'][k]:.2f}")
    p = rep["pipeline"]
    print("\n== scripted A/B through generate_reply (stand-in model; see header for what this does not show) ==")
    print(f"  faulty reply delivered   grounding off {p['off']['bad_rate']:.0%}   on {p['on']['bad_rate']:.0%}   ({p['on']['n']} runs each)")
    print(f"  model calls per reply    off {p['off']['avg_calls']}   on {p['on']['avg_calls']}   (faulty replies only)")
    g = p["good"]
    print(f"  cost on GOOD replies     wasted re-roll {g['retry_rate']:.0%}   text altered {g['change_rate']:.0%}   ({g['n']} replies through the real loop)")
    if rep["misses"]:
        print("\n  not caught:")
        for m in rep["misses"]:
            print("   ", m)
    if rep["false_alarms"]:
        print("\n  good replies wrongly flagged:")
        for m in rep["false_alarms"]:
            print("   ", m)


def live(path, rounds):
    """Generate with a real model for every non-group case and score what it wrote (never run in the test suite)."""
    from crumble import llm
    from crumble.config import LLM, load_llama      # noqa: F401
    LLM["obj"], LLM["path"] = load_llama(path), path
    out = defaultdict(list)
    for ground in (False, True):
        for c in C.CASES:
            if c["group"] or not c["ack"]:
                continue
            for _ in range(rounds):
                b = {"char": _char(c), "user": C.U, "history": _hist(c) + [{"role": "user", "content": c["user"]}], "state": {},
                     "params": {"mode": c["mode"], "think": False, "max_tokens": 220, "ground": ground}}
                r = llm.generate_reply(b, None)
                hard, v = new_hard(r["text"], c)
                out[ground].append((v["scores"], bool(hard)))
    for ground, rows in out.items():
        n = len(rows)
        print(f"grounding {'on ' if ground else 'off'}: faulty {sum(h for _, h in rows) / n:.0%} of {n}   " + "   ".join(f"{k} {sum(s[k] for s, _ in rows) / n:.2f}" for k in SCORES))


if __name__ == "__main__":
    a = sys.argv[1:]
    if "--live" in a:
        live(a[a.index("--live") + 1], int(a[a.index("--rounds") + 1]) if "--rounds" in a else 3)
    else:
        rep = report()
        print(json.dumps(rep, indent=1, default=list) if "--json" in a else "", end="")
        if "--json" not in a:
            _print(rep)
