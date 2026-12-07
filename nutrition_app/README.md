# AI-Powered Nutrition and Fitness Management System

NutriFit AI is a Python and PostgreSQL prototype for recording meals and exploring personal nutrition data. It supports both the original terminal application and a Streamlit web dashboard.

## Features

- Account registration and login using salted scrypt password hashes.
- User-specific meal history, profile and fitness goals (lose weight, gain muscle, maintain).
- Gemini meal extraction, food matching, quantity clarification and user confirmation.
- PostgreSQL-based nutrition calculation and storage.
- Interactive calorie charts, macro energy distribution, date filters, searchable food database and CSV history export.
- Off-white dashboard theme and original PNG dashboard in the terminal workflow.

## Requirements

Python, PostgreSQL, a Google AI Studio API key for AI meal logging, and the dependencies in `requirements.txt`. Python 3.13 was used in the Windows development environment; other versions/platforms have not been verified here.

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

## Run the application

Web dashboard:

```powershell
python -m streamlit run app.py
```

Open http://localhost:8501. Register or log in with an existing terminal account. Use the sidebar to access Overview, AI Log Meal, Meal History, Food Database, My Profile and My Goals. The dashboard reads real records for the logged-in user. The theme is configured in `.streamlit/config.toml`.

Original terminal application:

```powershell
python main.py
```

Use `/help`, `/profile`, `/goal`, `/history`, `/dashboard` and `/logout`. The terminal dashboard generates a PNG in `output/` by default.

## Meal logging and data flow

1. Describe a meal, for example `I ate 150g banana and 100g apple`.
2. Gemini extracts names and grams, not nutrition values. Missing amounts require clarification.
3. Python matches names against `food_items`; review food choices and quantities.
4. Confirm the meal. `db.save_meal` inserts the approved payload into `etl_staging`.
5. The PostgreSQL trigger calls `process_staging_record`, calculates nutrients from reference serving sizes and inserts `meal_entries`. Invalid payloads fail without partial meal entries.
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

Database tests require `TEST_DATABASE_URL` pointing to a dedicated disposable test database, never the main database. Without it, database tests may be skipped. Review the test fixtures before enabling database tests.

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
