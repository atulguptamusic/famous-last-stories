# John: one correction within the normally returned first repair

`request-john-post-review-correction` supports only run `20261008T044123Z`
and its exact retained John lap-steel project. It adds no scheduler, publisher,
production attempt, repair attempt, interruption claim or time extension. The
existing producer consumes a singleton reservation before preservation or launch.

The actual independently reviewed export is
`a0db29a2012710078b1b11ac29424ecaa6fc3df44616d2ecdb8289bd20786310`.
The original review is **BLOCKED**, with two substantive issues: s08 crops the
slide/thumb action at frames425/436; actual-shot evidence lacks the full lossless
adjacent boundary pairs, including230/231. The original reviewer-result bytes
are `c388a11e5d11e5389079bf191d02da00c8122b68ee51e86d52e7c6273d7d2d75`.
The semantically identical project `qa/production-review.json` bytes are
`0d3b5382244f07aa00b4ce2e47bb8cee80cfc55c3d889d41da693eeec3891cae`.
These separate hashes are preserved; neither old file is rewritten to make its
hash match the other. `originalBlockedReviewSha256` identifies the project file.

The original real repair log grants2100 seconds. Its recorded repair start is
08:00:09.921492 UTC; the canonical independent-review phase starts at
08:15:53.017511 UTC. This conservatively accounts for943.096019 seconds, leaving
`floor(2100 - 943.096019) = 1156` worker seconds. All correction rendering and
producer QA share that remainder. The required900-second QA reserve leaves at
most256 seconds for rendering. Independent review retains the existing20-minute
review allowance. Failure spends the singleton reservation; it cannot be replayed.

The old Ringo action remains separately scoped and unchanged. General repair,
interruption/resume and the Ringo gate-recheck paths do not authorize this action.

## Bound request and prepared renderer

The request must be an owned regular0600 single-link file at exactly
`state/john-post-review-correction-requests/20261008T044123Z.json`. Its exact keys
are defined by `request_context` in `scripts/john_post_review_correction.py`:

- `schemaVersion:1`, `kind:"owner_john_post_review_correction"`, `authorized:true`,
  exact `runId`/absolute `projectPath`, and `exactUserInstruction` equal to the
  original standing fix-errors instruction stored in `PARTIAL_REPAIR_INSTRUCTION`.
- Fresh zoned `requestedAt` and `expiresAt`, with expiry no later than12 hours
  after the request. The original partial-repair authority must also stay fresh.
- `runSha256`, `partialRepairAuditSha256`, `repairResultSha256`, `repairLogSha256`,
  `reviewerResultSha256`, `reviewerLogSha256`, `producerReviewSha256`,
  `originalBlockedReviewSha256`, `validatorSha256`, `authorizationSha256`,
  `settingsSha256` and `artistFocusSha256`.
- Complete current `evidenceSha256` and exact original89-entry
  `unchangedImmutableInputsSha256`. Original source-map/provenance/history retain
  their original bindings; the correction does not rewrite the old immutable map.
- Numeric `originalGrantSeconds:2100`, `elapsedRepairWorkerSeconds:943.096019`,
  integer `remainingRepairWorkerSeconds:1156`, `allowedFrameRange:[379,437]`,
  integer `maximumCorrections:1`, `requestSameAttemptCorrection:true`,
  `requiresFreshProducerQA:true`, `requiresIndependentReview:true`,
  `allowPublication:false` and `qualityExceptionUsed:false`.
- `correctionRendererEvidence:{path,sha256}` for the private run-owned manifest.

The renderer manifest has exactly the required keys checked by `renderer`, with
only `preparationPlanEvidence` optional. It declares
`kind:"john_post_review_correction_renderer"`, `status:"PREPARED"`, exact run and
project, `technicalOnly:true`, `productionQa:false`, `releaseApproval:false`,
`allowedFrameRange:[379,437]`,731 frames,1080×1920,30fps,
`unchangedAudioSha256`, `originalBlockedReviewSha256`, `qaReserveSeconds:900`,
`maximumRenderSeconds:256`, `helperSha256` and exact `command` argv.

