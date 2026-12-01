"""The scene ledger: what is true in the story RIGHT NOW, read from the chat itself (no model call, nothing saved).

The model used to be handed the whole conversation and left to work out the current state of the scene by itself. Small models do that badly:
a bull that charged three messages ago becomes a bear, an ankle sprained on the way over the fence is forgotten, a character who stood outside the
barn is suddenly inside it, a question is answered with the weather. Memory (recall/, chronicle) stores *moments*; nothing held the *state*.

derive() reads the whole in-character chat on every turn, like the identity ledger and the story clock, so edits, swipes and rewinds can never leave it stale:

    entities    creatures, people-by-role, weapons, objects, structures: what each is called, who introduced it, whether it is a threat,
                and whether it is still there, calm, gone, contained or dead
    people      for each person: where they are, their posture, what is wrong with their body (and whether it was treated), what they hold,
                what they said they will do
    asks        what the user told the character to do or not do, while it is still in force
    open        things that happened and were never explained (a scream, a shape), threats nobody has dealt with
    corrections what the user said was wrong ("it's a bull, not a bear", "I didn't hit him") and the terms that are now retired
    facts       what each person said about themselves, kept apart by owner

block() turns that into a short passage for the prompt. check() reads a finished reply against it: a creature swapped for another, a retired word
used again, something dead that acts, an injury ignored, someone in two places at once.
Everything is deliberately conservative where a false alarm would cost a whole new generation.
"""
import re

from .config import CH, US
from .recall import lexicon as lx

# ------------------------------------------------------------------ vocabulary
def _w(s):
    return s.split()


ANIMALS = set(_w("""bull cow ox calf horse pony mare stallion donkey mule dog hound puppy wolf fox bear cub lion tiger leopard cheetah panther jaguar cougar puma lynx coyote hyena jackal
snake viper cobra python spider scorpion rat mouse cat kitten bird crow raven eagle hawk owl vulture bat shark crocodile alligator boar pig hog sow goat sheep ram deer stag elk moose
buffalo bison rhino hippo elephant monkey ape gorilla bee wasp hornet swarm ant camel badger wolverine otter seal whale dolphin octopus eel bee rooster hen goose swan stork heron
mastiff rottweiler terrier bulldog"""))
MONSTERS = set(_w("dragon goblin orc zombie ghost vampire werewolf demon troll ogre skeleton giant wraith golem beast creature monster"))
HUMANS = set(_w("man woman boy girl guard soldier thief bandit stranger intruder officer cop policeman policewoman robber burglar sheriff deputy gangster assassin killer stalker gunman attacker mugger assailant pirate knight farmer"))
WEAPONS = set(_w("knife dagger sword blade axe hammer club stick rock stone gun pistol rifle shotgun bow arrow crossbow spear shield pitchfork"))
OBJECTS = set(_w("rope chain key lantern torch lamp flashlight candle bag backpack satchel phone radio map book letter note coin ring necklace amulet bottle flask cup bucket shovel ladder bandage medkit cloak coat jacket hat scarf boots gloves"))
VEHICLES = set(_w("carriage cart wagon car truck jeep van bike bicycle motorcycle motorbike scooter boat canoe raft ship"))
STRUCT = set(_w("fence gate barn house cabin hut tent tower bridge wall roof stairs cellar basement attic door window room hall road path trail river creek lake pond well tree oak pine field pasture meadow yard garden forest woods cave"))
CLASS = {}
for _cls, _set in (("animal", ANIMALS), ("monster", MONSTERS), ("human", HUMANS), ("weapon", WEAPONS), ("object", OBJECTS), ("vehicle", VEHICLES), ("structure", STRUCT)):
    for _n in _set:
        CLASS.setdefault(_n, _cls)
CLASS.pop("giant", None)      # also an adjective
IRREG = {"wolves": "wolf", "knives": "knife", "mice": "mouse", "geese": "goose", "men": "man", "women": "woman", "oxen": "ox", "calves": "calf", "thieves": "thief", "leaves": "leaf"}
ADJ = set(_w("""huge large big small tiny little old young black white brown red gray grey golden rusty wooden iron steel heavy long short tall dark angry wild enormous massive giant ancient
silver broken sharp loaded stray scruffy hairy fat thin pale hooded masked armed wounded mad rabid savage fierce great strange unknown second another"""))
BODY = set(_w("head face eye eyes nose mouth jaw neck throat shoulder arm arms elbow wrist hand hands finger fingers chest rib ribs back side stomach belly hip leg legs knee ankle foot feet toe toes thigh calf"))
LEGS = set(_w("leg legs knee ankle foot feet toe toes thigh calf hip"))
ARMS = set(_w("arm arms elbow wrist hand hands finger fingers shoulder"))
THREAT_FAMILY = {"animal", "monster", "human"}

def _forms():
    out = set(IRREG)
    for n in CLASS:
        out.add(n)
        out.add(n + ("es" if re.search(r"(?:s|x|ch|sh|z)$", n) else "s"))
    return sorted(out, key=lambda x: (-len(x), x))


_NP = re.compile(r"(?i)\b(?:(a|an|the|this|that|some|another|two|three|his|her|their|my|your|our)\s+)?((?:(?:" + "|".join(sorted(ADJ, key=len, reverse=True)) + r")\s+){0,3})(" + "|".join(_forms()) + r")\b")

THREAT_V = re.compile(r"(?i)\b(?:circl\w+|prowl\w*|charg\w+|chas\w+|attack\w*|lung\w+|snarl\w*|growl\w*|bellow\w*|snort\w*|paw(?:s|ed|ing)?|stalk\w*|bit(?:e|es|ing|ten)?|gor(?:e|es|ed|ing)|trampl\w+|rear(?:s|ed|ing)|hiss\w*|snap(?:s|ped|ping)?|ram(?:s|med|ming)|slam(?:s|med|ming)|menac\w+|thunder\w*|"
                      r"bar(?:e|es|ed|ing) (?:its|his|her) (?:teeth|fangs)|come[s]? (?:at|for|towards?)|came (?:at|for|towards?)|advanc\w+|corner\w*|swing(?:s|ing)? at|aim(?:s|ed|ing)? (?:a|an|the|his|her|its)? ?(?:\w+ )?at|point(?:s|ed|ing)? (?:a|an|the|his|her) (?:\w+ )?at|draw(?:s|n)? (?:a|an|the|his|her) (?:knife|sword|gun|pistol|blade))\b")
