# Security Scan Report

**Date of the dependency and code scans:** 2026-12-15 (T46). The secrets scan is from 2026-12-07 (see below).

**Tools:**
- pip-audit (version 2.10.1)
- gitleaks (version 8.30.1)
- bandit (version 1.9.4)

## Dependency Scan (pip-audit)

Command: `pip-audit -r requirements.txt`

Result: No known vulnerabilities found.

## Secrets Scan (gitleaks)

Run on 2026-12-07 (27 commits):

```text
INF 27 commits scanned.
INF scanned ~694008 bytes (694.01 KB) in 2.3s
INF no leaks found
```

No secrets detected. To run it again: `gitleaks detect --source .` (write any report outside the repository; the file `gitleaks-report.json` is ignored by Git).

## Code Scan (bandit)

The scan covers the project files only (the virtual environment is not scanned; the first report of 2026-12-07 counted 1,961,322 lines because it included `venv`, so its numbers were wrong).

Command, from the project root:

```text
bandit -r analytics assistant database nutrition synthetic prediction evaluate main.py app.py config.py
```

(The tests are not scanned: they contain test passwords and SQL on purpose.)

```text
Code scanned:
        Total lines of code: 5327
        Total lines skipped (#nosec): 0

Run metrics:
        Total issues (by severity):
                Undefined: 0
                Low: 2
                Medium: 11
                High: 0
        Total issues (by confidence):
                Undefined: 0
                Low: 5
                Medium: 8
                High: 0
Files skipped (0):
```

## .gitignore Check

- `.env` is ignored: Yes
- `output/` is ignored: Yes
- `venv/` and `.venv/` are ignored: Yes
- `.env.example` is tracked and contains only placeholders (`CHANGE_ME`, `your-google-ai-studio-key`).

## Findings & Actions

No high-severity findings. The 13 findings of bandit are false positives, checked one by one:

| Finding | Severity | Action taken / Explanation |
|---------|----------|----------------------------|
| B608 SQL built with an f-string: `analytics/compare.py:43`, `analytics/heart_rate.py:115, 136, 144, 332, 336, 338, 371`, `synthetic/generate.py:174, 274` (10 places) | Medium | The only values put into the text are module constants: the table names (`integration_heart_rate_readings`, `synthetic_meal_plan`, ...) and `TIME_ZONE`, which `config.py` checks with `ZoneInfo` when the program starts (a wrong name stops the program). Every value that comes from a user (user id, dates, goal, age) is passed as a query parameter (`%(name)s`), never into the text. No change. |
| B608 `database/db.py:202` (`update_profile`) | Medium | The column names come from the fixed `allowed` set of the function (unknown keys are dropped before); the values are query parameters. No change. |
| B105 "hardcoded password" `synthetic/demo.py:31` | Low | `demo-pass-123` is the documented password of the two demo accounts (`demo`, `demo_new`) in a demo database; it protects no real data. No change. |
| B105 "hardcoded password" `prediction/tabpfn_spike.py:35` | Low | Not a password: a help text that tells the user where to find their TabPFN token. The key itself is typed by the user and never stored in the repository. No change. |
