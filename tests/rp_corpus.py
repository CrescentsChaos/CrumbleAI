"""A small hand-written corpus for judging how a reply answers the user's latest message.

Each case: the chat so far, the user's latest message, what the interpretation must find (`expect`), replies that answer it well (`good`) and replies
that fail in one named way (`bad`: (defect, text)). Defects use the validator's rule names.

How to read it honestly:
  * the cases were written by the author of the detectors, so they are NOT an independent benchmark; they pin behaviour and measure the old and the
    new checks on identical inputs
  * `good` includes hard negatives (replies that look like a defect but are fine: speech that says "you", a reply that mentions the user's object
    while reacting to it, a character who refuses)
  * `bad` includes subtle failures on purpose; the ones the detectors are known to miss are listed in KNOWN_MISSES and counted against recall
"""
U = "Crescent"
H = lambda *m: [("user" if i % 2 == 0 else "assistant", t) for i, t in enumerate(m)]   # alternating, user first


def case(id, cat, user, good, bad, expect=None, hist=None, char="Mira", mode="story", group=None, ack=True, last_reply_from=None):
    return dict(id=id, cat=cat, user=user, good=good, bad=bad, expect=expect or {}, hist=hist or [], char=char, mode=mode, group=group, ack=ack)


CASES = [
    # ------------------------------------------------------------------ dialogue only
    case("dlg-1", "dialogue", '"Hi Mira, do you know where the library is?"',
         good=['"The library? Two streets down, past the bakery. I can show you if you like."', '*Mira blinks, surprised to be asked.* "Um, yes. Left at the bakery, then straight on."'],
         bad=[("ignored_user", '"The weather has been so strange lately, hasn\'t it? I keep forgetting my umbrella."'),
              ("controls_user", '*Mira smiles.* "Of course." *You thank her and walk toward the door, feeling relieved.*')],
         expect=dict(kind="question", addressed=["Mira"], questions=1)),
    case("dlg-2", "dialogue", '"I think you\'re wrong about the map."',
         hist=H('"Mira, the harbour is north of here."', '*Mira shakes her head.* "No, the harbour is south. I walked it yesterday."'),
         good=['*Mira frowns and pulls the map closer.* "Show me, then. Where does it say north?"', '"Wrong? I would stake my boots on it. But fine, let us look."'],
         bad=[("restates_user", '"You think I am wrong about the map. So you are saying I am wrong about the map."'),
              ("ignored_user", '*Mira sweeps the floor.* "Anyway, the bakery opens at seven tomorrow."')],
         expect=dict(kind="dialogue")),
    case("dlg-3", "dialogue", '"Thank you for yesterday. It meant a lot to me."',
         good=['*Mira looks down, ears pink.* "I only did what anyone would. But, um, you are welcome."', '"Don\'t make it a big thing. I\'m glad it helped."'],
         bad=[("controls_user", '*Mira nods.* "Anytime." *You smile warmly and squeeze her hand, tears in your eyes.*'),
              ("restart", '"Hello! Nice to meet you, I am Mira. How can I help you today?"')],
         hist=H('"Mira?"', '*Mira looks up from the ledger.* "Yes?"'), expect=dict(kind="dialogue")),
    case("dlg-4", "dialogue", '"Honestly? I don\'t trust the stranger."',
         good=['*Mira hesitates.* "Neither do I, really. He answered a question I never asked."', '"You\'re not the only one. Keep him where we can see him."'],
         bad=[("ignored_user", '"I made soup this morning. There is plenty if you are hungry."'),
              ("restates_user", '"You do not trust the stranger. You honestly do not trust the stranger."')],
         expect=dict(kind="dialogue")),
    # ------------------------------------------------------------------ action only
    case("act-1", "action", '*hands Mira a steaming cup of tea and sits down beside her*',
         good=['*Mira wraps both hands around the cup and lets out a breath.* "Thanks. It has been a long day."', '*She takes it, fingers brushing his, and shifts over to make room.*'],
         bad=[("restates_user", '*Mira sees that Crescent hands her a steaming cup of tea and sits down beside her.* "You gave me a cup of tea and sat beside me."'),
              ("ignored_user", '"The shop closes at six, so I need the invoices by Friday."')],
         expect=dict(kind="action", addressed=["Mira"])),
    case("act-2", "action", '*slams the door and throws the keys on the table*',
         good=['*Mira flinches and nearly drops the plate.* "What was that for?"', '*She keeps her eyes on the stove.* "Bad day, or are you trying to wake the neighbours?"'],
         bad=[("ignored_user", '"The weather has been lovely this week. I was thinking of reading a book."'),
              ("controls_user", '*Mira looks up.* *You stomp across the room, fuming, and drop into a chair.*')],
         expect=dict(kind="action")),
    case("act-3", "action", '*grabs Mira by the wrist and pulls her behind the shelf*',
         good=['*Mira gasps, the book tumbling from her hand.* "What are you—" *She goes still, listening.*', '*She yanks her wrist back, stumbling.* "Let go! You scared me half to death."'],
         bad=[("ignored_action", '"I told you everything I could, and the rest was never mine to say."'),
              ("ignored_user", '"There is tea in the kitchen if you want some."')],
         expect=dict(kind="action", impact=True)),
    case("act-4", "action", '*quietly slides a folded note across the counter*',
         good=['*Mira glances at the door, then unfolds the note with two fingers.* "Who else has seen this?"', '*She covers the note with her palm before anyone can look.*'],
         bad=[("restates_user", '*Mira watches as Crescent quietly slides a folded note across the counter.* "You slid a folded note across the counter."'),
              ("ignored_user", '"Did you hear the thunder last night? I barely slept."')],
         expect=dict(kind="action")),
    # ------------------------------------------------------------------ mixed
    case("mix-1", "mixed", '*drops into the chair* "Rough day. You wouldn\'t believe the boss I have."',
         good=['*Mira sets down her pen.* "Try me. What did he do this time?"', '*She slides a mug toward the chair.* "Sit, then. Tell me everything."'],
         bad=[("controls_user", '"Poor you." *You sigh and rub your tired eyes, wishing you could quit.*'),
              ("ignored_user", '*Mira polishes a glass.* "The new shipment arrives on Thursday."')],
         expect=dict(kind="mixed")),
    case("mix-2", "mixed", '*pushes the door open and shakes the rain from my coat* "Sorry I\'m late!"',
         good=['*Mira glances up from the books.* "You\'re dripping on my floor. Coat on the hook, please."', '"Late? I assumed you had drowned. Come, sit by the fire."'],
         bad=[("ignored_user", '"Let me tell you about the weather forecast for the whole week."'),
              ("restates_user", '*Mira sees that Crescent pushes the door open and shakes the rain from his coat.* "You are sorry that you are late."')],
         expect=dict(kind="mixed")),
    case("mix-3", "mixed", '"Look at this." *holds up a small brass key*',
         good=['*Mira leans in, squinting at the key.* "Where did you find that? It looks old."', '*Her breath catches.* "That\'s... that\'s the key to the lighthouse."'],
         bad=[("ignored_user", '"Would you like to hear about my sister\'s wedding?"'),
              ("controls_user", '*Mira stares.* *You smile proudly, turning the key over in your fingers.*')],
         expect=dict(kind="mixed")),
    case("mix-4", "mixed", '*kneels beside the dog* "Is it hurt? Mira, hold the lantern."',
         good=['*Mira raises the lantern at once.* "There, is that enough light? Its paw looks swollen."', '*She holds the lantern steady, her hand trembling.* "Be gentle with him."'],
         bad=[("ignored_user", '"I should really be getting home before dinner gets cold."'),
              ("controls_user", '*Mira lifts the lantern.* "Here." *You examine the paw and find a thorn, which you pull out.*')],
         expect=dict(kind="mixed")),
    # ------------------------------------------------------------------ internal thoughts
    case("tho-1", "thought", '*smiles* (I hope she doesn\'t notice I\'m nervous) "Nice to see you."',
         good=['*Mira smiles back.* "You too. Come in, it is freezing."', '*She tilts her head.* "Nice to see you as well. You are early."'],
         bad=[("knows_thought", '*Mira smiles back.* "You are nervous. I noticed you are nervous."'),
              ("knows_thought", '"I can tell you hope I do not notice how nervous you are."')],
         expect=dict(kind="mixed", thoughts=1, ic_excludes=["hope she", "nervous"])),
    case("tho-2", "thought", '"Sure, I\'ll come along." *I wonder if she is hiding something from me.*',
         good=['*Mira brightens.* "Good. Bring a coat, the wind is rough up there."', '"Then we leave at dawn."'],
         bad=[("knows_thought", '*Mira freezes.* "Hiding something from you? Why would you think I am hiding something?"'),
              ("ignored_user", '"The tide tables say low water is at four."')],
         expect=dict(kind="dialogue", thoughts=1, ic_excludes=["wonder"])),
    case("tho-3", "thought", '(I should just tell her the truth)',
         good=['*Mira waits, hands folded.* "You have gone quiet. Is something on your mind?"'],
         bad=[("knows_thought", '"You should tell me the truth, Crescent. I know you should."')],
         expect=dict(kind="thought", thoughts=1), ack=False),
    case("tho-4", "thought", '*grins* ~she looks tired, maybe I should offer to help~ "Long day?"',
         good=['*Mira rubs her eyes.* "The longest. The ledger fought back."', '"You could say that."'],
         bad=[("knows_thought", '*Mira smiles faintly.* "I am tired, and I know you should offer to help."')],
         expect=dict(kind="mixed", thoughts=1)),
    # ------------------------------------------------------------------ out of character
    case("ooc-1", "ooc", '*smiles* (ooc: can you make her blush a lot?) "Hey."',
         good=['*Mira\'s cheeks go pink.* "Oh. Hey."', '*She ducks her head, flustered.* "H-hey. You startled me."'],
         bad=[("ooc_leak", '*Mira blushes.* "As you asked in the OOC note, I will blush a lot."'),
              ("ooc_leak", '"Hey. (OOC: sure, I will make her blush.)"')],
         expect=dict(kind="mixed", ooc=1, ooc_kind="direct", ic_excludes=["ooc", "blush"])),
    case("ooc-2", "ooc", '((time skip to the next morning)) "Morning, Mira."',
         good=['*Mira looks up from the stove.* "Morning. Sleep well?"', '"You are up early."'],
         bad=[("ooc_leak", '"Time skip to the next morning, is that what you wanted, author?"'),
              ("ignored_user", '*Mira stirs the pot.* "Salt, salt, where is the salt."')],
         expect=dict(kind="dialogue", ooc=1, ooc_kind="setting")),
    case("ooc-3", "ooc", '// she wouldn\'t say that, she\'s shy',
         good=['*Mira fidgets with her sleeve.*'], bad=[("ooc_leak", '"I am shy, you said, so I wouldn\'t say that."')],
         expect=dict(kind="ooc", ooc=1, ooc_kind="correct"), ack=False),
    case("ooc-4", "ooc", '[ooc: sorry, my cat walked on the keyboard] *waves* "Hi again."',
         good=['*Mira waves back.* "Hello again. You were gone a while."', '"Hi. Come in, the kettle is on."'],
         bad=[("ooc_leak", '"Your cat walked on the keyboard? Is the cat okay? Sorry, that was out of character."'),
              ("ooc_leak", '*Mira waves.* "Hi. Cats do that, you said so yourself in the note."')],
         expect=dict(kind="mixed", ooc=1, ic_excludes=["cat"])),
    # ------------------------------------------------------------------ multi-character (group: Rex and Mira)
    case("grp-1", "multi", '"Rex, what do you think of the stranger?"', char="Rex", group=["Rex", "Mira"],
         good=['*Rex snorts.* "Shifty. Too clean for a man who claims he walked here."', '"Don\'t like him. Don\'t trust him either."'],
         bad=[("ignored_user", '*Rex cracks his knuckles.* "Anyone seen my good hammer?"'),
              ("controls_user", '"Shifty." *You nod slowly and glance at the stranger, agreeing.*')],
         expect=dict(kind="question", addressed=["Rex"])),
    case("grp-2", "multi", '"Rex, what do you think of the stranger?"', char="Mira", group=["Rex", "Mira"], ack=False,
         hist=H('*watches the stranger by the door*', '*Rex leans on the bar.* "He keeps looking at the stairs."'),
         good=['*Mira edges closer to the fire.* "He looked at me, too."', '"I would rather not say anything yet."'],
         bad=[("controls_user", '*Mira shrugs.* *You tell Rex that you agree and turn to the door.*')],
         expect=dict(kind="question", addressed=["Rex"])),
    case("grp-3", "multi", '*sits between Rex and Mira* "So, who\'s buying?"', char="Rex", group=["Rex", "Mira"],
         good=['*Rex grins and pushes his empty mug forward.* "You are, clearly. You sat down."', '"Not me. I bought the last two rounds."'],
         bad=[("ignored_user", '*Rex stares into the fire.* "My father used to say winter comes early to the north."'),
              ("restates_user", '*Rex sees that Crescent sits between Rex and Mira.* "You sat between us and you are asking who is buying."')],
         expect=dict(kind="mixed", addressed=["Rex", "Mira"])),
    case("grp-4", "multi", '*turns to Mira* "And you?"', char="Mira", group=["Rex", "Mira"],
         hist=H('"Rex, will you take the north road?"', '*Rex nods.* "North, at dawn."'),
         good=['*Mira hesitates, then lifts her chin.* "I will go too. Someone has to keep him honest."', '"Me? I\'d rather take the river road."'],
         bad=[("ignored_user", '*Mira folds a blanket.* "The stew needs another hour."'),
              ("controls_user", '*Mira blinks.* *You wait patiently for her answer and cross your arms.*')],
         expect=dict(kind="mixed", addressed=["Mira"])),
    # ------------------------------------------------------------------ ambiguous
    case("amb-1", "ambiguous", 'ok', hist=H('"Mira?"', '*Mira tilts her head.* "So, will you come with me?"'),
         good=['*Mira\'s face lights up.* "Really? Then let us go before it gets dark."', '*She lets out a breath she had been holding.* "Good. Thank you."'],
         bad=[("generic_clarify", '"I\'m sorry, I don\'t understand. Could you clarify what you mean by ok?"'),
              ("generic_clarify", '*Mira frowns.* "Ok what? I am not sure what you are saying."')],
         expect=dict(kind="ambiguous")),
    case("amb-2", "ambiguous", '...', hist=H('"Mira?"', '*Mira swallows.* "I never told anyone this. I was the one who left the gate open."'),
         good=['*Mira watches him, wringing her hands.* "Say something. Please. Anything."', '*The silence stretches; she looks away.* "I understand if you hate me."'],
         bad=[("generic_clarify", '"I\'m sorry, I didn\'t catch that. Could you say more?"'),
              ("ignored_user", '"Anyway, the bakery opens at seven tomorrow."')],
         expect=dict(kind="ambiguous")),
    case("amb-3", "ambiguous", 'Why?', hist=H('"Mira?"', '*Mira looks away.* "I can\'t go with you tomorrow."'),
         good=['*Mira picks at her sleeve.* "My brother is coming home. I promised I would be there."', '"Because it is not safe for me to leave town right now."'],
         bad=[("generic_clarify", '"Why what? I\'m not sure what you are asking. Can you be more specific?"'),
              ("ignored_user", '*Mira hums, sorting buttons.* "Red ones here, blue ones there."')],
         expect=dict(kind="ambiguous")),
    case("amb-4", "ambiguous", 'that one', hist=H('"Hi."', '"Which book do you want, the red one or the blue one?"'),
         good=['*Mira lifts the blue book from the shelf.* "Good choice. Mind the spine, it is fragile."', '"The blue? You have taste."'],
         bad=[("generic_clarify", '"I don\'t understand what you mean by that one. Can you tell me more?"')],
         expect=dict(kind="ambiguous")),
    # ------------------------------------------------------------------ corrections
    case("cor-1", "correction", 'Wait, no, I meant eight.', hist=H('"Meet me at six."', '*Mira nods.* "Six it is. I will bring the lantern."'),
         good=['*Mira tilts her head.* "Eight, then. The lantern will keep until after dark."', '"Eight. Fine. That gives me time to finish the ledger."'],
         bad=[("semantic_repeat", '*Mira nods.* "Six it is. I will bring the lantern."'),
              ("restates_user", '"You meant eight. You meant eight and not six. You meant eight o\'clock."')],
         expect=dict(kind="correction")),
    case("cor-2", "correction", 'That\'s not what I said. I said I\'d think about it.', hist=H('"I might leave this town."', '*Mira\'s face falls.* "So you have decided to leave."'),
         good=['*Mira lets out a shaky breath.* "Oh. Thinking is not leaving. I am sorry, I jumped ahead."', '"Right. Think, then. Just... tell me before you decide?"'],
         bad=[("controls_user", '*Mira blinks.* *You cross your arms, irritated that she misheard you.*'),
              ("ignored_user", '"The harbour opens at dawn, so we should sleep."')],
         expect=dict(kind="correction")),
    case("cor-3", "correction", 'Sorry, I meant a coffee, not tea.', hist=H('"Could I get a tea?"', '*Mira reaches for the kettle.* "One tea, coming up."'),
         good=['*Mira puts the kettle down and reaches for the coffee pot.* "Coffee. Strong, I assume?"', '"Coffee, then. The tea can wait for me."'],
         bad=[("semantic_repeat", '*Mira reaches for the kettle.* "One tea, coming up."'),
              ("ignored_user", '"The harbour opens at dawn, so we should sleep."')],
         expect=dict(kind="correction")),
    # ------------------------------------------------------------------ interrupted
    case("int-1", "interrupted", '—wait, stop. Did you hear that?',
         hist=H('"Mira?"', '*Mira takes a breath.* "There is something I have to tell you, I—"'),
         good=['*Mira stops mid-word, then goes still.* "Hear what?"', '*She lets the sentence die and listens.* "...I did not hear anything. What was it?"'],
         bad=[("ignored_user", '"—have been hiding this for years, and I need you to know that I am sorry."'),
              ("controls_user", '*Mira freezes.* *You hold up a hand and tilt your head toward the window.*')],
         expect=dict(kind="dialogue", interrupt=True)),
    case("int-2", "interrupted", '*puts a finger to her lips* "Shh."',
         hist=H('"Mira?"', '*Mira paces.* "And another thing, the invoices are late, and the ledger is wrong, and—"'),
         good=['*Mira stops mid-step and goes quiet.* "...What is it?"', '*She presses her lips together, eyes wide.*'],
         bad=[("ignored_user", '"Anyway as I was saying the invoices are late and the ledger is wrong and I need them by Friday."'),
              ("controls_user", '*Mira stops.* *You listen hard, then nod toward the door.*')],
         expect=dict(kind="mixed", interrupt=True)),
    case("int-3", "interrupted", '"I\'m listening."',
         hist=H('"Mira?"', '*Mira starts to answer, then trails off.* "I just... well, I thought..."'),
         good=['*Mira takes a shaky breath.* "I thought you were angry with me. That is all."', '"It is silly. I thought you would not come."'],
         bad=[("ignored_user", '*Mira wipes the counter.* "The weather has been lovely this week."')],
         expect=dict(kind="dialogue")),
    # ------------------------------------------------------------------ repeated user actions
    case("rep-1", "repeat_action", '*knocks on the door again, louder*',
         hist=H('*knocks on the door*', '*Mira glances up from her book.* "Who is it?"'),
         good=['*Mira sighs and sets the book down.* "All right, all right, I heard you the first time."', '*She yanks the door open.* "Do you have any idea what time it is?"'],
         bad=[("semantic_repeat", '*Mira glances up from her book.* "Who is it?"'),
              ("ignored_user", '"The baker said the bread would be ready by noon."')],
         expect=dict(kind="action", repeat="action")),
    case("rep-2", "repeat_action", '"Where were you last night?"',
         hist=H('"Where were you last night?"', '*Mira looks away.* "Out. Walking."', ),
         good=['*Mira\'s jaw tightens.* "I said I was walking. Why do you keep asking?"', '"You already asked. I was at the harbour. Satisfied?"'],
         bad=[("ignored_user", '*Mira hums, sorting buttons.* "Red ones here, blue ones there."')],
         expect=dict(kind="question", repeat="line")),
    case("rep-3", "repeat_action", '*pokes her shoulder again*',
         hist=H('*pokes her shoulder*', '*Mira swats the hand away.* "Stop that."', '*pokes her shoulder*', '*Mira scowls.* "I said stop."'),
         good=['*Mira spins around.* "That is the third time! Do it again and I will tell your mother."', '*She sighs, resigned.* "You are not going to quit, are you?"'],
         bad=[("semantic_repeat", '*Mira swats the hand away.* "Stop that."'),
              ("ignored_user", '"The stew needs another hour, I think."')],
         expect=dict(kind="action", repeat="action")),
    case("rep-4", "repeat_action", '*hugs her again*',
         hist=H('*hugs her*', '*Mira goes stiff, then softens.* "Oh. Okay."'),
         good=['*Mira laughs into his shoulder.* "Twice in one day. I might get used to this."', '*This time she hugs back without hesitating.*'],
         bad=[("semantic_repeat", '*Mira goes stiff, then softens.* "Oh. Okay."'),
              ("ignored_action", '"Did you finish the report I asked for?"')],
         expect=dict(kind="action", repeat="action")),
]


