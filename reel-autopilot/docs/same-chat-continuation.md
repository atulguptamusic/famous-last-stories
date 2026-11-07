# Same-chat FLS continuation

The owner requested on 21 October 2026: “okay now keep making and posting automatically viral reels here and post accordingly okay without my intervention”, then clarified “in this chat do”.

The saved activation is `state/same-chat-continuation.json`. It targets only root chat `01a08a03-13bf-79f3-bcc8-3b311d3759f4`. The existing `fls-autopilot-maintain.timer` invokes `scripts/same_chat_continuation.py tick` through a service pre-start hook every 15 minutes. This queues one bounded continuation with the installed `codex queue` CLI. It does not start a detached producer, another app server, another user-facing thread, a new scheduler, or an uploader. The production timer remains disabled.

Queue acceptance is not delivered-message or production confirmation. Each cycle's durable journal is written before queueing. A pending or ambiguous attempt is never sent twice. The receiving root must validate that activation is enabled, that the exact cycle is current and pending, and that the root thread matches. Then:

```
python3 -B reel-autopilot/scripts/same_chat_continuation.py ack --cycle-id CYCLE_ID
python3 -B reel-autopilot/scripts/same_chat_continuation.py pulse --cycle-id CYCLE_ID --run-id REAL_RUN_ID
```

Do the actual research, script, edit and render in this chat. Continue existing active foreground work before reserving a fresh project. Observe fresh sources, inventories, current artist focus, pinned Remotion, narration/music/caption checks, real producer QA and actual independent review. The existing coordinator alone publishes and shares Stories. A new Post message is not required.

Pulse before long phases and at least once per hour; keep the real run binding stable. When one cycle ends, finish with a truthful outcome:

```
python3 -B reel-autopilot/scripts/same_chat_continuation.py finish --cycle-id CYCLE_ID --run-id REAL_RUN_ID --result READY --reason 'Reviewed final export is READY; canonical publisher owns its release.'
```

Use `PUBLISHED` only when the real run has verified platform receipts. Use `BLOCKED` with the actual retained-work limitation, or `IDLE` if there is no eligible work. READY/PUBLISHED cycles can be reconsidered after 30 minutes; blocked cycles wait one hour. The timer suppresses wake-ups at the daily ceiling, attempt ceiling or full ready queue. The canonical publisher separately enforces ordinary slots, the 105-minute gap, platform limits, route verification, release gates and duplicate reservations. Facebook publication remains immediate at the VPS release time, never platform scheduled.

Unacknowledged requests and expired two-hour active leases generate at most one attention report per cycle through the existing reporting gate. They do not launch competing work. The VPS/app server must be running for `codex queue` to deliver; no claim of unattended execution is established merely by installing this hook.

If the owner asks to pause or stop autonomous production, set the activation's `enabled` to false under the continuation lock and preserve all pending journals. Do not acknowledge an old queued prompt after disabling it. Do not change the standing publication authorization or erase current work merely to pause wake-ups.
