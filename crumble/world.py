"""The world state: what is TRUE in the scene right now, and WHO established it.

scene.py holds the dramatic state (threats, injuries, corrections) and ambience.py the weather and mood. Neither held the plain facts a user
sets down when they build a scene: "I came to Night City", "We're inside an abandoned warehouse. There's one entrance, a broken window on the
eastern wall, and a red motorcycle outside", "I pick up a metal pipe from the floor". Those sentences were read as the user *speaking*, so a
character's own universe (Gotham) quietly replaced the user's place, an established motorcycle was declared "gone" on a whim, and rain kept
falling indoors.

derive() reads the whole in-character chat on every turn (like the identity ledger, the scene ledger and the story clock: nothing is saved,
so edits, swipes and rewinds cannot leave it stale, and no model is called). It returns

    place            the place the USER put the story in ("I came to Night City"), or None
    retired_places   the character's own default world (Gotham City) when it conflicts: fine as a memory of home, wrong as "here"
    scene            where the user says the scene is right now ("inside an abandoned warehouse", indoors)
    objects          things with a place, a holder and a state, each tagged with who said so (user | scenario | char) and when

Three levels of authority, which is what separates a fact from a guess or a new event:

    established by the user (or the scenario)    binding. The character reacts to it; it never overrides it
    established by the character's own narration true, but it cannot remove or replace anything of the user's
    not established                              unknown. A character may discover it as an EVENT shown happening, never state it as settled fact

block() writes the passage for the prompt; tail() answers "Is the motorcycle still outside?" from the state; check() reads a finished reply
against it (an established thing declared gone with no visible cause, the user's place renamed to the character's), repair() cuts the offending
sentences, and memory_veto() / sanitize() keep stored memories and summaries from carrying the wrong place back in.
Deliberately conservative: a false alarm costs a whole new generation, so only clear contradictions are rules.
"""
import re

from .config import CH, US

HARD = {"world_vanish", "world_place"}

# ------------------------------------------------------------------ vocabulary
INDOOR = set("""warehouse factory hangar bunker room house building apartment flat cabin church temple shop store kitchen office lab laboratory garage basement cellar
attic hall hallway corridor elevator lift bar club restaurant cafe library school hospital mansion manor castle cell prison station mall tunnel sewer vault
cottage hut tent barn shed studio theatre theater cinema museum gym classroom bedroom bathroom lounge lobby foyer stairwell""".split())
OUTDOOR = set("""street alley alleyway forest woods park field fields beach road rooftop roof yard garden desert mountain mountains cliff dock pier bridge plaza square
courtyard lot meadow jungle swamp harbor harbour wharf highway path trail clearing""".split())
OBJECTS = set("""pipe crowbar bat chain rope key keys lantern flashlight torch lamp phone radio map book letter note box crate barrel bag backpack suitcase briefcase gun pistol
rifle shotgun knife sword axe hammer club stick rock stone bottle cup mug glass plate coat jacket hat mask cloak cape gloves camera laptop tablet drive file folder photo photograph
picture badge wallet ring necklace watch car truck van jeep bike bicycle motorcycle motorbike scooter boat canoe raft ship helicopter table chair desk bed door window shelf ladder
stairs shovel bucket bandage medkit lighter candle bomb grenade coin cash money paper envelope package parcel tool wrench screwdriver drill saw rope cable wire battery generator
terminal computer monitor screen mirror lock gate fence entrance exit vent hatch skylight""".split())
ABSTRACT = set("""way chance problem reason point need doubt difference time hope life nothing something someone anyone anything one thing lot bit sign trace idea question answer
choice rule limit risk story plan""".split())
DET = r"(?:an?|the|one|two|three|four|five|some|another|his|her|their|my|your|our|\d+)"
LOC_MARK = {"on", "in", "at", "by", "near", "beside", "behind", "outside", "inside", "under", "against", "above", "below", "upstairs", "downstairs", "nearby", "across", "beyond",
            "along", "opposite", "over", "between", "next", "from", "off"}
