# Owner-requested Ringo technical completion — 8 October 2026

The owner's exact instruction is “post it man why taking so much time”. This
authorizes necessary completion of the retained reel; it does not waive quality
or reset an automated attempt. This action supports only run
`20261007T111501Z` and its original
`remotion-auto-beatles-ringo-elvis-shake-20261007T111501Z` project.

The ordinary repair returned `BLOCKED` normally, with failed video timestamps and
unfinished producer QA. It was not interrupted. Therefore the existing repair
continuation and timeout handoff paths cannot be used. The current failed export
is `87ca3148d54257a84807d12d81cf103643fd106b5c4ad71f7ea4f282b08867e7`;
the original playable input is
`4bb8f410b60ffface455ea401967cc7e2fe5c57f3063a4042c7ad13079d30d2a`.

## Request and reservation

An operator creates a private, singly linked `0600` file using `O_EXCL` at
`state/owner-completion-requests/20261007T111501Z.json`. It must contain exactly:

```json
{
  "schemaVersion": 1,
  "kind": "owner_same_project_completion",
  "authorized": true,
  "runId": "20261007T111501Z",
  "projectPath": "<exact absolute retained project path>",
  "exactUserInstruction": "post it man why taking so much time",
  "requestedAt": "<actual owner request UTC time>",
  "expiresAt": "<UTC time no more than 12 hours after requestedAt>",
  "runSha256": "<current original BLOCKED run.json SHA256>",
  "repairResultSha256": "<normal BLOCKED repair-result.json SHA256>",
  "deliverySha256": "<current BLOCKED delivery.json SHA256>",
  "videoSha256": "87ca3148d54257a84807d12d81cf103643fd106b5c4ad71f7ea4f282b08867e7",
  "evidenceSha256": {},
  "immutableInputsSha256": {},
  "historicalRecordsSha256": {},
  "settingsSha256": "<settings.json SHA256>",
  "authorizationSha256": "<authorization.json SHA256>",
  "artistFocusSha256": "<current owner-artist-focus.json SHA256>",
  "maximumCompletions": 1,
  "maximumWorkerSeconds": 2700,
  "allowNewTopic": false,
  "allowPublication": false,
  "qualityExceptionUsed": false
}
```

Populate the three maps using the coordinator's read-only helpers
`_blocked_project_evidence(project)`,
`_owner_completion_immutable_inputs(project)`, and
`_owner_completion_history(run_folder)`. These include exact source/audio,
composition, current QA, prior exports, the pre-audited encoder recipe, and
original producer/repair records. A pre-reservation technical code patch is
included in those hashes. No project edits may occur after this request is bound
and before its producer reservation.

Run only the existing coordinator:

```bash
python3 reel-autopilot/scripts/control.py request-owner-completion \
  --run-id 20261007T111501Z \
  --completion-request /home/codexmobile/Documents/Codex/2026-07-10/update-yourself/reel-autopilot/state/owner-completion-requests/20261007T111501Z.json
```

This action acquires canonical producer, publisher, archive and maintenance
guards, verifies stopped project processes, disk headroom, current scope and all
hashes, writes an immutable `0600` audit with `O_EXCL`, then queues
`ownerCompletionRequested=true`. It starts no worker and permits no publication.
Any unknown sidecar, prior reservation or partial audit requires reconciliation;
rebinding a request cannot replay it.

## Existing producer service

The existing `fls-autopilot-produce.service` consumes this pending request before
selecting a new topic or checking the daily new-production cap. Consumption
rechecks all audit/request hashes and acquires publisher/archive/maintenance
guards while it durably reserves `ownerCompletionAttempts=1`, preserves
`productionAttempt=1` and `repairAttempts=1`, and copies the failed export to
`output/reel-before-owner-completion.mp4`. The reservation precedes every project
mutation and worker launch. No new production run, automatic repair grant,
service, timer, or scheduler is created.

One bounded 45-minute worker uses the pre-audited full single-CFR encoding recipe
and runs current-export technical, pacing, sync, music, browser/caption, speech
and actual image-inspection checks sequentially. Immutable composition, sources,
audio, encoder recipe and original producer/repair history may not change.
The worker supplies producer evidence only; it cannot create an independent
review or publish.

A complete producer handoff then goes to the existing independent reviewer for
at most 20 minutes under label `owner-completion`. Fresh reviewer identity,
review time, export hash and the ordinary release gate are mandatory. A PASS is
insufficient if the bound producer artifacts changed during review. Only a
complete fresh review and `READY_TO_PUBLISH` gate can produce `READY`.

Failures, launch errors and service interruptions consume the one owner
completion and remain `BLOCKED`; they never reset repair counts, renew its
deadline, replay a worker or manufacture a timeout. Original run and failure
history remain in the immutable audit. `qualityExceptionUsed=false` and
`publicationAuthorizedByCompletion=false` stay explicit throughout.

The canonical publisher still owns proxy verification, immediate owner requests,
daily publication limits, minimum gaps, remote reconciliation, Reel/Short/Story
receipts and duplicate prevention. The completion itself does not post.
