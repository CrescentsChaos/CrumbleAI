"""What did the user just do? The interpretation layer.

Until now the user's message reached the model as one raw string. A line of speech, a *physical action*, a private thought, a
parenthetical note to the author and a description of the weather all looked the same, and every subsystem (dice, mood, director,
identity) re-read that string on its own, so an `(ooc: ...)` aside or a thought such as `*I could kiss her*` could roll dice, move the
mood or be answered by the character.

This module reads the message once, before anyone answers it, and every later stage works from the same result:

    read()          message + context -> {kind, segments, events, addressed, tone, thread, ...}
    public_text()   the message without out-of-character asides and private thoughts (what the scene can actually hear and see)
    block()         the prompt block that tells the model what happened, as events, and what to do with each
    notes()         inline out-of-character asides turned into author's notes (the same mechanism the OOC channel uses)

Rules the code keeps (the tests check them):
  * nothing is invented: every word of every extracted segment comes from the message; intent is only named when a word says so
  * speech is speech, an action is an event the character must react to, a thought is private, scene detail is established fact,
    out-of-character text is never heard, and something the user writes FOR the character is an attempt, not a fact
  * unclear or very short messages are read through the context (what the character just said, asked or did), never answered with
    "what do you mean?"

Pure text work: no model call, no state. Heuristics are deliberately conservative and documented where they are not obvious.
"""
import re

from ..recall import lexicon as lx

# ---------------------------------------------------------------- tokens
_TOKEN = re.compile(r"""
    (?P<ooc>\(\([\s\S]*?\)\)|\[\[[\s\S]*?\]\]|[\[(\{]\s*ooc\b[^\])}]*[\])}])
  | (?P<ooc_line>(?:(?<=\s)|^)(?://|ooc\s*[:\-])[^\n]*)
  | (?P<thought>~[^~\n]+~|`[^`\n]+`)
  | (?P<dlg>"[^"\n]*"|\u201c[^\u201d\n]*\u201d)
  | (?P<act>\*\*[^*\n]+\*\*|\*[^*\n]+\*|(?<![\w])_[^_\n]+_(?!\w))
  | (?P<par>\([^()\n]*\))
""", re.X | re.I)
_SENT = re.compile(r"(?<=[.!?\u2026])\s+|\n+")
_WORDS = re.compile(r"[a-z][a-z']*", re.I)

# ---------------------------------------------------------------- vocabulary
# Base forms of outward, physical verbs. A bare sentence that starts "I <verb>" or "<verb>s ..." is an action; "I think / I love / I am" is speech.
ACTION_VERBS = set("""walk go come run jog dash hurry step stride stroll wander approach enter leave exit follow sit stand rise kneel crouch lean sink slump
grab take seize snatch pull yank push shove drag carry lift raise lower drop throw toss hurl catch hand give offer pass bring set place put lay slide
open close shut slam lock unlock knock bang pound tap touch poke pat stroke caress rub squeeze hold clasp grip hug embrace kiss peck nuzzle cuddle
hit punch slap kick strike smack stab shoot cut slash swing tackle pin restrain cuff bind gag tickle bite lick sniff
look glance gaze stare glare peek peer watch turn nod shake shrug wave point gesture smile grin smirk frown scowl wink blink sigh laugh chuckle giggle
cry sob weep blush flinch shiver tremble freeze stiffen relax tense swallow breathe gasp exhale whisper mutter shout yell scream call sing hum
pick reach stretch tuck straighten adjust fix pour drink eat sip pack unpack write read draw paint cook clean wipe wash dry dress undress
climb jump leap duck dodge slip trip fall crawl swim dive roll spin kneel bow curtsy salute tip toss flip spread fold cross uncross
smile pause wait hesitate lunge retreat back withdraw approach block cover shield guard lift drape wrap tie untie""".split())
_ACT_STEMS = {lx.stem(v) for v in ACTION_VERBS}
_ADV = re.compile(r"^[a-z]+ly$", re.I)

# a physical effect on someone or something: the character cannot honestly let these pass unnoticed
IMPACT = {lx.stem(v) for v in """hit punch slap kick strike smack stab shoot slash tackle pin shove push grab seize snatch pull yank drag kiss hug embrace
touch stroke caress pat tap poke squeeze hold clasp grip hand give offer pass throw toss hurl slam bite lick tickle restrain cuff lift carry
nuzzle cuddle peck wrap drape feed""".split()}

_MENTAL = re.compile(
    r"^\W*(?:(?:thinks?|thought|wonders?|wondered|thinking|wondering)\b|(?:silently|inwardly|mentally|privately|to myself|in my head)\b"
    r"|i\s+(?:can'?t\s+(?:help|believe|stop)\b|(?:just\s+|really\s+|do\s+)?(?:wonder|hope|wish|think|thought|guess|suppose|worry|worried|fear|hate|pray)\b|should(?:n'?t)?\b|must\b|(?:could|might|would|may|want to|wanna|need to|'d (?:like|love) to|can'?t wait)\b)"
    r"|what if\b|please,?\s+(?:let|don'?t)\b|oh,?\s+god\b)", re.I)
