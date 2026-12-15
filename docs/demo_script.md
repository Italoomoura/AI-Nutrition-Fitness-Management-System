# Demo script (10 minutes, nothing improvised)

This is the script of the final demo of **NutriFit AI**. Every command and every sentence is written here. Follow it in order. When a step fails, do
**not** improvise: use the **Backup** of that step (a text file or a screenshot in `docs/demo_backup/`) and say the sentence written there.

The script was rehearsed twice on a clean database with `python -m tests.demo_rehearsal` (a stand-in AI, everything else real) and the same steps are checked by
`tests/test_demo_end_to_end.py`. The outputs below were recorded in the rehearsal of 15 Dec 2026. **Your dates and a few numbers will be different**
(the data ends yesterday and the real AI words its answers in its own way); the shape of every output is the same.

## 1. Before the demo (not counted in the 10 minutes)

Do this the **day before** and again **30 minutes before**. The demo user is created on the day of the demo, because its history ends yesterday.

| # | What | Command |
|---|---|---|
| 1 | Start the database | `docker compose up -d` |
| 2 | Create the tables and load the foods and exercises (also updates old databases) | `python -m database.db` |
| 3 | Generate the other users, once (about 2 minutes). The comparison with similar users needs them | `python -m synthetic.generate --users 1000 --days 180 --seed 42 --reset` |
| 4 | Create the demo users (1 second). Run it again to go back to the start | `python -m synthetic.demo --reset` |
| 5 | Check the AI: `python main.py`, log in as `demo_new`, type `I ate a banana`. You must see "I understood: Meal Banana". Answer `n` (nothing is saved), then `/logout` and `3` | `python main.py` |
| 6 | Start the web app in a third terminal and open http://localhost:8501 | `python -m streamlit run app.py` |
| 7 | Open two terminals for the demo: **A** (the application, `python main.py`) and **B** (the three layers). Open the folder `docs/demo_backup/` in a file explorer | |
| 8 | Optional, only for the model line of `/ask`: `pip install -r requirements-ml.txt` and a saved TabPFN key (see `docs/tabpfn_notes.md`). Without it that line says "not available" | |

**The two demo accounts** (created by step 4, password for both: `demo-pass-123`):

* `demo`: goal lose weight, 51 years, 87.9 kg, target 85.2 kg, 180 days of meals, weight, exercise and heart rate.
* `demo_new`: an empty account (no profile, no data), for the "new user" part.

**After every run of the demo (or of a rehearsal):** `python -m synthetic.demo --reset`. The meal that is logged live must not be there the next time.
A rehearsal without any AI and without typing: `python -m tests.demo_rehearsal` (about 20 seconds).

## 2. Time table (9 minutes 10 seconds, 50 seconds of margin)

| Step | What | Time |
|---|---|---|
| 1 | Introduction | 0:30 |
| 2 | Terminal: log in as `demo` | 0:30 |
| 3 | Terminal: `/ask` (what-if question) | 0:50 |
| 4 | Terminal: `/recommend` | 0:40 |
| 5 | Terminal: a meal with exercise | 1:00 |
| 6 | The three layers with the real example | 1:00 |
| 7 | Terminal: `/heartrate` | 0:40 |
| 8 | Web app: log in and Overview | 0:40 |
| 9 | Web app: Goal page | 1:10 |
| 10 | Web app: Heart Rate and Coach pages | 1:10 |
| 11 | The new user | 0:40 |
| 12 | Closing | 0:20 |

The commands themselves take less than a second each (the AI takes 1 to 3 seconds); the time is the talking.

## 3. The demo

### Step 1 - Introduction (0:30)

**Say:** "NutriFit AI turns a sentence into data. The AI only understands the sentence; the database calculates; the dashboard only reads. Three layers:
staging, integration, presentation. I will show one real meal go through all three, then the same data in the web app, then a brand new user."

**Backup:** `diagrams/UML_Sequence_Diagram.drawio.png` (the flow of one meal). Nothing to type.

### Step 2 - Terminal: log in as demo (0:30)

