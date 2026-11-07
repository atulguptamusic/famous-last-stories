# Facebook Stories after reel publication

User authorization on 3 October 2026: “i mean post it on stories alwayys post this and also future reels”.

Scope: the current Beatles Lucy bass reel (run 20261003T140305Z) and subsequent Famous Last Stories reels. No historical batch is implied. The separate configuration is `config/facebook-stories-authorization.json`; the original hash-bound reel authorization remains unchanged.

The existing VPS publisher owns Story publication, using the configured US proxy with both HTTP transports verified. It shares the approved video after the reel is verified public. Facebook scheduling is prohibited. This adds no second production scheduler, no new Reel upload and no YouTube reupload.

Meta requires a fresh Story video upload: a video already used in a published post cannot itself be used as the Story upload ID. The same approved video bytes may be uploaded in a separate Story session. Stories have a 60-second video cap. Longer source reels are represented by consecutive verified segments preserving the entire approved video and sound.

All attempt, receipt, route and coordinator evidence lives outside the archived project, under `runs/<run-id>/facebook-stories/`. A durable attempt precedes each remote mutation. Ambiguous attempts are reconciled by known remote IDs; the system does not create another copy. A Story failure cannot downgrade or repeat a verified Reel or Short.

The publisher and archiver share locks to protect media. The explicit current reel has an exact SHA-256 verified RAM copy because its project was archived and locally offloaded during setup. It can be removed after Story completion while retaining the manifest and receipt. Future sharing happens before archival can release the final video.

Canonical manual command: `python3 scripts/control.py share-story --run-id <registered-run-id>`.
The existing publisher timer checks any deferred Story even if there is no new READY reel. Status reads merge Story sidecars instead of changing a sealed reel receipt.

Official API source: https://developers.facebook.com/docs/page-stories-api/ (guide last updated 30 July 2026). The documented flow uses `/PAGE/video_stories` start and finish, binary transfer to the returned rupload endpoint, and `/PAGE/stories` for post/media identity and published-state verification. Use the returned Story URL; do not manufacture a URL from a Reel ID.