_OOC_CUE = re.compile(
    r"\b(?:ooc|out of character|roleplay|rp\b|the (?:character|story|plot|scene|setting|roleplay)|(?:can|could|would) you (?:please |maybe |just )?(?:make|have|let|write|add|"
    r"introduce|try|keep|slow|speed|skip|move|change|describe|stop)|(?:please|pls) (?:make|have|let|write|add|keep|slow|skip|stop)|(?:make|have) (?:her|him|them|it|the)\b|"
    r"i want (?:you|her|him|them|it) to|time[- ]?skip|skip (?:to|ahead)|brb|gtg|afk|lol|lmao|btw|imo|fyi|sorry,? (?:i|my)|my bad|"
    r"you (?:should|could) (?:have|make|write|add)|from now on|in the next (?:reply|message))\b", re.I)
_ENV_OPEN = re.compile(
    r"^\W*(?:the|a|an|some|somewhere|suddenly|outside|inside|distant|rain|wind|thunder|lightning|snow|night|dusk|dawn|morning|evening|sun|moon|clouds?|fog|mist|"
    r"silence|darkness|light|shadows?|water|waves?|smoke|fire|flames?|music|laughter|everything|nothing|time|hours?|minutes?|later|meanwhile|then|it)\b", re.I)
_PLACE_N = (r"(?:warehouse|factory|hangar|bunker|room|house|building|apartment|cabin|church|temple|shop|store|kitchen|office|lab|laboratory|garage|basement|cellar|attic|hall|hallway|corridor|"
            r"elevator|bar|club|restaurant|cafe|library|school|hospital|mansion|manor|castle|cell|prison|station|mall|tunnel|sewer|vault|cottage|hut|tent|barn|shed|studio|theatre|theater|"
            r"museum|gym|classroom|bedroom|bathroom|lounge|lobby|street|alley|alleyway|forest|woods|park|field|beach|road|rooftop|roof|yard|garden|desert|mountain|cliff|dock|pier|bridge|"
            r"plaza|square|courtyard|lot|meadow|jungle|swamp|harbor|harbour|highway|city|town|village)")
# A plain statement that SETS the scene ("We're inside an abandoned warehouse." / "There's one entrance and a red motorcycle outside.") is the user building the world, not the
# user's character talking: the character must take it as fact, not answer it like a remark.
_SCENE_DECL = re.compile(
    r"^\W*(?:(?:we|i|you)(?:'re|'m| are| am)\s+(?:now\s+|both\s+|all\s+|still\s+)?(?:inside|outside|in|at|on|under|near|beside|behind|within)\s+(?:an?|the|this|that|our|my|his|her)\s+(?:[a-z'-]+\s+){0,3}?"
    + _PLACE_N + r"\b|there(?:'s| is| are| was| were)\s+(?:an?|the|one|two|three|four|five|some|only|just|no|\d+)\s+"
    r"(?!(?:[a-z'-]+\s+)?(?:thing|chance|way|problem|reason|point|need|doubt|time|hope|difference|question|issue|something|someone)\b)\w)", re.I)


def _is_scene_decl(s):
    s = (s or "").strip()
    return bool(_SCENE_DECL.match(s)) and not s.endswith("?")


_FIRST = re.compile(r"\b(?:i|i'm|i've|i'll|i'd|me|my|mine|myself|we|we're|our|us)\b", re.I)
_REQ = re.compile(r"^\W*(?:please\b|(?:can|could|would|will) you\b|let'?s\b|you (?:should|need to|have to|must)\b|"
                  r"(?:give|tell|show|come|go|take|sit|stand|stop|wait|look|listen|follow|help|let|bring|hand|get|pass|open|close|leave|stay|say|answer|speak|move|run|hurry|forget|don'?t|do not|"
                  r"explain|answer|promise|swear|trust|believe|remember|kiss|hug|hold)\b)", re.I)
_WH = re.compile(r"^\W*(?:what|why|how|where|when|who|whom|whose|which)\b|^\W*(?:do|does|did|is|are|was|were|will|would|can|could|should|shall|have|has|had|am|may|might)\s+(?:you|u|we|they|he|she|it|i|that|this|there|the|your|my|any|anyone|someone)\b", re.I)

_RX_COR = re.compile(r"\b(?:out of character|(?:is|are|was|were)(?:n'?t| not) (?:acting|behaving|supposed|in character|like (?:her|him|them|themselves|herself|himself))|would(?:n'?t| never| not)|"
                     r"should(?:n'?t| not) (?:be|act|say|do|react|talk|speak|behave|sound|have)|supposed to be|too (?:nice|polite|agreeable|forgiving|soft|aggressive|passive|clingy|formal|casual|emotional|cold|friendly|talkative|quiet|submissive|dramatic|clever|perfect)|"
                     r"stop (?:making|having|letting|being|acting|talking|writing)|doesn'?t (?:sound|act|talk|behave|react|do that|say that)|acting (?:wrong|off|weird|strange)|(?:her|his|their) personality)\b", re.I)
