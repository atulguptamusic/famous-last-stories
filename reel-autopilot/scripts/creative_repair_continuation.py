"""One exact creative clarification using an unspent, normally returned repair.

No interruption is claimed and no attempt or worker grant is added. Only the
existing producer coordinator consumes this local, protected request.
"""
from contextlib import ExitStack
from datetime import datetime, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import stat

RUN_ID = '20261019T161506Z'
PROJECT = 'remotion-auto-prince-cellphone-answer-' + RUN_ID
REQUEST_ID = 'prince-spoken-replacement-owner-20261019'
CLARIFICATION_SHA = 'a76974aae3690fe80d371ae064962ccd26b70159576d84324b24852c03d38b78'
RESULT = 'creative-repair-continuation-result.json'
PHASE = 'creative_repair_continuation_worker'
FIELD = 'creativeRepairContinuation'
MAX_PRESERVED_BYTES = 192 * 1024 ** 2
MEDIA = {'.mp4', '.m4a', '.mp3', '.wav', '.png', '.jpg', '.jpeg', '.webp'}


def request_path(C):
    return C.ROOT / 'state/creative-repair-continuations' / (RUN_ID + '.json')


def _time(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    assert result.tzinfo is not None and result.utcoffset() == timedelta(0), 'Continuation requires UTC timestamps'
    return result


def _raw(C, path, parent, maximum=128 * 1024 ** 2):
    path = Path(path)
    s = path.lstat()
    assert s.st_nlink == 1 and stat.S_ISREG(s.st_mode), 'Continuation input must be singly linked and regular'
    raw = C._owned_request_bytes(path, parent, maximum, 'Creative continuation input')
    assert C.sha(path) == hashlib.sha256(raw).hexdigest(), 'Continuation input changed'
    return raw


def _file(C, path, parent):
    raw = _raw(C, path, parent)
    return {'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}


def _data(path, parent, expected):
    """Hash-bound media/data is distinct from protected control authority."""
    path = Path(path)
    before = path.lstat()
    assert path.is_absolute() and path == path.resolve() and path.is_relative_to(parent), 'Original data path is unsafe'
    assert stat.S_ISREG(before.st_mode) and before.st_uid == os.getuid() and before.st_nlink == 1 and not before.st_mode & 0o002, 'Original data ownership/link/mode differs'
    assert 0 < before.st_size <= 128 * 1024 ** 2, 'Original data size exceeds its bound'
    fields = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns', 'st_uid', 'st_mode', 'st_nlink')
    signature = tuple(getattr(before, k) for k in fields)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as source:
        assert tuple(getattr(os.fstat(source.fileno()), k) for k in fields) == signature, 'Original data changed before reading'
        actual = hashlib.file_digest(source, 'sha256').hexdigest()
        assert tuple(getattr(os.fstat(source.fileno()), k) for k in fields) == signature, 'Original data changed while reading'
    assert tuple(getattr(path.lstat(), k) for k in fields) == signature and actual == expected, 'Original data hash/identity changed'
    return actual


def _paths(C):
    return C.ROOT / 'runs' / RUN_ID, C.WORK / PROJECT


def _no_publication(C, run, project):
    assert not any(run.get(k) for k in ('publishStartedAt', 'receipt', 'slot', 'ownerPublication', 'archive', 'facebookStory')), 'Publication/archive evidence prevents creative continuation'
    assert not any(x.get('id') == RUN_ID or x.get('projectPath') == str(project) for x in C.publications()), 'Existing publication reservation prevents continuation'
    publish = project / 'publish'
    assert not publish.exists() and not publish.is_symlink(), 'Publication directory requires reconciliation'
    folder, _ = _paths(C)
    assert not any('story' in x.name.lower() for x in folder.iterdir()), 'Story evidence prevents continuation'


def _snapshot(C, c, brief_path):
    folder, project = _paths(C)
    run_raw = _raw(C, folder / 'run.json', folder)
    run = json.loads(run_raw)
    assert run.get('id') == RUN_ID and run.get('status') == 'BLOCKED' and run.get('producerPhaseActive') is False, 'Only the normally completed blocked run is eligible'
    assert run.get('productionAttempt') == 1 and type(run['productionAttempt']) is int and run.get('repairAttempts') == 1 and type(run['repairAttempts']) is int, 'Original attempt counters differ'
    assert run.get('failure') == 'Repair did not finish the same reel' and not run.get('producerServiceExit'), 'A normal repair return is required; no interruption recovery'
    assert FIELD not in run, 'Creative continuation is already consumed'
    assert not any(path.exists() or path.is_symlink() for path in (folder / RESULT, folder / 'creative-repair-continuation.log', project / 'creative-repair-continuation-preserved')), 'Existing continuation evidence requires reconciliation'
    assert run.get('projectPath') == str(project) and project == project.resolve() and project.parent == C.WORK, 'Exact retained project differs'
    assert all(r.get('status') not in {'PRODUCING', 'REVIEWING'} for r in C.runs()), 'Another production worker is active'
    forbidden = ('repairRequested', 'repairResumeRequested', 'produceResumeRequested', 'produceCapacityResumeRequested', 'manualCompletionRequested', 'ownerCompletionRequested', 'postReviewCorrectionRequested', 'reviewHandoffRequested')
    assert not any(run.get(k) for k in forbidden), 'Another saved recovery is pending'
    _no_publication(C, run, project)
    phase = run.get('producerPhase', {})
    assert phase.get('runId') == RUN_ID and phase.get('phase') == 'repair_worker' and phase.get('workerGrantSeconds') == 2100, 'Original repair phase/grant differs'
    assert phase.get('runStatus') == 'REVIEWING' and type(phase.get('serviceMainPID')) is int, 'Original repair phase is not registered'
    result_path = folder / 'repair-result.json'
    result = json.loads(_raw(C, result_path, folder))
    assert result.get('status') == 'BLOCKED' and result.get('projectPath') == str(project), 'A truthful same-project normal BLOCKED result is required'
    assert any(isinstance(x, str) and x.startswith('CONTRACT_CONFLICT:') for x in result.get('blockedReasons', [])), 'This continuation only clarifies the recorded creative scope conflict'
    started, finished = _time(phase['phaseStartedAt']), _time(run['updatedAt'])
    result_finished = datetime.fromtimestamp(result_path.stat().st_mtime_ns / 1e9, finished.tzinfo)
    assert started <= result_finished <= finished <= C.NOW() and finished - result_finished < timedelta(seconds=30), 'Actual normal-return timing is not established'
    elapsed = math.ceil((finished - started).total_seconds())
    assert 0 < elapsed < 2100, 'The original repair grant has no usable remainder'
    request = run.get('productionRequest', {})
    assert request.get('id') == REQUEST_ID and request.get('runId') == RUN_ID and request.get('artist') == 'Prince', 'Original requested story/artist differs'
    original_brief = Path(request['briefPath'])
    assert C.sha(original_brief) == request['briefSha256'], 'Original production brief changed'
    expected_brief = C.ROOT / 'requests' / REQUEST_ID / 'repair-creative-clarification.md'
    assert Path(brief_path) == expected_brief and hashlib.sha256(_raw(C, expected_brief, C.ROOT / 'requests', 32768)).hexdigest() == CLARIFICATION_SHA, 'Reviewed creative clarification differs'
    auth = json.loads(_raw(C, C.ROOT / 'config/authorization.json', C.ROOT / 'config'))
    assert auth.get('authorized') is True and auth.get('autonomousCreation') is True and auth.get('autonomousReview') is True, 'Standing creative/review authority is absent'
    assert c == C.assert_enabled(), 'Current enabled settings changed'
    C.REVIEW_ACTIVATION.validate_run(C.ROOT, c, run, C.NOW())
    assert run.get('independentReviewActivation', {}).get('mode') == 'independent', 'Actual independent review remains mandatory'
    focus = run['artistFocus']
    assert focus.get('artist') == 'Prince' and C.sha(Path(focus['focusPath'])) == focus['focusSha256'] and C.sha(Path(focus['briefPath'])) == focus['briefSha256'], 'Current bound artist focus differs'
    normal = run['normalRoutePolicy']
    assert C.sha(Path(normal['path'])) == normal['sha256'], 'Current normal-route policy changed'
    sources = json.loads(_raw(C, project / 'research/sources.json', project))
    originals = {str(project / 'research/sources.json'): C.sha(project / 'research/sources.json')}
    assert isinstance(sources.get('sources'), list) and sources['sources'], 'Original sources are missing'
    for row in sources['sources'] + sources.get('primaryVerification', []):
        path = Path(row['file'])
        assert path.is_relative_to(C.WORK), 'Original source is outside the workspace'
        _data(path, C.WORK, row['sha256'])
        originals[str(path)] = row['sha256']
    for path in (project / 'public').rglob('*'):
        assert not path.is_symlink(), 'Immutable source/font/clip assets cannot be symlinked'
        if path.is_file() and path.stat().st_size and path != project / 'public/audio/final-mix.m4a':
            actual = C.sha(path)
            originals[str(path)] = _data(path, project, actual)
    delivery = json.loads(_raw(C, project / 'delivery.json', project))
    assert delivery.get('published') is False and delivery.get('sha256') == run['videoSha256'] == C.sha(project / 'output/reel.mp4'), 'Held export no longer matches original history'
    process = C._blocked_project_process_snapshot(project, run)
    assert process.get('stoppedProducerAndProjectProcesses') is True, 'Project helpers have not stopped'
    preserve = {}
    paths = [x for x in folder.iterdir() if x.is_file() and not x.is_symlink()]
    canonical_mix = project / 'public/audio/final-mix.m4a'
    if canonical_mix.is_file():
        paths.append(canonical_mix)
    for name in ('qa', 'research', 'src', 'scripts', 'output'):
        for path in (project / name).rglob('*'):
            assert not path.is_symlink(), 'Preserved evidence cannot contain symlinks'
            if path.is_file() and path.suffix not in {'.log', '.pid', '.pyc'} and path.stat().st_size:
                paths.append(path)
    for name in ('delivery.json', 'package.json', 'package-lock.json', 'tsconfig.json', 'remotion.config.ts'):
        if (project / name).is_file():
            paths.append(project / name)
    for path in sorted(set(paths)):
        if path.stat().st_size:
            preserve[str(path)] = _file(C, path, C.WORK)
    preserved_bytes = sum(x['bytes'] for x in preserve.values())
    additional_bytes = sum(x['bytes'] for path, x in preserve.items() if not (Path(path).is_relative_to(project) and Path(path).suffix.lower() in MEDIA))
    assert 0 < preserved_bytes <= MAX_PRESERVED_BYTES, 'History preservation exceeds its bounded allocation'
    bindings = {str(path): C.sha(path) for path in (C.ROOT / 'config/authorization.json', C.ROOT / 'config/settings.json', Path(__file__), C.ROOT / 'scripts/control.py', original_brief, Path(focus['focusPath']), Path(focus['briefPath']), Path(normal['path']), Path(run['independentReviewActivation']['path']))}
    return {'runSha256': hashlib.sha256(run_raw).hexdigest(), 'phase': phase,
            'normalReturnedAt': finished.isoformat(), 'repairResultMtimeNs': result_path.stat().st_mtime_ns,
            'originalWorkerGrantSeconds': 2100, 'elapsedWorkerSeconds': elapsed,
            'remainingWorkerSeconds': 2100 - elapsed, 'preserve': preserve,
            'preservedBytes': preserved_bytes, 'additionalPreservationBytes': additional_bytes,
            'originalSourcesSha256': originals,
            'bindingsSha256': bindings}


def _guards(C, producer_held=False):
    stack = ExitStack()
    try:
        for name in ('producer', 'publisher', 'archive', 'maintenance'):
            if name == 'producer' and producer_held:
                continue
            assert stack.enter_context(C.lock(name)), 'Canonical ' + name + ' lock is busy'
        return stack
    except BaseException:
        stack.close()
        raise


def prepare_request(C, clarification_brief_path):
    """Read-only local intake; root saves the returned request privately once."""
    c = C.assert_enabled()
    with _guards(C):
        snapshot = _snapshot(C, c, clarification_brief_path)
        assert not request_path(C).exists() and not request_path(C).is_symlink(), 'A request already exists'
        requested = C.NOW()
        return dict(schemaVersion=1, kind='standing_creative_repair_clarification',
                    authorized=True, runId=RUN_ID, projectPath=str(C.WORK / PROJECT),
                    clarificationBriefPath=str(clarification_brief_path), clarificationBriefSha256=CLARIFICATION_SHA,
                    requestedAt=requested.isoformat(), expiresAt=(requested + timedelta(hours=2)).isoformat(),
                    maximumContinuations=1, newProductionAttempts=0, newRepairAttempts=0,
                    newGrantSeconds=0, allowPublication=False, qualityExceptionUsed=False,
                    snapshot=snapshot)


def _pending(C, c):
    path = request_path(C)
    raw = _raw(C, path, path.parent, 1024 ** 2)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and stat.S_IMODE(path.parent.stat().st_mode) == 0o700 and path.parent.stat().st_uid == os.getuid() and path.parent == path.parent.resolve(), 'Continuation request must be private'
    req = json.loads(raw)
    expected = {'schemaVersion', 'kind', 'authorized', 'runId', 'projectPath', 'clarificationBriefPath', 'clarificationBriefSha256', 'requestedAt', 'expiresAt', 'maximumContinuations', 'newProductionAttempts', 'newRepairAttempts', 'newGrantSeconds', 'allowPublication', 'qualityExceptionUsed', 'snapshot'}
    assert set(req) == expected and type(req.get('schemaVersion')) is int and req['schemaVersion'] == 1 and req.get('kind') == 'standing_creative_repair_clarification' and req.get('authorized') is True, 'Unsupported creative request'
    assert req.get('runId') == RUN_ID and req.get('projectPath') == str(C.WORK / PROJECT), 'Creative request selects another run/project'
    assert type(req.get('maximumContinuations')) is int and req['maximumContinuations'] == 1 and all(type(req.get(k)) is int and req[k] == 0 for k in ('newProductionAttempts', 'newRepairAttempts', 'newGrantSeconds')), 'Creative request cannot add attempts/time'
    assert req.get('allowPublication') is False and req.get('qualityExceptionUsed') is False, 'Creative request cannot waive release checks'
    assert _time(req['requestedAt']) <= C.NOW() < _time(req['expiresAt']) <= _time(req['requestedAt']) + timedelta(hours=2), 'Creative request expired or future'
    assert req.get('clarificationBriefSha256') == CLARIFICATION_SHA, 'Clarification binding differs'
    assert _snapshot(C, c, req['clarificationBriefPath']) == req['snapshot'], 'Creative request inputs changed'
    return req, hashlib.sha256(raw).hexdigest()


def pending_project(C, records):
    if not request_path(C).exists() and not request_path(C).is_symlink():
        return None
    run = next((r for r in records if r.get('id') == RUN_ID), {})
    if FIELD in run:
        return None
    _pending(C, C.settings())
    return C.WORK / PROJECT


def _durable(path, raw):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as handle:
        handle.write(raw); handle.flush(); os.fsync(handle.fileno())
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _audit(C, request, digest):
    folder, project = _paths(C)
    # Keep every relocated byte and small baseline copy INSIDE this project.
    # Canonical allocation accounting therefore retains the original350MiB
    # aggregate and disk reserve; moving history never resets its budget.
    audit = project / 'creative-repair-continuation-preserved'
    audit.mkdir(mode=0o700)
    snapshot = json.loads(json.dumps(request['snapshot']))
    for index, (source, binding) in enumerate(snapshot['preserve'].items()):
        binding.update(preservedPath=str(audit / ('artifact-' + str(index))),
                       preservation='same_filesystem_rename' if Path(source).is_relative_to(project) and Path(source).suffix.lower() in MEDIA else 'verified_small_baseline_copy', state='PLANNED')
    record = {'schemaVersion': 1, 'requestSha256': digest, 'originalSnapshot': snapshot,
              'normalReturn': True, 'interruptionClaimed': False, 'newGrantSeconds': 0,
              'status': 'PRESERVING', 'historicalPathMeaning': 'Original reports keep their exact original paths and bytes; this journal truthfully locates relocated historical media.'}
    path = audit / 'audit.json'
    _durable(path, (json.dumps(record, indent=2) + '\n').encode())
    for source, binding in snapshot['preserve'].items():
        raw = _raw(C, source, C.WORK)
        assert hashlib.sha256(raw).hexdigest() == binding['sha256'] and len(raw) == binding['bytes'], 'Original history changed before preservation'
        target = Path(binding['preservedPath'])
        if binding['preservation'] == 'same_filesystem_rename':
            assert Path(source).stat().st_dev == audit.stat().st_dev, 'History relocation must stay on the same filesystem'
            Path(source).rename(target)
            for directory in {Path(source).parent, audit}:
                fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
                try: os.fsync(fd)
                finally: os.close(fd)
        else:
            _durable(target, raw)
        assert C.sha(target) == binding['sha256'], 'Preserved history copy differs'
        binding['state'] = 'PRESERVED_VERIFIED'
        C.write(path, record)
        with path.open('rb') as handle: os.fsync(handle.fileno())
    record['status'] = 'PRESERVED'
    C.write(path, record)
    with path.open('rb') as handle: os.fsync(handle.fileno())
    fd = os.open(audit, os.O_RDONLY | os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)
    return path, C.sha(path)


def consume_locked(C, c):
    """Called only inside the original producer lock, before topic rotation."""
    if not request_path(C).exists() and not request_path(C).is_symlink():
        return None
    folder, project = _paths(C)
    current = C.read(folder / 'run.json')
    if FIELD in current:
        return None
    try:
        with _guards(C, producer_held=True):
            req, digest = _pending(C, c)
            C._require_production_disk(c, project)
            run = C.read(folder / 'run.json')
            audit_path, audit_sha = _audit(C, req, digest)
            C._require_production_disk(c, project)
            assert C._production_project_allocated_bytes(project) <= c.get('maxDiskMBPerProject', 350) * 1024 ** 2, 'Preserved and working project exceed the original aggregate budget'
            assert C.sha(folder / 'run.json') == req['snapshot']['runSha256'], 'Run changed before reservation'
            reservation = {'requestPath': str(request_path(C)), 'requestSha256': digest,
                           'auditPath': str(audit_path), 'auditSha256': audit_sha,
                           'reservedAt': C.NOW().isoformat(), 'workerSeconds': req['snapshot']['remainingWorkerSeconds'],
                           'originalWorkerGrantSeconds': 2100, 'elapsedWorkerSeconds': req['snapshot']['elapsedWorkerSeconds'],
                           'newProductionAttempts': 0, 'newRepairAttempts': 0, 'newGrantSeconds': 0,
                           'normalReturn': True, 'interruptionClaimed': False}
            run.update(status='PRODUCING', **{FIELD: reservation})
            C.put(run)
            with (folder / 'run.json').open('rb') as handle:
                os.fsync(handle.fileno())
        prompt = (C.ROOT / 'production/worker-prompt.md').read_text() + '\n\nSAME RUN CREATIVE CLARIFICATION; ONLY UNUSED ORIGINAL REPAIR TIME.\n'
        prompt += Path(req['clarificationBriefPath']).read_text()
        prompt += '\nPreserve all original evidence at ' + str(audit_path) + '. This was a NORMAL BLOCKED return, never an interruption or a fresh attempt. No other topic/worker/publication or quality/time/resource exception. Seal a revised source map before any new voice; complete fresh current-export producer QA. The coordinator alone runs fresh independent review.\n'
        prompt += 'The audit relocation map locates original QA/output media moved once into private history; original report strings/hashes are unchanged history, not current QA. Read required historical frames through that map. Original public source/font/voice/clip bytes and source manifest are immutable and reusable; use NEW names for new voice and prepared clips. The canonical public/audio/final-mix.m4a is also truthfully relocated and MUST be regenerated at its canonical path for the unchanged validator. Use new names for intermediate mixes. Regenerate changed current QA/output paths. Do not alter any audit/history byte or overwrite old derived assets.\n'
        prompt += 'Private preserved history is INSIDE the project and counts toward the unchanged maximumProjectMB=' + str(c.get('maxDiskMBPerProject', 350)) + '. Count history and every working asset together; no budget resets or unverified media deletion.\n'
        prompt += json.dumps({'runId': RUN_ID, 'projectPath': str(project), 'normalRoutePolicy': run['normalRoutePolicy'], 'remainingWorkerSeconds': reservation['workerSeconds'], 'productionAttempt': 1, 'repairAttempt': 1, 'outputResult': str(folder / RESULT)}, indent=2)
        result = C.worker(prompt, folder / RESULT, folder / 'creative-repair-continuation.log', c['model'], c['reasoningEffort'], reservation['workerSeconds'] / 60, C.ROOT / 'production/worker-output.schema.json')
        fresh = C.read(folder / 'run.json')
        mutable = {'producerPhase', 'producerPhaseActive', 'productionWorkerStartedAt', 'updatedAt'}
        assert {k: v for k, v in fresh.items() if k not in mutable} == {k: v for k, v in run.items() if k not in mutable}, 'Continuation worker changed coordinator bindings/history/counters'
        C._adopt_producer_phase(run)
        reservation.update(workerReturnedAt=C.NOW().isoformat(), workerSecondsRemaining=0)
        C._require_production_disk(c, project)
        assert C._production_project_allocated_bytes(project) <= c.get('maxDiskMBPerProject', 350) * 1024 ** 2, 'Working export plus retained history exceeds the original project budget'
        assert run['productionAttempt'] == run['repairAttempts'] == 1, 'Continuation changed attempt counters'
        assert result.get('status') == 'READY_FOR_REVIEW' and result.get('projectPath') == str(project), 'Creative continuation did not complete the same reel'
        assert all(_data(Path(path), C.WORK, sha) == sha for path, sha in req['snapshot']['originalSourcesSha256'].items()), 'Continuation changed original source identities'
        audit = C.read(audit_path)
        assert C.sha(audit_path) == audit_sha and all(C.sha(Path(b['preservedPath'])) == b['sha256'] for b in audit['originalSnapshot']['preserve'].values()), 'Original preserved history changed'
        assert c == C.assert_enabled() and all(C.sha(Path(path)) == sha for path, sha in req['snapshot']['bindingsSha256'].items()), 'Creative continuation authority/code changed'
        _no_publication(C, run, project)
        delivery = C.read(project / 'delivery.json')
        assert delivery.get('published') is False and delivery.get('projectPath') == str(project) and delivery.get('status') == 'READY_FOR_REVIEW', 'Current unpublished producer QA handoff is missing'
        assert delivery['sha256'] == result['videoSha256'] == C.sha(project / 'output/reel.mp4'), 'New export/result/delivery hash differs'
        C._check_requested_artist(run, project)
        run.update(status='REVIEWING', title=delivery['title'], videoSha256=delivery['sha256']); C.put(run)
        C.review_project(run, c)
        reservation.update(finishedAt=C.NOW().isoformat(), outcome='READY')
        run.update(status='READY', readyAt=C.NOW().isoformat()); run.pop('failure', None); C.put(run)
        C._finish_production_request(run)
        return run
    except Exception as error:
        if FIELD not in locals().get('run', {}):
            return {'status': 'CREATIVE_REPAIR_CONTINUATION_HELD', 'runId': RUN_ID, 'reason': C.failure_text(error), 'workerStarted': False}
        C._adopt_producer_phase(run)
        reservation.update(finishedAt=C.NOW().isoformat(), workerSecondsRemaining=0, outcome='BLOCKED')
        run.update(status='BLOCKED', failure=C.failure_text(error)); C.put(run)
        C.notify('creative-repair-continuation-' + RUN_ID, 'attention', 'Same-run creative continuation held: ' + run['failure'], reports=[str(folder / 'run.json'), str(audit_path)])
        return run


def active(C, run, phase, now, c):
    """Respect the actual reserved remainder, including the later normal review."""
    try:
        r = run[FIELD]
        if r.get('finishedAt') or run.get('producerPhaseActive') is not True or run.get('producerPhase') != phase or phase.get('runId') != RUN_ID:
            return False
        if phase['phase'] == PHASE:
            return run['status'] == 'PRODUCING' and phase['workerGrantSeconds'] == r['workerSeconds'] and r['workerSeconds'] + r['elapsedWorkerSeconds'] == 2100 and _time(r['reservedAt']) <= _time(phase['phaseStartedAt']) <= now < _time(phase['phaseStartedAt']) + timedelta(seconds=r['workerSeconds'])
        return phase['phase'] == 'independent_review' and run['status'] == 'REVIEWING' and r.get('workerReturnedAt') and 0 < phase['workerGrantSeconds'] <= c['maxReviewMinutes'] * 60 and _time(r['workerReturnedAt']) <= _time(phase['phaseStartedAt']) <= now < _time(phase['phaseStartedAt']) + timedelta(seconds=phase['workerGrantSeconds'])
    except (KeyError, ValueError, TypeError):
        return False
