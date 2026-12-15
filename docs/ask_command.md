# The /ask command (T38)

`/ask` answers what-if questions about the target weight in plain language:

```
/ask If I eat 1800 kcal a day, when will I reach my target?
/ask What if I walk 30 minutes more every day?
/ask How long until I reach my goal if I keep eating like now?
```

## How it works

1. **The AI only returns parameters.** A second prompt (`ASK_PROMPT` in `assistant/whatif.py`) turns the question into exactly this JSON and nothing else:

   ```json
   {"intent": "goal_eta" or "unknown", "daily_kcal": number or null, "extra_exercise_min_per_day": number or null}
   ```

   The AI never answers the question and never gives a date, a number of weeks or a weight. The application reads only these three keys; every other key or text is thrown away.
2. **The application checks the answer.** Invalid JSON, a wrong type (a number written as text, a list, `true`), an unknown intent value or an impossible number (calories per day outside 1 to 10000, extra exercise outside 0 to 480 minutes) gives a friendly message and **nothing is calculated**. This is the same rule as the extraction of meals (T18).
3. **The application fills the missing values.** No calories in the question: the average of the days with meals in the last 14 full days before today (at least 3 such days, otherwise the user is asked to say the number). No extra exercise: none.
4. **The application calculates**, always with the formula of T35, and with the model of T37 when it is available. Both lines start with "Estimate" and end with "general estimate, not medical advice".

If the profile has no target weight, `/ask` says to run `/profile` and does not call the AI.

## Which numbers go where

* **Extra exercise.** "30 minutes more" has no named activity, so a moderate effort is assumed: `5 (MET) x weight x minutes / 60` kcal per day. Example for 80 kg and 30 minutes: 5 x 80 x 30 / 60 = 200 kcal per day.
* **Formula.** `balance = intake - daily use - extra exercise`. Only the extra exercise is subtracted; the exercise that is already logged is not counted again, because the activity level of the profile already covers it (see `prediction/goal_eta.py`).
* **Model.** It was trained with the average calories burned of the last 14 days, so it gets the logged average plus the extra exercise. The model is fitted once per program run on the demo data (the synthetic users, at most 4000 rows). It needs: TabPFN installed (`requirements-ml.txt`), a saved TabPFN key (`python -m prediction.tabpfn_spike`) and at least 200 rows of demo data. Without them the line says "Estimate (model): not available (reason)" and the formula still answers.
* The model is trained on **synthetic** data that follows an energy-balance rule, so it can differ a lot from the formula. See `docs/forecast_evaluation.md`.

## Tests

`tests/test_whatif.py`: fake AI and fake model only (no Gemini, no TabPFN, no internet): normal question, vague question (null values), unknown intent, invalid JSON, injection attempts, missing target weight, the limits of the numbers, the model loader, and a session with a real database.