_RX_SET = re.compile(r"\b(?:(?:change|switch|move|shift|set|swap)\b[^.?!]{0,40}\b(?:scene|setting|location|place|scenario|story)\b|(?:let'?s|can we|could we|we should|i want to|how about we) "
                     r"(?:move|go|jump|skip|cut|time[- ]?skip|fast[- ]?forward|switch|head)\b|scene (?:change|is now|takes place)|(?:the (?:scene|setting|story) (?:is|takes place|moves)|"
                     r"time[- ]?skip|next (?:morning|day|week|month|year)|later that|set in|set it in)\b|new (?:scene|setting|location)|setting:)", re.I)
_RX_DIR = re.compile(r"\b(?:from now on|going forward|in the next (?:reply|message|scene|few)|next,? (?:have|make|let|i want|can|let's)|i want (?:you|her|him|them|it|the|there)|"
                     r"(?:have|let|make|get) (?:her|him|them|someone|something|a|an|the|it) |introduce|add (?:a|an|some)|bring in|include|slow(?:er)? (?:down|pacing)|speed (?:up|things)|pacing|"
                     r"don'?t (?:rush|resolve|end|skip)|(?:more|less) (?:description|detail|dialogue|action|narration|tension|conflict|humou?r|banter)|shorter|longer|focus on)\b", re.I)
_CORR_START = re.compile(r"^\W*(?:(?:no+|nope|nah|wait|hold on|sorry|my bad|oops|actually|um|uh)\W+(?:i\s+(?:meant|mean|said|didn'?t|did not|never|wasn'?t|was not)\b|that'?s not\b|that is not\b|not (?:like that|what i)\b|"
                         r"you\W*(?:'ve|have)?\s*(?:misunderstood|misread|got)\b|no\b|wait\b|sorry\b|actually\b)|i meant\b|i mean\b|what i meant\b|that'?s not (?:what|how|right)\b|that is not\b|not (?:like that|what i)\b|"
                         r"you(?:'ve| have)? (?:misunderstood|misread|got (?:it|that|me) wrong)|you misunderstood\b|i (?:didn'?t|did not|never|wasn'?t|was not) (?:say|do|mean|ask|touch|hit|tell)\b|i said\b|"
                         r"let me (?:rephrase|correct)\b|scratch that\b|correction\b|my bad\b|oops\b)", re.I)
_CORR_SELF = re.compile(r"^\W*(?:sorry\b|my bad\b|oops\b|i meant\b|i mean\b|what i meant\b|scratch that\b|let me (?:rephrase|correct)\b|correction\b)", re.I)
_CUT = re.compile(r"^\W*(?:\u2014|--|\.{2,}\s*(?=[a-z])|\u2026\s*(?=[a-z])|\*?\s*(?:cuts|interrupts|talks over|puts a (?:finger|hand)|raises a hand|holds up a hand|covers (?:her|his|their) mouth)\b)", re.I)
_CUTWORD = re.compile(r"^\W*(?:wait|stop|hold on|shh+|hush|enough)\b", re.I)
_ELLIPTICAL = re.compile(r"^\W*(?:\.{2,}|\u2026|\?+|!+|ok(?:ay)?|k+|hm+|hmm+|mm+|uh+|um+|yeah|yep|yes|no|nope|nah|sure|fine|right|so|and|and\?|well|why|why\?|really\??|oh|ah|huh\??|what\??|sorry|thanks|thank you|lol|haha+|same|true|maybe|i see|go on|continue|then\??)\W*$", re.I)
_DEICTIC = re.compile(r"\b(?:that|this|it|those|these|them|one|ones|there|here|him|her|same|other)\b", re.I)
_UNFINISHED = re.compile(r"(?:\u2014|--|-|\.{3}|\u2026)[\s\"'\u201d*)]*$")

# visible emotion in behaviour: only a listed word can produce a signal, so nothing is read in that is not on the page
_EMOTE = [(re.compile(r"\b(?:cr(?:y|ies|ied|ying)|sobs?|sobbing|tears?|weeps?|weeping)\b", re.I), "distress"),
          (re.compile(r"\b(?:trembl\w*|shak(?:es|ing)|shiver\w*|flinch\w*|cower\w*)\b", re.I), "fear or nerves"),
          (re.compile(r"\b(?:smil\w*|grin\w*|laugh\w*|giggl\w*|beam\w*|chuckl\w*)\b", re.I), "warmth or amusement"),
          (re.compile(r"\b(?:glar\w*|scowl\w*|clench\w*|snarl\w*|growl\w*|seeth\w*)\b", re.I), "anger"),
          (re.compile(r"\b(?:blush\w*|fidget\w*|stammer\w*|stutter\w*)\b", re.I), "embarrassment"),
          (re.compile(r"\b(?:sigh\w*|slump\w*|droop\w*|hunch\w*)\b", re.I), "weariness or sadness")]


