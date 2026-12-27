---
name: inspection
description: Check claims and business rules against the running app and database, then publish evidence and defects. Use only when the user names the inspection skill.
argument-hint: "[scope with a tally, or the work just finished]"
---

Goal: prove each Done claim against the real thing, and show the proof and every defect so the user can check both at a glance. Output: one report built from `report-template.html` in this folder, published as an artifact on every run and printed to PDF. Every explanation in it is in points.

## Exhibits

One **exhibit** per claim, followed by three points: **Claim**, **Look at** (the cell, row or spot on screen), **Verdict** (PASS, FAIL or PARTIAL).

**Screen exhibit.** A screenshot of the running app at the moment that proves the claim.

**Data exhibit.** Rows from the database, rendered as an image (an HTML table screenshotted with Playwright at 2x: the query in a box above, SQL keywords bold, a row-number column, `N rows` below), carrying:

- the query, above the rows
- the filter, stated in words: this run's row IDs, or the run window from start to end
- every reference the claim depends on resolved to a readable value: `orderId 8` also shows that order's item and owner
- JSON split into one column per key the claim uses
- an **Expected** column beside each checked field, naming its source (`buyerTeam`: expected `Sales`, from `user.team`); a mismatched cell is red
- expected and actual row counts
- before and after values, when the run changes existing rows

## Business rules

For claims that affect business behaviour, cite the applicable rule from the user's request, ticket, spec, policy or data dictionary. Derive expected outcomes independently of the implementation and its tests. Include a case for each condition and exception, even when the tally omits it. If no business rule applies, state why and continue with the other checks.

Vary one deciding input at a time in the real app. For a threshold, check just below, at and just above it. For field restrictions, use permitted test records with each protected field populated alone. Compare allowed and denied users. Inspect the full response body even on success, including values the screen hides. Check stored rows and exports separately when the rule covers them, subject to Database access below.

**Rule exhibit.** For each case, show the source, inputs, expected and observed results at each applicable layer. Use field names and presence or absence in place of sensitive values throughout the report. Mark a mismatch **FAIL**. List missing or conflicting requirements and untested cases under **Unproven** with the reason and the check that would settle them. Use **PARTIAL** for incomplete claims unless a failure already makes them **FAIL**. Reserve **PASS** for complete matches.

## Defects

The scope filter decides what an exhibit shows, never what gets checked. Sweep the whole run for defects:

- **Data**: for each table the run touched, row count before and after; rows in the run window that no claim accounts for; empty required fields, duplicates, references to missing rows; values that break a domain rule (a weekly job row for a week that has not ended).
- **Errors**: API and service logs in the run window (every error line and 5xx), the browser console, failed network requests.
- **Screen bugs**: wrong or broken display seen while taking screen exhibits (`Period: >> September 2026` with an empty first value).
- **Checks**: every failing lint, typecheck or test, with its output.
- **Gaps**: anything the plan, mockup or ticket asks for that the build lacks.
- **Edges**: for each input the run added or changed, try empty, missing (`null` and `undefined`), whitespace only, zero, negative, very large, long text with no spaces, HTML or script text, non-ASCII and currency symbols, max length + 1, and a double submit. For each screen the run touched, check 320 px wide, dark mode, the empty state, 50+ rows, and an error state from each backend it calls (401, 500, timeout). At each one, look for overflow (text clipped, overlapping or pushing the page sideways) and for a literal `undefined`, `null` or `NaN` on screen. Probe a parser or validator through code: one script runs a table of input and expected output, and each failing case becomes a test row.
- **Transitions**: for each setting, flag, role, signed-in user or data source that changes what a touched screen shows, including ones this run did not add: in one open tab, do an action, change the value through the app, wait for any job that starts, then repeat the same action next, moving only by in-app links, because a reload clears stale state. The result must match a fresh browser's. Also check a second tab left open across the change, and two changes in quick succession.
- **Idle connections**: for each call between services that reuses connections, find both sides' idle timeouts, including library defaults. The caller's must be shorter. If it is equal, longer or unknown, try to reproduce a failure with a local script that calls the service directly through the caller's client: call, wait, call again, with the wait in 1 ms steps from 10 ms before the server's limit to 10 ms after, 20 tries a step. The failing gap is a few milliseconds wide, so clean tries never clear it: without a failure, list it as Unproven with both timeouts.

