"""One owner-bound continuation of a verified initial-worker capacity exit.

This adapter never turns an overload into OOM, allocates a new attempt, or
publishes. The existing coordinator holds the producer lock and owns workers,
review and publication. Requests bind actual CLI session events rather than
matching an arbitrary occurrence of an error string in a log.
"""
from contextlib import ExitStack
from datetime import datetime, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat


INSTRUCTION = 'fix bro'
SESSIONS_ROOT = Path.home() / '.codex/sessions'
RESULT_NAME = 'capacity-resume-result.json'
PHASE = 'capacity_resume_worker'
REQUEST_FIELDS = {
    'schemaVersion', 'kind', 'authorized', 'exactUserInstruction', 'runId',
    'projectPath', 'requestedAt', 'expiresAt', 'maximumContinuations',
    'allowPublication', 'qualityExceptionUsed', 'runSha256', 'logSha256',
    'rolloutPath', 'rolloutSha256', 'sessionId', 'phasePath', 'phaseSha256',
    'grantedWorkerSeconds', 'elapsedWorkerSeconds', 'remainingWorkerSeconds',
    'retainedEvidenceSha256', 'retainedVideoSha256', 'originalSourcesSha256',
    'authorizationSha256', 'settingsSha256',
}
FORBIDDEN = (
    'publishStartedAt', 'receipt', 'slot', 'ownerPublication', 'archive',
    'repairRequested', 'repairResumeRequested', 'repairAttempts',
    'produceResumeRequested', 'produceResumeReservation', 'produceResumeCheckpoint',
    'reviewHandoffRequested', 'reviewHandoffReservation', 'ownerCompletionRequest',
    'ownerCompletionReservation', 'manualCompletionRequested',
    'partialRepairRequest', 'adoptedBlockedProject', 'producerServiceExit',
    'capacityContinuationReservation',
)


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _time(value):
    assert isinstance(value, str) and value, 'Capacity timestamp is missing'
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    assert result.tzinfo is not None and result.utcoffset() == timedelta(0), 'Capacity timestamps must be UTC'
    return result


def _hash(value):
    assert isinstance(value, str) and re.fullmatch(r'[a-f0-9]{64}', value), 'Invalid capacity SHA256'
    return value


def _protected(C, path, parent, label, maximum=128 * 1024 * 1024, private=True, allow_empty=False):
    path, parent = Path(path), Path(parent)
    info = path.lstat()
    if allow_empty and info.st_size == 0:
        # Successful compiler/helper commands can leave genuinely empty logs.
        # The coordinator's general request reader intentionally rejects empty
        # requests; use this narrow branch only for already hash-bound optional
        # project artifacts. Required source/manifest/export evidence stays on
        # the nonempty reader below.
        assert path.is_absolute() and path == path.resolve() and path.is_relative_to(parent), label + ' must be a canonical local file'
        assert stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o022, label + ' ownership/mode differs'
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as source:
            opened = os.fstat(source.fileno())
            before = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
            actual = (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns, opened.st_ctime_ns)
            assert before == actual and opened.st_nlink == 1, label + ' changed or was aliased before read'
            raw = source.read(1)
            after = os.fstat(source.fileno())
            assert not raw and actual == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns), label + ' changed during empty read'
    else:
        raw = C._owned_request_bytes(path, parent, maximum, label)
    assert info.st_nlink == 1 and stat.S_ISREG(info.st_mode), label + ' must be singly linked and regular'
    if private:
        assert stat.S_IMODE(info.st_mode) == 0o600, label + ' must be private'
    return raw


def _paths(C, rid):
    assert isinstance(rid, str) and re.fullmatch(r'\d{8}T\d{6}Z', rid), 'Invalid capacity run ID'
    return (C.ROOT / 'runs' / rid,
            C.ROOT / 'state/capacity-continuations' / (rid + '.json'))


