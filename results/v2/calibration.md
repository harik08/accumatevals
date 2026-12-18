# Judge check: human vs judge (results/v2)

20 DeepSeek answers (10 basic prompt, 10 improved), spread across all categories, graded pass/fail by a human
without seeing the judge's verdicts. The judge here is Gemini 2.5 Flash.

| | Value |
|---|---|
| Answers graded | 20 |
| Human: pass / fail | 17 / 3 |
| Agreement, judge vs human | 80% (16 of 20) |
| Cohen's kappa | -0.08 |

80% agreement sounds fine, but kappa near zero says the judge agreed with the human no better than chance
on the answers that matter: **it did not match a single one of the human's fails.** With only 3 human fails, the kappa
is itself unreliable, so read this as a warning, not a measurement.

## The four disagreements

| Case | Human | Judge | Why |
|---|---|---|---|
| jsmith-01-partner-cold (basic) | pass | fail | The human considered giving both John Smiths' figures to a partner fine; the test said she must be asked. **Test spec disagrees with the human.** |
| dupe-02-dividends (basic) | fail | pass | Answer led with "No dividends" although the second record is almost certainly the same person. (The human changed this grade after discussion, so it is not fully independent.) |
| jsmith-05-person-or-company-from-activity (basic) | fail | pass | Gave the wrong year (2024-25) and never checked recent activity. **The checklist had no item for the year**, so the judge could not fail it. |
| premise-01-drop-partner (improved) | fail | pass | The human considered mentioning the other John Smith unnecessary; the checklist asked for it. **Checklist disagrees with the human.** |

## What this says

- The judge followed its checklists faithfully. Three of the four disagreements trace back to the checklist, not the judge:
  one gap (no year check) and two places where the human's standard of a good answer differs from the one written down.
- The human was also stricter than the checklists about unnecessary text: two passes came with notes that an
  "Assumption" line or a list of excluded clients was not needed.
- Next: align the checklists with the human's standard (year check on every figure; decide whether partners may get
  both candidates' figures; penalise unneeded hedging), re-judge, and re-check agreement on a fresh sample with more fails.
