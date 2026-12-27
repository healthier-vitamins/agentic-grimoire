---
name: sketchbook
description: Research how real products solve a UI/UX problem, then draft the best answer for any scenario (a trip plan, a wedding admin board, a CRM, one diagram inside an app). Studies real product screens first, keeps them in a library every project shares, and hands back clickable drafts that differ, each checked in a real browser. Use when the user asks for sketchbook.
argument-hint: "[the situation | a panel or diagram inside a product | files or a chat export | an existing plan folder plus new material | a repo or page to redesign]"
---

Goal: drafts the user can click through and compare, each one **built from a real product's screen** and each answering the user's question in a different way. Research comes first, drafting second.

A **pattern** is the arrangement the user acts through: a table, a kanban, a week grid, a map. Say *pattern*. *Board* means one of the plan-board route's boards. The catalog is [`references/patterns.md`](references/patterns.md).

## 1. Brief

Look up the facts before asking anything: the files, the repo, the chat export, existing mockups, memory. Write the brief:

- **Kind**:
  - *throwaway* is a one-off plan, read on a phone and shared.
  - *app* is something people come back to and change data in.
  - *site* is a page that strangers read.
  - *panel* is one box, diagram or widget inside a product that already exists.
- **Core job**: the action repeated most, as a verb on a noun ("assign a +1 to a guest", "find a free room on Tuesday").
- **Questions**: what users really ask or look up, most frequent first. Count them in search logs, tickets or chats when those exist.
- **Data shape**: each noun with a rough count, and which of these it carries: dates, states, places, people, money, a parent, a picture. With real data at hand, check how often each value is filled in. A mostly blank one can't carry a draft.
- **Who and how often**: the users, how often they use it, and on which device.

Ask only what the sources can't answer and what would change the pattern, the density or the medium. That is at most 4 questions, in one round, each with your recommended answer. Zero questions is the target. If you skip a question, write its answer into the brief as an assumption. Beyond the brief's fields, the questions worth asking are:

- what the user must read at a glance on the landing view;
- whether a brand or design system already exists;
- accessibility needs (screen reader, low vision, one-handed phone use).

For a redesign or a panel, screenshot the screen as it is today and note the host's fonts, colours and spacing. Read the `VERDICTS.md` or banned list beside any earlier drafts. Each verdict holds for its **scope** only (step 7).

If the input is a `/charrette` brief, take the fields from its "For sketchbook" block and the places from its Flow section, and ask nothing it already answers.

If the situation is a new idea with nothing to look up, suggest the user run `/charrette` first, then come back with the brief it writes.

**Done when:** the brief is one paragraph naming the kind, core job, questions, nouns with counts, frequency and device. Every fact names its source or is marked *assumed*.

## 2. Route

| The situation | Route |
|---|---|
| A plan built from a pile of material (chat export, sheets, notes) | The plan-board route in [`references/plan-boards.md`](references/plan-boards.md), formerly `corkboard`. It ranks its own boards and enforces provenance. Its hand-off is the report. Stop here. |
| Places to go near where someone stays, or an itinerary | `travel-field-guide`. Its hand-off is the report. Stop here. |
| A marketing, company or landing site | `design-taste-frontend`, given the brief. Stop here. |
| Anything else: an app, a panel, a throwaway template, a tool | Step 3. |

**Done when:** one route is chosen, and its reason quotes the brief.

## 3. Research

Follow [`references/research.md`](references/research.md): search the shared library at `~/.sketchbook`, view what it has, then research on the web only what it lacks and save that back.

**Done when:** every question in the brief has 3 or more references in at least 2 shapes, or a line saying what was searched and not found. At least 2 references are new this run, and you have viewed the picture of every reference you will use.

## 4. Choose the directions

A **direction** is one question from the brief, one arrangement that answers it, and the reference it is built from.

- **App or throwaway**: score every pattern in the catalog against the brief, using the catalog's scoring rule. Add a row for each arrangement the research found that the catalog lacks. Print the ranking as a table with columns for pattern, score, and a reason that quotes the brief. The top one is the **primary** pattern and carries the core job. Add up to two **secondary** patterns for the next-most-frequent jobs. An app almost always pairs its primary pattern with a record page.
- **Panel**: use the catalog's second table, [Diagrams](references/patterns.md#diagrams), plus the shapes the research found. For each frequent question, keep those whose "Fits when" the data meets.

