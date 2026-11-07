# Automatic VPS storage maintenance

Owner authorization, 19 October 2026: “can you make auto storage fixation schedule task that will fix storage in vps so i dont have to manage it man”.

The existing `fls-autopilot-maintain.timer` checks storage every fifteen minutes through a service `ExecStartPre` hook. It runs **before** the coordinator takes `maintenance.lock`. No additional production, publication or archive scheduler is created. A failed observer must not prevent the existing analytics maintenance action.

At less than **4 GiB free**, the observer attempts the reviewed, bounded npm download-cache cleaner when all four canonical coordinators are idle. The cleaner only considers owned, single-link, regular files in the exact `_cacache/{content-v2,index-v5,tmp}` subtrees that have not changed for at least 24 hours. It checks package processes, holds Linux writer-excluding leases, and records each removal. A run is limited to 256 files and 512 MiB. Credentials, dependencies, Codex sessions, project code, footage and QA are outside its scope.

If more space is needed, it requests only the existing `fls-autopilot-archive.service`, with a fifteen-minute request cooldown. That coordinator retains its original source intake, published-project scope, fresh complete private Drive readback, Stories coverage, retention and writer guards. Its existing timer continues independently. The live pressure watermark is raised from 3 to 4 GiB; no eligible file classes or verification requirements are relaxed. Protected, held, missing-proof and ambiguous-upload objects remain held. A service-start request is never recorded as recovered bytes.

The producer service has an `ExecCondition` using the **unchanged canonical production disk budget**, including its private-library reserve and remaining project budget. If insufficient, it requests recovery and skips that new invocation. When measured space meets the same budget, the ordinary producer timer can start it automatically. It neither stops a current worker nor disables a timer. Healthy production admission does not depend on the new observer configuration being valid; the original coordinator still enforces its own checks.

State: `reel-autopilot/state/automatic-storage.json`. Authorization: `reel-autopilot/storage/automatic-maintenance.json`. Reviewed helper hashes and activation evidence are under `reel-autopilot/state/automatic-storage-setup-20261019/`.

Healthy checks and expected busy deferrals are quiet. New production-space waits, two-hour unresolved episodes and measured buffer recovery use the existing Codex-chat notification bridge. Private notice records retain stable IDs. Only accepted queue receipts are marked enqueued; this is not delivery confirmation. Failed/unknown already-attempted bridge receipts remain held without replay. Pre-enqueue failures may retry the same ID; bounded retries rotate rather than starving newer events. Distinct configuration/code generations get distinct failure notices.

The routine cannot create unlimited disk space. If Drive access fails, backups are ambiguous, or all remaining files are protected, it preserves those files and reports the unresolved condition rather than deleting unverified originals or weakening the reserve. It does not buy storage, change accounts, schedule Facebook posts, publish content, or start another content worker.
