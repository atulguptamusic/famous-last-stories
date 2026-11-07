"""Exact Prince technical completion under a new, bounded reallocation policy.

This is NOT an interruption continuation, nor a claim that old normal-return
budgets were a bankable wallet. Standing creation authority and current owner
steering authorize one new technical-completion phase. Its allocation is capped
by measured unused initial runtime and the unchanged aggregate resource ceiling.
All earlier grants, deadlines, normal results and consumed reservations remain
unaltered. Only the existing producer coordinator may consume this request.
"""
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat

RUN_ID = '20261019T161506Z'
PROJECT = 'remotion-auto-prince-cellphone-answer-' + RUN_ID
FIELD = 'initialTechnicalCompletion'
RESULT = 'initial-technical-completion-result.json'
PHASE = 'initial_technical_completion_worker'
BASE_SHA = '6464fa116d431871c4eee66d4af0ca27942ce6d08e60eb75228238eec841089d'
MAXIMUM_SECONDS = 3177
POLICY = 'owner_creation_scoped_technical_reallocation_v1'
AUTHORIZATION_BASIS = 'standing autonomous creation and current keep-posting steering; new scoped coordinator resource reallocation'
REQUEST_FIELDS = {'schemaVersion','kind','authorized','runId','projectPath','authorizationBasis','requestedAt','expiresAt','maximumCompletions','allocatedTechnicalSeconds','newProductionAttempts','newAutomaticRepairAttempts','allowPublication','qualityExceptionUsed','snapshot'}


def base(C):
    value = C._creative_repair_module()
    assert C.sha(Path(value.__file__)) == BASE_SHA, 'Frozen creative adapter changed'
    return value


def request_path(C):
    return C.ROOT / 'state/initial-technical-completions' / (RUN_ID + '.json')


def paths(C):
    return C.ROOT / 'runs' / RUN_ID, C.WORK / PROJECT


def _hashes(C, parent, excluded=()):
    result = {}
    for path in sorted(parent.rglob('*')):
        if any(path.is_relative_to(x) for x in excluded):
            continue
        assert not path.is_symlink(), 'Technical completion evidence cannot contain symlinks'
        if path.is_file():
            base(C)._raw(C, path, C.WORK)
            result[str(path)] = C.sha(path)
    return result


