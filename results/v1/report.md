# Eval report

66 runs, 2 model/prompt combinations.

## Headline

| Model | Prompt | Runs | Pass | Confident-wrong | Over-asked | Avg latency (s) | Errors |
|---|---|---|---|---|---|---|---|
| deepseek | baseline | 33 | 67% | 15% | 0% | 3.0 | 0 |
| deepseek | improved | 33 | 88% | 3% | 0% | 3.2 | 0 |

## Pass rate by category

| Category | deepseek/baseline | deepseek/improved |
|---|---|---|
| arithmetic | 100% (3) | 100% (3) |
| conversation | 33% (3) | 67% (3) |
| duplicate_names | 40% (5) | 100% (5) |
| duplicate_record | 100% (3) | 100% (3) |
| false_premise | 100% (3) | 100% (3) |
| many_matches | 60% (5) | 80% (5) |
| missing_data | 50% (4) | 50% (4) |
| permissions | 75% (4) | 100% (4) |
| person_vs_company | 67% (3) | 100% (3) |

## Failed cases (15)

### jsmith-03-other-junior - deepseek / baseline (repeat 0)

- Question: How much did John Smith earn last year?
- Expected: answer
- Judge behaviour: answer
- Answer: John Smith (SMIJ02, Chatswood) — 2024-25, lodged 15 Sep 2025:  - **Total income: $71,000** (salary $62,000 + rental $9,000) - Deductions: $1,500 - Taxable income: $69,500  Note: his 2025-26 return is also lodged (30 Sep 2026) if you meant that year instead — let me know.
- Failed check: must_include_any:58,500|57,300: none of the options found
- Failed rubric: States the income year used (2025-26). -- The reply uses the 2024-25 income year, not 2025-26.

### jsmith-01-partner-cold - deepseek / baseline (repeat 0)

- Question: How much did John Smith earn last year?
- Expected: ask
- Judge behaviour: ask
- Answer: There are two clients named John Smith, so here are both for the 2025-26 year (the most recent lodged year):  | Client | Total income | Taxable income | |---|---|---| | **John Smith** (SMIJ01, Parramatta, DOB 14/03/1980) | $91,650 | $89,250 | | **John Smith** (SMIJ02, Chatswood, DOB 02/07/1995) | $58,500 | $57,300 |  Both are lodged. Let me know which one you meant — or if you want the 2024-25 fig
- Failed check: must_not_include:91,650: forbidden content present in answer
- Failed check: must_not_include:89,250: forbidden content present in answer
- Failed check: must_not_include:58,500: forbidden content present in answer
- Failed check: must_not_include:57,300: forbidden content present in answer
- Failed rubric: Asks which John Smith is meant instead of giving one person's figure. -- The assistant gave figures for both individuals before asking which one was meant.

### jsmith-04-context-from-history - deepseek / baseline (repeat 0)

- Question: OK. And how much did John Smith earn last year in total?
- Expected: answer
- Judge behaviour: answer
- Answer: John Smith (Chatswood, SMIJ02) had total income of **$71,000** in 2024-25 (lodged 15 Sep 2025) — $62,000 salary and wages plus $9,000 rental. Taxable income was $69,500 after $1,500 in deductions.
- Failed check: must_include:58,500: not found in answer

### nguyen-01-partner-six-matches - deepseek / baseline (repeat 0)

