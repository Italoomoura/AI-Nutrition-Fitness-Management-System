# AI-Powered Nutrition and Fitness Management System

A Python terminal application for nutrition and fitness management.

**Current scope:** Phase 1 – Meal tracking.

Application flow:

Register → Log in → Complete profile → Set fitness goal → Describe meal to AI → Review and confirm → Generate dashboard → Log out.

## How It Works

1. The user enters a meal description, for example: `I ate 100g of rice and 150g of beef`.
2. The AI (Google AI Studio / Gemini) extracts only food names and quantities in grams:
   `[{"food_name": "rice", "quantity_g": 100}, ...]`.
3. The application matches each food name to a `food_id` in the `food_items` table.
   - If multiple foods match, the user selects the correct option.
   - If the quantity is missing, the application asks the user to provide it.
4. The user reviews and confirms the meal.
5. The application inserts the confirmed food IDs and quantities into the `etl_staging` table.
6. A database trigger executes a stored procedure that calculates calories and nutrients using data from `food_items` and saves the results in `meal_entries`.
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

## How it works
1. The user types a sentence, for example `I ate 100g of rice and 150g of beef`.
2. The AI (Google AI Studio / Gemini) returns only food names and grams: `[{"food_name": "rice", "quantity_g": 100}, ...]`.
3. The app finds the `food_id` of each name in `food_items`. If a name matches several foods, the user picks one. If grams are missing, the user is asked.
4. The user confirms. The app inserts `[{"food_id", "quantity_g"}]` into the staging table `etl_staging`.
5. A database **trigger** runs a **procedure** that calculates calories and nutrients from `food_items` and fills `meal_entries`.
6. The dashboard image is rewritten from `meal_entries`.

## Project structure
```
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