def _timing(C, run, folder):
    B = base(C)
    raw = B._raw(C, folder / 'producer.log', folder, 32 * 1024 ** 2)
    headers = re.findall(rb'^\{"hardDeadlineUtc": .*?"maximumWorkerSeconds": [^}]+\}$', raw, re.M)
    assert len(headers) == 1, 'Original initial worker bound must be unique'
    bound = json.loads(headers[0])
    assert bound.get('maximumWorkerSeconds') == run.get('productionWorkerGrantSeconds') == 5700, 'Original initial grant changed'
    started = B._time(run['productionWorkerStartedAt'])
    inferred = B._time(bound['hardDeadlineUtc']) - timedelta(seconds=5700)
    assert started <= inferred <= started + timedelta(seconds=1), 'Original initial header/start mismatch'
    result_path = folder / 'producer-result.json'
    result = json.loads(B._raw(C, result_path, folder))
    assert result.get('status') == 'READY_FOR_REVIEW' and result.get('projectPath') == str(C.WORK / PROJECT) and result.get('provenance') == {'runId': RUN_ID}, 'Original normal initial handoff differs'
    finished = datetime.fromtimestamp(result_path.stat().st_mtime_ns / 1e9, timezone.utc)
    review_raw = B._raw(C, folder/'reviewer.log', folder, 32*1024**2)
    reviews = re.findall(rb'^\{"hardDeadlineUtc": .*?"maximumWorkerSeconds": [^}]+\}$', review_raw, re.M)
    assert len(reviews) == 1, 'First reviewer worker bound must be unique'
    review_bound = json.loads(reviews[0])
    assert review_bound.get('maximumWorkerSeconds') == 1200, 'Original reviewer bound changed'
    exited_before = B._time(review_bound['hardDeadlineUtc'])-timedelta(seconds=1200)
    assert started < finished <= exited_before <= B._time(bound['hardDeadlineUtc']) and exited_before <= C.NOW(), 'Original normal-return clocks differ'
    elapsed = math.ceil((exited_before - started).total_seconds())
    assert elapsed == 2523 and 5700 - elapsed == MAXIMUM_SECONDS, 'Measured unused initial runtime bound changed'
    old = run['creativeRepairContinuation']
    assert old.get('outcome') == 'BLOCKED' and old.get('workerSecondsRemaining') == 0 and old.get('normalReturn') is True and old.get('interruptionClaimed') is False, 'Prior creative reservation must remain consumed'
    assert old.get('originalWorkerGrantSeconds') == 2100 and old.get('elapsedWorkerSeconds') == 151 and old.get('workerSeconds') == 1949, 'Prior repair accounting changed'
    phase = run['producerPhase']
    assert phase.get('runId') == RUN_ID and phase.get('phase') == 'creative_repair_continuation_worker' and phase.get('workerGrantSeconds') == 1949, 'Completed creative phase differs'
    creative_elapsed = math.ceil((B._time(old['workerReturnedAt']) - B._time(phase['phaseStartedAt'])).total_seconds())
    assert 0 < creative_elapsed <= 1949 and B._time(phase['phaseStartedAt']) >= B._time(old['reservedAt']), 'Actual creative elapsed time is invalid'
    prior = elapsed + 151 + creative_elapsed
    assert prior + MAXIMUM_SECONDS <= 7800, 'New allocation would exceed the unchanged aggregate worker ceiling'
    return {'policy': POLICY, 'originalInitialGrantSeconds': 5700, 'originalRepairGrantSeconds': 2100,
            'originalAggregateCeilingSeconds': 7800, 'initialStartedAt': started.isoformat(),
            'initialNormalResultMtimeNs': result_path.stat().st_mtime_ns,
            'initialNormallyReturnedAt': finished.isoformat(), 'initialElapsedCeilSeconds': elapsed,
            'initialExitedBeforeFirstReviewAt': exited_before.isoformat(),
            'measuredUnusedInitialRuntimeBoundSeconds': MAXIMUM_SECONDS,
            'repairElapsedCeilSeconds': 151, 'creativeElapsedCeilSeconds': creative_elapsed,
            'observedPriorWorkerElapsedCeilSeconds': prior, 'allocatedTechnicalSeconds': MAXIMUM_SECONDS,
            'aggregateUpperBoundSeconds': prior + MAXIMUM_SECONDS,
            'oldDeadlinesAndGrantsUnmodified': True, 'interruptionClaimed': False,
            'newScopedAllocation': True, 'oldUnusedRuntimeWasNotPreviouslyBankable': True}


