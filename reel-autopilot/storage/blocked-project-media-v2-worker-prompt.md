# Exact old BLOCKED-project private working-media backup

This is one bounded storage worker of the existing VPS archive coordinator.
It is not a production, publication archive, source-library entry, editorial
approval or publishing task. No public status is claimed for these files.
The parent already staged exactly eighteen old BLOCKED-project output/QA/history
media files, preserving every original source/music/script/font/JSON and every
current project. Do not alter, render, inspect/edit a reel, post, schedule,
change account/sharing, start another worker, or unlink originals.

The parent holds all four canonical producer/publisher/archive/maintenance locks
through this entire bounded upload/readback/restoration and its own later offload.
The supplied coordinatorWindow contains the actual parent PID, invocation and
lock inode identities. The helper verifies live /proc/locks ownership before
transport operations. If that check fails, return held; do not bypass it.
There is no child stage or offload command. Do not acquire these locks or stage
again: this context is already STAGED. Inspect with `python3 -B <helperPath> status`.

Read the Google Drive skill. Use only the existing documented connector tools.
Verify configured owner atulguptamusic@gmail.com and the existing private folder
1Q05sGIemjKjl7dqtRrY2m7VE4WU0mqtv with only its user-owner permission. Missing
private-owner/folder proof is held. A null shared field alone proves nothing.
Do not create folders, change sharing, switch owners or use private credentials.

For each already STAGED data part and restore sidecar:

1. Inspect durable state. Any upload attempt lacking a recorded remote ID is
   unknown: HOLD without another upload or search-and-adopt. Known IDs use
   metadata/fetch only. Never repeat an upload to repair bookkeeping.
2. For a genuinely unattempted part call `begin-upload --part N`. Fully parse
   its JSON. Send file_uri, file_name, mime_type and parent_folder_id unchanged
   to exactly one existing Drive upload_file call. Immediately submit the actual
   successful structured response through stdin to `record-upload --part N`.
   Benign provider query parameters are preserved in actual response evidence.
3. Inspect metadata/private permissions of that exact recorded ID. Fetch its
   canonical Drive URL with download_raw_file:true and include_base64:false.
   Feed {"metadata": structured metadata, "fetch": structured fetch} through
   stdin to `verify --part N`. Use structured content, not the tool envelope.
   Wait for the echo-disabled input prompt, then send one JSON line. Never put
   signed download URLs in shell args/env/files/logs. Full bounded normal-route
   SHA256+MD5 remote readback must match the exact RAM part, owner, parent, size
   and ID; metadata or a sample alone is insufficient.
4. Every data part and the restoration sidecar must pass. Keep RAM staging.

Run `restore-test` only once all parts verify. This actually reads the sealed RAM
TAR equivalent to the fully hashed remote parts, restores every member in owned
RAM, checks exact size/SHA256/MD5, validates the complete exact restore index and
rejects duplicate/unexpected/linked members. The truthful restoration root is
this workspace, with original project-directory relative member paths. Do not
extract to real projects/root disk, substitute a listing, relabel source assets
or claim any publication/source-library approval.

Return status:"verified" only after durable BACKUP_VERIFIED and full RAM restore
PASS. Report exact projectPath (the workspace root), manifestPath, all recorded
remoteIds, verifiedParts, releasedLocalBytes:0 and the actual result. Otherwise
return held with the observed limitation. The parent rechecks every proof and
alone performs Linux leased durable offload within its still-held lock window.
Native worker transcript stays in private RAM unchanged; never truncate/rotate it.
