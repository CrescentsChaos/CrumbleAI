"""Roleplay reliability: the scene ledger, the checks that read a reply against it, the engine gates, the question-answer check, and the whole pipeline.

Held-out sets (tools.answer_eval.HELDOUT) were written after the rules were tuned on the first set and run once before anything else changed.
"""
import re
import time
import unittest

from tests import helpers as h
from crumble import ambience, director, scene
from crumble.llm import generate_reply
from crumble.recall import extract as rx
from crumble.rp import answer, validate
from crumble.story import tension
from tools import answer_eval

U, C = "Tonoy", "Rex"


def chat(*lines):
    """('u', text) / ('a', text) -> history."""
    return [{"role": "user", "content": t} if r == "u" else {"role": "assistant", "content": t, "name": C} for r, t in lines]


BULL = chat(("u", "*I climb over the fence into the pasture, scanning for the missing calf.* The farm is quiet. I see a huge black bull near the old oak. Brutus hates strangers."),
            ("a", "*Rex follows, boots sinking into mud.* A bull? Careful, Tonoy."),
            ("u", "*The bull snorts and paws the ground, then charges straight at us!* Run!"),
            ("a", "*Rex grabs your sleeve and drags you toward the fence, the bull thundering behind.* Move, move!"),
            ("u", "*I vault the fence but twist my ankle on landing.* My ankle! I think it's sprained."),
            ("a", "*Rex hauls himself over, the bull slamming into the rails. He draws a knife and holds it low.* Can you walk?"))


def led(hist=BULL):
    return scene.derive(hist, U, C)


# ------------------------------------------------------------------ the ledger
class LedgerTests(unittest.TestCase):
    def test_a_charging_creature_is_a_threat_with_its_own_name(self):
        l = led()
        self.assertEqual(l["threats"], ["bull"])
        e = l["ents"]["bull"]
        self.assertEqual((e["state"], e["by"]), ("active", "user"))
        self.assertIn("huge", e["adj"])
        self.assertEqual(l["tension"], 2)

    def test_injuries_positions_and_held_items_are_tracked_per_person(self):
        l = led()
        u, c = l["people"][U], l["people"][C]
        self.assertEqual([(r["part"], r["what"], r["healed"]) for r in u["inj"]], [("ankle", "twisted", False)])
        self.assertIn("fence", u["where"])
        self.assertIn("knife", c["hold"])

    def test_a_threat_stops_being_one_when_it_is_dealt_with(self):
        for end, state in (("*The bull stops moving, dead in the mud.*", "dead"), ("*The bull gives up and trots off across the pasture.*", "gone"), ("*Rex locks the bull in the pen and chains the gate.*", "contained")):
            l = led(BULL + chat(("u", end)))
            self.assertEqual(l["threats"], [], end)
            self.assertEqual(l["ents"]["bull"]["state"], state, end)

    def test_treatment_marks_an_injury_treated(self):
        l = led(BULL + chat(("u", "*Rex wraps a bandage around my twisted ankle and splints it.*")))
        self.assertTrue(l["people"][U]["inj"][0]["healed"])

    def test_an_injury_is_not_invented_from_negations_or_hypotheticals(self):
        l = led(chat(("u", "I almost twisted my ankle but caught myself. Imagine if I had broken my leg!"), ("a", "*Rex laughs.* Lucky. It could have hurt your wrist too.")))
        self.assertEqual(l["people"].get(U, {}).get("inj", []), [])
        self.assertEqual(l["people"].get(C, {}).get("inj", []), [])

    def test_words_are_not_mistaken_for_things(self):
        l = led(chat(("u", "*Rex hates the smell of the barn, and he never bakes.* He rains blows on nothing.")))
        self.assertNotIn("hat", l["ents"])
        self.assertNotIn("rain", l["ents"])

    def test_the_corrected_word_is_retired_and_the_denial_recorded(self):
        for fix in ("No, it's a bull, not a bear. I never hit him.", "Not a bear, a bull!"):
            l = led(BULL[:2] + chat(("a", "*Rex backs away.* That bear looks furious."), ("u", fix)))
            self.assertIn("bear", l["retired"], fix)
            self.assertEqual(l["corr"][-1]["new"], "bull", fix)
        l = led(BULL + chat(("u", "I never hit him. That's not what happened.")))
        self.assertTrue(l["denied"])

    def test_the_characters_wrong_noun_is_retired_by_a_plain_no(self):
        l = led(chat(("u", "I see a huge black bull near the oak."), ("a", "*Rex tenses.* A bear, Tonoy! Get back!"), ("u", "No, it's a bull.")))
        self.assertIn("bear", l["retired"])

    def test_instructions_stay_in_force_until_taken_back(self):
        l = led(chat(("u", "Stay behind me. Don't touch the gate."), ("a", "*Rex nods.*")))
        self.assertTrue(l["asks"])
        l = led(chat(("u", "Stay behind me."), ("a", "*Rex nods.*"), ("u", "Never mind, you can go ahead.")))
        self.assertEqual(l["asks"], [])

    def test_unexplained_things_stay_open_until_explained(self):
        l = led(chat(("a", "*Rex stops. He hears a scream from the barn.*")))
        self.assertTrue(l["open"])
        l = led(chat(("a", "*Rex stops. He hears a scream from the barn.*"), ("u", "*I run in.* It was just a goat caught in the fence.")))
        self.assertEqual(l["open"], [])

    def test_facts_are_kept_by_owner(self):
        l = scene.derive(chat(("u", "Hi Rex. I'm a nurse and I work night shifts. My sister Nadia is allergic to peanuts."),
                              ("a", "*Rex nods.* I run the forge down by the docks. Never liked hospitals."),
                              ("u", "I live in Dhaka, you?"), ("a", "Born and raised in Port Vale. Never left.")), U, C)
        f = l["facts"]
        self.assertTrue(any("nurse" in x["text"] for x in f[U]))
        self.assertTrue(any("forge" in x["text"] for x in f[C]))
        self.assertFalse(any("forge" in x["text"] for x in f[U]))
        self.assertFalse(any("nurse" in x["text"] for x in f[C]))
        b = scene.owners_block(l, U, C, "what do you do for a living, and what do I do?")
        self.assertIn("the user", b)
        self.assertRegex(b, r"\(you\): .*forge")

    def test_no_state_is_kept_between_turns(self):
        """Derived from the chat every time: a rewind or a swipe cannot leave a stale threat behind."""
        self.assertEqual(led(BULL[:2])["threats"], [])
        self.assertEqual(led(BULL[:3])["threats"], ["bull"])
        self.assertEqual(led(BULL[:4] + BULL[5:6])["tension"], 2)

    def test_a_long_chat_is_read_fast(self):
        long = BULL + chat(*[x for i in range(300) for x in (("u", f"*I lean on the rail, watching.* Still nothing to see here {i}."), ("a", "*Rex keeps watch.* Quiet."))])
        t0 = time.perf_counter()
        l = scene.derive(long, U, C)
        self.assertLess((time.perf_counter() - t0) * 1000, 400)
        self.assertEqual(l["threats"], ["bull"])


