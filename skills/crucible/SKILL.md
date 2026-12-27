---
name: crucible
description: Solve a problem you don't know how to solve. Prototype, evaluate, search the web for a better way, and loop until it works.
argument-hint: "<problem or goal> [until <ending>] | status | postmortem | resume <run folder>"
disable-model-invocation: true
---

Goal: solve a problem that **the user does not know how to solve either**. They bring the goal. Claude, Codex, their own web search and poteto-mode find the answer together, by building versions, judging them, and searching for a better way until one works.

```
agree the goal and plan  →  build the first version  →  evaluate it
                                                           │
                              good enough on fresh cases? ─┴─ yes → finish
                                                           │ no
        ┌──────────────────────────────────────────────────┘
        ▼
   load poteto-mode → search the web until there is enough to build on
        ▲                                   │
        │                                   ▼
        └── log it ← evaluate ← prototype new solutions
```

Two things set it apart from a loop that only retries, such as a Ralph loop. **Every round brings in new knowledge from the web** before it builds again, and **every round runs in poteto-mode**. The user approves the plan once, then the rounds run without them.

## What was typed

- A problem or goal → start at Phase 1. Words such as `until 20% of Claude is left by 12pm` are the [ending](#ending).
- `status`, or any question about progress → give the [progress report](#progress-report) while the loop keeps running.
- `postmortem`, or a request for a review of the run → follow [`references/postmortem.md`](references/postmortem.md) while the loop keeps running.
- `resume <run folder>` → read its `RUN.md`, then start at step 8.

`status` and `postmortem` use this chat's run. In a chat with no run, ask for the run folder.

## Your role: orchestrator

This chat is the **orchestrator** from the first message until the user ends that role, through every round, after the finish, and for every later request they make here.

- **Workers do the work.** Research, code, prototypes, tests, grading, long reads and fact-finding each go to a worker, small jobs included. A worker is a Claude subagent, a Codex run, or a new chat session. Brief each one from [`references/worker-brief.md`](references/worker-brief.md).
- **You keep** the conversation with the user, the plan, `RUN.md` and the log, the briefs, and the short checks that prove a worker's result. When a check finds a fault, send the fix to a worker.
- **Choosing a worker:** a subagent or a Codex run by default. Start a new chat session when the user asks for one, or when the job is one they will want to open and steer themselves.
- **Results come back here.** Every worker reports to this chat, and you check the result, record it in `RUN.md` and tell the user.
- **A new request mid-run** gets the same treatment: plan it, brief a worker, keep the loop going, and report when the result is in. Answer directly only what this chat and the run folder already hold.

## Vocabulary

- **Yardstick**: the test that says how good a version is, with its pass mark. Say *yardstick*, not eval or metric.
- **Baseline**: the best version so far and its score. Each kept candidate becomes the new baseline.
- **Candidate**: one proposed solution. It ends *kept* or *dropped*.
- **Fresh cases**: test cases no candidate has been tuned on. Once a fix is built against a case, that case is spent.
- **Home search**: the `web_search` tool of the user's **tether** connector. One call runs Google, Claude's search and Codex's search on their home computer and returns all three together. It works only while that computer is on.

## Phase 1: Agree the goal and the plan

`<skills>` is the folder that holds this skill's folder. `tally` and `dry-run` refuse the Skill tool, so read their files and follow them.

1. **Load poteto-mode.** Follow `<skills>/ensure-poteto/SKILL.md`. The pstack files named below sit under the install path it finds. Done when: its text is in context.
2. **Prove the search works.** Follow [Search check](#search-check), once from this chat and once from inside each kind of worker that will search, since a worker can lack a connector this chat has. Done when: each has returned a real result, or the user has chosen how to go on without it.
3. **Tally.** Follow `<skills>/tally/SKILL.md` for the scope. Done when: the table is shown.
4. **Drill the plan.** Ask in rounds, in the [question format](#questions): every question whose prerequisites are settled, then wait for the answers. The user may not know what a good solution looks like, so propose one and let them react. Send workers to look up facts, so that only decisions reach the user. After each round, show the tally rows that changed. Settle all of these:
   - the goal, who it is for, and what is out of scope
   - the yardstick, its pass mark, and who has the final say on a disputed result
   - what a worker may change, and what stays read-only
   - which data must never leave this machine, search queries included
   - a money cap, when the run will call a paid service
   - how to reach the user when a question blocks the run

   When no yardstick can exist, such as a choice of pure taste, say so and stop: `/charrette` or `/sketchbook` fits better.

   Done when: every item has an answer from the user or a recommendation they accepted.
5. **Dry run.** Follow `<skills>/dry-run/SKILL.md`, with two changes. Brief the loop, since the solution is not known yet: walk one example through a first version, a failed evaluation, a search and a second version, using real values from this problem, and estimate the usage of one round. Its rule against requests that run without stopping does not apply here, because this approval is what starts the loop. Done when: the user says go.

## Phase 2: Build and evaluate the first version

6. **Set up the run.** Create the run folder outside any repository that teammates pull, because its rules and notes are personal. It holds:
   - `RUN.md`: the agreed plan, the ending, the current round, running workers, open questions, and as its first line `Resume: read <absolute path of this SKILL.md>, then this file.`
   - `decisions.tsv`: the log, in the format of pstack's `skills/show-me-your-work/SKILL.md`
   - `research/`, one file per research worker per round
   - `runs/<timestamp>-<name>/`, one new folder per test

   Then build the yardstick and prove it both ways: it passes known-good cases and fails cases you broke on purpose. Set fresh cases aside. Done when: both proofs are logged, and a new chat could continue from `RUN.md` alone.
7. **Prototype the first version hard.** Follow steps 10 to 13, building from what the models already know. Where something exists today, score it as the baseline first; otherwise the best prototype becomes the baseline. Done when: a working first version has a logged score.

## Phase 3: The loop

Follow pstack's `skills/poteto-mode/playbooks/autonomous-run.md`. While the latest result misses the pass mark, run another round: steps 8 to 13, in order, every round.

8. **Load poteto-mode and re-anchor.** Re-read this file and `RUN.md`. Follow `<skills>/ensure-poteto/SKILL.md` again, since a long chat loses poteto's text. Run the search check, and check the [ending](#ending). Done when: the log has this round's start row, and `RUN.md` names the biggest gap between the baseline and the pass mark, with its likely cause.
9. **Search the web until there is enough to build on.** Send research workers at the gap from different angles, all using home search. Read what comes back, turn what is still unknown into the next queries, and search again. There is **enough** when all of these hold:
   - the cause of the gap is explained by a source or by our own measurement
   - at least two solutions not tried before are each backed by a source a worker opened
   - the last pass turned up nothing that changes the choice

   Done when: all three hold, `python3 <this skill's folder>/scripts/check_sources.py <file>` passes for each research file, and you have opened the source behind the leading solution yourself.
10. **Write the bet.** For each candidate, log the sources it came from, what it should change, and the result that would drop it. Done when: this is logged before the prototype runs.
11. **Prototype several.** Build a working version of two or more competing candidates, in separate folders or worktrees. Done when: each one runs on real input.
12. **Evaluate with Claude and Codex.** Run the yardstick on each candidate and the baseline, on the same cases, a small set first. Where judgement is needed, Claude and Codex each grade without seeing the other's answers or which candidate is which. When Codex is missing or out of quota, Claude grades alone and the log says so. Recompute the headline number from the raw output before you believe it. Done when: every candidate has a score beside the baseline's, and every disagreement between graders is settled or asked as a [question](#questions).
13. **Keep or drop, and log it.** Keep a candidate only when it beats the baseline by more than the spread of repeated runs and makes nothing else worse, then confirm it on fresh cases and a larger set. Log the reason either way, so no later round repeats a dropped one. Done when: every candidate is kept or dropped in the log, `RUN.md` is current, and the user has the [progress report](#progress-report) with every open question.

Then start the next round straight away, while the questions wait for answers.

**When two rounds in a row keep nothing**, the candidates probably share a wrong assumption. Write it down, test it directly, and search for solutions that do without it. Tell the user about the change of direction and keep going.

## Ending

The loop ends when the pass mark is met on fresh cases, when the user stops it, or when an ending they set arrives. **With no ending set, it keeps going** for as many rounds as it takes. Offer an ending once at most, and record "none" when they pass.

- **A share of usage left by a time**, such as "20% of Claude left by 12pm": read the real usage figure before starting each worker. Start one only when its expected use still leaves that share free at that time. A limit that resets before then starts a new count.
- **A usage limit hit with no ending set**: note where you are in `RUN.md`, schedule a wake for the reset, and carry on from there.
- **A money cap**: stop paid calls when it is reached and ask the user.

## Search check

Find the tool by searching for `tether`, then run one short query on a common topic and read the text that comes back. An outage arrives as a normal result, such as `<machine> is offline.`, not as an error. Home search is **down** when the tool is missing, or when the reply holds no links.

When it is down:
1. Stop after that one query. Each failed call can hang for minutes.
2. Tell the user in your next message, and by push notification if they are away: home search is down and since when. A missing tool means tether needs reconnecting in their claude.ai connector settings. An offline reply means their home computer needs to be on.
3. In Phase 1, wait for their answer. In the loop, carry on with the built-in search, plus Codex's own search when it is installed.
4. Check home search again at the start of every round, and say when it is back.

A worker that finds it down reports to you at once and does not switch by itself.

## Progress report

Sent after every round and whenever asked. Build it from `decisions.tsv` and `research/`, not from memory. Plain words, two minutes to read:
- **Where it stands**: the score against the pass mark, how many cases, and the round number
- **What the web gave us**: the main sites found, as links, with what was accepted, what was rejected and why
- **What we tried**: each candidate kept or dropped, with its score and the reason
- **What went wrong**, your own mistakes included
- **What happens next**, and what was spent
- **Questions for you**: every open one, in the [question format](#questions), or "none"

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

## Finish

Follow dry-run's debrief step and [`references/postmortem.md`](references/postmortem.md). Done when: both are delivered, and every tally row is Done or Dropped, or has a next step.
