# Scorecard layer. Checks the team and its players against the coaches answers from questionnaire.py
import pandas as pd

# KPIs for the answers that are picks, not numbers. Higher is better and the target is the league avg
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


def scorecard(team_season, team, answers):
    # rows are (section, kpi, target, lower_is_better) in the order the coach ranked them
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
    for section, kpi, target, lower_is_better in dict.fromkeys(rows):  # drop repeats
        team_value = table.loc[team, kpi]
        rank = table[kpi].rank(ascending=lower_is_better, method="min").loc[team]  # ties get the better rank
        # if the coach didn't give a number the target is the league avg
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


# player version of each answer, using the per 90 columns from aggregate.player_table
PLAYER_IDENTITY = {
    "patient possession": ["build_ups_started_p90", "progressive_pass_p90"],
    "build up then progress": ["build_ups_started_p90", "progressive_pass_p90"],
    "direct": ["direct_attacks_started_p90", "progressive_pass_p90"],
    "counter-attacking": ["direct_attacks_started_p90", "progressive_carry_p90"],
}
PLAYER_AREAS = {"wide": "entry_wide_p90", "half_space": "entry_half_space_p90", "central": "entry_central_p90", "box": "box_entry_p90"}
PLAYER_FINISHING = {"build_up_combination": ["build_ups_started_p90"], "attacking_transition": ["direct_attacks_started_p90"],
                    "crosses": ["cross_complete_p90"], "set_pieces": []}  # we don't track set piece takers per player
PLAYER_OUT_OF_POSSESSION = {"high press": ["def_action_high_p90", "counterpress_regain_p90"],
                            "mid block": ["counterpress_regain_p90"], "low block": ["own_box_def_action_p90"]}


def player_scores(players, team, answers):
    cols = PLAYER_IDENTITY[answers["identity"]] + [PLAYER_AREAS[a] for a in answers["areas"]]
    cols += [c for f in answers["finishing"] for c in PLAYER_FINISHING[f]]
    cols += PLAYER_OUT_OF_POSSESSION[answers["out_of_possession"]]
    cols = list(dict.fromkeys(cols))

    # percentile vs every player in the league over the minutes cutoff, then avg across the game model metrics
    pct = players[cols].rank(pct=True) * 100
    pct.columns = [c.removesuffix("_p90") + "_pct" for c in cols]
    scored = players[["team", "player", "minutes"]].join(pct)
    scored["game_model_pct"] = pct.mean(axis=1)
    mine = scored[scored["team"] == team].drop(columns="team")
    return mine.sort_values("game_model_pct", ascending=False).round(0).reset_index(drop=True)
