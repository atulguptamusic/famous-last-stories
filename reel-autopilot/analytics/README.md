# Owner analytics for the reel autopilot

This module makes read-only, owner-authorized API requests. It never publishes,
schedules, deletes, updates metadata, or changes account settings. OAuth token
refresh stays in memory. Facebook token-bearing URLs are redacted before saving.

## Integration

Run every 72 hours, with one process at a time:

```sh
python3 /home/codexmobile/Documents/Codex/2026-07-10/update-yourself/reel-autopilot/analytics/refresh.py refresh --max-videos 100
```

Use a 20-minute outer process timeout and one retry on the next regular review,
not a tight loop. The initial capture usually needs a few minutes. Exit 0 means
both collections completed; exit 2 means at least one collection failed. Always
inspect `capture.json`, summary validation, and source coverage before decisions.
Failed metrics remain unavailable; no API error turns into a fabricated zero.

Capture recent Facebook counters at the eight publishing-slot checks (reads are
allowed even if no reel publishes) to build approximately matched-age evidence:

```sh
python3 /home/codexmobile/Documents/Codex/2026-07-10/update-yourself/reel-autopilot/analytics/refresh.py snapshot --max-videos 80
```

This reads the Page inventory and at most 80 recent video insights, with three
workers. It doesn't refresh YouTube or Page time series. Actual capture age is
retained; analysis selects the closest observation to 24±3h, 72±3h and 168±6h.
No historical exact-age results can be reconstructed before snapshots existed.

`latest.json` points to the most recent full report. `latest-snapshot.json` points
to the last lightweight capture. Frozen evidence is stored beneath `runs/`.
Rebuild a saved report without network calls using:

```sh
python3 /home/codexmobile/Documents/Codex/2026-07-10/update-yourself/reel-autopilot/analytics/refresh.py report --run /absolute/path/to/run
```

`summary.json` includes Facebook earnings/target gap, separate platform periods,
matched-age results, audience geography, source coverage, and validation.
`report.md` is a human-readable briefing for the production reviewer. A notifier
may summarize this file; this module sends no messages itself.

Validate a frozen readout independently with `python3 .../analytics/validate.py`.
It checks owner identities, daily/aggregate reconciliations, USD units, target
arithmetic, exact snapshot ages and uniqueness, then writes a source SHA-256
manifest and `validation.json`. It performs no network calls.

## Decision contract

- User's goal: at least $50/day Facebook earnings plus YouTube growth. Measure
  Facebook's estimated seven-day daily average against $50; do not infer revenue
  from views, call estimates payouts/profit, promise a date, or claim $50 achieved
  from a single high day. Costs and all rights deductions are not known here.
- Facebook's `monetization_approximate_earnings` owner metric explicitly states
  USD. YouTube revenue may be unavailable without monetary-report scope. That
  does not block authorized production, publishing or non-monetary analytics.
- User-authorized 8/day is a cadence experiment. Initial slots are 07:00, 09:00,
  11:00, 13:00, 15:00, 17:00, 19:00, 21:00 `America/New_York`; IANA timezone
  handles daylight saving. These are VPS immediate-publish wakeups, **never
  Facebook scheduled posts**. No evidence proves these are viral hours.
- Rotate topic/format across slots so one artist isn't confounded with one time.
  Reassess after at least two weeks and 10 matched-age observations per compared
  window. This remains observational evidence, not causal proof.
- Every 72 hours compare YouTube first three complete Pacific reporting dates;
  Facebook snapshot windows use actual elapsed age. Track median views, shares
  per 1,000 engaged/initial plays, and follower/subscriber contribution separately.
- With ≥10 matured posts per test group, flag ≥20% deterioration in both median
  matched-age reach and share rate. Investigate creative specifics and change one
  variable. Small groups are inconclusive; preserve public posts and archive
  hypotheses. Never upload lower-quality work solely to fill the eighth slot.
- Retention/average watch percentage is not completion or swipe-away rate.
  Proxy, duration, caption style, and timing effects are not causally identified.
- Current top weekly YouTube stories and recent lifetime Facebook leaders are
  sourcing leads. Topic novelty, source provenance and full QA remain mandatory.

## Collection bounds and caveats

Refresh inventories are complete as exposed by their paginated endpoints;
previously seen YouTube IDs supplement occasional omitted inventory IDs.
Facebook per-video metrics are restricted to the most recent 35 days and the
configured maximum. Old lifetime winners are not re-read unless within that
bound. Page metrics cover enough dates for adjacent 28-day windows. YouTube
uses a conservative three-date reporting lag; Facebook uses two, retaining API
dates and metric descriptions. These are freshness rules, not promises of final
ingestion. Unique reach comes from direct week/28-day metrics, not daily sums.
