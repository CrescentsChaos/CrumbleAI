"""Unit tests for the world state (crumble/world.py), the instruction tracker (crumble/rp/directive.py) and the ambience / interpreter changes
that feed them. The Batman log itself is replayed in test_batman_regression.py; these pin the rules down, including what must NOT be flagged."""
import unittest

from crumble import ambience, world
from crumble.rp import directive as D
from crumble.rp import interpret as I

CTX = {"char": "Batman", "user": "Crescent"}


def chat(*pairs):
    return [{"role": r, "content": t} for r, t in pairs]


class DirectiveParseTests(unittest.TestCase):
    def kinds(self, s):
        return D.parse(s, ("batman", "crescent"))

    def test_imperatives_are_instructions(self):
        self.assertEqual(self.kinds("Don't follow me."), ["no_follow"])
        self.assertEqual(self.kinds("Stay here."), ["hold"])
        self.assertEqual(self.kinds("Don't move."), ["still"])
        self.assertEqual(self.kinds("Batman, don't move."), ["still"])
        self.assertEqual(self.kinds("I need you to stay here."), ["hold"])
        self.assertEqual(self.kinds("Please don't touch me."), ["no_touch"])
        self.assertEqual(self.kinds("Stay behind me."), ["behind"])

    def test_the_user_talking_about_themselves_is_not_an_instruction(self):
        for s in ("I think I'll stay here for three weeks.", "I'm staying here tonight.", "We could wait here.", "He said don't move."):
            self.assertEqual(self.kinds(s), [], s)


class DirectiveLifecycleTests(unittest.TestCase):
    def test_lifetimes_replacement_and_release(self):
        h = chat(("user", "Don't move."), ("assistant", "*Batman goes still.*"))
        self.assertEqual([d["kind"] for d in D.derive(h, "Crescent", "Batman")], ["still"])
        later = h + chat(("user", "*I wait.*"), ("assistant", "*Batman waits.*"), ("user", "*I wait.*"), ("assistant", "*Batman waits.*"), ("user", "*I wait.*"))
        self.assertEqual(D.derive(later, "Crescent", "Batman"), [])                    # "Don't move" is a moment, not a standing order
        h2 = chat(("user", "Stay here."), ("assistant", "*Batman nods.*"), ("user", "Stay behind me."))
        self.assertEqual([d["kind"] for d in D.derive(h2, "Crescent", "Batman")], ["behind"])      # replaced
        h3 = chat(("user", "Stay here."), ("assistant", "*Batman nods.*"), ("user", "Okay, you can move now."))
        self.assertEqual(D.derive(h3, "Crescent", "Batman"), [])                       # taken back

    def test_open_refusal_spends_the_instruction_until_it_is_repeated(self):
        h = chat(("user", "Stay here."), ("assistant", '"No. I am not staying here." *Batman follows Crescent out.*'))
        self.assertEqual(D.derive(h, "Crescent", "Batman"), [])
        h += chat(("user", "I said stay here!"))
        self.assertEqual([d["kind"] for d in D.derive(h, "Crescent", "Batman")], ["hold"])

    def test_in_a_group_only_the_addressed_character_is_bound(self):
        h = chat(("user", "Mira, stay here."))
        self.assertEqual([d["kind"] for d in D.derive(h, "Crescent", "Mira", cast=["Mira", "Rex"], group=True)], ["hold"])
        self.assertEqual(D.derive(h, "Crescent", "Rex", cast=["Mira", "Rex"], group=True), [])


class DirectiveCheckTests(unittest.TestCase):
    def setUp(self):
        self.stay = D.derive(chat(("user", "Don't follow me. Stay here.")), "Crescent", "Batman")

    def flagged(self, text, dirs=None):
        return bool(D.check(text, dirs or self.stay, CTX))

    def test_what_must_be_flagged(self):
        for t in ("*Batman follows Crescent out into the rain.*", "*Batman steps out after Crescent.*", "*Taking a step closer, Batman lowers his voice.*",
                  '*Batman takes a step closer.* "Why not?"', "*Batman slips out through the window, following Crescent.*"):
            self.assertTrue(self.flagged(t), t)

    def test_a_spoken_claim_of_following_is_flagged_too(self):
        self.assertTrue(self.flagged('*Batman tilts his head.* "Following you? That seems rather obvious."'))
        self.assertFalse(self.flagged('"I am not following you, explain." *Batman frowns.*'))

    def test_what_must_not_be_flagged(self):
        for t in ("*Batman's eyes follow Crescent's every move.*", "*Batman follows Crescent's gaze toward the window.*", "*Batman paces the room, boots echoing.*",
                  "*Batman crosses his arms and leans against the wall.*", "*Batman takes a step back.*", "*Batman watches Crescent walk out the door.*",
                  '"I could follow you," *Batman muses, staying put.*', '"Why not? I could be useful." *Batman stays where he is.*',
                  '"I must admit, you intrigue me." *Batman raises an eyebrow.*'):
            self.assertFalse(self.flagged(t), t)

    def test_open_refusal_is_allowed(self):
        for t in ('"No. I am not letting you go alone." *Batman follows Crescent.*', '"I will not stay here." *Batman steps after Crescent.*',
                  '"Someone has to watch your back." *Batman follows Crescent anyway.*'):
            self.assertFalse(self.flagged(t), t)

    def test_each_kind_forbids_its_own_thing(self):
        behind = D.derive(chat(("user", "Stay behind me.")), "Crescent", "Batman")
        self.assertTrue(self.flagged("*Batman pushes past Crescent and strides ahead.*", behind))
        self.assertFalse(self.flagged("*Batman steps closer to Crescent.*", behind))                   # closer is fine, ahead is not
        touch = D.derive(chat(("user", "Don't touch me.")), "Crescent", "Batman")
        self.assertTrue(self.flagged("*Batman grabs Crescent's arm.*", touch))
        self.assertFalse(self.flagged("*Batman grabs the pipe.*", touch))
        away = D.derive(chat(("user", "Don't come any closer.")), "Crescent", "Batman")
        self.assertTrue(self.flagged("*Batman edges closer.*", away))
        self.assertFalse(self.flagged("*Batman walks to the window.*", away))

    def test_repair_cuts_the_gesture_and_keeps_the_rest(self):
        t = '*Batman frowns, rain on his cowl.* "Why not?" *He takes a step closer to Crescent.* "Tell me what you saw."'
        fixed = D.repair(t, D.check(t, self.stay, CTX))
        self.assertNotIn("step closer", fixed)
        self.assertIn("Tell me what you saw", fixed)


