# Explicit immediate publication of a reviewed reel

`control.py post-now --run-id ID --immediate-request PATH` publishes the exact
READY reel when the owner explicitly requests "post now". Ordinary timers and
their slots remain unchanged. This is timing approval, with no review exception.

The exact instruction `Make next release viral properly and release` is also
supported for its own completed owner production request. Its timing file must
preserve that complete quote, include an exact copy of the run's
`productionRequest` binding, and explicitly set
`overrideMinimumGapForThisRun: false`. The binding contains `id`, `artist`,
`briefPath`, `briefSha256`, `requestedAt`, `exactUserInstruction`, `runId` and
`reservedAt`; each must also match the canonical production queue entry, whose
status must be `COMPLETED_READY`. The nested binding preserves the owner's
original request time. The timing file's top-level `requestedAt` records when
the exact reviewed artifacts were registered for immediate release. Original
request, reservation, completion and timing registration timestamps must be
timezone-aware, in that order and not in the future. The original protected brief must
still match its hash. A different phrase, incomplete request, changed binding or
brief, or a spacing exception fails closed. A timing request carrying this
production binding cannot be relabeled `post now`.

One shared read-only validator checks this branch before reservation, during
publisher preparation and again for a reserved preflight continuation. The
publisher records the actual owner quote and production binding in authorization
and seals the brief hash with the approved evidence. Receipts preserve the actual
quote. The existing maximum two-hour timing-request lifetime starts at that
artifact-bound timing registration; the nested original owner timestamp remains
unchanged. This adds no request-reset or automatic renewal path. An expired
timing request can use the ordinary authorized slot path, subject to all its
existing release checks. No production worker creates timing approvals.

The coordinator requires the registered owner-only 0600 request under
`state/immediate-publication-requests/ID.json`. It binds the exact run, project,
export, cover, delivery, metadata, independent PASS and standing authorization.
The request must be current and expires within two hours. A fresh complete gate
is required before reservation. Published, blocked, active-production or
ambiguous-upload runs are ineligible.

The canonical publisher lock, daily ceiling, platform cooldown,
fresh US proxy/account/inventory preflight, one-upload-per-platform rule and
Facebook Stories are retained. A prior ledger entry is allowed only for the
exact hash-verified zero-network preupload recovery. The prior slot remains in
history. Other existing reservations require reconciliation without uploading.

The publisher rereads and seals the exact timing request into API input checks;
changing it after reservation stops subsequent mutations. Publication reserves
the run and ledger before API actions. Any failure becomes PUBLICATION_HELD;
calling again cannot blindly reupload. The final receipt distinguishes
`explicit_owner_timing`, independent PASS and `qualityExceptionUsed:false`.

The ordinary minimum gap also remains unless the owner's current direct
"post now" request includes the protected, exact-reel boolean
`overrideMinimumGapForThisRun:true`. This is one-time timing approval, not a
change to the automated posting policy. Missing or false retains the gap;
non-boolean values are rejected. The coordinator records the previous
publication time, elapsed gap, configured minimum and exact request hash before
uploading. Publisher input seals and the final receipt retain this approval and
audit. Daily ceilings, platform cooldowns and every quality and duplicate check
remain mandatory even with this timing override. Ordinary timer invocations
never use the override or discover these request files automatically.

Both asset preparation and remote-cover comparison resolve project-relative
paths against the project. The 4 October regression uses Eddie's exact
absolute-video/relative-cover shape and a real gradient image compared from a
foreign coordinator directory. Nineteen immediate-publication tests and 194
coordinator tests passed without contacting accounts.