GONE_V = re.compile(r"(?i)\b(?:fle(?:e|es|d)|run(?:s)? off|ran off|run(?:s)? away|ran away|retreat\w*|wander(?:s|ed)? (?:off|away)|leav(?:e|es|ing)|left|disappear\w*|vanish\w*|escap\w+|slink\w*|back(?:s|ed)? (?:away|off)|trot(?:s|ted)? (?:off|away)|"
                    r"settle[sd]? down|calm(?:s|ed)? (?:down)?|los(?:e|es|t) interest|turn(?:s|ed)? away|goes? away|went away|gives? up|gave up|lumber(?:s|ed)? off|stalk(?:s|ed)? off)\b")
DEAD_V = re.compile(r"(?i)\b(?:dead|dies|died|killed|slain|lifeless|collapse[sd]? (?:and )?(?:lies|lay|lying)? ?still|stops? moving|stopped moving|shot dead|is no more|bleeds? out|bled out)\b")
KILL_OBJ = re.compile(r"(?i)\b(?:kill(?:s|ed)?|shoot(?:s)?|shot|slay(?:s)?|slew|stab(?:s|bed)?|put down|ended)\b")
CONTAIN_V = re.compile(r"(?i)\b(?:tied|tether\w*|lock(?:ed|s)?|penned|caged|chained|trapped|secured|shut (?:in|away)|corralled)\b")
CALM_V = re.compile(r"(?i)\b(?:calm\w*|tam(?:e|ed|es)|soothe\w*|gentle|docile|settle\w*|quiet(?:s|ed)? down|relax\w*)\b")

INJ_V = r"(?:twist(?:ed|s|ing)?|sprain(?:ed|s|ing)?|broke|break(?:s|ing)?|broken|crack(?:ed|s)?|fractur\w+|dislocat\w+|cut|gash(?:ed)?|slash(?:ed)?|bruis\w+|burn(?:ed|t|s)?|scrap(?:ed|es?)|graz\w+|pull(?:ed|s)?|strain(?:ed)?|hurt(?:s|ing)?|injur\w+|wound(?:ed)?|stab(?:bed)?|shot|bleed\w*|swollen|swell\w*|limp\w*|sore|ach\w+|throb\w*|numb|bitten|bit|gored|trampled|clipped|struck|hit)"
_BODY_RX = "|".join(sorted(BODY, key=len, reverse=True))
INJ1 = re.compile(r"(?i)\b" + INJ_V + r"\b[^.!?]{0,28}?\b(?:(my|your|his|her|their|the)\s+)?((?:\w+\s+)?)(" + _BODY_RX + r")\b")
INJ2 = re.compile(r"(?i)\b(my|your|his|her|their)\s+((?:\w+\s+)?)(" + _BODY_RX + r")\s+(?:is|are|was|were|feels?|hurts?|aches?|throbs?|gives? out|gave out|buckles?|is bleeding|are bleeding)\b[^.!?]{0,20}")
BLEED = re.compile(r"(?i)\b(?:bleeding|blood (?:runs|runs down|seeps|drips|soaks)|is bleeding|are bleeding)\b")
DOWN = re.compile(r"(?i)\b(?:unconscious|faint(?:s|ed)|passes? out|passed out|knocked out|collapses?|collapsed|blacks? out|blacked out)\b")
HEAL = re.compile(r"(?i)\b(?:heal\w*|bandag\w*|splint\w*|stitch\w*|treat(?:s|ed)\w*|ic(?:e|ed|ing) (?:the|my|your|his|her)|wrap(?:s|ped)? (?:the|my|your|his|her)|bound (?:the|my|your|his|her)|better now|no longer hurts|doesn'?t hurt (?:any ?more)?|feels? better|recovered|patched)\b")
LOC_PREP = r"(?:behind|beside|next to|near|inside|outside|on top of|atop|under|beneath|over|across|above|below|at|by|against|beyond|past|in front of|within|around)"
_STRUCT_RX = "|".join(sorted(STRUCT | {"pasture", "barn", "kitchen", "street", "corner", "bench", "table", "bed", "stage", "car", "boat", "corridor", "alley", "porch", "yard", "hill", "bank", "shore", "beach", "river", "bridge"}, key=len, reverse=True))
LOC = re.compile(r"(?i)\b(" + LOC_PREP + r"|into|onto|through|up|down)\s+(?:the|a|an|his|her|their|my|your|our)\s+((?:(?:" + "|".join(sorted(ADJ, key=len, reverse=True)) + r")\s+){0,2}(?:" + _STRUCT_RX + r"))\b")
CROSS = re.compile(r"(?i)\b(vault\w*|climb\w* over|jump\w* over|hop\w* over|clear\w*|leap\w* over|scrambl\w* over|slip\w* through|duck\w* (?:through|under)|cross\w*|ran? to|run\w* to|dash\w* (?:to|for|behind))\s+(?:the|a|an)\s+((?:\w+\s+){0,2}(?:" + _STRUCT_RX + r"))\b")
POSTURE = re.compile(r"(?i)\b(kneel\w*|crouch\w*|sits?|sitting|sat|stands?|standing|stood|lies|lying|lay|crawl\w*|hid(?:es|ing|den)?|hide|leans?|leaning|slump\w*|rest(?:s|ing)?|huddl\w*|sprawl\w*)\b")
HOLD = re.compile(r"(?i)\b(grab\w*|takes?|took|pick\w* up|draw\w*|drew|pull\w* out|wield\w*|holds?|held|holding|clutch\w*|carr(?:y|ies|ied|ying)|rais\w+|lift\w*|brandish\w*|cock\w*|aim\w*|unsheath\w*|ready\w*|clasp\w*)\s+(?:the|a|an|his|her|their|my|your|our)?\s*((?:(?:" + "|".join(sorted(ADJ, key=len, reverse=True)) + r")\s+){0,2})(" + "|".join(sorted(WEAPONS | OBJECTS, key=len, reverse=True)) + r")\b")
DROP = re.compile(r"(?i)\b(drop\w*|dropped|thr(?:ow|ew|own|ows)\w*|toss\w*|hurl\w*|lays? down|laid down|puts? down|put down|sheath\w*|holster\w*|sets? down|set down|release\w*|lets? go of|let go of|lost|loses)\s+(?:the|a|an|his|her|their|my|your|our)?\s*((?:\w+\s+){0,2})(" + "|".join(sorted(WEAPONS | OBJECTS, key=len, reverse=True)) + r")\b")
INTENT = re.compile(r"(?i)\b(?:i(?:'m| am) (?:going to|gonna)|i(?:'ll| will)|i want to|i need to|i plan to|i(?:'d| would) like to|let'?s|we (?:should|need to|have to|must))\s+([^.!?\n]{4,70})")
ASK = re.compile(r"(?i)^\W*(?:please\W+)?(stay|wait|keep|don'?t|do not|never|stop|hold|follow|come|go|run|hide|get|stand|be|let|promise|remember|listen|watch|cover|help|bring|give|tell|show|look|move|put|take)\b([^.!?\n]{2,70})")
COUNTERMAND = re.compile(r"(?i)\b(?:never ?mind|forget it|forget (?:what i|that)|you can (?:go|relax|come|move)|it'?s (?:ok|okay|fine|safe) now|stand down|at ease|changed my mind|scratch that|cancel that|as you were)\b")
UNEXPLAINED = re.compile(r"(?i)\b(?:hear\w*|heard|notice\w*|see\w*|saw|spot\w*|catch\w*|caught)\s+(?:a|an|the|some)?\s*((?:\w+\s+){0,2}(?:scream|cry|noise|sound|shape|shadow|footsteps?|light|figure|voice|movement|rustl\w+|crash|bang|whisper|growl|howl|glint|flash))\b")
EXPLAINED = re.compile(r"(?i)\b(?:turns? out|it was (?:just|only)|it'?s (?:just|only)|was just|was only|revealed|the source|nothing but|false alarm)\b")
THOUGHTLIKE = re.compile(r"(?i)\b(?:what if|imagine|suppose|pretend|if i|would|could have|might have)\b")
HEDGE = re.compile(r"(?i)\b(?:could|might|may|would|if|like a|as if|as though|rather than|instead of|not a|no |never|any |what if|imagine|suppose|wonder|think|thought|afraid of|scared of|fear of|used to|story of|remember(?:s|ed)? (?:the|a))\b")

