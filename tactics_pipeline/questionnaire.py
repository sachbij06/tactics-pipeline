# Coach questionnaire: a coach describes their game model in plain English, and the answers become
# (1) the thresholds the pipeline uses and (2) a scorecard of their KPIs, each with a target.
#
#   CLI:      tactics-questionnaire game_model.yaml      (or: python -m tactics_pipeline.questionnaire)
#   Python:   answers = questionnaire.ask()  ->  questionnaire.save(answers, "game_model.yaml")
#             answers = questionnaire.load("game_model.yaml")
#
# Questions branch: a question with a "when" rule is only asked if the earlier answers make it relevant
# (build-up questions for build-up teams, counterpress questions for pressing teams, and so on).
import copy
import sys

import pandas as pd
import yaml

from tactics_pipeline.features import POSITION_GROUPS
from tactics_pipeline.pipeline import DEFAULT_CONFIG

BUILD_UP_STYLES = ["patient possession", "build up then progress"]
TRANSITION_STYLES = ["direct", "counter-attacking"]

# Each option is (stored key, what the coach sees). "when" and "default" may use earlier answers (a).
QUESTIONS = [
    # --- everyone ---
    {"key": "identity", "name": "Attacking style", "section": "Your style", "kind": "one", "default": "build up then progress",
     "question": "How does your team want to attack?",
     "options": [("patient possession", "Patient possession: keep the ball, long spells of passing"),
                 ("build up then progress", "Build up then progress: play out from the back, then move it forward"),
                 ("direct", "Direct: get the ball forward quickly, fewer passes"),
                 ("counter-attacking", "Counter-attacking: win it and break fast")]},
    {"key": "out_of_possession", "name": "Without the ball", "section": "Your style", "kind": "one", "default": "mid block",
     "question": "Without the ball, where do you defend?",
     "options": [("high press", "High press: win it back high up the pitch"),
                 ("mid block", "Mid block: hold shape around halfway, press triggers in midfield"),
                 ("low block", "Low block: sit deep and protect the box")]},
    {"key": "areas", "name": "Attacking areas", "section": "Attacking", "kind": "rank", "default": ["half_space", "wide", "box", "central"],
     "question": "Where in the attacking third do you most want to get the ball?",
     "options": [("wide", "Wide channels (touchline areas)"),
                 ("half_space", "Half-spaces (between the wide channel and the middle)"),
                 ("central", "Central channel (straight down the middle)"),
                 ("box", "Into the penalty box")]},
    {"key": "finishing", "name": "Creating shots", "section": "Attacking", "kind": "rank",
     "default": ["build_up_combination", "attacking_transition", "crosses", "set_pieces"],
     "question": "How do you most want to create shots?",
     "options": [("build_up_combination", "Combination play out of a build-up"),
                 ("attacking_transition", "Attacking transitions / counters"),
                 ("crosses", "Crosses from wide"),
                 ("set_pieces", "Set pieces (corners and free kicks)")]},
    {"key": "no_loss_zones", "name": "Don't lose it in", "section": "Ball retention", "kind": "many", "default": ["defensive_third"],
     "question": "Where must your team NOT lose the ball?",
     "options": [("defensive_third", "Our defensive third"),
                 ("middle_third", "The middle third"),
                 ("central_own_half", "Central areas of our own half")]},
    {"key": "max_turnover_pct", "name": "Max turnover rate there", "section": "Ball retention", "kind": "number", "unit": "%", "default": 15,
     "question": "In those areas, what is the most you'll accept: % of on-ball actions that lose the ball? (league average is about 17%)"},

    # --- build-up teams ---
    {"key": "build_up_starters", "name": "Build-up starters", "section": "Build-up", "kind": "many", "when": lambda a: a["identity"] in BUILD_UP_STYLES,
     "default": ["Goalkeeper", "Center Backs"],
     "question": "Who starts your build-up?",
     "options": [("Goalkeeper", "Goalkeeper"), ("Center Backs", "Centre-backs"),
                 ("Full Backs", "Full-backs"), ("Defensive Midfield", "Defensive midfielder (the 6)")]},
    {"key": "min_passes", "name": "Build-up needs", "section": "Build-up", "kind": "number", "unit": "passes", "when": lambda a: a["identity"] in BUILD_UP_STYLES,
     "default": lambda a: {"patient possession": 8, "build up then progress": 5, "direct": 4, "counter-attacking": 4}[a["identity"]],
     "question": "How many completed passes make a possession count as a build-up?"},
    {"key": "exit_route", "name": "Exit route", "section": "Build-up", "kind": "one", "when": lambda a: a["identity"] in BUILD_UP_STYLES,
     "default": "six",
     "question": "How do you want to get the ball out of your defensive third?",
     "options": [("six", "Through the 6 (defensive midfielder)"),
                 ("full_backs", "Via the full-backs"),
                 ("long", "Long to the forwards (30+ yard pass)")]},
    {"key": "exit_route_target_pct", "name": "Build-ups using that route", "section": "Build-up", "kind": "number", "unit": "%", "when": lambda a: a["identity"] in BUILD_UP_STYLES,
     "default": 25,
     "question": "What % of your build-ups should leave the defensive third that way? (league range is roughly 5-35%)"},
    {"key": "secs_out_of_def_third", "name": "Out of def third within", "section": "Build-up", "kind": "number", "unit": "seconds", "when": lambda a: a["identity"] in BUILD_UP_STYLES,
     "default": lambda a: 10 if a["identity"] == "patient possession" else 7,
     "question": "In a build-up, how many seconds should it take to get from your defensive third into the middle third?"},
    {"key": "own_third_completion_target", "name": "Own-third completion", "section": "Build-up", "kind": "number", "unit": "%", "when": lambda a: a["identity"] in BUILD_UP_STYLES,
     "default": lambda a: 80 if a["identity"] == "patient possession" else 75,
     "question": "What pass completion % do you want in your own third? (league average is about 70%)"},

    # --- direct / counter teams ---
    {"key": "regain_zone", "name": "Win the ball in", "section": "Transition", "kind": "one", "when": lambda a: a["identity"] in TRANSITION_STYLES,
     "default": "middle",
     "question": "Where do you most want to win the ball to start attacks?",
     "options": [("defensive", "Our defensive third"), ("middle", "The middle third"), ("final", "Their defensive third")]},
    {"key": "secs_regain_to_middle", "name": "Regain to middle third within", "section": "Transition", "kind": "number", "unit": "seconds", "when": lambda a: a["identity"] in TRANSITION_STYLES,
     "default": 3,
     "question": "After winning the ball in your defensive third, how many seconds to reach the middle third?"},
    {"key": "transition_seconds", "name": "Regain to final third within", "section": "Transition", "kind": "number", "unit": "seconds", "when": lambda a: a["identity"] in TRANSITION_STYLES,
     "default": lambda a: {"patient possession": 8, "build up then progress": 12, "direct": 15, "counter-attacking": 10}[a["identity"]],
     "question": "After winning the ball in your own half, how many seconds to reach the final third?"},
    {"key": "counter_max_passes", "name": "Counter max passes", "section": "Transition", "kind": "number", "unit": "passes", "when": lambda a: a["identity"] in TRANSITION_STYLES,
     "default": lambda a: {"patient possession": 2, "build up then progress": 3, "direct": 4, "counter-attacking": 3}[a["identity"]],
     "question": "What's the most passes a counter-attack should take to reach the final third?"},

    # --- out of possession ---
    {"key": "counterpress_seconds", "name": "Counterpress window", "section": "Out of possession", "kind": "number", "unit": "seconds",
     "when": lambda a: a["out_of_possession"] == "high press", "default": 5,
     "question": "After losing the ball, how many seconds do you give yourselves to win it back (counterpress)?"},
    {"key": "counterpress_target_pct", "name": "Counterpress regain target", "section": "Out of possession", "kind": "number", "unit": "%",
     "when": lambda a: a["out_of_possession"] == "high press", "default": 18,
     "question": "What % of lost balls should you win back within that time? (league average is about 15%)"},
    {"key": "ppda_target", "name": "PPDA target", "section": "Out of possession", "kind": "number", "unit": "passes",
     "when": lambda a: a["out_of_possession"] in ["high press", "mid block"],
     "default": lambda a: 12 if a["out_of_possession"] == "high press" else 16,
     "question": "PPDA target: how many passes should opponents get in their own 60% of the pitch per defensive action of yours? Lower = more aggressive (league average is about 15-17)"},
    {"key": "box_shots_conceded_target", "name": "Max box shots conceded", "section": "Out of possession", "kind": "number", "unit": "per match",
     "when": lambda a: a["out_of_possession"] == "low block", "default": 7,
     "question": "Most shots from inside your box you'll accept per match? (league average is about 8-10)"},
]

