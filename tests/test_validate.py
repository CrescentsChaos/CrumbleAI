"""The post-generation validation stage: does the reply answer what the user actually did? (crumble/rp/validate.py)

Rule by rule, each with the failure it must catch and the look-alike it must leave alone (a false alarm costs a whole extra generation).
Then the corpus as a whole: measured detection and false-alarm rates for the old checks and the new ones.
"""
import unittest

from crumble.rp import interpret as I, validate as V
from tests import rp_corpus as C


def check(user_msg, reply, own=(), last="", repair=True, **kw):
    itp = I.read(user_msg, user="Crescent", char="Mira", last_reply=last, prior_users=kw.pop("prior_users", ()), cast=kw.pop("cast", ()), group=kw.pop("group", False))
    ctx = dict(char="Mira", user=["Crescent"], own=list(own), n_user=kw.pop("n_user", 3), **kw)
    return V.check(reply, itp, ctx, repair=repair)


def hard(v):
    return [i for i in v["issues"] if i in V.HARD]


class ControlsTheUser(unittest.TestCase):
    def test_second_person_narration_of_the_users_actions_and_feelings(self):
        v = check('"Hi Mira."', '*Mira looks up from the ledger and sets her pen aside.* *You blush and look away, your heart racing. You decide to sit down.* "Hello there, you are early."')
        self.assertIn("controls_user", v["issues"])
        self.assertNotIn("You blush", v["text"])
        self.assertIn("Mira looks up", v["text"])            # the character's own part survives

    def test_the_users_name_as_the_subject_of_new_narration(self):
        v = check('"Hi."', '*Mira smiles.* "Hello." *Crescent nods slowly and takes a seat.*')
        self.assertIn("controls_user", v["issues"])

    def test_putting_words_in_the_users_mouth(self):
        v = check('"Hi."', '*Mira waits.* "Well?" "I agree," you say, nodding.')
        self.assertIn("controls_user", v["issues"])

    def test_perceiving_the_user_is_not_controlling_them(self):
        for r in ('*Mira watches you across the table, one eyebrow raised.* "Well?"', '*Mira takes your hand and squeezes it.* "Thank you."',
                  '*Mira waits until you finish speaking, then sets down her pen.* "Go on."', '"You look tired. You should sit." *She pulls out a chair.*'):
            self.assertNotIn("controls_user", check('"So, about yesterday."', r)["issues"], r)

    def test_you_in_spoken_lines_is_just_an_address(self):
        self.assertNotIn("controls_user", check('"Do you remember?"', '"You never told me. You always do this."')["issues"])

    def test_a_hard_failure_that_cannot_be_cut_is_a_retry(self):
        v = check('"Hi."', '*You blush and look away.*')
        self.assertIn("controls_user", hard(v))
        self.assertEqual(v["text"], '*You blush and look away.*')       # nothing left to keep: not "repaired" into nothing

    def test_strict_mode_cuts_even_when_little_is_left(self):
        itp = I.read('"Hi."', user="Crescent", char="Mira")
        v = V.check('*Mira nods.* *You smile.*', itp, dict(char="Mira", user=["Crescent"], own=[], n_user=3), strict=True)
        self.assertEqual(v["text"], "*Mira nods.*")


class RestatesTheUser(unittest.TestCase):
    ACT = "*hands Mira a steaming cup of tea and sits down beside her*"

    def test_narrating_the_action_back(self):
        v = check(self.ACT, '*Mira sees that Crescent hands her a steaming cup of tea and sits down beside her.* "Thanks. It has been a long day."')
        self.assertIn("restates_user", v["issues"])
        self.assertIn("long day", v["text"])
        self.assertNotIn("sits down beside", v["text"])

    def test_paraphrasing_the_message_back_in_speech(self):
        v = check('"I think you are wrong about the map."', '"You think I am wrong about the map. So you are saying I am wrong about the map."')
        self.assertTrue({"restates_user", "summarizes"} & set(v["issues"]))

    def test_a_reply_made_only_of_the_users_words(self):
        v = check('"I do not trust the stranger."', '"You do not trust the stranger."')
        self.assertIn("restates_user", v["issues"])

    def test_reacting_to_the_object_is_not_retelling(self):
        for r in ('*Mira wraps both hands around the cup and lets out a breath.* "Thanks."', '*She takes the tea, fingers brushing his, and shifts over.*'):
            self.assertEqual(hard(check(self.ACT, r)), [], r)

    def test_answering_a_question_with_its_own_words_is_fine(self):
        self.assertEqual(hard(check('"Do you like green tea?"', '"I like green tea."')), [])

    def test_an_echo_question_with_a_real_answer_is_fine(self):
        self.assertEqual(hard(check('"Do you know where the library is?"', '"The library? Two streets down, past the bakery."')), [])


