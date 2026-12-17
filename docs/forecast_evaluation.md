# Forecast evaluation (T37): TabPFN-3 against the formula of T35

**Question:** from the profile and the last 14 days of habits, how well can each method predict the weight change of the next 4 weeks for users it has never seen? The error is the mean absolute error (MAE) in kg over 4 weeks; lower is better.

**Result:** TabPFN-3 beats the formula of T35: error 0.40 kg against 0.54 kg (26% lower). The lowest error of all is formula without calories burned (0.33 kg).

## Setup

* Model: TabPFN-3 (TabPFN-3, `ModelVersion.V3`; tabpfn 10.4.0, device cpu)
* Data: 1000 users, 20000 user-weeks (one row per user and week). Features: sex, age, height_cm, weight_kg, target_weight_kg, goal, avg_kcal, avg_burned. Target: weight change over the next 28 days (mean of 7 weights after 4 weeks minus mean of 7 weights now).
* Split by user (seed 0): 800 training users and 200 test users, with no user in both.
* Rows: 4000 for training (at most 4000, the CPU limit is 5000), 2000 for testing (at most 2000).
* Time: fit 0.4 s, prediction of 2000 rows 110.8 s.
* For scale: the mean absolute real change on the test rows is 0.65 kg.

## Results (test users, 4-week weight change in kg)

| Method | MAE | RMSE | Bias (prediction - real) | Rows where it beats the formula of T35 |
|---|---|---|---|---|
| TabPFN-3 | 0.397 | 0.513 | -0.078 | 63% |
| formula of T35 (with calories burned) | 0.539 | 0.680 | -0.436 | - |
| formula without calories burned | 0.328 | 0.420 | -0.009 | 67% |
| linear regression | 0.437 | 0.546 | -0.035 | 58% |
| training mean | 0.660 | 0.784 | -0.038 | 40% |

## MAE by goal

| Goal | Rows | TabPFN-3 | formula of T35 (with calories burned) | formula without calories burned | linear regression | training mean |
|---|---|---|---|---|---|---|
| lose_weight | 899 | 0.504 | 0.605 | 0.383 | 0.522 | 0.757 |
| gain_muscle | 551 | 0.351 | 0.488 | 0.301 | 0.434 | 0.758 |
| maintain | 550 | 0.269 | 0.481 | 0.267 | 0.300 | 0.403 |

## How to read this

* The data are synthetic. The weight of every simulated person follows an energy-balance rule: each day the weight changes by (calories eaten - maintenance) / 7700 kcal per kg, plus a little noise (synthetic/model.py). The formula of T35 is built on the same rule, and a model trained on this data partly learns that rule. So the result shows how well each method recovers a known rule, not how well it predicts real people. The generator does not let exercise change the weight, although the calories burned are stored; the formula of T35 subtracts them, so it is expected to be biased on this data (a second formula row leaves them out). All results are general estimates, not medical advice.
* The model does not receive the activity level (it sees the calories burned instead), the formula does: it needs the activity level for the maintenance calories.
* "training mean" always predicts the average change of the training rows. A method that is not clearly better than it has learned little.
* Every result is a general estimate, not medical advice.

## Repeat it

```
python -m database.db                                                     # tables and foods
python -m synthetic.generate --users 1000 --days 180 --seed 42 --end-date 2026-12-13   # the data (T34)
python -m prediction.forecast evaluate --regressor tabpfn                              # writes this file
```