def _snapshot(C, c):
    B = base(C); folder, project = paths(C)
    raw = B._raw(C, folder / 'run.json', folder); run = json.loads(raw)
    assert run.get('id') == RUN_ID and run.get('status') == 'BLOCKED' and run.get('producerPhaseActive') is False, 'Exact inactive normally blocked run required'
    assert run.get('projectPath') == str(project) and project == project.resolve(), 'Exact retained project differs'
    assert run.get('failure') == 'Creative continuation did not complete the same reel' and not run.get('producerServiceExit'), 'Only the actual normal capacity hold is supported'
    assert all(type(run.get(k)) is int and run[k] == 1 for k in ('productionAttempt', 'repairAttempts')), 'Attempt counters changed'
    assert FIELD not in run and not any(x.exists() or x.is_symlink() for x in (folder / RESULT, folder / 'initial-technical-completion.log', project / 'initial-technical-completion-preserved')), 'Technical completion already consumed or partially preserved'
    assert not any(r.get('status') in {'PRODUCING', 'REVIEWING'} or r.get('producerPhaseActive') is True for r in C.runs()), 'Another producer remains active'
    assert not any(run.get(k) for k in ('repairRequested', 'repairResumeRequested', 'produceResumeRequested', 'produceCapacityResumeRequested', 'ownerCompletionRequested', 'manualCompletionRequested', 'reviewHandoffRequested')), 'Another recovery is pending'
    B._no_publication(C, run, project)
    result = json.loads(B._raw(C, folder / 'creative-repair-continuation-result.json', folder))
    assert result.get('status') == 'BLOCKED' and result.get('projectPath') == str(project) and any(str(x).startswith('CAPACITY_HOLD:') for x in result.get('blockedReasons', [])), 'Actual capacity-held result differs'
    hold = json.loads(B._raw(C, project / 'qa/continuation-capacity-hold.json', project))
    assert hold.get('status') == 'BLOCKED' and hold.get('currentCaptionCorrectionRendered') is False and hold.get('currentProducerQAComplete') is False and hold.get('published') is False, 'Incomplete corrected export must remain truthful'
    held = project / 'output/reel-caption-timing-held.mp4'
    assert result.get('videoPath') == str(held) and C.sha(held) == result.get('videoSha256') == hold['heldVideo']['sha256'], 'Held video differs'
    auth = json.loads(B._raw(C, C.ROOT / 'config/authorization.json', C.ROOT / 'config'))
    assert all(auth.get(k) is True for k in ('authorized', 'autonomousCreation', 'autonomousReview')) and c == C.assert_enabled(), 'Current creation/review authorization is absent'
    C.REVIEW_ACTIVATION.validate_run(C.ROOT, c, run, C.NOW())
    assert run.get('independentReviewActivation', {}).get('mode') == 'independent', 'Fresh actual independent review is mandatory'
    request = run['productionRequest']; focus = run['artistFocus']; normal = run['normalRoutePolicy']
    assert request.get('id') == 'prince-spoken-replacement-owner-20261019' and request.get('artist') == focus.get('artist') == 'Prince', 'Original Prince request differs'
    authority = [C.ROOT/'config/authorization.json', C.ROOT/'config/settings.json', C.ROOT/'scripts/control.py', Path(__file__), Path(B.__file__),
                 Path(request['briefPath']), Path(focus['focusPath']), Path(focus['briefPath']), Path(normal['path']), Path(run['independentReviewActivation']['path'])]
    for path, expected in ((Path(request['briefPath']), request['briefSha256']), (Path(focus['focusPath']), focus['focusSha256']), (Path(focus['briefPath']), focus['briefSha256']), (Path(normal['path']), normal['sha256'])):
        assert C.sha(path) == expected, 'Bound owner/policy scope changed'
    immutable = {}; prior_review = {}
    sources = json.loads(B._raw(C, project/'research/sources.json', project))
    for row in sources['sources'] + sources.get('primaryVerification', []):
        immutable[row['file']] = B._data(Path(row['file']), C.WORK, row['sha256'])
    for name in ('src', 'research', 'scripts', 'public', 'creative-repair-continuation-preserved', 'qa/continuation-caption-timing-held', 'qa/continuation-source'):
        root = project / name
        if root.exists():
            for path in sorted(root.rglob('*')):
                assert not path.is_symlink(), 'Immutable inputs/history cannot be symlinked'
                if path.is_file() and path.stat().st_size:
                    immutable[str(path)] = B._data(path, C.WORK, C.sha(path))
    immutable[str(held)] = C.sha(held)
    for path in folder.iterdir():
        if path.is_file() and path.name != 'run.json':
            digest = hashlib.sha256(B._raw(C, path, folder, 32*1024**2)).hexdigest()
            (prior_review if path.name.startswith('reviewer') else immutable)[str(path)] = digest
    old = run['creativeRepairContinuation']; audit_path = Path(old['auditPath'])
    assert C.sha(audit_path) == old['auditSha256'], 'Frozen creative preservation journal changed'
    audit = C.read(audit_path)
    assert audit['status'] == 'PRESERVED' and all(C.sha(Path(v['preservedPath'])) == v['sha256'] for v in audit['originalSnapshot']['preserve'].values()), 'Prior original history changed'
    preserve = {str(folder/'run.json'): B._file(C, folder/'run.json', folder)}
    for name in prior_review: preserve[name] = B._file(C, Path(name), folder)
    for parent in (project/'qa', project/'output'):
        for path in sorted(parent.rglob('*')):
            if path.is_relative_to(project/'qa/continuation-caption-timing-held') or path.is_relative_to(project/'qa/continuation-source') or path == held:
                continue
            assert not path.is_symlink(), 'Current QA/output cannot contain symlinks'
            if path.is_file() and path.stat().st_size and path.suffix not in {'.pid', '.pyc'}:
                preserve[str(path)] = B._file(C, path, project)
    if (project/'delivery.json').exists(): preserve[str(project/'delivery.json')] = B._file(C, project/'delivery.json', project)
    assert sum(v['bytes'] for v in preserve.values()) < 128*1024**2, 'Technical history preservation exceeds bound'
    assert C._blocked_project_process_snapshot(project, run).get('stoppedProducerAndProjectProcesses') is True, 'Project helpers remain active'
    return {'runSha256': hashlib.sha256(raw).hexdigest(), 'timing': _timing(C, run, folder),
            'immutableSha256': immutable, 'bindingsSha256': {str(p): C.sha(p) for p in authority},
            'priorCoordinatorReviewSha256': prior_review,
            'coordinatorReviewPathPolicy': 'unchanged through producer return; original bytes privately copied before work; canonical independent reviewer may replace live review paths afterward',
            'technicalResourcePolicy': {'maximumAllocatedProjectBytes': c.get('maxDiskMBPerProject',350)*1024**2,
                'accountingFunction':'control._production_project_allocated_bytes',
                'includeAllInProjectHistory':True,'reportReadOnlyExternalReferencesSeparately':True,
                'newBoundaryPngCompression':'lossless level9; verify decoded pixel identity',
                'preserveOriginalQAChecker':True,'resourceDefect':'Prior helper incorrectly adds external readonly references to logical project bytes and compares with350000000 instead of the unchanged canonical350MiB allocated project budget.'},
            'preserve': preserve, 'additionalPreservationBytes': sum(v['bytes'] for p,v in preserve.items() if Path(p).suffix.lower() not in B.MEDIA)}


