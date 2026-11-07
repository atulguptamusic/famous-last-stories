# Status updates through one verified reporting channel

This adapter records project events and chooses one reporting route. Until a verified Jordan handover, it uses the installed, supported `codex queue --thread … --message …` command to send report data to the user's existing Famous Last Stories chat. After a verified handover, it records events for Jordan without sending a duplicate Codex message. It is not a publisher and does not create, enable or verify Jordan schedules. No tokens or external messaging credentials are used.

`config.json` contains the user chat ID confirmed by the root agent. The implementation never guesses a destination from the worker's environment: child runs have different thread IDs.

## Integration

Import `bridge.py` via `importlib.util.spec_from_file_location`, then call:

```python
bridge.enqueue({
    "event_id": "daily-summary-20261004",
    "kind": "daily_summary",
    "summary": "7 reviewed reels posted. One failed footage QA and was held.",
    "links": ["https://www.youtube.com/shorts/EXAMPLE_ID"],
    "reports": ["/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/reel-autopilot/reports/daily-20261004.md"]
})
```

Use real verified counts/links. Accepted kinds: `setup`, `daily_summary`, `analytics_report`, `attention`, `recovered`. Event IDs must be stable and meaningful, e.g. `quota-youtube-20261004`, `daily-summary-20261004`, `analytics-20261006`. Repeated polls of the same condition must reuse its event ID. Suppress routine unchanged status and routine individual publication updates; include links in the daily digest.

CLI alternative:

```bash
python3 /home/codexmobile/Documents/Codex/2026-07-10/update-yourself/reel-autopilot/notifications/bridge.py /absolute/path/to/event.json
```

`--dry-run` validates and formats without queuing. The event file accepts only summary text, public FB/YT links, and project report paths. Credentials, embedded URL credentials, arbitrary link destinations, secret-store paths, and oversized payloads are rejected.

## Delivery semantics

- With Codex as primary, a receipt is persisted **before** the one CLI attempt.
- A repeated event ID is suppressed, even after a failure, timeout, or crash. An uncertain outcome must be reconciled rather than automatically resent.
- `pending_jordan` means a validated event was durably recorded for the Jordan reporting task. No `codex queue` subprocess runs for that event. It does **not** mean Jordan fetched it, sent a message, or the user received it; `delivery_confirmed` remains false.
- `queued` means the CLI accepted the message; it does not prove the user read it or that a mobile push arrived.
- `unknown` means the CLI timed out. Do not retry with a new event ID to evade duplicate protection.
- `failed` means the CLI did not accept or could not execute. The event remains in the local outbox.
- `disabled` means `config.json` intentionally disables this channel.
- The notification text explicitly tells Codex to relay status only and leave production to the existing orchestrator.

Receipts remain in `notifications/state/`; `notifications/latest.json` is the latest attempt. Files are owner-only. No global Codex `notify` hook is installed, avoiding notifications from unrelated projects.

## Verified Jordan routing gate

`config.json.reporting_channel_file` points to `notifications/reporting-channel.json`. Routing switches to Jordan only when all four conditions are true:

- `primary` is `jordan`.
- `jordanDeliveryEnabled` is exactly `true`.
- `confirmedScheduleIds` is nonempty.
- `verifiedAt` is present.

A missing gate, closed flag or missing verification evidence preserves Codex reporting. `config.json.enabled: false` disables the adapter before either route is used. Keep the adapter enabled for `pending_jordan` event creation. The legacy `jordan_schedule_enabled` config flag is informational and does not select the route.

Only the coordinating setup task should open the gate after checking actual saved schedule IDs, enabled state, timezone, destination and a successful live VPS read. A saved but paused Jordan task is not ready for recurring delivery. Jordan must never alter the gate or notification configuration. This helper checks the local evidence fields; it does not query the remote schedule service or prove future runs will succeed.

The reporting brief is `../docs/jordan-reporting-handoff.md`: hourly checks stay silent without meaningful changes, daily digest at 08:00 Asia/Kolkata, and summaries of newly available 72-hour reports. Jordan should relay only new `pending_jordan` events, record stable delivered IDs in its own task notes, and avoid replaying events already `queued` to Codex. Unknown outcomes must be reconciled, not sent again with a different ID.

Inspect the current gate and sanitized events using the read-only command:

```bash
python3 -B /home/codexmobile/Documents/Codex/2026-07-10/update-yourself/reel-autopilot/scripts/jordan-status.py
```

Its `notifications.effectivePrimary`, `primaryLabel` and `codexQueueActive` mirror current bridge routing. The retained `primaryUntilVerifiedHandover` key now returns the same current label for compatibility, rather than always saying Codex. `codexBridgeEnabled` reports adapter configuration, not whether Codex is the selected delivery route. Every event includes its receipt path; pending Jordan events also expose sanitized summary text, public links and approved local report paths. No worker prompts, credentials or private download links are included.

The coordinator's `state/status.json` uses the same verified-gate rule in its `notifications` label and structured `notificationRouting` fields. This replaces the obsolete hardcoded “Jordan schedule not yet available” banner. A missing or malformed gate cannot activate Jordan. Status reporting preserves the existing queue/publication fields and never calls a producer or notification sender.

Changing the gate does not replay historical events. If Jordan becomes unavailable after handover, hold/reconcile its pending events before returning to Codex; do not assume unsent or create duplicate events. A receipt or enabled schedule alone is not delivery confirmation.

## Validation

Run `python3 -m unittest discover -s /home/codexmobile/Documents/Codex/2026-07-10/update-yourself/reel-autopilot/notifications -p 'test_*.py' -v`.

Five bridge tests verify credential/destination rejection, ambiguous-send suppression, queued-versus-delivered semantics, verified-gate `pending_jordan` persistence without a Codex subprocess, and fallback to Codex when gate verification is incomplete. These tests use temporary fixtures and never send live notifications. The earlier live Codex setup test used the single stable ID `setup-notification-20261003`; Jordan activation and message delivery must be verified separately.

Three additional status regression tests cover closed/missing/malformed gates, an active verified gate without a delivery claim, and disabled notifications. They compare routing with the read-only Jordan helper, preserve the saved status contract, and reject any attempted worker or notification call. Their only writes are temporary test fixtures.