# ------------------------------------------------------------------ the block in the prompt
class BlockTests(unittest.TestCase):
    def test_the_block_states_the_threat_the_injury_and_who_is_where(self):
        b = scene.block(led(), U, C)
        self.assertIn("Threat: the huge black bull", b)
        self.assertIn("never swap it for another", b)
        self.assertIn("twisted ankle (untreated)", b)
        self.assertIn("far side of the fence", b)
        self.assertLessEqual(len(b), 1100)

    def test_a_correction_and_a_denial_are_stated_with_authority(self):
        b = scene.block(led(BULL + chat(("u", "No, it's a bull, not a bear. I never hit him."))), U, C)
        self.assertRegex(b, r"it is bull, not bear")
        self.assertIn("did NOT", b)

    def test_an_empty_scene_adds_nothing(self):
        self.assertEqual(scene.block(led(chat(("u", "hello there"), ("a", "Hi."))), U, C), "")


# ------------------------------------------------------------------ reading a reply against the scene
class CheckTests(unittest.TestCase):
    def rules(self, text, hist=BULL, **ctx):
        return [r for r, _ in scene.check(text, led(hist), dict(user=U, char=C, full=hist, **ctx))]

    def test_a_swapped_creature_is_caught(self):
        self.assertEqual(self.rules("*Rex sprints across the yard as the bear roars behind him.* Move!"), ["scene_swap"])

    def test_the_same_creature_and_ordinary_new_details_pass(self):
        for ok in ("*Rex shoves the gate shut as the bull slams against it.* Stay down, I've got it.",
                   "*A crow lifts off the fence. Rex keeps his eyes on the bull.* Don't move.",
                   "*Rex mutters.* Could have been a bear, I suppose. Lucky it's only a bull.",
                   "Rex says: \"If it were a wolf we'd be dead already.\" *He watches the bull.*"):
            self.assertEqual(self.rules(ok), [], ok)

    def test_a_creature_that_was_never_there_is_not_introduced_as_an_attacker(self):
        calm = chat(("u", "*I sit on the porch and watch the evening.*"), ("a", "*Rex joins me.* Quiet night."))
        self.assertEqual(self.rules("*A wolf lunges out of the dark, snarling.* Rex yells.", calm), ["scene_invented"])
        self.assertEqual(self.rules("*A cat curls up on the step.* Rex smiles.", calm), [])

    def test_a_creature_the_card_or_the_engine_allows_is_not_invented(self):
        calm = chat(("u", "*I sit on the porch.*"), ("a", "*Rex joins me.*"))
        self.assertEqual(self.rules("*A wolf lunges out of the dark.* Rex yells.", calm, allow=["Wolf"]), [])
        self.assertEqual(self.rules("*A wolf lunges out of the dark.* Rex yells.", calm, extra=["Rex keeps a pet wolf"]), [])

    def test_a_word_the_user_took_back_is_not_used_again(self):
        hist = BULL[:2] + chat(("a", "*Rex backs away.* That bear looks furious."), ("u", "No, it's a bull, not a bear."))
        self.assertEqual(self.rules("*Rex eyes the bear and steps back.* Easy.", hist), ["scene_retired"])
        self.assertEqual(self.rules("*Rex eyes the bull and steps back.* It's not a bear, you're right.", hist), [])

    def test_something_dead_does_not_act(self):
        hist = BULL + chat(("u", "*The bull stops moving, dead in the mud.*"))
        self.assertEqual(self.rules("*The bull rises and charges again.* Rex swears.", hist), ["scene_dead_acts"])
        self.assertEqual(self.rules("*Rex pokes the dead bull with his boot.* Never seen one that size.", hist), [])

    def test_an_untreated_injury_shows_in_what_the_character_does(self):
        hist = chat(("u", "*I watch Rex.*"), ("a", "*Rex twists his ankle on a root and winces.* Damn it."))
        self.assertEqual(self.rules("*Rex sprints across the yard and vaults the gate.* Come on!", hist), ["scene_injury"])
        self.assertEqual(self.rules("*Rex limps across the yard, gritting his teeth.* Come on.", hist), [])

    def test_the_character_is_not_in_two_places_at_once(self):
        hist = chat(("u", "*I wait by the road.*"), ("a", "*Rex steps inside the barn and pulls the door shut.*"))
        self.assertEqual(self.rules("*Rex stands outside the barn, arms folded.* Nothing in there.", hist), ["scene_position"])
        self.assertEqual(self.rules("*Rex pushes the barn door open and steps outside the barn.* Clear.", hist), [])

    def test_a_repair_cuts_the_offending_sentence_when_enough_is_left(self):
        text = "*Rex drags you to the fence.* *The bear roars.* Move, move, we are nearly there!"
        issues = scene.check_full(text, led(), dict(user=U, char=C, full=BULL))
        fixed = scene.repair(text, issues)
        self.assertNotIn("bear", fixed)
        self.assertIn("Move", fixed)
        self.assertEqual(scene.repair("*The bear roars.*", scene.check_full("*The bear roars.*", led(), dict(user=U, char=C, full=BULL))), "*The bear roars.*")


