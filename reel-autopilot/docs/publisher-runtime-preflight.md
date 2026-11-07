# Publisher startup and evidence reporting

The coordinator calls `pre_reservation_runtime(project)` under its existing
publisher lock, after eligibility/release checks and before writing a publication
reservation. The helper returns a dictionary with `status: PASS` or raises a
bounded `RuntimeError`. A failure returns `PUBLISHER_RUNTIME_HELD` while retaining
the READY or owner-held run, its ledger and the queued owner request. No upload is
started, and the failed check consumes no publication slot or spacing.

The helper reads local preparation inputs, checks confined video/cover paths and
safe writable directories, rejects existing upload attempts/receipts, compiles
the future cloned publisher and its shared helpers in memory, checks FFmpeg
executables, and imports the required Python packages with bytecode writing
disabled. It does not execute publisher/route helpers, read credentials, probe
the network, write project files or change services. The existing authenticated
US-route, account, duplicate and platform preflight still runs before upload.

Future cloned publishers seal the generated `publish/authorization.json` hash in
their asset guard. Their exclusive upload-attempt records derive authorization
provenance from that sealed input: standing autonomous authorization, an explicit
owner timing request with independent PASS, or an explicit owner quality
exception retaining the blocked review and no listening claim. They do not claim
that an autonomous reel was previewed or individually approved. Existing
templates, uploads and historical receipts are left intact.

Future verification, metadata and final receipts include
`facebookCopyrightCheck`. `NO_MATCHES_REPORTED` requires an explicitly complete
check with `matches_found: false`; a missing, incomplete or malformed result is
`UNKNOWN`. An explicit match remains rejected by the existing publisher checks.
Verification preserves an observed match and holds completion; a later response
with a missing field cannot erase that earlier evidence or create a success
receipt. Reconcile the existing upload rather than creating another copy.
Verified public/processed publication does not imply copyright clearance.