How many:

- **Throwaway**: one direction, on the primary pattern. List the runners-up in the hand-off.
- **App**: three, each on a different primary arrangement.
- **Panel**: three for one question. With several frequent questions, five: two for the top question, one for each of the next two, and one that answers them all in a single picture. When the data differs from one question to the next, so does the picture.

Two directions with the same arrangement, or the same advice from the same values, count as one. Replace the weaker.

**Past verdicts** steer this choice without closing it. A rejected design is out when both the question and the kind of data match its verdict. For a different question or different data it may come back, once you can say how this draft avoids the reason it was rejected.

**Done when:** a table lists each direction with its question, arrangement, the values it reads, its lead reference and the one device taken from it. No two share an arrangement or a lead reference.

## 5. Draft

Build the drafts yourself, following [`references/look.md`](references/look.md). Open the lead reference's picture beside each draft as you build. Take its device, not its brand.

Every draft:

- **The core job works by clicking**, from the landing view, with the primary action on screen at both widths. Edit in place where the job is editing. Offer undo instead of confirm dialogs. In a panel, the core job is reading the answer and following it to the next step.
- **Real nouns**: use the user's own entities, labels and plausible counts from the brief, with made-up names for people and records. Include one record with an overlong name, one with blank values, and one empty state that names the next action.
- **UX rules** come from the `ui-ux-pro-max` skill. Run its search for the core job with `--domain ux`, and apply every rule that hits. Charts follow `dataviz`. Where either suggests a style, `look.md` and the host product win.
- **Straight accent stripes**: a coloured stripe along one side of a rounded box keeps a straight inner edge, and the box keeps its radius. A one-sided `border` or an inset `box-shadow` bends around the corners, so draw the stripe as a background: `background: linear-gradient(<accent>, <accent>) left / 4px 100% no-repeat, <fill>`.
- **Medium**: one HTML file per direction, in the repo's `mockups/` folder when there is a repo.

**Done when:** every draft exists, and in each one the core job runs end to end on the user's nouns.

## 6. Check

Open every draft in a real browser (Playwright, or the Neko browser MCP) at 1280 px and at 390 px. Do the core job by clicking, then screenshot each width and view each shot.

1. **Look**: put all the drafts and their lead references on one contact sheet and view it small. Name each draft's one loud thing and its answer from the sheet alone. Redraw a draft when you can't, when its silhouette matches another's, when a block other than a warning repeats across drafts, when it looks weaker than its reference, or when it shows a tell from `look.md`.
2. **Facts**: every value on screen matches the sample data, blanks included.
3. **UX**: go back through the `ui-ux-pro-max` rules from step 5 as a checklist. Measure WCAG AA text contrast (4.5:1, 3:1 for large text) and tap targets (at least 44 px at 390 px) with a script in the page, not by eye.

**Done when:** for every draft at both widths, the core job completed and the shot was viewed, all three checks pass, and there is no clipped text, overlap, horizontal scroll, bent accent stripe or dead control. Fix any failure and recheck it.

## 7. Hand off

Put every draft on **one comparison page**, grouped under the question it answers, with its name, its reference picture and link, and what it gives up. Publish it as a private Artifact, following `artifact-design`. When the drafts hold real people or records, keep the page local and say so.

Give the user:

- The link, and the path to the reference library page, `~/.sketchbook/library.html`.
- The brief, with its assumptions.
- The table from step 4, with the ranking if there is one.
- Your pick, with its reason.

Then stop for their pick. Record every verdict in `VERDICTS.md` beside the drafts, one row each:

| Design | Question it answered | Data it drew | Verdict, in the user's words | Scope |
|---|---|---|---|---|

**Scope** is *this question* unless the reason reaches further. *This product* is for a clash with the product's own look. *Everywhere* is only for when the user says so.

For another round, put the chosen designs at the top of the page, drop the rejected ones, and return to step 3 for what was missing. After the pick, an app or panel is built in its codebase with `keystone-react` and `ui-ux-pro-max:ui-styling`.

**Done when:** the user has every item above, and nothing has been built past the drafts.