NOT_PLACE = set("""I I'm I'll I've I'd The A An This That These Those It He She They We You Yes No Well Oh Ah Hey Okay Ok Please Sir Madam Mr Mrs Ms Dr God Lord Monday Tuesday Wednesday
Thursday Friday Saturday Sunday January February March April May June July August September October November December""".split())
SETTLEMENT = {"city", "town", "village", "island", "kingdom", "republic", "county", "state", "province", "metropolis", "district", "isle", "empire"}

_OOC = re.compile(r"\(\([\s\S]*?\)\)|\[\[[\s\S]*?\]\]|\((?:ooc|OOC)[^)]*\)|~[^~\n]+~|`[^`\n]+`")
_PROPER = r"[A-Z][\w'-]*(?:\s+(?:of\s+|the\s+)?[A-Z][\w'-]*){0,2}"
_LOC_IN = re.compile(r"(?i:\b(in|into|at|inside|around|across|through|within))\s+(?:the\s+)?(" + _PROPER + r")")
_LOC_TO = re.compile(r"(?i:\bto)\s+(?:the\s+)?(" + _PROPER + r")")
_SETTLE = re.compile(r"\b(" + r"[A-Z][\w'-]*" + r")\s+(?i:" + "|".join(sorted(SETTLEMENT)) + r")\b")
_MOTION = re.compile(r"(?i)\b(?:came|come|comes|coming|go|goes|going|went|gone|travel\w*|arriv\w+|return\w*|brings?|brought|bring|take|takes|took|taken|head\w*|move[sd]?|moving|fly|flew|drive|drove|vanish\w*|disappear\w*|back)\b")
_ARRIVE = re.compile(r"(?i)\b(?:came|come|coming|arriv\w+|travel\w*|moved|move|flew|drove|head\w*|went|go|going|got|landed|ended up|stay\w*|visit\w*|am|are|was|were|'m|'re|here|now)\b")
# A mention of the character's own world that is NOT "here": home, memory, comparison, or an explicit "this is not <place>". Judged at each mention, never sentence-wide
# ("a photographer from Bangladesh, investigating a disappearance in Gotham" is still Gotham as the scene).
_HOME_PRE = re.compile(r"(?i)(?:\bgrew\s+up\s+in|\bborn\s+(?:and\s+raised\s+)?in|\braised\s+in|\blive[sd]?\s+in|\bliving\s+in|\bback\s+(?:in|home\s+in|to|at)|\bfrom|\bthan|\bunlike|\blike|\bonce\s+in|\bused\s+to\s+(?:be\s+|live\s+)?(?:in|at)|\byears?\s+ago\s+in|\bhome\s+(?:in|to)|"
                       r"\bremember\w*\s+(?:\w+\s+){0,3}in|\b(?:not|isn'?t|aren'?t|never|nothing\s+like)\s+(?:in\s+|at\s+)?|\bwhere\s+i\s+(?:grew\s+up|am\s+from|come\s+from)\s+(?:in\s+)?)\s*(?:the\s+)?$")
_HOME_POST = re.compile(r"(?i)^\W*(?:is|was)\s+(?:my\s+)?home\b|^\W*(?:is|was)\s+(?:where\s+i|my\s+(?:city|home|town))")


def _exempt(sentence, place):
    """True when EVERY mention of `place` in the sentence is a memory, a comparison or a denial."""
    seen = False
    for m in re.finditer(r"\b" + re.escape(place) + r"\b", sentence):
        seen = True
        if not (_HOME_PRE.search(sentence[max(0, m.start() - 40):m.start()]) or _HOME_POST.search(sentence[m.end():m.end() + 30])):
            return False
    return seen


_HEDGE = re.compile(r"(?i)\b(?:if|might|could|maybe|perhaps|wonder|what if|unless|in case|as if|as though|would)\b")


