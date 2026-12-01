"""Is this reply saying or doing what was already said or done, in other words?

repeat.py compares wording (difflib, word 3-grams). That catches a copied line and misses the usual failure: the same beat in new
clothes ("smiles softly and tucks a strand of hair behind her ear" / "gives a soft smile and tucks a lock of hair behind her ear"),
the same stock closing line, the same question asked again, the same gesture in every message. This module compares meaning at the
level a chat can actually be repetitive:

    sentences   canonical word sets (synonyms and emotion/concept groups collapsed), not raw words
    gestures    a roleplay-specific inventory of body-language beats (smile, nod, hair tuck, lip bite, deep breath, ...)
    questions   the same thing asked again
    openings    the same first gesture or first words
    closings    the same stock last line

    fingerprint(text)                  one message, broken down
    compare(text, prevs, ...)          what this message repeats from the recent ones (and how badly)
    avoid(prevs)                       a short instruction for the prompt: what has been used up lately
    asked_to_repeat(user_text)         the user asked for it again: repetition is then the right answer

No model call. Embeddings are optional: recall.semantic.set_embedder() is honoured for sentence similarity when one is plugged in.
"""
import re
from collections import Counter

from .recall import lexicon as lx
from .recall import semantic as sem

# ---- synonym clusters: words that are the same beat for a reader. cluster id -> words
SYN = {
    "smile": "smile grin beam smirk",
    "laugh": "laugh chuckle giggle snicker snort cackle",
    "nod": "nod",
    "sigh": "sigh exhale",
    "shrug": "shrug",
    "frown": "frown scowl grimace glower",
    "blush": "blush flush redden",
    "look": "look glance gaze stare peek peer watch eye regard",
    "quiet": "whisper murmur mutter hush",
    "loud": "shout yell scream bellow holler",
    "small": "little small tiny slight faint soft gentle quiet",
    "move": "walk step stride go head move",
    "tired": "tired weary exhausted drained worn",
    "scared": "scared afraid frightened terrified nervous anxious uneasy worried",
    "happy": "happy glad pleased delighted cheerful joyful",
    "sad": "sad unhappy sorrowful downcast miserable glum",
    "angry": "angry mad furious annoyed irritated cross livid",
    "good": "good great fine nice lovely wonderful",
    "bad": "bad awful terrible horrible dreadful",
    "think": "think wonder ponder consider reckon suppose",
    "want": "want wish desire crave like fancy",
    "help": "help assist aid",
    "know": "know understand realize realise grasp idea clue",
    "tell": "tell say explain mention state speak",
    "hurt": "hurt pain ache sting",
    "give": "give hand offer pass present",
    "sit": "sit seat settle",
    "take": "take grab seize snatch",
    "leave": "leave depart exit",
}
_CANON = {lx.stem(w): "~" + k for k, ws in SYN.items() for w in ws.split()}

