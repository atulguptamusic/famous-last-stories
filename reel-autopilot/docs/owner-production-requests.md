# Explicit owner production requests

The existing VPS coordinator can prioritize an artist and a verified editorial
brief requested in the owner chat. This is a selection input to the original
producer; it is not another worker or schedule.

Use `state/user-production-requests.json` with `schemaVersion: 1` and a
`requests` array. Each pending request contains `id`, `artist`, `briefPath`,
`briefSha256`, `requestedAt`, `exactUserInstruction`, and `status: PENDING`.
The UTF-8 brief must be a regular locally owned file under `requests/`, without
a symlink in its path, no group/world write access, and at most 32 KiB.

The producer honors enabled state, disk reserve, and daily attempt bounds
before selecting the oldest pending request. It checks the complete request
and brief hash before allowing an explicit owner request to prepare one extra
reel when the queue is exactly at its configured target. Ordinary production
keeps the target of two, and a queue already at target plus one defers further
requests. The existing producer lock still allows only one worker, and ready
reels are neither cleared nor demoted. The producer reserves one run in the
request queue before launching, and passes the
exact artist and complete brief to the worker. Source, provenance, edit,
independent review, release, route, publishing, and Stories gates still apply.
Saved continuations for other reels keep their original checkpoints and budgets.

The producer checks the requested artist in the topic handoff and the independent
reviewer receives the request binding and brief path/hash. A finished request is
recorded as `COMPLETED_READY` or `BLOCKED`. Completion means release-ready, not
that publication has happened.

A `RESERVED` or `BLOCKED` request is never automatically reset to `PENDING` or
assigned a new run. If the coordinator stops between queue reservation and the
first run record, an operator must audit the reserved ID and reconcile that
same run. Existing resume APIs require a run record. Do not invent a replacement
request to bypass this boundary.

Validation on 3 October 2026: 18 focused request cases and 123 coordinator cases
passed, covering guards, exact artist, hash failure, preserved continuations,
reservation crashes, publishing, and Stories. No production timer or platform
schedule changed.

Validation on 4 October 2026: 20 focused request cases and 204 coordinator
cases passed after adding the bounded owner-request queue exception. These
offline cases cover the ordinary full queue, one extra owner-requested reel,
deferral at target plus one, invalid briefs, and preserved disk, lock and daily
guards. No live request or production service was started during validation.
