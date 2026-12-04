# Modelling layer: turn clean events into tactical flags.
# Two grains: event-level flags (a pass into the wide channel) and possession-level
# flags (this possession was a build-up / a direct attack). Thresholds come from models.yaml.
import numpy as np
import pandas as pd

DEFENSIVE_TYPES = ["Clearance", "Interception", "Block", "Ball Recovery"]


def add_event_features(df, cfg):
    z, prog, models = cfg["zones"], cfg["progressive"], cfg["models"]
    df = df.copy()
    lo, hi = z["wide_channel_y"], 80 - z["wide_channel_y"]

    moved = df["pass_complete"] | (df["type"] == "Carry")  # ball actually got from (x,y) to (end_x,end_y)
    start_d = np.hypot(120 - df["x"], 40 - df["y"])
    end_d = np.hypot(120 - df["end_x"], 40 - df["end_y"])
    df["progressive"] = moved & (end_d <= (1 - prog["min_closer_pct"]) * start_d) & (df["end_x"] - df["x"] >= prog["min_x_gain"])
    df["progressive_pass"] = df["progressive"] & (df["type"] == "Pass")
    df["progressive_carry"] = df["progressive"] & (df["type"] == "Carry")

    start_box = (df["x"] > z["box_x"]) & df["y"].between(z["box_y_min"], z["box_y_max"])
    end_box = (df["end_x"] > z["box_x"]) & df["end_y"].between(z["box_y_min"], z["box_y_max"])
    df["final_third_entry"] = moved & (df["x"] <= z["final_third_x"]) & (df["end_x"] > z["final_third_x"])
    df["box_entry"] = moved & end_box & ~start_box

    if models["wide"]["enabled"]:
        start_wide = (df["x"] > z["final_third_x"]) & ((df["y"] < lo) | (df["y"] > hi))
        end_wide = (df["end_x"] > z["final_third_x"]) & ((df["end_y"] < lo) | (df["end_y"] > hi))
        wide_mover = df["pass_complete"] | ((df["type"] == "Carry") & models["wide"]["count_carries"])
        df["wide_entry"] = wide_mover & end_wide & ~start_wide
        df["cross"] = (df["type"] == "Pass") & df["pass_cross"]
        df["cross_complete"] = df["cross"] & df["pass_complete"]
        df["wide_box_entry"] = moved & start_wide & end_box
        # coordinates are from the acting team's view, so x < 18 is always *their own* box
        own_box = (df["x"] < 120 - z["box_x"]) & df["y"].between(z["box_y_min"], z["box_y_max"])
        tackle_won = (df["type"] == "Duel") & (df["duel_type"] == "Tackle") & df["duel_outcome"].isin(["Won", "Success In Play", "Success Out"])
        df["own_box_def_action"] = own_box & (df["type"].isin(DEFENSIVE_TYPES) | tackle_won)

    return df


def build_possessions(df, cfg):
    z, models = cfg["zones"], cfg["models"]
    keys = ["match_id", "possession"]

    # only the attacking team's actions define the possession
    own = df[(df["team"] == df["possession_team"]) & df["x"].notna()].copy()
    own["is_shot"] = own["type"] == "Shot"
    own["is_goal"] = own["shot_outcome"] == "Goal"
    in_final_third = (own["x"] > z["final_third_x"]) | (own["end_x"] > z["final_third_x"])
    own["final_third_time"] = own["elapsed"].where(in_final_third)

    poss = own.groupby(keys).agg(
        team=("possession_team", "first"),
        play_pattern=("play_pattern", "first"),
        start_x=("x", "first"),
        start_time=("elapsed", "first"),
        passes=("pass_complete", "sum"),
        xg=("shot_statsbomb_xg", "sum"),
        shot=("is_shot", "max"),
        goal=("is_goal", "max"),
        reach_final_third_time=("final_third_time", "min"),
    )
    poss["reached_final_third"] = poss["reach_final_third_time"].notna()
    poss["seconds_to_final_third"] = poss["reach_final_third_time"] - poss["start_time"]

    # completed passes up to the moment the ball first got into the final third
    own = own.join(poss["reach_final_third_time"], on=keys)
    own["pass_before_final_third"] = own["pass_complete"] & (own["elapsed"] <= own["reach_final_third_time"])
    poss["passes_to_final_third"] = own.groupby(keys)["pass_before_final_third"].sum()

    # the player who made the first pass "started" the possession
    first_pass = own[own["type"] == "Pass"].groupby(keys)[["player", "player_id", "position"]].first()
    poss = poss.join(first_pass.add_prefix("starter_"))

    if models["build_up"]["enabled"]:
        m = models["build_up"]
        poss["build_up"] = (poss["start_x"] <= m["start_max_x"]) & (poss["passes"] >= m["min_passes"])
        poss["build_up_from_back"] = poss["build_up"] & poss["starter_position"].isin(m["starter_positions"])

    if models["direct"]["enabled"]:
        m = models["direct"]
        poss["direct"] = (
            (poss["start_x"] <= m["start_max_x"])
            & poss["reached_final_third"]
            & (poss["seconds_to_final_third"] <= m["max_seconds"])
            & (poss["passes_to_final_third"] <= m["max_passes"])
        )

    return poss.reset_index()
