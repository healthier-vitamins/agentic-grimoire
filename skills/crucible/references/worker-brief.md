# Worker brief

Every worker gets a brief with these parts. Give file paths, not pasted content.

1. **First line**: `Read <pstack install path>/skills/poteto-mode/worker.md before anything else.`, with the real path filled in.
2. **Goal**: the user's goal, this round's gap, and the current score against the pass mark.
3. **Already settled**: the paths of `RUN.md` and `decisions.tsv`. Dropped candidates stay dropped unless there is new evidence.
4. **Limits**: files it may change, data that must stay local, its spending cap.
5. **Output**: one file at a named path, plus a reply of ten lines at most. Questions for the user go to the orchestrator, each with a recommended answer: at once when one blocks the job, otherwise in the reply. A new chat session also gets the orchestrator chat's session ID, and sends its reply there when it finishes or gets stuck.

## Research workers also get

- **Stance**: a PhD researcher, or a principal architect at a company that runs this at scale. Primary sources first: papers, official docs, engineering write-ups with numbers. Weigh sample size and how closely the setting matches ours. Our own measured runs outrank any outside source.
- **Search**: home search, by its full tool name. Each reply has a section from Google, from Claude and from Codex. It returns titles, links and summaries only, so open the pages that matter. If it is down, report at once.
- **Depth**: many queries, not one. Follow a good source to what it cites, look for evidence against the leading idea, and use each answer to write the next query. Report what is still unknown.
- **Private data**: search for the method, never with the user's data, names or queries.
- **Evidence**: each claim names its source, or is marked measured, inferred or guess. End with `## Sources`, one line per source you considered, rejected ones included:
  `- <full URL> | read or seen | <which search found it> | accepted or rejected | <what it says and why you accepted or rejected it>`
  `read` means you opened the page, `seen` means the summary only.
- **Reversal**: what finding would change the recommendation.

## Grading workers also get

- Everything the graded thing was given. Two graders can agree and both be wrong because the same input was missing from both packs.
- Shuffled items with no hint of which candidate made them.

## When a worker runs on Codex

- Run `codex exec` with input closed (`< /dev/null`). With input open it waits forever.
- Its own web search is for when home search is down. Mark those sources `Codex direct`.
- Stop a run whose log has not grown for 10 minutes.
- At its usage limit, a Claude worker takes the job, and the log says so.
