# Persistent owner artist focus

The existing coordinator supports an artist-only editorial constraint until the
owner changes it. It creates no new scheduler and changes no slots, queue target,
daily cap, production/repair budget, US route or independent release gate.
Analytics recommendations cannot replace the constrained artist.

Activation is a protected regular locally owned file at
`state/owner-artist-focus.json`, at most 32 KiB and not group/world writable.
Required fields are `schemaVersion: 1`, `kind: owner_artist_focus`,
`authorized: true`, `id`, `artist`, `requestedAt`, `exactUserInstruction`,
`briefPath` and lowercase SHA256 `briefSha256`. The requested timestamp must be
aware and no later than now. No `expiresAt` is allowed. The nonempty UTF-8 brief
must be a protected regular file under `requests/`, at most 32 KiB. Both paths
reject symlinks; any malformed input or changed brief fails closed. The operator
replaces or removes the selection input only following owner direction; the
coordinator never clears it automatically.

New runs bind `artistFocus`, including the original source/brief hashes. Workers
receive the full verified brief and exact artist. A matching explicit request
keeps its usual priority and existing target-plus-one rule; a matching daily
focus can add specificity. Neither may substitute a different artist. A
conflicting pending request stays unconsumed, and an unsupported scope allocates
no worker or attempt. Persistent focus alone never expands a full queue.

Independent review checks the exact topic artist and original bound brief,
including the actual story/script requirements. It reads that immutable brief
again and verifies its hash, without depending on later changes to the live
selection file. Historical run bindings, QA and media are never rewritten.

Before any new ordinary, immediate or owner publication reservation, the
publisher checks the active constraint against the topic handoff. Wrong-artist
READY items stay unchanged and report `ARTIST_FOCUS_HELD`; a later eligible READY
item can still be selected. Pending owner publication requests stay pending.
Already PUBLISHING or public items retain their original reconciliation path and
Stories behavior. All quality, source, authorization, timing and US route checks
remain mandatory. Saved same-run repair/resume paths also check the current artist
constraint before launching another worker.

Read-only status exposes the active binding, eligible READY count, ineligible
READY run IDs and `editorialDeferredCount`. Operator-deferred projects are retained
outside the producer queue, with their original media and review preserved.
