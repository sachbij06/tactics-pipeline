# Coach questionnaire: a coach describes their game model in plain English, and the answers become
# (1) the thresholds the pipeline uses and (2) the KPIs headlined in their scorecard.
#
#   CLI:      tactics-questionnaire game_model.yaml      (or: python -m tactics_pipeline.questionnaire)
#   Python:   answers = questionnaire.ask()  ->  questionnaire.save(answers, "game_model.yaml")
#             answers = questionnaire.load("game_model.yaml")
import copy
import sys

import pandas as pd
import yaml

from tactics_pipeline.pipeline import DEFAULT_CONFIG

# Each option is (stored key, what the coach sees)
QUESTIONS = [
    {
        "key": "identity",
        "kind": "one",
        "question": "How does your team want to attack?",
        "options": [
            ("patient possession", "Patient possession: keep the ball, long spells of passing"),
            ("build up then progress", "Build up then progress: play out from the back, then move it forward"),
            ("direct", "Direct: get the ball forward quickly, fewer passes"),
            ("counter-attacking", "Counter-attacking: win it and break fast"),
        ],
    },
    {
        "key": "areas",
        "kind": "rank",
        "question": "Where in the attacking third do you most want to get the ball?",
        "options": [
            ("wide", "Wide channels (touchline areas)"),
            ("half_space", "Half-spaces (between the wide channel and the middle)"),
            ("central", "Central channel (straight down the middle)"),
            ("box", "Into the penalty box"),
        ],
    },
    {
        "key": "finishing",
        "kind": "rank",
        "question": "How do you most want to create shots?",
        "options": [
            ("build_up_combination", "Combination play out of a build-up"),
            ("attacking_transition", "Attacking transitions / counters"),
            ("crosses", "Crosses from wide"),
            ("set_pieces", "Set pieces (corners and free kicks)"),
        ],
    },
    {
        "key": "build_up_starters",
        "kind": "many",
        "question": "Who starts your build-up?",
        "options": [
            ("Goalkeeper", "Goalkeeper"),
            ("Center Backs", "Centre-backs"),
            ("Full Backs", "Full-backs"),
            ("Defensive Midfield", "Defensive midfielder (the 6)"),
        ],
    },
    {
        "key": "min_passes",
        "kind": "number",
        "question": "How many completed passes make a possession count as a build-up?",
    },
    {
        "key": "transition_seconds",
        "kind": "number",
        "question": "How fast (in seconds) must an attack reach the final third to count as a transition?",
    },
]

HOW_TO_ANSWER = {
    "one": "Type one number, e.g. 2",
    "rank": "Type the numbers in order, most important first, e.g. 3,1,2,4 (you can give just your top few)",
    "many": "Type every number that applies, e.g. 1,2",
    "number": "Type a whole number",
}

# Suggested numbers for each identity (shown as the default for the last two questions)
IDENTITY_PRESETS = {
    "patient possession": {"min_passes": 8, "transition_seconds": 10},
    "build up then progress": {"min_passes": 5, "transition_seconds": 15},
    "direct": {"min_passes": 4, "transition_seconds": 20},
    "counter-attacking": {"min_passes": 5, "transition_seconds": 15},
}

DEFAULT_ANSWERS = {
    "identity": "build up then progress",
    "areas": ["half_space", "wide", "box", "central"],
    "finishing": ["build_up_combination", "attacking_transition", "crosses", "set_pieces"],
    "build_up_starters": ["Goalkeeper", "Center Backs"],
}

STARTER_POSITIONS = {
    "Goalkeeper": ["Goalkeeper"],
    "Center Backs": ["Center Back", "Left Center Back", "Right Center Back"],
    "Full Backs": ["Left Back", "Right Back", "Left Wing Back", "Right Wing Back"],
    "Defensive Midfield": ["Center Defensive Midfield", "Left Defensive Midfield", "Right Defensive Midfield"],
}

# Scorecard KPIs behind each answer (all "higher is better")
IDENTITY_KPIS = {
    "patient possession": ["build_up_share", "build_up_to_final_third_pct", "build_up_pm"],
    "build up then progress": ["build_up_pm", "build_up_to_final_third_pct", "progressive_pass_pm"],
    "direct": ["direct_share", "direct_pm", "direct_shot_pct"],
    "counter-attacking": ["direct_pm", "direct_shot_pct", "shot_transition_pm"],
}
AREA_KPIS = {"wide": "entry_wide_pm", "half_space": "entry_half_space_pm", "central": "entry_central_pm", "box": "box_entry_pm"}
FINISHING_KPIS = {
    "build_up_combination": ["shot_build_up_pm", "xg_build_up_pm"],
    "attacking_transition": ["shot_transition_pm", "xg_transition_pm"],
    "crosses": ["shot_cross_pm", "xg_cross_pm", "cross_completion_pct"],
    "set_pieces": ["shot_set_piece_pm", "xg_set_piece_pm"],
}


def label(q, key):
    return dict(q.get("options", []))[key] if q.get("options") else str(key)


