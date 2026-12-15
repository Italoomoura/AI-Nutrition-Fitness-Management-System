# AI-Powered Nutrition and Fitness Management System

NutriFit AI is a Python and PostgreSQL prototype for recording meals and exploring personal nutrition data. It supports both the original terminal application and a Streamlit web app (see [Run the web app](#run-the-web-app)).
A Python terminal application for nutrition and fitness management.

**Current scope:** Phase 1 – Meal tracking.

Application flow:

Register → Log in → Complete profile → Set fitness goal → Describe meal to AI → Review and confirm → Generate dashboard → Log out.

## How It Works

1. The user enters a meal description, for example: `I ate 100g of rice and 150g of beef`.
2. The AI (Google AI Studio / Gemini) extracts only food names and quantities in grams:
   `[{"food_name": "rice", "quantity_g": 100}, ...]`.
3. The application matches each food name to a `food_id` in the `integration_food_items` table.
   - If multiple foods match, the user selects the correct option.
   - If the quantity is missing, the application asks the user to provide it.
4. The user reviews and confirms the meal.
5. The application inserts the confirmed food IDs and quantities into the `staging_records` table.
6. A database trigger executes a stored procedure that calculates calories and nutrients using data from `integration_food_items` and saves the results in `integration_meals`.
7. The dashboard image is generated or updated using the processed meal entries.

## Project Structure

```text
main.py                              Terminal application: menu, accounts, profile, goal and meal flow
config.py                            Reads application settings from .env
assistant/assistant.py                AI Agent: Gemini integration, JSON validation and clarification
nutrition/etl.py                     Food matching and reference nutrient calculations
nutrition/food_nutrition.csv          Team's 100-food dataset
database/schema.sql                  Database tables, stored procedure and trigger
database/db.py                       Database connection, setup, accounts and queries
analytics/dashboard.py               Pandas and Matplotlib dashboard generation
synthetic/generate.py                Synthetic users, meals and weight history (python -m synthetic.generate)
tests/                               Automated pytest tests
output/                              Generated dashboard images (not committed)
```

A small sample food dataset is included for testing. The full team dataset should be placed at `nutrition/food_nutrition.csv`.

## Setup Instructions

1. Install Python 3.10 or later and PostgreSQL (or Docker, see [Database](#database-docker-with-timescaledb-recommended-or-local-postgresql)).
2. From the project root, install the required Python packages:

   ```powershell
   pip install -r requirements.txt
   ```

3. Create the application database (not needed with Docker, which creates `nutrition` for you):

   ```sql
   CREATE DATABASE nutrition;
   ```

   Alternatively, create the database using pgAdmin.

4. Copy `.env.example` to `.env` and provide the required PostgreSQL connection details and Google AI Studio API key.

   **Important:** Never commit your `.env` file to GitHub.

5. Place the team's food dataset at:

   `nutrition/food_nutrition.csv`

   The CSV file must contain these columns:

   `food_id, food_name, serving_size_g, calories_kcal, protein_g, carbohydrates_g, fat_g, fibre_g, source`

6. Create the database tables and load the food dataset:

   ```powershell
   python -m database.db
   ```

7. Start the application:

   ```powershell
   python main.py
   ```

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
   $env:TEST_DATABASE_URL="postgresql://postgres:YOUR_PASSWORD@localhost:5432/nutrition_test"
   python -m pytest tests -q
   ```

   Use the same password and port as in `DATABASE_URL`. If `TEST_DATABASE_URL` points to another server (for example a local PostgreSQL without TimescaleDB), the tests in `tests/test_timescaledb.py` are skipped.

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

## Synthetic data: users, meals, weight, exercise and heart rate

For demos and tests, one command creates realistic users with a meal log, a daily weight history, exercise sessions and heart-rate readings:

```powershell
python -m synthetic.generate --users 50 --days 180 --seed 42
```

* The same `--seed` (and `--end-date`, default yesterday) always gives the same data.
* Each user has a sex, age (18 to 59), height, start weight, activity level, goal, a target weight that fits the goal and an adherence level (some follow the plan, some do not). Usernames are `synth_0001`, `synth_0002`, ... and every password hash is random, so nobody can log in as a synthetic user.
* Meals go through the same three layers as real ones: one `staging_records` row per user and day (already `PROCESSED`, so the trigger is not used) and `integration_meals` rows calculated with the same formula as the stored procedure. Weight is one `integration_weight_log` row per user and day, from the energy balance.
* Exercise: 0 to 5 sessions a week depending on the activity level (more active users exercise more), 20 to 90 minutes, from the exercise table. Each session has one `EXERCISE` staging row and one `integration_exercises` row; the calories burned are `MET x weight x minutes / 60` with the weight logged that day, the same rule as the stored procedure. `performed_at` is the start of the session. The meals and weights of a seed are the same as before T32.
* Heart rate: one `rest` reading per hour (with a night dip, resting level about 55 to 80 bpm by age and activity) and one `exercise` reading per minute during every session (rising with the exercise MET, below 220 - age, a rough approximation), always between 40 and 200 bpm, with small noise and 1 reading in 100 missing. 50 users x 180 days give about 360,000 rows in a few seconds; `--users 1000 --days 180` gives about 7.3 million rows (about 770 MB, 2 to 3 minutes). Use `--no-heart-rate` to skip them. The `time_bucket('1 day', ts)` query works when the table is a TimescaleDB hypertable.
* `--reset` first deletes the synthetic users and their data (users with `is_synthetic = TRUE`). Real users are never touched. `--users 0 --reset` only deletes.
* 50 users x 180 days take a few seconds.
* The full demo set (1000 users x 180 days: 1,662,501 meal rows, 57,075 sessions, 180,000 weight rows, 7,329,292 heart-rate readings, 1.2 GB, about 2 minutes) was loaded and checked with the app (T34). Its timings, row counts and table sizes are in [docs/synthetic_data.md](docs/synthetic_data.md). All data is synthetic; results are not clinical.

How the data is made, and three queries to check it, are in [docs/synthetic_data.md](docs/synthetic_data.md).

## Optional: TabPFN forecast (machine learning, T36 to T37)

The goal forecast can be compared with a machine-learning model, TabPFN-3. It is **optional**: the application, the terminal program and the tests run without it.

1. Install the CPU build of PyTorch first, then the optional packages (PyTorch 2.5 or newer is needed):

   ```powershell
   python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
   python -m pip install -r requirements-ml.txt
   ```

2. First run, with internet: `python -m prediction.tabpfn_spike`. The license has to be accepted once. On Windows the browser login of tabpfn 10.4.0 does not work (`WinError 10038`), so the script asks for your API key: open https://ux.priorlabs.ai/account, accept the license at https://ux.priorlabs.ai/account/licenses, copy the key and paste it (never commit it). On macOS and Linux a browser window opens instead. Then the weights are downloaded and a small random table is fitted; the report it prints shows the times and the result.
3. **License:** the code is Apache 2.0, but the TabPFN-3 weights are for non-commercial use (research, evaluation, teaching). That is fine for this course; do not use them in a commercial product.
4. On the CPU the limit is 5000 training rows. Details, problems and fixes: [docs/tabpfn_notes.md](docs/tabpfn_notes.md).

### Forecast and backtest (T37)

`prediction/forecast.py` predicts the weight change of the next 4 weeks from the profile and the habits of the last 14 days, and `predict_weeks_to_goal(regressor, profile, avg_kcal, avg_burned, what_if=...)` repeats that prediction until the target weight is reached (at most 104 weeks). The regressor is a parameter, so the tests use a fake one and never download weights. If data is missing the function returns a clear message instead of a number.

Backtest (needs the demo database with the synthetic users; a few minutes with TabPFN on the CPU):

```powershell
python -m prediction.forecast evaluate --regressor tabpfn
```

It writes [docs/forecast_evaluation.md](docs/forecast_evaluation.md) with the error (MAE, in kg) of the model and of the formula of T35 on users that were not used for training, and the TabPFN version. `--regressor linear` is a quick stand-in that needs no TabPFN. The data is synthetic and generated with an energy-balance rule, so the model partly learns that rule.

## Google AI Studio API Key

The application uses Google Gemini through Google AI Studio.

1. Open the Google AI Studio API key page and sign in with your Google account.
2. Select **Create API key**.
3. If prompted, select or create a Google Cloud project.
4. Copy the generated API key into your `.env` file:

   ```text
   GEMINI_API_KEY=your-key
   ```

5. Each team member should use their own API key.
6. Never share your API key in chat, source code or GitHub. If it is exposed, revoke it and generate a replacement.

The free tier has usage limits. If the configured model is unavailable, update `GEMINI_MODEL` in `.env` to a supported model.

## Commands After Login

The following commands are available after logging in:

| Command | Function |
|---|---|
| `/profile` | Update age, height, weight and activity level |
| `/goal` | Set a goal: lose weight, gain muscle or maintain weight |
| `/history` | View recent meal entries |
| `/dashboard` | Write the dashboard image and print the key facts: `/dashboard 7` (default), `/dashboard 30` or `/dashboard all`. With a complete `/profile` it also shows the daily calorie target, today versus the target and protein per kg |
| `/ask <question>` | A what-if question in plain language, for example `/ask If I eat 1800 kcal a day, when will I reach my target?` or `/ask What if I exercise 30 minutes more every day?`. The AI only turns the question into numbers; the application calculates two estimates (formula, and the TabPFN model when it is installed). Needs a target weight: run `/profile` first. See [docs/ask_command.md](docs/ask_command.md) |
| `/recommend` | Short suggestions of foods and exercises for the last 14 days. The AI chooses only from lists that the application builds from the database (15 foods, 10 exercises); names outside the lists are dropped. Needs meals in the last 14 days. See [docs/recommend_command.md](docs/recommend_command.md) |
| `/heartrate` | Heart-rate summary of the last 7 days: average, resting and highest BPM per day, average and highest BPM per exercise session, and the time in each heart-rate zone (zones are percentages of 220 - age, a rough approximation). Also writes a chart PNG. See [docs/timescale_notes.md](docs/timescale_notes.md) |
| `/compare` | How you compare with similar users (same goal and same 10-year age group) over the last 8 weeks: average daily calories, exercise minutes per week and weight change, each as a percentile in plain words ("you exercise more than 70% of similar users"). Shown only when at least 30 other similar users have a value. One SQL query with `PERCENT_RANK`. See [docs/compare_command.md](docs/compare_command.md) |
| `/logout` | Log out of the application |
| `/help` | Display available commands |

Any input that is not a recognised command is treated as a meal description.
Python terminal application (phase 1: meals). Flow:
register -> log in -> profile -> goal -> describe a meal to the AI -> confirm -> dashboard image -> log out.

## Features

- Account registration and login using salted scrypt password hashes.
- User-specific meal history, profile and fitness goals (lose weight, gain muscle, maintain).
- Gemini meal extraction, food matching, quantity clarification and user confirmation.
- PostgreSQL-based nutrition calculation and storage.
- Interactive calorie charts, macro energy distribution, date filters, searchable food database and CSV history export.
- Off-white dashboard theme and original PNG dashboard in the terminal workflow.
- Goal ETA baseline (`prediction/goal_eta.py`): weeks to the target weight from the energy balance (about 7700 kcal per kg, a rough approximation, no model), with a warning below 1200 kcal per day. It is a general estimate, not medical advice.

## Requirements

Python, PostgreSQL (TimescaleDB is optional; Docker is the easiest way to get it), a Google AI Studio API key for AI meal logging, and the dependencies in `requirements.txt`. Python 3.13 was used in the Windows development environment; other versions/platforms have not been verified here.

## Setup (Windows PowerShell)

Open a terminal in the application root (the directory containing `main.py`, `app.py` and `requirements.txt`).

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Only copy the example if `.env` does not already exist. Create a PostgreSQL database named `nutrition` using pgAdmin or PostgreSQL tools, and ensure the server is running. Edit `.env` locally:

```dotenv
DATABASE_URL=postgresql://postgres:CHANGE_ME@localhost:5432/nutrition
GEMINI_API_KEY=your-google-ai-studio-key
GEMINI_MODEL=gemini-2.5-flash
```

Replace placeholders and select a Gemini model available to your API key. The development environment successfully tested `gemini-3.5-flash-lite`. Never commit `.env` or real credentials. URL-encode special characters in database passwords when using a connection URL.

Initialize a fresh database and load the food dataset:

```powershell
python -m database.db
```

This creates tables, triggers and procedures and upserts foods by ID. Do not reload a changed dataset into a shared database without coordinating food IDs and backing up data.

## Run the web app

The web app (Streamlit) and the terminal app share the same code and the same database. Start the database first (see
[Database](#database-docker-with-timescaledb-recommended-or-local-postgresql)) and create the tables once (this also updates the views of an existing database):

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
* **Goal** shows the weight history (table `integration_weight_log`), the target weight as a line and the forecast as dashed lines (the formula of T35 at your average intake of the
  last 14 days, and the what-if). The form *What if...?* (calories per day, extra exercise minutes, optional TabPFN model) calls the same functions as `/ask`, without the AI.
  *Ask* is a text box that runs the same code as `/ask` (the AI only turns the question into numbers). *Save today's weight* is the same as `/weight`.
* **Heart Rate** shows the daily average, resting and highest BPM, the last exercise sessions and the minutes in the heart-rate zones (the same numbers as `/heartrate`).
* **Coach** has the button *Get suggestions* (the same as `/recommend`) and the comparison with similar users (the same as `/compare`; shown only with at least 30 similar users).
* The queries of these pages always filter by the user (or have a LIMIT) and are cached for 5 minutes with `st.cache_data`. A user with no data sees a short message, not an error.
* **Days** are calendar days in `Europe/Berlin` everywhere (web page, PNG dashboard, views). The setting is `TIMEZONE` in `config.py` (environment variable or `.env`).
* **Errors** are written to the log of the terminal where Streamlit runs, with the full traceback. The page shows a short message. For development, set `NUTRIFIT_DEBUG=1`
  (in `.env`, or `$env:NUTRIFIT_DEBUG = "1"` in PowerShell) to show the full exception on the page.
* The theme is in `.streamlit/config.toml`. The page tests run without a browser: `python -m pytest tests/test_app.py tests/test_app_pages.py` (the database tests need `TEST_DATABASE_URL`).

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

## Run the terminal app

```powershell
python main.py
```

Use `/help` to see all commands (`/profile`, `/weight`, `/goal`, `/history`, `/ask`, `/recommend`, `/heartrate`, `/compare`, `/dashboard`, `/logout`).
The terminal dashboard generates a PNG in `output/` by default.

## Meal logging and data flow

1. Describe a meal, for example `I ate 150g banana and 100g apple`.
2. Gemini extracts names and grams, not nutrition values. Missing amounts require clarification.
3. Python matches names against `integration_food_items`; review food choices and quantities.
4. Confirm the meal. `db.save_meal` inserts the approved payload into `staging_records`.
5. The PostgreSQL trigger calls `process_staging_record`, calculates nutrients from reference serving sizes and inserts `integration_meals`. Invalid payloads fail without partial meal entries.
6. Open Overview or Meal History to view updated records. The Python preview uses the reference calculation in `nutrition/etl.py`.

## Project structure

```text
nutrition_app/
  .streamlit/config.toml
  analytics/dashboard.py
  assistant/assistant.py
  database/db.py
  database/schema.sql
  nutrition/etl.py
  nutrition/food_nutrition.csv
  tests/
  .env.example
  .gitignore
  app.py
  config.py
  main.py
  requirements.txt
  README.md
```

## Testing

```powershell
python -m pytest -v
```

Database tests require `TEST_DATABASE_URL` pointing to a dedicated disposable test database, never the main database. Without it, database tests may be skipped. The tests in `tests/test_timescaledb.py` that need the TimescaleDB extension are skipped when the test database server does not have it. Review the test fixtures before enabling database tests.

Manual dashboard checks (use a test account): register/login/logout; verify separate accounts cannot see each other's meals; search foods; analyse a meal with explicit grams and another with missing grams; review ambiguous/unknown foods; cancel without saving; confirm and check history and charts; edit profile and goals; export CSV. Check the Today/Last 7 days/Last 30 days/All time filters. The web dashboard uses Europe/Berlin dates.

## Current scope and limitations

The supplied dataset contains 100 food records. Nutrient accuracy has not been independently audited. Fitness goals are categorical; persistent numerical calorie targets and exercise tracking are not implemented in the supplied schema. The web dashboard is a local prototype, not a production deployment. Gemini requires network access and a valid key; meal descriptions are sent to Gemini. Full dashboard integration testing is still required.

## Troubleshooting

- Database connection failure: check PostgreSQL, database name and local `DATABASE_URL`.
- AI service failure: check API key, model availability, network and quota.
- Missing meals: check account and date filter; only confirmed, processed meals appear.
- Theme not applied: launch Streamlit from the application root, restart and refresh the browser.

## Team workflow

Follow the team's current task and branch rules. Use an approved `feature/Txx-short-name` branch and a pull request targeting `develop`; avoid committing credentials, virtual environments, generated output or local backup files. Coordinate any duplicate application folders with the team before merging.
main.py                  terminal app: menu, accounts, profile, goal, meal flow
config.py                reads settings from .env
assistant/assistant.py   AI Agent: Gemini call, JSON validation, questions to the user
nutrition/etl.py         food matching and the reference calculation (CSV dataset)
nutrition/food_nutrition.csv   the 100-food dataset (add it; a small sample is included for tests)
fitness/exercise_met.csv       Exercise MET reference dataset
docs/exercise_met_data.md      Exercise data source and verification documentation
database/schema.sql      tables, procedure and trigger
database/db.py           connection, setup, accounts and queries
analytics/dashboard.py   Pandas + Matplotlib dashboard image
tests/                   pytest tests
output/                  generated dashboards (not committed)
```

## Setup
1. Install Python 3.10+ and PostgreSQL, then: `pip install -r requirements.txt`
2. Create the database: `createdb nutrition` (or create it in pgAdmin).
3. Copy `.env.example` to `.env` and fill in the PostgreSQL password and the Google AI Studio key (next section). Never commit `.env`.
4. Put the team dataset at `nutrition/food_nutrition.csv` with the columns
   `food_id, food_name, serving_size_g, calories_kcal, protein_g, carbohydrates_g, fat_g, fibre_g, source`.
5. Create the tables and load the foods: `python -m database.db`
6. Run the app: `python main.py`

## How to get the Google AI Studio API key
1. Open https://aistudio.google.com/apikey and sign in with a Google account.
2. Click **Create API key**. If asked, choose or create a Google Cloud project (AI Studio can create one for you).
3. Copy the key and paste it in your `.env` file: `GEMINI_API_KEY=your-key`.
4. Each team member uses their own key. Do not post it in chat, code or GitHub. If it leaks, delete it in AI Studio and create a new one.
5. The free tier has request limits, which are enough for development. If you get an error about the model, set another model name in `.env` (`GEMINI_MODEL=...`); the available names are listed in AI Studio.

## Commands after login
`/profile` update age, height, weight, activity level - `/goal` lose weight, gain muscle or maintain -
`/history` latest entries - `/ask` what-if question - `/recommend` suggestions - `/heartrate` heart-rate summary - `/compare` you against similar users - `/dashboard 7`, `/dashboard 30` or `/dashboard all` rewrite the dashboard and print the key facts - `/logout` - `/help`.
Anything else is treated as a meal description.

## Tests

The project uses `pytest` to run unit tests and PostgreSQL integration tests.

### 1. Create and Activate a Virtual Environment

From the project root, create a virtual environment:

**Windows (PowerShell):**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install the project dependencies:

```bash
python -m pip install -r requirements.txt
```

### 2. Run Tests Without a Database

Database-dependent tests are automatically skipped when `TEST_DATABASE_URL` is not configured.

If you previously configured the test database, remove the environment variable first.

**Windows (PowerShell):**

```powershell
Remove-Item Env:TEST_DATABASE_URL -ErrorAction SilentlyContinue
```

**macOS / Linux:**

```bash
unset TEST_DATABASE_URL
```

Run the tests:

```bash
python -m pytest -v
```

Tests that can run without a database include:

- Food matching.
- AI output validation.
- Clarification questions and food resolution.
- Nutritional reference calculations.
- Password hashing and verification.
- Dashboard file creation and failure handling.
- Dashboard numbers: `analytics.stats.compute_stats` returns every number the dashboard shows (totals, average per logged day, best and worst day, net calories, macro percentages, protein per kg, period filter) from plain DataFrames. `tests/test_dashboard_stats.py` checks them on a small fixed dataset with the hand calculation in its header, and runs the PNG writer into a temporary folder (file created, replaced, no `.tmp.png` left). Run it alone with `python -m pytest tests/test_dashboard_stats.py -v`.

### 3. Run the Full Test Suite With PostgreSQL

**Important:** Use a separate, disposable test database. The test fixture drops and recreates application tables. Never point `TEST_DATABASE_URL` at your development or production database.

Create the test database once:

```sql
CREATE DATABASE nutrition_test;
```

You can execute this SQL command using pgAdmin or the PostgreSQL command-line interface.

Set the test database connection string.

**Windows (PowerShell):**

```powershell
$env:TEST_DATABASE_URL = "postgresql://postgres:YOUR_PASSWORD@localhost:5432/nutrition_test"
```

**macOS / Linux:**

```bash
export TEST_DATABASE_URL="postgresql://postgres:YOUR_PASSWORD@localhost:5432/nutrition_test"
```

Replace `YOUR_PASSWORD` with your PostgreSQL password. Keep the connection string private.

Run the complete test suite:

```bash
python -m pytest -v
```

The database tests cover:

- User registration and login.
- Password verification.
- Trigger and stored procedure processing.
- Nutrient calculations against the Python reference calculation.
- Invalid payloads and failed processing.
- User data isolation.
- Profile updates.
- Meal confirmation and cancellation.
- Terminal meal flow using a fake AI response.
- Dashboard generation.

### 4. Remove the Test Database Setting

When finished, remove the environment variable from your terminal session.

**Windows (PowerShell):**

```powershell
Remove-Item Env:TEST_DATABASE_URL
```

**macOS / Linux:**

```bash
unset TEST_DATABASE_URL
```

This allows you to run the tests without PostgreSQL again.

## Remaining Work

The following items are outside the current Phase 1 scope or still require final verification:

- **Phase 2:** Exercise tracking functionality.
- **Food dataset:** Final verification of the complete 100-food dataset.

## Exercise MET Reference Data

The project includes an exercise reference dataset containing 30 activity records, including different exercise types and intensity levels, with their corresponding Metabolic Equivalent of Task (MET) values.

**Dataset:** [`fitness/exercise_met.csv`](fitness/exercise_met.csv)

**Documentation:** [`docs/exercise_met_data.md`](docs/exercise_met_data.md)

### Reference Source

The 2024 Adult Compendium of Physical Activities is the primary reference source for the exercise dataset. Activity descriptions, codes and MET values are recorded with references to the Compendium. The dataset is subject to source verification and structural quality checks.

**Research publication:**

Herrmann, S. D., Willis, E. A., Ainsworth, B. E., et al. (2024). *2024 Adult Compendium of Physical Activities: A third update of the energy costs of human activities.* Journal of Sport and Health Science, 13(1), 6–12.

The detailed documentation explains the source, verification method and data quality standards used for this dataset.

## Not Done Yet

- Exercise tracking functionality and integration (Phase 2).
- Final validation of the 100-food nutrition dataset.