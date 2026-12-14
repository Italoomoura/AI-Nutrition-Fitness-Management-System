# Synthetic data (T31 users, meals and weight; T32 exercise; T33 heart rate)

```powershell
python -m synthetic.generate --users 50 --days 180 --seed 42            # create
python -m synthetic.generate --users 50 --days 180 --seed 42 --reset    # delete the synthetic data, then create again
python -m synthetic.generate --users 0 --reset                          # only delete
python -m synthetic.generate --users 1000 --days 180 --seed 42          # the big demo set (about 7.3 million heart-rate rows)
python -m synthetic.generate --users 50 --no-heart-rate                 # skip the heart-rate readings
```

`--end-date YYYY-MM-DD` sets the last day of data (default: yesterday, so there are no future dates). Use it to repeat a run
exactly, because weekends depend on the date. Without `--reset`, the command stops when synthetic users already exist.

## What is created

| Table | Rows |
|---|---|
| `users` | one per user: `synth_0001` ..., `is_synthetic = TRUE`, random password hash (nobody knows a matching password) |
| `user_profiles` | sex, age 18 to 59, height, latest weight, activity level, goal, target weight |
| `staging_records` | one per user and day: `MEAL`, `PROCESSED`, `raw_text = 'synthetic'`, payload with the foods of the day |
| `integration_meals` | one per food eaten, 2 to 4 meals a day |
| `integration_weight_log` | one per user and day |
| `staging_records` (T32) | one per user and day with a session: `EXERCISE`, `PROCESSED`, `raw_text = 'synthetic'`, payload `[{"exercise_id", "duration_min"}]` |
| `integration_heart_rate_readings` (T33) | rest: one reading per hour, all day; exercise: one reading per minute during every session. `context` is `rest` or `exercise` |
| `integration_exercises` (T32) | one per session: `performed_at` is the start, `duration_min` the length, `weight_kg_used` the weight of that day |

Heart-rate readings are plain numbers (no AI step, no staging row), so they go straight to `integration_heart_rate_readings`. They are
loaded with one binary `COPY` built from NumPy arrays, 50 users at a time, never row by row.

A staging row inserted as `PROCESSED` does not fire the trigger, so nothing runs row by row. The `integration_meals`
rows are written with one `INSERT ... SELECT` using the formula of the stored procedure,
`ROUND(value * quantity_g / serving_size_g, 2)`. The exercise rows use the same idea with the rule of T17:
`calories_burned_kcal = ROUND(MET * weight_kg_used * duration_min / 60, 2)`, where the weight is the one logged on the day of
the session (from `integration_weight_log`, 1 decimal, as `weight_kg_used` stores it). Everything is one transaction.

## Model (synthetic/model.py)

* **Users.** Goal: lose weight 45%, gain muscle 25%, maintain 30%. Start BMI depends on the goal (lose weight 26 to 35, others 20 to 27.5).
  The target weight is 7 to 15% below the start weight (lose weight, never below BMI 21), 2 to 6 kg above it (gain muscle) or equal to it (maintain).
  Adherence: high (chance of an on-plan day 85 to 97%), medium (60 to 80%), low (30 to 50%). It is not stored in the database (there is no column for it).
* **Calories per day.** Maintenance = Mifflin-St Jeor BMR x activity factor, as in `nutrition/targets.py`, at the current weight.
  An on-plan day eats maintenance plus the goal adjustment (-500 / +300 kcal) until the target weight is reached, then maintenance.
  An off-plan day eats maintenance x 1.00 to 1.30 (lose weight), 0.85 to 1.05 (gain muscle) or 0.90 to 1.20 (maintain).
  Adherence is 12 points lower at the weekend; weekends add 5 to 15% more food and weekdays 4% less. Noise: 6%.
* **Meals.** Breakfast, lunch, snack, dinner (2 to 4 per day), 2 to 3 foods each from the food categories (fruit, vegetable, protein,
  grain, legume, dairy). Grams are scaled to the meal's share of the day's calories and rounded to 5 g.
  All times are 06:00 to 20:30 UTC, so the UTC day and the Europe/Berlin day are the same day.
* **Weight.** Energy balance: change in kg = (calories eaten - maintenance) / 7700. The 7700 kcal per kg of body weight is an approximation.
  Small process noise is added. The logged weight is the morning weight plus measurement noise (sd 0.25 kg) and stays between 40 and 200 kg.

* **Exercise (T32).** In every 7-day block a user does 0 to 5 sessions on different days (never two on one day). The chance of each number of
  sessions depends on the activity level, so the average per week is about 0.7 (sedentary), 1.5 (light), 2.6 (moderate), 3.6 (active) and
  4.2 (very active). Each user has 3 favourite exercises from `integration_exercise_items` and picks one for each session. A session lasts 20 to
  90 minutes (steps of 5) and starts between 06:00 and 20:00 UTC. The sessions use their own random generator (`[seed, 32]`), so the meals and
  the weights of the same seed are exactly the same as before T32. The calories burned are not simulated: they are calculated in SQL.

