# Simple call from the comp/season to the coaches tables so we can go ingest -> clean -> model -> aggregate easily.
from pathlib import Path

import yaml

from tactics_pipeline import aggregate, clean, features, ingest

DEFAULT_CONFIG = Path(__file__).parent / "models.yaml"


def load_config(path=None):
    return yaml.safe_load(open(path or DEFAULT_CONFIG))


def run(competition_id, season_id, cfg=None, match_ids=None, min_minutes=0):
    cfg = cfg or load_config()
    matches, raw = ingest.load_events(competition_id, season_id, match_ids=match_ids)
    events = clean.clean_events(raw, cfg)
    minutes = clean.minutes_played(raw, cfg)

    events = features.add_event_features(events, cfg)
    poss = features.build_possessions(events, cfg)

    team_match, team_season = aggregate.team_tables(events, poss)
    players = aggregate.player_table(events, poss, minutes, min_minutes=min_minutes)

    print(f"{len(matches)} matches, {len(events)} events, {len(poss)} possessions, {len(players)} players")
    return {
        "matches": matches, "events": events, "possessions": poss, "minutes": minutes,
        "team_match": team_match, "team_season": team_season, "players": players,
    }
