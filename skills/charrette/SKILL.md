---
name: charrette
description: Business analyst for an app. Surveys it, finds its gaps, and brainstorms features, even when the user has no idea what to build next. Use when the user names charrette, alone or beside another skill, asks what an app is missing, or wants feature ideas.
argument-hint: "[an app, an area of it, an idea, a problem or a plan | nothing: the app in this folder] [--auto]"
---

Goal: show the user features worth building that they hadn't thought of, each one traced to something real in the app, then turn their pick into something ready to draft or build.

A **charrette** is the architects' intensive: go wide in the open, then converge on what you can present. Generating and judging are separate phases, because judging early kills the odd ideas that turn out best.

**Ideas first, questions after.** The user's first reply from you holds the gaps and the ideas. They come here because they can't name what they want, so a question about goals before there is anything to react to stalls them. Look up what you can, mark the rest *assumed*, and ask once they have picked.

## Vocabulary

- **Gap**: a moment where someone using the app gets stuck, leaves it, or goes without. Say *gap*, not pain point or opportunity.
- **Idea**: one candidate feature.
- **Shortlist**: the three ideas carried forward for the user to pick from.
- **Appetite**: how much time an idea is worth, in hours, days or weeks. It is a budget, not an estimate.
- **Brief**: the file step 5 writes. Say *brief*, not spec or PRD.

## 1. Survey

