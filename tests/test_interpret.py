"""The interpretation layer: what is the user's message? (crumble/rp/interpret.py)

One section per kind of message in the brief: dialogue only, action only, mixed, internal thoughts, out-of-character commands, multi-character,
ambiguous, corrections, interrupted conversation, repeated user actions, long histories. Plus the invariants: nothing is invented, thoughts and
out-of-character text never reach the in-character text, and every subsystem that reads the user's words sees the same thing.
"""
import re
import time
import unittest

from crumble.rp import interpret as I
from tests import rp_corpus as C
from tests.rp_corpus import H


def read(t, **kw):
    kw.setdefault("user", "Crescent")
    kw.setdefault("char", "Mira")
    return I.read(t, **kw)


def types(r):
    return [s["type"] for s in r["segments"]]


class Dialogue(unittest.TestCase):
    def test_quoted_speech_is_dialogue(self):
        r = read('"Hello there, Mira."')
        self.assertEqual((r["kind"], types(r)), ("dialogue", ["dialogue"]))

    def test_a_question_is_found_and_aimed_at_the_character(self):
        r = read('"Do you know where the library is?"')
        self.assertEqual(r["kind"], "question")
        self.assertEqual(r["questions"], ["Do you know where the library is?"])
        self.assertEqual(r["addressed"], ["Mira"])

    def test_a_request_is_not_a_question(self):
        r = read('"Please give me the key."')
        self.assertEqual(r["requests"], ["Please give me the key."])
        self.assertEqual(r["questions"], [])

    def test_plain_chat_without_markup_is_speech(self):
        r = read("I hope you like it.")
        self.assertEqual(types(r), ["dialogue"])          # "I hope" is something said, not a thought

    def test_text_and_call_modes_are_all_speech(self):
        for mode in ("text", "call"):
            r = read("I walk to the door and wave", mode=mode)
            self.assertEqual(types(r), ["dialogue"], mode)


class ActionOnly(unittest.TestCase):
    def test_asterisks_are_an_action_with_its_target(self):
        r = read("*hands Mira a steaming cup of tea and sits down beside her*")
        self.assertEqual((r["kind"], types(r)), ("action", ["action"]))
        self.assertIn("Mira", r["segments"][0]["target"])

    def test_a_physical_effect_on_someone_is_marked(self):
        self.assertTrue(read("*grabs Mira by the wrist*")["segments"][0]["impact"])

    def test_the_same_verb_on_a_door_is_not_an_effect_on_the_character(self):
        self.assertFalse(read("*pushes the door open*")["segments"][0]["impact"])

    def test_bare_novel_style_narration_beside_quotes_is_the_action(self):
        r = read('I walk over to the bar and order a drink. "Got any whiskey left?"')
        self.assertEqual(types(r), ["action", "dialogue"])

    def test_plain_i_verb_sentence_is_an_action_but_a_bare_command_is_speech(self):
        self.assertEqual(types(read("I open the window.")), ["action"])
        self.assertEqual(types(read("Wait, look at me.")), ["dialogue"])

    def test_scene_detail_the_user_adds_is_environment_not_the_users_own_action(self):
        r = read("*The rain starts to pour outside.*")
        self.assertEqual((r["kind"], types(r)), ("environment", ["environment"]))

    def test_emotion_comes_only_from_a_visible_word(self):
        r = read("*trembles, tears in his eyes*")
        self.assertEqual({e["cue"] for e in r["emotion"]}, {"trembles", "tears"})
        self.assertEqual(read("*picks up the book*")["emotion"], [])


class Mixed(unittest.TestCase):
    def test_action_then_speech(self):
        r = read('*drops into the chair* "Rough day."')
        self.assertEqual((r["kind"], types(r)), ("mixed", ["action", "dialogue"]))

    def test_speech_then_action_keeps_order(self):
        self.assertEqual(types(read('"Look at this." *holds up a key*')), ["dialogue", "action"])

    def test_an_action_inside_an_action_that_speaks_is_split(self):
        r = read('*smiles and says "hello" softly*')
        self.assertEqual(sorted(types(r)), ["action", "dialogue"])
        self.assertEqual([s["text"] for s in r["segments"] if s["type"] == "dialogue"], ["hello"])

    def test_writing_the_characters_behaviour_is_an_attempt_not_a_fact(self):
        r = read('*Mira smiles and takes my hand* "Of course I will."')
        self.assertIn("puppet", types(r))
        self.assertIn("only an attempt", I.block(r, "Mira", "Crescent"))