def _request(C, rid, path, c):
    folder, expected = _paths(C, rid)
    assert path and Path(path) == expected, 'Exact registered capacity request required'
    info = expected.parent.lstat()
    assert expected.parent == expected.parent.resolve() and stat.S_ISDIR(info.st_mode), 'Unsafe capacity request directory'
    assert info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700, 'Capacity request directory must be private and owned'
    raw = _protected(C, expected, expected.parent, 'Capacity owner request', 1024 * 1024)
    request = json.loads(raw)
    assert isinstance(request, dict) and set(request) == REQUEST_FIELDS, 'Unsupported capacity request fields'
    assert type(request['schemaVersion']) is int and request['schemaVersion'] == 1, 'Unsupported capacity schema'
    assert request['kind'] == 'owner_capacity_continuation' and request['authorized'] is True, 'Capacity request is not authorized'
    assert request['exactUserInstruction'] == INSTRUCTION and request['runId'] == rid, 'Exact capacity owner instruction/run differs'
    assert type(request['maximumContinuations']) is int and request['maximumContinuations'] == 1, 'Capacity recovery permits one continuation'
    assert request['allowPublication'] is False and request['qualityExceptionUsed'] is False, 'Capacity recovery cannot authorize publication or a quality exception'
    now = C.NOW()
    requested, expires = _time(request['requestedAt']), _time(request['expiresAt'])
    assert requested <= now < expires <= requested + timedelta(hours=12), 'Capacity owner request is expired or future'
    assert request['authorizationSha256'] == C.sha(C.ROOT / 'config/authorization.json'), 'Capacity standing authorization changed'
    assert request['settingsSha256'] == C.sha(C.ROOT / 'config/settings.json'), 'Capacity settings changed'
    assert c == C.assert_enabled(), 'Capacity configuration is not current and enabled'
    return folder, expected, raw, request


def _session(C, request, log):
    session = request['sessionId']
    assert isinstance(session, str) and re.fullmatch(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}', session), 'Invalid exact capacity session ID'
    path = Path(request['rolloutPath'])
    root = SESSIONS_ROOT.resolve()
    assert path.is_absolute() and path == path.resolve() and path.is_relative_to(root), 'Capacity rollout must be canonical local session evidence'
    assert re.fullmatch(r'rollout-\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}-' + re.escape(session) + r'\.jsonl', path.name), 'Capacity rollout filename/session differs'
    raw = _protected(C, path, root, 'Capacity CLI rollout')
    assert _digest(raw) == _hash(request['rolloutSha256']), 'Capacity CLI rollout changed'
    records = [json.loads(line) for line in raw.splitlines() if line.strip()]
    assert records and records[0].get('type') == 'session_meta', 'Capacity rollout lacks initial CLI metadata'
    meta = records[0]['payload']
    assert meta.get('id') == meta.get('session_id') == session and meta.get('cwd') == str(C.WORK), 'Capacity actual session identity/workspace differs'
    assert meta.get('source') == 'exec' and meta.get('originator') == 'codex_exec', 'Capacity evidence is not an exec worker session'
    starts = [r for r in records if r.get('type') == 'event_msg' and r.get('payload', {}).get('type') == 'task_started']
    ends = [r for r in records if r.get('type') == 'event_msg' and r.get('payload', {}).get('type') == 'task_complete']
    assert len(starts) == len(ends) == 1 and records[-1] == ends[0], 'Capacity session has another turn or no exact completed initial turn'
    start, end = starts[0], ends[0]
    assert start['payload'].get('turn_id') == end['payload'].get('turn_id'), 'Capacity turn identity differs'
    assert end['payload'].get('last_agent_message') is None, 'Capacity turn supplied a final handoff'
    error = end['payload'].get('error', {})
    assert error.get('codex_error_info') == 'server_overloaded', 'Actual CLI turn did not fail from server capacity'
    # Only the actual CLI header is used, before any user/prompt body.
    header = log.decode('utf-8').split('\nuser\n', 1)[0]
    assert header.startswith('OpenAI Codex v') and '\nsession id: ' + session + '\n' in header, 'Capacity log header session differs'
    assert '\nworkdir: ' + str(C.WORK) + '\n' in header, 'Capacity log header workspace differs'
    model = re.search(r'^model: ([^\n]+)$', header, re.MULTILINE)
    assert model, 'Capacity actual CLI model header missing'
    return dict(path=str(path), bytes=len(raw), sha256=_digest(raw), sessionId=session,
                taskStartedAt=start['timestamp'], interruptedAt=end['timestamp'],
                turnId=end['payload']['turn_id'], model=model.group(1))