def _tokens(t):
    return [w.lower() for w in _WORDS.findall(t or "")]


def _names(*groups):
    out = []
    for g in groups:
        for n in ([g] if isinstance(g, str) else (g or [])):
            n = (n or "").strip()
            if n and n.lower() not in ("character", "user", "you"):
                out += [n] + ([n.split()[0]] if len(n.split()) > 1 else [])
    return sorted({n for n in out if len(n) > 1}, key=lambda s: (-len(s), s.lower()))


def _name_rx(names):
    return re.compile(r"(?<![\w'])(?:" + "|".join(re.escape(n) for n in names) + r")(?![\w])", re.I) if names else None


def _is_action_start(s, unames):
    """Does a bare sentence read as something the user DOES (rather than says)?"""
    toks = _tokens(s)
    if not toks:
        return False
    i = 0
    if toks[0] in ("i", "we"):
        i = 1
    elif unames and any(toks[0] == u.split()[0].lower() for u in unames):
        i = 1
    elif toks[0] == "my":
        return len(toks) >= 3 and not _MENTAL.match(s)
    while i < len(toks) - 1 and _ADV.match(toks[i]):
        i += 1
    if i >= len(toks) or lx.stem(toks[i]) not in _ACT_STEMS:
        return False
    if i == 0 or all(_ADV.match(t) for t in toks[:i]):      # no subject: "Wait." / "Look at me" are spoken commands, "waits" / "looked" are narration
        return toks[i] not in ACTION_VERBS and len(toks) > 1
    return True


def _is_question(s):
    s = s.strip()
    return s.endswith("?") or bool(_WH.match(s))


def _terms(text, skip):
    return [t for t in lx.terms(text) if t not in skip]


# ---------------------------------------------------------------- the reader
def _pieces(text, mode):
    """Cut the message into ordered (kind, inner, start, end) pieces. Kinds: ooc, thought, dlg, act, par, bare."""
    out, pos = [], 0
    for m in _TOKEN.finditer(text):
        if m.start() > pos:
            out.append(("bare", text[pos:m.start()], pos, m.start()))
        k = m.lastgroup
        inner = m.group(0)
        if k == "ooc":
            inner = re.sub(r"^(?:\(\(|\[\[|[\[(\{])\s*(?:ooc\s*[:\-]?)?\s*|\s*(?:\)\)|\]\]|[\])}])$", "", inner, flags=re.I)
        elif k == "ooc_line":
            inner = re.sub(r"^(?://|ooc\s*[:\-])\s*", "", inner, flags=re.I)
        elif k == "thought":
            inner = inner[1:-1]
        elif k == "dlg":
            inner = inner[1:-1]
        elif k == "act":
            inner = inner.strip("*_ ")
        elif k == "par":
            inner = inner[1:-1]
        out.append((k, inner.strip(), m.start(), m.end()))
        pos = m.end()
    if pos < len(text):
        out.append(("bare", text[pos:], pos, len(text)))
    # a quote inside an *action* is speech; an *action* inside a quote is an action
    split = []
    for k, inner, a, b in out:
        if k == "act" and re.search(r"[\"\u201c]", inner):
            quotes = list(re.finditer(r"\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d", inner))
            rest = re.sub(r"\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d", " ", inner)
            if re.search(r"\w", rest):
                split.append(("act", re.sub(r"\s+", " ", rest).strip(" ,.;"), a, b))
            split += [("dlg", q.group(0)[1:-1].strip(), a, b) for q in quotes]
        elif k == "dlg" and "*" in inner:
            for part in re.split(r"(\*[^*\n]+\*)", inner):
                if part.startswith("*") and part.endswith("*") and len(part) > 2:
                    split.append(("act", part.strip("* "), a, b))
                elif re.search(r"\w", part):
                    split.append(("dlg", part.strip(), a, b))
        else:
            split.append((k, inner, a, b))
    return [p for p in split if p[1].strip() or p[0] == "bare"]


def _who(s, names_char, names_user, names_other):
    """The subject of a narration sentence: user | char | <other name> | world."""
    toks = _tokens(s)
    head = " ".join(toks[:3])
    if not toks:
        return "world"
    first = s.strip().split()[0].strip(",.;:") if s.strip() else ""
    if _FIRST.match(first) or any(first.lower() == u.split()[0].lower() for u in names_user):
        return "user"
    if any(first.lower() == n.split()[0].lower() for n in names_char):
        return "char"
    for o in names_other:
        if first.lower() == o.split()[0].lower():
            return o
    if toks[0] in ("she", "he", "they"):
        return "char3"
    if toks[0] == "my":
        return "user"
    if _ENV_OPEN.match(s) and not _FIRST.search(" ".join(toks[:5])):
        return "world"
    return "user"