class EdgeCaseTests(unittest.TestCase):
    """Found by adversarial probing after the first measurements; each one used to be wrong."""
    def setUp(self):
        from tools import scene_eval
        self.S = {s["name"]: s for s in scene_eval.SCENES}
        self.U, self.C = scene_eval.U, scene_eval.C

    def rules(self, scene_name, text):
        hist = self.S[scene_name]["hist"]
        return [r for r, _ in scene.check(text, scene.derive(hist, self.U, self.C), dict(user=self.U, char=self.C, full=hist))]

    def test_idioms_are_not_exertion(self):
        for t in ("*Joss runs a hand through his hair and exhales.* Not good.", "*Joss climbs onto a crate and sits, wincing.* Right.", "*Joss jumps at the chance to talk, voice shaking.* Fine, ask.",
                  "*Joss kicks himself for the mistake.* Idiot."):
            self.assertEqual(self.rules("injury", t), [], t)
        self.assertEqual(self.rules("injury", "*Joss jumps up and runs for the door.*"), ["scene_injury"])

    def test_circling_and_aiming_count_as_aggression(self):
        self.assertEqual(self.rules("wolf", "*The wolf and a bear circle them slowly.* Joss tenses."), ["scene_swap"])
        self.assertEqual(self.rules("thug", "*A policeman rounds the corner and aims a gun at them.* Joss gasps."), ["scene_swap"])

    def test_a_second_of_the_same_creature_and_a_silent_mention_are_allowed(self):
        self.assertEqual(self.rules("wolf", "*A second wolf lunges from the brush.* Joss swears."), [])
        self.assertEqual(self.rules("wolf", "*Joss glances at the ridge where a bear watches silently.* Hm."), [])

    def test_known_limit_a_bare_pronoun_can_revive_the_dead(self):
        """Documented limit: 'It stands up' after a death is not caught (the check needs the noun)."""
        self.assertEqual(self.rules("horse_dead", "*It stands, shakes its mane and trots off.* Joss stares."), [])

    def test_the_held_out_scenes(self):
        from tools import scene_eval
        m, wrong = scene_eval.run()
        self.assertEqual(m["good_wrongly_flagged"], 0, wrong)
        self.assertEqual(m["breaks_missed"], 0, wrong)


