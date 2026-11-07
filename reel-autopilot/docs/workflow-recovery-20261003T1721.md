# Workflow recovery following 17:21 UTC check

## Verified state and actions

The approved Beatles Lucy reel did not upload at the 17:00 UTC slot. The
US routing wrapper stopped before launching any platform command because its
YouTube-transport location-service response was not HTTP 200. That old log did
not retain the status; its cause remains unknown. No platform preflight, upload
attempt, receipt or remote ID exists for that failed invocation.

One fresh transport-only check returned HTTP 200 through both Requests and
httplib2, with US country and the configured fixed exit. All 35 release-gate
artifact hashes still match. The exact approved export was returned to READY.
The failed 17:00 slot, ledger and local hold history were preserved. The next
normal eligible slot is 19:00 UTC on 3 October / 00:30 IST on 4 October. This is
not a publication receipt and does not guarantee a future network check passes.

The shared routing checker now retries only read-only location-service HTTP
429/500/502/503/504 responses, up to three requests with one/two-second gaps.
Permanent errors, TLS/connection failures, non-US country or an unexpected exit
remain closed. No publisher command is retried by that checker. Its 26 tests
passed. No endpoint or proxy authentication change was made.

The Jimmy Page Kashmir worker was OOM-killed at about 17:17 UTC. Its complete
20.3MB export is retained, but browser/technical/visual QA, delivery handoff and
independent approval are incomplete. No publication is authorized for it yet.
The stale PRODUCING record was corrected to BLOCKED with the actual failure.
A run-local owned/hash-bound audit queues one continuation using exactly 2,286
seconds of the original 5,700-second grant. The conservative elapsed time is
3,414 seconds, calculated using later journal receipt timestamps. No extra
producer allowance or repeated continuation is granted. It waits for the normal
1,500MiB disk reserve, then completes producer QA and fresh independent review.

The coordinator now binds workers to their actual systemd invocation and phase.
The installed ExecStopPost hook records known failed invocations promptly so a
later successful LOW_DISK check cannot leave the crashed run looking active.
The same 3GiB memory cap, CPU limits and production reserve remain unchanged.
Production instructions run render/FFmpeg/browser/Whisper sequentially, require
render concurrency one, and close the owned browser before ASR. Coordinator
regressions: 85 tests passed; unit syntax verified.

## Scoped cleanup and remaining limits

Orphan regenerable render scratch cleanup released 302.38MiB from /dev/shm.
One unused regenerable HyperFrames GGML model-download cache released 141.12MiB
on disk. Its SHA256 matched the primary HuggingFace LFS pointer and the installed
CLI automatically downloads the missing cache when needed. Current Python
Whisper models, installed libraries, authentication, QA, code, source footage
and final outputs were preserved. Kernel read leases/inode/hash guards protected
the removed files. Exact receipts and sources are recorded in
storage/cleanup-receipts/20261003T173936.165564Z-RAM-disk-recovery-summary.json.

Disk remains below the 1,500MiB reserve. The continuation is queued rather than
running; new production cannot start yet. A successful Beatles publication and
verified backup/offload may restore the reserve. Continuous eight-reel daily
production is not established. All four original timers are enabled/active;
there is no duplicate producer or scheduler. Jordan recurring report delivery
remains unverified; pending events must not be described as delivered messages.
