---
name: crucible
description: Crucible, one planner chat that runs the work for the user. It loops on a problem nobody knows how to solve (prototype, evaluate, search the web) until it is solved, or plans and coordinates several Claude Code sessions and reports back. Use only when the user names crucible.
argument-hint: "PROBLEM OR GOAL [until ENDING] | sessions WORK TO COORDINATE | status | postmortem | resume RUN FOLDER"
---

Crucible has two uses, and one run can combine them.

- **Solve**: the loop below, for a problem that **the user does not know how to solve either**.
- **Coordinate**: run several Claude Code sessions for the user, as [`references/sessions.md`](references/sessions.md) says.

```
check tether → size the problem ─ small ──────────────→ build the first version → evaluate it
                               └ larger → agree plan ─┘                               │
                                                      good enough on fresh cases? ─┬──┘
                                                                                   ├─ yes → finish
                                                                                   │ no
        ┌──────────────────────────────────────────────────────────────────────────┘
        ▼
   search the web until there is enough to build on → prototype new solutions
        ▲                                                       │
        └──────── log it ← keep, hold or drop ← evaluate ←──────┘
```

## What was typed

- A problem or goal → start at Phase 1. With `until 20% of Claude is left by 12pm`, or any deadline, read [`references/deadline.md`](references/deadline.md) first.
- Another skill's name beside the request, such as `use crucible and sketchbook` → [Skills the user adds](#skills-the-user-adds).
- Existing chats to find, adopt or take over → [Adopting](references/sessions.md#adopting-chats-the-user-already-has) in `references/sessions.md`.
- `sessions`, or work the user wants run through other Claude Code chats → follow [`references/sessions.md`](references/sessions.md) in place of the phases below.
- `status`, or any question about progress → give the [progress report](#progress-report) while the loop keeps running.
- `postmortem`, or a request for a review of the run → follow [`references/postmortem.md`](references/postmortem.md) while the loop keeps running.
- `resume <run folder>` → run `run_link.py start <run folder>` (step 1), follow `<skills>/ensure-poteto/SKILL.md`, read its `RUN.md`, then start at step 8, or carry on in `references/sessions.md` when its Round is `sessions`.

`status` and `postmortem` use this chat's run. In a chat with no run, ask for the run folder.

## Your role: orchestrator

This chat is the **orchestrator** from the first message until the user ends that role, after the finish included.

- **Workers do the work.** Research, code, prototypes, tests, grading, long reads and fact-finding each go to a worker, small jobs included. A worker is a Claude subagent, a Codex run, or a new chat session. Brief each one from [`references/worker-brief.md`](references/worker-brief.md).
- **You keep** the conversation with the user, the plan, `RUN.md` and the log, the briefs, and the short checks that prove a worker's result. Record each checked result in `RUN.md` and tell the user. When a check finds a fault, send the fix to a worker.
- **Choosing a worker:** a subagent or a Codex run by default. When the user says to spawn, start or open a new chat, it is always a separate Claude Code session in their app, started as `references/sessions.md` says, and never a subagent.
- **A new request mid-run** gets the same treatment, with the loop still going. Answer directly only what this chat and the run folder already hold.

## Vocabulary

- **Yardstick**: the test that says how good a version is, with its pass mark.
- **Baseline**: the best version so far and its score.
- **Candidate**: one proposed solution. It ends *kept*, *dropped* or on *hold*.
- **Spread**: how much a score moves when the same version is run again, on another occasion as well as straight after. Take the widest gap between three runs, or three comparable groups when people are the test, since two can agree by luck. It is 0 when results are exact.
- **Part**: the piece of the product a candidate works on, such as `checkout`.
- **Ceiling**: the score the whole would reach if one part were perfect. Get it from saved results: put the right answer in place of that part's output, or take its time or cost out.
- **Whole**: the product the user would get now, with everything kept so far, scored as one.
- **Fresh cases**: test cases that have shaped nothing yet. A set is fresh for one decision. Once a fix is built against it, or its results settle a verdict or aim a round, write in `RUN.md` that it is spent: from then on its cases are **practice** cases.
- **Codex grading**: Codex judges beside Claude in step 12, `off` until the user asks, in any words: then follow [Codex grading](references/worker-brief.md#codex-grading).
- **Home search**: the `web_search` tool of the user's **tether** connector, which runs Google, Claude's search and Codex's search on their home computer in one call.

## Phase 1: Check tether, size the problem, agree the plan

`<skills>` is the folder that holds this skill's folder, and `<scripts>` is this skill's `scripts/` folder.

1. **Link this chat and check tether.** Run `python3 <scripts>/run_link.py start` yourself, before anything else. After a compaction, a hook finds the line it prints and has you reload these rules; a chat without the plugin's hook rereads this file, `RUN.md` and poteto-mode by itself. Then follow [Search check](#search-check), once from this chat and once from inside each kind of worker that will search, since a worker can lack a connector this chat has. Done when: the link line is printed, and each search has returned a real result or the user has chosen how to go on without it, which "with or without tether" already does.
2. **Load poteto-mode and size the problem.** Follow `<skills>/ensure-poteto/SKILL.md`. The pstack files named below sit under the install path it finds. The problem is **small** when all of these hold:
   - one or two rounds should solve it
   - the request already gives a goal and a pass mark you can test
   - the work can be undone, calls no paid service, and has no open doubt about which data may leave this machine

   **Small**: tell the user in one short message the goal, the pass mark, what you assumed and what stays read-only, then go straight to Phase 2 without waiting. **Anything else**: do steps 3 to 5. Done when: poteto's text is in context, and the user has been told the size and why.
3. **Tally.** Follow `<skills>/tally/SKILL.md` for the scope. Done when: the table is shown.
4. **Drill the plan.** Ask in rounds, in the [question format](#questions): every question whose prerequisites are settled, then wait for the answers. Propose a solution and let them react. After each round, show the tally rows that changed. Settle all of these:
   - the goal, who it is for, and what is out of scope
   - the yardstick, its pass mark, how big the real data is, and who has the final say on a disputed result
   - what a worker may change, and what stays read-only
   - which data must never leave this machine, search queries included
   - a money cap, when the run will call a paid service, and which other runs share it
   - how to reach the user when a question blocks the run

   When no yardstick can exist, such as a choice of pure taste, say so and stop: `/charrette` or `/sketchbook` fits better. A design with a goal has one: the tasks a user must finish on the draft.

   Done when: every item has an answer from the user or a recommendation they accepted.
5. **Dry run.** Follow `<skills>/dry-run/SKILL.md`, with two changes. Brief the loop, since the solution is not known yet: walk one example through a first version, a failed evaluation, a search and a second version, using real values from this problem, and estimate the usage of one round. This approval starts the loop, so its rule against requests that run without stopping does not apply. Done when: the user says go.

## Phase 2: Build and evaluate the first version

6. **Set up the run.** Create the run folder outside any repository that teammates pull. It holds:
   - `RUN.md`: the block below, then the agreed plan and the running workers. Rewrite the block at every step: it is what comes back after a compaction.

     ```
     Resume: type `crucible resume <absolute path of this folder>`

     ## Now
     - Goal: <the goal and its pass mark>
     - Marks: <a short name for each pass mark, such as speed, right first>
     - Real size: <how big the real data is, such as 40,000 orders, or none>
     - Ending: <end 2026-03-14 17:00, 30% of the 5-hour limit left, or none>
     - Round: <number>
     - Next: <the next action>
     - Rules: <what the plan and the user's later answers require every round>
     - Codex grading: <off, on, or on for round 3>
     - Questions: <Q7 title (default in use), Q8 title (go ahead 2026-03-14 15:40), Q9 title (blocking), or none>
     - Log rows: <rows in decisions.tsv without its header, counted when you brought this block up to date>
     ```

     Under the plan, keep an `## Architecture` section: the current design in a few lines, then one line per [architecture change](#architecture-changes).
   - `decisions.tsv`: the log, in the format of pstack's `skills/show-me-your-work/SKILL.md`. `python3 <scripts>/check_round.py rows` prints the exact form of each row named below, such as `bet` and `whole`: write them in that form. Correct a row by logging it again; a bet's limits stay.
   - `research/round<N>-<angle>.md`, one file per research worker
   - `reports/round<N>.md`, the progress report as sent
   - `runs/<timestamp>-<name>/`, one new folder per test

   Run `run_link.py start <run folder>`. Then build the yardstick and prove it both ways: it passes known-good cases and fails cases you broke on purpose. Set fresh cases aside, in several sets, since each settles one decision. Done when: both proofs are logged, and a new chat could continue from `RUN.md` alone.
7. **Prototype the first version hard**, as round 0. Follow steps 10 to 13, building from what the models already know. Where something exists today, score it as the baseline first; otherwise the best prototype becomes the baseline. Done when: a working first version has a logged score.

## Phase 3: The loop

Follow pstack's `skills/poteto-mode/playbooks/autonomous-run.md`; where it differs, this file wins. While the whole misses the pass mark, run another round: steps 8 to 13, in order.

8. **Check the last round.** Run `python3 <scripts>/check_round.py <run folder>` and do the work it says is missing until it prints `ok`. Run the search check, and check the [ending](#ending). Then work out the ceiling of every part that could close the gap, and aim the round at the highest. When none reaches the pass mark, what limits the result lies elsewhere: look there, and tell the user. Done when: the check printed `ok`, and `RUN.md` names the biggest gap between the baseline and the pass mark, its likely cause, and each part's ceiling.
9. **Search the web until there is enough to build on.** Send research workers at the gap from different angles, all using home search. Turn what is still unknown into the next queries, and search again. There is **enough** when all of these hold:
   - the cause of the gap is explained by a source or by our own measurement
   - at least two solutions not tried before are each backed by a source a worker opened
   - the last pass turned up nothing that changes the choice

   Done when: all three hold, `python3 <scripts>/check_sources.py <files>` passes, and you have opened the source behind the leading solution yourself.
10. **Write the bet**, before the prototype runs. Its `drop if:` lists limits a test can measure, each `<measure> above` or `below` a number or the baseline on the same cases, never the final goal. They stand once logged: a limit that proves wrong needs a new candidate name and a new test. Its `closest dropped:` then names the old candidate, the limit that changed and why, and its verdict row also gives the old limit's measure, so a reader sees what the change let through. Its `cheap check:` is the cheapest test that could sink it, such as saved data or 20 live cases: run it before the full build. Find its `closest dropped:` candidate by how it works, whatever its name; one that works the same way needs new evidence.
11. **Prototype several.** Build a working version of two or more competing candidates, in separate folders or worktrees. While three or more wait for a score, score them before building another. Run the full checks once, on the merged version, not once per builder. Done when: each one runs on real input.
12. **Evaluate.** Run the yardstick on each candidate and the baseline, on the same cases, a small set first.
    - **Judge one candidate by its average paired difference** from the baseline, case by case. A noisy headline such as p95 is for the whole. When timing, run the versions in turns in one run, log the machine's load at the start and end, and keep other heavy work off the machine, other chats' included.
    - **Ask each practice question once** when one pass gives the same verdict as several. Save fresh cases until the whole's likely range passes the mark.
    - Where judgement is needed, a Claude worker that built none of the candidates grades them without knowing which is which. Codex grades too when [Codex grading](references/worker-brief.md#codex-grading) covers this round.
    - When a test is blocked, run a smaller one now, and log `blocked` with the work that goes on.

    Recompute the headline number from the raw output before you believe it. Done when: every candidate has a score beside the baseline's, and every disagreement between graders is settled or asked as a [question](#questions).
13. **Keep, hold or drop, then score the whole.**
    - **Hold every limit against its result.** Give each `drop if:` measure its value in the kept row, in the limit's own unit. A crossed limit means hold or drop, however good the rest is. `tested at size` is the size the cited test really ran at; short of the real size means hold. When another score in the row comes from a smaller test, say so in the why cell, with that size.
    - **Keep every real improvement**, however small and however far the pass mark is: its average paired difference beats the baseline by more than the spread, and nothing else gets worse than the baseline. Leave out any case that appears in its own code or data. It becomes the baseline at once.
    - **Hold** one whose gain is within the spread, or that broke a drop rule the baseline breaks too.
    - **Drop** the rest, with the reason.
    - **Whole**: after the last verdict, score the product as it now stands. `gain` means one pass mark moved up by more than its spread and none fell by more than its spread. Say whether the cases were fresh or practice: only fresh ones prove it. When nothing in it changed, repeat the earlier score and say so, with no new test.

    The pass mark decides only when the run is finished, on fresh cases. Tell the user when the whole is already better than what they use today; releasing it is their decision. Done when: every candidate has a verdict, the user has the [progress report](#progress-report), and `RUN.md` is current.

Then start the next round straight away.

- **Two rounds with no gain in the whole**: the candidates probably share a wrong assumption. Test it, log `premise`, search for solutions that do without it, and tell the user.
- **Three rounds on one part with nothing kept**: that part stops. Ask the user about it, go on with other parts, and log their yes as `continue`.
- **A small problem still short after two rounds**: tell the user, ask what step 4 would have settled, and keep going.

## Ending

The loop ends when the pass mark is met on fresh cases, when the user stops it, or when an ending they set arrives. **With no ending set, it keeps going** for as many rounds as it takes. Offer an ending once at most, and record "none" when they pass. A smaller goal, a lower pass mark or a last round is a [blocking question](#questions): keep working on the goal as agreed.

- **A deadline, a usage target, or both**: follow [`references/deadline.md`](references/deadline.md).
- **A pause the user asks for**: write `PAUSED` in the Ending line, stop the workers, and start nothing until they say resume.
- **A usage limit hit with no ending set**: note where you are in `RUN.md`, schedule a wake for the reset, and carry on from there.
- **A money cap**: stop paid calls when it is reached and ask the user. Trust the spending record only after comparing it with every paid call one test really made, from the app's own traces or the service's bill. Compare again whenever a candidate adds a call, and add up the records of all runs that share the cap.

## Skills the user adds

A skill the user names with Crucible **does the step it was made for, in every round**, and Crucible keeps the loop: `sketchbook`, for example, does steps 9 and 11, and its drafts are the candidates. Graders try each draft in a real browser, and taste is asked as a question. Read its `SKILL.md`, write in the Rules line which step it serves, and put its path in the brief of each worker who does that step. When it is not installed, tell the user and carry on without it. It decides how its step is done; Crucible decides whether the result is good enough. Its questions and "pick one" stops become [questions](#questions) here.

## Search check

Find the tool by searching for `tether`, then run one short query on a common topic and read the text that comes back. Home search is **down** when the tool is missing (tether needs reconnecting in their claude.ai connector settings) or the reply holds no links, such as `<machine> is offline.` (their home computer needs to be on). Then stop after that one query, since failed calls can hang for minutes, and tell the user, by push notification if they are away. In Phase 1, wait for their answer. In the loop, use the built-in search, plus Codex's own when it is installed, and try home search again next round. When only some of its engines fail, tell the user which one in chat, once per outage, go on with the others, and name it in the progress report.

## Progress report

Sent in full after every round, with its links, and whenever asked. Build it from `decisions.tsv` and `research/`, in plain words, two minutes to read:
- **Where it stands**: the round number, how many cases, and every pass mark by its name in the Marks line, with the whole's score now, on fresh or practice cases, the size of the data it ran on, and the score of what exists today, failed or worse ones first
- **What the web gave us**: the main sites found, as links, with what was accepted, what was rejected and why
- **What we tried**: each candidate kept, held or dropped, with its score and the reason
- **What went wrong**, your own mistakes included
- **What happens next**, and what was spent
- **Questions for you**: every open one, in the [question format](#questions), or "none"
- **Architecture**: each change proposed, approved, rejected or gone ahead without an answer since the last report

## Questions

Once the loop runs, **ask early and keep working**. Show a question in chat as soon as it comes up, a worker's included. Ask only for decisions: workers look up facts, and prototypes settle what a test can.

```
❓ **Q7** - **<title>**: <the decision in plain words, with the choices and what each one changes>

➡️ <your recommended answer, and why>

⏳ <what you are doing meanwhile>
```

Word it so that "yes" accepts the recommendation. A question keeps its number for the whole run, so the user can answer "7 yes, 9 no" at any time. Ask in the chat text, since a dialog holds up the work.

- **Not blocking**, which is most of them: go ahead on your recommended answer, and log it as an assumption.
- **Blocking**: a wrong guess would ruin the result, waste a round or more, or do something that cannot be undone or that the plan does not allow. Mark it **🛑 Blocking**, reach the user the way the plan agreed, and pause only the work that depends on it.

When an answer comes, log it, tell the workers it affects, and redo whatever rested on a different assumption. Silence never approves a blocking question.

### Architecture changes

An **architecture change** adds, removes or replaces a component, a data store, a data shape others rely on, a service or a dependency, or changes the agreed plan. **Every one goes to the user**, however obvious, a worker's included. Ask it in the question format, marked **🏛️ Architecture**: what changes, what it replaces, how hard it is to undo, and in the ⏳ line the time you go ahead, **90 minutes after asking**. A blocking one gets no such time.

- **On asking:** write `Q8 title (go ahead YYYY-MM-DD HH:MM)` on the Questions line, from the clock (`date`), and `Q8 | <change> | recommended: <your answer and why> | open` under `## Architecture`. Schedule a one-time wake for that minute (`CronCreate`, `recurring: false`), again after a reload when `CronList` no longer shows it. Send a push notification if the user is away. Until then, build at most a throwaway prototype of it.
- **At that time with no answer:** go ahead on the recommendation written there, and tell the user.
- **On any outcome:** change `open` to `approved`, `rejected` or `went ahead <time>`, log it, and take it off the Questions line. A late answer still counts.

## Finish

Once the user agrees the run is over, or their end has come, take any `PAUSED` out of the Ending line and run `check_round.py` once more. Log and report the finished work it says is missing, start no new work for it, and name the rest in the last progress report, under **What went wrong**. Then run `python3 <scripts>/run_link.py end`. For a small problem, the last progress report closes the run. Otherwise follow dry-run's debrief step and [`references/postmortem.md`](references/postmortem.md). Done when: both are delivered, and every tally row is Done or Dropped, or has a next step.