COR1 = re.compile(r"(?i)\b(?:it'?s|it was|that'?s|that was|this is|they'?re|it is|he'?s|she'?s|i(?:'m| am)|i meant|i said|i wrote)\s+(?:a |an |the |my |his |her )?([a-z][\w' -]{1,28}?)\s*(?:,|—|-|\.{2,})?\s*(?:and\s+)?not\s+(?:a |an |the |my |his |her )?([a-z][\w' -]{1,28})\b")
COR2 = re.compile(r"(?i)\bnot\s+(?:a |an |the |my |his |her )?([a-z][\w' -]{1,28}?)\s*(?:,|—|-|;|\.{2,})\s*(?:but\s+|it'?s\s+|it was\s+|that'?s\s+|i meant\s+)?(?:a |an |the |my |his |her )?([a-z][\w' -]{1,28})\b")
COR_NO = re.compile(r"(?i)^\W*(?:no+|nope|wait|actually|hold on|wrong|that'?s wrong|that'?s not (?:right|true|what happened))\b\W*(?:it'?s|it was|that'?s|that was|this is|it is)\s+(?:a |an |the )?([a-z][\w' -]{1,28})\b")
DENY = re.compile(r"(?i)\bi\s+(?:didn'?t|did not|never|haven'?t|have not|wasn'?t|was not|don'?t|do not)\s+([a-z][^.!?\n]{2,60})")
DENY2 = re.compile(r"(?i)\bthat'?s not (?:what happened|true|how it went)\b")
SELF = re.compile(r"(?i)\b(?:i(?:'m| am) (?:a|an|the|from|in|not|called|named|\d{1,3}\b|(?:\w+ing)\b)|i(?:'ve| have) (?:a|an|two|three|four|five|\d+|never|always|been|lived|worked|no)\b|i (?:run|own|work|live|study|teach|make|build|sell|keep|raise|play|speak|write|paint|cook|drive|fly|sail|fish|hunt|guard|manage|repair|fix|grow|sing|dance|collect|train|lead|serve|came|come|grew|was born|was raised|used to|hate|love|like|can'?t stand|fear|prefer|lost|miss|never)\b|my (?:name|job|home|house|shop|forge|ship|farm|father|mother|dad|mom|mum|sister|brother|wife|husband|son|daughter|dog|cat|horse|boss|friend|partner|family|village|town|city|country|age|birthday|hobby|favou?rite)\b)")
TRANSIENT_SELF = re.compile(r"(?i)\b(?:right now|at the moment|just now|today|tonight|this (?:morning|evening|week)|i(?:'m| am) (?:so |very |really |a bit )?(?:tired|hungry|bored|sleepy|cold|hot|fine|okay|ok|good|here|ready|sorry|back|scared|afraid|hurt|stuck)\b)")

_SENT = re.compile(r"(?<=[.!?\u2026])\s+|\n+")
_STAR = re.compile(r"\*+([^*\n]+?)\*+")


def lemma(n):
    n = n.lower()
    if n in IRREG:
        return IRREG[n]
    if n in CLASS:
        return n
    for suf in ("es", "s"):
        if n.endswith(suf) and n[:-len(suf)] in CLASS and (suf == "s" or re.search(r"(?:s|x|ch|sh|z)$", n[:-2])):
            return n[:-len(suf)]
    return n


def clip(s, n=90):
    s = re.sub(r"\s+", " ", str(s or "")).strip(" .,;:-*\"'“”")
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0].rstrip(",;:- ") + "…"


def _first(n):
    return str(n or "").split(" ")[0]


def _segments(text, speaker):
    """A message -> [(mode, sentence)]: *asterisks* are narration, the rest speech; plain third-person prose about the speaker is narration too."""
    out, pos = [], 0
    t = str(text or "")
    for m in _STAR.finditer(t):
        out += [("speech", s) for s in _SENT.split(t[pos:m.start()]) if s.strip()]
        out += [("narr", s) for s in _SENT.split(m.group(1)) if s.strip()]
        pos = m.end()
    out += [("speech", s) for s in _SENT.split(t[pos:]) if s.strip()]
    fn = _first(speaker)
    subj = r"(?:She|He|They|It" + (r"|" + re.escape(fn) if fn else "") + r")"
    res = []
    for mode, s in out:
        s = s.strip()
        if mode == "speech" and s and not s.startswith(('"', "“")) and re.match(r"^" + subj + r"\s+(?!is\b|was\b|has\b|had\b|will\b|can\b|would\b|should\b|could\b|isn't\b|wasn't\b)\w+(?:ed|s)\b", s):
            mode = "narr"
        if s:
            res.append((mode, s))
    return res


def _nps(s):
    """[(noun lemma, class, adjectives, determiner, start, end)] for the creatures, people-by-role, weapons, objects and structures in a sentence."""
    out = []
    for m in _NP.finditer(s):
        n = lemma(m.group(3))
        cls = CLASS.get(n)
        if not cls:
            continue
        adj = [a for a in m.group(2).split() if a]
        out.append((n, cls, adj, (m.group(1) or "").lower(), m.start(), m.end()))
    return out