HOW_TO_ANSWER = {
    "one": "Type one number, e.g. 2",
    "rank": "Type the numbers in order, most important first, e.g. 3,1,2,4 (you can give just your top few)",
    "many": "Type every number that applies, e.g. 1,2",
    "number": "Type a whole number",
}

# Scorecard KPIs behind the categorical answers (all "higher is better", no target)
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

KPI_LABELS = {
    "build_up_pm": "build-ups per match",
    "build_up_share": "% of possessions that are build-ups",
    "build_up_to_final_third_pct": "% of build-ups reaching the final third",
    "progressive_pass_pm": "progressive passes per match",
    "direct_pm": "transitions/direct attacks per match",
    "direct_share": "% of possessions that are direct",
    "direct_shot_pct": "% of direct attacks ending in a shot",
    "entry_wide_pm": "entries into wide channels per match",
    "entry_half_space_pm": "entries into half-spaces per match",
    "entry_central_pm": "entries into central channel per match",
    "box_entry_pm": "box entries per match",
    "shot_build_up_pm": "shots from build-up combinations per match",
    "xg_build_up_pm": "xG from build-up combinations per match",
    "shot_transition_pm": "shots from transitions per match",
    "xg_transition_pm": "xG from transitions per match",
    "shot_cross_pm": "shots from crosses per match",
    "xg_cross_pm": "xG from crosses per match",
    "cross_completion_pct": "cross completion",
    "shot_set_piece_pm": "shots from set pieces per match",
    "xg_set_piece_pm": "xG from set pieces per match",
    "turnover_pct_defensive_third": "% of actions losing the ball: defensive third",
    "turnover_pct_middle_third": "% of actions losing the ball: middle third",
    "turnover_pct_central_own_half": "% of actions losing the ball: central own half",
    "exit_share_six": "% of build-ups exiting through the 6",
    "exit_share_full_backs": "% of build-ups exiting via full-backs",
    "exit_share_long": "% of build-ups exiting long",
    "secs_out_of_def_third_build_up": "seconds: build-up start to middle third (median)",
    "own_third_completion_pct": "pass completion in own third",
    "regains_defensive_pm": "open-play regains per match: defensive third",
    "regains_middle_pm": "open-play regains per match: middle third",
    "regains_final_pm": "open-play regains per match: final third",
    "secs_regain_to_middle_third": "seconds: regain in def third to middle third (median)",
    "secs_regain_to_final_third": "seconds: regain in own half to final third (median)",
    "counterpress_regain_pct": "% of lost balls won back in counterpress window",
    "ppda": "PPDA (lower = more aggressive)",
    "box_shots_conceded_pm": "shots conceded from inside the box per match",
}


