# New autopilot project archive

Status snapshot: **3 October 2026**. The first Knopfler run, `20261003T095156Z`, is **PUBLISHED_VERIFIED on both Facebook and YouTube**, and its `archive.complete` event was recorded at **2026-10-03T11:59:52.533039Z**. The manifest at `storage/archives/remotion-auto-knopfler-romeo-open-tuning-20261003T095156Z/manifest.json` is `verified`: both TAR parts and the restore sidecar passed complete remote size, SHA256, MD5, private-owner, and folder verification. The earlier attempt held before uploads on a `/proc` permission error; the corrected owned-file lease guard subsequently completed this real project cleanup.

A **119-byte harmless live connector probe passed full size, SHA256, MD5, owner, privacy, and folder checks**; see `archive-integrity-probe.json`. The probe remains in the private folder. The subsequent full-project cleanup released **88,998,158 local file bytes (84.88 MiB)** under `disk_pressure_verified_offload`, including the final MP4. Offloaded originals remain recoverable from the verified private archive; public posts are unchanged, and the selected cover, code, QA images, and receipts remain local. All three RAM staging files are absent. The latest reported free space after validation, while the third production run was active, was **1,659.87 MiB**, about **159.87 MiB above the 1,500 MiB production guard**; concurrent work can change this immediately.

## Current live pressure policy — 19 October 2026

The owner-authorized automatic storage policy now uses a **4 GiB** pressure watermark in `storage/policy.json`, as recorded in `docs/automatic-storage-maintenance.md`. This supersedes the historical 3 GiB wording in the October3 snapshot below and in older worker prompts. Preserve each archive’s original embedded policy and all complete fresh private readback, identity, Stories, writer-lease, member-class and reserve checks. The live override is hash-bound by the unchanged helper; this clarification grants no upload retry or weaker cleanup authority.

## Verified integration

The existing Google Drive plugin is connected to the personal account used by earlier Famous Last Stories source archives. Read-only metadata verified destination folder `1Q05sGIemjKjl7dqtRrY2m7VE4WU0mqtv` (`VPS verified source archive - 2026-09-17`), folder MIME type, and a single owner permission matching the connected profile.

`mcp__codex_apps__google_drive_upload_file` takes an absolute local path in the `file_uri` string, `file_name`, `mime_type`, and `parent_folder_id`. This is the same upload approach used by the existing personal source-bundle scripts. Their proven 90 MiB part limit is retained.

The metadata tool normalizes its response and omits MD5/SHA256 fields even when requested; this was confirmed on an existing archive file. Verification therefore uses `fetch(download_raw_file=true, include_base64=false)` and complete streamed readback, checking **size, SHA256, and MD5**. Short-lived connector URLs are used only in memory and must not be manually stored in logs or manifests. For a PTY, the helper disables echo and prints `Ready for one-line in-memory JSON`; send the JSON through stdin only after that prompt. Do not interpolate a connector URL into a shell command, command-line argument, environment variable, or persisted temporary JSON file.

No quota endpoint is exposed by this personal connector. Available archive capacity remains **unknown**, so future uploads can still fail for quota. The unrelated n8n archive has only 1.935 GiB available and falls below its 2 GiB reserve; it is not used by this helper.

## Scope and retention

