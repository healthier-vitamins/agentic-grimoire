---
name: scout-doctor
description: Check every piece of scout's local web stack and say how to fix what is broken. Use when web search or page reading through SearXNG, Crawl4AI or Neko fails, or the user asks whether scout works.
---

Run `scout doctor` (inside Claude Code it is on PATH; elsewhere `"${CLAUDE_PLUGIN_ROOT}/bin/scout" doctor`).
It opens a real connection to Neko too, not only a ping. It exits 0 when every required piece works, and 1 when one fails or Python 3.11+ is missing.

- For each `FAIL` line, do its `fix:` when the fix is `scout setup` (run it) or a container
  restart; hand the user any fix that installs software or changes their system settings.
- A `warn` line is optional (search engines, Codex extras, the answer model). Mention it once; do
  not fix it unless the user asks.
- After fixing, run `scout doctor` again and report the final lines, with the Neko viewer address.
