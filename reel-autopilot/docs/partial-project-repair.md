# Audited pre-export partial project repair

The current owner instruction is “check if posting is happening or not fix errors i need fast deployment”. The local `request-partial-repair` action supports only the normal returned BLOCKED first attempts `20261008T044123Z` (John lap steel) and `20261008T064505Z` (Ringo/Paul piano). Their source maps, narration and test exports exist, but a completed export and producer QA do not. This is a distinct recovery from completed-export adoption or interrupted-worker continuation.

Do not queue this recovery until a real successful benchmark establishes that the retained full render fits the unused ordinary 35-minute repair while leaving at least 15 minutes for QA. A failed, stale, changed or insufficient benchmark fails closed. This capability creates no request, worker, timer, completed export or upload by installation.

The operator creates an exclusive private singly linked mode-0600 file at `state/partial-repair-requests/RID.json` with these fields:

- `schemaVersion: 1`, `kind: owner_partial_project_repair`, `authorized: true`;
- exact `runId`, canonical retained `projectPath`, and `exactUserInstruction` quoted above;
- current zoned `requestedAt` and `expiresAt`, at most twelve hours apart;
- `runSha256`, `producerResultSha256`, `settingsSha256`, `authorizationSha256`, `artistFocusSha256`;
- `evidenceSha256` from `_partial_project_evidence(project)`;
- `immutableInputsSha256` from `_partial_immutable_inputs(project, evidence)`;
- `historicalRecordsSha256` from `_partial_history(run_folder)`;
- `throughputProofSha256` for the proof below;
- `maximumAdoptions: 1`, `requestSameRunRepair: true`, `allowPublication: false`, `qualityExceptionUsed: false`.

`_partial_project_evidence` checks regular locally owned protected singly linked project artifacts, source hashes, source-key/URL identity, the source-map seal, narration hashes and chronology, and contiguous source-mapped timeline coverage. It hashes all retained project files except dependencies. Existing final export, cover, completed-export QA, independent review or release gate requires a different recovery. Shared external source paths remain immutable and hash-bound. Only Ringo's already recorded `sharedSourceReadOnly` music bed at the exact historical Get Back path/SHA, plus its historical source ledger, may retain their known owner/group, mode-0664 and fixed link counts. This does not allow another alias or source exception and never changes old permissions or bytes. The immutable map freezes research, sources, prepared clips/frames/fonts/audio, composition/captions/timeline, exact renderer helper and pinned configuration through producer handoff.

The required proof is `runs/RID/partial-repair-throughput.json`:

```json
{
  "schemaVersion": 1,
  "kind": "partial_repair_throughput",
  "status": "PASS",
  "runId": "RID",
  "projectPath": "<canonical retained project>",
  "checkedAt": "<actual UTC measurement completion>",
  "finalFrames": 731,
  "repairWorkerSeconds": 2100,
  "qaReserveSeconds": 900,
  "codeSha256": {},
  "browserExecutable": "<canonical actual browser executable>",
  "rendererRuntimeFiles": ["<canonical actual renderer runtime file>"],
  "runtimeSha256": {},
  "baseline": {
    "command": ["<actual command and flags>"],
    "frames": 12,
    "elapsedSeconds": 60,
    "returncode": 0,
    "fullDecode": true,
    "videoPath": "<run_folder>/partial-repair-benchmark/baseline.mp4",
    "videoSha256": "<actual export SHA256>"
  },
  "candidate": {
    "command": ["<actual command and flags>"],
    "frames": 12,
    "elapsedSeconds": 12,
    "returncode": 0,
    "fullDecode": true,
    "videoPath": "<run_folder>/partial-repair-benchmark/candidate.mp4",
    "videoSha256": "<actual export SHA256>"
  },
  "estimatedRenderSeconds": 731
}
```

Numbers above illustrate the schema, not measured results. In `same_frame_sample` mode both tests must actually succeed and decode, measure the same at-least-twelve-frame range with the same composition/style, and preserve their exports in the exact owned run benchmark directory. The estimate is `candidate.elapsedSeconds / candidate.frames * finalFrames`, must be faster than baseline, and together with the QA reserve must fit 2100 seconds. The proof is valid for at most one hour. `codeSha256` exactly binds absolute paths for `src/index.ts`, `src/Root.tsx`, `src/Video.tsx`, `src/Captions.tsx`, timeline/captions/caption-pages JSON, `scripts/render.py`, package/lockfile and tsconfig, plus remotion.config.ts when present. `runtimeSha256` exactly contains `browserExecutable` and every `rendererRuntimeFiles` path; their current bytes must still match. Save benchmark artifacts outside the partial project, so its evidence map remains stable.