def parse(q, reply):
    # Returns (answer, None) when valid, or (None, reason) so the caller can ask again
    if q["kind"] == "number":
        return (int(reply), None) if reply.isdigit() and int(reply) > 0 else (None, "please type a whole number above 0")

    keys = [k for k, _ in q["options"]]
    parts = [p.strip() for p in reply.replace(" ", ",").split(",") if p.strip()]
    if not all(p.isdigit() and 1 <= int(p) <= len(keys) for p in parts):
        return None, f"please use numbers between 1 and {len(keys)}"
    picked = [keys[int(p) - 1] for p in parts]
    if len(set(picked)) < len(picked):
        return None, "each number only once, please"

    if q["kind"] == "one":
        return (picked[0], None) if len(picked) == 1 else (None, "pick just one number")
    if q["kind"] == "rank":
        return picked + [k for k in keys if k not in picked], None  # unranked options go to the end
    return picked, None  # many


def ask(defaults=None):
    # Asks every question; Enter keeps the default shown. Without a keyboard (headless notebook run)
    # the defaults are used as they are.
    answers = dict(DEFAULT_ANSWERS, **(defaults or {}))
    print("Game model questionnaire. Press Enter on any question to keep the default.")
    try:
        for n, q in enumerate(QUESTIONS, 1):
            key = q["key"]
            if key in IDENTITY_PRESETS[answers["identity"]] and not (defaults or {}).get(key):
                answers[key] = IDENTITY_PRESETS[answers["identity"]][key]  # default follows the identity chosen above

            default = answers[key]
            if q["kind"] == "rank":
                shown = " > ".join(label(q, k) for k in default)
            elif q["kind"] == "many":
                shown = ", ".join(label(q, k) for k in default)
            else:
                shown = label(q, default)
            print(f"\nQ{n}. {q['question']}")
            for i, (_, text) in enumerate(q.get("options", []), 1):
                print(f"   {i}. {text}")
            print(f"   ({HOW_TO_ANSWER[q['kind']]}. Default: {shown})")

            while True:
                reply = input("   > ").strip()
                if not reply:
                    break
                value, problem = parse(q, reply)
                if problem is None:
                    answers[key] = value
                    break
                print(f"   Sorry, {problem}.")

            final = answers[key]
            if q["kind"] == "rank":
                print("   ->", " > ".join(label(q, k) for k in final))
            elif q["kind"] == "many":
                print("   ->", ", ".join(label(q, k) for k in final))
            else:
                print("   ->", label(q, final))
    except (EOFError, NotImplementedError):  # headless kernel raises StdinNotImplementedError
        print("No keyboard input available, so the default answers are used.")
        answers = dict(DEFAULT_ANSWERS, **(defaults or {}))
        preset = IDENTITY_PRESETS[answers["identity"]]
        answers["min_passes"] = answers.get("min_passes") or preset["min_passes"]
        answers["transition_seconds"] = answers.get("transition_seconds") or preset["transition_seconds"]

    print("\n" + summary(answers))
    return answers


def summary(answers):
    cfg = to_config(answers)
    q = {x["key"]: x for x in QUESTIONS}
    lines = [
        "Your game model",
        f"  Style:              {label(q['identity'], answers['identity'])}",
        f"  Attacking areas:    {' > '.join(label(q['areas'], k) for k in answers['areas'])}",
        f"  Creating shots:     {' > '.join(label(q['finishing'], k) for k in answers['finishing'])}",
        f"  Build-up starters:  {', '.join(label(q['build_up_starters'], k) for k in answers['build_up_starters'])}",
        "What the pipeline will count",
        f"  Build-up:   starts in your defensive third, {cfg['build_up']['min_passes']}+ completed passes",
        f"  Transition: starts in your half, reaches the final third in {cfg['direct']['max_seconds']}s or less "
        f"with {cfg['direct']['max_passes']} passes or fewer",
    ]
    return "\n".join(lines)


def save(answers, path):
    with open(path, "w") as f:
        f.write("# Coach game model, written by tactics_pipeline.questionnaire. Edit by hand or re-run the questionnaire.\n")
        yaml.safe_dump(answers, f, sort_keys=False)
    print(f"Saved to {path}")


def load(path):
    answers = dict(DEFAULT_ANSWERS, **yaml.safe_load(open(path)))
    preset = IDENTITY_PRESETS[answers["identity"]]
    answers.setdefault("min_passes", preset["min_passes"])
    answers.setdefault("transition_seconds", preset["transition_seconds"])
    return answers


def to_config(answers, base=None):
    cfg = copy.deepcopy(base) if base else yaml.safe_load(open(DEFAULT_CONFIG))
    preset = IDENTITY_PRESETS[answers["identity"]]

    cfg["build_up"]["min_passes"] = answers.get("min_passes") or preset["min_passes"]
    cfg["direct"]["max_seconds"] = answers.get("transition_seconds") or preset["transition_seconds"]
    cfg["build_up"]["starter_positions"] = [p for group in answers["build_up_starters"] for p in STARTER_POSITIONS[group]]
    if answers["identity"] == "direct":
        cfg["direct"]["max_passes"] = 4  # direct teams accept a lay-off or two on the way up
    return cfg


def scorecard(team_season, team, answers):
    kpis = IDENTITY_KPIS[answers["identity"]] + [AREA_KPIS[a] for a in answers["areas"]]
    for f in answers["finishing"]:
        kpis += FINISHING_KPIS[f]
    kpis = list(dict.fromkeys(kpis))  # drop repeats, keep the coach's priority order

    table = team_season.set_index("team")[kpis]
    return pd.DataFrame({
        "team": table.loc[team],
        "league_avg": table.mean(),
        "rank": table.rank(ascending=False).loc[team].astype(int),
        "of": len(table),
    }).round(3)


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "game_model.yaml"
    save(ask(), path)


if __name__ == "__main__":
    main()
