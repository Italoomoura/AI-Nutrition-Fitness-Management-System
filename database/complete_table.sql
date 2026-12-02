-- AI Nutrition & Fitness Management System
-- PostgreSQL Schema
-- Branch: feature/design-database-schema-and-entity-relationship-diagram

-- ============================================================
-- USERS
-- Note: Password is managed securely by Django authentication.
-- ============================================================
CREATE TABLE users (
    user_id          SERIAL PRIMARY KEY,
    username         VARCHAR(150) UNIQUE NOT NULL,
    email            VARCHAR(255) UNIQUE NOT NULL,
    password_hash    VARCHAR(255) NOT NULL,          -- Django manages this
    created_at       TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

-- ============================================================
-- USER PROFILES (1:1 with users)
-- ============================================================
CREATE TABLE user_profiles (
    profile_id           SERIAL PRIMARY KEY,
    user_id              INTEGER UNIQUE NOT NULL,
    age                  INTEGER CHECK (age > 0 AND age < 150),
    height_cm            NUMERIC(5,2) CHECK (height_cm > 0),
    current_weight_kg    NUMERIC(5,2) CHECK (current_weight_kg > 0),
    activity_level       VARCHAR(30) CHECK (activity_level IN (
                            'sedentary',
                            'lightly_active',
                            'moderately_active',
                            'very_active',
                            'extra_active'
                         )),
    fitness_goal         VARCHAR(50) CHECK (fitness_goal IN (
                            'lose_weight',
                            'maintain_weight',
                            'gain_muscle',
                            'improve_endurance',
                            'general_fitness'
                         )),
    updated_at           TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

-- ============================================================
-- FOOD ITEMS (reference nutritional data)
-- Values are stored per 100 grams for consistency.
-- ============================================================
CREATE TABLE food_items (
    food_id                  SERIAL PRIMARY KEY,
    food_name                VARCHAR(255) NOT NULL,
    calories_per_100g        NUMERIC(7,2) NOT NULL CHECK (calories_per_100g >= 0),
    protein_per_100g         NUMERIC(6,2) NOT NULL CHECK (protein_per_100g >= 0),
    carbohydrates_per_100g   NUMERIC(6,2) NOT NULL CHECK (carbohydrates_per_100g >= 0),
    fat_per_100g             NUMERIC(6,2) NOT NULL CHECK (fat_per_100g >= 0),
    nutritional_source       VARCHAR(255),
    created_at               TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

-- ============================================================
-- MEAL ENTRIES
-- Supports both linked food items and free-text entries.
-- Nutritional totals are stored denormalized for historical accuracy.
-- ============================================================
CREATE TABLE meal_entries (
    entry_id                 SERIAL PRIMARY KEY,
    user_id                  INTEGER NOT NULL,
    food_id                  INTEGER,                -- nullable (free-text meals)
    food_description         TEXT,
    quantity_g               NUMERIC(7,2) NOT NULL CHECK (quantity_g > 0),
    meal_datetime            TIMESTAMPTZ NOT NULL,
    total_calories           NUMERIC(7,2) NOT NULL CHECK (total_calories >= 0),
    total_protein            NUMERIC(6,2) NOT NULL CHECK (total_protein >= 0),
    total_carbohydrates      NUMERIC(6,2) NOT NULL CHECK (total_carbohydrates >= 0),
    total_fat                NUMERIC(6,2) NOT NULL CHECK (total_fat >= 0),
    created_at               TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
    FOREIGN KEY (food_id) REFERENCES food_items(food_id) ON DELETE SET NULL,
    CHECK (food_id IS NOT NULL OR food_description IS NOT NULL)
);

-- ============================================================
-- EXERCISE ENTRIES
-- ============================================================
CREATE TABLE exercise_entries (
    entry_id                 SERIAL PRIMARY KEY,
    user_id                  INTEGER NOT NULL,
    exercise_type            VARCHAR(100) NOT NULL,
    duration_minutes         INTEGER NOT NULL CHECK (duration_minutes > 0),
    entry_datetime           TIMESTAMPTZ NOT NULL,
    calories_burned          NUMERIC(7,2) CHECK (calories_burned >= 0),
    notes                    TEXT,
    created_at               TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

-- ============================================================
-- INDEXES for daily & historical statistics
-- ============================================================
CREATE INDEX idx_meal_user_datetime
    ON meal_entries (user_id, meal_datetime);

CREATE INDEX idx_exercise_user_datetime
    ON exercise_entries (user_id, entry_datetime);

CREATE INDEX idx_food_name
    ON food_items (food_name);

-- ============================================================
-- ETL STAGING TABLE
-- Intermediate storage for AI Agent output before validation
-- and transfer into final application tables.
-- ============================================================
CREATE TABLE etl_staging (
    id              BIGSERIAL PRIMARY KEY,
    user_id         INTEGER NOT NULL,                       -- matches users.user_id type
    record_type     VARCHAR(20) NOT NULL,
    payload         JSONB NOT NULL,
    status          VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    error_message   TEXT,
    created_at      TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    processed_at    TIMESTAMPTZ,

    -- Foreign key to users
    CONSTRAINT fk_etl_staging_user
        FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,

    -- Only allow MEAL or EXERCISE
    CONSTRAINT chk_etl_staging_record_type
        CHECK (record_type IN ('MEAL', 'EXERCISE')),

    -- Only allow defined statuses
    CONSTRAINT chk_etl_staging_status
        CHECK (status IN ('PENDING', 'PROCESSING', 'PROCESSED', 'FAILED'))
);

-- Indexes
CREATE INDEX idx_etl_staging_status
    ON etl_staging (status);

CREATE INDEX idx_etl_staging_user_id
    ON etl_staging (user_id);

CREATE INDEX idx_etl_staging_created_at
    ON etl_staging (created_at);



