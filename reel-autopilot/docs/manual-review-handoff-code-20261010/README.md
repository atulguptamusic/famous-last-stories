# Manual correction review handoff

This code patch creates no request, producer, render, repair or publication.
The original bound `make next` request remains the authority. A completed local
manual correction may submit its truthful producer handoff for the original
workflow's unused second independent review, once, through `produce.service`.
The existing owner-completion and timeout/interruption paths are unchanged.

The handler admits only an unpublished `BLOCKED` run with the normally returned
`Repair did not finish the same reel` outcome, production attempt 1, repair
attempt 1, inactive canonical repair phase, genuine BLOCKED repair result, and
one retained BLOCKED first independent review. It rejects another review launch,
recovery, archive, publication, changed history, expired request or incomplete
current producer QA. The manual correction ledger records at most900 seconds,
no CLI producer, no additional attempt, no interruption claim and no publication
authority. It preserves the exact failed repair export and source/narration/
audio/caption inputs. This ledger is an operator record, not a claim that a
normally returned worker was interrupted or that a new repair grant exists.

Use a private0600 singly linked request at
`state/manual-review-handoff-requests/<run-id>.json`. The exact request keys are
`scripts/manual_review_handoff.py:KEYS`. No new owner-instruction or `authorized`
field is accepted. Request fields include the existing productionRequestId,
original blocked run/repair/first review hashes, preserved failed export,
manualCorrectionEvidence reference, complete `_review_handoff_evidence` map,
all eight original worker/review records, unchanged settings/authorization
hashes, maximumReviews1, maximumReviewSeconds1200, zero new workers/attempts and
false publication/quality exceptions. The correction ledger requires
`immutableInputsSha256`, including the locked source map, every source and
narration file, final mix and caption pages. Its finishedAt precedes requestedAt
and its startedAt follows the coordinator's original normal-failure updatedAt.

Completion follows the normal finalizer schema: delivery READY_FOR_REVIEW and
current `qa/producer-integrity.json` PASS, matching export, no errors, and exact
delivery/all seven producer-QA hash bindings. No `producerQAComplete` delivery
field is required. Style alone may use
PASS_WITH_USER_APPROVED_CAPTION_EXCEPTION when the existing authorization has
authorized, autonomousCreation, autonomousReview and
goldAnimatedCaptionsPreviouslyAuthorized all true, the normal style contract
passes, and its animation is explicitly the approved compact gold captions.
That status in any other QA role is rejected. The independent reviewer and
ordinary release validator still run unchanged.

The request action acquires producer, publisher, archive and maintenance locks,
checks current data and disk reserves, and writes an exclusive hash-bound audit
and pending marker only. `produce` consumes that marker under the same locks,
durably reserves review slot2 before launch, and invokes the ordinary read-only
reviewer and unchanged validator. READY is written only after both actually
pass on the current export. The exact current producer evidence and original
history are rechecked after review. A timeout, crash, gate hold or launch failure
never restores a review allowance; its durable reservation prevents replay.
The phase guard binds the canonical invocation/PID and1200-second deadline;
ExecStopPost marks a bound failed review. A crash before phase tracking still
leaves the consumed reservation and requires reconciliation rather than retry.

Disk thresholds are unchanged. Pending review accounts for the existing
project rather than a new render. Admission additionally counts project plus
retained run sidecars against the350MiB aggregate limit and reserves2MiB for
review output plus bounded audit/run growth. It rechecks that limit before and
after review. Segment rendering belongs to the separately completed manual
correction and uses RAM; the review-only handler never renders.

After all manual producer checks and genuine image inspections are complete,
the operator can bind the prepared request with:

```sh
python3 scripts/control.py request-manual-review-handoff \
  --run-id <run-id> \
  --manual-review-handoff-request /absolute/state/manual-review-handoff-requests/<run-id>.json
```

The canonical producer service then consumes the pending review. No publisher
is invoked by this action or helper. Standing publication authority and ordinary
publisher scheduling/release gates remain separate.

`control-before.py` preserves the prepatch controller with SHA256
`f52be00a145a4d002e4f8a005c36dd5be99e8ceee8f92320dfe993d7176d8549`.
Only `--ephemeral` was removed from `worker` so native Codex sessions can persist;
the local log policy is unchanged.

Validation:14 new small offline guard tests,119 related existing tests, and
Python compilation. No production artifacts or live workers are used by them.
The finalizer-schema fix also passed a separate read-only check of the actual
1329-file current handoff. The original patch receipt is retained; the separate
`patch-receipt-finalizer-schema-fix.json` records the later source hashes.