def default_for(q, answers):
    return q["default"](answers) if callable(q["default"]) else copy.deepcopy(q["default"])


def label(q, key):
    return dict(q["options"])[key] if "options" in q else f"{key} {q.get('unit', '')}".strip()


def show(q, value):
    if q["kind"] == "rank":
        return " > ".join(label(q, k) for k in value)
    if q["kind"] == "many":
        return ", ".join(label(q, k) for k in value)
    return label(q, value)


def parse(q, reply):
    # Returns (answer, None) when valid, or (None, reason) so the caller can ask again
    if q["kind"] == "number":
        top = 100 if q.get("unit") == "%" else 999
        if reply.isdigit() and 0 < int(reply) <= top:
            return int(reply), None
        return None, f"please type a whole number between 1 and {top}"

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
    # Walks the questions top to bottom, skipping branches that don't apply. Enter keeps the default.
    # Without a keyboard (a headless notebook run) every remaining question takes its default.
    defaults = defaults or {}
    answers = {}
    interactive = True
    section = None
    asked = 0
    print("Game model questionnaire. Press Enter on any question to keep the default.")

    for q in QUESTIONS:
        if "when" in q and not q["when"](answers):
            continue
        key = q["key"]
        default = defaults.get(key, default_for(q, answers))
        if not interactive:
            answers[key] = default
            continue

        asked += 1
        if q["section"] != section:
            section = q["section"]
            print(f"\n=== {section} ===")
        print(f"\nQ{asked}. {q['question']}")
        for i, (_, text) in enumerate(q.get("options", []), 1):
            print(f"   {i}. {text}")
        print(f"   ({HOW_TO_ANSWER[q['kind']]}. Default: {show(q, default)})")

        answers[key] = default
        try:
            while True:
                reply = input("   > ").strip()
                if not reply:
                    break
                value, problem = parse(q, reply)
                if problem is None:
                    answers[key] = value
                    break
                print(f"   Sorry, {problem}.")
        except (EOFError, NotImplementedError):  # headless kernel raises StdinNotImplementedError
            print("   No keyboard input available, so the defaults are used from here on.")
            interactive = False
        print("   ->", show(q, answers[key]))

    print("\n" + summary(answers))
    return answers


