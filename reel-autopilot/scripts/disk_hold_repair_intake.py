"""Exact owner intake for a normally returned, pre-export disk hold.

This is not an interrupted-worker continuation. It binds one retained project
and queues its unused ordinary repair; the coordinator alone renders, reviews
and publishes. Original producer history and the 95-minute attempt stay intact.
"""
from contextlib import ExitStack
from datetime import datetime, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import stat


RUN_ID = '20261017T103121Z'
PROJECT = 'remotion-auto-beatles-strawberry-tree-jump-' + RUN_ID
INSTRUCTION = 'post one more now asap'
FIELDS = {'schemaVersion', 'kind', 'authorized', 'exactUserInstruction',
          'runId', 'projectPath', 'requestedAt', 'expiresAt', 'runSha256',
          'producerResultSha256', 'historicalRecordsSha256', 'evidenceSha256',
          'immutableInputsSha256', 'settingsSha256', 'authorizationSha256',
          'artistFocusSha256', 'maximumAdoptions', 'requestSameRunRepair',
          'allowPublication', 'qualityExceptionUsed'}
FORBIDDEN = ('projectPath', 'publishStartedAt', 'receipt', 'slot', 'archive',
             'repairRequested', 'repairStartedAt', 'repairReason', 'repairAttempts',
             'repairResumeRequested', 'repairResumeReservations', 'produceResumeRequested',
             'produceResumeReservation', 'reviewHandoffRequested', 'reviewHandoffReservation',
             'producerServiceExit', 'capacityContinuationReservation', 'ownerPublication',
             'diskHoldRepairIntake', 'adoptedBlockedProject', 'partialRepairRequest')


