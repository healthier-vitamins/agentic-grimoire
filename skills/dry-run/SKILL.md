---
name: dry-run
description: Understand what is about to be built, in plain words with a worked example, before the work starts. Use when the user asks for a dry run of work about to be built, not for a command's own --dry-run flag.
argument-hint: "[request, or a scope with a tally]"
---

Goal: the user can explain this work to their boss before it starts, and nothing in the finished work is news to them. Write for a junior developer who reads this message and not the code.

The plan belongs to the workflow in use, such as `/poteto-mode`. It researches, prototypes and designs at full strength. The dry run is the **briefing** on what it came up with.

## The briefing

Shown in chat, in plain words, two minutes to read, in this order:

1. **What you get**: before and after, as the person using it sees it.
2. **How it works**: one worked example with named people and real values, followed from start to finish. Explain each technical term in the sentence that first uses it. When the result is something to look at, link the drafts and say which one you prefer.
3. **Choices I made**: each choice the boss could ask about, with the alternative and the reason. Label it **Extra** when the user did not ask for it, and **Different** when something they asked for will be done another way or left out.
4. **What it touches**: a file tree marked `+` new, `~` changed, `>` moved, `-` deleted, with a few words each and the reason for every new file. Below it, everything outside the files: existing data, settings, dependencies, branches, commits, PRs, tickets, messages.
5. **Your call**: the questions only the user can answer, each with your recommendation. End by asking for the go-ahead.

## Steps

1. **Check the fit.** Judge it from the request alone, before any planning. A dry run fits work that will change something: code, data, settings, infrastructure, branches. When the request matches a row below, the whole reply is: `Stopped: /dry-run doesn't fit this, because <reason>. Use <instead>. To brief it anyway, say "dry run anyway".` End the turn there. Done when: the run is stopped, or no row matches.

   | The request | Use instead |
   |---|---|
   | Only asks a question, so nothing would change | Ask it without `/dry-run` |
   | One small edit the user has already spelled out | Ask for the edit directly |
   | A page or visual whose main aim is to impress | `/poteto-mode` alone, then ask what it added or changed |
   | Says to run without stopping | `/poteto-mode` alone, or drop the "don't stop" |
   | Work that is already built | `/inspection` |
   | Where a piece of work stands | `/tally` |

2. **Plan.** Run the workflow's whole planning phase now, with drafts and measurements in a scratch folder and project files unchanged. For a scope with a tally, cover every row that is not Done. Done when: the design is chosen and every path in the tree is one you opened or marked `+`.
3. **Brief and stop.** This is the one gate the user has set, and it holds over any rule to proceed without confirmation. Answer questions by extending the worked example, and change the plan when an answer changes it. Done when: the user says go. Then set the tally's approved rows to Planned.
4. **Build freely.** The design can keep improving after the briefing. When it departs from the briefing, post one line, `Changed from the briefing: <what> because <why>`, and carry on. Wait for the user only when the change drops or replaces something they asked for, alters existing data, is hard to undo, or will be seen by other people, and the briefing did not name it. Give every subagent the briefing, and have it report its departures to you.
5. **Debrief.** Compare the real diff, branches and commits with the briefing. Open the final reply with **Since the briefing**: every difference and its reason, or "nothing changed". Done when: every changed file and behaviour is in the briefing or in that list.
