# Brief template

The first block holds the fields `sketchbook` step 1 needs, and the Flow section gives it the places to draw. So `/sketchbook <brief>` starts without asking questions. Mark every fact with its source or as *assumed*.

```markdown
# <name>: brief

## For sketchbook
- **Kind**: throwaway | app | site | panel
- **Core job**: <verb on a noun, the action repeated most>
- **Questions**: <what users really ask or look up, most frequent first>
- **Data shape**: <noun (~count): dates/states/places/people/money/parent/picture>, ...
- **Who and how often**: <users, frequency, device>

## Problem
- **Mode**: business | tool | fun
- **Baseline story**: <one moment where today's way fails>
- **Problem statement**: <one sentence: who, pain, evidence or delight>
- **Success signal**: <what you'd observe that shows it worked>
- **Appetite**: <hours | days | weeks>
- **Premises (agreed)**: 1. ... 2. ...
- **Non-goals**: <what this deliberately won't do, with a reason each>
- **Anti-goals**: <works but still failed if...>
- **HMW**: How might we ...?

## Approach
- **Chosen**: <name>, <two sentences>.
- **Founding hypothesis**: If we help <who> solve <problem> with <approach>, they will choose it over <today's alternative> because <differentiator>.
- **Key assumption**: <...>
- **Grafted from**: <other approach parts, if any>
- **Backup**: <the other strongest approach, one line>

## Flow (breadboard: words, no layout)
- **<Place>**: <what the user can do here> → <where each action leads>
- ...

## Features (scope mode: <mode>)
| Tier | Feature | Why this tier |
|---|---|---|
| P0 | ... | fails the cut test without it |
| P1 | ... | |
| P2 | ... | |

**Deferred**: ...
**NOT in scope**: ...

## Risks
- **Rabbit holes**: <unknown> → <patch | cut>
- **Pre-mortem**: <reason it failed> → <patch | cut | accepted>
- **Riskiest assumption**: <assumption>. Cheapest test that would kill it: <test>, <how long it takes>.

## Open questions
- <question>: owner <user | builder>, blocking <yes | no>
```
