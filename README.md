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

## Tests

The project uses `pytest` to run unit tests and PostgreSQL integration tests.

### 1. Run Tests Without a Database

From the project root, activate your virtual environment.

If you previously configured the test database, remove the environment variable first:

```powershell
Remove-Item Env:TEST_DATABASE_URL -ErrorAction SilentlyContinue
```

Run the tests:

```powershell
python -m pytest -v
```

This runs the tests that do not require PostgreSQL. Database-dependent tests are automatically skipped when `TEST_DATABASE_URL` is not configured.

Tests that can run without a database include:

- Food matching.
- AI output validation.
- Clarification questions and food resolution.
- Nutritional reference calculations.
- Password hashing and verification.
- Dashboard file creation and failure handling.

### 2. Run the Full Test Suite With PostgreSQL

**Important:** Use a separate, disposable test database. The test fixture drops and recreates application tables. Never point `TEST_DATABASE_URL` at your development or production database.

Create the test database once.

You can execute the following SQL command from the PostgreSQL prompt or pgAdmin:

```sql
CREATE DATABASE nutrition_test;
```

Alternatively, on Windows, if PostgreSQL command-line tools are not in your PATH, run the following in PowerShell:

```powershell
& "C:\Program Files\PostgreSQL\16\bin\createdb.exe" -U postgres nutrition_test
```

Use only one of these methods. Do not create the database again if it already exists.

Set the connection string in PowerShell:

```powershell
$env:TEST_DATABASE_URL = "postgresql://postgres:YOUR_PASSWORD@localhost:5432/nutrition_test"
```

Replace `YOUR_PASSWORD` with your PostgreSQL password. Keep the connection string private.

Run the complete test suite:

```powershell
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

### 3. Remove the Test Database Setting

When finished, remove the environment variable from your PowerShell session:

```powershell
Remove-Item Env:TEST_DATABASE_URL
```

This allows you to run the tests without PostgreSQL again.

### 4. Understanding Test Results

- **PASSED:** The test completed successfully.
- **SKIPPED:** The test was not executed, usually because the test database was not configured.
- **FAILED:** The test encountered an error or an unexpected result.

A successful full test run should have no failures.

### Full Test Results

The full test suite was successfully executed with PostgreSQL configured:

**37 passed, 0 failed, 0 skipped.**

## Remaining Work

The following items are outside the current Phase 1 scope or still require final verification:

- **Phase 2:** Exercise tracking functionality.
- **Food dataset:** Final verification of the complete 100-food dataset.