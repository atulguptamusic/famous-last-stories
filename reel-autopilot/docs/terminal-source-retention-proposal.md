# Proposal: retain terminal drafts without exhausting the VPS

This document proposes a separate bounded source-only archive mode. It is not
implemented or enabled. It must not reinterpret an unpublished draft as a
published reel or bypass the existing published-project archiver.

The published-project archive currently requires verified Facebook and YouTube
publication. That is correct. A failed terminal draft therefore retains source
downloads, while successive repair versions can copy those downloads again.
Production eventually stops at the disk reserve even when the published queue
has been fully offloaded.

Use the existing canonical archive timer and its archive lock, with a distinct
`terminal_source_backup` mode and separate manifests under
`storage/terminal-source-archives/<run-id>/`. Keep publication fields absent and
record `publicationVerified: false`. Never write a PASS, modify the run's
BLOCKED/review state, or reuse this manifest as a release gate.

Eligibility must require an enabled authorized automation; a registered exact
`remotion-auto-*` direct child; terminal `BLOCKED` state; no active phase; no
pending repair/owner request or resumable reservation; and no uploader started,
known receipt, Story operation or ambiguous attempt. Exclude READY, PRODUCING,
REVIEWING, PUBLISHING and PUBLICATION_HELD states. The Eddie publication hold
must remain protected while its remote state is diagnosed. Preserve current
final, cover, captions, QA, code, provenance, source maps and receipts locally.

Before offload, acquire the canonical producer, publisher and archive locks.
Seal every selected owned regular raw-source file by path, size, identity and
full SHA256/MD5. Select only explicitly registered source blobs, not arbitrary
files found by size. For a hardlinked blob, enumerate its entire authorized
same-run alias set and require link count to equal that set. Do not remove a
single alias and claim its blocks were reclaimed. Do not offload a source that
another active/pending project uses. Registered former versions need an exact
same-run version allowlist derived from preserved production evidence.

Upload through the already connected personal Drive connector to the existing
private archive folder. Stage in bounded RAM only, retain the existing private
owner/folder checks and multipart limit, record each upload attempt before its
remote call, and reconcile existing remote IDs instead of uploading again.
Require full fresh remote SHA256/MD5 readback of every part and the restore
sidecar. Unknown quota, missing connector, partial readback or privacy mismatch
must hold without deleting anything. Signed download URLs stay in memory.

Only after complete verified backup, hold whole-set kernel read leases,
recheck all identities/hashes and absence of pending work, and remove the exact
source alias set. Record allocated bytes separately from source byte length.
Retain source ledger paths/hashes unchanged and write a run-side retention
sidecar marking those local blobs unavailable with exact restore instructions.
Any later authorized repair or owner release must restore, fully verify and
atomically install the sources before rendering or running the existing gates.
No automatic release may treat an absent source as verified merely because a
cloud archive exists.

Focused tests should cover terminal eligibility, active/reserved/pending work,
ambiguous upload exclusion, private owner/folder mismatch, partial readback,
unknown upload attempts, changed sources/writers, hardlink alias completeness,
protected final/QA preservation, bounded staging, idempotent remote-ID
reconciliation and exact-source restoration. An initial real source-only backup
must complete full readback and restore proof before periodic local offload is
enabled.

The current terminal raw-source inventory offers about 190 MiB if the Oasis
alias group and the Page source become eligible. Source-only retention alone
cannot create a fresh additional gigabyte from these runs. Larger recovery
would require a separately authorized archive of superseded render histories,
or increased storage capacity; final/QA preservation and cloud verification
must remain explicit. Neither expansion is performed by this proposal.