# ------------------------------------------------------------------ text helpers
def _clean(text):
    t = re.sub(r"(?s)<think>.*?(?:</think>|$)", "", str(text or ""))
    t = _OOC.sub(" ", t).replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"[*_]+", "", t)


def _sentences(text):
    out = []
    for s in re.split(r"(?<=[.!?\u2026])\s+|\n+", _clean(text)):
        s = s.strip().strip('"').strip()
        if len(s) >= 4:
            out.append(s)
    return out


def _words(s):
    return re.findall(r"[A-Za-z][A-Za-z'-]*", s or "")


def _first(n):
    return str(n or "").split(" ")[0]


def _is_name(w, names):
    lw = w.lower()
    return any(lw == n.lower() or lw == _first(n).lower() for n in names if n)


# ------------------------------------------------------------------ objects
def _np(tokens):
    """['a', 'broken', 'window', 'on', 'the', 'eastern', 'wall'] -> (noun, [adj], where) or None. The noun is the last word before a place marker."""
    if not tokens:
        return None
    i = 0
    if re.fullmatch(DET, tokens[0], re.I):
        i = 1
    cut = next((k for k in range(i + 1, len(tokens)) if tokens[k].lower() in LOC_MARK), len(tokens))
    head = [t for t in tokens[i:cut] if re.fullmatch(r"[A-Za-z'-]+", t)]
    if not head or len(head) > 4:
        return None
    noun, adj = head[-1].lower(), [a.lower() for a in head[:-1]]
    if noun in ABSTRACT or noun in LOC_MARK or len(noun) < 3 or noun in ("here", "there", "that", "this", "them", "him", "her", "you", "who", "what"):
        return None
    where = " ".join(tokens[cut:]).strip(" .,;:").lower()
    return noun, adj, where


_EXIST = re.compile(r"(?i)\bthere(?:'s| is| are| was| were)\s+(.+)$")
_SEE = re.compile(r"(?i)\b(?:i|we|you)\s+(?:can\s+)?(?:see|notice|spot|find|found|have|got)\s+((?:an?|the|one|two|three|some)\s+.+)$")
_LISTSPLIT = re.compile(r",\s*(?:and\s+)?|\s+and\s+(?=(?:an?|the|one|two|three|four|five|some|\d))|;\s*")
_PICK = re.compile(r"(?i)\b(?:pick(?:s|ed)?\s+up|grab(?:s|bed)?|takes?|took|draw(?:s)?|drew|lift(?:s|ed)?|snatch(?:es|ed)?|unsheath\w*|retriev\w+)\s+(?:an?|the|his|her|my|your)\s+((?:[a-z'-]+\s+){0,3}[a-z'-]+?)(?:\s+(?:from|off|out of|up from)\s+(?:the\s+)?([a-z' -]{3,24}?))?(?=[.,;!?]|$|\s+and\b|\s+then\b)")
_PUT = re.compile(r"(?i)\b(?:puts?|sets?|places?|lays?|leaves?|left|drops?|dropped|tosses?|tossed|throws?|threw|hangs?|hung|props?|propped|parks?|parked|leans?|leaned)\s+(?:down\s+)?(?:the|a|an|his|her|my|your)\s+((?:[a-z'-]+\s+){0,3}[a-z'-]+?)\s+(?:down\s+)?((?:on|in|at|by|against|under|beside|near|behind|outside|inside)\b[a-z' -]{0,24}?)(?=[.,;!?]|$|\s+and\b|\s+then\b)")
_STATE = re.compile(r"(?i)\b((?:an?|the)\s+(?:[a-z'-]+\s+){0,3}[a-z'-]+?)\s+(?:is |are |sits |stands |waits |lies |rests |hangs |leans |was )+(?:parked |propped |lying |standing |left )?((?:outside|inside|nearby|upstairs|downstairs)\b|(?:by|near|against|on|in|under|behind|beside)\s+(?:the\s+)?[a-z' -]{2,22}?)(?=[.,;!?]|$|\s+and\b)")
GONE = re.compile(r"(?i)(?:\b(?:is|was|'s|has been|have been|are|were)\s+(?:now\s+|already\s+|completely\s+|suddenly\s+|just\s+)?(?:gone\b|missing\b(?!\s+(?:a|an|the|some|one|two|its|his|her|their|from|part|pieces?|teeth|panes?)\b)|vanished|disappeared|nowhere|"
                  r"no\s+longer\s+(?:here|there|outside|inside|where|in\s+place|visible|parked|standing)|not\s+(?:there|here|outside|inside|where|anywhere))|\bno\s+longer\s+(?:here|there|outside|inside|where|in\s+place|visible|parked|standing)|"
                  r"\b(?:isn't|is\s+not|wasn't|was\s+not|aren't|are\s+not)\s+(?:there|here|outside|inside|where|anywhere)|\bvanish\w*|\bdisappear\w*|\bnot\s+(?:there|here|outside)\s+any\s*more)")
