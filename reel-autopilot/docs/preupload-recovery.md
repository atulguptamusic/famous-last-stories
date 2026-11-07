# Local preparation holds

The canonical `recover-preupload --run-id <id>` action is an operator audit of
a held local preparation failure. It does not contact accounts or upload.

Recovery requires an inactive `PUBLICATION_HELD` run, one exact ledger
reservation, an absent or completely empty owned publication directory, no
Story evidence, no receipt, owner exception or archive, unchanged reviewed
evidence and authorization, and a fresh complete objective release gate. The
canonical publisher always creates preparation artifacts before its first
network action. Any preparation artifact or upload evidence makes this action
ineligible; reconcile the existing platform attempt instead.

The audit records the original run hash, slot, start time, failure, ledger,
export, cover, gate and publisher hashes. It leaves the old slot consumed and
restores the same exact reviewed reel to READY. A later existing timer performs
fresh identity, complete account inventory/duplicate and verified US-route
checks at its ordinary due slot. Recovery never creates a catch-up slot or
clears a partial upload. Publication reserves the current ledger time/slot
before platform mutations and retains prior aborted-attempt history.

On 4 October 2026, this action was added for the Eddie/Les Paul run's empty
preparation failure: a valid relative cover path had been resolved against the
service directory. The publisher now resolves both assets relative to their
project and reports descriptive errors. Ten asset-path and fourteen recovery
tests use isolated local fixtures and never contact accounts.

The failed Oasis pacing review remains separate. Used production/repair
allowances are not reset by publication recovery.
