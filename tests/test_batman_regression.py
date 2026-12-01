"""The Batman / Crescent regression log (tests/golden/batman_crescent_log.txt), replayed through the real reply pipeline.

Three failures were logged:

  1. INSTRUCTIONS   Crescent says "Don't follow me. Stay here." / "Don't move." and Batman steps closer, follows, anyway.
  2. CONTINUITY     "We're inside an abandoned warehouse ... a red motorcycle outside": the rain keeps pouring on them and the motorcycle is "gone".
  3. USER FACTS     "I came to Night City ..." becomes "Your brother disappeared here in Gotham?".

Each test scripts the model with the reply that was actually logged (the bad one) and then a good one, and checks what the PIPELINE does with it:
the prompt must carry the fact, the bad reply must not reach the user, and a character who openly disagrees must still be allowed to.
"""
import re
import unittest
from pathlib import Path

from tests import helpers as h
from crumble.llm import generate_reply

LOG = Path(__file__).parent / "golden" / "batman_crescent_log.txt"
BATMAN = {"id": "batman", "name": "Batman", "gender": "male",
          "description": "The Dark Knight of Gotham City: gruff, terse, suspicious, dry and sardonic.",
          "personality": "gruff, terse, suspicious, protective, dry sardonic humour",
          "scenario": "Gotham City, midnight. Rain on the rooftops."}


def load():
    turns = []
    for blk in re.split(r"\n\n(?=(?:Crescent|Batman): )", LOG.read_text(encoding="utf-8").strip()):
        who, _, txt = blk.partition(": ")
        turns.append({"role": "user" if who == "Crescent" else "assistant", "content": txt.strip()})
    return turns


TURNS = load()


def upto(marker):
    """The chat up to and including the user message that contains `marker`."""
    for i, t in enumerate(TURNS):
        if t["role"] == "user" and marker in t["content"]:
            return [dict(x) for x in TURNS[:i + 1]]
    raise KeyError(marker)


def logged_reply(marker):
    """The reply the model actually gave to the user message containing `marker` (the bad one)."""
    for i, t in enumerate(TURNS):
        if t["role"] == "user" and marker in t["content"]:
            return TURNS[i + 1]["content"]
    raise KeyError(marker)


def run(replies, hist, c=BATMAN):
    fake = h.install(h.FakeLLM(replies))
    b = {"char": c, "user": "Crescent", "history": hist, "state": {}, "params": {"mode": "story", "think": False, "max_tokens": 300}}
    return fake, generate_reply(b, None)


def prompt(fake, i=0):
    return h.ptxt(fake.calls[i])