CAUSE = re.compile(r"(?i)(?:\b(?:engine|motor)\b[^.!?]{0,30}\b(?:roar\w*|rev\w*|start\w*|cough\w*|fire[sd]?|whin\w*|growl\w*|sputter\w*|kick\w*|catch\w*)|\btires?\b[^.!?]{0,20}\b(?:screech\w*|squeal\w*|skid\w*)"
                  r"|\b(?:speed\w*|rid(?:es|ing)|rode|drive[sn]?|drov\w*|pull\w*|peel\w*|races?|raced|roar\w*|zoom\w*|carr\w+|haul\w*|drag\w*|slip\w*|walk\w*)\s+(?:off|away|out)\b|\bpulls? away\b|\bhead\w* off\b"
                  r"|\b(?:stolen|towed|snatched|taken away|carted off)\b|\b(?:someone|somebody|a figure|a man|a woman|a stranger|they|he|she)\s+(?:rid(?:es)?|rode|drove|drives|took|takes|stole|steals|climbs?\s+(?:on|onto)|grabs?|grabbed)\b)")


def _holder_of(s, role, user, char):
    """Who does the picking up: first person in the user's message is the user, a name or pronoun in the character's narration is the character."""
    low = s.strip().lower()
    if re.match(r"(?i)^(?:i|we|my)\b", low):
        return user if role == "user" else char
    for n in (user, char):
        if n and re.match(r"(?i)^" + re.escape(_first(n)) + r"\b", s.strip()):
            return n
    if re.match(r"(?i)^(?:he|she|they)\b", low):
        return char if role != "user" else ""
    return ""


def _obj(w, noun, adj, where, by, idx, text, holder=None, state=None):
    o = w["objects"].get(noun)
    if not o:
        o = w["objects"][noun] = {"noun": noun, "adj": [], "where": "", "holder": "", "by": by, "at": idx, "state": "present", "event": False, "text": ""}
    for a in adj:
        if a not in o["adj"] and a not in ("another", "one", "two", "three", "some"):
            o["adj"].append(a)
    o["adj"] = o["adj"][:3]
    if where is not None:
        o["where"] = where
    if holder is not None:
        o["holder"] = holder
    if state:
        o["state"] = state
    if not o["by"] or by == "user":
        o["by"] = by      # the user's word is binding: if they adopt a thing the character introduced, it becomes theirs
    o["last"] = idx
    o["text"] = text[:100]
    return o


def _items_from(phrase):
    out = []
    for part in _LISTSPLIT.split(phrase.strip().rstrip(".!?")):
        toks = part.strip().split()
        r = _np(toks)
        if r:
            out.append(r)
    return out


