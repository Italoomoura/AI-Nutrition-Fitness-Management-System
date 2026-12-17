# `/compare`: how do I compare with similar users? (T41)

`/compare` uses the 1000 demo users in one clear SQL use case. The query is `RANKING_SQL` in `analytics/compare.py`; it uses the window
function `PERCENT_RANK()` and no AI.

## Who is "similar"

* the same **goal** (lose weight, gain muscle, maintain weight), and
* the same **age band** of 10 years (20-29, 30-39, ...), from `user_profiles.age`.

Only users who logged something in the last 8 weeks (a meal, an exercise or a weight) are counted, so people who stopped using the system do
not change the percentages. Real and synthetic users are treated the same way.

## The three measures (last 8 weeks = 56 days, today included, Europe/Berlin days)

| Measure | Value | Needs |
|---|---|---|
| Average daily calories | average of the daily totals of the days with at least one meal | 7 days with meals |
| Exercise per week | all exercise minutes of the 8 weeks / 8 (0 when the user logged other things but no exercise) | nothing |
| Weight change | last weight minus first weight in the 8 weeks | two weights at least 28 days apart |

## What the percentage means

`PERCENT_RANK = (rank - 1) / (users with a value - 1)`. With the user inside the group, this is the share of the **other** similar users with a
**strictly lower** value, so "you exercise more than 70% of similar users" is exactly true; users with the same value are not counted as lower.
The application takes `lower = PERCENT_RANK * (users - 1)` (a whole number), and shows `lower * 100 / (users - 1)` **rounded down**, so the sentence is
never more flattering than the data. Rows without a value for a measure get their own partition (`... IS NULL` in `PARTITION BY`), so they are
never ranked with the others.

The weight change is ranked as progress towards the goal: lose weight = lost more (or gained less), gain muscle = gained more, maintain = changed less.

## When nothing is shown

* Fewer than **30 other similar users** with a value for that measure: that measure is not shown (the text says how many there are).
* The user has no goal or age: the command asks for `/goal` and `/profile`.
* The user logged nothing in the last 8 weeks: a friendly message.

These are general statistics of the users of this system, not medical advice and not a prediction.

## Example (synthetic user `synth_0036`, goal lose weight, age 50-59, on the database with 1000 users x 180 days)

```
How you compare with similar users (people who want to lose weight and are 50-59 years old), 21 Oct to 15 Dec 2026:
  You eat more calories than 11% of similar users. Your average is 1610 kcal a day, the group average is 2172 kcal.
  You exercise more than 5% of similar users. You do 34 minutes a week, the group average is 131 minutes.
  You lost more weight (or gained less) than 86% of similar users. Your weight changed by -2.5 kg in 8 weeks, the group average is -1.3 kg.
  (Compared with 105 other similar users; general statistics of the users of this system, not medical advice.)
```

The query takes 0.1 to 0.2 seconds for any of the 15 groups (3 goals x 5 age bands) of that database; all 15 groups together take 1.5 seconds.
Run it yourself: start `python main.py`, log in as a user of the demo data and type `/compare`.
