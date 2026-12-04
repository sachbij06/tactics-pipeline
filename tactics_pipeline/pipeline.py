# One call from competition/season to coach tables: ingest -> clean -> model -> aggregate.
from pathlib import Path

import yaml

from tactics_pipeline import aggregate, clean, features, ingest

DEFAULT_CONFIG = Path(__file__).parent / "models.yaml"


def load_config(path=None, overrides=None):
    cfg = yaml.safe_load(open(path or DEFAULT_CONFIG))
    # shallow per-model overrides, e.g. {"direct": {"max_seconds": 10}} or {"wide": {"enabled": False}}
    for model, settings in (overrides or {}).items():
        cfg["models"][model].update(settings)
    return cfg


def run(competition_id, season_id, config=None, overrides=None, match_ids=None, min_minutes=0):
    cfg = load_config(config, overrides)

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