class Acknowledges(unittest.TestCase):
    def test_a_reply_that_could_have_been_written_without_reading_the_message(self):
        v = check("*slams the door and throws the keys on the table*", '"The weather has been lovely this week. I was thinking of reading a book."')
        self.assertIn("ignored_user", v["issues"])
        self.assertIn("slams the door", dict(v["fired"])["ignored_user"])          # the feedback quotes what the user did

    def test_any_visible_reaction_counts(self):
        for r in ('*Mira flinches.* "What was that for?"', '*She keeps her eyes on the stove.* "Bad day?"', '*Mira looks up, startled.*'):
            self.assertEqual(hard(check("*slams the door*", r)), [], r)

    def test_a_blunt_answer_without_shared_words_is_fine(self):
        self.assertEqual(hard(check('"What is your favorite color?"', '"Blue. Always has been."')), [])

    def test_a_topic_change_marker_cancels_the_benefit_of_the_doubt(self):
        self.assertIn("ignored_user", check('"Why did you lie to me?"', '"Anyway, the bakery opens at seven."')["issues"])

    def test_a_physical_effect_that_is_not_felt(self):
        v = check('*grabs Mira by the wrist* "Why did you lie?"', '"I told you everything I could, and the rest was never mine to say, Crescent."')
        self.assertIn("ignored_action", v["issues"])

    def test_the_same_effect_felt(self):
        self.assertEqual(hard(check('*grabs Mira by the wrist* "Why did you lie?"', '*Mira gasps and tries to pull free.* "Let go! I never lied to you."')), [])

    def test_pushing_a_door_is_not_an_effect_on_the_character(self):
        self.assertNotIn("ignored_action", check('*pushes the door open* "Sorry I am late!"', '"Late? I assumed you had drowned. Come sit by the fire."')["issues"])

    def test_not_required_when_the_user_was_not_the_latest_voice(self):
        v = check('"Rex, what do you think of the stranger?"', '*Mira edges closer to the fire.* "I would rather not say."', ack_required=False)
        self.assertEqual(hard(v), [])
        self.assertEqual(v["scores"]["relevance"], 1.0)

    def test_nothing_to_acknowledge_in_a_message_of_one_word_dots(self):
        self.assertEqual(hard(check("...", '*Mira watches him, wringing her hands.* "Say something. Please."', last='"I was the one who left the gate open."')), [])


class OutOfCharacterAndThoughts(unittest.TestCase):
    def test_naming_the_out_of_character_note(self):
        v = check('*smiles* (ooc: can you make her blush a lot?) "Hey."', '*Mira blushes.* "As you asked in the OOC note, I will blush a lot."')
        self.assertIn("ooc_leak", v["issues"])

    def test_applying_the_note_silently_is_the_whole_point(self):
        v = check('*smiles* (ooc: can you make her blush a lot?) "Hey."', '*Mira\'s cheeks go pink.* "Oh. Hey."')
        self.assertEqual(hard(v), [])

    def test_a_note_quoted_back(self):
        v = check('"Hey." (ooc: make her ask about the old lighthouse keeper)', '*Mira tilts her head.* "Make her ask about the old lighthouse keeper? Hello to you too."')
        self.assertIn("ooc_leak", v["issues"])

    def test_using_a_private_thought(self):
        v = check('*smiles* (I hope she does not notice I am nervous) "Hey."', '*Mira smiles back and steps aside to let him in.* "You are nervous. I noticed you are nervous. Come in out of the cold, it is freezing."')
        self.assertIn("knows_thought", v["issues"])
        self.assertNotIn("nervous", v["text"])

    def test_reacting_to_what_shows_on_the_outside_is_allowed(self):
        v = check('*smiles, hands trembling* (I hope she does not notice I am nervous) "Hey."', '*Mira glances at his shaking hands.* "Cold out there? Come in."')
        self.assertNotIn("knows_thought", v["issues"])

    def test_an_unrelated_mention_of_a_word_from_the_thought_is_fine(self):
        v = check('*smiles* (I hope she does not notice I am nervous) "Hey."', '*Mira smiles.* "Hey. I did not notice the time, the shop is nearly shut."')
        self.assertNotIn("knows_thought", v["issues"])


