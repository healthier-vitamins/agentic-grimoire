---
name: prune
description: Find what a finished build left behind, show it with evidence, and remove only what you approve. Use only when the user names the prune skill, not a command such as git fetch --prune.
argument-hint: "[setup | repo <path> | server <host>]  (default: what this chat built)"
---

# Prune

Cut dead wood, keep the tree. "Nothing to prune" is a good result.

## 1. Set the scope and the keep list

Take one scope per run:

- **setup**: the agent's own configuration on this machine (skills, plugins, rules, hooks, MCP servers).
- **repo**: one codebase, with its branches and worktrees.
- **server**: one host and what is deployed on it.
- **this chat** (default): what this chat built or changed, wherever it lives.

Build the keep list from whatever records an item as wanted: a README, a manifest, server notes, the user's rules. Volumes, databases, secrets, uncommitted work and anything a running program uses are always on it.

**Done when:** the scope is one line and the keep list names its sources.

## 2. Take inventory, changing nothing

Run the audits that already exist, then add what they miss. When only the user can start a command, ask them to type it and carry on with the rest.

- **setup**: in Claude Code, `/skill-doctor` (cost and use), `/doctor` (unused and duplicate parts) and `/doctor prompt-audit` (stale or conflicting instructions). Add old backups, dead links, and loose copies of files a plugin already ships.
- **repo**: `/ponytail-audit` if installed. Add names left over from a rename, and the agent leftovers below.
- **server**: compare what runs with what the server notes list. Add build cache, unused images, old schedules, and leftovers of removed apps.
- **this chat**: compare the changes with the request. List every change nobody asked for, deletions included.

In every scope, look for **agent leftovers**: files, branches and worktrees that a coding agent made while working and never removed. They can run to thousands of files. Look in:

- the system temp folder and the agent's own scratch folders: session folders, test-browser profiles, screenshots, downloaded archives;
- each repo: untracked and ignored files, agent-named branches, and every entry in `git worktree list`;
- the home folder and folders beside the repos: dated backups, one-off scripts, handover notes.

Count them by folder, name pattern and age, and list the groups instead of every file. The agent's transcripts show which files it wrote. Then check what a delete would lose:

- **Temp folder**: skip it if a running program or an open session uses it. An idle session holds no file open, so match folders to sessions too.
- **Worktree**: run `git status --ignored` inside it. A merged branch can still have uncommitted code in its worktree.
- **Branch**: list the commits the default branch lacks. After a squash or a rewritten history, compare the content too.
- **Untracked file**: open it. It may be the only copy of real work.

Then measure **RAM and CPU**, on this machine or on the server in scope:

- Read total and free memory, swap in use, and CPU load against the number of cores. Take two CPU readings a few seconds apart, since one can catch a spike.
- Add up each agent session with everything it started: helper servers (MCP), test browsers, dev servers and background commands. Show its memory, CPU, age, and whether it is idle or busy. Use a count that splits shared memory (PSS on Linux) where there is one.
- Look for programs that outlived the session that started them.

Surface any program or session that uses over 1 GB or 10% of memory (whichever is smaller), or half a core or more across both readings, even when nothing else about it needs pruning. Surface every idle session open for more than a day. List agent sessions first. These go in the table under **Ask**, with what stopping each one would lose. Never stop one without approval by name.

Record five facts per candidate: size or context cost, last use, what refers to it, what only it does, and how to restore it. Add up use across an item's old and new names.

**Done when:** every candidate has all five facts, each found or marked "unknown".

## 3. Sort

- **Keep**: used, unique, a guard, or a leftover its own tool already clears. A guard that never fires may be working.
- **Trim**: overlaps another item but has a part of its own. Cut only the overlap.
- **Switch off**: lack of use is the only evidence against it.
- **Delete**: can be rebuilt, or a named item replaces all of it. A scratch file counts once its session is over and its result is saved elsewhere.
- **Ask**: owner or purpose unknown, or a change nobody asked for.

Three kinds of instruction need their own test:

- A skill that teaches a public tool may be out of date. Try its task without it.
- A skill that holds the user's own process stays, since no model can relearn it.
- A rule stays while someone can say who asked for it and why. Otherwise it goes under Ask.

**Done when:** every candidate is in one group with a one-line reason.

## 4. Show the table, then stop

Columns: item, group, evidence, what is lost, how to restore. Put permanent deletions in a table of their own. Wait until the user has approved items by name.

## 5. Remove what was approved

Work in small groups, reversible ones first. Look inside each item before deleting it. If it holds something the table did not mention, leave it and ask.

**Done when:** the items removed match the items approved exactly.

## 6. Prove it and record it

- **setup**: a new session loads without errors, and no file names a removed item.
- **repo**: `git worktree list` and `git branch` show only what was kept, the related tests pass, and a second reviewer compares the diff with the approved table. Prefer another provider's model (Codex from Claude Code, Claude from Codex).
- **server**: every service on the keep list passes its health check, and its containers and volumes are still there.
- **this chat**: the check above that matches where each item lived.

Update whatever recorded the removed items. Report what was removed, the space or context saved, how to restore each item, and what was left alone.

**Done when:** every check has run, and every removed item is in the report.
