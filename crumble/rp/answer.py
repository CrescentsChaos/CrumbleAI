"""Did the reply actually answer the question? (A narrow check: it looks at the SHAPE of the answer, never at its truth.)

The old test accepted almost any speech as an answer ("well", "right", "i'm", "we"), so "Where is the bull now?" was satisfied by
`*Rex steps back.* Fine.` Here every direct question gets a type and the reply must carry something of that type, or say in character that it
does not know:

    where      a place, a direction, a pointing gesture ("by the oak", "over there", *points toward the barn*)
    when       a time ("now", "an hour ago", "at nine")
    who        a person, a name, a role, a pronoun
    why        a reason ("because", "so that", "caught my knee on the rail")
    how many   a number or amount
    yes/no     a stance ("yes", "no", "not really", "I've had worse", a nod) or a statement about the thing asked
    what/how   a statement that shares a content word with the question

Never an answer: no statement at all (a question back, a bare gesture), weather or sky talk, off-topic chatter ("I'm hungry"), an explicit deflection
("let's not do this now"). An honest in-character "I don't know" always is one.
Conservative on purpose: a question with no content words to hold on to is never judged.
"""
import re

from .. import novelty
from ..recall import lexicon as lx

DONT_KNOW = re.compile(r"(?i)\b(?:don'?t know|do not know|no idea|not sure|can'?t say|cannot say|couldn'?t say|couldn'?t tell|can'?t tell|wouldn'?t know|haven'?t (?:the faintest|a clue)|who knows|dunno|"
                       r"can'?t remember|don'?t remember|do not remember|can'?t see|couldn'?t see|lost (?:sight|track)|haven'?t seen|no clue|beats me|your guess is as good|i wish i knew|hard to say|won'?t say|not telling|none of your)\b")
POLAR = re.compile(r"(?i)\b(?:nothing|none|nobody|no one|a bit|a little|somewhat|kind of|sort of|slightly|very|extremely|terribly|quite|yes|yeah|yep|yup|aye|sure|of course|certainly|definitely|absolutely|indeed|no|nope|nah|never|"
                   r"not really|not at all|not exactly|not quite|i do|i don'?t|i did|i didn'?t|i am|i'?m not|i can|i can'?t|i will|i won'?t|i would|i wouldn'?t|i have|i haven'?t|maybe|perhaps|possibly|probably|i think so|"
                   r"i guess so|i suppose so|i hope so|uh-?huh|mm-?hm+|mm-?mm|i'?ll live|fine|okay|ok|alright|all right|good|better|worse|hurts?|doesn'?t|don'?t|isn'?t|aren'?t|wasn'?t|it is|it'?s not|"
                   r"that'?s (?:right|true|wrong|not)|true|false|right|wrong)\b")
POLAR_ACT = re.compile(r"(?i)\b(?:nods?|nodded|shakes? (?:her|his|their) head|shook (?:her|his|their) head|shrugs?|shrugged|grunts?)\b")
LOC = re.compile(r"(?i)\b(?:in|on|at|near|behind|beside|over|under|across|by|up|down|inside|outside|toward|towards|past|beyond|around|along|through|against|between|above|below|there|here|nearby|yonder|"
                 r"north|south|east|west|left|right|ahead|back|away|upstairs|downstairs|home|gone|far|close|else)\b")
LOC_ACT = re.compile(r"(?i)\b(?:point\w*|nod\w* (?:toward|towards|at)|gestur\w+|jerks? (?:her|his|their) (?:head|thumb|chin)|glanc\w+ (?:toward|towards|at|over)|look\w* (?:toward|towards|over|across)|motion\w*)\b")
TIME = re.compile(r"(?i)\b(?:now|then|today|tonight|tomorrow|yesterday|later|soon|earlier|before|after|ago|already|yet|still|when|while|until|since|morning|noon|afternoon|evening|night|midnight|dawn|dusk|minutes?|hours?|days?|weeks?|months?|years?|"
                  r"seconds?|moments?|o'?clock|last|next|monday|tuesday|wednesday|thursday|friday|saturday|sunday|\d{1,2}(?::\d\d)?\s*(?:am|pm)?)\b")
REASON = re.compile(r"(?i)\b(?:because|since|so that|so i|so we|so you|in order to|that'?s why|which is why|reason|cause|'cause|due to|on account|otherwise|or else|if i didn'?t|if we didn'?t|someone has to|somebody has to|had to|have to|"
                    r"need(?:ed)? to|wanted to|didn'?t want|to (?:keep|stop|make|get|save|protect|find|see|be|stay|avoid|prove|show|help|give|take))\b")
