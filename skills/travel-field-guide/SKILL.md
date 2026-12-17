---
name: travel-field-guide
description: Build a sourced, offline travel field guide for a city — places near the stay ranked by walking and driving time, category filters, day-by-day plans, credited photos, private and shareable zips. Use when the user plans a trip, wants places to eat, drink or see near where they stay, wants an itinerary, or wants to extend an existing field guide.
---

# Travel field guide

One folder per trip. `guide.json` is the only place facts live; the scripts turn it
into an offline `index.html` and zips.

```
<trip>-guide/
  guide.json            you write: trip, origin, sources, places, days
  images/               you save: credited photo snippets
  research/             route.py saves: every route response (evidence)
  index.html            build.py writes
  <trip>-guide-private.zip / -shared.zip
```

The schema is `assets/example-guide.json`. Copy it as the starting `guide.json` and
replace every place. Scripts: `scripts/route.py`, `scripts/build.py` (stdlib Python, run
with `python3 -I`). Put the folder where the user says, else `~/Downloads/<city>-guide/`.

## Steps

1. **Trip facts.** Read dates, flights and the stay from the user's own bookings (Gmail,
   screenshots they share). The flight ticket sets the year; when a screenshot's weekday
   disagrees with the calendar, drop the weekday rather than guess. Set `origin` to the
   stay's mapped coordinate. Put the neighbourhood, never the address, in `trip.stay_area`.
   Anything that links a private page (inbox, booking) goes in `trip.private_notes`.
   *Done when* `trip` and `origin` are filled and every trip note cites a source key.
2. **Places.** Ask which categories the user wants if they have not said. Research with
   `references/sourcing.md`. Each place needs `id`, `name`, `cat`, `area`, `lat`/`lon`
   with a coordinate source, `pin_url` (the Google Maps place link, see `~/.claude/rules/map-links.md`), `why`, chips, a note, and `sources`.
   *Done when* every displayed fact on every place cites a source key whose page says it.
3. **Days.** Group places into `days[]`: nearby stops together, opening days and hours
   respected, heavy sights early. A stop is a place id; a place can appear on several days.
   Write the day `note` from a source or label it as a suggestion.
   *Done when* every trip day has a plan, or the user said which days to leave free.
4. **Route.** `python3 -I scripts/route.py <dir>`. It fetches walking and driving routes
   for each place from the stay and for each leg between day stops, saves the responses,
   and ranks places by walking time. Saved routes are reused, so rerun it after any edit.
   *Done when* it prints the routed counts with no error.
5. **Photos.** Save snippets to `images/` and add `gallery[]` items with `credit` and the
   original `page`. A place with no usable photo keeps an empty gallery; the page shows a
   source-linked placeholder.
6. **Build.** `python3 -I scripts/build.py <dir>`, then `... <dir> --shared`. Each problem it
   prints is a blocker; fix it in `guide.json` and rerun.
   *Done when* both builds print `built`.
7. **Check in a browser.** Open `index.html` in headless Chrome at a desktop and a 390 px
   width: every category and day filter, next/previous wrap, a gallery and the trip notes.
   *Done when* each was seen working; report anything not checked.

Hand back both zip paths plus a one-line count per category and per day.

## Rules

- **Sourced or absent.** No hours, prices, ratings, queues or events unless a page says so;
  give the source's date when it has one. Venue under restoration or temporarily shut: say
  so on the card.
- **Times are models.** Walking assumes the pin is the entrance; driving has no traffic,
  parking or ride-hail wait. Minutes round up. The method dialog already says this, so
  cards carry the numbers alone.
- **Social posts are one person's visit.** Cite the creator and post date; on-screen prices
  in videos are not current.
- **Shared means shareable.** The shared zip has no inbox or booking links, reservation
  codes, payment details or stay address. Route links do contain the stay's coordinate;
  tell the user before they share widely.
- **Extending a guide.** Add places to its `guide.json` and rerun steps 4–7; mark new ones
  `"new": true`. A guide built before this skill (one inline `const GUIDE` in the HTML)
  needs its data moved to the schema first: `route` becomes `lat`, `lon`, `pin_url`, and
  `route.py` fills `walk`/`drive`.
