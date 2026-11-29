# Intake output repair plan

**Goal:** Repair the product's default generation budget and complete W1 Word export, then rerun the existing deidentified preparation request through the normal authenticated product API and deliver its complete Word document.

**Scope:** Preserve the existing working-tree edits. The relevant pre-change files are backed up under `.superpowers/sdd/2026-11-12-intake-output-fixes/baseline`. No real case material belongs in source, tests, or this plan. No deployment, push, or unrelated cleanup.

**Approach:** Fix the production generation and rendering paths rather than using a one-off transport override or manually rebuilding a successful-looking output. Keep the existing model, source request, completeness checks, and paid retry behavior. Use synthetic regression fixtures before implementation. Work in place with disjoint file ownership because the running local product depends on the current uncommitted source state.

## Tasks

- [x] Generation budget: default structured product generation to 32768 output tokens; allow validated configuration; preserve configuration on model override; record the actual budget; retain truncation rejection and one call per run.
- [x] Word export: preserve every field, all bilingual questions, source traces, known clues, and boundary notes; replace narrow six-column W1 output with readable full-width sections and working Word styles.
- [x] Preparation behavior: distinguish pre-interview wording from completed interview summaries; avoid contradictory W1 schema instructions; preserve source attribution and unconfirmed willingness; make staff roles, information sharing, joint-session conditions, and requested timing explicit.
- [x] Verification: scoped regression tests and independent review completed; unchanged deidentified request submitted through the authenticated API without runtime patches; all generated questions, field contents, notes, clue values, and boundary notes matched against Word; every final page rendered and inspected.

## Verification record

The main scoped suite passed 175 tests. After the final routing and compact-source layout edits, the affected preparation, clue-summary, Word, document-model and template suites passed 73 tests. Independent review found no blocking issue in the final budget, export, clue summary, or reviewed routing examples. A live normal API replay completed with the default 32768 budget, finish_reason=stop, complete structured output and a successful authenticated artifact download. The final document retains every generated bilingual question and source trace.

Staff responsibilities remain an item for the practitioner to establish from the actual service arrangement; the model must not invent missing professional roles. In use, establish those roles and the scope of sharing before parallel conversations, even though the generated timing outline repeats them near the end.

## Acceptance

- A normal API run uses the configured/default budget without monkeypatching.
- The result ends with finish_reason=stop and passes completeness and structured checks.
- Every generated question appears in the Word document, including English wording and XML-sensitive characters.
- Sources and uncertainty remain attached to third-party statements, without inventing the woman's preferences.
- Any proposed minute-by-minute schedule totals the requested duration.
- The final Word is visually readable and saved in the same product case history.
