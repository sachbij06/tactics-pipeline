# tactics-pipeline

StatsBomb event data → cleaned events → tactical features → coach-ready team and player tables.

Built as an honors option for MIS 437 (Penn State). Runs on free [StatsBomb open data](https://github.com/statsbomb/open-data) out of the box. Set `SB_USER` and `SB_PASS` to run it on a licensed StatsBomb feed instead. While they're set, only that licence's competitions are reachable, so unset them to go back to open data.

## Install

```bash
pip install -e .
```

## Use

```python
import tactics_pipeline as tp

out = tp.run(49, 3)                      # NWSL 2018, open data
out["team_season"]                       # one row per team
out["players"]                           # one row per player, totals + per 90

# change the tactical model
out = tp.run(49, 3, overrides={"direct": {"max_seconds": 10}, "wide": {"enabled": False}})
# or pass a whole config file of your own
out = tp.run(49, 3, config="my_models.yaml")
```

## Layers

| file | job |
|---|---|
| `ingest.py` | competition/season → matches → events, cached to `data/raw/` as parquet |
| `clean.py` | x/y columns, default values for missing columns, team aliases, minutes played (handles NCAA re-entry) |
| `features.py` | event flags (progressive, final-third/box/wide entries, crosses, own-box defending) and possession flags (build-up, direct) |
| `aggregate.py` | team-match, team-season and player tables; columns follow the models that are switched on |
| `models.yaml` | the tactical model: zones and thresholds a coach can edit |

## Tactical models

- **build_up**: possession starts in the defensive third and strings together at least N completed passes. Tracked separately when the first pass comes from the GK or a centre-back.
- **wide**: entries into the opponent's wide channels in the final third, crosses, box entries from wide, and defensive actions in the team's own box.
- **direct**: possession starts in the team's own half and reaches the final third within S seconds using at most P passes.

See `notebooks/nwsl_2018_demo.ipynb` for a full season run.
