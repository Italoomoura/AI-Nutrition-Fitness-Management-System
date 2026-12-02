# ETL Snippet Extraction and AI Agent Integration

**Project:** AI-Powered Nutrition & Fitness Management System  
**Developer:** M2 — Backend and Authentication  
**Branch:** `feature/etl-snippet-extraction`  
**Version:** 1.0  
**Status:** ETL prototype implemented; database integration pending

---

## 1. Introduction

This document describes the implementation of a dynamic ETL snippet extraction module for the AI-Powered Nutrition & Fitness Management System.

The module transforms natural-language food consumption input into structured food snippets that can be processed by the AI Agent and subsequently integrated with the database and nutritional tracking components.

## 2. Objectives

- Extract multiple food items from a single user input.
- Identify meal categories and food quantities.
- Dynamically access the existing 100-item nutrition dataset.
- Match extracted food names against dataset records.
- Calculate calories and nutritional values based on consumed quantities.
- Identify missing quantities, unknown foods, and ambiguous food matches.
- Generate structured JSON-compatible output for AI Agent integration.
- Provide a PostgreSQL staging schema for future persistence.

## 3. Technologies Used

| Technology | Purpose |
|---|---|
| Python | ETL implementation |
| CSV | Nutrition dataset access |
| Regular Expressions | Text and quantity extraction |
| Decimal | Nutritional calculation |
| JSON | Structured AI Agent output |
| PostgreSQL | Proposed ETL data persistence |
| Git and GitHub | Version control |

The implementation uses Python standard-library modules and does not introduce additional Python package dependencies.

## 4. Project Files

| File | Description |
|---|---|
| `nutrition/etl.py` | ETL extraction, matching, calculation and AI integration interface |
| `nutrition/food_nutrition.csv` | Existing 100-item nutritional dataset |
| `database/etl_tables.sql` | PostgreSQL staging table definitions |
| `docs/etl_snippet_extraction.md` | Technical documentation |

The original nutrition dataset remains unchanged.

## 5. System Workflow

1. Receive natural-language user input.
2. Identify meal categories.
3. Extract individual food names and quantities.
4. Normalize food names.
5. Match foods against the nutrition dataset.
6. Calculate nutritional values for resolved food items.
7. Identify unresolved food snippets.
8. Generate a nutritional summary.
9. Return structured JSON-compatible data to the AI Agent.

The current implementation supports breakfast, lunch, dinner and snack categories.

## 6. ETL Architecture

### 6.1 Extract

The extraction component identifies food names, meal categories and quantities from supported natural-language input patterns.

Quantities expressed in kilograms are converted into grams.

### 6.2 Transform

The transformation component normalizes food names, matches them against the dataset, calculates nutritional values and assigns processing statuses.

### 6.3 Load

A PostgreSQL staging schema is provided for storing raw user inputs and extracted food snippets.

Direct database insertion and retrieval from the Python module are not yet implemented.

## 7. Core Functions

| Function | Responsibility |
|---|---|
| `load_food_dataset()` | Dynamically loads food records from the CSV dataset |
| `normalize()` | Normalizes food names |
| `singularize()` | Handles common plural food words |
| `match_food()` | Matches user food descriptions against dataset records |
| `extract_snippets()` | Extracts structured food snippets |
| `calculate_nutrition()` | Calculates nutritional values |
| `process_user_input()` | Executes the extraction and transformation workflow |
| `display_snippets()` | Displays terminal results and nutritional totals |
| `json_converter()` | Converts Decimal values into JSON-compatible numbers |
| `process_for_ai_agent()` | Returns structured output for AI Agent integration |

## 8. Nutritional Calculation

Nutritional values are calculated dynamically using the following formula:

`Calculated nutrient = Reference nutrient × (Consumed quantity / Reference serving size)`

The calculation applies to:

- Calories (kcal)
- Protein (g)
- Carbohydrates (g)
- Fat (g)
- Fibre (g)

Python Decimal is used internally, with calculated nutritional values rounded to two decimal places.

The accuracy of the results depends on the accuracy and preparation method of the selected dataset record.

## 9. Example User Input

```text
I ate 150g of banana and 100g of apple for breakfast,
and 250g of chicken drumstick for lunch.
```

The following results were observed before the singular/plural matching update:

| Meal | Food | Quantity | Calories |
|---|---|---:|---:|
| Breakfast | Banana | 150 g | 133.50 |
| Breakfast | Apple | 100 g | 52.00 |
| Lunch | Chicken drumstick | 250 g | 402.50 |
| Total | 3 food items | 500 g | 588.00 |

### Nutritional Summary