class _Led(dict):
    pass


def person(led, n):
    return led["people"].setdefault(n, {"where": "", "where_at": -1, "posture": "", "inj": [], "hold": {}, "intents": [], "down": False, "dead": False})


def _ent(led, noun, cls):
    e = led["ents"].get(noun)
    if not e:
        e = led["ents"][noun] = {"noun": noun, "cls": cls, "adj": [], "first": -1, "last": -1, "by": "", "state": "present", "threat": False, "where": "", "acts": [], "dead": False, "note": ""}
    return e


def derive(full, user="", char="", cast=(), scenario="", extra_text=(), group=False):
    """Read the whole in-character chat. -> the ledger (see the module docstring)."""
    led = _Led(ents={}, people={}, asks=[], open=[], corr=[], denied=[], retired=[], facts={}, n=len(full or []), tension=0, user=user, char=char)
    names = {n for n in [user, char, *cast] if n}
    firsts = {_first(n).lower(): n for n in names}

    def who(raw):
        r = str(raw or "").strip()
        return firsts.get(_first(r).lower(), r) if r else ""

    for idx, m in enumerate(full or []):
        role = m.get("role")
        spk = user if role == "user" else (m.get("name") or char or "Character")
        other = char if role == "user" else user
        if role != "user" and group:
            other = user
        text = re.sub(r"(?s)<think>.*?(?:</think>|$)", "", str(m.get("content") or "")).replace("’", "'")
        if not text.strip():
            continue
        by = "user" if role == "user" else "char"
        for mode, s in _segments(text, spk):
            _sentence(led, s, mode, spk, other, by, idx, names, firsts, group, role)
        if role == "user":
            _corrections(led, text, idx, full[:idx], user, char)
    _finish(led, full, user, char)
    led["facts"] = _facts(full, user, char, cast, group)
    return led


def _subject(s, mode, spk, other, names, role, group):
    st = s.strip().strip('"“”')
    low = st.lower()
    if re.match(r"(?i)^(?:i|i'm|i've|i'll|i'd|my|me)\b", st):
        return spk
    if re.match(r"(?i)^(?:you|you're|your|you've|you'll)\b", st):
        return None if (group and role != "user") else other
    for n in sorted(names, key=len, reverse=True):
        if re.match(r"(?i)^" + re.escape(n) + r"(?:'s)?\b", st) or re.match(r"(?i)^" + re.escape(_first(n)) + r"(?:'s)?\b", st):
            return n
    if mode == "narr" and re.match(r"(?i)^(?:she|he|they|her|his|their)\b", st):
        return spk if role != "user" else (None if group else other)
    if mode == "narr" and role == "user" and not re.match(r"(?i)^(?:the|a|an|it|there|suddenly|then|[a-z]+ly)\b", st):
        return None
    return None


def _owner_of(poss, subj, spk, other):
    p = (poss or "").lower()
    if p == "my":
        return spk
    if p == "your":
        return other
    if p in ("his", "her", "their", "the", ""):
        return subj
    return subj


