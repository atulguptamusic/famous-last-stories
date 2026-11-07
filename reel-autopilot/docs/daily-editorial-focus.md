# Owner daily editorial focus

The existing producer can apply a hash-bound artist and editorial brief to
ordinary new runs selected during one exact Asia/Kolkata calendar day. This
selection input does not change the publishing timezone, slots, queue target,
daily attempt limit, worker budgets, review or release gates.

The operator activates `state/daily-editorial-focus.json` as a regular locally
owned file with no group/world write access (0600 recommended), at most 32 KiB.
Required fields are `schemaVersion: 1`, `kind: owner_daily_editorial_focus`,
`authorized: true`, `id`, `artist`, `displayTimezone: Asia/Kolkata`, `dateLocal`,
`startsAt`, `expiresAt`, `requestedAt`, `exactUserInstruction`, `briefPath`, and
`briefSha256`. The UTF-8 nonempty brief is a protected locally owned regular
file under `requests/`, at most 32 KiB; its SHA256 must match. Symlink paths are
rejected for both files.

`startsAt` and `expiresAt` must equal midnight at the beginning and end of
`dateLocal` in Asia/Kolkata. UTC-equivalent or explicit local-offset timestamps
are accepted. For 5 October 2026, the window is
`2026-10-04T18:30:00Z` through, but excluding, `2026-10-05T18:30:00Z`.
`requestedAt` must be inside that day and no later than the current time.
Malformed focus identity, window or hash format is held before production
selection. A structurally valid expired focus is ignored before reading its
obsolete brief, so a changed or missing historical brief cannot hold tomorrow's
ordinary queue. The controller does not delete focus or carry its date forward.
Active selection and review of bound runs still require exact brief integrity.

Validation and selection occur under the existing producer lock. Focus alone
does not allow a third queued reel. A valid explicit pending production request
keeps priority and its existing one-extra-reel queue exception. Saved same-run
continuations retain their existing budgets and scope. The focus input is not
consumed or rewritten by production and never rebinds existing runs.

A newly selected focused run records `editorialFocus`, including the focus
source path/SHA256, artist, date/window, and brief path/SHA256. The worker receives
the complete verified brief. Its topic handoff must contain the exact artist;
the independent reviewer receives the bound scope and freshly hash-checked
brief. Expiry prevents selection of another focused run, while an already
reserved run may finish and be reviewed after expiry using its original brief.
Review does not depend on the mutable current focus file. Altering a bound
brief holds that run under the existing repair/review bounds.

This feature never starts a second worker or timer, bypasses any gate, modifies
past media or publications, or activates a live focus on its own.

Validation on 5 October 2026: 14 focused cases and 228 coordinator cases passed
offline, including exact IST dates, expiry with an unavailable obsolete brief,
protected paths and hashes, artist enforcement, unchanged queue/disk/attempt
guards, explicit-request priority, and review after expiry.