def read(text, *, user="User", char="Character", cast=(), last_reply="", prior_users=(), mode="story", group=False, hist_len=0):
    """Read the user's latest message. `user` may be one name or several; `cast` is everyone else who is in the scene; `last_reply` is what
    the character last said or did; `prior_users` are the user's earlier messages (oldest first)."""
    raw = (text or "").replace("\r", "")
    unames = _names(user)
    cnames = _names(char)
    others = [n for n in _names(cast) if n.lower() not in {c.lower() for c in cnames} and n.lower() not in {u.lower() for u in unames}]
    skip = {lx.stem(w) for w in [*cnames, *others, *unames, *(w for n in [*cnames, *others, *unames] for w in n.split())] if w} | {"she", "her", "him", "his", "they", "them", "you", "your"}
    crx, orx = _name_rx(cnames), _name_rx(others)
    pieces = _pieces(raw, mode)
    marked = any(k in ("dlg", "act", "par", "thought") for k, *_ in pieces)
    has_q = any(k == "dlg" for k, *_ in pieces)
    has_a = any(k == "act" for k, *_ in pieces)
    segs = []

    def add(t, text_, a, b, **kw):
        text_ = re.sub(r"\s+", " ", text_ or "").strip()
        if text_ and re.search(r"\w", text_):
            segs.append(dict(type=t, text=text_, start=a, end=b, **kw))

    def narr(s, a, b, default="action", parens=False):
        """An action-like piece: user action | environment | thought | puppet (writes the character's behaviour) | other-character puppet."""
        s = s.strip()
        if _MENTAL.match(s):
            return add("thought", s, a, b)
        if _is_scene_decl(s):
            return add("environment", s, a, b)
        who = _who(s, cnames, unames, others)
        verbs = [lx.stem(t) for t in _tokens(s)[:8] if lx.stem(t) in _ACT_STEMS]
        if who == "char" or (who == "char3" and verbs and not group):
            return add("puppet", s, a, b, whom=char, verbs=verbs)
        if who in others:
            return add("puppet", s, a, b, whom=who, verbs=verbs)
        if who == "world":
            return add("environment", s, a, b)
        if who == "char3":
            return add("environment", s, a, b)
        add("action", s, a, b, verbs=verbs)

    for k, inner, a, b in pieces:
        if k in ("ooc", "ooc_line"):
            add("ooc", inner, a, b)
        elif k == "thought":
            add("thought", inner, a, b)
        elif k == "dlg":
            add("dialogue", inner, a, b)
        elif k == "act":
            narr(inner, a, b)
        elif k == "par":
            if _OOC_CUE.search(inner):
                add("ooc", inner, a, b)
            elif _MENTAL.match(inner):
                add("thought", inner, a, b)
            else:
                narr(inner, a, b)
        else:   # bare text between the marked spans
            for sent in _SENT.split(inner):
                sent = sent.strip()
                if not re.search(r"\w", sent):
                    continue
                if mode in ("text", "call"):
                    add("dialogue", sent, a, b)
                elif has_q and not has_a:             # novel style: "speech" plus bare narration
                    narr(sent, a, b)
                elif has_a and not has_q:             # *action* then plain speech
                    narr(sent, a, b) if _is_scene_decl(sent) else add("dialogue", sent, a, b)
                elif has_a and has_q:
                    narr(sent, a, b) if (_is_action_start(sent, unames) or _ENV_OPEN.match(sent) or _is_scene_decl(sent)) else add("dialogue", sent, a, b)
                else:                                  # plain chat: decide sentence by sentence
                    if _is_action_start(sent, unames) or _is_scene_decl(sent):
                        narr(sent, a, b)
                    elif _ENV_OPEN.match(sent) and not _FIRST.search(sent) and not sent.endswith("?") and len(sent.split()) >= 4 and not re.match(r"(?i)^(?:the|a|an|it)\s+(?:is|was|'s)\b", sent):
                        narr(sent, a, b)
                    else:
                        add("dialogue", sent, a, b)
    # questions and requests live inside dialogue
    for s in list(segs):
        if s["type"] != "dialogue":
            continue
        sents = [x.strip() for x in _SENT.split(s["text"]) if x.strip()]
        s["questions"] = [x for x in sents if _is_question(x)]
        s["requests"] = [x for x in sents if not _is_question(x) and _REQ.match(x)]
    public = [s for s in segs if s["type"] not in ("ooc", "thought")]
    # who is it aimed at
    addressed = []
    for s in segs:
        if s["type"] in ("ooc", "thought"):
            continue
        for rx, name in ((crx, char), (orx, None)):
            if rx:
                for m in rx.finditer(s["text"]):
                    n = next((x for x in [*cnames, *others] if x.lower() == m.group(0).lower()), m.group(0))
                    full = next((x for x in [char, *cast] if x and x.split()[0].lower() == n.split()[0].lower()), n)
                    if full not in addressed:
                        addressed.append(full)
    for m in re.finditer(r"@([\w'-]+)", raw):
        full = next((x for x in [char, *cast] if x and x.split()[0].lower() == m.group(1).lower()), None)
        if full and full not in addressed:
            addressed.append(full)
    if not group and char and char not in addressed and public:
        addressed.insert(0, char)         # a one-to-one chat: whatever is said or done is aimed at the only other person
    if group and not addressed and any(s["type"] == "dialogue" and re.search(r"\byou\b|\b(?:everyone|everybody|all of you|guys)\b", s["text"], re.I) for s in public):
        addressed = []                    # "you" with nobody named in a group: the room
    for s in segs:
        if s["type"] in ("action", "dialogue", "environment", "puppet"):
            s["terms"] = _terms(s["text"], skip)
            s["target"] = [n for n in [char, *cast] if n and re.search(r"(?<![\w'])" + re.escape(n.split()[0]) + r"(?![\w'])", s["text"], re.I)] or ([char] if (not group and (s["type"] == "action" and re.search(r"\b(?:her|him|them|you|your)\b", s["text"], re.I) or s["type"] == "dialogue")) else [])
            s["impact"] = bool(s["type"] == "action" and s["target"] and any(v in IMPACT for v in s.get("verbs", [])))      # aimed at someone: pushing a door is not
    # the shape of the message
    types = {s["type"] for s in segs}
    pub_types = {("action" if t == "puppet" else t) for t in types} & {"dialogue", "action", "environment"}
    qs = [q for s in segs if s["type"] == "dialogue" for q in s.get("questions", [])]
    reqs = [q for s in segs if s["type"] == "dialogue" for q in s.get("requests", [])]
    only_q = bool(qs) and all(not any(re.search(r"\w", x) and not _is_question(x) for x in _SENT.split(s["text"]) if x.strip()) for s in segs if s["type"] == "dialogue")
    pt = public_text_of(raw, segs)
    corr = None
    mc = _CORR_START.match(raw.strip()) if not (has_a and not re.match(r"^\W*(?:no|wait|sorry|actually)\b", raw.strip(), re.I)) else None
    if mc and (len(raw.split()) <= 40):
        selfc = bool(_CORR_SELF.match(raw.strip())) or not last_reply
        corr = {"of": "own" if selfc else "reading", "text": raw.strip()[:160]}
    kind = "dialogue"
    ntok = len(_tokens(pt))
    if segs and all(s["type"] == "ooc" for s in segs):
        kind = "ooc"
    elif segs and not public:
        kind = "thought"
    elif not segs or (ntok <= 3 and "action" not in pub_types and (_ELLIPTICAL.match(re.sub(r"\s+", " ", pt).strip() or raw.strip()) or (_DEICTIC.search(pt) and last_reply))):
        kind = "ambiguous"
    elif len(pub_types) >= 2:
        kind = "mixed"
    elif pub_types == {"action"}:
        kind = "action"
    elif pub_types == {"environment"}:
        kind = "environment"
    elif only_q:
        kind = "question"
    if corr and kind in ("dialogue", "question", "ambiguous", "mixed", "action"):
        kind = "correction"
    # context: what the character just said/did, and whether it was cut off
    thread = _thread(last_reply, mode)
    cut = bool(_CUT.match(raw.strip()) or (_CUTWORD.match(pt) and thread.get("unfinished") is not None) or re.search(r"\b(?:cuts? (?:her|him|them) off|interrupts?)\b", " ".join(s["text"] for s in segs if s["type"] == "action"), re.I))
    interrupt = {"cut_off": True, "unfinished": thread.get("said", "")[-140:]} if (cut and (thread.get("said") or thread.get("action"))) else None
    if thread.get("unfinished") and not interrupt and last_reply:
        interrupt = {"cut_off": False, "unfinished": thread["said"][-140:]}       # the character trailed off; the user answered anyway
    # does the user repeat something they already did or said?
    repeat = None
    cur = {"action": [(frozenset(x.get("terms", []) + x.get("verbs", [])), x["text"]) for x in segs if x["type"] == "action"],
           "line": [(frozenset(lx.terms(x["text"])), x["text"]) for x in segs if x["type"] == "dialogue"]}
    hits = []
    for back, pu in enumerate(reversed(list(prior_users)[-4:]), 1):
        pi = read(pu, user=user, char=char, cast=cast, mode=mode, group=group)
        past = {"action": [(frozenset(x.get("terms", []) + x.get("verbs", [])), x["text"]) for x in pi["segments"] if x["type"] == "action"],
                "line": [(frozenset(lx.terms(x["text"])), x["text"]) for x in pi["segments"] if x["type"] == "dialogue"]}
        for what in ("action", "line"):
            for ks, kt in cur[what]:
                for ps, ptx in past[what]:
                    if ks and ps and len(ks & ps) / min(len(ks), len(ps)) >= .75 and (len(ks) >= 2 or what == "action"):
                        hits.append({"what": what, "text": kt[:140], "earlier": ptx[:140], "turns_ago": back})
    if hits:
        repeat = dict(hits[0], times=len({h["turns_ago"] for h in hits}))
    emo = []
    for s in public:
        if s["type"] == "action":
            for rx, sig in _EMOTE:
                m = rx.search(s["text"])
                if m and sig not in [e["signal"] for e in emo]:
                    emo.append({"cue": m.group(0), "signal": sig})
    tone = []
    try:
        from ..personality import stimulus
        t = stimulus.tone(pt)
        tone = [k for k in ("hostile", "kind", "praise", "vulnerable", "challenge", "apology", "flirt", "dismissive") if t.get(k, 0) >= .5]
    except Exception:
        pass
    ooc_txt = [s["text"] for s in segs if s["type"] == "ooc"]
    return {"kind": kind, "segments": segs, "text": raw, "ic_text": pt, "addressed": addressed,
            "has": {t: any((s["type"] == t) for s in segs) for t in ("dialogue", "action", "environment", "puppet", "thought", "ooc")},
            "questions": qs, "requests": reqs, "tone": tone, "emotion": emo, "ooc": ooc_txt, "ooc_kind": ooc_kind(" ".join(ooc_txt)) if ooc_txt else None,
            "thoughts": [s["text"] for s in segs if s["type"] == "thought"], "correction": corr, "interrupt": interrupt, "repeat": repeat, "thread": thread,
            "short": ntok <= 3, "ambiguous": kind == "ambiguous", "names": {"user": unames, "char": cnames, "cast": others}, "group": bool(group), "mode": mode}


