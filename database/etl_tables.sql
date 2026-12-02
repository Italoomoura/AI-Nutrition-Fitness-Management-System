-- ETL Snippet Extraction Schema
-- AI-Powered Nutrition & Fitness Management System

-- Store original user input
CREATE TABLE IF NOT EXISTS etl_user_inputs (
    input_id SERIAL PRIMARY KEY,
    raw_text TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
        DEFAULT CURRENT_TIMESTAMP
);

-- Store extracted food snippets
CREATE TABLE IF NOT EXISTS etl_snippets (
    snippet_id SERIAL PRIMARY KEY,

    input_id INTEGER NOT NULL
        REFERENCES etl_user_inputs(input_id)
        ON DELETE CASCADE,

    food_id INTEGER,

    meal_type VARCHAR(30) NOT NULL
        CHECK (
            meal_type IN (
                'breakfast',
                'lunch',
                'dinner',
                'snack'
            )
        ),

    food_name VARCHAR(255) NOT NULL,

    quantity_g NUMERIC(10, 2)
        CHECK (quantity_g > 0),

    calories_kcal NUMERIC(10, 2)
        CHECK (calories_kcal >= 0),

    protein_g NUMERIC(10, 2)
        CHECK (protein_g >= 0),

    carbohydrates_g NUMERIC(10, 2)
        CHECK (carbohydrates_g >= 0),

    fat_g NUMERIC(10, 2)
        CHECK (fat_g >= 0),

    fibre_g NUMERIC(10, 2)
        CHECK (fibre_g >= 0),

    status VARCHAR(30) NOT NULL
        CHECK (
            status IN (
                'calculated',
                'quantity_required',
                'ambiguous_food',
                'food_not_found'
            )
        ),

    options JSONB,

    created_at TIMESTAMPTZ NOT NULL
        DEFAULT CURRENT_TIMESTAMP
);

-- Index for retrieving snippets by input
CREATE INDEX IF NOT EXISTS idx_etl_snippets_input_id
    ON etl_snippets(input_id);