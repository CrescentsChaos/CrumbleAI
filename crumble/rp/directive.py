"""Instructions the user gave the character, and whether a reply honours them.

The scene ledger (scene.py) recorded "Don't follow me" and "Stay here" as asks and told the model they were "still in force", but nothing ever
read a finished reply against them: the check that looks for an answer to what the user did counted "Batman takes a step closer" as a reaction to
"Don't move", and the prompt put the instruction in a bulleted ledger that small models skim. So a character told to stay put followed, and a
character told not to move stepped closer.

This module keeps the character's AUTONOMY and removes only the silent override:

    * a character may argue, ask why, grumble, or refuse. A refusal has to be OPEN: said out loud ("No. I'm not staying here.") or plainly shown
      as a defiant choice. Asking "Why not?" is not a refusal.
    * a character who does the opposite without saying so (the instruction is simply ignored) has broken the scene, and the reply is repaired
      (the offending gesture is cut) or regenerated with a note that quotes the instruction.
    * once a character has openly refused, that instruction is spent (the story has moved on); if the user repeats it, it is in force again.
    * an instruction ends when the user takes it back ("you can move", "come here", "never mind"), is replaced ("stay behind me"), or after a while.

derive(full, user, char) reads the whole chat every turn (no model, nothing saved); check(text, dirs, ctx) reads a finished reply.
"""
import re

from ..config import CH, US

HARD = {"directive_override"}
LIFE = {"still": 4, "hold": 14, "no_follow": 14, "no_approach": 10, "no_touch": 14, "behind": 14}      # in messages: "Don't move" is a moment, "stay here" lasts

_PATTERNS = [
    ("still", r"(?:don'?t|do not|never)\s+(?:you\s+)?(?:dare\s+)?(?:move|budge|twitch|stir)\b|\bfreeze\b|\b(?:hold|stay|stand|keep)\s+still\b|\bnot\s+(?:one|another)\s+(?:step|move|inch)\b|\bstay\s+(?:right\s+)?where\s+you\s+are\b|\bdon'?t\s+go\s+anywhere\b"),
    ("no_follow", r"(?:don'?t|do not|never|stop)\s+(?:you\s+)?follow(?:ing)?\b|\byou(?:'re| are)\s+not\s+coming(?:\s+with\s+me)?\b|\bno\s+following\b"),
    ("no_approach", r"(?:don'?t|do not)\s+(?:you\s+)?(?:come|get|move|step|walk|go)\s+(?:any\s+)?(?:closer|nearer|near(?:\s+me)?|forward|over(?:\s+here)?|toward\w*|another\s+step)\b|\bstay\s+(?:away|back)\b|\bkeep\s+(?:your\s+)?distance\b|\bstand\s+back\b|\bkeep\s+back\b|(?:don'?t|do not)\s+(?:you\s+)?(?:approach|come\s+near)\b|\bnot\s+(?:one|another)\s+step\s+closer\b"),
    ("hold", r"\bstay\s+(?:right\s+)?(?:here|put|there|inside|outside|in\s+(?:here|there)|with\s+(?:her|him|them))\b|\bwait\s+(?:right\s+)?(?:here|there|outside|inside|for\s+me)\b|(?:don'?t|do not)\s+(?:you\s+)?(?:leave|run|go\s+(?:out|away|off|outside))\b|\bhold\s+(?:your\s+)?position\b|\bstay\s+at\s+your\s+post\b"),
    ("no_touch", r"(?:don'?t|do not)\s+(?:you\s+)?(?:touch|grab|lay\s+a\s+hand|put\s+a\s+hand|hit|hurt|push|shove)\s+(?:on\s+)?(?:me|her|him|them|it|that|anything)\b|\bhands\s+off\b"),
    ("behind", r"\b(?:stay|get|keep|stand)\s+(?:right\s+)?behind\s+me\b|\bstay\s+at\s+my\s+back\b"),
]
_PAT = [(k, re.compile(r"(?i)" + rx)) for k, rx in _PATTERNS]
_RELEASE = re.compile(r"(?i)(?:\byou\s+(?:can|may)\s+(?:move|go|come|relax|follow|leave)\b|\bfeel\s+free\s+to\b|\bnever\s*mind\b|\bforget\s+(?:it|that|what\s+i\s+said)\b|\bit'?s\s+(?:ok|okay|fine|safe)\s+now\b|\bstand\s+down\b|\bat\s+ease\b|\bas\s+you\s+were\b|\bchanged\s+my\s+mind\b|\bscratch\s+that\b|"
                      r"\bcome\s+(?:here|closer|over|with\s+me|along|on)\b|\bfollow\s+me\b|\blet'?s\s+go\b|\bokay,?\s+(?:move|come)\b|\brelax\b)")
