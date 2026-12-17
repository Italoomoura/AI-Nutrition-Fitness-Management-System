# Exercise MET Reference Data

## 1. Purpose

This document describes the source, verification process and data standards used to create the exercise reference dataset for the AI-Powered Nutrition and Fitness Management System.

The dataset provides standardized Metabolic Equivalent of Task (MET) values for common physical activities. These values will support future exercise tracking and energy expenditure calculations.

## 2. Official Data Source

The primary reference is the **2024 Adult Compendium of Physical Activities**, published in the *Journal of Sport and Health Science* in January 2024.

Official resources:

- Compendium website: https://pacompendium.com/
- 2024 Adult Compendium activity list: https://pacompendium.com/adult-compendium/
- Official PDF: https://pacompendium.com/wp-content/uploads/2024/02/1_2024-adult-compendium_1_2024.pdf
- Scientific publication: https://doi.org/10.1016/j.jshs.2023.10.010

## 3. Source Publication

Herrmann, S. D., Willis, E. A., Ainsworth, B. E., et al. (2024). *2024 Adult Compendium of Physical Activities: A third update of the energy costs of human activities*. Journal of Sport and Health Science, 13(1), 6–12. https://doi.org/10.1016/j.jshs.2023.10.010

## 4. Data Structure

The dataset is stored in:

`fitness/exercise_met.csv`

It contains the following columns:

| Column | Description |
|---|---|
| exercise_id | Unique identifier assigned by the project |
| exercise_name | Name or description of the physical activity |
| met_value | MET value obtained from the reference source |
| source | Compendium activity code and source reference |

## 5. Verification Method

Each exercise record must be verified against the official 2024 Adult Compendium before it is accepted into the reference dataset.

The verification process includes:

1. Locating the activity in the official activity list.
2. Checking its five-digit activity code.
3. Confirming the published activity description.
4. Confirming the corresponding MET value.
5. Recording the activity code in the CSV source column.

Project exercise IDs are separate from official Compendium activity codes.

Where a movement is represented by a broader activity category, such as general calisthenics, the dataset must identify that category accurately rather than suggesting that the MET value was independently measured for the individual movement.

## 6. Data Quality Standards

The dataset must satisfy these requirements:

- Exercise IDs must be unique.
- Exercise names must be clear and consistently written.
- MET values must be greater than zero.
- Every record must have a traceable source.
- Activity descriptions and MET values must agree with the official reference.
- Duplicate activities must be avoided unless they represent distinct intensities or conditions.
- Official Compendium activity codes must contain five digits and match the corresponding activity description.
- MET values must match the values published for the corresponding activity codes.

## 7. Source Verification and Quality Checks

**Last source verification date:** 8 December 2026

### Verification Results

The exercise records were reviewed against the official 2024 Adult Compendium. Final row-by-row source verification should confirm that every activity description, code and MET value matches the published reference.

- Activity codes checked against the official reference.
- MET values checked against the published values.
- Activity descriptions reviewed for consistency.
- Project exercise IDs confirmed as separate from official activity codes.

The dataset also passed structural quality checks, with no duplicate IDs, missing values or invalid MET values.

### Dataset Quality Check

The CSV validation performed on 8 December 2026 confirmed:

- 30 exercise records.
- 0 duplicate exercise IDs.
- 0 missing values.
- 0 invalid MET values.
- 30 unique source references.

Structural validation is separate from source verification.

## 8. Scope and Limitations

The 2024 Adult Compendium is intended for adults aged 19–59.

MET values represent standardized estimates of energy expenditure for activities. Actual energy expenditure varies according to individual characteristics, activity intensity and duration.

The dataset is a reference for the project's exercise tracking functionality and should not be interpreted as a personalized medical assessment.