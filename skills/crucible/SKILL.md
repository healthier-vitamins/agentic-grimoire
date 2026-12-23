---
name: crucible
description: Agree a plan, then loop on its own (web research, prototype, test) and keep only what beats the baseline.
argument-hint: "<problem to solve> | resume <run folder>"
disable-model-invocation: true
---

Goal: solve a problem whose best answer is not known yet. Every candidate goes through the **crucible**: web evidence proposes it, a prototype makes it real, a test against the baseline decides whether it survives.

The user approves the plan once, then the loop runs without them.

## Your role: orchestrator

This chat is the **orchestrator** from the first message until the user ends that role, through every round, after the finish, and for every later request they make here.

- **Workers do the work.** Research, code, prototypes, tests, grading, long reads and fact-finding each go to a worker, small jobs included. A worker is a Claude subagent, a Codex run, or a new chat session.
- **You keep** the conversation with the user, the plan, `RUN.md` and the log, the briefs, and the short checks that prove a worker's result. When a check finds a fault, send the fix to a worker.
- **Choosing a worker:** a subagent or a Codex run by default. Start a new chat session when the user asks for one, or when the job is one they will want to open and steer themselves.
- **Results come back here.** Every worker reports to this chat, and you check the result, record it in `RUN.md` and tell the user.
- **A new request mid-run** gets the same treatment: plan it, brief a worker, keep the loop going, and report when the result is in. Answer directly only what this chat and the run folder already hold.

For `resume <run folder>`, read its `RUN.md` and start at step 8.

## Vocabulary

- **Yardstick**: the test that says whether a candidate is better, with its pass mark. Say *yardstick*, not eval or metric.
- **Baseline**: the yardstick's score for what exists today.
- **Candidate**: one proposed change. It ends *kept* or *dropped*.
- **Fresh cases**: test cases no candidate has been tuned on. Once a fix is built against a case, that case is *used*.
- **Home search**: the `web_search` tool of the user's **tether** connector. It searches from their home computer, so it works only while that computer is on.

## Phase 1: Plan with the user

`<skills>` is the folder that holds this skill's folder. `tally` and `dry-run` refuse the Skill tool, so read their files and follow them.

1. **Load poteto-mode.** Follow `<skills>/ensure-poteto/SKILL.md`. Done when: its text is in context. The pstack files named below sit under the install path this step finds.
2. **Prove the search works.** Follow [Search check](#search-check), once from this chat and once from inside each kind of worker the run will use, since a worker can lack a connector this chat has. Done when: every kind of worker has returned a real result, or the user has chosen how to go on without it.
3. **Tally.** Follow `<skills>/tally/SKILL.md` for the scope. Done when: the table is shown.
4. **Drill the plan.** Ask in rounds: every question whose prerequisites are settled, numbered, each with your recommended answer. Send workers to look up facts, so that only decisions reach the user. After each round, show the tally rows that changed. Settle all of these:
   - the problem, who has it, and what is out of scope
   - the yardstick, its pass mark, and who has the final say on a disputed result
   - what a worker may change, and what stays read-only
   - which data must never leave this machine, search queries included
   - spending: money cap with checkpoints, and how much of the usage limit to leave free
   - when to interrupt the user, and how to reach them

   When no yardstick can exist, such as a choice of pure taste, say so and stop: `/charrette` or `/sketchbook` fits better.

   Done when: every item has an answer from the user or a recommendation they accepted.
5. **Dry run.** Follow `<skills>/dry-run/SKILL.md`, with two changes. Brief the loop, since the solution is not known yet: walk one example candidate from search to kept or dropped, using real values from this problem. Its rule against requests that run without stopping does not apply here, because this approval is what starts the loop. Done when: the user says go.

## Phase 2: Set up the run

6. **Create the run folder** outside any repository that teammates pull, because its rules and notes are personal. It holds:
   - `RUN.md`: the agreed plan, the current round, running workers, open questions, and as its first line `Resume: read <absolute path of this SKILL.md>, then this file.`
   - `decisions.tsv`: the log, in the format of pstack's `skills/show-me-your-work/SKILL.md`
   - `research/`, and `runs/<timestamp>-<name>/`, one new folder per test

   Done when: a new chat could continue from `RUN.md` alone.
7. **Build the yardstick before any candidate.** Prove it both ways: it passes known-good cases and fails cases you broke on purpose. Set fresh cases aside now. Done when: both proofs and the baseline are logged, with the spread over repeated runs.

## Phase 3: The loop

Follow pstack's **autonomous run** playbook (`skills/poteto-mode/playbooks/autonomous-run.md`), except that the stop conditions below replace its own. One round is steps 8 to 13.

8. **Re-anchor.** Re-read this file and `RUN.md`, load poteto-mode if its text is gone, and check spending and usage against the caps. Run the search check. Done when: `RUN.md` names this round's biggest gap to the pass mark.
9. **Research that gap on the web.** Two workers write blind to each other, then each reviews the other's file. One of them runs on Codex when `codex` is installed. Brief them from [`references/worker-brief.md`](references/worker-brief.md). Done when: `python3 <this skill's folder>/scripts/check_sources.py <file>` passes for each file, and you have opened the source behind the leading claim yourself.
10. **Write the bet.** For each candidate, log what it should change and the result that would drop it. Done when: this is logged before the prototype runs.
11. **Prototype several, small.** Build the cheapest real version of two or more competing candidates, in separate folders or worktrees. Done when: each one runs on real input.
12. **Test.** Score each candidate and the baseline on the same cases, a small set first. When a person or a model grades, hide which candidate is which. Recompute the headline number from the raw output before you believe it. Done when: every candidate has a score beside the baseline's.
13. **Keep or drop.** Keep a candidate only when it beats the baseline by more than the spread and makes nothing else worse. Then confirm it on fresh cases and a larger set. Log dropped candidates with the reason, so no later round repeats them. Done when: every candidate is kept or dropped in the log, `RUN.md` is current, and the round update is sent.

Start the next round straight away. Stop when:
- the pass mark is met on fresh cases, or
- a cap is reached, or
- two rounds in a row keep nothing. First test the assumption those candidates shared. If that also fails, bring the user what you learned and the choice it leaves them.

## Search check

Find the tool by searching for `tether`, then run one short query on a common topic and read the text that comes back. An outage arrives as a normal result, such as `<machine> is offline.`, not as an error. Home search is **down** when the tool is missing, or when the reply holds no links.

When it is down:
1. Stop after that one query. Each failed call can hang for minutes.
2. Tell the user in your next message, and by push notification if they are away: home search is down, since when, and that their home computer needs to be on and connected.
3. In Phase 1, wait for their answer. In the loop, carry on with the built-in search and mark each source with the tool that found it.
4. Check home search again at the start of every round, and say when it is back.

A worker that finds it down reports to you at once and does not switch by itself.

## Round update

Plain words, one minute to read:
- what was kept and dropped, with score against baseline and how many cases
- what the web research changed, and which search tool was used
- what went wrong, your own mistakes included
- spending so far
- **open questions**: one numbered list that keeps its numbers between rounds, each with your recommendation

Work on everything an open question does not block. Interrupt the user only for what the plan agreed, or for something that cannot be undone.

## Finish

Follow dry-run's debrief step. Report the final score on fresh cases, what was kept, the strongest candidates you dropped and why, and what is still unproven. Done when: every tally row is Done or Dropped, or has a next step.
