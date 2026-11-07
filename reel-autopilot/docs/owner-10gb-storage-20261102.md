# Completed owner storage recovery — 2 November 2026

The owner's request was “make space 10 gb”. The measured completion buffer was
10,014,158,848 bytes free, up from 2,195,050,496 bytes. This is at least 10 GB
free, not a claim that 10 GB was newly reclaimed.

The durable catalog is
`../state/owner-10gb-storage-20261102/completion.json`. The workspace pointer is
`../../COLD-STORAGE-RESTORE-20261102.json`. Per-project
`COLD-MEDIA-RESTORE-20261102*.json` pointers identify exact batch manifests,
restore locators and actual unlink journals.

Across 26 completed batches, 30,754 inactive paths were offloaded, recovering
8,129,449,984 allocated bytes. All 118 uploaded backup parts were checked for
the existing private Drive owner and folder and completely read back using
SHA256 and MD5. Every archived member was read and hashed in a restore test
before any corresponding local unlink. The net free-space gain was
7,819,108,352 bytes after retained catalogs and audit evidence.

Use the existing private folder `1Q05sGIemjKjl7dqtRrY2m7VE4WU0mqtv`, owned by
`atulguptamusic@gmail.com`. No sharing changes or remote deletions were made.

## Restore before reuse

- Read the precise batch's restore locator, manifest and full file index.
- Verify all private remote part identities, lengths, SHA256 and MD5 values.
- Concatenate data parts in their recorded order; they form a GZIP-compressed
  TAR stream. The separate JSON sidecar and embedded index must agree.
- V1/V2 store regular members at their listed original relative paths.
- V3/V4 deduplicate identical content: for **every** original file row, read
  its `archiveContentPath`, restore those bytes into an absent destination,
  and verify that row's size, SHA256 and MD5. Restore separate copies, or
  recreate aliases only within the recorded original complete inode group.
- Never overwrite current work. Restore required old media and inspection
  images before using old source maps or QA. Backup proof is not source,
  production or release approval.

## Closed scopes and preserved failures

The foreground scopes `owner-10gb-storage-20261102`, `-v2`, `-v3` and `-v4`
are closed. Their helpers have exited. Do not restart them or replay uploads.
Historical helpers, requests, manifests and journals remain intact.

V3 batch 14 stopped before any upload or unlink because its 5,355 files
exceeded the unchanged 4,096-descriptor safety envelope. Its empty staging
attempt is preserved. V4's hash-bound `pre-upload-reconciliation.json`
documents the precise zero-upload state; the fresh V4 scope capped batches
at 3,000 files. Do not resume V3 batch 14.

V4 batch 1's sidecar initially failed while the connector materialized local
bytes at the OpenAI file endpoint. The exact-parent/name Drive search found
no remote file. Its separate source-failure reconciliation preserves that
failure; one fresh attempt then succeeded, and the accepted sidecar ID and
full readback are recorded in the original batch manifest. Do not replay it.

## Protected work and unchanged operations

All 532 initially protected paths in the current Michael Jackson–Prince
project remain present. The corrected RAM candidate's SHA256 remains
`2a25652df9128b750f065a1b50a21f4a72865d46afd25da8e28b2fd486588a3d`.
Published masters, current work, code, JSON evidence, Codex sessions,
credentials, active databases, dependencies and unrelated services were
preserved. No producer, renderer, uploader, scheduler or production gate was
started or changed. No sudo or Docker privilege escalation was used.