class Thoughts(unittest.TestCase):
    def test_every_thought_syntax_is_private(self):
        for t in ('*I wonder if she likes me* "Nice weather."', '(I hope she does not notice) "Nice weather."', '~she looks tired~ "Nice weather."', '`should I tell her` "Nice weather."'):
            r = read(t)
            self.assertEqual(len(r["thoughts"]), 1, t)
            self.assertEqual(r["ic_text"], '"Nice weather."', t)

    def test_thoughts_never_reach_the_in_character_text(self):
        r = read('*smiles* (I hope she does not notice I am nervous) "Hey."')
        self.assertNotIn("nervous", r["ic_text"])
        self.assertIn("cannot hear it", I.block(r, "Mira", "Crescent"))

    def test_a_thought_only_message_has_nothing_public(self):
        r = read("(I should just tell her the truth)")
        self.assertEqual(r["kind"], "thought")
        self.assertEqual(r["ic_text"], "")


class OutOfCharacter(unittest.TestCase):
    def test_every_marker_is_found_and_removed(self):
        for t in ('((make her blush)) "Hey."', '[ooc: make her blush] "Hey."', '(ooc: make her blush) "Hey."', '"Hey." // make her blush', '"Hey."\nooc: make her blush'):
            r = read(t)
            self.assertEqual(len(r["ooc"]), 1, t)
            self.assertNotIn("blush", r["ic_text"], t)

    def test_a_whole_message_of_ooc_has_no_story_content(self):
        r = read("// she wouldn't say that, she's shy")
        self.assertEqual((r["kind"], r["ic_text"]), ("ooc", ""))
        self.assertEqual(r["ooc_kind"], "correct")

    def test_kinds_match_the_pages_auto_mode(self):
        self.assertEqual(I.ooc_kind("can you make her blush a lot?"), "direct")
        self.assertEqual(I.ooc_kind("time skip to the next morning"), "setting")
        self.assertEqual(I.ooc_kind("she wouldn't say that"), "correct")
        self.assertEqual(I.ooc_kind("lol that was funny"), "discuss")

    def test_ooc_discussion_changes_nothing_but_directions_become_notes(self):
        self.assertEqual(I.notes(read("(ooc: lol that was funny) \"Hey.\"")), [])
        n = I.notes(read("(ooc: can you make her blush a lot?) \"Hey.\""))
        self.assertEqual([x["kind"] for x in n], ["direct"])

    def test_a_single_parenthesis_that_asks_the_author_is_ooc_but_a_stage_direction_is_not(self):
        self.assertEqual(len(read('(can you make her shy?) "Hi."')["ooc"]), 1)
        self.assertEqual(len(read('(laughs) "Hi."')["ooc"]), 0)

    def test_a_url_is_not_a_comment(self):
        self.assertEqual(read('"See http://example.com/x for details."')["ooc"], [])


class MultiCharacter(unittest.TestCase):
    def kw(self, char):
        return dict(char=char, cast=["Rex", "Mira"], group=True)

    def test_a_name_in_the_speech_is_who_it_is_aimed_at(self):
        self.assertEqual(read('"Rex, what do you think?"', **self.kw("Rex"))["addressed"], ["Rex"])

    def test_a_name_in_the_action_counts(self):
        self.assertEqual(read('*turns to Mira* "And you?"', **self.kw("Mira"))["addressed"], ["Mira"])

    def test_an_at_mention_counts(self):
        self.assertEqual(read("@Mira can you help me?", **self.kw("Mira"))["addressed"], ["Mira"])

    def test_naming_two_people_addresses_both(self):
        self.assertEqual(sorted(read('*sits between Rex and Mira* "Who is buying?"', **self.kw("Rex"))["addressed"]), ["Mira", "Rex"])

    def test_nobody_named_in_a_group_means_the_room(self):
        self.assertEqual(read('"Rough morning, everyone."', **self.kw("Rex"))["addressed"], [])

    def test_writing_another_characters_actions_is_marked_for_that_character(self):
        r = read("*Rex slams the table* \"Enough!\"", **self.kw("Mira"))
        p = [s for s in r["segments"] if s["type"] == "puppet"]
        self.assertEqual(p and p[0]["whom"], "Rex")


