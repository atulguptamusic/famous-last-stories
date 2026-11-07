# A fresh owner instruction after the consumed v1 failure

`owner-renew-preflight --run-id RUN_ID --renewal-request REGISTERED_REQUEST`
is a separate operator-only action. It cannot reuse or reset the consumed
`continue-preflight` action. No timer or producer invokes it.

The new private, singly linked mode0600 request lives at
`state/owner-preflight-renewals/RUN_ID.json`. It must record the later exact
owner instruction `Bro post`, after the finished v1 failure, and have a bounded
valid lifetime. It binds the complete current run hash, the exact existing
ledger entry, all ten current preparation files, all six current scripts, the
unchanged v1 marker/audit, original prepared approval and timing request,
standing authorization, exact reviewed assets and v2 repair version.

`ledgerEntrySha256` uses SHA256 of `json.dumps(entry, sort_keys=True,
separators=(',', ':')).encode()` with the standard ASCII escaping default.

Only the known zero-upload v1 page46 HTTP500/code1 inventory failure is eligible.
The failure must follow the authenticated preserved log prefix and have a
verified US route. Any upload attempt, receipt, completed preflight, Story
evidence, active helper, changed history/account/input or unknown artifact
blocks renewal. Independent `PASS`, fresh full gates, artist focus, cap,
spacing and cooldown remain mandatory. Both the fresh request and the original
prepared timing request must still be valid after local checks.

Only `complete_ids_then_metadata_100_v2` may replace the scanner. Current code
must match the v1 audit's after hashes, and all five other generated scripts
must remain byte identical. A private immutable audit preserves the current
failed preparation and v1 scanner. A distinct one-use `ownerPreflightRenewal`
marker is written before any fresh network read, without changing the old
`preflightContinuation`, original slot/start or reservation count.

The prepared pipeline performs fresh complete US account and duplicate checks
before any platform mutation. Final verification retains the original approval
and adds the new owner's exact timing authorization to the local receipt. No
preview approval or quality exception is claimed. A subsequent failure or
interruption consumes the renewal; the same request cannot be replayed.