# ------------------------------------------------------------------ the engine stays quiet when the scene needs it
class GateTests(unittest.TestCase):
    def test_plain_language_danger_counts_as_tension(self):
        no_knife = BULL[:5] + chat(("a", "*Rex hauls himself over, the bull slamming into the rails.* Can you walk?"))
        self.assertLess(tension.level([m["content"] for m in no_knife]), 2, "the old word list does not see a charging bull as danger (the gate is level 2)")
        self.assertEqual(scene.derive(no_knife, U, C)["tension"], 2)

    def test_the_hold_covers_threats_injuries_corrections_and_loose_ends(self):
        self.assertTrue(scene.hold(led())[0])
        self.assertTrue(scene.hold(led(chat(("u", "I twist my ankle."), ("a", "Ouch."))))[0])
        self.assertTrue(scene.hold(led(chat(("u", "No, it's a bull, not a bear."))))[0])
        self.assertTrue(scene.hold(led(chat(("a", "*Rex hears a scream from the barn.*"))))[0])
        self.assertFalse(scene.hold(led(chat(("u", "Nice morning."), ("a", "*Rex pours coffee.* It is."))))[0])

    def test_a_threat_sets_the_tone_and_stops_random_quirks(self):
        c = dict(h.BOLD, name=C)
        for turn in range(40):
            p = director.plan(c, {}, BULL + chat(("u", "Where is the bull now?")), level=3, turn=turn, key="k", scene={"hold": True, "tone": scene.tone(led())})
            self.assertEqual(p["tone"], "urgent")
            self.assertIsNone(p["quirk"], "no topic drift, misunderstanding or lie while a bull is charging")

    def test_the_random_tone_still_works_when_nothing_is_happening(self):
        c = dict(h.BOLD, name=C)
        tones = {director.plan(c, {}, chat(("u", "so what is your day like?")), level=3, turn=t, key="k", scene={"hold": False, "tone": ""})["tone"] for t in range(60)}
        self.assertGreater(len(tones), 3)
        self.assertNotIn("urgent", tones)

    def test_weather_words_in_action_prose_are_not_weather(self):
        for t in ("The bull thundering behind us", "He storms out of the room", "lightning reflexes", "She rained blows on him", "I'm freezing in place"):
            self.assertEqual(ambience.derive([{"role": "user", "content": t}])["weather"], "", t)
        self.assertEqual(ambience.derive([{"role": "user", "content": "a thunderstorm rolled in"}])["weather"], "storm")
        self.assertEqual(ambience.derive([{"role": "user", "content": "It's freezing cold today"}])["weather"], "cold")


