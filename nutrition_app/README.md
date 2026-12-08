# AI-Powered Nutrition and Fitness Management System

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
- `pytest` runs the tests that need no database (food matching, AI output checks, questions to the user, passwords).
- With a test database (it is wiped!): `TEST_DATABASE_URL=postgresql://user:password@localhost/nutrition_test pytest`
  also tests the trigger and procedure (the SQL result must equal the Python reference), failures, user isolation and the full terminal flow with a fake AI.

## Not done yet
Exercises (phase 2), and the final 100-food dataset check.