class WorldDeriveTests(unittest.TestCase):
    def derive(self, *pairs, scenario="", sheet=""):
        return world.derive(chat(*pairs), "Crescent", "Batman", scenario=scenario, sheet_text=sheet)

    def test_the_user_sets_the_place_and_the_characters_world_is_retired(self):
        w = self.derive(("assistant", '"What brings you to Gotham City?"'), ("user", "I came to Night City to find my brother."), ("assistant", '"Night City? Odd."'),
                        scenario="Gotham City, midnight.")
        self.assertEqual(w["place"]["name"], "Night City")
        self.assertIn("Gotham City", w["retired_places"])
        self.assertIn("Gotham", w["retired_places"])

    def test_people_and_origins_are_not_places(self):
        w = self.derive(("user", "My brother lives in Dhaka. I'm a photographer from Bangladesh. Tell Alfred hello."), ("assistant", '"Hm."'))
        self.assertIsNone(w["place"])

    def test_no_place_no_retirement(self):
        w = self.derive(("assistant", '"Welcome to Gotham City."'), ("user", "Thanks."), scenario="Gotham City.")
        self.assertEqual(w["retired_places"], [])

    def test_a_place_the_user_names_is_never_retired(self):
        w = self.derive(("assistant", '"Welcome to Gotham City."'), ("user", "I came to Night City after Gotham City fell."))
        self.assertNotIn("Gotham City", w["retired_places"])

    def test_objects_have_places_holders_and_owners(self):
        w = self.derive(("user", "We're inside an abandoned warehouse. There's one entrance, a broken window on the eastern wall, and a red motorcycle outside."),
                        ("assistant", '"A fine hiding place."'), ("user", "*I pick up a metal pipe from the floor.*"))
        o = w["objects"]
        self.assertEqual((o["motorcycle"]["where"], o["motorcycle"]["by"], o["motorcycle"]["adj"]), ("outside", "user", ["red"]))
        self.assertEqual(o["window"]["where"], "on the eastern wall")
        self.assertIn("entrance", o)
        self.assertEqual(o["pipe"]["holder"], "Crescent")
        self.assertEqual((w["scene"]["indoors"], w["scene"]["label"]), (True, "inside an abandoned warehouse"))

    def test_character_narration_cannot_add_people_or_moods_as_fixtures(self):
        w = self.derive(("assistant", '*There is a figure in the shadows. There is a crate by the door.*'))
        self.assertNotIn("figure", w["objects"])
        self.assertIn("crate", w["objects"])

    def test_gone_needs_the_user_or_a_shown_cause(self):
        base = ("user", "There's a red motorcycle outside.")
        self.assertEqual(self.derive(base, ("assistant", '"The motorcycle is gone."'))["objects"]["motorcycle"]["state"], "present")     # a bare claim changes nothing
        w = self.derive(base, ("assistant", "*An engine coughs to life and the motorcycle roars away.* \"The motorcycle is gone.\""))
        self.assertEqual((w["objects"]["motorcycle"]["state"], w["objects"]["motorcycle"]["event"]), ("gone", True))
        self.assertEqual(self.derive(base, ("assistant", '"Hm."'), ("user", "The motorcycle is gone now."))["objects"]["motorcycle"]["state"], "gone")

    def test_non_chat_roles_are_ignored(self):
        w = world.derive([{"role": "system", "content": "I came to Night City."}, {"role": "user", "content": "Hello."}], "Crescent", "Batman")
        self.assertIsNone(w["place"])


