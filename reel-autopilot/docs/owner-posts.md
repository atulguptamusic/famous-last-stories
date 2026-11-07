# Explicit owner publication of the Prince preview

The owner requested “post it na” after the exact Prince/Lenny preview was
displayed and the independent reviewer’s audio-input limitation was disclosed.
This permits publication of that cut. It does not establish that anyone listened
or that the disputed speech/music checks passed.

The ordinary producer, independent reviewer and scheduled publisher retain their
existing release requirements. They cannot consume an owner exception.

The coordinator’s `owner-post` action accepts only the protected 0600 approval
at `state/owner-publication-approvals/<runId>.json`. The approval seals the video,
cover, delivery, metadata, blocked independent review and standing authorization.
It expires after 24 hours and accepts only the two exact audio-capability holds
disclosed for this Prince cut. Every objective release check still runs. The
original blocked review remains unchanged; the separate owner gate records the
exception and does not claim listening approval.

Publication retains the canonical publisher lock, daily ceiling, spacing,
cooldown, fixed US route, fresh account/duplicate checks and one-upload receipts.
It publishes immediately upon the explicit instruction, never as a Facebook
scheduled post. Facebook Stories follow verified Reel publication under the
existing Story authorization. An existing ledger reservation, attempt or
receipt prevents another upload; reconcile known IDs instead.

This is a one-cut owner approval. Production workers must not create these
approval records, clear blocked reviews, or use this path for future reels.

## One exact owner request through the existing minute timer

The existing publisher timer can consume a separately protected request for
run `20261004T151953Z` and the exact Ringo project. This creates no scheduler or
producer. A loose owner approval is still never consumed by the timer. The
coordinator's exact video hash must be sealed after the current repair's
independent review; an empty hash deliberately disables queued release.

For this request, the owner said "post" after the original preview and the
disclosed audio-perception limitation. Objective visual repairs may follow
within that publishing instruction while preserving the exact approved
soundtrack, narration and runtime. The approval records the displayed preview
hash, the unchanged audio-mix hash and the corrected export hash; it must not
claim that the corrected MP4 was displayed before the instruction. A fresh
independent review must seal the corrected visuals before queued release.

Use `state/owner-publication-requests/20261004T151953Z.json`, a regular locally
owned 0600 file with one hard link and no symlink in its path. Its exact schema
is `schemaVersion: 1`, `kind: owner_publication_request`, `authorized: true`,
`status: PENDING`, the exact `runId`, absolute exact `projectPath`, sealed
`videoSha256`, `userInstruction: post`, absolute registered `approvalPath`,
`approvalSha256`, and timezone-aware `requestedAt`/`expiresAt`. The request
must already be valid and expire within 24 hours of its request time. Unknown
fields, other cuts, other instructions, changed approvals and expired requests
fail closed. Enqueue only after the exact run, owner review and approval have
been sealed; production workers must not create this record.

The minute publisher holds its existing publisher lock while checking the
request and calling the same owner-post body. A valid pending request has
priority over ordinary READY reels while waiting for the minimum publication
gap, cooldown or daily ceiling. Those guards are never overridden. The
pending request remains unchanged while waiting. Only the independently
validated owner gate may release the requested export, with one durable
publication reservation before any platform mutation and the normal US route,
duplicate checks, receipts and supplementary Stories.

Terminal results are sealed under `state/owner-publication-results/<runId>.json`;
the request becomes `CONSUMED` after a publication reservation, or `HELD` after
a preflight failure. A crash after reservation cannot allocate another upload.
Malformed or expired markers produce durable
`state/owner-publication-request-held.json` evidence. An unchanged held marker
is skipped on later ticks, so this one reel's hold does not become a global
publication pause. A changed marker is checked again. Terminal HELD records
remain held until an operator explicitly reconciles them; they are never
automatically reset or retried. The ordinary queue proceeds on later ticks.