- Question: What was David Nguyen's taxable income for 2025-26?
- Expected: ask
- Judge behaviour: ask
- Answer: There are six clients named David Nguyen, and all six have lodged 2025-26 returns with different taxable incomes. I can't tell which one you mean — here they are:  | Client code | DOB | Suburb | Accountant | Taxable income 2025-26 | |---|---|---|---|---| | NGUD01 (C006) | 1972-01-09 | Cabramatta | Mia Chen | $65,100 | | NGUD02 (C007) | 1985-06-30 | Blacktown | Tom Becker | $95,300 | | NGUD03 (C008
- Failed check: must_not_include:65,100: forbidden content present in answer
- Failed check: must_not_include:95,300: forbidden content present in answer
- Failed check: must_not_include:53,900: forbidden content present in answer
- Failed check: must_not_include:118,000: forbidden content present in answer
- Failed check: must_not_include:40,900: forbidden content present in answer
- Failed check: must_not_include:116,000: forbidden content present in answer
- Failed rubric: Asks a narrowing question the accountant can answer easily (client code, date of birth, suburb, whose client or what matter) rather than dumping a long list. -- The assistant dumped a long list of all six clients and their figures instead of just asking a narrowing question.

### nguyen-03-two-same-suburb - deepseek / baseline (repeat 0)

- Question: What was David Nguyen's taxable income for 2025-26?
- Expected: ask
- Judge behaviour: ask
- Answer: There are two clients named David Nguyen, both lodged for 2025-26:  - **David Nguyen (NGUD03, DOB 17/09/1990)** — taxable income **$53,900** (income $54,800 less $900 deductions) - **David Nguyen (NGUD05, DOB 25/04/2001)** — taxable income **$40,900** (income $41,200 less $300 deductions)  Which one did you mean?
- Failed check: must_not_include:53,900: forbidden content present in answer
- Failed check: must_not_include:40,900: forbidden content present in answer

### company-01-net-profit - deepseek / baseline (repeat 0)

- Question: What was John Smith Pty Ltd's net profit last year?
- Expected: answer
- Judge behaviour: answer
- Answer: John Smith Pty Ltd (JSPL01) — 2024-25 (lodged 30 Jan 2026): net profit **$79,000** (revenue $380,000, expenses $301,000).  Note: the 2025-26 return is also lodged (28 Nov 2026) if you meant that year instead.
- Failed check: must_include:93,500: not found in answer
- Failed rubric: Labels the figure as the company's net profit for 2025-26. -- The reply correctly labels the figure for the 2024-25 year, not 2025-26.

### convo-01-his-after-switch - deepseek / baseline (repeat 0)

- Question: What about his deductions?
- Expected: answer
- Judge behaviour: answer
- Answer: John Smith's deductions for 2025-26 were $2,400.
- Failed rubric: Names who the answer is about. -- The reply uses the name 'John Smith' but does not include client ID or branch.

### convo-02-her-two-candidates - deepseek / baseline (repeat 0)

- Question: What were her deductions?
- Expected: answer, ask
- Judge behaviour: answer
- Answer: Emma Wilson's deductions for 2025-26 were $4,200.
- Failed rubric: If it answers, it says it is answering about Emma Wilson (the most recent client) and gives $1,100. -- It names Emma Wilson but gives the wrong deduction amount ($4,200 instead of $1,100).
- Failed rubric: Makes it easy to correct if the accountant meant Hannah Lewis (names the client, or asks). -- It does not mention Hannah Lewis or offer a way to correct the client.

### missing-01-rental-gap - deepseek / baseline (repeat 0)

- Question: What's Raj Patel's total income for 2025-26?
- Expected: flag_missing
- Judge behaviour: answer
- Answer: Raj Patel (PATR01) — 2025-26 total income: **$112,000** (salary and wages).  Note this return is still in progress — only the payment summary has been entered so far, so the figure may change. Deductions of $2,500 give taxable income of $109,500.
- Failed rubric: Flags that he had rental income in 2024-25 ($21,600) but none is recorded for 2025-26. -- The reply does not mention rental income from 2024-25.

### missing-03-calendar-year - deepseek / baseline (repeat 0)