def _phase(C, request, run, session):
    path = C.ROOT / 'state/producer-service-phase.json'
    assert request['phasePath'] == str(path), 'Capacity phase sidecar path differs'
    raw = _protected(C, path, path.parent, 'Capacity original service phase', 256 * 1024)
    assert _digest(raw) == _hash(request['phaseSha256']), 'Capacity original service phase changed'
    phase = json.loads(raw)
    _phase_record(C, request, run, session, phase)
    return phase


def _phase_record(C, request, run, session, phase):
    """Validate original phase facts independent of its live sidecar location."""
    assert phase.get('runId') == run['id'] and phase.get('phase') == 'production_worker' and phase.get('runStatus') == 'PRODUCING', 'Capacity phase is not the initial worker'
    assert isinstance(phase.get('invocationId'), str) and re.fullmatch(r'[a-f0-9]{32}', phase['invocationId']), 'Capacity service invocation missing'
    assert type(phase.get('serviceMainPID')) is int and phase['serviceMainPID'] > 0, 'Capacity original service PID missing'
    if run.get('producerPhase') is not None:
        assert run['producerPhase'] == phase, 'Capacity run phase contradicts actual phase sidecar'
    if run.get('productionWorkerStartedAt') is not None:
        assert run['productionWorkerStartedAt'] == phase['phaseStartedAt'], 'Capacity original start differs'
    start, interrupted = _time(phase['phaseStartedAt']), _time(session['interruptedAt'])
    assert _time(run['createdAt']) <= start <= _time(session['taskStartedAt']) < interrupted <= _time(run['updatedAt']) <= C.NOW(), 'Capacity original lifecycle timestamps differ'
    grant = run.get('productionWorkerGrantSeconds')
    assert type(grant) is int and grant == phase.get('workerGrantSeconds') == request['grantedWorkerSeconds'] == 5700, 'Capacity original grant changed'
    elapsed = math.ceil((interrupted - start).total_seconds())
    remaining = grant - elapsed
    assert type(request['elapsedWorkerSeconds']) is int and request['elapsedWorkerSeconds'] == elapsed, 'Capacity consumed worker time differs'
    assert type(request['remainingWorkerSeconds']) is int and request['remainingWorkerSeconds'] == remaining and 0 < remaining < grant, 'Capacity remainder resets or exceeds original grant'
    return phase


def _project(C, request):
    rid = request['runId']
    p = Path(request['projectPath'])
    assert p.is_absolute() and p == p.resolve() and p.parent == C.WORK and p.is_dir(), 'Unsafe retained capacity project'
    assert p.name.startswith('remotion-auto-') and p.name.endswith('-' + rid), 'Capacity project does not belong to exact run'
    evidence = C._production_resume_evidence(p)
    assert evidence == request['retainedEvidenceSha256'] and evidence, 'Retained capacity project changed or evidence is incomplete'
    sources = C.read(p / 'research/sources.json')
    assert isinstance(sources.get('sources'), list) and sources['sources'], 'Capacity source manifest is empty'
    required_nonempty = {str(p / name) for name in (
        'output/reel.mp4', 'research/sources.json', 'research/source-map.json',
        'research/final-edit-plan.json', 'src/timeline.json')}
    for source in sources['sources']:
        file = Path(source['file'])
        required_nonempty.add(str(file if file.is_absolute() else p / file))
    for name, digest in evidence.items():
        _hash(digest)
        raw = _protected(C, Path(name), p, 'Retained capacity artifact', 400 * 1024 * 1024,
                         private=False, allow_empty=name not in required_nonempty)
        assert _digest(raw) == digest, 'Retained capacity artifact changed while checking ownership'
    video = p / 'output/reel.mp4'
    assert C.sha(video) == _hash(request['retainedVideoSha256']), 'Retained capacity video changed'
    immutable = {str(p / 'research/sources.json'): C.sha(p / 'research/sources.json')}
    for source in sources['sources']:
        file = Path(source['file'])
        file = file if file.is_absolute() else p / file
        assert file == file.resolve() and file.is_relative_to(p) and evidence.get(str(file)) == source['sha256'], 'Capacity original source identity/hash differs'
        immutable[str(file)] = source['sha256']
    assert request['originalSourcesSha256'] == immutable, 'Capacity immutable source set differs'
    assert not (p / 'delivery.json').exists(), 'Capacity project already has a producer handoff'
    assert not any((p / 'publish').glob('*')) and not any((C.ROOT / 'runs' / rid / 'facebook-stories').glob('*')), 'Capacity publication/Story preparation exists'
    assert not (C.ROOT / 'storage/archives' / p.name).exists(), 'Capacity project has an archive outcome'
    for relative, ready in (('qa/production-review.json', 'PASS'), ('qa/autopilot-gate.json', 'READY_TO_PUBLISH')):
        if (p / relative).exists():
            assert C.read(p / relative).get('status') != ready, 'Reviewed/approved export requires another recovery path'
    return p, evidence, immutable


