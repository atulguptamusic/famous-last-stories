# Famous Last Stories VPS autopilot

The user authorized autonomous new-reel production and publication on 3 October 2026. This service targets **eight reviewed reels daily**, uploaded to both the existing Facebook page and YouTube channel. It never creates a scheduled Facebook post.

Initial timing experiment: **07:00, 09:00, 11:00, 13:00, 15:00, 17:00, 19:00 and 21:00 America/New_York**, following daylight saving automatically. Timing is provisional, not a claim of proven viral hours. A first immediate run is allowed once, subject to daily cap and 105-minute spacing. Expired slots are skipped; there is no catch-up burst.

Each production worker researches a new source-backed story, checks both full owner inventories for duplicates, seals a claim-to-footage map before narration, edits actual footage with artist audio and the approved animated captions, renders, checks audio and export, and creates a cover. A separate read-only reviewer sees the finished contact sheet, opening, middle, ending, cover and evidence. The deterministic gate checks hashes, source coverage, audio, captions, novelty, decoding and authorization. One repair attempt is allowed; unresolved failures are held.

Only the single publisher can upload. Each reel has a permanent run ID, exact media/evidence hashes, a reserved time slot, and one-attempt receipts. The proxy is checked before uploads; direct fallback is forbidden. Facebook publishes immediately; YouTube uploads privately for processing/availability checks before public release. Public status, metadata, covers and playlist are checked afterward. Ambiguous uploads are held for reconciliation rather than uploaded again.

The initial plan is 3 Beatles, 1 Queen/Freddie, 1 Prince, 1 Oasis/Simon, and 2 fresh music stories daily, adjusted by source availability and the current editorial strategy. Every 72 hours, a read-only audit collects owner analytics, validates them, and permits at most two evidence-supported creative changes. Slot snapshots build comparable-age Facebook evidence. Failed analytics retain the last validated report and use a three-hour retry backoff.

The 3 October baseline is **$73.23 estimated Facebook earnings across 25 September–1 October, or $10.46/day**, against the user's $50/day target. YouTube monetary access is unavailable; it is not recorded as zero. Metrics, reach and revenue are outcomes, not guarantees.

Jordan is now the primary reporting channel, following the verified handover on 3 October 2026. Its enabled hourly monitor starts at 17:00 IST that day, stays silent when nothing meaningful changes, and reports new actionable failures/recoveries; its daily digest starts at 08:00 IST on 4 October. It also summarizes new 72-hour analytics reports. The VPS retains all production, analytics and publishing work. New notification events are recorded as `pending_jordan` without duplicate Codex messages; this does not prove delivery. The first recurring Jordan execution remains unverified at the 16:41 IST check. The saved schedules and live delivery gate are in `notifications/jordan-handoff-evidence.json` and `notifications/reporting-channel.json`.

Storage is bounded: two reviewed reels in the ready queue, maximum 350 MiB per project, twelve production attempts per Eastern day and a 1,500 MiB free-space start guard. Low disk, missing exact footage, failed review, unavailable account access or upload quota may reduce actual daily output. Original sources/finals are never removed without a verified archive. The initial worker was started separately while recurring timers were being tested.

The existing private Google Drive archive uses complete SHA256/MD5 readback verification. A small live transport test passed; the first full published-project archive was still pending at the 16:41 IST check on 3 October, after the first automated publication. Only new autopilot projects qualify. Source/intermediate copies can be offloaded after verification; final MP4s normally stay local for 48 hours. Below 2 GiB free, the explicit pressure policy permits earlier final offload after both platforms and the complete cloud archive verify. Covers, code, provenance, receipts and public playback links remain local; shared originals stay untouched. Remote quota is not exposed by the connector, so unavailable cloud space holds cleanup and production rather than deleting unverified media.

On 4 October the owner also authorized a private reusable Google Drive footage
library. Its upload/readback/restore/Remotion acceptance passed. Future production
looks up exact source passages and downloads only the selected verified asset to
a 2GiB working cache. The existing archive timer captures eligible new sources
before project cleanup and migrates explicitly queued inactive older sources;
canonical busy guards defer local removal. This adds no publisher or scheduler.
Read [the library workflow](docs/google-drive-media-library.md) and its live
`privateMediaLibrary` status; queue bytes are not reclaimed disk bytes.

For a plain-language explanation and the current IST slot mapping, read [the workflow guide](docs/workflow-guide.md).

## Operations

From this directory's parent workspace:

```bash
python3 reel-autopilot/scripts/control.py status
python3 reel-autopilot/scripts/control.py pause
python3 reel-autopilot/scripts/control.py resume
systemctl --user list-timers 'fls-autopilot-*'
```

Pause prevents new production and new uploads; a currently accepted remote upload may still finish. To stop all running workers as well, stop the named services and timers, then inspect any upload receipts before resuming. Never delete an upload attempt marker to force a retry.

Local evidence:

- `state/status.json`: current queue, disk, run statuses.
- `runs/*/run.json`: each production/publication lifecycle.
- `analytics/latest.json`: latest successful, independently validated owner report.
- `analytics/latest-failed.json`: failed/partial collection, if present.
- `notifications/state/`: one-attempt notification receipts.
- `config/authorization.json`: exact standing permission and destination identities.
- `systemd/`: reproducible user units; persistent user services survive logout.

Tests run only isolated local fixtures and never publish. Coordinator, production gate, notification and archive tests are kept alongside their modules.
