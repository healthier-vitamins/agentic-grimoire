# Postmortem

A review of the run so far, for the user to judge how it was solved. It blames causes, not people or models. It changes nothing in the run.

1. **Send a worker that did none of the run's work** to read `RUN.md`, `decisions.tsv`, `research/` and `runs/`. It compares each logged claim with the file it points to, and lists the claims that do not hold. Done when: every kept, held and dropped candidate has been checked.
2. **Write `postmortem-<date>.md`** in the run folder, in plain words, in this order:
   - **Outcome**: the goal, the first score, the score of the newest `whole` row (the baseline's in an old log without one), and whether the pass mark is met
   - **Rounds**: one table row per round, with the gap, what was searched, what was tried, the verdicts, and whether the whole product gained
   - **Web research**: sources that led to a kept candidate, sources we accepted that did not help, and sources we rejected, each with its link and the reason
   - **What worked, and what did not**: each with its cause
   - **Mistakes and lost time**: outages, wrong grades, broken tests and repeated work, each traced to its first cause, with the change that would prevent it
   - **Still unproven**: claims that failed step 1, or that rest on few cases
   - **Next**: the strongest idea not tried yet, and what would make you stop

   Done when: every number and link traces to a file in the run folder.
3. **Show it in chat** as a short summary with a link to the file. A mistake that will recur in this run goes into `RUN.md` as a rule for the next round.
