---
name: sketchbook
description: Research how real products solve a UI/UX problem, then draft the best answer for any scenario (a trip plan, a wedding admin board, a CRM, one diagram inside an app). Designs something new from an idea alone, or improves a screen that already exists. Studies real product screens first, keeps them in a library every project shares, and hands back clickable drafts that differ, each checked in a real browser. Use when the user asks for sketchbook, alone or beside another skill.
argument-hint: "[the situation or a new idea | a charrette brief or shortlist | a panel or diagram inside a product | files or a chat export | an existing plan folder plus new material | a repo or page to redesign]"
---

Goal: drafts the user can click through and compare, each one **built from a real product's screen** and each answering the user's question in a different way. Research comes first, drafting second.

A **pattern** is the arrangement the user acts through: a table, a kanban, a week grid, a map. Say *pattern*. *Board* means one of the plan-board route's boards. The catalog is [`references/patterns.md`](references/patterns.md).

## 1. Brief

**The user wants ideas for what to build, or names `charrette`**: read the `charrette` skill and run its steps 1 to 3 first, unless its shortlist or brief is already here. Its shortlist is then your input.

Look up the facts before asking anything: the files, the repo, the chat export, existing mockups, memory. Write the brief:

- **Kind**:
  - *throwaway* is a one-off plan, read on a phone and shared.
  - *app* is something people come back to and change data in.
  - *site* is a page that strangers read.
  - *panel* is one box, diagram or widget inside a product that already exists.
- **Starting point**: what exists today. It decides what the drafts are built on.

  | Starting point | Do now | The drafts |
  |---|---|---|
  | *new*: an idea, no screen yet | Take the users, nouns and counts from what the user said, and mark the rest *assumed* | Start from the references |
  | *improve*: a screen that should work better | Capture the screen, then walk its core job, stopping before anything real is sent, paid or deleted. List what works, and each problem with its evidence: a step that took too long, a complaint, a missing answer | Start from the captured screen. Fix the listed problems and keep what works |
  | *add*: a new part inside a product that exists, a panel included | Capture the screen it will sit in, and the ones before and after it | Sit inside the captured screen, in the product's own look |

  To capture a screen, run the app or open the page, screenshot it at the widths it is used at, and note its fonts, colours, spacing and real wording. When you can't reach it, use the user's screenshot, or ask for one. If the user said to go ahead without asking, rebuild the screen from its code and mark it *assumed*.
- **Outcome**: what should be better for the user once this exists ("fewer late orders", "a new hire can do it alone"). Write down every one the sources support, since drafts that all aim at one outcome give the user little to compare. When the user hasn't said, ask it with the flow check below and recommend one. Told to go ahead without asking, take your recommendation and mark it *assumed*.
- **Core job**: the action repeated most, as a verb on a noun ("assign a +1 to a guest", "find a free room on Tuesday").
- **Questions**: what users really ask or look up, most frequent first. Count them in search logs, tickets or chats when those exist.
- **Data shape**: each noun with a rough count, and which of these it carries: dates, states, places, people, money, a parent, a picture. With real data at hand, check how often each value is filled in. A mostly blank one can't carry a draft.
- **Who and how often**: the users, how often they use it, and on which device.
- **Flow**: one line from where the user starts to where they finish, with what they do at each place: "order list → tap an order → change its address → see the new delivery date". On *improve*, write today's flow, then the one you propose.

Ask only what the sources can't answer and what would change the pattern, the density or the medium. That is at most 4 questions, in one round, each with your recommended answer. Zero questions is the target, and the flow and outcome checks are not counted. If you skip a question, write its answer into the brief as an assumption. Beyond the brief's fields, the questions worth asking are:

- what the user must read at a glance on the landing view;
- whether a brand or design system already exists;
- accessibility needs (screen reader, low vision, one-handed phone use).

On *improve*, each problem you listed becomes a question to research: how do other products solve this?

Read the `VERDICTS.md` or banned list beside any earlier drafts. Each verdict holds for its **scope** only (step 7).

