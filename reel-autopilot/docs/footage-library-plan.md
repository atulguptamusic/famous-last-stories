# Separate footage storage proposal — 4 October 2026

Status: implemented on 4 October following the owner's confirmation of paid
Google Drive storage and explicit implementation instruction. This file retains
the original research; [the active workflow](google-drive-media-library.md) is
authoritative. Private upload/readback/restore and a real Remotion render passed.
The existing archive service now runs bounded library migration; local source
removal defers while production is active. No new scheduler or mount was added.

## Current state

The VPS has one 100 GB virtual disk; its root filesystem reports approximately
96 GiB usable capacity and 7.4 GiB available at inspection. The personal Google
Drive connector matches the existing verified archive owner, but does not expose
available storage quota. Six completed autopilot projects have verified private
project archives. These contain sources, exports, code and QA as multipart TAR
bundles; they are not a searchable, reusable footage library.

Rclone is installed, but has no configured remote for this user. Its credentials
must not be inferred from or extracted out of the Drive connector.

## Recommended workflow

Use separate cloud storage for the permanent library. Keep only current clips
and temporary rendering files locally. The connected Drive is the simplest
initial backend if its available capacity is sufficient. A dedicated storage
service is an alternative when more inexpensive capacity is needed.

1. Acquire media into a size-budgeted local or RAM staging area. Preserve its
   source URL, artist, event, source time range and usage context.
2. Store the original downloaded asset and needed derivatives remotely. Index
   the full content SHA256, byte count, remote file ID and provenance. Reuse an
   already verified identical asset instead of uploading another copy.
3. Verify the remote content by complete readback before making the library copy
   authoritative. An upload response or filesystem mount alone is insufficient.
4. Retrieve only required assets into an owned local working cache, and verify
   their hashes before editing. Protect files leased by active production,
   review, publication, Stories and archive work.
5. Evict only inactive, fully backed-up media. Keep provenance and project/QA
   evidence. Leave the existing published-project archive and its independent
   verification/retention rules in place.

Start with a small cache budget that fits measured free space, plus explicit
admission checks and the unchanged production disk guard. Never delete an
active file or an unverified original to make a download fit. Large acquisitions
need a bounded streaming ingest or a separately approved larger working disk.
Cloud capacity does not eliminate local processing space or network limits.

## Integration and verification

Implement library intake, a provenance/content index, verified restoration,
duplicate reuse and lease-protected eviction inside the existing coordinator's
workflow. Do not add a second production or publication scheduler. Exercise an
original upload/readback, local eviction, restoration/hash check and a real
Remotion render before enabling normal production use.

Do not replace project media with a transparent FUSE mount. Current validators
and cleanup rely on local regular files, byte hashes and kernel read leases.
Rclone VFS caching also consumes local space and its cache targets can be
exceeded while files are open.

## Options checked

- Existing Google Drive: already connected and used successfully for verified
  project backups; available plan/quota still needs confirmation.
- Hetzner Storage Box: remote storage starting at 1 TB, supports SFTP, rclone and
  network-drive access. This is a separate paid service, not local SSD expansion.
- Hostinger VPS upgrade: adds local working capacity. Hostinger says disk/RAM
  resources cannot be upgraded individually; the entire plan must be upgraded.

No additional storage service was purchased. Implementation uses the existing
owner-connected paid Google Drive account; available quota remains unexposed.

Sources:

- https://rclone.org/commands/rclone_mount/
- https://www.hetzner.com/storage/storage-box/
- https://www.hostinger.com/support/1583229-how-to-upgrade-a-vps-server-at-hostinger/
