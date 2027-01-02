## Motivations
Given the dichotomy of easily accessible knowledge and constant LLM hallucinations presenting misinformation as fact, how do we improve our productivity and learning, efficiently and responsibly?

This set of skills attempt to solve this issue. 

> This is by no means perfect nor absolutely correct. Please create an issue or pull request if there's any errors/improvements to be made. I'll gladly appreciate it. Thank you!

### Personal Habits
**1. In every single prompt, always attach your personal inference**
You should never offload critical thinking to LLMs. For every prompt, always attach what you think the answer might be alongside your query
 
This brings about 2 major benefits: 
- Attaching your personal inference, right or wrong, ensures you've actually thought about the question
- It gives the LLM more context on where your knowledge stands.

**2. Always use `oracle` and `compass` to ground LLM responses**
One of the best ways to ground LLM responses is to cite credible sources: technical blogs, articles, research papers, etc. 

Always open the cited links to confirm they are indeed relevant. If you don't understand or keep losing focus, you probably lack some foundational knowledge. Use another LLM to **ELI5** or **show worked examples**.

## Install

Skills come in two groups. **Grimoire** is the default; **Personal** is fully optional. `storm` is [work in progress](#work-in-progress) and cannot be installed.

Install one way only, or every skill shows up twice.

**As a plugin.** Skills are namespaced, for example `/grimoire:keystone`. You can also ask for any of them in plain words, such as "use crucible". In Claude Code the plugin also brings the `researcher`, `executor` and `Explore` agents.

```sh
# Claude Code
claude plugin marketplace add healthier-vitamins/agentic-grimoire
claude plugin install grimoire@agentic-grimoire

# Codex
codex plugin marketplace add healthier-vitamins/agentic-grimoire
codex plugin add grimoire@agentic-grimoire
```

For the personal skills, install `personal@agentic-grimoire` the same way. For the web search stack, see [Scout](#scout-your-own-web-search), and [Tether](#tether-that-search-from-your-other-devices) to use it from your other devices.

**As loose skills.** This puts the grimoire skills in the central store and symlinks them into Claude Code and Codex:

```sh
npx skills add healthier-vitamins/agentic-grimoire --global -a claude-code codex \
  -s charrette chat-id codemap codetrail codewalk compass crucible dry-run ensure-poteto inspection keystone keystone-react oracle prune review-all scribe sketchbook skillsmith tally ticketsmith watermark
```

Optional: add the personal skills too:

```sh
npx skills add healthier-vitamins/agentic-grimoire --global -a claude-code codex -s familiar travel-field-guide workbook
```

_To pick skills one by one, drop the `-s` list. The picker groups them under Grimoire and Personal; space on a group heading toggles the whole group._

### Guidelines

The Claude Code plugin installs my guidelines by itself. When a session starts, it writes them between two marker lines in `~/.claude/CLAUDE.md`, and in `~/.codex/AGENTS.md` if you also use Codex, and leaves the rest of each file alone. They apply from that session on.

Updates arrive with the plugin. In Claude Code, run `/plugin`, open **Marketplaces**, select `agentic-grimoire` and turn on auto-update. Do this once per computer.

**Cloud sessions and Claude projects** do not see what is on your computer. Add the plugin to your claude.ai account once, and new cloud sessions and the threads of every project load it:

1. Open [claude.ai/customize/plugins](https://claude.ai/customize/plugins), choose **Add > Add marketplace** and enter `healthier-vitamins/agentic-grimoire`.
2. Select **grimoire** (and **personal** if you want those skills), then **Add**.
3. Turn on **Sync automatically** for the marketplace.

To go without them, set `GRIMOIRE_GUIDELINES` to `off` under `env` in `~/.claude/settings.json`, then run the matching Remove prompt below.

With loose skills, or Codex on its own, paste the prompt for your agent instead. Run it again to update.

They cover validation, commits, model routing, the usage budget, Keystone, and six working principles, ending with **Close the Loop**: fetch reachable facts and follow every lead in the same turn, instead of handing the user errands. They also keep you posted: results reach the main chat, and a chat's title shows a long job while it runs.

**Claude Code** (`~/.claude/CLAUDE.md`):

```text
Fetch https://raw.githubusercontent.com/healthier-vitamins/agentic-grimoire/main/guidelines/claude.md.
In ~/.claude/CLAUDE.md, replace the text between the lines
<!-- AGENTIC-GRIMOIRE: MANAGED FILE --> and <!-- END AGENTIC-GRIMOIRE: MANAGED FILE -->
with the fetched text. If the markers are absent, append both markers with the fetched text
between them. Do not change anything outside the markers.
Then fetch researcher.md, executor.md and Explore.md from
https://raw.githubusercontent.com/healthier-vitamins/agentic-grimoire/main/agents/
and write each to ~/.claude/agents/ under the same name, replacing any existing copy.
In ~/.claude/settings.json, set env.CLAUDE_CODE_SUBAGENT_MODEL to "opus" and keep every
other key unchanged.
```

<details>
<summary>Remove from Claude Code</summary>

```text
In ~/.claude/CLAUDE.md, delete the lines
<!-- AGENTIC-GRIMOIRE: MANAGED FILE --> and <!-- END AGENTIC-GRIMOIRE: MANAGED FILE -->
and everything between them. Do not change anything outside the markers.
Delete ~/.claude/agents/researcher.md, executor.md and Explore.md, and remove
env.CLAUDE_CODE_SUBAGENT_MODEL from ~/.claude/settings.json.
```

</details>

**Codex** (`~/.codex/AGENTS.md`):

```text
Fetch https://raw.githubusercontent.com/healthier-vitamins/agentic-grimoire/main/guidelines/codex.md.
In ~/.codex/AGENTS.md, replace the text between the lines
<!-- AGENTIC-GRIMOIRE: MANAGED FILE --> and <!-- END AGENTIC-GRIMOIRE: MANAGED FILE -->
with the fetched text. If the markers are absent, append both markers with the fetched text
between them. Do not change anything outside the markers.
Then fetch researcher.toml, executor.toml, executor-deep.toml, explorer.toml and explorer-deep.toml from
https://raw.githubusercontent.com/healthier-vitamins/agentic-grimoire/main/agents/codex/
and write each to ~/.codex/agents/ under the same name, replacing any existing copy.
In ~/.codex/config.toml, set default_subagent_model = "gpt-6.1-sol" under [agents] and keep
every other key unchanged.
```

<details>
<summary>Remove from Codex</summary>

```text
In ~/.codex/AGENTS.md, delete the lines
<!-- AGENTIC-GRIMOIRE: MANAGED FILE --> and <!-- END AGENTIC-GRIMOIRE: MANAGED FILE -->
and everything between them. Do not change anything outside the markers.
Delete ~/.codex/agents/researcher.toml, executor.toml, executor-deep.toml, explorer.toml and explorer-deep.toml, and remove
default_subagent_model from [agents] in ~/.codex/config.toml.
```

</details>

>The CLAUDE.md and AGENTS.md guidelines delegate work to subagents. There **will** be an increased in tokens consumption rate. Worth it for cleaner context on big tasks, skip it if you want a lean setup.

**Editing the guidelines.** `guidelines/codex.md` mirrors `guidelines/claude.md`. Turn on the pre-commit hook once per clone with `git config core.hooksPath .githooks`. When you commit a change to `claude.md` without `codex.md`, the hook asks Codex to port it and stops the commit so you can review `git diff guidelines/codex.md`. For a Claude-only change, commit with `SKIP_CODEX_PORT=1`. Test the hook with `.githooks/pre-commit.test.sh`.

### Optional: run Codex from Claude Code

Claude Code's Bash sandbox blocks Codex's network. `codex exec` and `codex plugin` then fail with `Connection failed`, `Reconnecting... 5/5` and `workspace routing discovery failed`, and allowing hosts does not help. Exclude `codex` from the sandbox so Codex runs under its own sandbox instead.

This lets every `codex` command run outside Claude Code's sandbox. Skip it if you want that sandbox around everything. A command must start with `codex` to match, so `cd dir && codex ...` and `codex ... | tail` stay sandboxed. Use `codex -C dir ...`. It applies straight away, with no restart.

```text
In ~/.claude/settings.json, add "codex *" to sandbox.excludedCommands. Create the array if it is
missing, and keep every other entry and key unchanged.
```

<details>
<summary>Remove</summary>

```text
In ~/.claude/settings.json, delete "codex *" from sandbox.excludedCommands.
```

</details>

## Engineering skills

| Skill | What it does |
|---|---|
| oracle | Goes one level deeper on a topic. Surfaces the unknown-unknowns beneath your prompt. **Use when you want to gain deeper knowledge.** |
| compass | **Goes wide instead of deep.** Lays out the alternatives to a chosen solution and recommends one. Use when you want options. |
| codemap | Maps a whole codebase (Python, JavaScript or TypeScript) on one page: areas, then sections, each with its job, entry points, key files and size, plus a statechart wherever the code keeps real state. A script computes the files, line counts and links between sections, and checks every hand-written `file:line`. Each section has a button that copies a ready `/codewalk` prompt, so you record only the sections you choose. |
| codewalk | Records a real run of one section (Python, JavaScript or TypeScript) and publishes it as a puzzle page: each run is one scroll, a jigsaw flowchart fills in beside it, earlier key lines stay above the code with what they gave, and every underlined name opens the value it held. "Step through this" opens a time-travel debugger in the story's place, beside the puzzle, which steps into, over, out, back or to the next stop. Works on a `codemap` section, existing code, a diff, or a prototype staged before it is applied. |
| codetrail | Opens a recorded `codewalk` section as a guided VS Code trail in the browser, served to your phone over Tailscale: the same chapters as CodeTour steps, each note holding the recorded values, plus a debug configuration per run. Reply "ok" and it shuts the editor and the share down. Needs `code`, `tailscale` and `uv`. |
| charrette | A business analyst for your app. Walks through it, finds the gaps (jobs people finish elsewhere, data no screen shows, things nobody is told), and brainstorms features, so you can start with no idea at all. The first reply holds the gaps with their evidence, 8 to 12 ideas, and a shortlist of three to pick from. Questions come after the pick, then it scopes the feature into a brief. Name `sketchbook` with it to get a clickable draft of each shortlisted idea. Name `ensure-poteto` with it to try throwaway prototypes, then have your pick built. |
| sketchbook | Researches how real products solve a UI/UX problem, then drafts the best answer for any scenario (a trip template, a wedding admin board, a CRM, one diagram inside an app). Designs something new from an idea, or improves a screen you already have, starting from the real screen. Starts from a `charrette` shortlist when you have no feature in mind, with one draft per idea. Agrees the user's flow and what the design should achieve before drawing, shows how the screen reacts to each tap and keystroke, and can mix the parts you like from several drafts. Keeps the product screens it studies, with source links and what makes each work, in one library at `~/.sketchbook` that every project shares, so later runs research only what is missing. Hands back clickable drafts that differ in arrangement, on one comparison page. Routes a pile of planning material (a chat export, sheets, notes) to interactive plan boards (overview, Gantt timeline, decision log, kanban, moodboard) where every picture and chart traces to the sources, and marketing sites to `design-taste-frontend`. Checks every draft in a real browser against its reference, the data, UX rules, contrast and tap targets, and compares the built screen with the draft you picked. |
| skillsmith | Create a new skill or audit an existing one, attempted Matt Pocock philosophies. |
| keystone | Clean code pedagogy. GoF patterns, functions over inline code, OOP. To be applied for all types of code. |
| keystone-react | Same idea as `keystone`, but for React only. Decomposed components, context over prop-drilling, co-located CSS. |
| review-all | Runs Matt Pocock's `code-review`, `ponytail-review`, `security-review` when the diff crosses a trust boundary, a conventions audit (race conditions, idempotency, retry jitter, etc) and a business-rules check against your request, plan, specs, tickets and policies, on one diff (uncommitted work and new files included), in one command. Reports only; offers `receiving-code-review` for the fixes. |
| ticketsmith | Draft a Jira ticket template from a description or the codebase: a short explanation of the work, an item table, and one sub-task per item. Interviews you in rounds with Matt Pocock's `grilling`, writes in `scribe` style (prompts to install either if missing). |
| tally | Counts every item in one scope, across all your chats, into one table: Done, In progress, Planned, To do, Dropped, each with its evidence. Saves it to `.tally/<scope>.md` (git-ignored) so the next chat updates the same rows. **Use to see where the work stands.** |
| dry-run | Explains what is about to be built, in plain words with a worked example, and waits for your go-ahead. Stops early when a dry run is the wrong tool. Ends by listing anything that changed since the briefing. |
| inspection | Proves finished work against the real app and database. One exhibit per claim (screenshots, and database rows with the query, readable references and an Expected column), and one per business-rule case (source, inputs, expected and observed results), then every bug, error, failing test and unexpected row the run found, each with its cause and a prompt for a new chat. Publishes one report as an artifact, and prints it to PDF. |
| watermark | Turn uncommitted work into clean atomic conventional commits for user to review code easily. Never pushes. |
| scribe | Write for one reader, in plain linked sentences. Mechanism over concept, length borrowed from the document, and a cleanup pass against AI tells. |
| crucible | Solves a problem you don't know how to solve. Checks that `tether` works, then sizes the problem: one that needs a round or two starts straight away, a larger one agrees the plan with you first. Builds a first version, and has Claude evaluate it, with Codex as a second judge only when you ask, for one round or until you turn it off. While it falls short, each round searches the web for a better way, prototypes it and evaluates again, in `poteto-mode` every time. Each idea states its limits as numbers before it is tested, and a script refuses to keep one that crosses them. Every real improvement is kept at once, however small, and after each round the whole product is scored as you would get it, on new or already used test cases, which it names. Each round aims at the part that could help most if it were perfect. Two rounds without a gain make it test the assumption behind its ideas, and a part that kept nothing for three rounds stops until you answer. Runs until it works, you stop or pause it, or an ending you set: with a deadline or a usage target ("end at 5pm with 30% left") it aims to have a working first product at that moment, and says plainly when it is not good. Name another skill with it, such as `sketchbook`, and that skill does its step in every round. Asks questions as they come up, each with a recommended answer, and keeps working unless one truly blocks it. Shows you every architecture change, and goes ahead on its recommendation after 90 minutes without an answer. The chat stays the orchestrator and workers report back to it. Can also plan and run several Claude Code sessions for you, let them talk to each other, and bring the results back to one chat, or adopt chats you already have open without disturbing their work (desktop app only). After a compaction, a hook in the Claude Code plugin gives that chat its rules and run notes back, and every other chat gets nothing (a loose-skill install has no hook). A script refuses to start a round while an earlier one is incomplete. `crucible status` shows progress with sources, `crucible postmortem` reviews the run. Needs `pstack` and the `tether` connector. Claude Code only. |
| prune | Finds what a finished build left behind in your agent setup, a repo, a server or the current chat. Shows one table with evidence and a way to restore each item, waits for your approval by name, then removes only that and checks everything still works. **Use after you finish building.** |
| ensure-poteto | Loads `poteto-mode` from the installed `pstack` plugin when the chat does not hold it yet, and leaves it alone when it does. Loads any other skill you name beside it. Offers to install `pstack` if it is missing. Works in Claude Code and Codex. |
| chat-id | Print the current Codex or Claude Code chat's session ID. |

## Personal skills

Optional; not installed by the default command.

| Skill | What it does |
|---|---|
| familiar | Answers everyday questions (trips, bookings, purchases) like a personal assistant: reads your mail, calendar, drive and signed-in sites first, then the web through your own browser when you have one set up, checks each plan for what is missing or about to go wrong, and ends with up to two offers. Fills in forms and payments in the shared browser but leaves the final click to you. Stays on until "stop familiar". **Use for questions about your own life, not code.** |
| travel-field-guide | Builds a sourced, offline field guide for a trip: places near the stay ranked by walking and driving time, category filters, day-by-day plans and credited photos, as a private zip and a shareable one that drops booking links. **Use when planning a trip or an itinerary.** |
| workbook | Turns maths questions into one printable revision sheet: the questions first, then worked solutions with every step written out and a graph under each. Answers are checked and graphs drawn by code, so they are exact. **Use when revising for a test.** Can also choose the questions from the course materials, and add an explanation to a step you ask about. |

## Scout: your own web search

Optional plugin. Scout gives Claude Code and Codex a web search stack that runs on your machine:
Google and every page read in a real Chrome you can watch and sign in to (Neko), at a person's pace,
with SearXNG and Crawl4AI as the fallbacks, and a gate that paces every call, caches results and logs them. It installs on its
own, without the grimoire or personal skills.

**Pairs with Familiar.** `familiar` looks for scout's `web-facts` command. With scout installed,
Familiar searches with Google in Neko, reads pages locally, and shows a chart of what your search,
Claude's search and Codex's search each found. Without scout it uses the built-in web search. Scout
is also the browser where Familiar opens your signed-in sites.

### Install

You need Docker (Docker Engine on Linux; OrbStack or Docker Desktop on a Mac), Node.js 22+ and
Python 3.11+. Ollama is optional: it runs the local model that answers `web-facts` questions and
shrinks long pages. A computer that cannot run it uses Claude Haiku instead (see "Answer model").
`pdftotext` (poppler) is optional too: without it `web-facts` skips most PDFs.

```sh
# Claude Code
claude plugin marketplace add healthier-vitamins/agentic-grimoire
claude plugin install scout@agentic-grimoire

# Codex (optional, same marketplace)
codex plugin marketplace add healthier-vitamins/agentic-grimoire
codex plugin add scout@agentic-grimoire
```

Then, in Claude Code, run `/scout-setup`, or in a terminal:

```sh
# the newest installed version: an update leaves the old folders beside it
scout=$(ls -t ~/.claude/plugins/cache/agentic-grimoire/scout/*/bin/scout | head -1)
"$scout" setup --plan   # preview, changes nothing
"$scout" setup          # do it; safe to rerun
```

Setup detects the OS and chip (Linux or macOS, Intel or Apple) and installs to match. It stops at
any step only you can do, such as installing Docker, and prints the command for your machine.
Rerun it after that; finished steps are skipped. Afterwards `scout` is in `~/.local/bin`, and
`/scout-doctor` (or `scout doctor`) checks every piece. In Codex, run `/hooks` once and trust
scout's hooks.

### Configuration

Setup writes each file below only when it is missing, so your edits survive reruns and plugin
updates. Rerun `scout setup` after changing one: it recreates any container whose settings changed.

| File | What it sets |
|---|---|
| `~/.config/scout/config.toml` | `[compare] enabled`: run Claude's and Codex's own search next to yours (default on). `[neko] viewer_url`: where you watch Neko and sign in (default `http://localhost:8090`). `[answers] model`: see "Answer model" below. `[gate] own_sites`: sites you run yourself, which the gate never rests after an error (default none). |
| `~/.config/scout/stack.env` | Container settings: `SCOUT_TZ` (the time zone Chrome reports), `SCOUT_NEKO_BASE` (the Neko Google Chrome image), `SCOUT_NEKO_IP` and `SCOUT_NEKO_BIND_IP` (where Neko's video goes; see "Watching from another device" below). |
| `~/.config/scout/neko.env` | The Neko viewer's passwords, generated. Log in with any name and the admin password. |
| `~/.config/scout/searxng/settings.yml` | SearXNG's engines, with a secret key generated for this machine. The SearXNG container takes ownership of this file when it starts, so edit it with `sudo` on Linux. |
| `~/.config/crawl4ai/.llm.env` | Crawl4AI's API token, generated. Setup also stores it in Claude's and Codex's MCP settings, since Crawl4AI's MCP endpoint refuses calls without it. |
| `~/.config/web-gate/policy.toml` | How long the gate keeps a page, per site: searches 1 day, pages 3 days, docs and papers 30 days, prices and bookings never. The pace is fixed in `web_gate.py`. |
| `~/.config/web-gate/neko-sites.txt` | Sites that block automated readers, opened only in Neko. The gate adds a site when it sees a challenge, and lets it be tried again after 14 days. A line you write yourself stays. |
| `~/.config/scout/signin.local.toml` | Your own sign-in sites, such as a school or work portal. Never shipped; see [the sign-in README](plugins/scout/signin/README.md). |

**Ports** are fixed: SearXNG 8888, Crawl4AI 11235, Neko viewer 8090, Chrome DevTools 9222, Neko
video 59000 (UDP and TCP). All are on `127.0.0.1`, except that the video port moves to
`SCOUT_NEKO_BIND_IP` when you set it. The DevTools port has no password, like any Chrome
debugging port: any program running as any user on this computer can drive Neko's signed-in Chrome
through it. Use scout on a computer only you use.

**Watching from another device.** The viewer is a page on port 8090 and a video stream on port
59000, and both have to reach you.

1. In `stack.env`, set `SCOUT_NEKO_IP` and `SCOUT_NEKO_BIND_IP` to this computer's Tailscale or
   LAN address, then rerun `scout setup`. This moves the video only.
2. Make the page reachable. It stays on `127.0.0.1:8090`.
   - Tailscale: run `tailscale serve --bg --tcp 8090 tcp://127.0.0.1:8090` here, and set
     `[neko] viewer_url` in `config.toml` to `http://<the Tailscale address>:8090`.
   - LAN: from the other device, run `ssh -L 8090:127.0.0.1:8090 <you>@<this computer>` and open
     `http://localhost:8090` there.

Anyone who can open the page and has its password can use your signed-in browser. If Neko is down
after a reboot, the address may not have been up when Docker started: run `scout setup` again.

**Comparison.** `web-facts` runs your search and, when the `claude` or `codex` command is logged
in, their own searches at the same time, then prints which found what. Each query costs about
$0.01 of Claude usage (Haiku) and about 37k Codex tokens, so a repeat query within a day reuses the
saved result, marked "cached Nh ago" in the chart. Codex and Claude also read the pages only they
found, which costs about 40k Codex tokens a page; those reads are not cached. Pass `--live` for a fresh search,
`--no-compare` to skip them for one run, or `scout setup --no-compare` to turn them off.

**Answer model.** Setup asks which model answers `web-facts` questions and shrinks pages for
`condense-url`, or takes it as `scout setup --model NAME`. `scout doctor` shows which one answers.

| Model | For |
|---|---|
| `gemma4:12b` | The default: about an 8 GB download into Ollama, free, and nothing leaves your computer |
| `haiku` | A computer that cannot run it: Claude Haiku, no download, but it sends page text to Anthropic and uses your Claude allowance |
| `gemma4:e2b` | Staying local on a smaller computer: from a 4.6 GB download, probably less accurate |

Until you choose, Haiku fills in when Ollama does not have `gemma4:12b`. Once you choose a local
model, scout never switches to Haiku by itself: it stops and says what is wrong. Haiku also never
gets an item with `"native": false`, one that holds an email address or phone number, or a run with
`--no-native`.

**Sign-ins.** `scout setup signin` lists the sites in [`signin/catalog.toml`](plugins/scout/signin/catalog.toml)
(Google, Microsoft, GitHub, Reddit, Instagram, TikTok, Klook, Shopee, Lazada, Booking.com) plus
your own, then opens the login pages you pick in Neko. You sign in in the viewer; scout never
touches passwords or cookies, and Neko's Chrome blocks its password manager pages.

**Logs and cache.** Every web call is logged to `~/.claude/web-logs/` (Codex: `~/.codex/web-logs/`).
`web-weekly-review` summarises the week from both, the comparison included. Cached pages live in
`~/.cache/web-cache/`. More in [the scout README](plugins/scout/README.md).

## Tether: that search from your other devices

Optional plugin, Linux only. Tether is a small MCP server that lets your other devices and apps,
claude.ai among them, search the web through your own computer's Scout stack. One command,
`tether setup`, asks how you want to reach it (Tailscale only, or a public hostname behind a
Cloudflare Access sign-in, on one computer or two) and sets it up; `tether doctor` checks every
link. Install `tether@agentic-grimoire` and run `/tether-setup`. More in
[the tether README](plugins/tether/README.md).

## Work in progress

Not installable: these skills live in `skills/work-in-progress/` with their `SKILL.md` renamed to `SKILL.md.wip`, so the installer cannot find them. Rename it back to install one locally.

| Skill | What it does |
|---|---|
| storm[^storm] | Decide one thing with the least bias. Interview to one decision, pre-registered pick and falsifier, five lenses (two hunting against the pick), contradictions mapped, premortem, fresh Critic, confidence-gated verdict that seeds a `wayfinder` map. `--light` skips research for judgment calls. Uses Matt Pocock's `grilling` for intake. |

**Known bug:** `storm` is broken right now. It stays out of the install until it is fixed.

### STORM
STORM is extremely heavy, but it provides the most detailed output compared to `oracle` and `compass`. My personal approach is first tackle unknowns with `oracle` and `compass`. Once you feel relatively comfortable in diving deeper, proceed with `storm`. Its report ends in a **Wayfinder seed**: run Matt Pocock's `/wayfinder <report path>` to chart the remaining decisions, then `/to-spec` → `/to-tickets` → `/implement`. For a call that evidence cannot settle (ship now or hold, cut scope or keep it), `storm --light` convenes four voices and skips the research.

## When to reach for what

**Understanding something**
- Deeper on one thing: `oracle`
- Wider across options: `compass`
- Find what an app is missing and get feature ideas: `charrette`
- See those ideas as clickable drafts: `charrette` with `sketchbook`
- Try them, then have your pick built: `charrette` with `ensure-poteto`
- Get the overview of a new codebase first: `codemap`
- Dive into one section from the map: paste its copied prompt, `codewalk <section>: …`
- Learn any code/module by stepping through a real run: `codewalk <path>`
- Review a diff before you approve it: `codewalk HEAD`
- See a prototype run before it touches the project: `codewalk <idea>`
- Follow a recorded section in a real IDE, on your phone too: `codetrail <section>`

**Personal**
- Everyday questions answered from your own records: `familiar`
- Revision sheet with worked solutions and graphs: `workbook`
- Plan board from a chat export or spreadsheets: `sketchbook`

**Writing code**
- General: `keystone`
- React: `keystone-react`
- Run every review, conventions included, on one diff: `review-all`

**Tracking work**
- Where the scope stands: `tally`
- Approve the plan before development: `dry-run`
- Solve something you don't know how to solve: `crucible <problem>`
- Prove it works, with every defect listed: `inspection`
- Clean up after the build: `prune`

**Shipping**
- Commits: `watermark`
- Jira ticket: `ticketsmith`

**Authoring skills**
- Attempted Matt Pocock's philosophies on writing skills: `skillsmith`

**Plain language**
- Write or cut prose for one reader, in your own voice: `scribe`

## For non-development work

You do not need to write code to get value here. The knowledge skills work on any topic, not just code.

- `oracle` goes deep on one thing and teaches you what you didn't know to ask.
- `compass` lays out your options and picks one, great for decisions.
- `ticketsmith` turns a plain description into a proper Jira ticket, no coding needed.
- `scribe` writes or cuts any prose for one reader, no coding needed.

The rest of the skills are aimed at people writing or reviewing code.

## Recommended Skills

### Matt Pocock's Skills

A separate collection worth installing alongside these. Install the plugin with:

```sh
claude plugin install mattpocock-skills@claude-plugins-official   # Claude Code
codex plugin add mattpocock-skills@openai-curated-remote          # Codex
```

Plugin skills are namespaced, for example `/mattpocock-skills:grill-me`.

Brief suggested skills:

- `/grill-me` interviews you about a plan until every branch is resolved. Each round asks every question that is ready at once, with a recommended answer for each.
- `/handoff` compresses the current conversation into a handoff doc so another agent can pick up where you left off.
- `/teach` builds a personalized curriculum to teach you *anything*. Matt used it to learn to solve a Rubik's cube. Custom lessons, diagrams, and practice drills; not limited to code.
- `/wait-what` tells the agent its last message did not land, so it explains the point again a different way.

Sources: [mattpocock/skills](https://github.com/mattpocock/skills), [skills.sh listing](https://www.skills.sh/mattpocock/skills)

### Visual plans

Builder.io's skills for turning plans and diffs into rich, interactive visual artifacts. Scannable and commentable before any changes begin. Install with:

```sh
npx @agent-native/skills@latest add
```

_The interactive picker preselects `visual-plan` and `visual-recap`. The installer also asks where visual plans should live: hosted shareable links (recommended), local files only, or a self-hosted/custom Plan app._

Brief suggested skills:

- `/visual-plan` turns a text plan into an interactive visual plan with diagrams, file maps, annotated code, and open questions.
- `/visual-recap` turns a diff, branch, or commit into an interactive visual recap with annotated changes and file maps.

Source: [BuilderIO/skills](https://github.com/BuilderIO/skills)

[^storm]: The `storm` skill adapts the STORM method from Stanford OVAL. If you build on this work, please cite: Shao et al., *Assisting in Writing Wikipedia-like Articles From Scratch with Large Language Models*, NAACL 2024 (https://www.alphaxiv.org/overview/2402.14207); and Jiang et al., *Into the Unknown Unknowns: Engaged Human Learning through Participation in Language Model Agent Conversations*, EMNLP 2024 (https://www.alphaxiv.org/overview/2408.15232).
