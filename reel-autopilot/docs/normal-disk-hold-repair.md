# Normal pre-export disk-hold intake — 17 October 2026

The owner requested `post one more now asap`. The initial worker for run
`20261017T103121Z` normally returned BLOCKED before its full export because
measured final-video bytes could not fit above the disk reserve. Its original
95-minute production history and normal returned result must remain unchanged.
This is not an interrupted-worker, OOM or model-overload continuation.

`scripts/disk_hold_repair_intake.py` supports only this run and
`remotion-auto-beatles-strawberry-tree-jump-20261017T103121Z`. It validates a
fresh, protected exact-run owner request; original run/result/prompt/log hashes;
source manifests and actual footage; the sealed claim map and narration times;
the complete retained timeline and media; original independent-review policy;
Beatles focus; absence of any worker, upload, archive or previous repair; and
the normal disk reserve. It acquires the existing producer, publisher, archive
and maintenance locks and rechecks the inputs before reserving anything.

The action exclusively writes a private audit preserving the original run and
hashes. It binds only the retained project/title and a pending ordinary repair.
The initial run remains BLOCKED, productionAttempt remains1, and no repair
attempt is allocated until the existing producer actually reserves its one
ordinary35-minute repair. Registration never starts a worker, creates an export,
claims READY/PASS, grants a review exception or authorizes publication.

Request path:
`state/disk-hold-repair-requests/20261017T103121Z.json`, mode0600. The exact
required field set is exported as `FIELDS` by the intake module. It contains:

- schemaVersion1, kind `owner_normal_disk_hold_repair`, authorizedtrue;
- exactUserInstruction `post one more now asap`, runId and exact projectPath;
- requestedAt/expiresAt with a fresh, at most12-hour authorization window;
- runSha256, producerResultSha256 and historicalRecordsSha256;
- evidenceSha256 and immutableInputsSha256 from `inventory(C, project)`;
- settingsSha256, authorizationSha256 and artistFocusSha256;
- maximumAdoptions1, requestSameRunRepairtrue, allowPublicationfalse and
  qualityExceptionUsedfalse.

`history(C, run_folder)` returns the required original result/log/prompt map.
Do not modify the retained project between taking these inventories and intake.
Do not regenerate request hashes to evade a rejected historical or media seal.

After creating the complete request and freeing enough space, invoke the
canonical coordinator:

```bash
python3 scripts/control.py request-disk-hold-repair \
  --run-id 20261017T103121Z \
  --disk-hold-repair-request /home/codexmobile/Documents/Codex/2026-07-10/update-yourself/reel-autopilot/state/disk-hold-repair-requests/20261017T103121Z.json
```

Then start the existing `fls-autopilot-produce.service` or let its timer drain
the pending ordinary repair. Never create another worker/scheduler. The repair
preflight rechecks the exact audit, request, original history and retained
inputs before reserving the unused35-minute allowance. The prompt requires
preserving the old capacity/deadline evidence, measuring fresh free space and
throughput against the actual new repair reservation, then completing the
missing export and real final QA. Sources, sealed maps, narration, timeline,
captions, media and renderer code remain frozen and are rehashed before review.
Only the capacity-check helper may be adapted to read the new actual repair
reservation, with its before/after hashes retained. A failed check remains a
truthful BLOCKED outcome. Normal independent review and publication gates follow.

The new exact direct timing literal is supported by `timing_authorization.py`
only with `overrideMinimumGapForThisRun:false`. Once READY, the existing
hash-bound immediate-request/publisher path may publish this requested reel;
there is no spacing, review, US-route, duplicate, Story or daily-limit waiver.

Offline validation:

```bash
python3 -m unittest discover -s tests -p 'test_normal_disk_hold_repair_intake.py'
python3 -m unittest discover -s tests -p 'test_post_one_more_literal_timing.py'
```