def _parse_objects(w, s, role, by, idx, user, char):
    m = _EXIST.search(s) or (_SEE.search(s) if role == "user" else None)
    if m and not _HEDGE.search(s[:m.start()]):
        for noun, adj, where in _items_from(m.group(1)):
            if role != "user" and noun not in OBJECTS:       # the character's own narration only adds things (a person, a mood, a noise is an EVENT, not a fixture of the scene)
                continue
            _obj(w, noun, adj, where, by, idx, s)
    for m in _STATE.finditer(s):
        r = _np(m.group(1).split())
        if r and r[0] in OBJECTS:
            _obj(w, r[0], r[1], m.group(2).strip().lower(), by, idx, s, holder="")
    for m in _PICK.finditer(s):
        r = _np(("a " + m.group(1)).split())
        if r and r[0] in OBJECTS:
            who = _holder_of(s, role, user, char)
            if who:
                _obj(w, r[0], r[1], "", by, idx, s, holder=who)
    for m in _PUT.finditer(s):
        r = _np(("a " + m.group(1)).split())
        if r and r[0] in OBJECTS and _holder_of(s, role, user, char):
            _obj(w, r[0], r[1], m.group(2).strip().lower(), by, idx, s, holder="")


def _noun_rx(noun):
    return re.compile(r"(?i)\b" + re.escape(noun) + r"(?:s|es)?\b")


# ------------------------------------------------------------------ places
def _place_names(text, names):
    """[(name, prep)] of capitalised places used as a LOCATION in a text (not people, not days)."""
    out = []
    for s in _sentences(text):
        for m in _LOC_IN.finditer(s):
            n = m.group(2).strip()
            if n.split()[0] not in NOT_PLACE and not _is_name(n.split()[0], names):
                out.append((n, m.group(1).lower(), s, m.start()))
        for m in _LOC_TO.finditer(s):
            n = m.group(1).strip()
            if n.split()[0] in NOT_PLACE or _is_name(n.split()[0], names):
                continue
            if _MOTION.search(s[max(0, m.start() - 40):m.start()]):
                out.append((n, "to", s, m.start()))
        for m in _SETTLE.finditer(s):
            full = m.group(0)
            if m.group(1) not in NOT_PLACE and not _is_name(m.group(1), names):
                out.append((full, "settlement", s, m.start()))
    return out


def _user_place(s, names):
    """'I came to Night City ...' / 'We're in Night City' / 'Welcome to Night City' -> the place the user put the story in."""
    best = None
    for m in _LOC_IN.finditer(s):
        pre = s[max(0, m.start() - 70):m.start()]
        n = m.group(2).strip()
        if n.split()[0] in NOT_PLACE or _is_name(n.split()[0], names) or m.group(1).lower() in ("around", "across", "through", "within"):
            continue
        if (re.search(r"(?i)\b(?:i|we)\b", pre) and _ARRIVE.search(pre)) or re.search(r"(?i)\b(?:this is|welcome to|here in)\s*$", pre):
            best = n
    for m in _LOC_TO.finditer(s):
        pre = s[max(0, m.start() - 70):m.start()]
        n = m.group(1).strip()
        if n.split()[0] in NOT_PLACE or _is_name(n.split()[0], names):
            continue
        if (re.search(r"(?i)\b(?:i|we)\b", pre) and _MOTION.search(pre)) or re.search(r"(?i)\bwelcome\s*$", pre):
            best = n
    return best


_SCENE = re.compile(r"(?i)\b(?:we|i|you)(?:'re|'m| are| am)\s+(?:now\s+|both\s+|all\s+|still\s+|currently\s+)?(inside|in|at|outside|on|under)\s+((?:an?|the|this|that|his|her|our|my)\s+(?:[a-z'-]+\s+){0,3}?([a-z'-]+))(?=[.,;!?]|$|\s+and\b|\s+with\b|\s+there\b)")


def _scene_label(s):
    m = _SCENE.search(s)
    if not m:
        return None
    prep, np_, noun = m.group(1).lower(), m.group(2), m.group(3).lower()
    if noun in INDOOR or prep == "inside":
        ind = True
    elif noun in OUTDOOR or prep == "outside":
        ind = False
    else:
        return None
    return {"label": f"{prep} {np_}".strip().lower(), "noun": noun, "indoors": ind}


