# Brief template

The first block holds the fields `sketchbook` step 1 needs, and the Flow section gives it the places to draw. So `/sketchbook <brief>` starts without asking questions. Mark every fact with its source or as *assumed*.

```markdown
# <name>: brief

## For sketchbook
- **Kind**: throwaway | app | site | panel
- **Starting point**: new | improve | add
- **Outcome**: <what should be better for the user once this exists>
- **Core job**: <verb on a noun, the action repeated most>
- **Questions**: <what users really ask or look up, most frequent first>
- **Data shape**: <noun (~count): dates/states/places/people/money/parent/picture>, ...
- **Who and how often**: <users, frequency, device>

## Why
- **Gap**: <who, the moment, what it costs them, evidence>
- **Beats today because**: <...>
- **Success signal**: <what you'd observe that shows it worked>
- **Appetite**: <hours | days | weeks>

## The pick
- **Idea**: <name>, <two sentences>
- **Joined from**: <parts of other ideas, if any>
- **Reuses**: <parts of the app>
- **Not picked**: <every other idea shown, one line each>

## Flow (words, no layout)
- **<Place>**: <what the user can do here> → <where each action leads>
- ...

## Features
| Tier | Feature | Why this tier |
|---|---|---|
| P0 | ... | the gap stays open without it |
| P1 | ... | |
| P2 | ... | |

**Left out on purpose**: <what, and why>

## Risks
- **Rabbit holes**: <unknown> → <patch | cut>
- **Pre-mortem**: <reason it failed> → <patch | cut | accepted>
- **Riskiest assumption**: <assumption>. Cheapest test that would kill it: <test>, <how long it takes>.
```