_SUPERSEDES = {"behind": {"hold", "no_follow", "still", "no_approach"}}
_RELEASES = {"come": {"still", "hold", "no_approach", "no_follow"}, "follow": {"no_follow", "hold", "still"}, "all": set(LIFE)}

_OOC = re.compile(r"\(\([\s\S]*?\)\)|\[\[[\s\S]*?\]\]|\((?:ooc|OOC)[^)]*\)|~[^~\n]+~|`[^`\n]+`")


def _spoken(text):
    """What the user SAYS in a message: out-of-character asides, thoughts and *actions* are not instructions to the character."""
    t = re.sub(r"(?s)<think>.*?(?:</think>|$)", "", str(text or ""))
    t = _OOC.sub(" ", t).replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    t = re.sub(r"\*+[^*\n]+\*+", " ", t)
    return [s.strip().strip('"').strip() for s in re.split(r"(?<=[.!?\u2026])\s+|\n+", t) if s.strip().strip('"').strip()]


def _first(n):
    return str(n or "").split(" ")[0]


# ------------------------------------------------------------------ movement and touch in a reply
_CLOSER = re.compile(r"(?i)(?:\b(?:takes?|taking|took)\s+(?:a|an|one|two|another)\s+(?:\w+\s+)?(?:step|steps|stride|strides)\s+(?:closer|forward|toward\w*|nearer)\b"
                     r"|\b(?:steps?|stepping|stepped|moves?|moving|moved|walks?|walking|walked|draws?|drawing|drew|edges?|edging|edged|inch(?:es|ing|ed)|advances?|advancing|advanced|approach(?:es|ing|ed)|"
                     r"closes?|closing|closed|strides?|striding|strode|stalks?|stalking|stalked|crosses|crossing|crossed|gets?|getting|got|comes?|coming|came)\s+(?:in\s+)?(?:a\s+(?:step|little|bit)\s+)?(?:closer|nearer|forward|toward\w*)\b"
                     r"|\b(?:closes?|closing|closed)\s+(?:in|the\s+(?:distance|gap))\b|\bloom(?:s|ed|ing)\s+over\b|\bmoves?\s+in\s+(?:close|on)\b|\bcrowd(?:s|ed|ing)\s+(?:you|her|him|them)\b)")
_LEAVE = re.compile(r"(?i)(?:\b(?:follow(?:s|ed|ing)?|trail(?:s|ed|ing)?|tail(?:s|ed|ing)?|shadow(?:s|ed|ing)?|tag(?:s|ged|ging)?\s+along)\b(?!\s+(?:his|her|their)\s+(?:gaze|eyes|movements?))"
                     r"|\b(?:goes?|went|going|heads?|headed|heading|chas(?:es|ed|ing))\s+after\b|\b(?:falls?|fell|falling)\s+in\s+behind\b"
                     r"|\b(?:steps?|stepped|stepping|walks?|walked|walking|goes?|went|going|heads?|headed|heading|moves?|moved|moving|slips?|slipped|slipping|strides?|strode|striding|stalks?|stalked|"
                     r"hurr(?:y|ies|ied)|rush(?:es|ed)?|runs?|ran|running|leaves?|left|leaving|exits?|exited)\s+(?:out|outside|away|off|through|into|after)\b)")
_AHEAD = re.compile(r"(?i)\b(?:steps?|stepped|moves?|moved|walks?|walked|strides?|strode|pushes?|pushed|presses|goes?|went)\s+(?:in\s+front\s+of|ahead\s+of|past|to\s+the\s+front)\b|\btakes?\s+the\s+lead\b|\bstrides?\s+ahead\b|\bmoves?\s+ahead\b|\bpushes?\s+past\b")
_TOUCH = re.compile(r"(?i)\b(?:touch(?:es|ed|ing)?|grab(?:s|bed|bing)?|seiz(?:es|ed|ing)|grip(?:s|ped|ping)?|clasp(?:s|ed|ing)?|pull(?:s|ed|ing)?|push(?:es|ed|ing)?|shov(?:es|ed|ing)|clutch(?:es|ed|ing)?|"
                    r"(?:puts?|laid|lays?|rests?|placed?)\s+a\s+hand\s+(?:on|upon))\s+(?:on\s+|onto\s+|of\s+)?(?:(?:\w+\s+){0,2}?)(?:you|your|{u}|her|his|their)\b")
