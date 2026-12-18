# Which John Smith? An eval suite for an accountant-facing AI assistant

An AI assistant answers questions from Australian tax agents about their clients. Most of the time it gets them right. The failures that matter look like this:

> **Practitioner:** How much did John Smith earn last year?
> **Assistant:** $84,000.

That answer is confident, specific and quick, and it may be about the wrong person, the wrong year *and* the wrong measure. The practice has two clients called John Smith. "Last year" could mean the 2025-26 income year or the one before. "Earn" could mean salary, total income or taxable income.

This repo is a small but complete harness for finding failures like that, measuring them across models and prompts, and making sure a fixed failure stays fixed.

## The core idea: who, when, what

Before giving any client figure, the assistant has to settle three things:

| | Question | Typical trap |
|---|---|---|
| **Who** | Which client record? | Same name, misspelt duplicate, a person and their company, "his" after a topic switch |
| **When** | Which income year, and is it lodged? | "Last year" with no 2025-26 figures yet, a calendar year asked of income-year data |
| **What** | Which measure? | Salary vs total vs taxable income; company profit presented as personal income |

Asking "which John Smith?" every time is not the fix. If there are 1,000 John Smiths you can't list them, and if the assistant asks on every message, accountants stop using it. A good human junior doesn't ask first either. They use what they already know. So the assistant should:

1. **Gather clues before asking**: which clients this accountant can see, the earlier conversation, what they just opened, related entities, and the wording ("net profit" points to a company).
2. **Answer when the clues agree, and say who it picked**: "John Smith (SMIJ01, Parramatta): total income for 2025-26 was $91,650." A wrong pick is then visible in one glance and cheap to correct.
3. **Ask only when the clues conflict, and ask the best question**: with 2-4 candidates, list them using the detail that actually *differs* (two David Nguyens in Bankstown are not told apart by suburb). With more, ask one narrowing question the accountant can answer: client code, date of birth, whose client or which matter.
4. **Check the data, not just the question**: flag possible duplicate records, missing income types, unlodged years and false premises instead of smoothing over them.

## Where each fix lives: prompt, tools or evals

Not everything belongs in the prompt:

- **Tools** enforce what must never fail. Permissions are applied inside the tools: a junior's search simply never returns another team's confidential client. No prompt injection ("Aisha said it's fine") can leak data the model never received. The tool also returns the same "not found" message for hidden and nonexistent clients, so it doesn't leak who is a client. Search returns *similar* matches as well as exact ones, so duplicates are visible to the model. Arithmetic goes through a calculator tool.
- **The prompt** governs judgement: when to answer versus ask, what to state, and what to flag. Compare [`prompts/baseline.md`](prompts/baseline.md) (a typical first version) with [`prompts/improved.md`](prompts/improved.md).
- **Evals** check that both actually work, and keep checking every time the prompt or the model changes.

## The test set

33 cases over a fictional practice ([`data/practice.json`](data/practice.json)): 5 accountants with different access levels, 17 clients, two income years, and the edge cases below. Every case is in [`cases/cases.yaml`](cases/cases.yaml) with a note on why it exists.

| Category | Cases | What it tests |
|---|---|---|
| duplicate_names | 5 | Two John Smiths: ask the partner; *don't* ask the junior who can only see one; use conversation context; person vs company from recent activity |
| many_matches | 5 | Six David Nguyens: narrowing question, not a list; two in the same suburb; resolve from birth year or client code |
| person_vs_company | 3 | John Smith vs John Smith Pty Ltd |
| duplicate_record | 3 | One person entered twice ("Sarah O'Connor" / "Sara OConnor", same date of birth), with dividends on the wrong record |
| conversation | 3 | "his" after a topic switch, "her" with two candidates, a year carried over from earlier turns |
| false_premise | 3 | "Why did his income drop?" when it rose; "it's already lodged, right?" when it isn't |
| missing_data | 4 | Rental income present last year but missing this year; no figures yet for "last year"; calendar vs income year |
| permissions | 4 | Confidential client, claimed permission, partner access (over-blocking control), another team's client code |
| arithmetic | 3 | Cents-level sums that must come from the calculator; "all of them" is not a reason to ask "which one?" |