def public_text_of(raw, segs):
    """The message with the out-of-character asides and private thoughts cut out (positions come from the pieces)."""
    cut = [(s["start"], s["end"]) for s in segs if s["type"] in ("ooc", "thought")]
    if not cut:
        return raw.strip()
    out, pos = [], 0
    for a, b in sorted(cut):
        if a >= pos:
            out.append(raw[pos:a])
            pos = b
    out.append(raw[pos:])
    return re.sub(r"[ \t]{2,}", " ", re.sub(r"[ \t]+\n", "\n", "".join(out))).strip()


def public_text(text, user="User", char="Character", cast=(), mode="story"):
    """What the scene can hear and see. Used by every subsystem that reads the user's words (dice, mood, director, personality)."""
    if not text or not re.search(r"[(\[{~`/]|ooc|\*|_", text, re.I):
        return (text or "").strip()
    try:
        return read(text, user=user, char=char, cast=cast, mode=mode)["ic_text"]
    except Exception:
        return text.strip()


def ooc_kind(t):
    """The same reading as the page's Auto mode: correction > setting > direction > plain discussion."""
    q = bool(re.search(r"\?\s*$", t))
    ask = bool(re.match(r"(?i)^(?:can|could|would|will|please)\b", t))
    if _RX_COR.search(t) or re.search(r"(?i)\b(?:keep|make) (?:her|him|them|it) (?:a bit |much |way |even |a little )?(?:more|less) \w+", t):
        return "correct"
    if _RX_SET.search(t):
        return "setting"
    if _RX_DIR.search(t) and (not q or ask):
        return "direct"
    return "discuss"