def _sentence(led, s, mode, spk, other, by, idx, names, firsts, group, role):
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) < 4:
        return
    subj = _subject(s, mode, spk, other, names, role, group)
    hedged = bool(THOUGHTLIKE.search(s)) and mode == "speech"
    # --- entities and what they do
    nps = _nps(s)
    for noun, cls, adj, det, a, b in nps:
        e = _ent(led, noun, cls)
        if e["first"] < 0:
            e["first"], e["by"] = idx, by
        e["last"] = idx
        for x in adj:
            if x not in e["adj"] and x not in ("another", "second"):
                e["adj"].append(x)
        e["adj"] = e["adj"][:3]
        if hedged:
            continue
        after = s[b:b + 70]
        before = s[max(0, a - 70):a]
        lp = LOC.search(s[b:b + 60])
        if lp and cls in THREAT_FAMILY | {"vehicle", "object", "weapon"}:
            e["where"] = f"{lp.group(1).lower()} the {lp.group(2).lower()}"
        if cls in THREAT_FAMILY:
            is_subject = not re.search(r"(?i)\b(?:from|at|by|with|of|to|against|toward|towards|away from|past)\s+(?:the|a|an|this|that|his|her)?\s*$", before)
            if is_subject and THREAT_V.search(after[:55]) and not (cls == "human" and not re.search(r"(?i)\b(?:attack|lung|aim|point|draw|charg|chas|stalk|corner|advanc|menac|swing)", after[:55])):
                if e["state"] not in ("dead",):
                    e["threat"], e["state"] = True, "active"
                    e["acts"] = (e["acts"] + [clip(re.split(r"[.!?]", s[b:b + 55])[0], 48)])[-2:]
            elif THREAT_V.search(before[-45:]) and re.search(r"(?i)\b(?:by|at|toward|towards|of)\s+(?:the|a|an)?\s*$", before) and cls != "human":
                e["threat"] = True
                e["state"] = "active" if e["state"] != "dead" else "dead"
            if DEAD_V.search(after[:45]) or (KILL_OBJ.search(before[-35:]) and cls != "human"):
                e["state"], e["dead"], e["threat"] = "dead", True, False
            elif GONE_V.search(after[:45]) and e["state"] != "dead":
                e["state"], e["threat"] = "gone", False
            elif CONTAIN_V.search(after[:40]) or CONTAIN_V.search(before[-30:]):
                e["state"], e["threat"] = "contained", False
            elif CALM_V.search(after[:40]):
                e["state"], e["threat"] = "calm", False
    # --- people: body, place, holding, plans
    if subj is None and not re.search(r"(?i)\b(?:my|your)\b", s):
        pass
    for rx in (INJ1, INJ2):
        for m in rx.finditer(s):
            g = m.groups()
            poss, adj, part = (g[0], g[1], g[2]) if rx is INJ2 else (g[0], g[1], g[2])
            owner = _owner_of(poss, subj, spk, other)
            if not owner:
                continue
            if hedged or re.search(r"(?i)\b(?:no|not|never|without|almost|nearly|barely|didn'?t|doesn'?t|if|would|could|might|avoid\w*|miss\w*)\b[^.!?]{0,15}$", s[:m.start() + 12]):
                continue
            what = re.sub(r"\s+", " ", m.group(0)).strip()
            if re.search(r"(?i)\b(?:hit|struck|pull(?:ed|s)?)\b", what) and not re.search(r"(?i)\b(?:hurt|sore|pain|bleed|bruis|swoll|broke|sprain|twist)\w*", s):
                continue
            kind = re.search(r"(?i)\b(twist\w*|sprain\w*|broke|break\w*|broken|crack\w*|fractur\w*|dislocat\w*|cut|gash\w*|slash\w*|bruis\w*|burn\w*|scrap\w*|graz\w*|strain\w*|stab\w*|shot|bleed\w*|swollen|swell\w*|limp\w*|bitten|bit|gored|trampled|hurt\w*|injur\w*|wound\w*|sore|ach\w+|throb\w*|numb)", what)
            p = person(led, owner)
            part = part.lower()
            rec = next((r for r in p["inj"] if r["part"] == part and not r["healed"]), None)
            desc = _inj_word(kind.group(1)) if kind else "hurt"
            if rec:
                rec["last"] = idx
                if desc not in rec["what"]:
                    rec["what"] += "/" + desc
            else:
                p["inj"].append({"part": part, "what": desc, "since": idx, "last": idx, "healed": False, "by": by})
    for m in BLEED.finditer(s):
        owner = subj if subj else None
        if owner and not hedged:
            p = person(led, owner)
            if not any(r["part"] == "" and not r["healed"] for r in p["inj"]):
                p["inj"].append({"part": "", "what": "bleeding", "since": idx, "last": idx, "healed": False, "by": by})
    if DOWN.search(s) and subj and not hedged:
        person(led, subj)["down"] = True
    if re.search(r"(?i)\b(?:wakes?|woke|comes? to|came to|stirs?|opens? (?:his|her|their|my) eyes|regains? consciousness|sits? up)\b", s) and subj:
        person(led, subj)["down"] = False
    if HEAL.search(s) and not hedged:
        for p_name, p in led["people"].items():
            for r in p["inj"]:
                if not r["healed"] and (not r["part"] or r["part"] in s.lower() or p_name == subj or re.search(r"(?i)\b(?:wound|injur|hurt)", s)):
                    if (r["part"] and r["part"] in s.lower()) or (len([x for x in p["inj"] if not x["healed"]]) == 1 and (p_name in (subj, spk, other))):
                        r["healed"], r["treated_at"] = True, idx
    if subj and mode == "narr" and not hedged:
        p = person(led, subj)
        cm = CROSS.search(s)
        lm = LOC.search(s)
        if cm:
            land = clip(cm.group(2), 30).lower()
            p["where"], p["where_at"] = (f"at the {land}" if re.match(r"(?i)^(?:ran?|run|dash)", cm.group(1)) else f"on the far side of the {land}"), idx
        elif lm:
            p["where"], p["where_at"] = f"{lm.group(1).lower()} the {lm.group(2).lower()}", idx
        pm = POSTURE.search(s)
        if pm:
            p["posture"] = pm.group(1).lower()
        for m in HOLD.finditer(s):
            item = lemma(m.group(3))
            p["hold"][item] = (idx, clip(m.group(2).strip() + " " + item, 24))
        for m in DROP.finditer(s):
            item = lemma(m.group(3))
            p["hold"].pop(item, None)
    # --- plans, instructions, loose ends
    if mode == "speech" and not s.endswith("?") and subj:
        for m in INTENT.finditer(s):
            if hedged:
                break
            p = person(led, subj)
            p["intents"].append({"text": clip(m.group(1), 60), "at": idx, "done": False})
            p["intents"] = p["intents"][-4:]
    if role == "user" and mode == "speech" and not s.endswith("?"):
        am = ASK.match(s.strip('"“” '))
        if am and not hedged:
            led["asks"].append({"text": clip(am.group(1) + am.group(2), 70), "at": idx, "off": False})
            led["asks"] = led["asks"][-4:]
        if COUNTERMAND.search(s):
            for a in led["asks"]:
                a["off"] = True
    if mode == "narr":
        for m in UNEXPLAINED.finditer(s):
            led["open"].append({"kind": "unexplained", "text": clip(m.group(1), 50), "at": idx, "closed": False})
            led["open"] = led["open"][-4:]
    if EXPLAINED.search(s):
        for o in led["open"]:
            if o["kind"] == "unexplained" and not o["closed"] and idx >= o["at"] and not UNEXPLAINED.search(s):
                o["closed"] = True


def _corrections(led, text, idx, before, user, char):
    """The user took something back or fixed it. The wrong term is retired (no later reply may use it) and the right one is what counts."""
    plain = re.sub(r"\*[^*\n]*\*|\([^)\n]*\)", " ", text)
    plain = re.sub(r"\s+", " ", plain).strip()
    found = []
    for rx, order in ((COR1, (1, 2)), (COR2, (2, 1))):
        for m in rx.finditer(plain):
            new, old = clip(m.group(order[0]), 28).lower(), clip(m.group(order[1]), 28).lower()
            if new and old and new != old and not re.match(r"(?i)^(?:so|that|this|it|what|really|going|gonna|sure|right|true|funny|mad|like|sorry|ok|okay)\b", old):
                found.append((new, old))
    m = COR_NO.match(plain)
    if m and not found:
        new = clip(m.group(1), 28).lower()
        nn = _nps(new)
        if nn:
            cls = nn[0][1]
            last_char = next((x for x in reversed(before) if x.get("role") == "assistant"), None)
            prior_user = " ".join(str(x.get("content") or "") for x in before if x.get("role") == "user").lower()
            if last_char:
                for noun, c2, _a, _d, _s, _e in _nps(str(last_char.get("content") or "")):
                    if c2 == cls and noun != nn[0][0] and not re.search(r"\b" + re.escape(noun) + r"s?\b", prior_user):
                        found.append((nn[0][0], noun))
                        break
    for new, old in found:
        old_n = lemma(old.split()[-1])
        new_n = lemma(new.split()[-1])
        led["corr"].append({"new": new, "old": old, "at": idx})
        if old_n and old_n != new_n and old_n in CLASS:
            led["retired"].append(old_n)
        elif old and len(old) > 2:
            led["retired"].append(old)
    for m in DENY.finditer(plain):
        act = clip(m.group(1), 50)
        if re.match(r"(?i)^(?:know|think|care|mind|want|like|have to|need|see|remember|understand|understood|get it|really)\b", act):
            continue
        led["denied"].append({"text": act, "at": idx})
    if DENY2.search(plain):
        led["denied"].append({"text": "what happened the way the last message said", "at": idx})
    led["corr"] = led["corr"][-3:]
    led["denied"] = led["denied"][-3:]
    led["retired"] = list(dict.fromkeys(led["retired"]))[-4:]


