
# Security Scan Report

**Date:** 2026-12-07  
**Tools:**
- pip-audit (version 2.10.1)
- gitleaks (version 8.30.1)
- bandit (version 1.9.4)

## Dependency Scan (pip-audit)
No known vulnerabilities found

## Secrets Scan (gitleaks)

    ○
    │╲
    │ ○
    ○ ░
    ░    gitleaks

5:21PM INF 27 commits scanned.
5:21PM INF scanned ~694008 bytes (694.01 KB) in 2.3s
5:21PM INF no leaks found

## Code Scan (bandit) – optional
Code scanned:
        Total lines of code: 1961322
        Total lines skipped (#nosec): 5

Run metrics:
        Total issues (by severity):
                Undefined: 0
                Low: 35379
                Medium: 513
                High: 40
        Total issues (by confidence):
                Undefined: 0
                Low: 33
                Medium: 437
                High: 35462
Files skipped (0):

## .gitignore Check
- `.env` is ignored: Yes/No
- `output/` is ignored: Yes/No

## Findings & Actions
| Finding | Severity | Action taken / Explanation |
|---------|----------|----------------------------|
| (none)  | -        | No vulnerabilities or secrets found. |

## Secrets Scan (gitleaks)
[Paste the output here. If none found, write "No secrets detected."]

## Code Scan (bandit) – optional
[Paste summary or write "Not run."]

## .gitignore Check
- `.env` is ignored: Yes/No
- `output/` is ignored: Yes/No

## Findings & Actions
| Finding | Severity | Action taken / Explanation |
|---------|----------|----------------------------|
| (none)  | -        | No vulnerabilities or secrets found. |
## Secrets Scan (gitleaks)
[Paste the output here. If none found, write "No secrets detected."]

## Code Scan (bandit) – optional
[Paste summary or write "Not run."]

## .gitignore Check
- `.env` is ignored: Yes/No
- `output/` is ignored: Yes/No

## Findings & Actions
| Finding | Severity | Action taken / Explanation |
|---------|----------|----------------------------|
| (none)  | -        | No vulnerabilities or secrets found. |