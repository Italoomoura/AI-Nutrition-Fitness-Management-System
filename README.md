# NutriFit AI – AI-Powered Nutrition and Fitness Management System

NutriFit AI is a Python and PostgreSQL application for recording meals and exercise from plain sentences and exploring personal nutrition and fitness data. It has two front ends that share the same code and the same database: a **terminal application** (`main.py`) and a **Streamlit web app** (`app.py`, see [Run the web app](#run-the-web-app)).

Application flow: Register → Log in → Complete profile → Set fitness goal → Describe a meal or an exercise to the AI → Review and confirm → Dashboard, forecast and suggestions → Log out.

**Features**

- Account registration and login using salted scrypt password hashes; each user sees only their own data.
- Meals and exercise from one sentence (Gemini extracts names and quantities only), food and exercise matching, clarification questions and a review step before anything is saved.
- PostgreSQL calculates nutrients and calories burned (trigger and stored procedure); Python never invents a number.
- Dashboard (PNG in the terminal; interactive charts, date filters, searchable food list and CSV export on the web), goal forecast, what-if questions (`/ask`), AI suggestions (`/recommend`), heart-rate analytics (`/heartrate`) and comparison with similar users (`/compare`).
- Goal ETA baseline (`prediction/goal_eta.py`): weeks to the target weight from the energy balance (about 7700 kcal per kg, a rough approximation, no model), with a warning below 1200 kcal per day. It is a general estimate, not medical advice.
- Synthetic data for 1000 users x 180 days, TimescaleDB for the heart-rate time series, and an optional machine-learning forecast (TabPFN).

## How logging works

1. The user describes a meal or an exercise, for example `I ate 100g of rice and 150g of beef` or `I ran for 30 minutes`.
2. The AI (Google AI Studio / Gemini) extracts only food or exercise names and quantities (grams or minutes), not nutrition values: `[{"food_name": "rice", "quantity_g": 100}, ...]`.
3. The application matches each name to an id in `integration_food_items` or `integration_exercise_items`. If several items match, the user selects the correct one. If a quantity is missing, the application asks for it.
4. The user reviews and confirms. Cancelling saves nothing.
5. `db.save_meal` / `db.save_exercise` insert the approved payload into `staging_records`.
6. A PostgreSQL trigger calls the stored procedure `process_staging_record`, which calculates calories and nutrients (or calories burned: MET x weight in kg x hours) from the reference tables and writes `integration_meals` or `integration_exercises`. Invalid payloads fail without partial entries.
7. The dashboard, history pages and presentation views read the processed rows. The Python preview uses the reference calculation in `nutrition/etl.py`.

## Data layers

The layer is part of the table name (details in [docs/data_layers.md](docs/data_layers.md)).

| Layer | Prefix | What it holds |
|---|---|---|
| Staging | `staging_*` | Raw approved payloads from the AI step (`staging_records`). |
| Integration | `integration_*` | Validated rows with calculated values, and the reference tables (`integration_meals`, `integration_exercises`, `integration_food_items`, `integration_exercise_items`, `integration_weight_log`, `integration_heart_rate_readings`). |
| Presentation | `presentation_*` | Read-only views for the dashboard and the web app (`presentation_daily_nutrition`, `presentation_daily_exercise`, `presentation_daily_balance`, `presentation_weight_progress`, `presentation_heart_rate_daily`). |

`users` and `user_profiles` are application tables and stay outside the three layers. Weight and heart-rate readings are plain numbers checked by `CHECK` constraints, so they skip the staging layer.

## Project structure

```text
main.py                       Terminal application: menu, accounts, profile, goal, meal and exercise flow, commands
app.py                        Streamlit web app
config.py                     Settings from environment variables or .env
assistant/                    AI agent: assistant.py (Gemini, JSON validation, clarification), whatif.py (/ask), recommend.py (/recommend)
nutrition/                    etl.py (food matching, reference calculation), targets.py (calorie target), food_nutrition.csv (100 foods)
fitness/exercise_met.csv      Exercise MET reference dataset (30 activities)
database/                     schema.sql (tables, views, procedure, trigger), db.py (connection, setup, accounts, queries)
analytics/                    dashboard, stats, goal chart, heart rate, comparison with similar users
prediction/                   goal ETA, forecast, TabPFN spike (optional)
synthetic/                    Synthetic users and the demo accounts (python -m synthetic.generate / synthetic.demo)
evaluate/                     Scripts that evaluate the AI extraction
tests/                        Automated pytest tests
docs/                         Command guides, data notes, demo script (docs/demo_script.md), diagrams
diagrams/                     UML and ER diagrams
presentations/                Course presentations
security/security_scan.md     Dependency, secrets and code scan report
.github/workflows/tests.yml   CI: pytest without a database on every pull request
output/                       Generated dashboard images (not committed)
```

## Requirements

Python, PostgreSQL (TimescaleDB is optional; Docker is the easiest way to get it), a Google AI Studio API key for AI logging, and the dependencies in `requirements.txt`. Python 3.13 was used in the Windows development environment and Python 3.12 in the CI; other versions and platforms have not been verified here.

## Setup

1. Install Python 3.10 or later and PostgreSQL (or Docker, see [Database](#database-docker-with-timescaledb-recommended-or-local-postgresql)).
2. Open a terminal in the project root (the folder with `main.py`, `app.py` and `requirements.txt`), create a virtual environment and install the packages:

   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```

   On macOS and Linux: `python3 -m venv venv`, `source venv/bin/activate`, then the same `pip` command.
3. Create the application database `nutrition` (`CREATE DATABASE nutrition;` or `createdb nutrition`, or use pgAdmin). Docker creates it for you.
4. Copy `.env.example` to `.env` (only if `.env` does not exist yet) and fill in your values:

   ```dotenv
   DATABASE_URL=postgresql://postgres:CHANGE_ME@127.0.0.1:5432/nutrition
   GEMINI_API_KEY=your-google-ai-studio-key
   GEMINI_MODEL=gemini-3.5-flash-lite
   ```

   Never commit `.env` or real credentials. URL-encode special characters in database passwords.
5. Create the tables and load the foods and exercises (upserts by id; do not reload a changed dataset into a shared database without coordinating food ids and backing up data):

   ```powershell
   python -m database.db
   ```

   The food file `nutrition/food_nutrition.csv` has the columns `food_id, food_name, category, serving_size_g, calories_kcal, protein_g, carbohydrates_g, fat_g, fibre_g, preparation_method, source_name, source_id, source_url`.
6. Start the application: `python main.py` (terminal) or `python -m streamlit run app.py` (web).

### Google AI Studio API key and model

1. Open https://aistudio.google.com/apikey and sign in with your Google account.
2. Select **Create API key**. If asked, choose or create a Google Cloud project.
3. Copy the key into your `.env` file: `GEMINI_API_KEY=your-key`.
4. Each team member uses their own key. Never share it in chat, source code or GitHub. If it is exposed, revoke it and create a new one.

**Model:** the default `GEMINI_MODEL` is `gemini-3.5-flash-lite` (in `config.py` and `.env.example`), because new Google accounts can no longer use `gemini-2.5-flash`. If you get an error about the model, set another name in `.env`; the models available to your key are listed in AI Studio. The free tier has usage limits.

## Database: Docker with TimescaleDB (recommended) or local PostgreSQL

Heart-rate readings (`integration_heart_rate_readings`) are stored in a [TimescaleDB](https://www.tigerdata.com/docs/self-hosted/latest/install) hypertable partitioned by time, with an optional compression policy for readings older than 30 days. TimescaleDB is optional: if the extension is missing, `python -m database.db` prints one warning line, the table stays a plain PostgreSQL table and the whole application works the same.

### Option A: Docker (recommended)

1. Install and start Docker Desktop.
2. In the project folder make sure `.env` exists (`Copy-Item .env.example .env`) and set the **same password** in `POSTGRES_PASSWORD` and in `DATABASE_URL`. If a local PostgreSQL already uses port 5432, set `POSTGRES_PORT=5433` in `.env` and use port 5433 in `DATABASE_URL`.
3. Start the database. The first time Docker downloads the image:

   ```powershell
   docker compose up -d
   docker compose ps
   ```

   Wait until the status shows `healthy`. The database `nutrition` is created automatically.
4. Create the tables and load the foods and exercises:

   ```powershell
   python -m database.db
   ```

   Expected last lines: `Database ready. 100 foods and 30 exercises loaded.` and `Heart-rate readings: TimescaleDB hypertable`.
5. Check that the hypertable exists:

   ```powershell
   docker compose exec db psql -U postgres -d nutrition -c "SELECT hypertable_name, num_dimensions, compression_enabled FROM timescaledb_information.hypertables;"
   ```

   The result must list `integration_heart_rate_readings`.
6. For the tests, create the test database once (see [Testing](#testing)):

   ```powershell
   docker compose exec db createdb -U postgres nutrition_test
   $env:TEST_DATABASE_URL="postgresql://postgres:YOUR_PASSWORD@127.0.0.1:5432/nutrition_test"
   python -m pytest -q
   ```

   Use the same password and port as in `DATABASE_URL`.

Stop the database with `docker compose down` (data is kept in a Docker volume). `docker compose down -v` also deletes the data.

### Option B: local PostgreSQL with the TimescaleDB extension

1. Install PostgreSQL and the matching TimescaleDB version, following the [official install guide](https://www.tigerdata.com/docs/self-hosted/latest/install) for your system.
2. Find `postgresql.conf` with `psql -d postgres -c "SHOW config_file;"`, set `shared_preload_libraries = 'timescaledb'` (keep other libraries, comma separated) and restart PostgreSQL. Without this line the extension cannot be used.
3. Create the database (`CREATE DATABASE nutrition;`), fill `.env` and run `python -m database.db`.

### Option C: PostgreSQL without TimescaleDB

Everything works as before. `python -m database.db` prints this warning once and keeps heart-rate readings in a plain table:

```text
Warning: TimescaleDB is not available (...). Heart-rate readings stay in a plain PostgreSQL table; everything else works the same.
```

## Run the terminal app

```powershell
python main.py
```

The terminal dashboard writes a PNG to `output/`. Any input that is not a recognised command is treated as a meal or exercise description. Commands after login:

| Command | Function |
|---|---|
| `/profile` | Update age, height, weight and activity level |
| `/weight` | Save today's weight |
| `/goal` | Set a goal: lose weight, gain muscle or maintain weight |
| `/history` | View recent meal entries |
| `/dashboard` | Write the dashboard image and print the key facts: `/dashboard 7` (default), `/dashboard 30` or `/dashboard all`. With a complete `/profile` it also shows the daily calorie target, today versus the target and protein per kg |
| `/ask <question>` | A what-if question in plain language, for example `/ask If I eat 1800 kcal a day, when will I reach my target?` or `/ask What if I exercise 30 minutes more every day?`. The AI only turns the question into numbers; the application calculates two estimates (formula, and the TabPFN model when it is installed). Needs a target weight: run `/profile` first. See [docs/ask_command.md](docs/ask_command.md) |
| `/recommend` | Short suggestions of foods and exercises for the last 14 days. The AI chooses only from lists that the application builds from the database (15 foods, 10 exercises); names outside the lists are dropped. Needs meals in the last 14 days. See [docs/recommend_command.md](docs/recommend_command.md) |
| `/heartrate` | Heart-rate summary of the last 7 days: average, resting and highest BPM per day, average and highest BPM per exercise session, and the time in each heart-rate zone (zones are percentages of 220 - age, a rough approximation). Also writes a chart PNG. See [docs/timescale_notes.md](docs/timescale_notes.md) |
| `/compare` | How you compare with similar users (same goal and same 10-year age group) over the last 8 weeks: average daily calories, exercise minutes per week and weight change, each as a percentile in plain words. Shown only when at least 30 other similar users have a value. One SQL query with `PERCENT_RANK`. See [docs/compare_command.md](docs/compare_command.md) |
| `/logout` | Log out of the application |
| `/help` | Display available commands |

## Run the web app

The web app (Streamlit) and the terminal app share the same code and the same database. Start the database first (see [Database](#database-docker-with-timescaledb-recommended-or-local-postgresql)) and create the tables once (this also updates the views of an existing database):

```powershell
python -m database.db
python -m streamlit run app.py
```

Open http://localhost:8501.

* **Log in** with an account of the terminal app, or use *Create Account* on the first page. The generated demo users (`synth_...`) cannot log in: they have no password.
* **Pages** (sidebar): Overview, Goal, Heart Rate, Coach, Log Meal and Activity, Meal History, Exercise History, Food Basket, Fitness Activity, My Profile and Fitness Expectation.
* **Log Meal and Activity** records a meal and an exercise from one sentence, like the terminal (for example: *I ran for 30 minutes and ate 100 g of rice*). The AI only finds the names and
  quantities; you review two sections (foods, exercises: matched name, grams or minutes, skip), then one button saves both with `db.save_meal` and `db.save_exercise`. The calories burned are
  calculated by the database and shown as an estimate. Without a weight in My Profile the exercise cannot be saved (the page says so and has a button to My Profile). The meal and the exercise are
  saved one by one: if one fails, the other stays saved and only the failed one stays in the review. Cancel saves nothing. Saved exercises are in *Exercise History*.
* **Overview** shows the same numbers as the terminal command `/dashboard` (both use `analytics.stats.compute_stats`). Choose Today, Last 7 days, Last 30 days or All time.
  The calorie target (with its label "general estimate, not medical advice") needs age, sex, height, weight, activity level and a goal: set them in My Profile and Fitness Expectation.
* **Goal** shows the weight history (table `integration_weight_log`), the target weight as a line and the forecast as dashed lines (the formula at your average intake of the
  last 14 days, and the what-if). The form *What if...?* (calories per day, extra exercise minutes, optional TabPFN model) calls the same functions as `/ask`, without the AI.
  *Ask* is a text box that runs the same code as `/ask` (the AI only turns the question into numbers). *Save today's weight* is the same as `/weight`.
* **Heart Rate** shows the daily average, resting and highest BPM, the last exercise sessions and the minutes in the heart-rate zones (the same numbers as `/heartrate`).
* **Coach** has the button *Get suggestions* (the same as `/recommend`) and the comparison with similar users (the same as `/compare`; shown only with at least 30 similar users).
* The queries of these pages always filter by the user (or have a LIMIT) and are cached for 5 minutes with `st.cache_data`. A user with no data sees a short message, not an error.
* **Days** are calendar days in `Europe/Berlin` everywhere (web page, PNG dashboard, views). The setting is `TIMEZONE` in `config.py` (environment variable or `.env`).
* **Errors** are written to the log of the terminal where Streamlit runs, with the full traceback. The page shows a short message. For development, set `NUTRIFIT_DEBUG=1`
  (in `.env`, or `$env:NUTRIFIT_DEBUG = "1"` in PowerShell) to show the full exception on the page.
* The theme is in `.streamlit/config.toml`. The page tests run without a browser: `python -m pytest tests/test_app.py tests/test_app_pages.py` (the database tests need `TEST_DATABASE_URL`).

## Exercise MET reference data

The project includes an exercise reference dataset containing 30 activity records, including different exercise types and intensity levels, with their corresponding Metabolic Equivalent of Task (MET) values.

**Dataset:** [`fitness/exercise_met.csv`](fitness/exercise_met.csv) (loaded into `integration_exercise_items` by `python -m database.db`)

**Documentation:** [`docs/exercise_met_data.md`](docs/exercise_met_data.md)

The 2024 Adult Compendium of Physical Activities is the primary reference source. Activity descriptions, codes and MET values are recorded with references to the Compendium. The dataset is subject to source verification and structural quality checks.

**Research publication:** Herrmann, S. D., Willis, E. A., Ainsworth, B. E., et al. (2024). *2024 Adult Compendium of Physical Activities: A third update of the energy costs of human activities.* Journal of Sport and Health Science, 13(1), 6–12.

The detailed documentation explains the source, verification method and data quality standards used for this dataset. Calories burned are an estimate: MET x weight in kg x hours.

## Synthetic data: users, meals, weight, exercise and heart rate

For demos and tests, one command creates realistic users with a meal log, a daily weight history, exercise sessions and heart-rate readings:

```powershell
python -m synthetic.generate --users 50 --days 180 --seed 42
```

* The same `--seed` (and `--end-date`, default yesterday) always gives the same data.
* Each user has a sex, age (18 to 59), height, start weight, activity level, goal, a target weight that fits the goal and an adherence level (some follow the plan, some do not). Usernames are `synth_0001`, `synth_0002`, ... and every password hash is random, so nobody can log in as a synthetic user.
* Meals go through the same three layers as real ones: one `staging_records` row per user and day (already `PROCESSED`, so the trigger is not used) and `integration_meals` rows calculated with the same formula as the stored procedure. Weight is one `integration_weight_log` row per user and day, from the energy balance.
* Exercise: 0 to 5 sessions a week depending on the activity level (more active users exercise more), 20 to 90 minutes, from the exercise table. Each session has one `EXERCISE` staging row and one `integration_exercises` row; the calories burned are `MET x weight x minutes / 60` with the weight logged that day, the same rule as the stored procedure. `performed_at` is the start of the session.
* Heart rate: one `rest` reading per hour (with a night dip, resting level about 55 to 80 bpm by age and activity) and one `exercise` reading per minute during every session (rising with the exercise MET, below 220 - age, a rough approximation), always between 40 and 200 bpm, with small noise and 1 reading in 100 missing. 50 users x 180 days give about 360,000 rows in a few seconds; `--users 1000 --days 180` gives about 7.3 million rows (about 770 MB, 2 to 3 minutes). Use `--no-heart-rate` to skip them. The `time_bucket('1 day', ts)` query works when the table is a TimescaleDB hypertable.
* `--reset` first deletes the synthetic users and their data (users with `is_synthetic = TRUE`). Real users are never touched. `--users 0 --reset` only deletes.
* The full demo set (1000 users x 180 days: 1,662,501 meal rows, 57,075 sessions, 180,000 weight rows, 7,329,292 heart-rate readings, 1.2 GB, about 2 minutes) was loaded and checked with the app. Its timings, row counts and table sizes are in [docs/synthetic_data.md](docs/synthetic_data.md). All data is synthetic; results are not clinical.

How the data is made, and three queries to check it, are in [docs/synthetic_data.md](docs/synthetic_data.md).

## Optional: TabPFN forecast (machine learning)

The goal forecast can be compared with a machine-learning model, TabPFN-3. It is **optional**: the application, the terminal program and the tests run without it.

1. Install the CPU build of PyTorch first, then the optional packages (PyTorch 2.5 or newer is needed):

   ```powershell
   python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
   python -m pip install -r requirements-ml.txt
   ```

2. First run, with internet: `python -m prediction.tabpfn_spike`. The license has to be accepted once. On Windows the browser login of tabpfn 10.4.0 does not work (`WinError 10038`), so the script asks for your API key: open https://ux.priorlabs.ai/account, accept the license at https://ux.priorlabs.ai/account/licenses, copy the key and paste it (never commit it). On macOS and Linux a browser window opens instead. Then the weights are downloaded and a small random table is fitted; the report it prints shows the times and the result.
3. **License:** the code is Apache 2.0, but the TabPFN-3 weights are for non-commercial use (research, evaluation, teaching). That is fine for this course; do not use them in a commercial product.
4. On the CPU the limit is 5000 training rows. Details, problems and fixes: [docs/tabpfn_notes.md](docs/tabpfn_notes.md).

### Forecast and backtest

`prediction/forecast.py` predicts the weight change of the next 4 weeks from the profile and the habits of the last 14 days, and `predict_weeks_to_goal(regressor, profile, avg_kcal, avg_burned, what_if=...)` repeats that prediction until the target weight is reached (at most 104 weeks). The regressor is a parameter, so the tests use a fake one and never download weights. If data is missing the function returns a clear message instead of a number.

Backtest (needs the demo database with the synthetic users; a few minutes with TabPFN on the CPU):

```powershell
python -m prediction.forecast evaluate --regressor tabpfn
```

It writes [docs/forecast_evaluation.md](docs/forecast_evaluation.md) with the error (MAE, in kg) of the model and of the formula on users that were not used for training, and the TabPFN version. `--regressor linear` is a quick stand-in that needs no TabPFN. The data is synthetic and generated with an energy-balance rule, so the model partly learns that rule.

## Demo (10 minutes)

`docs/demo_script.md` is the script of the final demo: exact commands and sentences, the expected output, the page to open and a backup for every step
(`docs/demo_backup/` has the recorded outputs and the screenshots). Two accounts are made by one command (password `demo-pass-123`):

```powershell
python -m synthetic.demo --reset      # demo: 180 days of history, goal lose weight, target weight | demo_new: an empty account
python -m synthetic.demo --layers     # the three layers of the meal logged live: staging_records, integration_meals, presentation_daily_balance
python -m synthetic.demo --offline-entry   # backup of the meal step when the AI is down (same code, no AI)
python -m tests.demo_rehearsal        # the whole script with a stand-in AI and no typing (about 20 seconds); the AI is the only fake part
```

The demo user is not a synthetic user: `python -m synthetic.generate --reset` does not delete it, and it is not used to train the forecast model.
Run `python -m synthetic.demo --reset` after every demo or rehearsal. `tests/test_demo_end_to_end.py` follows the steps of the script and checks the numbers.

## Testing

```powershell
python -m pytest -q
```

**Without a database.** Database tests skip themselves when `TEST_DATABASE_URL` is not set (remove it first with `Remove-Item Env:TEST_DATABASE_URL -ErrorAction SilentlyContinue` on Windows or `unset TEST_DATABASE_URL` on macOS and Linux). This run covers food and exercise matching, AI output validation, clarification questions, reference calculations, password hashing, dashboard numbers (`analytics.stats.compute_stats` on small fixed datasets with the hand calculation in the test header) and the PNG writer, the web pages with a fake AI and the forecast with a fake regressor.

**With PostgreSQL.** Use a separate, disposable test database: the fixture drops and recreates the application tables, and refuses a database whose name does not end in `_test`. Never point `TEST_DATABASE_URL` at your development or production database. Create it once (`CREATE DATABASE nutrition_test;`, with pgAdmin, `psql` or `docker compose exec db createdb -U postgres nutrition_test`) and set the connection string:

```powershell
$env:TEST_DATABASE_URL = "postgresql://postgres:YOUR_PASSWORD@127.0.0.1:5432/nutrition_test"
python -m pytest -q
```

On macOS and Linux use `export TEST_DATABASE_URL="postgresql://postgres:YOUR_PASSWORD@127.0.0.1:5432/nutrition_test"`. Keep the connection string private. The database tests cover registration and login, the trigger and stored procedure against the Python reference calculation, invalid payloads, user data isolation, profile updates, meal and exercise confirmation and cancellation, the terminal flow with a fake AI, the views, the synthetic data, the demo end to end and the dashboard. The tests in `tests/test_timescaledb.py` that need the TimescaleDB extension are skipped when the test database server does not have it.

**CI.** `.github/workflows/tests.yml` runs `python -m pytest -q` without a database on every pull request and on every push to `develop` and `main`, so a pull request that breaks the tests is visible before the merge.

**Manual dashboard checks** (use a test account): register, log in and log out; verify that separate accounts cannot see each other's meals; search foods; log a meal with explicit grams and another with missing grams; review ambiguous and unknown foods; cancel without saving; confirm and check history and charts; edit profile and goals; export CSV; check the Today, Last 7 days, Last 30 days and All time filters.

## Limitations and remaining work

- The supplied dataset contains 100 food records and 30 exercises. Nutrient accuracy and MET values have not been independently audited.
- Calories burned, calorie targets, forecasts and heart-rate zones are general estimates, not medical advice. Fitness goals are categorical.
- The web app is a local prototype, not a production deployment. Gemini requires network access and a valid key; meal and exercise descriptions are sent to Gemini.
- The AI steps are tested with a fake AI. Check them with your own key before a demo (see [docs/demo_script.md](docs/demo_script.md)).

## Troubleshooting

- Database connection failure: check PostgreSQL, the database name and `DATABASE_URL`. On some Windows machines `localhost` can be very slow to connect; use `127.0.0.1` instead.
- AI service failure: check API key, model availability, network and quota. A model error usually means `GEMINI_MODEL` is not available to your account: set another model in `.env`.
- Missing meals: check account and date filter; only confirmed, processed meals appear.
- Theme not applied: launch Streamlit from the application root, restart and refresh the browser.

## Team workflow

Follow the team's current task and branch rules. Use an approved `feature/Txx-short-name` branch and a pull request targeting `develop`; avoid committing credentials, virtual environments, generated output or local backup files. Never commit `.env`.
