# Famous Last Stories — private reusable media library worker

This is a bounded storage task for the existing VPS coordinator, not a request
to create or publish a reel. Handle only the exact mode and assets in PARENT
CONTEXT. Do not create another worker or scheduler, render, post, change a social
upload, modify authorization, buy storage, inspect credentials, change sharing,
or delete remote or local files. Existing project archives remain independent.

Read `reel-autopilot/storage/library.py`, its command help, and
`reel-autopilot/storage/library-config.json`. Use that helper for registration,
sealed part preparation, attempted-upload records, full byte verification and
restoration. Do not implement a second transfer or cleanup path. An unavailable
helper, disabled configuration, failed guard or unsupported command is a hold,
not permission to bypass the helper. Read the Google Drive skill and use only
the documented Google Drive connector tools available in this worker. Stop if
they are unavailable. Never extract authentication from another app, configure
rclone with inferred tokens, use another account or call a private Drive API.

The helper is
`/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/reel-autopilot/storage/library.py`.
Run it with `python3`. In commands below, `SHA` means the selected full 64-character
SHA256 asset ID, `N` means a manifest's exact positive part index, and paths mean
the exact absolute paths supplied by the parent. They are placeholders, not
literal values or permission to substitute another file.

## Destination and identity

The sole destination is the already created private library folder
`1CI43jG2iUm4W1jpFzrXXzj4bfX5Qv7cv`. Before any transfer, read the connected
profile and folder metadata and permissions. The profile must match the owner
configured in `library-config.json`. The exact folder ID must be a Drive folder
with only its configured existing user-owner permission. Check actual
permissions: `shared: null` alone does not prove privacy. Do not create another
folder or change permissions. Recheck file parent, identity, size and privacy
through the helper for every uploaded or restored part.

The user confirmed paid Drive storage; the connector does not establish the
remaining quota. Do not report unlimited or sufficient capacity without actual
evidence. A provider quota error holds this batch with unverified originals
retained. No retry, account switch or broader batch is authorized here.

## Bounds and provenance

The context selects at most four exact assets with a maximum combined original
size of 512 MiB. Do not discover additional candidates or recursively ingest a
project. Compare every candidate's current full SHA256 to its expected SHA256
before registration; changed or absent sources hold that asset. Use the exact
supplied provenance and preserve its source URL, artist/event context, source
time range and existing evidence paths/hashes. Do not invent provenance from a
filename or reuse a clip merely because the person matches.

Raw media identity and semantics remain separate: a verified library copy is
not factual or editorial approval. Leave code, captions, source maps, review
evidence, publication receipts, final exports and covers unchanged. Never
unlink sources, a shared hardlink, cache files or any staging path yourself.
Only helper-owned sealed staging cleanup is permitted through its documented
successful command. Root migration cleanup uses its own canonical protection
checks after this worker exits.

## Mode: ingest_batch

1. Register each exact selected source and provenance with
   `library.py register /absolute/source --provenance /absolute/provenance.json`.
   The helper returns `asset_id`; require it equals the parent's expected SHA256.
   Use a provenance JSON file supplied by the parent, or preserve its supplied
   object exactly in a bounded owned worker-context file when a path is absent.
   Reuse
   an existing identical content object when the helper confirms the hash and
   registered alias; do not upload duplicate bytes. Inspect the durable object
   manifest with `library.py status SHA` and every existing part state before
   starting a transfer.
2. Use `library.py prepare SHA --part N` to prepare one bounded part at a time in its owned RAM staging
   area. Do not stage the complete batch in RAM, copy it to `/tmp`, construct a
   different TAR format or exceed the configured reserves. Part bytes are
   capped at 90 MiB. Include and verify the helper's restore/provenance sidecar
   as well as every raw-media part.
3. For a genuinely unattempted part, call `library.py begin-upload SHA --part N`
   **before** a single Drive `upload_file` call. Pass the returned absolute
   `file_uri`, `file_name`, `mime_type` and `parent_folder_id` unchanged. Persist
   the successful tool's structured upload response immediately with the
   `library.py record-upload SHA --part N` through stdin; a remote ID must not
   live only in this chat. The structured response must contain the actual
   successful `success`, `id`, `title`/`name`, `parent_id`/`parent_folder_id`, and
   canonical `url`. Do not fabricate a missing required field.
4. If a part already has a remote ID, use that exact ID for metadata and fetch.
   If an attempt exists without a recorded remote ID, return `held` for
   reconciliation; never issue another upload, invent a new name or infer that
   the original attempt failed. An interrupted verification may be repeated
   against its known remote ID; upload attempts are never replayed.
