# NutriFit AI — Manual QA Report

## 1. Objective

Evaluate the application's core user workflows through manual testing using fresh test accounts, document the results, and provide screenshot evidence suitable for the README and project presentation.

## 2. Test Environment

| Item | Details |
| --- | --- |
| Tester | Mehejabin |
| Testing branch | `feature/manual-qa-testing` |
| Operating environment | Windows / PowerShell |
| Application interface | Streamlit |
| Installation method | Docker-based setup; fresh installation not independently documented |
| Testing method | Manual functional testing |
| Account usernames | demo |
| Test date | 16 December 2026 |

## 3. Test Scope and Method

The test scope covers installation and startup, authentication, profile management, fitness goals, meal logging, exercise logging, Overview filters, additional features, CSV export, logout, and account isolation in both directions.

The following table records the planned test actions, expected outcomes, and tester-reported results. All 35 cases were marked PASS by the tester. No additional case-specific observations were supplied; actual-result descriptions therefore indicate reported agreement with the expected outcome rather than independently recorded measurements or messages.

## 4. Manual Test Results

| ID | Test case | Test action | Expected result | Actual result (tester-reported) | Status |
| --- | --- | --- | --- | --- | --- |
| TC01 | Docker installation | Check Docker database service status. | Database service is running and ready. | Expected outcome reported as met. | PASS |
| TC02 | Streamlit startup | Launch the Streamlit application. | Application opens successfully. | Expected outcome reported as met. | PASS |
| TC03 | Register Account A | Register a fresh test account. | Account is created successfully. | Expected outcome reported as met. | PASS |
| TC04 | Duplicate registration | Attempt registration with an existing username. | Duplicate registration is rejected. | Expected outcome reported as met. | PASS |
| TC05 | Invalid login | Attempt login with an incorrect password. | Invalid credentials are rejected. | Expected outcome reported as met. | PASS |
| TC06 | Valid login | Log in using valid credentials. | User is authenticated successfully. | Expected outcome reported as met. | PASS |
| TC07 | Complete profile | Complete required profile fields and save. | Profile information is saved. | Expected outcome reported as met. | PASS |
| TC08 | Set fitness goal | Select and save a fitness goal. | Selected goal is saved. | Expected outcome reported as met. | PASS |
| TC09 | Set target weight | Enter and save a target weight. | Target weight is saved. | Expected outcome reported as met. | PASS |
| TC10 | Edit profile | Modify profile information and save. | Updated information is saved. | Expected outcome reported as met. | PASS |
| TC11 | Profile persistence | Navigate away and reopen the profile. | Saved changes are retained. | Expected outcome reported as met. | PASS |
| TC12 | Meal with grams | Submit a meal containing explicit gram quantities. | Food items and quantities are processed correctly. | Expected outcome reported as met. | PASS |
| TC13 | Meal without grams | Submit a meal without gram quantities. | Missing quantities are handled appropriately. | Expected outcome reported as met. | PASS |
| TC14 | Missing quantity handling | Follow the applicable quantity-handling workflow. | Meal preview is generated after quantity handling. | Expected outcome reported as met. | PASS |
| TC15 | Cancel meal | Create a meal preview and cancel before saving. | Meal entry is cancelled. | Expected outcome reported as met. | PASS |
| TC16 | Cancelled meal not saved | Check Meal History after cancellation. | Cancelled entry is absent from history. | Expected outcome reported as met. | PASS |
| TC17 | Confirm and save meal | Confirm a meal preview. | Meal is saved successfully. | Expected outcome reported as met. | PASS |
| TC18 | Meal History | Open Meal History after saving a meal. | Confirmed meal and nutrition information are displayed. | Expected outcome reported as met. | PASS |
| TC19 | Log exercise | Submit and confirm an exercise entry. | Exercise is saved successfully. | Expected outcome reported as met. | PASS |
| TC20 | Exercise History | Open Exercise History. | Exercise, duration and calories burned are displayed. | Expected outcome reported as met. | PASS |
| TC21 | Exercise balance chart | Open the exercise balance chart. | Exercise and calorie balance data are displayed. | Expected outcome reported as met. | PASS |
| TC22 | Overview: Today | Select Today in Overview. | Current-day records are displayed. | Expected outcome reported as met. | PASS |
| TC23 | Overview: Last 7 days | Select Last 7 days in Overview. | Records for the seven-day period are displayed. | Expected outcome reported as met. | PASS |
| TC24 | Overview: Last 30 days | Select Last 30 days in Overview. | Records for the thirty-day period are displayed. | Expected outcome reported as met. | PASS |
| TC25 | Overview: All time | Select All time in Overview. | Available account records are displayed. | Expected outcome reported as met. | PASS |
| TC26 | Fitness Expectation | Open the Fitness Expectation page. | Saved goal and weight information are displayed. | Expected outcome reported as met. | PASS |
| TC27 | Weight prediction graph | Check the weight projection with required inputs available. | A valid projection is displayed. | Expected outcome reported as met. | PASS |
| TC28 | Heart Rate | Open the Heart Rate page. | Heart-rate information or an appropriate no-data message is displayed. | Expected outcome reported as met. | PASS |
| TC29 | Coach AI suggestions | Request suggestions from the Coach page. | AI food and exercise suggestions are generated. | Expected outcome reported as met. | PASS |
| TC30 | CSV export | Export and open the CSV file. | A valid CSV containing relevant account records is available. | Expected outcome reported as met. | PASS |
| TC31 | Logout | Log out of the application. | Session ends and the login page appears. | Expected outcome reported as met. | PASS |
| TC32 | Register and login Account B | Create and log in to a second account. | A separate account is accessible. | Expected outcome reported as met. | PASS |
| TC33 | Meal data isolation | Check Account B Meal History for Account A records. | Account A meals are not visible in Account B. | Expected outcome reported as met. | PASS |
| TC34 | Exercise data isolation | Check Account B Exercise History for Account A records. | Account A exercises are not visible in Account B. | Expected outcome reported as met. | PASS |
| TC35 | Reverse account isolation | Save distinct records in Account B, switch to Account A and check histories. | Account B records are not visible in Account A. | Expected outcome reported as met. | PASS |