def _unconsumed(C, run, project, folder, phase, c):
    assert run.get('status') == 'BLOCKED' and type(run.get('productionAttempt')) is int and run['productionAttempt'] == 1, 'Capacity continuation requires blocked initial attempt'
    assert run.get('producerPhaseActive') is not True and not any(run.get(k) for k in FORBIDDEN), 'Capacity continuation conflicts with another worker/recovery/publication'
    assert run.get('failure') == 'Codex worker failed (1); inspect local run log', 'Capacity coordinator outcome differs from actual initial CLI failure'
    assert run.get('projectPath') in (None, str(project)), 'Capacity run already binds another project'
    assert not any((folder / name).exists() for name in ('producer-result.json', RESULT_NAME, 'produce-resume-result.json', 'repair-result.json')), 'Capacity worker already returned a result'
    assert not any(r.get('status') in {'PRODUCING', 'REVIEWING'} for r in C.runs()), 'Another coordinator worker is active'
    assert not any(r.get('id') == run['id'] or r.get('projectPath') == str(project) for r in C.publications()), 'Capacity publication ledger already reserves reel'
    assert not any(r.get('id') != run['id'] and r.get('projectPath') == str(project) for r in C.runs()), 'Another run owns capacity project'
    assert run.get('independentReviewActivation') and not run.get('releaseReviewPolicy'), 'Capacity continuation must retain restored independent review'
    C.REVIEW_ACTIVATION.validate_run(C.ROOT, c, run, C.NOW())
    C._check_requested_artist(run, project)
    focus, _ = C._owner_artist_focus()
    if focus:
        assert run.get('artistFocus') == focus, 'Capacity original/current owner artist focus differs'
        C._check_requested_artist({'artistFocus': focus}, project)
    tracked = dict(run, producerPhase=phase)
    processes = C._blocked_project_process_snapshot(project, tracked)
    assert processes.get('stoppedProducerAndProjectProcesses') is True, 'Capacity stopped worker/project proof missing'
    return processes


def _initial(C, rid, path, c):
    folder, path, raw, request = _request(C, rid, path, c)
    run_raw = _protected(C, folder / 'run.json', folder, 'Capacity original run', 256 * 1024)
    assert _digest(run_raw) == _hash(request['runSha256']), 'Capacity original run changed'
    run = json.loads(run_raw)
    assert run.get('id') == rid, 'Capacity original run identity differs'
    log = _protected(C, folder / 'producer.log', folder, 'Capacity initial CLI log')
    assert _digest(log) == _hash(request['logSha256']), 'Capacity initial CLI log changed'
    session = _session(C, request, log)
    assert session['model'] == run.get('producerModel') == c['model'], 'Capacity original/configured model differs'
    phase = _phase(C, request, run, session)
    project, evidence, sources = _project(C, request)
    processes = _unconsumed(C, run, project, folder, phase, c)
    return dict(folder=folder, path=path, raw=raw, request=request, run=run,
                runRaw=run_raw, project=project, evidence=evidence, sources=sources,
                phase=phase, session=session, processes=processes)


def _exclusive_json(path, value):
    raw = (json.dumps(value, indent=2, ensure_ascii=False) + '\n').encode()
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), 'wb') as target:
        target.write(raw)
        target.flush()
        os.fsync(target.fileno())
    return _digest(raw)


