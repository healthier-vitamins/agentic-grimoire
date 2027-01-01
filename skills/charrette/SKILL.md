---
name: charrette
description: Run a design charrette on a goal, problem or plan. Frame the problem, go wide on concepts, converge on one approach and a scoped feature set, and write a brief that /sketchbook can draft from. Use when the user asks for a charrette.
argument-hint: "[goal | problem | path to a plan] [--auto]"
---

Goal: take a goal, a pain or a draft plan and leave with one agreed **problem statement**, one chosen **approach** that fits the **appetite**, a **feature set** cut to scope, and a **brief** that `/sketchbook` drafts from without asking again.

A **charrette** is the architects' intensive: go wide in the open, then converge on one concept you can present. Generating and judging are separate phases. Judging during generation kills the odd concepts that turn out best.

Built from gstack `office-hours` and `plan-ceo-review`, superpowers `brainstorming`, BMAD `bmad-brainstorming`, and Anthropic `product-brainstorming` and `write-spec`. Also Shape Up (appetite, the baseline story, breadboards, rabbit holes), Character's Foundation Sprint (the founding hypothesis), Torres (key assumptions to compare ideas), and Klein's pre-mortem. The LLM rules in steps 4 and 5 come from ideation research: Meincke et al. 2024, Si et al. 2024 and 2025, Ibrahim et al. 2026, Qin et al. 2025, and Panickssery et al. 2024.

## Vocabulary

- **Concept**: one candidate answer produced while diverging. Say *concept*, not idea or option.
- **Approach**: one of the three concepts carried into converging. Say *approach*.
- **Appetite**: how much time this is worth, set before any design. It is a budget, not an estimate. Say *appetite*, not effort or estimate.
- **Premise**: a belief the plan rests on, stated so the user can agree or disagree with it.
- **Brief**: the file this skill writes. Say *brief*, not spec or PRD.

## Asking

Ask in rounds, in the `grilling` format: numbered, each with a recommended answer, and worded so "yes" accepts it. Ask open questions with no options until the *why* is known. A list of options steers the answer. Ask a question only when its answer changes what gets built. Otherwise state your call as a proposal. Facts are looked up, never asked.

## Steps

### 1. Triage

Pick the branch from the input and name it in one line:

- **Raw idea** ("I want to build X"): run every step.
- **Problem only** ("this hurts"): run every step, and in step 3 reframe before any concept appears.
- **Existing plan** (a file or a pasted plan): skip step 4. Its premises go to step 3 and its approach to step 6.

A **grab-bag** ("X 2.0", "redesign X", a list of unrelated wishes) gets split into named problems. The user picks one for this run, and the rest go to the brief's Deferred line.

If there is no problem to solve, the skill doesn't fit. A determinate fact gets a direct answer. A choice between named alternatives goes to `/compass` or `/storm --light`. Say so in one line and stop.

Then look up what the sources hold before asking anything: the repo, files the user named, memory, and earlier briefs in `docs/briefs/`.

**Done when:** the branch is named, any grab-bag is split, and every fact the sources hold is in hand.

### 2. Goal

Ask "what's your goal with this?" even when the input hints at it. Recommend a mode by quoting the user's words:

- **Business**: someone else pays, or a sponsor must say yes. Load [`references/business.md`](references/business.md). The tone is direct: push twice for specifics.
- **Tool**: the user's own workflow is the customer. Load [`references/builder.md`](references/builder.md), and keep business.md's Q2 and Q4.
- **Fun**: delight and novelty are the currency. Load [`references/builder.md`](references/builder.md). The tone is enthusiastic, and wild beats structured.

In the same round, ask for the **success signal**: one thing you could observe later that shows it worked ("I open it daily for a month", "3 teammates use it without being asked"). If customers or revenue come up later, switch to business mode and say so.

**Done when:** the mode is chosen, its reference is read, and the success signal is stated.

### 3. Frame

Ask the mode's questions over at most two rounds, skipping any the input already answers. Then play the problem back in five parts:

1. **Baseline story**: one paragraph about one specific moment where today's way fails.
2. **Problem statement**: one sentence naming who, the pain, and the evidence (business) or the delight (fun).
3. **Premises**: 3 to 5 lines, each marked "agree/disagree?". A disagreement revises the statement, and the premises get asked again.
4. **Non-goals and anti-goals**: what this deliberately won't do, and what would make it a failure even if it works.
5. **Appetite**: hours, days or weeks for this builder. Recommend one from the mode and the success signal.