`plannedFiles` and `plannedFileSha256` contain exactly two canonical project
targets: `research/final-edit-plan.json` and `src/timeline.json`. Each planned
file reference is `{path:<private prepared copy under this run>,sha256}`; both
maps agree. `approvedCropPlanEvidence:{path,sha256}` identifies an immutable
wrapper containing `shotId:"s08"`, `allowedFrameRange:[379,437]`, `sourceStart:64`,
the original `sourceSha256`, the entire exact `plannedShot`, `productionQa:false`
and `releaseApproval:false`. The wrapper can retain references to the original
crop inspection evidence without altering it. Every helper/reference remains
owned, canonical, single-link, hash-bound and under the same run directory.

The planned crop may alter only s08 `cropX`, `cropY`, `cropWidth`, `cropHeight`,
`cropXExpression` and its explanatory `reason`. It must actually replace the
failed `300+130*t` crop. Every other shot and all nonvisual s08 fields stay exact.

## Canonical admission and worker ownership

The additive controller CLI action is:

```text
python3 scripts/control.py request-john-post-review-correction --run-id 20261008T044123Z --john-post-review-correction-request <exact registered absolute request path>
```

Admission takes producer, publisher, archive and maintenance guards, rejects an
active producer and stopped-process mismatches, binds current run and all old
worker/reviewer bytes, and rechecks the original partial authority, source inputs,
browser/runtime and technical candidate proof. A separate private audit records
the original run, both old visual JSONs, all input/history hashes and the exact
coordinator/module/unchanged validator bytes. Admission queues only; it launches
no worker and grants no publication authority. Upload, slot, receipt, Story,
archive or conflicting recovery evidence holds the request.

The next existing canonical `produce` invocation reserves1156 seconds once,
then preserves old mutable visual bytes, full old QA/output/scripts, metadata,
controller failure records, original run and validator/coordinator bytes beneath
`runs/20261008T044123Z/john-post-review-correction-preserved/`. Unchanged original
source/narration/audio/fonts/design bytes remain frozen in place and are rehashed
under guards before and after the correction. No raw source copies are created
just for preservation. Empty old logs are valid only with their exact empty hash,
canonical ownership,0600 mode and one link.

The old technical proof's32-entry runtime map includes the original timeline.
After installing the approved visual patch, the optional exact-John
`historical_timeline_evidence` adapter physically reads and hashes the preserved
original timeline against that old entry. It separately reads and hashes both
the private planned timeline and the actual current timeline, requiring exact
new planned bytes. All other31 runtime entries are rehashed at their actual
current paths. The original proof bytes and old runtime map stay unchanged; no
old hash is returned as if it described the new file. This adapter requires the
actual same-attempt reservation, private bound request/audit, original89-input
map and preserved history. Default generic/Ringo validation remains strict.

Storage accounting includes project, all owned run/benchmark/preserved artifacts,
and80MiB future reserve:40MiB candidate plus40MiB fresh QA. The aggregate must fit
the unchanged350MiB project cap. Actual totals are checked again on producer
return and after review. No artifacts are deleted to manufacture headroom.

The John-only selective-preservation preflight runs before writing the binding
audit or run marker, again under the existing guards before consuming the
singleton reservation, and once more before copying. It counts every selected
old file, the separately serialized original run, the projected reserved-run
copy, pending audit bytes and the larger atomic run write containing all preserved
file hashes. Disk headroom rounds new writes to the actual filesystem allocation
unit, reserves metadata for each new file/directory, and adds4096 bytes for bounded
timestamp/serialization growth. The logical aggregate counts permanent audit/run growth
and the unchanged80MiB future reserve. Free space must cover the unchanged
canonical disk minimum plus this preservation and write headroom. A predictable
disk or aggregate hold before reservation leaves the1156-second allowance
unconsumed; an unexpected copying failure after reservation still consumes it.