A defect needs an exhibit from the running app, the database, the logs or a check command. A suspicion from reading code is **Unproven**: list it in the report with the code it points at and the repro that would prove it, and give it no severity and no New chat prompt.

Each defect gets its own exhibit (screenshot, rows, log lines or test output) and these points:

- **What**: the defect in one line.
- **Cause**: caused by this run, not caused by it, or unknown. Name the evidence. A cause another agent reported and you have not confirmed is unknown.
- **Severity**: blocks commit, wrong but harmless, or cosmetic.
- **New chat**: a prompt to paste into a new chat, naming the files, tables, row IDs or test, and the cause label.

Fixes for defects happen in those new chats, so this inspection stays a record of the run.

## Database access

- Local and worktree databases: read freely.
- Dev and UAT: ask once per run.
- Production and pre-production: never; list what you would have checked instead.
- Change settings only on local and worktree databases. Record each value in the baseline, restore it afterwards, read it back, and list it under Cleanup. Elsewhere, list the transition as not checked.

## Steps

1. **List claims.** Take the tally's Done and In progress rows, or the work just finished. Apply Business rules above. Done when: every claim has an ID and a planned exhibit type, and every applicable rule has its cases listed.
2. **Mark the baseline.** Before driving the app, record the start time, each log file's current length, and, for each table the run will touch, its row count and highest ID. Done when: every touched table and log has a baseline.
3. **Drive the real app.** First find which screen is live for this user: read the feature flags and settings that choose it (a version setting, an answer mode), and drive that screen. When the app is not running, start it with the project's run or verify skill, then drive it with Playwright. When it cannot start, stop the inspection and report BLOCKED with the start command and its error; a code read never stands in for the screen. Use real searches and real sign-ins; a mock only when the claim is about the mock, or to force an error state for Edges (label it in **How the app was run**). Take the screen exhibits; log every screen bug you see. Done when: every screen claim has its screenshot of the live screen, or the inspection is BLOCKED.
4. **Take data and rule exhibits.** Done when: every data claim has an exhibit and every rule case has evidence or an entry under Unproven.
5. **Sweep for defects.** Run every check in Defects. Done when: every Defects category is marked clean, listed with its defects, or not checked with the reason, and every defect has its exhibit and four points.
6. **Build and publish the report.** Copy `report-template.html` into the scratchpad, fill it with every screenshot embedded as a data URI so the page stands alone, and print it with Playwright: `page.pdf({ format: "A4", printBackground: true })`. Crop contact data and other sensitive fields out of every screenshot. Sections, in this order:
   1. Title (the epic or feature), in the heading and in `<title>`, then one sub line: branch, ticket, date, database, run start time, and whether any tracked file changed.
   2. Summary table: `# | Check | Result | Evidence`. Result is a PASS, FAIL or PARTIAL badge. Evidence is one sentence with the row IDs. The last row is `Edges | N probed, M failed`.
   3. Note boxes: **Bugs found** (green when none block, red otherwise); **How the app was run** (ports, extra servers started, flags set, what was real and what was mocked, the LLM model); **Rows added to the database by this check**.
   4. One section per claim, grouped in parts with a page break before each part: heading with its badge, one line on the expected behaviour, the exhibits each with a caption naming the table, filter or screen, then the points. Copied text goes in a clipboard box.
   5. Last part: **Deferred** (with the reason), **Deviations** from the plan, mockup or build report, **Defects** as a table `# | Finding | Cause | Evidence | Severity`, then the New chat prompts, **Unproven**, **Before you commit** (actions only the user can take), **CI/CD**, and **Cleanup** (servers started and stopped; stop only the ones you started, by process ID).

   Write the PDF to the scratchpad and open it with `xdg-open` (macOS: `open`). Publish the filled HTML as an artifact through the harness's own artifact publisher (Claude: the artifact tools; Codex: the `sites:sites` skill, with the HTML as `dist/index.html`; its deployment stays private), reading that publisher's guidance first. Give the artifact link and the PDF's full path in chat. Put the link in the tally's Evidence column for each inspected row; add each defect to the tally as a To do row. When the harness has no artifact publisher, say so in chat beside the PDF path. Done when: the artifact link is in chat (or the missing publisher is stated), the PDF opens, every screenshot is legible at A4 width, and the tally is updated.
