# Worker brief

Every worker gets a brief with these parts. Give file paths, not pasted content.

1. **First line**: `Read <pstack install path>/skills/poteto-mode/worker.md before anything else.`, with the real path filled in.
2. **Goal**: the user's goal, this round's gap, and the current score against the pass mark. In a `sessions` run: the user's goal and this session's job.
3. **Already settled**: the paths of `RUN.md` and `decisions.tsv`. Dropped candidates stay dropped unless there is new evidence.
4. **Stance**: a PhD researcher, or a principal architect at a company that runs this at scale.
5. **Limits**: files it may change, data that must stay local, its spending cap. Research and building workers never open the fresh cases or the list of cases a version missed, so describe the gap to them in general words, with no case IDs, in `RUN.md` and `decisions.tsv` too, since every worker reads those. Diagnoses and grading files name test cases by ID only. Research, code, comments and unit tests use made-up examples.
6. **Output**: one file at a named path, plus a reply of ten lines at most that names the exact model it ran on. Questions for the user go to the orchestrator, each with a recommended answer: at once when one blocks the job, otherwise in the reply. An architecture change (a component, data store, shared data shape, service or dependency added, removed or replaced) is reported as a question before it is built on. A new chat session also gets the orchestrator chat's `local_…` ID, and sends its reply there when it finishes or gets stuck.

## Research workers also get

- **Sources**: primary ones first: papers, official docs, engineering write-ups with numbers. Weigh sample size and how closely the setting matches ours. Our own measured runs outrank any outside source.
- **Search**: home search, by its full tool name. Each reply has a section from Google, from Claude and from Codex. It returns titles, links and summaries only, so open the pages that matter. When only some of them fail, go on with the others and name the failed one in your reply. If it is down, report at once and wait for the orchestrator's word before using another search.
- **Depth**: many queries, not one. Follow a good source to what it cites, look for evidence against the leading idea, and use each answer to write the next query. Report what is still unknown.
- **Private data**: search for the method, never with the user's data, names or queries.
- **Evidence**: each claim names its source, or is marked measured, inferred or guess. End with `## Sources`, one line per source you considered, rejected ones included, with these exact words in the second and fourth fields, since a script checks them:
  `- <full URL> | read or seen | <which search found it> | accepted or rejected | <what it says and why you accepted or rejected it>`
  `read` means you opened the page, `seen` means the summary only.
- **Reversal**: what finding would change the recommendation.

## Grading workers also get

- Everything the graded thing was given. A grader missing an input can be wrong without knowing it, and two can agree and both be wrong.
- Shuffled items with no hint of which candidate made them.

## Codex grading

The Codex grading line in `RUN.md` says when Codex judges beside Claude, neither seeing the other's answers:

- `on`: until the user turns it off.
- `on for round <N>`: for one round, or when their words could mean either (say so in one line). It means the current round, or the next if this one is graded, plus any review still owed. Then back to `off`.
- `off`: no Codex review is run, owed or reported missing.

If Codex is missing, log it. If it is out of quota, Claude's grade stands for now: log `codex owes <name>:` with the reset time in the result cell, schedule a wake for then, run the review, and log `codex done <name>:`.

## When a worker runs on Codex

- Run `codex exec` with input closed (`< /dev/null`). With input open it waits forever.
- Its own web search is for when home search is down. Mark those sources `Codex direct`.
- Stop a run whose log has not grown for 10 minutes.
- At its usage limit, a review it owes waits for the reset, as [Codex grading](#codex-grading) says. A Claude worker takes any other job, and the log says so.