- Only direct children named `remotion-auto-*` under the Famous Last Stories workspace.
- Both platforms must be verified in final/verification/metadata receipts, final MP4 hash must match, and the project must be registered to a completed autopilot publication run.
- Original and edited media, source provenance, narration/captions, project code, final MP4, cover, QA evidence, and publication records are archived. Skip dependencies, caches, symlinks, credentials, databases, and volatile runtime logs; record exclusions. Hold if textual content resembles an embedded credential.
- Limit the full project payload to 350 MiB. Stage solely in `/dev/shm` with a 512 MiB free reserve. Parts are 90 MiB or smaller. No root-filesystem staging fallback.
- Preparation seals the selected regular files by identity, metadata, and hashes; checks each file before and after adding it to the RAM-staged archive; and rechecks the sealed snapshot and publication evidence before committing the manifest. Preparation does **not** delete project files. A preparation failure removes only its new RAM staging and incomplete manifest.
- Before cleanup, every part and the restore sidecar must have complete verified readback within the previous 30 minutes. The helper acquires kernel read leases for the entire removal set before any cleanup mutation. Existing writers, a new writer's lease-break request, unsupported leases/filesystems, foreign-owned files, symlinks, replaced files, or changed identities/hashes hold cleanup. Lease state and file identity are checked again immediately before removal. There is no `/proc` permission bypass, process-inventory assumption, or unguarded fallback.
- Only after that complete verified backup, eligible media of at least 1 MiB under `source`, `sources`, `public`, `qa`, `review`, `render`, `research`, or `repair` may be offloaded. This includes large repair derivatives. Final MP4 normally remains locally for **48 hours**. Covers, images, source ledgers, project code, scripts, captions, small evidence files, and receipts remain local. Eligibility is not authorization to remove anything before archive verification.
- The live owner-authorized `policy.json` permits earlier final MP4 offload when free disk is below **3 GiB**, only after the same complete fresh verified backup and confirmed publications. The original embedded archive policy remains sealed; the helper separately records the hash-bound live runtime override. The receipt records `disk_pressure_verified_offload`, the applied policy, and free bytes before/after. This avoids deleting unarchived footage and preserves the complete recoverable private cloud copy. Files with multiple hardlinks are never removed.
- After 48 hours, or under that recorded pressure policy, final MP4 offload updates the local review to already verified public Facebook/YouTube playback, and `delivery.json` records the archive and unavailable local video.
- No historic manual project is touched. No Drive permissions, existing archives, or public posts are changed.

## Root integration

Launch a bounded Codex worker using `archive-worker-prompt.md`, `archive-worker-output.schema.json`, and context:

```json
{
  "projectPath": "/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/remotion-auto-EXACT-NEW-PROJECT",
  "allowLocalCleanup": false,
  "mode": "initial_archive"
}
```

Set `allowLocalCleanup: true` only after reviewing this implementation. For a later retention/pressure cleanup, set mode `retention_review` and reuse the existing manifest; never upload the same parts again. Only one archiver should run at a time. Root should verify the worker's claimed status against `storage/archives/<project>/manifest.json` and refreshed disk usage, then update its status/digest. A worker lacking the Drive connector must hold, not try another authentication route.

### Helper commands

All commands require the exact eligible project name or absolute path:

```text
archive.py prepare PROJECT
archive.py status PROJECT
archive.py begin-upload PROJECT --part N
archive.py record-upload PROJECT --part N    # upload structured response on stdin
archive.py verify PROJECT --part N           # metadata + fetch structured responses on stdin
archive.py release PROJECT                  # cleanup plan only
archive.py release PROJECT --apply          # explicit cleanup of verified members
archive.py reconcile-ctime PROJECT           # no deletion or upload; strict audited ctime-only repair
```

`begin-upload` persists an attempt before the connector call. Any attempt without a saved response is ambiguous and must be reconciled; it cannot be reuploaded automatically. Existing remote IDs are reused. The tool uploader, not this helper, performs uploads.

## Audited ctime recovery — 8 October 2026

The release guard can encounter ctime-only drift even though all archived
content and other local identities still match. `reconcile-ctime` requires every
known TAR part and the restore sidecar to have full private-owner size,
SHA256/MD5 readback within 30 minutes. It acquires canonical producer,
publisher, archive and maintenance guards plus kernel read leases on the entire
remaining sealed member set. Only ctime may differ; bytes, inode/device, size,
mtime, mode, owner and hardlink count must match. A private immutable audit and
copy of the pre-repair manifest preserve all prior evidence. Original archive
signatures and bytes remain unchanged; release uses the hash-bound audited
local ctime override. This repair itself deletes and uploads nothing.

The existing archive coordinator may pass `--archive-lock-held` while it owns
that lock; the helper verifies an external archive lock is held and acquires
the other idle guards. It must omit the flag outside that coordinator context.
All genuine byte/identity/metadata drift and ambiguous upload holds remain held.
Only a complete known verified archive with freshly measured ctime-only drift
may return to the existing retention worker, and its old hold is preserved in
run archive history before the worker starts. Every readback and ordinary
release gate still applies.

