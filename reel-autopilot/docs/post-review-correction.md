# Audited correction after a normally returned first repair

`request-post-review-correction` admits only run `20261008T064505Z`, its exact
retained project and failed export
`c699d00a8088aa05abe0fdf1360640a235633dc6703d4992c441fe3965d83b93`.
The independent review must hold exactly `PAYOFF_ACTION_CROPPED` and
`NATIVE_QUOTE_WORD_UNRESOLVED`. This is a distinct, owner-authorized correction
within production attempt 1 and repair attempt 1. It does not describe the
earlier normal return as an interruption.

The existing repair log records a 2,100-second worker grant. The earlier
`repairStartedAt` to the canonical independent-review phase start is a
conservative upper bound on time spent. The correction receives only
`floor(2100 - elapsed)`: for the recorded run, 1,513 seconds. Binding rejects a
different original phase, missing real time-bound header, altered result/log,
expanded grant or exhausted budget. The same allowance is consumed once even
if preservation, launch, correction, QA or independent review fails.

The private owner file must be exactly
`state/post-review-correction-requests/20261008T064505Z.json`, a regular owned
0600 file with one link. `requestedAt` and `expiresAt` are zoned timestamps,
fresh at every check, with an expiry no later than twelve hours after request.
Its exact schema is:

```json
{
  "schemaVersion": 1,
  "kind": "owner_post_review_correction",
  "authorized": true,
  "runId": "20261008T064505Z",
  "projectPath": "<exact absolute retained project>",
  "exactUserInstruction": "check if posting is happening or not fix errors i need fast deployment",
  "requestedAt": "<fresh zoned timestamp>",
  "expiresAt": "<zoned timestamp, at most 12 hours later>",
  "runSha256": "<current run.json SHA256>",
  "partialRepairAuditSha256": "<original partial adoption audit SHA256>",
  "repairResultSha256": "<original normally returned repair result SHA256>",
  "repairLogSha256": "<original repair log SHA256>",
  "reviewerResultSha256": "<original BLOCKED reviewer result SHA256>",
  "reviewerLogSha256": "<original reviewer log SHA256>",
  "producerReviewSha256": "<same original qa/production-review.json SHA256>",
  "evidenceSha256": {"<every current owned project artifact absolute path>": "<SHA256>"},
  "authorizationSha256": "<current standing authorization SHA256>",
  "settingsSha256": "<current settings SHA256>",
  "artistFocusSha256": "<unchanged bound owner focus SHA256>",
  "originalGrantSeconds": 2100,
  "elapsedRepairWorkerSeconds": "<exact measured number, not a string>",
  "remainingRepairWorkerSeconds": 1513,
  "allowedFrameRange": [774, 939],
  "maximumCorrections": 1,
  "requestSameAttemptCorrection": true,
  "allowPublication": false,
  "qualityExceptionUsed": false,
  "requiresFreshProducerQA": true,
  "requiresIndependentReview": true,
  "nativeWordTimingEvidence": {"path": "<retained unprompted old-export ASR>", "sha256": "<SHA256>"},
  "correctionRendererEvidence": {"path": "<private run-scoped prepared renderer manifest>", "sha256": "<SHA256>"}
}
```

Bind it with the controller action and the two matching CLI arguments:

```text
python3 scripts/control.py request-post-review-correction --run-id 20261008T064505Z --post-review-correction-request <exact registered absolute request path>
```

Binding takes producer, publisher, archive and maintenance locks. It requires
stopped project processes, immutable original history, unchanged partial owner
authority/runtime/candidate proof and no upload, slot, Story or archive evidence.
It writes a separate private audit and queues the request; it launches no worker
and adds no attempt, grant or release authority.

The next canonical `produce` invocation preserves independent byte copies of
the failed export, full prior QA/output/scripts and mutable JSON under
`runs/20261008T064505Z/post-review-correction-preserved/`, retaining original
relative paths. The reservation is durable before preservation or launch.
The same existing producer service runs the correction worker and supplies the
canonical ownership, preserved directory and bounded deadline environment to
the exact prepared renderer. The manifest binds the real command, helper
bytes, planned JSON and preparation evidence; it claims preparation only.
The earlier technical candidate and its original timestamps remain unchanged.

The allowed semantic changes are deliberately small:

- Keep every original shot ID, source, source clock, frame boundary, native
  window, `src`, `preRange`, `mediaTrimBefore` and static crop unchanged. Only
  `s08` and `s09` gain the exact `nativeCropTrack` returned by the controller;
  their reason text may describe the actual performer reframe.
