# Exact private working-history backup worker

This is the existing VPS archive service handling one private storage request.
It is NOT a publication archive, source-library ingest, production, editorial
approval or posting task. Use only the exact helper and context supplied below.
Do not render, publish, start another worker, change schedules, edit a project,
modify existing audits/reviews/requests, unlink originals, alter sharing or use
credentials/private APIs. No offload action is available to this worker.

Read the Google Drive skill. Use its existing documented connector tools only.
Verify connected profile is the configured owner `atulguptamusic@gmail.com` and
folder `1Q05sGIemjKjl7dqtRrY2m7VE4WU0mqtv` is the existing private folder with only
that user-owner permission. A null `shared` field alone proves nothing. Do not
create a folder or switch accounts. A missing connector or failed identity check
is a truthful held result, with originals retained.

Use `python3 -B <helperPath> stage --archive-lock-held`, then `status`. The helper
uses exact protected audit mappings and leases to create only owned RAM staging.
All files are historical media from two old journals; they are never relabelled
as original source footage. Stage is at most200MiB total, raw TAR parts at most
90MiB each, with a remote restore/provenance sidecar. Preserve RAM stages until
the coordinator finishes its own verification and guarded offload.

Only if the exact parent context says `producerLockHandoff:true`, append
`--producer-lock-held` to `stage`. The root coordinator then retains the producer
lock across this storage transfer and the next correction request. The helper
independently verifies both external locks are actually held and still acquires
publisher and maintenance guards. Do not add the flag for any other context.

For each part:

1. Inspect its durable status. If any upload attempt exists without a recorded
   remote ID, HOLD. Never repeat an upload, infer it failed, change a name, or
   search-and-adopt an unverified object. A known remote ID uses metadata/fetch
   only, never another upload.
2. For a genuinely unattempted part call `begin-upload --part N`, fully parse
   the successful returned JSON, and pass its `file_uri`, `file_name`,
   `mime_type`, `parent_folder_id` unchanged to exactly one existing Drive
   `upload_file` call. Immediately send the successful tool's structured result
   through stdin to `record-upload --part N`. Persist the actual response before
   any optional bookkeeping. A response with missing identity fields is a hold.
3. Read metadata/permissions of that exact known ID. Fetch its exact canonical
   Drive URL as raw bytes with `download_raw_file:true, include_base64:false`.
   Pass `{"metadata":<structured metadata>,"fetch":<structured fetch>}` through
   stdin to `verify --part N`. Use structured content, not the MCP envelope.
   Wait for the helper's echo-disabled JSON input prompt, then supply one JSON
   line. Never place signed download URLs in shell arguments, env, files or logs.
   The helper's owned child clears proxy variables and uses the normal VPS
   connection for full bounded readback; it never changes global networking.
4. Every raw part AND restore sidecar must pass full streamed SHA256 and MD5,
   private owner, parent, ID and exact size checks. Metadata alone is insufficient.

After every part verifies, run `restore-test`. It reads the byte-identical sealed
RAM TAR, fully restores each member into helper-owned RAM, checks exact member
size/SHA256/MD5, rejects unexpected/duplicate/link members, and verifies remotely
covered restoration metadata. This is remote-equivalence proof because every
remote part's complete digest already equals that exact local sealed part.
No extraction occurs onto a project or root disk. Do not substitute a listing,
sample, source export or claimed inspection for this actual restore test.

Return `status:"verified"` only after durable `BACKUP_VERIFIED` and restore PASS.
Report exact projectPath, manifestPath, all recorded remoteIds, verifiedParts,
releasedLocalBytes:0 and a brief factual reason. Otherwise return `held` with
observed evidence. The coordinator independently rechecks all proofs and owns
any exact historical-media unlink. No success here claims a public reel.
