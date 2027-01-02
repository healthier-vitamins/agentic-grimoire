# Scout

A local web search stack for Claude Code and Codex. Install and configuration are in the main
README's [Scout section](../../README.md#scout-your-own-web-search); this file covers how scout
works and how to change it.

## What runs where

| Piece | What it does | Where |
|---|---|---|
| Neko | Google Chrome in a container, which agents drive over DevTools and you watch or take over in the viewer | `stack/compose.yaml`, `stack/neko/` |
| SearXNG | Metasearch, the fallback when Google in Neko is down or shows a challenge | `stack/compose.yaml`, `stack/searxng-settings.yml` |
| Crawl4AI | Reads a page into clean Markdown, for a page Neko cannot open | `stack/compose.yaml` |
| The gate | A hook before and after every web call: paces calls, serves fresh copies from the cache, rests a site that showed a challenge, logs the call | `gate/web_gate.py`, wired by `hooks/hooks.json` (Claude) and `hooks/codex-hooks.json` (Codex) |
| The rule | Tells the agent the search and reading order, query habits and Neko safety rules; linked into `~/.claude/rules/` by `scout setup` for Claude and its subagents, and pointed to by a SessionStart hook in Codex | `rules/web-access.md`, `gate/session_start.py` |
| Research strategy | How expert searchers plan, run and end a search, then how they work in each topic; read when the rule calls for it | `rules/research-by-topic.md` |
| `neko-mcp` | The `neko-browser` MCP server that `scout setup` registers three times: a pinned patchright-mcp, with a fix that keeps one dead extension process in Chrome from crashing every new connection, and clicks, typing and scrolling slowed to a person's speed | `bin/neko-mcp`, `neko/skip-targets-without-profile.cjs`, `neko/act-at-human-pace.cjs`, `neko/human-pace.cjs` |
| `web-facts` | Runs many searches and page reads in one command, answers with the answer model, and prints the comparison chart. Pages that more than one search found are read first, a few sites at once and one page at a time per site. Three pipelines read at once: Neko reads what your own search found, in a private window without your accounts, scrolled to the end at a person's pace with "show more" sections opened (Crawl4AI stands in when it cannot), and Codex and Claude each read the best page that only they found. The answer comes from the pages it read, never from search previews, and names the gaps they leave | `tools/web_facts.py`, `neko/read-page.mjs` |
| `condense-url` | Shrinks a long page with the answer model | `tools/condense_url.py` |
| The answer model | `gemma4:12b` in Ollama, or Claude Haiku through your own `claude` login on a computer that cannot run it. `scout setup --model` chooses, `scout doctor` shows which one answers | `tools/answer_model.py` |
| `web-log-note`, `analyze-web-logs`, `web-weekly-review` | An agent's notes on its reasons, a post-mortem of one run or one chat, and the weekly review | `tools/`, with `tools/run_log.py` writing each `web-facts` run's trail |
| `scout` | Setup, sign-in and doctor | `tools/scout.py` |

The commands in `bin/` are on PATH inside Claude Code. `scout setup` also puts them in
`~/.local/bin`, as small scripts that run the plugin copy the newest session used
(`~/.local/share/scout/current`), so they follow plugin updates.

All Python runs on 3.11 or newer through `gate/run`, which uses the Python `scout setup`
recorded in `~/.config/scout/python`. macOS ships 3.9 as `python3`, which is why the hooks never
call `python3` directly. Without 3.11, a hook lets the call through ungated, and a command such as
`scout setup` stops with the install line for your machine.

## On a Mac

- **Docker.** OrbStack or Docker Desktop. Nothing uses host networking, which Docker on a Mac
  needs, and every port is published on `127.0.0.1` unless you move Neko's video port.
- **Neko.** The Google Chrome image has an Apple-chip build, so Neko builds natively. Docker on a
  Mac passes no GPU through, so Chrome renders in software.
- **Chrome's DevTools port** listens only inside the container, so `socat` in the Neko image
  forwards it to the published port (`stack/neko/Dockerfile`). The port has no password: any
  program on your computer can drive Neko's Chrome, with the accounts signed in there. Other
  devices cannot reach it, but a container on Docker Desktop can reach ports on the Mac itself.
- **Ollama** runs on the Mac itself (`brew install ollama`), not in Docker, so it uses the GPU.
- **Notifications** about a challenge waiting in Neko use `osascript` on a Mac and `notify-send`
  on Linux.

## Search pace

Every search goes through the gate one at a time: 4 of them 20 to 45 s apart, then one every 2
minutes, shared by all sessions. Google showed a captcha after about 32 searches in 15 minutes, and
this allows about 11. A list of 10 items with 2 queries each therefore needs about 35 minutes of
searching. Claude's and Codex's searches run on their own servers and are not slowed. The numbers
are the `SEARCH_` lines in `gate/web_gate.py`.

## Cache and logs