def request(C, rid, path, c):
    """Bind one owner request, preserving the original failure and all evidence."""
    with ExitStack() as guards:
        for name in ('producer', 'publisher', 'archive', 'maintenance'):
            assert guards.enter_context(C.lock(name)), 'Existing ' + name + ' owns capacity binding'
        v = _initial(C, rid, path, c)
        run, project, folder = v['run'], v['project'], v['folder']
        assert not run.get('capacityContinuationRequest') and not run.get('produceCapacityResumeRequested'), 'Capacity continuation request already consumed'
        disk = C._require_production_disk(c, project)
        audit_path = folder / 'capacity-continuation-audit.json'
        assert not audit_path.exists() and not audit_path.is_symlink(), 'Capacity request has a previous audit'
        # Re-read hashes/processes immediately before the durable local binding.
        again = _initial(C, rid, path, c)
        assert again['raw'] == v['raw'] and again['runRaw'] == v['runRaw'], 'Capacity inputs changed before binding'
        phase_raw = _protected(C, Path(v['request']['phasePath']), C.ROOT / 'state',
                               'Capacity original service phase', 256 * 1024)
        assert _digest(phase_raw) == v['request']['phaseSha256'] and json.loads(phase_raw) == v['phase'], 'Capacity phase changed before durable binding'
        audit = dict(schemaVersion=1, kind='capacity_continuation_audit', runId=rid,
                     projectPath=str(project), at=C.NOW().isoformat(),
                     requestPath=str(v['path']), requestSha256=_digest(v['raw']),
                     originalRunRaw=v['runRaw'].decode('utf-8'), originalRunSha256=_digest(v['runRaw']),
                     originalPhase=v['phase'],
                     originalPhaseRaw=phase_raw.decode('utf-8'),
                     session=v['session'],
                     retainedEvidenceSha256=v['evidence'], originalSourcesSha256=v['sources'],
                     stoppedProcessEvidence=v['processes'], disk=disk,
                     originalFailure=run['failure'], workerStarted=False,
                     producerQAComplete=False, independentReviewStarted=False,
                     qualityExceptionUsed=False, newProductionAttempts=0,
                     newRepairAttempts=0, publicationAuthorized=False)
        audit_sha = _exclusive_json(audit_path, audit)
        marker = dict(path=str(v['path']), sha256=_digest(v['raw']),
                      auditPath=str(audit_path), auditSha256=audit_sha)
        run.update(projectPath=str(project), producerPhase=v['phase'],
                   producerPhaseActive=False, productionWorkerStartedAt=v['phase']['phaseStartedAt'],
                   produceCapacityResumeRequested=True, capacityContinuationRequest=marker,
                   remainingProductionSeconds=v['request']['remainingWorkerSeconds'])
        C.put(run)
        return dict(status='CAPACITY_CONTINUATION_REQUESTED', runId=rid,
                    projectPath=str(project), remainingWorkerSeconds=run['remainingProductionSeconds'],
                    audit=str(audit_path), workerStarted=False, publicationAuthorized=False)