5. Read the known file's metadata, including ID, name, size, parents, canonical
   Drive URL and actual permissions. Request checksums if supported; the
   connector may omit them, so do not claim a provider checksum was returned.
   Fetch the exact canonical URL as raw media with `download_raw_file: true`
   and `include_base64: false` when supported. This obtains a streamed download
   reference rather than binary content in the conversation.
6. Pass `{"metadata": <structured metadata>, "fetch": <structured fetch>}`
   together through stdin to `library.py verify SHA --part N`. Use the exact returned MCP structured
   content, not an assumed normalized shape. The helper streams complete bytes
   in memory and checks identity, privacy, size, SHA256 and MD5. Never interpolate
   a signed download URL into shell arguments, environment variables, a prompt
   or a saved file. For a terminal stdin command, wait for its echo-disabled
   one-line JSON prompt and supply the JSON once. A size match, successful
   upload response or completed worker turn is insufficient verification.
7. After a part is verified, use `library.py release-stage SHA --part N` to
   release only that sealed verified RAM stage before preparing the next part.
   After all raw parts are verified, `library.py prepare SHA` creates the final
   restore/provenance JSON sidecar. Its index is the next manifest part index;
   perform begin-upload, one upload, record-upload, metadata/fetch, verify and
   release-stage for that sidecar too. An already verified object needs no new
   upload; recheck known remote objects with fresh metadata and full readback
   when fresh verification is required by the parent. The normal coordinator
   context sets `requireFreshReadback: true`: freshly verify **every** known raw
   part and sidecar for the selected assets, even if the object was previously
   marked verified. The result must carry the helper's measured private complete
   readback proof, and every selected part's verification must be no older than
   `readbackMaximumAgeSeconds` when this worker returns. Do not interpret an old
   verified status or metadata-only read as satisfying that fresh check.
8. After every raw part and sidecar is verified, read the final durable manifest
   and index. Report that exact content hash, manifest path and observed remote
   IDs. Do not remove the local source. The coordinator performs authorized
   eviction separately after checking complete cloud protection and live state.

## Mode: restore_asset

Restore only the exact SHA256 selected by the parent. Read its durable verified
manifest with `library.py status SHA` and known remote IDs; do not upload
anything in this mode. Obtain fresh metadata and raw streamed fetch for the
sidecar and call `library.py verify SHA --part N` through stdin. For each raw
part obtain fresh metadata and raw streamed fetch references through the same
connector and identity/privacy checks above, then pass the same metadata/fetch
JSON through stdin to `library.py restore-part SHA --part N`. The helper must verify
every complete part and reassembled original content before completing the
owned bounded local cache object. Observe its configured local reserve and
cache budget; a capacity failure is a hold, never permission to remove unrelated
files or download directly into project paths.

Use `library.py finish-restore SHA` to seal the restored original SHA256 and
byte count. Report the exact owned cache path returned by the helper. Do not
place the asset at its historical project path yourself, replace an existing
file, alter a hardlink, run FFmpeg transformations or change provenance. The
coordinator's migration helper owns any exact-path restoration under canonical
locks and fresh active-run checks.

## Result and holds

Return one JSON object matching `library-worker-output.schema.json` exactly.
Use `mode` equal to the supplied mode and include only actually attempted
selected assets. `verifiedParts` counts successfully verified remote data parts
plus the sidecar; `remoteIds` contains their observed durable IDs.
`verifiedBytes` is original-media bytes successfully protected by a complete
verified object, excluding duplicated staged/readback bytes and sidecar size.
`restoredBytes` is original-media bytes newly restored and fully hash verified.
Never count a partially verified object as protected bytes. For ingestion,
`cachePath` is an empty string and `restoredBytes` is zero. For a successful
restoration, use the helper's exact verified cache path. Held entries may use an
empty manifest or cache path when registration/restoration never completed.

Use top-level `verified` only when every selected ingestion asset completed;
`restored` only when the selected restoration completed; otherwise `held`,
truthfully retaining completed objects and partial-attempt evidence. Give a
bounded factual reason with no secrets or signed URLs. On missing tools, quota
errors, unknown upload outcomes, changed inputs, checksum mismatches, privacy
changes, active-resource conflicts or failed guards, preserve all originals
and report the hold. Do not broaden scope or claim storage was freed: this
worker does no source eviction.
