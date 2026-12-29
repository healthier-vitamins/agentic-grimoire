---
name: tether-setup
description: Set up tether, so the user's own devices and apps can search the web through this computer. Use when the user asks to set up, install, configure or update tether, or to connect Claude or claude.ai to their own machine's search.
argument-hint: "[tailscale|cloudflare|split-home|split-server]"
---

Setup is a program, `tether setup`. Run it and relay what it prints; never do its steps by hand.
Always run the plugin's own copy, `"${CLAUDE_PLUGIN_ROOT}/bin/tether"`: a bare `tether` is the
copy installed by an earlier run, so it never upgrades. If that path does not exist (Codex does
not fill it in), use `bin/tether` in the plugin folder two levels above this file. Setup runs on
Linux with systemd only.

Without a terminal, pass every answer as a flag.

1. **Pick the mode** with the user, unless the argument or an earlier run already did. The hub
   is the front door: it checks it is the user, then asks for the search.
   - `tailscale`: searches and hub run on one computer, used only from the user's own tailnet
     devices. The simplest.
   - `cloudflare`: searches and hub run on one computer, at a public hostname, so claude.ai can
     use it too.
   - `split-home`, then `split-server`: searches run on the home computer and the hub on a
     server. Both are on Tailscale. Set up the home computer first.
2. **Collect the answers.** `--mode` always. `--hostname` and `--email` for `cloudflare` and
   `split-server`. `--server` (its Tailscale name or address) for `split-home`. Never
   `--pairing`: the line `split-home` prints is a secret.
3. **Preview.** Run `"${CLAUDE_PLUGIN_ROOT}/bin/tether" setup --plan` with those flags and show
   the user its `would` lines. It changes nothing.
4. **The user runs `cloudflare`, `split-home` and `split-server`** in their own terminal, because
   setup handles secrets there: it asks for the Cloudflare API token and the pairing line with
   hidden input, and `split-home` prints the pairing line. Give them the full command with the
   flags. Never ask them to paste the token or the line into the chat, and never read the token,
   `nexus.env` or `hub.env`. For `cloudflare` and `split-server` the token needs: Account:
   Cloudflare Tunnel Edit, Access: Apps and Policies Edit, Access: Organizations, Identity
   Providers, and Groups Read; Zone: DNS Edit, Zone Read.
5. **For `tailscale`, set up.** Run `"${CLAUDE_PLUGIN_ROOT}/bin/tether" setup` with the flags in
   the background (`run_in_background`): its test search can take a few minutes. It skips what
   is done, so a rerun is safe.
   - A `you:` line is a step only the user can do. Give it to them as written, wait until
     they say it is done, then rerun.
   - A `FAIL` line stops setup: do its `you:` step and rerun.
6. **Finish.** Give the user the `claude mcp add` line setup printed, and for a Cloudflare
   setup its claude.ai steps. The home computer of two prints no such line: set up the server
   next. Pass on any `todo` line. `tether doctor` checks everything later.