def summary(answers):
    cfg = to_config(answers)
    lines = ["Your game model"]
    for q in QUESTIONS:
        if q["key"] in answers:
            lines.append(f"  {q['name'] + ':':<31}{show(q, answers[q['key']])}")
    lines += [
        "What the pipeline will count",
        f"  Build-up:      starts in your defensive third, {cfg['build_up']['min_passes']}+ completed passes",
        f"  Transition:    starts in your half, reaches the final third in {cfg['direct']['max_seconds']}s or less "
        f"with {cfg['direct']['max_passes']} passes or fewer",
        f"  Counterpress:  ball won back within {cfg['counterpress']['seconds']}s of losing it",
    ]
    return "\n".join(lines)


def save(answers, path):
    with open(path, "w") as f:
        f.write("# Coach game model, written by tactics_pipeline.questionnaire. Edit by hand or re-run the questionnaire.\n")
        yaml.safe_dump(answers, f, sort_keys=False)
    print(f"Saved to {path}")


def load(path):
    return yaml.safe_load(open(path))


def value(answers, key):
    # The coach's answer, or the default that question would have suggested given their other answers
    if key in answers:
        return answers[key]
    q = next(q for q in QUESTIONS if q["key"] == key)
    return default_for(q, answers)


def to_config(answers, base=None):
    cfg = copy.deepcopy(base) if base else yaml.safe_load(open(DEFAULT_CONFIG))
    cfg["build_up"]["min_passes"] = value(answers, "min_passes")
    cfg["build_up"]["starter_positions"] = [p for group in value(answers, "build_up_starters") for p in POSITION_GROUPS[group]]
    cfg["direct"]["max_seconds"] = value(answers, "transition_seconds")
    cfg["direct"]["max_passes"] = value(answers, "counter_max_passes")
    cfg["counterpress"]["seconds"] = value(answers, "counterpress_seconds")
    return cfg


