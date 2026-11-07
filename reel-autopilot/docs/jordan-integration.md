# Jordan, schedules, and user updates

## Verified activation — 3 October 2026

Both existing reporting tasks are confirmed enabled: hourly `6ac0db207f70819190662ae572f9bcd9` starts at **17:00 IST on 3 October**; daily `6ac0db274e208191b7bb8c74be937f2e` starts at **08:00 IST on 4 October**. Their exact saved schedules and successful update evidence are in `../notifications/jordan-handoff-evidence.json`. The scheduler’s separate next-run field was not yet populated; the first recurring execution is not yet verified.

Codex verified Jordan’s fresh VPS read and saved schedule updates, then set the reporting gate to `primary: "jordan"`, `jordanDeliveryEnabled: true` at 2026-10-03T10:51:40.600367+00:00. This is the coordinated channel handover. The bridge now records new eligible events as `pending_jordan` without queuing them into Codex. That status does not prove delivery. Older `queued` events must not be replayed. Follow the live gate if it changes. Existing setup instructions below are reference material: **do not recreate tasks, repeat activation, or change production** during a reporting run.


Checked 3 October 2026, UTC. This note records capabilities actually available in this session; saving it does not create a Jordan schedule.

## Setup history — before the verified 10:51 UTC handover

- The official ChatGPT desktop is installed on the VPS. Jordan's direct access to `srv1422694` was verified on 30 September in `/home/codexmobile/.local/share/chatgpt-dot-vps/connection-verification.json`.
- On this task's first check the desktop service was failed. Its existing supervisor had stopped it when free disk dropped below 256 MiB. After verifying 1.646 GiB free, the service was reset and started. It is active/running with zero restarts at this check. The disk guard was preserved. A running service is not a fresh end-to-end Jordan connection test.
- The tool catalog exposes no `automation_update`, Dot message, or Dot schedule tool. Page auto-update tools exist, but they are not a substitute for this project's local execution and notification workflow.
- Computer Use inventory returned no browser or native app surfaces before and after restoration. Native computer APIs are disabled in this session. This agent did not submit a Jordan UI message or schedule.
- Before handover, notifications used the existing Codex chat through the installed CLI's `codex queue` command. A report-only setup event was accepted. This historical result means queued, not guaranteed read or mobile push delivery. New events now follow the active Jordan gate described above.
- After the user sent the handoff, Jordan initially saved hourly `6ac0db207f70819190662ae572f9bcd9` and daily 08:00 IST `6ac0db274e208191b7bb8c74be937f2e` in a paused state, reported at 10:40 UTC on 3 October. Its delegated read-only VPS check had succeeded at 10:39:20 UTC; systemd bus access was unavailable in that delegated session. Those same schedules were subsequently enabled and verified at 10:51 UTC, as recorded at the top of this document. The paused-state report is historical, not the current state; do not create duplicate schedules.

## What official documentation supports