The controller keeps its producer guard throughout. It supplies:

- `FLS_CANONICAL_PRODUCER_OWNED=1`, `FLS_CORRECTION_RUN_ID=20261008T044123Z`.
- `FLS_CORRECTION_INVOCATION_ID` equal to canonical `INVOCATION_ID`, and
  `FLS_CORRECTION_SERVICE_MAIN_PID` equal to the parent coordinator PID.
- `FLS_CORRECTION_HARD_DEADLINE_UTC` for the bounded correction worker and
  `FLS_CORRECTION_ARCHIVE_DIR` for the preserved history.

The renderer must verify the actual live canonical phase
`john_post_review_correction_worker`, the exact1156-second reservation and parent
identity, then acquire publisher/archive/maintenance itself during rendering. It
must not acquire another producer guard or run standalone. Rendering remains
sequential, within the configured memory bound, with actual kernel launch receipt
identities. It cannot extend the parent deadline.

## Fresh evidence and release

Only the s08 prepared clip and its two visual JSONs may change among original
research/src/public inputs. No new source/design files may be added. Captions,
final audio, source/narration, native windows, metadata, old source-map and
provenance stay byte-identical. Fresh QA helpers/artifacts may be regenerated.
Install the exact two planned JSON files and independently copy the approved
58-frame s08 probe with inline commands first. Execute the bound controller
before adding or changing any project script or QA helper: it freezes the
complete original script inventory during rendering. Only after it returns
technically complete may new-export QA helpers/scripts be adapted; the original
`scripts/render.py` remains immutable.
`qa/correction-ledger.json` records exact before/after hashes of the three mutable
inputs, original89-entry map, original failed export/project review hash,
allowed range and unchanged-source/audio/caption declarations, without claiming
QA or approval. Its exact schema is enforced by `validate_changes`.

Fresh `actualShotAccounting` must be an object with `complete:true`, boolean
`ordinaryNativeSpeechNotListeningWaiver:false`, and `timelineSegments` containing
every original legacy-list record unchanged. Actual view groups are measured
from real cuts/merges. All11 boundaries require exact adjacent current-export
full-size PNGs with specific observations and hashes;230/231 cannot be omitted.
The unchanged validator independently decodes and compares these PNG pixels to
the current MP4 and recomputes shot metrics. Purposeful native listening windows
still require original-clock and whole-window waveform evidence.

The producer must complete all new-export QA without editing the old independent
review. The coordinator then launches a uniquely named
`reviewer-john-post-review-correction` independent reviewer and validates its exact
new export hash, identity and timestamp. Genuine PASS plus the unchanged full
release gate are mandatory. The controller rechecks immutable inputs, preserved
failure, prepared scope, original authority, handoff, storage and coordinator
bytes before setting READY. Otherwise it remains BLOCKED with a consumed failed
reservation. READY remains subject to the existing publication cadence, missed
slots, daily cap, verified US proxy and canonical Story rules.

The reviewer receives genuine native `--image` inputs at launch: the normal five
visual roles, all22 full-size adjacent cut PNGs, and up to eight hash-bound export
and source action selections each. The coordinator requires current export hashes,
all eleven expected timeline boundaries, exact frame numbers, PNG dimensions and
file hashes before launch. The packet is capped at43 images and48MiB, and its actual
paths/hashes are saved in the reviewer context. Supplied observations must be
distinguished from supplemental tool calls. The full corrected action, especially
425/436, still requires independent inspection and source/export pixel checks;
attachments alone do not constitute approval or a listening attestation. This
does not change the existing20-minute review budget or release validator.

The isolated test suite exercises admission, semantic crop restrictions,
different old review byte formats, active-producer/publication holds, altered
helpers/history/source/captions, attempt/grant escalation, aliases, storage,
replay, durable reservation before failure and exact deadline handling. Tests
also verify copy-headroom and aggregate rejection before binding and before
reservation, accurate selective accounting and success at the required headroom.
These tests are coordinator evidence only; they are not production QA or release approval.