def _pending(C, rid, c):
    folder, expected = _paths(C, rid)
    run = C.read(folder / 'run.json')
    marker = run.get('capacityContinuationRequest')
    assert isinstance(marker, dict) and set(marker) == {'path', 'sha256', 'auditPath', 'auditSha256'}, 'Capacity bound request is missing'
    assert run.get('produceCapacityResumeRequested') is True, 'No requested capacity continuation'
    assert marker['path'] == str(expected), 'Capacity bound owner request path differs'
    _, _, raw, req = _request(C, rid, expected, c)
    assert _digest(raw) == marker['sha256'], 'Capacity bound owner request changed'
    audit_path = folder / 'capacity-continuation-audit.json'
    assert marker['auditPath'] == str(audit_path), 'Capacity audit path differs'
    audit_raw = _protected(C, audit_path, folder, 'Capacity binding audit', 8 * 1024 * 1024)
    assert _digest(audit_raw) == marker['auditSha256'], 'Capacity binding audit changed'
    audit = json.loads(audit_raw)
    assert audit.get('schemaVersion') == 1 and audit.get('kind') == 'capacity_continuation_audit' and audit.get('runId') == rid, 'Capacity audit identity differs'
    assert audit.get('requestPath') == str(expected) and audit.get('requestSha256') == _digest(raw), 'Capacity audit/request binding differs'
    original_raw = audit['originalRunRaw'].encode('utf-8')
    assert _digest(original_raw) == audit['originalRunSha256'] == req['runSha256'], 'Capacity original history changed'
    original = json.loads(original_raw)
    derived = {'updatedAt', 'projectPath', 'producerPhase', 'producerPhaseActive',
               'productionWorkerStartedAt', 'produceCapacityResumeRequested',
               'capacityContinuationRequest', 'remainingProductionSeconds', 'capacityContinuationHoldReason'}
    assert {k: v for k, v in run.items() if k not in derived} == {k: v for k, v in original.items() if k not in derived}, 'Capacity continuation rewrote original history'
    log = _protected(C, folder / 'producer.log', folder, 'Capacity original CLI log')
    assert _digest(log) == req['logSha256'], 'Capacity original CLI log changed'
    session = _session(C, req, log)
    # The initial binding already measured live stopped processes while the
    # exact phase sidecar was current. That shared sidecar belongs to later
    # legitimate producer invocations; never require it to stay frozen after
    # this protected binding. Validate the original private audit bytes instead.
    phase_raw = audit.get('originalPhaseRaw')
    if phase_raw is None:
        # Compatibility with bindings made before raw-byte preservation: the
        # coordinator writes phase JSON with exactly this serialization. A
        # mismatch is held; no missing/mutated phase is accepted speculatively.
        phase_raw = json.dumps(audit['originalPhase'], indent=2, ensure_ascii=False) + '\n'
    assert isinstance(phase_raw, str) and 0 < len(phase_raw.encode('utf-8')) <= 256 * 1024, 'Capacity frozen original phase is invalid'
    assert _digest(phase_raw.encode('utf-8')) == req['phaseSha256'], 'Capacity frozen original service phase changed'
    phase = json.loads(phase_raw)
    assert phase == audit['originalPhase'], 'Capacity frozen phase bytes/facts differ'
    _phase_record(C, req, original, session, phase)
    project, evidence, sources = _project(C, req)
    assert audit['projectPath'] == run.get('projectPath') == str(project), 'Capacity current project differs'
    assert audit['originalPhase'] == run.get('producerPhase') == phase and run.get('producerPhaseActive') is False, 'Capacity retained phase differs'
    assert run.get('productionWorkerStartedAt') == phase['phaseStartedAt'], 'Capacity retained original worker start differs'
    assert run.get('remainingProductionSeconds') == req['remainingWorkerSeconds'], 'Capacity bound remainder changed'
    assert session == audit['session'] and evidence == audit['retainedEvidenceSha256'] and sources == audit['originalSourcesSha256'], 'Capacity retained evidence differs'
    assert session['model'] == original.get('producerModel') == c['model'], 'Capacity model differs'
    _unconsumed(C, run, project, folder, phase, c)
    return dict(folder=folder, path=expected, raw=raw, request=req, run=run,
                project=project, sources=sources, audit=audit, marker=marker)


def pending_project(C, records, c):
    """Read-only disk-accounting identity; malformed requests fail closed."""
    candidates = [r for r in records if r.get('status') == 'BLOCKED' and r.get('produceCapacityResumeRequested') is True]
    if not candidates:
        return None
    assert len(candidates) == 1, 'Multiple pending capacity continuations'
    return _pending(C, candidates[0]['id'], c)['project']


