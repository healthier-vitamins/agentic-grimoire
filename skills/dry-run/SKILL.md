---
name: dry-run
description: Show every change a piece of work would make, as tables the user approves before any code is written.
argument-hint: "[scope with a tally, or a request]"
disable-model-invocation: true
---

Goal: the user checks the plan matches what they want before development starts. A **dry run** lists each change as if made, and makes none of them. It comes after `/tally`: the tally says what exists, the dry run says what will change.

## The dry run

Shown in chat, in this order:

1. **Goal**: the user's goal in one sentence, in your words.
2. **Steps**: `# | Tally ID | Change | Files or surface | Check | Needs you?`
   - Change: what is different afterwards, in plain words.
   - Files or surface: real paths you have opened, or `new: <path>`; a screen, table or endpoint by its name.
   - Check: the command, test or exhibit that proves the step, so each step ends in something runnable.
3. **Decisions**: each question only the user can settle, with your recommended answer.
4. **Left out**: every row that is not Done and is not in Steps, with the reason.
5. **Risks**: data changes, migrations, anything the project's CLAUDE.md says to raise before implementation.

## Steps

1. **Load the tally.** Read the scope's tally file; with no tally, run `/tally` first. A plain request with no scope becomes new To do rows. Done when: every not-Done row is in Steps or in Left out.
2. **Look up each step.** Open the files each step touches and read the conventions they follow. Done when: every Files cell names a path you opened, or `new:`.
3. **Show and stop.** Render the dry run and end the turn. Write no code until the user approves. When the user edits rows, show only the changed rows again. Done when: the user approves.
4. **Record.** Set approved rows to Planned in the tally file, with the dry run's step numbers in Next step. Done when: the tally file matches the approved Steps.
