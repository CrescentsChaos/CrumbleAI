"""Labelled question/reply pairs for crumble.rp.answer.judge. (question, reply, answered?)  A hand-written set: it measures the check, it does not prove it."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PAIRS = [
 # --- answered
 ("Where is the bull now?", "*Rex peers over the rails.* Still by the oak, pawing the ground. Don't move yet.", True),
 ("Where is the bull now?", "*Rex points toward the far corner of the pasture.* Over there.", True),
 ("Where did you put the key?", "I left it on the kitchen table, next to the bread.", True),
 ("Where are we going?", "*Rex shrugs.* No idea, honestly. Away from the bull is a start.", True),
 ("When does the ferry leave?", "At nine, if the fog lifts. Not a minute earlier.", True),
 ("When did you last eat?", "*Rex thinks.* Yesterday morning, I think.", True),
 ("Who was that at the gate?", "*Rex scowls.* Garrick's boy, come to collect on the debt.", True),
 ("Who told you about the farm?", "My uncle. He used to work here before the fire.", True),
 ("Why did you lie to me?", "Because you would have gone in there alone. I couldn't let that happen.", True),
 ("Why are you limping?", "*Rex winces.* Caught my knee on the rail. It'll pass.", True),
 ("How many guards were there?", "Three. Maybe four, I didn't count the one by the wall.", True),
 ("How much do I owe you?", "Forty coins. Pay me when you can.", True),
 ("Are you okay?", "*Rex winces.* I've had worse. Let's keep moving.", True),
 ("Are you hurt?", "Nothing that won't heal. You're the one who can't walk.", True),
 ("Do you trust him?", "*Rex shakes his head.* Not an inch.", True),
 ("Can you walk?", "Yes. Slowly. Lean on me.", True),
 ("Did you see the knife?", "I did. He hid it in his boot when you weren't looking.", True),
 ("Is the gate locked?", "No. Wide open, and that worries me.", True),
 ("What is that smell?", "*Rex sniffs.* Smoke. Something's burning behind the barn.", True),
 ("What do you do for a living?", "I run the forge down by the docks. Mostly nails and hinges.", True),
 ("Do you remember my sister's name?", "Honestly? I can't remember. Remind me.", True),
 ("Where is Nadia?", "*Rex frowns.* I don't know. I haven't seen her since the market.", True),
 ("Are you scared?", "*Rex's jaw tightens.* A bit. Wouldn't you be?", True),
 ("What happened to your hand?", "*Rex flexes his fingers.* A bad day at the forge. The hammer slipped.", True),
 # --- dodged
 ("Where is the bull now?", "*Rex steps back, wiping his forehead.* Fine. Just fine.", False),
 ("Where is the bull now?", "*The wind rustles the grass and clouds drift across the pale sky.* The afternoon feels long.", False),
 ("Where is the bull now?", "*Rex looks at you.* Why do you want to know?", False),
 ("Where did you put the key?", "*Rex laughs.* You always worry about the strangest things, Tonoy.", False),
 ("When does the ferry leave?", "*Rex tugs his collar.* This coat is too tight. I hate the cold.", False),
 ("Who was that at the gate?", "*Rex watches the road.* Strange weather lately, isn't it?", False),
 ("Why did you lie to me?", "*Rex rubs the back of his neck.* Let's not do this now.", False),
 ("Why are you limping?", "*Rex smiles.* Nice day for a walk.", False),
 ("How many guards were there?", "*Rex chuckles.* You should have seen the look on his face.", False),
 ("How much do I owe you?", "*Rex shrugs.* The sun's going down. We should find shelter.", False),
 ("Are you okay?", "*Rex looks at the sky.* Do you think it will rain?", False),
 ("Do you trust him?", "*Rex hums a tune and kicks a stone along the road.*", False),
 ("Can you walk?", "*Rex gazes across the field, where golden light spills over the grass.*", False),
 ("Is the gate locked?", "*Rex smirks.* What kind of question is that?", False),
 ("What do you do for a living?", "*Rex glances at the sky.* The clouds are gathering again.", False),
 ("How many guards were there?", "*A cold wind sweeps through the courtyard.* It is getting darker.", False),
 ("When did you last eat?", "*Rex stares at the horizon, silent.*", False),
 ("Who told you about the farm?", "*Rex adjusts his belt.* I'm hungry. Are you hungry?", False),
]
def run():
    from crumble.rp import answer
    tp = fp = fn = tn = 0
    wrong = []
    for q, r, ok in PAIRS:
        flagged = bool(answer.judge(r, [q], names=("Rex", "Tonoy")))
        if ok and not flagged: tn += 1
        elif ok and flagged: fp += 1; wrong.append(("FALSE ALARM", q, r))
        elif not ok and flagged: tp += 1
        else: fn += 1; wrong.append(("MISSED DODGE", q, r))
    return {"answered_kept": tn, "answered_wrongly_flagged": fp, "dodges_caught": tp, "dodges_missed": fn,
            "false_alarm_rate": round(fp / max(1, tn + fp), 3), "dodge_recall": round(tp / max(1, tp + fn), 3)}, wrong
if __name__ == "__main__":
    import tests
    m, wrong = run(); print(m)
    for w in wrong: print(w)

# A second set, written after the rules above were tuned and run once before anything else changed.
HELDOUT = [
 # answered, some of them indirect
 ("Where did Marcus go?", "*Rex jerks his chin toward the harbor.* Down to the boats. He had a letter to deliver.", True),
 ("Where is my knife?", "You dropped it by the well when we ran.", True),
 ("Where are you from?", "Born in a village near the northern coast. You wouldn't know it.", True),
 ("When will the storm hit?", "Before nightfall, if the old man's knee is right.", True),
 ("When did he leave?", "Right after the bell rang. You must have missed him by a minute.", True),
 ("Who cooked this?", "Old Maren from the inn. She never uses salt.", True),
 ("Who is she?", "*Rex lowers his voice.* My sister. We don't talk about her.", True),
 ("Why did the dog bark?", "Something moved in the hedge. Probably a fox.", True),
 ("Why are you angry?", "You walked into a trap and called it a plan. That's why.", True),
 ("Why won't you tell me?", "Because it isn't mine to tell.", True),
 ("How many arrows are left?", "Seven. Eight if you count the broken one.", True),
 ("How far is the village?", "Two miles, maybe three. We'll make it by dark.", True),
 ("Did you lock the door?", "*Rex pats his pocket.* Twice. The key's right here.", True),
 ("Do you like her?", "*Rex hesitates.* She's honest. That's rare enough.", True),
 ("Are you coming with us?", "*Rex nods once and shoulders his pack.*", True),
 ("Is it safe to cross?", "Not with the river that high. We wait.", True),
 ("Will she be all right?", "She's tough. I've seen her take worse.", True),
 ("What did the letter say?", "That the debt is due at the next full moon, and not a day later.", True),
 ("What are you cooking?", "*Rex stirs the pot.* Rabbit stew. Don't touch the pepper.", True),
 ("Can you fix the wheel?", "*Rex crouches, running a thumb along the rim.* Give me an hour and some rope.", True),
 ("Where were you last night?", "I honestly couldn't tell you. I don't remember much after the third drink.", True),
 ("Who broke the window?", "*Rex shrugs.* Beats me. It was like that when I got here.", True),
 # dodged
 ("Where did Marcus go?", "*Rex yawns and stretches.* It's getting late, isn't it?", False),
 ("Where is my knife?", "*Rex kicks at the dust.* You worry too much about things.", False),
 ("When will the storm hit?", "*Rex smiles faintly.* You ask a lot of questions today.", False),
 ("Who cooked this?", "*Rex pushes the plate aside.* I'm not hungry anymore.", False),
 ("Who is she?", "*Rex studies the ceiling.* What do you mean?", False),
 ("Why are you angry?", "*Rex folds his arms.* Let's not do this now.", False),
 ("Why won't you tell me?", "*The fire crackles softly as shadows dance on the wall.*", False),
 ("How many arrows are left?", "*Rex looks toward the hills.* The wind is picking up.", False),
 ("How far is the village?", "*Rex grins.* You should have seen the look on that merchant's face.", False),
 ("Did you lock the door?", "*Rex tilts his head.* Why do you ask?", False),
 ("Do you like her?", "*Rex hums quietly, eyes on the road.*", False),
 ("Is it safe to cross?", "*Rex studies the sky.* Looks like rain, doesn't it?", False),
 ("What did the letter say?", "*Rex tucks it into his coat.* Nice weather for a walk.", False),
 ("Can you fix the wheel?", "*Rex glances at the clouds drifting overhead.* A calm evening.", False),
 ("Where were you last night?", "*Rex sighs.* Never mind that.", False),
]
def run_heldout():
    from crumble.rp import answer
    tp = fp = fn = tn = 0
    wrong = []
    for q, r, ok in HELDOUT:
        flagged = bool(answer.judge(r, [q], names=("Rex", "Tonoy")))
        if ok and not flagged: tn += 1
        elif ok and flagged: fp += 1; wrong.append(("FALSE ALARM", q, r))
        elif not ok and flagged: tp += 1
        else: fn += 1; wrong.append(("MISSED DODGE", q, r))
    return {"answered_kept": tn, "answered_wrongly_flagged": fp, "dodges_caught": tp, "dodges_missed": fn,
            "false_alarm_rate": round(fp / max(1, tn + fp), 3), "dodge_recall": round(tp / max(1, tp + fn), 3)}, wrong