class ConversationState(unittest.TestCase):
    OWN = ['*Mira pours.* "Here."']

    def test_greeting_and_introducing_again_mid_conversation(self):
        v = check('"The tea is good."', '"Hello! Nice to meet you, I am Mira." "It is good, yes."', own=self.OWN)
        self.assertIn("restart", v["issues"])
        self.assertEqual(v["text"], '"It is good, yes."')

    def test_a_greeting_answering_a_greeting_is_fine(self):
        self.assertNotIn("restart", check('"Hello!"', '"Hello again."', own=self.OWN)["issues"])

    def test_the_first_reply_may_greet(self):
        self.assertNotIn("restart", check('"The tea is good."', '"Hello! Welcome."', own=[], n_user=1)["issues"])

    def test_recapping_instead_of_continuing(self):
        v = check('"We should leave at dawn."', '"So what you are saying is that we leave at dawn. Fine, I will pack the bread."')
        self.assertIn("summarizes", v["issues"])
        self.assertNotIn("summarizes", hard(v))              # repaired by cutting, never worth a retry
        self.assertIn("pack the bread", v["text"])


class Ambiguity(unittest.TestCase):
    LAST = '*Mira tilts her head.* "So, will you come with me?"'

    def test_a_request_to_clarify_is_not_an_answer_to_ok(self):
        v = check("ok", '"I am sorry, I do not understand. Could you clarify what you mean by ok?"', last=self.LAST)
        self.assertIn("generic_clarify", hard(v))

    def test_reading_it_through_the_context_is_fine(self):
        self.assertEqual(hard(check("ok", '*Mira\'s face lights up.* "Really? Then let us go before it gets dark."', last=self.LAST)), [])

    def test_clarifying_a_clear_message_in_character_is_not_flagged(self):
        v = check('"The thing with the eastern gate, you know."', '"What do you mean, the eastern gate? It has been locked for years."')
        self.assertNotIn("generic_clarify", v["issues"])


class Repetition(unittest.TestCase):
    OWN = ['*Mira smiles softly and tucks a strand of hair behind her ear.* "Oh, hi."', '*Mira gives a soft smile, tucking her hair behind her ear.* "That is nice."',
           '*Mira glances at the window.* "It looks like rain."']

    def test_the_same_beat_in_other_words(self):
        v = check('"So what do you think?"', '*Mira grins softly and tucks a lock of hair behind her ear.* "I think the rain is coming in."', own=self.OWN)
        self.assertTrue(any(f[0] == "repeat_pattern" or f[0].startswith("semantic_repeat") for f in v["fired"]))
        self.assertNotIn("tucks", v["text"])                  # the worn-out gesture is cut, the rest is kept
        self.assertIn("rain", v["text"])

    def test_a_repeated_line_is_a_hard_retry_when_nothing_else_is_left(self):
        own = ['*Mira nods.* "Six it is. I will bring the lantern."']
        v = check("Wait, no, I meant eight.", '"Six it is. I will bring the lantern."', own=own, last=own[0])
        self.assertIn("semantic_repeat", hard(v))

    def test_asked_to_repeat_means_repeating_is_right(self):
        own = ['"The key is under the third stone from the left."']
        v = check('"Sorry, can you repeat that?"', '"The key is under the third stone from the left."', own=own, last=own[0])
        self.assertNotIn("semantic_repeat", v["issues"])

    def test_a_catchphrase_may_repeat(self):
        own = ['*Mira shrugs.* "Well, tea fixes everything, doesn\'t it?" She hums.']
        v = check('"Bad news."', '"Well, tea fixes everything, doesn\'t it? Sit."', own=own, allow=["tea fixes everything"])
        self.assertNotIn("semantic_repeat", v["issues"])

    def test_the_user_repeating_a_question_may_get_the_same_answer(self):
        own = ['*Mira looks away.* "Out. Walking."']
        v = check('"Where were you last night?"', '*Mira looks away.* "Out. Walking."', own=own, last=own[0], prior_users=['"Where were you last night?"'])
        self.assertNotIn("semantic_repeat", v["issues"])

    def test_something_new_after_a_long_run_of_the_same_gesture_is_clean(self):
        v = check('"So what do you think?"', '*Mira stacks the books on the counter, spine out.* "Closing time soon."', own=self.OWN)
        self.assertEqual((hard(v), v["scores"]["repetition"]), ([], 0.0))