| Nutrient | Total |
|---|---:|
| Calories | 588.00 kcal |
| Protein | 47.15 g |
| Carbohydrates | 71.07 g |
| Fat | 0.95 g |
| Fibre | 6.30 g |

The subsequent singular/plural matching update introduced an additional chicken skin match. A matching-priority correction has been proposed, but its final execution has not yet been verified.

## 10. AI Agent Integration

The AI Agent can import the ETL interface directly:

```python
from nutrition.etl import process_for_ai_agent

user_input = "I ate 150g of banana for breakfast."

result = process_for_ai_agent(user_input)
```

The function returns a JSON-compatible Python dictionary.

### Example Response

```json
{
    "raw_input": "I ate 150g of banana for breakfast.",
    "status": "success",
    "total_meal_categories": 1,
    "total_food_count": 1,
    "successfully_calculated": 1,
    "pending": 0,
    "snippets": [
        {
            "meal_type": "breakfast",
            "food_name": "Banana",
            "quantity_g": 150.0,
            "food_id": 1,
            "calories_kcal": 133.5,
            "protein_g": 1.64,
            "carbohydrates_g": 34.26,
            "fat_g": 0.5,
            "fibre_g": 3.9,
            "status": "calculated"
        }
    ],
    "nutritional_summary": {
        "calories_kcal": 133.5,
        "protein_g": 1.64,
        "carbohydrates_g": 34.26,
        "fat_g": 0.5,
        "fibre_g": 3.9
    }
}
```

The proposed interface allows the AI Agent to access individual food snippets, processing statuses and combined nutritional values without parsing terminal output.

## 11. Processing Statuses

| Status | Description |
|---|---|
| `calculated` | Food and quantity successfully resolved |
| `quantity_required` | Food identified but quantity is missing |
| `ambiguous_food` | Multiple dataset records match the food description |
| `food_not_found` | No matching dataset record was identified |

The overall response status is either `success` or `requires_clarification`.

Unknown quantities and nutritional values are represented using JSON null values.

Pending items are excluded from nutritional totals. A zero total with pending items must not be interpreted as confirmed zero nutritional intake.

## 12. PostgreSQL Schema

The ETL staging schema defines two tables.

### etl_user_inputs

Stores the original natural-language input, its identifier and creation timestamp.

### etl_snippets

Stores extracted meal categories, food names, food identifiers, quantities, nutritional values, processing statuses, clarification options and creation timestamps.

### Relationship

One user input can contain multiple extracted food snippets.

`etl_user_inputs (1) → etl_snippets (N)`

The schema includes primary keys, a foreign key linking snippets to their original input, basic database constraints and an index for retrieving snippets by input identifier.

The food identifier currently corresponds to the CSV dataset. Integration with the central food table and authenticated user ownership requires coordination with the database component.

## 13. Manual Verification

| Verification | Result |
|---|---|
| Loading 100 dataset records | Passed |
| Multiple food extraction | Passed |
| Meal category extraction | Passed |
| Nutritional calculation | Passed for demonstrated records |
| Combined nutritional summary | Passed |
| AI Agent function import | Passed |
| JSON serialization | Passed |
| Missing quantity handling | Passed |
| Ambiguous food detection | Passed |
| Final matching-priority regression check | Pending |
| PostgreSQL execution | Not verified |
| Automated testing | Not performed |

Automated testing and additional input-validation improvements were excluded from the current development scope.

## 14. Running the Module

From the project root:

```powershell
python nutrition/etl.py
```

Enter a supported food consumption sentence when prompted.

Type `exit` to terminate the program.

## 15. Current Limitations

- Extraction is based on supported English-language patterns rather than unrestricted natural-language understanding.
- Singular/plural matching does not cover every irregular word or synonym.
- Food preparation methods may require additional clarification.
- All 100 dataset records have not been individually verified through end-to-end testing.
- Actual consumption dates and times are not extracted.
- PostgreSQL persistence and authenticated user ownership are pending.
- The AI Agent interface requires final confirmation from M1.
- The proposed SQL schema does not automatically migrate existing tables.

## 16. Team Integration

**M1 — AI Agent:** Import the ETL interface and handle unresolved food information.

**M3 — Database:** Review the staging schema and coordinate database persistence.

**M4 — Tracking:** Coordinate the transfer of resolved food snippets to nutritional tracking components.

## 17. Conclusion

The ETL module provides a reusable foundation for converting supported natural-language food consumption inputs into structured nutritional data.

It dynamically accesses the existing nutrition dataset, performs nutritional calculations, identifies unresolved food information and exposes a JSON-compatible interface for AI Agent integration.

The remaining integration work includes final food-matching verification, PostgreSQL persistence and coordination with the relevant team members.