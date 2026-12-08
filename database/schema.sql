-- AI-Powered Nutrition and Fitness Management System
-- Run with: python setup_db.py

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
    goal           VARCHAR(20)  CHECK (goal IN ('lose_weight','gain_muscle','maintain')),
    sex            VARCHAR(10)  CHECK (sex IN ('male','female'))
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

CREATE TABLE IF NOT EXISTS exercise_items (
    exercise_id   INTEGER PRIMARY KEY,
    exercise_name TEXT         NOT NULL,
    met_value     NUMERIC(5,2) NOT NULL CHECK (met_value > 0),
    source        VARCHAR(100)
);

-- Staging
CREATE TABLE IF NOT EXISTS staging (
    id            BIGSERIAL PRIMARY KEY,
    user_id       INTEGER     NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    record_type   VARCHAR(20) NOT NULL CHECK (record_type IN ('MEAL', 'EXERCISE')),
    raw_text      TEXT,
    payload       JSONB       NOT NULL,
    status        VARCHAR(20) NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','PROCESSED','FAILED')),
    error_message TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    processed_at  TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_staging_user_status ON staging (user_id, status);

CREATE TABLE IF NOT EXISTS integration_meals (
    id            BIGSERIAL PRIMARY KEY,
    user_id       INTEGER     NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    record_type   VARCHAR(20) NOT NULL DEFAULT 'MEAL' CHECK (record_type IN ('MEAL')),
    raw_text      TEXT,
    payload       JSONB       NOT NULL,
    status        VARCHAR(20) NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','PROCESSED','FAILED')),
    error_message TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    processed_at  TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_integration_meals_user_status ON integration_meals (user_id, status);

CREATE TABLE IF NOT EXISTS integration_exercise (
    id            BIGSERIAL PRIMARY KEY,
    user_id       INTEGER     NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    record_type   VARCHAR(20) NOT NULL DEFAULT 'EXERCISE' CHECK (record_type IN ('EXERCISE')),
    raw_text      TEXT,
    payload       JSONB       NOT NULL,
    status        VARCHAR(20) NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','PROCESSED','FAILED')),
    error_message TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    processed_at  TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_integration_exercise_user_status ON integration_exercise (user_id, status);






