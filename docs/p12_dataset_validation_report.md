# P12 – Nutrition and Exercise Dataset Validation Report

## 1. Overview

This report documents the validation of the sample nutrition and exercise datasets prepared for the AI Nutrition & Fitness Management System.

The purpose of validation is to ensure that the datasets are structured correctly, contain reliable information, have consistent values, and are suitable for development and testing.

---

## 2. Nutrition Dataset Validation

**File:** `nutrition/food_nutrition.csv`

### Dataset Overview
- Total records: 100 food items.
- Nutrition values are standardized per 100g where applicable.
- Data source: USDA FoodData Central.
- Dataset format: CSV.

### Validation Results

| Validation Check | Result |
|---|---:|
| Missing required columns | 0 |
| Missing values | 0 |
| Duplicate food IDs | 0 |
| Duplicate rows | 0 |
| Invalid serving sizes | 0 |
| Negative nutrition values | 0 |
| Missing source URLs | 0 |
| Missing source names | 0 |

**Status:** Passed validation checks.

---

## 3. Exercise Dataset Validation

**File:** `fitness/exercise_data.csv`

### Dataset Overview
- Exercise and physical activity reference dataset.
- Contains activity names, categories, intensity, MET values, duration, and source information.
- Reference source: 2024 Adult Compendium of Physical Activities.
- Dataset format: CSV.

### Validation Results

| Validation Check | Result |
|---|---:|
| Missing required columns | 0 |
| Missing values | 0 |
| Duplicate exercise IDs | 0 |
| Duplicate rows | 0 |
| Invalid MET values | 0 |
| Invalid duration values | 0 |
| Missing source URLs | 0 |
| Missing source names | 0 |

**Status:** Passed validation checks.

---

## 4. Validation Methodology

Validation was performed using Python and Pandas.

The checks included:
- Required column verification.
- Missing value detection.
- Duplicate record detection.
- Unique identifier validation.
- Serving size validation.
- Nutrition value validation.
- MET value validation.
- Exercise duration validation.
- Source name and URL verification.

---

## 5. Conclusion

Both datasets passed the validation checks performed.

The nutrition dataset contains 100 food records, while the exercise dataset provides reference activities and MET values. Both datasets contain the required fields, have no detected missing values or duplicate records, and include source information.

These datasets are ready for use in application development and testing, subject to the documented limitations of reference data and estimated exercise calorie calculations.

---

## 6. Limitations

- Nutrition values may vary depending on food preparation, brand, and composition.
- Exercise calorie estimates are approximations based on MET values.
- Individual calorie expenditure varies according to body weight, fitness level, duration, and activity conditions.
- The datasets are intended for application development and testing and are not a substitute for individualized medical or nutritional advice.