class Ambiguous(unittest.TestCase):
    LAST = '*Mira tilts her head.* "So, will you come with me?"'

    def test_short_and_elliptical_messages_are_ambiguous_and_read_through_context(self):
        for t in ("ok", "...", "Why?", "hm", "yeah", "that one"):
            r = read(t, last_reply=self.LAST)
            self.assertEqual(r["kind"], "ambiguous", t)
            self.assertIn("Do not ask", I.block(r, "Mira", "Crescent"), t)

    def test_the_block_points_at_what_the_character_just_asked(self):
        b = I.block(read("ok", last_reply=self.LAST), "Mira", "Crescent")
        self.assertIn("will you come with me", b)

    def test_a_short_action_is_not_ambiguous(self):
        self.assertEqual(read("*nods*")["kind"], "action")

    def test_a_short_greeting_is_just_dialogue(self):
        self.assertEqual(read("Hi Mira")["kind"], "dialogue")


class Corrections(unittest.TestCase):
    def test_correcting_ones_own_message(self):
        r = read("Wait, no, I meant eight.", last_reply='"Six it is."')
        self.assertEqual((r["kind"], r["correction"]["of"]), ("correction", "reading"))
        self.assertEqual(read("Sorry, I meant a coffee, not tea.", last_reply='"One tea."')["correction"]["of"], "own")

    def test_correcting_the_characters_reading(self):
        r = read("That's not what I said. I said I'd think about it.", last_reply='"So you have decided to leave."')
        self.assertEqual(r["correction"]["of"], "reading")

    def test_a_plain_no_or_sorry_is_not_a_correction(self):
        for t in ('"No."', '"Sorry about that."', '"Wait for me!"'):
            self.assertIsNone(read(t, last_reply='"Will you come?"')["correction"], t)

    def test_the_block_tells_the_character_to_use_the_corrected_version(self):
        b = I.block(read("Wait, no, I meant eight.", last_reply='"Six it is."'), "Mira", "Crescent")
        self.assertIn("corrected version", b)


class Interrupted(unittest.TestCase):
    LAST = '*Mira takes a breath.* "There is something I have to tell you, I—"'

    def test_cutting_in_on_an_unfinished_line(self):
        r = read("—wait, stop. Did you hear that?", last_reply=self.LAST)
        self.assertTrue(r["interrupt"]["cut_off"])
        self.assertIn("something I have to tell you", r["interrupt"]["unfinished"])

    def test_an_interrupting_action(self):
        r = read('*puts a finger to her lips* "Shh."', last_reply='"And another thing, the invoices are late and—"')
        self.assertTrue(r["interrupt"]["cut_off"])

    def test_answering_a_trailing_off_is_noted_but_is_not_a_cut(self):
        r = read('"I\'m listening."', last_reply='"I just... well, I thought..."')
        self.assertEqual(r["interrupt"] and r["interrupt"]["cut_off"], False)

    def test_the_block_names_the_unfinished_words(self):
        self.assertIn("middle of saying", I.block(read("—wait, stop", last_reply=self.LAST), "Mira", "Crescent"))


class RepeatedActions(unittest.TestCase):
    def test_the_same_action_again(self):
        r = read("*knocks on the door again, louder*", prior_users=["*knocks on the door*"])
        self.assertEqual((r["repeat"]["what"], r["repeat"]["turns_ago"]), ("action", 1))

    def test_how_many_times_is_counted(self):
        r = read("*pokes her shoulder again*", prior_users=["*pokes her shoulder*", "hm", "*pokes her shoulder*"])
        self.assertEqual(r["repeat"]["times"], 2)

    def test_the_same_question_again(self):
        r = read('"Where were you last night?"', prior_users=['"Where were you last night?"'])
        self.assertEqual(r["repeat"]["what"], "line")

    def test_a_different_action_is_not_a_repeat(self):
        self.assertIsNone(read("*hugs her*", prior_users=["*knocks on the door*"])["repeat"])

    def test_the_block_asks_for_a_reaction_that_has_seen_it_before(self):
        b = I.block(read("*knocks again*", prior_users=["*knocks on the door*"]), "Mira", "Crescent")
        self.assertIn("already seen it", b)
        self.assertIn("not with the same reaction", b)


