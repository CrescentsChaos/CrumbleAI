"""Did the reply answer what the user actually did? The post-generation validation stage.

interpret.py reads the user's message before generation; this module reads the finished reply against that same reading. The checks the
old pipeline did not have:

    ignored_user      the reply reacts to nothing the user did or said (it could have been written without reading the message)
    ignored_action    a physical action that lands on the character (a slap, a kiss, a hand pressed into theirs) is not felt at all
    controls_user     the reply writes the user's actions, feelings, thoughts or words ("*You blush.*", "*Crescent nods.*")
    restates_user     the reply tells the user back what they just did or said, instead of reacting to it
    ooc_leak          the reply mentions an out-of-character note the character cannot hear
    knows_thought     the reply uses a private thought the character cannot know
    restart           the reply greets or introduces as if the conversation had just begun
    generic_clarify   a short or unclear message is answered with "could you clarify?" instead of being read through what just happened
    summarizes        the reply recaps what is going on instead of continuing it
    semantic_repeat   the same sentence, gesture, question, opening or closing as a recent message, in other words (novelty.py)

check() returns the issues, the notes that tell a retry exactly what to fix, a repaired text (offending sentences cut when enough
is left), and five scores (relevance, compliance, action_ack, agency, repetition) that the tests and tools/rp_eval.py measure.
Every check is deliberately conservative: a false alarm costs a whole extra generation, so only clear failures are hard rules.
"""
import re

from .. import novelty
from . import answer as answer_mod
from . import interpret as I

REPAIRABLE = {"summarizes", "generic_atmosphere"}           # cut when found; never worth a whole new generation
HARD = {"dodged_question", "generic_clarify", "ignored_user", "ignored_action", "controls_user", "restates_user", "ooc_leak", "knows_thought", "restart", "semantic_repeat"}

_P = re.compile(r"(\s*)(\*\*[^*\n]+\*\*|\*[^*\n]+\*|\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d|[^*\"\u201c\n]+)")
_SENT = re.compile(r"(?<=[.!?\u2026])\s+")
_MAIN_YOU = re.compile(r"(?:^|[.!?;:]\s+|,\s+(?:and\s+|but\s+|then\s+)?|\band\s+|\bbut\s+|\bthen\s+)(?:you|your\s+\w+(?:\s+\w+)?)(?:'re|'ve|'ll|'d)?\s+(?:[a-z']+ly\s+)?([a-z']+)", re.I)
_SAY_YOU = re.compile(r"[\"\u201d]\s*,?\s*(?:you|{u})\s+(?:say|says|said|reply|replies|replied|ask|asks|asked|whisper|whispers|whispered|murmur|murmured|answer|answered)\b", re.I)
_REACT = re.compile(r"\b(?:flinch\w*|startl\w*|jump\w*|gasp\w*|wince\w*|freez\w*|froze|stiffen\w*|tens\w*|stare\w*|staring|blink\w*|stop\w*|paus\w*|turn\w*|look\w*|glanc\w*|gaz\w*|step\w*|back\w*|lean\w*|pull\w*|push\w*|"
                    r"trembl\w*|blush\w*|shiver\w*|recoil\w*|shrink\w*|shrank|swallow\w*|stagger\w*|stumbl\w*|catch\w*|caught|take[sn]?|took|accept\w*|grasp\w*|clutch\w*|grip\w*|hold\w*|held|squeez\w*|"
                    r"lift\w*|raise\w*|rais\w*|cover\w*|duck\w*|dodg\w*|brac\w*|reel\w*|rub\w*|wipe\w*|laugh\w*|smil\w*|grin\w*|frown\w*|scowl\w*|glar\w*|sigh\w*|nod\w*|shak\w*|shrug\w*|whirl\w*|spin\w*|rear\w*|"
                    r"snort\w*|scoff\w*|grunt\w*|huff\w*|sneer\w*|chuckl\w*|listen\w*|hear\w*|clos\w*|curl\w*|reach\w*|receiv\w*|slip\w*|pocket\w*|unfold\w*|open\w*|examin\w*|inspect\w*|read\w*|sip\w*|drink\w*|smell\w*|wait\w*|consider\w*|ponder\w*|think\w*|tilt\w*|lower\w*|bow\w*|yawn\w*|study\w*|regard\w*|eye[sd]?|observ\w*|frown\w*|wid\w*|narrow\w*|fall\w*|fell|sink\w*|sank|drop\w*|cry\w*|cries|tear\w*|melt\w*|relax\w*|soften\w*|harden\w*|bristl\w*|bit\w*|ris\w*|rose|stand\w*|stood|sit\w*|sat|sets?|put\w*)\b", re.I)
