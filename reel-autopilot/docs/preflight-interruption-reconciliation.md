# Record a stopped read-only preflight

`python3 scripts/control.py reconcile-preflight --run-id RUN_ID` is a local,
operator-only status correction. It changes an abandoned `PUBLISHING` record
to `PUBLICATION_HELD` when the exact project's preflight children have stopped
and a fresh, known Facebook inventory read failure is durably recorded.

The command acquires the canonical publisher lock and inspects the same-user
process table twice. It requires the exact existing reservation, matching
authorization and sealed inputs, a verified US trace, and no upload attempt,
receipt, completed preflight, unknown publication artifact or Story evidence.
If one earlier read-only recovery occurred, its preserved trace must still
match and the current failure must be a separate appended trace after the
current reservation. Unreadable, ambiguous or still-running evidence causes the
command to refuse without changing the run or reservation.

The audit preserves the original run, ledger and every preparation file hash.
The existing reservation time, slot, recovery history and preparation files
remain unchanged. Only the run and existing ledger entry receive a held status
and the new audit reference. The command performs no network action, invokes
no publisher and authorizes no retry. It never marks a reel `READY`, creates a
new reservation, changes schedules or grants another read-only recovery.

The existing `recover-preflight` one-recovery restriction remains in force.
An API attempt or partial publication requires its own receipt reconciliation;
this command cannot be used for it.
