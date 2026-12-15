# TimescaleDB notes: heart-rate analytics (T40)

## What is stored and how it is used

`integration_heart_rate_readings(user_id, ts, bpm, context)` is the only time series of the project. When the TimescaleDB extension is available, `setup()` turns it into a **hypertable** partitioned by `ts` (T30); without the extension it stays a plain table and everything still works.

`analytics/heart_rate.py` (plain functions) reads it:

| What | How |
|---|---|
| Average, resting average and highest BPM per day | `time_bucket(INTERVAL '1 day', ts, 'Europe/Berlin')` when the extension is installed, `(ts AT TIME ZONE 'Europe/Berlin')::date` otherwise (a test checks that both give the same days, also around midnight in summer and winter time) |
| Resting average | average of the readings whose `context` is `rest` (readings outside exercise sessions) |
| Average and highest BPM per exercise session | the readings from the start of the session until `start + duration` |
| Time per heart-rate zone | zones are percentages of **220 - age**, a rough approximation (the real maximum differs a lot between people). Each reading counts until the next one of the same session, at most 5 minutes |

The view `presentation_heart_rate_daily(user_id, day, avg_bpm, resting_bpm, max_bpm)` (in `database/schema.sql`, plain SQL) gives the daily numbers to the dashboard and to Streamlit. An existing database gets it the next time `setup()` runs.

The `/heartrate` command prints the 7-day summary and writes `output/heartrate_<user>.png`. For Streamlit use `st.pyplot(heart_rate.heart_rate_figure(report))`.

All of it is a general estimate, not medical advice. The data in the demo is synthetic.

## EXPLAIN ANALYZE: hypertable against a plain table

Same daily-average query (`time_bucket`, `AVG(bpm)`, `MAX(bpm)`, `GROUP BY` day) on the hypertable and on a plain copy of the same rows (`CREATE TABLE ... AS SELECT *`, then `CREATE INDEX (user_id, ts DESC)` and `ANALYZE`). The plain copy has no index on `ts` alone; the hypertable has the index on `ts` that TimescaleDB creates for every chunk, which is part of what the extension gives.

Environment of these numbers: the big demo set of T34 (1000 users x 180 days), **7,329,292 rows**, hypertable of 27 chunks (761 MB), plain copy 610 MB, PostgreSQL 16.16 and TimescaleDB 2.32.3 on a Linux machine with 2 CPU cores. Best of 3 runs, warm cache (`Execution Time` of EXPLAIN ANALYZE, in milliseconds). The numbers depend on the machine; run the same comparison on yours with `python -m analytics.heart_rate explain`.

| Query | Hypertable | Plain table |
|---|---|---|
| one user, last 7 days | 0.5 ms | 0.5 ms |
| one user, whole history (180 days) | 10.1 ms | 9.7 ms |
| all users, last 7 days | 212.9 ms | 586.8 ms |

How to read it:

* For **one user** both tables are about equally fast: the index on `(user_id, ts)` finds the rows directly, so partitioning does not help.
* For **all users in a short period** the hypertable is about 2.8 times faster. The plan reads only the 2 chunks that contain the last 7 days (bitmap scans on the index of each chunk, about 0.3 million rows) while the plain table scans all 7.3 million rows sequentially (7,010,571 rows removed by the filter) and sorts the result on disk.
* So the benefit of the hypertable here is **chunk exclusion for queries over a time range**, not faster per-user lookups. With more data (a real year of readings) the gap grows with the number of chunks that can be skipped.
