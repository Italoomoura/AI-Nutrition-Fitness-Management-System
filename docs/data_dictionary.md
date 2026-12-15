# Data Dictionary

AI-Powered Nutrition and Fitness Management System

This document describes every table and column defined in `database/schema.sql`.  
It is intended for anyone reading the technical report who needs to understand the data model without reading the SQL.

## Layers

The schema uses three layers (plus application tables):

| Layer | Prefix | Purpose |
|-------|--------|---------|
| **Staging** | `staging_*` | Raw, untrusted payloads approved by the user (AI output + free text). Not yet validated or calculated. |
| **Integration** | `integration_*` | Validated, calculated rows ready for analysis. Includes reference data (foods, exercises). |
| **Presentation** | `presentation_*` | Read-only views used by the dashboard and Streamlit app. |
| **Application** | (none) | User accounts and profiles (`users`, `user_profiles`). |

---

## Application Tables

### users
**Purpose**: Stores user accounts.  
**Layer**: Application

| Column | Type | Unit | Meaning |
|--------|------|------|---------|
| user_id | SERIAL | — | Unique identifier for the user (primary key). |
| username | VARCHAR(50) | — | Unique login name. |
| password_hash | TEXT | — | Salted scrypt hash of the password. |
| created_at | TIMESTAMPTZ | — | Timestamp when the account was created. |
| is_synthetic | BOOLEAN | — | `TRUE` if the user was generated as demo/synthetic data. |

### user_profiles
**Purpose**: Stores the physical profile and goals of a user (1:1 with `users`).  
**Layer**: Application

| Column | Type | Unit | Meaning |
|--------|------|------|---------|
| user_id | INTEGER | — | Primary key and foreign key to `users.user_id`. |
| age | INTEGER | years | Age of the user (10–120). |
| height_cm | NUMERIC(5,1) | cm | Height in centimetres (80–250). |
| weight_kg | NUMERIC(5,1) | kg | Current body weight in kilograms (20–400). |
| activity_level | VARCHAR(20) | — | One of: `sedentary`, `light`, `moderate`, `active`, `very_active`. |
| goal | VARCHAR(20) | — | One of: `lose_weight`, `gain_muscle`, `maintain`. |
| sex | VARCHAR(10) | — | `male` or `female`. |
| target_weight_kg | NUMERIC(5,2) | kg | Desired target weight in kilograms (30–300). |

---

## Staging Layer

### staging_records
**Purpose**: Holds user-approved raw payloads (from the AI) before they are validated and turned into calculated rows.  
**Layer**: Staging

| Column | Type | Unit | Meaning |
|--------|------|------|---------|
| id | BIGSERIAL | — | Unique identifier (primary key). |
| user_id | INTEGER | — | Foreign key to `users.user_id`. |
| record_type | VARCHAR(20) | — | `MEAL` or `EXERCISE`. |
| raw_text | TEXT | — | Original free-text description entered by the user. |
| payload | JSONB | — | Structured list of items (foods or exercises) approved by the user. |
| status | VARCHAR(20) | — | `PENDING`, `PROCESSED`, or `FAILED`. |
| error_message | TEXT | — | Human-readable error if processing failed. |
| created_at | TIMESTAMPTZ | — | When the staging row was created. | This value is copied into `integration_meals.consumed_at` and `integration_exercises.performed_at`. |
| processed_at | TIMESTAMPTZ | — | When the row was successfully processed or marked as failed. |

---

## Integration Layer

### integration_food_items
**Purpose**: Reference catalogue of foods with nutritional values per serving. Loaded from CSV.  
**Layer**: Integration

| Column | Type | Unit | Meaning |
|--------|------|------|---------|
| food_id | INTEGER | — | Unique food identifier (primary key). |
| food_name | TEXT | — | Name of the food. |
| serving_size_g | NUMERIC(8,2) | g | Reference serving size in grams. |
| calories_kcal | NUMERIC(8,2) | kcal | Energy content of the serving. |
| protein_g | NUMERIC(8,2) | g | Protein in the serving. |
| carbohydrates_g | NUMERIC(8,2) | g | Carbohydrates in the serving. |
| fat_g | NUMERIC(8,2) | g | Fat in the serving. |
| fibre_g | NUMERIC(8,2) | g | Fibre in the serving. |
| source | TEXT | — | Origin of the nutritional data. |

