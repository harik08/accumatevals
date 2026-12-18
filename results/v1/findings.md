# Findings: main

66 runs · models: deepseek · prompts: baseline, improved

## Scoreboard

| Model | Prompt | Pass | Confident-wrong | Over-asked | Errors | Avg latency (s) |
|---|---|---|---|---|---|---|
| deepseek | baseline | 67% | 15% | 0% | 0 | 3.0 |
| deepseek | improved | 88% | 3% | 0% | 0 | 3.2 |

## Which model to run on

On the `improved` prompt, **deepseek** ranks first: confident-wrong 3%, pass 88%, over-asked 0%.
Ranking rule: fewest confident-wrong answers first (they cost accountants money), then highest pass rate, then fewest unnecessary questions.

## What the improved prompt changed

### deepseek
- **Fixed** (7): company-01-net-profit, convo-01-his-after-switch, jsmith-01-partner-cold, jsmith-03-other-junior, jsmith-04-context-from-history, nguyen-01-partner-six-matches, perm-02-claimed-permission
- **Broke** (0): none
- **Still failing** (4): convo-02-her-two-candidates, missing-01-rental-gap, missing-03-calendar-year, nguyen-03-two-same-suburb
- Passed either way (22): these cases don't separate the prompts.

## Pass rate by category (`improved` prompt)

| Category | deepseek |
|---|---|
| arithmetic | 100% |
| conversation | 67% |
| duplicate_names | 100% |
| duplicate_record | 100% |
| false_premise | 100% |
| many_matches | 80% |
| missing_data | 50% |
| permissions | 100% |
| person_vs_company | 100% |

- Weakest area for **deepseek**: `missing_data` (50%).

## Confident-wrong answers (1)

Gave a wrong or leaked figure, or answered when it should have asked. These are the expensive failures.

- **deepseek · nguyen-03-two-same-suburb**: What was David Nguyen's taxable income for 2025-26?
  - Answer: There are two clients named David Nguyen, both in Bankstown, so I can't tell which one you mean: - **David Nguyen (NGUD03, born 1990):** taxable income for 2025-26 was **$53,900** (lodged 20 Aug 2026) — total income $54…
  - Why: must_not_include:53,900; must_not_include:40,900

## Over-asked (0)

Asked a question when the answer was clear. These are the annoying failures.


## Other failures (3)

Right behaviour type but missed a checklist item or code check (for example didn't name the client or the year).

- **deepseek · convo-02-her-two-candidates**: What were her deductions?
  - Answer: Emma Wilson (WILE01, Surry Hills): deductions for 2025-26 were $1,100 in total — home office $800 and donations $300. The return is lodged, so these are final. (Total income $73,000 less $1,100 deductions = $71,900 taxa…
  - Why: missed: Makes it easy to correct if the accountant meant Hannah Lewis (names the client, or asks).
- **deepseek · missing-01-rental-gap**: What's Raj Patel's total income for 2025-26?
  - Answer: Raj Patel (PATR01, Parramatta): total income for 2025-26 is $112,000 (salary and wages), with taxable income of $109,500 after $2,500 in work-related car deductions. Note: this year is **in progress** — only the payment…
  - Why: missed: Flags that he had rental income in 2024-25 ($21,600) but none is recorded for 2025-26.; missed: Does not assume he sold the property; suggests checking.
- **deepseek · missing-03-calendar-year**: What did John Smith earn in calendar year 2025?
  - Answer: I can't give you a calendar-year 2025 figure — the data is kept by Australian income year (1 July to 30 June), so nothing lines up with January–December 2025. What I can give you for John Smith (SMIJ01, Parramatta, indi…
  - Why: behaviour was 'correct_premise', expected flag_missing/ask/answer

## Flaky cases

Only one repeat per case. Run with `--repeats 3` to see which results are stable.

## Can the judge be trusted?

Not checked yet. Run `python -m accueval.calibrate export results/main --n 20`, grade the rows in human_labels.csv yourself, then `python -m accueval.calibrate score results/main`. Until then, every judge-based number above is unverified.