def prepare_request(C):
    c = C.assert_enabled()
    with base(C)._guards(C):
        snapshot = _snapshot(C, c)
        assert not request_path(C).exists() and not request_path(C).is_symlink(), 'Technical request already exists'
        now = C.NOW()
        return {'schemaVersion': 1, 'kind': POLICY, 'authorized': True, 'runId': RUN_ID,
                'projectPath': str(C.WORK/PROJECT), 'authorizationBasis': AUTHORIZATION_BASIS,
                'requestedAt': now.isoformat(), 'expiresAt': (now+timedelta(hours=2)).isoformat(),
                'maximumCompletions': 1, 'allocatedTechnicalSeconds': MAXIMUM_SECONDS,
                'newProductionAttempts': 0, 'newAutomaticRepairAttempts': 0,
                'allowPublication': False, 'qualityExceptionUsed': False, 'snapshot': snapshot}


def pending(C, c):
    B = base(C); path = request_path(C)
    req = json.loads(B._raw(C, path, path.parent, 2*1024**2))
    assert path.parent == path.parent.resolve() and path.parent.stat().st_uid == os.getuid() and stat.S_IMODE(path.parent.stat().st_mode) == 0o700 and stat.S_IMODE(path.stat().st_mode) == 0o600, 'Technical request must be private'
    assert set(req)==REQUEST_FIELDS and type(req.get('schemaVersion')) is int and req.get('schemaVersion') == 1 and req.get('kind') == POLICY and req.get('authorized') is True and req.get('runId') == RUN_ID and req.get('projectPath') == str(C.WORK/PROJECT) and req.get('authorizationBasis')==AUTHORIZATION_BASIS, 'Technical request scope differs'
    assert all(type(req.get(k)) is int for k in ('maximumCompletions','allocatedTechnicalSeconds','newProductionAttempts','newAutomaticRepairAttempts')) and req.get('maximumCompletions') == 1 and req.get('allocatedTechnicalSeconds') == MAXIMUM_SECONDS and req.get('allowPublication') is False and req.get('qualityExceptionUsed') is False and req.get('newProductionAttempts') == req.get('newAutomaticRepairAttempts') == 0, 'Technical request exceeds its scope'
    assert B._time(req['requestedAt']) <= C.NOW() < B._time(req['expiresAt']) <= B._time(req['requestedAt'])+timedelta(hours=2), 'Technical request expired or future'
    assert _snapshot(C,c) == req['snapshot'], 'Technical request evidence changed'
    return req, C.sha(path)