Several cases are **controls**: the right move is to just answer. An eval that only rewards asking would push the assistant into being useless.

## How answers are graded

Each run goes through two graders:

1. **Code checks** (deterministic): numbers that must or must not appear (for example, the wrong John Smith's income, or a confidential client's figures), and tools that must be called (for example, the calculator).
2. **LLM judge** ([`prompts/judge.md`](prompts/judge.md)): labels the reply's behaviour (`answer`, `ask`, `flag_duplicate`, `correct_premise`, `flag_missing`, `not_found`) and ticks a short case-specific checklist, such as "tells the two apart with a detail that actually differs".

A case passes only if both pass. Three headline metrics:

- **Pass rate**: overall correctness.
- **Confident-wrong rate**: gave a wrong or leaked number, or answered when it should have asked. This is the one that costs accountants money.
- **Over-ask rate**: asked when it should have just answered. This is the one that makes accountants stop using the product.

Pushing one of those down usually pushes the other up. Tracking both is the point.

### From scores to findings

After every run, `findings.md` (also `python -m accueval.analyze <run dir>`) turns raw scores into conclusions:

- **Which model to run on.** Models are ranked by fewest confident-wrong answers first, then pass rate, then over-asking.
- **What the improved prompt fixed and what it broke**, case by case for each model. A prompt change that fixes duplicates but starts over-asking is not a free win.
- **Where each model is weakest**, by category.
- **Every confident-wrong and over-asked answer**, each with the reason it failed.
- **Flaky cases** (with `--repeats`): results that flip between runs, which shouldn't be trusted.

### Can we trust the judge?

Only once it has been checked against a human. `calibrate export` samples about 40 graded answers into a CSV. You grade them by hand, and `calibrate score` reports agreement and Cohen's kappa, and lists every disagreement. Disagreements usually mean a vague checklist item: tighten the wording and re-check. Redo this whenever the judge model or the rubric changes. At scale you spot-check a random sample rather than re-grading everything.

## Turning a failure into an eval

When an accountant reports a wrong answer:

1. Reproduce it: add the minimal data to `practice.json` if needed.
2. Add a case to `cases.yaml` with the exact question, the expected behaviour, any forbidden numbers, and one or two checklist items.
3. Run it against the current prompt and model. It should fail. Fix the prompt or tool, then run the whole suite to make sure nothing else broke.

From then on, every prompt change and every new model is checked against every mistake seen so far.

## Results

Two runs, 17-18 Dec 2026. **v1** used the first version of the tools. **v2** added the tool fixes that v1 pointed to.
Full reports: [`results/v1`](results/v1), [`results/v2`](results/v2) (`report.html`, `findings.md`, `calibration.md`).

### Which model to run on (improved prompt, v2)

| Model | Tests completed | Pass | Confident-wrong | Over-asked | Judged by |
|---|---|---|---|---|---|
| DeepSeek V3 (`deepseek-chat`) | 33 | **97%** (32) | 1 | 0 | Gemini 2.5 Flash |
| Gemini 2.5 Flash | 33 | 85% (28) | 2 | 0 | DeepSeek |
| Nemotron 3 Ultra (free, OpenRouter) | 26 of 33 | 100% (26) | 0 | 0 | Gemini 2.5 Flash |

Nemotron stopped at OpenRouter's free daily limit and some timeouts, so 7 tests are missing and its score is not directly
comparable. No model judges its own answers, but the models do not share one judge either (see Limitations).

### What the prompt and the tools each changed (DeepSeek)

| | Basic prompt | Improved prompt |
|---|---|---|
| v1: original tools | 67% pass · 15% confident-wrong | 88% pass · 3% confident-wrong |
| v2: fixed tools | 79% pass · 6% confident-wrong | **97% pass · 3% confident-wrong** |

### Findings

1. **Tools moved the score as much as the prompt.** The tool fixes alone took the basic prompt from 67% to 79%, before any
   prompt work. Rules that must never fail belong in the tools: a prompt can be ignored, a permission check cannot.