# ---- body-language beats. id -> (regex over an action, human label)
GESTURES = {
    "smile": (r"\b(?:smil\w*|grin\w*|beam\w*|smirk\w*)\b", "a smile"),
    "laugh": (r"\b(?:laugh\w*|chuckl\w*|giggl\w*|snicker\w*|snort\w*)\b", "a laugh"),
    "nod": (r"\bnod\w*\b", "a nod"),
    "sigh": (r"\bsigh\w*\b|\bexhal\w*\b", "a sigh"),
    "shrug": (r"\bshrug\w*\b", "a shrug"),
    "frown": (r"\b(?:frown\w*|scowl\w*|grimac\w*|glower\w*)\b", "a frown"),
    "blush": (r"\b(?:blush\w*|flush\w*|redden\w*)\b|\bcheeks?\b[^.]{0,20}\b(?:burn\w*|heat\w*|warm\w*|pink\w*)\b", "blushing"),
    "hair": (r"\b(?:tuck\w*|push\w*|brush\w*|run\w*|twirl\w*|fiddl\w*|toy\w*|play\w*|pat\w*)\b[^.]{0,30}\bhair\b|\bhair\b[^.]{0,30}\b(?:behind|ear)\b", "touching her hair"),
    "lip": (r"\b(?:bit\w*|bite\w*|biting|chew\w*|nibbl\w*)\b[^.]{0,12}\blip\b", "biting the lip"),
    "arms": (r"\b(?:cross\w*|fold\w*)\b[^.]{0,12}\barms?\b|\barms?\b[^.]{0,12}\b(?:crossed|folded)\b", "crossed arms"),
    "fidget": (r"\b(?:fidget\w*|fiddl\w*|twist\w*|wring\w*|pick\w*|toy\w*)\b[^.]{0,25}\b(?:hands?|fingers?|sleeve|hem|ring|bracelet|necklace|cuff|apron)\b|\bplay\w* with (?:her|his|their|the)\b", "fidgeting"),
    "step_back": (r"\bstep\w*\b[^.]{0,10}\b(?:back|away)\b|\b(?:back\w*|shrink\w*|retreat\w*) (?:away|off|up)\b", "stepping back"),
    "look_away": (r"\b(?:avert\w*|look\w*|glanc\w*|turn\w*|eyes?)\b[^.]{0,12}\b(?:away|aside|down|elsewhere)\b|\beyes? (?:drop\w*|lower\w*|dart\w*|flick\w*|widen\w*|soften\w*|narrow\w*)\b|\bgaze (?:drop\w*|lower\w*|flick\w*|soften\w*)\b", "eyes shifting"),
    "swallow": (r"\bswallow\w*\b", "swallowing"),
    "breath": (r"\b(?:tak\w+|draw\w*|let\w*|release\w*)\b[^.]{0,15}\b(?:deep|slow|steadying|shaky|long)?\s*breath\b|\bbreath\b[^.]{0,15}\b(?:hitch\w*|catch\w*|caught)\b|\bexhal\w*\b", "a breath"),
    "heart": (r"\bheart\b[^.]{0,20}\b(?:rac\w*|pound\w*|skip\w*|flutter\w*|hammer\w*|thump\w*|drum\w*|clench\w*|squeez\w*)\b", "a pounding heart"),
    "voice": (r"\bvoice\b[^.]{0,20}\b(?:soft\w*|quiet\w*|low\w*|small|drop\w*|soften\w*|trail\w*|crack\w*|waver\w*|steady|steadier|firm\w*|barely|hush\w*)\b|\b(?:whisper\w*|murmur\w*|mutter\w*)\b", "a soft voice"),
    "tilt": (r"\btilt\w*\b[^.]{0,12}\bhead\b|\bhead\b[^.]{0,10}\btilt\w*\b", "tilting the head"),
    "brow": (r"\b(?:rais\w*|arch\w*|furrow\w*|knit\w*|lift\w*)\b[^.]{0,12}\b(?:eyebrows?|brows?)\b|\b(?:eyebrows?|brows?)\b[^.]{0,12}\b(?:rise\w*|lift\w*|furrow\w*|knit\w*|shoot\w*|arch\w*)\b", "a raised brow"),
    "roll_eyes": (r"\brolls?\b[^.]{0,8}\b(?:her|his|their) eyes\b|\beyes?\s?roll\w*\b", "rolling the eyes"),
    "lean": (r"\blean\w*\b[^.]{0,12}\b(?:in|forward|back|against|closer|on)\b", "leaning"),
    "hand_on": (r"\b(?:plac\w*|rest\w*|lay\w*|lays|put\w*|press\w*)\b[^.]{0,15}\b(?:hand|palm)\b[^.]{0,15}\b(?:on|over|against)\b", "a hand placed on something"),
    "rub_neck": (r"\b(?:rub\w*|scratch\w*)\b[^.]{0,12}\b(?:neck|nape|back of)\b", "rubbing the neck"),
    "pause": (r"\b(?:paus\w*|hesitat\w*|falter\w*|trail\w* off)\b", "a pause"),
    "chuckle_soft": (r"\bsoft (?:laugh|chuckle|smile)\b|\bsmall (?:smile|laugh)\b", "a small smile"),
    "gaze": (r"\b(?:meet\w*|hold\w*|lock\w*)\b[^.]{0,10}\b(?:your |his |her |their )?(?:gaze|eyes)\b", "meeting the gaze"),
    "shoulders": (r"\bshoulders?\b[^.]{0,15}\b(?:slump\w*|relax\w*|tens\w*|stiffen\w*|drop\w*|sag\w*|square\w*)\b", "shoulders"),
    "tears": (r"\btears?\b|\beyes? (?:glisten\w*|well\w*|water\w*|shin\w*)\b", "tears"),
    "tremble": (r"\b(?:trembl\w*|shak\w*|shiver\w*|quiver\w*)\b", "trembling"),
    "tea": (r"\b(?:sip\w*|stir\w*|pour\w*|set\w*|wrap\w*|cradl\w*|clutch\w*)\b[^.]{0,25}\b(?:tea|coffee|mug|cup)\b", "fussing with a cup"),
}
_GRX = {k: re.compile(v[0], re.I) for k, v in GESTURES.items()}