# ------------------------------------------------------------------ the ledger
def derive(full, user="", char="", cast=(), scenario="", sheet_text=""):
    """Read the whole in-character chat. -> the world state (see the module docstring)."""
    names = [n for n in [user, char, *cast] if n]
    w = {"user": user, "char": char, "n": len(full or []), "place": None, "retired_places": [], "scene": None, "objects": {}, "events": []}
    char_places = []
    user_texts = " ".join(_clean(m.get("content")) for m in (full or []) if m.get("role") == "user")
    texts = [("scenario", -1, "scenario", scenario)] + [(("user" if m.get("role") == "user" else "char"), i, ("user" if m.get("role") == "user" else "char"), m.get("content"))
                                                       for i, m in enumerate(full or []) if m.get("role") in ("user", "assistant")]
    for role, idx, by, raw in texts:
        for s in _sentences(raw):
            if role == "user":
                p = _user_place(s, names)
                if p:
                    w["place"] = {"name": p, "by": "user", "at": idx}
                sc = _scene_label(s)
                if sc:
                    w["scene"] = dict(sc, by="user", at=idx)
            if role in ("user", "scenario", "char"):
                _parse_objects(w, s, "user" if role == "user" else "char", by, idx, user, char)
            _state_change(w, s, role, idx, raw)
        if role in ("char", "scenario"):
            char_places += [(n, pr) for n, pr, _s, _p in _place_names(raw, names)]
    if w["place"]:
        w["retired_places"] = _retired(w["place"]["name"], char_places, sheet_text, scenario, user_texts, names)
    return w


def _state_change(w, s, role, idx, raw):
    """An object is gone when the USER says so, or when the character's narration shows how it went (an engine, someone riding off).
    A bare 'it is gone' from the character changes nothing: that is exactly the unexplained disappearance this module exists to stop."""
    gm = GONE.search(s)
    if not gm or _HEDGE.search(s) or s.rstrip().endswith("?"):
        return
    for noun, o in w["objects"].items():
        if o["state"] == "gone" or not _noun_rx(noun).search(s):
            continue
        said = bool(_noun_rx(noun).search(s[:gm.end()])) or bool(re.search(r"(?i)\b(?:no sign|no trace|nothing left) of\b[^.]{0,20}" + re.escape(noun), s))
        if not said:
            continue
        if role == "user":
            o["state"], o["event"] = "gone", False
        elif CAUSE.search(_clean(raw)):
            o["state"], o["event"] = "gone", True


def _retired(place, char_places, sheet_text, scenario, user_texts, names):
    """The character's default world when it conflicts with the place the user set: a settlement-like name, or one the sheet and the character both use."""
    pl = place.lower()
    counts, sheet = {}, str(sheet_text or "") + " " + str(scenario or "")
    for n, pr in char_places:
        counts[n] = counts.get(n, 0) + 1
    out = []
    for n, k in counts.items():
        nl = n.lower()
        if nl == pl or nl in pl or pl in nl or re.search(r"\b" + re.escape(n.split()[0]) + r"\b", user_texts):
            continue
        suffix = n.split()[-1].lower() in SETTLEMENT and len(n.split()) > 1
        in_sheet = bool(re.search(r"\b" + re.escape(n) + r"\b", sheet))
        if suffix or (in_sheet and k >= 1) or k >= 3:
            out.append(n)
            if suffix and n.split()[0] not in out and not re.search(r"\b" + re.escape(n.split()[0]) + r"\b", user_texts):
                out.append(n.split()[0])
    return list(dict.fromkeys(out))[:4]


# ------------------------------------------------------------------ the prompt
def _desc(o):
    return " ".join([(o["adj"][0] if o["adj"] else "")] + [o["noun"]]).strip()


def _det(txt):
    return ("an " if txt[:1].lower() in "aeiou" else "a ") + txt


