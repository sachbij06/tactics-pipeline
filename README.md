# tactics-pipeline

This pipeline takes StatsBomb event data -> cleaned events ->tactical features -> coach-ready team and player tables for analysis.

This pipeline runs on free [StatsBomb open data](https://github.com/statsbomb/open-data). To use a licensed feed, make sure you set `SB_USER` and `SB_PASS`.

## 1st step with installation

```bash
pip install -e .
```

## Using the pipeline

Questions asked -> extract and load data -> transform to fit the answers.

**1. User is queried**, in a terminal:

```bash
tactics-questionnaire game_model.yaml
```

Or in Python/Jupyter notebooks:

```python
from tactics_pipeline import questionnaire
answers = questionnaire.ask()
questionnaire.save(answers, "game_model.yaml")
```

Every question has numbered options and displays what to type. Any bad input is asked again. Future questions will branch down on earlier answers to fit a game model.

| Section | Asked when | Sets |
|---|---|---|
| Your style | always | attacking identity; high press / mid block / low block |
| Attacking | always | ranked attacking-third areas; ranked ways of creating shots |
| Ball retention | always | zones where you must not lose the ball, max turnover % there |
| Build-up | patient possession / build-up teams | starters, passes needed, exit route (6 / full-backs / long) + target %, seconds to leave the defensive third, own-third completion target |
| Transition | direct / counter teams | where you win the ball, seconds from regain to the middle and final thirds, max passes |
| Out of possession | high press / mid block / low block | counterpress window + regain %, PPDA target, or max box shots conceded |


The file created from the conversation is saved to a plain YAML that you can edit by hand:

```yaml
# most important will show up ranked first
identity: counter-attacking
out_of_possession: high press
areas: [wide, box, half_space, central] 
finishing: [attacking_transition, crosses, set_pieces, build_up_combination]
no_loss_zones: [defensive_third]
max_turnover_pct: 15
regain_zone: middle
secs_regain_to_middle: 3
transition_seconds: 10
counter_max_passes: 3
counterpress_seconds: 5
counterpress_target_pct: 18
ppda_target: 12
```

From the coach's answers, the scorecard will list every KPI in the priority order. The set team's value, the target (whether it is the coach's number or the league average), if it is currently being hit, and then the league rank.

**Extract, load, transform (ELT)**, and develop a report on the team's game model.

```python
import tactics_pipeline as tp
from tactics_pipeline import questionnaire, scorecard

answers = questionnaire.load("game_model.yaml")
out = tp.run(49, 3, cfg=questionnaire.to_config(answers), min_minutes=300)   # NWSL 2018, open data
scorecard.scorecard(out["team_season"], "North Carolina Courage", answers)
scorecard.player_scores(out["players"], "North Carolina Courage", answers)
```

## Definitions

- **Lanes:** wide (y < 18 or > 62), half-space (18–30 or 50–62), central (30–50), on the 120 × 80 StatsBomb pitch.
- **Build-up:** starts in the defensive third with at least N completed passes. N is set by the coach's identity or answer.
- **Transition / direct:** starts in the team's own half and reaches the final third within S seconds using at most P passes.
- **Turnover:** an open-play pass that's incomplete or goes out, a failed dribble, a miscontrol, or being dispossessed.
- **Counterpress regain:** the same team wins the ball back (a recovery, interception or won tackle) within N seconds of a turnover. Measured per event, because feeds differ on whether a brief opponent touch starts a new possession.
- **PPDA:** opponent passes in their own 60% of the pitch ÷ our tackles, interceptions and fouls in that area.
- **Clocks:** medians over possessions, using a real match clock (StatsBomb's minute restarts at 45 in the second half).
- **Shot origins** (tags can overlap): build-up combination, attacking transition (direct or StatsBomb "From Counter"), cross-assisted, set piece (a corner or free kick that leads to a shot within 10 s).


## Code origin

The NCAA minutes-played logic in `clean.py` is adapted from StatsBomb pipelines utilized earlier in production environments.