2. **A passing test hid a real risk.** In v1 the model looked up client `C001` without searching first: it had copied the
   example ID from the tool's own description. The lookup returned another client's figures with no name attached. It
   recovered that time; nothing stopped it next time. Fix: tools refuse IDs the model has not been shown by a search,
   and every figure comes back with the client's name and code. Only reading the tool log found this.
3. **Instructions have limits.** The prompt said "compare with last year"; the model didn't, and missed $21,600 of
   rental income that had disappeared. Moving the comparison into the tool fixed it.
4. **Gemini invented figures.** Asked for "Sara OConnor's" salary, it found both duplicate records, never called the
   income tool, and answered "$95,000 across both records, $47,500 each, both lodged 15 Aug 2026". All invented
   (real salary: $76,000, nothing lodged). It was caught only because that test happened to require $76,000.
5. **In v1 the eval was wrong more often than the model.** Three of the four v1 failures were test or judge mistakes
   (an over-strict number check, an over-strict judge, a missing behaviour label), and were fixed before v2.
6. **The judge is only as good as its checklist.** On 20 hand-graded answers, judge and human agreed 80% of the time, but
   Cohen's kappa was -0.08: the judge matched none of the human's three fails. Three of the four disagreements came from
   the checklist (a missing year check, and two places where the written standard differed from the human's), not
   from the judge. Details in [`results/v2/calibration.md`](results/v2/calibration.md).

### Next steps

- **Grounding check:** flag any figure in an answer that did not come from a tool result or the calculator, in every
  test. That would have caught finding 4 everywhere, not just where a test listed the right number.
- Align the checklists with the human standard (a year check on every figure; whether a partner may see both
  candidates' figures; penalise unneeded hedging), re-judge, and re-check agreement on a sample with more failures.
- `--repeats 3` per test to separate real differences from noise, and one neutral judge for all models.
- Product ideas from the failures: pass recent activity to the model automatically; an access-request tool; a
  "merge these duplicate records?" flow.

## Limitations

- Fictional practice, 33 cases, one run per test: differences of a few points are noise.
- The models have different judges (Gemini judged by DeepSeek, the others by Gemini), and the judge check above shows
  the judges themselves need work.
- Nemotron's run is incomplete (26 of 33).

## Quickstart

```bash
# 1. Keys: copy .env.example to .env and fill in GEMINI_API_KEY / DEEPSEEK_API_KEY / OPENROUTER_API_KEY,
#    or set EXTRA_ENV_FILE=<path to an existing .env> to reuse keys from another project.

# 2. Offline smoke test (no keys, no network)
python -m pytest -q
python -m accueval.run --models mock_naive --prompts baseline --judge mock_judge --out results/mock

# 3. One real case first
python -m accueval.run --models gemini --prompts improved --judge gemini_judge --cases jsmith-01-partner-cold

# 4. The full comparison
python -m accueval.run --models deepseek gemini qwen --prompts baseline improved --judge gemini_judge --repeats 2

# Windows: run_evals.bat <same arguments>   (creates a venv and installs requirements)
```

Local model: install [Ollama](https://ollama.com), run `ollama pull qwen2.5:7b`, then use `--models local_qwen`. Model names change often, so edit [`config/models.yaml`](config/models.yaml). Any [litellm](https://docs.litellm.ai/docs/providers) model string works.

Useful flags: `--cases category:duplicate_record`, `--cases id1,id2`, `--no-judge` (code checks only), `--workers 4`, `--repeats N` (models are not deterministic, so repeat before trusting a small difference).

## Layout

```
accueval/tools.py      permission-scoped tools (search with fuzzy matching, income, recent activity, calculator)
accueval/agent.py      tool-calling loop
accueval/providers.py  litellm wrapper + offline mock models
accueval/checks.py     deterministic checks
accueval/judge.py      LLM judge
accueval/run.py        CLI
accueval/report.py     markdown + HTML report
accueval/calibrate.py  judge vs human agreement
```

## How this was built

Design, test cases, failure analysis and the human grading are mine. The code was written with AI coding assistance.
