# Aggregation layer: coach-facing team and player tables.
import pandas as pd

RETENTION_ZONES = ["defensive_third", "middle_third", "central_own_half"]
EVENT_FLAGS = ["progressive_pass", "progressive_carry", "final_third_entry",
               "entry_wide", "entry_half_space", "entry_central", "box_entry", "wide_box_entry",
               "cross", "cross_complete", "shot_in_box", "own_box_def_action",
               "pass_own_third", "pass_own_third_complete", "pass_own_60", "def_action_high",
               "turnover", "counterpress_regain"]
EVENT_FLAGS += [f"{kind}_{zone}" for zone in RETENTION_ZONES for kind in ("actions", "turnovers")]
POSS_FLAGS = ["possessions", "shots", "xg", "build_up", "build_up_from_back", "build_up_final_third",
              "direct", "direct_shot", "shot_build_up", "shot_transition", "shot_cross", "shot_set_piece",
              "xg_build_up", "xg_transition", "xg_cross", "xg_set_piece",
              "regains_defensive", "regains_middle", "regains_final",
              "exit_long", "exit_full_backs", "exit_six", "exit_other"]


def team_tables(df, poss):
    poss = poss.copy()
    poss["possessions"] = 1
    poss["build_up_final_third"] = poss["build_up"] & poss["reached_final_third"]
    poss["direct_shot"] = poss["direct"] & (poss["shots"] > 0)
    for origin in ["build_up", "transition", "cross", "set_piece"]:
        poss[f"xg_{origin}"] = poss["xg"].where(poss[f"shot_{origin}"], 0)
    for t in ["defensive", "middle", "final"]:
        poss[f"regains_{t}"] = poss["open_play_start"] & (poss["start_third"] == t)
    for route in ["long", "full_backs", "six", "other"]:
        poss[f"exit_{route}"] = poss["build_up"] & (poss["exit_route"] == route)

    poss_counts = poss.groupby(["match_id", "team"])[POSS_FLAGS].sum()
    event_counts = df.groupby(["match_id", "team"])[EVENT_FLAGS].sum()
    team_match = poss_counts.join(event_counts).reset_index()

    # the opponent's numbers on the same row: needed for PPDA and shots conceded
    opp = team_match[["match_id", "team", "pass_own_60", "shots", "shot_in_box"]]
    opp = opp.rename(columns={"team": "opponent", "pass_own_60": "opp_pass_own_60", "shots": "shots_conceded", "shot_in_box": "box_shots_conceded"})
    team_match = team_match.merge(opp, on="match_id")
    team_match = team_match[team_match["team"] != team_match["opponent"]].reset_index(drop=True)

    # Season: totals, per-match averages, then rates
    season = team_match.drop(columns=["match_id", "opponent"]).groupby("team").sum()
    matches = team_match.groupby("team")["match_id"].nunique()
    per_match = season.div(matches, axis=0).add_suffix("_pm")
    season = season.join(per_match)
    season.insert(0, "matches", matches)

    season["build_up_share"] = season["build_up"] / season["possessions"]
    season["build_up_to_final_third_pct"] = season["build_up_final_third"] / season["build_up"]
    season["direct_share"] = season["direct"] / season["possessions"]
    season["direct_shot_pct"] = season["direct_shot"] / season["direct"]
    season["cross_completion_pct"] = season["cross_complete"] / season["cross"]
    season["own_third_completion_pct"] = season["pass_own_third_complete"] / season["pass_own_third"]
    season["counterpress_regain_pct"] = season["counterpress_regain"] / season["turnover"]
    season["ppda"] = season["opp_pass_own_60"] / season["def_action_high"]
    for zone in RETENTION_ZONES:
        season[f"turnover_pct_{zone}"] = season[f"turnovers_{zone}"] / season[f"actions_{zone}"]
    exits = season[["exit_long", "exit_full_backs", "exit_six", "exit_other"]]
    for route in ["long", "full_backs", "six"]:
        season[f"exit_share_{route}"] = season[f"exit_{route}"] / exits.sum(axis=1)

    # clocks: medians, so one very slow or very fast possession can't swing them
    build_ups = poss[poss["build_up"]]
    season["secs_out_of_def_third_build_up"] = build_ups.groupby("team")["seconds_to_middle_third"].median()
    regains_deep = poss[poss["open_play_start"] & (poss["start_third"] == "defensive")]
    season["secs_regain_to_middle_third"] = regains_deep.groupby("team")["seconds_to_middle_third"].median()
    regains_own_half = poss[poss["open_play_start"] & (poss["start_x"] < 60) & poss["reached_final_third"]]
    season["secs_regain_to_final_third"] = regains_own_half.groupby("team")["seconds_to_final_third"].median()

    return team_match, season.reset_index()


def player_table(df, poss, minutes, min_minutes=0):
    players = minutes.groupby(["team", "player_id"]).agg(
        player=("player", "first"), matches=("match_id", "nunique"), minutes=("minutes", "sum")
    )
    players = players.join(df.groupby(["team", "player_id"])[EVENT_FLAGS].sum())

    # possessions credited to the player who made the first pass of them
    starters = poss.rename(columns={"starter_player_id": "player_id"})
    players["build_ups_started"] = starters[starters["build_up"]].groupby(["team", "player_id"]).size()
    players["direct_attacks_started"] = starters[starters["direct"]].groupby(["team", "player_id"]).size()

    players = players.fillna(0)
    players = players[players["minutes"] >= min_minutes]

    stat_cols = [c for c in players.columns if c not in ("player", "matches", "minutes")]
    per90 = players[stat_cols].div(players["minutes"], axis=0) * 90
    players = players.join(per90.add_suffix("_p90")).reset_index()
    players["player_id"] = players["player_id"].astype(int)
    return players.sort_values(["team", "minutes"], ascending=[True, False]).reset_index(drop=True)
