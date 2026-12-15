-- AI-Powered Nutrition and Fitness Management System - meals and exercise
-- Three layers. The layer is the table name prefix:
--   staging_*       raw approved payloads (AI output + user text), not trusted yet
--   integration_*   validated rows with calculated values (filled by the procedure + trigger),
--                   including the reference data (food and exercise tables)
--   presentation_*  read-only views used by the dashboard and Streamlit
-- users and user_profiles are application tables (accounts), outside the three ETL layers.
-- Older databases must be recreated (DROP the old tables, then run python -m database.db again).
-- Run with: python -m database.db   (creates everything and loads integration_food_items and integration_exercise_items from the CSVs)

CREATE TABLE IF NOT EXISTS users (
    user_id       SERIAL PRIMARY KEY,
    username      VARCHAR(50)  NOT NULL UNIQUE,
    password_hash TEXT         NOT NULL,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT now(),
    is_synthetic  BOOLEAN      NOT NULL DEFAULT FALSE      -- TRUE for generated demo users
);

CREATE TABLE IF NOT EXISTS user_profiles (
    user_id        INTEGER PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
    age            INTEGER      CHECK (age BETWEEN 10 AND 120),
    height_cm      NUMERIC(5,1) CHECK (height_cm BETWEEN 80 AND 250),
    weight_kg      NUMERIC(5,1) CHECK (weight_kg BETWEEN 20 AND 400),
    activity_level VARCHAR(20)  CHECK (activity_level IN ('sedentary','light','moderate','active','very_active')),
    goal           VARCHAR(20)  CHECK (goal IN ('lose_weight','gain_muscle','maintain')),
    sex            VARCHAR(10)  CHECK (sex IN ('male','female')),
    target_weight_kg NUMERIC(5,2) CHECK (target_weight_kg BETWEEN 30 AND 300)
);

CREATE TABLE IF NOT EXISTS integration_food_items (
    food_id         INTEGER PRIMARY KEY,
    food_name       TEXT         NOT NULL,
    serving_size_g  NUMERIC(8,2) NOT NULL CHECK (serving_size_g > 0),
    calories_kcal   NUMERIC(8,2) NOT NULL,
    protein_g       NUMERIC(8,2) NOT NULL,
    carbohydrates_g NUMERIC(8,2) NOT NULL,
    fat_g           NUMERIC(8,2) NOT NULL,
    fibre_g         NUMERIC(8,2) NOT NULL,
    source          TEXT
);

-- Exercise reference data (MET values from the 2024 Adult Compendium), loaded from fitness/exercise_met.csv.
CREATE TABLE IF NOT EXISTS integration_exercise_items (
    exercise_id   INTEGER PRIMARY KEY,
    exercise_name TEXT         NOT NULL,
    met_value     NUMERIC(5,2) NOT NULL CHECK (met_value > 0),
    source        VARCHAR(100)
);