- Pages and searches are cached by the gate in `~/.cache/web-cache/`, for the lifetimes in
  `~/.config/web-gate/policy.toml`. Prices and bookings are never cached. A result larger than
  30,000 characters is cut, and its full text goes to `~/.cache/web-gate/spill/`.
- Claude's and Codex's own search results are cached for a day in `~/.cache/web-cache/native/`,
  because each one costs your usage. The weekly review leaves cached runs out, since a reused
  result says nothing new about that search.
- `web-facts` logs, under `degraded`, each search that failed and any run where SearXNG stood in
  for Google, and sends one notification when that happens to the same search three runs in a row.
  Claude's or Codex's search is paused for an hour when it hits its usage limit.
- Every call is logged to `~/.claude/web-logs/web-YYYY-MM.jsonl` (Codex sessions:
  `~/.codex/web-logs/`). The files stay on this machine, outside any repository. They hold your
  search text and the addresses opened. `web-weekly-review` has Claude read them; nothing else
  sends them anywhere.
- A `web-facts` run also logs its steps with the questions and queries in plain text, and each
  address cut to what names the page: scheme, host, path and a short page id such as `?id=42`. Any
  other parameter shows only as a fingerprint (`~9f3c`), since it may hold a token. It leaves out the text of an item with `"native": false`, or
  one that looks like it holds an email address or a phone number. The gate's own lines still keep
  the full address of each call, so a Google search's text is in them.

## Post-mortem

```sh
analyze-web-logs --runs                # the latest web-facts runs, with their ids
analyze-web-logs --run last            # one run from start to end, or --run ID
analyze-web-logs --session ID          # everything one chat did on the web, its runs and notes included
```

A run shows each search with the reason it was chosen, its wait, its tries and its hits; which
pages were merged; the tool that read each page and what failed before it; captchas and the gate's
refusals; and why each pipeline and the run stopped. A run that was killed outright says that no
end was logged. Times are UTC. Add `--days 90` to look back further than 30 days.

## Updates

SearXNG, Crawl4AI and the MCP servers are pinned to exact versions, so a bad upstream release
cannot reach you by itself. New versions, security fixes included, come only with a scout update.
SearXNG's engines break when search sites change, so if `scout doctor` reports failing engines,
update scout first. Only Neko's base image follows `:latest`, to keep its Chrome patched.

Once a day, the first web call checks for a new pin or a newer Neko base. If there is one, the
update runs in the background and the call goes on; a container may restart under a call in the
next few minutes. The log is `~/.cache/web-stack/update.log`.

MCP servers registered before the pins keep the version they were added with. To move one, run
`claude mcp remove --scope user <name>` (or `codex mcp remove <name>`), then `scout setup`.

## Moving from a hand-wired gate

If `~/.claude/settings.json` already runs a `web_gate.py` of its own, scout's hooks would run a
second copy, and every call would be paced and logged twice. `scout doctor` reports this. Remove
those hook entries from `settings.json` (and the gate entries from `~/.codex/hooks.json`) once
scout is installed; keep a backup of both files.

If you also run SearXNG, Crawl4AI and Neko from a compose folder of your own, write
`~/.config/scout/stack.env` before the first `scout setup`, with `SCOUT_COMPOSE_DIR=<full path>`
and `SCOUT_NEKO_BASE=<the image your Neko is built from>`. Setup and the daily update then use that
folder and the image versions it names, so pin SearXNG and Crawl4AI there too. Your signed-in
Chrome profile stays where it is. Link your viewer password file to `~/.config/scout/neko.env`,
since scout's messages point there.

## Tests

From this folder:

```sh
uvx --python 3.12 pytest tests --doctest-modules gate/web_gate.py tools/scout.py tools/web_facts.py tools/analyze_web_logs.py
```

Five more drive the real Neko (about 40 s, a few pages on example.com, Wikipedia and quotes.toscrape.com):
`SCOUT_LIVE=1 uvx --python 3.12 pytest tests/test_run_code_gate.py tests/test_web_facts.py`.

## Uninstall

`claude plugin uninstall scout@agentic-grimoire` (and `codex plugin remove scout@agentic-grimoire`),
then:

```bash
docker compose --project-name scout down
for server in searxng crawl4ai neko-browser neko-browser-2 neko-browser-3; do
  claude mcp remove --scope user "$server"
  codex mcp remove "$server"
done
rm -f ~/.claude/rules/scout-web-access.md ~/.codex/agents/web-researcher.toml ~/.local/share/scout/current
rm -f ~/.local/bin/{scout,web-facts,condense-url,web-log-note,web-weekly-review,analyze-web-logs}
```

Two Docker volumes stay: `scout_searxng-cache`, and `scout_neko-profile`, which holds your site
logins in Neko. Removing that one signs you out everywhere in Neko, so it is your choice:
`docker volume rm scout_neko-profile`. Your config (`~/.config/scout`, `~/.config/crawl4ai`,
`~/.config/web-gate`), the logs and the cache stay until you delete them. On Linux,
`~/.config/scout/searxng` belongs to the SearXNG container's user, so deleting it takes `sudo`.
