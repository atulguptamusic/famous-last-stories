# How the reel automation works

**Status checked 3 October 2026, 17:45 IST:** the first autonomous reel, “Mark Knopfler Found This Intro in an Open Tuning,” is verified on Facebook and YouTube, and its complete private archive has passed full remote readback. The Queen studio draft is held for an explicitly requested polish repair; a third run is producing. Jordan's reporting schedules are enabled, but its first recurring execution/delivery remains unverified.

## Who does the work

The VPS runs Codex CLI **0.160.0**, using **GPT-6.1 Sol with high reasoning** for the production and review workers. AI reasoning runs through OpenAI; files, tools, rendering and uploads run on the VPS. The shared video toolchain is **Remotion 4.0.529**, using local Chromium and FFmpeg on the VPS CPU.

Jordan reads the existing workflow's status and reports back. It does not make a second production queue or upload another copy.

## From idea to published reel

1. **Research and obtain footage.** Check the page/channel inventory for repeats, choose a factual story and map each important claim to usable real footage before writing narration.
2. **Build the edit.** Use at least 90% real moving footage, at most 10% directly relevant sourced photos/documents, approved animated captions with gold emphasis, subject-aware framing and source-tracked artist audio. Check actual source overlaps: splitting or zooming the same passage is not another angle. Justified teaser/performance callbacks are allowed; padding with repeated gestures is held. Choose a natural cover with a complete meaningful caption hook. Render and check the actual export.
3. **Review independently.** A separate reviewer checks the opening, middle, ending, cover and evidence. Automated checks cover source support, captions, audio, decoding and exact file hashes. One repair is allowed; unresolved problems hold the reel. Explicit same-run repair requests are drained by the existing producer before a new topic when queue and storage permit; they cannot repair a published or ambiguous-upload reel.
4. **Publish once.** A single uploader checks the configured US proxy; it cannot fall back to a direct connection. Facebook publishes immediately. YouTube uploads privately for processing and availability checks, then becomes public. Public status, metadata, covers and playlist placement are verified. An ambiguous upload is reconciled rather than duplicated.

## When it posts

The initial target is **eight reviewed reels per day**, with up to two reels being produced, reviewed or ready in the pipeline, and at least **105 minutes** between publication attempts. Timing is an experiment, not proven “viral hours.” Missed slots are skipped rather than posted in a burst.

| Eastern time | IST during current US daylight saving |
| --- | --- |
| 07:00 | 16:30 |
| 09:00 | 18:30 |
| 11:00 | 20:30 |
| 13:00 | 22:30 |
| 15:00 | 00:30 next day |
| 17:00 | 02:30 next day |
| 19:00 | 04:30 next day |
| 21:00 | 06:30 next day |

The schedule follows `America/New_York`, so its IST equivalents shift when US daylight saving ends. Production checks the queue every 15 minutes; the publisher checks slot eligibility every minute. **These local checks do not create scheduled Facebook posts.** Quality holds, quota, account access, missing footage or storage can reduce the daily output.

## How it learns and updates you

Owner analytics refresh every **72 hours**, with smaller snapshots at posting slots to compare posts at similar ages. Only validated data can change the creative strategy, with at most **two changes per review**. Missing earnings stay unknown; the $50/day Facebook goal is a target, not a promise. The initial validated report was collected on 3 October at 15:15 IST.

Jordan checks hourly, stays silent when nothing meaningful changes, and sends a daily digest at **08:00 IST**. New failures, recoveries and 72-hour reports are passed to its reporting queue. `pending_jordan` means ready for Jordan to read; it does not prove delivery. Codex's duplicate notification route is suppressed while the verified Jordan gate is open.

## Keeping the VPS usable

Only new autopilot projects can be offloaded to the existing private Google Drive archive. Every archive part must pass full SHA256/MD5 readback before local media is removed. Final videos normally remain local for 48 hours; below 2 GiB free, the recorded pressure policy permits earlier offload after both publication and archive verification. Covers, code, provenance, receipts and public playback links remain; shared originals are preserved.

The storage audit removed **169.55 MiB** of verified regenerable cache and the first complete archive offloaded **84.88 MiB** of verified media. All three remote archive files (two TAR parts plus the restore manifest) passed full SHA256/MD5 readback; the RAM staging files were removed. Cleanup now uses owned-file kernel read leases and holds on existing/new writer conflicts or unsupported leases, rather than inspecting restricted system process descriptors.

At the check above, disk was about **1.56 GiB free**, still close to the **1,500 MiB new-production guard** during active production. No safely disposable additional GiB was established. One actual completed project retains 21.18 MiB allocated; the Queen project is projected to retain 15.11 MiB after the same policy. At eight/day that is approximately 121–169 MiB/day of retained evidence, before other writes; these two observations are not a capacity guarantee. Sustained output needs more headroom. Production pauses at the reserve if verified archival cannot keep up. Cloud quota remains unknown.

## Where to check

- [Read-only live status command](/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/reel-autopilot/scripts/jordan-status.py): run with `python3 -B`; it starts no worker and writes no state.
- [Current automation settings](/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/reel-autopilot/config/settings.json): timing, daily target, queue and limits.
- [Latest analytics pointer](/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/reel-autopilot/analytics/latest.json): validated report location.
- [Jordan activation evidence](/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/reel-autopilot/notifications/jordan-handoff-evidence.json) and [reporting gate](/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/reel-autopilot/notifications/reporting-channel.json): saved schedules and current delivery route.
- [Archive policy](/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/reel-autopilot/storage/policy.json): retention and verified pressure offload rules.

Per-reel progress and publication evidence are saved under `reel-autopilot/runs/<run-id>/run.json` and each project's `publish/final-receipt.json`. Live receipts take precedence over this dated snapshot.