-- Payloads approved by the user, waiting to be processed (or already processed).
CREATE TABLE IF NOT EXISTS staging_records (
    id            BIGSERIAL PRIMARY KEY,
    user_id       INTEGER     NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    record_type   VARCHAR(20) NOT NULL DEFAULT 'MEAL' CHECK (record_type IN ('MEAL','EXERCISE')),
    raw_text      TEXT,
    payload       JSONB       NOT NULL,
    status        VARCHAR(20) NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','PROCESSED','FAILED')),
    error_message TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    processed_at  TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_staging_records_user_status ON staging_records (user_id, status);

-- One row per food eaten. Main source of the dashboard.
CREATE TABLE IF NOT EXISTS integration_meals (
    entry_id        BIGSERIAL PRIMARY KEY,
    user_id         INTEGER      NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    staging_id      BIGINT       NOT NULL REFERENCES staging_records(id),
    food_id         INTEGER      NOT NULL REFERENCES integration_food_items(food_id),
    quantity_g      NUMERIC(8,2) NOT NULL CHECK (quantity_g > 0),
    calories_kcal   NUMERIC(8,2) NOT NULL,
    protein_g       NUMERIC(8,2) NOT NULL,
    carbohydrates_g NUMERIC(8,2) NOT NULL,
    fat_g           NUMERIC(8,2) NOT NULL,
    fibre_g         NUMERIC(8,2) NOT NULL,
    consumed_at     TIMESTAMPTZ  NOT NULL DEFAULT now(),
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_integration_meals_user_date ON integration_meals (user_id, consumed_at);
-- Without an index on the foreign key, deleting staging rows scans the whole meals table once per row (T31).
CREATE INDEX IF NOT EXISTS idx_integration_meals_staging ON integration_meals (staging_id);

-- One row per exercise done. Filled by process_staging_record for EXERCISE rows:
-- calories_burned_kcal = ROUND(MET * weight_kg * duration_min / 60, 2). The weight used is stored,
-- so an old row does not change when the user updates the profile weight later.
CREATE TABLE IF NOT EXISTS integration_exercises (
    entry_id         BIGSERIAL PRIMARY KEY,
    user_id          INTEGER      NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    staging_id       BIGINT       NOT NULL REFERENCES staging_records(id),
    exercise_id      INTEGER      NOT NULL REFERENCES integration_exercise_items(exercise_id),
    duration_min        NUMERIC(7,2) NOT NULL CHECK (duration_min > 0),
    weight_kg_used      NUMERIC(5,1) NOT NULL CHECK (weight_kg_used > 0),
    calories_burned_kcal NUMERIC(9,2) NOT NULL,
    performed_at     TIMESTAMPTZ  NOT NULL DEFAULT now(),
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_integration_exercises_user_date ON integration_exercises (user_id, performed_at);
CREATE INDEX IF NOT EXISTS idx_integration_exercises_staging ON integration_exercises (staging_id);

-- Procedure: reads the payload of one PENDING staging row and calculates the values.
--   MEAL:     [{"food_id": 17, "quantity_g": 100}, ...]
--             one integration_meals row per item, nutrients from integration_food_items.
--   EXERCISE: [{"exercise_id": 3, "duration_min": 30}, ...]
--             one integration_exercises row per item, calories = ROUND(MET * weight_kg * duration_min / 60, 2)
--             with the weight from user_profiles (the weight used is stored in the row).
-- It never commits or rolls back by itself. If anything is wrong, the entries of this row
-- are undone (the BEGIN ... EXCEPTION block is a sub-transaction) and the row becomes FAILED.
CREATE OR REPLACE PROCEDURE process_staging_record(p_staging_id BIGINT)
LANGUAGE plpgsql
AS $$
DECLARE
    v_row      staging_records%ROWTYPE;
    v_expected INTEGER;
    v_inserted INTEGER;
    v_weight   NUMERIC;
BEGIN
    SELECT * INTO v_row FROM staging_records WHERE id = p_staging_id AND status = 'PENDING' FOR UPDATE;
    IF NOT FOUND THEN
        RETURN;                                   -- nothing to do (already processed or unknown id)
    END IF;

    BEGIN
        IF v_row.record_type = 'MEAL' THEN
            IF jsonb_typeof(v_row.payload) <> 'array' OR jsonb_array_length(v_row.payload) = 0 THEN
                RAISE EXCEPTION 'Payload must be a non-empty list of foods.';
            END IF;
            v_expected := jsonb_array_length(v_row.payload);

            INSERT INTO integration_meals (user_id, staging_id, food_id, quantity_g,
                                      calories_kcal, protein_g, carbohydrates_g, fat_g, fibre_g, consumed_at)
            SELECT v_row.user_id, v_row.id, f.food_id, i.quantity_g,
                   ROUND(f.calories_kcal   * i.quantity_g / f.serving_size_g, 2),
                   ROUND(f.protein_g       * i.quantity_g / f.serving_size_g, 2),
                   ROUND(f.carbohydrates_g * i.quantity_g / f.serving_size_g, 2),
                   ROUND(f.fat_g           * i.quantity_g / f.serving_size_g, 2),
                   ROUND(f.fibre_g         * i.quantity_g / f.serving_size_g, 2),
                   v_row.created_at
            FROM (SELECT (e.elem ->> 'food_id')::INTEGER AS food_id,
                         (e.elem ->> 'quantity_g')::NUMERIC AS quantity_g,
                         e.ord
                  FROM jsonb_array_elements(v_row.payload) WITH ORDINALITY AS e(elem, ord)) AS i
            JOIN integration_food_items f ON f.food_id = i.food_id
            WHERE i.quantity_g > 0
            ORDER BY i.ord;
            GET DIAGNOSTICS v_inserted = ROW_COUNT;

            IF v_inserted <> v_expected THEN
                RAISE EXCEPTION 'Invalid payload: unknown food_id or quantity not positive.';
            END IF;
        ELSIF v_row.record_type = 'EXERCISE' THEN
            IF jsonb_typeof(v_row.payload) <> 'array' OR jsonb_array_length(v_row.payload) = 0 THEN
                RAISE EXCEPTION 'Payload must be a non-empty list of exercises.';
            END IF;
            v_expected := jsonb_array_length(v_row.payload);

            SELECT weight_kg INTO v_weight FROM user_profiles WHERE user_id = v_row.user_id;
            IF v_weight IS NULL THEN
                RAISE EXCEPTION 'The user has no weight in the profile.';
            END IF;

            INSERT INTO integration_exercises (user_id, staging_id, exercise_id, duration_min,
                                               weight_kg_used, calories_burned_kcal, performed_at)
            SELECT v_row.user_id, v_row.id, x.exercise_id, i.duration_min, v_weight,
                   ROUND(x.met_value * v_weight * i.duration_min / 60, 2),
                   v_row.created_at
            FROM (SELECT (e.elem ->> 'exercise_id')::INTEGER AS exercise_id,
                         (e.elem ->> 'duration_min')::NUMERIC AS duration_min,
                         e.ord
                  FROM jsonb_array_elements(v_row.payload) WITH ORDINALITY AS e(elem, ord)) AS i
            JOIN integration_exercise_items x ON x.exercise_id = i.exercise_id
            WHERE i.duration_min > 0
            ORDER BY i.ord;
            GET DIAGNOSTICS v_inserted = ROW_COUNT;

            IF v_inserted <> v_expected THEN
                RAISE EXCEPTION 'Invalid payload: unknown exercise_id or duration not positive.';
            END IF;
        END IF;

        UPDATE staging_records SET status = 'PROCESSED', error_message = NULL, processed_at = now()
        WHERE id = v_row.id;
    EXCEPTION WHEN OTHERS THEN
        -- entries of this row were rolled back automatically; keep a safe message only
        UPDATE staging_records SET status = 'FAILED', processed_at = now(),
               error_message = CASE v_row.record_type
                   WHEN 'EXERCISE' THEN 'Invalid exercise payload. Check exercise IDs, positive minutes and the weight in your profile.'
                   ELSE 'Invalid meal payload. Check food IDs and positive quantities.' END
        WHERE id = v_row.id;
    END;
END;
$$;

-- Trigger: every new staging row (MEAL or EXERCISE) is processed right after the insert.
CREATE OR REPLACE FUNCTION trg_process_staging() RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    CALL process_staging_record(NEW.id);
    RETURN NULL;                                  -- AFTER trigger: return value is ignored
END;
$$;

DROP TRIGGER IF EXISTS staging_records_after_insert ON staging_records;
CREATE TRIGGER staging_records_after_insert
    AFTER INSERT ON staging_records
    FOR EACH ROW WHEN (NEW.status = 'PENDING')
    EXECUTE FUNCTION trg_process_staging();

-- ===================== PRESENTATION layer (read-only views) =====================
-- Days are calendar days in Europe/Berlin, like analytics/dashboard.py, the web page and the other analytics (T42; before they were UTC days).
-- Run python -m database.db again to update an existing database (CREATE OR REPLACE VIEW).
CREATE OR REPLACE VIEW presentation_daily_nutrition AS
SELECT user_id,
       (consumed_at AT TIME ZONE 'Europe/Berlin')::date AS day,
       SUM(calories_kcal)   AS calories_kcal,
       SUM(protein_g)       AS protein_g,
       SUM(carbohydrates_g) AS carbohydrates_g,
       SUM(fat_g)           AS fat_g,
       SUM(fibre_g)         AS fibre_g
FROM integration_meals
GROUP BY user_id, (consumed_at AT TIME ZONE 'Europe/Berlin')::date;

CREATE OR REPLACE VIEW presentation_daily_exercise AS
SELECT user_id,
       (performed_at AT TIME ZONE 'Europe/Berlin')::date AS day,
       SUM(duration_min)           AS duration_min,
       SUM(calories_burned_kcal)   AS calories_burned_kcal
FROM integration_exercises
GROUP BY user_id, (performed_at AT TIME ZONE 'Europe/Berlin')::date;

CREATE OR REPLACE VIEW presentation_daily_balance AS
SELECT COALESCE(n.user_id, x.user_id) AS user_id,
       COALESCE(n.day, x.day)         AS day,
       COALESCE(n.calories_kcal, 0)   AS calories_in,
       COALESCE(x.calories_burned_kcal, 0) AS calories_out,
       COALESCE(n.calories_kcal, 0) - COALESCE(x.calories_burned_kcal, 0) AS net_calories,
       COALESCE(x.duration_min, 0)    AS exercise_min
FROM presentation_daily_nutrition n
FULL JOIN presentation_daily_exercise x ON x.user_id = n.user_id AND x.day = n.day;

-- Upgrade for databases created before these columns existed (safe to run again).
ALTER TABLE user_profiles ADD COLUMN IF NOT EXISTS sex VARCHAR(10) CHECK (sex IN ('male','female'));
ALTER TABLE user_profiles ADD COLUMN IF NOT EXISTS target_weight_kg NUMERIC(5,2) CHECK (target_weight_kg BETWEEN 30 AND 300);
ALTER TABLE users ADD COLUMN IF NOT EXISTS is_synthetic BOOLEAN NOT NULL DEFAULT FALSE;

-- Weight and heart rate are plain numbers checked by CHECK constraints (no AI step and no
-- staging payload), so they are written straight to the integration layer.
CREATE TABLE IF NOT EXISTS integration_weight_log (
    user_id   INTEGER      NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    logged_on DATE         NOT NULL,
    weight_kg NUMERIC(5,2) NOT NULL CHECK (weight_kg > 0),
    PRIMARY KEY (user_id, logged_on)
);
CREATE INDEX IF NOT EXISTS idx_weight_log_user_day ON integration_weight_log (user_id, logged_on);

-- A plain table here; setup() in database/db.py turns it into a TimescaleDB hypertable when the extension is
-- available (T30). Without the extension it simply stays a plain table.
CREATE TABLE IF NOT EXISTS integration_heart_rate_readings (
    user_id INTEGER     NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    ts      TIMESTAMPTZ NOT NULL,
    bpm     SMALLINT    NOT NULL CHECK (bpm BETWEEN 30 AND 230),
    context TEXT
);
CREATE INDEX IF NOT EXISTS idx_heart_rate_user_ts ON integration_heart_rate_readings (user_id, ts DESC);

-- Heart rate per day (T40). Days are calendar days in Europe/Berlin (the same days as time_bucket('1 day', ts, 'Europe/Berlin'),
-- which analytics/heart_rate.py uses when TimescaleDB is installed). resting_bpm = average of the readings with context 'rest',
-- NULL on a day without such readings. The view is plain SQL, so it also works without the TimescaleDB extension.
CREATE OR REPLACE VIEW presentation_heart_rate_daily AS
SELECT user_id,
       (ts AT TIME ZONE 'Europe/Berlin')::date AS day,
       ROUND(AVG(bpm), 1) AS avg_bpm,
       ROUND(AVG(bpm) FILTER (WHERE context = 'rest'), 1) AS resting_bpm,
       MAX(bpm) AS max_bpm
FROM integration_heart_rate_readings
GROUP BY user_id, (ts AT TIME ZONE 'Europe/Berlin')::date;

CREATE OR REPLACE VIEW presentation_weight_progress AS
SELECT w.user_id,
       w.logged_on        AS day,
       w.weight_kg,
       p.target_weight_kg
FROM integration_weight_log w
LEFT JOIN user_profiles p ON p.user_id = w.user_id;