## 5. Failed Test Cases and Reproduction Steps

No failed test cases were reported during this test run. Failure reproduction steps and failure screenshots are therefore not applicable. This does not establish that the application is free of defects.

## 6. Screenshot Evidence

The following ten non-empty screenshot files were listed in the tester's `docs/screenshots/` directory. Their intended subjects are identified from their filenames; image contents have not been independently reviewed for this report.

| Screenshot | Related test or feature |
| --- | --- |
| [01_overview_today.png](screenshots/01_overview_today.png) | TC22 — Today |
| [02_overview_last_7_days.png](screenshots/02_overview_last_7_days.png) | TC23 — Last 7 days |
| [03_exercise_balance_chart.png](screenshots/03_exercise_balance_chart.png) | TC21 — Exercise balance chart |
| [04_overview_last_30_days.png](screenshots/04_overview_last_30_days.png) | TC24 — Last 30 days |
| [05_overview_all_time.png](screenshots/05_overview_all_time.png) | TC25 — All time |
| [06_user_profile.png](screenshots/06_user_profile.png) | TC07 — User profile |
| [07_fitness_goal.png](screenshots/07_fitness_goal.png) | TC08 — Fitness goal |
| [08_weight_prediction_graph.png](screenshots/08_weight_prediction_graph.png) | TC27 — Weight prediction graph |
| [09_heart_rate.png](screenshots/09_heart_rate.png) | TC28 — Heart Rate |
| [10_coach_ai.png](screenshots/10_coach_ai.png) | TC29 — Coach AI |

### Selected Screenshots for README and Presentation

**1. Overview — Today**

![Overview Today](screenshots/01_overview_today.png)

**2. Overview — Last 7 Days**

![Overview Last 7 Days](screenshots/02_overview_last_7_days.png)

**3. Exercise Balance Chart**

![Exercise Balance Chart](screenshots/03_exercise_balance_chart.png)

## 7. Test Summary

| Metric | Result |
| --- | ---: |
| Total test cases | 35 |
| Reported executed | 35 |
| Passed | 35 |
| Failed | 0 |
| Pending | 0 |
| Blocked | 0 |
| Not applicable | 0 |
| Reported completion rate | 100% |
| Reported pass rate | 100% |

Pass rate = passed cases / executed cases × 100 = 35 / 35 × 100 = 100%.

## 8. Acceptance Criteria

| Requirement | Assessment |
| --- | --- |
| At least 20 test items | Met: 35 documented cases |
| Record actions, expected results, actual results and status | Included; actual results are limited to tester-reported PASS outcomes |
| Reproduction steps and screenshots for each failure | Not applicable: no failures reported |
| Three clearly named best screenshots | Three selected files listed; image content review pending |
| Overview and exercise balance chart screenshots | Corresponding files listed |
| Two-account data isolation | PASS reported for TC33–TC35 |
| README Option A installation | Docker setup reported PASS; fresh installation procedure not documented in supplied results |
| Documentation-only changes | To be verified in the final Git diff before submission |

## 9. Limitations and Conclusion

All 35 manual test cases were reported as passed, including the core nutrition and exercise workflows, all four Overview filters, and account isolation in both directions. No failures were reported in this run.

The results are based on the tester's submitted statuses. Exact inputs used, detailed actual outputs, numerical accuracy checks, account identifiers, test date, and tested commit were not supplied. The screenshot filenames and non-zero file sizes were reported, but image contents were not independently inspected. These limitations should be considered when interpreting the results. The reported pass rate applies only to the listed manual test cases and is not a guarantee of overall software correctness or security.

The report and screenshot evidence are intended for submission to the `develop` branch through the existing manual QA pull request. Python source files are outside the scope of this QA documentation task.