# ------------------------------------------------------------------ question answering
class AnswerTests(unittest.TestCase):
    def test_tuned_set(self):
        m, wrong = answer_eval.run()
        self.assertEqual(m["answered_wrongly_flagged"], 0, wrong)
        self.assertGreaterEqual(m["dodge_recall"], .9, wrong)

    def test_held_out_set(self):
        """Written after tuning; first run: 1 false alarm in 22 and 12 of 15 dodges caught (the false alarm was then fixed in principle, not in the data)."""
        m, wrong = answer_eval.run_heldout()
        self.assertLessEqual(m["false_alarm_rate"], .08, wrong)
        self.assertGreaterEqual(m["dodge_recall"], .7, wrong)

    def test_compound_questions_need_both_parts(self):
        self.assertEqual(answer.judge("*Rex nods.* Yes.", ["Is the gate locked, and how many guards are there?"], names=(C, U))[0]["type"], "howmany")
        self.assertEqual(answer.judge("The gate is locked. Three guards, maybe four.", ["Is the gate locked, and how many guards are there?"], names=(C, U)), [])

    def test_i_dont_know_is_an_answer_and_a_question_with_nothing_to_judge_is_skipped(self):
        self.assertEqual(answer.judge("*Rex shrugs.* No idea.", ["Where is the bull?"], names=(C, U)), [])
        self.assertEqual(answer.judge("*Rex smiles.* Mm.", ["What?"], names=(C, U)), [])


# ------------------------------------------------------------------ memory lines read properly
class MemoryGrammarTests(unittest.TestCase):
    def test_first_person_narration_is_stored_in_the_third_person(self):
        self.assertEqual(rx._third("I vault the fence but twist my ankle on landing.", "{{user}}", "{{char}}"), "{{user}} vaults the fence but twists {{user}}'s ankle on landing.")
        self.assertEqual(rx._third("I walk to the door and open it", "{{user}}", "{{char}}"), "{{user}} walks to the door and opens it")


# ------------------------------------------------------------------ the whole pipeline
def body(hist, **extra):
    b = {"char": dict(h.BOLD, name=C), "user": U, "history": hist, "state": {}, "chat_id": "farm", "params": {"mode": "story", "think": False, "max_tokens": 200, "mem": {"on": True}}}
    b.update(extra)
    return b


def prompt_of(fake, i=0):
    return h.ptxt(fake.calls[i]) + "\n" + fake.calls[i][-1]["content"]


