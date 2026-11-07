# Persistent artist mix

The owner may authorize a persistent set of artists without changing queue,
worker, review or publication limits. Schema 1 remains the exact single-artist
contract for existing and historical runs.

New coordinators prefer the protected `state/owner-artist-focus-v2.json` sidecar
when it exists. They do not fall back if that file is unsafe or invalid. The
original `state/owner-artist-focus.json` stays byte-identical, allowing a legacy
coordinator already running in memory to finish against its original input.
No automatic migration or second scheduler is involved.

An owner-authorized schema 2 input uses these fields:

```json
{
  "schemaVersion": 2,
  "kind": "owner_artist_focus",
  "authorized": true,
  "id": "owner-queen-beatles-YYYYMMDDTHHMMSSZ",
  "artists": [
    {"artist": "Freddie Mercury", "aliases": ["Queen", "Freddie Mercury / Queen"]},
    {"artist": "The Beatles", "aliases": ["Beatles"]}
  ],
  "selectionPolicy": "round_robin",
  "startingArtist": "Freddie Mercury",
  "selectionSequence": ["Freddie Mercury", "The Beatles", "The Beatles"],
  "requestedAt": "OWNER_REQUEST_TIMESTAMP_WITH_TIMEZONE",
  "exactUserInstruction": "EXACT_OWNER_INSTRUCTION",
  "briefPath": "ABSOLUTE_PROTECTED_PATH_UNDER_REEL_AUTOPILOT_REQUESTS",
  "briefSha256": "SHA256_OF_APPROVED_BRIEF"
}
```

Use the existing protected, atomic write convention. Prepare the immutable
approved brief first, record its hash, and retain an activation audit with the
owner's exact instruction and the unchanged legacy file hash. This file is an
editorial authorization, not a publication override.

The mix contains 2–10 canonical artists. Canonical names and aliases must be
nonempty, free of control characters and unambiguous across the entire mix.
The persistent input has no selected `artist` field and no automatic expiry.
The optional `selectionSequence` contains 2–60 canonical names, includes every
allowed artist, and may repeat names to express a weighted trial. The example
reserves two Freddie and four Beatles runs in six ordinary supported selections.
It does not raise the existing six-release daily ceiling. Omit this field for
ordinary one-per-artist round robin. Aliases are not valid sequence entries.

Under the existing producer lock, each newly reserved run receives one
canonical `artistFocus.artist`. A pending explicit request or active daily
focus takes priority when its artist is a listed canonical name or alias;
`Queen` therefore binds the canonical `Freddie Mercury` group. Otherwise,
the first reservation starts at the first occurrence of `startingArtist`; later
reservations advance from the preceding run's bound `selectionSequenceIndex`
under the same focus-file hash. Explicit or daily selections bind the first
sequence occurrence of their canonical artist. A blocked reservation still
counts, so this never retries a failed attempt or increases its allowance.
Older focus hashes do not influence the new rotation.

The worker receives a single-artist scope and must not substitute the other
listed artist. A shared brief's audio capability hold is scoped to both its
selected canonical artist and focus hash, so a Freddie-specific hold cannot
silently block a Beatles selection. Legacy capability-scope hashes are
unchanged.

Before ordinary mix production, the coordinator checks each candidate's
unchanged capability scope against existing blocked evidence. A held candidate
is skipped without a worker, attempt, hold reset, altered evidence or increased
budget. The chosen binding and read-only readiness include `skippedArtists`,
with each skipped canonical artist, sequence position and original hold. This
keeps later Beatles cycles available when Freddie remains capability-held.
Supported repeated sequence occurrences retain their actual index. Neither
the index nor skip history changes a capability-scope hash.

Explicit requests and daily focus do not substitute another artist when held;
their complete unchanged scope remains held. When every allowed ordinary
candidate is held, `ARTIST_MIX_CAPABILITY_HELD` includes `artistHolds` and an
actionable reason, with `workerStarted: false` and `newProductionAttempts: 0`.
Readiness reports no next artist until a documented capability/evidence issue
is resolved. Historical holds are never reset by rotation.

Live publication and same-run repair checks accept any canonical group in the
current mix. An already-bound Beatles run therefore remains eligible without
rewriting its original focus, brief or hash. Each run's own production and
review checks still enforce its original single selected artist. Exact-run
historical recovery reservations retain their original equality and hash
checks and acquire no new permission from this feature.

`control.py status` is read-only and reports the live mix, the next canonical
artist, and ready reels eligible under the live scope. It never advances the
rotation. Disable the mix only through a separately authorized owner change;
deleting the sidecar would expose the still-retained legacy focus again.