Jordan can retain responsibilities, use a connected computer, delegate local Codex work, and send progress in ChatGPT. Fixed recurring work requires a saved schedule specifying task, timezone, notification condition, and destination. Ask Jordan to confirm the saved schedule and verify it in Scheduled. [Tasks and memory](https://learn.chatgpt.com/docs/dots/tasks-and-memory)

The desktop app can run local scheduled tasks while the computer and app remain available. The CLI has no Scheduled management interface; prepare/test the workflow through the CLI, and create native schedules through the supported desktop or web interface. [Scheduled tasks](https://learn.chatgpt.com/docs/automations)

Dots can send updates through ChatGPT or separately connected Slack/Teams contact methods. Connecting a contact method alone does not create monitoring. No Slack, Teams, SMS, email, or Telegram destination was selected here. [Message your dot](https://learn.chatgpt.com/docs/dots/channels)

Codex supports an external notification program for turn completion. The local project uses an explicit report bridge instead of a global hook, preventing unrelated tasks or intermediate polls from sending project updates. Desktop/web notification delivery also depends on the user's settings. [Notifications](https://learn.chatgpt.com/docs/notifications), [Advanced configuration](https://learn.chatgpt.com/docs/config-file/config-advanced#notifications)

## Execution and reporting separation

The VPS orchestrator owns reel production, QA, local timing, and immediate platform publishing. It must never create Facebook scheduled posts. Facebook publication happens only when a local slot is due and the guarded upload checks pass. Platform and account IDs, US proxy policy, and the latest authorization belong in the orchestrator's durable configuration.

The notification bridge is `../notifications/bridge.py`, with owner-only receipts and stable event IDs. The active Jordan route records `pending_jordan` without calling `codex queue`. The prior Codex route permits one queue attempt per event, including uncertain outcomes. Routine unchanged polls are silent. Daily digest, 72-hour analytics reports, and actionable failures/recovery are appropriate events. A notification never starts production or repairs a failed publish on its own.

## Current Jordan reporting handoff

`jordan-reporting-handoff.md` is the current authorized brief: hourly read-only checks with unchanged checks silent, a daily digest at **08:00 Asia/Kolkata**, and summaries when new 72-hour reports appear. Reuse existing reporting tasks, preserving any old paused production/preflight task. The requested destination is the user's private Jordan conversation. No second producer, publisher, analytics collector or timer manager is authorized through this handoff.

The existing enabled reporting schedules use `/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/reel-autopilot/notifications/reporting-channel.json` as their delivery gate. Missing/unverified configuration defaults to Codex remaining primary. Jordan recurring delivery requires `primary: "jordan"`, `jordanDeliveryEnabled: true`, and the recorded verification evidence. These conditions were opened during the verified handover. Jordan never changes this file or recreates the schedules; future channel changes require coordinated verification. If the gate closes, recurring delivery must become silent. Enabled monitoring with a closed delivery gate is not active Jordan delivery.

The helper includes stable notification IDs and receipt paths. Already `queued` Codex events must not be replayed. When the bridge records `pending_jordan`, it exposes sanitized summaries, verified public-link formats and approved report paths for Jordan's single-channel relay. Jordan should keep stable delivered-event IDs in its own task notes, without modifying the VPS reporting workflow.

### Read-only status command

```bash
python3 -B /home/codexmobile/Documents/Codex/2026-07-10/update-yourself/reel-autopilot/scripts/jordan-status.py
```

The command reads only allowlisted project JSON receipts and timer metadata. It reports current UTC/IST time, hostname, schedule settings, disk availability, timer states, run status, local publication evidence and public URLs, analytics freshness/paths, notification IDs and the delivery gate. It does not import the operational controller, start workers, write state, read secrets or worker prompts, or make network requests. Publication links come from verified local receipts; this is not a fresh network publication check. A stable fingerprint ignores clock age and timer running/waiting transitions so routine polls remain quiet.

On 3 October at 10:37 UTC the command passed an in-process audit that rejected file writes, filesystem mutation, network calls, and every subprocess except the exact `systemctl --user show` read. It returned host `srv1422694`, one known run, and the Codex-primary gate. That test did not activate a Jordan schedule.

Do not edit desktop internal databases, invent private backend calls, read auth stores for messaging, or treat a handoff file as proof of activation.

## Operational checks

```bash
systemctl --user show chatgpt-dot-desktop.service -p ActiveState -p SubState -p NRestarts
df -h /home/codexmobile
```

Keep the existing disk guard. If the desktop stops for space, recover audited regenerable files before restarting it. The VPS worker can remain independent of the desktop UI, but it still requires available disk, valid Codex authentication, sufficient account usage, source downloads, and valid platform/proxy access.

The existing password-protected viewer is `http://localhost:6087/vnc.html?autoconnect=1&resize=scale`; VNC is on port 5907. Both bind loopback only and were observed listening during this check. Use an existing private forward or SSH tunnel for a user UI handoff. Do not publish the viewer or its password. A running desktop and the older direct-connection receipt do not prove a new saved Jordan schedule.