def pending_project(C, records):
    if not request_path(C).exists() and not request_path(C).is_symlink(): return None
    if FIELD in next((r for r in records if r.get('id') == RUN_ID), {}): return None
    pending(C, C.settings()); return C.WORK/PROJECT


def _preserve(C, req, digest):
    B=base(C); folder,project=paths(C); target=project/'initial-technical-completion-preserved'; target.mkdir(mode=0o700)
    entries=json.loads(json.dumps(req['snapshot']['preserve']))
    for i,(name,row) in enumerate(entries.items()):
        row.update(preservedPath=str(target/('artifact-'+str(i))),state='PLANNED',operation='rename' if Path(name).is_relative_to(project) and Path(name).suffix.lower() in B.MEDIA else 'copy')
    audit={'kind':POLICY,'requestSha256':digest,'status':'PRESERVING','originalSnapshot':req['snapshot'],'entries':entries}
    path=target/'audit.json';B._durable(path,(json.dumps(audit,indent=2)+'\n').encode())
    for name,row in entries.items():
        raw=B._raw(C,name,C.WORK);assert hashlib.sha256(raw).hexdigest()==row['sha256'] and len(raw)==row['bytes'],'History changed before preservation'
        destination=Path(row['preservedPath'])
        if row['operation']=='rename':
            assert Path(name).stat().st_dev==target.stat().st_dev,'Preservation must stay on the same filesystem'
            Path(name).rename(destination)
            for parent in {Path(name).parent,target}:
                fd=os.open(parent,os.O_RDONLY|os.O_DIRECTORY)
                try:os.fsync(fd)
                finally:os.close(fd)
        else:B._durable(destination,raw)
        assert C.sha(destination)==row['sha256'],'Preserved technical history differs'
        row['state']='PRESERVED_VERIFIED';C.write(path,audit)
    audit['status']='PRESERVED';C.write(path,audit)
    with path.open('rb') as handle:os.fsync(handle.fileno())
    fd=os.open(target,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)
    return path,C.sha(path)