**Terminal A:** `python main.py`, then type `2`, `demo` and the password `demo-pass-123`.

**Expected output:**

```text
AI-Powered Nutrition and Fitness Management System

[1] Register  [2] Log in  [3] Quit: 2
Username: demo
Password:
Welcome, demo. Type /help for commands.
```

**Say:** "This is a user with 180 days of history: meals, weight, exercise and heart rate. The goal is to lose weight, from 87.9 kg to 85.2 kg."

**Backup:** if the database does not answer ("Could not connect to the database"): `docker compose up -d`, wait 10 seconds, start again. If the login fails:
`python -m synthetic.demo --reset` and try again. If neither works: open `docs/demo_backup/overview.png` and go on with the Backups of the next steps.

### Step 3 - Terminal: /ask (0:50)

**Type:**

```text
/ask If I eat 1800 kcal a day and do 30 extra minutes of exercise a day, when will I reach my target weight?
```

**Expected output** (the last line says "not available" when TabPFN is not installed; with TabPFN it gives a number of weeks):

```text
Assumptions: weight 87.9 kg, target 85.2 kg, eating 1800 kcal a day (from your question), 30 extra minutes of exercise a day (about 220 kcal, moderate effort).
Estimate (formula): About 2 weeks to reach your target weight if you keep this intake. (general estimate, not medical advice)
Estimate (model): not available (TabPFN is not installed (it is optional, see the README)).
```

**Say:** "The AI did only one thing: it turned my sentence into two numbers, 1800 and 30. Everything else is calculated by the application, with the plain
formula and, when it is installed, a machine-learning model. Both are estimates, not medical advice."

**Backup:** if the AI does not answer, show `docs/demo_backup/ask.txt`, or open the web app, page **Goal**, and use the form "What if...?" with 1800 calories and 30
extra minutes: it calls the same functions and needs no AI. Say: "The same calculation, without the AI."

### Step 4 - Terminal: /recommend (0:40)

**Type:** `/recommend`

**Expected output** (the AI chooses the names, so they will differ; they always come from our lists and the last line is always there):

```text
Suggestions for the last 14 days (the food list was chosen for: fibre):
Foods to consider:
  - Raspberries, raw: helps with the part of the diet that is low
  - Blackberries, raw: helps with the part of the diet that is low
Exercises to consider:
  - Bicycling, general (about 90 min per week): easy to repeat every week
(general suggestions, not medical advice)
```

**Say:** "The AI receives only a summary of the last 14 days, no name and no single meal. It can only pick names from our lists; anything else is thrown away."

**Backup:** show `docs/demo_backup/recommend.txt` and say: "This is a recorded answer."

### Step 5 - Terminal: a meal with exercise (1:00)

**Type** (one sentence, then `y`):

```text
I ate 150g of chicken breast and 100g of broccoli and then went jogging for 30 minutes
```

**If the program asks you to choose** (it never guesses): for an exercise list type `1` (Jogging, general, self-selected pace); for a food list type the number of
"Chicken, broiler or fryers, breast, skinless, boneless, meat only, raw". At "Save this? [y/n]:" type `y`.

**Expected output:**

```text
"jogging" matches several exercises:
  1. Jogging, general, self-selected pace
  2. Jogging, 2.6 to 3.7 mph
  3. Jogging, in place
I understood:
  Meal
    Chicken, broiler or fryers, breast, skinless, bone 150 g
    Broccoli, raw                                      100 g
  Exercise
    Jogging, general, self-selected pace               30 min
Meal saved. Calculated by the database:
  Chicken, broiler or fryers, breast, skinless, bone 180.00 kcal | P 33.75 g | C 0.00 g | F 3.93 g
  Broccoli, raw                                      34.00 kcal | P 2.82 g | C 6.64 g | F 0.37 g
Total: 214.00 kcal
Exercise saved. Calculated by the database:
  Jogging, general, self-selected pace               30 min | MET 7.50 | weight used 87.9 kg
Calories burned (estimate): 329.63 kcal
Dashboard updated (Last 7 days): /tmp/t44/output/dashboard_demo.png
```