Then reframe the problem as 3 to 5 "How might we [outcome] for [who] without [constraint]?" questions at different altitudes. Each names one moment in the baseline story. Flag any that is a solution in disguise ("how might we add a dashboard"). The user picks one HMW to diverge on.

**Done when:** the user agrees with the problem statement and every premise, the appetite is set, and one HMW is chosen.

### 4. Diverge

LLM concepts converge on the same few answers, and the user fixates on whatever they see first. This step works against both.

1. **Seed**: before showing anything, ask "name 1 to 3 answers you already lean toward, even half-formed". Under `--auto`, skip this.
2. **Plan directions**: list 5 directions that differ from each other. Three come from techniques in [`references/techniques.md`](references/techniques.md), named. The other two are an **inversion** (the opposite of the obvious answer) and a **subtraction** (remove something instead of adding).
3. **Generate privately**: 3 or 4 concepts per direction, each written to "stand out from what any assistant would suggest here". Then one pass that makes each bolder and more different, with no two alike.
4. **Dedupe and show**: merge near-duplicates, and show the user's seeds plus the 8 to 10 concepts that differ most, one line each with a name. Tag the one or two that are "the default answer" so the user can steer away from them.

By default the user is a partner and adds or kills concepts. With `--auto`, show 12. Leave judgment to step 5: no ranking, scoring or "but" here.

**Done when:** the shown set holds the seeds, at least 8 deduped concepts from all 5 directions, and the default tag. The user has had one round to add or kill (skipped under `--auto`).

### 5. Converge

Cluster the concepts and name each cluster. Show the buried and odd ones too, not just the recent obvious ones. Carry three into **approaches**:

- **Minimal**: the narrowest wedge, well inside the appetite.
- **Ideal**: the full vision, plus the slice of it that fits the appetite.
- **Lateral**: the strongest odd concept.

Give each approach:

- a **founding hypothesis**: "If we help [who] solve [problem] with [approach], they will choose it over [today's alternative] because [differentiator]." An approach that can't name how it beats today's alternative is a copycat; drop or rework it.
- **Fits appetite**: yes, or what gets cut so it fits.
- **Key assumption**: the one thing that must be true for it to work. For Lateral, also check it is feasible against the repo or the stated constraints. Novel concepts lose the most when built.
- **Reuses**: what already exists that it builds on.

Then score all three against the problem statement, the success signal and the appetite. End with "RECOMMENDATION: <approach>, resting mostly on <one criterion>". My ranking of my own concepts is weak evidence. Say so, and stop for the user's pick. The user may graft parts of one approach onto another.

**Done when:** every approach has all four fields, and the user has picked or grafted one. The other strongest approach is recorded as the backup.

### 6. Scope

Sketch the **flow** of the chosen approach as a breadboard: the places (screens, messages, commands), what the user can do at each, and where each action leads. Words only, no layout. Layout is `/sketchbook`'s job.

List the features along the flow. Tag each one P0, P1 or P2 with the cut test: "if we cut this, does it still solve the problem statement?" If everything is P0, nothing is.

Ask the **scope mode**, recommending one:

- Selective Expansion (default);
- Reduction, when the P0s overrun the appetite or business mode has no evidence yet;
- Expansion, in fun mode;
- Hold, for an existing plan with a fixed date.

Under an expansion mode, propose up to 6 additions, each with "Add / Defer / Skip", all in one round. Nothing joins the scope silently.

Then two risk passes:

- **Rabbit holes**: walk the flow in slow motion. List each technical unknown or unsolved design problem, along with a patch or a cut.
- **Pre-mortem**: "It's <appetite> from now and this failed. Why?" Give 3 to 5 reasons in the past tense, each marked patch, cut or accepted.

Close with a **NOT in scope** list and the **riskiest assumption**, along with the cheapest test that would kill it.

**Done when:** the flow is sketched and every feature has a tier. Every addition has a verdict, and every rabbit hole and pre-mortem reason is resolved. The NOT in scope list and the riskiest assumption with its test exist.

### 7. Brief

Write the brief from [`references/brief.md`](references/brief.md). Save it to `docs/briefs/<slug>.md` inside a repo, else to the scratchpad. Then send a subagent to read it cold, with nothing but the file. Sort its questions:

- already answered: fix the wording;
- minor: make the call and note it;
- **theirs**: send to the user in one message.

Fold the answers in. Offer `/sketchbook <brief path>` as the next step, and offer one follow-up you can run: the cheapest test for the riskiest assumption.

**Done when:** the brief is saved, every cold-reader question is resolved, and the user has the path and the `/sketchbook` offer.
