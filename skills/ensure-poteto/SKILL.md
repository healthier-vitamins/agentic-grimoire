---
name: ensure-poteto
description: Load poteto-mode into this chat when its text is missing. Use when the user says "ensure poteto", alone or beside other skills, or asks for poteto-mode "if it is not already in context".
argument-hint: "[task to run in poteto-mode]"
---

# Ensure poteto

Poteto-mode loads only when the user types its command, so an agent can't invoke it as a skill. Load it by reading its installed file.

## 1. Check the context

Poteto-mode is **loaded** when you can see its own text in this conversation, from the `# Poteto mode` heading through its list of playbooks. A mention of its name, a compaction summary that says it was active, or a cut-off copy means it is missing.

- Loaded → say "Poteto-mode is already loaded." and go to step 4.
- Missing → step 2.

## 2. Find the installed copy

Use the command of the app you are running in. The other app may be missing from this computer, or hold a different version.

- **Claude Code**: the install path is the `installPath` this prints.

  ```sh
  claude plugin list --json | grep -A 8 '"id": "pstack@'
  ```

- **Codex**: this prints `marketplaceName`, `name` and `version`. The install path is `${CODEX_HOME:-$HOME/.codex}/plugins/cache/<marketplaceName>/<name>/<version>`. The `source.path` in the full output is the marketplace's copy, which can be newer than the installed one.

  ```sh
  codex plugin list --json | grep -A 5 '"pluginId": "pstack@'
  ```

Run this on every load: an update moves the path, and old versions can stay in the cache beside the new one.

- A path → step 3.
- No match → pstack is not installed. Tell the user, and ask whether to install it or go on without poteto-mode. Then wait for the answer. To install:

  ```sh
  # Claude Code
  claude plugin install pstack --marketplace cursor/plugins

  # Codex
  codex plugin marketplace add cursor/plugins
  codex plugin add pstack@cursor-plugins
  ```

  After the install, run step 2 again. Reading the file needs no restart.
- The command itself fails → show the error and ask the user to load poteto-mode themselves: `/pstack:poteto-mode` in Claude Code, or `poteto-mode` from the `/skills` list in Codex.

## 3. Load it

Read all of `<install path>/skills/poteto-mode/SKILL.md`. Its relative links start from that file's folder. Follow it from now on, as if the user had typed the command, including the files it tells you to read first. In Codex, skip its Claude Code adapter, and use Codex's own tool for each Cursor tool it names.

Say "Poteto-mode loaded from pstack <version>."

## 4. Carry on

When the request names other skills too, read each one's `SKILL.md` before you start, and follow it beside poteto-mode: an app may load only one of them by itself. Each named skill decides its own steps, and where the user picks between options. Poteto-mode decides how code is written and checked. Its rule against waiting for the user leaves those picks with the user.

Do the task that came with the request, in poteto-mode. With no task and no other skill named, stop here.