A stable held footage-library intake no longer blocks unrelated published
projects behind it. That project retains its own prearchive requirement and
held transfer; the coordinator tries another candidate's independent gate.
It never retries a held object or archives a project by omitting its required
raw-footage intake. A newly attempted bounded library batch still consumes the
one worker allowance for that timer tick.

## Restoring

Keep the remote sidecar and every `tar.part-NNN` file. Download and verify each part against the sidecar/local manifest, concatenate numeric TAR parts in ascending index order, then inspect and extract the TAR into a new directory. The sidecar lists all original regular files and individual hashes. Do not extract over a live project without review. Dependencies are restored from the pinned lockfile/toolchain, not from archived `node_modules`.

## Validation limits

**Eighteen storage tests passed**, covering rejection and retention safeguards, multipart reconstruction, verification, and cleanup behavior. Beyond the mocked pipeline and small live probe, the first Knopfler project now has a verified complete production archive and recorded cleanup, supported by the manifest, all three full remote readbacks, and the cleanup receipt described above. This validates that project and execution; it does not establish unlimited future storage, future backup success, or Jordan task execution.

Local free disk and remote quota remain hard limits. Eight daily reels retaining 48 hours of ~20 MiB finals require about 320 MiB, before source buffers and other services. Recorded pressure offload can reduce local final storage, but cannot create more cloud quota. Stop production on the configured disk reserve if verified offload cannot keep up; do not substitute deletion or a promise of unlimited storage.

## Delivery path compatibility repair — 4 October 2026

The published Eddie/Les Paul project used a valid project-relative cover path,
`output/cover.jpg`. Archive preparation previously treated delivery paths as
absolute paths and held before creating a manifest or attempting an upload.
Delivery video and cover paths now resolve against the registered project,
independently of the worker's working directory. Absolute paths remain supported;
traversal, external paths, and file or parent symlinks remain rejected. Publication
receipts, video hashes, run registration, and every backup/cleanup check still
apply. Delivery metadata and public posts are unchanged.

All 22 storage tests pass, including five added path regression tests. A fresh
read-only check of the Eddie project verified publication evidence and sealed
246 eligible files totaling 107.97 MiB. This preflight is not a cloud backup:
remote upload and full readback must complete before any local offload.

## Canonical busy guards — 8 October 2026

The existing archive coordinator keeps bounded raw intake available while a
producer is rendering. Once intake is ready, it checks the producer, publisher
and maintenance guards before starting a project archive/cleanup worker. A busy
guard leaves the run and archive untouched for the next existing timer tick.

A guard can also become busy after worker launch. That outcome has a narrow
`cleanup_deferred` state only when the worker returns the exact
`CANONICAL_GUARD_BUSY` code, matching project/manifest/complete remote IDs and
part count, and zero released bytes. The coordinator independently requires
fresh complete private TAR-plus-sidecar verification, full local unchanged or
ctime-only identity proof, and a measured busy canonical guard. Historical
completed removals are allowed only when the exact pre-worker and post-worker
offload footprints match; unfinished or new removals keep their ordinary hold.
Its structured deferral is saved in a private exclusive immutable receipt,
binding the exact manifest SHA256 and both cleanup footprints. A
later tick validates that binding and local proof, then freshly reads the same
known remote parts. Ordinary held archives, incomplete or ambiguous uploads,
changed bytes, stale proof, and new or unfinished partial releases do not gain
this retry path. A busy first retention candidate does not starve bounded raw
intake for later eligible projects, each of which keeps its own prearchive gate.
There is no new worker, timer, upload replay or weaker cleanup gate.

## One published Paul Helter archive budget authorization

The 350 MiB archive default and 350 MiB production budget remain unchanged. Only published run `20261004T075112Z`, project `remotion-auto-paul-helter-unheard-challenge-20261004T075112Z`, and final SHA256 `2814ce529cc0438333bfd58c38cc5544f58c922f580053f6c88de22e09620ee2` can use a private owner authorization for at most 400 MiB. Its measured archive payload is approximately 373.606 MiB. The earlier `archive-20261004T103500Z` worker held before creating a manifest or attempting uploads. This exception addresses that pre-upload size rejection; it cannot retry an unknown transfer, stage, receipt, changed source or partially consumed authorization.

The operator may create an exclusive singly linked mode-0600 file at:

`storage/project-archive-budget-authorizations/20261004T075112Z.json`

