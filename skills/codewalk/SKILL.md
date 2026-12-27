---
name: codewalk
description: Record real runs of one section's workflows — existing code, a diff, or a prototype not written yet — and publish them as a puzzle page with recorded values in the code and a time-travel debugger. Use when the user asks for a codewalk.
argument-hint: "[codemap section prompt | path | diff-ref | idea to prototype]"
---

The user wants to *see* one section of code run, deeply. The page is a **puzzle**: each
workflow is one scroll, and a jigsaw flowchart beside it fills in one piece per step. Each
step shows its code, with the **key lines** of earlier steps kept above it and what each one
gave, so a name can be followed down the page. Nested calls sit on rails under the line that
waits for them. Every underlined name opens the value it held in the run; there is no values
table. Any step opens the **time-travel debugger** in the story's place, beside the puzzle —
step into, over, out, back, or to the next stop. The page replays a **recording** of one real
run, so what the user reads is what actually happened.

**Iron rule: project files change only at Step 10, on the user's "apply".** Everything
before writes to `<project>/.codewalk/<section>/`; `.codewalk/` is added to
`.git/info/exclude` on first use.

Scripts live in this skill's `scripts/` folder; `<skill>` below is this skill's directory.

**Needs pstack.** `<pstack>` is the newest pstack folder that this prints:
`ls -d ~/.claude/plugins/cache/*/pstack/*/ | sort -V | tail -1`. None → tell the user codewalk needs the pstack plugin, and stop. To run a
pstack skill, read `<pstack>/skills/<name>/SKILL.md` and follow it, mapping its Cursor names
with `<pstack>/docs/harness/claude-code.md`. The Skill tool refuses pstack skills.

## Vocabulary

- **Workflow** — one end-to-end path from an entry point until it leaves the target. Say
  *workflow*, not chain or flow.
- **Recording** — the JSON one run produces: frames, steps, changed variables.
- **Section** — the part of the codebase one page covers, named by a slug: one codemap
  section, or the target the user named. Its files live in `.codewalk/<section>/`.
- **Chapter** — one idea of a workflow, told in 1 to 7 walkthrough steps.
- **Stop** — where a walkthrough step is anchored in the recording: its call's first run of
  the step's lines ([page-format.md](references/page-format.md) has the rule). The debugger
  opens there, and "next stop" lands on every stop and every breakpoint call.
- **Piece** — one step's place in the puzzle: its `label`, its **key line** (the line later
  code depends on, usually the one that makes a name), and what that line `gave` in the run.
- **Staging** — `.codewalk/<section>/staging/<slug>/`, where prototype code lives before it is applied.

Rejected framings: the old *walk* (quiz-first) and *sweep* (chat trace) gears — a recording
shows real state, which neither could.

## Step 1 — Resolve the target

Fix one target, its branch, and its section slug:

| Branch | Argument | Code that runs |
|---|---|---|
| **section** | a codemap prompt: one section, its slug, entry points and files | the project as it is |
| **existing** | a path or symbol | the project as it is |
| **diff** | `HEAD`, a SHA, `A...B`, or nothing with a dirty tree | the project as it is |
| **prototype** | an idea, or code not yet in the project | staging — read [staging.md](references/staging.md) |

A codemap prompt fixes the target to that section alone: its entry points and its files.
Walk only that section; code it calls in other sections runs unwatched. Take the slug from the
prompt as given: codemap marks the section as walked by finding `.codewalk/<slug>/page.html`.
For any other branch, make the slug from the target's name in kebab-case (`upload-retry`).

Languages: Python, JavaScript, TypeScript. A target in any other language → tell the user
codewalk cannot record it, and stop.

**Done when:** one target, its branch, its slug, and every language it touches are named back
to the user in one line.

## Step 2 — Map the workflows

Run the pstack **how** skill on the target: "how does <target> work, end to end?". Save its
answer to `.codewalk/<section>/how.md`; it names the workflows here and the chapters in Step 7.

Trace the target's entry points (a section's listed entry points, exported functions, route
handlers, CLI commands, the functions holding a diff's changed lines) with the language
servers an editor uses:

```sh
uv run <skill>/scripts/trace_calls.py --root <project> --entry <path::Symbol> [--entry ...]
```

A workflow is one entry's trace, cut where it leaves the target. Two entry points whose
traces never share a function are two workflows. A trace cannot see a call chosen at run
time (dependency injection, event handlers, route tables, framework hooks): read those links
from the code and mark them. The prototype branch has no project code to trace yet, so read
the staged code.

**Done when:** `how.md` exists, every entry point belongs to exactly one workflow, and each
workflow lists its functions in call order with `file:line`, each link from a trace or
marked as read from the code.

## Step 3 — Confirm the workflows

Show the map — per workflow: its name, its entry point, and its functions in call order with
`file:line` — and ask the user to confirm it, or to merge, split, drop, or add workflows.
Redo Step 2 on their edits and show the map again.

