# NutriFit AI – AI-Powered Nutrition and Fitness Management System

NutriFit AI is a Python-based nutrition and fitness management system
that helps users record meals, monitor nutritional intake and explore
their personal nutrition data.

The project provides two interfaces:

- **Streamlit Web Application (`app.py`):** The primary user interface,
  providing an interactive dashboard for meal logging, nutrition
  monitoring, meal history, food database searches, profile management
  and fitness goals.
- **Terminal Application (`main.py`):** An alternative interface
  supporting account management, profile updates, fitness goals,
  AI-assisted meal logging and dashboard generation.

## Main Application

The Streamlit web application is the primary application for this project.

It runs locally using:

```powershell
python -m streamlit run app.py
```
Open your browser at `http://localhost:8501`.

## Application Workflow

Register → Log in → Complete profile → Set fitness goal →
Log meals using AI → Review and confirm → View nutrition dashboard →
Monitor meal history → Log out.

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
tests/                               Automated pytest tests
output/                              Generated dashboard images (not committed)
```

A small sample food dataset is included for testing. The full team dataset should be placed at `nutrition/food_nutrition.csv`.

## Setup Instructions

1. Install Python 3.10 or later and PostgreSQL.
2. From the project root, install the required Python packages:

   ```powershell
   pip install -r requirements.txt
   ```

3. Create the application database:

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
| `/dashboard` | Generate or update the dashboard |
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
GEMINI_MODEL=gemini-3.5-flash-lite
```

Replace placeholders and select a Gemini model available to your API key. The development environment successfully tested `gemini-3.5-flash-lite`. Never commit `.env` or real credentials. URL-encode special characters in database passwords when using a connection URL.

If Gemini returns a model-not-found or model-unavailable error, check the models currently available to your API key in Google AI Studio. Update `GEMINI_MODEL` in your local `.env` file to an available model name, save the file, and restart the application.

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
3. Python matches names against `integration_food_items`; review food choices and quantities.
4. Confirm the meal. `db.save_meal` inserts the approved payload into `staging_records`.
5. The PostgreSQL trigger calls `process_staging_record`, calculates nutrients from reference serving sizes and inserts `integration_meals`. Invalid payloads fail without partial meal entries.
6. Open Overview or Meal History to view updated records. The Python preview uses the reference calculation in `nutrition/etl.py`.

## Testing

```powershell
python -m pytest -v
```

Database tests require `TEST_DATABASE_URL` pointing to a dedicated disposable test database, never the main database. Without it, database tests may be skipped. Review the test fixtures before enabling database tests.

Manual dashboard checks (use a test account): register/login/logout; verify separate accounts cannot see each other's meals; search foods; analyse a meal with explicit grams and another with missing grams; review ambiguous/unknown foods; cancel without saving; confirm and check history and charts; edit profile and goals; export CSV. Check the Today/Last 7 days/Last 30 days/All time filters. The web dashboard uses Europe/Berlin dates.

## Current scope and limitations

The supplied dataset contains 100 food records, alongside exercise reference data based on MET values. The database supports meal and exercise tracking, including nutrient calculations, exercise duration recording and estimated calories burned. Fitness goals are currently categorical, and persistent numerical calorie targets are not supported by the supplied schema. Nutrient and calorie-burn estimates depend on the accuracy of the reference datasets and calculation methods. The Streamlit application requires network access and a valid Gemini API key for AI-assisted meal analysis.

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
`/history` latest entries - `/dashboard` rewrite the dashboard - `/logout` - `/help`.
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