The exact schema is:

```json
{
  "schemaVersion": 1,
  "kind": "owner_project_archive_budget",
  "authorized": true,
  "runId": "20261004T075112Z",
  "projectPath": "<exact absolute Paul Helter project>",
  "finalVideoSha256": "2814ce529cc0438333bfd58c38cc5544f58c922f580053f6c88de22e09620ee2",
  "maximumArchiveBytes": 419430400,
  "partBytes": 94371840,
  "ownerEmail": "atulguptamusic@gmail.com",
  "folderId": "1Q05sGIemjKjl7dqtRrY2m7VE4WU0mqtv",
  "requestedAt": "<actual current zoned UTC time>",
  "expiresAt": "<zoned UTC time no more than 12 hours later>",
  "exactUserInstruction": "check if posting is happening or not fix errors i need fast deployment",
  "storageUserInstruction": "fix space issue properly make space continue automation try to post more im sleeping complete",
  "runSha256": "<current original held run.json SHA256>",
  "priorResultSha256": "<archive-20261004T103500Z/result.json SHA256>",
  "priorWorkerLogSha256": "<archive-20261004T103500Z/worker.log SHA256>",
  "inventorySha256": "<canonical full current member inventory SHA256>",
  "payloadBytes": 0,
  "fileCount": 0,
  "authorizationSha256": "<config/authorization.json SHA256>",
  "policySha256": "<storage/policy.json SHA256>",
  "maximumRetries": 1,
  "allowNewFolder": false,
  "allowSharing": false,
  "productionBudgetException": false
}
```

Populate the real byte count and file count from `files, excluded = collect_members(project)`. This read-only helper performs the ordinary sensitive-file exclusions, scans and per-file signature/hash sealing without applying a budget. Use `archive_inventory_sha256(files, excluded)` for `inventorySha256`; it is SHA256 of UTF-8 `json.dumps({'files': files, 'excluded': excluded}, sort_keys=True, separators=(',', ':'))`. The inventory includes each member's path, size, full SHA256/MD5 and device/inode/size/mtime/ctime/mode/owner/link-count signature. Do not substitute the illustrative zero values or omit failed members. The exception additionally requires all inventoried members to be protected locally owned singly linked files and every original source in `research/sources.json` to remain local, included and hash-identical. Dependency links retain the usual exclusions. The private request, published run, original held result/log, current authority/policy, and inventory must all match.

`project_archive_budget_authorization(project)` validates this scope without creating state or uploading. The canonical archive coordinator may select only the exact original held run with no canonical archive directory, manifest, other archive attempt or ambiguous prior result. Its own prearchive footage-library gate must still finish first. After that gate and the ordinary cleanup guard check, the coordinator exclusively writes mode-0600 `runs/20261004T075112Z/archive-budget-authorization-audit.json`, preserving the complete original run and authorizing one known retry folder. It appends the previous held archive to `archiveHistory` and binds the audit/request hashes into the current running archive record. A partial reservation cannot be replayed, even if no worker started.

The ordinary worker still calls `archive.py prepare` and all normal helpers. `collect` applies the 400 MiB bound only after validating either the unchanged held run or that exact audit-backed canonical running reservation. The manifest records the authorization hash/scope alongside the original complete archive seal. It still stages 90 MiB TAR parts in RAM, uploads only genuinely unattempted parts through the existing connector, verifies the same private owner/destination and every full streamed SHA256/MD5 readback, and requires existing source-intake, fresh readback, retention and guarded cleanup rules before removing any verified local copy. The exception creates no folder, sharing permission, account change, purchase, production allowance or social upload. Existing staged/unknown archives keep their reconciliation holds.

## Direct Google sign-in transport — 8 November 2026

Owner chose "New Google sign-in" when Claude workers could not reach the Codex-only Drive connector. With `archiveDriveDirectEnabled` in `config/settings.json`, `initial_archive` and `retention_review` run `storage/drive_direct.py` (no LLM) using the owner's sign-in in `.secrets/rclone-drive.conf`. All seals, private-owner checks, full SHA256/MD5 readback and release decisions remain in `archive.py`. It only adds files to the archive folder and reads them back; it never deletes on Drive. Other legacy continuation modes still need their exact reviewed worker.
