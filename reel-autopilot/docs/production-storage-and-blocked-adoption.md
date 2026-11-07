# Production storage and exact blocked-project adoption

Production selection now checks the greater of the configured minimum free
space and the enabled private-library disk reserve plus the entire project
budget. With the current settings this is 2,350 MiB before allocating a run.
The read-only readiness result uses the same calculation. An invalid or unsafe
library configuration holds selection without allocating an attempt. Direct
same-run repair and resumed repair check it before consuming their allowance.
For a retained same-project repair, its existing locally owned allocated bytes
are deducted from the project budget; only the remaining allowance is reserved
above the library reserve. Dependencies and symlinks never inflate those bytes,
and an explicit new topic cannot borrow a pending repair's storage budget.
The separate publication startup threshold remains 1,500 MiB.

The production-attempt and publication-day counts retain their configured
America/New_York day. Midnight IST does not reset them. History, slots,
spacing, eight daily publications and the independent release gates are intact.

`adopt-blocked-project` is a local operator recovery for only
`20261007T111501Z`. Its normally returned BLOCKED producer result identifies the
retained Ringo/Elvis project, but the coordinator did not bind that project
because producer QA was incomplete. This action neither treats it as a finished
handoff nor resumes its returned worker. It binds the exact retained project
and requests the existing one bounded 35-minute same-project repair. The
existing producer service then performs that repair and independent review.
No production attempt, repair allowance, worker, READY state, publication,
timing exception or upload is granted by adoption.

The locally owned, singly linked mode-0600 registered request is:

`state/blocked-project-adoptions/20261007T111501Z.json`

Required fields:

- `schemaVersion: 1`, `kind: owner_blocked_project_adoption`, `authorized: true`
- exact `runId`, retained `projectPath`, and `exactUserInstruction`:
  `fix space issue properly make space continue automation try to post more im sleeping complete`
- `requestedAt`, `expiresAt`: current, zoned, at most twelve hours apart
- `runSha256`, `producerResultSha256`, `deliverySha256`, `videoSha256`
- `authorizationSha256`, `artistFocusSha256`
- exact `evidenceSha256` map returned by `_blocked_project_evidence(project)`
- `maximumAdoptions: 1`, `requestSameRunRepair: true`,
  `allowPublication: false`, `qualityExceptionUsed: false`

The action requires the exact original first attempt, zero repairs, the normal
BLOCKED result incorporated by its stopped coordinator, matching current
Beatles focus, current owned source/QA/export hashes, sufficient disk space,
no active worker and no publication, Story, archive or previous recovery
evidence. It acquires the existing producer, publisher and archive locks.

Before changing the run it creates the private, exclusive immutable
`runs/20261007T111501Z/blocked-project-adoption-audit.json`. That preserves the
entire original run and hashes, records that producer QA remains incomplete,
and attests zero worker starts/network actions/API mutations. An existing
audit, even after a crash before binding, prevents replay. The run remains
BLOCKED, preserves every original field, adds the adoption marker, and sets
only its exact project/title/video bindings and `repairRequested: true`.

Operator command, after creating and inspecting the protected request:

```sh
python3 scripts/control.py adopt-blocked-project \
  --run-id 20261007T111501Z \
  --adoption-request /home/codexmobile/Documents/Codex/2026-07-10/update-yourself/reel-autopilot/state/blocked-project-adoptions/20261007T111501Z.json
```

Run the existing `fls-autopilot-produce.service` or let its existing timer pick
up the request. Do not create another producer or reset the twelve-attempt
count. The canonical publisher later requires a genuine independent PASS and
fresh full gate, verified US route and complete account duplicate inventories.
It publishes immediately at an eligible VPS slot and shares the verified reel
to Stories; it never creates Facebook scheduled posts.
