# NutriFit AI - Manual QA Testing Report

## 1. Test Environment

- Tester: Mehejabin
- Test date: 16 December 2026
- Branch: `feature/manual-qa-testing`
- Tested commit: `6546c00`
- Operating system: Windows 11 Pro
- Installation method: README Option A (Docker)
- Docker Engine: 29.10.2
- Docker Compose: v5.8.1
- Database: PostgreSQL with TimescaleDB
- Database host port: 5433
- Application: Streamlit
- Primary test account: `qa_test_user_a`

## 2. Objective

Verify the core application workflows through manual end-to-end testing, document successful and unsuccessful tests, and collect screenshots for the README and presentation. No Python source changes are part of this QA task.

## 3. Test Results

PASS and FAIL reflect the tester's reported outcomes. Where detailed observations were not supplied, the actual result records only the reported outcome. PENDING means the test has not been confirmed. A dash indicates no dedicated screenshot was supplied.

| ID | Feature | Test steps | Expected result | Actual result | Status | Evidence |
|---|---|---|---|---|---|---|
| TC01 | Docker installation | Follow README Option A; start Docker database on port 5433; initialize tables and verify hypertable. | Database starts and initializes successfully. | Database healthy; 100 foods and 30 exercises loaded; heart-rate hypertable verified. | PASS | [Screenshot](screenshots/TC01_docker_installation.png) |
| TC02 | Application startup | Run `python -m streamlit run app.py` and open localhost:8501. | Application loads. | Streamlit UI loaded successfully. | PASS | [Overview](screenshots/02_overview_last_7_days.png) |
| TC03 | Register account A | Register a new test account. | Account is created. | Registration reported successful. | PASS | - |
| TC04 | Duplicate registration | Attempt to register an existing username. | Duplicate registration is rejected. | Duplicate registration test passed; exact message not recorded. | PASS | - |
| TC05 | Invalid login | Attempt login with incorrect credentials. | Login is rejected. | Invalid login test passed; exact message not recorded. | PASS | - |
| TC06 | Valid login | Log in with valid credentials. | Authenticated session opens. | Logged in as `qa_test_user_a`. | PASS | [Screenshot](screenshots/02_overview_last_7_days.png) |
| TC07 | Complete profile | Enter required profile details and save. | Profile is saved. | Profile completion reported successful. | PASS | - |
| TC08 | Set fitness goal | Select a fitness goal and save. | Selected goal is saved. | Goal-setting test passed. | PASS | - |
| TC09 | Edit profile | Change profile information and save. | Updated information is saved. | Profile editing reported successful. | PASS | - |
| TC10 | Profile persistence | Reopen the profile after saving. | Saved values remain available. | Profile persistence test passed. | PASS | - |
| TC11 | Meal with grams | Enter a meal with explicit gram quantities. | Meal is processed with the supplied quantities. | Meal-with-grams test passed. | PASS | - |
| TC12 | Meal without grams | Enter a meal without gram quantities. | Application handles missing quantities appropriately. | Meal-without-grams test passed; exact quantity handling not recorded. | PASS | - |
| TC13 | Cancel before saving | Cancel a meal preview and check history. | Cancelled meal is not saved. | Cancellation test passed. | PASS | - |
| TC14 | Confirm meal | Confirm a meal preview. | Meal is saved. | Meal confirmation reported successful. | PASS | - |
| TC15 | Meal history | Open Meal History after confirming a meal. | Saved meals are displayed. | Meal history test passed. | PASS | - |
| TC16 | Log exercise | Enter an exercise and duration; confirm saving. | Exercise is saved through the web app. | Exercise logging reported successful. | PASS | - |
| TC17 | Exercise history | Open Exercise History after saving an exercise. | Saved exercise is displayed. | Exercise history test passed. | PASS | - |
| TC18 | Overview Today | Select Today in Overview. | Today's data is displayed. | Today filter test passed. | PASS | [Screenshot](screenshots/01_overview_today.png) |
| TC19 | Overview Last 7 days | Select Last 7 days in Overview. | Seven-day range and statistics are displayed. | 10-16 December 2026; 623.5 kcal, 2 entries and 1 logged day displayed. | PASS | [Screenshot](screenshots/02_overview_last_7_days.png) |
| TC20 | Overview Last 30 days | Select Last 30 days in Overview. | Thirty-day data range is displayed. | Last 30 days filter test passed. | PASS | - |
| TC21 | Overview All time | Opened Overview and selected All time. | All available account records are displayed. | The All time filter worked successfully. | PASS | - |Tester reported insufficient data; full result could not be verified. | FAIL | Screenshot pending |
| TC22 | Exercise balance chart | Open Overview and inspect the exercise balance chart. | Exercise balance chart is displayed. | Chart test passed; numerical reconciliation not recorded. | PASS | [Screenshot](screenshots/03_exercise_balance_chart.png) |
| TC23 | Export CSV | Use the CSV export feature and check the download. | CSV export succeeds. | CSV export test passed; detailed file contents not recorded. | PASS | - |
| TC24 | Logout | Click Logout. | Authenticated session ends. | Logout reported successful. | PASS | - |
| TC25 | Register account B | Register a second test account. | A separate account is created. | Second account registration reported successful. | PASS | - |
| TC26 | Meal data isolation | Log in as account B and check Meal History for account A records. | Account A meals are not visible to account B. | Meal isolation test passed. | PASS | - |
| TC27 | Exercise data isolation | Log in as account B and check Exercise History for account A records. | Account A exercises are not visible to account B. | Exercise isolation test passed. | PASS | - |
| TC28 | Reverse account isolation | Save data as account B, return to account A and check histories. | Account B records are not visible to account A. | Result not confirmed. | PENDING | - |
| TC29 | Goal / forecast with limited data | Open Goal with limited historical meal data. | Goal page handles insufficient data and forecast can be evaluated when prerequisites are met. | Weight chart and informative message displayed; automatic forecast unavailable because of insufficient data. | FAIL | [Screenshot](screenshots/TC29_goal_insufficient_data.png) |
| TC30 | Heart Rate empty-data handling | Open Heart Rate with Last 7 days selected. | Informative message is displayed when readings are unavailable. | Page displayed the no-heart-rate-data message. | PASS | [Screenshot](screenshots/TC30_heart_rate_no_data.png) |
| TC31 | Coach AI suggestions | Open Coach and click Get suggestions. | AI-generated food and exercise suggestions are displayed. | AI service unavailable message displayed; no suggestions generated. | FAIL | [Screenshot](screenshots/FAIL_TC31_coach_ai_service.png) |

