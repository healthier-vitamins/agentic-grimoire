---
name: ensure-poteto
description: Load poteto-mode into this chat when its text is missing. Use when the user says "ensure poteto", or asks for poteto-mode "if it is not already in context".
argument-hint: "[task to run in poteto-mode]"
---

# Ensure poteto

Poteto-mode accepts only a typed `/pstack:poteto-mode`, so the Skill tool refuses it. Load it by reading its installed file.

## 1. Check the context

Poteto-mode is **loaded** when you can see its own text in this conversation, from the `# Poteto mode` heading through its list of playbooks. A mention of its name, a compaction summary that says it was active, or a cut-off copy means it is missing.

- Loaded → say "Poteto-mode is already loaded." and go to step 4.
- Missing → step 2.

## 2. Find the installed copy

```sh
claude plugin list --json | grep -A 8 '"id": "pstack@'
```

Use the `installPath` it prints. Run this on every load: a marketplace update moves the path, and old versions stay in the cache beside the new one.

- A path → step 3.
- No match → pstack is not installed. Tell the user, and ask whether to install it or go on without poteto-mode. Then wait for the answer. To install:

  ```sh
  claude plugin install pstack --marketplace cursor/plugins
  ```

  After the install, run step 2 again. Reading the file needs no restart.
- The command itself fails → show the error and ask the user to type `/pstack:poteto-mode`.

## 3. Load it

Read all of `<installPath>/skills/poteto-mode/SKILL.md`. Its relative links start from that file's folder. Follow it from now on, as if the user had typed the command, including the files it tells you to read first.

Say "Poteto-mode loaded from pstack <version>."

## 4. Carry on

Do the task that came with the request, in poteto-mode. With no task, stop here.
