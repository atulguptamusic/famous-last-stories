# Storage recovery — 4 October 2026

At 07:47 UTC, manual recovery released **1,013,854,208 allocated bytes
(966.887 MiB)** and left **1,939.27 MiB free**. The existing **1,500 MiB**
production reserve was preserved. Concurrent writes can change available space.
The subsequent 07:51 UTC read showed **2,021.42 MiB free**; this changing free
space is separate from the exact audited reclaimed-byte count.

The primary overnight growth was three Oasis production-version directories
holding separate identical raw-source copies, plus a newly downloaded
`/tmp/fls-whisper-cache/small.en.pt` model cache. Every already-published
autopilot project had completed its verified archive and final offload; the
archiver correctly had no further eligible published project to offload.

The exact inactive, unpublished Oasis run `20261003T224414Z` retains all three
versions and all source paths. Four SHA256-identical source groups were
consolidated to shared **read-only** inodes under canonical producer, publisher
and archive locks and whole-set kernel read leases. This released
**319,692,800 bytes**. Current source hashes, current final exports, covers,
source maps, provenance, captions, QA, review and run state were preserved.

For these shared source paths, never make the inode writable or overwrite it
in place. An edit requires copying to a new inode, editing that independent
copy, and atomically replacing only the intended path. Copying a project should
retain immutable-source reuse rather than duplicating large source bytes.
The existing archiver skips multi-link files. Future local offload of these
source groups must establish verified private backups for the relevant versions
and reconcile every alias before removing a link; no archive guard was bypassed.

The idle `/tmp` small.en cache matched the checksum published in the installed
Whisper official model table. No ASR/media worker or coordinator operation was
active. Removing this regenerable download under kernel read lease released
**483,631,104 bytes**. Whisper libraries, the installed reusable base.en model,
transcripts and all source/QA evidence remained intact. The official model can
be downloaded again when needed; the receipt preserves its original URL and
checksum. Future ASR must use bounded temporary RAM storage for small.en, verify
adequate memory reserve, run sequentially with render/browser/decode phases,
and remove its own temporary model cache on completion. It must not download
this large cache to the root disk as a fallback.

An additional **170,143,744 bytes** came from four exact raw-source pairs in
the pre-existing `storage/source-hardlink-plan.json`: Hendrix, Cash, and two
Beatles sources. Every current inode, size, timestamp, mode and SHA256 matched
that original proposal before consolidation. The same locks, kernel leases,
read-only shared inodes, restrictive common permissions and copy-on-write rule
apply. All eight paths and original content remain. The original proposal was
preserved; the separate execution receipt records the new authorization.

Another **40,386,560 bytes** came from 68 owned, single-link files idle for at
least 15 minutes in the exact pip HTTP-download, Node compiled-bytecode, and
remote-plugin-catalog cache roots. Whole-set read leases and fresh full hashes
excluded current/new writers. Installed packages, connector code, credentials,
configuration and chat history were preserved. These cache contents regenerate
when needed. No remaining local source member was found in 206 historical
Drive archive markers; further historic cloud-backed source offload is not
available from those markers.

Idle orphan RAM-only Remotion bundles, rendered-frame cache, audio-stitch cache
and temporary caption-raster frames released another **265,084,928 bytes**
from 2,041 regular files under whole-set kernel read leases and the canonical
locks. This is **zero reclaimed root-disk bytes**, and is not added to the disk
recovery total. RAM public/source/font copies, unique root picture intermediates,
symlinks and their targets, and all selected project QA remained intact. The
cleanup raised only its own short-lived file-descriptor soft limit enough to
hold the whole lease set; no service or system resource limit changed.

Evidence:

- `storage/cleanup-receipts/20261004T074331.027999Z-overnight-storage-pressure-diagnosis.json`
- `storage/cleanup-receipts/20261004T074451.520321Z-oasis-source-consolidation.json`
- `storage/cleanup-receipts/20261004T074523.530669Z-unused-small-en-download-cache.json`
- `storage/cleanup-receipts/20261004T074712.579054Z-idle-regenerable-download-catalog-compile-cache.json`
- `storage/cleanup-receipts/20261004T074748.169348Z-legacy-exact-raw-source-consolidation.json`
- `storage/cleanup-receipts/20261004T075017.374660Z-orphan-regenerable-ram-render-cache.json`
- `storage/cleanup-receipts/20261004T075102.395189Z-automation-storage-recovery-summary.json`

The recovery clears the immediate reserve failure, but this is still limited
headroom for repeated held drafts or large downloads. The canonical automation
must retain its disk check and archive verification. No production or publishing
worker, timer or schedule was started, stopped or changed by this recovery.
