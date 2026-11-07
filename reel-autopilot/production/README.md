# Reel production contract

This folder owns production/review prompts and the local release gate. It never
publishes or creates timers. New projects remain siblings under the main workspace
so existing toolchain and source-path conventions continue to work.

## Runner integration

1. Launch a producer with `worker-prompt.md` and `worker-output.schema.json`.
   Pass a unique run ID, current strategy and inventory locations. Its final JSON
   gives `projectPath` and `READY_FOR_REVIEW` or `BLOCKED` with concrete reasons.
   Once all producer-owned rendering, provenance, technical and visual QA passes,
   the producer returns promptly and exits. It does not launch, delegate or wait
   for the required independent reviewer, and does not write its review or a
   release-gate report. Producer peer critique cannot replace that release review.
   The coordinator supplies the actual hard worker deadline and an earlier final
   output target without extending its timeout. Missing work must be reported
   truthfully as `BLOCKED`; the deadline never waives required QA.
2. After the producer exits, the coordinator launches an independent reviewer with
   `reviewer-prompt.md` and `reviewer-output.schema.json`, passing the project path
   and run ID. Attach/open the actual five review images. Write its final JSON to
   **that project's** `qa/production-review.json`. The producer never signs its
   own independent review. A blocked review goes back for a bounded repair, then
   a fresh independent review bound to the new final hashes.
   After a repair, a missing review or an old review/gate bound to previous media
   hashes is expected until this phase finishes. Preserve the historical evidence;
   never replace its hashes or attestations to make a repaired export appear
   reviewed. This expected state alone does not block the producer handoff. All
   producer-owned QA, including audio headroom, must still pass before handoff.
3. The coordinator runs the gate after the independent review:

   ```sh
   python3 reel-autopilot/production/validate.py \
     --project /absolute/workspace/remotion-auto-story-run \
     --workspace /absolute/workspace \
     --authorization reel-autopilot/config/authorization.json \
     --output /absolute/workspace/remotion-auto-story-run/qa/autopilot-gate.json
   ```

   Exit **0** means `READY_TO_PUBLISH`. Exit **2** means `BLOCKED`, with an array
   of `{code,detail}` in `blockedReasons`. Any failure, malformed/missing evidence,
   process exception or nonzero exit means **do not upload**. The report lists the
   actual evidence SHA256 values; the publisher must recheck its exact media,
   cover, metadata and authorization hashes before upload.
4. The publisher is separate. It must refresh owner identity/inventories,
   enforce the daily cap, verify the actual US exit on both network clients,
   retain attempt/receipt IDs, reconcile uncertain prior uploads, check quota
   and processing, and publish **immediately at a VPS task slot**. It must never
   send Facebook `scheduled_publish_time` or schedule a Facebook post. One
   successful QA report does not authorize unlimited retries or existing-post
   modifications. Ongoing user authorization replaces a per-reel manual Post.

The gate consumes the existing BeatlesAnimalRule delivery and QA field names,
plus `qa/production-provenance.json`, `qa/production-review.json` and a fresh
`checkedAt` in research/novelty.json. It does not mutate delivery.json or turn a
missing test into PASS. The selected natural cover is hash-bound. Every native
audio window needs an actual waveform check; all factual narration needs exact
source support. Edited clip/review paths resolve under the project. Retained
original sources and novelty inventories may resolve elsewhere under the same
workspace, with their actual hashes rechecked.

## Audited saved-handoff recovery

An unpublished `BLOCKED` run whose one repair worker timed out may already have
a complete `READY_FOR_REVIEW` delivery. It remains blocked until the user
explicitly authorizes continuing that saved handoff and a local operator verifies
the worker has stopped. The coordinator never invents the missing repair result.

For that exact run, write an owned, non-shared-writable JSON checkpoint inside its
run folder with `schemaVersion: 1`, `action: "review_only"`, exact `runId` and
`projectPath`, `repairAttempt: 1`, `blockedFailure` matching the current bounded
worker timeout, `previousVideoSha256` matching the run's old hash, actual UTC
`auditedAt`, and true `userAuthorized`, `workerTimedOut`, `workerStopped` and
`producerHandoffReady`. `handoffEvidenceSha256` must be the complete current map
returned by `scripts/control.py`'s `_review_handoff_evidence(project)`. This helper
only reads/hashes artifacts; it supplies no QA or review attestations. Include the
actual stopped-process and authorization evidence in the operator's audit record.

Bind the explicit run request with `reviewHandoffRequested: true`, the absolute
`reviewHandoffCheckpoint` path and its exact `reviewHandoffCheckpointSha256`.
The existing `produce` action drains this request before allocating a new topic,
after the existing producer lock, queue and configured disk checks. Publication
flags, attempts, receipts, ledger reservations, changed hashes or unsafe paths
hold the request before launch.

The coordinator reserves this one review durably before launch, preserves the
old review/gate bytes under `runs/<runId>/review-handoff-history/`, then launches
only a fresh read-only independent reviewer and the unchanged release gate.
Only the newly reviewed exact repaired hash can become `READY`. It launches no
repair, renderer or uploader and never resets the attempt count or worker budget.
A review timeout, failed gate or crash consumes this reservation and cannot
automatically repeat. No old review is rewritten merely to match the repaired
media; a new review must actually return first.

## Provenance commands

Before narration, create the complete source map then run:

```sh
python3 reel-autopilot/production/provenance.py seal --project /absolute/P --map research/source-map.json
```

After generating each narration file, record it:

```sh
python3 reel-autopilot/production/provenance.py narration --project /absolute/P --file public/audio/narration.mp3
```

The helper timestamps the source-map seal at actual current time and rejects a
narration file older than it. It does not alter timestamps. A substantive map
revision after narration needs a fresh version/project and regenerated narration;
do not backdate or rewrite the old provenance.

## What this can and cannot establish

The CLI independently hashes sources/media/review artifacts, probes and decodes
the actual video, calculates timeline coverage/pacing, verifies explicit checks
and chronology, rejects duplicate project media or existing upload attempts, and
binds the independent review to the actual source audit, ASR, captions and draft.

No local schema can prove a reviewer's honesty or replace perception. The reviewer
must actually inspect the images and evidence; timestamps and booleans are not a
substitute. Automated playback/ASR/waveform analysis is described as automated
audio evidence, never human listening. These checks do not guarantee virality,
earnings, music rights, monetization or platform acceptance. Missing or uncertain
material evidence must block that reel and leave the slot empty or select a new
fully verified candidate.

## Tests

```sh
cd reel-autopilot/production
python3 -m unittest -v test_validate.py
python3 -m unittest discover -s ../tests -p test_review_handoff.py -v
```

Fixtures are explicitly synthetic and live only in temporary test directories.
They are never copied into a reel or marked genuine reviewed artifacts. The
unit suite injects an inspector for deterministic schema tests; real ffmpeg
integration tests exercise actual decoding. Production CLI has no skip-media,
skip-review, skip-source or force-publish flag.
