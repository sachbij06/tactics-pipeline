# Ingestion layer: competition/season -> matches -> events, cached to parquet.
# With SB_USER / SB_PASS in the environment it hits the licensed StatsBomb API;
# without them statsbombpy falls back to the free open-data repo.
import json
import os
import time
import warnings
from pathlib import Path

import pandas as pd
import requests_cache
from statsbombpy import sb

requests_cache.uninstall_cache()  # statsbombpy caches every payload to a temp sqlite otherwise; it balloons
warnings.filterwarnings("ignore", module="statsbombpy")

CACHE_DIR = Path(os.environ.get("TACTICS_CACHE", "data/raw"))


def get_creds():
    if os.environ.get("SB_USER") and os.environ.get("SB_PASS"):
        return {"user": os.environ["SB_USER"], "passwd": os.environ["SB_PASS"]}
    return None  # open data


def with_retries(fn, tries=3):
    for attempt in range(1, tries + 1):
        try:
            return fn()
        except Exception as e:
            if attempt == tries:
                raise
            print(f"retry {attempt}/{tries} after error: {e}")
            time.sleep(2 ** attempt)


def load_matches(competition_id, season_id):
    creds = get_creds()
    kwargs = {"creds": creds} if creds else {}
    return with_retries(lambda: sb.matches(competition_id=competition_id, season_id=season_id, **kwargs))


def load_events(competition_id, season_id, match_ids=None, refresh=False):
    matches = load_matches(competition_id, season_id)
    matches = matches[matches["match_status"] == "available"]
    if match_ids is not None:
        matches = matches[matches["match_id"].isin(match_ids)]

    creds = get_creds()
    kwargs = {"creds": creds} if creds else {}
    cache = CACHE_DIR / f"{competition_id}_{season_id}"
    cache.mkdir(parents=True, exist_ok=True)

    frames = []
    for i, match_id in enumerate(matches["match_id"], 1):
        path = cache / f"{match_id}.parquet"
        if path.exists() and not refresh:
            frames.append(pd.read_parquet(path))
            continue
        ev = with_retries(lambda: sb.events(match_id=match_id, **kwargs))
        # nested columns (tactics, freeze frames, related_events) don't survive parquet cleanly; not needed downstream except tactics
        if "tactics" in ev:
            ev["tactics"] = ev["tactics"].map(lambda t: json.dumps(t) if isinstance(t, dict) else None)
        ev = ev.drop(columns=[c for c in ["shot_freeze_frame", "related_events"] if c in ev])
        ev.to_parquet(path)
        frames.append(ev)
        print(f"[{i}/{len(matches)}] fetched match {match_id}: {len(ev)} events")

    events = pd.concat(frames, ignore_index=True)
    return matches, events
