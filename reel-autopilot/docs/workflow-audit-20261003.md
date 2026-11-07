# Workflow audit — 3 October 2026

Checked at approximately **17:45 IST / 12:15 UTC**. This is a dated audit; current run receipts take precedence.

## Fixed issues

| Finding | Change and verification |
| --- | --- |
| Archive preparation stopped on a restricted, unrelated system process descriptor. | Removed the process-inventory dependency. Preparation retains sealed pre/post file checks without deleting originals. Cleanup acquires owned-file kernel read leases and rejects writers, lease breaks, replaced files or unsupported leases. 18 storage tests pass. |
| YouTube's outer action deadline could end before its processing checks. | YouTube upload/finish actions allow 25 minutes; the existing publisher service has a 90-minute total budget. Timed-out subprocess groups are terminated and ambiguous uploads remain held. No automatic duplicate upload. |
| Status still said Jordan was unavailable after activation. | Status now derives the reporting route from the actual gate; pending delivery is distinguished from confirmed delivery. Three reporting tests pass. |
| Photos could be counted as moving footage. | The validation gate rejects that classification. Producer/reviewer rules require at least 90% genuine moving footage and at most 10% directly relevant sourced stills. |
| Segment counts could obscure repeated source action, and the Queen cover was a trailing caption fragment. | Future production/review now checks original source overlap, unique/replayed seconds, genuine visual variety and complete natural-cover hooks. An explicit Queen repair is queued through the existing producer. |

Coordinator, timeout-budget and requested-repair checks passed **38 tests**; the focused uploader/video gate checks passed **28 tests**. Tests did not publish media. The existing producer, uploader, maintainer and archive timers remain enabled; no second production orchestrator was started.

## Live storage proof

Audited regenerable-cache cleanup released **169.55 MiB**. Exact owner-only receipts are under `storage/cleanup-receipts`.

Knopfler run **20261003T095156Z** was already verified public on both platforms. Its archive completed at **11:59:52 UTC**. The two TAR parts and restore manifest all passed private identity/size checks and full remote SHA256/MD5 readback. The recorded pressure policy offloaded **88,998,158 bytes / 84.88 MiB**, including source, final and failed-repair media copies. Selected cover, code, images, provenance, receipts and public playback remain. RAM staging is absent; social posts were unchanged.

Evidence: `storage/archives/remotion-auto-knopfler-romeo-open-tuning-20261003T095156Z/manifest.json` and `runs/20261003T095156Z/run.json`.

## Current edit follow-up

Queen run **20261003T110010Z** had passed integrity review. An additional premium audit found that output 11–13.2 seconds unnecessarily replays Brian's earlier action, and the cover reads “LISTEN TO QUEEN’S.” It is now **BLOCKED with repairRequested:true**, before any publication attempt. The one allowed repair must replace that passage with fresh matching evidence or restructure it, choose a complete spoken-caption cover, regenerate affected QA and pass independent review.

The active third producer keeps its existing lock. Its next available normal production check will prioritize the requested same-run repair before a fresh topic, subject to queue and disk guards. Detailed findings are in `runs/20261003T110010Z/premium-followup.json`.

## Remaining limits

- Approximately **1.56 GiB** free during active production, close to the **1,500 MiB** start guard. No safely disposable extra GiB was established. Current Codex plus its sole rollback, shared dependencies, historical media and authentication were preserved.
- One archived project retains **21.18 MiB allocated**; Queen's current-policy projection is **15.11 MiB**. Eight/day would retain roughly **121–169 MiB/day**, before other writes. More headroom is needed for sustained output; production can pause at its reserve. Remote future quota remains unknown.
- Jordan's schedules and VPS desktop service are enabled/running. Its first recurring execution/delivery remains **unverified** because the bounded thread read returned no evidence. `pending_jordan` does not establish delivery. The archive recovery event has been queued factually.
- Archival source quality varies. Actual Queen frames are visibly soft from a 480×360 source; exports do not manufacture detail. Audio QA used decoding, waveform/ASR and automated playback evidence, not claimed human listening.

This audit verifies the fixes and observed cycle; it does not guarantee zero future bugs, eight daily releases, virality or earnings.
