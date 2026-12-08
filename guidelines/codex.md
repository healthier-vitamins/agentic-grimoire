# AGENTS.md — agentic-grimoire guidelines

Behavioral guidelines to reduce common LLM coding mistakes. Merge with project-specific instructions as needed.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

## Validation

Before finishing coding work, run the validation commands that match the changed scope
(project scripts first, else the installed tool directly):

- JS/TS: `lint`, `typecheck`, `format:check`, `test` scripts — or `npx eslint .`, `npx tsc --noEmit`, `npx prettier --check .`
- Python: `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright`, `uv run pytest`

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

Read `~/.claude/skills/keystone/SKILL.md` before implementing non-trivial logic, structuring
a module, or judging whether existing code reads well — it carries the reading standard all
code is written to. React components, pages, and features also take
`~/.claude/skills/keystone-react/SKILL.md`.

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

## Context7

Use the `context7` tool for library/framework/API documentation, setup, and configuration
steps. Do not rely on memory for library versions or APIs when verification is possible.

## Shell Tool Preferences

Prefer `fd` over `find` and `rg` over `grep`. If either is missing, say so and ask before installing.