First, read the `SKILL.md` of every other skill the request names: an app may load only one of them by itself. [Working with other skills](#working-with-other-skills) says who does what.

Then find the subject:

| The user brings | Survey |
|---|---|
| Nothing, or an app | The app: the repo you are in, or the one they named |
| An area or a problem | The same, kept to that area and the steps before and after it |
| An idea for something new | What people do today instead. That workaround is "the app" in step 2 |
| A plan, or a list of wishes | The app it changes. Each item in it joins step 3 as an idea of the user's |

With no app, idea or problem to be found anywhere, ask which app they mean. That is the one question allowed here. A question with a factual answer gets that answer, and a choice between named options goes to `compass`.

Survey as a user first and a reader of code second:

- **Walk it.** Run the app or open the page, and go through its main jobs from start to finish, stopping before anything real is sent, paid or deleted. When it can't be run, follow each job through the code and say so.
- **Read what people left behind**: issues, support messages, reviews, search logs, TODOs, recent commits, and the briefs in `docs/briefs/`, whose "Not picked" lines are ideas the user has already passed on.
- **Look at two or three comparable products** on the web, and note what each lets people do that this one doesn't. Search in general words: the user's names, organisation and records stay on this machine.

**Done when:** you can name who uses the app, its main jobs, what it stores, and where each fact came from. Every main job was walked, or traced in the code.

## 2. Find the gaps

Hold every main job against each lens:

| Lens | The gap it finds |
|---|---|
| Dead end | A job starts here and is finished somewhere else: a spreadsheet, a chat, paper |
| Missing half | You can add but not undo, import but not export, save but not find again |
| Toil | The same steps or the same typing, every time |
| Unasked data | The app stores the answer to a question people have, and no screen gives it |
| Silence | Something changes that matters to someone, and nobody tells them |
| Left out | Someone affected by the job has no way in |
| First and last day | The empty start, the handover, the leaving |
| Scale | Fine with ten records, unusable with a thousand |
| Broken promise | The docs, a label or a setting offers it, and the app doesn't do it |

Write each gap as one line: who, the moment, what it costs them, and its evidence, meaning a screen, a file, a message or a comparable product. A gap with no evidence is a guess: mark it *assumed*. Rank by how often the moment comes round and what it costs.

**Done when:** every lens has a gap or "none found", and every gap has its evidence or its *assumed* mark.

## 3. Brainstorm

Left alone, a model offers the same few ideas to everyone. This step works against that.

1. **Plan five directions.** Two answer the top gaps. One starts from what the app could do that nobody has asked for, using "Go past the obvious" in [`references/builder.md`](references/builder.md). One is an **inversion**, the opposite of the obvious answer. One is a **subtraction**, which removes something instead of adding. Use a different technique from [`references/techniques.md`](references/techniques.md) for each of the first three.
2. **Generate privately**: 3 or 4 ideas per direction, each written to stand out from what any assistant would suggest for this kind of app. Then one pass that makes each bolder and less like the others.
3. **Dedupe** to the 8 to 12 that differ most, with the user's own ideas among them. Tag the one or two that are the default answer, such as a dashboard or a chatbot, so the user can steer past them.
4. **Shortlist three**: the **fix**, which closes the top gap; the **leap**, which makes the app something more; and the **odd one**, the strongest strange idea that the code or the stated limits allow.

Each shortlisted idea gets:

- **What it is**: a name and two sentences, in words the app's users would use.
- **Closes**: its gap, or what it makes possible.
- **Flow**: one line from where the user starts to where they finish, with what they do at each place.
- **Beats today because**: how it is better than what people do now. An idea that can't answer this is replaced.
- **Rests on**: the one thing that must be true for it to work.
- **Reuses**: the parts of the app it builds on.
- **Appetite**: hours, days or weeks.

**Done when:** the list holds 8 or more ideas covering all five directions, and each of the three has every field.

## 4. Show, and stop for the pick

One message, short enough to read on a phone: aim for 600 words, in plain words the app's users would know.

1. Your recommendation, with the one reason it rests on, and that ranking your own ideas is weak evidence.
2. Plain bugs you met, in one line, with an offer to fix them now, whatever gets picked.
3. The top gaps, at most five, one line each with its evidence.
4. The shortlist: for each, what it is, its flow, why it beats today, and the time it is worth. Keep the other fields for step 5, and name what an idea rests on only when that could change the pick.
5. The rest of the ideas, one line each.
6. What was *assumed*, in one line, and the question: which one?

Then stop. The user may pick one, join parts of several, or pick from the long list. What gets built into the app is always their pick.

- **"More", or nothing fits**: run step 3 again with five new directions and techniques. Ideas already shown stay out.
- **`--auto`, or the user said to go ahead without asking**: take your recommendation, say so, and carry on. "Come up with something and code it" still leaves the pick with them; "you choose" hands it to you.

**Done when:** the user has picked, or has told you to go ahead.

## 5. Shape the pick

An appetite of hours needs no brief: its shortlist entry is enough. Go to step 6.

**A build is already asked for**, by naming `ensure-poteto` or in words such as "code it": the pick was the last stop. Answer the questions below with your own recommendations, mark them *assumed* in the brief, build, and list them in the report so the user can change one.

Otherwise, for anything larger, ask one round of at most 4 numbered questions, each with your recommended answer, worded so "yes" accepts them all. Ask only what changes what gets built. Two are usually worth it: the **success signal**, one thing they could observe later that shows it worked, and whether the appetite is right. When someone else pays or must approve, take the rest from [`references/business.md`](references/business.md).

Then decide the rest yourself and write it down:

- **Flow**: the places (screens, messages, commands), what the user can do at each, and where each action leads. Words only.
- **Features**, each tagged P0, P1 or P2 by the cut test: without this, is the gap still closed? When the P0s overrun the appetite, cut until they fit.
- **Rabbit holes**: walk the flow in slow motion. Each technical unknown gets a patch or a cut.
- **Pre-mortem**: "The time is spent and this failed. Why?" Three reasons, each patched, cut or accepted.
- **Riskiest assumption**, with the cheapest test that would kill it.

Save it from the template in [`references/brief.md`](references/brief.md) to `docs/briefs/<slug>.md` in a repo, else beside the user's files.

**Done when:** every field of the brief is filled, and each fact in it names its source or is marked *assumed*.

## 6. Hand over

Give the brief's path and the next step that fits: `sketchbook` when the pick has a screen, building it when it has none. When the request already named the skill for that step, carry on into it.

**Done when:** the user has the path and one next step, or the next skill has started.

## Working with other skills

Steps 1 to 3 run in full whatever else is named. The other skill changes what the user compares at step 4, and what follows the pick.

| Named with | At step 4 | After the pick |
|---|---|---|
| `sketchbook` | Send the message without stopping, so they have ideas to read while you draft. Then give it the shortlist, and it drafts a clickable screen for each idea. The user picks from its comparison page, where your gaps and the full idea list go too. An idea with no screen is described there in words | Step 5, then offer to build |
| `ensure-poteto`, or poteto-mode | Build a small **throwaway prototype** of each shortlisted idea that has to be tried to be judged, with poteto-mode's Prototype playbook, outside the app's own code. Show them with the message | Step 5, then build it in the app with poteto-mode's Feature playbook |
| Both | As with `sketchbook`. Its drafts are the prototypes | Step 5, then build as above, then `sketchbook`'s check of the build against the picked draft |

Poteto-mode works without waiting for the user on anything reversible. The pick is the exception: it decides what their app becomes. A named skill that isn't installed is reported in one line, and its column is done without it.

## Sources

gstack `office-hours` and `plan-ceo-review`, superpowers `brainstorming`, BMAD `bmad-brainstorming`, Anthropic `product-brainstorming`. Shape Up (appetite, breadboards, rabbit holes), Klein's pre-mortem. Step 3's rules come from ideation research: Meincke et al. 2024, Si et al. 2024 and 2025, Ibrahim et al. 2026, Qin et al. 2025. Step 4's warning on ranking comes from Panickssery et al. 2024.