* **Heart rate (T33, `synthetic/heart_rate.py`).** *Rest:* one reading per hour at a fixed minute of the hour for each user. The level is the user's
  resting heart rate (72 sedentary, 69 light, 66 moderate, 62 active, 58 very active, +0.1 bpm per year above age 35, a personal difference of sd 3,
  kept between 54 and 80) plus a day and night curve (the lowest value at 02:00 to 04:00 Europe/Berlin time, 8 to 10 bpm below the daytime level),
  a small effect of the day, a recovery bump of up to 12 bpm after a workout and noise (sd 2.2). *Exercise:* one reading per minute from `performed_at`
  for `duration_min` minutes. The heart rate rises from the resting level to rest + (maximum - rest) x intensity in about 3 minutes, where the intensity
  is 0.20 + 0.062 x MET (0.34 for MET 2.3, 0.81 for MET 9.8), and falls a little in the last two minutes. The maximum is **220 - age, a rough approximation**.
  Readings are always between 40 and 200 bpm and at least 1 bpm below the maximum. 1 reading in 100 is missing (the row is simply not there; `bpm` is NOT NULL).
  Rest readings inside a workout are not made. The random numbers of each user come from their own generator (`[seed, 33, user]`).

Maintenance uses the weight of that day, so the same plan loses weight more slowly as the user gets lighter.

## Check the result

```sql
-- 1. users
SELECT count(*) AS synthetic_users, min(username), max(username)
FROM users WHERE is_synthetic;

-- 2. meal rows
SELECT count(*) AS meal_rows, count(DISTINCT staging_id) AS staging_rows, round(sum(calories_kcal)) AS total_kcal
FROM integration_meals WHERE user_id IN (SELECT user_id FROM users WHERE is_synthetic);

-- 3. weight rows
SELECT count(*) AS weight_rows, min(weight_kg), max(weight_kg), max(logged_on) AS last_day
FROM integration_weight_log WHERE user_id IN (SELECT user_id FROM users WHERE is_synthetic);

-- 4. exercise sessions per user and week, by activity level (replace 180 by the number of days of the run)
SELECT p.activity_level, count(DISTINCT u.user_id) AS users, count(e.entry_id) AS sessions,
       round(count(e.entry_id)::numeric / count(DISTINCT u.user_id) / (180 / 7.0), 2) AS sessions_per_user_per_week
FROM users u JOIN user_profiles p USING (user_id) LEFT JOIN integration_exercises e ON e.user_id = u.user_id
WHERE u.is_synthetic GROUP BY p.activity_level
ORDER BY array_position(ARRAY['sedentary','light','moderate','active','very_active'], p.activity_level::text);

-- 5. heart-rate readings: rows, range and average by context
SELECT context, count(*) AS readings, min(bpm), max(bpm), round(avg(bpm), 1) AS avg_bpm
FROM integration_heart_rate_readings WHERE user_id IN (SELECT user_id FROM users WHERE is_synthetic) GROUP BY context;

-- 6. average bpm per day (needs the TimescaleDB extension)
SELECT time_bucket('1 day', ts) AS day, round(avg(bpm), 1) AS avg_bpm
FROM integration_heart_rate_readings GROUP BY 1 ORDER BY 1 DESC LIMIT 7;
```

## Size

| Users x days | Heart-rate rows | Load of the readings | Whole run | Disk (before compression) |
|---|---|---|---|---|
| 50 x 180 | about 360,000 | about 4 s | about 8 s | about 40 MB |
| 1000 x 180 | about 7.3 million | about 70 s | about 2.5 minutes, 750 MB of memory | about 770 MB |

(Measured on a 2-core cloud machine; a laptop is similar.) `--reset` of the 1000 users takes about 17 s.

## Tests

`tests/test_synthetic.py`: the model rules run without a database (same seed, profile limits, target weight per goal, weights 40 to 200,
2 to 4 meals a day, calories close to the plan, adherence effect). The database tests check every layer, that the payload equals the
meal rows, a sample of 20 rows against `nutrition/etl.py`, the same totals for the same seed, that `--reset` deletes only synthetic
users and that 50 users x 180 days finish in under two minutes. The T32 tests check the sessions per week (0 to 5, never two on a day, more
for a higher activity level), the staging rule, that every calories value equals `nutrition/etl.py::calculate_burned` with the stored weight of
that day, that a sample of 20 rows gives the same calories through the real stored procedure, the start time and duration, and `--reset`.
`tests/test_synthetic_heart_rate.py` (T33): bpm between 40 and 200 and below 220 - age, exercise higher than rest, one rest reading an hour and none inside a
workout, one exercise reading a minute, the night dip, the resting level by activity level and age, a harder exercise gives a higher heart rate, the
warm-up, about 1% missing, the 7 to 10 million projection, the summer time rule against the time zone database, and (with a database) that the rows are
exactly the ones of the model, the contexts, `time_bucket` on the hypertable, 50 users in under 2 minutes, `--reset` and that the batch size changes nothing.
