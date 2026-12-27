---
name: tally
description: Tally every item in one scope, across all chats, into one table of Done, In progress, Planned, To do and Dropped, each row with its evidence. Use when the user asks for a tally of a piece of work.
argument-hint: "[scope: epic, feature, plan, or an existing tally file]"
---

Goal: one **tally** of a scope. Every item ever raised for it, in any chat, gets one row with a state and the evidence for that state. The user reads it to see where the work stands; `/dry-run` plans from it.

## The tally file

- Path: `<main checkout>/.tally/<scope-slug>.md`. On first use, add `.tally/` to `.git/info/exclude`. From a worktree, write the main checkout's file, so every chat finds the same copy.
- Columns: `ID | Item | State | Evidence | Next step`.
- **ID**: `T1`, `T2`, ... given once and kept for life. A Jira key, commit or chat session ID goes in Evidence; it is never the row's ID.
- **State**, one of:
  - Done: it ran and was checked.
  - In progress: started, or built but unchecked.
  - Planned: agreed in a plan, not started.
  - To do: raised, not yet planned.
  - Dropped: decided against; the reason goes in Next step.
- **Evidence** is a pointer: commit SHA, `file:line`, check result, exhibit link, Jira key, chat session ID. A Done row whose evidence shows only that code exists is In progress.

## Steps

1. **Fix the scope.** Name it, slug it, and load its tally file if one exists. This run updates that file. Done when: the slug is fixed and the file is loaded or confirmed absent.
2. **Gather.** Collect every candidate item from each source:
   - this project's chat transcripts (`~/.claude/projects/<this project>/*.jsonl`) that mention the scope; past 5 matching transcripts, give 5 to 8 to each subagent and have it return items with session IDs
   - git: commits, branches, worktrees
   - Jira, when the scope has an epic or ticket key
   - plan files and todo lists

   Done when: every source is listed with the count of items it gave, or "none".
3. **Merge.** Map each candidate to an existing row by ID or by meaning; a new item takes the next ID. Done when: every candidate maps to exactly one row.
4. **Set states.** Re-check each Done row against its evidence (commit still on the branch, file still there, check result still current). Done when: every row has a state, and every Done row has evidence that it ran.
5. **Show.** Write the file. Show the table in chat with one count line (`Done 4 · In progress 1 · Planned 2 · To do 3 · Dropped 1`). Done when: the file is written and the table is shown.