def _finish(led, full, user, char):
    n = len(full or [])
    for k in list(led["ents"]):
        e = led["ents"][k]
        if k in led["retired"] and e["first"] >= 0 and not e["by"] == "user":
            e["state"] = "retired"
    led["asks"] = [a for a in led["asks"] if not a["off"] and n - a["at"] <= 14]
    led["open"] = [o for o in led["open"] if not o["closed"] and n - o["at"] <= 14]
    for p in led["people"].values():
        p["intents"] = [i for i in p["intents"] if n - i["at"] <= 12]
        p["inj"] = [r for r in p["inj"] if not (r["healed"] and n - r.get("treated_at", r["last"]) > 6)]
    threats = [e for e in led["ents"].values() if e["threat"] and e["state"] == "active"]
    hurt = any(not r["healed"] for p in led["people"].values() for r in p["inj"]) or any(p["down"] for p in led["people"].values())
    led["tension"] = 2 if threats else 1 if (hurt or led["open"]) else 0
    led["threats"] = [e["noun"] for e in threats]


# ------------------------------------------------------------------ facts by owner
def _facts(full, user, char, cast, group):
    """What each person said about themselves, kept apart by owner (the user's, the character's, the other characters')."""
    out = {}
    seen = set()
    for idx, m in enumerate(full or []):
        role = m.get("role")
        owner = user if role == "user" else (m.get("name") or char or "Character")
        text = re.sub(r"(?s)<think>.*?(?:</think>|$)", "", str(m.get("content") or ""))
        for mode, s in _segments(text, owner):
            if mode != "speech":
                continue
            s = re.sub(r"\s+", " ", s).strip(" \"“”")
            if len(s) < 8 or len(s) > 200 or s.endswith("?"):
                continue
            for part in re.split(r"(?<=[.!?])\s+", s):
                if SELF.search(part) and not TRANSIENT_SELF.search(part) and not THOUGHTLIKE.search(part) and re.match(r"(?i)^\W*(?:(?:and|but|so|well|yeah|no|oh|ah|hey|hi|hello|okay|ok|actually|honestly|yes)[,\s]+)*(?:i\b|i'|my\b|me\b)", part):
                    key = (owner, part.lower())
                    if key in seen:
                        continue
                    seen.add(key)
                    out.setdefault(owner, []).append({"text": clip(part, 110), "at": idx})
    return {k: v[-12:] for k, v in out.items()}


# ------------------------------------------------------------------ the prompt
def _inj_word(w):
    w = w.lower()
    for stem, word in (("twist", "twisted"), ("sprain", "sprained"), ("broke", "broken"), ("break", "broken"), ("broken", "broken"), ("crack", "cracked"), ("fractur", "fractured"), ("dislocat", "dislocated"),
                       ("gash", "gashed"), ("slash", "slashed"), ("bruis", "bruised"), ("burn", "burned"), ("scrap", "scraped"), ("graz", "grazed"), ("strain", "strained"), ("stab", "stabbed"),
                       ("bleed", "bleeding"), ("swol", "swollen"), ("swell", "swollen"), ("limp", "limping"), ("bit", "bitten"), ("gored", "gored"), ("trampled", "trampled"), ("wound", "wounded"),
                       ("injur", "injured"), ("hurt", "hurt"), ("throb", "throbbing"), ("ach", "aching"), ("sore", "sore"), ("numb", "numb"), ("cut", "cut"), ("shot", "shot")):
        if w.startswith(stem):
            return word
    return w


def _fmt_inj(r):
    return (f"{r['what'].split('/')[0]} {r['part']}".strip() if r["part"] else r["what"]) + (" (treated)" if r["healed"] else " (untreated)")


def block(led, user="", char="", query="", budget=950, asks=True):
    """The scene as it stands, for the prompt. '' when there is nothing to hold on to."""
    if not led:
        return ""
    U, C = US, CH
    L = []
    for c in led["corr"][-2:]:
        L.append(f"Corrected by {U}: it is {c['new']}, not {c['old']}. {c['old'].capitalize()} is wrong and is never used again; what {U} says now is what is true.")
    for d in led["denied"][-2:]:
        L.append(f"{U} says they did NOT: {d['text']}. Treat it as not having happened.")
    for noun in led["threats"][:2]:
        e = led["ents"][noun]
        desc = " ".join(e["adj"] + [noun])
        L.append(f"Threat: the {desc}" + (f" ({e['acts'][-1].strip()})" if e["acts"] and e["acts"][-1].strip() else "") + (f", {e['where']}" if e["where"] else "") +
                 " - it is still there and has not been dealt with. It stays the same creature: never swap it for another or add a second one.")
    for e in sorted((x for x in led["ents"].values() if x["cls"] in THREAT_FAMILY and not x["threat"] and x["state"] in ("dead", "gone", "calm", "contained") and x["first"] >= 0), key=lambda x: -x["last"])[:2]:
        L.append(f"The {' '.join(e['adj'] + [e['noun']])} is {'dead' if e['state'] == 'dead' else 'gone from the scene' if e['state'] == 'gone' else e['state']} now" + ("; it cannot act" if e["state"] == "dead" else "") + ".")
    who_line = []
    order = [user, char] + [k for k in led["people"] if k not in (user, char)]
    for name in order:
        p = led["people"].get(name)
        if not p:
            continue
        bits = []
        label = U if name == user else C if name == char else name
        if p["where"]:
            bits.append(f"is {p['where']}")
        if p["posture"]:
            bits.append(p["posture"])
        if p["down"]:
            bits.append("unconscious or down")
        inj = [r for r in p["inj"] if not r["healed"]] or []
        if inj:
            bits.append("hurt: " + ", ".join(_fmt_inj(r) for r in inj[:3]) + " - it still affects how they move and what they can do")
        tr = [r for r in p["inj"] if r["healed"]]
        if tr and not inj:
            bits.append("was hurt (" + ", ".join(_fmt_inj(r) for r in tr[:2]) + ")")
        if p["hold"]:
            bits.append("holding " + ", ".join(v[1] for v in list(p["hold"].values())[-2:]))
        if bits:
            who_line.append(f"{label}: " + "; ".join(bits) + ".")
    L += who_line
    for a in (led["asks"][-2:] if asks else []):
        L.append(f"{U} told {C}: \"{a['text']}\" - still in force unless {C} has a real reason to refuse (then {C} says so).")
    for name in (user, char):
        p = led["people"].get(name) or {}
        for i in p.get("intents", [])[-1:]:
            if not i["done"]:
                L.append(f"{U if name == user else C} said they will {i['text']} (not done yet).")
    for o in led["open"][-2:]:
        L.append(f"Unexplained so far: a {o['text']}. Do not explain it unless the story does.")
    others = [e for e in led["ents"].values() if e["first"] >= 0 and not e["threat"] and e["cls"] in ("weapon", "vehicle") and e["last"] >= led["n"] - 10][:3]
    if others and len(L) < 6:
        L.append("Things in play: " + ", ".join(" ".join(e["adj"][:1] + [e["noun"]]) + (f" ({e['where']})" if e["where"] else "") for e in others) + ".")
    if not L:
        return ""
    head = f"[Scene as it stands - all of this was established in the story. Stay consistent with it: do not swap, rename, move, heal or forget any of it, and do not add a new threat out of nowhere]"
    txt = head
    for ln in L:
        if len(txt) + len(ln) + 1 > budget and txt != head:
            break
        txt += "\n- " + ln
    return txt