_ANSWER = re.compile(r"\b(?:yes|yeah|yep|no|nope|nah|maybe|sure|fine|okay|ok|because|if you|i (?:don'?t|do not|can'?t|cannot|won'?t|will not|guess|suppose|know|mean)|"
                     r"oh|ah|hey|whoa|wow|huh|hm+|ow|ouch|what|why|how|really|seriously|never|always|of course|not really|none of|i see|i understand|go on|welcome|greetings|well met|"
                     r"thanks?|thank you|glad|happy to|sorry|apolog\w+|pleasure|no problem|any ?time|don'?t (?:mention|worry|mind)|good|great|alright|all right|then|well|right|excellent|wonderful|"
                     r"i'?m|i'?ll|i'?ve|let'?s|we)\b", re.I)
# what a person says in direct response to something being done to or for them (as opposed to an answer to a question)
_ACT_RESPONSE = re.compile(r"\b(?:thanks?|thank you|ow+|ouch|oh+|ah+|whoa|hey|stop|let go|don'?t|please|wait|careful|easy|what the|sorry|welcome|glad|gasp\w*)\b", re.I)
_SUMMARY = re.compile(r"^\W*(?:so,?\s+)?(?:you(?:'re| are)?\s+(?:saying|telling me|asking|say|mean)\b|to (?:sum up|recap|summari[sz]e)\b|in (?:short|summary)\b|let me (?:get this straight|recap|summari[sz]e)\b|"
                      r"what you(?:'re| are) saying is\b|so what you mean is\b|just to (?:recap|be clear|summari[sz]e)\b|as we (?:discussed|said)\b|as i (?:said|mentioned) before\b)", re.I)
_CLARIFY = re.compile(r"\b(?:(?:could|can|would) you (?:please )?(?:clarify|rephrase|elaborate|be more specific|say (?:that )?again|tell me more)|what (?:exactly )?do you mean(?: by)?|"
                      r"i(?:'m| am) (?:not sure|unsure|confused) (?:what|about what|i understand)|i (?:don'?t|do not|didn'?t|did not) (?:quite )?(?:understand|catch|follow|get (?:what|it))|"
                      r"i(?:'m| am) sorry,? (?:i )?(?:didn'?t|don'?t|did not|do not) (?:catch|understand|follow)|could you (?:please )?repeat that)\b", re.I)
_GREET = re.compile(r"^\W*(?:hi|hello|hey there|hey|greetings|good (?:morning|afternoon|evening)|howdy)\b(?:[,!.\s]|$)", re.I)
_SHIFT = re.compile(r"^\W*(?:anyway|anyhow|by the way|speaking of|on another note|changing the subject|random,? but|unrelated,? but|oh,? (?:and )?before i forget)\b", re.I)
_INTRO = re.compile(r"\b(?:nice to meet you|pleased to meet you|my name is|i'?m \w+ and i\b|how can i help|what can i do for you|what brings you|welcome to)\b", re.I)
_OOC_HARD = re.compile(r"\b(?:ooc|out[- ]of[- ]character|author'?s? notes?|the author|storyteller)\b", re.I)
_OOC_REF = re.compile(r"\b(?:as you (?:asked|requested|wanted|instructed)|per your (?:note|request|instruction)|as instructed|you (?:asked|told|wanted) me to (?:make|have|write)|in this (?:roleplay|rp)\b|roleplay|in the note|your note|the note you|you (?:said|wrote|told me|asked)\b[^.]{0,25}\b(?:note|ooc|instruction))\b", re.I)
_EPIS = re.compile(r"\b(?:you(?:'re| are| were| seem| look| must be| think| thought| feel| felt| hope| hoped| wish| wished| wonder| wondered| worry| worried| secretly| want| wanted)|i (?:know|noticed|can tell|heard|saw|sense|sensed|guess|figured|read)|your (?:thoughts|mind|head)|reads? your)\b", re.I)


