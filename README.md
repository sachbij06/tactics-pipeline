# tactics-pipeline

StatsBomb event data → cleaned events → tactical features → coach-ready team and player tables.

Built as an honors option for MIS 437 (Penn State). Runs on free [StatsBomb open data](https://github.com/statsbomb/open-data) out of the box. Set `SB_USER` and `SB_PASS` to run it on a licensed StatsBomb feed instead. While they're set, only that licence's competitions are reachable, so unset them to go back to open data.

## Install

```bash
pip install -e .
```

## Use

The flow is: ask the coach → extract and load → transform to fit their answers.

**1. Ask the coach**, in a terminal:

```bash
tactics-questionnaire game_model.yaml
```

Or in Python/Jupyter:

```python
from tactics_pipeline import questionnaire
answers = questionnaire.ask()                    # Enter keeps each default
questionnaire.save(answers, "game_model.yaml")
```

Every question shows numbered options and what to type (`2`, or `3,1,2,4` for a ranking). Bad input is asked again. The saved file is plain YAML that you can edit by hand:

```yaml
identity: direct
areas: [half_space, box, wide, central]           # ranked, most important first
finishing: [attacking_transition, build_up_combination, crosses, set_pieces]
build_up_starters: [Goalkeeper, Center Backs]
min_passes: 6
transition_seconds: 20
```

**2–3. Extract, load, transform**, and score the team against its own game model:

```python
import tactics_pipeline as tp

answers = questionnaire.load("game_model.yaml")
out = tp.run(49, 3, cfg=questionnaire.to_config(answers))   # NWSL 2018, open data
questionnaire.scorecard(out["team_season"], "North Carolina Courage", answers)
```

## Layers

| file | job |
|---|---|
| `questionnaire.py` | coach questions (CLI or notebook) → `game_model.yaml` → thresholds in the config, plus a scorecard of the KPIs the coach prioritised |
| `ingest.py` | competition/season → matches → events, cached to `data/raw/` as parquet |
| `clean.py` | x/y columns, default values for missing columns, team names, a real match clock, minutes played (handles NCAA re-entry) |
| `features.py` | event flags (progressive actions, attacking-third entries by lane, box entries, crosses, own-box defending) and possession flags (build-up, transition, how each shot was created) |
| `aggregate.py` | team-match, team-season and player tables |
| `models.yaml` | base zones and thresholds |

## Definitions

- **Lanes:** wide (y < 18 or > 62), half-space (18–30 or 50–62), central (30–50), on the 120 × 80 StatsBomb pitch.
- **Build-up:** starts in the defensive third with at least N completed passes. N is set by the coach's identity or answer.
- **Transition / direct:** starts in the team's own half and reaches the final third within S seconds using at most P passes.
- **Shot origins** (tags can overlap): build-up combination, attacking transition (direct or StatsBomb "From Counter"), cross-assisted, set piece (a corner or free kick that leads to a shot within 10 s).

See `notebooks/nwsl_2018_demo.ipynb` for the full process on a season of open data.