def _time(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    assert result.tzinfo is not None, 'Disk-hold timestamps require a timezone'
    return result


def _raw(C, path, parent, label, maximum=256 * 1024 * 1024):
    raw = C._owned_request_bytes(path, parent, maximum, label)
    assert Path(path).stat().st_nlink == 1, label + ' must be singly linked'
    return raw


def history(C, folder):
    return {str(folder / name): hashlib.sha256(_raw(C, folder / name, folder,
            'Original disk-hold producer history')).hexdigest()
            for name in ('producer-result.json', 'producer.log', 'producer-prompt.md')}


def inventory(C, project):
    """Read actual incomplete artifacts; never manufacture final QA or PASS."""
    project = Path(project)
    assert project == project.resolve() and project.parent == C.WORK and project.name == PROJECT, 'Unexpected retained disk-hold project'
    evidence = {}
    def add(value, outside=False, claimed=None):
        p = Path(value); p = p if p.is_absolute() else project / p
        allowed = C.WORK if outside else project
        assert p == p.resolve() and p.is_relative_to(allowed), 'Unsafe disk-hold artifact path'
        # Optional empty logs are bound by their real empty-byte hash below.
        info = p.lstat()
        assert stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o022 and info.st_nlink == 1, 'Unprotected disk-hold artifact'
        if info.st_size:
            raw = _raw(C, p, allowed, 'Retained disk-hold artifact')
            digest = hashlib.sha256(raw).hexdigest()
        else:
            digest = C.sha(p)
        if claimed is not None: assert digest == claimed, 'Retained disk-hold artifact hash differs'
        evidence[str(p)] = digest
        return p
    for name in ('delivery.json', 'output/reel.mp4', 'output/cover.jpg',
                 'qa/production-review.json', 'qa/autopilot-gate.json'):
        assert not (project / name).exists() and not (project / name).is_symlink(), 'Completed export/release evidence requires another intake'
    required = ('research/sources.json', 'research/source-map.json', 'research/final-edit-plan.json',
                'research/autopilot-topic.json', 'qa/production-provenance.json', 'src/index.ts',
                'src/Root.tsx', 'src/Video.tsx', 'src/Captions.tsx', 'src/timeline.json',
                'src/captions.json', 'src/caption-pages.json', 'public/audio/final-mix.m4a',
                'scripts/render.py', 'package.json', 'package-lock.json', 'tsconfig.json')
    for name in required: add(name)
    sources = C.read(project / 'research/sources.json')['sources']
    assert isinstance(sources, list) and sources, 'Disk-hold source manifest is empty'
    by_key = {}
    for source in sources:
        assert source['key'] not in by_key and source.get('url'), 'Duplicate or untracked disk-hold source'
        by_key[source['key']] = source
        add(source['file'], outside=True, claimed=source['sha256'])
    provenance = C.read(project / 'qa/production-provenance.json')
    assert provenance.get('schemaVersion') == 1, 'Disk-hold provenance schema differs'
    locked = provenance['lockedMap']; source_map = C.read(add(locked['file'], claimed=locked['sha256']))
    locked_at = _time(locked['lockedAt']); assert locked_at <= C.NOW(), 'Future source-map seal'
    narration = provenance['narrationArtifacts']; assert narration, 'Retained narration is absent'
    for artifact in narration:
        add(artifact['file'], claimed=artifact['sha256'])
        assert locked_at <= _time(artifact['createdAt']) <= _time(artifact['recordedAt']) <= C.NOW(), 'Narration precedes its source-map seal'
    plan = C.read(project / 'research/final-edit-plan.json'); shots = plan['shots']
    assert plan.get('fps') == 30 and type(plan['durationFrames']) is int and plan['durationFrames'] > 0, 'Invalid retained timeline'
    assert math.isclose(plan['durationSeconds'], plan['durationFrames'] / 30) and shots == C.read(project / 'src/timeline.json'), 'Retained timeline disagrees with plan'
    cursor = 0; shot_ids = set()
    for shot in shots:
        assert shot['id'] not in shot_ids and shot['startFrame'] == cursor and type(shot['endFrame']) is int and shot['endFrame'] > cursor, 'Retained timeline has gaps or duplicate shots'
        shot_ids.add(shot['id']); cursor = shot['endFrame']; source = by_key[shot['sourceKey']]
        original = Path(source['file']); original = original if original.is_absolute() else project / original
        rendered = Path(shot['sourceFile']); rendered = rendered if rendered.is_absolute() else project / rendered
        assert rendered == original and shot['sourceUrl'] == source['url'], 'Retained shot source differs'
        add('public/' + shot['src'])
    assert cursor == plan['durationFrames'], 'Incomplete retained timeline'
    assert source_map.get('clauses'), 'Sealed claim map is absent'
    for clause in source_map['clauses']:
        assert clause.get('text') and clause.get('support') and clause.get('shotIds') and set(clause['shotIds']) <= shot_ids and not clause.get('uncertainties'), 'Unresolved retained claim map'
        assert clause.get('sourceUrl') in {s['url'] for s in sources}, 'Untracked claim source'
    for p in sorted(project.rglob('*')):
        relative = p.relative_to(project)
        if relative.parts[0] == 'node_modules': continue  # Existing pinned dependency link.
        assert not p.is_symlink(), 'Retained project artifact is a symlink'
        if p.is_file(): add(p)
    immutable = {p: h for p, h in evidence.items() if not Path(p).is_relative_to(project) or
                 Path(p).relative_to(project).parts[0] in {'research', 'src', 'public'} or
                 Path(p).relative_to(project).as_posix() in {'scripts/render.py', 'package.json', 'package-lock.json', 'tsconfig.json'}}
    return evidence, immutable


def _validate(C, rid, path, c):
    assert rid == RUN_ID, 'Unsupported normal disk-hold run'
    expected = C.ROOT / 'state/disk-hold-repair-requests' / (rid + '.json')
    assert path and Path(path) == expected, 'Exact registered disk-hold request required'
    raw = _raw(C, expected, expected.parent, 'Disk-hold owner request', 1024 * 1024)
    assert stat.S_IMODE(expected.stat().st_mode) == 0o600, 'Disk-hold request must be private'
    request = json.loads(raw)
    assert set(request) == FIELDS and type(request['schemaVersion']) is int and request['schemaVersion'] == 1, 'Unsupported disk-hold request fields'
    assert request['kind'] == 'owner_normal_disk_hold_repair' and request['authorized'] is True and request['exactUserInstruction'] == INSTRUCTION and request['runId'] == rid, 'Disk-hold owner scope differs'
    assert type(request['maximumAdoptions']) is int and request['maximumAdoptions'] == 1 and request['requestSameRunRepair'] is True and request['allowPublication'] is False and request['qualityExceptionUsed'] is False, 'Disk-hold intake cannot waive attempts, review or publication'
    requested, expires = _time(request['requestedAt']), _time(request['expiresAt'])
    assert requested <= C.NOW() < expires <= requested + timedelta(hours=12), 'Stale or future disk-hold request'
    assert request['settingsSha256'] == C.sha(C.ROOT / 'config/settings.json') and request['authorizationSha256'] == C.sha(C.ROOT / 'config/authorization.json'), 'Disk-hold authority changed'
    folder = C.ROOT / 'runs' / rid
    run_raw = _raw(C, folder / 'run.json', folder, 'Original disk-hold run', 256 * 1024); run = json.loads(run_raw)
    assert hashlib.sha256(run_raw).hexdigest() == request['runSha256'], 'Original disk-hold run changed'
    assert run['id'] == rid and run['status'] == 'BLOCKED' and type(run['productionAttempt']) is int and run['productionAttempt'] == 1 and run.get('producerPhaseActive') is False, 'Run is not the stopped normal initial disk hold'
    assert not any(run.get(key) for key in FORBIDDEN), 'Run already has a project, repair, recovery or publication'
    phase = run['producerPhase']
    assert phase['runId'] == rid and phase['phase'] == 'production_worker' and phase['workerGrantSeconds'] == run['productionWorkerGrantSeconds'] == 5700, 'Original 95-minute production grant differs'
    result_raw = _raw(C, folder / 'producer-result.json', folder, 'Original disk-hold result', 32 * 1024); result = json.loads(result_raw)
    assert hashlib.sha256(result_raw).hexdigest() == request['producerResultSha256'], 'Original normal producer result changed'
    assert result['status'] == 'BLOCKED' and result['reason'] == run['failure'] and result['blockedReasons'] == run['producerBlockedReasons'] and result['provenance'] == {'runId': rid}, 'Normal disk-hold result differs from coordinator history'
    assert result['reason'].startswith('Capacity hold before full export:') and any(s.startswith('CAPACITY_HOLD:') for s in result['blockedReasons']), 'Producer did not normally return a disk-capacity hold'
    assert result['videoPath'] == result['videoSha256'] == '' and result['durationSeconds'] == 0, 'Initial producer already claimed a final export'
    assert (folder / 'producer-result.json').stat().st_mtime <= _time(run['updatedAt']).timestamp() + 1, 'Producer result is newer than its incorporated outcome'
    project = C.WORK / PROJECT
    assert project == project.resolve() and project.is_dir() and result['projectPath'] == request['projectPath'] == str(project), 'Exact retained project differs'
    assert not any(r.get('status') in {'PRODUCING', 'REVIEWING'} for r in C.runs()), 'Another producer/reviewer remains active'
    assert not any(r.get('projectPath') == str(project) for r in C.runs()), 'Another run already owns retained project'
    assert not any(r.get('id') == rid or r.get('projectPath') == str(project) for r in C.publications()), 'Publication ledger already reserves reel'
    assert not any((project / 'publish').glob('*')) and not any((folder / 'facebook-stories').glob('*')), 'Publication or Story evidence exists'
    assert not (C.ROOT / 'storage/archives' / PROJECT).exists(), 'Retained project has an archive outcome'
    assert not any(folder.glob('*repair*')) and not any(folder.glob('*resume*')) and not any(folder.glob('*handoff*')), 'Prior recovery evidence exists'
    focus, _ = C._owner_artist_focus()
    assert focus and focus['artist'] == 'The Beatles' and run['artistFocus'] == focus and request['artistFocusSha256'] == focus['focusSha256'], 'Owner artist focus changed'
    C._check_requested_artist(run, project)
    assert run.get('independentReviewActivation') and not run.get('releaseReviewPolicy'), 'Original independent-review binding is required'
    C.REVIEW_ACTIVATION.validate_run(C.ROOT, c, run, C.NOW())
    evidence, immutable = inventory(C, project)
    assert evidence == request['evidenceSha256'] and immutable == request['immutableInputsSha256'] and history(C, folder) == request['historicalRecordsSha256'], 'Retained inputs or original producer history changed'
    processes = C._blocked_project_process_snapshot(project, run)
    assert processes.get('stoppedProducerAndProjectProcesses') is True, 'Original worker is not proved stopped'
    return dict(request=request, raw=raw, run=run, runRaw=run_raw, folder=folder, project=project,
                evidence=evidence, immutable=immutable, processes=processes)


def request(C, rid, path, c):
    with ExitStack() as guards:
        for name in ('producer', 'publisher', 'archive', 'maintenance'):
            assert guards.enter_context(C.lock(name)), 'Existing ' + name + ' owns disk-hold intake'
        v = _validate(C, rid, path, c)
        disk = C._require_production_disk(c, v['project'])
        audit_path = v['folder'] / 'disk-hold-intake-audit.json'
        assert not audit_path.exists() and not audit_path.is_symlink(), 'Disk-hold intake was already reserved'
        again = _validate(C, rid, path, c)
        assert again['runRaw'] == v['runRaw'] and again['raw'] == v['raw'], 'Disk-hold inputs changed before binding'
        proof = dict(schemaVersion=1, kind='normal_disk_hold_intake_audit', runId=rid,
                     projectPath=str(v['project']), at=C.NOW().isoformat(),
                     requestPath=str(path), requestSha256=hashlib.sha256(v['raw']).hexdigest(),
                     exactUserInstruction=INSTRUCTION, originalRun=v['run'],
                     originalRunSha256=hashlib.sha256(v['runRaw']).hexdigest(),
                     evidenceSha256=v['evidence'], immutableInputsSha256=v['immutable'],
                     historicalRecordsSha256=v['request']['historicalRecordsSha256'],
                     disk=disk, stoppedProcessEvidence=v['processes'], normalReturn=True,
                     interruptionClaimed=False, workerStarted=False, producerQAComplete=False,
                     independentReviewStarted=False, newProductionAttempts=0, newRepairAttempts=0,
                     qualityExceptionUsed=False, publicationAuthorized=False)
        encoded = (json.dumps(proof, indent=2, ensure_ascii=False) + '\n').encode()
        with os.fdopen(os.open(audit_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), 'wb') as out:
            out.write(encoded); out.flush(); os.fsync(out.fileno())
        marker = dict(auditPath=str(audit_path), auditSha256=hashlib.sha256(encoded).hexdigest(),
                      requestPath=str(path), requestSha256=proof['requestSha256'],
                      maximumAdoptions=1, ordinaryRepairSeconds=2100)
        run = v['run']; result = C.read(v['folder'] / 'producer-result.json')
        run.update(projectPath=str(v['project']), title=result['title'], diskHoldRepairIntake=marker,
                   repairRequested=True)
        C.put(run)
        return dict(status='NORMAL_DISK_HOLD_BOUND_FOR_ONE_REPAIR', runId=rid,
                    projectPath=str(v['project']), audit=str(audit_path), repairRequested=True,
                    workerStarted=False, publicationAuthorized=False)


def repair_instruction(C, run, project, folder):
    """Recheck the consumed intake before the ordinary repair grant is reserved."""
    assert run['id'] == RUN_ID and project == C.WORK / PROJECT, 'Disk-hold repair identifies another run'
    marker = run['diskHoldRepairIntake']; audit_path = folder / 'disk-hold-intake-audit.json'
    raw = _raw(C, audit_path, folder, 'Disk-hold intake audit', 4 * 1024 * 1024)
    assert marker['auditPath'] == str(audit_path) and hashlib.sha256(raw).hexdigest() == marker['auditSha256'], 'Disk-hold intake audit changed'
    audit = json.loads(raw)
    assert audit['normalReturn'] is True and audit['interruptionClaimed'] is False and audit['newRepairAttempts'] == 0 and audit['newProductionAttempts'] == 0 and audit['publicationAuthorized'] is False, 'Disk-hold intake scope changed'
    request_raw = _raw(C, Path(marker['requestPath']), C.ROOT / 'state/disk-hold-repair-requests', 'Original disk-hold owner request', 1024 * 1024)
    assert hashlib.sha256(request_raw).hexdigest() == marker['requestSha256'] == audit['requestSha256'], 'Disk-hold owner request changed'
    request = json.loads(request_raw)
    assert C.NOW() < _time(request['expiresAt']) and request['settingsSha256'] == C.sha(C.ROOT / 'config/settings.json') and request['authorizationSha256'] == C.sha(C.ROOT / 'config/authorization.json'), 'Disk-hold request expired or authority changed'
    assert history(C, folder) == audit['historicalRecordsSha256'], 'Original disk-hold producer history changed'
    evidence, immutable = inventory(C, project)
    assert evidence == audit['evidenceSha256'] and immutable == audit['immutableInputsSha256'], 'Retained disk-hold project changed before ordinary repair'
    C._blocked_project_process_snapshot(project, run)
    return ('\nAUDITED NORMAL PRE-EXPORT DISK HOLD: Continue this exact prepared Beatles reel using only the ordinary unused35-minute repair grant. The initial95-minute producer normally returned BLOCKED, not interrupted. Preserve source files, sealed claim maps, narration, timeline and render inputs byte-for-byte; regenerate only the actual missing final export and genuine producer-owned final QA. Preserve the old pre-render-budget.json, capacity-hold reports and original deadline evidence under qa/history before regenerating current budget evidence. The original 12:06UTC deadline belongs to the finished initial attempt; measure the new execution deadline from the actual coordinator-reserved ordinary35-minute repair start, with no budget reset or expansion. Refresh free disk, expected final size and measured throughput before rendering; require the planned847-frame render plus genuine final QA to fit that remaining repair grant. Preserve the existing renderer code and use its current fresh budget report; adapt only the capacity-check helper as necessary to read the actual new repair reservation, recording its before/after hashes. Use one render process/concurrency1, run render/browser/ASR sequentially, and retain all memory/disk/source/caption/audio gates. No new topic, production allowance, review waiver, fabricated READY/PASS or publication. Independent review follows through the coordinator.\n')


def verify_completed(C, run, folder):
    path = folder / 'disk-hold-intake-audit.json'
    raw = _raw(C, path, folder, 'Frozen disk-hold intake audit', 4 * 1024 * 1024)
    assert hashlib.sha256(raw).hexdigest() == run['diskHoldRepairIntake']['auditSha256'], 'Disk-hold intake audit changed during repair'
    audit = json.loads(raw)
    assert history(C, folder) == audit['historicalRecordsSha256'], 'Ordinary repair changed original producer history'
    assert all(Path(p).is_file() and C.sha(p) == h for p, h in audit['immutableInputsSha256'].items()), 'Ordinary disk-hold repair changed frozen story/render inputs'
