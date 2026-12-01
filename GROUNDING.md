# Grounded replies: reading the user's message, checking the reply

## What was wrong (found by probing the code, not assumed)

| Cause | Where |
|---|---|
| The user's message reached the model as one raw string. Speech, actions, thoughts, scene detail and `(ooc: ...)` asides were never told apart, and the dice classifier, mood reader, director and personality engine each re-read that raw string, so an aside or a thought could roll dice or move the mood. | `llm.py`, `rp/actions.py`, `feel.py`, `director.py`, `personality/engine.py` |
| The checks after generation only looked at form. Nothing asked "did the reply react to what the user just did?" | `llm.py` HARD_RETRY / SOFT_RETRY (empty) |
| `parrot` was a whole-text 0.8 similarity test and flag-only, so narrating the user's action back, or paraphrasing it, passed. | `llm.py`, `repeat.py` |
| "Writes for the user" was matched by the user's name only, so `*You blush and look away*` passed. | `identity/guard.py` |
| Repetition was lexical (n-grams, first three words): synonyms, reused gestures, re-asked questions and stock closers passed. | `repeat.py`, `director.pattern_issue` |
| No statement of authority: text inside the user's quotes had no declared level. | `prompt.py` |

## What it is now

```
user message
   |  rp/interpret.py   read(): kind, typed segments, targets, questions, thoughts, ooc, correction,
   |                    interruption, repeated action, ambiguity, what the character last said/asked
   |  -> out-of-character asides and private thoughts leave the in-character text; asides become author's notes
   v
prompt.py  block(): "[What Crescent just did and said ...]" = events, in the user's own words, last before the note
   |       + order-of-authority rule, + novelty.avoid(): gestures/closers already used up
   v
model
   v
rp/validate.py  check(): controls_user, restates_user, ignored_user, ignored_action, ooc_leak, knows_thought,
   |            restart, summarizes, generic_clarify, semantic_repeat (novelty.py)
   |  repairable -> offending sentences cut (no new generation)
   |  otherwise  -> retry with a note that quotes what was ignored / written / repeated
   v
out of attempts: best candidate by (hard failures, quality); agency/privacy failures are always cut or replaced
```

The Settings switch **Grounded replies** (default on, `params.ground`) turns the whole layer off.

## Measuring it

    python3 tools/rp_eval.py          # old checks vs new, on tests/rp_corpus.py
    python3 tools/rp_eval.py --live PATH.gguf --rounds 3     # a real model (not run in CI)
    python3 -m unittest tests.test_rp_eval                   # the measured thresholds, enforced

The corpus is hand-written by the author of the detectors: a regression suite and an A/B of two sets of checks, **not** an independent
benchmark, and the scripted A/B measures the gate and the feedback wiring, **not** whether a real model follows the feedback.

## Known limits

* Relevance (`ignored_user`) is lexical: a short, off-topic reply is indistinguishable from a short real one. `recall.semantic.set_embedder()`
  is honoured for sentence repetition (`novelty.py`); nothing plugs one in by default and the 0.85 threshold is untuned.
* Heuristic reading of plain chat without markup (`I walk to the door` vs `I hope you like it`) is deliberately conservative.
* `INTIMACY` in `prompt.py` says the character follows a direct physical command "even if reluctant"; that sits uneasily with
  character agency. Left as is: it is a content decision, not an instruction-following bug.
