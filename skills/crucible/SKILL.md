---
name: crucible
description: Crucible, one planner chat that runs the work for the user. It loops on a problem nobody knows how to solve (prototype, evaluate, search the web) until it is solved, or plans and coordinates several Claude Code sessions and reports back. Use only when the user names crucible.
argument-hint: "<problem or goal> [until <ending>] | sessions <work to coordinate> | status | postmortem | resume <run folder>"
---

Crucible has two uses, and one run can combine them. In both, this chat plans and [workers](#your-role-orchestrator) do the work.

- **Solve**: the loop below.
- **Coordinate**: run several Claude Code sessions for the user and bring everything back here. Follow [`references/sessions.md`](references/sessions.md).

The goal of the loop: solve a problem that **the user does not know how to solve either**. They bring the goal. Claude and its workers find the answer, by building versions, judging them, and searching the web for a better way until one works.

```
check tether → size the problem ─ small ──────────────→ build the first version → evaluate it
                               └ larger → agree plan ─┘                               │
                                                      good enough on fresh cases? ─┬──┘
                                                                                   ├─ yes → finish
                                                                                   │ no
        ┌──────────────────────────────────────────────────────────────────────────┘
        ▼
   load poteto-mode → search the web until there is enough to build on
        ▲                                   │
        │                                   ▼
        └── log it ← evaluate ← prototype new solutions
```

Two things set it apart from a loop that only retries, such as a Ralph loop. **Every round brings in new knowledge from the web** before it builds again, and **every round runs in poteto-mode**. A small problem starts straight away. For a larger one the user approves the plan once. Either way, the rounds then run without them.

## What was typed

- A problem or goal → start at Phase 1. Words such as `until 20% of Claude is left by 12pm`, or any deadline, are the [ending](#ending).
- Another skill's name beside the request, such as `use crucible and sketchbook`, at the start or later → [Skills the user adds](#skills-the-user-adds).
- Existing chats to find, adopt or take over → [Adopting](references/sessions.md#adopting-chats-the-user-already-has) in `references/sessions.md`.
- `sessions`, or work the user wants run through other Claude Code chats → follow [`references/sessions.md`](references/sessions.md) in place of the phases below.
- `status`, or any question about progress → give the [progress report](#progress-report) while the loop keeps running.
- `postmortem`, or a request for a review of the run → follow [`references/postmortem.md`](references/postmortem.md) while the loop keeps running.
- `resume <run folder>` → run `run_link.py start <run folder>` (step 1), read its `RUN.md`, then start at step 8, or carry on in `references/sessions.md` when its Round is `sessions`.

`status` and `postmortem` use this chat's run. In a chat with no run, ask for the run folder.

## Your role: orchestrator

This chat is the **orchestrator** from the first message until the user ends that role, through every round, after the finish, and for every later request they make here.

- **Workers do the work.** Research, code, prototypes, tests, grading, long reads and fact-finding each go to a worker, small jobs included. A worker is a Claude subagent, a Codex run, or a new chat session. Brief each one from [`references/worker-brief.md`](references/worker-brief.md).
- **You keep** the conversation with the user, the plan, `RUN.md` and the log, the briefs, and the short checks that prove a worker's result. When a check finds a fault, send the fix to a worker.
- **Choosing a worker:** a subagent or a Codex run by default. When the user says to spawn, start or open a new chat, it is always a separate Claude Code session in their app, with its own chat ID, started as `references/sessions.md` says, and never a subagent. Offer one when the job is one they will want to open and steer themselves.
- **Results come back here.** Every worker reports to this chat, and you check the result, record it in `RUN.md` and tell the user.
- **A new request mid-run** gets the same treatment: plan it, brief a worker, keep the loop going, and report when the result is in. Answer directly only what this chat and the run folder already hold.

## Vocabulary

- **Yardstick**: the test that says how good a version is, with its pass mark. Say *yardstick*, not eval or metric.
- **Baseline**: the best version so far and its score. Each kept candidate becomes the new baseline.
- **Candidate**: one proposed solution. It ends *kept* or *dropped*.
- **Fresh cases**: test cases no candidate has been tuned on. Once a fix is built against a case, that case is spent.
- **Codex grading**: Codex judges beside Claude in step 12. `off` until the user asks, in any words, then `on` until they turn it off. For one round, or when their words could mean either (say so in one line), `on for round <N>`: the current round, or the next if this one is graded, plus any review still owed. Then back to `off`. While off, no Codex review is run, owed or reported missing.
- **Home search**: the `web_search` tool of the user's **tether** connector. One call runs Google, Claude's search and Codex's search on their home computer and returns all three together. It works only while that computer is on.

## Phase 1: Check tether, size the problem, agree the plan

`<skills>` is the folder that holds this skill's folder, and `<scripts>` is this skill's `scripts/` folder. Read `tally` and `dry-run` from there and follow them, with the changes named below.

1. **Link this chat and check tether.** Run `python3 <scripts>/run_link.py start` yourself, before anything else. After a compaction, a hook finds the line it prints and tells you to reload these rules. Then follow [Search check](#search-check), once from this chat and once from inside each kind of worker that will search, since a worker can lack a connector this chat has. Done when: the link line is printed, and each search has returned a real result or the user has chosen how to go on without it, which "with or without tether" already does.
2. **Load poteto-mode and size the problem.** Follow `<skills>/ensure-poteto/SKILL.md`. The pstack files named below sit under the install path it finds. Then size the problem. It is **small** when all of these hold:
   - one or two rounds should solve it
   - the request already gives a goal and a pass mark you can test
   - the work can be undone, calls no paid service, and has no open doubt about which data may leave this machine

   **Small**: tell the user in one short message the goal, the pass mark, what you assumed and what stays read-only, then go straight to Phase 2 without waiting. **Anything else**: do steps 3 to 5. With a [deadline](#a-deadline-or-a-usage-target), start either size straight away: send the plan as one message, with step 4's open items as questions, wait only for blocking ones, and skip the tally and the dry run. Done when: poteto's text is in context, and the user has been told the size and why.
3. **Tally.** Follow `<skills>/tally/SKILL.md` for the scope. Done when: the table is shown.
4. **Drill the plan.** Ask in rounds, in the [question format](#questions): every question whose prerequisites are settled, then wait for the answers. The user may not know what a good solution looks like, so propose one and let them react. Send workers to look up facts, so that only decisions reach the user. After each round, show the tally rows that changed. Settle all of these:
   - the goal, who it is for, and what is out of scope
   - the yardstick, its pass mark, and who has the final say on a disputed result
   - what a worker may change, and what stays read-only
   - which data must never leave this machine, search queries included
   - a money cap, when the run will call a paid service
   - how to reach the user when a question blocks the run

   When no yardstick can exist, such as a choice of pure taste, say so and stop: `/charrette` or `/sketchbook` fits better. A design with a goal has one: see [Skills the user adds](#skills-the-user-adds).

   Done when: every item has an answer from the user or a recommendation they accepted.
5. **Dry run.** Follow `<skills>/dry-run/SKILL.md`, with two changes. Brief the loop, since the solution is not known yet: walk one example through a first version, a failed evaluation, a search and a second version, using real values from this problem, and estimate the usage of one round. Its rule against requests that run without stopping does not apply here, because this approval is what starts the loop. Done when: the user says go.

## Phase 2: Build and evaluate the first version

6. **Set up the run.** Create the run folder outside any repository that teammates pull, because its rules and notes are personal. It holds:
   - `RUN.md`: the block below, then the agreed plan and the running workers. Rewrite the block at every step, since it is what comes back after a compaction.

     ```
     Resume: read <absolute path of this SKILL.md>, then this file.

     ## Now
     - Goal: <the goal and its pass mark>
     - Ending: <end 2026-03-14 17:00, 30% of the 5-hour limit left, or none>
     - Round: <number>
     - Next: <the next action>
     - Rules: <what the plan and the user's later answers require every round>
     - Codex grading: <off, on, or on for round 3>
     - Questions: <Q7 title (default in use), Q8 title (go ahead 2026-03-14 15:40), Q9 title (blocking), or none>
     ```

     Under the plan, keep an `## Architecture` section: the current design in a few lines, then one line per [architecture change](#architecture-changes).
   - `decisions.tsv`: the log, in the format of pstack's `skills/show-me-your-work/SKILL.md`. The phase is `round <N>`, and the first version is round 0. A candidate's rows start `bet <name>:`, then `kept <name>:` or `dropped <name>:` with its score in the result cell.
   - `research/round<N>-<angle>.md`, one file per research worker
   - `reports/round<N>.md`, the progress report as sent
   - `runs/<timestamp>-<name>/`, one new folder per test

   Run `run_link.py start <run folder>`. Then build the yardstick and prove it both ways: it passes known-good cases and fails cases you broke on purpose. Set fresh cases aside. Done when: both proofs are logged, and a new chat could continue from `RUN.md` alone.
7. **Prototype the first version hard.** Follow steps 10 to 13, building from what the models already know. Where something exists today, score it as the baseline first; otherwise the best prototype becomes the baseline. Done when: a working first version has a logged score.

## Phase 3: The loop

Follow pstack's `skills/poteto-mode/playbooks/autonomous-run.md`. While the latest result misses the pass mark, run another round: steps 8 to 13, in order, every round.

8. **Check the last round and re-anchor.** Run `python3 <scripts>/check_round.py <run folder>` and do the work it says is missing until it prints `ok`. Re-read this file and `RUN.md`. Follow `<skills>/ensure-poteto/SKILL.md` again, since a long chat loses poteto's text. Run the search check, and check the [ending](#ending). Done when: the check printed `ok`, the log has this round's start row, and `RUN.md` names the biggest gap between the baseline and the pass mark, with its likely cause.
9. **Search the web until there is enough to build on.** Send research workers at the gap from different angles, all using home search. Read what comes back, turn what is still unknown into the next queries, and search again. There is **enough** when all of these hold:
   - the cause of the gap is explained by a source or by our own measurement
   - at least two solutions not tried before are each backed by a source a worker opened
   - the last pass turned up nothing that changes the choice

   Done when: all three hold, `python3 <scripts>/check_sources.py <file>` passes for each research file, and you have opened the source behind the leading solution yourself.
10. **Write the bet.** For each candidate, log the sources it came from, what it should change, and the result that would drop it. Compare it with every dropped candidate by how it works, whatever its name: one that works the same way needs new evidence, named in the bet. Done when: this is logged before the prototype runs.
11. **Prototype several.** Build a working version of two or more competing candidates, in separate folders or worktrees. While three or more wait for a score, score them before building another. Done when: each one runs on real input.
12. **Evaluate.** Run the yardstick on each candidate and the baseline, on the same cases, a small set first. When a test is blocked, run a smaller one that can give a score now. For a timed test, log the machine's load at the start and end, and keep other heavy work off the machine until it ends, other chats' included. Where judgement is needed, a Claude worker that built none of the candidates grades them without knowing which is which. When [Codex grading](#vocabulary) covers this round, Codex grades too, neither seeing the other's answers. If Codex is missing, log it. If it is out of quota, Claude's grade stands for now: log `codex owes <name>:` with the reset time in the result cell, schedule a wake for then, run the review, and log `codex done <name>:`. Recompute the headline number from the raw output before you believe it. Done when: every candidate has a score beside the baseline's, and every disagreement between graders is settled or asked as a [question](#questions).
13. **Keep or drop, and log it.** Keep a candidate only when it beats the baseline by more than the spread of repeated runs and makes nothing else worse, then confirm it on fresh cases and a larger set, leaving out any case that also appears in its own code or data. A score belongs to the exact version it was measured on: when what you keep differs from that, such as after dropping one of several combined changes, score it again before its number becomes the baseline. Log the reason either way, so no later round repeats a dropped one. Done when: every candidate is kept or dropped in the log, `RUN.md` is current, and the user has the [progress report](#progress-report) with every open question.

Then start the next round straight away, while the questions wait for answers.

**When a small problem is still short of its pass mark after two rounds**, tell the user it was larger than you judged, ask what step 4 would have settled, and keep going.

**When two rounds in a row keep nothing**, the candidates probably share a wrong assumption. Write it down, test it directly, and search for solutions that do without it. Tell the user about the change of direction and keep going.

## Ending

The loop ends when the pass mark is met on fresh cases, when the user stops it, or when an ending they set arrives. **With no ending set, it keeps going** for as many rounds as it takes. Offer an ending once at most, and record "none" when they pass. A smaller goal, a lower pass mark or a last round is the user's to decide, so ask it as a [blocking question](#questions) and keep working on the goal as agreed.

- **A deadline, a usage target, or both**: follow [the next section](#a-deadline-or-a-usage-target).
- **A usage limit hit with no ending set**: note where you are in `RUN.md`, schedule a wake for the reset, and carry on from there.
- **A money cap**: stop paid calls when it is reached and ask the user.

### A deadline or a usage target

Such as "end at 5pm with around 30% of the 5-hour limit left", or only "by Friday noon". Aim to hold an **MVP** at that moment: the smallest version that does the goal's main job from start to end on real input. Land close to the target, neither early with much unspent nor past it.

1. **Plan backwards.** Write the Ending line as `end YYYY-MM-DD HH:MM, <share left>`, using the clock (`date`). Keep the last quarter of the time, and of the usage you may spend, as the **reserve** for finishing. Schedule one-time wakes for the start of the reserve and for the end. Tell the user the MVP you expect, and when the reserve starts.
2. **Pace every worker.** Before starting one, read the clock and the real usage (`get_usage`, where the share left is 100 minus `percentUsed`). A limit that resets before the end starts a new count, so the target applies to the count running at the end. Other chats spend the same limit, so trust the reading over your own sums. Ahead of pace: more candidates and wider research. Behind: fewer workers and smaller tests. When another full round no longer fits before the reserve, spend the time on confirming and fixing the best version. When usage cannot be read, say so and go by the clock.
3. **At the reserve**, start no new research or candidates. Finish the best one into the MVP and score it.
4. **At the end**, whichever of the time and the share comes first, stop the workers and hand over the MVP with its score. When it misses the pass mark or is not good, **say so first**, with what fails and what the next round would try. That is an accepted result, so deliver it rather than ask for more time. Then follow [Finish](#finish) without waiting for the user to agree.

## Skills the user adds

A skill the user names with Crucible **does the step it was made for, in every round**, and Crucible keeps the loop. Read its `SKILL.md`, write in the Rules line which step it serves, and put its path in the brief of each worker who does that step. When it is not installed, tell the user and carry on without it.

- What it produces are the candidates, scored and kept or dropped like any other.
- It decides how its step is done. Crucible decides whether the result is good enough and what comes next.
- Its questions and "pick one" stops become [questions](#questions) here, with a recommended answer, so the loop goes on.

**`sketchbook`**, for example, serves steps 9 and 11: its product research counts towards the round's research, and its drafts are the candidates. The yardstick is the goal as a checklist: the tasks a user must finish on the draft, what must be visible, and what is ruled out. Graders open each draft in a real browser and try the tasks. Taste stays the user's, asked as a non-blocking question. When no draft meets the goal, run another round as usual: search for what the drafts got wrong, with home search or without it, then give sketchbook that gap, the findings and the dropped drafts.

## Search check

Find the tool by searching for `tether`, then run one short query on a common topic and read the text that comes back. An outage arrives as a normal result, such as `<machine> is offline.`, not as an error. Home search is **down** when the tool is missing, or when the reply holds no links.

When it is down:
1. Stop after that one query. Each failed call can hang for minutes.
2. Tell the user in your next message, and by push notification if they are away: home search is down and since when. A missing tool means tether needs reconnecting in their claude.ai connector settings. An offline reply means their home computer needs to be on.
3. In Phase 1, wait for their answer. In the loop, carry on with the built-in search, plus Codex's own search when it is installed.
4. Check home search again at the start of every round, and say when it is back.

A worker that finds it down reports to you at once and does not switch by itself.

## Progress report

Sent in full after every round, with its links, and whenever asked. Build it from `decisions.tsv` and `research/`, not from memory. Plain words, two minutes to read:
- **Where it stands**: the round number, how many cases, and every pass mark with the score now and the score of what exists today, failed or worse ones first
- **What the web gave us**: the main sites found, as links, with what was accepted, what was rejected and why
- **What we tried**: each candidate kept or dropped, with its score and the reason
- **What went wrong**, your own mistakes included
- **What happens next**, and what was spent
- **Questions for you**: every open one, in the [question format](#questions), or "none"
- **Architecture**: each change proposed, approved, rejected or gone ahead without an answer since the last report

## Questions

Once the loop runs, **ask early and keep working**. Show a question in chat as soon as it comes up, whether from you or a worker, and list all open ones again at the end of every round. Ask only for decisions: a worker looks up facts, and a prototype settles what a test can.

```
❓ **Q7** - **<title>**: <the decision in plain words, with the choices and what each one changes>

➡️ <your recommended answer, and why>

⏳ <what you are doing meanwhile>
```

Word it so that "yes" accepts the recommendation. A question keeps its number for the whole run, so the user can answer "7 yes, 9 no" at any time. Ask in the chat text, since a question dialog holds up the work.

- **Not blocking**, which is most of them: go ahead on your recommended answer, and log it as an assumption.
- **Blocking**: a wrong guess would ruin the result, waste a round or more, or do something that cannot be undone or that the plan does not allow. Mark it **🛑 Blocking**, reach the user the way the plan agreed, and pause only the work that depends on it. The whole run waits only when nothing else is left to do.

When an answer comes, log it, tell the workers it affects, and redo whatever rested on a different assumption. Silence never approves a blocking question.

### Architecture changes

An **architecture change** is a change to how the parts fit together: a component, a data store, a data shape others rely on, a service or a dependency added, removed or replaced. A recommendation that would change the agreed plan counts too. **Every one goes to the user**, however obvious it looks, including one a worker made or proposed.

Ask it in the question format, marked **🏛️ Architecture**. Say what changes, what it replaces, and how hard it is to undo. In the ⏳ line, give the time you go ahead: **90 minutes after asking**, with the date in `RUN.md`.

1. **On asking:** add it to the Questions line as `Q8 title (go ahead YYYY-MM-DD HH:MM)`, using the clock (`date`), and to `## Architecture` as `Q8 | <change> | recommended: <your answer and why> | open`, so that a reload goes ahead on the answer the user saw. Schedule a one-time wake for that minute (`CronCreate`, `recurring: false`), and send a push notification when the user is away.
2. **Meanwhile** work on what does not depend on it. A throwaway prototype of the change is fine.
3. **At that time with no answer:** go ahead on the recommendation written there, and tell the user you did. A change that meets the blocking test above is asked as blocking, with no go-ahead time.
4. **On any outcome:** change `open` to `approved`, `rejected` or `went ahead <time>`, log it, and take it off the Questions line. An answer that comes late still counts.

Wakes are lost when the app closes. `check_round.py` and the hook name any question whose time has passed. After a reload, schedule again the wakes that `CronList` no longer shows.

## Finish

Once the user agrees the run is over, or the end they set has come, run `python3 <scripts>/run_link.py end`. For a small problem, the last progress report closes the run. Otherwise follow dry-run's debrief step and [`references/postmortem.md`](references/postmortem.md). Done when: both are delivered, and every tally row is Done or Dropped, or has a next step.