**Say:** "One sentence, a meal and an exercise. I confirm once. The calories of the meal and the calories burned are not calculated by the AI: a trigger and a stored
procedure in PostgreSQL did it, with the weight of the user. Chicken 150 g is 180 kcal, broccoli 34 kcal, jogging 30 minutes at 87.9 kg is 329.63 kcal."

**Backup:** if the AI is down or answers something strange, use the **same code without the AI**: in terminal B type `python -m synthetic.demo --offline-entry`. It
shows the same preview and the same results (see `docs/demo_backup/meal.txt`). If you used it, go on to step 6 as usual.

### Step 6 - The three layers with the real example (1:00)

**Terminal B:** `python -m synthetic.demo --layers`

**Expected output** (the ids and the time are different; the numbers are the same):

```text
LAYER 1 - staging_records (what the AI step approved, one row per saved meal)
  id 238164 | MEAL | status PROCESSED | saved 2026-12-15 16:36 (Berlin time)
  raw_text: I ate 150g of chicken breast and 100g of broccoli and then went jogging for 30 minutes
  payload:  [{"food_id": 41, "quantity_g": 150.0}, {"food_id": 22, "quantity_g": 100.0}]

LAYER 2 - integration_meals (rows made by the trigger and the stored procedure from that staging row)
  Chicken, broiler or fryers, breast  150.00 g |   180.00 kcal | P 33.75 g | C 0.00 g | F 3.93 g
  Broccoli, raw                       100.00 g |    34.00 kcal | P 2.82 g | C 6.64 g | F 0.37 g
  total of the meal: 214.00 kcal

LAYER 3 - presentation_daily_balance (a read-only view, what the dashboard and the web page read)
  2026-12-15 | calories in 214.00 | calories out 329.63 | net -115.63 | exercise 30.00 min
```

**Say:** "Layer one, staging: what the AI step approved, as it was saved, with the original sentence. Layer two, integration: the rows the procedure made from it, with the
calories already calculated. Layer three, presentation: a read-only view, the same day with calories in, calories out, net and minutes of exercise. The dashboard and the
web app read only this layer."

**Backup:** show `docs/demo_backup/layers.txt`. If the command says "The demo user has not logged a meal yet", step 5 was not saved: use the backup of step 5 first.

### Step 7 - Terminal: /heartrate (0:40)

**Terminal A, type:** `/heartrate`

**Expected output** (the table has the last 7 days; the new jogging session has no readings because no watch was connected):

```text
Heart rate, last 7 days (Wed 09 Dec to Tue 15 Dec):
  Day            Average  Resting  Highest  Readings
  Wed 09 Dec        100.8     62.9      119       111
  Thu 10 Dec         60.6     60.6       66        23
  Fri 11 Dec        102.4     62.8      132        67
  Sat 12 Dec         92.8     60.5      113        78
  Sun 13 Dec        105.3     61.5      127       103
  Mon 14 Dec         59.5     59.5       68        24
  Tue 15 Dec         54.0     54.0       54         1
Exercise sessions: 5
  Wed 09 Dec 13:40  Bicycling, leisure, under 10 mph (90 min): average 110, highest 119 bpm
  Fri 11 Dec 19:16  Resistance training, power lifting or bodybuilding, vigorous effort (45 min): average 123, highest 132 bpm
  Sat 12 Dec 08:16  Bicycling, leisure, under 10 mph (55 min): average 106, highest 113 bpm
  Sun 13 Dec 09:13  Resistance training, power lifting or bodybuilding, vigorous effort (80 min): average 118, highest 127 bpm
  Tue 15 Dec 16:36  Jogging, general, self-selected pace (30 min): no heart-rate readings
Time in heart-rate zones during these sessions (maximum 169 bpm = 220 - age). Zones are percentages of 220 - age, a rough approximation:
  Below zone 1 (under 50%)            6.0 min
  Zone 1 very light (50-60%)         12.0 min
  Zone 2 light (60-70%)             157.0 min
  Zone 3 moderate (70-80%)           95.0 min
  Zone 4 hard (80-90%)                0.0 min
  Zone 5 maximum (90% and more)       0.0 min
Chart: /tmp/t44/output/heartrate_demo.png
(general estimate, not medical advice)
```