# "his eyes follow Crescent", "follows her gaze", "follows the sound": nobody left the spot
_NOT_BODY = re.compile(r"(?i)\b(?:eyes?|gaze|stare|glance|look|attention|head)\b[^.;]{0,25}\b(?:follow|trail|track)\w*|"
                       r"\bfollow\w*\s+(?:\w+(?:'s)?\s+){0,2}(?:gaze|eyes?|movements?|every\s+move|lead|example|words|argument|logic|train|directions?|instructions?|orders?|rules?|advice|scent|sound|voice|trail|footsteps)\b")
_MOVES = {"still": ("closer", "leave", "ahead"), "hold": ("closer", "leave"), "no_follow": ("leave", "closer"), "no_approach": ("closer",), "behind": ("ahead",), "no_touch": ("touch",)}
_WHAT = {"claim": "says they are following them", "closer": "moves closer", "leave": "goes after or away from them", "ahead": "moves ahead of them", "touch": "touches them"}

# Open defiance: the character says (or plainly shows) that it is NOT doing what it was told. A question or a complaint is not enough.
_DEFY = re.compile(r"(?i)(?:\bi\s+won'?t\b|\bi\s+will\s+not\b|\bi'?m\s+not\s+(?:going|staying|waiting|leaving|letting|doing|standing|about)\b|\bi\s+(?:refuse|can'?t\s+(?:stay|let|just|do\s+that|obey)|cannot)\b|\bnot\s+(?:happening|a\s+chance)\b|"
                   r"(?:^|[\"'.!?]\s*)no[,.!]|\bnope\b|\bi\s+don'?t\s+take\s+orders\b|\byou\s+(?:can'?t|cannot)\s+(?:tell|order|stop|make)\b|\bi'?m\s+(?:coming|going\s+with|following|staying\s+close)\b|\bi(?:'ll|\s+will)\s+(?:follow|come|go|move)\b|"
                   r"\btry\s+(?:and\s+)?stop\s+me\b|\bsomeone\s+has\s+to\b|\bno\s+choice\b|\bi\s+(?:have|need)\s+to\s+(?:follow|go|come|move|be\s+there|see|check|help|protect)\b|\bi\s+must\s+(?:follow|go|come|move|be\s+there|see|check|help|protect)\b|"
                   r"\btoo\s+dangerous\b|\b(?:isn'?t|not)\s+safe\b|\bcan'?t\s+let\s+you\b|\bwon'?t\s+let\s+you\b|\bi(?:'?m|\s+will|'ll)\b[^.!?\n]{0,30}\banyway\b|\bdespite\s+(?:your|what\s+you|being\s+told|the\s+order)|"
                   r"\bregardless\s+of\s+(?:what|your)\b|\bignor(?:es|ing|ed)\s+(?:the|your)\s+(?:order|instruction|command|request|warning)|\bdisregard\w*\s+(?:the|your)\b|\bdefie[sd]?\b|\bdefying\b|\brefus(?:es|ed|ing)\b|"
                   r"\bagainst\s+(?:your|the)\s+(?:wishes|instructions|orders)\b)")


def _narration(text):
    """The reply with spoken lines taken out: what the character DOES. -> sentences."""
    t = str(text or "").replace("\u201c", '"').replace("\u201d", '"')
    t = re.sub(r'"[^"\n]*"', " ", t)
    t = re.sub(r"[*_]+", "", t)
    return [s.strip() for s in re.split(r"(?<=[.!?\u2026])\s+|\n+", t) if len(s.strip()) > 3]


def _subject_is_char(s, m, char, user):
    """Is it the character who moves? 'Batman steps closer' yes; 'Batman watches Crescent step outside' no."""
    pre = s[:m.start()]
    cn = r"(?:" + re.escape(_first(char)) + r"|he|she|they|his|her|their)" if char else r"(?:he|she|they)"
    un = r"(?:" + "|".join(re.escape(x) for x in (_first(user), user) if x) + r"|you|your)" if user else r"(?:you|your)"
    last_c = max((x.end() for x in re.finditer(r"(?i)\b" + cn + r"\b", pre)), default=-1)
    last_u = max((x.end() for x in re.finditer(r"(?i)\b" + un + r"\b", pre)), default=-1)
    if last_c < 0 and last_u < 0:
        return True        # 'Taking a step closer, ...': nobody named before the verb, so it is the one whose message this is
    return last_c > last_u