PAST = re.compile(r"(?i)\b(?:\w+ed|caught|got|had|was|were|did|took|made|fell|found|saw|heard|knew|felt|left|lost|went|came|ran|met|gave|told|said|wanted|needed|thought|slipped|hurt|broke|struck|stepped)\b")
NUM = re.compile(r"(?i)\b(?:\d+|(?:twen|thir|for|fif|six|seven|eigh|nine)ty|coins?|gold|silver|pounds?|dollars?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|hundred|thousand|dozen|a few|several|a couple|couple|"
                 r"none|nobody|no one|nothing|all|both|half|many|most|plenty|countless|a lot|too many|a handful|every|everyone|just one|only one)\b")
WHO = re.compile(r"\b(?:[Hh]e|[Ss]he|[Tt]hey|[Hh]im|[Hh]er|[Tt]hem|[Ss]omeone|[Ss]omebody|[Nn]obody|[Nn]o one|[Ee]veryone|"
                 r"(?:[Mm]y|[Hh]is|[Hh]er|[Tt]heir|[Tt]he|[Aa]n?) (?:uncle|aunt|father|mother|dad|mom|brother|sister|friend|boss|neighbou?r|cousin|son|daughter|wife|husband|man|woman|guard|farmer|boy|girl|stranger|captain|thief|owner|master|cook|priest|doctor|teacher|bartender|merchant|soldier)|"
                 r"(?<=[a-z,;] )[A-Z][a-z]{2,}|^[A-Z][a-z]{2,}'s \w+)\b")
DEFLECT = re.compile(r"(?i)\b(?:let'?s not|not now|not here|doesn'?t matter|never ?mind|forget it|drop it|leave it|what kind of question|why do you (?:ask|want to know|care)|why would you ask|you always|you worry too|mind your own|"
                     r"don'?t ask|stop asking|what does it matter|what do you mean|why does it matter)\b")
ATMOS = re.compile(r"(?i)\b(?:wind|rain|storm|clouds?|sky|sunlight|sun|moon|stars?|breeze|mist|fog|air|silence|stillness|shadows?|light|glow|scent|rustl\w+|hum|horizon|weather|drift\w*|gather\w*|grass|trees?|leaves)\b")
CHITCHAT = re.compile(r"(?i)\b(?:(?:nice|lovely|beautiful|fine|cold|hot|warm|chilly|strange|odd|long) (?:day|weather|night|evening|morning|afternoon)|i'?m (?:hungry|tired|thirsty|cold|bored)|are you (?:hungry|tired|thirsty|cold|bored)|"
                      r"too (?:tight|loose|cold|hot)|do you think it (?:will|'ll) (?:rain|snow)|looks? like rain|funny how|you should have seen)\b")
PERSONAL = re.compile(r"(?i)\b(?:i|me|my|we|you|your|he|she|they|him|her|them|his|their)\b")
Q_SPLIT = re.compile(r"(?i)\s*(?:,|;|—|-)?\s*\b(?:and|or|also)\b\s+(?=(?:what|where|who|whom|when|why|how|which|do|does|did|is|are|am|was|were|can|could|will|would|should|have|has)\b)")
WH = re.compile(r"(?i)^\W*(?:(?:and|but|so|well|then|ok|okay|hey|wait|um|uh|hmm)[,\s]+)*(what|where|who|whom|whose|when|why|how|which)\b")
AUX = re.compile(r"(?i)^\W*(?:(?:and|but|so|well|then|ok|okay|hey|wait|um|uh|hmm)[,\s]+)*(?:do|does|did|is|are|am|was|were|can|could|will|would|should|shall|have|has|had|may|might|must|isn't|aren't|don't|doesn't|didn't|won't|wouldn't|couldn't|shouldn't)\b")
_STOPQ = set("what where who whom whose when why how which do does did is are am was were can could will would should have has had you your yours i me my mine we us our he she they them it its the a an and or of to in on at for with now then there here just really still even ever about this that these those some any".split())
_SENT = re.compile(r"(?<=[.!?\u2026])\s+|\n+")

HINT = {"where": "say where it is or which way, in your own words (or that you cannot see it)", "when": "say when (or that you do not know)", "who": "say who it was or is (or that you do not know)",
        "why": "give the reason, or say you will not or cannot say", "howmany": "give a number or an amount, however rough",
        "polar": "give a plain stance first (yes, no, not really, I'll live), then whatever else you want", "what": "say what it is, using the facts of the scene", "how": "say how, with the facts of the scene", "other": "answer it"}