**Say:** "Heart rate is a time series: about 7 million readings in a TimescaleDB hypertable. The summary is a daily average, resting and highest bpm, the sessions and the
time in zones. The zones are a rough approximation, 220 minus the age."

Then type `/logout` and `3`.

**Backup:** show `docs/demo_backup/heartrate.txt`, or the page Heart Rate of the web app (step 10).

### Step 8 - Web app: log in and Overview (0:40)

**Browser:** http://localhost:8501. Log in with `demo` and `demo-pass-123`. Open **Overview**.

**Say:** "The web app uses the same code and the same database. The Overview has the same numbers as the terminal command /dashboard: the same function calculates both.
Choose **Today**: the meal we just logged is there, 214 kcal in and 329.63 kcal burned."

**Backup:** `docs/demo_backup/overview.png`. If the page does not open: `python -m streamlit run app.py` in the third terminal.

### Step 9 - Web app: Goal page (1:10)

**Browser:** open **Goal**. Point at the chart: the weight history, the target weight (solid orange line) and the two dashed forecasts. In "What if...?" type **1800** calories
and **30** extra minutes and press **Calculate**.

**Expected:** a second dashed line (blue) that reaches the target after about 2 weeks, and the text "Assumptions: weight 87.9 kg, target 85.2 kg, eating 1800 kcal a day (from the form),
30 extra minutes of exercise a day ... About 2 weeks to reach your target weight ...".

**Say:** "The orange dashed line is the forecast if the user keeps eating as in the last 14 days. The blue dashed line is the what-if from the form. No AI here. The box
Ask below does the same as the terminal command /ask: the AI only turns the question into numbers."

**Backup:** `docs/demo_backup/goal.png`.

### Step 10 - Web app: Heart Rate and Coach pages (1:10)

**Browser:** open **Heart Rate** (the three numbers, the chart, the daily table, the sessions, the zones). Then open **Coach**.

**Expected on Coach:** "How you compare with similar users" with three sentences and three bars (calories, exercise, weight change), for example "You exercise more than 97% of
similar users". The button **Get suggestions** is the terminal command /recommend.

**Say:** "The comparison uses a window function, PERCENT_RANK, over the users with the same goal and age group, and it is shown only when at least 30 similar users exist."

**Backup:** `docs/demo_backup/heart_rate.png` and `docs/demo_backup/coach.png`.

### Step 11 - The new user (0:40)

**Browser:** press **Logout**, log in with `demo_new` and `demo-pass-123`, open **Goal**, then **Heart Rate** and **Coach**.

**Expected:** only friendly messages, never an error: "No weight history yet...", "Your profile has no target weight...", "You have no heart-rate data in the last 7 days...",
"To find similar users I need your goal and your age...".

**Say:** "A user with no data sees what to do next, not an error."

**Backup:** `docs/demo_backup/new_user_goal.png`.

### Step 12 - Closing (0:20)

**Say:** "A sentence becomes validated data in three layers, calculated by the database, read by a dashboard, a terminal and a web app. The AI never calculates. Thank you."

**Backup:** none needed. Afterwards run `python -m synthetic.demo --reset`.

## 4. If something fails: quick table

| What happens | Do this |
|---|---|
| "Could not connect to the database" | `docker compose up -d`, wait 10 seconds. Use `127.0.0.1` and not `localhost` in `DATABASE_URL` (on Windows `localhost` can take two minutes). |
| The AI does not answer (any step) | Use the Backup of that step. Say: "The AI service is not answering; this is a recorded answer." |
| Wrong or missing numbers after a mistake | `python -m synthetic.demo --reset` and start again from step 2. |
| The web app shows an error box | Read the log in the third terminal; use the screenshot of the page and go on. |
| The model line of `/ask` says "not available" | Normal without TabPFN. Say: "The model is optional; the formula answers."|