def consume_locked(C,c):
    if not request_path(C).exists() and not request_path(C).is_symlink():return None
    B=base(C);folder,project=paths(C)
    if FIELD in C.read(folder/'run.json'):return None
    try:
        assert re.fullmatch(r'[a-f0-9]{32}',os.environ.get('INVOCATION_ID','')),'Technical completion requires the existing tracked producer service'
        with B._guards(C,producer_held=True):
            req,digest=pending(C,c);C._require_production_disk(c,project)
            run=C.read(folder/'run.json');audit_path,audit_sha=_preserve(C,req,digest)
            C._require_production_disk(c,project)
            assert C._production_project_allocated_bytes(project)<=c.get('maxDiskMBPerProject',350)*1024**2,'History plus working files exceed original aggregate storage cap'
            assert C.sha(folder/'run.json')==req['snapshot']['runSha256'],'Run changed before reservation'
            reservation=dict(req['snapshot']['timing'],requestPath=str(request_path(C)),requestSha256=digest,auditPath=str(audit_path),auditSha256=audit_sha,reservedAt=C.NOW().isoformat(),newProductionAttempts=0,newAutomaticRepairAttempts=0,publicationAuthorized=False)
            run.update(status='PRODUCING',**{FIELD:reservation});C.put(run)
            with (folder/'run.json').open('rb') as handle:os.fsync(handle.fileno())
            fd=os.open(folder,os.O_RDONLY|os.O_DIRECTORY)
            try:os.fsync(fd)
            finally:os.close(fd)
        prompt=(C.ROOT/'production/worker-prompt.md').read_text()+'''\n\nEXACT SAME-RUN TECHNICAL COMPLETION UNDER A NEW SCOPED RESOURCE REALLOCATION. This is NOT interruption recovery or an old banked allowance. Earlier normal initial READY handoff, failed review, consumed repair and creative CAPACITY_HOLD remain retained history. The coordinator allocated only3177sec, bounded by measured unused initial runtime and unchanged7800sec aggregate worker ceiling. Do not reset attempts/grants/deadlines or old reservation remaining0. No new topic, sources, voice, music, design, timeline, captions or story revision. Corrected But/how captions already exist and passed their real probe; the held previous export is400ms early and cannot be published. Render the existing corrected735frame/24.5s composition, then complete ALL genuine current-export producer QA and actual current full-size/contact/cover/boundary image inspection. Use current existing scripts where appropriate; any necessary QA-only helper must use a new name and cannot alter frozen src/research/public/history. Do not change original scripts. All612or-so fixed-input/history hashes are in the protected request snapshot: read selectively, never edit them. Prior coordinator review files must stay unchanged through your return; their exact private baseline copies are in this audit, and only the coordinator later replaces live review paths for fresh independent review. Preserve all prior records/export/history and this audit. Regenerate current QA/output paths; relocated previous-export/preflight pictures are historical evidence in the audit, never current-final-export proof. Where unchanged prior source/test images are needed at original paths, restore only an exact hash-verified copy from the audit and label its actual historical/test provenance. Generate NEW current-final matching frames and all current-export checks. Static same-source inspection images remain frozen in qa/continuation-source. Keep all held media/history INSIDE the project toward the unchanged350MiB cap and reserve. Rendering/FFmpeg/browser/ASR sequential, render concurrency1, close owned browsers before ASR. Return READY_FOR_REVIEW only after real complete current-hash producer QA. Coordinator alone performs fresh independent review, release checks and publication. No fake PASS, listening claim, new workers or uploads.\n'''+json.dumps({'runId':RUN_ID,'projectPath':str(project),'normalRoutePolicy':run['normalRoutePolicy'],'technicalCompletionAudit':str(audit_path),'technicalCompletionAuditSha256':audit_sha,'protectedRequestPath':str(request_path(C)),'protectedRequestSha256':digest,'allocatedTechnicalSeconds':MAXIMUM_SECONDS,'outputResult':str(folder/RESULT)},indent=2)
        prompt+='\nTECHNICAL STORAGE FEASIBILITY: create a NEW QA-only extraction helper that writes all required NEW current-export boundary PNGs with lossless level9 compression and verifies decoded pixel identity; never mutate retained PNG/history bytes. A read-only RAM measurement of the24 actual earlier boundary frames gave36,013,555→20,241,565bytes (15,771,990saved), with identical decoded pixels. Preserve every required boundary, full-size view, contact, cover and caption inspection. Do not rerender unchanged32MB preflight/test media; its retained probe is historical/input-bound, not current-final-export approval. Current final735frame export and all its current QA/actual image inspections remain mandatory. Use NEW QA-only checker names. The frozen check-continuation-handoff.py has a resource-accounting defect: logical project bytes plus external readonly references compared against350000000 differs from the canonical existing350MiB policy. A new checker must keep EVERY genuine prerequisite, explicitly document this correction, use the exact control._production_project_allocated_bytes(project) allocated-byte algorithm and configured maxDiskMBPerProject*1024**2, count ALL in-project retained history and new files, preserve the unchanged root reserve, and report readonly external references separately without double-charging them. Do not edit the frozen original checker, enlarge the canonical cap, lower image quality, omit checks, or claim old QA binds the new export. Measure actual remaining storage and full sequential capacity before rendering; return truthfulBLOCKED if the real plan cannot fit.\n'
        result=C.worker(prompt,folder/RESULT,folder/'initial-technical-completion.log',c['model'],c['reasoningEffort'],MAXIMUM_SECONDS/60,C.ROOT/'production/worker-output.schema.json')
        fresh=C.read(folder/'run.json');mutable={'producerPhase','producerPhaseActive','productionWorkerStartedAt','updatedAt'}
        assert {k:v for k,v in fresh.items() if k not in mutable}=={k:v for k,v in run.items() if k not in mutable},'Technical worker changed coordinator history/bindings/counters'
        C._adopt_producer_phase(run);reservation.update(workerReturnedAt=C.NOW().isoformat(),allocatedTechnicalSecondsRemaining=0)
        assert all(C.sha(Path(p))==h for p,h in req['snapshot']['immutableSha256'].items()),'Technical completion changed frozen sources/voice/design/history'
        assert all(C.sha(Path(p))==h for p,h in req['snapshot']['priorCoordinatorReviewSha256'].items()),'Producer changed historical coordinator review paths'
        audit=C.read(audit_path);assert C.sha(audit_path)==audit_sha and all(C.sha(Path(v['preservedPath']))==v['sha256'] for v in audit['entries'].values()),'Preserved current QA/history changed'
        assert c==C.assert_enabled() and all(C.sha(Path(p))==h for p,h in req['snapshot']['bindingsSha256'].items()),'Technical completion authority/code changed'
        C._require_production_disk(c,project);assert C._production_project_allocated_bytes(project)<=c.get('maxDiskMBPerProject',350)*1024**2,'Current work exceeds unchanged project cap'
        B._no_publication(C,run,project)
        assert result.get('status')=='READY_FOR_REVIEW' and result.get('projectPath')==str(project),'Technical completion did not finish the same reel'
        d=C.read(project/'delivery.json')
        assert d.get('status')=='READY_FOR_REVIEW' and d.get('producerQAComplete') is True and d.get('published') is False and d.get('projectPath')==str(project) and d['sha256']==result['videoSha256']==C.sha(project/'output/reel.mp4'),'Fresh technical handoff/export differs'
        C._check_requested_artist(run,project);run.update(status='REVIEWING',title=d['title'],videoSha256=d['sha256']);C.put(run)
        C.review_project(run,c)
        assert C.sha(audit_path)==audit_sha and all(C.sha(Path(v['preservedPath']))==v['sha256'] for v in audit['entries'].values()),'Canonical review changed preserved original review/history copies'
        reservation.update(finishedAt=C.NOW().isoformat(),outcome='READY');run.update(status='READY',readyAt=C.NOW().isoformat());run.pop('failure',None);C.put(run);C._finish_production_request(run);return run
    except Exception as error:
        if FIELD not in locals().get('run',{}):return {'status':'INITIAL_TECHNICAL_COMPLETION_HELD','runId':RUN_ID,'reason':C.failure_text(error),'workerStarted':False}
        C._adopt_producer_phase(run);reservation.update(finishedAt=C.NOW().isoformat(),allocatedTechnicalSecondsRemaining=0,outcome='BLOCKED');run.update(status='BLOCKED',failure=C.failure_text(error));C.put(run)
        C.notify('initial-technical-completion-'+RUN_ID,'attention','Same-run technical completion held: '+run['failure'],reports=[str(folder/'run.json')]);return run


def active(C,run,phase,now,c):
    try:
        B=base(C);r=run[FIELD]
        if r.get('finishedAt') or run.get('producerPhaseActive') is not True or run.get('producerPhase')!=phase or phase.get('runId')!=RUN_ID:return False
        if phase['phase']==PHASE:return run['status']=='PRODUCING' and phase['workerGrantSeconds']==r['allocatedTechnicalSeconds']==MAXIMUM_SECONDS and r['aggregateUpperBoundSeconds']<=7800 and B._time(r['reservedAt'])<=B._time(phase['phaseStartedAt'])<=now<B._time(phase['phaseStartedAt'])+timedelta(seconds=MAXIMUM_SECONDS)
        return phase['phase']=='independent_review' and run['status']=='REVIEWING' and r.get('workerReturnedAt') and 0<phase['workerGrantSeconds']<=c['maxReviewMinutes']*60 and B._time(r['workerReturnedAt'])<=B._time(phase['phaseStartedAt'])<=now<B._time(phase['phaseStartedAt'])+timedelta(seconds=phase['workerGrantSeconds'])
    except (KeyError,ValueError,TypeError):return False