def scorecard(team_season, team, answers):
    # Rows: (section, kpi, target, lower_is_better), in the order the coach gave their priorities
    rows = [("Style", k, None, False) for k in IDENTITY_KPIS[answers["identity"]]]
    rows += [("Attacking areas", AREA_KPIS[a], None, False) for a in answers["areas"]]
    rows += [("Creating shots", k, None, False) for f in answers["finishing"] for k in FINISHING_KPIS[f]]
    rows += [("Ball retention", f"turnover_pct_{z}", answers["max_turnover_pct"] / 100, True) for z in answers["no_loss_zones"]]

    if "exit_route" in answers:
        rows += [
            ("Build-up", f"exit_share_{answers['exit_route']}", answers["exit_route_target_pct"] / 100, False),
            ("Build-up", "secs_out_of_def_third_build_up", answers["secs_out_of_def_third"], True),
            ("Build-up", "own_third_completion_pct", answers["own_third_completion_target"] / 100, False),
        ]
    if "regain_zone" in answers:
        rows += [
            ("Transition", f"regains_{answers['regain_zone']}_pm", None, False),
            ("Transition", "secs_regain_to_middle_third", answers["secs_regain_to_middle"], True),
            ("Transition", "secs_regain_to_final_third", answers["transition_seconds"], True),
        ]
    if "counterpress_target_pct" in answers:
        rows.append(("Out of possession", "counterpress_regain_pct", answers["counterpress_target_pct"] / 100, False))
    if "ppda_target" in answers:
        rows.append(("Out of possession", "ppda", answers["ppda_target"], True))
    if "box_shots_conceded_target" in answers:
        rows.append(("Out of possession", "box_shots_conceded_pm", answers["box_shots_conceded_target"], True))

    table = team_season.set_index("team")
    out = []
    for section, kpi, target, lower_is_better in dict.fromkeys(rows):  # drop repeats, keep order
        team_value = table.loc[team, kpi]
        rank = table[kpi].rank(ascending=lower_is_better, method="min").loc[team]  # ties share the better rank
        # no number from the coach: the bar is beating the league average
        target_from = "coach"
        if target is None:
            target, target_from = table[kpi].mean(), "league avg"
        if lower_is_better:
            hit = "yes" if team_value <= target else "no"
        else:
            hit = "yes" if team_value >= target else "no"
        out.append({"section": section, "measure": KPI_LABELS.get(kpi, kpi), "team": team_value, "target": target,
                    "target_from": target_from, "hit_target": hit, "league_avg": table[kpi].mean(),
                    "rank": int(rank), "of": len(table)})
    return pd.DataFrame(out).round(3)


# Player-level version of each answer: per-90 columns from aggregate.player_table
PLAYER_IDENTITY = {
    "patient possession": ["build_ups_started_p90", "progressive_pass_p90"],
    "build up then progress": ["build_ups_started_p90", "progressive_pass_p90"],
    "direct": ["direct_attacks_started_p90", "progressive_pass_p90"],
    "counter-attacking": ["direct_attacks_started_p90", "progressive_carry_p90"],
}
PLAYER_AREAS = {"wide": "entry_wide_p90", "half_space": "entry_half_space_p90", "central": "entry_central_p90", "box": "box_entry_p90"}
PLAYER_FINISHING = {"build_up_combination": ["build_ups_started_p90"], "attacking_transition": ["direct_attacks_started_p90"],
                    "crosses": ["cross_complete_p90"], "set_pieces": []}  # set-piece takers aren't tracked per player
PLAYER_OUT_OF_POSSESSION = {"high press": ["def_action_high_p90", "counterpress_regain_p90"],
                            "mid block": ["counterpress_regain_p90"], "low block": ["own_box_def_action_p90"]}


def player_scores(players, team, answers):
    cols = PLAYER_IDENTITY[answers["identity"]] + [PLAYER_AREAS[a] for a in answers["areas"]]
    cols += [c for f in answers["finishing"] for c in PLAYER_FINISHING[f]]
    cols += PLAYER_OUT_OF_POSSESSION[answers["out_of_possession"]]
    cols = list(dict.fromkeys(cols))

    # percentile against every qualifying player in the league, then the average across the model's metrics
    pct = players[cols].rank(pct=True) * 100
    pct.columns = [c.removesuffix("_p90") + "_pct" for c in cols]
    scored = players[["team", "player", "minutes"]].join(pct)
    scored["game_model_pct"] = pct.mean(axis=1)
    mine = scored[scored["team"] == team].drop(columns="team")
    return mine.sort_values("game_model_pct", ascending=False).round(0).reset_index(drop=True)


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "game_model.yaml"
    save(ask(), path)


if __name__ == "__main__":
    main()
