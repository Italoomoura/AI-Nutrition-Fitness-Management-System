# The /recommend command (T39)

`/recommend` prints short suggestions of foods and exercises, based on the last 14 days. The AI chooses; it never invents.

## What the AI gets (and what it does not)

* A **summary** of the last 14 days: goal, target weight, days with meals, average calories, calorie target, calories as a percentage of the target, protein per kg, macro split (% of calories), exercise minutes per week. A value that is not known is `null`.
* Two **candidate lists** made by the application from the database: up to **15 foods** and up to **10 exercises** (names only).
* **Not sent:** username, user id, raw meal or exercise rows, the foods the user ate, dates.

## How the lists are made (fixed rules, no AI)

| List | Rule |
|---|---|
| Foods, protein low (protein per kg below 1.2, or below 1.6 for the goal gain muscle) | highest protein per calorie |
| Foods, calories above the target (or goal lose weight and no target) | highest fibre per calorie |
| Foods, otherwise | highest (protein + fibre) per calorie |
| Exercises, less than 150 min per week | closest to a moderate effort (MET 4.5) |
| Exercises, 150 min per week or more | closest to a vigorous effort (MET 7) |

Foods with less than 20 kcal per serving are left out (their "per calorie" ratios are meaningless). Ties are broken by name.

## What the AI returns and what the application keeps

```json
{"foods": [{"food_name": "...", "reason": "..."}],
 "exercises": [{"exercise_name": "...", "minutes_per_week": 90, "reason": "..."}]}
```

* Only names that are **in the two lists** are kept (compared without case and extra spaces); the name printed is the one of our table. A food name in the exercise list, or the other way round, is dropped. At most 5 foods and 3 exercises, each name once.
* Other keys are dropped. A reason is cut to 120 characters, one line, no control characters. `minutes_per_week` must be between 10 and 600, otherwise it is not shown.
* Invalid JSON or a wrong structure gives a friendly message and nothing is shown (same rule as T18). If every name is dropped, the user is told that nothing usable came back.
* The result always ends with "(general suggestions, not medical advice)".

A user without meals in the last 14 days gets a friendly message and the AI is not called.

## Tests

`tests/test_recommend.py`: fake AI only (no Gemini, no internet): valid answer, name outside the list, names of the wrong list, invalid JSON, user with no data, the summary calculated by hand, the rules of the lists, and sessions with a real database (a synthetic user and a new user).
