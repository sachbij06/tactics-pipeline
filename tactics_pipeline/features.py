# Modelling layer: turn clean events into tactical flags.
# Two grains: event-level flags (a pass into the half-space, a turnover in our own third) and
# possession-level flags (this possession was a build-up, this shot came from a cross,
# we won the ball back within 5 seconds). Thresholds come from the config.
import numpy as np
import pandas as pd

DEFENSIVE_TYPES = ["Clearance", "Interception", "Block", "Ball Recovery"]
LANES = ["wide", "half_space", "central"]
RESTART_PASS_TYPES = ["Goal Kick", "Corner", "Free Kick", "Throw-in", "Kick Off"]
POSITION_GROUPS = {
    "Goalkeeper": ["Goalkeeper"],
    "Center Backs": ["Center Back", "Left Center Back", "Right Center Back"],
    "Full Backs": ["Left Back", "Right Back", "Left Wing Back", "Right Wing Back"],
    "Defensive Midfield": ["Center Defensive Midfield", "Left Defensive Midfield", "Right Defensive Midfield"],
}


def lane(y, z):
    is_wide = (y < z["wide_y"]) | (y > 80 - z["wide_y"])
    is_half_space = (y < z["half_space_y"]) | (y > 80 - z["half_space_y"])
    return np.select([is_wide, is_half_space], ["wide", "half_space"], "central")


def third(x):
    return np.select([x < 40, x < 80], ["defensive", "middle"], "final")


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
    df["shot_in_box"] = (df["type"] == "Shot") & start_box

    # coordinates are from the acting team's view, so x < 18 is always *their own* box
    own_box = (df["x"] < 120 - z["box_x"]) & df["y"].between(z["box_y_min"], z["box_y_max"])
    tackle = (df["type"] == "Duel") & (df["duel_type"] == "Tackle")
    tackle_won = tackle & df["duel_outcome"].isin(["Won", "Success In Play", "Success Out"])
    df["own_box_def_action"] = own_box & (df["type"].isin(DEFENSIVE_TYPES) | tackle_won)

    # ball retention: open-play on-ball actions and the ones that lost the ball, per coach zone
    open_play_pass = (df["type"] == "Pass") & ~df["pass_type"].isin(RESTART_PASS_TYPES)
    df["ball_action"] = open_play_pass | df["type"].isin(["Carry", "Dribble", "Miscontrol", "Dispossessed"])
    lost_pass = open_play_pass & df["pass_outcome"].isin(["Incomplete", "Out"])
    lost_dribble = (df["type"] == "Dribble") & (df["dribble_outcome"] == "Incomplete")
    df["turnover"] = lost_pass | lost_dribble | df["type"].isin(["Miscontrol", "Dispossessed"])
    for name, zone in cfg["retention_zones"].items():
        in_zone = df["x"].between(zone.get("x_min", 0), zone.get("x_max", 120), inclusive="left")
        if zone.get("central_only"):
            in_zone &= start_lane == "central"
        df[f"actions_{name}"] = df["ball_action"] & in_zone
        df[f"turnovers_{name}"] = df["turnover"] & in_zone

    # counterpress: after a turnover, did the same team win the ball back within N seconds?
    # Done at event level: feeds differ in whether a brief opponent touch starts a new possession.
    df["ball_win"] = df["type"].isin(["Ball Recovery", "Interception"]) | tackle_won
    losses = df.loc[df["turnover"], ["match_id", "team", "elapsed"]].rename_axis("row").reset_index().sort_values("elapsed")
    wins = df.loc[df["ball_win"], ["match_id", "team", "elapsed"]].rename(columns={"elapsed": "win_time"}).sort_values("win_time")
    nearest = pd.merge_asof(losses, wins, left_on="elapsed", right_on="win_time", by=["match_id", "team"],
                            direction="forward", allow_exact_matches=False)
    won_back = (nearest["win_time"] - nearest["elapsed"]) <= cfg["counterpress"]["seconds"]
    df["counterpress_regain"] = False
    df.loc[nearest.loc[won_back, "row"], "counterpress_regain"] = True

    df["pass_own_third"] = open_play_pass & (df["x"] < 40)
    df["pass_own_third_complete"] = df["pass_own_third"] & df["pass_complete"]

    # PPDA pieces: passes a team plays in its own 60% of the pitch, and defensive actions
    # a team makes in the opponent's 60% (x > 48 in our attacking direction)
    df["pass_own_60"] = (df["type"] == "Pass") & (df["x"] < 120 - cfg["ppda"]["zone_x"])
    df["def_action_high"] = (df["type"].isin(["Interception", "Foul Committed"]) | tackle) & (df["x"] > cfg["ppda"]["zone_x"])

    return df


def build_possessions(df, cfg):
    z, bu, di = cfg["zones"], cfg["build_up"], cfg["direct"]
    keys = ["match_id", "possession"]

    # only the attacking team's actions define the possession
    own = df[(df["team"] == df["possession_team"]) & df["x"].notna()].copy()
    own["is_shot"] = own["type"] == "Shot"
    own["is_goal"] = own["shot_outcome"] == "Goal"
    in_middle_third = (own["x"] >= 40) | (own["end_x"] >= 40)
    in_final_third = (own["x"] > z["final_third_x"]) | (own["end_x"] > z["final_third_x"])
    own["middle_third_time"] = own["elapsed"].where(in_middle_third)
    own["final_third_time"] = own["elapsed"].where(in_final_third)
    own["shot_time"] = own["elapsed"].where(own["is_shot"])

    poss = own.groupby(keys).agg(
        team=("possession_team", "first"),
        play_pattern=("play_pattern", "first"),
        start_x=("x", "first"),
        start_time=("elapsed", "first"),
        end_time=("elapsed", "last"),
        passes=("pass_complete", "sum"),
        shots=("is_shot", "sum"),
        xg=("shot_statsbomb_xg", "sum"),
        goal=("is_goal", "max"),
        cross_shot=("cross_shot", "max"),
        reach_middle_third_time=("middle_third_time", "min"),
        reach_final_third_time=("final_third_time", "min"),
        first_shot_time=("shot_time", "min"),
    )
    poss["start_third"] = third(poss["start_x"])
    poss["open_play_start"] = poss["play_pattern"].isin(cfg["open_play_patterns"])
    poss["reached_final_third"] = poss["reach_final_third_time"].notna()
    poss["seconds_to_middle_third"] = poss["reach_middle_third_time"] - poss["start_time"]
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

    # how the ball first left the defensive third: long pass, or who received/carried it out
    moved = own["pass_complete"] | (own["type"] == "Carry")
    exits = own[moved & (own["x"] < 40) & (own["end_x"] >= 40)].groupby(keys).first()
    receiver = exits["pass_recipient_id"].where(exits["type"] == "Pass", exits["player_id"])
    positions = df.dropna(subset=["player_id"]).groupby(["match_id", "player_id"])["position"].first()
    receiver_pos = positions.reindex(list(zip(exits.index.get_level_values("match_id"), receiver))).to_numpy()
    exits["exit_route"] = np.select(
        [
            (exits["type"] == "Pass") & (exits["pass_length"] >= cfg["build_up_exit"]["long_pass_length"]),
            np.isin(receiver_pos, POSITION_GROUPS["Full Backs"]),
            np.isin(receiver_pos, POSITION_GROUPS["Defensive Midfield"]),
        ],
        ["long", "full_backs", "six"],
        "other",
    )
    poss = poss.join(exits["exit_route"])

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