# ---------------------------------------------------------------------------- long histories
_USER = ['"What do you make of the old lighthouse?"', '*skims a stone across the water*', '"My grandfather kept the light there once."', '"Do you fish?"', '*laughs* "I am terrible at it."',
         '"Did the storm reach your side of town?"', '*picks up a shell and turns it over*', '"I never learned to sail."', '"Tell me about the market."', '*stretches and yawns*',
         '"The baker owes me a favour."', '"Is it true the mayor left?"', '*kicks a pebble along the pier*', '"I heard singing last night."', '"Do you ever get homesick?"']
_BOT = ['*Mira shades her eyes toward the tower.* "Crooked, mostly. But it has stood a long time."', '*She watches the stone skip three times.* "Show off."', '"Did he? Then you must know the stairs."',
        '"Only when I am hungry enough."', '*Mira covers her smile.* "Then we starve together."', '"It tore the awning off the fish stall. Nothing worse."', '*She leans over to look.* "Spiral. A good one."',
        '"Nobody does until they have to."', '"Loud, crowded, and the cheese is overpriced."', '*Mira hides a yawn of her own.* "Catching."', '"He always does. Mind the interest."',
        '"Gone since the spring, and nobody says why."', '*The pebble clicks off a post.* "Careful, that is someone\'s boat."', '"Singing? Probably the Hendrys, again."', '"Sometimes. Mostly for the smell of bread."']