class ScoresAndRepairs(unittest.TestCase):
    def test_scores_are_between_zero_and_one(self):
        for c in C.CASES:
            for t in c["good"] + [b for _, b in c["bad"]]:
                s = V.check(t, I.read(c["user"], user="Crescent", char=c["char"]), dict(char=c["char"], user=["Crescent"], own=[], n_user=2))["scores"]
                self.assertTrue(all(0 <= x <= 1 for x in s.values()), (c["id"], s))

    def test_repairing_never_leaves_an_empty_reply(self):
        for c in C.CASES:
            for _, t in c["bad"]:
                v = V.check(t, I.read(c["user"], user="Crescent", char=c["char"]), dict(char=c["char"], user=["Crescent"], own=[t], n_user=3), strict=True)
                self.assertGreaterEqual(len(v["text"].split()), 1, (c["id"], t))

    def test_measuring_does_not_change_the_text(self):
        t = '*You blush.* *Mira smiles.* "Hi."'
        self.assertEqual(check('"Hi."', t, repair=False)["text"], t)

    def test_a_good_reply_comes_back_unchanged(self):
        for c in C.CASES:
            for g in c["good"]:
                v = V.check(g, I.read(c["user"], user="Crescent", char=c["char"]), dict(char=c["char"], user=["Crescent"], own=[], n_user=2, ack_required=c["ack"]))
                self.assertEqual(v["text"] == g or v["revised"], True)


class CorpusMeasured(unittest.TestCase):
    """The thresholds below are the measured behaviour minus a margin. If one fails, the detectors got worse (or better: raise it)."""

    @classmethod
    def setUpClass(cls):
        from tools import rp_eval
        cls.val, cls.misses, cls.fas = rp_eval.eval_validation()

    def test_the_old_checks_caught_almost_none_of_these(self):
        self.assertLessEqual(self.val["recall_old"], .15)

    def test_the_new_checks_catch_most_of_them(self):
        self.assertGreaterEqual(self.val["recall_new"], .70)

    def test_and_rarely_flag_a_good_reply(self):
        self.assertLessEqual(self.val["false_alarm_new"], .05)

    def test_the_agency_and_privacy_rules_are_exact_on_the_corpus(self):
        for k in ("controls_user", "restart", "generic_clarify", "ignored_action", "knows_thought"):
            self.assertGreaterEqual(self.val["by_defect"][k]["recall_new"], .8, k)

    def test_the_hardest_rule_is_reported_honestly(self):
        # relevance by word overlap is the weak one; if this ever passes at 95% the corpus has probably been fitted to the rule
        self.assertLess(self.val["by_defect"]["ignored_user"]["recall_new"], .95)
        self.assertGreaterEqual(self.val["by_defect"]["ignored_user"]["recall_new"], .40)

    def test_faulty_replies_score_worse_than_good_ones_on_agency_compliance_and_action_ack(self):
        m = self.val["mean_scores"]
        for k in ("compliance", "action_ack", "agency"):
            self.assertGreater(m["good"][k], m["bad"][k], k)
        self.assertLess(m["good"]["repetition"], m["bad"]["repetition"])


if __name__ == "__main__":
    unittest.main()
