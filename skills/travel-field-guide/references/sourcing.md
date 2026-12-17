# Sourcing places and photos

How to reach each site follows `~/.claude/rules/web-access.md` (tool order, Neko-only
sites, pace). This file covers what to collect.

## Source types, strongest first

| Use for | Sources |
|---|---|
| Name, address, hours, what it is | Official venue site, government tourism board (Visit HCMC, city portals), Michelin Guide |
| Coordinates | OpenStreetMap node/way; `pin_url` is the Google Maps place link, Apple/Google Maps place pages, mapped listings |
| Why go, what to order, tips | Lemon8, X, Instagram, TikTok posts; established travel media (TheSmartLocal, local food sites) |
| Current status (restoration, closure) | Local news in the last 12 months |

Every place should carry at least one non-social source. A social post is a source for
what its creator experienced, dated by its post date.

## Source registry

`sources` maps a short key to `[visible label, exact URL]`. The label names the publisher
and date when known: `"Lemon8 · Pris, Jun 2024"`. Link the exact post or page, never a
search result or a homepage when a deeper page exists.

## Photos

- Save to `images/` as JPEG, about 1200 px on the long side, to keep the zip small.
- Each `gallery[]` item: `image` (relative path), `credit` (creator · platform), `page`
  (the exact original post). Optional: `kind` (`"in-post photo"`, `"cropped sign"`,
  `"stitched video"`), `displayLabel`, `platform` (`"TikTok"` adds a not-current warning),
  `warning`.
- A video becomes a stitched strip of 3–4 frames, credited to the video URL.
- Lemon8 posts: Crawl4AI with `f: "raw"` lists the post images.
- The guide is for personal use; credits stay on every photo.

## Lessons from a Saigon guide

- Map pins can sit on a street-level spot rather than a rooftop or upstairs entrance;
  say so in `routeNote`.
- A cathedral under multi-year restoration was listed as exterior-only after a 2026 news
  check. Search news for each major sight.
- A booking screenshot showed a weekday that did not match the calendar; the verified
  flight ticket decided the year.