### integration_exercise_items
**Purpose**: Reference catalogue of exercises with MET values. Loaded from CSV.  
**Layer**: Integration

| Column | Type | Unit | Meaning |
|--------|------|------|---------|
| exercise_id | INTEGER | — | Unique exercise identifier (primary key). |
| exercise_name | TEXT | — | Name of the exercise. |
| met_value | NUMERIC(5,2) | MET | Metabolic Equivalent of Task value. |
| source | VARCHAR(100) | — | Origin of the MET value. |

### integration_meals
**Purpose**: One row per food item actually eaten (after successful processing of a staging record).  
**Layer**: Integration

| Column | Type | Unit | Meaning |
|--------|------|------|---------|
| entry_id | BIGSERIAL | — | Unique identifier (primary key). |
| user_id | INTEGER | — | Foreign key to `users.user_id`. |
| staging_id | BIGINT | — | Foreign key to `staging_records.id`. |
| food_id | INTEGER | — | Foreign key to `integration_food_items.food_id`. |
| quantity_g | NUMERIC(8,2) | g | Amount of food eaten in grams. |
| calories_kcal | NUMERIC(8,2) | kcal | Calculated energy for the quantity eaten. |
| protein_g | NUMERIC(8,2) | g | Calculated protein for the quantity eaten. |
| carbohydrates_g | NUMERIC(8,2) | g | Calculated carbohydrates for the quantity eaten. |
| fat_g | NUMERIC(8,2) | g | Calculated fat for the quantity eaten. |
| fibre_g | NUMERIC(8,2) | g | Calculated fibre for the quantity eaten. |
| consumed_at | TIMESTAMPTZ | — | Timestamp of the meal (copied from the staging record). |
| created_at | TIMESTAMPTZ | — | When this row was created. |

### integration_exercises
**Purpose**: One row per exercise actually performed (after successful processing of a staging record).  
**Layer**: Integration

| Column | Type | Unit | Meaning |
|--------|------|------|---------|
| entry_id | BIGSERIAL | — | Unique identifier (primary key). |
| user_id | INTEGER | — | Foreign key to `users.user_id`. |
| staging_id | BIGINT | — | Foreign key to `staging_records.id`. |
| exercise_id | INTEGER | — | Foreign key to `integration_exercise_items.exercise_id`. |
| duration_min | NUMERIC(7,2) | minutes | Duration of the exercise. |
| weight_kg_used | NUMERIC(5,1) | kg | Body weight used for the calorie calculation (snapshot from profile at the time). |
| calories_burned_kcal | NUMERIC(9,2) | kcal | Calculated energy burned (`MET × weight_kg_used × duration_min / 60`). |
| performed_at | TIMESTAMPTZ | — | Timestamp of the exercise. |Copied from `staging_records.created_at`. |
| created_at | TIMESTAMPTZ | — | When this row was created. |Copied from `staging_records.created_at`. |

### integration_weight_log
**Purpose**: Daily body-weight measurements. Written directly (no staging).  
**Layer**: Integration

| Column | Type | Unit | Meaning |
|--------|------|------|---------|
| user_id | INTEGER | — | Foreign key to `users.user_id` (part of composite primary key). |
| logged_on | DATE | — | Calendar day of the measurement (part of composite primary key). |
| weight_kg | NUMERIC(5,2) | kg | Measured body weight in kilograms. |

### integration_heart_rate_readings
**Purpose**: Individual heart-rate measurements. TimescaleDB hypertable currently used.  
**Layer**: Integration

| Column | Type | Unit | Meaning |
|--------|------|------|---------|
| user_id | INTEGER | — | Foreign key to `users.user_id`. |
| ts | TIMESTAMPTZ | — | Exact timestamp of the reading. |
| bpm | SMALLINT | bpm | Heart rate in beats per minute (30–230). |
| context | TEXT | — | Optional context (e.g. `'rest'` for resting measurements). |