def _claims_following(text, user):
    """Speech in which the character says it IS following the user ('Following you? That seems rather obvious.'). 'I'm not following you' is about understanding, not walking."""
    un = r"(?:you|" + (re.escape(_first(user)) + "|" if user else "") + r"her|him|them)"
    for m in re.finditer(r'"([^"\n]*)"', str(text or "").replace("\u201c", '"').replace("\u201d", '"')):
        for sent in re.split(r"(?<=[.!?\u2026])\s+", m.group(1)):
            hit = re.search(r"(?i)\bfollowing\s+" + un + r"\b", sent)
            if hit and not re.search(r"(?i)(?:\bnot|n't|\bnever|\bwhy\s+(?:am|are|is)\s+\w+)\s+(?:\w+\s+){0,2}$", sent[:hit.start()]):
                return sent.strip()
    return ""


def violations(text, dirs, char="", user=""):
    """[(directive, sentence, category)] of what the reply DOES against an instruction in force (and says it is doing: 'Following you?')."""
    out = []
    if not dirs:
        return out
    claim = _claims_following(text, user)
    if claim:
        d = next((x for x in dirs if x["kind"] in ("no_follow", "hold", "still")), None)
        if d:
            out.append((d, claim, "claim"))
    narr = _narration(text)
    for d in dirs:
        for cat in _MOVES.get(d["kind"], ()):
            rx = {"closer": _CLOSER, "leave": _LEAVE, "ahead": _AHEAD, "touch": re.compile(_TOUCH.pattern.replace("{u}", re.escape(_first(user) or "you")), re.I)}[cat]
            for s in narr:
                m = rx.search(_NOT_BODY.sub(lambda x_: " " * len(x_.group(0)), s) if cat == "leave" else s)
                if m and _subject_is_char(s, m, char, user):
                    out.append((d, s, cat))
                    break
            if out and out[-1][0] is d:
                break
    return out


def defiant(text):
    """Does the reply openly refuse? (said out loud or plainly shown; a bare question is not a refusal)"""
    t = str(text or "").replace("\u201c", '"').replace("\u201d", '"')
    plain = re.sub(r"[*_]+", "", t)
    return bool(_DEFY.search(plain))


# ------------------------------------------------------------------ the instructions in force
_LEAD = (r"^\W*(?:(?:please|just|now|okay|ok|hey|listen|look|wait|no|and|but|so|then|seriously|really|fine|alright|right|you|"
         r"i\s+(?:need|want|'d\s+like)\s+you\s+to|i\s+(?:just\s+)?(?:said|told\s+you(?:\s+to)?|asked\s+you(?:\s+to)?)|you\s+(?:need|have|must|should|will)\s+(?:to\s+)?|(?:can|could|would|will)\s+you(?:\s+please)?|{names})\b[\s,]*){{0,3}}")
_LEADS = {}


def _anchored(kind_rx, names):
    key = (kind_rx.pattern, tuple(names))
    if key not in _LEADS:
        nm = "|".join(re.escape(n) for n in names if n) or "(?!x)x"
        _LEADS[key] = re.compile(_LEAD.format(names=nm) + "(?:" + kind_rx.pattern.replace("(?i)", "", 1) + ")", re.I)
    return _LEADS[key]


def parse(sentence, names=()):
    """One sentence the user said -> the kinds of instruction it gives ([] for none). Only an IMPERATIVE addressed to the character counts:
    "Stay here." is an instruction, "I think I'll stay here for three weeks." is the user talking about themselves."""
    s = str(sentence or "").strip()
    if s.endswith("?") and not re.match(r"(?i)^\W*(?:will|can|could|would)\s+you\s+(?:please\s+)?(?:stay|wait|not)\b", s):
        return []
    return [k for k, rx in _PAT if _anchored(rx, names).match(s)]


