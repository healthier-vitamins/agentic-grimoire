---
name: codetrail
description: Open a codewalk section as a guided VS Code trail, served to your phone over Tailscale, with the recorded values at every step. Use when the user asks for a codetrail.
argument-hint: "[codewalk section slug | stop]"
---

The user has a **codewalk** section and wants to follow it in a real IDE: the file tree,
Find All References, Go to Definition, and a debugger. The **trail** is codewalk's walkthrough
replayed as a CodeTour (Microsoft's VS Code extension for guided code tours): the same chapters
in the same order, one step per walkthrough step, each note holding codewalk's texts and the
values the recording saw. The user walks it at their own pace, scrolling and jumping freely.

Vocabulary: say **trail**, not tour, for what this skill builds; *tour* is only CodeTour's
file format. Say **section** and **workflow** as codewalk defines them.

Rejected framing: rebuilding codewalk's flow inside VS Code. The recording is the single
source of truth; the trail only presents it.

## Branch selector

- The argument is `stop`, or the user replies "ok" to the hand-over → **Stop**.
- Otherwise → **Open**.

## Open

### Step 1 — Find the section

The section is the argument, or the newest folder in `.codewalk/`. It needs
`walkthrough/<workflow>.json` and `recordings/<workflow>.json` for at least one workflow.
None → tell the user to run `/codewalk` first, and stop.

**Done when:** every workflow in the section has both files, or the run has stopped.

### Step 2 — Build

```sh
uv run <skill>/scripts/build_trail.py --root <project> --section <slug>
```

The script writes `.codewalk/<section>/trail/`:

- `tours/<workflow>.tour`: an intro step with the workflow's `title` and `summary`, then one
  step per walkthrough step, at the first line of its range, titled "chapter · step". The
  note holds `what`, `run` and `why`, then the step's recorded values (the variables, the
  return value and the call results the page shows), each cut to 300 characters.
- `trail.code-workspace`: the project folder, `codetour.customTourDirectory` pointing at
  `tours/`, the narrow-screen settings in [settings.md](references/settings.md) (the script
  reads the table there), the project's `.venv` as the Python interpreter when it exists, the
  extensions to install, and one debug configuration per workflow, started from the
  workflow's entry (its test or driver). A JavaScript or TypeScript test gets none, because
  its runner decides the command; the user starts it from the Testing view.

It then prints each step's file, line, and the code on that line, and fails when a line is
blank or outside the step's range.

**Done when:** the script exits 0, and every printed line is the code its step's `title`
names. When one is not, fix the walkthrough's range and build again.

### Step 3 — Serve

Start the editor on localhost with a fresh token, in its own process group, and record the
group id. Then share it on the tailnet over HTTPS:

```sh
uv run <skill>/scripts/serve.py --section-dir .codewalk/<section>/trail
```

The script writes `token` (mode 600), `server.pgid` and `server.json` (the local and tailnet
ports) into the trail folder, and starts `code serve-web --default-workspace
trail.code-workspace`. The downloaded VS Code server and the extensions live in
`~/.cache/codetrail/`, shared by every trail: the first start downloads the server, then
installs the workspace's recommended extensions (CodeTour, and Python's debugger) with the
server's own `code-server`. It then runs `tailscale serve --bg --https=<port>` and prints the
link. A port already in use → the next free one from 8443. A server of the same trail that
is still alive is reused, with its token.

**Done when:** the link answers 200, and `tailscale serve status` lists the port as tailnet only.

### Step 4 — Walk it once

Open the link in a browser you can drive. Trust the workspace (**Workspaces: Manage Workspace
Trust**, then **Trust**); Restricted Mode turns every extension off. Start each tour and step
through to its end.

**Done when:** every step opened its file at its line. Without a browser you can drive, say the
walk was skipped.

### Step 5 — Hand over

Tell the user, in chat:

- the link, and that it opens only on devices in their tailnet;
- to trust the workspace once on first open;
- to start with **CodeTour: Start Tour** from the command palette, or ▶ in the Explorer's
  CodeTour section;
- that the editor has a full terminal on this machine, so the link stays private;
- **Reply "ok" when you're done, and I'll shut it down.**

**Done when:** all five are in the reply.

## Stop

Kill the recorded process group, then turn the share off:

```sh
uv run <skill>/scripts/serve.py --section-dir .codewalk/<section>/trail --stop
```

The script signals the process group in `server.pgid` (TERM, then KILL), never a process
found by name; a name pattern also matches the shell running the stop. It then runs
`tailscale serve --https=<port> off`, prints one `ok` or `FAIL` line for each check below,
exits non-zero on a `FAIL`, and deletes `token` and the server files when all pass.

**Done when:** the port refuses connections, `tailscale serve status` no longer lists it, and
no process of the group is left. Report all three.