If the input is a `/charrette` brief, take the fields from its "For sketchbook" block and the flow from its Flow section, and ask nothing it already answers. If it is a `/charrette` **shortlist**, write one brief line per idea: its outcome, core job, main question and flow. The ideas share the rest.

**Agree the flow before drawing.** A misread flow wastes every draft built on it. Send the user the flow line, with your questions if there are any, and wait for a yes or a correction. The flow is already agreed when the user spelled it out, when a `/charrette` brief or shortlist gives it, or when the user said to go ahead without asking. Then state it in one line and carry on. Going ahead still stops at the drafts (step 7).

**Done when:** the brief is one paragraph naming the kind, starting point, outcome, core job, questions, nouns with counts, frequency, device and flow. Every fact names its source or is marked *assumed*. The flow is agreed, and on *improve* or *add* you have viewed the captured screen.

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
- **Panel**: when people act in it (settings, a picker), score the patterns as for an app. When it shows an answer, use the catalog's second table, [Diagrams](references/patterns.md#diagrams), plus the shapes the research found. For each frequent question, keep those whose "Fits when" the data meets.

How many:

- **Shortlist**: one per idea. Score the patterns once for each idea, against its own core job, and use its top one. The ideas are what the user compares here, so two may share an arrangement.
- **Throwaway**: one direction, on the primary pattern. List the runners-up in the hand-off.
- **App**: three, each on a different primary arrangement.
- **Panel**: three for one question. With several frequent questions, five: two for the top question, one for each of the next two, and one that answers them all in a single picture. When the data differs from one question to the next, so does the picture.

On *improve*, one direction keeps today's arrangement and fixes its problems, so the user can judge a small change against a bigger one. It counts towards the number above, and its lead reference is the product whose fix it borrows. When the arrangement itself is the complaint, use a new arrangement instead.

When the brief holds more than one outcome, spread the directions over them.

Two directions for the same idea with the same arrangement, or the same advice from the same values, count as one. Replace the weaker.

**Past verdicts** steer this choice without closing it. A rejected design is out when both the question and the kind of data match its verdict. For a different question or different data it may come back, once you can say how this draft avoids the reason it was rejected.

**Done when:** a table lists each direction with its question, outcome, arrangement, the values it reads, its lead reference and the one device taken from it. No two share a lead reference, and no two for the same idea share an arrangement.

## 5. Draft

Build the drafts yourself, following [`references/look.md`](references/look.md). Open the lead reference's picture beside each draft as you build. Take its device, not its brand. On *improve* and *add*, build on the captured screen: same look and same neighbouring parts, and the same wording except where the wording is a listed problem.

Every draft:

- **The core job works by clicking**, from the landing view, with the primary action on screen at both widths. Edit in place where the job is editing. Offer undo instead of confirm dialogs. In a panel that shows an answer, the core job is reading the answer and following it to the next step.
- **The screen reacts to every action in the flow.** For each thing the user types, taps, picks or drags, write down what changes on screen in reply, then build it. The reaction shows what the input did, where the user is looking: typing a quantity updates the line total beside it. It starts at once, stays short, and lets the user keep going while it plays. Wrong input gets a reaction too, one that says how to fix it. With reduced motion on, show the end state directly.
- **Real nouns**: use the user's own entities, labels and plausible counts from the brief, with made-up names for people and records. Include one record with an overlong name, one with blank values, and one empty state that names the next action.
- **UX rules** come from the `ui-ux-pro-max` skill. Run its search for the core job with `--domain ux`, and apply every rule that hits. Charts follow `dataviz`. Where either suggests a style, `look.md` and the host product win.
- **Straight accent stripes**: a coloured stripe along one side of a rounded box keeps a straight inner edge, and the box keeps its radius. A one-sided `border` or an inset `box-shadow` bends around the corners, so draw the stripe as a background: `background: linear-gradient(<accent>, <accent>) left / 4px 100% no-repeat, <fill>`.
- **Medium**: one HTML file per direction, in the repo's `mockups/` folder when there is a repo.

