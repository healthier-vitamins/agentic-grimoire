# Research real products

The library at `~/.sketchbook` is shared by every project on this machine. Look there first, and fetch only what it lacks.

## 1. Look in the library

```bash
python3 -I <skill>/scripts/library.py find <words for the question, the job and the data>
```

Search twice: once in the brief's words, once in general ones ("who is invited" → "status of each person"). View the pictures of the best matches, and read any note it lists. A note names the sources already rejected, so skip those.

The library **covers** a question when 3 or more references of strength 4 or 5 answer it, in at least 2 shapes. List the questions it leaves open.

## 2. Fill the gap from the web

Research every open question. When none is open, still find 2 new references for the main one: drafting from the same few pictures every time makes every project look alike.

- **Tool**: the `tether` web search, which runs on the user's home machine. Find it by searching the tools for `tether`, then send one real query.
  - Links come back: use it for the whole run. Its reply names any engine that is down. Links from one engine are enough, and the hand-off says which were down.
  - The tool is missing, the reply says offline, or it holds no links: tell the user in your next message that tether is down and why, then carry on with the session's default web search without waiting. Do not retry it, since a dead call can hang for minutes.
- **Places**: [`sites.md`](sites.md) lists live demos and galleries, and which ones are open.
- **Agents**: with more than one open question, send one research agent per 2 or 3 questions, 3 agents at most, each with this file's path. An agent that finds tether down reports it to you.
- **Search terms** describe the job in general words. Names of the user's product, organisation, people and records stay on this machine.
- **What to look for**: the product's own UI on its product pages, docs, changelog, design blog or live demo, and published graphics. Look outside the brief's industry too. Include one case study on why a redesign worked, and one source that argues against your leading idea. When a source has a live demo or a video, note how the screen reacts as someone types or taps.
- **Sign-ins, paywalls, CAPTCHAs and cookie walls** end that source. Log it as rejected and use another.

## 3. Save what you keep

Write the entries to a JSON list and save them in one call. `library.py` prints the entry format when run with no arguments.

```bash
uv run --with playwright python -I <skill>/scripts/library.py add <list.json>
```

Then view every new picture. Delete the `.json` and `.png` of any that came out blank, blocked or too small to study, and shoot it again with a better `shot`.

- `shape` names the arrangement and its one strong device: "tree with one dark path, share written in the line".
- `answers` is the question it answers, in words any project would use.
- `why` names what the eye sees: size contrast, one colour, alignment, words on the mark. "Clean and modern" says nothing.
- `strength` 1 marks a counter example worth keeping.

Write the findings to `~/.sketchbook/notes/<date>-<topic>.md`: what the strong ones do, what fails, the gaps, then `## Sources` with one line per page opened, rejected ones included: `- <URL> | read or seen | tether, default search or direct | accepted or rejected | <why>`.

References and notes hold nothing about the user's project, since other projects read them. How a device applies to this brief goes in the draft's own notes.