def block(w, user="", char="", claims=(), budget=1000):
    """The facts of the scene for the prompt, in three tiers: binding (the user's), in the story (the character's own narration), and what is NOT established."""
    if not w:
        return ""
    U, C = US, CH
    held, binding, story = [], [], []
    for o in w["objects"].values():
        if o["state"] == "gone":
            story.append(f"the {_desc(o)} is gone" + (" (it was shown leaving)" if o["event"] else ""))
            continue
        if o["holder"]:
            held.append(f"{U if o['holder'] == user else C if o['holder'] == char else o['holder']} holds {_det(_desc(o))}")
            continue
        line = _det(_desc(o)) + (f" ({o['where']})" if o["where"] else "")
        (binding if o["by"] in ("user", "scenario") else story).append(line)
    L = []
    if w["place"]:
        pl = f"- The story takes place in {w['place']['name']}, because {U} said so."
        if w["retired_places"]:
            pl += f" {C}'s own world ({w['retired_places'][0]}) is somewhere else: {C} may remember it as home, never call it where this scene is."
        L.append(pl)
    if w["scene"]:
        L.append(f"- Right now {U} and {C} are {w['scene']['label']} ({'indoors' if w['scene']['indoors'] else 'outdoors'}).")
    if binding:
        L.append("- Things in the scene: " + "; ".join(binding[:6]) + ".")
    for c_ in list(claims)[:2]:
        q = re.sub(r"\s+", " ", str(c_.get("quote") if isinstance(c_, dict) else c_)).strip()
        if q and not any(q.lower() in x.lower() for x in L):
            L.append(f"- {U} said: \"{q[:120]}\"")
    if held:
        L.append("- " + "; ".join(held[:3]) + ".")
    if not L and not story:
        return ""
    head = (f"[World state - what is true in this scene. The lines under 'Established by {U}' are binding: they override {C}'s usual world, the sheet's default setting and {C}'s own assumptions. "
            f"{C} reacts to them (surprised, unfamiliar, curious, whatever fits) and never corrects them into something else]")
    txt = head + f"\nEstablished by {U}:"
    for ln in L:
        if len(txt) + len(ln) + 1 > budget:
            break
        txt += "\n" + ln
    if story:
        txt += "\nIn the story so far: " + "; ".join(story[:4]) + "."
    txt += (f"\nAnything not listed is NOT established. {C} may notice or discover something new, but as an event shown happening, never as settled fact, and a new event never "
            f"removes or replaces what {U} established: a thing {U} put in the scene stays where it is until the story visibly moves it.")
    return txt


def tail(w, last_user=""):
    """The state, for a question about it ('Is the motorcycle still outside?'): answer from what is established."""
    if not w or not last_user or "?" not in last_user:
        return ""
    t = _clean(last_user)
    for o in w["objects"].values():
        if _noun_rx(o["noun"]).search(t):
            if o["state"] == "gone":
                return f"{US} asks about the {_desc(o)}: it is gone now. Answer from that."
            if o["holder"]:
                return f"{US} asks about the {_desc(o)}: it is in {o['holder']}'s hands. Answer from that."
            return f"{US} asks about the {_desc(o)}: as established it is {o['where'] or 'there'}, still there. Answer from that; if something has to change, show what happens as an event."
    return ""


# ------------------------------------------------------------------ checking a reply
def _split(text):
    return [s for s in _sentences(text)]


