---
name: scout-setup
description: Set up scout's local web search stack on this machine (Docker containers, MCP servers, commands, config), or sign in to sites in its Neko browser. Use when the user asks to set up, install, configure or update scout, or to sign in to a site for scout.
argument-hint: "[signin]"
---

Setup is a program, `scout setup`. Run it and relay what it prints; never do its steps by hand.
`scout` is on PATH inside Claude Code (the plugin's `bin/`); elsewhere run
`"${CLAUDE_PLUGIN_ROOT}/bin/scout"`.

1. **Preview.** Run `scout setup --plan` and show the user its `todo` lines. It changes nothing.
   If the `Answer model` line is a `todo`, ask the user which one they want and pass it in step 2 as
   `--model`: `gemma4:12b` (about 8 GB, free, stays on this computer), `haiku` (no download, but
   sends page text to Anthropic and uses their Claude allowance), or `gemma4:e2b` (from 4.6 GB,
   local, probably less accurate).
2. **Set up.** Run `scout setup` in the background (`run_in_background`) and read its output when
   it finishes: the first run downloads about 3.5 GB of container images and up to 8 GB for the
   local model, longer than a foreground call may last. It skips steps already done, so a rerun is safe.
   - A `you:` line is a step only the user can do (install Docker or Node, start OrbStack). Give
     them that line as written, wait until they say it is done, then rerun `scout setup`.
   - A `FAIL` line stops setup. Run `scout doctor`, fix what it names if the fix is in scout's
     own files, else hand the user the failing line.
   - To turn the Claude and Codex search comparison off or on, add `--no-compare` or `--compare`.
     Setup prints what the comparison costs; say that cost to the user in one line.
3. **Sign in** (the argument is `signin`, or the user asks). Run `scout setup signin` with
   no `--sites` (it only lists the sites then), show the list it prints, and ask which sites the user wants. Then
   run `scout setup signin --sites <names>`. It opens each login page in Neko; the user signs in
   in the viewer. Never type in a login form, read a password field, or open the browser's
   password manager. Point the user at the `signin/README.md` path setup prints if they want a
   site the list lacks.
4. **Finish.** Tell the user to restart Claude Code (and Codex, where Codex must trust scout's
   hooks once in `/hooks`), and that `/scout-doctor` checks everything later.
