# Synthetic data (T31 users, meals and weight; T32 exercise; T33 heart rate; T34 full-scale load)

**All data is synthetic; results are not clinical.** The people, meals, weights, workouts and heart rates are made up by a model with a random seed. They are for testing and for the demo only.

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

## Full-scale load (T34): 1000 users x 6 months

The demo database holds the volume of the assignment: 1000 users with 180 days (6 months) each. The generation rules are the ones in
"What is created" and "Model" above. Nothing was reduced for this run: one heart-rate reading per hour at rest and one per minute during
every session (the 30-minute limit of the task was not reached, so the BPM rate stays as it is).

```powershell
python -m synthetic.generate --users 1000 --days 180 --seed 42 --end-date 2026-12-13
```

`--end-date` is given so that the run can be repeated exactly (the days are 2026-06-17 to 2026-12-13). Without it the last day is yesterday.
Measured on a 2-core cloud machine with 8 GB of memory, PostgreSQL 16 with TimescaleDB, an empty database that had only `python -m database.db` run:

| Step | Time |
|---|---|
| Whole generator run (users, meals, weight, sessions, heart rate) | 117 s (a second run of the same command: 113 s) |
| of which the heart-rate readings (one binary `COPY`) | 62 s |
| `VACUUM ANALYZE` of the whole database | 14 s |
| `--users 0 --reset` (delete the 1000 users and everything of theirs) | 16 s |
| Peak memory of the generator | 734 MB |

### Rows

| Data | Rows |
|---|---|
| Users (`synth_0001` to `synth_1000`) and profiles | 1,000 and 1,000 |
| Meal rows (`integration_meals`) | 1,662,501 (from 180,000 `MEAL` staging rows, one per user and day) |
| Weight rows (`integration_weight_log`) | 180,000 (one per user and day) |
| Exercise sessions (`integration_exercises`) | 57,075 (from 57,075 `EXERCISE` staging rows) |
| Heart-rate readings (`integration_heart_rate_readings`) | 7,329,292 (rest 4,224,564, exercise 3,104,728) |

Goals: lose weight 458, gain muscle 253, maintain 289. Adherence: high 336, medium 426, low 238. Average intake 2,280 kcal per day.
Sessions per user per week by activity level: sedentary 0.69, light 1.54, moderate 2.64, active 3.63, very active 4.21.
Heart rate: rest 40 to 100 bpm (average 66.2), exercise 53 to 190 bpm (average 127.5). Total calories eaten 410,426,830 kcal,
total calories burned 24,231,315 kcal. Every staging row is `PROCESSED`, every user has meals, and every `calories_burned_kcal` is above 0.
The same seed gives the same data: a second run in an empty database gave the same row counts and the same sums of calories, weights,
calories burned and bpm.

### Table sizes (after `VACUUM ANALYZE`)

| Table | Total size (`pg_total_relation_size`, with indexes) |
|---|---|
| `integration_heart_rate_readings` (hypertable, 27 chunks, not compressed) | 761 MB (`hypertable_size`) |
| `integration_meals` | 263 MB |
| `staging_records` | 131 MB |
| `integration_weight_log` | 16 MB |
| `integration_exercises` | 9.5 MB |
| `users` + `user_profiles` + the two reference tables | 0.6 MB |
| **Whole database** | **1190 MB** |

For a TimescaleDB hypertable `pg_total_relation_size` only measures the empty parent table (24 kB), because the rows are in the chunks.
Use `hypertable_size`. The compression policy of the table (`database.db.enable_compression`) makes the old chunks smaller after it has run;
the numbers above are before that.

```sql
VACUUM ANALYZE;

SELECT relname, pg_size_pretty(pg_total_relation_size(c.oid)) AS total_size, reltuples::bigint AS estimated_rows
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND relkind = 'r' AND relname !~ '^_hyper'
ORDER BY pg_total_relation_size(c.oid) DESC;

SELECT pg_size_pretty(hypertable_size('integration_heart_rate_readings')) AS heart_rate_total,
       pg_size_pretty(pg_database_size(current_database())) AS database_total;
```

### The app with the big database

Checked on this database (login with a real account, then the synthetic user `synth_0001` with 180 days of data):

| Check | Result |
|---|---|
| Register and log in (`db.register_user`, `db.login_user`); wrong password | 0.04 s; wrong password is refused |
| Terminal `/history` | the latest 20 entries, meals and exercises, in 0.01 s |
| Terminal `/dashboard`, `/dashboard 30`, `/dashboard all` | PNG written in 0.4 to 0.6 s each |
| Streamlit: Overview and the 7 other pages (Streamlit `AppTest`) | no exception and no error; every page in under 0.4 s |
| `time_bucket('1 day', ts)` average bpm over the 7.3 million readings | 0.19 s |

The synthetic users have a random password hash, so nobody can log in as them. Use a real account to log in; its data is separate from the
synthetic users. Do not make the demo user `is_synthetic`, because `--reset` deletes every synthetic user.

## Size of the smaller runs

| Users x days | Heart-rate rows | Load of the readings | Whole run |
|---|---|---|---|
| 50 x 180 | about 360,000 | about 4 s | about 8 s |
| 1000 x 180 | 7,329,292 | 62 s | 117 s |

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