class NothingIsInvented(unittest.TestCase):
    def test_every_word_of_every_segment_is_in_the_message(self):
        for c in C.CASES:
            src = set(re.findall(r"[a-z']+", c["user"].lower()))
            for s in read(c["user"], cast=list(c["group"] or []), group=bool(c["group"]))["segments"]:
                self.assertLessEqual(set(re.findall(r"[a-z']+", s["text"].lower())), src, (c["id"], s["text"]))

    def test_every_quoted_piece_of_the_block_is_the_users_own_wording(self):
        for c in C.CASES:
            r = read(c["user"], cast=list(c["group"] or []), group=bool(c["group"]))
            blk = I.block(r, c["char"], "Crescent")
            for q in re.findall(r'"([^"]{6,})"', blk.split("\nHow to answer")[0]):
                if q in c["user"] or q in " ".join(s["text"] for s in r["segments"]):
                    continue
                self.assertTrue(any(q.rstrip(".\u2026") in x for x in [c["user"], *(h[1] for h in c["hist"])]), (c["id"], q))

    def test_an_empty_or_markup_only_message_yields_nothing(self):
        for t in ("", "   ", "**", "..."):
            r = read(t)
            self.assertEqual(I.block(r, "Mira", "Crescent") if r["kind"] != "ambiguous" else "", "", repr(t))


class CorpusExpectations(unittest.TestCase):
    def test_every_corpus_case_is_read_as_expected(self):
        from tools import rp_eval
        for c in C.CASES:
            e, r = c["expect"], rp_eval.interpret_case(c)
            with self.subTest(case=c["id"]):
                for k in ("kind", "ooc_kind"):
                    if k in e:
                        self.assertEqual(r[k], e[k])
                if "addressed" in e:
                    self.assertEqual(sorted(r["addressed"]), sorted(e["addressed"]))
                if "questions" in e:
                    self.assertEqual(len(r["questions"]), e["questions"])
                if "thoughts" in e:
                    self.assertEqual(len(r["thoughts"]), e["thoughts"])
                if "ooc" in e:
                    self.assertEqual(len(r["ooc"]), e["ooc"])
                for x in e.get("ic_excludes", []):
                    self.assertNotIn(x.lower(), r["ic_text"].lower())
                if e.get("interrupt"):
                    self.assertTrue(r["interrupt"] and r["interrupt"]["cut_off"])
                if "repeat" in e:
                    self.assertEqual(r["repeat"] and r["repeat"]["what"], e["repeat"])


class OneReadingForEverySubsystem(unittest.TestCase):
    """The dice classifier, mood reader and director used to read the raw string, so a thought or an aside could move them."""

    def test_a_thought_is_not_an_attempt(self):
        from crumble.rp import actions
        self.assertIsNone(actions.classify("*I could kiss her*"))
        self.assertIsNone(actions.classify("(ooc: she should punch him)"))

    def test_the_same_action_said_out_loud_still_is(self):
        from crumble.rp import actions
        self.assertIsNotNone(actions.classify("*kisses her*"))

    def test_an_ooc_aside_does_not_move_the_mood(self):
        from crumble import feel
        from crumble.personality import stimulus, profile_for
        raw = '(ooc: honestly you idiot, shut up already) *smiles* "Hi!"'
        self.assertGreaterEqual(stimulus.tone(raw).get("hostile", 0), .5)       # the raw string reads as hostile
        self.assertEqual(I.public_text(raw), '*smiles* "Hi!"')
        self.assertLess(stimulus.tone(I.public_text(raw)).get("hostile", 0), .5)


class LongHistories(unittest.TestCase):
    def test_a_long_history_costs_nothing_noticeable(self):
        prior = [u for r, u in C._long(150) if r == "user"]
        t0 = time.perf_counter()
        for _ in range(20):
            read("*knocks on the door again*", prior_users=prior[-4:], last_reply=C._long(1)[1][1])
        per = (time.perf_counter() - t0) / 20 * 1000
        self.assertLess(per, 50, f"{per:.1f} ms per message")

    def test_only_the_recent_user_turns_are_compared_for_repeats(self):
        prior = ['*knocks on the door*'] + ["hm"] * 6
        self.assertIsNone(read("*knocks on the door*", prior_users=prior)["repeat"])      # six turns ago is not "again"

    def test_a_very_long_message_is_read_without_error(self):
        r = read(('*walks* "Hello." ' * 400))
        self.assertEqual(r["kind"], "mixed")


if __name__ == "__main__":
    unittest.main()