_SENT = re.compile(r"(?<=[.!?\u2026])\s+|\n+")
_SPAN = re.compile(r"\*\*[^*\n]+\*\*|\*[^*\n]+\*|\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d|[^*\"\u201c\n]+")
_AGAIN = re.compile(r"\b(?:say|repeat|tell me|read|play|do|sing|run) (?:that|it|this|those|them|the (?:line|part|story|song)) (?:again|once more|one more time)\b|\bwhat did you (?:just )?say\b|\bcome again\b|\bpardon\b|\bsay what\b|"
                    r"\b(?:can|could|would) you (?:please )?repeat\b|\bonce more\b|\bone more time\b|\bagain\?|\bI (?:didn'?t|did not|couldn'?t|could not) (?:hear|catch|get) (?:that|you|it)\b|\bwhat was that\b|\bhuh\?$", re.I)


def asked_to_repeat(user_text):
    """The user asked to hear or see it again: repeating is then correct, not a fault."""
    return bool(_AGAIN.search(user_text or ""))


# Function words only. The memory stoplist (lx.terms) also drops know / say / want / think, which is right for finding a memory and
# wrong here: "I do not know what to say" is made of exactly those words.
_FUNC = set(("the a an and or but if so to of in on at by for with from as is are was were be been being am do does did done have has had will would can could should shall may might must "
             "i me my mine myself you your yours yourself he him his himself she her hers herself it its itself we us our ours they them their theirs this that these those there here what which who whom "
             "when where why how not no yes just very really quite too also still even then than about up down out over into onto off again some any all each both more most much many such only own same "
             "oh um uh well now ok okay yeah dont doesnt didnt isnt arent wasnt cant couldnt wont wouldnt shouldnt im ive ill id youre youve youll youd hes shes were weve well theyre theyve thats whats "
             "lets let get got go going gone one two honestly actually basically literally truly seriously frankly right moment currently anyway rather perhaps probably maybe sort kind bit little").split())
_TOK = re.compile(r"[a-z]+(?:'[a-z]+)?")


def _stems(text, names=()):
    """Canonical content words: stems, with synonyms collapsed to one id and emotion/place/etc. concept groups added as extra tokens."""
    drop = {w.lower() for n in names for w in re.findall(r"[A-Za-z']+", n or "")}
    base = []
    for w in _TOK.findall((text or "").lower().replace("\u2019", "'")):
        if w in drop or w.replace("'", "") in _FUNC or w in _FUNC or len(w) < 3:
            continue
        base.append(lx.stem(w))
    out = [_CANON.get(x, x) for x in base]
    out += ["c:" + c for c in sem.concepts([x for x in base if x not in _CANON])]
    return frozenset(out)


def split(text):
    """-> (actions, speech): the text inside *asterisks* and everything else."""
    acts, speech = [], []
    for m in _SPAN.finditer(re.sub(r"<think>.*?(?:</think>|$)", "", text or "", flags=re.S)):
        s = m.group(0)
        if s.startswith("*") and s.strip("*").strip():
            acts.append(s.strip("* ").strip())
        elif s.strip():
            speech.append(s.strip(" \"\u201c\u201d"))
    return acts, speech


def gestures(text):
    """The body-language beats in the actions of a message: a set of ids from GESTURES."""
    acts, _ = split(text)
    blob = " ".join(acts)
    return {k for k, rx in _GRX.items() if rx.search(blob)}