def check(text, w, ctx=None):
    """-> [(rule, note, offending word)]. world_place: the user's place renamed to the character's own world. world_vanish: something the
    story established declared gone or missing with no visible cause (an engine, someone riding off) shown in the same reply."""
    out = []
    if not w or not str(text or "").strip():
        return out
    sents = _split(text)
    user, char = w.get("user") or US, w.get("char") or CH
    if w.get("place") and w.get("retired_places"):
        for p in w["retired_places"]:
            rx = re.compile(r"\b" + re.escape(p) + r"\b")
            hit = next((s for s in sents if rx.search(s) and not _exempt(s, p)), None)
            if hit:
                out.append(("world_place", f"The story takes place in {w['place']['name']}, as {user} said. Do not call it {p} or place anything in {p}: {char} may remember {p} as home, but "
                                           f"{char} is in {w['place']['name']} now. Take {w['place']['name']} as given and react to it as {char} would.", p))
                break
    cause = bool(CAUSE.search(_clean(text)))
    for noun, o in w["objects"].items():
        if o["state"] == "gone" or o["holder"]:
            continue
        nrx = _noun_rx(noun)
        for s in sents:
            if not nrx.search(s) or s.rstrip().endswith("?") or _HEDGE.search(s):
                continue
            gm = GONE.search(s)
            ok = bool(gm and nrx.search(s[:gm.end()])) or bool(re.search(r"(?i)\b(?:no sign|no trace|nothing left) of\b[^.]{0,20}" + re.escape(noun), s))
            if ok and not cause:
                where = f" {o['where']}" if o["where"] else ""
                out.append(("world_vanish", f"The {_desc(o)} was established by {user if o['by'] == 'user' else 'the story'} and it is still there{where}. Nothing in the scene has moved it. "
                                            f"Do not say it is gone or missing. Answer that it is still there, or, if {char} wants it to change, show the cause happening (an engine starting, someone taking it) "
                                            f"as an event {user} can react to.", noun))
                break
    return out


def repair(text, issues):
    """Cut the sentences that carry the wrong place or the vanished thing, when enough of the reply is left."""
    from .rp import validate
    words = [n for r, _, n in issues if n and r in HARD]
    if not words:
        return text
    rx = re.compile(r"(?i)\b(?:" + "|".join(re.escape(n) for n in words) + r")(?:s|es)?\b")
    new, n = validate._cut(text, lambda kind, sent: bool(rx.search(sent)) and not any(_exempt(sent, n_) for n_ in words))
    return new if n and validate._words(new) >= 4 else text


def still(text, issue):
    r, _, n = issue
    return bool(n) and bool(re.search(r"(?i)\b" + re.escape(n) + r"(?:s|es)?\b", text or ""))


# ------------------------------------------------------------------ memory and summaries
def memory_veto(w):
    """fn(text) -> True when a stored memory puts the story in the character's own world ('...vanished here in Gotham')."""
    ps = list((w or {}).get("retired_places") or [])
    if not ps or not (w or {}).get("place"):
        return None
    rx = re.compile(r"\b(?:in|into|at|to|around|across|through)\s+(?:the\s+)?(?:" + "|".join(re.escape(p) for p in ps) + r")\b")

    def veto(text):
        t = str(text or "")
        hit = next((p for p in ps if re.search(r"\b" + re.escape(p) + r"\b", t)), None)
        return bool(rx.search(t)) and bool(hit) and not _exempt(t, hit)
    return veto


def sanitize(summary, w):
    """A stored summary that put the story in the character's own world: the user's place is put back in."""
    if not summary or not w or not w.get("place") or not w.get("retired_places"):
        return summary
    name = w["place"]["name"]
    for p in sorted(w["retired_places"], key=len, reverse=True):
        summary = re.sub(r"(\b(?:in|into|at|to|around|across|through)\s+(?:the\s+)?)" + re.escape(p) + r"\b", lambda m: m.group(1) + name, summary)
        summary = re.sub(r"(?im)^([ \t#*-]*Location[ \t*]*:[ \t*]*)" + re.escape(p) + r"\b", lambda m: m.group(1) + name, summary)
    return summary


def public(w):
    """A small summary of the state for the page and the tools."""
    if not w:
        return {}
    return {"place": (w.get("place") or {}).get("name", ""), "retired": list(w.get("retired_places") or []), "scene": (w.get("scene") or {}).get("label", ""),
            "indoors": (w.get("scene") or {}).get("indoors"),
            "objects": {k: {"where": o["where"], "holder": o["holder"], "state": o["state"], "by": o["by"]} for k, o in w.get("objects", {}).items()}}
