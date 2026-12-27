---
name: review-all
description: Review one diff for business rules, code quality, conventions and security at trust boundaries. Use when the user asks for review-all.
argument-hint: "[fixed point, default: the default branch]"
---

Run the reviews below on one shared diff and report each one's findings. This is review only. Leave the code untouched.

## 1. Pin the diff

- Fixed point: the argument, else the repo's default branch: `git symbolic-ref --short refs/remotes/origin/HEAD` (for example `origin/development`), else whichever of `main` or `master` exists (`git rev-parse --verify --quiet <branch>`). When none resolves, ask the user for the fixed point.
- Diff file: write the diff once, then give every reviewer that file in place of its own default, so all of them review the same changes. It runs from the merge-base to the working tree, so uncommitted work and new untracked files count; ignored files stay out. `git diff --no-index` exits 1 when it finds a difference, so only a higher exit status is an error.

  ```bash
  base=$(git merge-base <fixed point> HEAD)
  review_diff=<scratch folder>/review-all.diff
  git diff "$base" > "$review_diff"
  git ls-files --others --exclude-standard -z | while IFS= read -r -d '' file; do
    git diff --no-index -- /dev/null "$file" >> "$review_diff" || [ $? -eq 1 ] || echo "could not diff $file" >&2
  done
  ```

- Rule sources: the user's request, the repo's plan file (`PLAN.md`), and any spec, ticket, policy or data dictionary that the request, branch name, commits or PR description points to. Open each one you can reach and list any you can't. Use a commit message as a source only when nothing better exists, and say so, because the author of the code wrote it.

When the diff file is empty, report "No changes to review" and stop.

**Done when:** the fixed point resolves, and you hold the diff file's path, the list of changed files in it (`grep '^diff --git' "$review_diff"`) and the rule sources, or you reported that there are no changes.

## 2. Run the reviewers

Run the first three one after another, giving each the diff file. Invoke each with the Skill tool; in a harness without one (Codex), read the skill's `SKILL.md` and follow it. A reviewer that is not installed gets a recorded skip, "skipped: not installed". Each report names the files it reviewed.

1. `mattpocock-skills:code-review`: pass the fixed point and the rule sources.
2. `ponytail:ponytail-review`.
3. `security-review`: only when the diff touches a trust boundary: auth or sign-in, secrets or tokens, permissions or tool gates, or input from outside (web pages, chat messages, HTTP requests, tool results, files the user uploads). Otherwise record "skipped: no trust boundary in the diff" and the files you checked.
4. Conventions audit: run it yourself with the steps in section 3. It is not a separate skill.
5. Business rules: run section 4 even when no convention applies or a reviewer is unavailable.

**Done when:** every reviewer has returned a report or a recorded skip.

## 3. Conventions audit

Code that works can still leave out a standard practice that a senior engineer expects: a retry without jitter, a write without a transaction, an endpoint without an authorisation check. Tests pass and the omission bites in production. This audit names every such omission.

Read [`references/conventions.md`](references/conventions.md), the checklist grouped by category. For every changed hunk, find the categories its code touches, then check every row in those categories. A row applies only when its **Trigger** matches the code. This keeps false positives out: jitter applies to retries against a shared or remote dependency, not to a single local call.

When no trigger matches, record "not applicable: no convention applies to the diff" with the files checked and continue to section 4.

Report each departure in this form:

```
[SEVERITY] (confidence: N/10) path:line — <departure from the convention>
  Why: <the convention + one-line rationale>
  Fix: <concrete change>
  Ref: <canonical source, if any>
```

- Severity: P1 (will bite in production), P2 (should fix), P3 (nit).
- Confidence decides what you show. 9-10 (certain from reading the code, still inferred) and 7-8: show. 5-6: show, labelled "medium confidence". 3-4: appendix only. 1-2: only if P1.
- End with a one-line verdict: clean, or the count per severity.

When a change departs from a convention that a senior would expect but the checklist does not list, report it anyway and say it should be added to `references/conventions.md`.

**Done when:** every applicable row in every touched category is marked clear or violated against every relevant hunk, or the audit is recorded as not applicable. A touched category that you did not check makes the audit incomplete.

## 4. Validate business rules

For each behaviour the diff affects, cite the rule from the rule sources in section 1. Derive expected outcomes independently of the implementation and its tests. Where sources conflict or a rule is missing, record the question that would settle it.

- Map each required field, condition and exception to the code that decides the outcome. Match by meaning across layers. Follow relevant calls into unchanged code and distinguish existing defects from regressions.
- Try to disprove each assumption. Check just below, at and just above a threshold. For field restrictions, populate each protected field alone and trace what an allowed and a denied user would receive. Check storage, responses, exports and display separately wherever the rule applies.
- Identify the test that would fail if each condition were dropped. Flag missing coverage separately from a rule violation. A test that builds its expectations from the same production list can miss the same omission.

Report each violated rule in this form, with the severities from section 3:

```
[SEVERITY] path:line — <rule broken>
  Source: <where the rule is written>
  Expected: <outcome the rule requires>
  Actual: <outcome the code gives>
  Fix: <concrete change>
```

**Done when:** the business rules section lists each rule, source, expected outcome, code evidence and test coverage. Mark each rule **clear**, **violated** or **unproven**. Give the missing evidence for unproven cases. If the diff touches no business rule, state why it is **not applicable**.

## 5. Report

Give each reviewer, the conventions audit and business rules their own `##` heading. Keep the reviewers separate: a finding two reviewers raised stays under both, marked "(also in X)".

Label every finding **measured** (seen in a run: a command, a test, the app or the database) or **inferred** (read from the code); a finding with no label is inferred. Before the offer, reproduce each inferred behaviour finding by running the project's real code: a script or failing test for logic, Playwright for anything visual. A copy of the code or a hand-built DOM does not count. Use the flags and settings live for the user, and state them. Mark each finding reproduced, not reproduced (also when the user cannot reach the code), or not tried with the reason. A finding about naming, structure or duplication needs only the code cited.

End with one line per reviewer naming its worst finding, then the offer, which covers only measured findings, reproduced findings, and naming, structure or duplication findings with the code cited: "Apply the fixes?" Apply them directly when the user agrees.