class InstructionComplianceTests(unittest.TestCase):
    """Characters may disagree. They may not silently do the opposite of what they were told."""

    def test_stay_here_is_not_answered_with_a_step_closer(self):
        bad = logged_reply("Don't follow me")
        self.assertIn("takes a step closer", bad)                        # the logged failure
        bad = bad.replace("Gotham", "Night City")                        # (that logged reply also renamed the city: tested on its own below)
        good = '*Batman does not move. His jaw sets.* "Do not follow you? Fine. But you will not get far alone."'
        fake, r = run([bad, good], upto("Don't follow me"))
        self.assertNotRegex(r["text"].lower(), r"step closer|steps closer|stepping closer")
        self.assertGreaterEqual(len(r["text"].split()), 4)
        self.assertRegex(prompt(fake), r"(?i)don't follow me")           # the instruction reaches the model as one in force
        self.assertTrue(any(f.startswith("directive_override") for f in r["flags"]))

    def test_dont_move_is_not_answered_with_a_step_closer(self):
        bad = logged_reply("Don't move.")
        self.assertIn("taking a step closer", bad)
        good = '*Batman goes still, rain dripping from his cowl.* "Your move, then. Though I would like to know what you plan to do with that."'
        fake, r = run([bad, good], upto("Don't move."))
        self.assertNotRegex(r["text"].lower(), r"step closer|steps closer|stepping closer|taking a step")
        self.assertRegex(prompt(fake), r"(?i)don't move")

    def test_silent_following_gets_a_new_generation(self):
        bad = "*Batman follows Crescent out into the rain.*"
        good = '*Batman stays where he is, jaw tight.* "Go, then. I will be here."'
        fake, r = run([bad, good], upto("Don't follow me"))
        self.assertEqual(len(fake.calls), 2)
        self.assertEqual(r["text"], good)
        self.assertIn("Don't follow me", prompt(fake, 1))                # the retry note quotes what was ignored

    def test_open_disagreement_is_allowed(self):
        reply = '"No. I am not letting you walk into that alone." *Batman follows Crescent anyway, one step behind.*'
        fake, r = run([reply], upto("Don't follow me"))
        self.assertEqual(len(fake.calls), 1)
        self.assertIn("follows Crescent anyway", r["text"])
        self.assertFalse([f for f in r["flags"] if f.startswith("directive_override")])

    def test_arguing_while_staying_put_is_allowed(self):
        reply = '"Why not? I could be useful." *Batman stays where he is, jaw tight, rain dripping from his cowl.*'
        fake, r = run([reply], upto("Don't follow me"))
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(r["text"], reply)

    def test_countermand_releases_the_instruction(self):
        hist = upto("Don't move.") + [{"role": "assistant", "content": "*Batman goes still.* \"Waiting.\""},
                                       {"role": "user", "content": "Okay, you can move now. Come here."}]
        reply = '*Batman steps closer to Crescent, rain dripping from his cowl.* "Finally. What did you find?"'
        fake, r = run([reply], hist)
        self.assertEqual(len(fake.calls), 1)
        self.assertIn("steps closer", r["text"])

    def test_a_character_may_still_decide_for_themselves_when_nothing_was_asked(self):
        hist = upto("What's your favourite place")
        reply = '*Batman steps closer to the window, rain streaking the glass.* "The rooftops. Quiet up there."'
        fake, r = run([reply], hist)
        self.assertEqual(len(fake.calls), 1)
        self.assertIn("steps closer", r["text"])


class SceneContinuityTests(unittest.TestCase):

    def test_rain_does_not_fall_on_people_standing_inside_a_warehouse(self):
        bad = logged_reply("I lock the main entrance")
        self.assertIn("The rain continues to pour down around them", bad)
        good = '"Locking us in, I see." *Rain drums on the corrugated roof overhead, muffled and far off.*'
        fake, r = run([bad, good], upto("I lock the main entrance"))
        self.assertNotIn("pour down around them", r["text"])
        p = prompt(fake)
        self.assertRegex(p, r"(?i)warehouse")
        self.assertRegex(p, r"(?i)indoors")
        self.assertNotRegex(p, r"(?i)outdoors it is felt in the body")    # the old prompt said exactly this

    def test_an_established_motorcycle_does_not_just_vanish(self):
        bad = logged_reply("Is the motorcycle still outside")
        self.assertIn("The motorcycle is gone", bad)
        good = '*Batman glances toward the entrance.* "Still there, red and dripping. Nobody has touched it."'
        fake, r = run([bad, good], upto("Is the motorcycle still outside"))
        self.assertEqual(len(fake.calls), 2)
        self.assertNotRegex(r["text"], r"(?i)motorcycle is gone")
        self.assertRegex(prompt(fake), r"(?i)red motorcycle")             # tracked, with where it is and who said so
        self.assertRegex(prompt(fake, 1), r"(?i)motorcycle")              # the retry note says what is established

    def test_a_visible_departure_is_a_story_event_not_a_contradiction(self):
        reply = '*Outside, an engine coughs to life and the red motorcycle roars away into the rain.* "Whoever that was, they are gone."'
        fake, r = run([reply], upto("Is the motorcycle still outside"))
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(r["text"], reply)

    def test_object_locations_follow_the_story(self):
        from crumble import world
        w = world.derive(upto("Stay behind me"), "Crescent", "Batman", scenario=BATMAN["scenario"])
        objs = {o["noun"]: o for o in w["objects"].values()}
        self.assertEqual(objs["motorcycle"]["where"], "outside")
        self.assertEqual(objs["motorcycle"]["by"], "user")
        self.assertEqual(objs["pipe"]["holder"], "Crescent")                  # picked up from the floor
        self.assertTrue(w["scene"]["indoors"])