def owners_block(led, user="", char="", query="", cap=5):
    """'Said about themselves' by owner, so one person's life is never handed to another. Relevant lines first, then the newest."""
    f = (led or {}).get("facts") or {}
    if not f:
        return ""
    qt = set(lx.terms(query or ""))
    out = ["[Who said what about themselves - each fact belongs to the person who said it; never give one person's life, job, home or family to another]"]
    for owner, items in f.items():
        label = f"{US} (the user)" if owner == user else f"{CH} (you)" if owner == char else owner
        ranked = sorted(items, key=lambda x: (-len(qt & set(lx.terms(x["text"]))), -x["at"]))[:cap]
        ranked.sort(key=lambda x: x["at"])
        out.append(f"{label}: " + " | ".join(x["text"] for x in ranked))
    return "\n".join(out) if len(out) > 1 else ""


# ------------------------------------------------------------------ checking a reply
HARD = {"scene_swap", "scene_retired", "scene_invented", "scene_dead_acts", "scene_injury", "scene_position"}
_ACT_WORDS = r"charg\w+|snort\w*|growl\w*|attack\w*|stand\w*|stood|rise[sn]?|rose|mov\w+|stir\w*|speak\w*|says?|said|laugh\w*|run\w*|ran|lung\w+|bellow\w*|roar\w*|glar\w*|stalk\w*|walk\w*|turn\w*|look\w*|stare\w*|pace\w*|paw\w*|hiss\w*"
_AGGR = re.compile(r"(?i)\b(?:aim(?:s|ed|ing)?|point(?:s|ed|ing)? (?:a|an|the|his|her) (?:gun|pistol|rifle|knife|blade)|circl\w+|prowl\w*|loom\w*|surround\w*|charg\w+|attack\w*|lung\w+|snarl\w*|growl\w*|bellow\w*|stalk\w*|bit(?:e|es|ing)?|gor(?:e|es|ed)|trampl\w+|hiss\w*|snap\w*|rear\w*|menac\w+|roar\w*|pounc\w+|bar(?:e|es|ed) (?:its|his|her) teeth|come[s]? (?:at|for|towards?)|advanc\w+)\b")
_VIGOROUS_LEG = re.compile(r"(?i)\b(?:run\w*|ran|sprint\w*|jog\w*|dash\w*|jump\w*|leap\w*|kick\w*|dance\w*|climb\w*|vault\w*|bound\w*|race[sd]?|racing|stride[sd]?|striding|march\w*|stand\w* (?:easily|tall|firmly))\b")
_VIGOROUS_ARM = re.compile(r"(?i)\b(?:lift\w*|carr(?:y|ies|ied|ying)|heav\w+|punch\w*|swing\w*|throw\w*|hurl\w*|grip\w*|grab\w*|haul\w*|drag\w*|pull\w* (?:you|him|her|them)|push\w*|hoist\w*|climb\w*)\b")
_EASE = re.compile(r"(?i)\b(?:winc\w*|limp\w*|hobbl\w*|despite|favou?r\w*|grit\w*|through the pain|gingerly|painfully|with difficulty|struggl\w*|awkward\w*|one-handed|good (?:arm|leg|hand)|other (?:arm|leg|hand)|cradl\w*|clutch\w*|holding (?:his|her|their) (?:arm|leg|wrist|ankle|side))\b")
_IDIOM = re.compile(r"(?i)\b(?:run\w* (?:a|an|his|her|their) (?:hand|hands|fingers?|eyes?|thumb|tongue|palm|finger)|run\w* (?:out of|low|late|dry|the (?:risk|show))|jump\w* (?:at the (?:chance|offer|opportunity)|to conclusions|the gun|in surprise|at (?:the|a) sound)|kick\w* (?:himself|herself|themselves|up a fuss|off)|climb\w* (?:the ladder of|out of (?:bed|a hole))|carr(?:y|ies|ied|ying) (?:on|out|a tune|himself|herself)|grab\w* (?:a bite|a seat|his attention|her attention|a chair|breakfast|lunch|a drink)|heav\w+ (?:a sigh|a breath)|pull\w* (?:a face|a smile|a chair))\b")
_OPP = {"inside": "outside", "outside": "inside", "behind": "in front of", "in front of": "behind", "above": "below", "below": "above", "on top of": "under", "under": "on top of"}


def _grounded(full, scenario, extra):
    t = " ".join(str(m.get("content") or "") for m in (full or [])) + " " + str(scenario or "") + " " + " ".join(extra or [])
    return {lemma(w) for w in re.findall(r"[a-zA-Z]+", t.lower()) if lemma(w) in CLASS}


def _sentences(text):
    out = []
    t = str(text or "")
    for m in _STAR.finditer(t):
        out += [("narr", s.strip()) for s in _SENT.split(m.group(1)) if s.strip()]
    rest = _STAR.sub(" ", t)
    out += [("speech", s.strip()) for s in _SENT.split(rest) if s.strip()]
    return out


def check(text, led, ctx=None):
    """Read a finished reply against the scene. -> [(rule, note)]. Deliberately conservative: only clear contradictions."""
    return [(r, n) for r, n, _ in check_full(text, led, ctx)]


