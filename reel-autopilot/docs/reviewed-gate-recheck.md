# Reviewed Ringo validator recheck

`control.py owner-recheck-gate --run-id 20261007T111501Z
--gate-recheck-request PATH` handles one validator-only defect after the already
consumed owner completion returned a genuine independent PASS. It does not
replay production, reset attempts, launch a reviewer, or publish.

The registered request is
`state/owner-gate-recheck-requests/20261007T111501Z.json`, mode 0600, singly linked,
owned locally and bounded to 2 MiB. Its exact fields are `schemaVersion=1`,
`kind=owner_reviewed_gate_recheck`, `authorized=true`, `runId`, `projectPath`,
`exactUserInstruction`, `requestedAt`, `expiresAt`, `runSha256`, `gateSha256`,
`reviewerSha256`, `reviewSha256`, `validatorSha256`, `settingsSha256`,
`authorizationSha256`, `handoffEvidenceSha256`,
`repairKind=ordinary_native_speech_shot_accounting_v1`, `maximumRechecks=1`,
`allowNewTopic=false`, `allowProduction=false`, `allowReview=false`,
`allowPublication=false`, and `qualityExceptionUsed=false`. The instruction and
time window must match the original hash-bound owner completion request exactly;
the recheck cannot renew it. The handoff map is the full current
`_review_handoff_evidence` result, including the blocked gate and current review.

The action is restricted to export
`58f40b5300c61a8b9af65b8b94ff5343fed3a93f64061ef9d571acddb620e5ec`,
with production, repair and completion counts all exactly one. The prior
completion must be finished with outcome `failed` and an inactive producer phase.
The only original blocked reason may be `SHOT_PACING_METRICS` with detail
`maximumOrdinaryShotSeconds counts nominal segments instead of actual views`.
The genuine independent result must equal the current PASS, name the exact
owner-completion reviewer, bind the current export, have no unresolved issues,
and fall within the completed review window.

All original owner authorization, audit, immutable source/composition/audio
inputs, producer/repair history, completed worker/reviewer records and completed
handoff are rechecked. Only generated review and gate files are excluded from
comparison with the producer's original handoff map. Current source accounting
must explicitly treat native interview speech as ordinary views, and every
previously inspected actual view must already fit 2.8 seconds. There is no
numeric-tolerance waiver or new editorial permission.

Producer, publisher, archive and maintenance locks are held together. All four
canonical services must be inactive or failed with PID 0; the existing process
inspection must also prove project workers/helpers stopped. Upload, Story,
publication reservation or archive evidence rejects this action.

Before validation, exact original run, blocked gate, recheck request, repaired
validator, original owner request and audit bytes are preserved as exclusively
created mode-0600 files in `runs/RUN/owner-gate-recheck-history/`, together with
the audit and input hashes. `gateRecheckReservation.status=STARTED` is persisted
before calling the entire real validator once with its default media inspector,
including strict whole-file decoding and current-export frame checks.

Before committing, all hashes, handoff evidence, historical records, original
request and process/service proofs are checked again. Only a full current
`READY_TO_PUBLISH` result may replace the blocked gate and set the run `READY`.
The original owner completion outcome and attempt counts remain unchanged;
`gateRecheckReservation` records the distinct result. A failed check records
`HELD`, keeps the old blocked gate, and consumes the recheck. Any existing
reservation or history requires reconciliation, never an automatic retry.

Publication remains a separate canonical coordinator action with full quality,
US route, duplicate and owner timing checks.