def _items(text):
    out = []
    for m in _P.finditer(text or ""):
        s = m.group(2)
        kind, mark = ("act", "*") if s.startswith("*") and not s.startswith("**") else ("say", "\"") if s[0] in "\"\u201c" else ("bare", "")
        inner = s.strip("*").strip() if kind == "act" else s[1:-1].strip() if kind == "say" else s.strip()
        out.append({"sp": m.group(1), "kind": kind, "mark": mark, "raw": s, "sents": [x.strip() for x in _SENT.split(inner) if x.strip()]})
    return out


def _build(items):
    out = []
    for it in items:
        if not it["sents"]:
            continue
        body = " ".join(it["sents"])
        out.append(it["sp"] + (f"*{body}*" if it["kind"] == "act" else f"\"{body}\"" if it["kind"] == "say" else body))
    return "".join(out).strip()


def _cut(text, bad):
    """Remove the sentences for which bad(kind, sentence) is true. -> (new text, number removed)."""
    items, n = _items(text), 0
    for it in items:
        keep = [s for s in it["sents"] if not bad(it["kind"], s)]
        n += len(it["sents"]) - len(keep)
        it["sents"] = keep
    return _build(items), n


def _words(t):
    return len(re.findall(r"[A-Za-z']+", t or ""))


def _stems(t, names):
    return novelty._stems(t, names)


def _real(st):
    return {x for x in st if not x.startswith("c:")}


def _first(u):
    return u.split()[0] if u and u.split() else u


