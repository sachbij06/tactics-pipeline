# Aggregation layer: coach-facing team and player tables.
# Columns appear only for the models switched on in the config, so the output
# shape follows the coach's tactical model rather than a fixed report.
import pandas as pd

EVENT_FLAGS = ["progressive_pass", "progressive_carry", "final_third_entry", "box_entry",
               "wide_entry", "cross", "cross_complete", "wide_box_entry", "own_box_def_action"]


def team_tables(df, poss):
    poss = poss.copy()
    poss["possessions"] = 1
    poss_cols = ["possessions", "shot", "xg"]

    if "build_up" in poss:
        poss["build_up_final_third"] = poss["build_up"] & poss["reached_final_third"]
        poss["build_up_shot"] = poss["build_up"] & poss["shot"]
        poss_cols += ["build_up", "build_up_from_back", "build_up_final_third", "build_up_shot"]

    if "direct" in poss:
        poss["direct_shot"] = poss["direct"] & poss["shot"]
        poss["direct_xg"] = poss["xg"].where(poss["direct"], 0)
        poss_cols += ["direct", "direct_shot", "direct_xg"]

    flags = [f for f in EVENT_FLAGS if f in df]
    poss_counts = poss.groupby(["match_id", "team"])[poss_cols].sum()
    event_counts = df.groupby(["match_id", "team"])[flags].sum()
    team_match = poss_counts.join(event_counts).reset_index()

    # Season: totals, per-match averages, then the conversion rates coaches ask about
    season = team_match.drop(columns="match_id").groupby("team").sum()
    matches = team_match.groupby("team")["match_id"].nunique()
    per_match = season.div(matches, axis=0).add_suffix("_pm")
    season = season.join(per_match)
    season.insert(0, "matches", matches)

    if "build_up" in season:
        season["build_up_to_final_third_pct"] = season["build_up_final_third"] / season["build_up"]
        season["build_up_shot_pct"] = season["build_up_shot"] / season["build_up"]
        season["build_up_share"] = season["build_up"] / season["possessions"]
    if "direct" in season:
        season["direct_shot_pct"] = season["direct_shot"] / season["direct"]
        season["direct_share"] = season["direct"] / season["possessions"]
    if "cross" in season:
        season["cross_completion_pct"] = season["cross_complete"] / season["cross"]

    return team_match, season.reset_index()


def player_table(df, poss, minutes, min_minutes=0):
    flags = [f for f in EVENT_FLAGS if f in df]
    players = minutes.groupby(["team", "player_id"]).agg(
        player=("player", "first"), matches=("match_id", "nunique"), minutes=("minutes", "sum")
    )

    counts = df.groupby(["team", "player_id"])[flags].sum()
    players = players.join(counts)

    # possessions credited to the player who made the first pass of them
    starters = poss.rename(columns={"starter_player_id": "player_id"})
    if "build_up" in poss:
        players["build_ups_started"] = starters[starters["build_up"]].groupby(["team", "player_id"]).size()
    if "direct" in poss:
        players["direct_attacks_started"] = starters[starters["direct"]].groupby(["team", "player_id"]).size()

    players = players.fillna(0)
    players = players[players["minutes"] >= min_minutes]

    stat_cols = [c for c in players.columns if c not in ("player", "matches", "minutes")]
    per90 = players[stat_cols].div(players["minutes"], axis=0) * 90
    players = players.join(per90.add_suffix("_p90")).reset_index()
    players["player_id"] = players["player_id"].astype(int)
    return players.sort_values(["team", "minutes"], ascending=[True, False]).reset_index(drop=True)