def derive(full, user="", char="", cast=(), group=False):
    """Read the whole in-character chat. -> [directive] still in force, oldest first. Each: {kind, text, at}."""
    n = len(full or [])
    active, spent = [], []
    cn = _first(char).lower()
    others = {_first(c).lower() for c in cast if c and _first(c).lower() != cn}
    for idx, m in enumerate(full or []):
        if m.get("role") == "user":
            for s in _spoken(m.get("content")):
                low = s.lower()
                if group:
                    names_in = {w for w in re.findall(r"[a-z']+", low)}
                    if cn not in names_in and not re.search(r"(?i)\b(?:everyone|all of you|you\s+all)\b", s):
                        continue
                    if others & names_in and cn not in names_in:
                        continue
                if _RELEASE.search(s):
                    kinds = _RELEASES["all"] if re.search(r"(?i)never ?mind|forget|stand down|at ease|as you were|changed my mind|scratch that|relax|you (?:can|may)|feel free|safe now|okay now", s) else (_RELEASES["follow"] if re.search(r"(?i)follow me", s) else _RELEASES["come"])
                    for d in active:
                        if d["kind"] in kinds:
                            d["off"] = True
                for k in parse(s, (cn, _first(user).lower())):
                    for d in active:
                        if d["kind"] == k or d["kind"] in _SUPERSEDES.get(k, ()):
                            d["off"] = True
                    active.append({"kind": k, "text": re.sub(r"\s+", " ", s).strip(" .!")[:80], "at": idx, "off": False, "defied": False})
        elif m.get("role") == "assistant":
            live = [d for d in active if not d["off"] and not d["defied"] and idx - d["at"] <= LIFE[d["kind"]]]
            if live:
                vs = violations(m.get("content"), live, char, user)
                if vs and defiant(m.get("content")):
                    for d, _s, _c in vs:
                        d["defied"] = True       # openly refused: the story has moved on from this instruction until the user says it again
    return [d for d in active if not d["off"] and not d["defied"] and n - d["at"] <= LIFE[d["kind"]]][-3:]


# ------------------------------------------------------------------ the check
def check(text, dirs, ctx=None):
    """-> [(rule, note, sentence)]: the reply does the opposite of an instruction in force, and does not openly refuse."""
    ctx = ctx or {}
    char, user = ctx.get("char") or CH, ctx.get("user") or US
    if not dirs or not str(text or "").strip():
        return []
    vs = violations(text, dirs, char, user)
    if not vs or defiant(text):
        return []
    d, s, cat = vs[0]
    return [("directive_override",
             f"{user} told {char}: \"{d['text']}\". {char} did the opposite without saying so ({_WHAT[cat]}: \"{s[:90]}\"). {char} may argue, ask why or refuse, but a refusal has to be said out loud "
             f"(\"No. I am not staying here.\"), never done quietly. Otherwise keep to it: {char} holds their ground and reacts in words, a look or a held position.", s)]


def repair(text, issues):
    """Cut the sentences that do the forbidden thing, when enough of the reply is left."""
    from . import validate
    bad = [s for r, _n, s in issues if r in HARD and s]
    if not bad:
        return text
    key = {re.sub(r"\W+", " ", b).strip().lower() for b in bad}

    def gone(kind, sent):
        plain = re.sub(r'"[^"\n]*"', " ", sent)
        return any(re.sub(r"\W+", " ", plain).strip().lower() in k or k in re.sub(r"\W+", " ", plain).strip().lower() for k in key if k)
    new, n = validate._cut(text, gone)
    return new if n and validate._words(new) >= 4 else text


def still(text, dirs, char="", user=""):
    return bool(violations(text, dirs, char, user)) and not defiant(text)


# ------------------------------------------------------------------ the prompt
def block(dirs, user="", char=""):
    """The instructions still in force, as one short passage."""
    if not dirs:
        return ""
    q = " ".join(f"\"{d['text']}\"" for d in dirs[-2:])
    return (f"[Instructions {US} gave {CH} that are still in force: {q}. {CH} keeps to them, or refuses OPENLY, out loud, with a clear \"no\" and a reason, before doing otherwise. "
            f"{CH} never quietly does the opposite and never acts as if it was not said. Arguing, asking why or complaining while keeping to it is fine.]")


def tail(dirs, user="", char=""):
    """One sentence for the very end of the prompt."""
    if not dirs:
        return ""
    d = dirs[-1]
    return f"{US} told {CH}: \"{d['text']}\". {CH} keeps to it, or says out loud that {CH} refuses; {CH} does not silently do the opposite."
