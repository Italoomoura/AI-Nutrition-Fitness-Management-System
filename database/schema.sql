-- AI-Powered Nutrition and Fitness Management System - phase 1 (meals)
-- Run with: python setup_db.py   (creates everything and loads food_items from the CSV)

CREATE TABLE IF NOT EXISTS users (
    user_id       SERIAL PRIMARY KEY,
    username      VARCHAR(50)  NOT NULL UNIQUE,
    password_hash TEXT         NOT NULL,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS user_profiles (
    user_id        INTEGER PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
    age            INTEGER      CHECK (age BETWEEN 10 AND 120),
    height_cm      NUMERIC(5,1) CHECK (height_cm BETWEEN 80 AND 250),
    weight_kg      NUMERIC(5,1) CHECK (weight_kg BETWEEN 20 AND 400),
    activity_level VARCHAR(20)  CHECK (activity_level IN ('sedentary','light','moderate','active','very_active')),
    goal           VARCHAR(20)  CHECK (goal IN ('lose_weight','gain_muscle','maintain'))
);

CREATE TABLE IF NOT EXISTS food_items (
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

-- Payloads approved by the user, waiting to be processed (or already processed).
CREATE TABLE IF NOT EXISTS etl_staging (
    id            BIGSERIAL PRIMARY KEY,
    user_id       INTEGER     NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    record_type   VARCHAR(20) NOT NULL DEFAULT 'MEAL' CHECK (record_type IN ('MEAL')),  -- 'EXERCISE' in phase 2
    raw_text      TEXT,
    payload       JSONB       NOT NULL,
    status        VARCHAR(20) NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','PROCESSED','FAILED')),
    error_message TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    processed_at  TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_staging_user_status ON etl_staging (user_id, status);

-- One row per food eaten. Main source of the dashboard.
CREATE TABLE IF NOT EXISTS meal_entries (
    entry_id        BIGSERIAL PRIMARY KEY,
    user_id         INTEGER      NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    staging_id      BIGINT       NOT NULL REFERENCES etl_staging(id),
    food_id         INTEGER      NOT NULL REFERENCES food_items(food_id),
    quantity_g      NUMERIC(8,2) NOT NULL CHECK (quantity_g > 0),
    calories_kcal   NUMERIC(8,2) NOT NULL,
    protein_g       NUMERIC(8,2) NOT NULL,
    carbohydrates_g NUMERIC(8,2) NOT NULL,
    fat_g           NUMERIC(8,2) NOT NULL,
    fibre_g         NUMERIC(8,2) NOT NULL,
    consumed_at     TIMESTAMPTZ  NOT NULL DEFAULT now(),
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_meal_entries_user_date ON meal_entries (user_id, consumed_at);

-- Procedure: reads the payload of one PENDING staging row, calculates the nutrients
-- from food_items and inserts one meal_entries row per item.
-- Payload format: [{"food_id": 17, "quantity_g": 100}, ...]
-- It never commits or rolls back by itself. If anything is wrong, the entries of this row
-- are undone (the BEGIN ... EXCEPTION block is a sub-transaction) and the row becomes FAILED.
CREATE OR REPLACE PROCEDURE process_staging_record(p_staging_id BIGINT)
LANGUAGE plpgsql
AS $$
DECLARE
    v_row      etl_staging%ROWTYPE;
    v_expected INTEGER;
    v_inserted INTEGER;
BEGIN
    SELECT * INTO v_row FROM etl_staging WHERE id = p_staging_id AND status = 'PENDING' FOR UPDATE;
    IF NOT FOUND THEN
        RETURN;                                   -- nothing to do (already processed or unknown id)
    END IF;

    BEGIN
        IF jsonb_typeof(v_row.payload) <> 'array' OR jsonb_array_length(v_row.payload) = 0 THEN
            RAISE EXCEPTION 'Payload must be a non-empty list of foods.';
        END IF;
        v_expected := jsonb_array_length(v_row.payload);

        INSERT INTO meal_entries (user_id, staging_id, food_id, quantity_g,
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
        JOIN food_items f ON f.food_id = i.food_id
        WHERE i.quantity_g > 0
        ORDER BY i.ord;
        GET DIAGNOSTICS v_inserted = ROW_COUNT;

        IF v_inserted <> v_expected THEN
            RAISE EXCEPTION 'Invalid payload: unknown food_id or quantity not positive.';
        END IF;

        UPDATE etl_staging SET status = 'PROCESSED', error_message = NULL, processed_at = now()
        WHERE id = v_row.id;
    EXCEPTION WHEN OTHERS THEN
        -- entries of this row were rolled back automatically; keep a safe message only
        UPDATE etl_staging SET status = 'FAILED', error_message = 'Invalid meal payload. Check food IDs and positive quantities.', processed_at = now()
        WHERE id = v_row.id;
    END;
END;
$$;

-- Trigger: every new staging row is processed right after the insert.
CREATE OR REPLACE FUNCTION trg_process_staging() RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    CALL process_staging_record(NEW.id);
    RETURN NULL;                                  -- AFTER trigger: return value is ignored
END;
$$;

DROP TRIGGER IF EXISTS etl_staging_after_insert ON etl_staging;
CREATE TRIGGER etl_staging_after_insert
    AFTER INSERT ON etl_staging
    FOR EACH ROW WHEN (NEW.status = 'PENDING')
    EXECUTE FUNCTION trg_process_staging();