**Done when:** the user has confirmed the map as shown.

## Step 4 — Pick each workflow's entry

1. A **test** that runs through the workflow: a pytest node id, or `<test file>::<test name>`
   for the project's vitest or jest.
2. None → write a **driver** in `.codewalk/<section>/drivers/<workflow>.{py,ts,js}` that calls the
   workflow's entry point with realistic inputs.

**Done when:** every workflow has an entry, and its kind (test or driver) is noted for Step 9.

## Step 5 — Gate the outside world

Runs are real by default. List every call in each workflow that writes to the outside world
— database writes, emails, payments, messages, file writes outside `.codewalk/` — and ask the
user, per call, real or fake. Fake only those the user picks, plus any service the run cannot
reach (no credentials, no network), and say which.

**Done when:** every outside-world write has the user's answer, and every fake is listed.

## Step 6 — Record

Run each entry with the project's own runtime, so its imports resolve:

```sh
<project python> <skill>/scripts/record_py.py <flags>   # Python 3.12+
node <skill>/scripts/record_js.mjs <flags>              # JS/TS, Node 22+

<flags> = --root <project> --watch <paths…> --entry <test | driver> \
          --out .codewalk/<section>/recordings/<workflow>.json
```

`--watch` is the target's files and folders: code outside them runs without being stepped
into, the way a debugger's "just my code" steps over libraries. The run waits while the
recorder prints, so timeouts and budgets can fire that would not unrecorded; the page shows
how much time the recorder added to each call. Add `--exact-values` (Python) to print every
value at every step instead of reusing unchanged ones: exact, but slower. A `.ts` driver runs through
the project's `tsx` when installed. A run that fails still records — the page shows where it
raised.

Check each recording's frames before Step 7: every frame's `start`–`end` must match the
function in the source file.

The recorder runs a test with the runner whose config is nearest above the test file (jest or
vitest, with that config), and inlines `@swc/jest` source maps itself; ts-jest and babel-jest
already do. A `--watch` path that does not exist is an error (exit 2); a passing run that
records 0 steps prints a warning naming the watched paths.

**Done when:** every workflow has a recording with at least one step, its frames' line
ranges match the source, and its exit status is noted.

## Step 7 — Write the walkthrough

Per workflow, first run the pstack **why** skill with the workflow's functions from Step 3 as
the code anchor: "why is <workflow> built this way?". Save its answer to
`.codewalk/<section>/why/<workflow>.md`. A `why` that gives a reason for the design comes
only from a finding there, and the text names its source (a commit, PR or ticket). No
finding → no such `why`. A `why` about a weakness the run showed needs no source. The
prototype branch has no history, so skip **why** there.

Then write `.codewalk/<section>/walkthrough/<workflow>.json` in the shape of
[page-format.md](references/page-format.md): the confirmed map from Step 3, the fakes from
Step 5, then the walkthrough as chapters — one chapter per idea, 1 to 7 steps each. A
section's workflows together take up to about 13 chapters. Each step is a line range with the
layered texts [captions.md](references/captions.md) gives (`title`, `gist`, `where`, `what`,
`run`, optional `why`), written for a reader new to the code, in Simplified Technical
English, with every term defined where it first appears. Give each step its piece: `label`,
`key` and `gave`, read from the recording, so the key lines down the page carry each name a
later step reads.

**Done when:** every workflow has a walkthrough, every chapter holds 1 to 7 steps, every range
lies inside a file its recording ran, every step has all the texts captions.md requires and a
`key` line inside its range whose `gave` matches the recording, and every design reason in a `why` names its source from `why/<workflow>.md`.

## Step 8 — Build

```sh
uv run <skill>/scripts/build.py --root <project> --title "<title>" --section <slug>
```

The build checks Step 7's walkthroughs and prints each step's anchor: its function, which
call of how many, the stop, and that call's arguments. Read each anchor against the step's
`run` text. When a step anchored to the wrong call (the first try where the step is about
the retry), add `"call": N` to the step and build again. It also hides secrets (secret-named variables and fields, key-shaped
strings, secret environment values), writes the home folder as `~`, and writes
`.codewalk/<section>/page.html`. The page shows the first 20,000 characters of each value; every
value in full goes to `.codewalk/<section>/texts.json`. JS and TS files need `node` and the
project's own `typescript` package, which finds the names the popups open. It fails over
14 MB; then narrow `--watch` and re-record.

**Done when:** the build exits 0, and every step's printed anchor is the call its text
describes.

## Step 9 — Publish

Publish `.codewalk/<section>/page.html` as an artifact, then tell the user, in chat:

- the link;
- every hidden variable the build printed — they may want more hidden before sharing;
- each workflow's entry kind (test or driver), and every fake.

**Done when:** all three are in the reply.

## Step 10 — Apply (prototype only, on the user's "apply")

Copy each staged file to its mirrored path in the project, then run the project's own
validation for those files.

**Done when:** every staged file is in place and validation passes — or its failures are
reported in full.
