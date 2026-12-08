# Aggregation layer: coach-facing team and player tables.
import pandas as pd

EVENT_FLAGS = ["progressive_pass", "progressive_carry", "final_third_entry",
               "entry_wide", "entry_half_space", "entry_central", "box_entry", "wide_box_entry",
               "cross", "cross_complete", "own_box_def_action"]
POSS_FLAGS = ["possessions", "shots", "xg", "build_up", "build_up_from_back", "build_up_final_third",
              "direct", "direct_shot", "shot_build_up", "shot_transition", "shot_cross", "shot_set_piece",
              "xg_build_up", "xg_transition", "xg_cross", "xg_set_piece"]


def team_tables(df, poss):
    poss = poss.copy()
    poss["possessions"] = 1
    poss["build_up_final_third"] = poss["build_up"] & poss["reached_final_third"]
    poss["direct_shot"] = poss["direct"] & (poss["shots"] > 0)
    for origin in ["build_up", "transition", "cross", "set_piece"]:
        poss[f"xg_{origin}"] = poss["xg"].where(poss[f"shot_{origin}"], 0)

    poss_counts = poss.groupby(["match_id", "team"])[POSS_FLAGS].sum()
    event_counts = df.groupby(["match_id", "team"])[EVENT_FLAGS].sum()
    team_match = poss_counts.join(event_counts).reset_index()

    # Season: totals, per-match averages, then the conversion rates coaches ask about
    season = team_match.drop(columns="match_id").groupby("team").sum()
    matches = team_match.groupby("team")["match_id"].nunique()
    per_match = season.div(matches, axis=0).add_suffix("_pm")
    season = season.join(per_match)
    season.insert(0, "matches", matches)

    season["build_up_share"] = season["build_up"] / season["possessions"]
    season["build_up_to_final_third_pct"] = season["build_up_final_third"] / season["build_up"]
    season["direct_share"] = season["direct"] / season["possessions"]
    season["direct_shot_pct"] = season["direct_shot"] / season["direct"]
    season["cross_completion_pct"] = season["cross_complete"] / season["cross"]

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