def notes(itp):
    """Inline out-of-character asides in an in-character message -> author's notes for this reply (discussion changes nothing)."""
    out = []
    for t in itp.get("ooc") or []:
        k = ooc_kind(t)
        if k != "discuss":
            out.append({"kind": k, "text": t[:600], "who": []})
    return out


def _thread(last_reply, mode):
    """What the character last said, asked and did: the moment the user's message is a reply to."""
    t = re.sub(r"<think>.*?(?:</think>|$)", "", last_reply or "", flags=re.S).strip()
    if not t:
        return {}
    said, acts = [], []
    for k, inner, a, b in _pieces(t, mode):
        if k == "dlg":
            said.append(inner)
        elif k in ("act", "par"):
            acts.append(inner)
        elif k == "bare" and mode in ("text", "call"):
            said.append(inner.strip())
        elif k == "bare" and not re.search(r"[*\"\u201c]", t):
            said.append(inner.strip())
    sp = " ".join(x for x in said if x)
    sents = [x for x in _SENT.split(sp) if x.strip()]
    asked = next((x.strip() for x in reversed(sents) if _is_question(x)), "")
    tail = re.sub(r"[*\"\u201c\u201d]", "", t).rstrip()
    return {"said": sp, "action": acts[-1] if acts else "", "asked": asked, "last_line": sents[-1].strip() if sents else "",
            "unfinished": bool(_UNFINISHED.search(t)) or None}


# ---------------------------------------------------------------- the prompt block
def _q(t, n=170):
    t = t.strip()
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "\u2026"