- Replace only output-clock JPEG frames 774–938, using the same advancing
  original source at natural speed. The first 774 JPEG bytes remain exact.
  Update the real 939-frame input map. Raw footage, narration, sealed map,
  final audio mix, typography and composition/render components remain fixed.
- Remove only the last native `Well` token. The three remaining tokens use
  unprompted supported core timings 30.660–30.720, 30.720–30.900 and
  30.900–31.080 seconds. Their page runs 30.620–31.130 with the original
  font 64, Y1280, gold style and one line. The three confidence values must
  equal the probabilities in the same immutable unprompted word evidence.
  All earlier captions remain exact.
- Remove only `Well,` from the two post descriptions. Preserve title, tags,
  source credits, other text and claims. Keep the native audio unchanged.

Fresh QA scripts and current-export artifacts may be produced; source/design
inputs and original controller history cannot be edited. The bound old-export
ASR file remains byte-identical; fresh ASR uses another filename. Never run the
old slow renderer or unchanged `final-pipeline.py`, which would recreate the
failed framing. The canonical prepared helper provides the corrected render.

Before and after a fresh independent review, the controller rechecks request,
audit, attempt counts, history, authority, source/runtime bytes, preserved
failure, allowed edits and current-export handoff. A new export hash must pass
every producer QA check, actual image inspection, a separately named new
independent review and the unchanged release gate. Only then does the run
become `READY` for the existing publisher. Existing daily caps, spacing, missed
slots and immediate-only verified-US publication rules remain in force.

This action adds no scheduler and cannot be replayed, renewed or converted to
an ordinary repair/resume. Failure remains truthful and preserves all records.

## Review-only recovery of the completed correction

The first correction returned `READY_FOR_REVIEW` with export
`8e21a7185a2dc365e6709f7d53ee3c88c22deb03bf19ae25a3ea3175c0a90c63`.
The coordinator held before independent review because its preservation check
incorrectly rejected four zero-byte historical QA logs. Such files are valid
only when their exact inventory entry binds SHA256 of empty bytes and they are
canonical owned regular 0600 files with one link. Nonempty files retain their
64 MiB bound. Unknown files, aliases, symlinks and changed bytes remain held.

The existing generic saved-handoff recovery requires a real worker timeout.
It cannot be used here. A distinct `request-post-review-correction-review`
action admits only the exact preservation failure after this normally returned
producer result. It preserves the original finished failed correction
reservation byte-for-byte as JSON content and creates a separate review-only
audit/reservation. It launches no producer or renderer, allocates no worker
grant or attempt, and runs only the previously unstarted independent review
within its original twenty-minute allowance.

The private 0600 singleton owner file is exactly
`state/post-review-correction-review-requests/20261008T064505Z.json`.
Its exact fields are `schemaVersion:1`,
`kind:"owner_post_review_correction_review"`, `authorized:true`, exact `runId`
and absolute `projectPath`, and
`exactUserInstruction:"bro just post it this is taking a lot of time"`.
`requestedAt` and `expiresAt` must be fresh zoned timestamps; expiry is at most
twelve hours later and cannot exceed the original correction request expiry.
The remaining fields are:

- `runSha256`, `correctionRequestSha256`, `correctionAuditSha256`,
  `correctionReservationSha256`, `correctionResultSha256`,
  `correctionLogSha256`, `videoSha256`, full `handoffEvidenceSha256`,
  `authorizationSha256` and `settingsSha256`.
- `maximumReviews:1`, `maximumReviewSeconds:1200`,
  `requiresIndependentReview:true`, and `allowProduction`, `allowRender`,
  `allowPublication`, `qualityExceptionUsed` all false.

`correctionReservationSha256` uses the controller's `_post_review_json_sha`
canonical JSON serialization of the unchanged failed reservation.
`handoffEvidenceSha256` is the complete `_post_review_correction_handoff`
map. This narrow adapter accepts the retained delivery's exact project basename
only when its absolute video/cover, new hash, full original authority/source
bindings and all other handoff checks identify this exact project. A conflicting
`projectPath` is held. Generic handoff behavior is unchanged.

Before admission, launch and completion, the controller verifies the original
request/audit, consumed repair budget, result/log, immutable source/runtime,
allowed crop/caption/metadata changes, preserved failure and entire current
producer handoff. The new independent review uses the unique
`post-review-correction-recovery` label and canonical service phase. Old review
bytes remain preserved; a current PASS and unchanged release gate are mandatory.
The review request, audit and separate reservation cannot be replayed. The
original failed correction reservation remains failed and unchanged.