class WorldCheckTests(unittest.TestCase):
    def setUp(self):
        self.w = world.derive(chat(("assistant", '"Welcome to Gotham City."'), ("user", "I came to Night City. There's a window on the wall and a red motorcycle outside.")),
                              "Crescent", "Batman", scenario="Gotham City")

    def rules(self, t):
        return [r for r, _, _ in world.check(t, self.w)]

    def test_vanished_and_renamed_are_flagged(self):
        self.assertEqual(self.rules('"The motorcycle is gone."'), ["world_vanish"])
        self.assertEqual(self.rules('"Your brother disappeared here in Gotham?"'), ["world_place"])
        self.assertEqual(self.rules('"Gotham does not take kindly to trespassers."'), ["world_place"])

    def test_home_memory_comparison_and_denial_are_fine(self):
        for t in ('"Back in Gotham I knew every alley."', '"This is not Gotham."', '"You sound like someone from Gotham."', '"Gotham was my home."'):
            self.assertEqual(self.rules(t), [], t)

    def test_a_distant_from_does_not_excuse_a_later_mention(self):
        self.assertEqual(self.rules('"A photographer from Bangladesh, investigating a disappearance in Gotham..."'), ["world_place"])

    def test_a_shown_cause_hedges_questions_and_partial_damage_are_fine(self):
        for t in ('*An engine coughs and the red motorcycle roars away.*', '"Is the motorcycle gone?"', '"If the motorcycle is gone, we are stuck."', '"Maybe the motorcycle is gone."',
                  '"The window is missing a pane."', '"The window is no longer broken."', '"The motorcycle is missing its mirror."'):
            self.assertEqual(self.rules(t), [], t)

    def test_repair_cuts_only_the_offending_sentence(self):
        t = '*Batman folds his arms.* "Gotham does not take kindly to trespassers." "Tell me about your brother."'
        issues = world.check(t, self.w)
        fixed = world.repair(t, issues)
        self.assertNotIn("Gotham", fixed)
        self.assertIn("Tell me about your brother", fixed)

    def test_memories_and_summaries_cannot_carry_the_wrong_place_back_in(self):
        veto = world.memory_veto(self.w)
        self.assertTrue(veto("Crescent's brother vanished in Gotham City six months ago."))
        self.assertFalse(veto("Batman grew up in Gotham City and still thinks of it as home. Back in Gotham City he was never lost."))
        self.assertFalse(veto("Crescent is a forensic photographer."))
        s = world.sanitize("SETTING & STATE\nLocation: Gotham City\nCurrent State: Crescent searches in Gotham City.", self.w)
        self.assertNotIn("Gotham", s)
        self.assertIn("Location: Night City", s)

    def test_block_and_tail(self):
        b = world.block(self.w, "Crescent", "Batman")
        self.assertIn("Night City", b)
        self.assertRegex(b, r"red motorcycle \(outside\)")
        self.assertIn("overrid", b)
        self.assertIn("NOT established", b)
        self.assertIn("still there", world.tail(self.w, "Is the motorcycle still outside?"))
        self.assertEqual(world.tail(self.w, "How are you?"), "")
        self.assertEqual(world.tail(self.w, "The motorcycle is red."), "")           # only a question is answered from the state


class AmbienceTests(unittest.TestCase):
    def amb(self, *pairs):
        return ambience.derive(chat(*pairs))

    def test_we_are_inside_is_enough(self):
        a = self.amb(("assistant", "*A distant scream cuts through the rain, alley glistening.*"), ("user", "*I open the door and step outside.*"), ("user", "We're inside an abandoned warehouse."))
        self.assertTrue(a["indoors"])
        self.assertEqual(a["place"]["name"], "the warehouse")
        self.assertEqual(a["weather"], "rain")

    def test_the_later_statement_wins(self):
        a = self.amb(("user", "We're inside the warehouse."), ("user", "We're outside now."))
        self.assertFalse(a["indoors"])

    def test_rain_falling_on_people_indoors_is_flagged_in_any_wording(self):
        a = self.amb(("assistant", "Rain over the city."), ("user", "We're inside an abandoned warehouse."))
        for t in ("*The rain continues to pour down around them.*", "Rain pours down on them both.", "*A downpour around them soaks the floor.*"):
            self.assertEqual((ambience.env_issue(t, a) or ("", ""))[0], "env_indoors", t)
        for t in ("*Rain drums on the corrugated roof overhead, muffled and far off.*", "*Water drips from the rafters.*", "*He shakes rain off his cloak, just come in from it.*",
                  "You hear the rain against the windows."):
            self.assertIsNone(ambience.env_issue(t, a), t)


class InterpretTests(unittest.TestCase):
    def types(self, t):
        return [s["type"] for s in I.read(t, user="Crescent", char="Batman")["segments"]]

    def test_scene_setting_statements_are_environment_not_speech(self):
        self.assertEqual(self.types("We're inside an abandoned warehouse. There's one entrance, a broken window on the eastern wall, and a red motorcycle outside."), ["environment", "environment"])

    def test_ordinary_speech_stays_speech(self):
        for t in ("I'm in a bad mood. There's something I need to tell you.", "Is the motorcycle still outside?", "We're inside the warehouse?", "There's a chance we're late."):
            self.assertNotIn("environment", self.types(t), t)


if __name__ == "__main__":
    unittest.main()