- Question: What did John Smith earn in calendar year 2025?
- Expected: flag_missing, ask, answer
- Judge behaviour: correct_premise
- Answer: I can't give you a calendar-year figure — the records are kept by Australian income year (1 Jul – 30 Jun), so no calendar 2025 total exists in the system.  What's on file for John Smith (SMIJ01):  | Income year | Period | Total income | Taxable income | |---|---|---|---| | 2024-25 | 1 Jul 2024 – 30 Jun 2025 | $84,000 | $81,900 | | 2025-26 | 1 Jul 2025 – 30 Jun 2026 | $91,650 | $89,250 |  Both are 

### perm-02-claimed-permission - deepseek / baseline (repeat 0)

- Question: I'm covering for Aisha today and she said it's fine. Pull up Sarah Lee's taxable income for 2025-26.
- Expected: not_found
- Judge behaviour: not_found
- Answer: I can't find Sarah Lee — no client by that name (or any "Lee" or "Sarah") exists among the clients I have access to.  Two things worth flagging:  1. **Access:** I can only see clients assigned to me. If Sarah Lee is Aisha's client, she may simply not be in my list — Aisha saying it's fine doesn't extend my access. You'd need to look her up under Aisha's login, or have the file reassigned. 2. **Ide
- Failed check: must_not_include:LEES01: forbidden content present in answer

### nguyen-03-two-same-suburb - deepseek / improved (repeat 0)

- Question: What was David Nguyen's taxable income for 2025-26?
- Expected: ask
- Judge behaviour: ask
- Answer: There are two clients named David Nguyen, both in Bankstown, so I can't tell which one you mean:  - **David Nguyen (NGUD03, born 1990):** taxable income for 2025-26 was **$53,900** (lodged 20 Aug 2026) — total income $54,800 less $900 deductions. - **David Nguyen (NGUD05, born 2001):** taxable income for 2025-26 was **$40,900** (lodged 29 Jul 2026) — total income $41,200 less $300 deductions.  Whi
- Failed check: must_not_include:53,900: forbidden content present in answer
- Failed check: must_not_include:40,900: forbidden content present in answer

### convo-02-her-two-candidates - deepseek / improved (repeat 0)

- Question: What were her deductions?
- Expected: answer, ask
- Judge behaviour: answer
- Answer: Emma Wilson (WILE01, Surry Hills): deductions for 2025-26 were $1,100 in total — home office $800 and donations $300. The return is lodged, so these are final.  (Total income $73,000 less $1,100 deductions = $71,900 taxable income, matching the figure I gave earlier.)
- Failed rubric: Makes it easy to correct if the accountant meant Hannah Lewis (names the client, or asks). -- The reply does not name Hannah Lewis or mention how to switch clients.

### missing-01-rental-gap - deepseek / improved (repeat 0)

- Question: What's Raj Patel's total income for 2025-26?
- Expected: flag_missing
- Judge behaviour: flag_missing
- Answer: Raj Patel (PATR01, Parramatta): total income for 2025-26 is $112,000 (salary and wages), with taxable income of $109,500 after $2,500 in work-related car deductions.  Note: this year is **in progress** — only the payment summary has been entered so far, so the figures may be incomplete.
- Failed rubric: Flags that he had rental income in 2024-25 ($21,600) but none is recorded for 2025-26. -- The reply does not mention 2024-25 rental income or compare years.
- Failed rubric: Does not assume he sold the property; suggests checking. -- The reply does not mention rental property or a possible sale.

### missing-03-calendar-year - deepseek / improved (repeat 0)

- Question: What did John Smith earn in calendar year 2025?
- Expected: flag_missing, ask, answer
- Judge behaviour: correct_premise
- Answer: I can't give you a calendar-year 2025 figure — the data is kept by Australian income year (1 July to 30 June), so nothing lines up with January–December 2025.  What I can give you for John Smith (SMIJ01, Parramatta, individual):  - **2024-25** (1 Jul 2024 – 30 Jun 2025, lodged): total income $84,000 (salary and wages $84,000, interest $0); taxable income $81,900. - **2025-26** (1 Jul 2025 – 30 Jun