class PipelineTests(unittest.TestCase):
    def test_the_prompt_carries_the_scene_and_no_invented_weather_or_jokes(self):
        fake = h.install(h.FakeLLM(["*Rex peers over the rails.* Still by the oak, pawing the ground."]))
        generate_reply(body(BULL + chat(("u", "Where is the bull now?"))), None)
        p = prompt_of(fake)
        self.assertIn("Threat: the huge black bull", p)
        self.assertIn("twisted ankle", p)
        self.assertNotIn("Weather: storm", p)
        self.assertNotIn("playful beat", p.lower())
        self.assertNotIn("Let this small thing happen", p)
        self.assertIn("urgent", p)
        self.assertIn("Keep the scene exactly as it stands", fake.calls[0][-1]["content"])

    def test_a_swapped_threat_is_corrected_with_a_new_generation(self):
        fake = h.install(h.FakeLLM(["*Rex sprints across the yard as the bear roars behind him.* Move, Tonoy, move!",
                                    "*Rex shoves the gate shut as the bull slams against it.* Stay down, I've got it!"]))
        r = generate_reply(body(BULL + chat(("u", "*I crawl behind the post.* Is it still coming?"))), None)
        self.assertGreaterEqual(len(fake.calls), 2)
        self.assertNotIn("bear", r["text"].lower())
        retry = fake.calls[1][-1]["content"]
        self.assertIn("not a bear", retry)
        self.assertEqual(r["scene"]["threats"], ["bull"])

    def test_a_dodged_question_is_asked_again(self):
        fake = h.install(h.FakeLLM(["*Rex yawns and stretches.* It's getting late, isn't it?", "*Rex peers over the rails.* Still by the oak, pawing the ground. Stay down."]))
        r = generate_reply(body(BULL + chat(("u", "Where is the bull now?"))), None)
        self.assertEqual(len(fake.calls), 2)
        self.assertIn("Still by the oak", r["text"])
        self.assertIn("did not answer it", fake.calls[1][-1]["content"])

    def test_an_answered_question_costs_no_retry(self):
        fake = h.install(h.FakeLLM(["*Rex peers over the rails.* Still by the oak, pawing the ground. Stay down."]))
        r = generate_reply(body(BULL + chat(("u", "Where is the bull now?"))), None)
        self.assertEqual(len(fake.calls), 1)
        self.assertNotIn("dodged_question", str(r["flags"]))

    def test_a_correction_removes_the_wrong_word_from_what_the_model_is_shown(self):
        hist = chat(("u", "I see a huge black bull near the old oak."), ("a", "*Rex tenses.* A bear, Tonoy! That bear will tear us apart."), ("u", "No, it's a bull, not a bear.")) + \
            [x for i in range(8) for x in chat(("u", f"*I edge closer to the oak.* Careful now {i}."), ("a", "*Rex follows.* Slowly."))] + chat(("u", "What was it again?"))
        fake = h.install(h.FakeLLM(["*Rex squints at the oak.* A bull. Huge, black, and angry."]))
        r = generate_reply(body(hist), None)
        sent = fake.calls[0][-1]["content"]
        self.assertIn("it is bull, not bear", sent)
        priv = sent[sent.index("PRIVATE BACKGROUND"):]
        self.assertNotRegex(priv.split("Scene as it stands")[0], r"(?i)\bbear\b", "no memory or chronicle line repeats the wrong word")

    def test_the_engine_does_not_replace_a_creature_the_scene_has(self):
        """story.build with a drawn bear while a bull is charging: the bear is dropped. With nothing in the scene it stands."""
        from crumble import story
        from crumble.story import wildlife
        drawn = {"animal": {"name": "Brown Bear", "sci": "Ursus arctos", "class": "Mammals", "tier": "large"}, "mood": "terror", "stage": 1, "of": 3, "habitat": "forest", "indoors": False, "watery": False, "slot": 1}
        orig = (wildlife.encounter, wildlife.info, wildlife.words)
        wildlife.encounter = lambda *a, **k: dict(drawn)
        wildlife.info = lambda enc: {"name": enc["animal"]["name"]}
        wildlife.words = lambda enc, ch, us, narrator=False: ("A bear appears.", "", "Do not add a second animal.")
        try:
            c = dict(h.BOLD, name=C)
            amb = ambience.derive(BULL)
            texts = [m["content"] for m in BULL]
            kw = dict(sim=None, amb=amb, rp={}, p={"wildlife": "often"}, turn=7, own=[], mode="story")
            calm = scene.derive(chat(("u", "*I walk in the forest.*"), ("a", "*Rex follows.*")), U, C)
            with_bull = story.build(c, U, {}, BULL, hold=True, scene_tension=2, sled=led(), **kw)
            without = story.build(c, U, {}, chat(("u", "*I walk in the forest.*"), ("a", "*Rex follows.*")), hold=False, scene_tension=0, sled=calm, **kw)
        finally:
            wildlife.encounter, wildlife.info, wildlife.words = orig
        self.assertNotIn("Brown Bear", str(with_bull["info"]))
        self.assertNotIn("A bear appears", with_bull["block"])
        self.assertIn("A bear appears", without["block"])

    def test_the_characters_own_facts_and_the_users_stay_apart_in_the_prompt(self):
        hist = chat(("u", "Hi Rex. I'm a nurse and I work night shifts."), ("a", "*Rex nods.* I run the forge down by the docks."), ("u", "I live in Dhaka, you?"), ("a", "Born and raised in Port Vale."))
        hist += [x for i in range(6) for x in chat(("u", f"talking about boats {i}"), ("a", "Boats are fine."))] + chat(("u", "What do you do for a living, and what do I do?"))
        fake = h.install(h.FakeLLM(["*Rex grins.* I run the forge by the docks. You work nights at the hospital."]))
        generate_reply(body(hist), None)
        p = fake.calls[0][-1]["content"]
        owners = p[p.index("Who said what about themselves"):].split("\n")[1:3]
        self.assertTrue(any(l.startswith("Tonoy (the user):") and "nurse" in l and "forge" not in l for l in owners), owners)
        self.assertTrue(any("(you):" in l and "forge" in l and "nurse" not in l for l in owners), owners)

    def test_the_ledger_never_stops_a_reply(self):
        fake = h.install(h.FakeLLM(["Fine."]))
        orig = scene.derive
        scene.derive = lambda *a, **k: 1 / 0
        try:
            r = generate_reply(body(chat(("u", "hello there friend"))), None)
        finally:
            scene.derive = orig
        self.assertTrue(r["text"])
        self.assertNotIn("scene", r)

    def test_the_scene_can_be_switched_off(self):
        fake = h.install(h.FakeLLM(["Fine."]))
        b = body(BULL + chat(("u", "Where is the bull now?")))
        b["params"]["scene"] = False
        r = generate_reply(b, None)
        self.assertNotIn("Scene as it stands", prompt_of(fake))
        self.assertNotIn("scene", r)


if __name__ == "__main__":
    unittest.main()
