# Coach questionnaire: turns a coach's description of their game model into
# (1) the thresholds the pipeline uses and (2) the KPIs headlined in their scorecard.
import copy

import pandas as pd
import yaml

from tactics_pipeline.pipeline import DEFAULT_CONFIG

# (key, question, kind, options). kind: one = pick one, rank = order all, many = pick any, number
QUESTIONS = [
    ("identity", "How does your team want to attack?", "one",
     ["patient possession", "build up then progress", "direct", "counter-attacking"]),
    ("areas", "Rank the areas of the attacking third you most want to get the ball into.", "rank",
     ["wide", "half_space", "central", "box"]),
    ("finishing", "Rank the ways you most want to create shots.", "rank",
     ["build_up_combination", "attacking_transition", "crosses", "set_pieces"]),
    ("build_up_starters", "Who starts your build-up?", "many",
     ["Goalkeeper", "Center Backs", "Full Backs", "Defensive Midfield"]),
    ("min_passes", "How many completed passes make a possession a 'build-up'?", "number", None),
    ("transition_seconds", "How fast (seconds) must an attack reach the final third to count as a transition?", "number", None),
]

# What each identity implies when the coach doesn't give a number themselves
IDENTITY_PRESETS = {
    "patient possession": {"min_passes": 8, "transition_seconds": 10},
    "build up then progress": {"min_passes": 5, "transition_seconds": 15},
    "direct": {"min_passes": 4, "transition_seconds": 20},
    "counter-attacking": {"min_passes": 5, "transition_seconds": 15},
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


def ask(defaults):
    # Interactive in Jupyter; when the notebook runs headless (no keyboard) the defaults are used.
    # Pressing Enter on any question keeps its default.
    answers = dict(defaults)
    try:
        for key, question, kind, options in QUESTIONS:
            print(f"\n{question}  [default: {defaults[key]}]")
            if options:
                for i, opt in enumerate(options, 1):
                    print(f"  {i}. {opt}")
            reply = input("> ").strip()
            if not reply:
                continue
            if kind == "number":
                answers[key] = int(reply)
            elif kind == "one":
                answers[key] = options[int(reply) - 1]
            else:  # rank / many: comma-separated option numbers, e.g. "2,1,4,3"
                answers[key] = [options[int(n) - 1] for n in reply.split(",")]
    except (EOFError, NotImplementedError):  # headless kernel raises StdinNotImplementedError
        print("No keyboard input available, using the preset answers.")
        return dict(defaults)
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