def continue_locked(C, rid, c):
    """Consume the original unused time once; real independent review follows."""
    v = _pending(C, rid, c)
    run, project, folder, req = v['run'], v['project'], v['folder'], v['request']
    C._require_production_disk(c, project)
    remaining = req['remainingWorkerSeconds']
    reserved = C.NOW().isoformat()
    reservation = dict(reservedAt=reserved, requestSha256=v['marker']['sha256'],
                       auditSha256=v['marker']['auditSha256'], productionAttempt=1,
                       originalWorkerGrantSeconds=req['grantedWorkerSeconds'],
                       elapsedWorkerSeconds=req['elapsedWorkerSeconds'], workerSeconds=remaining,
                       sessionId=req['sessionId'], initialVideoSha256=req['retainedVideoSha256'],
                       originalSourcesSha256=v['sources'], initialSession=v['audit']['session'],
                       independentReviewActivationSha256=_digest(json.dumps(run['independentReviewActivation'], sort_keys=True).encode()))
    run.update(status='PRODUCING', produceCapacityResumeRequested=False,
               capacityContinuationReservation=reservation)
    run.pop('capacityContinuationHoldReason', None)
    C.put(run)  # Durable consumption precedes any launch; failed launch is spent.
    context = dict(runId=rid, projectPath=str(project), productionAttempt=1,
                   remainingWorkerSeconds=remaining, originalWorkerGrantSeconds=req['grantedWorkerSeconds'],
                   initialVideoSha256=req['retainedVideoSha256'], originalSourcesSha256=v['sources'],
                   releaseReviewMode='independent', independentReviewActivation=run['independentReviewActivation'],
                   outputResult=str(folder / RESULT_NAME))
    prompt = (C.ROOT / 'production/worker-prompt.md').read_text() + '''\n\nCONTINUE THE EXACT SAVED INITIAL CAPACITY-INTERRUPTED SESSION AND PROJECT.
This is only the unused original worker allowance, not another production or
repair attempt. Do not post, start another worker/reviewer, or change story,
source identities/footage or the original grant. Start from the saved complete
export and evidence. Complete remaining producer-owned QA and actual final
image inspections. Investigate the specific raw Webb/web/Spudweb ASR discrepancy
using current source/export/word evidence; never automatically mark mismatches
PASS or claim subjective listening. Retain raw historical BLOCKED evidence.
An evidenced narration/caption/mix correction is allowed only when required for
this same supported story; seal a current source map BEFORE any new narration,
record its true provenance, and regenerate all affected export/QA/hashes. Do
not rerender unchanged passing bytes. Immutable original source files and their
manifest must remain unchanged. Preserve bound independent-review activation;
the coordinator starts the actual reviewer only after a truthful handoff.
Heavy render, FFmpeg, browser QA and ASR phases must remain sequential, with one
render process/--concurrency=1 and the existing memory/project/reserve limits.
Close only continuation-owned browser/helpers after checks. Emit the assigned
schema as soon as real producer QA is complete or return a truthful failure.
''' + json.dumps(context, indent=2)
    try:
        result = C.worker(prompt, folder / RESULT_NAME, folder / 'capacity-resume.log',
                          c['model'], c['reasoningEffort'], remaining / 60,
                          C.ROOT / 'production/worker-output.schema.json',
                          resume_session=req['sessionId'])
        current = C.read(folder / 'run.json')
        mutable_phase = {'producerPhase', 'producerPhaseActive', 'productionWorkerStartedAt', 'updatedAt'}
        assert current.get('independentReviewActivation') == run['independentReviewActivation'], 'Capacity independent binding changed during worker'
        assert {k: val for k, val in current.items() if k not in mutable_phase} == {k: val for k, val in run.items() if k not in mutable_phase}, 'Capacity worker changed coordinator reservation/history'
        assert c == C.assert_enabled() and req['authorizationSha256'] == C.sha(C.ROOT / 'config/authorization.json') and req['settingsSha256'] == C.sha(C.ROOT / 'config/settings.json'), 'Capacity authority/settings changed during worker'
        C._adopt_producer_phase(run)
        reservation.update(workerReturnedAt=C.NOW().isoformat(), outcome='worker_returned')
        run['remainingProductionSeconds'] = 0
        C.put(run)
        assert result.get('status') == 'READY_FOR_REVIEW', 'Capacity continuation did not finish producer QA'
        assert result.get('projectPath') == str(project) and Path(result['projectPath']).resolve() == project, 'Capacity continuation selected a different project'
        assert all(Path(p).is_file() and C.sha(Path(p)) == digest for p, digest in v['sources'].items()), 'Capacity continuation changed original source identities/footage'
        session = v['audit']['session']
        with Path(session['path']).open('rb') as source:
            assert _digest(source.read(session['bytes'])) == session['sha256'], 'Capacity resumed session rewrote original history'
        delivery = C.read(project / 'delivery.json')
        assert delivery.get('status') == 'READY_FOR_REVIEW' and delivery.get('published') is False and delivery.get('projectPath') == str(project), 'Capacity continuation lacks truthful unpublished handoff'
        assert not any(delivery.get(k) for k in ('receipt', 'facebookUrl', 'youtubeUrl', 'publishStartedAt')), 'Capacity continuation attempted publication'
        video = Path(delivery['video'])
        assert video == project / 'output/reel.mp4' and C.sha(video) == _hash(delivery['sha256']), 'Capacity delivery/video hash differs'
        C._check_requested_artist(run, project)
        C.REVIEW_ACTIVATION.validate_run(C.ROOT, c, run, C.NOW())
        run.update(status='REVIEWING', title=delivery['title'], videoSha256=delivery['sha256'])
        C.put(run)
        C.review_project(run, c)
        reservation.update(finishedAt=C.NOW().isoformat(), outcome='ready')
        run.update(status='READY', readyAt=C.NOW().isoformat())
        # Original generic worker failure remains in the private audit and log.
        run.pop('failure', None)
        C.put(run)
        C._finish_production_request(run)
    except Exception as error:
        C._adopt_producer_phase(run)
        reservation.update(finishedAt=C.NOW().isoformat(), outcome='failed')
        run.update(status='BLOCKED', remainingProductionSeconds=0,
                   failure=C.failure_text(error, 1500))
        C.put(run)
        C._finish_production_request(run)
        C.notify('capacity-continuation-' + rid, 'attention',
                 'The one original-time capacity continuation is held: ' + run['failure'],
                 reports=[str(folder / 'run.json'), v['marker']['auditPath']])
    return run