def fingerprint(text, names=()):
    acts, speech = split(text)
    sents = []
    for kind, parts in (("action", acts), ("speech", speech)):
        for p in parts:
            for s in _SENT.split(p):
                s = s.strip()
                st = _stems(s, names)
                if len([x for x in st if not x.startswith("c:")]) >= 2:
                    sents.append({"kind": kind, "text": s, "stems": st, "q": s.endswith("?")})
    first = re.findall(r"[a-z']+", re.sub(r"[*\"]", " ", (text or "").lower()))[:3]
    spoken = [x for x in sents if x["kind"] == "speech"]
    last = spoken[-1] if spoken else None            # a stock closing LINE: what is said last, not a gesture
    return {"sents": sents, "gestures": gestures(text), "open": " ".join(first), "close": last["stems"] if last else frozenset(),
            "close_text": last["text"] if last else "", "first_gesture": next(iter(sorted(gestures(" ".join("*" + a + "*" for a in acts[:1])))), "") if acts else ""}


def _embed_sim(ta, tb):
    """Cosine similarity from a plugged-in embedder (recall.semantic.set_embedder), else None. Nothing in the app plugs one in by default."""
    if not sem.embedder_on():
        return None
    try:
        v = sem._embed([ta, tb])
        return sem._cos(v[0], v[1]) if v and v[0] is not None and v[1] is not None else None
    except Exception:
        return None


def sim(a, b):
    """Meaning-level similarity of two canonical word sets, 0..1: half Jaccard, half overlap of the shorter one."""
    if not a or not b:
        return 0.0
    i = len(a & b)
    if not i:
        return 0.0
    return round(.5 * i / len(a | b) + .5 * i / min(len(a), len(b)), 3)


def _real(st):
    return len([x for x in st if not x.startswith("c:")])


def compare(text, prevs, *, allow=(), repeat_ok=False, recent=3, names=()):
    """What does `text` repeat from `prevs` (the same speaker's earlier messages, oldest first)?
    -> {score, sentences[{text, of, sim}], gestures[{id, label, uses}], questions[...], opening, closing}
    `allow`: phrases (catchphrases) that may repeat; `repeat_ok`: the repetition is asked for or called for."""
    cur = fingerprint(text, names)
    prevs = [p for p in (prevs or []) if (p or "").strip()]
    fps = [fingerprint(p, names) for p in prevs[-6:]]
    allow = [a.lower().strip() for a in allow if a and a.strip()]
    out = {"score": 0.0, "sentences": [], "gestures": [], "questions": [], "opening": False, "closing": False, "justified": bool(repeat_ok)}
    best = 0.0
    for s in cur["sents"]:
        if any(a in s["text"].lower() for a in allow):
            continue
        if _real(s["stems"]) < (2 if s["q"] else 3) and not (_real(s["stems"]) == 2 and len(s["text"].split()) >= 5):
            continue
        for back, fp in enumerate(reversed(fps), 1):
            for p in fp["sents"]:
                if _real(p["stems"]) < (2 if p["q"] else 3) and not (_real(p["stems"]) == 2 and len(p["text"].split()) >= 5):
                    continue
                v = sim(s["stems"], p["stems"])
                if v < .6 and len(s["text"].split()) >= 5 and len(p["text"].split()) >= 5:
                    e = _embed_sim(s["text"], p["text"])
                    if e is not None and e >= .85:       # untuned threshold: calibrate against the embedder you plug in
                        v = round(e, 3)
                if v >= (.6 if min(_real(s["stems"]), _real(p["stems"])) >= 3 or s["q"] or v >= .85 else .99):
                    out["sentences"].append({"text": s["text"], "of": p["text"], "sim": v, "back": back})
                    best = max(best, v)
                    if s["q"] and p["q"]:
                        out["questions"].append({"text": s["text"], "of": p["text"], "sim": v})
    out["sentences"].sort(key=lambda x: -x["sim"])
    recents = fps[-recent:]
    for g in sorted(cur["gestures"]):
        uses = sum(1 for fp in recents if g in fp["gestures"])
        if uses >= 2 or (uses >= 1 and fps and g in fps[-1]["gestures"] and len(recents) >= 2 and sum(1 for fp in fps[-4:] if g in fp["gestures"]) >= 2):
            out["gestures"].append({"id": g, "label": GESTURES[g][1], "uses": uses})
    if fps:
        if cur["open"] and len(cur["open"].split()) >= 3 and any(fp["open"] == cur["open"] for fp in fps[-3:]):
            out["opening"] = True
        if cur["first_gesture"] and sum(1 for fp in fps[-2:] if fp["first_gesture"] == cur["first_gesture"]) >= 2:
            out["opening"] = True
        if cur["close"] and _real(cur["close"]) >= 3 and sim(cur["close"], fps[-1]["close"]) >= .7 and not any(a in cur["close_text"].lower() for a in allow):
            out["closing"] = True
    score = best
    if out["gestures"]:
        score = max(score, min(.85, .6 + .1 * len(out["gestures"])))
    if out["opening"]:
        score = max(score, .65)
    if out["closing"]:
        score = max(score, .7)
    out["score"] = 0.0 if repeat_ok else round(score, 3)          # asked for, or called for: not a fault
    return out