def check(text, itp, ctx=None, repair=True, strict=False):
    """-> {'issues': [...], 'fired': [(rule, note)], 'text': repaired, 'revised': bool, 'scores': {...}, 'detail': {...}}"""
    ctx = ctx or {}
    char = ctx.get("char") or "the character"
    unames = [u for u in (ctx.get("user") if isinstance(ctx.get("user"), (list, tuple)) else [ctx.get("user") or "the user"]) if u]
    user = unames[0]
    cast = ctx.get("cast") or []
    own = ctx.get("own") or []
    mode = ctx.get("mode", "story")
    names = [char, *unames, *cast]
    orig = text or ""
    cur = orig
    fired, issues, detail, revised = [], [], {}, False
    itp = itp or {}
    segs = itp.get("segments") or []
    public = [s for s in segs if s["type"] in ("action", "dialogue", "environment", "puppet")]
    user_stems = set()
    for s in public:
        user_stems |= _real(_stems(s["text"], names))

    def flag(code, note, cut=False):
        if code not in issues:
            issues.append(code)
        fired.append((code + ("_cut" if cut else ""), note))

    def try_cut(code, bad, note):
        """Cut the offending sentences if enough remains; otherwise it is a hard failure that needs a new generation."""
        nonlocal cur, revised
        if not repair:
            flag(code, note)
            return
        new, n = _cut(cur, bad)
        if n and _words(new) >= (2 if strict else 4):
            cur, revised = new, True
            flag(code, note, cut=True)
        else:
            flag(code, note)

    # ---- 1. writes the user's actions, feelings, thoughts or words
    uname_rx = re.compile(r"(?:^|[.!?;:]\s+|,\s+(?:and\s+|but\s+|then\s+)?|\band\s+)(?:" + "|".join(re.escape(u) for u in {*unames, *(_first(u) for u in unames)}) + r")\s+(?:[a-z']+ly\s+)?([a-z']+)", re.I)
    say_rx = re.compile(_SAY_YOU.pattern.replace("{u}", "|".join(re.escape(u) for u in unames)), re.I)
    controlled = []

    def controls(kind, s):
        if mode != "story":
            return False
        hit = None
        if kind == "act":          # narration always sits between asterisks; bare text is speech, where "you" is just an address
            for rx in (_MAIN_YOU, uname_rx):
                for m in rx.finditer(s):
                    v = m.group(1).lower()
                    if v in ("are", "were", "re", "'re", "'ve", "'ll", "'d") or v.startswith("'"):
                        v = (s[m.end():].split() or [""])[0].lower()
                    if re.sub(r"[^a-z]", "", v) and _stems(v, names).isdisjoint(user_stems | {"~" + k for k in ()}) and v not in ("and", "the", "a", "an", "to", "of", "at"):
                        hit = s
                        break
                if hit:
                    break
        if not hit and kind in ("say", "act", "bare") and say_rx.search(s):
            hit = s
        if hit:
            controlled.append(s)
        return bool(hit)

    # the speech check needs the whole reply (the attribution sits after the closing quote)
    for it in _items(cur):
        for s in it["sents"]:
            controls(it["kind"], s)
    attrib = say_rx.search(cur)
    if attrib and not controlled:
        controlled.append(cur[max(0, attrib.start() - 20):attrib.end() + 10])
    if controlled:
        note = (f"You wrote what {user} does, thinks, feels or says (\"{controlled[0][:90]}\"). That belongs to {user}. Write only what {char} does and says, "
                f"and stop where {user} would act.")
        try_cut("controls_user", lambda k, s: s in controlled, note)

    # ---- 2. tells the user back what they just did or said
    restating = []
    back_rx = re.compile(r"\b(?:sees?|watch(?:es)?|notices?|observes?|realizes?|hears?|looks on as)\b[^.]{0,14}\b(?:that\s+)?(?:you|" + "|".join(re.escape(u) for u in {*unames, *(_first(u) for u in unames)}) + r")\b", re.I)
    if public:
        asked_q = any(x.get("questions") for x in public)
        for it in _items(cur):
            for s in it["sents"]:
                if asked_q and it["kind"] != "act" and not back_rx.search(s):
                    continue
                st = _real(_stems(s, names))
                cov = len(st & user_stems) / len(st) if st else 0
                if (len(st) >= 4 and cov >= .7) or (len(st) >= 3 and cov >= .85) or (len(st) >= 3 and cov >= .5 and back_rx.search(s)):
                    restating.append(s)
        sents_all = [s for it in _items(cur) for s in it["sents"] if len(_real(_stems(s, names))) >= 3]
        first = next((s for it in _items(cur) for s in it["sents"]), "")
        rall = set()
        for it in _items(cur):
            for s in it["sents"]:
                rall |= _real(_stems(s, names))
        asks = any(s.get("questions") for s in public)
        whole = len(rall) >= 2 and not asks and not (rall - user_stems)        # nothing in the reply but the user's own words
        if whole and not restating:
            restating = [s for it in _items(cur) for s in it["sents"] if len(_real(_stems(s, names))) >= 2]
        if restating and (len(restating) / max(1, len(sents_all)) >= .5 or first in restating or whole):
            note = (f"You told {user} back what they just did or said (\"{restating[0][:80]}\"). Do not retell it. React to it: what {char} feels, does, decides or says in answer.")
            try_cut("restates_user", lambda k, s: s in restating, note)

    # ---- 3. recaps what is going on
    recaps = [s for it in _items(cur) for s in it["sents"] if it["kind"] != "act" and _SUMMARY.match(s)]
    if recaps:
        try_cut("summarizes", lambda k, s: s in recaps, f"Do not recap or restate the situation (\"{recaps[0][:70]}\"). {char} continues the scene from where it is.")

    # ---- 4. out-of-character and private material must not surface
    oocs = itp.get("ooc") or []
    leak = None
    for s in [x for it in _items(cur) for x in it["sents"]]:
        if _OOC_HARD.search(s) or (oocs and _OOC_REF.search(s)):
            leak = s
            break
        for o in oocs:
            ow = re.findall(r"[a-z']+", o.lower())
            sw = " ".join(re.findall(r"[a-z']+", s.lower()))
            if any(" ".join(ow[i:i + 6]) in sw for i in range(max(0, len(ow) - 5))):
                leak = s
                break
        if leak:
            break
    if leak:
        try_cut("ooc_leak", lambda k, s, L=leak: s == L, f"Your reply referred to an out-of-character note (\"{leak[:70]}\"). The characters cannot hear it. Apply notes silently, never mention or quote them.")
    thoughts = itp.get("thoughts") or []
    if thoughts:
        tst = set()
        for t in thoughts:
            tst |= _real(_stems(t, names))
        uniq = tst - user_stems
        for o in ctx.get("prior_public", []):
            uniq -= _real(_stems(o, names))
        hits = {s: len(_real(_stems(s, names)) & uniq) for it in _items(cur) for s in it["sents"] if _EPIS.search(s)}
        hits = {s: len(_real(_stems(s, names)) & uniq) for it in _items(cur) for s in it["sents"]}
        if not any(_EPIS.search(s) for s in hits):
            hits = {s: 0 for s in hits}                  # no sign the character "knows" anything: it is just talk
        knows = next((s for s, n in hits.items() if n >= 2), None)
        leaked = {s for s, n in hits.items() if n >= 2 or (n >= 1 and knows)}      # once one sentence clearly used it, its one-word echoes go too
        if knows:
            try_cut("knows_thought", lambda k, s, L=leaked: s in L, f"You used {user}'s private thought (\"{thoughts[0][:70]}\"). {char} cannot know it. React only to what {user} said and did out loud or visibly.")

    # ---- 4b. a short or unclear message is read through what just happened, never answered with a request to clarify
    if itp.get("ambiguous") or (itp.get("short") and itp.get("kind") not in ("action", "environment")):
        cl = {s for it in _items(cur) for s in it["sents"] if it["kind"] != "act" and _CLARIFY.search(s)}
        if cl:
            try_cut("generic_clarify", lambda k, s, L=cl: s in L, f"{user}'s message is short, but it follows what just happened. Read it in that light and answer as {char} would; do not ask {user} to clarify or say you did not catch it.")

    # ---- 5. acts as though the conversation just started
    if own and ctx.get("n_user", 2) >= 2 and not (itp.get("kind") == "dialogue" and re.match(r"^\W*(?:hi|hello|hey|good (?:morning|afternoon|evening))\b", itp.get("ic_text", ""), re.I)):
        first_say = next((s for it in _items(cur) for s in it["sents"] if it["kind"] != "act"), "")
        tgt = {s for it in _items(cur) for s in it["sents"] if it["kind"] != "act" and ((s == first_say and _GREET.match(s)) or _INTRO.search(s))}
        if tgt:
            ex = sorted(tgt)[0]
            try_cut("restart", lambda k, s, T=tgt: s in T, f"This reads as if the conversation had just begun (\"{ex[:60]}\"). It is already under way: do not greet or introduce {char} again; carry on from the last moment.")

    # ---- 6. repetition, in meaning (sentences, gestures, questions, openings, closings)
    asked = novelty.asked_to_repeat(itp.get("ic_text", "")) or bool(itp.get("repeat") and itp["repeat"]["what"] == "line")
    cmp = novelty.compare(cur, own, allow=ctx.get("allow") or [], repeat_ok=asked, names=names)
    cmp_o = novelty.compare(cur, ctx.get("others") or [], repeat_ok=False, names=names, recent=2) if ctx.get("others") else None
    detail["novelty"] = cmp
    rep = max(cmp["score"], (cmp_o or {}).get("score", 0.0) if cmp_o and cmp_o["sentences"] else 0.0)
    if (cmp["sentences"] and cmp["sentences"][0]["sim"] >= .72 and not asked) or (cmp_o and cmp_o["sentences"] and cmp_o["sentences"][0]["sim"] >= .72):
        c_ = cmp if (cmp["sentences"] and cmp["sentences"][0]["sim"] >= .72) else cmp_o
        note = novelty.note(c_, char)
        if repair:
            new, ch = novelty.drop_repeated(cur, c_)
            if ch and _words(new) >= 4 and (not novelty.split(cur)[1] or novelty.split(new)[1]):     # never cut a reply with speech down to a bare gesture
                cur, revised = new, True
                flag("semantic_repeat", note, cut=True)
            else:
                flag("semantic_repeat", note)
        else:
            flag("semantic_repeat", note)
    elif cmp["gestures"] or cmp["opening"] or cmp["closing"]:
        note = novelty.note(cmp, char)
        if repair and cmp["gestures"]:
            new, ch = novelty.drop_repeated(cur, cmp)
            if ch and _words(new) >= 4:
                cur, revised = new, True
        fired.append(("repeat_pattern", note))      # a flag, not a retry: the cut above already removed what could be removed

    # ---- 7. did it react to what the user did and said?
    ack_events, ack_score, act_ack = [], 1.0, 1.0
    qs_ = [q for s in public for q in (s.get("questions") or [])]
    q_verdict, q_miss = ("unknown", [])
    if ctx.get("ack_required", True) and qs_ and not itp.get("group") and mode == "story" and _words(cur) >= 3:
        q_verdict, q_miss = answer_mod.verdict(cur, qs_, names=names, ledger_terms=ctx.get("scene_terms") or [])
    if ctx.get("ack_required", True) and public:
        r_all = set()
        acts, speech = novelty.split(cur)
        for t in acts + speech:
            r_all |= _real(_stems(t, names))
        react_in_act = bool(_REACT.search(" ".join(acts)))
        addresses = bool(re.search(r"\b(?:you|your|yours|yourself|thou|thee|thy|thine|thyself|ye|y'all)\b", " ".join(speech), re.I) or any(re.search(r"\b" + re.escape(u) + r"\b", cur, re.I) for u in {*unames, *(_first(u) for u in unames)}))
        has_speech = bool(" ".join(speech).strip())
        total_words = _words(" ".join(acts + speech))
        shifted = any(_SHIFT.match(x) for x in speech) or any(_SHIFT.match(x) for it in _items(cur) for x in it["sents"])
        for s in public:
            key = _real(_stems(s["text"], names))
            if not key:
                continue
            ov = len(key & r_all) / len(key)
            if s["type"] == "action" and s.get("verbs"):      # a verb of the action, or a synonym of it, in the reply
                verbs = _real(_stems(" ".join(s["verbs"]), names))
                vo = bool(verbs & r_all)
            else:
                vo = False
            shared = len(key & r_all)
            # weak evidence: a shared content word, a response marker (an answer, thanks, a greeting, an apology), a visible reaction in the narration, or a short
            # reply (the benefit of the doubt: off-topic replies are long). "you" alone is not evidence, and a topic-change marker ("Anyway,") cancels the doubt.
            quick = total_words <= 8 and not shifted
            cue = _ACT_RESPONSE if s["type"] in ("action", "puppet") else _ANSWER
            real_weak = shared >= 1 or react_in_act or bool(cue.search(" ".join(speech)) and not shifted)      # evidence that is not just "it was short"
            lvl = 1.0 if (ov >= .34 or shared >= 2 or (len(key) <= 2 and ov > 0) or vo or (q_verdict == "answered" and s["type"] == "dialogue" and s.get("questions"))) else .5 if (
                shared >= 1 or react_in_act or quick or (_ANSWER.search(" ".join(speech)) and not shifted) or
                (s["type"] == "dialogue" and (s.get("questions") or s.get("requests")) and has_speech and not shifted and len(" ".join(speech).split()) <= 8)) else 0.0
            ack_events.append({"type": s["type"], "text": s["text"], "level": lvl, "impact": s.get("impact", False), "real": real_weak or lvl >= 1.0, "terms": sorted(key)[:6]})
        if ack_events:
            ack_score = sum(e["level"] for e in ack_events) / len(ack_events)
            acts_ev = [e for e in ack_events if e["type"] in ("action", "puppet")]
            act_ack = (sum(1 for e in acts_ev if e["level"] > 0) / len(acts_ev)) if acts_ev else 1.0
            if all(e["level"] == 0 for e in ack_events):
                what = "; ".join((f"{user} {'did' if e['type'] in ('action', 'puppet') else 'said' if e['type'] == 'dialogue' else 'added'}: \"{e['text'][:70]}\"") for e in ack_events[:3])
                flag("ignored_user", f"You did not react to what {user} just did and said ({what}). {char} notices it: answer the action with a look, a move or a feeling, and the words with a reply, before anything else.")
            else:
                for e in ack_events:
                    if e["impact"] and not e["real"]:
                        flag("ignored_action", f"{user} just did this to {char}: \"{e['text'][:80]}\". It has a physical effect on {char}: show it landing (a flinch, a catch of breath, a hand moving) before anything else.")
                        break
    # ---- 7b. a direct question must get an answer shaped like the question (where -> a place, when -> a time, why -> a reason, yes/no -> a stance), or an honest "I don't know"
    if q_verdict == "dodged":
        miss = q_miss
        if miss:
            m0 = miss[0]
            flag("dodged_question", f"{user} asked: \"{m0['q'][:90]}\". {char} did not answer it. Answer it first, in {char}'s own voice: {m0['hint']}. {char} may refuse or not know, but then says so plainly; "
                                    f"a change of subject, a question back or a remark about the weather is not an answer.")
            detail["unanswered"] = [m["q"] for m in miss]
    # ---- 7c. generic atmosphere: narration that is only sky, light, sound and mood while the user did or asked something. Cut when enough real content remains.
    if ctx.get("ack_required", True) and public and mode == "story":
        scene_st = _real(_stems(" ".join(ctx.get("scene_terms") or []), names))
        atm, tot = [], 0
        for it in _items(cur):
            if it["kind"] != "act":
                continue
            for s_ in it["sents"]:
                tot += _words(s_)
                if answer_mod._atmos_only(s_) and not (_real(_stems(s_, names)) & (user_stems | scene_st)):
                    atm.append(s_)
        if atm and tot and sum(_words(x) for x in atm) / tot >= .45:
            try_cut("generic_atmosphere", lambda k, s_: s_ in atm,
                    f"Too much of this reply is generic atmosphere (\"{atm[0][:60]}\"). Every sentence of narration must carry something that happens, is noticed about the people or things here, or answers what {user} did.")
    # a direct question and no spoken answer at all is only flagged: silence can be the answer
    if ctx.get("ack_required", True) and itp.get("questions") and not novelty.split(cur)[1] and not itp.get("group"):
        fired.append(("unanswered_question", f"{user} asked a direct question. {char} answers in their own voice, or declines in character."))

    # ---- scores
    new_ratio = 1.0
    ur = _real(_stems(" ".join(s["text"] for s in public), names)) if public else set()
    rr = set()
    for t in novelty.split(cur)[0] + novelty.split(cur)[1]:
        rr |= _real(_stems(t, names))
    if rr and ur:
        new_ratio = len(rr - ur) / len(rr)
    pen = {"controls_user": .6, "knows_thought": .2, "restates_user": .2}
    agency = max(0.0, 1.0 - sum(v for k, v in pen.items() if k in issues) - (.2 if (rr and new_ratio < .3 and public) else 0.0))
    comp_checks = ["controls_user", "ooc_leak", "knows_thought", "restart", "summarizes"]
    compliance = 1.0 - sum(1 for k in comp_checks if k in issues) / len(comp_checks)
    scores = {"relevance": round(ack_score, 3), "compliance": round(compliance, 3), "action_ack": round(act_ack, 3), "agency": round(agency, 3),
              "repetition": round(rep, 3), "new_content": round(new_ratio, 3)}
    scores["overall"] = round((scores["relevance"] + scores["compliance"] + scores["action_ack"] + scores["agency"] + (1 - scores["repetition"])) / 5, 3)
    if _words(cur) < 2 and _words(orig) >= 2:      # a repair must never leave nothing: keep the original and let the retry deal with it
        cur, revised = orig, False
    detail["ack"] = ack_events
    return {"issues": issues, "fired": fired, "text": cur, "revised": revised, "scores": scores, "detail": detail}