def classify(q):
    q = q.strip()
    m = WH.match(q)
    if m:
        w = m.group(1).lower()
        if w == "how":
            return "howmany" if re.match(r"(?i)^\W*(?:and\s+)?how\s+(?:many|much|long|far|old|big|large|tall|fast|often)\b", q) else "how"
        return {"where": "where", "when": "when", "who": "who", "whom": "who", "whose": "who", "why": "why", "what": "what", "which": "what"}[w]
    return "polar" if AUX.match(q) else "other"


def split_questions(q):
    out = []
    for part in re.split(r"(?<=\?)\s+", q.strip()):
        bits = Q_SPLIT.split(part)
        out += [b.strip(" ,;") + ("?" if not b.strip().endswith("?") else "") for b in bits if len(b.split()) >= 2]
    return out or [q]


def focus(q, names=()):
    """Content words of a question (what it is about)."""
    nm = {n.lower() for n in names if n} | {n.split(" ")[0].lower() for n in names if n}
    return {t for t in lx.terms(q) if t not in _STOPQ and t not in nm}


def _atmos_only(s):
    """A sentence that is only sky, light, sound or mood: atmosphere words dominate it and nobody does or says anything in it."""
    if PERSONAL.search(s):
        return False
    toks = [t for t in re.findall(r"[A-Za-z']+", s) if len(t) > 2 and t.lower() not in _STOPQ]
    hits = [t for t in toks if ATMOS.fullmatch(t)]
    return bool(hits) and len(hits) / max(1, len(toks)) >= .3


def _declaratives(speech):
    out = []
    for t in speech:
        for s in _SENT.split(t):
            s = s.strip(" \"“”")
            if s and not s.endswith("?") and len(s.split()) >= 1:
                out.append(s)
    return out


def judge(text, questions, names=(), ledger_terms=()):
    """-> [{q, type, hint}] for the questions the reply did not answer (an empty list when answered or when it cannot be judged)."""
    acts, speech = novelty.split(text)
    both = " ".join(acts + speech)
    if not both.strip():
        return []
    decl = [d for d in _declaratives(speech) if not (DEFLECT.search(d) or CHITCHAT.search(d) or _atmos_only(d))]   # not weather talk, not a deflection
    dtxt = " ".join(decl)
    atxt = " ".join(acts)
    rstems = set(lx.terms(both)) | set(lx.terms(" ".join(ledger_terms)))
    gesture = bool(LOC_ACT.search(atxt) or POLAR_ACT.search(atxt))
    out = []
    for raw in questions:
        for q in split_questions(raw):
            qt = classify(q)
            foc = focus(q, names)
            if qt in ("what", "how", "other") and not foc:
                continue                                        # nothing to hold on to: cannot judge
            if DONT_KNOW.search(both):
                continue                                        # an honest in-character "I don't know" is an answer
            overlap = bool(foc & rstems) and bool(decl or gesture)
            if qt == "where":
                ok = bool((LOC.search(dtxt) and len(dtxt.split()) >= 3) or LOC_ACT.search(atxt) or overlap)
            elif qt == "when":
                ok = bool(TIME.search(dtxt + " " + atxt))
            elif qt == "who":
                ok = bool(WHO.search(dtxt)) or overlap
            elif qt == "why":
                ok = bool(REASON.search(dtxt) or (PAST.search(dtxt) and len(dtxt.split()) >= 4) or overlap)
            elif qt == "howmany":
                ok = bool(NUM.search(both))
            elif qt == "polar":
                ok = bool(POLAR.search(" ".join(speech)) or POLAR_ACT.search(atxt) or overlap or (decl and len(dtxt.split()) >= 3))
            else:      # what / which / how / other
                ok = bool(overlap or decl)
            if not ok:
                out.append({"q": q, "type": qt, "hint": HINT[qt]})
    return out


def verdict(text, questions, names=(), ledger_terms=()):
    """-> ('answered' | 'dodged' | 'unknown', misses). 'unknown' when no question could be judged (nothing to hold on to)."""
    judged = 0
    for raw in questions:
        for q in split_questions(raw):
            qt = classify(q)
            if not (qt in ("what", "how", "other") and not focus(q, names)):
                judged += 1
    if not judged:
        return "unknown", []
    miss = judge(text, questions, names, ledger_terms)
    return ("dodged" if miss else "answered"), miss