`measurementMode: full_timeline` permits a preserved baseline of at least twelve frames and an actually completed candidate covering every final frame. Its measured total wall time, including startup and composition, becomes the render estimate; the candidate plus at least 900 seconds must still fit 2100 seconds. `fullTimelineVerification: {path, sha256}` binds a private singly linked technical report with kind `full_timeline_caption_strip_measurement`, status PASS, matching run/project/video/component hashes, all final frames at 1080×1920/30fps, complete decode, unchanged inputs/audio, exact alpha-equivalence evidence and measured uncropped ink for every caption state. The report must explicitly set `technicalOnly: true`, `productionQa: false` and `releaseApproval: false`; it grants no producer QA or independent review approval. Report total elapsed time cannot exceed the conservative candidate elapsed time.

Actual Remotion command arrays specify the bound browser with `--browser-executable=...`. A direct full-timeline Python/CDP candidate instead supplies `browserLaunchProof: {path, sha256}` for a private singly linked kernel-observed launch receipt. It records the real browser executable/SHA/argv, actual worker and caption-runtime argv, PID/start-time/process-group identities and observation time, plus the exact capture.cjs/worker.py/controller.py hashes included in `rendererRuntimeFiles`. Never insert a synthetic CLI flag into an observed command.

After inspecting the real proof and protected request, run only the canonical coordinator:

```bash
python3 reel-autopilot/scripts/control.py request-partial-repair \
  --run-id RID \
  --partial-repair-request /home/codexmobile/Documents/Codex/2026-07-10/update-yourself/reel-autopilot/state/partial-repair-requests/RID.json
```

The action acquires producer, publisher, archive and maintenance guards. It checks stopped project processes, current owner authority and Beatles focus, unused original repair, disk reserve accounting for the retained allocation, absence of publication/Story/archive/recovery evidence and unchanged original producer records. Before binding the run it exclusively writes immutable mode-0600 `partial-repair-request-audit.json`, preserving the complete original run and phase/history. A partial audit cannot be replayed. It only binds the exact project/title, adds a request marker and queues `repairRequested: true`; BLOCKED status and original counts/failure remain.

The existing producer consumes the request. It rechecks request/audit hashes, authority, benchmark freshness/runtime, retained evidence and history under publisher/archive/maintenance guards before durably reserving `repairAttempts: 1`. No new production attempt or expanded allowance is granted. A launch failure consumes that one repair. The appended coordinator instruction freezes story/source/narration/caption design and keeps rendering and QA sequential. Sampled candidates use the measured runtime and rebuild absent temporary assets. A completed full-timeline candidate is independently copied byte-for-byte into output/reel.mp4 after its SHA is checked; it is never hardlinked or rerendered just to redo QA. The old final-pipeline.py is not run unchanged because it starts the slow renderer. Fresh render-inputs.json remains a flat input-path-to-SHA256 map for the retained checker, with benchmark provenance stored separately. The producer must complete genuine current-export QA and actual image inspection before returning READY_FOR_REVIEW. Immutable inputs and original history are rechecked before the existing independent review and release gate. Only the coordinator may later publish under the existing proxy, spacing, daily cap and immediate-only Facebook rules. This recovery itself authorizes no publication.

An explicitly audited interruption may continue only the existing repair's remaining seconds using the ordinary checkpoint/replay guards. Partial-only continuation additionally rechecks the private original request/audit, unchanged authority/settings and request expiry, original production counts/scope, immutable story/source hashes, original producer history and hash-bound candidate/runtime proof before consuming a checkpoint. One-hour throughput freshness remains mandatory for initial adoption and sampled renders. A previously audited completed full-timeline candidate may be copied later within the same remaining grant without a new performance benchmark; its original proof timestamps/digest stay unchanged and every current input/runtime/export hash is still checked. This does not extend the owner's twelve-hour request expiry. A present full candidate installation must be an independent singly linked exact copy; a sampled render plus its QA reserve must fit the remaining grant. The same completed-copy/current-export-QA instructions carry into the continuation. After the worker returns, immutable/history/candidate checks run again before independent review. A hold reserves no continuation, a launched failure spends only the already remaining allowance, and neither path resets attempts or rewrites original evidence.