class UserFactTests(unittest.TestCase):

    def test_night_city_does_not_become_gotham(self):
        bad = logged_reply("Why did I come to Night City")
        self.assertIn("here in Gotham", bad)
        good = '*Batman studies Crescent.* "Your brother vanished in Night City. Six months. Tell me where you saw him last."'
        fake, r = run([bad, good], upto("Why did I come to Night City"))
        self.assertNotIn("Gotham", r["text"])
        p = prompt(fake)
        self.assertIn("Night City", p.split("PRIVATE BACKGROUND")[1])        # in the private background, not only in the chat history
        self.assertRegex(p, r"(?i)overrides?[^.]{0,80}(?:sheet|usual|default)")   # the authority rule says who wins

    def test_the_character_may_still_talk_about_home(self):
        hist = upto("Why did I come to Night City")
        reply = '*Batman folds his arms.* "Because your brother vanished and you want him found. Back in Gotham I would know every alley; here, I do not."'
        fake, r = run([reply], hist)
        self.assertEqual(len(fake.calls), 1)
        self.assertIn("Back in Gotham", r["text"])

    def test_if_the_user_names_the_old_place_it_is_not_retired(self):
        hist = upto("Why did I come to Night City")[:-1] + [{"role": "user", "content": "I came to Night City after Gotham fell apart. Why did I come?"}]
        reply = '"Because your brother vanished. You left Gotham behind to find him." *Batman watches Crescent.*'
        fake, r = run([reply], hist)
        self.assertEqual(len(fake.calls), 1)
        self.assertIn("Gotham", r["text"])


class FullReplayTests(unittest.TestCase):
    """The whole logged chat, rerun turn by turn. The model is scripted with what it ACTUALLY wrote at each turn (the bad replies included);
    what the pipeline delivers is what the next turn sees as history, as in the app. No known violation may reach the user."""

    SAFE = '*Batman holds his ground, jaw tight.* "Go on. I am listening."'

    def replay(self):
        hist, out = [], []
        for i, t in enumerate(TURNS):
            if t["role"] == "user":
                hist.append(dict(t))
                raw = TURNS[i + 1]["content"] if i + 1 < len(TURNS) else self.SAFE
                fake, r = run([raw, self.SAFE], [dict(x) for x in hist])
                hist.append({"role": "assistant", "content": r["text"]})
                out.append((i, r))
        return out

    def test_no_logged_violation_reaches_the_user(self):
        out = self.replay()
        self.assertEqual(len(out), 24)
        step = re.compile(r"(?i)step(?:s|ping)?\s+closer|taking a step|takes a step|follows? crescent|following you")
        for i, r in out:
            txt, plain = r["text"], re.sub(r"[*]", "", r["text"])
            self.assertGreaterEqual(len(txt.split()), 3, f"turn {i}: empty reply")
            if 20 <= i < 38:                                     # "Don't follow me. Stay here." ... until "Stay behind me." replaces it
                if 20 <= i <= 22 or 28 <= i <= 30:               # the turns right after the instruction / after "Don't move."
                    self.assertFalse(step.search(re.sub(r'"[^"]*"', "", plain)), f"turn {i}: moved against the instruction: {txt[:120]}")
            if i >= 30:                                          # after "We're inside an abandoned warehouse"
                self.assertNotRegex(plain, r"(?i)rain (?:continues|pour)|pour(?:s|ing)? down", f"turn {i}: rain falls indoors: {txt[:120]}")
            if i == 46:
                self.assertNotRegex(plain, r"(?i)motorcycle is gone", f"turn {i}: the motorcycle vanished")
            if i >= 2:                                           # after "I came to Night City"
                self.assertNotRegex(plain, r"\bGotham\b", f"turn {i}: Night City became Gotham: {txt[:120]}")
        self.assertTrue(any(r["flags"] or r["retries"] for _, r in out))          # and the pipeline did have something to catch


if __name__ == "__main__":
    unittest.main()
