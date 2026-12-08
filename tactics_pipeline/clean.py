# Cleaning layer: one tidy, typed events table plus a minutes-played table.
# Feeds differ between competitions (missing columns, list-valued locations,
# alias team names, NCAA re-entry substitutions), so everything is normalised here
# and later layers can assume a fixed schema.
import json

import pandas as pd

# Columns later layers rely on; some matches simply don't carry them (no crosses -> no pass_cross)
EXPECTED = [
    "pass_cross", "pass_switch", "pass_through_ball", "pass_outcome", "pass_type", "pass_recipient",
    "pass_recipient_id", "pass_length", "dribble_outcome",
    "shot_statsbomb_xg", "shot_outcome", "shot_key_pass_id", "duel_type", "duel_outcome", "under_pressure",
    "substitution_replacement", "substitution_replacement_id", "foul_committed_card", "bad_behaviour_card",
    "carry_end_location", "pass_end_location", "position", "tactics",
]


def split_xy(series):
    # list [x, y] (or [x, y, z] for shots) -> two float columns; NaN where missing
    xy = series.map(lambda v: (float(v[0]), float(v[1])) if hasattr(v, "__len__") and len(v) >= 2 else (None, None))
    return pd.DataFrame(xy.tolist(), index=series.index, dtype="float")


def clean_team(names, cfg):
    names = names.str.strip()
    for suffix in cfg.get("team_suffixes", []):
        names = names.str.removesuffix(suffix)
    return names.replace(cfg.get("team_aliases", {}))


def match_clock(ev):
    # StatsBomb's minute restarts at 45 in the 2nd half, but 1st-half stoppage also runs past 45,
    # so minute*60+second is not monotonic (a 47' 1st-half sub sorts after a 45' 2nd-half one).
    # Real clock = seconds into the period + actual length of every earlier period.
    t = ev[["match_id", "period"]].copy()
    t["raw"] = ev["minute"] * 60 + ev["second"]

    periods = t.groupby(["match_id", "period"])["raw"].agg(start="min", end="max").reset_index()
    periods["length"] = periods["end"] - periods["start"]
    periods["offset"] = periods.groupby("match_id")["length"].cumsum() - periods["length"]

    t = t.merge(periods, on=["match_id", "period"], how="left")  # left merge keeps row order
    return (t["raw"] - t["start"] + t["offset"]).to_numpy()


def clean_events(events, cfg):
    df = events.copy()
    for col in EXPECTED:
        if col not in df:
            df[col] = None

    for col in ["team", "possession_team"]:
        df[col] = clean_team(df[col], cfg)
    df["player"] = df["player"].str.strip()

    df[["x", "y"]] = split_xy(df["location"])
    # pass and carry never share a row, so one end-location column serves both
    end = df["pass_end_location"].where(df["type"] == "Pass", df["carry_end_location"])
    df[["end_x", "end_y"]] = split_xy(end)

    df["elapsed"] = match_clock(df)

    for col in ["pass_cross", "pass_switch", "pass_through_ball", "under_pressure"]:
        df[col] = df[col].fillna(False).astype(bool)
    df["shot_statsbomb_xg"] = df["shot_statsbomb_xg"].astype(float).fillna(0.0)
    # a pass with no outcome recorded is a completed pass in StatsBomb's spec
    df["pass_complete"] = (df["type"] == "Pass") & df["pass_outcome"].isna()

    df = df.sort_values(["match_id", "index"]).reset_index(drop=True)
    keep = ["id", "match_id", "index", "period", "minute", "second", "elapsed", "possession", "possession_team",
            "play_pattern", "team", "player", "player_id", "position", "type", "x", "y", "end_x", "end_y",
            "pass_complete", "pass_outcome", "pass_length", "pass_cross", "pass_switch", "pass_through_ball",
            "pass_type", "pass_recipient", "pass_recipient_id", "dribble_outcome",
            "duel_type", "duel_outcome", "shot_statsbomb_xg", "shot_outcome", "shot_key_pass_id", "under_pressure"]
    return df[keep]


def minutes_played(events, cfg):
    # Build on/off stints per player. NCAA allows re-entry, so a player can have several stints;
    # pairing the sorted on/off markers handles that where a single start/end per player would not.
    ev = events[events["period"] <= 4].copy()  # period 5 = penalty shootout, not playing time
    for col in ["foul_committed_card", "bad_behaviour_card", "substitution_replacement_id", "substitution_replacement"]:
        if col not in ev:
            ev[col] = None
    ev["elapsed"] = match_clock(ev)
    match_end = ev.groupby("match_id")["elapsed"].max()

    marks = []
    for row in ev[ev["type"] == "Starting XI"].itertuples():
        for slot in json.loads(row.tactics)["lineup"]:
            marks.append((row.match_id, row.team, slot["player"]["id"], slot["player"]["name"], 0, "on"))
    for row in ev[ev["type"] == "Substitution"].itertuples():
        marks.append((row.match_id, row.team, row.player_id, row.player, row.elapsed, "off"))
        marks.append((row.match_id, row.team, row.substitution_replacement_id, row.substitution_replacement, row.elapsed, "on"))
    sent_off = ev["foul_committed_card"].isin(["Red Card", "Second Yellow"]) | ev["bad_behaviour_card"].isin(["Red Card", "Second Yellow"])
    for row in ev[sent_off].itertuples():
        marks.append((row.match_id, row.team, row.player_id, row.player, row.elapsed, "off"))

    marks = pd.DataFrame(marks, columns=["match_id", "team", "player_id", "player", "elapsed", "kind"])
    marks = marks.sort_values(["match_id", "player_id", "elapsed", "kind"], ascending=[True, True, True, False])

    rows = []
    for (match_id, player_id), g in marks.groupby(["match_id", "player_id"]):
        on_at, seconds = None, 0
        for m in g.itertuples():
            if m.kind == "on" and on_at is None:
                on_at = m.elapsed
            elif m.kind == "off" and on_at is not None:
                seconds += m.elapsed - on_at
                on_at = None
        if on_at is not None:  # still on at full time
            seconds += match_end[match_id] - on_at
        rows.append((match_id, g["team"].iloc[0], player_id, g["player"].iloc[0], seconds / 60))

    out = pd.DataFrame(rows, columns=["match_id", "team", "player_id", "player", "minutes"])
    out["team"] = clean_team(out["team"], cfg)
    return out
