# Completed owner 10 GB storage recovery - 29 October 2026 IST

The owner requested "make 10 gbs of space in vps any how". The final recording
showed 10,173,972,480 bytes free (10.17 GB decimal / 9.48 GiB). Normal VPS writes
continue, so this is a measured buffer, not a permanent capacity guarantee.

The authoritative completion/restore catalog is
`reel-autopilot/state/owner-10gb-storage-20261029/completion.json`.
It binds 77 existing private archives and 12 newly verified backup batches.
49,946 inactive local media paths, representing 8,623,734,784 allocated bytes,
were offloaded after fresh full private readbacks. New archives also passed
full TAR member restore tests. Removal used canonical idle locks, owned-file
read leases and durable journals. All 30 historical protected masters passed
the final SHA256 check in `final-protected-master-check.json` beside the catalog.

## Restore before editing

Published auto projects retain ARCHIVE.json pointers and original verified
archive manifests/sidecars. Other affected projects have
COLD-MEDIA-RESTORE-20261029-B*.json or COLD-MEDIA-RESTORE-20261029-V2-B*.json
pointers. Follow these exact private Drive IDs and restore indexes. Verify all
required parts by size, SHA256 and MD5; concatenate data TAR parts in order;
restore listed regular members only into absent paths or a new project; verify
each restored member. Never overwrite current work. Archive and historical QA
proofs do not replace fresh source inspection or release QA.

## Preserved holds and closed execution

Fresh batch 9 stopped before archive creation/upload on non-owned files. Its
original STAGING record remains unchanged. The V2 abort-before-upload proof
records its empty stage, no parts, no attempts and no remote IDs; the new owned
scope reconciled eligible paths. Non-owned originals stayed local. Three
existing-archive releases stopped on busy idle guards and retained their empty
attempt directories and local files. Unused planned candidates remain local.
Old 22 October unresolved batches 6/27/28 were never replayed.

These one-off foreground scopes are closed. Do not restart their executors or
replay retained attempts automatically. No scheduler, producer or publisher
was added or changed. Active work, Codex sessions, databases, app runtimes,
code and original JSON evidence were not deleted. Private Drive sharing and
all production, maintenance and publishing policies remain unchanged.