---

## Presentation Layer (Views)

### presentation_daily_nutrition
**Purpose**: Daily summed nutrition per user (Europe/Berlin calendar days).  
**Layer**: Presentation

| Column | Type | Unit | Meaning |
|--------|------|------|---------|
| user_id | INTEGER | — | User identifier. |
| day | DATE | — | Calendar day in Europe/Berlin. |
| calories_kcal | NUMERIC | kcal | Total energy consumed that day. |
| protein_g | NUMERIC | g | Total protein consumed that day. |
| carbohydrates_g | NUMERIC | g | Total carbohydrates consumed that day. |
| fat_g | NUMERIC | g | Total fat consumed that day. |
| fibre_g | NUMERIC | g | Total fibre consumed that day. |

### presentation_daily_exercise
**Purpose**: Daily summed exercise per user (Europe/Berlin calendar days).  
**Layer**: Presentation

| Column | Type | Unit | Meaning |
|--------|------|------|---------|
| user_id | INTEGER | — | User identifier. |
| day | DATE | — | Calendar day in Europe/Berlin. |
| duration_min | NUMERIC | minutes | Total exercise duration that day. |
| calories_burned_kcal | NUMERIC | kcal | Total energy burned that day. |

### presentation_daily_balance
**Purpose**: Daily energy balance (calories in − calories out) per user.  
**Layer**: Presentation

| Column | Type | Unit | Meaning |
|--------|------|------|---------|
| user_id | INTEGER | — | User identifier. |
| day | DATE | — | Calendar day in Europe/Berlin. |
| calories_in | NUMERIC | kcal | Energy consumed (from meals). |
| calories_out | NUMERIC | kcal | Energy burned (from exercise). |
| net_calories | NUMERIC | kcal | `calories_in − calories_out`. |
| exercise_min | NUMERIC | minutes | Total exercise duration that day (from `presentation_daily_exercise`). |

### presentation_heart_rate_daily
**Purpose**: Daily heart-rate aggregates (Europe/Berlin calendar days).  
**Layer**: Presentation

| Column | Type | Unit | Meaning |
|--------|------|------|---------|
| user_id | INTEGER | — | User identifier. |
| day | DATE | — | Calendar day in Europe/Berlin. |
| avg_bpm | NUMERIC | bpm | Average heart rate that day. |
| resting_bpm | NUMERIC | bpm | Average of readings with `context = 'rest'` (NULL if none). |
| max_bpm | INTEGER | bpm | Highest heart rate recorded that day. |

### presentation_weight_progress
**Purpose**: Weight history together with the user’s target weight.  
**Layer**: Presentation

| Column | Type | Unit | Meaning |
|--------|------|------|---------|
| user_id | INTEGER | — | User identifier. |
| day | DATE | — | Day of the weight measurement. |
| weight_kg | NUMERIC | kg | Measured weight. |
| target_weight_kg | NUMERIC | kg | Target weight from the user’s profile (may be NULL). |

---

## Glossary

## Glossary

