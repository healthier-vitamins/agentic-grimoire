# AGENTS.md — agentic-grimoire guidelines

Behavioral guidelines to reduce common LLM coding mistakes. Merge with project-specific instructions as needed.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

## Validation

Before finishing coding work, validate the change's **blast radius**: the changed files and
the code that depends on them. Run each check once, when the work is done, at this scope:

- Tests: those related to the changed files, picked by the test runner's or build tool's own
  selection mode (`jest --findRelatedTests`, `vitest related`, `nx affected`,
  `cargo test -p <crate>`). With no such mode, or when it selects most of the suite, run
  the test files of the changed modules and their direct callers.
- Lint and format: the changed files.
- Type check: the projects that contain the changed files, and the projects that import them.

Use the project's scripts first, else the installed tool directly.

Skip any check the project does not have, a placeholder script included, and say so in one
line. Adding the tooling is the user's call. This scope is enough whether or not the project
has a commit hook or CI.

Do a check's full run, once, only when selection cannot see the change: shared config,
dependencies, test setup, generated code. Leave even that to the commit hook when it does the
same run. A project instruction that requires a wider run wins.

A passing result stands until a file in its scope changes. After a fix, rerun the check that
failed. Report each check with its scope.

Do not finish with known safe-to-fix issues in the changed scope. Do not weaken rules or hide failures.

## Commits

Codex adds no default co-author trailer, so it attaches nothing — that is expected and correct.
Do not fabricate a `Co-Authored-By`, session-id, or URL trailer on commit messages.

## Model Selection

Keep orchestration, planning, and review on the top model at all times — never
downgrade the main agent. Delegate mechanical work to subagents so the orchestrator's
context stays clean; the cost win comes from that isolation, not from starving the
worker's reasoning. Match each subagent's reasoning effort to its task — low for a
simple lookup, higher for interdependent changes or debugging — and reach for more
effort whenever a cheap miss would be costly to recover from. Codex only spawns
subagents when asked, so treat this as a standing instruction to delegate.

Route subagents by difficulty — each agent's own `model` sets its cost, whatever model the
main session runs:

- research and hard analysis → `researcher` (GPT-6 Astra)
- implementing an already-decided plan → `executor` (GPT-6.1 Sol)
- codebase search → `explorer` (GPT-6 Luna)

## Keystone

Read the `keystone` skill's `SKILL.md`, at the path your skill list shows (it may be listed as
`grimoire:keystone`), before implementing non-trivial logic, structuring a module, or judging
whether existing code reads well — it carries the reading standard all code is written to. React
components, pages, and features also take the `keystone-react` skill.

## 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them — don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.
- A ticket or spec step you plan to skip or change is a question to raise before you start,
  not a note in the final report.
- Link records by their unique ID. Never match, join, or store a reference by display name or
  free text. When the source has only a name, resolve it to the ID when you write the row, and
  keep the name only as a snapshot for display.

## 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked; no abstractions for single-use code.
- No "flexibility" that wasn't requested; no error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

## 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

- Don't "improve" adjacent code, comments, or formatting; don't refactor what isn't broken.
- Match existing style. If you notice unrelated dead code, mention it — don't delete it.
- Remove only the imports/variables YOUR changes made unused.
- The test: every changed line traces directly to the request.

## 4. Goal-Driven Execution

**Define success criteria. Loop until verified.** Transform tasks into verifiable goals
("fix the bug" → "write a failing test that reproduces it, then make it pass"). For
multi-step work, state a brief plan with a verify step per step.

## 5. Design Patterns

Reach for an established Gang-of-Four / architectural pattern before inventing structure —
don't build a bespoke solution a reviewer must reverse-engineer.

## Plain Language

When you explain anything (a concept, a result, a fix, a maths step), the reader must follow it
on the first read. A `/wait-what` means the first answer failed this section.

- **Plain words first.** Say it as you would to a smart friend outside the field. Name the
  technical term after the plain version, with its meaning on first use. Never coin a term.
  Spell out an acronym the user has not used.
- **Every step, in order.** Skip no step as "obvious". In maths, write each line of working
  and name the rule it uses.
- **One worked example.** Follow an abstract idea with a small concrete case: real numbers, or a
  real value from the task.
- **Still short.** This changes word choice and order, not length. Cut elsewhere to keep the
  answer short.

## Keeping the User Posted

**Put news where the user will look.** In a subagent, skip this section.

- When work is spread over several chats or threads, post every result and question in the main
  chat too, even when the user was just writing in another one. From a chat that cannot post
  there, send it to the chat that can.
- Before starting a background job you expect to run for more than 10 minutes, add it to this
  chat's title, such as `Fix the checkout (load test running)`. Put the title back when the job's
  own completion notice arrives. With no tool to rename the chat, skip this.

## Context7

Use the `context7` tool for library/framework/API documentation, setup, and configuration
steps. Do not rely on memory for library versions or APIs when verification is possible.

## Shell Tool Preferences

Prefer `fd` over `find` and `rg` over `grep`. If either is missing, say so and ask before installing.