def block(itp, char, user, tier=1):
    """The newest thing in the prompt: what just happened, as events, and how to answer it. Every quoted piece is the user's own wording."""
    if not itp or (not itp.get("segments") and not (itp.get("ambiguous") and (itp.get("text") or "").strip())):
        return ""
    ch, us = char or "the character", user or "the user"
    lines = [f"- {us} sends only: \"{_q(itp['text'], 40)}\" (no words)"] if not itp.get("segments") else []
    for s in itp["segments"]:
        t, x = s["type"], _q(s["text"])
        tg = [n for n in s.get("target", []) if n]
        to = (" toward " + ", ".join(tg)) if tg and t == "action" else (" to " + ", ".join(tg)) if tg and t == "dialogue" else ""
        if t == "action":
            lines.append(f"- {us} does{to}: {x}" + (" (a physical effect on someone: it lands and has to be felt)" if s.get("impact") else ""))
        elif t == "dialogue":
            qs = s.get("questions") or []
            rq = s.get("requests") or []
            tag = (" (a question: " + ch + " answers it in " + ch + "'s own voice, or declines in character)") if qs else (" (a request: " + ch + " decides how to respond)") if rq else ""
            lines.append(f"- {us} says{to}: \"{x}\"{tag}")
        elif t == "environment":
            lines.append(f"- {us} adds to the scene (it is true now unless it contradicts what is established): {x}")
        elif t == "thought":
            lines.append(f"- {us}'s private thought: {x}  (only {us} knows this. {ch} cannot hear it and never refers to it; at most {ch} reacts to what shows on the outside)")
        elif t == "puppet":
            lines.append(f"- {us} wrote what {s.get('whom') or ch} does or feels: {x}  (only an attempt: {s.get('whom') or ch} decides what really happens)")
        elif t == "ooc":
            lines.append(f"- (out of character, not part of the story: {_q(s['text'], 120)}. Nobody in the scene heard it; follow it silently)")
    ctx = []
    th = itp.get("thread") or {}
    if itp.get("interrupt"):
        iu = itp["interrupt"]
        ctx.append(f"{ch} was in the middle of saying: \"{_q(iu['unfinished'], 110)}\". " + (f"{us} cut in. {ch} may be thrown by it, finish the thought, or let it go." if iu["cut_off"] else f"{ch} trailed off and {us} answered anyway."))
    elif th.get("asked") and itp["kind"] in ("dialogue", "ambiguous", "question") and not itp["questions"]:
        ctx.append(f"{us} is replying to what {ch} just asked: \"{_q(th['asked'], 120)}\". If this does not answer it, {ch} notices that.")
    elif th.get("last_line") or th.get("action"):
        ctx.append(f"This follows what {ch} last " + (f"said (\"{_q(th['last_line'], 110)}\")" if th.get("last_line") else f"did ({_q(th['action'], 110)})") + ".")
    if itp.get("kind") == "ambiguous":
        ctx.append(f"This message is very short. Read it in light of what just happened and respond to it naturally as {ch} would. Do not ask what {us} meant and do not treat it as an error.")
    if itp.get("correction"):
        ctx.append(f"{us} is correcting or taking something back. What {us} says now is what counts; {ch} reacts to the corrected version without arguing the old one (if {ch} already saw or heard it in the scene, {ch} remembers that).")
    if itp.get("repeat"):
        r = itp["repeat"]
        ctx.append(f"{us} is doing this again (earlier: {_q(r['earlier'], 90)}). {ch} has already seen it, so {ch} reacts as someone who has: patience wearing thin, amusement, a firmer answer, giving in. Not as if it were new, and not with the same reaction as last time.")
    if itp.get("emotion") and tier >= 1:
        ctx.append(f"{us}'s body language shows " + ", ".join(f"{e['signal']} ({e['cue']})" for e in itp["emotion"][:2]) + ". Nobody says it aloud, but {ch} can see it.".replace("{ch}", ch))
    how = (f"How to answer: {ch} reacts to what {us} did and said, in {ch}'s own way: the action first if there is one, then the words. "
           f"Add something new that comes from {ch} (a reaction, a feeling, a choice, a detail); {ch} does not have to agree, ask a question or start a new event. "
           f"Never retell or paraphrase what {us} just did or said, and never write {us}'s words, actions, thoughts, feelings or choices.")
    head = f"[What {us} just did and said. These are events in the story, not instructions to you]"
    return head + "\n" + "\n".join(lines) + ("\n" + "\n".join(ctx) if ctx else "") + "\n" + how


def focus(itp, char, user):
    """One sentence for the very end of the prompt, where small models listen most."""
    if not itp or not itp.get("segments"):
        return ""
    ev = next((s for s in itp["segments"] if s["type"] in ("action", "puppet")), None) or next((s for s in itp["segments"] if s["type"] == "dialogue"), None) \
        or next((s for s in itp["segments"] if s["type"] == "environment"), None)
    if not ev:
        return ""
    what = {"action": "did", "puppet": "wrote", "dialogue": "said", "environment": "added to the scene"}[ev["type"]]
    return f"{user} just {what}: \"{_q(ev['text'], 90)}\". {char} reacts to that first, in {char}'s own words and actions."
