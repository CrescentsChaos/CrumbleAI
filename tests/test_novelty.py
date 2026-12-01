"""Semantic repetition tracking (crumble/novelty.py): the same beat in other words, not just the same words."""
import unittest

from crumble import novelty as N, repeat

OWN = ['*Mira smiles softly and tucks a strand of hair behind her ear.* "Oh, hi."', '*Mira gives a soft smile, tucking her hair behind her ear.* "That is nice."',
       '*Mira glances at the window.* "It looks like rain."']


def cmp(t, prevs, **kw):
    return N.compare(t, prevs, names=("Mira", "Crescent"), **kw)


class Paraphrase(unittest.TestCase):
    PAIRS = [('"I do not really know what to say to you right now."', '"Honestly, I have no idea what I should say to you at the moment."'),
             ('"The shop closes at six, so you should hurry."', '"You had better hurry, the shop shuts at six."'),
             ('"Would you like some tea?"', '"Do you want a cup of tea?"')]

    def test_the_old_word_matching_misses_all_of_these(self):
        for a, b in self.PAIRS:
            self.assertLess(repeat.score(b, a), repeat.SOFT, b)

    def test_the_new_comparison_catches_them(self):
        for a, b in self.PAIRS:
            self.assertGreaterEqual(cmp(b, [a])["score"], .6, b)

    def test_unrelated_and_opposite_sentences_are_not_repeats(self):
        for a, b in [('"The shop closes at six, so you should hurry."', '"My brother fixes bicycles down by the river."'),
                     ('"I am glad you came."', '"I am sad that you are leaving."'), ('"Thank you so much for that."', '"Tell me about your day, please."')]:
            self.assertEqual(cmp(b, [a])["score"], 0.0, b)

    def test_short_generic_lines_are_left_alone(self):
        self.assertEqual(cmp('"I know."', ['"I know."'])["score"], 0.0)


class Gestures(unittest.TestCase):
    def test_a_gesture_in_new_clothes_is_seen(self):
        c = cmp('*Mira grins softly and tucks a lock of hair behind her ear.* "Right."', OWN)
        self.assertEqual({g["id"] for g in c["gestures"]}, {"smile", "hair"})

    def test_a_different_beat_is_clean(self):
        c = cmp('*Mira stacks the books on the counter, spine out.* "Closing time soon."', OWN)
        self.assertEqual((c["score"], c["gestures"]), (0.0, []))

    def test_one_use_is_not_overuse(self):
        self.assertEqual(cmp('*Mira smiles.* "Hi."', ['*Mira glances at the window.* "Rain."', '*Mira smiles.* "Hello."'])["gestures"], [])

    def test_the_prompt_is_told_what_is_worn_out(self):
        a = N.avoid(OWN, "Mira")
        self.assertIn("a smile", a)
        self.assertIn("touching her hair", a)
        self.assertEqual(N.avoid(OWN[:1], "Mira"), "")

    def test_a_repeated_gesture_is_cut_when_the_reply_has_more(self):
        t = '*Mira grins softly and tucks a lock of hair behind her ear.* "I think the rain is coming in."'
        new, changed = N.drop_repeated(t, cmp(t, OWN))
        self.assertTrue(changed)
        self.assertEqual(new, '"I think the rain is coming in."')


class QuestionsOpeningsClosings(unittest.TestCase):
    def test_the_same_question_again(self):
        self.assertTrue(cmp('"Do you want a cup of tea?"', ['"Would you like some tea?"'])["questions"])

    def test_the_same_stock_closing_line(self):
        prev = ['*Mira nods.* "That is settled. I will be here if you need anything at all."']
        c = cmp('*Mira shrugs.* "Fine. Remember, I will be here if you need anything."', prev)
        self.assertTrue(c["closing"])

    def test_the_same_opening_three_times(self):
        prevs = ['*Mira looks up.* "Yes?"', '*Mira looks up.* "What is it?"']
        self.assertTrue(cmp('*Mira looks up.* "Go on."', prevs)["opening"])


class WhenRepeatingIsRight(unittest.TestCase):
    def test_asked_to_repeat(self):
        for t in ("can you repeat that?", "say that again", "what did you just say", "Sorry, I didn't catch that", "once more please"):
            self.assertTrue(N.asked_to_repeat(t), t)
        self.assertFalse(N.asked_to_repeat("nice weather today"))

    def test_repeat_ok_silences_the_score(self):
        t = '"The key is under the third stone from the left."'
        self.assertEqual(cmp(t, [t], repeat_ok=True)["score"], 0.0)
        self.assertGreater(cmp(t, [t])["score"], .9)

    def test_catchphrases_may_come_back(self):
        t = '"Well, tea fixes everything, doesn\'t it?" She hums.'
        self.assertEqual(cmp(t, ['"Well, tea fixes everything, doesn\'t it?" She smiles.'], allow=["tea fixes everything"])["sentences"], [])


class Robustness(unittest.TestCase):
    def test_empty_and_odd_input(self):
        for t, p in [("", []), ("***", ["***"]), ("...", ["..."]), ("*a*", ["*a*"])]:
            N.compare(t, p)
        self.assertEqual(N.compare("anything at all here", [])["score"], 0.0)

    def test_a_plugged_in_embedder_rescues_a_paraphrase_the_word_sets_miss(self):
        from crumble.recall import semantic
        a, b = '"Please leave the building before sunset arrives tonight."', '"Depart this house prior to dusk this evening, I beg."'
        self.assertEqual(cmp(b, [a])["sentences"], [])
        semantic.set_embedder(lambda ts: [[1.0, 0.0] for _ in ts])
        try:
            self.assertTrue(cmp(b, [a])["sentences"])
        finally:
            semantic.set_embedder(None)
        self.assertEqual(cmp(b, [a])["sentences"], [])

    def test_a_plugged_in_embedder_does_not_break_comparison(self):
        from crumble.recall import semantic
        semantic.set_embedder(lambda ts: [[1.0, 0.0] for _ in ts])
        try:
            N.compare('"A longer sentence about the harbour at dawn."', ['"Another sentence about the lighthouse."'])
        finally:
            semantic.set_embedder(None)


if __name__ == "__main__":
    unittest.main()