**Done when:** every draft exists, and in each one the agreed flow runs end to end on the user's nouns, with a reaction to every action in it.

## 6. Check

Open every draft in a real browser (Playwright, or the Neko browser MCP) at 1280 px and at 390 px. Walk the agreed flow by clicking and typing, then screenshot each width and view each shot.

1. **Look**: put all the drafts and their lead references on one contact sheet and view it small. Name each draft's one loud thing and its answer from the sheet alone. Redraw a draft when you can't, when its silhouette matches another's, when a block repeats across drafts (warnings, and parts of the captured screen, may repeat, and so may the arrangement of two shortlist ideas), when it looks weaker than its reference, or when it shows a tell from `look.md`.
2. **Facts**: every value on screen matches the sample data, blanks included.
3. **UX**: go back through the `ui-ux-pro-max` rules from step 5 as a checklist. Measure WCAG AA text contrast (4.5:1, 3:1 for large text) and tap targets (at least 44 px at 390 px) with a script in the page, not by eye.
4. **Reactions**: take a shot right after each action in the flow. The change shows in the shot and is on screen at 390 px, typing the next character straight away loses nothing, and reduced motion shows the end state.

**Done when:** for every draft at both widths, the flow completed and the shots were viewed, all four checks pass, and there is no clipped text, overlap, horizontal scroll, bent accent stripe or dead control. Fix any failure and recheck it.

## 7. Hand off

Put every draft on **one comparison page**, grouped under the question it answers, with its name, the outcome it aims for, its reference picture and link, and what it gives up. On *improve*, today's screen comes first, and each draft names the problems it fixes. Publish it as a private Artifact, following `artifact-design`. When the harness has no Artifacts, or the drafts hold real people or records, keep the page as a local file and say so.

Give the user:

- The link, and the path to the reference library page, `~/.sketchbook/library.html`.
- The brief, with its assumptions.
- The table from step 4, with the ranking if there is one.
- Your pick, with its reason.

Then stop for their pick: one design, or the parts they like from several. Record every verdict in `VERDICTS.md` beside the drafts, one row each:

| Design | Question it answered | Data it drew | Verdict, in the user's words | Scope |
|---|---|---|---|---|

**Scope** is *this question* unless the reason reaches further. *This product* is for a clash with the product's own look. *Everywhere* is only for when the user says so.

**Next round**, by what the user said:

- **They like parts of several designs**: mix them.
  1. List each part they named, the design it comes from and the job it does. A part can be a layout, a control, a reaction, or a quality such as the colours.
  2. The base is the design whose main arrangement they named, or your pick if they named none. Everything they didn't name comes from the base.
  3. Redraw every part in one set of type, colours and spacing: the one they named, otherwise the base's. The result reads as one design, not a collage.
  4. Where two named parts do the same job, build the one that serves the core job better, and say which you left out and why.
  5. Take the mix through steps 5 and 6, where it may look like its sources. Show it above the designs it came from. Research again only for a part no draft has.
- **They picked an idea from a shortlist**: that settles what to build, and its layout is still open. Offer one more round for that idea alone, from step 4, or the build.
- **Something is missing or nothing fits**: put the chosen designs at the top of the page, drop the rejected ones, and return to step 3 for what was missing. When the flow was wrong, return to step 1.

After the pick, an app or panel is built in its codebase with `keystone-react` and `ui-ux-pro-max:ui-styling`, or with the building skill the request names. Then do step 8.

**Done when:** the user has every item above, and nothing has been built past the drafts before their pick.

## 8. Compare the build

When the picked design has been built in the product, compare the two before calling it done. Open the picked draft and the built screen at 1280 px and 390 px, each showing the same kind of records, walk the agreed flow in both, and view the shots side by side.

List every difference in layout, type, colour, spacing, wording and reactions. Fix each one, unless the product's own parts or its real data forced it. Those go to the user, with the reason and the side-by-side picture.

**Done when:** both widths were compared, and every difference is fixed or shown to the user with its reason.