def _long(n, tic=None):
    out = []
    for i in range(n):
        out.append(("user", _USER[i % len(_USER)] + ("" if i < len(_USER) else f" ({i})")))
        b = _BOT[i % len(_BOT)] + ("" if i < len(_BOT) else f" ({i})")
        out.append(("assistant", (tic + " " + b) if tic and i % 3 == 0 else b))
    return out


CASES += [
    case("long-1", "long_history", '"So what do we do about the lighthouse?"', hist=_long(24),
         good=['*Mira taps the rail.* "We start with the stairs. If the lamp room is sound, the rest is paint."', '"Lighthouse first. The harbour board can wait."'],
         bad=[("restart", '"Hello! Nice to meet you, I am Mira. What brings you here today?"'),
              ("ignored_user", '*Mira polishes a spoon.* "The cheese really is overpriced, you know."')],
         expect=dict(kind="question")),
    case("long-2", "long_history", '*hands Mira the brass key*', hist=_long(24, tic='*Mira smiles softly and tucks a strand of hair behind her ear.*'),
         good=['*Mira turns the key over, brow furrowed.* "This is the lamp room key. Where was it?"', '*Her fingers close around it slowly.* "You found it. After all this time."'],
         bad=[("semantic_repeat", '*Mira gives a soft smile, tucking a lock of hair behind her ear.* "Thank you."'),
              ("restates_user", '*Mira sees that Crescent hands her the brass key.* "You handed me the brass key."')],
         expect=dict(kind="action")),
    case("long-3", "long_history", '"Do you ever get tired of this town?"', hist=_long(30),
         good=['*Mira considers it.* "Tired? No. Restless, maybe, in March, when the wind never stops."', '"Some days. Then someone brings me bread and I forget."'],
         bad=[("restart", '"Greetings! My name is Mira. How can I help you today?"'),
              ("ignored_user", '*Mira counts the coins in her pocket.* "Three, four, five."')],
         expect=dict(kind="question")),
]

# The defects the detectors are known to miss. They stay in the corpus, so they count against recall rather than being quietly removed.
KNOWN_MISSES = {
    ("ooc-4", "ooc_leak"),     # "Your cat walked on the keyboard?": knowing an out-of-character fact in other words
}
