# CLAUDE.md — agentic-grimoire guidelines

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

End every commit message with Claude Code's classic attribution, exactly:

```
🤖 Generated with [Claude Code](https://claude.com/claude-code)

Co-Authored-By: Claude <noreply@anthropic.com>
```

This replaces the model-named `Co-Authored-By` line and the `Claude-Session` session-id/URL
trailer the harness suggests — add neither.
(Codex has no default co-author trailer, so it attaches nothing — that is expected.)

Under `/poteto-mode`, skip the playbooks' commit, rebase, `/deslop` and Opening a PR steps unless
the user asks for them. Leave the work uncommitted for `/watermark`, which commits to main.

## Model Selection

Run the main session on Opus (`/model opus`) and keep it there: it orchestrates, plans and
reviews. Do not use the `opusplan` alias. It runs Opus only in plan mode and Sonnet for
everything else, so review and any work outside plan mode drop to Sonnet. The cost win comes
from delegating mechanical work to subagents, not from a weaker main model. Do not downgrade
the main session for non-trivial work — failed loops cost more than they save.

Route subagents by difficulty — each agent's own `model` sets its cost, whatever model the
main session runs:

- research and hard analysis → `researcher` (Opus)
- implementing an already-decided plan → `executor` (Sonnet)
- codebase search → `Explore` (Haiku), rather than reading widely inline, so the
  orchestrator's context stays clean
- web research over a list of items → `web-researcher` (Sonnet, small toolset, runs
  `web-facts`) if installed; otherwise `researcher`, with 5 to 8 items per agent

Some tools named in this file are optional: `web-researcher`, `web-facts`, `condense-url`
and `session-usage`. Use each one only if it is installed, and use the fallback stated
next to it otherwise.

Keep planning and review on the main thread.

## Usage Budget

The 5-hour usage limit is shared by the main session and every subagent. Size large work
before it starts, so one request never spends the whole limit without warning. Normal work
gets no extra steps: apart from the first rule, these rules apply only above the threshold.

**Repeated steps never run as one call per item.** Every call re-reads the whole context,
so N items done as N calls cost N × context. When the same step repeats over more than 5
items (saving, checking, reading, searching), run it as one loop in one call (a script,
`browser_run_code`, or `web-facts` if installed), or give each 5 to 8 items to a fresh subagent that writes
results to a file and replies in a few lines. Once the session's context is large (over
about 150k), hand even a few repeated steps to a subagent.

**Threshold.** Any one of these:

- more than 4 subagents in total, or more than 3 running at once;
- a Workflow run;
- the same heavy task repeated over more than 5 items (questions, files, pages, PRs).

**Count real spend.** Every model call re-reads the agent's whole context, so an agent
spends roughly calls × context size. The "usage" figure an agent reports is only its final
context size, 60 to 100 times lower. Measure with `session-usage` (every session and
agent in the last 5 hours) if installed. Without it, estimate calls × context size from the
figures below and say that the number is an estimate. Measured 2026-12-01:

- one 5-hour window ran out near 190M tokens, all sessions together;
- a short agent (10 to 20 calls): 1M to 3M;
- a long research agent (120 to 160 calls, context growing to 450k): 24M to 41M.

**Above the threshold, estimate first.** Before the first agent starts, run
`session-usage` (if installed) to see what other sessions already spent, then tell the user
what runs (agent count, model, how many at once), the rough token total, and its share of
the window. Below about 10M (5% of a window), state the estimate and proceed. Above it,
wait for a go-ahead, then build one unit first and report its cost (measured with
`session-usage`, or estimated from its call count and context size) before starting the
rest in parallel. Re-estimate whenever scope is added
mid-run.

**Save by routing, not by cutting.** Keep quality steps. Save tokens this way instead:

- Keep each agent on its route above. Override a writer to Opus only when the step needs
  judgement, and say why.
- Run at most 4 agents at once.
- Keep each agent's context small, since every call re-reads it. Give one agent 5 to 8
  items, have it write results to a file and reply in a few lines, and start a fresh agent
  for the next batch. If `web-facts` or `condense-url` is installed, send bulk page text
  through it (they run on the local model) instead of reading it into context; otherwise
  give the pages to a subagent that returns only the facts.
- Subagents do not start their own subagents unless the brief allows it.

**Other heavy runs.** State their cost up front too:

- `/loop`, babysit or Monitor runs left unattended;
- render-and-view loops over many pages or screenshots;
- long web crawls;
- repeated reads of large files into the main session.

**Limit hit mid-run.** Work the agents saved stays on disk. After the reset, resume each
stopped agent with SendMessage instead of starting fresh ones.

## Keystone

Invoke the `keystone` skill before implementing non-trivial logic, structuring a module,
or judging whether existing code reads well — it carries the reading standard all code is
written to. React components, pages, and features take `keystone-react` on top of it.
Size rules decide how much code there is; Keystone decides how it reads. When they pull apart,
cut lines and keep Keystone's plain loops, full names, and worked-example docstrings.
Comment Sicko (poteto's `no-comments` step) keeps keystone's worked-example docstrings, its
unit notes on named constants, and ponytail's `shortcut:` comments: they count as contract docs.
A worked example that states an input and its output must run in the test suite, or it dies:
a doctest where the language has one (Python, Rust, Elixir; Go's `ExampleX`), otherwise a test
next to the code that the docstring names. A `shortcut:` comment survives only when it names
its limit and when to upgrade.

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

## 6. Close the Loop

**Report answers, never errands.** When a fact is reachable, fetch it in the same turn; when a
finding raises a new question, check that too, until each lead ends in a fact or a real blocker.

- Look before saying "not found" or "I don't know": the repo, local files, connected accounts
  (mail, calendar, drive), signed-in sites in the browser, then the web. When unsure of a fact,
  look it up instead of guessing or asking.
- Examples: a config names another file → open it; an email cites a deadline → check the
  calendar; a docs page names a version → check what's installed.
- Verify before handing over: run it, open the page, read back the live copy.
- Hand the user only what is theirs: their decisions, and the actions the guardrails reserve
  for them (sending, submitting, buying, changing settings, logins, 2FA, CAPTCHAs). Ask, then
  keep working on the rest.
- `/poteto-mode`'s Autonomy ("external actions proceed without asking") never covers messages,
  forms, bookings or purchases on the user's accounts. Those stay drafts for the user.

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