## 4. Failed Test Cases and Reproduction Steps

### TC29 - Goal forecast unavailable with limited data

- Steps to reproduce: Log in as `qa_test_user_a` with fewer than three days of meal records in the last 14 days. Open Goal and inspect the weight chart and forecast section.
- Expected: The page handles missing data gracefully; automatic forecast is available when its data requirements are met.
- Actual: The chart loaded and the page explained that at least three days of meals in the last 14 days are required for an average-intake forecast. The automatic forecast was not verified. Millisecond-level timestamps were visible on the chart axis.
- Classification: Data-limited verification, not a confirmed forecast defect. Empty-data handling worked. Chart axis formatting is a potential UI issue.
- Retest: Supply sufficient historical data and test the automatic forecast; separately test the manual calorie forecast form.

![Goal insufficient data](screenshots/TC29_goal_insufficient_data.png)

### TC31 - Coach AI suggestions unavailable

- Steps to reproduce: Start the app, log in as `qa_test_user_a`, open Coach, click Get suggestions and observe the response.
- Expected: Food and exercise suggestions are generated.
- Actual: The application displayed "The AI service is not available right now. Try again in a moment." No suggestions were generated.
- Classification: Observed functional failure. Root cause unconfirmed; API configuration, availability, model compatibility and quota are possible investigation areas, not established causes.
- Retest: Retry the request and investigate the AI service configuration and logs if the failure persists.

![Coach AI service failure](screenshots/FAIL_TC31_coach_ai_service.png)

## 5. Selected Screenshots for README and Slides

### 1. Overview - Today

![Overview Today](screenshots/01_overview_today.png)

### 2. Overview - Last 7 days

![Overview Last 7 days](screenshots/02_overview_last_7_days.png)

### 3. Exercise balance chart

![Exercise balance chart](screenshots/03_exercise_balance_chart.png)

Additional evidence: [Docker installation](screenshots/TC01_docker_installation.png), [Goal insufficient data](screenshots/TC29_goal_insufficient_data.png), [Heart Rate empty state](screenshots/TC30_heart_rate_no_data.png), and [Coach failure](screenshots/FAIL_TC31_coach_ai_service.png).

## 6. Final Summary

| Metric | Result |
|---|---:|
| Total planned tests | 31 |
| Executed tests with reported outcomes | 30 |
| Passed | 27 |
| Failed | 3 |
| Pending | 1 |
| Pass rate among executed tests | 90.00% |
| Test completion | 96.77% |
| Collected screenshot files | 7 |

The tester reported successful core registration, login, profile, goal-setting, meal logging, exercise logging, history, CSV export and logout workflows. Forward meal and exercise account isolation tests passed. Reverse account isolation remains pending. Coach suggestions failed during testing. All time and automatic goal forecast verification were limited by insufficient data.

## 7. Limitations and Submission Readiness

- TC21 requires a dedicated screenshot before the failure-evidence acceptance criterion is satisfied.
- TC28 remains pending; complete reverse account isolation to strengthen the security verification.
- TC29 automatic and manual forecasts and TC30 populated heart-rate charts have not been fully verified.
- Coach comparison statistics were unavailable due to insufficient historical and cohort data; populated comparisons were not verified.
- The Coach AI failure root cause is not confirmed.
- Automated tests against the separate Docker test database were not verified as part of this report.
- Seven screenshot filenames were reported. The newly saved files were not independently inspected when compiling this report; confirm that each image matches its caption and contains no credentials.
- The Coach screenshot link assumes the file is renamed to `FAIL_TC31_coach_ai_service.png` as instructed.
- The report exceeds the minimum of 20 test items, but submission is not fully ready until missing failure evidence is collected. Only `docs/qa_report.md` and `docs/screenshots/` should be included in the QA pull request to `develop`. Do not include `.env`, `.env.qa-backup` or Python source changes.
