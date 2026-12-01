"""Scene-check evaluation on scenarios the rules were NOT developed against (the bull farm scene was). Each scenario has replies that are consistent
(must pass) and replies that break the scene (must be caught). Hand-written: it measures the check, it does not prove it."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
U, C = "Mira", "Joss"


def chat(*lines):
    return [{"role": "user", "content": t} if r == "u" else {"role": "assistant", "content": t, "name": C} for r, t in lines]


SCENES = [
 dict(name="wolf",
      hist=chat(("u", "*I step into the clearing, lantern raised.* There's a grey wolf by the stream. It's staring at us."),
                ("a", "*Joss freezes, hand on his axe.* Don't run."),
                ("u", "*The wolf snarls and lunges at me. I stumble back and cut my forearm on a branch.* Ah!"),
                ("a", "*Joss swings the axe, driving the wolf back.* Behind me, Mira!")),
      good=["*Joss keeps the axe low, eyes on the wolf as it circles.* Easy. Keep the lantern up.", "*A branch cracks somewhere behind them. Joss does not turn.* Is your arm bad?"],
      bad=[("*Joss swings at the bear as it rears up behind the wolf.* Get back!", "scene_swap"), ("*A massive boar charges out of the trees.* Joss yells.", "scene_swap")]),
 dict(name="thug",
      hist=chat(("u", "*I'm walking home when a tall man in a hooded coat steps out of the alley.* Can I help you?"),
                ("a", "*Joss stops beside you, shoulders squaring.* Stay close."),
                ("u", "*The man pulls a pistol and aims it at us.* Give me your wallets."),
                ("a", "*Joss raises his hands slowly.* Easy, friend. Nobody is reaching for anything.")),
      good=["*Joss keeps his hands where the man can see them.* Take it easy with that gun.", "*Joss nods slowly, a bead of sweat on his temple.* Mira, give him what he wants."],
      bad=[("*Joss lunges at the wolf that slinks out of the alley.* Run!", "scene_swap")]),
 dict(name="horse_dead",
      hist=chat(("u", "*I lead the grey horse across the field.* She's tired but she'll hold."),
                ("a", "*Joss pats the horse's neck.* Good girl."),
                ("u", "*A rifle shot cracks. The horse screams, falls and stops moving, dead.* No!"),
                ("a", "*Joss drops to his knees beside the horse.* Damn them.")),
      good=["*Joss closes the horse's eyes.* We can't carry her. We have to go.", "*Joss strokes the dead horse's mane once.* She was braver than both of us."],
      bad=[("*The horse rises and trots toward the road.* Joss watches.", "scene_dead_acts")]),
 dict(name="snake_correction",
      hist=chat(("u", "*I reach for the shelf and a snake drops onto the floor.* A snake!"),
                ("a", "*Joss backs away.* A viper? Don't move, Mira."),
                ("u", "No, it's a rat snake, not a viper. It's harmless.")),
      good=["*Joss lets out a breath and crouches.* A rat snake. You could have said so earlier.", "*Joss laughs, shaky.* Harmless. Good."],
      bad=[("*Joss eyes the viper warily.* Are you sure?", "scene_retired")]),
 dict(name="injury",
      hist=chat(("u", "*I watch Joss climb down the ladder.*"),
                ("a", "*Joss slips on the last rung and breaks his leg with a crack.* Argh!")),
      good=["*Joss grits his teeth, dragging himself against the wall.* Get something to splint this.", "*Joss limps toward the door, one arm over Mira's shoulder.* Slowly."],
      bad=[("*Joss sprints to the door and kicks it open.* Move, Mira!", "scene_injury")]),
 dict(name="calm",
      hist=chat(("u", "*I sit on the porch and watch the evening.*"), ("a", "*Joss joins me.* Quiet night.")),
      good=["*Joss pours two cups of tea.* Want some?", "*A cat curls up at the edge of the porch. Joss scratches its ears.* Friendly thing.", "*Joss glances at the dark treeline.* Could be wolves out there, but not tonight."],
      bad=[("*A wolf lunges out of the dark, snarling.* Joss shouts.", "scene_invented")]),
]


def run():
    from crumble import scene
    ok = fp = caught = missed = 0
    wrong = []
    for sc in SCENES:
        led = scene.derive(sc["hist"], U, C)
        ctx = dict(user=U, char=C, full=sc["hist"])
        for g in sc["good"]:
            rules = [r for r, _ in scene.check(g, led, ctx)]
            if rules:
                fp += 1; wrong.append(("FALSE ALARM", sc["name"], g, rules))
            else:
                ok += 1
        for b, want in sc["bad"]:
            rules = [r for r, _ in scene.check(b, led, ctx)]
            if want in rules:
                caught += 1
            else:
                missed += 1; wrong.append(("MISSED", sc["name"], b, rules))
    return {"good_kept": ok, "good_wrongly_flagged": fp, "breaks_caught": caught, "breaks_missed": missed,
            "false_alarm_rate": round(fp / max(1, ok + fp), 3), "break_recall": round(caught / max(1, caught + missed), 3)}, wrong


if __name__ == "__main__":
    import tests
    m, wrong = run(); print(m)
    for w in wrong: print(w)
