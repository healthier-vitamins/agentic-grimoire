---
name: inspection
description: Inspect finished work against the real app and database, and publish exhibits, one per claim, with a defect list of every bug, error and unexpected row the run found.
argument-hint: "[scope with a tally, or the work just finished]"
disable-model-invocation: true
---

Goal: prove each Done claim against the real thing, and show the proof and every defect so the user can check both at a glance. Output: one private artifact page. Every explanation on it is in points.

## Exhibits

One **exhibit** per claim, followed by three points: **Claim**, **Look at** (the cell, row or spot on screen), **Verdict** (Pass or Fail).

**Screen exhibit.** A screenshot of the running app at the moment that proves the claim.

**Data exhibit.** Rows from the database, rendered as an image, carrying:

- the query, above the rows
- the filter, stated in words: this run's row IDs, or the run window from start to end
- every reference the claim depends on resolved to a readable value: `searchHistoryId 8` also shows that search's query text and owner
- JSON split into one column per key the claim uses
- an **Expected** column beside each checked field, naming its source (`viewerDivision`: expected `ICT`, from `user.division`); a mismatched cell is red
- expected and actual row counts
- before and after values, when the run changes existing rows

## Defects

The scope filter decides what an exhibit shows, never what gets checked. Sweep the whole run for defects:

- **Data**: for each table the run touched, row count before and after; rows in the run window that no claim accounts for; empty required fields, duplicates, references to missing rows; values that break a domain rule (a weekly job row for a week that has not ended).
- **Errors**: API and service logs in the run window (every error line and 5xx), the browser console, failed network requests.
- **Screen bugs**: wrong or broken display seen while taking screen exhibits (`Period: >> September 2026` with an empty first value).
- **Checks**: every failing lint, typecheck or test, with its output.
- **Gaps**: anything the plan, mockup or ticket asks for that the build lacks.

Each defect gets its own exhibit (screenshot, rows, log lines or test output) and these points:

- **What**: the defect in one line.
- **Cause**: caused by this run, not caused by it, or unknown. Name the evidence. A cause another agent reported and you have not confirmed is unknown.
- **Severity**: blocks commit, wrong but harmless, or cosmetic.
- **New chat**: a prompt to paste into a new chat, naming the files, tables, row IDs or test, and the cause label.

Fixes for defects happen in those new chats, so this inspection stays a record of the run.

## Database access

- Local and worktree databases: read freely.
- Dev and UAT: ask once per run.
- Preprd and prd: never; list what you would have checked instead.

## Steps

1. **List claims.** Take the tally's Done and In progress rows, or the work just finished. Done when: every claim has an ID and a planned exhibit type.
2. **Mark the baseline.** Before driving the app, record the start time, each log file's current length, and, for each table the run will touch, its row count and highest ID. Done when: every touched table and log has a baseline.
3. **Drive the real app.** Use real searches and real sign-ins; a mock only when the claim is about the mock. Take the screen exhibits; log every screen bug you see. Done when: every screen claim has its screenshot.
4. **Take data exhibits.** Done when: every data claim has an exhibit.
5. **Sweep for defects.** Run every check in Defects. Done when: every touched table, log, the console and the check commands are each marked clean or listed with their defects, and every defect has its exhibit and four points.
6. **Publish.** One artifact page, in this order:
   1. Summary: `Claim | Verdict | Exhibit`, then `Defect | Cause | Severity`.
   2. **Before you commit**: actions only the user can take (regenerate a client, restart a server, split unrelated changes).
   3. Claim exhibits, in claim order.
   4. Defect exhibits, worst severity first.
   5. **Deferred**: items left out on purpose, with the reason.
   6. **Rows this run added**: every test row, so the user knows what to keep or clear.

   Put the page link in the tally's Evidence column for each inspected row; add each defect to the tally as a To do row. Done when: the page is published, its link is in chat, and the tally is updated.