| Term | Explanation | Source |
|------|-------------|--------|
| **MET** | Metabolic Equivalent of Task. A number that expresses how much energy an activity uses compared with resting (1 MET = resting metabolic rate). | Ainsworth BE et al. *2024 Adult Compendium of Physical Activities*. |
| **BPM** | Beats per minute. The number of heartbeats in one minute. | American Heart Association. *All About Heart Rate (Pulse)*. |
| **Resting heart rate** | Heart rate measured while the person is calm and at rest. In this system it is the average of readings whose `context` is `'rest'`. | American Heart Association. *All About Heart Rate (Pulse)*. |
| **220 − age approximation** | A simple formula often used to estimate maximum heart rate (`HRmax ≈ 220 − age`). It is only an approximation. | Fox SM, Haskell WL. Physical activity and the prevention of coronary heart disease. *Ann Clin Res*. 1971;3(6):404-432. |
| **BMR** | Basal Metabolic Rate. The number of calories the body needs at complete rest to maintain vital functions. | Mifflin MD et al. A new predictive equation for resting energy expenditure in healthy individuals. *Am J Clin Nutr*. 1990;51(2):241-247. |
| **Calorie target** | The daily energy intake (in kcal) the user is aiming for, derived from BMR, activity level and goal. | Mifflin MD et al. A new predictive equation for resting energy expenditure in healthy individuals. *Am J Clin Nutr*. 1990;51(2):241-247. |
| **Staging** | A temporary holding area for raw, untrusted data before it is validated and moved into the integration layer. | Common ETL / data-warehouse terminology. |
| **Trigger** | A database object that automatically runs a function when a row is inserted (here: processing a new staging record). | PostgreSQL documentation – Triggers. |
| **Stored procedure** | A named block of SQL code stored in the database that can be called (here: `process_staging_record`). | PostgreSQL documentation – CREATE PROCEDURE. |
| **Hypertable** | A TimescaleDB table that is automatically partitioned by time for efficient storage and querying of time-series data. | TimescaleDB documentation – Hypertables. |
| **time_bucket** | A TimescaleDB function that groups timestamps into fixed-size intervals (e.g. one calendar day). | TimescaleDB documentation – time_bucket. |
| **Synthetic data** | Artificially generated data used for testing or demonstration (marked by `users.is_synthetic = TRUE`). | Common data-science / testing terminology. |

## References (APA):
Ainsworth, B. E., Herrmann, S. D., Jacobs, D. R., Jr., Whitt-Glover, M. C., & Tudor-Locke, C. (2024). A brief history of the Compendium of Physical Activities. Journal of Sport and Health Science, 13(1), 3–5.
[doi.org/10.1016/j.jshs.2023.10.001](https://doi.org/10.1016/j.jshs.2023.10.001)

Herrmann, S. D., Willis, E. A., Ainsworth, B. E., Barreira, T. V., Hastert, M., Kracht, C. L., Schuna, J. M., Jr., Cai, Z., Quan, M., Tudor-Locke, C., Whitt-Glover, M. C., & Jacobs, D. R., Jr. (2024). 2024 Adult Compendium of Physical Activities: A third update of the energy costs of human activities. Journal of Sport and Health Science, 13(1), 6–12.
[doi.org/10.1016/j.jshs.2023.10.010](https://doi.org/10.1016/j.jshs.2023.10.010)

American Heart Association. (n.d.). All about heart rate (pulse).
[heart.org/en/health-topics/high-blood-pressure/the-facts-about-high-blood-pressure/all-about-heart-rate-pulse](https://www.heart.org/en/health-topics/high-blood-pressure/the-facts-about-high-blood-pressure/all-about-heart-rate-pulse)

Fox, S. M., III, Naughton, J. P., & Haskell, W. L. (1971). Physical activity and the prevention of coronary heart disease. Annals of Clinical Research, 3(6), 404–432.

Mifflin, M. D., St Jeor, S. T., Hill, L. A., Scott, B. J., Daugherty, S. A., & Koh, Y. O. (1990). A new predictive equation for resting energy expenditure in healthy individuals. The American Journal of Clinical Nutrition, 51(2), 241–247.
[doi.org/10.1093/ajcn/51.2.241](https://doi.org/10.1093/ajcn/51.2.241)

PostgreSQL Global Development Group. (n.d.). PostgreSQL documentation: Triggers.
[postgresql.org/docs/current/trigger-definition.html](https://www.postgresql.org/docs/current/trigger-definition.html)

PostgreSQL Global Development Group. (n.d.). PostgreSQL documentation: CREATE PROCEDURE.
[postgresql.org/docs/current/sql-createprocedure.html](https://www.postgresql.org/docs/current/sql-createprocedure.html)

Timescale, Inc. (n.d.). TimescaleDB documentation: Hypertables.
[docs.timescale.com/use-timescale/latest/hypertables](https://docs.timescale.com/use-timescale/latest/hypertables/)

Timescale, Inc. (n.d.). TimescaleDB documentation: time_bucket.
[docs.timescale.com/api/latest/hyperfunctions/time_bucket](https://docs.timescale.com/api/latest/hyperfunctions/time_bucket/)