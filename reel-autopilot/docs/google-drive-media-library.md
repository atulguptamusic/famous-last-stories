# Private Google Drive media library

The owner authorized this library on 4 October 2026 using existing paid Google
Drive storage. The private folder is
[Famous Last Stories Media Library](https://drive.google.com/drive/folders/1CI43jG2iUm4W1jpFzrXXzj4bfX5Qv7cv),
inside the existing private reel archive. No sharing permissions were expanded.
The connector does not expose the remaining account quota.

## Production flow

1. The production worker searches `storage/library.py lookup` for an exact
   source/event/passage before acquiring new footage.
2. Known Drive objects are downloaded through the documented connected Drive
   tools into a bounded local cache. Every raw part and restoration sidecar must
   pass private identity and complete streamed SHA256/MD5 verification.
3. `storage/library_use.py materialize` installs an independent read-only regular
   source in the current active project, with no overwrite. Remotion renders
   locally using the pinned toolchain. Transformations require a new destination.
   The verified duplicate cache can then be released.
4. After verified publication, the existing archive coordinator captures
   eligible original media and source attribution into the reusable library
   before its ordinary project archive removes the working originals. Project
   archives preserve the independent edit/rebuild contract and unsupported files.

This does not enlarge the VPS filesystem. Cloud storage holds the library;
editing and rendering use temporary local working files. The cache budget is
2 GiB and the local disk reserve is 2,000 MiB. Each upload stages at most 90 MiB
in owned RAM scratch, retaining at least 512 MiB RAM reserve. Batches contain at
most four assets and 512 MiB original content. Oversized or unsupported originals
are retained rather than silently removed.

## Historical migration

The owner-approved source inventory is queued in
`storage/library-migrations/`. Initial filtering accepted roughly 1.56 GiB of
older, individually owned source media. Missing or mismatched provenance,
nonpublished projects, existing archive markers and shared hardlinks are held.
The live test source remains retained separately.

The existing `fls-autopilot-archive.timer` invokes maintenance every 15 minutes;
there is no additional scheduler or publisher. Complete cloud verification is
required before original removal. The parent takes canonical producer,
publisher, archive and maintenance guards plus asset/file leases immediately
before eviction. Busy production defers local removal. Transfers can continue
without interrupting an active edit. Unchanged verification/transfer holds do
not replay ambiguous uploads.

Every object is addressed by its original SHA256. Its cloud sidecar records
original bytes, source URLs/time context, provenance and exact raw-part IDs.
The local object index, migration pointers and edit evidence remain intact.
Adding a new alias does not retroactively change an immutable cloud sidecar;
uncovered alias provenance cannot authorize source eviction.

## Restore and reporting

For current production, follow the library section of
`production/worker-prompt.md`. Historical restoration uses one exact object:
fetch/verify the sidecar, `restore-part` each known raw ID, `finish-restore`, then
`library_migration.py restore ROW_ID`. The historical destination must be absent,
and restoration requires the canonical idle guards. No command overwrites a
historical source.

Jordan's existing read-only status/digest can report the private-library counts,
verified original bytes, migration queue, cache usage, reclaimed local bytes
and last maintenance outcome. Locally saved verification is distinguished from
a new network check. Actionable storage holds use the existing notification
bridge; ordinary unchanged batches stay quiet.

No connector credentials or signed download references are stored in prompts,
shell arguments, manifests or reports. There is no rclone credential extraction,
cloud filesystem mount, remote deletion, new social schedule, or direct
Facebook platform scheduling in this implementation.
