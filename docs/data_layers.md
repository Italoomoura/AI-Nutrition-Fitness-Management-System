# Data layers and table names

The layer is part of the table name.

| Layer | Prefix | What it holds |
|---|---|---|
| Staging | `staging_*` | Raw approved payloads from the AI step (`staging_records`). |
| Integration | `integration_*` | Validated rows with calculated values, and the reference tables (`integration_meals`, `integration_exercises`, `integration_food_items`, `integration_exercise_items`, `integration_weight_log`, `integration_heart_rate_readings`). |
| Presentation | `presentation_*` | Read-only views for the dashboard and Streamlit (`presentation_daily_nutrition`, `presentation_daily_exercise`, `presentation_daily_balance`, `presentation_weight_progress`, `presentation_heart_rate_daily`). |

`users` and `user_profiles` are application tables (accounts and profile) and stay outside the three layers.

**Weight and heart-rate data skip the staging layer:** they are plain numbers checked by `CHECK` constraints, with no AI step to approve, so they are written straight to `integration_weight_log` and `integration_heart_rate_readings`. When the TimescaleDB extension is available, `integration_heart_rate_readings` is a hypertable partitioned by `ts` (see the README); without it, it stays a plain table.

Days in the presentation views are calendar days in `Europe/Berlin` (T42), the same days as the PNG dashboard, the web page and the other analytics (before, `presentation_daily_*` used UTC days).
`presentation_daily_balance` also has `exercise_min` (minutes of exercise of the day). The web page (`app.py`) reads its daily balance chart from this view (`db.get_daily_balance`).
Run `python -m database.db` again to update the views of an existing database.
