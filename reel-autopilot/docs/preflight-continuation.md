# One continuation after a proved read-only interruption

`continue-preflight --run-id RUN_ID --immediate-request REGISTERED_REQUEST`
is an operator-only canonical publisher action. No recurring timer or producer
invokes it. Run it in a durable, bounded oneshot service with control-group
termination; do not leave the upload coordinator attached to an interactive
tool process. The canonical publisher lock owns the complete operation.

Eligibility requires the existing protected owner timing request to remain
valid, independent review to remain `PASS`, and fresh full release checks to
pass. The stopped preflight reconciliation audit, exact reservation and ledger
entry, every preparation file and reviewed input must remain unchanged. Any
upload attempt, receipt, Story evidence, active helper, changed account,
cooldown, excess daily cap or unsupported artist focus blocks continuation.
The reserved eighth entry is counted once; this action cannot reserve a ninth.

Only the exact `complete_ids_then_metadata_v1` inventory repair is supported.
The action regenerates the canonical scripts in memory and verifies that all
five other prepared scripts are byte-for-byte identical. It can replace only
the inventory scanner. The immutable private audit records before/after code
hashes, the canonical publisher hash, repair version, fresh gate, exact timing
request and preserved original preparation/scanner files.

The one-use continuation is durably recorded before any fresh network read.
It preserves the original run slot and publication start, reuses the same
ledger reservation, and calls `publish_prepared`; it never calls `prepare` or
marks the run `READY`. A new complete US account/inventory duplicate check must
pass before the existing one-upload-per-platform pipeline can mutate either
account. The ordinary verification, metadata, covers and Story checks remain.

Every subsequent failure or ambiguous outcome consumes this continuation.
Neither automatic retry nor a second invocation is allowed. Reconcile the
existing receipt or hold instead. At completion, the original reservation
remains in the audit while the ledger uses the actual completion time for
spacing. This action does not reset the earlier one-recovery limit, change
schedules, waive quality gates or authorize another platform container.