def drop_repeated(text, cmp):
    """Cut the sentences and gesture spans a comparison found repeated, when enough is left. -> (text, changed)"""
    if not cmp or (not cmp["sentences"] and not cmp["gestures"]):
        return text, False
    bad = {x["text"] for x in cmp["sentences"] if x["sim"] >= .72}
    gids = {g["id"] for g in cmp["gestures"]}
    out, changed = [], False
    for m in _SPAN.finditer(text):
        s = m.group(0)
        if s.startswith("*") and gids and any(_GRX[g].search(s) for g in gids):
            keep = [x for x in _SENT.split(s.strip("*").strip()) if x.strip() and not any(_GRX[g].search(x) for g in gids) and x.strip() not in bad]
            changed = True
            if keep:
                out.append("*" + " ".join(x.strip() for x in keep) + "*")
            continue
        parts = _SENT.split(s)
        kept = [x for x in parts if x.strip() and x.strip(" *\"\u201c\u201d") not in bad]
        if len(kept) != len([x for x in parts if x.strip()]):
            changed = True
            if kept:
                inner = " ".join(x.strip() for x in kept)
                out.append(("*" + inner.strip("*") + "*") if s.startswith("*") else (("\"" + inner.strip("\"") + "\"") if s.startswith("\"") else inner))
            continue
        out.append(s)
    res = re.sub(r"[ \t]{2,}", " ", " ".join(x.strip() for x in out if x.strip())).strip()
    return (res, True) if changed and len(re.findall(r"[A-Za-z']+", res)) >= 4 else (text, False)


def note(cmp, name="the character"):
    """Specific feedback for a retry."""
    bits = []
    for s in cmp.get("sentences", [])[:2]:
        bits.append(f"\"{s['of'][:90]}\" was already written {s['back']} message{'s' if s['back'] != 1 else ''} ago and you wrote it again as \"{s['text'][:90]}\".")
    if cmp.get("gestures"):
        bits.append(f"{name} has used these gestures too often lately: " + ", ".join(g["label"] for g in cmp["gestures"]) + ". Use different body language, or none.")
    if cmp.get("opening"):
        bits.append("It opens like a recent message did. Start with something else.")
    if cmp.get("closing"):
        bits.append("It ends the same way the previous message did. End somewhere else.")
    return " ".join(bits) + " Say something new: a new reaction, detail or line from " + name + ", not a rewording."


def avoid(prevs, name="the character", names=()):
    """For the prompt: what the last replies have already used up."""
    fps = [fingerprint(p, names or (name,)) for p in (prevs or [])[-6:] if (p or "").strip()]
    if len(fps) < 2:
        return ""
    cnt = Counter(g for fp in fps for g in fp["gestures"])
    worn = [GESTURES[g][1] for g, n in cnt.most_common() if n >= 2][:4]
    closers = [fp["close_text"] for fp in fps[-2:] if fp["close_text"] and _real(fp["close"]) >= 3]
    out = []
    if worn:
        out.append(f"{name} has already used these gestures a lot: " + ", ".join(worn) + ". Find different body language, or leave it out.")
    if closers:
        out.append("Do not end on the same kind of line as before (" + "; ".join(f"\"{c[:60]}\"" for c in closers) + ").")
    return " ".join(out)
