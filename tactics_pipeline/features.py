# Modelling layer: turn clean events into tactical flags.
# Two grains: event-level flags (a pass into the half-space) and possession-level
# flags (this possession was a build-up, this shot came from a cross). Thresholds come from the config.
import numpy as np

DEFENSIVE_TYPES = ["Clearance", "Interception", "Block", "Ball Recovery"]
LANES = ["wide", "half_space", "central"]


def lane(y, z):
    is_wide = (y < z["wide_y"]) | (y > 80 - z["wide_y"])
    is_half_space = (y < z["half_space_y"]) | (y > 80 - z["half_space_y"])
    return np.select([is_wide, is_half_space], ["wide", "half_space"], "central")


def add_event_features(df, cfg):
    z, prog = cfg["zones"], cfg["progressive"]
    df = df.copy()

    moved = df["pass_complete"] | (df["type"] == "Carry")  # ball actually got from (x,y) to (end_x,end_y)
    start_d = np.hypot(120 - df["x"], 40 - df["y"])
    end_d = np.hypot(120 - df["end_x"], 40 - df["end_y"])
    df["progressive"] = moved & (end_d <= (1 - prog["min_closer_pct"]) * start_d) & (df["end_x"] - df["x"] >= prog["min_x_gain"])
    df["progressive_pass"] = df["progressive"] & (df["type"] == "Pass")
    df["progressive_carry"] = df["progressive"] & (df["type"] == "Carry")
    df["final_third_entry"] = moved & (df["x"] <= z["final_third_x"]) & (df["end_x"] > z["final_third_x"])

    # attacking-third entries by lane: ball arrives in that lane of the final third from somewhere else
    start_ft = df["x"] > z["final_third_x"]
    end_ft = df["end_x"] > z["final_third_x"]
    start_lane = lane(df["y"], z)
    end_lane = lane(df["end_y"], z)
    for name in LANES:
        df[f"entry_{name}"] = moved & end_ft & (end_lane == name) & ~(start_ft & (start_lane == name))

    start_box = (df["x"] > z["box_x"]) & df["y"].between(z["box_y_min"], z["box_y_max"])
    end_box = (df["end_x"] > z["box_x"]) & df["end_y"].between(z["box_y_min"], z["box_y_max"])
    df["box_entry"] = moved & end_box & ~start_box
    df["wide_box_entry"] = moved & start_ft & (start_lane == "wide") & end_box

    df["cross"] = (df["type"] == "Pass") & df["pass_cross"]
    df["cross_complete"] = df["cross"] & df["pass_complete"]
    cross_ids = df.loc[df["cross"], "id"]
    df["cross_shot"] = (df["type"] == "Shot") & df["shot_key_pass_id"].isin(cross_ids)

    # coordinates are from the acting team's view, so x < 18 is always *their own* box
    own_box = (df["x"] < 120 - z["box_x"]) & df["y"].between(z["box_y_min"], z["box_y_max"])
    tackle_won = (df["type"] == "Duel") & (df["duel_type"] == "Tackle") & df["duel_outcome"].isin(["Won", "Success In Play", "Success Out"])
    df["own_box_def_action"] = own_box & (df["type"].isin(DEFENSIVE_TYPES) | tackle_won)

    return df


def build_possessions(df, cfg):
    z, bu, di = cfg["zones"], cfg["build_up"], cfg["direct"]
    keys = ["match_id", "possession"]

    # only the attacking team's actions define the possession
    own = df[(df["team"] == df["possession_team"]) & df["x"].notna()].copy()
    own["is_shot"] = own["type"] == "Shot"
    own["is_goal"] = own["shot_outcome"] == "Goal"
    in_final_third = (own["x"] > z["final_third_x"]) | (own["end_x"] > z["final_third_x"])
    own["final_third_time"] = own["elapsed"].where(in_final_third)
    own["shot_time"] = own["elapsed"].where(own["is_shot"])

    poss = own.groupby(keys).agg(
        team=("possession_team", "first"),
        play_pattern=("play_pattern", "first"),
        start_x=("x", "first"),
        start_time=("elapsed", "first"),
        passes=("pass_complete", "sum"),
        shots=("is_shot", "sum"),
        xg=("shot_statsbomb_xg", "sum"),
        goal=("is_goal", "max"),
        cross_shot=("cross_shot", "max"),
        reach_final_third_time=("final_third_time", "min"),
        first_shot_time=("shot_time", "min"),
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

    poss["build_up"] = (poss["start_x"] <= bu["start_max_x"]) & (poss["passes"] >= bu["min_passes"])
    poss["build_up_from_back"] = poss["build_up"] & poss["starter_position"].isin(bu["starter_positions"])
    poss["direct"] = (
        (poss["start_x"] <= di["start_max_x"])
        & poss["reached_final_third"]
        & (poss["seconds_to_final_third"] <= di["max_seconds"])
        & (poss["passes_to_final_third"] <= di["max_passes"])
    )

    # how each shot-ending possession was created. Tags overlap on purpose:
    # a build-up that ends in a cross-assisted shot counts as both.
    has_shot = poss["shots"] > 0
    poss["shot_build_up"] = has_shot & poss["build_up"]
    poss["shot_transition"] = has_shot & (poss["direct"] | (poss["play_pattern"] == "From Counter"))
    poss["shot_cross"] = has_shot & poss["cross_shot"].astype(bool)
    sp = cfg["set_piece"]
    quick_shot = (poss["first_shot_time"] - poss["start_time"]) <= sp["max_seconds"]
    poss["shot_set_piece"] = has_shot & poss["play_pattern"].isin(sp["patterns"]) & quick_shot

    return poss.reset_index()
