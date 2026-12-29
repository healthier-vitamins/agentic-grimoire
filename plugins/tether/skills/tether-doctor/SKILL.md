---
name: tether-doctor
description: Check every link of tether's chain and say how to fix what is broken. Use when a tether search fails, the tether MCP server will not connect, or the user asks whether tether works.
---

Run `tether doctor` (inside Claude Code it is on PATH; elsewhere
`"${CLAUDE_PLUGIN_ROOT}/bin/tether" doctor`). It exits 0 when every link works. It runs no
search; `scout doctor` checks searching.

- For each `FAIL` line, do its `you:` step when it is a restart of a tether service, or
  `tether setup` in `tailscale` mode (use the tether-setup skill). In the other modes the user
  runs `tether setup` in their own terminal, since it asks for or prints secrets there. Hand
  the user any step that installs software or changes their system, Tailscale or Cloudflare
  settings.
- A `scout` failure is scout's to fix: run `scout doctor`.
- In a two-computer setup, run it on both the home computer and the server.
- After fixing, run `tether doctor` again and report the final lines.