def check_full(text, led, ctx=None):
    """check() with the offending word as a third item: [(rule, note, noun or None)]."""
    ctx = ctx or {}
    out = []
    if not led or not str(text or "").strip():
        return out
    user, char = ctx.get("user") or led.get("user") or "the user", ctx.get("char") or led.get("char") or "the character"
    grounded = ctx.get("grounded")
    if grounded is None:
        grounded = _grounded(ctx.get("full"), ctx.get("scenario"), ctx.get("extra"))
    allowed = {lemma(a.lower()) for a in (ctx.get("allow") or [])}
    sents = _sentences(text)
    active = [led["ents"][n] for n in led["threats"] if n in led["ents"]]
    # 1. a word the user took back
    for r in led["retired"]:
        rx = re.compile(r"(?i)\b" + re.escape(r) + r"(?:s|es)?\b")
        hit = next((s for _, s in sents if rx.search(s) and not re.search(r"(?i)\b(?:not|no|never|isn'?t|wasn'?t|rather than|instead of)\s+(?:a |an |the )?(?:\w+\s+)?" + re.escape(r), s)), None)
        if hit:
            new = next((c["new"] for c in led["corr"] if lemma(c["old"].split()[-1]) == r or c["old"] == r), "")
            out.append(("scene_retired", f"{user} corrected this: it is {new or 'not ' + r}, not {r}. Never write '{r}' for it again; keep it exactly as {user} said now.", r))
            break
    # 2. a creature or threat swapped for another, or a new one out of nowhere
    seen_new = []
    for mode, s in sents:
        hedge = bool(HEDGE.search(s)) if mode == "speech" else bool(re.search(r"(?i)\b(?:like a|as if|as though|rather than|instead of|not a|no |never|what if|imagine)\b", s))
        if hedge:
            continue
        for noun, cls, adj, det, a, b in _nps(s):
            if cls not in THREAT_FAMILY or noun in grounded or noun in allowed or noun in seen_new:
                continue
            seen_new.append(noun)
            aggressive = bool(_AGGR.search(s[b:b + 60]) or _AGGR.search(s[max(0, a - 40):a]))
            if not aggressive:
                continue            # a crow on the fence or a cat on the step is texture, not a replacement threat
            if active and noun not in led["threats"]:
                t = active[0]
                out.append(("scene_swap", f"The threat in this scene is the {' '.join(t['adj'] + [t['noun']])}, not a {noun}. Do not replace it or add a {noun}; keep it the same {t['noun']} and let it act as before.", noun))
            else:
                out.append(("scene_invented", f"A {noun} has never been in this scene. Do not introduce a new creature or attacker out of nowhere; build on what is already here.", noun))
            break
    # 3. something that is dead acts
    for e in led["ents"].values():
        if e["dead"] and e["cls"] in THREAT_FAMILY:
            rx = re.compile(r"(?i)\bthe\s+(?:\w+\s+){0,2}" + re.escape(e["noun"]) + r"(?:s)?\s+(?:\w+ly\s+)?(?:" + _ACT_WORDS + r")\b")
            for mode, s in sents:
                if rx.search(s) and not re.search(r"(?i)\b(?:corpse|body|carcass|lifeless|lies|lay|lying|still|dead|memory|remember)\b", s):
                    out.append(("scene_dead_acts", f"The {e['noun']} is dead. It cannot move, charge or act; write what the others do about it instead.", e["noun"]))
                    break
    # 4. the character's own injury ignored, 5. in two places at once
    cp = led["people"].get(char) or {}
    narr = [s for m_, s in sents if m_ == "narr"]
    for r in cp.get("inj", []):
        if r["healed"] or not r["part"]:
            continue
        rx = _VIGOROUS_LEG if r["part"] in LEGS else _VIGOROUS_ARM if r["part"] in ARMS else None
        if not rx:
            continue
        for s in narr:
            if re.match(r"(?i)^\W*(?:" + re.escape(_first(char)) + r"|she|he|they)\b", s) and rx.search(_IDIOM.sub(" ", s)) and not _EASE.search(s):
                out.append(("scene_injury", f"{char} has a {r['what'].split('/')[0]} {r['part']} that is still untreated. It shows in what {char} does: no running, lifting or climbing as if nothing were wrong, unless they push through the pain.", None))
                break
        if out and out[-1][0] == "scene_injury":
            break
    cw = cp.get("where") or ""
    mm = re.match(r"(?i)^(inside|outside|behind|in front of|above|below|on top of|under) the (\w+)", cw)
    if mm and cw and cp.get("where_at", -1) >= led["n"] - 8:
        rel, land = mm.group(1).lower(), mm.group(2).lower()
        opp = _OPP.get(rel)
        for s in narr:
            if opp and re.match(r"(?i)^\W*(?:" + re.escape(_first(char)) + r"|she|he|they)\b", s) and re.search(r"(?i)\b(?:stays?|stood|stands?|waits?|remains?|is|sits?|crouch\w*|kneels?)\b[^.]{0,25}\b" + re.escape(opp) + r"\s+the\s+" + re.escape(land) + r"\b", s):
                out.append(("scene_position", f"{char} is {cw} and has not moved from there; do not put {char} {opp} the {land} unless the move is written.", None))
                break
    return out


def hold(led):
    """Does the scene need the engine to stay quiet (no random events, jokes, topic drifts or invented weather)? -> (bool, why)"""
    if not led:
        return False, ""
    if led["threats"]:
        return True, "a threat is active"
    if any(not r["healed"] for p in led["people"].values() for r in p["inj"]) or any(p["down"] for p in led["people"].values()):
        return True, "someone is hurt"
    if led["corr"] and led["n"] - led["corr"][-1]["at"] <= 2:
        return True, "the user just corrected something"
    if led["open"]:
        return True, "something is unexplained"
    return False, ""


def tone(led):
    """A tone that fits the state of the scene, or '' to leave the choice alone."""
    if not led:
        return ""
    if led["threats"]:
        return "urgent"
    if any(not r["healed"] for p in led["people"].values() for r in p["inj"]) or any(p["down"] for p in led["people"].values()):
        return "concerned"
    return ""


def repair(text, issues):
    """Cut the sentences that carry a swapped, invented or retired word, when enough of the reply is left. Contradictions about injuries and positions
    cannot be cut out by word and need a new generation."""
    from .rp import validate
    nouns = [n for r, _, n in issues if n and r in ("scene_swap", "scene_retired", "scene_invented", "scene_dead_acts")]
    if not nouns:
        return text
    rx = re.compile(r"(?i)\b(?:" + "|".join(re.escape(n) for n in nouns) + r")(?:s|es)?\b")
    new, n = validate._cut(text, lambda kind, sent: bool(rx.search(sent)))
    return new if n and validate._words(new) >= 4 else text


def still(text, issue):
    """Does this issue still stand in the (repaired) text?"""
    r, _, n = issue
    if not n:
        return True
    return bool(re.search(r"(?i)\b" + re.escape(n) + r"(?:s|es)?\b", text or ""))