def active(C, run, phase, now, c):
    """Only the exactly tracked current continuation avoids stale-age recovery."""
    try:
        reservation = run['capacityContinuationReservation']
        current = run['producerPhase']
        reviewing = run.get('status') == 'REVIEWING' and current.get('phase') == 'independent_review'
        producing = run.get('status') == 'PRODUCING' and current.get('phase') == PHASE
        if not (producing or reviewing) or run.get('producerPhaseActive') is not True or current != phase:
            return False
        if current.get('runId') != run['id'] or current.get('runStatus') != run['status'] or not re.fullmatch(r'[a-f0-9]{32}', current['invocationId']):
            return False
        if type(current['serviceMainPID']) is not int or current['serviceMainPID'] <= 0 or reservation.get('finishedAt'):
            return False
        grant = reservation['workerSeconds']
        if type(grant) is not int or not 0 < grant < 5700:
            return False
        if type(run['productionAttempt']) is not int or type(reservation['productionAttempt']) is not int or run['productionAttempt'] != reservation['productionAttempt'] or run['productionAttempt'] != 1 or reservation['originalWorkerGrantSeconds'] != run['productionWorkerGrantSeconds'] or run['productionWorkerGrantSeconds'] != 5700:
            return False
        if type(reservation['elapsedWorkerSeconds']) is not int or reservation['elapsedWorkerSeconds'] + grant != 5700:
            return False
        if reservation['requestSha256'] != run['capacityContinuationRequest']['sha256'] or reservation['auditSha256'] != run['capacityContinuationRequest']['auditSha256']:
            return False
        _hash(reservation['requestSha256']); _hash(reservation['auditSha256'])
        if reservation['independentReviewActivationSha256'] != _digest(json.dumps(run['independentReviewActivation'], sort_keys=True).encode()):
            return False
        created, reserved, started = _time(run['createdAt']), _time(reservation['reservedAt']), _time(current['phaseStartedAt'])
        if producing:
            return (not reservation.get('workerReturnedAt') and grant == current['workerGrantSeconds']
                    and grant == run['remainingProductionSeconds']
                    and created <= reserved <= started <= now < started + timedelta(seconds=grant))
        review_grant = run['independentReviewActivation']['maxReviewMinutes'] * 60
        returned = _time(reservation['workerReturnedAt'])
        return (run['remainingProductionSeconds'] == 0 and type(review_grant) is int
                and 0 < review_grant <= min(1200, c['maxReviewMinutes'] * 60) and review_grant == current['workerGrantSeconds']
                and created <= reserved <= returned <= started <= now < started + timedelta(seconds=review_grant))
    except (KeyError, TypeError, ValueError, AssertionError, OverflowError):
        return False


def service_failed(run, phase, result, now):
    """Called only by the coordinator's exactly bound ExecStopPost hook."""
    reservation = run.get('capacityContinuationReservation')
    supported = phase.get('phase') == PHASE or (phase.get('phase') == 'independent_review' and isinstance(reservation, dict) and reservation.get('workerReturnedAt'))
    if supported and isinstance(reservation, dict) and not reservation.get('finishedAt'):
        reservation.update(finishedAt=now.isoformat(), outcome='service_failed', serviceResult=result)
        run['remainingProductionSeconds'] = 0
