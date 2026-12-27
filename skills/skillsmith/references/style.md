# The style

Distilled from Matt Pocock's skills (aihero.dev). The standard `skillsmith` forges against — every question in the interview, every derivation, every audit row traces to a section here. Where the `writing-for-agents` skill (`mattpocock-skills:writing-for-agents`) already says it, this file points there instead of repeating it; §6–§8 and §10 are skillsmith's own.

## 1. Predictability

A skill exists to wrangle determinism out of a stochastic system. The root virtue is the agent taking the same **process** every run — not producing the same output. Every principle below serves this.

## 2. Two loads

See **The two loads** in the `writing-for-agents` skill (`mattpocock-skills:writing-for-agents`), and its `SKILL-MECHANICS.md` for invocation choice and router skills. Default for a forged skill: model-invoked, since `disable-model-invocation: true` also hides it from a plain-words request such as "use crucible". A skill that should fire only on request says so in its description: "Use only when the user names <skill>."

## 3. Information hierarchy

See **Information hierarchy** in the `writing-for-agents` skill (`mattpocock-skills:writing-for-agents`): steps vs reference, progressive disclosure by the branch test, co-location, sprawl.

## 4. Leading words

See **Leading words** in the `writing-for-agents` skill (`mattpocock-skills:writing-for-agents`).

## 5. Completion criteria

See **Steps and completion criteria** in the `writing-for-agents` skill (`mattpocock-skills:writing-for-agents`). Every step ends on a criterion that is checkable and, where it matters, exhaustive.

## 6. Difficulty asymmetry — the agent as learner

Skill text teaches the agent, and Matt's teaching asymmetry transfers whole:

> For acquiring knowledge, difficulty is the enemy. For skill acquisition, difficulty is the tool.

- **Reference sections = knowledge**: make them frictionless. Glossaries, co-location, leading words that recruit priors — difficulty here just eats the working memory needed for understanding.
- **Steps = skills**: make them demanding. Checkable, exhaustive completion criteria are the desirable difficulty that forces effortful, thorough execution.

## 7. ZPD set — only when the skill teaches a human

When the skill being forged is itself educational, spend interview time on:

- **Mission** — why the learner wants this. Ungrounded lessons feel abstract; the mission decides what to teach next.
- **Zone of proximal development** — the learner always challenged *just enough*: within reach, never trivial.
- **Fluency vs storage strength** — in-the-moment retrieval gives an illusory sense of mastery; long-term retention is the goal. Build storage via retrieval practice, spacing, and (for skills practice) interleaving.
- **Feedback loops** — every practice element gives feedback as immediately as possible, ideally automatically.

## 8. Socratic rules

The interview discipline, everywhere a skill talks to its user:

- **Ask in rounds.** Each round asks every question whose prerequisites are settled, numbered. A question whose answer depends on another open question waits for a later round.
- **Recommended answer first**, every question — sparring partner, not blank slate.
- **Decisions are the user's; facts are looked up.** Anything the filesystem or tools can answer is never a question. An agent that answers its own questions has broken the interview.
- **Dependency order** — the decisions other decisions hang on go in the earliest round.

## 9. Style rules

Positive framing, single source of truth and the no-op test live under **Leading words** and **Pruning** in the `writing-for-agents` skill (`mattpocock-skills:writing-for-agents`). Two more rules apply here:

- **Vocabulary discipline.** Define terms exactly and list the near-synonyms to avoid ("say *seam*, not boundary"). Record **rejected framings** so future readers know what was considered and why it lost.
- **Cite the giants.** A borrowed concept names its source (Feathers' seams, Fowler's smells, Bjork's desirable difficulty).

## 10. Generalise

A skill is prompted by one scenario and spends its life on others. A line **overfits** (machine learning's term) when it works only for the scenario that prompted it.

- **Domain** — the skill's purpose sentence sets how far it must reach. A skill bound to one project on purpose has that project as its domain, so the project's own names and paths belong in it.
- **Held-out test** — name three cases inside the domain that the prompting scenario did not supply, as unlike each other as the domain allows. Walk every line against each case. A line that gives wrong guidance or has nothing to refer to there overfits.
- **Cure** — replace the line with the rule the scenario was one instance of. If it is right for only some cases, keep it and state the condition that selects them.
- **Floor** — stop at the most general wording that still passes the no-op test (§9). "Run `npm test`" generalises to "run the project's own test command"; "verify your work" has gone too far.
- **Examples illustrate** — state the rule so that it stands with the example deleted, then mark the example as one.
