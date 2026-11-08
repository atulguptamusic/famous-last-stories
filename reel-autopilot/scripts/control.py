#!/usr/bin/env python3
"""VPS-only reel coordinator. Facebook receives immediate publications, never schedules."""
from __future__ import annotations
import argparse, contextlib, fcntl, hashlib, importlib.util, json, math, os, re, shutil, stat, subprocess, sys, time, tempfile, types
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit

_timing_spec=importlib.util.spec_from_file_location('fls_control_timing_authorization',Path(__file__).with_name('timing_authorization.py'))
TIMING_AUTHORIZATION=importlib.util.module_from_spec(_timing_spec)
_timing_spec.loader.exec_module(TIMING_AUTHORIZATION)
_review_activation_spec=importlib.util.spec_from_file_location('fls_control_review_policy_activation',Path(__file__).with_name('review_policy_activation.py'))
REVIEW_ACTIVATION=importlib.util.module_from_spec(_review_activation_spec)
_review_activation_spec.loader.exec_module(REVIEW_ACTIVATION)
ROOT=Path(__file__).resolve().parents[1]
WORK=ROOT.parent
CLI='/home/codexmobile/.local/bin/codex'
NOW=lambda:datetime.now(timezone.utc)
REVIEW_ROLES={'contact_sheet':'qa/final-contact.jpg','opening':'qa/inspect-opening.jpg','middle':'qa/inspect-middle.jpg','ending':'qa/inspect-ending.jpg','cover':'output/cover.jpg'}
def read(p): return json.loads(Path(p).read_text())
def write(p,d):
    p=Path(p); p.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w',dir=p.parent,prefix=p.name+'.',suffix='.tmp',delete=False) as f:
        q=Path(f.name);f.write(json.dumps(d,indent=2,ensure_ascii=False)+'\n');f.flush();os.fsync(f.fileno())
    try:q.replace(p)
    finally:q.unlink(missing_ok=True)
def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def failure_text(error,limit=1500):
    return (str(error).strip() or type(error).__name__+': no exception message')[:limit]
def module(name,p):
    s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
def _capacity_module():return module('fls_capacity_continuation',ROOT/'scripts/capacity_continuation.py')
def _freddie_repair_capacity_module():return module('fls_freddie_repair_capacity_continuation',ROOT/'scripts/freddie_repair_capacity_continuation.py')
def _creative_repair_module():return module('fls_creative_repair_continuation',ROOT/'scripts/creative_repair_continuation.py')
def _initial_technical_module():return module('fls_initial_technical_completion',ROOT/'scripts/initial_grant_technical_completion.py')
def _john_metadata_review_module():return module('fls_john_metadata_first_review',ROOT/'state/john-metadata-first-review-092251-20261020/completion.py')
def _pre_export_first_review_module():return module('fls_pre_export_first_review_v1',ROOT/'scripts/pre_export_first_review_v1.py')
def _caption_word_correction_module():return module('fls_caption_word_correction_v1',ROOT/'scripts/caption_word_correction_v1.py')
def _freddie_wardrobe_module():return module('fls_freddie_wardrobe_scope',ROOT/'scripts/freddie_wardrobe_scope_correction.py')
def _p08_caption_module():return module('fls_prince_caption_scope',ROOT/'scripts/prince_caption_scope_correction.py')
def _capacity_control():return types.SimpleNamespace(**globals())
def _model_capacity_hold(records,c):
    try:
        helper=module('fls_model_capacity_cooldown',Path(__file__).with_name('model_capacity_cooldown.py'))
        return helper.check(types.SimpleNamespace(ROOT=ROOT,WORK=WORK,NOW=NOW),records,c)
    except Exception as error:
        return {'status':'MODEL_CAPACITY_CHECK_HELD','reason':failure_text(error),'workerStarted':False,'newProductionAttempts':0}
def _active_capacity_resume(run,phase,now,c):
    if not run.get('capacityContinuationReservation'):return False
    return _capacity_module().active(_capacity_control(),run,phase,now,c)
def request_capacity_continuation(rid,path):
    c=assert_enabled()
    return _capacity_module().request(_capacity_control(),rid,path,c)
def request_disk_hold_repair(rid,path):
    c=assert_enabled()
    return module('fls_disk_hold_repair_intake',ROOT/'scripts/disk_hold_repair_intake.py').request(_capacity_control(),rid,path,c)
def settings(): return read(ROOT/'config/settings.json')
def notify(event_id,kind,summary,**extra):
    try:return module('fls_notifications',ROOT/'notifications/bridge.py').enqueue(dict(event_id=event_id,kind=kind,summary=summary,**extra))
    except Exception as e:
        write(ROOT/'state/notification-error.json',{'at':NOW().isoformat(),'error':type(e).__name__,'eventId':event_id,'kind':kind})
def runs():
    return [read(p) for p in sorted((ROOT/'runs').glob('*/run.json'))]
def put(run):
    if run.get('status') not in {'PRODUCING','REVIEWING'} and 'producerPhaseActive' in run:run['producerPhaseActive']=False
    run['updatedAt']=NOW().isoformat();write(ROOT/'runs'/run['id']/'run.json',run)
@contextlib.contextmanager
def lock(name):
    p=ROOT/'state'/f'{name}.lock';p.parent.mkdir(exist_ok=True)
    with p.open('a') as f:
        try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:yield False;return
        yield True
def date_local(dt,c):return dt.astimezone(ZoneInfo(c['timezone'])).date().isoformat()
def publications():return read(ROOT/'state/publications.json') if (ROOT/'state/publications.json').exists() else []
def reconcile_ledger():
    ledger=publications();known={x['id']for x in ledger};changed=False
    for run in runs():
        if run.get('publishStartedAt') and run['id'] not in known:
            # Reserve accepted/ambiguous attempts even if a crash interrupted final receipts.
            ledger.append({'id':run['id'],'at':run['publishStartedAt'],'title':run.get('title'),
                           'projectPath':run.get('projectPath'),'sha256':run.get('videoSha256'),
                           'status':run['status'],'slot':run.get('slot')});known.add(run['id']);changed=True
    # Persist reservations for already-started uploads, but do not rewrite an
    # unchanged ledger for a local runtime hold or a waiting timer tick.
    if changed:write(ROOT/'state/publications.json',ledger)
    return ledger
def recover_stale_production(c):
    now=NOW()
    # A resumed worker spends the already audited remainder of attempt 1.
    # Its original run may be hours old; that age is not its current deadline.
    try:active_phase=read(ROOT/'state/producer-service-phase.json')
    except (OSError,ValueError):active_phase=None
    def active_resume_within_deadline(run):
        try:
            phase=run.get('producerPhase');reservation=run.get('produceResumeReservation')
            if not isinstance(phase,dict) or not isinstance(reservation,dict):return False
            if (run.get('producerPhaseActive') is not True or run['status']!='PRODUCING'
                    or phase!=active_phase or phase.get('phase')!='production_resume_worker'
                    or phase.get('runId')!=run['id'] or phase.get('runStatus')!='PRODUCING'
                    or not isinstance(phase.get('invocationId'),str)
                    or not re.fullmatch(r'[a-f0-9]{32}',phase['invocationId'])
                    or type(phase.get('serviceMainPID')) is not int or phase['serviceMainPID']<=0
                    or type(run.get('productionAttempt')) is not int or run['productionAttempt']!=1
                    or type(reservation.get('productionAttempt')) is not int or reservation['productionAttempt']!=1
                    or 'finishedAt' in reservation or 'workerReturnedAt' in reservation):return False
            def seconds(value):
                if type(value) not in (int,float) or not math.isfinite(value) or not 0<value<=c['maxProductionMinutes']*60:
                    raise ValueError('Invalid reserved production time')
                return value
            grant=seconds(phase['workerGrantSeconds'])
            original=seconds(run['productionWorkerGrantSeconds'])
            elapsed=seconds(reservation['elapsedWorkerSeconds'])
            remaining=seconds(run['remainingProductionSeconds'])
            if (seconds(reservation['originalWorkerGrantSeconds'])!=original
                    or seconds(reservation['workerSeconds'])!=grant or remaining!=grant
                    or not math.isclose(elapsed+grant,original,rel_tol=0,abs_tol=.000001)
                    or reservation.get('checkpointSha256')!=run.get('produceResumeCheckpointSha256')
                    or not isinstance(reservation.get('checkpointSha256'),str)
                    or not re.fullmatch(r'[a-f0-9]{64}',reservation['checkpointSha256'])):return False
            created=datetime.fromisoformat(run['createdAt'].replace('Z','+00:00'))
            reserved=datetime.fromisoformat(reservation['reservedAt'].replace('Z','+00:00'))
            started=datetime.fromisoformat(phase['phaseStartedAt'].replace('Z','+00:00'))
            if any(t.tzinfo is None for t in (created,reserved,started)):return False
            return created<=reserved<=started<=now<started+timedelta(seconds=grant)
        except (KeyError,TypeError,ValueError,OverflowError):return False
    for run in runs():
        if run['status'] not in ['PRODUCING','REVIEWING']:continue
        if run.get('captionWordCorrection') and _caption_word_correction_module().active(_capacity_control(),run,active_phase,now,c):continue
        if run.get('preExportFirstReview') and _pre_export_first_review_module().active(_capacity_control(),run,active_phase,now,c):continue
        if run.get('johnMetadataFirstReview') and _john_metadata_review_module().active(_capacity_control(),run,active_phase,now,c):continue
        if run.get('freddieWardrobeScopeCorrection') and _freddie_wardrobe_module().active(_capacity_control(),run,active_phase,now,c):continue
        if run.get('princeCaptionScopeCorrection') and _p08_caption_module().active(_capacity_control(),run,active_phase,now,c):continue
        if run.get('initialTechnicalCompletion') and _initial_technical_module().active(_capacity_control(),run,active_phase,now,c):continue
        if run.get('freddieRepairCapacityContinuation') and _freddie_repair_capacity_module().active(_capacity_control(),run,active_phase,now,c):continue
        if run.get('creativeRepairContinuation') and _creative_repair_module().active(_capacity_control(),run,active_phase,now,c):continue
        if active_resume_within_deadline(run) or _active_capacity_resume(run,active_phase,now,c) or _active_owner_completion_within_deadline(run,active_phase,now,c) or _active_post_review_correction_within_deadline(run,active_phase,now,c) or _active_post_review_correction_review(run,active_phase,now,c) or _active_john_post_review_correction(run,active_phase,now,c) or _active_manual_completion_review(run,active_phase,now,c) or _rain_operator_review_module().active(_revolution_correction_control(),run,active_phase,now,c) or _rain_correction_module().active(_revolution_correction_control(),run,active_phase,now,c) or _revolution_correction_module().active(_revolution_correction_control(),run,active_phase,now,c) or _revolution_boundary_module().active(_revolution_correction_control(),run,active_phase,now,c) or _revolution_manual_review_module().active(_revolution_correction_control(),run,active_phase,now,c):continue
        age=(now-datetime.fromisoformat(run['createdAt'])).total_seconds()
        if age>(c['maxProductionMinutes']+2*c['maxReviewMinutes']+35+15)*60:
            run.update(status='BLOCKED',failure='Stale production after worker deadline; inspect saved project before retrying a different run');put(run)
            _finish_production_request(run)
            notify('stale-'+run['id'],'attention',run['failure'],reports=[str(ROOT/'runs'/run['id']/'run.json')])
def recover_stale_publication():
    # A crashed uploader must be reported, never silently re-uploaded.
    with lock('publisher') as acquired:
        if not acquired:return
        for run in runs():
            if run['status']!='PUBLISHING' or not run.get('publishStartedAt'):continue
            if (NOW()-datetime.fromisoformat(run['publishStartedAt'])).total_seconds()<50*60:continue
            run.update(status='PUBLICATION_HELD',failure='Publisher ended without a completion record. Reconcile existing remote IDs and receipts; do not upload another copy.')
            put(run)
            notify('publish-'+run['id'],'attention',run['failure'],reports=[str(ROOT/'runs'/run['id']/'run.json')])
def due_slot(now,c,ledger,records):
    """No catch-up burst: expire missed slots; actual successful/partial posts enforce spacing."""
    local=now.astimezone(ZoneInfo(c['timezone']));day=local.date().isoformat()
    today=[x for x in ledger if date_local(datetime.fromisoformat(x['at']),c)==day]
    if len(today)>=c['targetDailyReels']:return None
    if ledger:
        latest=max(datetime.fromisoformat(x['at']) for x in ledger)
        if (now-latest).total_seconds()<c['minimumGapMinutes']*60:return None
    used={x.get('slot') for x in records if x.get('publishStartedAt')}
    used.update(attempt.get('slot') for x in records for attempt in x.get('preuploadRecoveryHistory',[]))
    if c.get('publishNowFirstRun') and 'initial-immediate' not in used and not any(x.get('slot')=='initial-immediate' for x in records):return 'initial-immediate'
    for hhmm in reversed(c['slots']):
        dt=datetime.fromisoformat(day+'T'+hhmm).replace(tzinfo=ZoneInfo(c['timezone']))
        key=day+'T'+hhmm
        age=(now-dt).total_seconds()
        if 0<=age<=c['missedSlotGraceMinutes']*60 and key not in used:return key
    return None
def assert_enabled():
    c=settings();a=read(ROOT/'config/authorization.json')
    assert c['enabled'] and a['authorized'] and a['autonomousPublishing'],'Automation is paused'
    assert a['facebookSchedulingAllowed'] is False and a['directFallbackAllowed'] is False
    assert type(c['targetDailyReels'])is int and 1<=c['targetDailyReels']<=8 and a['maximumDailyReels']==c['targetDailyReels'],'Daily target exceeds or differs from owner authorization'
    assert c.get('releaseReviewMode','independent')in {'independent','producer_objective'},'Unknown release review mode'
    if a.get('reviewPolicy'):assert c.get('releaseReviewMode')==a['reviewPolicy'].get('mode'),'Configured release mode differs from standing owner policy'
    if c.get('releaseReviewMode')=='producer_objective':
        policy=a.get('reviewPolicy',{})
        assert c.get('independentReviewEnabled')is False and policy.get('mode')=='producer_objective' and policy.get('independentReviewEnabled')is False,'Release review policy differs from owner authorization'
        assert policy.get('exactUserInstruction')=='bro remove these long independent review we have to post 5-6 daily' and policy.get('authorizedBy')==a.get('authorizedBy') and c['targetDailyReels']==a.get('targetDailyReels')==6,'Standing producer review authorization is incomplete'
    REVIEW_ACTIVATION.load(ROOT,c,NOW())
    return c

def _bind_new_release_policy(run,c):
    """Bind the new owner policy only to a newly selected run, never history."""
    independent=REVIEW_ACTIVATION.bind_new(ROOT,c,run,NOW())
    if independent:
        run['independentReviewActivation']=independent
        return
    if c.get('releaseReviewMode')!='producer_objective':return
    a=read(ROOT/'config/authorization.json');policy=a['reviewPolicy']
    effective=datetime.fromisoformat(policy['effectiveAt'].replace('Z','+00:00'))
    created=datetime.fromisoformat(run['createdAt'].replace('Z','+00:00'))
    assert effective.tzinfo and created.tzinfo,'Release policy dates must have timezones'
    if created<effective:return
    path=ROOT/'runs'/run['id']/'release-policy.json'
    assert not path.exists() and not path.is_symlink(),'Release policy is already bound'
    write(path,{'schemaVersion':1,'runId':run['id'],'policy':policy,'authorizationSha256':sha(ROOT/'config/authorization.json')});os.chmod(path,0o600)
    run['releaseReviewPolicy']={'mode':'producer_objective','path':str(path),'sha256':sha(path)}

def _producer_objective_policy(run,c=None):
    binding=run.get('releaseReviewPolicy')
    if not binding:return None
    c=c or settings();a=read(ROOT/'config/authorization.json')
    assert binding.get('mode')=='producer_objective' and c.get('releaseReviewMode')=='producer_objective' and c.get('independentReviewEnabled')is False,'Run release policy is disabled or changed'
    path=ROOT/'runs'/run['id']/'release-policy.json'
    raw=_owned_request_bytes(path,path.parent,32768,'Run release policy')
    assert binding.get('path')==str(path) and binding.get('sha256')==hashlib.sha256(raw).hexdigest() and stat.S_IMODE(path.stat().st_mode)==0o600,'Run release policy changed'
    record=json.loads(raw);policy=a.get('reviewPolicy',{})
    assert record.get('schemaVersion')==1 and record.get('runId')==run['id'] and record.get('policy')==policy and record.get('authorizationSha256')==sha(ROOT/'config/authorization.json'),'Standing release policy changed since production began'
    assert policy.get('mode')=='producer_objective' and policy.get('independentReviewEnabled')is False and policy.get('authorizedBy')==a.get('authorizedBy') and policy.get('exactUserInstruction')=='bro remove these long independent review we have to post 5-6 daily','Owner producer review authorization is missing'
    assert datetime.fromisoformat(run['createdAt'].replace('Z','+00:00'))>=datetime.fromisoformat(policy['effectiveAt'].replace('Z','+00:00')),'Historical runs cannot inherit this release policy'
    return binding

def _production_project_allocated_bytes(project):
    project=Path(project)
    assert project.is_absolute() and project==project.resolve() and project.parent==WORK and project.name.startswith('remotion-auto-') and project.is_dir(),'Unsafe existing production project'
    if project.name=='remotion-auto-beatles-revolution-live-vocal-20261011T085734Z':
        return _revolution_correction_module().inventory(project)[1]
    total=0;seen=set()
    for p in project.rglob('*'):
        relative=p.relative_to(project)
        if relative.parts[0]=='node_modules':continue
        assert not p.is_symlink(),'Existing project storage accounting excludes unsafe symlinks'
        st=p.stat()
        if not stat.S_ISREG(st.st_mode):continue
        assert st.st_uid==os.getuid(),'Existing project storage is not locally owned'
        identity=(st.st_dev,st.st_ino)
        if identity in seen:continue
        seen.add(identity);total+=min(st.st_size,st.st_blocks*512)
    return total

def _pending_repair_project(records):
    caption=ROOT/'state/grandfather-caption-word-20261021/request.json'
    if caption.exists() or caption.is_symlink():
        pending=_caption_word_correction_module().pending_project(_capacity_control(),records)
        if pending is not None:return pending
    first_review=ROOT/'state/grandfather-first-review-reconciliation-20261021/request.json'
    if first_review.exists() or first_review.is_symlink():
        pending=_pre_export_first_review_module().pending_project(_capacity_control(),records)
        if pending is not None:return pending
    john=ROOT/'state/john-metadata-first-review-092251-20261020/request.json'
    if john.exists() or john.is_symlink():
        pending=_john_metadata_review_module().pending_project(_capacity_control(),records)
        if pending is not None:return pending
    wardrobe=ROOT/'state/freddie-wardrobe-scope-corrections/20261019T195643Z.json'
    if wardrobe.exists() or wardrobe.is_symlink():
        pending=_freddie_wardrobe_module().pending_project(_capacity_control(),records)
        if pending is not None:return pending
    p08=ROOT/'state/prince-caption-scope-corrections/20261019T161506Z.json'
    if p08.exists() or p08.is_symlink():
        pending=_p08_caption_module().pending_project(_capacity_control(),records)
        if pending is not None:return pending
    technical=ROOT/'state/initial-technical-completions/20261019T161506Z.json'
    if technical.exists() or technical.is_symlink():
        pending=_initial_technical_module().pending_project(_capacity_control(),records)
        if pending is not None:return pending
    freddie_capacity=ROOT/'state/freddie-repair-capacity-continuations/20261020T175351Z.json'
    if freddie_capacity.exists() or freddie_capacity.is_symlink():
        pending=_freddie_repair_capacity_module().pending_project(_capacity_control(),records)
        if pending is not None:return pending
    creative=ROOT/'state/creative-repair-continuations/20261019T161506Z.json'
    if creative.exists() or creative.is_symlink():
        pending=_creative_repair_module().pending_project(_capacity_control(),records)
        if pending is not None:return pending
    operator=next((r for r in records if r.get('id')=='20261016T101934Z' and r.get('status')=='BLOCKED' and r.get('rainOperatorReviewRequested')is True),None)
    if operator:return Path(operator['projectPath'])
    rain=next((r for r in records if r.get('id')=='20261016T101934Z' and r.get('status')=='BLOCKED' and r.get('rainCorrectionRequested')is True),None)
    if rain:return Path(rain['projectPath'])
    manual_revolution=next((r for r in records if r.get('id')=='20261011T085734Z' and r.get('status')=='BLOCKED' and r.get('revolutionManualReviewRequested')is True),None)
    if manual_revolution:return Path(manual_revolution['projectPath'])
    boundary=next((r for r in records if r.get('id')=='20261011T085734Z' and r.get('status')=='BLOCKED' and r.get('revolutionBoundaryCompletionRequested')is True),None)
    if boundary:return Path(boundary['projectPath'])
    revolution=next((r for r in records if r.get('id')=='20261011T085734Z' and r.get('status')=='BLOCKED' and r.get('revolutionCorrectionRequested')is True),None)
    if revolution:return Path(revolution['projectPath'])
    manual=next((r for r in records if r.get('status')=='BLOCKED' and r.get('manualCompletionRequested')is True),None)
    if manual:return Path(manual['projectPath'])
    completion=next((r for r in records if r.get('status')=='BLOCKED' and r.get('id')==OWNER_COMPLETION_RUN and r.get('ownerCompletionRequested')is True),None)
    if completion:return Path(completion['projectPath'])
    correction=next((r for r in records if r.get('status')=='BLOCKED' and r.get('id')==POST_REVIEW_CORRECTION_RUN and (r.get('postReviewCorrectionRequested')is True or r.get('postReviewCorrectionReviewRequested')is True)),None)
    if correction:return Path(correction['projectPath'])
    john=next((r for r in records if r.get('status')=='BLOCKED' and r.get('id')=='20261008T044123Z' and r.get('postReviewCorrectionRequested')is True),None)
    if john:return Path(john['projectPath'])
    # An explicit new production request takes precedence and must reserve its
    # full new-project budget; an invalid queue will be held by its normal path.
    try:
        _,queue=_production_requests()
        if queue and any(r.get('status')=='PENDING' for r in queue['requests']):return None
    except Exception:return None
    if any(r.get('status')=='BLOCKED' and r.get('produceCapacityResumeRequested') is True for r in records):
        return _capacity_module().pending_project(_capacity_control(),records,settings())
    candidate=next((r for r in records if r.get('status')=='BLOCKED' and (r.get('repairRequested')is True or r.get('repairResumeRequested')is True or r.get('postReviewCorrectionRequested')is True)),None)
    return Path(candidate['projectPath']) if candidate and candidate.get('projectPath') else None

def _production_disk_budget(c,existing_project=None):
    """Production reserves its whole project budget before allocating a run.

    Publication retains its separate lower startup threshold. A configured
    private library reserve cannot be silently ignored when reading it fails.
    """
    def integer(value,label):
        assert type(value) is int and 0<value<=1024**4,'Invalid '+label
        return value
    base=integer(c.get('minFreeDiskMB',1500),'production free-disk MiB')*1024**2
    project=integer(c.get('maxDiskMBPerProject',350),'production project MiB')*1024**2
    reserve=0;path=ROOT/'storage/library-config.json'
    if path.exists() or path.is_symlink():
        raw=_owned_request_bytes(path,ROOT/'storage',32*1024,'Private library configuration')
        library=json.loads(raw)
        assert isinstance(library,dict) and type(library.get('schema_version')) is int and library['schema_version']==1,'Unsupported private library configuration'
        assert type(library.get('authorized')) is bool and type(library.get('enabled')) is bool,'Invalid private library activation'
        if library['authorized'] and library['enabled']:
            assert library.get('workspace')==str(WORK),'Private library workspace differs'
            reserve=integer(library.get('disk_reserve_bytes'),'private library disk reserve')
    allocated=_production_project_allocated_bytes(existing_project) if existing_project is not None else 0
    remaining=max(0,project-allocated)
    result={'minimumFreeBytes':max(base,reserve+remaining) if reserve else base,
            'configuredMinimumFreeBytes':base,'libraryReserveBytes':reserve,'projectBudgetBytes':project,
            'existingProjectAllocatedBytes':allocated,'remainingProjectBudgetBytes':remaining}
    p08=ROOT/'state/prince-caption-scope-corrections/20261019T161506Z.json'
    if existing_project is not None and Path(existing_project)==WORK/'remotion-auto-prince-cellphone-answer-20261019T161506Z' and (p08.exists() or p08.is_symlink()):
        result=_p08_caption_module().scoped_budget(_capacity_control(),c,existing_project,result)
    wardrobe=ROOT/'state/freddie-wardrobe-scope-corrections/20261019T195643Z.json'
    if existing_project is not None and Path(existing_project)==WORK/'remotion-auto-freddie-kind-of-magic-transformation-20261019T195643Z' and (wardrobe.exists() or wardrobe.is_symlink()):
        result=_freddie_wardrobe_module().scoped_budget(_capacity_control(),c,existing_project,result)
    return result

def _require_production_disk(c,existing_project=None):
    budget=_production_disk_budget(c,existing_project);free=shutil.disk_usage(WORK).free
    assert free>=budget['minimumFreeBytes'],'Production disk reserve plus project headroom unavailable: '+str(free)+' < '+str(budget['minimumFreeBytes'])+' bytes'
    return dict(budget,freeBytes=free)

PRODUCER_PHASES={'producer-result.json':'production_worker','produce-resume-result.json':'production_resume_worker',
                 'repair-result.json':'repair_worker','reviewer-result.json':'independent_review',
                 'reviewer-handoff-result.json':'handoff_review','owner-completion-result.json':'owner_completion_worker',
                 'reviewer-owner-completion-result.json':'owner_completion_review',
                 'post-review-correction-result.json':'post_review_correction_worker',
                 'reviewer-post-review-correction-result.json':'post_review_correction_review',
                 'reviewer-post-review-correction-recovery-result.json':'post_review_correction_recovery_review',
                 'john-post-review-correction-result.json':'john_post_review_correction_worker',
                 'reviewer-john-post-review-correction-result.json':'john_post_review_correction_review'}
PRODUCER_PHASES['reviewer-manual-completion-result.json']='manual_completion_review'
PRODUCER_PHASES['caption-word-correction-result.json']='caption_word_correction_worker'
PRODUCER_PHASES['reviewer-caption-word-correction-result.json']='independent_review'
PRODUCER_PHASES['revolution-post-review-correction-result.json']='revolution_correction_worker'
PRODUCER_PHASES['reviewer-revolution-post-review-correction-result.json']='revolution_correction_review'
PRODUCER_PHASES['revolution-boundary-scope-completion-result.json']='revolution_boundary_completion_worker'
PRODUCER_PHASES['reviewer-revolution-boundary-scope-completion-result.json']='revolution_boundary_completion_review'
PRODUCER_PHASES['reviewer-revolution-manual-scope-review-result.json']='revolution_manual_scope_review'
PRODUCER_PHASES['capacity-resume-result.json']='capacity_resume_worker'
PRODUCER_PHASES['rain-post-review-correction-result.json']='rain_correction_worker'
PRODUCER_PHASES['reviewer-rain-post-review-correction-result.json']='rain_correction_review'
PRODUCER_PHASES['reviewer-rain-operator-review-result.json']='rain_operator_review'
PRODUCER_PHASES['freddie-repair-capacity-result.json']='freddie_repair_capacity_worker'
PRODUCER_PHASES['reviewer-freddie-repair-capacity-result.json']='independent_review'
PRODUCER_PHASES['creative-repair-continuation-result.json']='creative_repair_continuation_worker'
PRODUCER_PHASES['initial-technical-completion-result.json']='initial_technical_completion_worker'
PRODUCER_PHASES['prince-caption-scope-correction-result.json']='prince_caption_scope_correction_worker'
PRODUCER_PHASES['freddie-wardrobe-scope-correction-result.json']='freddie_wardrobe_scope_correction_worker'
def _track_producer_worker(out,minutes):
    """Bind an active worker to this systemd invocation before launching it."""
    invocation=os.environ.get('INVOCATION_ID')
    out=Path(out);rid=out.parent.name
    if not invocation or not re.fullmatch(r'\d{8}T\d{6}Z',rid) or out.parent!=ROOT/'runs'/rid:return
    phase=PRODUCER_PHASES.get(out.name)
    if re.fullmatch(r'repair-resume-\d+-result.json',out.name):phase='repair_resume_worker'
    if phase is None:return
    run=read(out.parent/'run.json')
    assert run['status'] in {'PRODUCING','REVIEWING'} and not run.get('publishStartedAt') and not run.get('receipt'),'Cannot track a finished or published producer'
    started=NOW().isoformat()
    phase_state={'runId':rid,'invocationId':invocation,'serviceMainPID':os.getpid(),'phase':phase,
                 'phaseStartedAt':started,'workerGrantSeconds':minutes*60,'runStatus':run['status']}
    run.update(producerPhase=phase_state,producerPhaseActive=True)
    if phase=='production_worker':run['productionWorkerStartedAt']=started
    put(run);write(ROOT/'state/producer-service-phase.json',phase_state)

def _adopt_producer_phase(run):
    # worker() records the phase through a fresh disk read. Carry only those
    # fields back to its caller without breaking the caller's reservation refs.
    current=read(ROOT/'runs'/run['id']/'run.json')
    for key in ('producerPhase','producerPhaseActive','productionWorkerStartedAt'):
        if key in current:run[key]=current[key]

def producer_exit():
    """ExecStopPost reconciles only a failed, exactly bound active invocation.

    An inactive service or a newer successful no-op never proves a run failed.
    This hook does not launch workers or touch READY/publication states.
    """
    result=os.environ.get('SERVICE_RESULT');invocation=os.environ.get('INVOCATION_ID')
    if not result or result=='success' or not invocation:return {'status':'NO_FAILED_PRODUCER_EXIT'}
    with lock('producer') as acquired:
        if not acquired:return {'status':'ALREADY_RUNNING'}
        path=ROOT/'state/producer-service-phase.json'
        if not path.is_file():return {'status':'NO_BOUND_PRODUCER_PHASE'}
        phase=read(path);rid=phase.get('runId','')
        if phase.get('invocationId')!=invocation or not re.fullmatch(r'\d{8}T\d{6}Z',rid):return {'status':'DIFFERENT_PRODUCER_INVOCATION'}
        run_path=ROOT/'runs'/rid/'run.json'
        if not run_path.is_file():return {'status':'NO_BOUND_PRODUCER_RUN'}
        run=read(run_path)
        if run.get('id')!=rid or run.get('status') not in {'PRODUCING','REVIEWING'} or run.get('producerPhase')!=phase or run.get('producerPhaseActive') is not True:return {'status':'PRODUCER_PHASE_ALREADY_FINISHED'}
        if run.get('publishStartedAt') or run.get('receipt'):return {'status':'PUBLICATION_ALREADY_STARTED'}
        exit_record=dict(phase,serviceResult=result,exitCode=os.environ.get('EXIT_CODE'),exitStatus=os.environ.get('EXIT_STATUS'),recordedAt=NOW().isoformat(),workerStopped=True)
        run.update(status='BLOCKED',producerPhaseActive=False,producerServiceExit=exit_record,
                   failure='Producer service interrupted during '+phase['phase']+': '+result+'; saved project retained; no upload attempted')
        completion=run.get('ownerCompletionReservation')
        if phase['phase'] in {'owner_completion_worker','owner_completion_review'} and isinstance(completion,dict) and not completion.get('finishedAt'):
            completion.update(finishedAt=NOW().isoformat(),outcome='service_failed',serviceResult=result)
        correction=run.get('postReviewCorrectionReservation')
        if phase['phase'] in {'post_review_correction_worker','post_review_correction_review'} and isinstance(correction,dict) and not correction.get('finishedAt'):
            correction.update(finishedAt=NOW().isoformat(),outcome='service_failed',serviceResult=result)
            run['remainingPostReviewCorrectionSeconds']=0
        if rid=='20261008T044123Z' and phase['phase'] in {'john_post_review_correction_worker','john_post_review_correction_review'} and isinstance(correction,dict) and not correction.get('finishedAt'):
            correction.update(finishedAt=NOW().isoformat(),outcome='service_failed',serviceResult=result)
            run['remainingPostReviewCorrectionSeconds']=0
        correction_review=run.get('postReviewCorrectionReviewReservation')
        if phase['phase']=='post_review_correction_recovery_review' and isinstance(correction_review,dict) and not correction_review.get('finishedAt'):
            correction_review.update(finishedAt=NOW().isoformat(),outcome='service_failed',serviceResult=result)
        manual_review=run.get('manualCompletionReservation')
        if phase['phase']=='manual_completion_review' and isinstance(manual_review,dict) and not manual_review.get('finishedAt'):
            manual_review.update(finishedAt=NOW().isoformat(),outcome='service_failed',serviceResult=result)
        operator=run.get('rainOperatorReviewReservation')
        if phase['phase']=='rain_operator_review' and isinstance(operator,dict) and not operator.get('finishedAt'):
            operator.update(finishedAt=NOW().isoformat(),outcome='service_failed',serviceResult=result)
        rain=run.get('rainCorrectionReservation')
        if phase['phase']in {'rain_correction_worker','rain_correction_review'} and isinstance(rain,dict) and not rain.get('finishedAt'):
            rain.update(finishedAt=NOW().isoformat(),outcome='service_failed',serviceResult=result);run['remainingRainCorrectionSeconds']=0
        revolution=run.get('revolutionCorrectionReservation')
        if phase['phase']in {'revolution_correction_worker','revolution_correction_review'} and isinstance(revolution,dict) and not revolution.get('finishedAt'):
            revolution.update(finishedAt=NOW().isoformat(),outcome='service_failed',serviceResult=result)
            run['remainingRevolutionCorrectionSeconds']=0
        boundary=run.get('revolutionBoundaryCompletionReservation')
        if phase['phase']in {'revolution_boundary_completion_worker','revolution_boundary_completion_review'} and isinstance(boundary,dict) and not boundary.get('finishedAt'):
            boundary.update(finishedAt=NOW().isoformat(),outcome='service_failed',serviceResult=result)
            run['remainingRevolutionBoundaryCompletionSeconds']=0
        manual_revolution=run.get('revolutionManualReviewReservation')
        if phase['phase']=='revolution_manual_scope_review' and isinstance(manual_revolution,dict) and not manual_revolution.get('finishedAt'):
            manual_revolution.update(finishedAt=NOW().isoformat(),outcome='service_failed',serviceResult=result)
        reservation=run.get('produceResumeReservation')
        if phase['phase']=='production_resume_worker' and isinstance(reservation,dict) and not reservation.get('finishedAt'):
            reservation.update(finishedAt=NOW().isoformat(),outcome='service_failed',serviceResult=result)
            run['remainingProductionSeconds']=0
        capacity=run.get('capacityContinuationReservation')
        if phase['phase'] in {'capacity_resume_worker','independent_review'} and isinstance(capacity,dict) and not capacity.get('finishedAt'):
            capacity.update(finishedAt=NOW().isoformat(),outcome='service_failed',serviceResult=result)
            run['remainingProductionSeconds']=0
        wardrobe=run.get('freddieWardrobeScopeCorrection')
        if isinstance(wardrobe,dict) and not wardrobe.get('finishedAt') and phase['phase'] in {'freddie_wardrobe_scope_correction_worker','independent_review'}:
            wardrobe.update(finishedAt=NOW().isoformat(),allocatedCorrectionSecondsRemaining=0,outcome='SERVICE_FAILED',serviceResult=result)
        p08=run.get('princeCaptionScopeCorrection')
        if isinstance(p08,dict) and not p08.get('finishedAt') and phase['phase'] in {'prince_caption_scope_correction_worker','independent_review'}:
            p08.update(finishedAt=NOW().isoformat(),allocatedCorrectionSecondsRemaining=0,outcome='SERVICE_FAILED',serviceResult=result)
        technical=run.get('initialTechnicalCompletion')
        if isinstance(technical,dict) and not technical.get('finishedAt') and phase['phase'] in {'initial_technical_completion_worker','independent_review'}:
            technical.update(finishedAt=NOW().isoformat(),allocatedTechnicalSecondsRemaining=0,outcome='SERVICE_FAILED',serviceResult=result)
        capacity=run.get('freddieRepairCapacityContinuation')
        if isinstance(capacity,dict) and not capacity.get('finishedAt') and phase['phase'] in {'freddie_repair_capacity_worker','independent_review'}:
            capacity.update(finishedAt=NOW().isoformat(),workerSecondsRemaining=0,outcome='SERVICE_FAILED',serviceResult=result)
        creative=run.get('creativeRepairContinuation')
        if isinstance(creative,dict) and not creative.get('finishedAt') and phase['phase'] in {'creative_repair_continuation_worker','independent_review'}:
            creative.update(finishedAt=NOW().isoformat(),workerSecondsRemaining=0,outcome='SERVICE_FAILED',serviceResult=result)
        put(run);write(path,dict(phase,reconciledAt=NOW().isoformat(),serviceResult=result))
        _finish_production_request(run)
        notify('producer-service-'+rid+'-'+invocation,'attention',run['failure'],reports=[str(run_path)])
        return run

def _worker_command(model,effort,out,schema=None,images=(),readonly=False,resume_session=None):
    if resume_session is not None:
        assert isinstance(resume_session,str) and re.fullmatch(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}',resume_session),'Exact saved Codex session UUID required'
    cmd=[CLI,'--search','-a','never','--sandbox','read-only' if readonly else 'danger-full-access','-C',str(WORK),'exec']
    if resume_session is not None:cmd+=['resume']
    cmd+=['--skip-git-repo-check','-m',model,'-c',f'model_reasoning_effort="{effort}"','-o',str(out)]
    if schema:cmd+=['--output-schema',str(schema)]
    for image in images:cmd+=['--image',str(image)]
    if resume_session is not None:cmd+=[resume_session]
    return cmd+['-']

LLM_BACKEND_PATH=ROOT/'config/llm-backend.json'
CLAUDE_EFFORTS={'low','medium','high','xhigh','max'}

def _llm_backend():
    """Owner switch, 7 Nov 2026 ("Allow full automatic"): Codex is no longer available, so workers run on Claude Code."""
    if not LLM_BACKEND_PATH.is_file():return {'backend':'codex'}
    cfg=read(LLM_BACKEND_PATH)
    assert cfg.get('backend') in {'codex','claude'},'Invalid LLM backend setting'
    return cfg

def _claude_model(cfg,model):
    if isinstance(model,str) and model.startswith('claude-'):return model
    return cfg.get('modelMap',{}).get(model) or cfg['defaultModel']

def _claude_effort(cfg,effort):
    effort=cfg.get('effortMap',{}).get(effort,effort)
    return effort if effort in CLAUDE_EFFORTS else 'high'

def _claude_command(cfg,model,effort,schema=None,readonly=False):
    cmd=[cfg.get('cli','/usr/bin/claude'),'-p','--model',_claude_model(cfg,model),'--effort',_claude_effort(cfg,effort),
         '--output-format','stream-json','--verbose','--add-dir',str(WORK)]
    # Read-only workers (strategy) get no file-writing tools; producers keep the full tool access Codex had (danger-full-access).
    cmd+=['--disallowedTools','Write','Edit','NotebookEdit','--permission-mode','dontAsk'] if readonly else ['--dangerously-skip-permissions']
    if schema:cmd+=['--json-schema',Path(schema).read_text()]
    return cmd

def _claude_worker(cfg,prompt,out,log,model,effort,minutes,schema,images,readonly,resume_session):
    import signal,threading
    if images:
        prompt+=('\n\nATTACHED IMAGES: the coordinator supplies these exact image files, in this order. Open every one with the '
                 'Read tool, which displays the image natively, before recording any observation about it:\n'
                 +'\n'.join(f'{i+1}. {Path(x).resolve()}' for i,x in enumerate(images)))
    if resume_session is not None:
        prompt+=('\n\nCONTINUATION NOTE: the earlier worker session cannot be resumed on this backend. Rebuild context from the run '
                 'directory, its logs and retained evidence on disk; do not repeat completed work without cause.')
    prompt+=('\n\nTIMESTAMPS: never estimate or round times. For every timestamp you write (reviewedAt, checkedAt, '
             'createdAt and similar), run `date -u +%Y-%m-%dT%H:%M:%S.%6NZ` at that moment and use its exact output.')
    cmd=_claude_command(cfg,model,effort,schema,readonly)
    env=dict(os.environ)
    token_file=cfg.get('oauthTokenFile')
    if token_file and Path(token_file).is_file():env['CLAUDE_CODE_OAUTH_TOKEN']=Path(token_file).read_text().strip()
    result=None;timed_out=threading.Event()
    with Path(log).open('ab') as f:
        os.fchmod(f.fileno(),0o600)
        p=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=f,cwd=str(WORK),env=env,start_new_session=True)
        def kill():
            timed_out.set()
            for sig in (signal.SIGTERM,signal.SIGKILL):
                try:os.killpg(p.pid,sig)
                except ProcessLookupError:return
                try:p.wait(timeout=20);return
                except subprocess.TimeoutExpired:pass
        timer=threading.Timer(minutes*60,kill);timer.daemon=True;timer.start()
        try:
            p.stdin.write(prompt.encode());p.stdin.close()
            for line in p.stdout:
                f.write(line);f.flush()
                try:event=json.loads(line)
                except ValueError:continue
                if isinstance(event,dict) and event.get('type')=='result':result=event
            p.wait()
        finally:timer.cancel()
    if timed_out.is_set():raise RuntimeError('Bounded Claude worker timed out; no upload attempted')
    assert p.returncode==0 and isinstance(result,dict) and not result.get('is_error'),f'Claude worker failed ({p.returncode}); inspect local run log'
    data=result.get('structured_output')
    if data is None:
        text=(result.get('result') or '').strip()
        match=re.search(r'\{.*\}',text,re.S)
        assert match,'Claude worker returned no JSON result; inspect local run log'
        data=json.loads(match.group(0))
    write(out,data)
    return read(out)

def worker(prompt,out,log,model,effort,minutes,schema=None,images=(),readonly=False,resume_session=None):
    _track_producer_worker(out,minutes)
    deadline=NOW()+timedelta(minutes=minutes)
    handoff_by=deadline-timedelta(seconds=min(120,minutes*60*.1))
    prompt+='\n\nCOORDINATOR WORKER TIME BOUND:\n'+json.dumps({'hardDeadlineUtc':deadline.isoformat(),'handoffByUtc':handoff_by.isoformat(),'maximumWorkerSeconds':minutes*60})
    prompt+='\nComplete required checks and promptly emit ONLY the assigned final output schema as soon as your assigned work is finished. Reserve time for the final output and exit before the hard deadline. This deadline does not permit skipping required checks or fabricating READY/PASS evidence. If completion is impossible, report the concrete remaining issues truthfully using the assigned schema failure state where supported.'
    if not readonly:prompt+=' Producer-owned QA ends at handoff: do not launch or wait for coordinator-owned release checks; complete your actual producer QA and emit the assigned result.'
    backend=_llm_backend()
    if backend['backend']=='claude':
        return _claude_worker(backend,prompt,out,log,model,effort,minutes,schema,images,readonly,resume_session)
    cmd=_worker_command(model,effort,out,schema,images,readonly,resume_session)
    with Path(log).open('ab') as f:
        os.fchmod(f.fileno(),0o600)
        p=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
        try:p.communicate(prompt.encode(),timeout=minutes*60)
        except subprocess.TimeoutExpired:
            import signal
            os.killpg(p.pid,signal.SIGTERM)
            try:p.wait(timeout=20)
            except subprocess.TimeoutExpired:pass
            finally:
                try:os.killpg(p.pid,signal.SIGKILL)
                except ProcessLookupError:pass
            p.wait()
            raise RuntimeError('Bounded Codex worker timed out; no upload attempted')
    assert p.returncode==0 and Path(out).is_file(),f'Codex worker failed ({p.returncode}); inspect local run log'
    return read(out)
def _owned_request_bytes(path,root,maximum,label):
    """Read only a bounded regular owner file, without following symlinks."""
    path=Path(path);root=Path(root)
    assert path.is_absolute() and path.is_relative_to(root) and path==path.resolve(),'Invalid '+label+' path'
    before=path.lstat()
    assert stat.S_ISREG(before.st_mode) and before.st_uid==os.getuid() and not before.st_mode&0o022,label+' must be a regular locally owned file, not writable by others'
    assert 0<before.st_size<=maximum,label+' exceeds its size bound or is empty'
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW),'rb') as f:
        actual=os.fstat(f.fileno())
        assert (actual.st_dev,actual.st_ino,actual.st_size,actual.st_mtime_ns)==(before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns),label+' changed before reading'
        data=f.read(maximum+1)
        after=os.fstat(f.fileno())
        assert (after.st_size,after.st_mtime_ns,after.st_ctime_ns)==(actual.st_size,actual.st_mtime_ns,actual.st_ctime_ns),label+' changed while reading'
    assert 0<len(data)<=maximum,label+' exceeds its size bound or is empty'
    return data

def _production_requests():
    path=ROOT/'state/user-production-requests.json'
    if not path.exists() and not path.is_symlink():return path,None
    queue=json.loads(_owned_request_bytes(path,ROOT/'state',128*1024,'Production request queue'))
    assert isinstance(queue,dict) and type(queue.get('schemaVersion')) is int and queue['schemaVersion']==1,'Unsupported production request queue'
    requests=queue.get('requests')
    assert isinstance(requests,list) and len(requests)<=64,'Invalid production request list'
    ids=[]
    for request in requests:
        assert isinstance(request,dict) and isinstance(request.get('id'),str) and re.fullmatch(r'[A-Za-z0-9_-]{1,100}',request['id']),'Invalid production request ID'
        assert request.get('status') in {'PENDING','RESERVED','COMPLETED_READY','BLOCKED'},'Invalid production request status'
        ids.append(request['id'])
    assert len(ids)==len(set(ids)),'Duplicate production request ID'
    return path,queue

def _pending_production_request(queue=None):
    if queue is None:_,queue=_production_requests()
    if queue is None:return None,None,None
    pending=[]
    for request in queue['requests']:
        if request['status']!='PENDING':continue
        assert not request.get('runId') and not request.get('reservedAt'),'A consumed production request cannot be made pending again'
        requested=datetime.fromisoformat(request['requestedAt'].replace('Z','+00:00'))
        assert requested.tzinfo is not None and requested<=NOW(),'Invalid or future production request time'
        pending.append((requested,request['id'],request))
    if not pending:return None,None,None
    request=min(pending,key=lambda item:(item[0],item[1]))[2]
    artist=request.get('artist');instruction=request.get('exactUserInstruction')
    assert isinstance(artist,str) and 1<=len(artist)<=120 and artist.strip()==artist and all(ord(c)>=32 for c in artist),'Invalid requested artist'
    assert isinstance(instruction,str) and 1<=len(instruction)<=2000,'Missing exact user instruction'
    expected=request.get('briefSha256')
    assert isinstance(expected,str) and re.fullmatch(r'[a-f0-9]{64}',expected),'Invalid approved brief hash'
    brief_bytes=_owned_request_bytes(request.get('briefPath',''),ROOT/'requests',32*1024,'Approved production brief')
    assert hashlib.sha256(brief_bytes).hexdigest()==expected,'Approved production brief changed after request'
    brief=brief_bytes.decode('utf-8')
    assert brief.strip(),'Approved production brief is blank'
    # A queue status reset cannot allocate another run for an already bound ID.
    assert not any(r.get('productionRequest',{}).get('id')==request['id'] for r in runs()),'Production request already belongs to a run; use same-run recovery only'
    return queue,request,brief

def _daily_editorial_focus():
    """Validate one owner brief for its exact IST calendar day, without writes."""
    path=ROOT/'state/daily-editorial-focus.json'
    if not path.exists() and not path.is_symlink():return None,None
    raw=_owned_request_bytes(path,ROOT/'state',32*1024,'Daily editorial focus')
    focus=json.loads(raw)
    assert isinstance(focus,dict) and type(focus.get('schemaVersion')) is int and focus['schemaVersion']==1,'Unsupported daily editorial focus schema'
    assert focus.get('kind')=='owner_daily_editorial_focus' and focus.get('authorized') is True,'Daily editorial focus is not owner authorized'
    assert isinstance(focus.get('id'),str) and re.fullmatch(r'[A-Za-z0-9_-]{1,100}',focus['id']),'Invalid daily editorial focus ID'
    artist=focus.get('artist');instruction=focus.get('exactUserInstruction')
    assert isinstance(artist,str) and 1<=len(artist)<=120 and artist.strip()==artist and all(ord(c)>=32 for c in artist),'Invalid daily focus artist'
    assert isinstance(instruction,str) and 1<=len(instruction)<=2000 and instruction.strip(),'Missing daily focus owner instruction'
    assert focus.get('displayTimezone')=='Asia/Kolkata','Daily editorial focus must use Asia/Kolkata'
    local_date=focus.get('dateLocal')
    assert isinstance(local_date,str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}',local_date),'Invalid daily focus local date'
    start=datetime.fromisoformat(local_date+'T00:00:00').replace(tzinfo=ZoneInfo('Asia/Kolkata'))
    end=start+timedelta(days=1)
    times=[]
    for key in ('startsAt','expiresAt','requestedAt'):
        assert isinstance(focus.get(key),str),'Missing daily focus '+key
        value=datetime.fromisoformat(focus[key].replace('Z','+00:00'))
        assert value.tzinfo is not None,'Daily focus timestamps require a timezone'
        times.append(value)
    begins,expires,requested=times
    assert begins==start and expires==end,'Daily focus window must equal the exact local calendar day'
    assert start<=requested<end and requested<=NOW(),'Daily focus request must be inside its day and not in the future'
    expected=focus.get('briefSha256')
    assert isinstance(expected,str) and re.fullmatch(r'[a-f0-9]{64}',expected),'Invalid daily focus brief hash'
    brief_path=focus.get('briefPath')
    assert isinstance(brief_path,str) and Path(brief_path).is_absolute() and Path(brief_path).is_relative_to(ROOT/'requests') and '..' not in Path(brief_path).parts,'Invalid daily focus approved brief path'
    # An expired selection window cannot hold tomorrow's ordinary queue merely
    # because its obsolete brief was moved or changed. Bound runs recheck their
    # original brief separately before review.
    if NOW()>=end:return None,None
    brief_raw=_owned_request_bytes(focus.get('briefPath',''),ROOT/'requests',32*1024,'Daily focus approved brief')
    assert hashlib.sha256(brief_raw).hexdigest()==expected,'Daily focus approved brief changed after authorization'
    brief=brief_raw.decode('utf-8');assert brief.strip(),'Daily focus approved brief is blank'
    binding={key:focus[key] for key in ('id','artist','displayTimezone','dateLocal','startsAt','expiresAt','requestedAt','exactUserInstruction','briefPath','briefSha256')}
    binding.update(focusPath=str(path),focusSha256=hashlib.sha256(raw).hexdigest())
    return binding,brief

def _hold_daily_editorial_focus(error):
    path=ROOT/'state/daily-editorial-focus-held.json'
    result={'status':'FOCUS_HELD','at':NOW().isoformat(),'focusPath':str(ROOT/'state/daily-editorial-focus.json'),'reason':failure_text(error,1500)}
    write(path,result)
    notify('daily-editorial-focus-held','attention','Daily editorial focus held before production: '+result['reason'],reports=[str(path)])
    return result

def _owner_artist_focus():
    """Validate a persistent owner constraint without selecting or writing a run."""
    # The protected sidecar lets new coordinators adopt an owner-authorized mix
    # while an already-running legacy process keeps its original single-artist
    # file unchanged. Never fall back from a present but invalid new sidecar.
    mixed_path=ROOT/'state/owner-artist-focus-v2.json'
    latest_path=ROOT/'state/owner-artist-focus-v3.json'
    path=latest_path if latest_path.exists() or latest_path.is_symlink() else mixed_path if mixed_path.exists() or mixed_path.is_symlink() else ROOT/'state/owner-artist-focus.json'
    if not path.exists() and not path.is_symlink():return None,None
    raw=_owned_request_bytes(path,ROOT/'state',32*1024,'Owner artist focus');focus=json.loads(raw)
    assert isinstance(focus,dict) and type(focus.get('schemaVersion')) is int and focus['schemaVersion'] in {1,2},'Unsupported owner artist focus schema'
    assert path not in (mixed_path,latest_path) or focus['schemaVersion']==2,'Mixed artist focus sidecar requires schema 2'
    assert focus.get('kind')=='owner_artist_focus' and focus.get('authorized') is True,'Owner artist focus is not authorized'
    assert isinstance(focus.get('id'),str) and re.fullmatch(r'[A-Za-z0-9_-]{1,100}',focus['id']),'Invalid owner artist focus ID'
    instruction=focus.get('exactUserInstruction')
    if focus['schemaVersion']==1:
        artist=focus.get('artist')
        assert _valid_focus_artist(artist),'Invalid owner focus artist'
    else:
        assert 'artist' not in focus,'A mixed artist focus cannot preselect a run artist'
        _focus_artist_groups(focus)
        assert focus.get('selectionPolicy')=='round_robin','Unsupported owner artist selection policy'
        assert focus.get('startingArtist') in [entry['artist'] for entry in focus['artists']],'Invalid starting artist'
        _focus_selection_sequence(focus)
    assert isinstance(instruction,str) and 1<=len(instruction)<=2000 and instruction.strip(),'Missing owner focus instruction'
    assert isinstance(focus.get('requestedAt'),str),'Missing owner focus request time'
    requested=datetime.fromisoformat(focus['requestedAt'].replace('Z','+00:00'))
    assert requested.tzinfo is not None and requested<=NOW(),'Invalid or future owner focus request time'
    assert 'expiresAt' not in focus,'Persistent artist focus cannot expire automatically'
    expected=focus.get('briefSha256')
    assert isinstance(expected,str) and re.fullmatch(r'[a-f0-9]{64}',expected),'Invalid owner focus brief hash'
    brief_raw=_owned_request_bytes(focus.get('briefPath',''),ROOT/'requests',32*1024,'Owner artist focus brief')
    assert hashlib.sha256(brief_raw).hexdigest()==expected,'Owner artist focus brief changed after authorization'
    brief=brief_raw.decode('utf-8');assert brief.strip(),'Owner artist focus brief is blank'
    keys=('id','artist','requestedAt','exactUserInstruction','briefPath','briefSha256') if focus['schemaVersion']==1 else ('schemaVersion','id','artists','selectionPolicy','startingArtist','requestedAt','exactUserInstruction','briefPath','briefSha256')
    binding={key:focus[key] for key in keys}
    if focus['schemaVersion']==2 and 'selectionSequence' in focus:binding['selectionSequence']=focus['selectionSequence']
    binding.update(focusPath=str(path),focusSha256=hashlib.sha256(raw).hexdigest())
    return binding,brief

def _valid_focus_artist(artist):
    return isinstance(artist,str) and 1<=len(artist)<=120 and artist.strip()==artist and all(ord(c)>=32 for c in artist)

def _focus_artist_groups(focus):
    """Canonical artists and unambiguous aliases for the new mix schema only."""
    entries=focus.get('artists')
    assert isinstance(entries,list) and 2<=len(entries)<=10,'An artist mix requires 2 to 10 artists'
    groups={};seen=set()
    for entry in entries:
        assert isinstance(entry,dict) and set(entry)=={'artist','aliases'},'Invalid mixed artist entry'
        artist=entry.get('artist');aliases=entry.get('aliases')
        assert _valid_focus_artist(artist),'Invalid mixed focus artist'
        assert isinstance(aliases,list) and len(aliases)<=10 and all(_valid_focus_artist(alias) for alias in aliases),'Invalid mixed focus aliases'
        terms=[artist,*aliases];folded=[term.casefold() for term in terms]
        assert len(set(folded))==len(folded) and not seen.intersection(folded),'Mixed artist aliases must be unique and unambiguous'
        seen.update(folded);groups[artist]=set(folded)
    return groups

def _canonical_focus_artist(focus,artist):
    if focus.get('schemaVersion')!=2:
        return focus['artist'] if artist.casefold()==focus['artist'].casefold() else None
    return next((canonical for canonical,aliases in _focus_artist_groups(focus).items() if artist.casefold() in aliases),None)

def _focus_selection_sequence(focus):
    groups=_focus_artist_groups(focus)
    sequence=focus.get('selectionSequence',list(groups))
    assert isinstance(sequence,list) and 2<=len(sequence)<=60 and all(isinstance(artist,str) and artist in groups for artist in sequence),'Invalid mixed artist selection sequence'
    assert set(sequence)==set(groups),'Mixed selection sequence must include every allowed canonical artist'
    return sequence

def _select_owner_artist_focus(focus,request,daily,records):
    """Reserve one canonical artist in memory; existing run bindings never change."""
    if not focus or focus.get('schemaVersion')!=2:return focus
    groups=_focus_artist_groups(focus);ordered=_focus_selection_sequence(focus);scope=request or daily
    previous=None
    if scope:
        artist=_canonical_focus_artist(focus,scope['artist'])
        assert artist,'Selected artist is outside the persistent owner artist mix'
        index=ordered.index(artist)
        reason='owner_request' if request else 'daily_editorial_focus'
    else:
        candidates=[run for run in records if run.get('artistFocus',{}).get('schemaVersion')==2 and run['artistFocus'].get('focusSha256')==focus['focusSha256']]
        if candidates:
            previous=max(candidates,key=lambda run:(run['createdAt'],run['id']))
            prior=previous['artistFocus'].get('artist')
            assert prior in groups,'A prior mixed focus reservation lost its canonical artist'
            prior_index=previous['artistFocus'].get('selectionSequenceIndex',ordered.index(prior))
            assert type(prior_index) is int and 0<=prior_index<len(ordered) and ordered[prior_index]==prior,'A prior mixed focus sequence position changed'
            index=(prior_index+1)%len(ordered)
        else:index=ordered.index(focus['startingArtist'])
        artist=ordered[index]
        reason='round_robin'
    binding=dict(focus,artist=artist,selectionReason=reason,selectionSequenceIndex=index)
    binding.pop('skippedArtists',None)
    if previous:binding['previousSelectionRunId']=previous['id']
    return binding

def _available_owner_artist_focus(focus,request,daily,records,c,emit_notification=True):
    """Skip held ordinary mix candidates without changing a hold or reserving a run."""
    selected=_select_owner_artist_focus(focus,request,daily,records)
    scope=_selection_capability_scope(request,daily,selected)
    if not selected or selected.get('schemaVersion')!=2 or request or daily:
        return selected,_production_capability_guard(records,scope,c,emit_notification=emit_notification)
    ordered=_focus_selection_sequence(selected);start=selected['selectionSequenceIndex']
    skipped=[];checked={}
    for offset in range(len(ordered)):
        index=(start+offset)%len(ordered);artist=ordered[index]
        candidate=dict(selected,artist=artist,selectionSequenceIndex=index)
        if artist in checked:continue
        hold=_production_capability_guard(records,_selection_capability_scope(None,None,candidate),c,emit_notification=False)
        checked[artist]=hold
        if not hold:
            if skipped:candidate['skippedArtists']=skipped
            return candidate,None
        skipped.append({'artist':artist,'selectionSequenceIndex':index,'hold':hold})
    held={'status':'ARTIST_MIX_CAPABILITY_HELD','focusSha256':selected['focusSha256'],'producerModel':c['model'],
          'reason':'Every allowed artist is held for the current producer model and approved scope. Inspect artistHolds and resolve the documented capability or evidence issue; no new worker or production allowance was reserved.',
          'artistHolds':skipped,'workerStarted':False,'newProductionAttempts':0}
    if emit_notification:
        event='artist-mix-capability-'+selected['focusSha256'][:16]+'-'+hashlib.sha256(c['model'].encode()).hexdigest()[:12]
        notify(event,'attention',held['reason'],reports=[row['hold']['producerResultPath'] for row in skipped if row['hold'].get('producerResultPath')])
    return None,held

def _artist_focus_hold(error,run_id=None):
    result={'status':'ARTIST_FOCUS_HELD','runId':run_id,'reason':failure_text(error)}
    notify('owner-artist-focus-'+(run_id or 'selection'),'attention','Artist focus held before a new worker or publication reservation: '+result['reason'])
    return result

def _check_focus_selection(focus,request,daily):
    if not focus:return
    for scope in (request,daily):
        if scope:
            assert _canonical_focus_artist(focus,scope['artist']),'Selected request or daily artist conflicts with the persistent owner artist focus'

def _artist_focus_publication_hold(run,focus=None,immediate_request=None):
    # Existing API reservations and verified public items are reconciled under
    # their original authorization; a new preference never cancels them.
    if run.get('publishStartedAt') or run.get('receipt') or run.get('status')=='PUBLISHING' or str(run.get('status','')).startswith('PUBLISHED'):return None
    try:
        if focus is None:focus,_=_owner_artist_focus()
        if focus and immediate_request and run.get('artistPublicationException'):
            exception=module('fls_artist_publication_exception',ROOT/'scripts/artist_publication_exception.py')
            if exception.validate(types.SimpleNamespace(**globals()),run,focus,immediate_request):return None
        if focus:_check_requested_artist({'artistFocus':focus},Path(run['projectPath']))
    except Exception as error:return _artist_focus_hold(error,run.get('id'))
    return None

def _hold_production_request(error,request_id=None):
    reason=str(error)[:1500];path=ROOT/'state/user-production-request-held.json'
    result={'status':'REQUEST_HELD','at':NOW().isoformat(),'requestId':request_id,'reason':reason}
    write(path,result)
    notify('production-request-'+(request_id or 'queue'),'attention','Requested reel held before launch: '+reason,reports=[str(path)])
    return result

def _reserve_production_request(queue,request,rid):
    path,current=_production_requests()
    assert current==queue,'Production request queue changed before reservation'
    saved=next(r for r in current['requests'] if r['id']==request['id'])
    assert saved['status']=='PENDING' and not saved.get('runId'),'Production request was already consumed'
    reserved=NOW().isoformat()
    saved.update(status='RESERVED',runId=rid,reservedAt=reserved)
    saved.setdefault('audit',[]).append({'at':reserved,'status':'RESERVED','runId':rid,'reason':'One existing-coordinator production allowance reserved before worker launch; no automatic replay'})
    write(path,current)
    return {key:saved[key] for key in ('id','artist','briefPath','briefSha256','requestedAt','exactUserInstruction','runId','reservedAt')}

def _finish_production_request(run):
    binding=run.get('productionRequest')
    if not binding:return
    path,queue=_production_requests()
    assert queue is not None,'Reserved production request queue is missing'
    saved=next((r for r in queue['requests'] if r['id']==binding['id']),None)
    assert saved and saved.get('runId')==run['id'] and saved.get('status') in {'RESERVED','BLOCKED','COMPLETED_READY'},'Reserved production request binding changed'
    status='COMPLETED_READY' if run['status']=='READY' else 'BLOCKED'
    at=NOW().isoformat();saved.update(status=status,finishedAt=at)
    ready_reason='Producer release checks complete; independent review not performed' if status=='COMPLETED_READY' and run.get('releaseReviewPolicy',{}).get('mode')=='producer_objective' else 'Independent review and release gate complete'
    saved.setdefault('audit',[]).append({'at':at,'status':status,'runId':run['id'],'runStatus':run['status'],'reason':run.get('failure',ready_reason)})
    write(path,queue)

def _check_requested_artist(run,project):
    bindings=[run[key] for key in ('productionRequest','editorialFocus','artistFocus') if run.get(key)]
    if not bindings:return
    topic=read(project/'research/autopilot-topic.json')
    terms=topic.get('artistTerms',[])
    assert isinstance(terms,list),'Invalid topic artist terms'
    folded={term.strip().casefold() for term in terms if isinstance(term,str)}
    for binding in bindings:
        if binding.get('schemaVersion')==2:
            groups=_focus_artist_groups(binding)
            selected=binding.get('artist')
            assert selected is None or selected in groups,'Invalid canonical mixed focus reservation'
            allowed=groups[selected] if selected else set().union(*groups.values())
        else:allowed={binding['artist'].casefold()}
        assert allowed.intersection(folded),'Producer selected another artist instead of the exact requested artist; no alternate story is permitted'

def _producer_model_evidence(run):
    """Use the reserved model, or only the protected legacy CLI header."""
    if not isinstance(run.get('id'),str) or not re.fullmatch(r'\d{8}T\d{6}Z',run['id']):return None,None
    model=run.get('producerModel')
    if isinstance(model,str) and re.fullmatch(r'[A-Za-z0-9._-]{1,100}',model):
        return model,{'source':'coordinator_reservation'}
    path=ROOT/'runs'/run['id']/'producer.log'
    try:
        assert path==path.resolve(),'Unsafe producer log path'
        before=path.lstat()
        assert stat.S_ISREG(before.st_mode) and before.st_uid==os.getuid() and not before.st_mode&0o022,'Unprotected producer log'
        with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW),'rb') as f:
            actual=os.fstat(f.fileno())
            assert (actual.st_dev,actual.st_ino,actual.st_size,actual.st_mtime_ns)==(before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns),'Producer log changed'
            header=f.read(1024)
        match=re.match(rb'\AOpenAI Codex v[^\n]+\n--------\nworkdir: [^\n]+\nmodel: ([A-Za-z0-9._-]{1,100})\nprovider: [^\n]+\n',header)
        if match:return match[1].decode('ascii'),{'source':'protected_cli_header','path':str(path),'headerSha256':hashlib.sha256(header).hexdigest()}
    except (OSError,AssertionError):pass
    return None,None

def _capability_brief_scope(value):
    """Every mandatory brief participates in the exact capability scope."""
    bindings=[value] if value.get('briefSha256') else [value[key] for key in ('productionRequest','editorialFocus','artistFocus') if value.get(key)]
    hashes=sorted({binding['briefSha256'] for binding in bindings})
    assert hashes and all(isinstance(h,str) and re.fullmatch(r'[a-f0-9]{64}',h) for h in hashes),'Invalid capability brief scope'
    # A shared mix brief must not transfer a Freddie-specific capability hold
    # to the next Beatles selection. Preserve every legacy scope byte-for-byte.
    mixed=next((binding for binding in bindings if binding.get('schemaVersion')==2),None)
    scope=hashes
    if mixed:
        assert mixed.get('artist') in _focus_artist_groups(mixed),'Mixed capability scope requires one selected artist'
        scope={'briefSha256s':hashes,'artist':mixed['artist'],'focusSha256':mixed['focusSha256']}
    return {'briefSha256s':hashes,'scopeSha256':hashlib.sha256(json.dumps(scope,separators=(',',':')).encode()).hexdigest()}

def _selection_capability_scope(request,daily,artist):
    return {'productionRequest':request,'editorialFocus':daily if not request else None,'artistFocus':artist}

def _producer_capability_evidence(run):
    """A capability failure is distinct from an ordinary failed quality check."""
    assert isinstance(run.get('id'),str) and re.fullmatch(r'\d{8}T\d{6}Z',run['id']),'Invalid producer capability run identity'
    binding=run.get('productionRequest') or run.get('editorialFocus') or run.get('artistFocus')
    if not binding:
        assert 'producerCapabilityHold' not in run,'Saved producer capability hold lost its mandatory brief bindings'
        return None
    scope=_capability_brief_scope(run)
    expected=run.get('producerCapabilityHold')
    path=ROOT/'runs'/run['id']/'producer-result.json'
    raw=_owned_request_bytes(path,path.parent,32*1024,'Producer capability result')
    result=json.loads(raw);assert isinstance(result,dict),'Producer capability result must be an object'
    reasons=result.get('blockedReasons',[])
    explicit=[x for x in reasons if isinstance(x,str) and x.startswith('AUDIO_PERCEPTION_UNAVAILABLE:') and x[len('AUDIO_PERCEPTION_UNAVAILABLE:'):].strip()] if isinstance(reasons,list) else []
    if 'producerCapabilityHold' in run:
        assert isinstance(expected,dict) and expected.get('code')=='AUDIO_PERCEPTION_UNAVAILABLE','Invalid saved producer capability hold'
        assert expected.get('producerResultSha256')==hashlib.sha256(raw).hexdigest(),'Saved producer capability result changed'
        assert expected.get('briefSha256')==binding.get('briefSha256') and expected.get('producerModel')==run.get('producerModel'),'Saved producer capability scope changed'
        if expected.get('scopeSha256'):
            assert expected.get('scopeSha256')==scope['scopeSha256'] and expected.get('briefSha256s')==scope['briefSha256s'],'Saved combined capability scope changed'
        else:assert scope['briefSha256s']==[binding['briefSha256']],'Legacy capability hold cannot acquire another mandatory brief'
        assert result.get('status')=='BLOCKED' and explicit,'Saved producer capability failure changed'
    if result.get('status')!='BLOCKED' or not explicit:return None
    model,model_evidence=_producer_model_evidence(run)
    if not model:return None
    return {'code':'AUDIO_PERCEPTION_UNAVAILABLE','briefSha256':binding['briefSha256'],**scope,'producerModel':model,
            'producerResultPath':str(path),'producerResultSha256':hashlib.sha256(raw).hexdigest(),
            'modelEvidence':model_evidence,'blockedReasons':explicit}

def _production_capability_guard(records,binding,c,emit_notification=True):
    """Do not spend another ordinary allowance on the exact unsupported scope."""
    if not binding:return None
    if not binding.get('briefSha256') and not any(binding.get(key) for key in ('productionRequest','editorialFocus','artistFocus')):return None
    scope=_capability_brief_scope(binding)
    for run in reversed(records):
        if run.get('status')!='BLOCKED':continue
        saved=run.get('producerCapabilityHold')
        try:previous_scope=_capability_brief_scope(run)
        except (AssertionError,TypeError,KeyError):previous_scope=None
        saved_scope=saved.get('scopeSha256') if isinstance(saved,dict) else None
        if isinstance(saved,dict) and not saved_scope:
            try:saved_scope=_capability_brief_scope({'briefSha256':saved.get('briefSha256')})['scopeSha256']
            except (AssertionError,TypeError,KeyError):pass
        if previous_scope!=scope and saved_scope!=scope['scopeSha256']:continue
        model,_=_producer_model_evidence(run)
        saved_model=saved.get('producerModel') if isinstance(saved,dict) else None
        if model!=c['model'] and saved_model!=c['model']:continue
        try:evidence=_producer_capability_evidence(run)
        except (OSError,AssertionError,ValueError,TypeError,KeyError) as error:
            # Historical generic BLOCKED runs are not capability holds. A new
            # explicitly recorded hold must retain its original bound proof.
            if 'producerCapabilityHold' not in run:continue
            return {'status':'PRODUCTION_CAPABILITY_EVIDENCE_HELD','sourceRunId':run['id'],'reason':failure_text(error)}
        if evidence:
            result=dict(evidence,status='PRODUCTION_CAPABILITY_HELD',sourceRunId=run['id'],
                        reason='This exact approved brief requires audio perception unavailable to its producer model; no new production allowance was reserved.')
            event='production-capability-'+scope['scopeSha256'][:16]+'-'+hashlib.sha256(c['model'].encode()).hexdigest()[:12]
            if emit_notification:notify(event,'attention',result['reason'],reports=[evidence['producerResultPath']])
            return result
    return None

def _saved_cpu_health():
    """Status is read-only: never sample or wait while reporting readiness."""
    try:
        path=ROOT/'state/resource-health.json'
        health=json.loads(_owned_request_bytes(path,path.parent,128*1024,'Saved resource health'))
        checked=datetime.fromisoformat(health['checkedAt'].replace('Z','+00:00'))
        if checked.tzinfo is None or not NOW()-timedelta(minutes=20)<=checked<=NOW():return None
        if health.get('status') not in {'CPU_AVAILABLE','CPU_STARVED','CPU_HEALTH_UNKNOWN'}:return None
        return health
    except (OSError,AssertionError,KeyError,TypeError,ValueError):return None

def _production_resource_preflight(today):
    """Fresh bounded host check before allocating any new production allowance."""
    try:
        health=module('fls_resource_health',ROOT/'scripts/resource_health.py').sample_cpu_health()
        assert isinstance(health,dict) and health.get('status')in {'CPU_AVAILABLE','CPU_STARVED','CPU_HEALTH_UNKNOWN'},'Unsupported CPU health response'
        health=dict(health,checkedAt=NOW().isoformat())
    except Exception as error:
        health={'status':'CPU_HEALTH_UNKNOWN','checkedAt':NOW().isoformat(),'reason':failure_text(error)}
    path=ROOT/'state/resource-health.json'
    try:write(path,health)
    except Exception as error:
        return {'status':'RESOURCE_HEALTH_HELD','resourceHealth':dict(health,persistenceError=failure_text(error)),'workerStarted':False,'newProductionAttempts':0}
    if health['status']=='CPU_AVAILABLE':return None
    if health['status']=='CPU_STARVED':
        notify('cpu-starved-'+today,'attention','New reel production is waiting because measured VPS CPU steal is high. The existing producer timer retries every 15 minutes; no new production attempt was reserved.',reports=[str(path)])
    return {'status':'CPU_STARVED' if health['status']=='CPU_STARVED' else 'RESOURCE_HEALTH_HELD','resourceHealth':health,'workerStarted':False,'newProductionAttempts':0}

def _production_readiness(c,records):
    """Read-only selection readiness, independent of timer enablement."""
    try:
        artist_focus,_=_owner_artist_focus();focus,_=_daily_editorial_focus()
        _,queue=_production_requests();_,request,_=_pending_production_request(queue)
        _check_focus_selection(artist_focus,request,focus if not request else None)
        selected_artist_focus,hold=_available_owner_artist_focus(artist_focus,request,focus if not request else None,records,c,emit_notification=False)
        binding=request or focus or artist_focus
        out={'producerModel':c.get('model'),'activeRunIds':[r['id'] for r in records if r.get('status') in {'PRODUCING','REVIEWING'}],
             'selectionScope':{'source':'owner_request' if request else 'daily_editorial_focus' if focus else 'owner_artist_focus','id':binding['id'],'briefSha256':binding['briefSha256']} if binding else None,
             'artistFocus':artist_focus}
        if artist_focus and artist_focus.get('schemaVersion')==2:
            out.update(nextArtist=selected_artist_focus['artist'] if selected_artist_focus else None,
                       skippedArtists=selected_artist_focus.get('skippedArtists',[]) if selected_artist_focus else hold.get('artistHolds',[]),
                       nextSelectionSequenceIndex=selected_artist_focus['selectionSequenceIndex'] if selected_artist_focus else None)
        eligible_ready=[];ineligible_ready=[]
        for run in records:
            if run.get('status')!='READY':continue
            try:
                if artist_focus:_check_requested_artist({'artistFocus':artist_focus},Path(run['projectPath']))
                eligible_ready.append(run['id'])
            except Exception:ineligible_ready.append(run['id'])
        out.update(eligibleReadyCount=len(eligible_ready),ineligibleReadyRunIds=ineligible_ready)
        attempts=sum(date_local(datetime.fromisoformat(r['createdAt']),c)==date_local(NOW(),c) for r in records)
        out.update(attemptsToday=attempts,maximumAttemptsPerDay=c.get('maximumProductionAttemptsPerDay',12))
        health=_saved_cpu_health()
        capacity_hold=None if out['activeRunIds'] else _model_capacity_hold(records,c)
        if health:out['resourceHealth']=health
        if not c.get('enabled'):state='PAUSED'
        elif out['activeRunIds']:state='ACTIVE_WORKER'
        elif shutil.disk_usage(WORK).free<_production_disk_budget(c,_pending_repair_project(records))['minimumFreeBytes']:state='LOW_DISK'
        elif any(r.get('id')==OWNER_COMPLETION_RUN and r.get('status')=='BLOCKED' and r.get('ownerCompletionRequested')is True for r in records):state='OWNER_COMPLETION_PENDING'
        elif any(r.get('status')=='BLOCKED' and r.get('postReviewCorrectionRequested')is True for r in records):state='POST_REVIEW_CORRECTION_PENDING'
        elif any(r.get('status')=='BLOCKED' and r.get('postReviewCorrectionReviewRequested')is True for r in records):state='POST_REVIEW_CORRECTION_REVIEW_PENDING'
        elif hold:state=hold['status']
        elif _pending_repair_project(records) is not None:state='SAME_RUN_REPAIR_PENDING'
        elif any(r.get('status')=='BLOCKED' and r.get('reviewHandoffRequested')is True for r in records):state='REVIEW_HANDOFF_PENDING'
        elif any(r.get('status')=='BLOCKED' and r.get('produceResumeRequested')is True for r in records):state='PRODUCTION_CONTINUATION_PENDING'
        elif attempts>=out['maximumAttemptsPerDay']:state='DAILY_PRODUCTION_BOUND'
        elif sum(r.get('status')=='READY' for r in records)>=c.get('producerQueueTarget',2)+(1 if request else 0):state='QUEUE_SUFFICIENT'
        elif capacity_hold:state=capacity_hold['status']
        elif health and health['status']=='CPU_STARVED':state='CPU_STARVED'
        elif health and health['status']=='CPU_HEALTH_UNKNOWN':state='RESOURCE_HEALTH_HELD'
        else:state='READY_TO_SELECT'
        return dict(out,status=state,capabilityHold=hold,modelCapacityHold=capacity_hold)
    except Exception as error:
        return {'status':'READINESS_UNKNOWN','producerModel':c.get('model'),'reason':failure_text(error)}

def produce():
    c=assert_enabled()
    with lock('producer') as acquired:
        if not acquired:return {'status':'ALREADY_RUNNING'}
        recover_stale_production(c)
        rec=runs();ready=[x for x in rec if x['status'] in ['READY','PRODUCING','REVIEWING']]
        today=date_local(NOW(),c)
        try:budget=_production_disk_budget(c,_pending_repair_project(rec))
        except Exception as error:
            return {'status':'PRODUCTION_STORAGE_CONFIG_HELD','reason':failure_text(error)}
        if shutil.disk_usage(WORK).free<budget['minimumFreeBytes']:
            notify('storage-'+today,'attention','Reel production is held for low VPS disk space; existing approved posts remain intact. No new render was started.')
            return {'status':'LOW_DISK','minimumFreeBytes':budget['minimumFreeBytes'],'freeBytes':shutil.disk_usage(WORK).free}
        try:
            module('fls_whisper_ram_cache',ROOT/'scripts/whisper_ram_cache.py').ensure(_capacity_control())
        except Exception as error:
            return {'status':'MODEL_CACHE_WARMUP_HELD','reasonCode':type(error).__name__,'workerStarted':False,'publicationReserved':False}
        caption=ROOT/'state/grandfather-caption-word-20261021/request.json'
        if caption.exists() or caption.is_symlink():
            try:
                corrected=_caption_word_correction_module().consume_locked(_capacity_control(),c)
                if corrected is not None:return corrected
            except Exception as error:
                return {'status':'CAPTION_WORD_CORRECTION_HELD','reason':failure_text(error),'workerStarted':False,'publicationReserved':False}
        first_review=ROOT/'state/grandfather-first-review-reconciliation-20261021/request.json'
        if first_review.exists() or first_review.is_symlink():
            try:
                reviewed=_pre_export_first_review_module().consume_locked(_capacity_control(),c)
                if reviewed is not None:return reviewed
            except Exception as error:
                return {'status':'PRE_EXPORT_FIRST_REVIEW_HELD','reason':failure_text(error),'workerStarted':False,'publicationReserved':False}
        john=ROOT/'state/john-metadata-first-review-092251-20261020/request.json'
        if john.exists() or john.is_symlink():
            try:
                review=_john_metadata_review_module().consume_locked(_capacity_control(),c)
                if review is not None:return review
            except Exception as error:
                return {'status':'JOHN_METADATA_FIRST_REVIEW_HELD','reason':failure_text(error),'workerStarted':False,'publicationReserved':False}
        wardrobe=ROOT/'state/freddie-wardrobe-scope-corrections/20261019T195643Z.json'
        if wardrobe.exists() or wardrobe.is_symlink():
            correction=_freddie_wardrobe_module().consume_locked(_capacity_control(),c)
            if correction is not None:return correction
        p08=ROOT/'state/prince-caption-scope-corrections/20261019T161506Z.json'
        if p08.exists() or p08.is_symlink():
            correction=_p08_caption_module().consume_locked(_capacity_control(),c)
            if correction is not None:return correction
        technical=ROOT/'state/initial-technical-completions/20261019T161506Z.json'
        if technical.exists() or technical.is_symlink():
            completion=_initial_technical_module().consume_locked(_capacity_control(),c)
            if completion is not None:return completion
        freddie_capacity=ROOT/'state/freddie-repair-capacity-continuations/20261020T175351Z.json'
        if freddie_capacity.exists() or freddie_capacity.is_symlink():
            continuation=_freddie_repair_capacity_module().consume_locked(_capacity_control(),c)
            if continuation is not None:return continuation
        creative=ROOT/'state/creative-repair-continuations/20261019T161506Z.json'
        if creative.exists() or creative.is_symlink():
            continuation=_creative_repair_module().consume_locked(_capacity_control(),c)
            if continuation is not None:return continuation
        operator=next((r for r in rec if r.get('id')=='20261016T101934Z' and r['status']=='BLOCKED' and r.get('rainOperatorReviewRequested')is True),None)
        if operator:
            try:return _rain_operator_review_module().review_locked(_revolution_correction_control(),c)
            except Exception as e:return _rain_operator_review_module().hold(_revolution_correction_control(),e)
        rain=next((r for r in rec if r.get('id')=='20261016T101934Z' and r['status']=='BLOCKED' and r.get('rainCorrectionRequested')is True),None)
        if rain:
            try:return _rain_correction_module().correction_locked(_revolution_correction_control(),rain['id'],c)
            except Exception as e:return _rain_correction_module().hold(_revolution_correction_control(),rain['id'],e)
        manual_revolution=next((r for r in rec if r.get('id')=='20261011T085734Z' and r['status']=='BLOCKED' and r.get('revolutionManualReviewRequested')is True),None)
        if manual_revolution:
            try:return _revolution_manual_review_module().review_locked(_revolution_correction_control(),manual_revolution['id'],c)
            except Exception as e:return _revolution_manual_review_module().hold(_revolution_correction_control(),manual_revolution['id'],e)
        boundary=next((r for r in rec if r.get('id')=='20261011T085734Z' and r['status']=='BLOCKED' and r.get('revolutionBoundaryCompletionRequested')is True),None)
        if boundary:
            try:return _revolution_boundary_module().completion_locked(_revolution_correction_control(),boundary['id'],c)
            except Exception as e:return _revolution_boundary_module().hold(_revolution_correction_control(),boundary['id'],e)
        revolution=next((r for r in rec if r.get('id')=='20261011T085734Z' and r['status']=='BLOCKED' and r.get('revolutionCorrectionRequested')is True),None)
        if revolution:
            try:return _revolution_correction_module().correction_locked(_revolution_correction_control(),revolution['id'],c)
            except Exception as e:return _revolution_correction_module().hold(_revolution_correction_control(),revolution['id'],e)
        manual=next((r for r in rec if r['status']=='BLOCKED' and r.get('manualCompletionRequested')is True),None)
        if manual:
            try:return _manual_completion_review_locked(manual['id'],c)
            except Exception as e:return _hold_manual_completion_review(manual['id'],e)
        try:artist_focus,artist_brief=_owner_artist_focus()
        except Exception as e:return _artist_focus_hold(e)
        completion=next((r for r in rec if r.get('id')==OWNER_COMPLETION_RUN and r['status']=='BLOCKED' and r.get('ownerCompletionRequested')is True),None)
        if completion:
            try:return _owner_completion_locked(completion['id'],c)
            except Exception as e:return _hold_owner_completion_request(completion['id'],e)
        correction_review=next((r for r in rec if r['status']=='BLOCKED' and r.get('postReviewCorrectionReviewRequested')is True),None)
        if correction_review:
            try:return _post_review_correction_review_locked(correction_review['id'],c)
            except Exception as e:
                held=read(ROOT/'runs'/correction_review['id']/'run.json');held['postReviewCorrectionReviewHoldReason']=failure_text(e);put(held)
                return {'status':'POST_REVIEW_CORRECTION_REVIEW_HELD','runId':held['id'],'reason':held['postReviewCorrectionReviewHoldReason'],'producerWorkerStarted':False}
        correction=next((r for r in rec if r['status']=='BLOCKED' and r.get('postReviewCorrectionRequested')is True),None)
        if correction:
            if correction['id']=='20261008T044123Z':
                try:return _john_post_review_correction_locked(correction['id'],c)
                except Exception as e:return _hold_john_post_review_correction(correction['id'],e)
            try:return _post_review_correction_locked(correction['id'],c)
            except Exception as e:return _hold_post_review_correction(correction['id'],e)
        try:editorial_focus,focus_brief=_daily_editorial_focus()
        except Exception as e:return _hold_daily_editorial_focus(e)
        attempted=[x for x in rec if date_local(datetime.fromisoformat(x['createdAt']),c)==today]
        try:
            _,request_queue=_production_requests()
            if request_queue and any(r['status']=='PENDING' for r in request_queue['requests']) and len(attempted)>=c.get('maximumProductionAttemptsPerDay',12):return {'status':'DAILY_PRODUCTION_BOUND'}
            request_queue,production_request,approved_brief=_pending_production_request(request_queue)
        except Exception as e:return _hold_production_request(e)
        try:_check_focus_selection(artist_focus,production_request,editorial_focus if not production_request else None)
        except Exception as e:return _artist_focus_hold(e)
        # A fully validated explicit owner request may prepare one extra reel.
        # Ordinary production keeps the configured target; another pending
        # request cannot grow a full target-plus-one queue further.
        if len(ready)>=c['producerQueueTarget']:
            if production_request is None or len(ready)!=c['producerQueueTarget']:
                return {'status':'QUEUE_SUFFICIENT'}
        # An explicit new owner request takes priority without consuming or
        # clearing any saved continuation, handoff or repair checkpoint.
        capacity=next((r for r in rec if r['status']=='BLOCKED' and r.get('produceCapacityResumeRequested') is True),None) if production_request is None else None
        if capacity:
            try:return _capacity_module().continue_locked(_capacity_control(),capacity['id'],c)
            except Exception as e:
                held=read(ROOT/'runs'/capacity['id']/'run.json');held['capacityContinuationHoldReason']=failure_text(e);put(held)
                return {'status':'CAPACITY_CONTINUATION_HELD','runId':held['id'],'reason':held['capacityContinuationHoldReason'],'workerStarted':False}
        continued=next((r for r in rec if r['status']=='BLOCKED' and r.get('produceResumeRequested') is True),None) if production_request is None else None
        if continued:
            try:return _resume_production_locked(continued['id'],c)
            except Exception as e:return _hold_production_resume_request(continued['id'],e)
        # A saved completed handoff may be reviewed only after an explicit audit.
        # This path never launches a producer or allocates further repair time.
        handoff=next((r for r in rec if r['status']=='BLOCKED' and r.get('reviewHandoffRequested') is True),None) if production_request is None else None
        if handoff:
            try:return _review_handoff_locked(handoff['id'],c)
            except Exception as e:return _hold_review_handoff_request(handoff['id'],e)
        # Drain an explicit same-run repair before allocating another topic. An
        # ordinary BLOCKED run is never an instruction to retry automatically.
        requested=next((r for r in rec if r['status']=='BLOCKED' and r.get('repairRequested') is True),None) if production_request is None else None
        if requested:
            try:return _repair_existing_locked(requested['id'],c,require_requested=True)
            except Exception as e:return _hold_repair_request(requested['id'],e)
        resume=next((r for r in rec if r['status']=='BLOCKED' and r.get('repairResumeRequested') is True),None) if production_request is None else None
        if resume:
            try:return _resume_repair_locked(resume['id'],c)
            except Exception as e:return _hold_repair_request(resume['id'],e,resume=True)
        attempted=[x for x in rec if date_local(datetime.fromisoformat(x['createdAt']),c)==today]
        if len(attempted)>=c.get('maximumProductionAttemptsPerDay',12):return {'status':'DAILY_PRODUCTION_BOUND'}
        try:artist_focus,held=_available_owner_artist_focus(artist_focus,production_request,editorial_focus if not production_request else None,rec,c)
        except Exception as error:return _artist_focus_hold(error)
        if held:return held
        capacity_hold=_model_capacity_hold(rec,c)
        if capacity_hold:return capacity_hold
        resource_hold=_production_resource_preflight(today)
        if resource_hold:return resource_hold
        selected_at=NOW()
        if editorial_focus and not production_request:
            begins=datetime.fromisoformat(editorial_focus['startsAt'].replace('Z','+00:00'))
            expires=datetime.fromisoformat(editorial_focus['expiresAt'].replace('Z','+00:00'))
            if not begins<=selected_at<expires:
                editorial_focus,focus_brief=None,None
                try:artist_focus,held=_available_owner_artist_focus(artist_focus,production_request,None,rec,c)
                except Exception as error:return _artist_focus_hold(error)
                if held:return held
        rid=selected_at.strftime('%Y%m%dT%H%M%SZ');folder=ROOT/'runs'/rid
        if production_request:
            try:folder.mkdir()
            except Exception as e:return _hold_production_request(e,production_request['id'])
        else:folder.mkdir()
        run={'id':rid,'status':'PRODUCING','createdAt':selected_at.isoformat(),
             'productionAttempt':1,'productionWorkerGrantSeconds':c['maxProductionMinutes']*60,'producerModel':c['model']}
        _bind_new_release_policy(run,c)
        normal_helper=ROOT/'scripts/normal_route_policy.py'
        if normal_helper.is_file():
            normal_policy=module('fls_new_production_normal_policy',normal_helper).policy_for_new_run(selected_at.isoformat())
            if normal_policy:run['normalRoutePolicy']=normal_policy
        if production_request:
            try:run['productionRequest']=_reserve_production_request(request_queue,production_request,rid)
            except Exception as e:return _hold_production_request(e,production_request['id'])
        elif editorial_focus:run['editorialFocus']=editorial_focus
        if artist_focus:run['artistFocus']=artist_focus
        try:
            put(run)
            context={'runId':rid,'workspace':str(WORK),'projectPrefix':'remotion-auto-','maximumProjectMB':c['maxDiskMBPerProject'],'authorization':str(ROOT/'config/authorization.json'),'latestAnalytics':str(ROOT/'analytics/latest.json'),'otherQueuedReels':[{'title':x.get('title'),'projectPath':x.get('projectPath')} for x in rec[-20:]],'outputResult':str(folder/'producer-result.json')}
            if run.get('normalRoutePolicy'):context['normalRoutePolicy']=run['normalRoutePolicy']
            if run.get('releaseReviewPolicy'):context['releaseReviewPolicy']=run['releaseReviewPolicy']
            if run.get('independentReviewActivation'):
                context.update(releaseReviewMode='independent',independentReviewActivation=run['independentReviewActivation'])
            request_instruction=''
            if production_request:
                context.update(requestedArtist=production_request['artist'],approvedProductionBrief=approved_brief,productionRequest=run['productionRequest'])
                request_instruction='\n\nEXPLICIT OWNER PRODUCTION REQUEST: The exact requestedArtist in RUN CONTEXT is mandatory. Use the verified approvedProductionBrief as the editorial scope. Do not select an alternate artist or topic. If its exact footage or required evidence cannot support a complete premium reel within this worker allowance, return BLOCKED. Record the exact requested artist in research/autopilot-topic.json artistTerms. Keep every existing authorization, source, review, memory, duration and publication boundary.\n'
                supplement=Path(production_request['briefPath']).parent/'research/music-source-addendum.json'
                if supplement.exists() or supplement.is_symlink():
                    raw=_owned_request_bytes(supplement,ROOT/'requests',32768,'Sourcing supplement')
                    context['approvedSourcingSupplement']={'path':str(supplement),'sha256':hashlib.sha256(raw).hexdigest(),'status':'RESEARCH_LEAD_NOT_SOURCE_MAP_OR_QA'}
                    request_instruction+=' Read the hash-bound approvedSourcingSupplement as research data for an already acquired music asset. Verify and source-track the actual bytes; it is neither a locked source map nor an audio, novelty or release PASS.\n'
            elif editorial_focus:
                context.update(requestedArtist=editorial_focus['artist'],approvedProductionBrief=focus_brief,editorialFocus=editorial_focus)
                request_instruction='\n\nOWNER DAILY EDITORIAL FOCUS: This ordinary run was selected within the exact dated focus window in RUN CONTEXT. The requestedArtist and hash-bound approvedProductionBrief are mandatory for this same run; choose a fresh, source-supported story within that artist, never an alternate artist. Record the exact artist in research/autopilot-topic.json artistTerms. The focus does not authorize another attempt, expanded queue, gate exception, publication override or date carryover. If exact footage or required evidence is unavailable, return BLOCKED. Keep all source, caption, review, resource and publishing boundaries.\n'
            if artist_focus:
                context.update(artistFocus=artist_focus,approvedArtistFocusBrief=artist_brief)
                if not production_request and not editorial_focus:context.update(requestedArtist=artist_focus['artist'],approvedProductionBrief=artist_brief)
                if artist_focus.get('schemaVersion')==2:
                    request_instruction+='\nPERSISTENT OWNER ARTIST MIX: This run is reserved for ONLY the canonical artistFocus.artist in RUN CONTEXT. The other artist entries describe future rotation, not additional subjects required in this reel. Fulfill the selected artist and verified approvedArtistFocusBrief; record the selected canonical artist in research/autopilot-topic.json artistTerms. A matching explicit request may use a listed alias. Do not substitute another allowed artist, start a second topic, or rotate this already bound run. Keep every existing budget, queue cap, source, review and publishing gate; return BLOCKED if exact evidence cannot support the selected scope.\n'
                else:
                    request_instruction+='\nPERSISTENT OWNER ARTIST FOCUS: The exact artist and verified approvedArtistFocusBrief in RUN CONTEXT are mandatory until the owner changes the focus. Every story, script and footage selection must fulfill them; analytics suggestions cannot substitute another artist. A matching explicit request or daily brief may add specificity but cannot override this constraint. Record the exact artist in research/autopilot-topic.json artistTerms. Keep all budgets, queue caps, source, review and publishing gates; return BLOCKED when the available exact evidence cannot support this scope.\n'
            initial_contract=module('fls_initial_producer_output_v1',Path(__file__).with_name('initial_producer_output_v1.py'))
            if run.get('normalRoutePolicy'):
                request_instruction+='\nOWNER NETWORK UPDATE FOR THIS NEW RUN: The owner explicitly requested normal VPS internet for ongoing production and Facebook/YouTube/Stories. The hash-bound normalRoutePolicy in RUN CONTEXT supersedes the old US-proxy routing requirement for this run only. Read reel-autopilot/scripts/normal_route_policy.py and its referenced protected activation. Use the normal connection for read-only inventories, source retrieval and stock narration; do not route these through the failed paid proxy or retry its HTTP402. Clear proxy environment variables only in your owned child processes, never globally. The policy helper provides its --production launcher for owned project Python sourcing/narration scripts. No production worker may call a publisher, upload API, modify schedules or post; the existing coordinator owns publication. Keep every source, novelty, independent-review, caption, audio, render, time, resource, daily and duplicate boundary. Never label the normal Indian exit as US. Preserve all older runs and their bound routing contracts.\n'
            output_binding=initial_contract.prepare(types.SimpleNamespace(**globals()),run,context)
            run[initial_contract.FIELD]=output_binding;context[initial_contract.FIELD]=output_binding;put(run)
            prompt=(ROOT/'production/worker-prompt.md').read_text()+request_instruction+initial_contract.prompt_append(output_binding)+'\n\nRUN CONTEXT:\n'+json.dumps(context,indent=2)
            (folder/'producer-prompt.md').write_text(prompt)
            result=worker(prompt,folder/'producer-result.json',folder/'producer.log',c['model'],c['reasoningEffort'],c['maxProductionMinutes'],Path(output_binding['schemaPath']))
            initial_contract.validate(types.SimpleNamespace(**globals()),run,context,output_binding,result)
            _adopt_producer_phase(run)
            if result.get('status')=='BLOCKED':
                run['producerBlockedReasons']=result.get('blockedReasons',[])
                if any(isinstance(reason,str) and reason.startswith('AUDIO_PERCEPTION_UNAVAILABLE:') for reason in run['producerBlockedReasons']):
                    evidence=_producer_capability_evidence(run)
                    if evidence:run['producerCapabilityHold']=evidence
            assert result['status']=='READY_FOR_REVIEW',result.get('reason','Producer did not finish a publishable reel')
            project=Path(result['projectPath']).resolve()
            assert project.parent==WORK and project.name.startswith('remotion-auto-'),'Unexpected production destination'
            _check_requested_artist(run,project)
            d=read(project/'delivery.json');run.update(projectPath=str(project),title=d['title'],videoSha256=d['sha256'],status='REVIEWING');put(run)
            try:
                review_project(run,c)
            except Exception as review_error:
                run.update(status='REVIEWING',repairAttempts=1,repairReason=str(review_error)[:1800]);put(run)
                repair_context={'runId':rid,'projectPath':str(project),'issues':str(review_error),'gate':str(project/'qa/autopilot-gate.json'),'independentReview':str(project/'qa/production-review.json')}
                if run.get('independentReviewActivation'):repair_context.update(releaseReviewMode='independent',independentReviewActivation=run['independentReviewActivation'])
                repair=(ROOT/'production/worker-prompt.md').read_text()+'\n\nREPAIR THE SAME RUN, DO NOT POST OR START ANOTHER TOPIC.\n'+json.dumps(repair_context,indent=2)
                result=worker(repair,folder/'repair-result.json',folder/'repair.log',c['model'],c['reasoningEffort'],35,ROOT/'production/worker-output.schema.json')
                _adopt_producer_phase(run)
                assert result['status']=='READY_FOR_REVIEW' and Path(result['projectPath']).resolve()==project,'Repair did not finish the same reel'
                _check_requested_artist(run,project)
                d=read(project/'delivery.json');run.update(videoSha256=d['sha256'],title=d['title']);put(run)
                review_project(run,c)
            run.update(status='READY',readyAt=NOW().isoformat());put(run)
            _finish_production_request(run)
            return run
        except Exception as e:
            _adopt_producer_phase(run)
            run.update(status='BLOCKED',failure=failure_text(e,1000));put(run)
            _finish_production_request(run)
            notify('production-'+rid,'attention','A reel was held before posting: '+run['failure'],reports=[str(folder/'run.json')])
            return run
def _hold_repair_request(rid,error,resume=False):
    """Keep unreserved requests pending, without restoring a stale run state."""
    path=ROOT/'runs'/rid/'run.json';current=read(path);reason=str(error)[:1500]
    if current.get('id')==rid and current['status']=='BLOCKED':
        current['repairResumeHoldReason' if resume else 'repairRequestHoldReason']=reason;put(current)
    label='repair continuation' if resume else 'reel repair'
    notify(('repair-resume-request-' if resume else 'repair-request-')+rid,'attention','Requested '+label+' is held before launch: '+reason,reports=[str(path)])
    return current


def _unpublished_repair_run(rid):
    """Shared fail-closed identity/publication checks; no mutation or launch."""
    assert re.fullmatch(r'\d{8}T\d{6}Z',rid),'Invalid run ID'
    folder=ROOT/'runs'/rid;run=read(folder/'run.json')
    assert run.get('id')==rid,'Repair run identity mismatch'
    assert run['status']=='BLOCKED','Only a blocked unpublished run can be repaired'
    assert not run.get('publishStartedAt') and not run.get('receipt'),'Publication already started; reconcile it instead of repairing'
    original_project=Path(run['projectPath']);project=original_project.resolve()
    assert original_project.is_absolute() and original_project==project and project.parent==WORK and project.name.startswith('remotion-auto-') and project.is_dir(),'Unexpected repair destination'
    current_focus,_=_owner_artist_focus()
    if current_focus:_check_requested_artist({'artistFocus':current_focus},project)
    assert project.name.endswith('-'+rid),'Repair project does not belong to this exact run'
    assert not any(x.get('id')==rid or x.get('projectPath')==str(project) for x in publications()),'Publication ledger reserves this reel; reconcile it instead of repairing'
    publish_dir=project/'publish'
    assert publish_dir.resolve()==publish_dir,'Unsafe publication evidence directory'
    assert not any(publish_dir.glob('*-upload-attempt.json')) and not any(publish_dir.glob('*-upload-receipt.json')) and not (publish_dir/'final-receipt.json').exists(),'Publication evidence exists; reconcile it instead of repairing'
    delivery_path=project/'delivery.json'
    if delivery_path.exists():
        delivery=read(delivery_path)
        assert delivery.get('published') is not True and not str(delivery.get('status','')).startswith('PUBLISHED'),'Delivery is already published; do not repair it'
    return run,project,folder


BLOCKED_PROJECT_ADOPTION_RUN='20261007T111501Z'
BLOCKED_PROJECT_ADOPTION_INSTRUCTION='fix space issue properly make space continue automation try to post more im sleeping complete'

def _blocked_project_evidence(project):
    """Bind incomplete producer artifacts without describing them as PASS."""
    project=Path(project);evidence={}
    assert project.is_absolute() and project==project.resolve() and project.parent==WORK and project.is_dir(),'Unsafe blocked project'
    def add(value,outside=False,claimed=None):
        assert isinstance(value,str) and value,'Missing blocked project artifact path'
        p=Path(value);p=p if p.is_absolute() else project/p
        assert p==p.resolve() and p.is_relative_to(WORK if outside else project) and p.is_file(),'Unsafe or missing blocked project artifact: '+value
        st=p.stat();assert stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and not st.st_mode&0o022,'Unprotected blocked project artifact: '+value
        digest=sha(p)
        if claimed is not None:assert digest==claimed,'Blocked project artifact hash differs: '+value
        evidence[str(p)]=digest;return p
    delivery=read(add('delivery.json'))
    assert delivery.get('status')=='BLOCKED' and delivery.get('published')is False and delivery.get('producerQAComplete')is False,'Producer QA must remain explicitly incomplete'
    assert delivery.get('projectPath')==str(project) and not any(delivery.get(k) for k in ('receipt','facebookUrl','youtubeUrl','publishStartedAt')),'Blocked delivery scope or publication differs'
    video=add(delivery['video'],claimed=delivery['sha256'])
    assert video==project/'output/reel.mp4' and re.fullmatch(r'[a-f0-9]{64}',delivery['sha256']) and video.stat().st_size==delivery['bytes']>0,'Blocked export identity or size differs'
    add(delivery['cover'],claimed=delivery['coverSha256'])
    qa=delivery['qa'];assert isinstance(qa,dict) and {'technical','browser','source','audio','captionFit','style','visual'}<=qa.keys(),'Incomplete producer evidence is missing'
    for value in qa.values():add(value)
    for value in REVIEW_ROLES.values():add(value)
    add(delivery['draftMetadata']);sources=read(add(delivery['sources']))
    for source in sources['sources']:add(source['file'],True,source['sha256'])
    for value in ('research/source-map.json','research/final-edit-plan.json','research/autopilot-topic.json',
                  'src/timeline.json','src/caption-pages.json','qa/production-provenance.json'):add(value)
    for relative in ('research','qa','src','output','public','source','scripts'):
        for p in sorted((project/relative).rglob('*')):
            assert not p.is_symlink(),'Blocked project artifacts cannot be symlinks'
            if p.is_file():add(str(p))
    for name in ('package.json','package-lock.json','tsconfig.json'):
        if (project/name).exists():add(name)
    for name,key in (('qa/production-review.json','PASS'),('qa/autopilot-gate.json','READY_TO_PUBLISH')):
        if (project/name).exists():assert read(project/name).get('status')!=key,'A reviewed or release-ready artifact requires another recovery path'
    return evidence

def _blocked_project_process_snapshot(project,run,proc_root=Path('/proc')):
    proof=_publication_process_snapshot(project,run['id'],proc_root);assert not proof.get('activeProjectProcesses'),'Exact project publication helper remains active'
    old_pid=run.get('producerPhase',{}).get('serviceMainPID');active=[]
    capable={'node','nodejs','codex','bash','sh','dash','ffmpeg','ffprobe','chrome','chromium','chromium-browser','yt-dlp','npm','npx','uv'}
    for process in Path(proc_root).iterdir():
        if not process.name.isdecimal() or int(process.name)==os.getpid():continue
        try:
            if process.stat().st_uid!=os.getuid():continue
            argv=[a.decode('utf-8','surrogateescape') for a in (process/'cmdline').read_bytes().split(b'\0') if a]
            if not argv:continue
            if int(process.name)==old_pid or any(a==str(project) or a.startswith(str(project)+'/') for a in argv):
                active.append(int(process.name));continue
            executable=Path(argv[0]).name
            # Unrelated protected daemons (notably systemd --user) cannot be a
            # Codex/render/QA worker. Their cwd is sometimes ptrace-protected.
            # Every project-capable process still requires an inspectable cwd.
            if executable not in capable and not executable.startswith('python') and not any('remotion' in a for a in argv):continue
            # Kernel cwd targets are already canonical in the process's mount
            # namespace. A sibling container's /home/node need not exist in
            # this host namespace; read the target without host resolution.
            target=os.readlink(process/'cwd');cwd=Path(target.removesuffix(' (deleted)'))
            assert cwd.is_absolute(),'Project process cwd is not absolute'
            if cwd==project or cwd.is_relative_to(project):active.append(int(process.name))
        except FileNotFoundError:
            if process.exists():raise AssertionError('Cannot prove an existing project process is stopped')
        except OSError as error:raise AssertionError('Cannot inspect project process ownership') from error
    assert not active,'Blocked project worker remains active'
    return dict(proof,stoppedProducerAndProjectProcesses=True)

def adopt_blocked_project(run_id,request_path):
    """One exact owner-requested binding; existing producer owns the repair."""
    c=assert_enabled();assert run_id==BLOCKED_PROJECT_ADOPTION_RUN,'Unsupported blocked project adoption run'
    expected=ROOT/'state/blocked-project-adoptions'/f'{run_id}.json'
    assert request_path and Path(request_path)==expected,'A registered blocked project adoption request is required'
    with lock('producer') as acquired:
        assert acquired,'An existing producer owns the workflow'
        with lock('publisher') as publishing:
            assert publishing,'An existing publisher owns the workflow'
            with lock('archive') as archiving:
                assert archiving,'Existing archive maintenance owns the workflow'
                raw=_owned_request_bytes(expected,expected.parent,1024*1024,'Blocked project adoption request')
                st=expected.stat();assert stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1,'Adoption request must be private and singly linked'
                request=json.loads(raw)
                assert isinstance(request,dict) and type(request.get('schemaVersion'))is int and request['schemaVersion']==1 and request.get('kind')=='owner_blocked_project_adoption','Unsupported blocked project adoption request'
                assert request.get('authorized')is True and request.get('runId')==run_id and request.get('exactUserInstruction')==BLOCKED_PROJECT_ADOPTION_INSTRUCTION,'Exact owner adoption authorization differs'
                assert type(request.get('maximumAdoptions'))is int and request['maximumAdoptions']==1 and request.get('requestSameRunRepair')is True and request.get('allowPublication')is False and request.get('qualityExceptionUsed')is False,'Adoption cannot grant another attempt or publication'
                requested=datetime.fromisoformat(request['requestedAt'].replace('Z','+00:00'));expires=datetime.fromisoformat(request['expiresAt'].replace('Z','+00:00'))
                assert requested.tzinfo is not None and expires.tzinfo is not None and requested<=NOW()<expires<=requested+timedelta(hours=12),'Adoption owner request is stale or invalid'
                folder=ROOT/'runs'/run_id;run_path=folder/'run.json';result_path=folder/'producer-result.json'
                run_raw=_owned_request_bytes(run_path,folder,256*1024,'Blocked producer run');run=json.loads(run_raw)
                assert hashlib.sha256(run_raw).hexdigest()==request.get('runSha256'),'Blocked producer run changed'
                assert run.get('id')==run_id and run.get('status')=='BLOCKED' and not run.get('projectPath') and run.get('productionAttempt')==1 and type(run.get('repairAttempts',0))is int and run.get('repairAttempts',0)==0,'Blocked run is not the unbound first producer attempt'
                forbidden=('adoptedBlockedProject','publishStartedAt','receipt','slot','repairRequested','repairStartedAt','repairReason',
                           'produceResumeRequested','produceResumeReservation','produceResumeCheckpoint','reviewHandoffRequested','reviewHandoffReservation','repairResumeRequested','repairResumeReservations','producerServiceExit')
                assert not any(run.get(k) for k in forbidden) and run.get('producerPhaseActive')is False,'Run already has recovery, publication or an active worker'
                phase=run.get('producerPhase',{});assert phase.get('phase')=='production_worker' and phase.get('runId')==run_id,'Original producer phase differs'
                assert not any(r.get('status')in {'PRODUCING','REVIEWING'} for r in runs()),'Another worker remains active'
                result_raw=_owned_request_bytes(result_path,folder,32*1024,'Blocked producer result');result=json.loads(result_raw)
                assert hashlib.sha256(result_raw).hexdigest()==request.get('producerResultSha256') and result.get('status')=='BLOCKED','Producer result changed or was not a normal BLOCKED handoff'
                assert isinstance(result.get('reason'),str) and result['reason']==run.get('failure') and result.get('blockedReasons')==run.get('producerBlockedReasons'),'Normal returned producer result differs from the coordinator outcome'
                updated=datetime.fromisoformat(run['updatedAt']);assert result_path.stat().st_mtime<=updated.timestamp()+1,'Producer result was not incorporated by its stopped coordinator'
                project=Path(result.get('projectPath',''));assert project.is_absolute() and project==project.resolve() and project.parent==WORK and project.name=='remotion-auto-beatles-ringo-elvis-shake-'+run_id and project.is_dir() and request.get('projectPath')==str(project),'Blocked result project identity differs'
                assert not any(r.get('projectPath')==str(project) for r in runs()),'Another run already binds this project'
                assert not any(r.get('id')==run_id or r.get('projectPath')==str(project) for r in publications()),'Publication ledger already reserves the reel'
                assert not any((project/'publish').glob('*')) and not any((folder/'facebook-stories').glob('*')),'Publication or Story preparation requires reconciliation'
                assert not (ROOT/'storage/archives'/project.name).exists() and not (ROOT/'storage/archives'/project.name).is_symlink() and not any(folder.glob('*archive*')),'Existing archive attempt requires reconciliation'
                assert not any(folder.glob('*repair*')) and not any(folder.glob('*resume*')) and not any(folder.glob('*handoff*')),'A previous repair or handoff exists'
                focus,_=_owner_artist_focus();assert focus and run.get('artistFocus')==focus and focus.get('artist')=='The Beatles','Current and original artist focus differ'
                assert request.get('artistFocusSha256')==focus['focusSha256'] and request.get('authorizationSha256')==sha(ROOT/'config/authorization.json'),'Owner scope changed'
                _check_requested_artist({'artistFocus':focus},project)
                evidence=_blocked_project_evidence(project);delivery=read(project/'delivery.json')
                assert request.get('evidenceSha256')==evidence and request.get('deliverySha256')==evidence[str(project/'delivery.json')],'Blocked project evidence changed'
                assert result.get('videoPath')==delivery['video']==str(project/'output/reel.mp4') and result.get('videoSha256')==delivery['sha256']==request.get('videoSha256') and result.get('title')==delivery['title'] and result.get('durationSeconds')==delivery['durationSeconds'],'Retained export handoff differs'
                disk=_require_production_disk(c,project);processes=_blocked_project_process_snapshot(project,run)
                audit=folder/'blocked-project-adoption-audit.json';assert not audit.exists() and not audit.is_symlink(),'Blocked project adoption was already consumed or partly audited'
                assert run_path.read_bytes()==run_raw and result_path.read_bytes()==result_raw and expected.read_bytes()==raw and _blocked_project_evidence(project)==evidence,'Adoption inputs changed before reservation'
                _require_production_disk(c,project);_blocked_project_process_snapshot(project,run)
                at=NOW().isoformat();proof={'schemaVersion':1,'status':'BLOCKED_PROJECT_BOUND_FOR_ONE_REPAIR','runId':run_id,'projectPath':str(project),'at':at,
                      'requestPath':str(expected),'requestSha256':hashlib.sha256(raw).hexdigest(),'exactUserInstruction':request['exactUserInstruction'],
                      'originalRun':run,'originalRunSha256':hashlib.sha256(run_raw).hexdigest(),'producerResultSha256':hashlib.sha256(result_raw).hexdigest(),
                      'evidenceSha256':evidence,'disk':disk,'stoppedProcessEvidence':processes,'producerQAComplete':False,'independentReviewStarted':False,
                      'qualityExceptionUsed':False,'newProductionAttempts':0,'newRepairAttempts':0,'networkActions':0,'apiMutations':0,'publicationAuthorizedByAdoption':False}
                encoded=(json.dumps(proof,indent=2,ensure_ascii=False)+'\n').encode()
                with os.fdopen(os.open(audit,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb')as f:f.write(encoded);f.flush();os.fsync(f.fileno())
                marker={'auditPath':str(audit),'auditSha256':hashlib.sha256(encoded).hexdigest(),'requestSha256':hashlib.sha256(raw).hexdigest(),'adoptedAt':at,'maximumAdoptions':1}
                run.update(projectPath=str(project),title=result['title'],videoSha256=result['videoSha256'],adoptedBlockedProject=marker,repairRequested=True)
                put(run);return {'status':'BLOCKED_PROJECT_BOUND_FOR_ONE_REPAIR','runId':run_id,'projectPath':str(project),'audit':str(audit),'repairRequested':True,'workerStarted':False,'publicationAuthorized':False}


PARTIAL_REPAIR_PROJECTS={
    '20261008T044123Z':'remotion-auto-beatles-john-lap-steel-20261008T044123Z',
    '20261008T064505Z':'remotion-auto-beatles-ringo-paul-piano-duet-20261008T064505Z'}
PARTIAL_REPAIR_INSTRUCTION='check if posting is happening or not fix errors i need fast deployment'
PARTIAL_REPAIR_SECONDS=35*60

def _partial_project_evidence(project):
    """Hash retained pre-export work, without treating missing final QA as PASS."""
    project=Path(project);evidence={};inodes=set()
    assert project.is_absolute() and project==project.resolve() and project.parent==WORK and project.is_dir(),'Unsafe partial project'
    legacy_music=WORK/'remotion-elvis-beatles-get-back-20260919/public/source/beatles-get-back-instrumental.m4a'
    legacy_ledger=legacy_music.parents[2]/'research/sources.json'
    legacy_music_sha='798bfa98333c9eafce4ddbe8b129cb1b79369a31c70f4eedf8a7f8aa8df94105'
    def add(value,outside=False,claimed=None,recorded_shared=False,legacy_evidence=False):
        assert isinstance(value,str) and value,'Missing partial artifact'
        p=Path(value);p=p if p.is_absolute() else project/p
        assert p==p.resolve() and p.is_relative_to(WORK if outside else project) and p.is_file(),'Unsafe partial artifact: '+value
        st=p.lstat()
        # This recorded legacy music bed already has two historical aliases and
        # group-write mode. Read-only reuse never changes its permissions or
        # bytes. Only this exact source/ledger may retain that metadata; their
        # complete hashes are frozen and rechecked through producer handoff.
        shared_source=(recorded_shared and project.name==PARTIAL_REPAIR_PROJECTS['20261008T064505Z'] and p==legacy_music and claimed==legacy_music_sha and st.st_nlink==2)
        shared_ledger=(legacy_evidence and project.name==PARTIAL_REPAIR_PROJECTS['20261008T064505Z'] and p==legacy_ledger and st.st_nlink==1)
        historical_mode=(shared_source or shared_ledger) and stat.S_IMODE(st.st_mode)==0o664 and st.st_gid==os.getegid()
        assert stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and ((not st.st_mode&0o022 and st.st_nlink==1) or historical_mode),'Partial artifact must be owned, protected and singly linked: '+value
        identity=(st.st_dev,st.st_ino)
        if str(p) not in evidence:assert identity not in inodes,'Aliased partial artifacts'
        inodes.add(identity);digest=sha(p)
        if claimed is not None:assert digest==claimed,'Partial artifact hash differs: '+value
        evidence[str(p)]=digest;return p
    delivery=read(add('delivery.json'))
    assert delivery.get('status')=='BLOCKED' and delivery.get('published')is False and delivery.get('producerQAComplete')is not True,'Partial delivery must remain incomplete'
    assert all(not delivery.get(k) for k in ('video','cover','sha256','bytes','durationSeconds','receipt','publishStartedAt','facebookUrl','youtubeUrl')),'Partial project has completed or public delivery evidence'
    for name in ('output/reel.mp4','output/cover.jpg','qa/production-review.json','qa/autopilot-gate.json','qa/export-verification.json','qa/visual-review.json'):
        assert not (project/name).exists() and not (project/name).is_symlink(),'Completed export or release evidence requires another recovery path'
    for name in ('research/sources.json','research/final-edit-plan.json','research/autopilot-topic.json','qa/production-provenance.json',
                 'src/index.ts','src/Root.tsx','src/Video.tsx','src/Captions.tsx','src/timeline.json','src/captions.json','src/caption-pages.json',
                 'public/audio/final-mix.m4a','scripts/render.py','package.json','package-lock.json','tsconfig.json'):
        add(name)
    sources=read(project/'research/sources.json')['sources'];assert isinstance(sources,list) and sources,'Missing partial sources'
    source_by_key={}
    for source in sources:
        key=source['key'];assert isinstance(key,str) and key and key not in source_by_key,'Duplicate partial source key'
        source_by_key[key]=source
        source_path=add(source['file'],True,source['sha256'],recorded_shared=source.get('sharedSourceReadOnly')is True and key=='music')
        if source_path==legacy_music:
            ledger=read(add(str(legacy_ledger),True,legacy_evidence=True))
            original=ledger['sources']['beatlesMusic']
            assert original['file']=='public/source/beatles-get-back-instrumental.m4a' and original['url']==source['url'],'Recorded legacy music identity differs'
    provenance=read(project/'qa/production-provenance.json');assert provenance.get('schemaVersion')==1,'Unsupported partial provenance'
    sealed=provenance['lockedMap'];source_map=read(add(sealed['file'],claimed=sealed['sha256']))
    locked=datetime.fromisoformat(sealed['lockedAt'].replace('Z','+00:00'));assert locked.tzinfo is not None and locked<=NOW(),'Invalid source-map lock time'
    narration=provenance['narrationArtifacts'];assert isinstance(narration,list) and narration,'Missing recorded partial narration'
    for artifact in narration:
        add(artifact['file'],claimed=artifact['sha256'])
        created=datetime.fromisoformat(artifact['createdAt'].replace('Z','+00:00'));recorded=datetime.fromisoformat(artifact['recordedAt'].replace('Z','+00:00'))
        assert created.tzinfo is not None and recorded.tzinfo is not None and locked<=created<=recorded<=NOW(),'Narration does not follow its sealed map'
    plan=read(project/'research/final-edit-plan.json');shots=plan['shots']
    assert plan.get('fps')==30 and type(plan.get('durationFrames'))is int and plan['durationFrames']>0 and math.isclose(plan['durationSeconds'],plan['durationFrames']/30),'Invalid retained timeline duration'
    assert shots==read(project/'src/timeline.json') and shots,'Partial timeline differs from plan'
    cursor=0;shot_ids=set()
    for shot in shots:
        assert shot['id'] not in shot_ids and shot['startFrame']==cursor and type(shot['endFrame'])is int and shot['endFrame']>cursor,'Partial shot clocks or IDs differ'
        shot_ids.add(shot['id']);cursor=shot['endFrame'];source=source_by_key[shot['sourceKey']]
        assert (project/shot['sourceFile']).resolve()==(project/source['file']).resolve() and shot['sourceUrl']==source['url'],'Partial shot source identity differs'
        add('public/'+shot['src'])
    assert cursor==plan['durationFrames'],'Partial shot coverage is incomplete'
    clauses=source_map['clauses'];assert isinstance(clauses,list) and clauses,'Missing sealed narration clauses'
    for clause in clauses:
        source=source_by_key[clause['sourceKey']]
        assert clause.get('text') and clause.get('support') and clause.get('shotIds') and set(clause['shotIds'])<=shot_ids,'Unmapped partial narration clause'
        assert not clause.get('uncertainties') and clause.get('sourceUrl')==source['url'],'Unresolved partial claim or wrong source URL'
        if clause.get('sourceSha256'):assert clause['sourceSha256']==source['sha256'],'Sealed clause source hash differs'
        if clause.get('sourceFile'):assert (project/clause['sourceFile']).resolve()==(project/source['file']).resolve(),'Sealed clause source path differs'
    for p in sorted(project.rglob('*')):
        relative=p.relative_to(project)
        if relative.parts[0]=='node_modules':continue # Pinned dependencies are bound through the benchmark runtime map.
        assert not p.is_symlink(),'Partial project artifacts cannot be symlinks'
        if p.is_file():add(str(p))
    return evidence

def _partial_immutable_inputs(project,evidence):
    project=Path(project)
    return {p:h for p,h in evidence.items() if not Path(p).is_relative_to(project) or
            Path(p).relative_to(project).parts[0] in {'research','src','public'} or
            Path(p).relative_to(project).as_posix() in {'scripts/render.py','package.json','package-lock.json','tsconfig.json','remotion.config.ts'}}

def _partial_history(folder):
    return {str(folder/name):hashlib.sha256(_owned_request_bytes(folder/name,folder,32*1024*1024,'Partial producer history')).hexdigest()
            for name in ('producer-result.json','producer.log','producer-prompt.md')}

def _john_historical_timeline(project,rid,proof,proof_digest,ref):
    """Read the preserved original timeline for an explicitly audited correction.

    The original benchmark map remains historical and unchanged. This returns
    no substitute hash for the live file: both old and current bytes are read
    separately, and all other runtime entries still use their actual live files.
    """
    project=Path(project);folder=ROOT/'runs'/rid;timeline=project/'src/timeline.json'
    assert rid=='20261008T044123Z' and project==WORK/PARTIAL_REPAIR_PROJECTS[rid] and proof.get('measurementMode')=='full_timeline','Historical timeline supports only the exact John full candidate'
    assert isinstance(ref,dict) and set(ref)=={'preservedOriginal','plannedCurrent'},'Exact historical/planned timeline references required'
    run=read(folder/'run.json');reservation=run.get('postReviewCorrectionReservation',{});marker=run.get('postReviewCorrectionRequest',{})
    assert run.get('id')==rid and run.get('projectPath')==str(project) and run.get('status')=='REVIEWING' and all(type(run.get(k))is int and run[k]==1 for k in ('productionAttempt','repairAttempts')),'Historical timeline requires the same active John correction attempt'
    phase_name=run.get('producerPhase',{}).get('phase');grant={'john_post_review_correction_worker':1156,'john_post_review_correction_review':1200}.get(phase_name)
    assert grant is not None,'Historical timeline requires the exact canonical John correction phase'
    _post_review_run_matches(run,folder,phase_name,grant)
    assert type(reservation.get('workerSeconds'))is int and reservation['workerSeconds']==1156 and type(reservation.get('originalGrantSeconds'))is int and reservation['originalGrantSeconds']==2100 and type(reservation.get('elapsedRepairWorkerSeconds'))in (int,float) and math.isclose(reservation['elapsedRepairWorkerSeconds'],943.096019,rel_tol=0,abs_tol=.000001) and reservation.get('normalReturn')is True and reservation.get('interruptionClaimed')is False and reservation.get('qualityExceptionUsed')is False and reservation.get('publicationAuthorized')is False and not reservation.get('finishedAt'),'Historical timeline correction reservation differs'
    returned=datetime.fromisoformat(reservation['workerReturnedAt']);assert returned.tzinfo and returned<=NOW() and run.get('remainingPostReviewCorrectionSeconds')==0 and all(type(reservation.get(k))is int and reservation[k]==1 for k in ('productionAttempt','repairAttempts')),'Historical timeline original remainder or normally returned reservation differs'
    assert not any(run.get(k)for k in ('slot','publishStartedAt','receipt','producerServiceExit')),'Historical timeline has publication/interruption scope'
    owner_path=ROOT/'state/john-post-review-correction-requests'/f'{rid}.json';audit_path=folder/'john-post-review-correction-request-audit.json'
    assert marker.get('requestPath')==str(owner_path) and marker.get('auditPath')==str(audit_path),'Historical timeline correction authority paths differ'
    loaded=[]
    for p,key,maximum in ((owner_path,'requestSha256',1024*1024),(audit_path,'auditSha256',8*1024*1024)):
        raw=_owned_request_bytes(p,p.parent,maximum,'Historical timeline correction authority');st=p.stat()
        assert stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1 and hashlib.sha256(raw).hexdigest()==marker.get(key)==reservation.get(key),'Historical timeline correction authority changed'
        loaded.append(json.loads(raw))
    owner,audit=loaded
    assert owner.get('kind')=='owner_john_post_review_correction' and owner.get('runId')==rid and owner.get('projectPath')==str(project) and owner.get('authorized')is True and owner.get('allowPublication')is False and owner.get('qualityExceptionUsed')is False and audit.get('kind')=='john_post_review_correction_request_audit' and audit.get('runId')==rid and audit.get('requestSha256')==marker['requestSha256'],'Historical timeline correction authority scope differs'
    requested=datetime.fromisoformat(owner['requestedAt']);expiry=datetime.fromisoformat(owner['expiresAt']);assert requested.tzinfo and expiry.tzinfo and requested<=NOW()<expiry<=requested+timedelta(hours=12),'Historical timeline owner authority expired'
    assert owner['authorizationSha256']==sha(ROOT/'config/authorization.json') and owner['settingsSha256']==sha(ROOT/'config/settings.json'),'Historical timeline standing authority changed'
    original=read(folder/'partial-repair-request-audit.json')
    assert original['throughput']==proof and original['throughputProofSha256']==proof_digest and sha(folder/'partial-repair-request-audit.json')==owner['partialRepairAuditSha256'] and original['immutableInputsSha256']==audit['immutableInputsSha256']==owner['unchangedImmutableInputsSha256'] and len(original['immutableInputsSha256'])==89,'Historical timeline original proof or89-input map changed'
    expected=folder/'john-post-review-correction-preserved/project/src/timeline.json';old=ref['preservedOriginal'];planned=ref['plannedCurrent'];target=str(timeline)
    assert isinstance(old,dict) and set(old)=={'path','sha256'} and old['path']==str(expected) and old['sha256']==proof['runtimeSha256'][target]==original['immutableInputsSha256'][target] and reservation['preservedFailureSha256'].get(str(expected))==old['sha256'],'Historical timeline preserved identity differs'
    preserved_raw=_owned_request_bytes(expected,folder/'john-post-review-correction-preserved',1024*1024,'Preserved original John timeline');st=expected.stat()
    assert stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1 and hashlib.sha256(preserved_raw).hexdigest()==old['sha256'] and json.loads(preserved_raw)==audit['originalJson']['src/timeline.json'],'Historical timeline original bytes changed'
    assert planned==audit['renderer']['plannedFiles'][target] and planned['sha256']==audit['renderer']['plannedFileSha256'][target] and planned['sha256']!=old['sha256'],'Historical timeline must use the exact new planned crop'
    planned_path=Path(planned['path']);planned_raw=_owned_request_bytes(planned_path,folder,1024*1024,'Planned current John timeline')
    assert planned_path.stat().st_nlink==1 and hashlib.sha256(planned_raw).hexdigest()==planned['sha256'],'Historical timeline planned bytes changed'
    current_raw=_owned_request_bytes(timeline,project,1024*1024,'Actual current John timeline')
    assert timeline.stat().st_nlink==1 and hashlib.sha256(current_raw).hexdigest()==planned['sha256'] and current_raw==planned_raw,'Historical timeline current bytes differ from planned crop'
    return timeline

def _partial_throughput(project,rid,evidence,completed_candidate_reuse=False,historical_timeline_evidence=None):
    path=ROOT/'runs'/rid/'partial-repair-throughput.json'
    raw=_owned_request_bytes(path,path.parent,1024*1024,'Partial throughput proof');proof=json.loads(raw)
    assert type(proof.get('schemaVersion'))is int and proof['schemaVersion']==1 and proof.get('kind')=='partial_repair_throughput' and proof.get('status')=='PASS','Unsuccessful partial throughput proof'
    assert proof.get('runId')==rid and proof.get('projectPath')==str(project),'Throughput project differs'
    checked=datetime.fromisoformat(proof['checkedAt'].replace('Z','+00:00'))
    historical_full_candidate=completed_candidate_reuse and proof.get('measurementMode')=='full_timeline'
    assert checked.tzinfo is not None and checked<=NOW() and (historical_full_candidate or NOW()-timedelta(hours=1)<=checked),'Throughput proof is stale'
    plan=read(project/'research/final-edit-plan.json')
    assert proof.get('finalFrames')==plan['durationFrames'] and proof.get('repairWorkerSeconds')==PARTIAL_REPAIR_SECONDS,'Throughput duration or worker allowance differs'
    reserve=proof.get('qaReserveSeconds');assert type(reserve)is int and 900<=reserve<PARTIAL_REPAIR_SECONDS,'At least15 minutes must remain for producer QA'
    required=('src/index.ts','src/Root.tsx','src/Video.tsx','src/Captions.tsx','src/timeline.json','src/captions.json','src/caption-pages.json','scripts/render.py','package.json','package-lock.json','tsconfig.json')
    code={str(project/name):evidence[str(project/name)] for name in required}
    if (project/'remotion.config.ts').exists():code[str(project/'remotion.config.ts')]=evidence[str(project/'remotion.config.ts')]
    assert proof.get('codeSha256')==code,'Benchmark composition or helper changed'
    runtime=proof.get('runtimeSha256');browser=proof.get('browserExecutable');renderer=proof.get('rendererRuntimeFiles')
    assert isinstance(browser,str) and browser and isinstance(renderer,list) and renderer and all(isinstance(p,str) and p for p in renderer),'Missing exact browser and renderer runtime identities'
    assert isinstance(runtime,dict) and set(runtime)==set([browser]+renderer),'Benchmark runtime map does not bind the actual browser and renderer files'
    historical_timeline=None
    if historical_timeline_evidence is not None:
        assert completed_candidate_reuse,'Historical timeline cannot alter initial benchmark admission'
        historical_timeline=_john_historical_timeline(project,rid,proof,hashlib.sha256(raw).hexdigest(),historical_timeline_evidence)
    for p,h in runtime.items():
        runtime_path=Path(p)
        assert runtime_path.is_absolute() and runtime_path==runtime_path.resolve() and runtime_path.is_file() and re.fullmatch(r'[a-f0-9]{64}',h),'Benchmark runtime changed'
        if runtime_path==historical_timeline:
            # This exact historical entry was physically hashed from its
            # preserved original file above; the live planned file was hashed
            # independently. Never report the old hash as current bytes.
            continue
        assert sha(runtime_path)==h,'Benchmark runtime changed'
    estimates=[]
    for label in ('baseline','candidate'):
        result=proof[label];command=result.get('command')
        assert isinstance(command,list) and command and all(isinstance(a,str) and a for a in command),'Missing benchmark command'
        if command.count('--browser-executable='+browser)!=1:
            assert label=='candidate' and proof.get('measurementMode')=='full_timeline','Benchmark command does not use its bound browser'
            launch=proof.get('browserLaunchProof',{})
            assert isinstance(launch,dict) and set(launch)=={'path','sha256'},'Direct caption renderer needs actual kernel browser launch evidence'
            launch_path=Path(launch['path'])
            assert launch_path.is_absolute() and launch_path==launch_path.resolve() and launch_path.is_relative_to(path.parent/'partial-repair-benchmark'),'Browser launch evidence is outside its owned benchmark folder'
            launch_raw=_owned_request_bytes(launch_path,launch_path.parent,128*1024,'Actual browser launch proof')
            assert launch_path.stat().st_nlink==1,'Browser launch proof cannot be aliased'
            assert hashlib.sha256(launch_raw).hexdigest()==launch['sha256'],'Actual browser launch proof changed'
            observed=json.loads(launch_raw);actual=observed['actualBrowser'];worker_process=observed['actualTechnicalWorker'];caption_process=observed['actualCaptionRuntime']
            assert actual.get('executable')==browser and actual.get('executableSha256')==runtime[browser] and actual.get('command',[None])[0]==browser,'Kernel launch identifies another browser'
            assert worker_process.get('command')==command,'Measured candidate command differs from the observed worker'
            observed_at=datetime.fromisoformat(observed['checkedAt'].replace('Z','+00:00'))
            assert observed_at.tzinfo is not None and checked-timedelta(seconds=1200)<=observed_at<=checked,'Actual browser launch observation is outside measurement'
            for process in (actual,worker_process,caption_process):
                assert type(process.get('pid'))is int and process['pid']>0 and type(process.get('pgid'))is int and process['pgid']==worker_process['pid'],'Observed render process group differs'
                created=process.get('createTime')
                assert type(created)in (int,float) and math.isfinite(created) and observed_at.timestamp()-1200<=created<=observed_at.timestamp(),'Observed renderer start identity is invalid'
            assert worker_process['createTime']<=caption_process['createTime']<=actual['createTime'],'Observed renderer/browser launch order differs'
            helpers=observed.get('helperSha256')
            assert isinstance(helpers,dict) and set(helpers)=={'capture.cjs','worker.py','controller.py'},'Direct renderer helper identities are incomplete'
            for name,digest in helpers.items():
                helper=str(launch_path.parent/name)
                assert helper in renderer and runtime.get(helper)==digest,'Actual direct renderer helper is not runtime-bound'
            assert str(launch_path.parent/'worker.py') in command,'Observed worker does not execute its bound helper'
            assert caption_process.get('command',[None,None])[1]==str(launch_path.parent/'capture.cjs') and caption_process['command'][2]==str(project),'Observed caption runtime uses another helper/project'
        assert type(result.get('returncode'))is int and result['returncode']==0 and result.get('fullDecode')is True,'Benchmark did not render and decode successfully'
        frames=result.get('frames');elapsed=result.get('elapsedSeconds')
        assert type(frames)is int and 12<=frames<=plan['durationFrames'] and type(elapsed)in (int,float) and math.isfinite(elapsed) and elapsed>0,'Invalid measured benchmark throughput'
        video=Path(result['videoPath']);assert video.is_absolute() and video==video.resolve() and video.is_relative_to(path.parent/'partial-repair-benchmark'),'Benchmark export is outside its owned run folder'
        _owned_request_bytes(video,video.parent,64*1024*1024,'Benchmark export')
        assert video.stat().st_nlink==1 and sha(video)==result.get('videoSha256'),'Benchmark export changed or aliased'
        estimates.append(elapsed/frames*plan['durationFrames'])
    if proof.get('measurementMode')=='full_timeline':
        # A measured whole timeline is stronger than a short extrapolation,
        # particularly when identical caption states can be reused exactly.
        assert proof['candidate']['frames']==plan['durationFrames'],'Whole-timeline measurement must cover every final frame'
        verification=proof.get('fullTimelineVerification',{})
        assert isinstance(verification,dict) and set(verification)=={'path','sha256'},'Whole-timeline measurement evidence is required'
        report_path=Path(verification['path'])
        assert report_path.is_absolute() and report_path==report_path.resolve() and report_path.is_relative_to(path.parent/'partial-repair-benchmark'),'Whole-timeline evidence is outside its owned benchmark folder'
        report_raw=_owned_request_bytes(report_path,report_path.parent,1024*1024,'Whole-timeline measurement')
        assert report_path.stat().st_nlink==1,'Whole-timeline proof cannot be aliased'
        assert hashlib.sha256(report_raw).hexdigest()==verification['sha256'],'Whole-timeline measurement changed'
        report=json.loads(report_raw)
        assert report.get('kind')=='full_timeline_caption_strip_measurement' and report.get('status')=='PASS' and report.get('technicalOnly')is True,'Incomplete whole-timeline measurement'
        assert report.get('productionQa')is False and report.get('releaseApproval')is False,'Technical measurement cannot impersonate production QA or review'
        assert report.get('runId')==rid and report.get('projectPath')==str(project) and report.get('videoSha256')==proof['candidate']['videoSha256'],'Whole-timeline measurement identifies another export'
        assert report.get('decodedFrames')==plan['durationFrames'] and report.get('sourceTimelineFrames')==plan['durationFrames'] and report.get('width')==1080 and report.get('height')==1920 and report.get('fps')==30,'Whole-timeline export dropped frames or changed dimensions/clocks'
        assert report.get('fullDecode')is True and report.get('audioPacketIdentity')is True and report.get('protectedInputsUnchanged')is True,'Whole-timeline decode, audio or retained inputs failed'
        assert report.get('captionComponentSha256')==code[str(project/'src/Captions.tsx')] and report.get('exactAlphaEquivalence')is True and report.get('allCaptionStatesInkMeasured')is True and report.get('captionInkUncropped')is True,'Caption caching altered the exact component or lacks pixel/ink proof'
        measured=report.get('totalElapsedSeconds')
        assert type(measured)in (int,float) and math.isfinite(measured) and measured>0 and measured<=proof['candidate']['elapsedSeconds'],'Whole-timeline elapsed time was understated'
    else:
        assert proof.get('measurementMode')in (None,'same_frame_sample'),'Unsupported throughput measurement mode'
        assert proof['baseline']['frames']==proof['candidate']['frames'],'Benchmarks must measure the same frame count'
    assert estimates[1]<estimates[0] and estimates[1]+reserve<=PARTIAL_REPAIR_SECONDS,'Measured full render cannot fit the existing repair with QA reserve'
    assert math.isclose(proof.get('estimatedRenderSeconds',-1),estimates[1],rel_tol=0,abs_tol=.001),'Estimated render time differs from actual throughput'
    return proof,hashlib.sha256(raw).hexdigest()

def request_partial_repair(run_id,request_path):
    """Bind one retained pre-export project for its unused ordinary repair."""
    c=assert_enabled();assert run_id in PARTIAL_REPAIR_PROJECTS,'Unsupported partial repair run'
    expected=ROOT/'state/partial-repair-requests'/f'{run_id}.json'
    assert request_path and Path(request_path)==expected,'Registered partial repair request required'
    with contextlib.ExitStack() as stack:
        for name in ('producer','publisher','archive','maintenance'):assert stack.enter_context(lock(name)),'Existing '+name+' owns the workflow'
        raw=_owned_request_bytes(expected,expected.parent,1024*1024,'Partial repair request');request=json.loads(raw);st=expected.stat()
        assert stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1,'Partial request must be private and singly linked'
        assert type(request.get('schemaVersion'))is int and request['schemaVersion']==1 and request.get('kind')=='owner_partial_project_repair' and request.get('authorized')is True,'Invalid partial owner request'
        assert request.get('runId')==run_id and request.get('exactUserInstruction')==PARTIAL_REPAIR_INSTRUCTION,'Exact current owner instruction differs'
        assert type(request.get('maximumAdoptions'))is int and request['maximumAdoptions']==1 and request.get('requestSameRunRepair')is True and request.get('allowPublication')is False and request.get('qualityExceptionUsed')is False,'Partial adoption cannot add authority'
        requested=datetime.fromisoformat(request['requestedAt'].replace('Z','+00:00'));expires=datetime.fromisoformat(request['expiresAt'].replace('Z','+00:00'))
        assert requested.tzinfo is not None and expires.tzinfo is not None and requested<=NOW()<expires<=requested+timedelta(hours=12),'Invalid or stale partial request'
        folder=ROOT/'runs'/run_id;run_path=folder/'run.json';run_raw=_owned_request_bytes(run_path,folder,256*1024,'Partial blocked run');run=json.loads(run_raw)
        assert request.get('runSha256')==hashlib.sha256(run_raw).hexdigest(),'Partial blocked run changed'
        assert run.get('id')==run_id and run.get('status')=='BLOCKED' and not run.get('projectPath') and type(run.get('productionAttempt'))is int and run['productionAttempt']==1 and type(run.get('repairAttempts',0))is int and run.get('repairAttempts',0)==0,'Partial run is not the unbound unrepaired first attempt'
        forbidden=('partialRepairRequest','adoptedBlockedProject','publishStartedAt','receipt','slot','repairRequested','repairStartedAt','repairReason','produceResumeRequested','produceResumeReservation','produceResumeCheckpoint','reviewHandoffRequested','reviewHandoffReservation','repairResumeRequested','repairResumeReservations','producerServiceExit','ownerCompletionRequest','ownerCompletionReservation')
        assert not any(run.get(k) for k in forbidden) and run.get('producerPhaseActive')is False,'Previous recovery or active phase requires reconciliation'
        phase=run.get('producerPhase',{});assert phase.get('phase')=='production_worker' and phase.get('runId')==run_id and phase.get('workerGrantSeconds')==run.get('productionWorkerGrantSeconds'),'Original partial producer phase differs'
        assert not any(r.get('status')in {'PRODUCING','REVIEWING'} or r.get('producerPhaseActive')is True for r in runs()),'Another production worker remains active'
        result_raw=_owned_request_bytes(folder/'producer-result.json',folder,32*1024,'Partial producer result');result=json.loads(result_raw)
        assert request.get('producerResultSha256')==hashlib.sha256(result_raw).hexdigest() and result.get('status')=='BLOCKED' and result.get('reason')==run.get('failure') and result.get('blockedReasons')==run.get('producerBlockedReasons'),'Normal partial result differs from coordinator outcome'
        updated=datetime.fromisoformat(run['updatedAt']);assert updated.tzinfo is not None and (folder/'producer-result.json').stat().st_mtime<=updated.timestamp()+1,'Partial result was not incorporated by its coordinator'
        project=WORK/PARTIAL_REPAIR_PROJECTS[run_id]
        assert request.get('projectPath')==result.get('projectPath')==str(project) and project==project.resolve() and project.is_dir(),'Exact retained partial project differs'
        assert result.get('videoPath')==result.get('videoSha256')=='' and result.get('durationSeconds')==0 and isinstance(result.get('title'),str) and result['title'].strip(),'Partial result contains a completed export or missing title'
        assert not any(r.get('projectPath')==str(project) for r in runs()) and not any(r.get('id')==run_id or r.get('projectPath')==str(project) for r in publications()),'Partial project is already bound or reserved for publication'
        assert not any((project/'publish').glob('*')) and not any((folder/'facebook-stories').glob('*')),'Partial publication or Story evidence requires reconciliation'
        archive=ROOT/'storage/archives'/project.name
        assert not archive.exists() and not archive.is_symlink() and not any(folder.glob('*archive*')),'Partial archive evidence requires reconciliation'
        audit=folder/'partial-repair-request-audit.json'
        assert not audit.exists() and not audit.is_symlink() and not any(folder.glob('*repair-result*')) and not any(folder.glob('*resume*')) and not any(folder.glob('*handoff*')),'Partial repair was already consumed or partly audited'
        focus,_=_owner_artist_focus();assert focus and focus==run.get('artistFocus') and focus.get('artist')=='The Beatles','Partial artist focus changed'
        assert request.get('artistFocusSha256')==focus['focusSha256'] and request.get('authorizationSha256')==sha(ROOT/'config/authorization.json') and request.get('settingsSha256')==sha(ROOT/'config/settings.json'),'Partial owner scope or settings changed'
        _check_requested_artist({'artistFocus':focus},project)
        evidence=_partial_project_evidence(project);immutable=_partial_immutable_inputs(project,evidence);historical=_partial_history(folder)
        assert request.get('evidenceSha256')==evidence and request.get('immutableInputsSha256')==immutable and request.get('historicalRecordsSha256')==historical,'Partial project or history changed'
        assert read(project/'delivery.json')['title']==result['title'],'Partial delivery title differs'
        benchmark,benchmark_sha=_partial_throughput(project,run_id,evidence)
        assert request.get('throughputProofSha256')==benchmark_sha,'Partial benchmark changed'
        disk=_require_production_disk(c,project);processes=_blocked_project_process_snapshot(project,run)
        assert run_path.read_bytes()==run_raw and (folder/'producer-result.json').read_bytes()==result_raw and expected.read_bytes()==raw and _partial_project_evidence(project)==evidence and _partial_history(folder)==historical,'Partial inputs changed before audit'
        assert _partial_throughput(project,run_id,evidence)[1]==benchmark_sha,'Partial benchmark changed before audit'
        _require_production_disk(c,project);_blocked_project_process_snapshot(project,run)
        proof={'schemaVersion':1,'kind':'partial_repair_request_audit','runId':run_id,'projectPath':str(project),'at':NOW().isoformat(),'requestPath':str(expected),'requestSha256':hashlib.sha256(raw).hexdigest(),'exactUserInstruction':request['exactUserInstruction'],'originalRun':run,'originalRunSha256':hashlib.sha256(run_raw).hexdigest(),'evidenceSha256':evidence,'immutableInputsSha256':immutable,'historicalRecordsSha256':historical,'throughputProofSha256':benchmark_sha,'throughput':benchmark,'disk':disk,'stoppedProcessEvidence':processes,'producerQAComplete':False,'independentReviewStarted':False,'qualityExceptionUsed':False,'newProductionAttempts':0,'newRepairAttempts':0,'networkActions':0,'apiMutations':0,'publicationAuthorizedByAdoption':False}
        encoded=(json.dumps(proof,indent=2,ensure_ascii=False)+'\n').encode()
        with os.fdopen(os.open(audit,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb')as f:f.write(encoded);f.flush();os.fsync(f.fileno())
        marker={'requestPath':str(expected),'requestSha256':hashlib.sha256(raw).hexdigest(),'auditPath':str(audit),'auditSha256':hashlib.sha256(encoded).hexdigest()}
        run.update(projectPath=str(project),title=result['title'],partialRepairRequest=marker,repairRequested=True);put(run)
        return {'status':'PARTIAL_PROJECT_BOUND_FOR_ONE_REPAIR','runId':run_id,'audit':str(audit),'workerStarted':False,'publicationAuthorized':False}

def _partial_repair_instruction(run,project,folder,c):
    """Revalidate pending partial binding before reserving its ordinary repair."""
    marker=run['partialRepairRequest'];audit_path=folder/'partial-repair-request-audit.json'
    assert marker['auditPath']==str(audit_path) and sha(audit_path)==marker['auditSha256'],'Partial repair audit changed'
    audit=json.loads(_owned_request_bytes(audit_path,folder,8*1024*1024,'Partial repair audit'))
    expected=ROOT/'state/partial-repair-requests'/f'{run["id"]}.json'
    assert marker['requestPath']==str(expected),'Partial repair request path differs'
    raw=_owned_request_bytes(expected,expected.parent,1024*1024,'Pending partial request');request=json.loads(raw)
    assert hashlib.sha256(raw).hexdigest()==marker['requestSha256']==audit['requestSha256'],'Pending partial request changed'
    expires=datetime.fromisoformat(request['expiresAt'].replace('Z','+00:00'));assert NOW()<expires,'Pending partial request expired'
    assert request['authorizationSha256']==sha(ROOT/'config/authorization.json') and request['settingsSha256']==sha(ROOT/'config/settings.json'),'Partial repair authority or settings changed'
    original={k:v for k,v in run.items() if k not in {'projectPath','title','partialRepairRequest','repairRequested','updatedAt','repairRequestHoldReason'}}
    expected_original={k:v for k,v in audit['originalRun'].items() if k!='updatedAt'}
    assert original==expected_original and run.get('repairRequested')is True,'Pending partial history or scope changed'
    evidence=_partial_project_evidence(project)
    assert evidence==audit['evidenceSha256'] and _partial_history(folder)==audit['historicalRecordsSha256'],'Pending partial assets or history changed'
    benchmark,digest=_partial_throughput(project,run['id'],evidence);assert digest==audit['throughputProofSha256'],'Pending benchmark changed'
    _blocked_project_process_snapshot(project,run)
    return _partial_repair_guidance(folder,marker,audit,benchmark,PARTIAL_REPAIR_SECONDS)

def _partial_repair_guidance(folder,marker,audit,benchmark,worker_seconds):
    """Keep completed-candidate instructions through an audited continuation."""
    audit_path=folder/'partial-repair-request-audit.json'
    completed_candidate=''
    rendering_instruction=' Use the hash-bound measured candidate command flags/runtime below, changing only output destination and frames to the complete composition; rebuild its bundle from retained local assets, never reuse deleted temporary paths or require stale FLS_PUBLIC_DIR.'
    if benchmark.get('measurementMode')=='full_timeline':
        rendering_instruction=''
        completed_candidate=' The exact complete candidate export already exists outside this project at the hash-bound candidate path below. After rechecking its full SHA256, preserve this project output/reel.mp4 if it is already installed as an independent exact candidate copy; otherwise install an independent regular byte-for-byte copy there (never a writable hardlink). Then complete ALL producer QA against those installed bytes, preserving genuine completed current-hash checks and completing every missing or stale check. Avoid rerendering that unchanged completed export. Write fresh qa/render-inputs.json as a flat input-path-to-SHA256 map compatible with retained check-export.py; store technical benchmark/runtime/input provenance separately in qa/partial-repair-render-provenance.json and corresponding current-export evidence. Do not run final-pipeline.py unchanged because its first step would invoke the older slow renderer; run the retained QA steps sequentially after the verified copy. Cached strips and temporary bundles may already be gone; the retained MP4 and proof are technical inputs, not a completed production delivery or release approval.'
    return '\n\nAUDITED PRE-EXPORT PARTIAL PROJECT REPAIR. Preserve the retained story, exact source map, source clocks, all sources, narration, final audio mix, timeline and caption design.'+rendering_instruction+completed_candidate+' Do not alter immutable inputs, start a new topic, allocate a new production attempt, extend the original35-minute repair or its audited remaining grant, or publish. Run rendering and producer QA sequentially with concurrency1 and the unchanged memory cap. Complete every current-export technical/audio/speech/sync/browser/caption/style/visual/cover check truthfully; actually open the prescribed images. Return READY_FOR_REVIEW only after complete producer QA; the coordinator owns independent review and release gating. All original producer history is preserved in the audit. The audit contains the complete immutable-input hash manifest; inspect bounded relevant entries instead of dumping it or all frame hashes into the conversation.\n'+json.dumps({'partialRepairAudit':str(audit_path),'partialRepairAuditSha256':marker['auditSha256'],'originalRepairWorkerSeconds':PARTIAL_REPAIR_SECONDS,'repairWorkerSeconds':worker_seconds,'qaReserveSeconds':benchmark['qaReserveSeconds'],'measuredCandidateCommand':benchmark['candidate']['command'],'completedCandidateExport':benchmark['candidate']['videoPath'] if completed_candidate else None,'completedCandidateSha256':benchmark['candidate']['videoSha256'] if completed_candidate else None,'immutableInputCount':len(audit['immutableInputsSha256'])},indent=2)

def _partial_resume_proof(run,project,folder,require_installed=False):
    """Recheck the original partial authority and inputs without freezing new QA."""
    rid=run['id'];project=Path(project);marker=run['partialRepairRequest']
    assert rid in PARTIAL_REPAIR_PROJECTS and project==WORK/PARTIAL_REPAIR_PROJECTS[rid] and run.get('projectPath')==str(project),'Partial continuation project differs'
    audit_path=folder/'partial-repair-request-audit.json'
    assert marker.get('auditPath')==str(audit_path),'Partial continuation audit path differs'
    audit_raw=_owned_request_bytes(audit_path,folder,8*1024*1024,'Partial continuation audit');ast=audit_path.stat()
    assert stat.S_IMODE(ast.st_mode)==0o600 and ast.st_nlink==1 and hashlib.sha256(audit_raw).hexdigest()==marker.get('auditSha256'),'Partial continuation audit changed or aliased'
    audit=json.loads(audit_raw);expected=ROOT/'state/partial-repair-requests'/f'{rid}.json'
    assert marker.get('requestPath')==audit.get('requestPath')==str(expected),'Partial continuation request path differs'
    raw=_owned_request_bytes(expected,expected.parent,1024*1024,'Partial continuation request');request=json.loads(raw);rst=expected.stat()
    assert stat.S_IMODE(rst.st_mode)==0o600 and rst.st_nlink==1 and hashlib.sha256(raw).hexdigest()==marker.get('requestSha256')==audit.get('requestSha256'),'Partial continuation request changed or aliased'
    assert audit.get('kind')=='partial_repair_request_audit' and audit.get('runId')==request.get('runId')==rid and audit.get('projectPath')==request.get('projectPath')==str(project),'Partial continuation binding differs'
    assert request.get('kind')=='owner_partial_project_repair' and request.get('authorized')is True and request.get('exactUserInstruction')==audit.get('exactUserInstruction')==PARTIAL_REPAIR_INSTRUCTION and request.get('allowPublication')is False and request.get('qualityExceptionUsed')is False,'Partial continuation authority differs'
    assert type(request.get('maximumAdoptions'))is int and request['maximumAdoptions']==1 and request.get('requestSameRunRepair')is True,'Partial continuation repair scope differs'
    assert not any(run.get(k) for k in ('adoptedBlockedProject','produceResumeRequested','produceResumeReservation','reviewHandoffRequested','reviewHandoffReservation','ownerCompletionRequest','ownerCompletionReservation','publishStartedAt','receipt')),'Partial continuation has another recovery or publication scope'
    requested=datetime.fromisoformat(request['requestedAt'].replace('Z','+00:00'));expires=datetime.fromisoformat(request['expiresAt'].replace('Z','+00:00'))
    assert requested.tzinfo is not None and expires.tzinfo is not None and requested<=NOW()<expires<=requested+timedelta(hours=12),'Partial continuation request expired'
    assert request['authorizationSha256']==sha(ROOT/'config/authorization.json') and request['settingsSha256']==sha(ROOT/'config/settings.json'),'Partial continuation authority or settings changed'
    original=audit['originalRun']
    assert audit['originalRunSha256']==request['runSha256'] and hashlib.sha256((json.dumps(original,indent=2,ensure_ascii=False)+'\n').encode()).hexdigest()==request['runSha256'],'Partial continuation original run changed'
    for key in ('id','createdAt','productionAttempt','productionWorkerGrantSeconds','producerModel','artistFocus','producerBlockedReasons'):
        assert run.get(key)==original.get(key),'Partial continuation changed original '+key
    assert type(run.get('productionAttempt'))is int and run['productionAttempt']==1 and type(run.get('repairAttempts'))is int and run['repairAttempts']==1,'Partial continuation cannot allocate another attempt'
    for key in ('evidenceSha256','immutableInputsSha256','historicalRecordsSha256','throughputProofSha256'):
        assert request.get(key)==audit.get(key),'Partial continuation original evidence differs'
    bound=audit['immutableInputsSha256']
    assert bound==_partial_immutable_inputs(project,audit['evidenceSha256']) and bound,'Partial continuation immutable manifest differs'
    music=WORK/'remotion-elvis-beatles-get-back-20260919/public/source/beatles-get-back-instrumental.m4a';ledger=music.parents[2]/'research/sources.json'
    for name,digest in bound.items():
        p=Path(name);assert p.is_absolute() and p==p.resolve() and p.is_relative_to(WORK) and p.is_file(),'Partial continuation input missing or symlinked'
        st=p.lstat();legacy=project.name==PARTIAL_REPAIR_PROJECTS['20261008T064505Z'] and ((p==music and digest=='798bfa98333c9eafce4ddbe8b129cb1b79369a31c70f4eedf8a7f8aa8df94105' and st.st_nlink==2) or (p==ledger and st.st_nlink==1))
        historical_mode=legacy and stat.S_IMODE(st.st_mode)==0o664 and st.st_gid==os.getegid()
        assert stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and ((not st.st_mode&0o022 and st.st_nlink==1) or historical_mode),'Partial continuation input ownership or aliases changed'
        assert sha(p)==digest,'Partial continuation changed immutable story or render inputs'
    assert _partial_history(folder)==audit['historicalRecordsSha256'],'Partial continuation changed original producer history'
    # Initial adoption measured capacity while the proof was fresh. A completed
    # export needs no new render estimate to copy later within the same grant;
    # retain its original timestamps and recheck every bound byte/runtime.
    reuse=audit['throughput'].get('measurementMode')=='full_timeline'
    benchmark,digest=_partial_throughput(project,rid,audit['evidenceSha256'],completed_candidate_reuse=reuse)
    assert digest==audit['throughputProofSha256'] and benchmark==audit['throughput'],'Partial continuation candidate proof changed'
    if benchmark.get('measurementMode')=='full_timeline':
        installed=project/'output/reel.mp4'
        if require_installed or installed.exists() or installed.is_symlink():
            _owned_request_bytes(installed,project,64*1024*1024,'Installed partial continuation export')
            assert installed.stat().st_nlink==1 and sha(installed)==benchmark['candidate']['videoSha256'],'Installed partial candidate changed or aliased'
    return audit,benchmark

POST_REVIEW_CORRECTION_RUN='20261008T064505Z'
POST_REVIEW_CORRECTION_SHA='c699d00a8088aa05abe0fdf1360640a235633dc6703d4992c441fe3965d83b93'
POST_REVIEW_CORRECTION_RANGE=[774,939]
POST_REVIEW_CORRECTION_ISSUES={'PAYOFF_ACTION_CROPPED','NATIVE_QUOTE_WORD_UNRESOLVED'}

def _john_correction_module():
    # The adapter is local coordinator code, independent of ROOT patches used
    # by offline fixtures, and has no standalone executable action.
    return module('fls_john_post_review_correction',Path(__file__).with_name('john_post_review_correction.py'))
def _john_correction_control():return types.SimpleNamespace(**globals())
def request_john_post_review_correction(rid,path):return _john_correction_module().request_correction(_john_correction_control(),rid,path)
def _john_post_review_correction_locked(rid,c):return _john_correction_module().correction_locked(_john_correction_control(),rid,c)
def _hold_john_post_review_correction(rid,error):return _john_correction_module().hold(_john_correction_control(),rid,error)
def _active_john_post_review_correction(run,phase,now,c):return _john_correction_module().active(_john_correction_control(),run,phase,now,c)

def _manual_completion_module():return module('fls_manual_review_handoff',Path(__file__).with_name('manual_review_handoff.py'))
def _manual_completion_control():return types.SimpleNamespace(**globals())
def request_manual_review_handoff(rid,path):return _manual_completion_module().request_review(_manual_completion_control(),rid,path)
def _manual_completion_review_locked(rid,c):return _manual_completion_module().review_locked(_manual_completion_control(),rid,c)
def _hold_manual_completion_review(rid,error):return _manual_completion_module().hold(_manual_completion_control(),rid,error)
def _active_manual_completion_review(run,phase,now,c):return _manual_completion_module().active(_manual_completion_control(),run,phase,now,c)

def _rain_operator_review_module():return module('fls_rain_operator_review',ROOT/'state/owner-rain-operator-review-20261016/operator_review.py')
def _rain_correction_module():return module('fls_rain_correction',ROOT/'state/owner-rain-postreview-20261016/rain_post_review.py')
def _revolution_correction_module():return module('fls_revolution_correction',Path(__file__).with_name('revolution_post_review_correction.py'))
def _revolution_correction_control():return types.SimpleNamespace(**globals())
def request_revolution_correction(rid,path):return _revolution_correction_module().request_correction(_revolution_correction_control(),rid,path)
def _revolution_boundary_module():return module('fls_revolution_boundary',Path(__file__).with_name('revolution_boundary_completion.py'))
def request_revolution_boundary_completion(rid,path):return _revolution_boundary_module().request_completion(_revolution_correction_control(),rid,path)
def _revolution_manual_review_module():return module('fls_revolution_manual_review',Path(__file__).with_name('revolution_manual_review.py'))
def request_revolution_manual_review(rid,path):return _revolution_manual_review_module().request_review(_revolution_correction_control(),rid,path)

def _post_review_unused_budget(run,folder):
    """Normal return leaves a measured remainder; never call it interrupted."""
    phase=run.get('producerPhase',{})
    assert phase.get('runId')==run['id'] and phase.get('phase')=='independent_review' and phase.get('workerGrantSeconds')==1200 and run.get('producerPhaseActive')is False,'Original completed repair/review phase differs'
    assert isinstance(phase.get('invocationId'),str) and re.fullmatch(r'[a-f0-9]{32}',phase['invocationId']) and type(phase.get('serviceMainPID'))is int and phase['serviceMainPID']>0,'Original canonical producer phase identity missing'
    started=datetime.fromisoformat(run['repairStartedAt'].replace('Z','+00:00'));review_started=datetime.fromisoformat(phase['phaseStartedAt'].replace('Z','+00:00'))
    raw=_owned_request_bytes(folder/'repair.log',folder,16*1024*1024,'Original normally returned repair log')
    header=raw[:256*1024].decode('utf-8')
    matches=re.findall(r'^\{"hardDeadlineUtc": .*?"maximumWorkerSeconds": 2100\}$',header,re.M)
    assert len(matches)==1 and 'COORDINATOR WORKER TIME BOUND:' in header,'Original repair worker allowance is not recorded'
    budget=json.loads(matches[0]);deadline=datetime.fromisoformat(budget['hardDeadlineUtc'].replace('Z','+00:00'))
    assert type(budget.get('maximumWorkerSeconds'))is int and budget['maximumWorkerSeconds']==2100,'Original repair grant differs'
    inferred=deadline-timedelta(seconds=2100)
    assert all(t.tzinfo is not None for t in (started,review_started,deadline)) and started<=inferred<=started+timedelta(seconds=1) and inferred<review_started<=deadline and review_started<=NOW(),'Repair/review timing cannot prove unused original grant'
    elapsed=(review_started-started).total_seconds();remaining=math.floor(2100-elapsed)
    assert 0<elapsed<2100 and 0<remaining<2100,'No unused original repair grant'
    return {'originalGrantSeconds':2100,'elapsedRepairWorkerSeconds':elapsed,'remainingRepairWorkerSeconds':remaining,'repairStartedAt':started.isoformat(),'normalHandoffAt':review_started.isoformat(),'originalHardDeadlineUtc':deadline.isoformat(),'normalReturn':True,'interruptionClaimed':False}

def _post_review_project_evidence(project):
    project=Path(project);assert project==WORK/PARTIAL_REPAIR_PROJECTS[POST_REVIEW_CORRECTION_RUN] and project==project.resolve() and project.is_dir(),'Exact post-review project differs'
    evidence={};seen=set()
    for p in sorted(project.rglob('*')):
        if p.relative_to(project).parts[0]=='node_modules':continue
        assert not p.is_symlink(),'Correction project cannot contain symlinked artifacts'
        if not p.is_file():continue
        st=p.lstat();assert stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and not st.st_mode&0o022 and st.st_nlink==1,'Correction artifact ownership or aliases differ'
        identity=(st.st_dev,st.st_ino);assert identity not in seen,'Correction artifact alias';seen.add(identity);evidence[str(p)]=sha(p)
    return evidence

def _post_review_renderer(request,project,folder):
    ref=request['correctionRendererEvidence'];assert isinstance(ref,dict) and set(ref)=={'path','sha256'},'Exact correction renderer manifest required'
    p=Path(ref['path']);raw=_owned_request_bytes(p,folder,256*1024,'Correction renderer manifest')
    assert p.stat().st_nlink==1 and hashlib.sha256(raw).hexdigest()==ref['sha256'],'Correction renderer manifest changed or aliased'
    manifest=json.loads(raw)
    assert manifest.get('kind')=='post_review_correction_renderer' and manifest.get('runId')==POST_REVIEW_CORRECTION_RUN and manifest.get('projectPath')==str(project) and manifest.get('technicalOnly')is True,'Correction renderer scope differs'
    assert manifest.get('allowedFrameRange')==POST_REVIEW_CORRECTION_RANGE and (manifest.get('frames'),manifest.get('width'),manifest.get('height'),manifest.get('fps'))==(939,1080,1920,30),'Correction renderer clocks or dimensions differ'
    assert manifest.get('unchangedAudioSha256')==sha(project/'public/audio/final-mix.m4a'),'Correction renderer audio differs'
    helpers=manifest.get('helperSha256');command=manifest.get('command')
    assert isinstance(helpers,dict) and helpers and isinstance(command,list) and command and all(isinstance(v,str) and v for v in command),'Correction renderer identities missing'
    for name,digest in helpers.items():
        helper=Path(name);assert helper.is_absolute() and helper==helper.resolve() and helper.is_relative_to(folder),'Correction helper must be an owned retained run artifact'
        _owned_request_bytes(helper,folder,8*1024*1024,'Correction renderer helper')
        assert helper.stat().st_nlink==1 and sha(helper)==digest,'Correction renderer helper changed or aliased'
    for key in ('preparationPlanEvidence','approvedNativeCropTrackEvidence','reviewedPreviewFixPlan'):
        if key in manifest:
            ref=manifest[key];assert isinstance(ref,dict) and set(ref)=={'path','sha256'},'Correction renderer preparation identity differs'
            p=Path(ref['path']);_owned_request_bytes(p,folder,1024*1024,'Correction renderer preparation')
            assert p.stat().st_nlink==1 and sha(p)==ref['sha256'],'Correction renderer preparation changed or aliased'
    if 'plannedFileSha256'in manifest:
        planned=manifest['plannedFileSha256'];assert isinstance(planned,dict) and planned,'Correction planned inputs missing'
        for name,digest in planned.items():
            p=Path(name);_owned_request_bytes(p,folder,1024*1024,'Correction planned JSON')
            assert p.stat().st_nlink==1 and sha(p)==digest,'Correction planned JSON changed or aliased'
    assert any(name in command for name in helpers),'Correction command does not execute a bound helper'
    return manifest

def _post_review_timing(request,project,folder):
    ref=request['nativeWordTimingEvidence'];assert isinstance(ref,dict) and set(ref)=={'path','sha256'},'Native timing evidence required'
    p=Path(ref['path']);assert p.is_relative_to(project/'qa') or p.is_relative_to(folder),'Native timing evidence is outside its owned scope'
    raw=_owned_request_bytes(p,p.parent,1024*1024,'Native core-word timing evidence')
    assert p.stat().st_nlink==1 and hashlib.sha256(raw).hexdigest()==ref['sha256'],'Native timing evidence changed or aliased'
    evidence=json.loads(raw)
    assert evidence.get('fileSha256')==POST_REVIEW_CORRECTION_SHA and evidence.get('promptPolicy')=='No prompt or vocabulary supplied','Native timing evidence does not identify the original audio export'
    words=[w for segment in evidence['segments'] for w in segment.get('words',[])]
    core=[w for w in words if w.get('word','').strip().lower() in ("that's",'me','finished.')]
    assert [w['word'].strip().lower()for w in core]==["that's",'me','finished.'],'Supported native core is incomplete'
    clocks=[(round((evidence['startSeconds']+w['start'])*1000),round((evidence['startSeconds']+w['end'])*1000))for w in core]
    assert clocks==[(30660,30720),(30720,30900),(30900,31080)],'Approved source-bound native word clocks differ'
    return clocks

def _post_review_native_probabilities(request,project,folder):
    _post_review_timing(request,project,folder)
    evidence=read(request['nativeWordTimingEvidence']['path']);core=[w for segment in evidence['segments']for w in segment.get('words',[])if w.get('word','').strip().lower()in ("that's",'me','finished.')]
    values=[w['probability']for w in core]
    assert all(type(v)in (int,float) and math.isfinite(v) and 0<=v<=1 for v in values),'Native probabilities lack bound decoder evidence'
    return values

def _post_review_history(folder):
    names=('producer-prompt.md','producer-result.json','producer.log','partial-repair-request-audit.json','repair-result.json','repair.log','reviewer-result.json','reviewer.log','reviewer-prompt.md')
    out={}
    for name in names:
        p=folder/name;raw=_owned_request_bytes(p,folder,32*1024*1024,'Original correction history')
        assert p.stat().st_nlink==1,'Original correction history cannot be aliased';out[str(p)]=hashlib.sha256(raw).hexdigest()
    return out

def _post_review_request_context(run,request,folder,after_binding=False):
    rid=run['id'];project=WORK/PARTIAL_REPAIR_PROJECTS[POST_REVIEW_CORRECTION_RUN]
    keys={'schemaVersion','kind','authorized','runId','projectPath','exactUserInstruction','requestedAt','expiresAt','runSha256','partialRepairAuditSha256','repairResultSha256','repairLogSha256','reviewerResultSha256','reviewerLogSha256','producerReviewSha256','evidenceSha256','authorizationSha256','settingsSha256','artistFocusSha256','originalGrantSeconds','elapsedRepairWorkerSeconds','remainingRepairWorkerSeconds','allowedFrameRange','maximumCorrections','requestSameAttemptCorrection','allowPublication','qualityExceptionUsed','requiresFreshProducerQA','requiresIndependentReview','nativeWordTimingEvidence','correctionRendererEvidence'}
    assert set(request)==keys and type(request.get('schemaVersion'))is int and request['schemaVersion']==1 and request.get('kind')=='owner_post_review_correction' and request.get('authorized')is True,'Unsupported post-review correction request'
    assert rid==request.get('runId')==POST_REVIEW_CORRECTION_RUN and run.get('projectPath')==request.get('projectPath')==str(project),'Correction run/project differs'
    assert request.get('exactUserInstruction')==PARTIAL_REPAIR_INSTRUCTION and type(request.get('maximumCorrections'))is int and request['maximumCorrections']==1 and request.get('requestSameAttemptCorrection')is True and request.get('allowPublication')is False and request.get('qualityExceptionUsed')is False and request.get('requiresFreshProducerQA')is True and request.get('requiresIndependentReview')is True,'Correction cannot add attempts, time or release authority'
    requested=datetime.fromisoformat(request['requestedAt'].replace('Z','+00:00'));expires=datetime.fromisoformat(request['expiresAt'].replace('Z','+00:00'))
    assert requested.tzinfo is not None and expires.tzinfo is not None and requested<=NOW()<expires<=requested+timedelta(hours=12),'Correction owner request expired'
    assert request['authorizationSha256']==sha(ROOT/'config/authorization.json') and request['settingsSha256']==sha(ROOT/'config/settings.json'),'Correction standing authority changed'
    assert run.get('status')=='BLOCKED' and type(run.get('productionAttempt'))is int and run['productionAttempt']==1 and type(run.get('repairAttempts'))is int and run['repairAttempts']==1 and run.get('repairRequested')is False and run.get('videoSha256')==POST_REVIEW_CORRECTION_SHA,'Correction requires the normally reviewed first repair'
    forbidden=('slot','publishStartedAt','receipt','repairResumeRequested','repairResumeReservations','produceResumeRequested','produceResumeReservation','reviewHandoffRequested','reviewHandoffReservation','ownerCompletionRequest','ownerCompletionReservation','producerServiceExit')
    assert not any(run.get(k) for k in forbidden),'Correction conflicts with publication, interruption or another recovery'
    assert not any(r.get('status')in {'PRODUCING','REVIEWING'} or r.get('producerPhaseActive')is True for r in runs()),'Another producer remains active'
    assert not any(r.get('id')==rid or r.get('projectPath')==str(project) for r in publications()),'Correction reel is reserved for publication'
    assert not any((project/'publish').glob('*')) and not any((folder/'facebook-stories').glob('*')) and not (ROOT/'storage/archives'/project.name).exists() and not any(folder.glob('*archive*')),'Correction has upload, Story or archive evidence'
    focus,_=_owner_artist_focus();assert focus==run.get('artistFocus') and request['artistFocusSha256']==focus['focusSha256'],'Correction artist scope differs'
    _partial_resume_proof(run,project,folder,require_installed=True)
    history=_post_review_history(folder)
    for key,name in (('partialRepairAuditSha256','partial-repair-request-audit.json'),('repairResultSha256','repair-result.json'),('repairLogSha256','repair.log'),('reviewerResultSha256','reviewer-result.json'),('reviewerLogSha256','reviewer.log')):
        assert request[key]==history[str(folder/name)],'Correction original worker/review history changed'
    repair=read(folder/'repair-result.json');review=read(folder/'reviewer-result.json');old_review=project/'qa/production-review.json'
    assert repair.get('status')=='READY_FOR_REVIEW' and repair.get('projectPath')==str(project) and repair.get('videoPath')==str(project/'output/reel.mp4') and repair.get('videoSha256')==POST_REVIEW_CORRECTION_SHA and repair.get('blockedReasons')==[] and math.isclose(repair.get('durationSeconds',0),31.3),'Original repair was not a normal completed handoff'
    assert review.get('status')=='BLOCKED' and review.get('videoSha256')==POST_REVIEW_CORRECTION_SHA and review.get('reviewer')=={'role':'independent_codex_reviewer','runId':rid+'-independent-review'} and len(review.get('unresolvedIssues',[]))==2 and {s.split(':',1)[0]for s in review['unresolvedIssues']}==POST_REVIEW_CORRECTION_ISSUES,'Correction supports only the actual framing/quote review hold'
    reviewed=datetime.fromisoformat(review['reviewedAt'].replace('Z','+00:00'));review_started=datetime.fromisoformat(run['producerPhase']['phaseStartedAt'].replace('Z','+00:00'))
    assert reviewed.tzinfo is not None and review_started<=reviewed<=NOW(),'Correction independent review timestamp differs from the original phase'
    assert read(old_review)==review and sha(old_review)==request['producerReviewSha256'],'Original blocked review changed'
    budget=_post_review_unused_budget(run,folder)
    for key in ('originalGrantSeconds','elapsedRepairWorkerSeconds','remainingRepairWorkerSeconds'):
        assert type(request.get(key))in (int,float) and not isinstance(request[key],bool) and math.isclose(request[key],budget[key],rel_tol=0,abs_tol=.000001),'Correction would reset or exceed unused original '+key
    assert type(request['remainingRepairWorkerSeconds'])is int and request['allowedFrameRange']==POST_REVIEW_CORRECTION_RANGE,'Correction range or remaining grant differs'
    evidence=_post_review_project_evidence(project);assert evidence==request['evidenceSha256'],'Correction project evidence changed'
    _post_review_timing(request,project,folder);renderer=_post_review_renderer(request,project,folder)
    _blocked_project_process_snapshot(project,run)
    return project,budget,evidence,history,renderer

def request_post_review_correction(run_id,request_path):
    c=assert_enabled();assert run_id==POST_REVIEW_CORRECTION_RUN,'Unsupported post-review correction run'
    expected=ROOT/'state/post-review-correction-requests'/f'{run_id}.json';assert request_path and Path(request_path)==expected,'Registered correction request required'
    with contextlib.ExitStack() as guards:
        for name in ('producer','publisher','archive','maintenance'):assert guards.enter_context(lock(name)),'Existing '+name+' owns correction binding'
        raw=_owned_request_bytes(expected,expected.parent,1024*1024,'Post-review correction request');st=expected.stat()
        assert stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1,'Correction request must be private and singly linked'
        request=json.loads(raw);folder=ROOT/'runs'/run_id;run_path=folder/'run.json';run_raw=_owned_request_bytes(run_path,folder,256*1024,'Correction blocked run');run=json.loads(run_raw)
        assert hashlib.sha256(run_raw).hexdigest()==request['runSha256'],'Correction run changed'
        audit_path=folder/'post-review-correction-request-audit.json'
        phase_files=('post-review-correction-result.json','post-review-correction.log','post-review-correction-reservation.json','post-review-correction-preserved','reviewer-post-review-correction-result.json')
        assert not any(run.get(k)for k in ('postReviewCorrectionRequest','postReviewCorrectionRequested','postReviewCorrectionReservation')) and not audit_path.exists() and not any((folder/name).exists() or (folder/name).is_symlink() for name in phase_files),'Correction phase was already bound or consumed'
        project,budget,evidence,history,renderer=_post_review_request_context(run,request,folder)
        disk=_require_production_disk(c,project)
        original_json={name:read(project/name)for name in ('research/final-edit-plan.json','src/timeline.json','src/captions.json','src/caption-pages.json','output/post-draft.json','qa/predecoded-frame-inputs.json')}
        at=NOW().isoformat();audit={'schemaVersion':1,'kind':'post_review_correction_request_audit','runId':run_id,'projectPath':str(project),'at':at,'requestPath':str(expected),'requestSha256':hashlib.sha256(raw).hexdigest(),'originalRun':run,'originalRunSha256':request['runSha256'],'originalJson':original_json,'evidenceSha256':evidence,'historicalRecordsSha256':history,'budget':budget,'renderer':renderer,'disk':disk,'normalReturn':True,'interruptionClaimed':False,'newProductionAttempts':0,'newRepairAttempts':0,'publicationAuthorized':False,'qualityExceptionUsed':False}
        assert run_path.read_bytes()==run_raw and expected.read_bytes()==raw and _post_review_project_evidence(project)==evidence and _post_review_history(folder)==history,'Correction inputs changed before audit'
        encoded=(json.dumps(audit,indent=2,ensure_ascii=False)+'\n').encode()
        with os.fdopen(os.open(audit_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb')as f:f.write(encoded);f.flush();os.fsync(f.fileno())
        marker={'requestPath':str(expected),'requestSha256':hashlib.sha256(raw).hexdigest(),'auditPath':str(audit_path),'auditSha256':hashlib.sha256(encoded).hexdigest()}
        run.update(postReviewCorrectionRequest=marker,postReviewCorrectionRequested=True);put(run)
        return {'status':'POST_REVIEW_CORRECTION_QUEUED','runId':run_id,'remainingRepairWorkerSeconds':budget['remainingRepairWorkerSeconds'],'workerStarted':False,'newProductionAttempts':0,'newRepairAttempts':0,'publicationAuthorized':False}

def _post_review_crop_track():
    return {'nativeStartFrame':381,'sourceStartSeconds':43.8,'fps':30,'w':608,'h':1080,'y':0,
            'segments':[{'startNativeFrame':a,'endNativeFrame':b,'fromX':x,'toX':y}for a,b,x,y in ((393,456,220,220),(456,478,220,80),(478,513,80,80),(513,541,80,220),(541,558,220,220))],
            'interpolation':'even_floor_linear_inclusive'}

def _post_review_mutable_input(name):
    """The owner permits these derivatives, never their original source clocks."""
    if name in {'research/final-edit-plan.json','src/timeline.json','src/captions.json','src/caption-pages.json','public/clips/native-continuous-v2.mp4'}:return True
    match=re.fullmatch(r'public/frames/f(\d{5})\.jpg',name)
    return bool(match and 775<=int(match[1])<=939)

def _post_review_bound_authority(run,project,folder,audit,request):
    marker=run['postReviewCorrectionRequest'];expected=ROOT/'state/post-review-correction-requests'/f'{run["id"]}.json';audit_path=folder/'post-review-correction-request-audit.json'
    for p,digest,label,maximum in ((expected,marker['requestSha256'],'Correction owner request',1024*1024),(audit_path,marker['auditSha256'],'Correction original audit',8*1024*1024)):
        raw=_owned_request_bytes(p,p.parent,maximum,label);st=p.stat()
        assert stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1 and hashlib.sha256(raw).hexdigest()==digest,'Correction request or audit changed'
    assert marker['requestPath']==str(expected) and marker['auditPath']==str(audit_path) and read(expected)==request and read(audit_path)==audit,'Correction request/audit identity differs'
    requested=datetime.fromisoformat(request['requestedAt']);expires=datetime.fromisoformat(request['expiresAt'])
    assert requested.tzinfo and expires.tzinfo and requested<=NOW()<expires<=requested+timedelta(hours=12),'Correction owner request expired'
    assert request['authorizationSha256']==sha(ROOT/'config/authorization.json') and request['settingsSha256']==sha(ROOT/'config/settings.json'),'Correction standing authority changed'
    assert run.get('productionAttempt')==run.get('repairAttempts')==1 and not any(run.get(k)for k in ('publishStartedAt','receipt','slot','repairResumeReservations','produceResumeReservation','reviewHandoffReservation','ownerCompletionReservation')),'Correction attempts or publication scope changed'
    assert not any(r.get('id')==run['id'] or r.get('projectPath')==str(project) for r in publications()),'Correction gained a publication reservation'
    assert not any((project/'publish').glob('*')) and not any((folder/'facebook-stories').glob('*')) and not (ROOT/'storage/archives'/project.name).exists(),'Correction gained upload, Story or archive evidence'
    focus,_=_owner_artist_focus();assert focus==run.get('artistFocus')==audit['originalRun'].get('artistFocus') and focus['focusSha256']==request['artistFocusSha256'],'Correction focus changed'
    assert _post_review_history(folder)==audit['historicalRecordsSha256'],'Correction rewrote original worker/review history'
    original=read(folder/'partial-repair-request-audit.json');partial_marker=run['partialRepairRequest']
    assert partial_marker==audit['originalRun']['partialRepairRequest'] and sha(folder/'partial-repair-request-audit.json')==partial_marker['auditSha256'],'Correction partial adoption audit changed'
    partial_path=ROOT/'state/partial-repair-requests'/f'{run["id"]}.json';partial_raw=_owned_request_bytes(partial_path,partial_path.parent,1024*1024,'Original partial owner request');partial=json.loads(partial_raw)
    assert partial_path.stat().st_nlink==1 and stat.S_IMODE(partial_path.stat().st_mode)==0o600 and hashlib.sha256(partial_raw).hexdigest()==partial_marker['requestSha256']==original['requestSha256'],'Correction original partial authority changed'
    selected=datetime.fromisoformat(partial['requestedAt']);expiry=datetime.fromisoformat(partial['expiresAt'])
    assert selected.tzinfo and expiry.tzinfo and selected<=NOW()<expiry<=selected+timedelta(hours=12) and partial['authorizationSha256']==request['authorizationSha256'] and partial['settingsSha256']==request['settingsSha256'],'Correction original partial authority expired or changed'
    proof,digest=_partial_throughput(project,run['id'],original['evidenceSha256'],completed_candidate_reuse=True)
    assert digest==original['throughputProofSha256'] and proof==original['throughput'],'Correction rewrote retained technical candidate proof'
    # Historical shared music was accepted by the original audited binding.
    # Recheck its identity and mode; no chmod, relinking or mutable alias is allowed.
    music=WORK/'remotion-elvis-beatles-get-back-20260919/public/source/beatles-get-back-instrumental.m4a';ledger=music.parents[2]/'research/sources.json'
    for name,digest in original['immutableInputsSha256'].items():
        p=Path(name)
        if p.is_relative_to(project) and _post_review_mutable_input(p.relative_to(project).as_posix()):continue
        assert p.is_absolute() and p==p.resolve() and p.is_file(),'Correction immutable input missing or symlinked'
        st=p.lstat();legacy=(p==music and digest=='798bfa98333c9eafce4ddbe8b129cb1b79369a31c70f4eedf8a7f8aa8df94105' and st.st_nlink==2) or (p==ledger and st.st_nlink==1)
        historical_mode=legacy and stat.S_IMODE(st.st_mode)==0o664 and st.st_gid==os.getegid()
        assert st.st_uid==os.getuid() and stat.S_ISREG(st.st_mode) and ((not st.st_mode&0o022 and st.st_nlink==1) or historical_mode) and sha(p)==digest,'Correction immutable source/audio/code changed'
    _post_review_timing(request,project,folder);assert _post_review_renderer(request,project,folder)==audit['renderer'],'Correction renderer changed'

def _post_review_validate_changes(project,audit,request):
    """Compare semantic changes against the exact failed delivery, not new claims."""
    evidence=_post_review_project_evidence(project);before=audit['evidenceSha256'];old=audit['originalJson']
    for name,digest in before.items():
        rel=Path(name).relative_to(project).as_posix();top=Path(rel).parts[0]
        protected=top in {'research','src','public'} or rel in {'scripts/render.py','package.json','package-lock.json','tsconfig.json','remotion.config.ts','qa/production-provenance.json'} or name==request['nativeWordTimingEvidence']['path']
        if protected and not _post_review_mutable_input(rel):assert evidence.get(name)==digest,'Correction changed a protected or earlier-frame input: '+rel
    for name in evidence:
        rel=Path(name).relative_to(project).as_posix()
        if Path(rel).parts[0]in {'research','src','public'}:assert name in before,'Correction added an unapproved story/source/design input'
    plan=read(project/'research/final-edit-plan.json');timeline=read(project/'src/timeline.json');prior=old['research/final-edit-plan.json']
    assert timeline==plan['shots'] and {k:v for k,v in plan.items()if k!='shots'}=={k:v for k,v in prior.items()if k!='shots'},'Correction changed story, duration, source/audio windows or claim core'
    assert len(plan['shots'])==len(prior['shots']),'Correction changed shot clocks/count'
    for shot,previous in zip(plan['shots'],prior['shots']):
        if previous['id']not in {'s08','s09'}:assert shot==previous,'Correction changed an earlier shot';continue
        assert {k:v for k,v in shot.items()if k not in {'nativeCropTrack','reason'}}=={k:v for k,v in previous.items()if k!='reason'},'Correction changed source clocks, shot IDs, ranges or style'
        assert shot.get('nativeCropTrack')==_post_review_crop_track(),'Correction crop track differs from the approved original-source reframe'
        assert isinstance(shot.get('reason'),str) and shot['reason'],'Correction must explain the actual performer reframe'
    captions=json.loads(json.dumps(old['src/captions.json']));assert [w['text'].strip().lower()for w in captions[-4:]]==['well',"that's",'me','finished.'],'Original native caption differs'
    captions.pop(-4)
    for word,(start,end),probability in zip(captions[-3:],_post_review_timing(request,project,ROOT/'runs'/POST_REVIEW_CORRECTION_RUN),_post_review_native_probabilities(request,project,ROOT/'runs'/POST_REVIEW_CORRECTION_RUN)):word.update(startMs=start,endMs=end,confidence=probability)
    assert read(project/'src/captions.json')==captions,'Correction changed stock speech or unsupported native words/style'
    pages=json.loads(json.dumps(old['src/caption-pages.json']));pages[-1].update(startMs=30620,endMs=31130,words=captions[-3:],lines=[[0,1,2]])
    assert read(project/'src/caption-pages.json')==pages,'Correction changed caption styling or earlier pages'
    draft=read(project/'output/post-draft.json');previous=old['output/post-draft.json']
    assert set(draft)==set(previous),'Correction changed metadata fields'
    for key,value in previous.items():
        if key in {'facebookDescription','youtubeDescription'}:
            replacements={value.replace('Well, that’s me finished.','That’s me finished.'),value.replace('Well, that’s me finished.','that’s me finished.')}
            assert draft[key]in replacements and draft[key]!=value,'Correction metadata must remove only the unsupported interjection'
        else:assert draft[key]==value,'Correction changed title, tags, credits or other metadata'
    frame_map=read(project/'qa/predecoded-frame-inputs.json');expected={Path(p).name:h for p,h in evidence.items()if Path(p).parent==project/'public/frames'}
    assert len(expected)==939 and set(expected)=={f'f{i:05d}.jpg'for i in range(1,940)} and frame_map.get('frameFiles')==expected and frame_map.get('frames')==939 and frame_map.get('fps')==30 and frame_map.get('sourceTimelineUnchanged')is True and frame_map.get('planSha256')==sha(project/'research/final-edit-plan.json'),'Correction frame map lacks exact unchanged source clocks and actual frame hashes'
    return evidence

def _post_review_preserve(project,folder,audit,c):
    selected={p:h for p,h in audit['evidenceSha256'].items()if Path(p).relative_to(project).parts[0]in {'qa','output','scripts'} or Path(p).relative_to(project).as_posix()in {'delivery.json','research/final-edit-plan.json','src/timeline.json','src/captions.json','src/caption-pages.json'}}
    total=sum(Path(p).stat().st_size for p in selected);budget=_require_production_disk(c,project)
    assert shutil.disk_usage(WORK).free>=budget['minimumFreeBytes']+total,'Disk cannot preserve failed delivery alongside correction reserve'
    target=folder/'post-review-correction-preserved';target.mkdir(mode=0o700)
    preserved={}
    for name,digest in selected.items():
        source=Path(name);destination=target/source.relative_to(project);destination.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        with os.fdopen(os.open(destination,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb')as dest:
            with os.fdopen(os.open(source,os.O_RDONLY|os.O_NOFOLLOW),'rb')as src:shutil.copyfileobj(src,dest,1024*1024)
            dest.flush();os.fsync(dest.fileno())
        assert destination.stat().st_nlink==1 and sha(destination)==digest,'Failed delivery preservation changed';preserved[str(destination)]=digest
    assert str(target/'output/reel.mp4')in preserved and str(target/'qa/production-review.json')in preserved,'Failed exact export/review not preserved'
    return preserved

def _post_review_preserved_matches(folder,preserved):
    target=folder/'post-review-correction-preserved';assert target==target.resolve() and target.is_dir() and not target.is_symlink(),'Unsafe preserved failed delivery directory'
    actual={};empty=hashlib.sha256(b'').hexdigest()
    for p in target.rglob('*'):
        assert not p.is_symlink(),'Preserved failed delivery symlinked'
        if p.is_dir():continue
        st=p.lstat();assert p==p.resolve() and stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1,'Preserved failed delivery ownership or aliases changed'
        assert str(p)in preserved and 0<=st.st_size<=64*1024*1024,'Preserved failed delivery size or inventory changed'
        if st.st_size==0:
            assert preserved[str(p)]==empty,'Preserved empty delivery hash changed'
            with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW),'rb')as f:
                opened=os.fstat(f.fileno());assert (opened.st_dev,opened.st_ino,opened.st_size,opened.st_mtime_ns)==(st.st_dev,st.st_ino,0,st.st_mtime_ns) and f.read(1)==b'','Preserved empty delivery changed during read'
                after=os.fstat(f.fileno());assert (after.st_size,after.st_mtime_ns,after.st_ctime_ns)==(opened.st_size,opened.st_mtime_ns,opened.st_ctime_ns),'Preserved empty delivery changed during read'
            actual[str(p)]=empty
        else:actual[str(p)]=hashlib.sha256(_owned_request_bytes(p,target,64*1024*1024,'Preserved failed delivery')).hexdigest()
    assert actual==preserved,'Preserved failed delivery changed'

def _post_review_run_matches(run,folder,phase_name,grant):
    current=read(folder/'run.json');ignored={'producerPhase','producerPhaseActive','updatedAt'}
    assert {k:v for k,v in current.items()if k not in ignored}=={k:v for k,v in run.items()if k not in ignored},'Correction worker/reviewer changed its coordinator run or reservation'
    phase=current.get('producerPhase',{})
    assert current.get('producerPhaseActive')is True and phase.get('phase')==phase_name and phase.get('runId')==run['id'] and phase.get('runStatus')=='REVIEWING' and phase.get('invocationId')==os.environ.get('INVOCATION_ID') and phase.get('serviceMainPID')==os.getpid() and type(phase.get('workerGrantSeconds'))in (int,float) and math.isclose(phase['workerGrantSeconds'],grant,rel_tol=0,abs_tol=.000001),'Correction canonical worker phase differs'

def _hold_post_review_correction(rid,error):
    run=read(ROOT/'runs'/rid/'run.json');reason=failure_text(error)
    run['postReviewCorrectionHoldReason']=reason;put(run)
    notify('post-review-correction-'+rid+'-binding-held','attention','The audited same-attempt correction is held before launch: '+reason,reports=[str(ROOT/'runs'/rid/'run.json')])
    return {'status':'POST_REVIEW_CORRECTION_HELD','runId':rid,'reason':reason,'workerStarted':False}

def _post_review_correction_locked(rid,c):
    """The existing producer consumes the unused original repair grant once."""
    assert re.fullmatch(r'[a-f0-9]{32}',os.environ.get('INVOCATION_ID','')),'Correction must run in the existing canonical producer service'
    assert rid==POST_REVIEW_CORRECTION_RUN and c['maxReviewMinutes']==20,'Correction canonical scope/review grant differs'
    folder=ROOT/'runs'/rid;run=read(folder/'run.json');marker=run['postReviewCorrectionRequest']
    assert run.get('postReviewCorrectionRequested')is True and not run.get('postReviewCorrectionReservation'),'Correction request already consumed'
    with contextlib.ExitStack()as guards:
        for name in ('publisher','archive','maintenance'):assert guards.enter_context(lock(name)),'Existing '+name+' owns correction reservation'
        expected=ROOT/'state/post-review-correction-requests'/f'{rid}.json';audit_path=folder/'post-review-correction-request-audit.json'
        assert marker['requestPath']==str(expected) and marker['auditPath']==str(audit_path),'Correction request/audit path differs'
        request_raw=_owned_request_bytes(expected,expected.parent,1024*1024,'Correction pending request');audit_raw=_owned_request_bytes(audit_path,folder,8*1024*1024,'Correction pending audit')
        for p,raw,digest in ((expected,request_raw,marker['requestSha256']),(audit_path,audit_raw,marker['auditSha256'])):assert stat.S_IMODE(p.stat().st_mode)==0o600 and p.stat().st_nlink==1 and hashlib.sha256(raw).hexdigest()==digest,'Correction pending request/audit changed'
        request=json.loads(request_raw);audit=json.loads(audit_raw)
        assert audit.get('kind')=='post_review_correction_request_audit' and audit.get('runId')==rid and audit.get('projectPath')==run['projectPath'] and audit.get('requestSha256')==marker['requestSha256'] and audit.get('normalReturn')is True and audit.get('interruptionClaimed')is False and audit.get('newProductionAttempts')==audit.get('newRepairAttempts')==0 and audit.get('publicationAuthorized')is False and audit.get('qualityExceptionUsed')is False,'Correction audit scope differs'
        current={k:v for k,v in run.items()if k not in {'postReviewCorrectionRequest','postReviewCorrectionRequested','postReviewCorrectionHoldReason','updatedAt'}}
        assert current=={k:v for k,v in audit['originalRun'].items()if k!='updatedAt'} and audit['originalRunSha256']==request['runSha256'],'Correction pending run/history changed'
        assert hashlib.sha256((json.dumps(audit['originalRun'],indent=2,ensure_ascii=False)+'\n').encode()).hexdigest()==request['runSha256'],'Correction original run audit hash differs'
        project,budget,evidence,history,renderer=_post_review_request_context(run,request,folder)
        assert evidence==audit['evidenceSha256'] and history==audit['historicalRecordsSha256'] and budget==audit['budget'] and renderer==audit['renderer'],'Correction audited inputs changed'
        _require_production_disk(c,project)
        reservation={'reservedAt':NOW().isoformat(),'requestSha256':marker['requestSha256'],'auditSha256':marker['auditSha256'],'originalGrantSeconds':2100,'elapsedRepairWorkerSeconds':budget['elapsedRepairWorkerSeconds'],'workerSeconds':budget['remainingRepairWorkerSeconds'],'productionAttempt':1,'repairAttempts':1,'normalReturn':True,'interruptionClaimed':False,'qualityExceptionUsed':False,'publicationAuthorized':False}
        run.update(status='REVIEWING',postReviewCorrectionRequested=False,postReviewCorrectionReservation=reservation,remainingPostReviewCorrectionSeconds=reservation['workerSeconds']);run.pop('postReviewCorrectionHoldReason',None);put(run)
        try:
            preserved=_post_review_preserve(project,folder,audit,c);reservation['preservedFailureSha256']=preserved;put(run)
        except Exception as error:
            reservation.update(finishedAt=NOW().isoformat(),outcome='preservation_failed');run.update(status='BLOCKED',failure=failure_text(error),remainingPostReviewCorrectionSeconds=0);put(run);return run
    prompt=(ROOT/'production/worker-prompt.md').read_text()+'\n\nAUDITED POST-REVIEW CORRECTION OF THE SAME FIRST REPAIR. This consumes ONLY the measured unused original35-minute allowance below; the earlier repair returned normally, never claim interruption or add attempts/time. All original logs/results and the exact failed export/review are preserved outside the project. NO NEW STORY, SOURCES, NARRATION, AUDIO, SOURCE CLOCKS, CAPTION DESIGN, UPLOAD OR PUBLICATION. Fix only the reviewer-held Ringo stand-up framing and unsupported native interjection.\nKeep every shot ID, start/end frame, source identity, sourceStart, originalSourceRange, preRange, mediaTrimBefore and original native windows unchanged. Add the exact nativeCropTrack below to s08/s09 (only reason text may explain the reframe); retain original static crop fields. Replace only predecoded output frames774..938 using the actual advancing original source frame; keep all earlier frame bytes. The approved track switches to Ringo at native frame393/output774/source56.9, then follows his face with the exact bounded crop. Update only the prepared native-continuous-v2 clip if required and the truthful frame input map.\nRemove only the final native Well word. Keep the three supported word text/metadata with source/export-ASR clocks30660–30720,30720–30900,30900–31080ms; last caption page30620–31130ms, lines[[0,1,2]], font64/Y1280/gold style unchanged. Stock captions stay byte/semantic unchanged. Remove only Well from the two descriptions, retaining supported That’s me finished and all credits/claims. Audio stays byte-identical.\nExecute only the exact hash-bound correction renderer command/helpers in the audit. Never invoke the old render.py or final-pipeline.py unchanged: that would rerender stale framing with the earlier slow path. Use retained assets; no downloads. Rendering/browser/ASR/QA run sequentially, concurrency1, unchanged memory cap. Fresh QA helpers may adapt to the approved new crop/caption input hashes; immutable source/design/render components cannot change. Run ALL producer checks for the new exact export, including full frame/packet decode, unchanged audio packets, source synchronization/native waveform, speech, actual moving-shot pacing, fonts/caption ink/browser rendering, style, cover and actual opened image inspections of Ringo’s rise and face through the ending. Do not claim listening or fabricate opened images/PASS. Old QA is preserved history, never current-export approval. Return READY_FOR_REVIEW only after truthful complete new-hash producer QA; the coordinator owns a fresh independent reviewer and unchanged release gate.\n'+json.dumps({'runId':rid,'projectPath':str(project),'correctionAudit':str(audit_path),'correctionAuditSha256':marker['auditSha256'],'maximumWorkerSeconds':reservation['workerSeconds'],'originalGrantSeconds':2100,'newProductionAttempts':0,'newRepairAttempts':0,'allowedOutputFrameRange':POST_REVIEW_CORRECTION_RANGE,'nativeCropTrack':_post_review_crop_track(),'rendererManifest':request['correctionRendererEvidence'],'nativeWordTimingEvidence':request['nativeWordTimingEvidence'],'preservedFailureDirectory':str(folder/'post-review-correction-preserved'),'outputResult':str(folder/'post-review-correction-result.json')},indent=2)
    prompt+='\nThe renderer ownership/deadline/archive environment is supplied by this canonical coordinator. Preserve the exact nativeWordTimingEvidence file; fresh current-export ASR must use a different filename. Do not edit any coordinator run/request/audit/reservation/history or the preserved directory.\n'
    try:
        renderer_environment={'FLS_CANONICAL_PRODUCER_OWNED':'1','FLS_CORRECTION_HARD_DEADLINE_UTC':(NOW()+timedelta(seconds=reservation['workerSeconds'])).isoformat(),'FLS_CORRECTION_ARCHIVE_DIR':str(folder/'post-review-correction-preserved')}
        previous_environment={key:os.environ.get(key)for key in renderer_environment}
        try:
            os.environ.update(renderer_environment)
            result=worker(prompt,folder/'post-review-correction-result.json',folder/'post-review-correction.log',c['model'],c['reasoningEffort'],reservation['workerSeconds']/60,ROOT/'production/worker-output.schema.json')
        finally:
            for key,value in previous_environment.items():
                if value is None:os.environ.pop(key,None)
                else:os.environ[key]=value
        _post_review_run_matches(run,folder,'post_review_correction_worker',reservation['workerSeconds'])
        _adopt_producer_phase(run);reservation['workerReturnedAt']=NOW().isoformat();run['remainingPostReviewCorrectionSeconds']=0;put(run)
        assert result.get('status')=='READY_FOR_REVIEW' and result.get('projectPath')==str(project) and result.get('blockedReasons')==[],'Correction did not finish the same reel'
        _post_review_bound_authority(run,project,folder,audit,request);_post_review_preserved_matches(folder,preserved);_post_review_validate_changes(project,audit,request)
        assert sha(project/'qa/production-review.json')==request['producerReviewSha256'],'Correction producer altered the old independent review'
        handoff=_review_handoff_evidence(project);delivery=read(project/'delivery.json');current=sha(project/'output/reel.mp4')
        assert current!=POST_REVIEW_CORRECTION_SHA and delivery.get('sha256')==result.get('videoSha256')==current and result.get('videoPath')==delivery.get('video')==str(project/'output/reel.mp4') and result.get('title')==delivery.get('title')==audit['originalRun']['title'] and result.get('durationSeconds')==delivery.get('durationSeconds')==31.3 and delivery.get('producerQAComplete')is True,'Correction producer handoff/export differs'
        reservation.update(videoSha256=current,producerHandoffEvidenceSha256=handoff);run.update(title=delivery['title'],videoSha256=current);put(run)
        review_project(run,c,review_label='post-review-correction')
        _post_review_run_matches(run,folder,'post_review_correction_review',c['maxReviewMinutes']*60)
        review=read(project/'qa/production-review.json');gate=read(project/'qa/autopilot-gate.json')
        assert review.get('status')=='PASS' and review.get('videoSha256')==current and gate.get('status')=='READY_TO_PUBLISH' and gate.get('videoSha256')==current,'Correction did not pass fresh independent review and release gate'
        refreshed=_review_handoff_evidence(project);review_paths={str(project/'qa'/name)for name in ('production-review.json','autopilot-gate.json')}
        assert {p:h for p,h in refreshed.items()if p not in review_paths}=={p:h for p,h in handoff.items()if p not in review_paths},'Correction producer handoff changed during review'
        _post_review_bound_authority(run,project,folder,audit,request);_post_review_preserved_matches(folder,preserved);_post_review_validate_changes(project,audit,request)
        reservation.update(finishedAt=NOW().isoformat(),outcome='ready',reviewSha256=sha(project/'qa/production-review.json'),gateSha256=sha(project/'qa/autopilot-gate.json'))
        run.update(status='READY',readyAt=NOW().isoformat());run.pop('failure',None);put(run)
        notify('post-review-correction-'+rid+'-ready','recovered','The same-attempt Ringo correction passed fresh independent review and awaits the canonical publisher.',reports=[str(folder/'run.json')])
    except Exception as error:
        _adopt_producer_phase(run);reservation.update(finishedAt=NOW().isoformat(),outcome='failed');run.update(status='BLOCKED',failure=failure_text(error),remainingPostReviewCorrectionSeconds=0);put(run)
        notify('post-review-correction-'+rid+'-held','attention','The one bounded post-review correction remains held: '+run['failure'],reports=[str(folder/'run.json')])
    return run

def _active_post_review_correction_within_deadline(run,active_phase,now,c):
    try:
        phase=run['producerPhase'];reservation=run['postReviewCorrectionReservation'];grant=phase['workerGrantSeconds']
        if run.get('id')!=POST_REVIEW_CORRECTION_RUN or run.get('status')!='REVIEWING' or run.get('producerPhaseActive')is not True or phase!=active_phase or phase.get('runId')!=run['id'] or phase.get('runStatus')!='REVIEWING' or not re.fullmatch(r'[a-f0-9]{32}',phase.get('invocationId','')) or type(phase.get('serviceMainPID'))is not int or phase['serviceMainPID']<=0 or reservation.get('finishedAt'):return False
        if any(type(run.get(k))is not int or run[k]!=1 for k in ('productionAttempt','repairAttempts')) or reservation.get('originalGrantSeconds')!=2100 or reservation.get('interruptionClaimed')is not False or reservation.get('qualityExceptionUsed')is not False or reservation.get('publicationAuthorized')is not False:return False
        worker_seconds=reservation['workerSeconds'];elapsed=reservation['elapsedRepairWorkerSeconds']
        if type(worker_seconds)is not int or not 0<worker_seconds<2100 or type(elapsed)not in (int,float) or not math.isfinite(elapsed) or worker_seconds!=math.floor(2100-elapsed):return False
        if phase['phase']=='post_review_correction_worker':
            if type(grant)not in (int,float) or not math.isfinite(grant) or not math.isclose(grant,worker_seconds,rel_tol=0,abs_tol=.000001) or reservation.get('workerReturnedAt') or run.get('remainingPostReviewCorrectionSeconds')!=worker_seconds:return False
        elif phase['phase']=='post_review_correction_review':
            if grant!=c['maxReviewMinutes']*60 or not reservation.get('workerReturnedAt') or run.get('remainingPostReviewCorrectionSeconds')!=0:return False
        else:return False
        reserved=datetime.fromisoformat(reservation['reservedAt']);started=datetime.fromisoformat(phase['phaseStartedAt'])
        return reserved.tzinfo is not None and started.tzinfo is not None and reserved<=started<=now<started+timedelta(seconds=grant)
    except (KeyError,TypeError,ValueError,OverflowError):return False

POST_REVIEW_CORRECTION_REVIEW_SHA='8e21a7185a2dc365e6709f7d53ee3c88c22deb03bf19ae25a3ea3175c0a90c63'
POST_REVIEW_CORRECTION_REVIEW_INSTRUCTION='bro just post it this is taking a lot of time'
POST_REVIEW_PRESERVATION_FAILURE='Preserved failed delivery exceeds its size bound or is empty'

def _post_review_json_sha(value):
    return hashlib.sha256((json.dumps(value,indent=2,ensure_ascii=False)+'\n').encode()).hexdigest()

def _post_review_correction_handoff(project):
    project=Path(project);assert project==WORK/PARTIAL_REPAIR_PROJECTS[POST_REVIEW_CORRECTION_RUN],'Correction handoff project differs'
    delivery=read(project/'delivery.json')
    assert delivery.get('project')==project.name and delivery.get('video')==str(project/'output/reel.mp4') and delivery.get('cover')==str(project/'output/cover.jpg') and delivery.get('sha256')==POST_REVIEW_CORRECTION_REVIEW_SHA and delivery.get('producerQAComplete')is True,'Correction handoff exact project/files/hash differs'
    assert 'projectPath'not in delivery or delivery['projectPath']==str(project),'Correction handoff has conflicting project identity'
    return _review_handoff_evidence(project,_post_correction_project_name=True)

def _post_review_correction_review_context(run,request,folder):
    project=Path(run['projectPath']);rid=run['id'];keys={'schemaVersion','kind','authorized','runId','projectPath','exactUserInstruction','requestedAt','expiresAt','runSha256','correctionRequestSha256','correctionAuditSha256','correctionReservationSha256','correctionResultSha256','correctionLogSha256','videoSha256','handoffEvidenceSha256','authorizationSha256','settingsSha256','maximumReviews','maximumReviewSeconds','allowProduction','allowRender','allowPublication','qualityExceptionUsed','requiresIndependentReview'}
    assert set(request)==keys and type(request.get('schemaVersion'))is int and request['schemaVersion']==1 and request.get('kind')=='owner_post_review_correction_review' and request.get('authorized')is True,'Unsupported correction review-only request'
    assert rid==request.get('runId')==POST_REVIEW_CORRECTION_RUN and project==WORK/PARTIAL_REPAIR_PROJECTS[rid] and request.get('projectPath')==str(project) and request.get('exactUserInstruction')==POST_REVIEW_CORRECTION_REVIEW_INSTRUCTION,'Correction review-only owner/run scope differs'
    assert type(request.get('maximumReviews'))is int and request['maximumReviews']==1 and type(request.get('maximumReviewSeconds'))is int and request['maximumReviewSeconds']==1200 and request.get('requiresIndependentReview')is True and all(request.get(k)is False for k in ('allowProduction','allowRender','allowPublication','qualityExceptionUsed')),'Correction review-only cannot add producer time or release authority'
    assert run.get('status')=='BLOCKED' and run.get('failure')==POST_REVIEW_PRESERVATION_FAILURE and run.get('producerPhaseActive')is False and run.get('postReviewCorrectionRequested')is False and run.get('remainingPostReviewCorrectionSeconds')==0 and run.get('videoSha256')==POST_REVIEW_CORRECTION_SHA,'Correction review-only requires the exact local preservation hold'
    assert not run.get('postReviewCorrectionReviewReservation') and not any(run.get(k)for k in ('repairRequested','repairResumeRequested','reviewHandoffRequested','ownerCompletionRequested','produceResumeRequested','producerServiceExit','slot','publishStartedAt','receipt')),'Correction review-only conflicts with another recovery/publication'
    phase=run.get('producerPhase',{});reservation=run.get('postReviewCorrectionReservation',{})
    assert phase.get('phase')=='post_review_correction_worker' and phase.get('runId')==rid and phase.get('runStatus')=='REVIEWING' and re.fullmatch(r'[a-f0-9]{32}',phase.get('invocationId','')) and type(phase.get('serviceMainPID'))is int and phase['serviceMainPID']>0 and phase.get('workerGrantSeconds')==reservation.get('workerSeconds')==1513,'Correction review-only original completed phase differs'
    assert reservation.get('outcome')=='failed' and reservation.get('finishedAt') and reservation.get('workerReturnedAt') and reservation.get('normalReturn')is True and reservation.get('interruptionClaimed')is False and reservation.get('originalGrantSeconds')==2100 and reservation.get('productionAttempt')==reservation.get('repairAttempts')==1 and reservation.get('qualityExceptionUsed')is False and reservation.get('publicationAuthorized')is False and _post_review_json_sha(reservation)==request['correctionReservationSha256'],'Correction review-only changed the consumed failed reservation'
    started=datetime.fromisoformat(phase['phaseStartedAt']);returned=datetime.fromisoformat(reservation['workerReturnedAt']);finished=datetime.fromisoformat(reservation['finishedAt'])
    assert all(t.tzinfo for t in (started,returned,finished)) and started<=returned<=finished<=NOW() and returned<=started+timedelta(seconds=1513),'Correction producer did not return within its actual allowance'
    marker=run['postReviewCorrectionRequest'];audit=read(marker['auditPath']);owner=read(marker['requestPath'])
    assert request['correctionRequestSha256']==marker['requestSha256'] and request['correctionAuditSha256']==marker['auditSha256'],'Correction original owner/audit differs'
    requested=datetime.fromisoformat(request['requestedAt']);expires=datetime.fromisoformat(request['expiresAt'])
    assert requested.tzinfo and expires.tzinfo and finished<=requested<=NOW()<expires<=requested+timedelta(hours=12) and expires<=datetime.fromisoformat(owner['expiresAt']),'Correction review-only authority expired or renews original scope'
    assert request['settingsSha256']==sha(ROOT/'config/settings.json') and request['authorizationSha256']==sha(ROOT/'config/authorization.json'),'Correction review-only standing authority changed'
    result_path=folder/'post-review-correction-result.json';log_path=folder/'post-review-correction.log'
    for path,digest in ((result_path,request['correctionResultSha256']),(log_path,request['correctionLogSha256'])):
        raw=_owned_request_bytes(path,folder,32*1024*1024,'Normally completed correction record');assert path.stat().st_nlink==1 and hashlib.sha256(raw).hexdigest()==digest,'Normally completed correction records changed'
    result=read(result_path);delivery=read(project/'delivery.json')
    assert result.get('status')=='READY_FOR_REVIEW' and result.get('blockedReasons')==[] and result.get('projectPath')==str(project) and result.get('videoPath')==str(project/'output/reel.mp4') and result.get('videoSha256')==request['videoSha256']==POST_REVIEW_CORRECTION_REVIEW_SHA and result.get('durationSeconds')==delivery.get('durationSeconds')==31.3 and result.get('title')==delivery.get('title')==run['title'],'Correction review-only saved producer handoff differs'
    assert not any((folder/name).exists() or (folder/name).is_symlink()for name in ('reviewer-post-review-correction-result.json','reviewer-post-review-correction-recovery-result.json','post-review-correction-review-reservation.json')),'Correction independent review already started or consumed'
    assert not any(r.get('status')in {'PRODUCING','REVIEWING'} or r.get('producerPhaseActive')is True for r in runs()),'Another canonical producer remains active'
    _post_review_bound_authority(run,project,folder,audit,owner);_post_review_preserved_matches(folder,reservation['preservedFailureSha256']);_post_review_validate_changes(project,audit,owner)
    assert sha(project/'qa/production-review.json')==owner['producerReviewSha256'],'Correction old independent review changed before recovery'
    evidence=_post_review_correction_handoff(project);assert evidence==request['handoffEvidenceSha256'],'Correction review-only full current handoff changed'
    _blocked_project_process_snapshot(project,run)
    return project,audit,owner,evidence

def request_post_review_correction_review(rid,request_path):
    c=assert_enabled();assert rid==POST_REVIEW_CORRECTION_RUN,'Unsupported correction review-only run'
    expected=ROOT/'state/post-review-correction-review-requests'/f'{rid}.json';assert request_path and Path(request_path)==expected,'Registered correction review-only request required'
    with contextlib.ExitStack()as guards:
        for name in ('producer','publisher','archive','maintenance'):assert guards.enter_context(lock(name)),'Existing '+name+' owns correction review-only binding'
        raw=_owned_request_bytes(expected,expected.parent,2*1024*1024,'Correction review-only request');assert stat.S_IMODE(expected.stat().st_mode)==0o600 and expected.stat().st_nlink==1,'Correction review-only request must be private and singly linked'
        request=json.loads(raw);folder=ROOT/'runs'/rid;run_path=folder/'run.json';run_raw=_owned_request_bytes(run_path,folder,1024*1024,'Correction review-only blocked run');run=json.loads(run_raw)
        assert hashlib.sha256(run_raw).hexdigest()==request['runSha256'] and not any(run.get(k)for k in ('postReviewCorrectionReviewRequest','postReviewCorrectionReviewRequested','postReviewCorrectionReviewReservation')),'Correction review-only run changed or request replayed'
        project,original,owner,evidence=_post_review_correction_review_context(run,request,folder);_require_production_disk(c,project)
        audit_path=folder/'post-review-correction-review-request-audit.json'
        audit={'schemaVersion':1,'kind':'post_review_correction_review_request_audit','runId':rid,'projectPath':str(project),'at':NOW().isoformat(),'requestPath':str(expected),'requestSha256':hashlib.sha256(raw).hexdigest(),'originalRun':run,'originalRunSha256':request['runSha256'],'correctionReservationSha256':request['correctionReservationSha256'],'correctionResultSha256':request['correctionResultSha256'],'correctionLogSha256':request['correctionLogSha256'],'handoffEvidenceSha256':evidence,'producerWorkers':0,'renderWorkers':0,'newRepairAttempts':0,'newProductionAttempts':0,'publicationAuthorized':False,'qualityExceptionUsed':False}
        assert run_path.read_bytes()==run_raw and expected.read_bytes()==raw,'Correction review-only inputs changed before audit'
        encoded=(json.dumps(audit,indent=2,ensure_ascii=False)+'\n').encode()
        with os.fdopen(os.open(audit_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb')as f:f.write(encoded);f.flush();os.fsync(f.fileno())
        run.update(postReviewCorrectionReviewRequest={'requestPath':str(expected),'requestSha256':hashlib.sha256(raw).hexdigest(),'auditPath':str(audit_path),'auditSha256':hashlib.sha256(encoded).hexdigest()},postReviewCorrectionReviewRequested=True);put(run)
        return {'status':'POST_REVIEW_CORRECTION_REVIEW_QUEUED','runId':rid,'producerWorkerStarted':False,'renderWorkerStarted':False,'newRepairAttempts':0,'newProductionAttempts':0,'publicationAuthorized':False}

def _post_review_correction_review_locked(rid,c):
    assert rid==POST_REVIEW_CORRECTION_RUN and re.fullmatch(r'[a-f0-9]{32}',os.environ.get('INVOCATION_ID','')) and c['maxReviewMinutes']==20,'Correction review-only must use the canonical producer and original review allowance'
    folder=ROOT/'runs'/rid;run=read(folder/'run.json');marker=run['postReviewCorrectionReviewRequest'];expected=ROOT/'state/post-review-correction-review-requests'/f'{rid}.json';audit_path=folder/'post-review-correction-review-request-audit.json'
    assert run.get('postReviewCorrectionReviewRequested')is True and marker['requestPath']==str(expected) and marker['auditPath']==str(audit_path),'Correction review-only pending scope differs'
    with contextlib.ExitStack()as guards:
        for name in ('publisher','archive','maintenance'):assert guards.enter_context(lock(name)),'Existing '+name+' owns correction review-only reservation'
        for p,digest in ((expected,marker['requestSha256']),(audit_path,marker['auditSha256'])):
            raw=_owned_request_bytes(p,p.parent,2*1024*1024,'Correction review-only bound authority');assert stat.S_IMODE(p.stat().st_mode)==0o600 and p.stat().st_nlink==1 and hashlib.sha256(raw).hexdigest()==digest,'Correction review-only request/audit changed'
        request=read(expected);audit=read(audit_path)
        current={k:v for k,v in run.items()if k not in {'postReviewCorrectionReviewRequest','postReviewCorrectionReviewRequested','postReviewCorrectionReviewHoldReason','updatedAt'}}
        assert current=={k:v for k,v in audit['originalRun'].items()if k!='updatedAt'} and _post_review_json_sha(audit['originalRun'])==audit['originalRunSha256']==request['runSha256'] and audit.get('kind')=='post_review_correction_review_request_audit' and audit.get('runId')==rid and audit.get('projectPath')==run['projectPath'] and audit.get('requestSha256')==marker['requestSha256'] and all(audit.get(k)==0 for k in ('producerWorkers','renderWorkers','newRepairAttempts','newProductionAttempts')) and audit.get('publicationAuthorized')is False and audit.get('qualityExceptionUsed')is False,'Correction review-only audit/original run changed'
        project,original,owner,handoff=_post_review_correction_review_context(run,request,folder);assert handoff==audit['handoffEvidenceSha256'],'Correction review-only audited handoff changed'
        _require_production_disk(c,project);failed_reservation=dict(run['postReviewCorrectionReservation'])
        reservation={'reservedAt':NOW().isoformat(),'requestSha256':marker['requestSha256'],'auditSha256':marker['auditSha256'],'videoSha256':POST_REVIEW_CORRECTION_REVIEW_SHA,'maximumReviewSeconds':1200,'producerWorkers':0,'renderWorkers':0,'newRepairAttempts':0,'newProductionAttempts':0,'publicationAuthorized':False,'qualityExceptionUsed':False,'originalFailedReservationSha256':request['correctionReservationSha256'],'handoffEvidenceSha256':handoff}
        run.update(status='REVIEWING',postReviewCorrectionReviewRequested=False,postReviewCorrectionReviewReservation=reservation,videoSha256=POST_REVIEW_CORRECTION_REVIEW_SHA);run.pop('postReviewCorrectionReviewHoldReason',None);put(run)
    try:
        review_project(run,c,review_label='post-review-correction-recovery');_post_review_run_matches(run,folder,'post_review_correction_recovery_review',1200)
        assert run['postReviewCorrectionReservation']==failed_reservation and _post_review_json_sha(failed_reservation)==request['correctionReservationSha256'],'Review-only recovery rewrote the failed correction reservation'
        assert sha(expected)==marker['requestSha256'] and sha(audit_path)==marker['auditSha256'] and NOW()<datetime.fromisoformat(request['expiresAt']) and sha(folder/'post-review-correction-result.json')==request['correctionResultSha256'] and sha(folder/'post-review-correction.log')==request['correctionLogSha256'],'Correction review-only authority/result/log changed during review'
        _post_review_bound_authority(run,project,folder,original,owner);_post_review_preserved_matches(folder,failed_reservation['preservedFailureSha256']);_post_review_validate_changes(project,original,owner)
        refreshed=_post_review_correction_handoff(project);review_paths={str(project/'qa'/name)for name in ('production-review.json','autopilot-gate.json')}
        assert {p:h for p,h in refreshed.items()if p not in review_paths}=={p:h for p,h in handoff.items()if p not in review_paths},'Correction producer handoff changed during independent review'
        review=read(project/'qa/production-review.json');gate=read(project/'qa/autopilot-gate.json')
        assert review.get('status')=='PASS' and review.get('videoSha256')==POST_REVIEW_CORRECTION_REVIEW_SHA and gate.get('status')=='READY_TO_PUBLISH' and gate.get('videoSha256')==POST_REVIEW_CORRECTION_REVIEW_SHA,'Correction recovery did not pass fresh independent review and release gate'
        reservation.update(finishedAt=NOW().isoformat(),outcome='ready',reviewSha256=sha(project/'qa/production-review.json'),gateSha256=sha(project/'qa/autopilot-gate.json'));run.update(status='READY',readyAt=NOW().isoformat());run.pop('failure',None);put(run)
    except Exception as error:
        _adopt_producer_phase(run);reservation.update(finishedAt=NOW().isoformat(),outcome='failed');run.update(status='BLOCKED',failure=failure_text(error));put(run)
        notify('post-review-correction-review-'+rid+'-held','attention','The one fresh correction review remains held: '+run['failure'],reports=[str(folder/'run.json')])
    return run

def _active_post_review_correction_review(run,active_phase,now,c):
    try:
        phase=run['producerPhase'];r=run['postReviewCorrectionReviewReservation']
        if run.get('id')!=POST_REVIEW_CORRECTION_RUN or run.get('status')!='REVIEWING' or run.get('producerPhaseActive')is not True or phase!=active_phase or phase.get('phase')!='post_review_correction_recovery_review' or phase.get('runId')!=run['id'] or phase.get('runStatus')!='REVIEWING' or not re.fullmatch(r'[a-f0-9]{32}',phase.get('invocationId','')) or type(phase.get('serviceMainPID'))is not int or phase['serviceMainPID']<=0 or phase.get('workerGrantSeconds')!=1200 or r.get('maximumReviewSeconds')!=1200 or c['maxReviewMinutes']!=20 or r.get('finishedAt'):return False
        if any(type(run.get(k))is not int or run[k]!=1 for k in ('productionAttempt','repairAttempts')) or any(r.get(k)!=0 for k in ('producerWorkers','renderWorkers','newRepairAttempts','newProductionAttempts')) or r.get('publicationAuthorized')is not False or r.get('qualityExceptionUsed')is not False or _post_review_json_sha(run['postReviewCorrectionReservation'])!=r['originalFailedReservationSha256']:return False
        reserved=datetime.fromisoformat(r['reservedAt']);started=datetime.fromisoformat(phase['phaseStartedAt'])
        return reserved.tzinfo is not None and started.tzinfo is not None and reserved<=started<=now<started+timedelta(seconds=1200)
    except (KeyError,TypeError,ValueError,OverflowError):return False

OWNER_COMPLETION_RUN='20261007T111501Z'
OWNER_COMPLETION_INSTRUCTION='post it man why taking so much time'
OWNER_COMPLETION_VIDEO_SHA='87ca3148d54257a84807d12d81cf103643fd106b5c4ad71f7ea4f282b08867e7'
OWNER_COMPLETION_OLD_VIDEO_SHA='4bb8f410b60ffface455ea401967cc7e2fe5c57f3063a4042c7ad13079d30d2a'
OWNER_COMPLETION_SECONDS=45*60
OWNER_COMPLETION_ASSEMBLY_SHA='edf15d81bfd2e8c5a55faac940ead8be046aea4a55b0d51914bd45055894378c'

def _owner_completion_immutable_inputs(project):
    """Story, composition, audio and original rendering inputs stay fixed."""
    project=Path(project);bound={}
    def add(p):
        p=Path(p);p=p if p.is_absolute() else project/p
        assert p==p.resolve() and p.is_relative_to(WORK) and p.is_file(),'Unsafe owner completion input'
        st=p.stat();assert stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and not st.st_mode&0o022,'Unprotected owner completion input'
        bound[str(p)]=sha(p)
    for relative in ('research/source-map.json','research/source-map-visual-revision.json','research/sources.json',
                     'research/final-edit-plan.json','research/novelty.json','research/autopilot-topic.json',
                     'output/reel-before-arrival-repair.mp4','qa/arrival-test.mp4','qa/arrival-test-inputs.json','scripts/assemble-arrival-repair.py'):
        add(relative)
    for relative in ('src','public'):
        for p in sorted((project/relative).rglob('*')):
            assert not p.is_symlink(),'Owner completion cannot borrow symlinked inputs'
            if p.is_file():add(p)
    for source in read(project/'research/sources.json')['sources']:add(source['file'])
    assert bound[str(project/'output/reel-before-arrival-repair.mp4')]==OWNER_COMPLETION_OLD_VIDEO_SHA,'Earlier playable input changed'
    assert bound[str(project/'scripts/assemble-arrival-repair.py')]==OWNER_COMPLETION_ASSEMBLY_SHA,'Pre-audited timestamp assembly recipe changed'
    return bound

def _owner_completion_request(path,run,project):
    expected=ROOT/'state/owner-completion-requests'/f'{OWNER_COMPLETION_RUN}.json'
    assert Path(path)==expected,'Owner completion uses only its registered request path'
    raw=_owned_request_bytes(expected,expected.parent,1024*1024,'Owner completion request')
    info=expected.stat();assert stat.S_IMODE(info.st_mode)==0o600 and info.st_nlink==1,'Owner completion request must be private and singly linked'
    request=json.loads(raw)
    keys={'schemaVersion','kind','authorized','runId','projectPath','exactUserInstruction','requestedAt','expiresAt',
          'runSha256','repairResultSha256','deliverySha256','videoSha256','evidenceSha256','immutableInputsSha256',
          'settingsSha256','authorizationSha256','artistFocusSha256','historicalRecordsSha256','maximumCompletions','maximumWorkerSeconds',
          'allowNewTopic','allowPublication','qualityExceptionUsed'}
    assert isinstance(request,dict) and set(request)==keys,'Owner completion request fields differ'
    assert type(request['schemaVersion'])is int and request['schemaVersion']==1 and request['kind']=='owner_same_project_completion','Unsupported owner completion request'
    assert request['authorized']is True and request['runId']==OWNER_COMPLETION_RUN and request['projectPath']==str(project) and request['exactUserInstruction']==OWNER_COMPLETION_INSTRUCTION,'Exact owner completion scope differs'
    assert type(request['maximumCompletions'])is int and request['maximumCompletions']==1 and type(request['maximumWorkerSeconds'])is int and request['maximumWorkerSeconds']==OWNER_COMPLETION_SECONDS,'Owner completion cannot expand its one bounded allowance'
    assert request['allowNewTopic']is False and request['allowPublication']is False and request['qualityExceptionUsed']is False,'Completion cannot waive quality or grant publication'
    requested=datetime.fromisoformat(request['requestedAt'].replace('Z','+00:00'));expires=datetime.fromisoformat(request['expiresAt'].replace('Z','+00:00'))
    assert requested.tzinfo is not None and expires.tzinfo is not None and requested<=NOW()<expires<=requested+timedelta(hours=12),'Owner completion request is stale or invalid'
    for key in ('runSha256','repairResultSha256','deliverySha256','videoSha256','settingsSha256','authorizationSha256','artistFocusSha256'):
        assert isinstance(request[key],str) and re.fullmatch(r'[a-f0-9]{64}',request[key]),'Invalid owner completion hash: '+key
    assert request['videoSha256']==OWNER_COMPLETION_VIDEO_SHA,'Owner completion is restricted to the current Ringo failure'
    assert request['settingsSha256']==sha(ROOT/'config/settings.json') and request['authorizationSha256']==sha(ROOT/'config/authorization.json'),'Owner completion settings or authorization changed'
    focus,_=_owner_artist_focus()
    assert focus and focus.get('artist')=='The Beatles' and run.get('artistFocus')==focus and request['artistFocusSha256']==focus['focusSha256'],'Owner completion artist scope changed'
    _check_requested_artist({'artistFocus':focus},project)
    return request,raw

def _owner_completion_scope(run,project,folder):
    assert run['id']==OWNER_COMPLETION_RUN and project.name=='remotion-auto-beatles-ringo-elvis-shake-'+OWNER_COMPLETION_RUN,'Unsupported owner completion project'
    assert type(run.get('productionAttempt'))is int and run['productionAttempt']==1 and type(run.get('repairAttempts'))is int and run['repairAttempts']==1,'Original production and repair counts must remain one'
    assert run.get('videoSha256')==OWNER_COMPLETION_OLD_VIDEO_SHA,'Original coordinator export binding changed'
    assert run.get('failure')=='Repair did not finish the same reel','Completion requires the normally returned repair failure, not a simulated interruption'
    assert run.get('producerPhaseActive')is False,'A producer still owns this reel'
    assert not any(run.get(k) for k in ('produceResumeRequested','repairRequested','repairResumeRequested','reviewHandoffRequested',
                                     'produceResumeReservation','repairResumeReservations','reviewHandoffReservation','producerServiceExit')),'Resolve a different existing recovery first'
    assert not any(r.get('status') in {'PRODUCING','REVIEWING'} for r in runs()),'Another worker remains active'
    result_path=folder/'repair-result.json';result_raw=_owned_request_bytes(result_path,folder,32*1024,'Returned repair result');result=json.loads(result_raw)
    assert result.get('status')=='BLOCKED' and result.get('projectPath')==str(project) and result.get('videoSha256')==OWNER_COMPLETION_VIDEO_SHA,'Completion requires the exact normally returned BLOCKED repair'
    reasons=result.get('blockedReasons');assert isinstance(reasons,list) and any(str(v).startswith('EXPORT_TIMESTAMP_FAILURE:') for v in reasons) and any(str(v).startswith('PRODUCER_QA_INCOMPLETE:') for v in reasons),'The registered technical failure differs'
    phase=run.get('producerPhase',{});assert phase.get('phase')=='repair_worker' and phase.get('runId')==run['id'],'The stopped original repair phase differs'
    assert not any((project/'publish').glob('*')) and not any((folder/'facebook-stories').glob('*')),'Existing publication or Story preparation requires reconciliation'
    archive=ROOT/'storage/archives'/project.name
    assert not archive.exists() and not archive.is_symlink() and not any(folder.glob('*archive*')),'Existing project archive requires reconciliation'
    evidence=_blocked_project_evidence(project);delivery=read(project/'delivery.json')
    assert result.get('videoPath')==delivery['video']==str(project/'output/reel.mp4') and result['videoSha256']==delivery['sha256'] and result.get('title')==delivery['title'] and result.get('durationSeconds')==delivery['durationSeconds'],'Normal repair and blocked delivery differ'
    for name in ('output/reel.mp4','output/reel-before-arrival-repair.mp4'):
        assert (project/name).stat().st_nlink==1,'Retained export must not share a writable inode'
    return result_raw,evidence,_owner_completion_immutable_inputs(project)

def _owner_completion_history(folder):
    bound={}
    for name in ('producer-result.json','producer.log','producer-prompt.md','repair-result.json','repair.log','blocked-project-adoption-audit.json'):
        p=Path(folder)/name
        raw=_owned_request_bytes(p,folder,32*1024*1024,'Historical producer record')
        bound[str(p)]=hashlib.sha256(raw).hexdigest()
    return bound

def request_owner_completion(run_id,request_path):
    """Audit one explicit owner completion; never launch or publish here."""
    c=assert_enabled();assert run_id==OWNER_COMPLETION_RUN,'Unsupported owner completion run'
    assert type(c.get('maxReviewMinutes'))is int and 0<c['maxReviewMinutes']<=20,'Owner completion review cannot exceed20 minutes'
    with contextlib.ExitStack() as stack:
        for name in ('producer','publisher','archive','maintenance'):
            assert stack.enter_context(lock(name)),'Existing '+name+' owns the workflow'
        run,project,folder=_unpublished_repair_run(run_id);run_path=folder/'run.json'
        run_raw=_owned_request_bytes(run_path,folder,256*1024,'Owner completion run')
        assert not any(k in run for k in ('ownerCompletionRequest','ownerCompletionRequested','ownerCompletionAttempts','ownerCompletionReservation')),'Owner completion was already requested or consumed'
        assert not any(folder.glob('*owner-completion*')),'Existing completion sidecars require reconciliation'
        backup=project/'output/reel-before-owner-completion.mp4';assert not backup.exists() and not backup.is_symlink(),'Existing completion export requires reconciliation'
        request,raw=_owner_completion_request(request_path,run,project)
        assert request['runSha256']==hashlib.sha256(run_raw).hexdigest(),'Blocked run changed'
        result_raw,evidence,immutable=_owner_completion_scope(run,project,folder)
        assert request['repairResultSha256']==hashlib.sha256(result_raw).hexdigest() and request['deliverySha256']==evidence[str(project/'delivery.json')],'Repair result or delivery changed'
        historical=_owner_completion_history(folder)
        assert request['evidenceSha256']==evidence and request['immutableInputsSha256']==immutable and request['historicalRecordsSha256']==historical,'Owner completion evidence changed'
        disk=_require_production_disk(c,project);processes=_blocked_project_process_snapshot(project,run)
        audit=folder/'owner-completion-request-audit.json';assert not audit.exists() and not audit.is_symlink(),'Owner completion was already audited; reconcile it instead of replaying'
        assert run_path.read_bytes()==run_raw and (folder/'repair-result.json').read_bytes()==result_raw and Path(request_path).read_bytes()==raw and _blocked_project_evidence(project)==evidence,'Completion inputs changed before its audit'
        _require_production_disk(c,project);_blocked_project_process_snapshot(project,run)
        at=NOW().isoformat();proof={'schemaVersion':1,'kind':'owner_completion_request_audit','runId':run_id,'projectPath':str(project),'at':at,
              'requestPath':str(request_path),'requestSha256':hashlib.sha256(raw).hexdigest(),'exactUserInstruction':request['exactUserInstruction'],
              'originalRun':run,'originalRunSha256':hashlib.sha256(run_raw).hexdigest(),'repairResultSha256':request['repairResultSha256'],
              'evidenceSha256':evidence,'immutableInputsSha256':immutable,'historicalRecordsSha256':historical,'disk':disk,'stoppedProcessEvidence':processes,
              'producerQAComplete':False,'qualityExceptionUsed':False,'newProductionAttempts':0,'newAutomaticRepairAttempts':0,
              'networkActions':0,'apiMutations':0,'publicationAuthorizedByCompletion':False}
        encoded=(json.dumps(proof,indent=2,ensure_ascii=False)+'\n').encode()
        with os.fdopen(os.open(audit,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb')as f:f.write(encoded);f.flush();os.fsync(f.fileno())
        marker={'requestPath':str(request_path),'requestSha256':hashlib.sha256(raw).hexdigest(),'auditPath':str(audit),
                'auditSha256':hashlib.sha256(encoded).hexdigest(),'requestedAt':at,'maximumCompletions':1}
        run.update(ownerCompletionRequest=marker,ownerCompletionRequested=True);put(run)
        return {'status':'OWNER_COMPLETION_PENDING','runId':run_id,'audit':str(audit),'workerStarted':False,'qualityExceptionUsed':False,'publicationAuthorizedByCompletion':False}

def _hold_owner_completion_request(rid,error):
    run=read(ROOT/'runs'/rid/'run.json');reason=failure_text(error)
    if run.get('status')=='BLOCKED' and run.get('ownerCompletionRequested')is True:
        run['ownerCompletionHoldReason']=reason;put(run)
    notify('owner-completion-request-'+rid,'attention','Owner-requested same-project completion held before launch: '+reason,reports=[str(ROOT/'runs'/rid/'run.json')])
    return run

def _owner_completion_locked(rid,c):
    """Existing producer service consumes a single separate owner completion."""
    invocation=os.environ.get('INVOCATION_ID','')
    assert re.fullmatch(r'[a-f0-9]{32}',invocation),'Owner completion must run in the existing tracked producer service'
    assert type(c.get('maxReviewMinutes'))is int and 0<c['maxReviewMinutes']<=20,'Owner completion review cannot exceed20 minutes'
    run,project,folder=_unpublished_repair_run(rid)
    assert run.get('ownerCompletionRequested')is True and not run.get('ownerCompletionAttempts') and not run.get('ownerCompletionReservation'),'Owner completion is not a fresh pending request'
    with contextlib.ExitStack() as stack:
        for name in ('publisher','archive','maintenance'):
            assert stack.enter_context(lock(name)),'Existing '+name+' owns the workflow'
        marker=run['ownerCompletionRequest'];request,raw=_owner_completion_request(marker['requestPath'],run,project)
        assert marker['requestSha256']==hashlib.sha256(raw).hexdigest(),'Owner completion request changed after audit'
        expected_audit=folder/'owner-completion-request-audit.json';assert marker['auditPath']==str(expected_audit),'Completion audit path differs'
        audit_raw=_owned_request_bytes(expected_audit,folder,2*1024*1024,'Owner completion audit')
        info=expected_audit.stat();assert stat.S_IMODE(info.st_mode)==0o600 and info.st_nlink==1,'Completion audit must remain private and singly linked'
        assert hashlib.sha256(audit_raw).hexdigest()==marker['auditSha256'],'Completion audit changed'
        audit=json.loads(audit_raw)
        assert audit.get('kind')=='owner_completion_request_audit' and audit.get('runId')==rid and audit.get('projectPath')==str(project) and audit.get('requestSha256')==marker['requestSha256'] and audit.get('qualityExceptionUsed')is False and audit.get('publicationAuthorizedByCompletion')is False,'Completion audit scope differs'
        original=audit['originalRun'];current={k:v for k,v in run.items() if k not in {'ownerCompletionRequest','ownerCompletionRequested','ownerCompletionHoldReason','updatedAt'}}
        assert current=={k:v for k,v in original.items() if k!='updatedAt'} and request['runSha256']==audit['originalRunSha256'],'Pending run changed after owner completion audit'
        result_raw,evidence,immutable=_owner_completion_scope(run,project,folder)
        assert request['repairResultSha256']==hashlib.sha256(result_raw).hexdigest() and request['evidenceSha256']==audit['evidenceSha256']==evidence and request['immutableInputsSha256']==audit['immutableInputsSha256']==immutable,'Audited completion artifacts changed'
        historical=_owner_completion_history(folder)
        assert request['historicalRecordsSha256']==audit['historicalRecordsSha256']==historical,'Historical producer records changed after audit'
        _require_production_disk(c,project);_blocked_project_process_snapshot(project,run)
        backup=project/'output/reel-before-owner-completion.mp4';assert not backup.exists() and not backup.is_symlink(),'Completion backup already exists; reconcile instead of repeating'
        reservation={'reservedAt':NOW().isoformat(),'requestSha256':marker['requestSha256'],'auditSha256':marker['auditSha256'],
                     'maximumWorkerSeconds':OWNER_COMPLETION_SECONDS,'videoSha256':OWNER_COMPLETION_VIDEO_SHA,
                     'immutableInputsSha256':immutable,'historicalRecordsSha256':historical,'repairAttemptsPreserved':1,'productionAttemptPreserved':1,
                     'qualityExceptionUsed':False,'publicationAuthorizedByCompletion':False}
        run.update(status='REVIEWING',ownerCompletionRequested=False,ownerCompletionAttempts=1,ownerCompletionReservation=reservation)
        run.pop('ownerCompletionHoldReason',None);put(run) # Durable before any project mutation or worker launch.
        try:
            with os.fdopen(os.open(backup,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb')as dest:
                with os.fdopen(os.open(project/'output/reel.mp4',os.O_RDONLY|os.O_NOFOLLOW),'rb')as source:shutil.copyfileobj(source,dest,1024*1024)
                dest.flush();os.fsync(dest.fileno())
            assert sha(backup)==OWNER_COMPLETION_VIDEO_SHA,'Preserved pre-completion export differs'
        except Exception as error:
            reservation.update(finishedAt=NOW().isoformat(),outcome='backup_failed');run.update(status='BLOCKED',failure=failure_text(error));put(run);return run
    prompt=(ROOT/'production/worker-prompt.md').read_text()+'\n\nEXPLICIT OWNER SAME-PROJECT TECHNICAL COMPLETION. This is a separately audited owner instruction, not a new automatic repair or an interruption/resume. Preserve productionAttempt=1, repairAttempts=1 and all original records. NO NEW STORY, SOURCES, NARRATION, TIMELINE, CAPTION DESIGN, UPLOAD OR PUBLICATION. Complete only the timestamp failure and fresh producer-owned QA of the exact retained Ringo reel.\nUse the pre-audited scripts/assemble-arrival-repair.py full single-CFR encode recipe: old playable export frames0–335, verified Remotion arrival-test frames6–68, then old frames399–793; concat and reset continuous timestamps, encode once (no video stream-copy GOP splice), copy the unchanged final-mix AAC. Strictly decode/verify every packet/frame before continuing. Rendering/decoding/browser/ASR tasks must run sequentially with one process per task and rendering concurrency1; temporary files use /dev/shm and the existing3GiB memory cap. Preserve both earlier exports; the current failed export has already been preserved in output/reel-before-owner-completion.mp4. Do not edit immutable inputs listed in the reservation.\nRun `python3 scripts/current-repair-pipeline.py --resume-after-typecheck` to execute the pre-audited assembly and sequential current-export checks. Only after actual image inspections supply the truthful current-hash inspection artifact required by `scripts/finish-current-repair.py`, then run that finalizer. Never edit the assembly recipe whose exact hash is bound in immutableInputsSha256. Run current-export technical, actual-shot pacing, native waveform/sync, artist music, browser/caption, speech ASR and actual visual inspection. Scripts that produce PASS must be used only after their actual prerequisites are met. Open the actual current contact sheet, cover, first/middle/final frames and lossless boundary frames; never fabricate actuallyOpened or inspection assertions. Count meaningful camera views, conservatively merging the same continuing view. Close owned browser processes before ASR. Finish producer QA only when every check actually passes, then return READY_FOR_REVIEW. Otherwise return normal truthful BLOCKED. No independent reviewer may be launched/authored by this producer; the coordinator owns independent review after you exit.\n'+json.dumps({'runId':rid,'projectPath':str(project),'ownerRequest':marker,'completionAttempt':1,'maximumWorkerSeconds':OWNER_COMPLETION_SECONDS,'immutableInputsSha256':immutable,'preservedFailureExport':str(backup),'outputResult':str(folder/'owner-completion-result.json')},indent=2)
    try:
        result=worker(prompt,folder/'owner-completion-result.json',folder/'owner-completion.log',c['model'],c['reasoningEffort'],OWNER_COMPLETION_SECONDS/60,ROOT/'production/worker-output.schema.json')
        _adopt_producer_phase(run);reservation['workerReturnedAt']=NOW().isoformat();put(run)
        assert result.get('status')=='READY_FOR_REVIEW' and result.get('projectPath')==str(project),'Owner completion did not finish the same reel'
        assert _owner_completion_immutable_inputs(project)==immutable and sha(backup)==OWNER_COMPLETION_VIDEO_SHA,'Completion changed immutable inputs or preserved failure export'
        assert _owner_completion_history(folder)==historical,'Completion changed historical producer records'
        assert request['settingsSha256']==sha(ROOT/'config/settings.json') and request['authorizationSha256']==sha(ROOT/'config/authorization.json'),'Settings or authorization changed during completion'
        handoff=_review_handoff_evidence(project);delivery=read(project/'delivery.json');current=delivery['sha256']
        assert current!=OWNER_COMPLETION_VIDEO_SHA and result.get('videoSha256')==current and result.get('videoPath')==delivery['video'] and result.get('title')==delivery['title'] and result.get('durationSeconds')==delivery['durationSeconds'] and delivery.get('producerQAComplete')is True,'Completion handoff/export differs'
        reservation.update(videoSha256=current,producerHandoffEvidenceSha256=handoff)
        run.update(title=delivery['title'],videoSha256=current);put(run)
        review_project(run,c,review_label='owner-completion')
        review=read(project/'qa/production-review.json');gate=read(project/'qa/autopilot-gate.json')
        assert review.get('status')=='PASS' and review.get('videoSha256')==current and gate.get('status')=='READY_TO_PUBLISH' and gate.get('videoSha256')==current,'Completion did not pass its fresh independent review and release gate'
        refreshed=_review_handoff_evidence(project);review_paths={str(project/'qa'/name)for name in ('production-review.json','autopilot-gate.json')}
        assert {p:h for p,h in refreshed.items()if p not in review_paths}=={p:h for p,h in handoff.items()if p not in review_paths},'Producer handoff changed during independent review'
        assert _owner_completion_history(folder)==historical,'Independent review changed historical producer records'
        reservation.update(finishedAt=NOW().isoformat(),outcome='ready',reviewSha256=sha(project/'qa/production-review.json'),gateSha256=sha(project/'qa/autopilot-gate.json'))
        run.update(status='READY',readyAt=NOW().isoformat());run.pop('failure',None);put(run)
        notify('owner-completion-'+rid+'-ready','recovered','The owner-requested Beatles completion passed fresh independent review; it awaits the canonical publisher.',reports=[str(folder/'run.json')])
    except Exception as error:
        _adopt_producer_phase(run);reservation.update(finishedAt=NOW().isoformat(),outcome='failed')
        run.update(status='BLOCKED',failure=failure_text(error));put(run)
        notify('owner-completion-'+rid+'-held','attention','The one owner-requested completion remains held: '+run['failure'],reports=[str(folder/'run.json')])
    return run

def _active_owner_completion_within_deadline(run,active_phase,now,c):
    """Old creation dates cannot shorten or renew this exact live reservation."""
    try:
        phase=run['producerPhase'];reservation=run['ownerCompletionReservation']
        if (run.get('id')!=OWNER_COMPLETION_RUN or run.get('status')!='REVIEWING' or run.get('producerPhaseActive')is not True
            or any(type(run.get(k))is not int or run[k]!=1 for k in ('ownerCompletionAttempts','repairAttempts','productionAttempt'))
            or phase!=active_phase or phase.get('runId')!=run['id'] or phase.get('runStatus')!='REVIEWING'
            or type(phase.get('serviceMainPID'))is not int or phase['serviceMainPID']<=0
            or not re.fullmatch(r'[a-f0-9]{32}',phase.get('invocationId','')) or reservation.get('finishedAt')):return False
        kind=phase.get('phase');grant=phase.get('workerGrantSeconds')
        if type(grant)not in (int,float) or not math.isfinite(grant):return False
        if kind=='owner_completion_worker':
            if grant!=OWNER_COMPLETION_SECONDS or reservation.get('workerReturnedAt'):return False
        elif kind=='owner_completion_review':
            if grant!=c['maxReviewMinutes']*60 or not reservation.get('workerReturnedAt'):return False
        else:return False
        if reservation.get('maximumWorkerSeconds')!=OWNER_COMPLETION_SECONDS or reservation.get('qualityExceptionUsed')is not False or reservation.get('publicationAuthorizedByCompletion')is not False:return False
        requested=datetime.fromisoformat(reservation['reservedAt']);started=datetime.fromisoformat(phase['phaseStartedAt'])
        return requested.tzinfo is not None and started.tzinfo is not None and requested<=started<=now<started+timedelta(seconds=grant)
    except (KeyError,TypeError,ValueError,OverflowError):return False


OWNER_GATE_RECHECK_VIDEO_SHA='58f40b5300c61a8b9af65b8b94ff5343fed3a93f64061ef9d571acddb620e5ec'
OWNER_GATE_RECHECK_REPAIR='ordinary_native_speech_shot_accounting_v1'

def _gate_recheck_idle(project,run):
    """Locks exclude coordinators; service/process evidence excludes children."""
    assert not any(r.get('status')in {'PRODUCING','REVIEWING'} or r.get('producerPhaseActive')is True for r in runs()),'Another production phase remains active'
    units={}
    for unit in ('produce','publish','archive','maintain'):
        name='fls-autopilot-'+unit+'.service'
        result=subprocess.run(['systemctl','--user','show',name,'--property=ActiveState,SubState,MainPID'],capture_output=True,text=True,timeout=15)
        assert result.returncode==0,'Cannot inspect canonical service: '+name
        values=dict(line.split('=',1)for line in result.stdout.splitlines()if '='in line)
        assert values.get('ActiveState')in {'inactive','failed'} and values.get('MainPID')=='0','Canonical service remains active: '+name
        units[name]=values
    return {'units':units,'projectProcesses':_blocked_project_process_snapshot(project,run)}

def owner_recheck_gate(run_id,request_path):
    """Recheck one genuine validator bug against the already reviewed export.

    This grants no production, repair, reviewer, or publication attempt. The
    original consumed owner completion remains failed in its immutable history.
    """
    assert_enabled();assert run_id==OWNER_COMPLETION_RUN,'Unsupported reviewed gate recheck run'
    registered=ROOT/'state/owner-gate-recheck-requests'/f'{run_id}.json'
    assert request_path and Path(request_path)==registered,'Registered reviewed gate recheck request is required'
    with contextlib.ExitStack()as stack:
        for name in ('producer','publisher','archive','maintenance'):
            assert stack.enter_context(lock(name)),'Existing '+name+' owns the workflow'
        run,project,folder=_unpublished_repair_run(run_id);run_path=folder/'run.json'
        run_raw=_owned_request_bytes(run_path,folder,256*1024,'Reviewed gate recheck run')
        assert project.name=='remotion-auto-beatles-ringo-elvis-shake-'+run_id,'Reviewed gate recheck project differs'
        assert all(type(run.get(k))is int and run[k]==1 for k in ('productionAttempt','repairAttempts','ownerCompletionAttempts')),'Consumed production/completion counts must remain one'
        assert run.get('producerPhaseActive')is False and run.get('ownerCompletionRequested')is False,'Owner completion is still active or pending'
        assert not any(run.get(k)for k in ('produceResumeRequested','repairRequested','repairResumeRequested','reviewHandoffRequested','ownerPublication','archive','slot','producerServiceExit')),'Another recovery or publication reservation exists'
        assert 'gateRecheckReservation'not in run,'Reviewed gate recheck already reserved; reconcile without replay'
        reservation=run.get('ownerCompletionReservation',{})
        assert reservation.get('outcome')=='failed' and reservation.get('finishedAt') and reservation.get('workerReturnedAt'),'The consumed owner completion has not finished normally'
        assert reservation.get('qualityExceptionUsed')is False and reservation.get('publicationAuthorizedByCompletion')is False,'Owner completion scope changed'
        assert reservation.get('productionAttemptPreserved')==reservation.get('repairAttemptsPreserved')==1,'Original attempt preservation changed'
        assert run.get('videoSha256')==reservation.get('videoSha256')==OWNER_GATE_RECHECK_VIDEO_SHA,'Reviewed gate recheck export differs'
        assert run.get('producerPhase',{}).get('phase')=='owner_completion_review','Original completed independent review phase differs'
        assert not any((project/'publish').glob('*')) and not any((folder/'facebook-stories').glob('*')),'Existing publication preparation requires reconciliation'
        archive=ROOT/'storage/archives'/project.name
        assert not archive.exists() and not archive.is_symlink() and not any(folder.glob('*archive*')),'Existing archive requires reconciliation'
        history=folder/'owner-gate-recheck-history'
        assert not history.exists() and not history.is_symlink() and not (folder/'owner-gate-recheck-result.json').exists(),'Existing gate recheck evidence requires reconciliation'
        raw=_owned_request_bytes(registered,registered.parent,2*1024*1024,'Reviewed gate recheck request')
        info=registered.stat();assert stat.S_IMODE(info.st_mode)==0o600 and info.st_nlink==1,'Reviewed gate recheck request must be private and singly linked'
        request=json.loads(raw)
        keys={'schemaVersion','kind','authorized','runId','projectPath','exactUserInstruction','requestedAt','expiresAt',
              'runSha256','gateSha256','reviewerSha256','reviewSha256','validatorSha256','settingsSha256','authorizationSha256',
              'handoffEvidenceSha256','repairKind','maximumRechecks','allowNewTopic','allowProduction','allowReview','allowPublication','qualityExceptionUsed'}
        assert isinstance(request,dict) and set(request)==keys and type(request.get('schemaVersion'))is int and request['schemaVersion']==1,'Unsupported reviewed gate recheck request'
        assert request.get('kind')=='owner_reviewed_gate_recheck' and request.get('authorized')is True and request.get('runId')==run_id and request.get('projectPath')==str(project),'Reviewed gate recheck request scope differs'
        assert request.get('exactUserInstruction')==OWNER_COMPLETION_INSTRUCTION and request.get('repairKind')==OWNER_GATE_RECHECK_REPAIR,'Reviewed gate recheck instruction or validator repair differs'
        assert type(request.get('maximumRechecks'))is int and request['maximumRechecks']==1 and all(request.get(k)is False for k in ('allowNewTopic','allowProduction','allowReview','allowPublication','qualityExceptionUsed')),'Reviewed gate recheck cannot expand authority or waive quality'
        marker=run['ownerCompletionRequest'];owner,owner_raw=_owner_completion_request(marker['requestPath'],run,project)
        assert hashlib.sha256(owner_raw).hexdigest()==marker['requestSha256']==reservation['requestSha256'],'Original owner completion request changed'
        assert request['requestedAt']==owner['requestedAt'] and request['expiresAt']==owner['expiresAt'],'Reviewed gate recheck cannot renew the original owner instruction'
        audit_path=folder/'owner-completion-request-audit.json'
        assert marker['auditPath']==str(audit_path),'Original completion audit path differs'
        audit_raw=_owned_request_bytes(audit_path,folder,2*1024*1024,'Original completion audit');audit=json.loads(audit_raw)
        assert stat.S_IMODE(audit_path.stat().st_mode)==0o600 and audit_path.stat().st_nlink==1,'Original completion audit is not private and singly linked'
        assert hashlib.sha256(audit_raw).hexdigest()==marker['auditSha256']==reservation['auditSha256'],'Original completion audit changed'
        assert audit.get('kind')=='owner_completion_request_audit' and audit.get('runId')==run_id and audit.get('projectPath')==str(project) and audit.get('requestSha256')==marker['requestSha256'],'Original completion audit scope differs'
        assert audit.get('qualityExceptionUsed')is False and audit.get('publicationAuthorizedByCompletion')is False and owner['runSha256']==audit['originalRunSha256'],'Original completion authorization differs'
        immutable=_owner_completion_immutable_inputs(project);historical=_owner_completion_history(folder)
        assert immutable==owner['immutableInputsSha256']==audit['immutableInputsSha256']==reservation['immutableInputsSha256'],'Original immutable completion inputs changed'
        assert historical==owner['historicalRecordsSha256']==audit['historicalRecordsSha256']==reservation['historicalRecordsSha256'],'Historical production records changed'
        backup=project/'output/reel-before-owner-completion.mp4'
        assert backup.resolve()==backup and backup.is_file() and backup.stat().st_nlink==1 and sha(backup)==OWNER_COMPLETION_VIDEO_SHA,'Preserved failed export changed'
        gate_path=project/'qa/autopilot-gate.json';review_path=project/'qa/production-review.json';reviewer_path=folder/'reviewer-owner-completion-result.json';validator_path=ROOT/'production/validate.py'
        gate_raw=_owned_request_bytes(gate_path,project,2*1024*1024,'Blocked release gate');gate=json.loads(gate_raw)
        reasons=[{'code':'SHOT_PACING_METRICS','detail':'maximumOrdinaryShotSeconds counts nominal segments instead of actual views'}]
        assert gate.get('status')=='BLOCKED' and gate.get('videoSha256')==run['videoSha256'] and gate.get('blockedReasons')==reasons,'Gate failure is not the exact validator-only pacing defect'
        assert run.get('failure')=='Release gate: '+json.dumps(reasons)[:1200],'Original completed gate failure differs'
        review_raw=_owned_request_bytes(review_path,project,2*1024*1024,'Independent PASS');review=json.loads(review_raw)
        reviewer_raw=_owned_request_bytes(reviewer_path,folder,2*1024*1024,'Independent reviewer result')
        assert review==json.loads(reviewer_raw) and review.get('status')=='PASS' and review.get('unresolvedIssues')==[] and review.get('videoSha256')==run['videoSha256'],'Independent PASS differs from the completed reviewer result'
        assert review.get('reviewer')=={'role':'independent_codex_reviewer','runId':run_id+'-independent-review-owner-completion'},'Independent reviewer identity differs'
        reviewed=datetime.fromisoformat(review['reviewedAt'].replace('Z','+00:00'))
        assert reviewed.tzinfo is not None and datetime.fromisoformat(reservation['workerReturnedAt'])<=reviewed<=datetime.fromisoformat(reservation['finishedAt'])<=NOW(),'Independent PASS is stale or future'
        result=read(folder/'owner-completion-result.json');delivery=read(project/'delivery.json')
        assert result.get('status')==delivery.get('status')=='READY_FOR_REVIEW' and delivery.get('producerQAComplete')is True,'Original producer handoff is incomplete'
        assert result.get('projectPath')==delivery.get('projectPath')==str(project) and result.get('videoSha256')==delivery.get('sha256')==run['videoSha256'],'Original producer handoff export differs'
        completed_records={str(folder/name):hashlib.sha256(_owned_request_bytes(folder/name,folder,32*1024*1024,'Completed production/review record')).hexdigest()
                           for name in ('owner-completion-result.json','owner-completion.log','reviewer-owner-completion-result.json','reviewer-owner-completion.log','reviewer-owner-completion-prompt.md')}
        handoff=_review_handoff_evidence(project);generated={str(gate_path),str(review_path)}
        original_handoff=reservation['producerHandoffEvidenceSha256']
        assert {p:h for p,h in handoff.items()if p not in generated}=={p:h for p,h in original_handoff.items()if p not in generated},'Producer handoff changed during independent review'
        accounting=read(project/'qa/source-audit.json').get('actualShotAccounting',{});groups=accounting.get('actualViewGroups')
        assert accounting.get('complete')is True and accounting.get('ordinaryNativeSpeechNotListeningWaiver')is True and isinstance(groups,list) and groups,'Ordinary native speech shot accounting is absent'
        assert groups==gate.get('shotPacing',{}).get('actualViewGroups'),'Previously inspected actual view groups changed'
        assert all(type(g.get('durationSeconds'))in (int,float) and math.isfinite(g['durationSeconds']) and 0<g['durationSeconds']<=2.8 for g in groups),'An actual ordinary view requires editorial repair'
        validator_raw=_owned_request_bytes(validator_path,ROOT,2*1024*1024,'Repaired release validator')
        hashes={'runSha256':hashlib.sha256(run_raw).hexdigest(),'gateSha256':hashlib.sha256(gate_raw).hexdigest(),
                'reviewerSha256':hashlib.sha256(reviewer_raw).hexdigest(),'reviewSha256':hashlib.sha256(review_raw).hexdigest(),
                'validatorSha256':hashlib.sha256(validator_raw).hexdigest(),'settingsSha256':sha(ROOT/'config/settings.json'),'authorizationSha256':sha(ROOT/'config/authorization.json')}
        assert all(request.get(k)==v for k,v in hashes.items()) and request.get('handoffEvidenceSha256')==handoff,'Audited reviewed gate recheck inputs changed'
        assert hashes['settingsSha256']==owner['settingsSha256'] and hashes['authorizationSha256']==owner['authorizationSha256']==gate.get('authorizationSha256'),'Original settings or standing authorization changed'
        stopped=_gate_recheck_idle(project,run)
        assert run_path.read_bytes()==run_raw and registered.read_bytes()==raw,'Recheck run or request changed before reservation'
        proof={'schemaVersion':1,'kind':'owner_reviewed_gate_recheck_audit','runId':run_id,'projectPath':str(project),'auditedAt':NOW().isoformat(),
               'requestSha256':hashlib.sha256(raw).hexdigest(),'repairKind':request['repairKind'],'inputHashes':hashes,'handoffEvidenceSha256':handoff,'completedRecordsSha256':completed_records,
               'originalOwnerCompletionOutcome':reservation['outcome'],'stoppedProcessEvidence':stopped,'qualityExceptionUsed':False,
               'newProductionAttempts':0,'newRepairAttempts':0,'newReviewGrants':0,'networkActions':0,'publicationAuthorizedByRecheck':False}
        history.mkdir(mode=0o700)
        def preserve(name,encoded):
            target=history/name
            with os.fdopen(os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb')as f:f.write(encoded);f.flush();os.fsync(f.fileno())
            return hashlib.sha256(encoded).hexdigest()
        preserved={name:preserve(name,encoded)for name,encoded in (('run-before.json',run_raw),('blocked-gate.json',gate_raw),('request.json',raw),('validate-repaired.py',validator_raw),('owner-completion-request.json',owner_raw),('owner-completion-audit.json',audit_raw),('audit.json',(json.dumps(proof,indent=2,ensure_ascii=False)+'\n').encode()))}
        recheck={'status':'STARTED','reservedAt':NOW().isoformat(),'requestPath':str(registered),'requestSha256':proof['requestSha256'],
                 'auditPath':str(history/'audit.json'),'auditSha256':preserved['audit.json'],'preservedEvidenceSha256':preserved,
                 'repairKind':request['repairKind'],'validatorSha256':hashes['validatorSha256'],'maximumRechecks':1,'qualityExceptionUsed':False,'publicationAuthorizedByRecheck':False}
        original_failure=run['failure'];run['gateRecheckReservation']=recheck;put(run);reserved_run_sha=sha(run_path);gate_committed=False
        try:
            validator=module('fls_owner_gate_recheck_validation',validator_path)
            fresh=validator.validate(project,ROOT/'config/authorization.json',WORK)
            write(folder/'owner-gate-recheck-result.json',fresh)
            assert fresh.get('status')=='READY_TO_PUBLISH' and fresh.get('videoSha256')==run['videoSha256'] and fresh.get('authorizationSha256')==hashes['authorizationSha256'],'Fresh complete release gate did not pass: '+json.dumps(fresh.get('blockedReasons'))[:1000]
            assert all(sha(path)==hashes[key]for path,key in ((validator_path,'validatorSha256'),(ROOT/'config/settings.json','settingsSha256'),(ROOT/'config/authorization.json','authorizationSha256'),(gate_path,'gateSha256'),(review_path,'reviewSha256'),(reviewer_path,'reviewerSha256'))),'Validator, authorization or review changed during recheck'
            assert sha(run_path)==reserved_run_sha and registered.read_bytes()==raw,'Reserved recheck run or request changed'
            assert Path(marker['requestPath']).read_bytes()==owner_raw and audit_path.read_bytes()==audit_raw,'Original owner request or completion audit changed'
            assert _owner_completion_immutable_inputs(project)==immutable and _owner_completion_history(folder)==historical and sha(backup)==OWNER_COMPLETION_VIDEO_SHA,'Original immutable inputs or production history changed during recheck'
            assert all(sha(path)==digest for path,digest in completed_records.items()),'Completed producer or reviewer records changed during recheck'
            assert _review_handoff_evidence(project)==handoff,'Reviewed producer handoff changed during recheck'
            assert all(sha(history/name)==digest for name,digest in preserved.items()),'Preserved failed gate history changed'
            _unpublished_repair_run(run_id);_gate_recheck_idle(project,run)
            write(gate_path,fresh)
            gate_committed=True
            recheck.update(status='READY',finishedAt=NOW().isoformat(),gateSha256=sha(gate_path),reviewSha256=hashes['reviewSha256'])
            run.update(status='READY',readyAt=NOW().isoformat());run.pop('failure',None);put(run)
        except Exception as error:
            if gate_committed:
                with tempfile.NamedTemporaryFile(dir=gate_path.parent,prefix='gate-recheck-rollback.',delete=False)as f:
                    temporary=Path(f.name);f.write(gate_raw);f.flush();os.fsync(f.fileno())
                temporary.replace(gate_path)
            run.update(status='BLOCKED',failure=original_failure)
            recheck.update(status='HELD',finishedAt=NOW().isoformat(),reason=failure_text(error));put(run)
        return {'status':run['status'],'runId':run_id,'gateRecheck':recheck,'workerStarted':False,'reviewerStarted':False,'uploaded':False}


def _review_handoff_evidence(project,_post_correction_project_name=False):
    """Hash a finished producer handoff; does not attest review or write results.

    The operator includes this complete map in the owned local audit. Historical
    review/gate files are included when present but are replaced only after the
    independent reviewer actually returns new evidence.
    """
    project=Path(project);evidence={}
    historical_references=_revolution_correction_module().inventory(project)[0] if project==WORK/'remotion-auto-beatles-revolution-live-vocal-20261011T085734Z' else {}
    def add(value,outside_project=False,claimed=None):
        assert isinstance(value,str) and value,'Empty handoff artifact path'
        p=Path(value);p=p if p.is_absolute() else project/p
        allowed=WORK if outside_project else project
        exact_historical_reference=p.is_symlink() and str(p)in historical_references and p.parent==p.parent.resolve() and p.resolve().is_relative_to(project)
        assert (p==p.resolve() or exact_historical_reference) and p.is_relative_to(allowed) and p.is_file(),'Unsafe or missing handoff artifact: '+value
        actual=sha(p)
        if claimed is not None:assert claimed==actual,'Handoff artifact hash mismatch: '+value
        evidence[str(p)]=actual;return p
    d=read(add('delivery.json'))
    assert d.get('status')=='READY_FOR_REVIEW' and d.get('published') is False,'Saved handoff is not ready and unpublished'
    assert not any(d.get(k) for k in ('facebookUrl','youtubeUrl','receipt','publishStartedAt')),'Saved delivery contains publication evidence'
    if _post_correction_project_name:
        assert project==WORK/PARTIAL_REPAIR_PROJECTS[POST_REVIEW_CORRECTION_RUN] and d.get('sha256')==POST_REVIEW_CORRECTION_REVIEW_SHA and d.get('project')==project.name and ('projectPath'not in d or d['projectPath']==str(project)),'Correction delivery identifies a different exact project'
    else:assert d.get('projectPath')==str(project),'Saved delivery identifies a different project'
    video=add(d['video'],claimed=d['sha256'])
    assert re.fullmatch(r'[0-9a-f]{64}',d['sha256']) and video.stat().st_size==d['bytes'],'Saved export hash/size mismatch'
    add(d['cover'],claimed=d.get('coverSha256'))
    qa=d['qa']
    assert isinstance(qa,dict) and {'technical','browser','source','audio','captionFit','style','visual'}<=qa.keys(),'Producer-owned QA evidence missing'
    for value in qa.values():add(value)
    for value in REVIEW_ROLES.values():add(value)
    add(d['draftMetadata']);sources=read(add(d['sources']))
    for source in sources['sources']:add(source['file'],True,source['sha256'])
    for value in ('research/source-map.json','research/final-edit-plan.json','research/novelty.json',
                  'src/timeline.json','src/caption-pages.json','qa/production-provenance.json',
                  'qa/audio-plan.json','qa/cover-selection.json','public/audio/final-mix.m4a'):add(value)
    provenance=read(project/'qa/production-provenance.json')
    add(provenance['lockedMap']['file'],claimed=provenance['lockedMap']['sha256'])
    for narration in provenance['narrationArtifacts']:add(narration['file'],claimed=narration['sha256'])
    for check in read(project/'research/novelty.json')['checks']:add(check['inventory'],True,check['inventorySha256'])
    # Include supplementary repair/source evidence, producer QA and render inputs.
    # No arbitrary existing file can be silently changed after the operator audit.
    for relative in ('research','qa','src','output','public/audio','source','public/clips','public/footage'):
        for p in sorted((project/relative).rglob('*')):
            if p.is_file():add(str(p))
    return evidence


def _production_resume_evidence(project):
    """Bind the retained unfinished project, excluding shared dependencies."""
    project=Path(project);evidence={}
    assert project==project.resolve() and project.is_dir() and project.parent==WORK,'Unsafe retained production project'
    required=('output/reel.mp4','research/sources.json','research/source-map.json','research/final-edit-plan.json','src/timeline.json')
    for value in required:assert (project/value).is_file(),'Retained production artifact missing: '+value
    for relative in ('research','qa','src','output','public','source','scripts'):
        for p in sorted((project/relative).rglob('*')):
            assert not p.is_symlink() and p.resolve().is_relative_to(project),'Unsafe retained production artifact: '+str(p)
            if p.is_file():evidence[str(p)]=sha(p)
    for name in ('BRIEF.md','README.md','package.json','package-lock.json','tsconfig.json'):
        p=project/name
        if p.exists():
            assert p==p.resolve() and p.is_file(),'Unsafe retained production contract: '+name
            evidence[str(p)]=sha(p)
    sources=read(project/'research/sources.json')
    for source in sources['sources']:
        p=Path(source['file']);p=p if p.is_absolute() else project/p
        assert p==p.resolve() and p.is_relative_to(project) and p.is_file(),'Retained source is outside this project'
        assert evidence.get(str(p))==source['sha256'],'Retained source hash differs from its source record'
    assert (project/'output/reel.mp4').stat().st_size>0,'Retained render is empty'
    return evidence


def _hold_production_resume_request(rid,error):
    path=ROOT/'runs'/rid/'run.json';current=read(path);reason=str(error)[:1500]
    if current.get('id')==rid and current['status']=='BLOCKED':
        current['produceResumeHoldReason']=reason;put(current)
    notify('produce-resume-request-'+rid,'attention','Requested remaining production time is held before launch: '+reason,reports=[str(path)])
    return current


def _resume_production_locked(rid,c):
    """One audited OOM continuation of the original initial worker grant.

    A reservation consumes the remaining allowance even if its launch fails or
    the service dies. A new checkpoint cannot replay it or buy another attempt.
    """
    run,project,folder=_unpublished_repair_run(rid)
    assert run.get('produceResumeRequested') is True,'No explicit production continuation request'
    assert type(run.get('productionAttempt')) is int and run['productionAttempt']==1,'Continuation requires the original production attempt'
    assert not run.get('repairAttempts') and not any(run.get(k) is True for k in ('repairRequested','repairResumeRequested','reviewHandoffRequested')),'Resolve other worker requests before production continuation'
    assert not run.get('produceResumeReservation'),'Production continuation was already reserved; do not repeat it'
    assert not (folder/'producer-result.json').exists() and not (folder/'produce-resume-result.json').exists(),'Producer already supplied a handoff; do not continue initial production'
    if (project/'delivery.json').exists():
        assert read(project/'delivery.json').get('status')!='READY_FOR_REVIEW','Completed handoff must use independent review instead of another producer'
    checkpoint=Path(run.get('produceResumeCheckpoint',''))
    assert checkpoint.is_absolute() and checkpoint.is_relative_to(folder) and checkpoint==checkpoint.resolve() and checkpoint.is_file(),'Production checkpoint must be a regular local file inside this exact run'
    stat=checkpoint.stat()
    assert stat.st_uid==os.getuid() and not stat.st_mode&0o022,'Production checkpoint must be owned locally and not writable by others'
    checkpoint_bytes=checkpoint.read_bytes();checkpoint_sha=hashlib.sha256(checkpoint_bytes).hexdigest();audit=json.loads(checkpoint_bytes)
    assert run.get('produceResumeCheckpointSha256')==checkpoint_sha,'Production checkpoint changed after the explicit request'
    assert type(audit.get('schemaVersion')) is int and audit['schemaVersion']==1 and audit.get('action')=='production_resume','Unsupported production continuation audit'
    assert audit.get('runId')==rid and audit.get('projectPath')==str(project) and type(audit.get('productionAttempt')) is int and audit['productionAttempt']==1,'Production audit identifies a different run/project/attempt'
    assert audit.get('phase')=='production_worker' and audit.get('serviceResult')=='oom-kill','Continuation requires the audited initial worker OOM failure'
    assert all(audit.get(k) is True for k in ('userAuthorized','interruptionVerified','workerStopped','oomKilled','savedRenderComplete')),'User authorization, stopped OOM worker and saved complete render must be audited'
    assert audit.get('blockedFailure')==run.get('failure') and audit.get('originalRunCreatedAt')==run['createdAt'],'Production audit differs from the interrupted run'
    started_text=run.get('productionWorkerStartedAt',run['createdAt'])
    assert audit.get('startedAt')==started_text,'Production audit resets the original worker start'
    started=datetime.fromisoformat(started_text.replace('Z','+00:00'))
    interrupted=datetime.fromisoformat(audit['interruptedAt'].replace('Z','+00:00'))
    audited=datetime.fromisoformat(audit['auditedAt'].replace('Z','+00:00'))
    assert all(t.tzinfo is not None for t in (started,interrupted,audited)) and datetime.fromisoformat(run['createdAt'])<=started<interrupted<=audited<=NOW(),'Invalid production audit times'
    def seconds(value,label):
        assert type(value) is int and 0<value<=c['maxProductionMinutes']*60,'Invalid '+label+' production budget'
        return value
    granted=seconds(run.get('productionWorkerGrantSeconds'),'original granted')
    remaining=seconds(run.get('remainingProductionSeconds'),'remaining')
    elapsed=seconds(audit.get('elapsedWorkerSeconds'),'elapsed')
    assert audit.get('grantedWorkerSeconds')==granted and audit.get('remainingWorkerSeconds')==remaining,'Production audit/run budgets differ'
    assert elapsed==math.ceil((interrupted-started).total_seconds()) and elapsed+remaining==granted,'Production checkpoint would reset or exceed the original worker grant'
    evidence=_production_resume_evidence(project)
    assert audit.get('retainedEvidenceSha256')==evidence,'Retained project changed or its production audit is incomplete'
    preserved_video=sha(project/'output/reel.mp4')
    assert audit.get('retainedVideoSha256')==preserved_video,'Retained render differs from the audited complete export'
    fixed={p:h for p,h in evidence.items() if Path(p).is_relative_to(project/'source') or p in {str(project/v) for v in ('research/sources.json','research/source-map.json','research/final-edit-plan.json','src/timeline.json')}}
    prompt=(ROOT/'production/worker-prompt.md').read_text()+'\n\nCONTINUE THE SAME INTERRUPTED INITIAL PRODUCTION ATTEMPT. NO NEW TOPIC, SOURCE PLAN, REPAIR ALLOWANCE OR PUBLICATION.\nThe saved complete export is the starting point: preserve it and complete its missing producer-owned QA and handoff first. Keep the audited source identities/files, source map, final edit plan and timeline fixed. If required checks cannot pass within the remaining original worker time, return a truthful failure; do not manufacture evidence. Do not spend time rebuilding the completed render unless a concrete technical defect requires it. Any required rerender must use one render process and Remotion --concurrency=1. Rendering, FFmpeg decoding, browser playback QA and Whisper/ASR must run sequentially. Close only browsers/processes owned by this continuation promptly after each QA task and close the owned browser and its children BEFORE starting Whisper/ASR; exit ASR after transcription to release its model. Keep the existing 3GiB memory cap. The coordinator owns independent review after this worker exits.\n'+json.dumps({'runId':rid,'projectPath':str(project),'productionAttempt':1,'remainingWorkerSeconds':remaining,'originalWorkerGrantSeconds':granted,'interruptionCheckpoint':str(checkpoint),'retainedVideoSha256':preserved_video,'outputResult':str(folder/'produce-resume-result.json')},indent=2)
    reservation={'checkpoint':str(checkpoint),'checkpointSha256':checkpoint_sha,'reservedAt':NOW().isoformat(),
                 'productionAttempt':1,'originalWorkerGrantSeconds':granted,'elapsedWorkerSeconds':elapsed,
                 'workerSeconds':remaining,'retainedVideoSha256':preserved_video,'retainedEvidenceSha256':evidence}
    run.update(status='PRODUCING',produceResumeRequested=False,produceResumeReservation=reservation)
    run.pop('produceResumeHoldReason',None);put(run)
    try:
        preserved=folder/'production-resume-preserved'/'reel.mp4'
        preserved.parent.mkdir(exist_ok=True)
        assert preserved.parent==preserved.parent.resolve(),'Unsafe retained-export backup directory'
        with (project/'output/reel.mp4').open('rb') as source,preserved.open('xb') as target:
            os.fchmod(target.fileno(),0o600);shutil.copyfileobj(source,target);target.flush();os.fsync(target.fileno())
        assert sha(preserved)==preserved_video,'Retained-export backup differs from the audited render'
        reservation['preservedVideo']=str(preserved);put(run)
        result=worker(prompt,folder/'produce-resume-result.json',folder/'produce-resume.log',c['model'],c['reasoningEffort'],remaining/60,ROOT/'production/worker-output.schema.json')
        _adopt_producer_phase(run)
        reservation.update(workerReturnedAt=NOW().isoformat(),outcome='worker_returned');run['remainingProductionSeconds']=0;put(run)
        assert result['status']=='READY_FOR_REVIEW' and Path(result['projectPath'])==project and Path(result['projectPath']).resolve()==project,'Production continuation did not finish the same reel'
        assert all(Path(p).is_file() and sha(p)==h for p,h in fixed.items()),'Continuation changed the audited source plan or source footage'
        delivery=read(project/'delivery.json')
        assert delivery.get('status')=='READY_FOR_REVIEW' and delivery.get('published') is False and delivery.get('projectPath')==str(project),'Continuation did not supply an unpublished same-project handoff'
        run.update(status='REVIEWING',title=delivery['title'],videoSha256=delivery['sha256']);put(run)
        review_project(run,c)
        reservation.update(finishedAt=NOW().isoformat(),outcome='ready')
        run.update(status='READY',readyAt=NOW().isoformat());run.pop('failure',None);put(run)
    except Exception as e:
        reservation.update(finishedAt=NOW().isoformat(),outcome='failed')
        run.update(status='BLOCKED',remainingProductionSeconds=0,failure=str(e)[:1500]);put(run)
        notify('produce-resume-'+rid,'attention','The one audited production continuation did not complete successfully: '+run['failure'],reports=[str(folder/'run.json')])
    return run


def _hold_review_handoff_request(rid,error):
    """Preserve a rejected unconsumed request and any concurrent state change."""
    path=ROOT/'runs'/rid/'run.json';current=read(path);reason=str(error)[:1500]
    if current.get('id')==rid and current['status']=='BLOCKED':
        current['reviewHandoffHoldReason']=reason;put(current)
    notify('review-handoff-request-'+rid,'attention','Requested saved-handoff review is held before launch: '+reason,reports=[str(path)])
    return current


def _review_handoff_locked(rid,c):
    """Consume one user-authorized, audited timeout handoff under producer lock.

    No producer, repair, render or worker-budget reset is permitted. A durable
    reservation survives crashes and cannot be replayed, even with a new audit.
    """
    run,project,folder=_unpublished_repair_run(rid)
    assert run.get('reviewHandoffRequested') is True,'No explicit saved-handoff review request'
    assert type(run.get('repairAttempts')) is int and run['repairAttempts']==1,'Saved handoff requires exactly one already-used repair attempt'
    assert run.get('repairRequested') is not True and run.get('repairResumeRequested') is not True,'Resolve repair requests before review-only recovery'
    assert run.get('failure')=='Bounded Codex worker timed out; no upload attempted','Review-only recovery requires the current bounded-worker timeout'
    assert not run.get('reviewHandoffReservation'),'Saved-handoff review was already reserved; do not automatically repeat it'
    checkpoint=Path(run.get('reviewHandoffCheckpoint',''))
    assert checkpoint.is_absolute() and checkpoint.is_relative_to(folder) and checkpoint==checkpoint.resolve() and checkpoint.is_file(),'Handoff checkpoint must be a regular local file inside this exact run'
    stat=checkpoint.stat()
    assert stat.st_uid==os.getuid() and not stat.st_mode&0o022,'Handoff checkpoint must be owned locally and not writable by others'
    checkpoint_bytes=checkpoint.read_bytes();checkpoint_sha=hashlib.sha256(checkpoint_bytes).hexdigest()
    assert run.get('reviewHandoffCheckpointSha256')==checkpoint_sha,'Handoff checkpoint changed after the explicit request'
    audit=json.loads(checkpoint_bytes)
    assert type(audit.get('schemaVersion')) is int and audit['schemaVersion']==1 and audit.get('action')=='review_only','Unsupported handoff audit schema/action'
    assert audit.get('runId')==rid and audit.get('projectPath')==str(project) and type(audit.get('repairAttempt')) is int and audit['repairAttempt']==1,'Handoff audit identifies a different run/project/attempt'
    assert audit.get('blockedFailure')==run['failure'] and audit.get('previousVideoSha256')==run.get('videoSha256'),'Handoff audit differs from the blocked timeout/export'
    assert all(audit.get(k) is True for k in ('userAuthorized','workerTimedOut','workerStopped','producerHandoffReady')),'Explicit user authorization, timeout, stopped worker and completed handoff must be audited'
    audited=datetime.fromisoformat(audit['auditedAt'].replace('Z','+00:00'))
    assert audited.tzinfo is not None and datetime.fromisoformat(run['createdAt'])<=audited<=NOW(),'Invalid handoff audit time'
    evidence=_review_handoff_evidence(project)
    assert audit.get('handoffEvidenceSha256')==evidence,'Saved handoff evidence changed or audit is incomplete'
    delivery=read(project/'delivery.json');expected=delivery['sha256']
    assert expected!=run.get('videoSha256'),'Saved handoff is not the repaired export'
    reservation={'checkpoint':str(checkpoint),'checkpointSha256':checkpoint_sha,'reservedAt':NOW().isoformat(),
                 'repairAttempt':1,'previousVideoSha256':run.get('videoSha256'),'videoSha256':expected,
                 'blockedFailure':run['failure'],'handoffEvidenceSha256':evidence}
    run.update(status='REVIEWING',reviewHandoffRequested=False,reviewHandoffReservation=reservation)
    run.pop('reviewHandoffHoldReason',None);put(run)
    try:
        # Preserve exact historical bytes before a new review replaces them.
        for name in ('production-review.json','autopilot-gate.json'):
            old=project/'qa'/name
            if old.is_file():
                target=folder/'review-handoff-history'/name
                target.parent.mkdir(parents=True,exist_ok=True)
                with target.open('xb') as f:f.write(old.read_bytes());f.flush();os.fsync(f.fileno())
        review_project(run,c,review_label='handoff')
        policy=_producer_objective_policy(run,c);gate=read(project/'qa/autopilot-gate.json')
        assert gate.get('status')=='READY_TO_PUBLISH' and gate.get('videoSha256')==expected,'Fresh release gate does not bind the audited repaired export'
        if policy:
            assert gate.get('reviewPolicy',{}).get('mode')=='producer_objective' and gate['reviewPolicy'].get('independentReviewPerformed')is False and run.get('releaseChecks',{}).get('gateSha256')==sha(project/'qa/autopilot-gate.json'),'Saved handoff objective release record is missing'
            reviewed=datetime.fromisoformat(gate['checkedAt'].replace('Z','+00:00'))
        else:
            review=read(project/'qa/production-review.json')
            assert review.get('status')=='PASS' and review.get('videoSha256')==expected,'Fresh independent review does not bind the audited repaired export'
            reviewed=datetime.fromisoformat(review['reviewedAt'].replace('Z','+00:00'))
        assert reviewed.tzinfo is not None and datetime.fromisoformat(reservation['reservedAt'])<=reviewed<=NOW()+timedelta(seconds=60),'Release checks predate this handoff reservation'
        historical={str(project/'qa'/name) for name in ('production-review.json','autopilot-gate.json')}
        current=_review_handoff_evidence(project)
        assert {p:h for p,h in current.items() if p not in historical}=={p:h for p,h in evidence.items() if p not in historical},'Saved handoff evidence changed during review'
        reservation.update(finishedAt=NOW().isoformat(),outcome='ready',gateSha256=sha(project/'qa/autopilot-gate.json'))
        if policy:reservation.update(releaseReviewMode='producer_objective',independentReviewPerformed=False)
        else:reservation['reviewSha256']=sha(project/'qa/production-review.json')
        run.update(status='READY',readyAt=NOW().isoformat(),title=delivery['title'],videoSha256=expected)
        run.pop('failure',None);put(run)
    except Exception as e:
        reservation.update(finishedAt=NOW().isoformat(),outcome='failed')
        run.update(status='BLOCKED',failure=str(e)[:1500]);put(run)
        notify('review-handoff-'+rid,'attention','The saved repaired export did not pass its authorized release checks: '+run['failure'],reports=[str(folder/'run.json')])
    return run


def _repair_existing_locked(rid,c,require_requested=False):
    """One same-project repair; caller must already hold the producer lock."""
    with contextlib.ExitStack() as reservation_guards:
        saved=read(ROOT/'runs'/rid/'run.json')
        if saved.get('partialRepairRequest') or saved.get('ownerRainRepairIntake'):
            for name in ('publisher','archive','maintenance'):assert reservation_guards.enter_context(lock(name)),'Existing '+name+' owns partial repair reservation'
        run,project,folder=_unpublished_repair_run(rid)
        _require_production_disk(c,project)
        attempts=run.get('repairAttempts',0)
        assert isinstance(attempts,int) and not isinstance(attempts,bool) and 0<=attempts<1,'Repair limit reached'
        if require_requested:assert run.get('repairRequested') is True,'No explicit repair request for this run'
        partial_instruction=_partial_repair_instruction(run,project,folder,c) if run.get('partialRepairRequest') else ''
        if run.get('diskHoldRepairIntake'):
            partial_instruction+=module('fls_disk_hold_repair_intake',ROOT/'scripts/disk_hold_repair_intake.py').repair_instruction(_capacity_control(),run,project,folder)
        if run.get('preExportRepairIntakeV1'):
            partial_instruction+=module('fls_pre_export_repair_intake_v1',ROOT/'scripts/pre_export_repair_intake_v1.py').instruction(_capacity_control(),run,project,folder)
        repair_context={'runId':rid,'projectPath':str(project),'issues':run.get('repairReason') or run.get('failure'),'gate':str(project/'qa/autopilot-gate.json'),'independentReview':str(project/'qa/production-review.json')}
        if run.get('diskHoldRepairIntake') or run.get('preExportRepairIntakeV1'):
            repair_context.update(releaseReviewMode='independent',independentReviewActivation=run['independentReviewActivation'])
        if run.get('ownerRainRepairIntake'):
            intake=module('fls_owner_rain_repair_intake',ROOT/'state/owner-rain-repair-20261016/intake.py')
            repair_context['ownerRainRepairIntake']=intake.pending_context(types.SimpleNamespace(**globals()),run,project,folder)
        prompt=(ROOT/'production/worker-prompt.md').read_text()+partial_instruction+'\n\nREPAIR THE SAME RUN; NO NEW TOPIC OR PUBLICATION.\n'+json.dumps(repair_context,indent=2)
        # Reserve durably before launch. Even a launch failure consumes this bounded
        # attempt; a queue/disk/safety rejection above never consumes the request.
        run.update(status='REVIEWING',repairAttempts=1,repairStartedAt=NOW().isoformat(),repairReason=run.get('repairReason') or run.get('failure'))
        if run.get('repairRequested') is True:
            run.update(repairRequested=False,repairRequestConsumedAt=NOW().isoformat())
        run.pop('repairRequestHoldReason',None);put(run)
    try:
        result=worker(prompt,folder/'repair-result.json',folder/'repair.log',c['model'],c['reasoningEffort'],35,ROOT/'production/worker-output.schema.json')
        _adopt_producer_phase(run)
        assert result['status']=='READY_FOR_REVIEW' and Path(result['projectPath']).resolve()==project,'Repair did not finish the same reel'
        if run.get('partialRepairRequest'):
            audit=read(folder/'partial-repair-request-audit.json')
            assert all(Path(p).is_file() and sha(p)==h for p,h in audit['immutableInputsSha256'].items()),'Partial repair changed immutable story or render inputs'
            assert _partial_history(folder)==audit['historicalRecordsSha256'],'Partial repair changed original producer history'
        if run.get('diskHoldRepairIntake'):
            module('fls_disk_hold_repair_intake',ROOT/'scripts/disk_hold_repair_intake.py').verify_completed(_capacity_control(),run,folder)
        if run.get('preExportRepairIntakeV1'):
            module('fls_pre_export_repair_intake_v1',ROOT/'scripts/pre_export_repair_intake_v1.py').verify_completed(_capacity_control(),run,folder)
        d=read(project/'delivery.json');run.update(title=d['title'],videoSha256=d['sha256']);put(run)
        review_project(run,c)
        run.update(status='READY',readyAt=NOW().isoformat());run.pop('failure',None);put(run)
    except Exception as e:
        run.update(status='BLOCKED',failure=str(e)[:1500]);put(run)
        notify('repair-'+rid,'attention','The one allowed reel repair did not complete successfully: '+run['failure'],reports=[str(folder/'run.json')])
    return run


def _resume_repair_locked(rid,c):
    """Continue only an explicitly audited interrupted worker's remaining grant.

    This does not allocate another repair attempt. Each checkpoint is consumed
    once, and a subsequent interruption may draw only from its prior grant.
    Caller must already hold the producer lock.
    """
    run,project,folder=_unpublished_repair_run(rid)
    _require_production_disk(c,project)
    assert run.get('repairResumeRequested') is True,'No explicit interrupted-repair continuation request'
    assert type(run.get('repairAttempts')) is int and run['repairAttempts']==1,'Continuation requires exactly one already-reserved repair attempt'
    assert run.get('repairRequested') is not True,'Resolve the new-repair request before continuing an existing attempt'
    assert isinstance(run.get('repairReason'),str) and run['repairReason'].strip(),'Original repair issues are missing from the interrupted attempt'
    checkpoint=Path(run.get('repairResumeCheckpoint',''))
    assert checkpoint.is_absolute() and checkpoint.is_relative_to(folder) and checkpoint.resolve()==checkpoint and checkpoint.is_file(),'Audited interruption checkpoint must be a regular local file inside this run'
    checkpoint_bytes=checkpoint.read_bytes();audit=json.loads(checkpoint_bytes);checkpoint_sha=hashlib.sha256(checkpoint_bytes).hexdigest()
    assert type(audit.get('schemaVersion')) is int and audit['schemaVersion']==1,'Unsupported repair checkpoint schema'
    assert audit.get('runId')==rid and audit.get('projectPath')==str(project) and type(audit.get('repairAttempt')) is int and audit['repairAttempt']==1,'Interruption checkpoint identifies a different run/project/attempt'
    assert audit.get('phase')=='repair_worker' and audit.get('interruptionVerified') is True and audit.get('workerStopped') is True,'Worker interruption and stopped state must be explicitly audited'
    interrupted=datetime.fromisoformat(audit['interruptedAt'].replace('Z','+00:00'))
    assert interrupted.tzinfo is not None and datetime.fromisoformat(run['createdAt'])<=interrupted<=NOW(),'Invalid interruption time'
    def seconds(value,label,positive=True):
        assert isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value) and (value>0 if positive else value>=0) and value<=2100,'Invalid '+label+' worker budget'
        return float(value)
    remaining=seconds(run.get('remainingWorkerSeconds'),'remaining')
    audited_remaining=seconds(audit.get('remainingWorkerSeconds'),'audited remaining')
    granted=seconds(audit.get('grantedWorkerSeconds'),'granted')
    elapsed=seconds(audit.get('elapsedWorkerSeconds'),'elapsed',positive=False)
    prior_grant=seconds(run.get('repairWorkerGrantSeconds',2100),'prior granted')
    assert math.isclose(remaining,audited_remaining,rel_tol=0,abs_tol=.001),'Run/checkpoint remaining worker budgets differ'
    assert math.isclose(granted,prior_grant,rel_tol=0,abs_tol=.001) and elapsed+remaining<=granted+.001,'Checkpoint would reset or exceed the existing worker grant'
    history=run.get('repairResumeReservations',[])
    assert isinstance(history,list) and all(isinstance(x,dict) for x in history),'Invalid repair continuation reservation history'
    assert all(x.get('checkpointSha256')!=checkpoint_sha for x in history),'Interruption checkpoint was already consumed'
    if history:
        previous=history[-1]
        assert not previous.get('finishedAt'),'Previous continuation already ended; no unknown-interruption retry'
        assert math.isclose(seconds(previous.get('workerSeconds'),'last reserved'),granted,rel_tol=0,abs_tol=.001),'Prior continuation grant does not match its durable reservation'
        started=datetime.fromisoformat(previous['reservedAt'])
        assert started<=interrupted,'Checkpoint predates the interrupted continuation'
    with contextlib.ExitStack() as reservation_guards:
        partial_instruction=''
        if run.get('partialRepairRequest'):
            for name in ('publisher','archive','maintenance'):assert reservation_guards.enter_context(lock(name)),'Existing '+name+' owns partial continuation reservation'
            private_checkpoint=_owned_request_bytes(checkpoint,folder,512*1024,'Partial repair interruption checkpoint')
            assert private_checkpoint==checkpoint_bytes and stat.S_IMODE(checkpoint.stat().st_mode)==0o600 and checkpoint.stat().st_nlink==1,'Partial repair interruption checkpoint changed or aliased'
            partial_audit,benchmark=_partial_resume_proof(run,project,folder)
            if benchmark.get('measurementMode')!='full_timeline':
                assert benchmark['estimatedRenderSeconds']+benchmark['qaReserveSeconds']<=remaining,'Measured partial render cannot fit the audited remaining repair grant'
            _blocked_project_process_snapshot(project,run)
            partial_instruction=_partial_repair_guidance(folder,run['partialRepairRequest'],partial_audit,benchmark,remaining)
        prompt=(ROOT/'production/worker-prompt.md').read_text()+partial_instruction+'\n\nRESUME THE EXISTING PARTIAL REPAIR, SAME RUN AND SAME ALREADY-RESERVED ATTEMPT 1. NO NEW TOPIC OR PUBLICATION.\nContinue the retained project and inspect prior repair artifacts before doing work again. This is only the audited remaining worker time, not a fresh 35-minute allowance. Complete the original repair issues and truthfully regenerate affected evidence; independent review follows.\n'+json.dumps({'runId':rid,'projectPath':str(project),'repairAttempt':1,'remainingWorkerSeconds':remaining,'interruptionCheckpoint':str(checkpoint),'issues':run['repairReason'],'gate':str(project/'qa/autopilot-gate.json'),'independentReview':str(project/'qa/production-review.json')},indent=2)
        number=len(history)+1
        reservation={'checkpoint':str(checkpoint),'checkpointSha256':checkpoint_sha,'workerSeconds':remaining,'reservedAt':NOW().isoformat()}
        run.update(status='REVIEWING',repairResumeRequested=False,repairResumeStartedAt=reservation['reservedAt'],repairWorkerGrantSeconds=remaining,remainingWorkerSeconds=remaining,repairResumeReservations=history+[reservation])
        run.pop('repairResumeHoldReason',None);put(run)
    try:
        result=worker(prompt,folder/f'repair-resume-{number}-result.json',folder/f'repair-resume-{number}.log',c['model'],c['reasoningEffort'],remaining/60,ROOT/'production/worker-output.schema.json')
        _adopt_producer_phase(run)
        reservation.update(finishedAt=NOW().isoformat(),outcome='worker_returned');run['remainingWorkerSeconds']=0;put(run)
        assert result['status']=='READY_FOR_REVIEW' and Path(result['projectPath']).resolve()==project,'Continuation did not finish the same reel'
        if run.get('partialRepairRequest'):
            with contextlib.ExitStack() as completed_guards:
                for name in ('publisher','archive','maintenance'):assert completed_guards.enter_context(lock(name)),'Existing '+name+' owns partial continuation verification'
                _partial_resume_proof(run,project,folder,require_installed=True)
        d=read(project/'delivery.json');run.update(title=d['title'],videoSha256=d['sha256']);put(run)
        review_project(run,c)
        run.update(status='READY',readyAt=NOW().isoformat());run.pop('failure',None);put(run)
    except Exception as e:
        reservation.update(finishedAt=NOW().isoformat(),outcome='failed')
        run.update(status='BLOCKED',remainingWorkerSeconds=0,failure=str(e)[:1500]);put(run)
        notify('repair-resume-'+rid+'-'+str(number),'attention','The audited remaining repair time did not complete successfully: '+run['failure'],reports=[str(folder/'run.json')])
    return run


def repair_existing(rid):
    """Manual entry point remains one bounded repair, never a re-upload."""
    c=assert_enabled()
    with lock('producer') as acquired:
        assert acquired,'A producer is still running'
        return _repair_existing_locked(rid,c)
def review_project(run,c,review_label=None):
    project=Path(run['projectPath']);folder=ROOT/'runs'/run['id']
    _check_requested_artist(run,project)
    independent=REVIEW_ACTIVATION.validate_run(ROOT,c,run,NOW())
    binding=_producer_objective_policy(run,c)
    if binding:
        validator=module('fls_validation',ROOT/'production/validate.py')
        gate=validator.validate(project,ROOT/'config/authorization.json',WORK,review_mode='producer_objective')
        gate['evidenceSha256'][binding['path']]=binding['sha256']
        gate['reviewPolicy']['runPolicyPath']=binding['path'];gate['reviewPolicy']['runPolicySha256']=binding['sha256']
        write(project/'qa/autopilot-gate.json',gate)
        run['releaseChecks']={'mode':'producer_objective','independentReviewPerformed':False,'checkedAt':gate['checkedAt'],'status':gate['status'],'gateSha256':sha(project/'qa/autopilot-gate.json')};put(run)
        assert gate['status']=='READY_TO_PUBLISH','Producer release checks: '+json.dumps(gate['blockedReasons'])[:1200]
        return
    roles=REVIEW_ROLES
    images=[project/p for p in roles.values()]
    assert all(p.is_file() for p in images),'Required visual review images missing'
    prefix='reviewer-'+review_label if review_label else 'reviewer'
    review_context={'projectPath':str(project),'reviewRunId':run['id']+'-independent-review'+('-'+review_label if review_label else ''),'images':roles,'authorization':str(ROOT/'config/authorization.json')}
    if independent:review_context['independentReviewActivation']=independent
    if run['id']=='20261030T105131Z':
        duration_helper=module('fls_owner_duration_review_context',ROOT/'production/owner_duration_105131.py')
        duration_scope=duration_helper.approved(project,WORK,read(project/'delivery.json'))
        if duration_scope:review_context['ownerApprovedExactDuration']=duration_scope
    request_instruction='';rain_review_minutes=None
    if review_label=='caption-word-correction':
        reservation=run['captionWordCorrection'];scope=ROOT/'state/grandfather-caption-word-20261021/request.json'
        assert run['id']=='20261020T201437Z' and reservation.get('workerReturnedAt') and reservation['secondReviewSeconds']==1200
        review_context['exactCaptionTimingCorrection']={'request':str(scope),'requestSha256':reservation['requestSha256'],'firstFailedReview':str(folder/'reviewer-result.json'),'firstFailedReviewSha256':sha(folder/'reviewer-result.json'),'heldExportSha256':'bce10831ac26721f7d8576bafc64047360160a315814471f09d3ee47e154a39b','currentExportSha256':reservation['videoSha256'],'originalRepairGrantNotReset':True,'unusedSecondReviewSeconds':1200}
        request_instruction+='\nSecond independent review of the exact caption-only correction. First genuine review held p01 thats zero-duration highlight. Review ALL ordinary gates and the new exact export, preserving the first failure. Verify actual source/mixed-audio forced alignment with punctuation effects and disclosed uncertainty, strict two-word clock changes, positive non-overlapping intervals and actual gold-highlight frames103–111 before/during/after. All source/narration/music/AAC, footage/timeline/design/copy must remain unchanged; inspect complete current final QA rather than treating historical observations as current. No quality/listening waiver, producer-approved PASS, budget reset, extra attempt or publication authority.\n'
    if review_label=='rain-operator-review':
        extra,rain_review_minutes=_rain_operator_review_module().review_context(_revolution_correction_control(),run,c);review_context.update(extra)
        request_instruction='\nReview ALL ordinary gates independently on the actual current Rain export. Root completed real operator QA under a separately recorded NEW900-second manual budget after correction returned normally BLOCKED. This invokes only the previously reserved640-second review that was NEVER started; no producer retry, interruption claim, attempt reset, quality waiver or publication authority. Verify both caption intervals fully including354/366/377/390/416/418/430/436/449, actual faces/mouth/animated ink, exact722-frame footage/AAC/335 integrity, the single-pointer source-clock erratum with preserved sealed original map/provenance, and all current producer/browser/audio/source/style/copy/cover evidence. Distinguish prior genuine observations from your actual independent inspection and hold remaining defects truthfully.\n'
    if review_label=='rain-post-review-correction':
        extra,rain_review_minutes=_rain_correction_module().review_context(_revolution_correction_control(),run,c);review_context.update(extra)
        request_instruction='\nIndependently inspect ALL ordinary release gates on the exact current export. Same-attempt normal-return correction spends ONLY remaining640 seconds from the original1200-second review, never a fresh grant or interruption. Verify both full caption intervals WITH THE RECORD PLAYING and WATCH HIS MOUTH, including366/377 and418–436; source-clock erratum must preserve sealed original map and narration provenance and change only original endpoint166.233333 to166.333333 (owned76.333333+90). Verify valid335, unchanged722-frame footage/story/native/music/narration/AAC, current bound QA and actual full-size inspection. Hold unresolved issues truthfully; no quality/listening waiver or publication authority.\n'
    if review_label=='revolution-post-review-correction':
        assert run['id']=='20261011T085734Z','Revolution correction reviewer run differs'
        reservation=run['revolutionCorrectionReservation'];marker=run['revolutionCorrectionRequest']
        assert reservation['videoSha256']==sha(project/'output/reel.mp4') and reservation['reviewSeconds']==reservation['budget']['remainingSecondReviewSeconds'] and 0<reservation['reviewSeconds']<=616 and math.isclose(c['maxReviewMinutes']*60,reservation['reviewSeconds'],rel_tol=0,abs_tol=.000001),'Revolution review cannot reset the original remainder'
        extra=[project/'qa'/name for name in ('early-endpoint-206.png','early-endpoint-207.png','early-source-last-1091.png')]
        assert all(p.is_file() and p==p.resolve() for p in extra),'Exact corrected native endpoint images missing'
        images+=extra
        review_context['sameAttemptCorrection']={'audit':marker,'originalBlockedReview':str(folder/'reviewer-result.json'),'originalBlockedExportSha256':_revolution_correction_module().FAILED_SHA,'currentExportSha256':reservation['videoSha256'],'unusedOriginalRepairSeconds':reservation['workerSeconds'],'unusedOriginalSecondReviewSeconds':reservation['reviewSeconds'],'normalReturn':True,'interruptionClaimed':False,'newGrantSeconds':0,'qualityExceptionUsed':False,'actualNativeImageAttachments':{str(p.relative_to(project)):sha(p)for p in images}}
        request_instruction='\nIndependently review ALL normal gates on the exact current export. This spends ONLY the measured unused original second-review allowance, never a fresh20-minute grant or interruption retry. Verify FRAMING through the complete early singing motion, exact endpoint frames206/207 and original source1091, complete native phrase/audio synchronization and source accounting, and PUBLIC_COPY removal. Preserved original failed reviews/producer QA remain history. No waived check, producer-authored PASS, listening claim or publication authority. Return the truthful final schema promptly.\n'
    if review_label=='revolution-boundary-scope-completion':
        assert run['id']=='20261011T085734Z','Revolution boundary reviewer run differs'
        reservation=run['revolutionBoundaryCompletionReservation'];marker=run['revolutionBoundaryCompletionRequest']
        assert run['remainingRevolutionCorrectionSeconds']==0 and _revolution_boundary_module().reservation_digest(run['revolutionCorrectionReservation'])==reservation['parentReservationSha256'],'Consumed failed parent reservation changed'
        assert reservation['videoSha256']==sha(project/'output/reel.mp4') and reservation['reviewSeconds']==reservation['budget']['remainingOriginalSecondReviewSeconds']==616 and math.isclose(c['maxReviewMinutes']*60,616,rel_tol=0,abs_tol=.000001),'Boundary review cannot reset the original allowance'
        extra=[project/'qa'/name for name in ('early-endpoint-194.png','early-endpoint-195.png','early-source-last-1082.png')]
        assert all(p.is_file() and p==p.resolve() for p in extra),'Actual boundary export/source endpoint images missing'
        images+=extra
        review_context['sameAttemptBoundaryScopeCompletion']={'audit':marker,'parentFailedScopeResult':str(folder/'revolution-post-review-correction-result.json'),'originalBlockedReview':str(folder/'reviewer-result.json'),'originalBlockedExportSha256':_revolution_correction_module().FAILED_SHA,'currentExportSha256':reservation['videoSha256'],'unusedParentWorkerSeconds':1057,'unusedOriginalSecondReviewSeconds':616,'normalReturn':True,'interruptionClaimed':False,'newGrantSeconds':0,'qualityExceptionUsed':False,'actualNativeImageAttachments':{str(p.relative_to(project)):sha(p)for p in images},'sealedRootFeasibility':str(folder/'boundary-feasibility/scope-probe.json')}
        request_instruction='\nIndependently review ALL normal gates on the exact795-frame26.5sec export. This spends ONLY the genuinely unstarted616sec original second-review remainder. Parent three-frame scope returned normally BLOCKED without exporting; its failure/history are retained. The child scope removed exactly original6.5–7.0sec, keeping final12sec phrase. Verify complete early vocal wording, whole singing face/head motion, exact current endpoint194/195 and pixel matching actual source1082 at43.28sec despite25→30fps conversion. Check synchronization/source reuse/captions/public copy and every ordinary gate. Root feasibility and coordinator PCM identity are NOT approvals. Return truthful BLOCKED if any retained audio phrase/face is incomplete. No waived check, listening claim, producer-authored PASS, grant reset or publication authority.\n'
    if review_label=='revolution-manual-scope-review':
        assert run['id']=='20261011T085734Z','Revolution review-only run differs'
        reservation=run['revolutionManualReviewReservation'];marker=run['revolutionManualReviewRequest']
        assert _revolution_manual_review_module().prior_digests(_revolution_correction_control(),run)==reservation['priorReservationSha256'] and run['remainingRevolutionCorrectionSeconds']==run['remainingRevolutionBoundaryCompletionSeconds']==0,'Failed consumed reservations changed'
        assert reservation['videoSha256']==sha(project/'output/reel.mp4') and reservation['maximumReviewSeconds']==616 and reservation['producerWorkers']==reservation['newProductionAttempts']==reservation['newRepairAttempts']==reservation['newGrantSeconds']==0 and math.isclose(c['maxReviewMinutes']*60,616,rel_tol=0,abs_tol=.000001),'Review-only cannot add worker/grant/attempt'
        extra=[project/'qa'/name for name in ('early-endpoint-194.png','early-endpoint-195.png','early-source-last-1082.png')]
        assert all(p.is_file() and p==p.resolve() for p in extra),'Actual795frame native endpoint/source images missing'
        images+=extra
        review_context['rootManualScopeReview']={'audit':marker,'rootCompletionLedger':str(folder/'revolution-root-manual-scope-completion.json'),'originalCapacityHeldResult':str(folder/'revolution-boundary-scope-completion-result.json'),'originalFailedExportSha256':_revolution_correction_module().FAILED_SHA,'currentExportSha256':reservation['videoSha256'],'originalUnusedReviewSeconds':616,'producerWorkers':0,'newGrantSeconds':0,'qualityExceptionUsed':False,'actualNativeImageAttachments':{str(p.relative_to(project)):sha(p)for p in images}}
        request_instruction='\nIndependently review every ordinary gate on the root-tool-completed795-frame26.5sec export. This is REVIEW ONLY using the untouched616sec original review remainder, not another producer attempt. Both normal failed worker reservations/history remain consumed; the capacity hold truthfully remains historicalBLOCKED. Root real Remotion tool rendering/full producer QA is current evidence, never a fabricated workerREADY or independentPASS. Verify complete early native phrase, whole singing face/head motion, exact output194/195/source1082 actualpixels at43.28sec,25→30fps mapping, .5sec original6.5–7.0 removal, complete final12sec passage, audio sync/source reuse/captions/copy and allnormal decode/browser/style/visual/ASR gates. Root inspections and PCM checks are not independent approval. Return truthfulBLOCKED for any incomplete phrase/face/check. No qualitywaiver, listeningclaim, grant reset, addedworker or publication authority.\n'
    if review_label=='manual-completion':
        reservation=run['manualCompletionReservation'];marker=run['manualCompletionRequest']
        assert reservation['videoSha256']==sha(project/'output/reel.mp4') and reservation['reviewSlot']==2 and reservation['maximumReviewSeconds']==1200,'Manual completion second-review binding differs'
        review_context['manualCompletion']={'audit':marker,'originalRepairResult':str(folder/'repair-result.json'),'originalIndependentReview':str(folder/'reviewer-result.json'),'currentExportSha256':reservation['videoSha256'],'producerWorkers':0,'sameProductionAttempt':1,'sameRepairAttempt':1,'reviewSlot':2,'qualityExceptionUsed':False,'publicationAuthorized':False}
        request_instruction='\nReview the manually corrected exact current export independently against ALL normal release gates. This uses the original workflow unused second1200-second review once; no producer/repair/render worker or publication grant is added. Verify all originally held issues and current export/source/caption/copy evidence, including the complete corrected face motion and exact adjacent lossless boundary pairs. Historical failed review/repair records remain history, never current approval. Hold any remaining issue truthfully.\n'
    if review_label in {'metadata-label-correction','metadata-label-correction-continuation'}:
        assert run['id']=='20261009T082750Z','Metadata correction reviewer run differs'
        reservation=run['metadataCorrectionReservation']
        assert reservation['videoSha256']==sha(project/'output/reel.mp4') and reservation['allowAudiovisualChange'] is False,'Metadata correction changed audiovisual scope'
        ledger=project/'qa/metadata-label-correction.json'
        assert sha(ledger)==reservation['ledgerSha256'],'Metadata correction ledger changed'
        review_context['metadataLabelCorrection']={'ledger':str(ledger),'ledgerSha256':reservation['ledgerSha256'],'preservedHistory':reservation['preservedHistory'],'originalReviewSha256':reservation['originalReviewSha256'],'unchangedExportSha256':reservation['videoSha256']}
        if review_label=='metadata-label-correction-continuation':
            extra=[f'qa/crop-repair/{kind}-final-{n}.jpg' for kind,count in [('face',4),('hands',5),('adjacent',3)] for n in range(count)]
            extra += [f'qa/pacing-{n}.png' for n in (261,262,356,357,882,883)]
            extra += [f'qa/crop-repair/source-{clock}.png' for clock in ('12.500','13.000','13.467','64.000','64.400')]
            extra += [f'qa/crop-repair/{kind}-final/{n:03d}.png' for kind,indices in [('face',(2,7,31)),('hands',(2,14,44))] for n in indices]
            assert all((project/path).is_file() for path in extra),'Required direct image attachment missing'
            images += [project/path for path in extra]
            review_context['actualNativeImageAttachments']={str(path.relative_to(project)):sha(path) for path in images}
            assert review_context['actualNativeImageAttachments']==reservation['continuationAttachmentsSha256'],'Direct review attachment changed'
            review_context['sameReviewGrantContinuation']=reservation['reviewContinuation']
        request_instruction='\nReview the exact retained export and ALL normal release gates independently. The immediately preceding review held only the unsupported chorus classification. Current annotation wording is performance passage. Verify the correction ledger, strict allowed JSON-pointer differences, unchanged render-driving values, current evidence bindings and preserved original sealed source map/render-time inputs. Annotation-only equivalence is not a new render or fresh producer visual inspection. Prior genuine independent observations can be distinguished from your own inspections, with limitations stated. Hold any remaining issue; no quality waiver.\n'
        if review_label=='metadata-label-correction-continuation':
            request_instruction+='\nACTUAL IMAGE DELIVERY: this invocation includes34 genuine --image attachments, not just five. actualNativeImageAttachments records their exact paths/hashes in attachment order. Inspect those supplied native images directly: complete face/hands/adjacent frame sheets, exact full-size repaired frames, original source comparators and all6 lossless cut frames. Do not claim a supplemental tool invocation when observing supplied attachments. Verify current export/source pixel bindings. Original stalled reviewer was actually interrupted by the coordinator; this is ONLY the bounded remainder of its original1200-second grant, not a reset. Complete all required normal checks, reuse genuine unchanged evidence with provenance, and emit the assigned final schema promptly. No new production, render or publication.\n'
    if review_label in {'post-review-correction','post-review-correction-recovery'}:
        reservation=run['postReviewCorrectionReservation'];current=run['postReviewCorrectionReviewReservation']['videoSha256'] if review_label=='post-review-correction-recovery' else reservation['videoSha256'];review_context.update(postReviewCorrection={'originalBlockedReview':str(folder/'reviewer-result.json'),'originalBlockedExportSha256':POST_REVIEW_CORRECTION_SHA,'currentExportSha256':current,'allowedOutputFrameRange':POST_REVIEW_CORRECTION_RANGE,'nativeCropTrack':_post_review_crop_track(),'originalRepairGrantSeconds':2100,'correctionWorkerSeconds':reservation['workerSeconds'],'sameProductionAttempt':1,'sameRepairAttempt':1,'qualityExceptionUsed':False})
        request_instruction='\nReview the actual new exact export independently against ALL normal gates. Verify the original PAYOFF_ACTION_CROPPED and NATIVE_QUOTE_WORD_UNRESOLVED holds are resolved: Ringo must remain recognizable while rising/ending; captions/metadata contain only supported native core words with actual sync. Audio/source clocks/story remain unchanged. The technical renderer proof and prior QA are not release approval; inspect actual new evidence.\n'
    if review_label=='john-post-review-correction':
        assert run['id']=='20261008T044123Z','John correction reviewer run differs'
        correction=_john_correction_module();reservation=run['postReviewCorrectionReservation']
        review_context.update(postReviewCorrection={'originalBlockedReview':str(folder/'reviewer-result.json'),'originalBlockedReviewSha256':correction.REVIEW_RESULT_SHA,'originalBlockedProjectReview':str(folder/'john-post-review-correction-preserved/project/qa/production-review.json'),'originalBlockedProjectReviewSha256':correction.PRODUCER_REVIEW_SHA,'originalBlockedExportSha256':correction.FAILED_SHA,'currentExportSha256':reservation['videoSha256'],'allowedOutputFrameRange':correction.RANGE,'preservedFailureDirectory':str(folder/'john-post-review-correction-preserved'),'originalRepairGrantSeconds':2100,'correctionWorkerSeconds':reservation['workerSeconds'],'sameProductionAttempt':1,'sameRepairAttempt':1,'qualityExceptionUsed':False})
        # Supply real native image inputs at launch. A text path list cannot
        # substitute for seeing the eleven cuts that previously held this run.
        source=read(project/'qa/source-audit.json');pacing=source['shotPacing']
        assert source['videoSha256']==pacing['videoSha256']==reservation['videoSha256']==sha(project/'output/reel.mp4'),'John direct image evidence is stale'
        records=pacing['boundaries']+pacing['sameViewMerges']
        timeline=read(project/'src/timeline.json')
        expected={(a['id'],b['id']):b['startFrame'] for a,b in zip(timeline,timeline[1:])}
        assert len(records)==11 and {(r['beforeShotId'],r['afterShotId']):r['boundaryFrame'] for r in records}==expected,'John direct image inputs require all eleven cuts'
        for record in sorted(records,key=lambda row:row['boundaryFrame']):
            for key,frame in (('before',record['boundaryFrame']-1),('after',record['boundaryFrame'])):
                ref=record[key];path=Path(ref['file']);path=path if path.is_absolute() else project/path
                raw=_owned_request_bytes(path,project,16*1024*1024,'John direct cut image')
                assert ref['frame']==frame and path.suffix.lower()=='.png' and hashlib.sha256(raw).hexdigest()==ref['sha256'] and raw[:8]==b'\x89PNG\r\n\x1a\n' and (int.from_bytes(raw[16:20],'big'),int.from_bytes(raw[20:24],'big'))==(1080,1920),'John direct cut image identity differs'
                images.append(path)
        visual=read(project/'qa/visual-review.json')
        assert visual['videoSha256']==reservation['videoSha256'],'John action inspection is stale'
        action=visual.get('actionInspection',{})
        for key in ('exportImages','sourceImages'):
            refs=action.get(key,[])
            assert isinstance(refs,list) and len(refs)<=64,'John action attachment list exceeds its bound'
            # Include all ordinary QA selections; long frame inventories use
            # evenly spread samples, while the reviewer still inspects the full action.
            selected=refs if len(refs)<=8 else [refs[round(i*(len(refs)-1)/7)] for i in range(8)]
            for ref in selected:
                path=Path(ref['file']);path=path if path.is_absolute() else project/path
                raw=_owned_request_bytes(path,project,16*1024*1024,'John direct action image')
                assert path.suffix.lower() in {'.png','.jpg','.jpeg'} and hashlib.sha256(raw).hexdigest()==ref['sha256'] and (raw[:8]==b'\x89PNG\r\n\x1a\n' or raw[:3]==b'\xff\xd8\xff'),'John direct action image identity differs'
                images.append(path)
        assert len(images)<=43 and sum(p.stat().st_size for p in images)<=48*1024*1024,'John native image packet exceeds its bound'
        review_context['actualNativeImageAttachments']={str(path.relative_to(project)):sha(path) for path in images}
        request_instruction='\nIndependently review the actual new exact John export against ALL normal gates. The original review held s08 slide/thumb cropping at425/436 and incomplete actual-shot lossless boundary proof, including230/231. Inspect the complete corrected action and ALL eleven full-size exact adjacent PNG pairs; meaningful cuts/same-view merges must determine actual shot statistics. Preserve evidenced native listening windows and ordinaryNativeSpeechNotListeningWaiver:false; no ordinary speech waiver. Verify original source clocks/story/audio/captions/metadata/provenance remain fixed. Preparation, prior QA and technical renderer results are not release approval. Hold unresolved issues truthfully; never manufacture PASS or a listening attestation.\n'
        request_instruction+='\nACTUAL IMAGE DELIVERY: this invocation supplies '+str(len(images))+' genuine --image inputs: the normal five visual roles, all22 exact lossless cut frames, and hash-bound action/source selections when present. actualNativeImageAttachments records their real paths and hashes. Inspect supplied native images directly and independently verify their current export/source pixel bindings. Distinguish supplied image observations from supplemental tool calls; a path or producer claim alone is not visual inspection. The complete corrected action, especially425/436, still requires inspection. Complete the unchanged release checks within the existing20-minute grant; no new worker budget or listening attestation.\n'
    if run.get('productionRequest'):
        review_context['productionRequest']=run['productionRequest']
        request_instruction+='\nVerify this reel fulfills the exact requested artist and the hash-bound approved production brief. An alternate artist or unrelated story must be held.\n'
    elif run.get('editorialFocus'):
        focus=run['editorialFocus'];brief_raw=_owned_request_bytes(focus['briefPath'],ROOT/'requests',32*1024,'Bound daily focus approved brief')
        assert hashlib.sha256(brief_raw).hexdigest()==focus['briefSha256'],'Bound daily focus approved brief changed before review'
        review_context.update(editorialFocus=focus,approvedProductionBrief=brief_raw.decode('utf-8'))
        request_instruction='\nVerify this exact run fulfills its bound daily editorial focus artist and hash-bound approvedProductionBrief. The recorded expiry limits selection of new runs; this already reserved same run keeps its original brief through review. Hold an alternate artist or unsupported story; waive no release gate.\n'
    if run.get('artistFocus'):
        focus=run['artistFocus'];brief_raw=_owned_request_bytes(focus['briefPath'],ROOT/'requests',32*1024,'Bound owner artist focus brief')
        assert hashlib.sha256(brief_raw).hexdigest()==focus['briefSha256'],'Bound owner artist focus brief changed before review'
        review_context.update(artistFocus=focus,approvedArtistFocusBrief=brief_raw.decode('utf-8'))
        review_context.setdefault('approvedProductionBrief',brief_raw.decode('utf-8'))
        request_instruction+='\nVerify the exact artist and story fulfill this run\'s bound artistFocus and approvedArtistFocusBrief. Hold an alternate artist, unsupported claim or weak execution; waive no release gate. The original binding survives changes to the current selection input.\n'
    fast=independent if independent and (not review_label or review_label in {'rain-post-review-correction','rain-operator-review','caption-word-correction'}) else None
    prompt_path=Path(fast['reviewPromptPath']) if fast else ROOT/'production/reviewer-prompt.md'
    prompt=prompt_path.read_text()+request_instruction+'\n\n'+json.dumps(review_context,indent=2)
    (folder/(prefix+'-prompt.md')).write_text(prompt)
    result_path=folder/(prefix+'-result.json')
    if review_label:assert not result_path.exists(),'Saved-handoff reviewer result already exists'
    review_started=NOW()
    review=worker(prompt,result_path,folder/(prefix+'.log'),fast['reviewModel'] if fast else c['reviewModel'],fast['reviewReasoningEffort'] if fast else c['reviewReasoningEffort'],rain_review_minutes if review_label in {'rain-post-review-correction','rain-operator-review'} else fast['maxReviewMinutes'] if fast else c['maxReviewMinutes'],ROOT/'production/reviewer-output.schema.json',images,True)
    _adopt_producer_phase(run)
    _record_independent_review(run,c,review,review_label,review_started,bool(fast))

def _record_independent_review(run,c,review,review_label=None,review_started=None,fast=False):
    """Record an actual worker result, then run the unchanged full release gate."""
    project=Path(run['projectPath'])
    _check_requested_artist(run,project)
    independent=REVIEW_ACTIVATION.validate_run(ROOT,c,run,NOW())
    if fast:
        assert review.get('videoSha256')==run['videoSha256'],'Independent reviewer returned a different export hash'
        assert review.get('reviewer')=={'role':'independent_codex_reviewer','runId':run['id']+'-independent-review'+('-'+review_label if review_label else '')},'Independent reviewer identity mismatch'
        reviewed=datetime.fromisoformat(review['reviewedAt'].replace('Z','+00:00'))
        assert reviewed.tzinfo is not None and review_started<=reviewed<=NOW()+timedelta(seconds=60),'Independent reviewer returned stale/future review evidence'
    if review_label:
        if review_label=='caption-word-correction':
            reservation=run['captionWordCorrection'];phase=run['producerPhase']
            assert run['id']=='20261020T201437Z'and reservation.get('workerReturnedAt')and reservation['secondReviewSeconds']==1200
            assert phase['phase']=='independent_review'and datetime.fromisoformat(reservation['workerReturnedAt'])<=datetime.fromisoformat(phase['phaseStartedAt'])
        elif review_label=='freddie-repair-capacity':
            capacity=run['freddieRepairCapacityContinuation'];phase=run['producerPhase']
            assert run['id']=='20261020T175351Z' and capacity.get('workerReturnedAt') and capacity.get('workerSecondsRemaining')==0,'Freddie technical completion has not returned'
            assert phase.get('runId')==run['id'] and phase.get('phase')=='independent_review' and phase.get('runStatus')=='REVIEWING','Freddie independent review phase differs'
            assert datetime.fromisoformat(capacity['workerReturnedAt'])<=datetime.fromisoformat(phase['phaseStartedAt']),'Freddie review predates technical completion'
            reservation={'videoSha256':run['videoSha256'],'reservedAt':phase['phaseStartedAt']}
            reviewed=datetime.fromisoformat(review['reviewedAt'].replace('Z','+00:00'))
            assert reviewed<=datetime.fromisoformat(phase['phaseStartedAt'])+timedelta(seconds=phase['workerGrantSeconds']),'Freddie review exceeded its original grant'
        else:
            reservation=run['rainOperatorReviewReservation'] if review_label=='rain-operator-review' else run['rainCorrectionReservation'] if review_label=='rain-post-review-correction' else run['revolutionManualReviewReservation'] if review_label=='revolution-manual-scope-review' else run['revolutionBoundaryCompletionReservation'] if review_label=='revolution-boundary-scope-completion' else run['revolutionCorrectionReservation'] if review_label=='revolution-post-review-correction' else run['manualCompletionReservation'] if review_label=='manual-completion' else run['metadataCorrectionReservation'] if review_label in {'metadata-label-correction','metadata-label-correction-continuation'} else run['ownerCompletionReservation'] if review_label=='owner-completion' else run['postReviewCorrectionReservation'] if review_label in {'post-review-correction','john-post-review-correction'} else run['postReviewCorrectionReviewReservation'] if review_label=='post-review-correction-recovery' else run['reviewHandoffReservation']
        assert review.get('videoSha256')==reservation['videoSha256'],'Saved-handoff reviewer returned a different export hash'
        assert review.get('reviewer')=={'role':'independent_codex_reviewer','runId':run['id']+'-independent-review-'+review_label},'Saved-handoff reviewer identity mismatch'
        reviewed=datetime.fromisoformat(review['reviewedAt'].replace('Z','+00:00'))
        assert reviewed.tzinfo is not None and datetime.fromisoformat(reservation['reservedAt'])<=reviewed<=NOW()+timedelta(seconds=60),'Saved-handoff reviewer returned stale/future review evidence'
    write(project/'qa/production-review.json',review)
    assert review['status']=='PASS','Independent review held this reel: '+str(review.get('unresolvedIssues'))
    validate=module('fls_validation',ROOT/'production/validate.py')
    gate=validate.validate(project,ROOT/'config/authorization.json',WORK)
    if independent:
        REVIEW_ACTIVATION.validate_run(ROOT,c,run,NOW())
        gate['evidenceSha256'].update(REVIEW_ACTIVATION.evidence(independent))
        gate['reviewPolicy']={'mode':'independent','independentReviewPerformed':True,'activationPath':independent['path'],'activationSha256':independent['sha256'],'reviewPromptSha256':independent['reviewPromptSha256']}
    write(project/'qa/autopilot-gate.json',gate)
    assert gate['status']=='READY_TO_PUBLISH','Release gate: '+json.dumps(gate['blockedReasons'])[:1200]
def stories_authorization():
    path=ROOT/'config/facebook-stories-authorization.json'
    if not path.is_file():return None
    a=read(path)
    assert a.get('authorized')is True and a.get('enabled')is True,'Facebook Stories are disabled'
    assert a.get('requiredUploadCountry')=='US' and a.get('directFallbackAllowed')is False and a.get('schedulingAllowed')is False,'Stories must use the verified US route and immediate publication'
    assert (a.get('maxNewStoryContainersPerRun')==1 or
            (a.get('splitLongReels')is True and a.get('maxNewStoryContainersPerSegment')==1)), 'Stories permit one container per approved video or contiguous segment'
    return a
def story_folder(run):return ROOT/'runs'/run['id']/'facebook-stories'
def story_scope(run,authorization):
    if not str(run.get('status','')).startswith('PUBLISHED_VERIFIED') or not run.get('receipt'):return False
    if run['id'] in authorization.get('existingRunIds',[]):return True
    if authorization.get('futureReels')is not True:return False
    try:return datetime.fromisoformat(run['receipt']['verifiedAt'])>=datetime.fromisoformat(authorization['enabledAt'])
    except (KeyError,ValueError,TypeError):return False
def _story_ip_before_route_migration(ip):
    """Stories verified on the old US exit before the 7 Nov 2026 IP-only migration stay verified."""
    try:
        mig=module('fls_story_route_migration',ROOT/'scripts/route_migration.py')
        return bool(mig.record(ROOT)) and ip==mig.OLD_IP
    except Exception:return False
def story_due(run,authorization):
    if not story_scope(run,authorization):return False
    folder=story_folder(run);receipt=folder/'receipt.json';state=folder/'coordinator.json'
    if receipt.is_file():
        r=read(receipt)
        if r.get('status')in {'HELD','NEEDS_STORY_CUT'}:return False
        if r.get('status')=='PUBLISHED_VERIFIED':
            route=r.get('uploadRoute',{})
            verified=(r.get('success')is True and r.get('runId')==run['id']
                      and r.get('sha256')==run['receipt']['sha256']
                      and route.get('country')=='US' and route.get('expected_ip_matched')is True
                      and (route.get('ip')==authorization['requiredExitIp']
                           or _story_ip_before_route_migration(route.get('ip'))))
            direct_path=ROOT/'scripts/normal_route_policy.py'
            direct=module('fls_story_exact_direct_route',direct_path) if direct_path.is_file() else None
            if direct and route.get('mode')=='direct':
                key='normalRoutePolicy' if run['receipt'].get('normalRoutePolicy') else 'oneRunDirectRoute'
                binding=run['receipt'].get(key)
                verified=(r.get('success')is True and r.get('runId')==run['id']
                          and r.get('sha256')==run['receipt']['sha256']
                          and r.get(key)==binding
                          and direct.recorded_route_ok(Path(run['projectPath']),route,binding))
            if verified:return False
            # A crash after API success but before route stamping is recovered by
            # the helper's read-only existing-ID path, never another container.
    if state.is_file():
        s=read(state)
        if s.get('nextCheckAt') and NOW()<datetime.fromisoformat(s['nextCheckAt']):return False
    return True
def _share_story_locked(run_id,authorization=None):
    """Publisher lock is held. An archive lock protects local media and run reads."""
    run=read(ROOT/'runs'/run_id/'run.json');a=authorization or stories_authorization()
    assert a and story_scope(run,a),'Story publication is not authorized for this verified Reel'
    folder=story_folder(run);folder.mkdir(parents=True,exist_ok=True)
    if not (ROOT/'scripts/facebook_stories.py').is_file():
        result={'status':'DEFERRED_STORY_HELPER','runId':run_id,'at':NOW().isoformat()}
        write(folder/'coordinator.json',result);return result
    with lock('archive') as acquired:
        if not acquired:
            result={'status':'DEFERRED_ARCHIVE','runId':run_id,'at':NOW().isoformat()}
            write(folder/'coordinator.json',result);return result
        # Re-read after acquisition. Archiving may have just completed/offloaded
        # the original; the API helper validates any approved RAM reservation.
        run=read(ROOT/'runs'/run_id/'run.json')
        assert story_scope(run,a),'Verified Reel state changed while waiting for archive'
        write(folder/'coordinator.json',{'status':'RUNNING','runId':run_id,'at':NOW().isoformat()})
        try:
            pub=module('fls_auto_publisher',ROOT/'scripts/publisher.py')
            receipt=pub.share_facebook_story(Path(run['projectPath']),run)
            result={'status':receipt['status'],'runId':run_id,'at':NOW().isoformat(),'receipt':str(folder/'receipt.json')}
            if receipt['status']!='PUBLISHED_VERIFIED':result['nextCheckAt']=(NOW()+timedelta(minutes=15)).isoformat()
            write(folder/'coordinator.json',result)
            if receipt.get('success')is True:
                url=receipt.get('url');parsed=urlsplit(url) if isinstance(url,str) else None
                # The reporting bridge accepts plain public links only. Preserve
                # native Story URLs verbatim in the receipt, including queries.
                links=[url] if parsed and not parsed.query and not parsed.fragment else [run['receipt']['facebook']] if run['receipt'].get('facebook') else []
                route_label='the owner-authorized normal VPS connection' if receipt.get('normalRoutePolicy') else 'the owner-authorized one-reel normal VPS connection' if receipt.get('oneRunDirectRoute') else 'the verified US route'
                notify('facebook-story-'+run_id+'-published','published','Story live: '+str(run.get('title','')),links=links,reports=[str(folder/'receipt.json')])
                if receipt.get('ramCleanup',{}).get('status')in {'HELD','DEFERRED','COMPLETE_WITH_SAFE_HOLDS'}:
                    notify('facebook-story-'+run_id+'-ram-cleanup','attention','The Facebook Story is verified public, but its reserved RAM assets need a cleanup check. Existing publications remain verified.',reports=[str(folder/'receipt.json')])
            else:
                notify('facebook-story-'+run_id,'attention','The Facebook Story needs attention. The existing Facebook Reel and YouTube Short remain verified; no duplicate upload is allowed.',reports=[str(folder/'receipt.json')])
            return result
        except Exception as error:
            # No core status/receipt/ledger mutation. If a subprocess was killed,
            # its durable attempt makes the next helper invocation read-only.
            result={'status':'STORY_CHECK_HELD','runId':run_id,'at':NOW().isoformat(),
                    'nextCheckAt':(NOW()+timedelta(minutes=15)).isoformat(),'errorType':type(error).__name__,
                    'reason':'Story helper or route needs reconciliation; verified Reel unchanged'}
            write(folder/'coordinator.json',result)
            notify('facebook-story-'+run_id,'attention',result['reason'],reports=[str(folder/'coordinator.json')])
            return result
def share_story(run_id):
    assert_enabled()
    assert run_id and re.fullmatch(r'\d{8}T\d{6}Z',run_id),'A registered run ID is required'
    with lock('publisher') as acquired:
        if not acquired:return {'status':'ALREADY_RUNNING'}
        return _share_story_locked(run_id)
def _pending_story(records):
    if not (ROOT/'scripts/facebook_stories.py').is_file():return None
    try:a=stories_authorization()
    except (OSError,ValueError,AssertionError):return None
    if not a:return None
    for run in records:
        try:
            if story_due(run,a):return run,a
        except (OSError,ValueError,TypeError):
            # Unreadable supplementary evidence never licenses another Story
            # upload or interrupts the main Reel queue.
            write(story_folder(run)/'coordinator.json',{'status':'STORY_STATE_UNREADABLE','runId':run['id'],'at':NOW().isoformat(),'reason':'Inspect existing Story evidence; no automatic upload'})
            notify('facebook-story-'+run['id']+'-unreadable','attention','Facebook Story evidence is unreadable; automatic Story upload is held. The main Reel workflow continues.',reports=[str(story_folder(run)/'coordinator.json')])
    return None
def owner_post(run_id,owner_approval):
    """Publish one explicitly approved held export; preserve its blocked review.

    This action never runs a producer or treats unavailable audio perception as
    a passed independent review. The separate owner gate must bind the exact
    export, review, metadata, standing authorization and accepted limitations.
    Normal autonomous publication has no access to this exception path.
    """
    c=assert_enabled()
    with lock('publisher') as acquired:
        if not acquired:return {'status':'ALREADY_RUNNING'}
        return _owner_post_locked(run_id,owner_approval,c)

QUEUED_OWNER_RUN='20261004T151953Z'
# The owner-approved repair must be independently sealed before enabling its
# exact hash. An empty value deliberately cannot authorize a queued export.
QUEUED_OWNER_VIDEO_SHA='b37bc6bdec5f7a5a1bda4cfd9a9d96a67c7d877b3af0c96c3a4b17d3e6ea83ca'
QUEUED_OWNER_PROJECT='remotion-auto-beatles-ringo-ticket-shoulder-20261004T151953Z'

def _protected_owner_queue_bytes(path,root,label):
    raw=_owned_request_bytes(path,root,32*1024,label)
    metadata=Path(path).lstat()
    assert stat.S_IMODE(metadata.st_mode)==0o600 and metadata.st_nlink==1,label+' must have mode0600 and one hard link'
    return raw

def _finish_owner_queue(path,request,request_sha,result,run,terminal):
    report_path=ROOT/'state/owner-publication-results'/f'{QUEUED_OWNER_RUN}.json'
    report={'schemaVersion':1,'status':result['status'],'runId':QUEUED_OWNER_RUN,
            'videoSha256':request['videoSha256'],'requestPath':str(path),'requestSha256':request_sha,
            'approvalSha256':request['approvalSha256'],'terminalQueueStatus':terminal,
            'publicationReserved':bool(run.get('publishStartedAt') or run.get('receipt')),
            'publicationStartedAt':run.get('publishStartedAt'),'publicationStatus':run.get('status'),
            'recordedAt':NOW().isoformat()}
    if result.get('reason'):report['reason']=result['reason']
    write(report_path,report)
    saved=dict(request,status=terminal,finishedAt=report['recordedAt'],
               resultPath=str(report_path),resultSha256=sha(report_path))
    write(path,saved)
    return report

def _queued_owner_publication(c):
    """Existing minute publisher only; one exact-cut request, never a new worker."""
    folder=ROOT/'state/owner-publication-requests';path=folder/f'{QUEUED_OWNER_RUN}.json'
    if not path.exists() and not path.is_symlink():return None
    request=None;request_sha=None;valid_pending=False;fingerprint=None
    try:
        info=path.lstat()
        fingerprint={key:getattr(info,key) for key in ('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns','st_mode','st_nlink')}
        held_path=ROOT/'state/owner-publication-request-held.json'
        if held_path.is_file():
            held=json.loads(_protected_owner_queue_bytes(held_path,held_path.parent,'Held owner request evidence'))
            assert isinstance(held,dict),'Held owner request evidence must be an object'
            if held.get('requestPath')==str(path) and held.get('requestFingerprint')==fingerprint:return None
        raw=_protected_owner_queue_bytes(path,folder,'Queued owner publication request')
        request_sha=hashlib.sha256(raw).hexdigest();request=json.loads(raw)
        expected={'schemaVersion':1,'kind':'owner_publication_request','authorized':True,
                  'runId':QUEUED_OWNER_RUN,'projectPath':str(WORK/QUEUED_OWNER_PROJECT),
                  'videoSha256':QUEUED_OWNER_VIDEO_SHA,'userInstruction':'post',
                  'approvalPath':str(ROOT/'state/owner-publication-approvals'/f'{QUEUED_OWNER_RUN}.json')}
        assert re.fullmatch(r'[a-f0-9]{64}',QUEUED_OWNER_VIDEO_SHA),'Queued owner export is not independently sealed'
        assert isinstance(request,dict),'Queued owner request must be an object'
        for key,value in expected.items():
            assert request.get(key)==value and type(request.get(key))is type(value),'Queued owner request scope differs: '+key
        required=set(expected)|{'status','approvalSha256','requestedAt','expiresAt'}
        assert required<=set(request)<=required|{'finishedAt','resultPath','resultSha256'},'Queued owner request fields differ'
        assert isinstance(request['approvalSha256'],str) and isinstance(request['requestedAt'],str) and isinstance(request['expiresAt'],str),'Invalid queued owner request field type'
        assert re.fullmatch(r'[a-f0-9]{64}',request['approvalSha256'] or ''),'Invalid queued approval hash'
        assert request['status'] in {'PENDING','CONSUMED','HELD'},'Invalid queued owner request status'
        requested=datetime.fromisoformat(request['requestedAt'].replace('Z','+00:00'))
        expires=datetime.fromisoformat(request['expiresAt'].replace('Z','+00:00'))
        assert requested.tzinfo and expires.tzinfo and timedelta(0)<expires-requested<=timedelta(hours=24),'Invalid queued owner request lifetime'
        run=read(ROOT/'runs'/QUEUED_OWNER_RUN/'run.json')
        assert run.get('id')==QUEUED_OWNER_RUN and run.get('projectPath')==request['projectPath'] and run.get('videoSha256')==QUEUED_OWNER_VIDEO_SHA,'Queued owner run/export differs'
        report_path=ROOT/'state/owner-publication-results'/f'{QUEUED_OWNER_RUN}.json'
        if request['status']!='PENDING':
            assert request.get('resultPath')==str(report_path),'Queued owner result path differs'
            report_raw=_protected_owner_queue_bytes(report_path,report_path.parent,'Queued owner publication result')
            assert hashlib.sha256(report_raw).hexdigest()==request.get('resultSha256'),'Queued owner result changed'
            report=json.loads(report_raw)
            assert isinstance(report,dict),'Queued owner result must be an object'
            for key,value in {'runId':QUEUED_OWNER_RUN,'videoSha256':QUEUED_OWNER_VIDEO_SHA,
                              'requestPath':str(path),'approvalSha256':request['approvalSha256'],
                              'terminalQueueStatus':request['status']}.items():
                assert report.get(key)==value,'Queued owner result binding differs: '+key
            if request['status']=='HELD':return None
            assert report.get('publicationReserved')is True and (run.get('publishStartedAt') or run.get('receipt')),'Consumed owner request has no durable publication reservation'
            return None
        assert requested<=NOW()<expires,'Queued owner request is future-dated or expired'
        assert not any(key in request for key in ('finishedAt','resultPath','resultSha256')),'Pending owner request already has a terminal result'
        valid_pending=True
        approval_path=Path(request['approvalPath'])
        approval_raw=_protected_owner_queue_bytes(approval_path,approval_path.parent,'Queued owner approval')
        assert hashlib.sha256(approval_raw).hexdigest()==request['approvalSha256'],'Queued owner approval changed'
        reserved=run.get('publishStartedAt') or run.get('receipt') or run.get('ownerPublication')
        reserved=reserved or any(entry.get('id')==QUEUED_OWNER_RUN or entry.get('projectPath')==request['projectPath'] for entry in publications())
        if reserved:
            result={'status':'RESERVATION_REQUIRES_RECONCILIATION','reason':'An existing publication reservation is never retried by the queued request'}
            terminal='CONSUMED' if run.get('publishStartedAt') or run.get('receipt') else 'HELD'
            return _finish_owner_queue(path,request,request_sha,result,run,terminal)
        result=_owner_post_locked(QUEUED_OWNER_RUN,approval_path,c,request['approvalSha256'])
        if result['status'] in {'WAITING_FOR_GAP','PLATFORM_COOLDOWN','DAILY_LIMIT','PUBLISHER_RUNTIME_HELD','ARTIST_FOCUS_HELD'}:
            return dict(result,ownerRequestPath=str(path))
        run=read(ROOT/'runs'/QUEUED_OWNER_RUN/'run.json')
        assert run.get('publishStartedAt'),'Queued owner action ended without a publication reservation'
        return _finish_owner_queue(path,request,request_sha,result,run,'CONSUMED')
    except (AssertionError,OSError,ValueError,TypeError,KeyError,UnicodeError) as error:
        result={'status':'OWNER_REQUEST_HELD','runId':QUEUED_OWNER_RUN,'reason':failure_text(error)}
        if valid_pending:
            run=read(ROOT/'runs'/QUEUED_OWNER_RUN/'run.json')
            terminal='CONSUMED' if run.get('publishStartedAt') or run.get('receipt') else 'HELD'
            report=_finish_owner_queue(path,request,request_sha,result,run,terminal)
            notify('owner-queue-held-'+QUEUED_OWNER_RUN,'attention','The exact owner-requested publication is held. No uncertain upload will be repeated.',reports=[str(ROOT/'state/owner-publication-results'/f'{QUEUED_OWNER_RUN}.json')])
            return report
        held_path=ROOT/'state/owner-publication-request-held.json'
        write(held_path,dict(result,at=NOW().isoformat(),requestPath=str(path),
                             requestSha256=request_sha,requestFingerprint=fingerprint))
        notify('owner-queue-held-'+QUEUED_OWNER_RUN,'attention','The protected owner-publication request is invalid or expired. It was not uploaded; unchanged held evidence will not suppress later ordinary reels.',reports=[str(held_path)])
        return result

def _owner_post_locked(run_id,owner_approval,c,expected_approval_sha=None):
    # Caller holds the canonical publisher lock for this entire operation.
    assert isinstance(run_id,str) and re.fullmatch(r'\d{8}T\d{6}Z',run_id),'A registered run ID is required'
    assert owner_approval,'A protected exact-file owner approval is required'
    approval_path=Path(owner_approval)
    expected_path=ROOT/'state/owner-publication-approvals'/f'{run_id}.json'
    assert approval_path==expected_path,'Owner approval must use the registered run path'
    approval_raw=_owned_request_bytes(approval_path,expected_path.parent,32*1024,'Owner publication approval')
    assert expected_approval_sha is None or hashlib.sha256(approval_raw).hexdigest()==expected_approval_sha,'Queued owner approval changed'
    approval=json.loads(approval_raw)
    assert approval.get('runId')==run_id and approval.get('authorized')is True,'Owner approval identity differs'
    run=read(ROOT/'runs'/run_id/'run.json')
    assert run['id']==run_id and run['status']=='BLOCKED','Only this held unpublished run may use owner approval'
    assert run.get('producerPhaseActive')is not True,'The same run still has an active producer'
    assert not run.get('publishStartedAt') and not run.get('receipt') and not run.get('ownerPublication'),'An existing publication reservation must be reconciled, never repeated'
    project=Path(run['projectPath'])
    assert project.is_absolute() and project==project.resolve() and project.is_relative_to(WORK),'Invalid project path'
    assert approval.get('projectPath')==str(project),'Owner approval refers to another project'
    attempts=list((project/'publish').glob('*upload-attempt.json'))+list((project/'publish').glob('*upload-receipt.json'))
    assert not attempts and not (project/'publish/final-receipt.json').exists(),'Existing upload evidence requires reconciliation, not another post'
    _check_requested_artist(run,project)
    artist_hold=_artist_focus_publication_hold(run)
    if artist_hold:return artist_hold
    hold=ROOT/'state/platform-hold.json'
    if hold.exists() and NOW()<datetime.fromisoformat(read(hold)['until']):
        return {'status':'PLATFORM_COOLDOWN','hold':read(hold),'runId':run_id}
    ledger=reconcile_ledger();now=NOW();day=date_local(now,c)
    assert not any(entry.get('id')==run_id or entry.get('projectPath')==str(project) for entry in ledger),'Existing publication ledger reservation requires reconciliation, not another post'
    today=[entry for entry in ledger if date_local(datetime.fromisoformat(entry['at']),c)==day]
    if len(today)>=c['targetDailyReels']:return {'status':'DAILY_LIMIT','runId':run_id}
    if ledger:
        latest=max(datetime.fromisoformat(entry['at']) for entry in ledger)
        if (now-latest).total_seconds()<c['minimumGapMinutes']*60:
            return {'status':'WAITING_FOR_GAP','runId':run_id,'nextEligibleAt':(latest+timedelta(minutes=c['minimumGapMinutes'])).isoformat()}
    validate=module('fls_owner_validation',ROOT/'production/validate.py')
    gate=validate.validate_owner_release(project,ROOT/'config/authorization.json',WORK,approval_path)
    assert gate.get('status')=='READY_TO_PUBLISH','Owner release gate: '+json.dumps(gate.get('blockedReasons',[]))[:1500]
    owner=gate['ownerApproval']
    assert owner['runId']==run_id and owner['path']==str(approval_path) and owner['sha256']==sha(approval_path),'Owner approval changed during validation'
    assert expected_approval_sha is None or owner['sha256']==expected_approval_sha,'Queued owner approval changed during validation'
    review_bypass=owner.get('exceptionCode')=='OWNER_REQUESTED_REVIEW_BYPASS'
    if review_bypass:
        adapter=module('fls_exact_revolution_owner_adoption',ROOT/'scripts/revolution_owner_release.py')
        adapter.stopped(run)
        assert gate['videoSha256']==approval['videoSha256']==adapter.VIDEO and run['id']==adapter.RUN and run['videoSha256']==adapter.PRIOR_VIDEO,'Exact owner bypass identity differs'
    else:
        assert gate['videoSha256']==approval['videoSha256']==run['videoSha256'],'Owner gate/export identity differs'
    runtime_hold=_publication_runtime_hold(run)
    if runtime_hold:return runtime_hold
    if review_bypass:adapter.adopt(run,gate,approval,project)
    gate_path=project/'qa/owner-release-gate.json';write(gate_path,gate)
    run['ownerPublication']={'approvalPath':str(approval_path),'approvalSha256':owner['sha256'],
                             'gatePath':str(gate_path),'gateSha256':sha(gate_path),
                             'userInstruction':owner['userInstruction'],'exceptionCode':owner['exceptionCode'],
                             'independentReviewStatus':owner['independentReviewStatus'],'perceptualListeningClaimed':False}
    if review_bypass:run['ownerPublication'].update(currentReviewStatus=owner['currentReviewStatus'],historicalBlockedReviewStatus='BLOCKED',independentApprovalClaimed=False,acceptedReviewContext=owner['acceptedReviewContext'])
    run['priorProductionHold']={'status':run['status'],'failure':run.get('failure'),'repairReason':run.get('repairReason')}
    run.update(status='PUBLISHING',slot='owner-immediate:'+run_id,publishStartedAt=NOW().isoformat())
    put(run);ledger=reconcile_ledger() # Durable reservation precedes every API mutation.
    try:
        pub=module('fls_auto_publisher',ROOT/'scripts/publisher.py')
        receipt=pub.publish_project(project,run)
        run.update(status=receipt['status'],receipt=receipt,finishedAt=NOW().isoformat());put(run)
    except Exception as error:
        run.update(status='PUBLICATION_HELD',failure=str(error)[:1500],finishedAt=NOW().isoformat());put(run)
        notify('owner-publish-'+run_id,'attention','Owner-approved publication needs reconciliation; no duplicate upload will be attempted. '+run['failure'],reports=[str(ROOT/'runs'/run_id/'run.json')])
    for entry in ledger:
        if entry['id']==run_id:entry.update(status=run['status'],at=NOW().isoformat())
    write(ROOT/'state/publications.json',ledger)
    pending=_pending_story([run]);story_result=None
    if pending:story_result=_share_story_locked(run_id,pending[1])
    if str(run['status']).startswith('PUBLISHED_VERIFIED'):
        notify('owner-publish-'+run_id+'-verified','recovered','The owner-requested reel is verified public through the US route: '+run['title']+('. The current independent review was cancelled at your request; the earlier blocked review and accepted concern remain recorded.' if review_bypass else '. The independent audio-perception limitations remain recorded; no listening approval is claimed.'),links=[run['receipt']['facebook'],run['receipt']['youtube']],reports=[str(ROOT/'runs'/run_id/'run.json'),str(approval_path)])
    return dict(run,facebookStory=story_result) if story_result else run
def recover_preupload(run_id):
    """Recover a provably empty preparation failure; never retry an API attempt.

    The canonical publisher writes preparation artifacts before *any* network
    action. An absent/empty, owned publication directory plus an unchanged
    complete release gate is required. Preserve the aborted reservation and
    missed slot; a later ordinary timer invocation still performs preflight.
    """
    return _recover_preupload(run_id)

def recover_preflight(run_id):
    """Operator audit of the specific read-only Facebook inventory failure.

    Preserve preparation evidence; never recover an API mutation or an unknown
    failure. This action is local only. Publication still needs fresh complete
    identity/inventory preflight, the canonical lock and every release gate.
    """
    return _recover_preupload(run_id,read_only_preflight=True)

def _publication_process_snapshot(project,run_id,proc_root=Path('/proc')):
    """Local proof that this user's exact project helpers have stopped.

    The publisher lock proves coordinator exclusion. Its children start their
    own sessions, so the lock alone does not prove that a helper has exited.
    An unreadable same-user process makes this audit fail closed.
    """
    project=Path(project);active=[];scanned=0
    helper_names={'publish.py','publish-job.py','us-route.py','reconcile_before_publish.py',
                  'verify-metadata.py','verify-covers.py'}
    scripts={str(project/'scripts'/name) for name in helper_names}
    coordinator=str(ROOT/'scripts/control.py')
    for process in sorted(Path(proc_root).iterdir(),key=lambda p:p.name):
        if not process.name.isdecimal() or int(process.name)==os.getpid():continue
        try:
            if process.stat().st_uid!=os.getuid():continue
            argv=[arg.decode('utf-8','surrogateescape') for arg in (process/'cmdline').read_bytes().split(b'\0') if arg]
            if not argv:
                assert re.search(r'^State:\s+Z\b',(process/'status').read_text(),re.M),'An existing same-user process has no inspectable command line'
                continue
        except FileNotFoundError as error:
            if not process.exists():continue # A disappearing PID is stopped.
            raise AssertionError('Cannot inspect an existing same-user process: '+process.name) from error
        except (OSError,RuntimeError) as error:
            raise AssertionError('Cannot prove the same-user process table is stopped: '+process.name) from error
        scanned+=1
        matches=[]
        for arg in argv:
            candidate=Path(arg)
            if candidate.name not in helper_names:continue
            if not candidate.is_absolute():
                try:candidate=(process/'cwd').resolve(strict=True)/candidate
                except FileNotFoundError as error:
                    if not process.exists():break
                    raise AssertionError('Cannot inspect an existing same-user process: '+process.name) from error
                except (OSError,RuntimeError) as error:
                    raise AssertionError('Cannot locate a same-user publication helper: '+process.name) from error
            if str(candidate.resolve()) in scripts:matches.append(arg)
        if coordinator in argv and '--run-id' in argv:
            pos=argv.index('--run-id')
            if pos+1<len(argv) and argv[pos+1]==run_id:matches.append('exact-run coordinator')
        if matches:active.append({'pid':int(process.name),'matchedProjectHelpers':matches})
    return {'sameUserProcessesScanned':scanned,'activeProjectProcesses':active,
            'sameUserProcessTableReadable':True,'checkedAt':NOW().isoformat()}

def reconcile_preflight(run_id):
    """Record a stopped, failed read-only preflight; never authorize a retry."""
    assert_enabled()
    assert isinstance(run_id,str) and re.fullmatch(r'\d{8}T\d{6}Z',run_id),'Invalid run ID'
    with lock('publisher') as acquired:
        if not acquired:return {'status':'ALREADY_RUNNING'}
        path=ROOT/'runs'/run_id/'run.json';run=read(path);run_sha=sha(path)
        assert run.get('id')==run_id and run.get('status')=='PUBLISHING' and run.get('publishStartedAt'),'Only an abandoned active publication can be reconciled'
        assert run.get('producerPhaseActive') is not True and not any(run.get(k) for k in ('receipt','ownerPublication','archive','preflightInterruptionReconciliation')),'Existing receipt, exception, archive or reconciliation requires separate inspection'
        project=Path(run.get('projectPath',''))
        assert project.is_absolute() and project.resolve()==project and project.parent==WORK and project.name.startswith('remotion-auto-') and project.is_dir(),'Unexpected publication project'
        process_proof=_publication_process_snapshot(project,run_id)
        assert process_proof['sameUserProcessTableReadable'] is True and not process_proof['activeProjectProcesses'],'Exact project publication processes are still active'
        folder=project/'publish'
        expected={'cover-selection.json','gate-inputs.json','preflight-run.log','facebook-description.txt',
                  'facebook-upload.json','authorization.json','youtube-inventory.json','facebook-batch.json',
                  'youtube-upload.json','preflight-error.json'}
        assert not folder.is_symlink() and folder.is_dir() and folder.stat().st_uid==os.getuid(),'Owned preparation directory is missing'
        assert {p.name for p in folder.iterdir()}==expected,'Upload, receipt or unknown publication evidence requires separate reconciliation'
        preparation={}
        for artifact in folder.iterdir():
            info=artifact.lstat()
            assert stat.S_ISREG(info.st_mode) and info.st_uid==os.getuid() and not artifact.is_symlink(),'Unsafe preparation evidence'
            preparation[artifact.name]=sha(artifact)
        stories=ROOT/'runs'/run_id/'facebook-stories'
        assert not stories.is_symlink() and (not stories.exists() or stories.is_dir() and not any(stories.iterdir())),'Story evidence requires separate reconciliation'
        ledger_path=ROOT/'state/publications.json';ledger=publications();ledger_sha=sha(ledger_path)
        entries=[entry for entry in ledger if entry.get('id')==run_id or entry.get('projectPath')==str(project)]
        assert len(entries)==1 and entries[0].get('id')==run_id and entries[0].get('projectPath')==str(project) and entries[0].get('sha256')==run.get('videoSha256'),'Exactly one matching publication reservation is required'
        entry=entries[0]
        assert entry.get('status')=='PUBLISHING' and entry.get('at')==run['publishStartedAt'] and entry.get('slot')==run.get('slot'),'Current reservation differs from the active publication'
        started=datetime.fromisoformat(run['publishStartedAt'].replace('Z','+00:00'))
        error=read(folder/'preflight-error.json')
        message='Facebook inventory page still fails after smaller read-only batches'
        assert error.get('type')=='RuntimeError' and error.get('message')==message and error.get('new_upload_retry_allowed')is False,'Not the supported read-only preflight failure'
        failed=datetime.fromisoformat(error.get('at','').replace('Z','+00:00'))
        assert started.tzinfo and failed.tzinfo and started<failed<=NOW(),'Preflight error is not fresh for this reservation'
        log_raw=(folder/'preflight-run.log').read_bytes()
        history=run.get('preflightRecoveryHistory',[])
        assert isinstance(history,list) and len(history)<=1,'Unknown previous preflight history'
        if history:
            prior=history[0];audit_path=Path(prior.get('auditPath',''))
            raw=_owned_request_bytes(audit_path,ROOT/'runs'/run_id,256*1024,'Previous preflight recovery audit')
            proof=json.loads(raw)
            assert hashlib.sha256(raw).hexdigest()==prior.get('auditSha256') and proof.get('status')=='READ_ONLY_PREFLIGHT_ABORTED_VERIFIED' and proof.get('runId')==run_id and proof.get('projectPath')==str(project) and proof.get('videoSha256')==run['videoSha256'],'Previous read-only recovery audit changed'
            preserved=proof.get('preservedPreparationSha256',{})
            assert len(preserved)==10,'Previous preparation preservation is incomplete'
            prefix=None
            for file,digest in preserved.items():
                artifact=Path(file)
                assert artifact.is_absolute() and artifact.resolve()==artifact and artifact.is_relative_to(ROOT/'runs'/run_id) and artifact.is_file() and sha(artifact)==digest,'Previous preparation preservation changed'
                if artifact.name=='preflight-run.log':prefix=artifact.read_bytes()
            assert prefix and log_raw.startswith(prefix),'Original preflight trace changed'
            log_raw=log_raw[len(prefix):]
        log=[json.loads(line) for line in log_raw.decode().splitlines() if line.strip()]
        assert len(log)==2 and set(log[0])=={'exit_check','command_requested'} and log[0]['command_requested']is True and log[1]=={'error':'RuntimeError','message':message},'Fresh preflight trace is unknown or incomplete'
        route=log[0]['exit_check'];route_script=project/'scripts/us-route.py'
        expected_ip=re.search(r"^EXPECTED_IP=['\"]([^'\"]+)['\"]$",route_script.read_text(),re.M)
        assert expected_ip and route.get('ip')==expected_ip.group(1) and route.get('country')=='US' and route.get('expected_ip_matched')is True and route.get('transports')=='requests + httplib2','Fresh US route proof differs from the configured project'
        log_mtime=(folder/'preflight-run.log').stat().st_mtime
        assert started.timestamp()<=log_mtime<=NOW().timestamp()+1 and abs(log_mtime-failed.timestamp())<=1,'Preflight log is not fresh for the saved error'
        approval=read(folder/'authorization.json');standing=read(ROOT/'config/authorization.json')
        assert approval.get('instruction') in {'autonomous_post','owner_timing_post'} and approval.get('runId')==run_id and approval.get('approvedSha256')==run['videoSha256'],'Prepared publication authorization differs'
        authorized=datetime.fromisoformat(approval.get('authorizedAt','').replace('Z','+00:00'))
        assert authorized.tzinfo and started<=authorized<failed,'Prepared authorization is not tied to this reservation'
        assert approval.get('standingAuthorizationSha256')==sha(ROOT/'config/authorization.json') and approval.get('maximumNewUploadsPerPlatform')==1 and approval.get('requiredUploadCountry')=='US' and approval.get('directFallbackAllowed')is False and approval.get('modifyExistingUploads')is False,'Prepared standing authorization changed'
        assert approval.get('facebookPageId')==standing.get('facebookPageId') and approval.get('youtubeChannelId')==standing.get('youtubeChannelId'),'Prepared publication account differs'
        metadata=approval.get('approvedMetadata',{})
        assert set(metadata)=={'youtube-upload.json','facebook-upload.json','facebook-batch.json','facebook-description.txt'} and all(preparation[name]==digest for name,digest in metadata.items()),'Prepared publication metadata changed'
        if approval['instruction']=='owner_timing_post':
            timing=run.get('immediatePublicationRequest',{});request_path=ROOT/'state/immediate-publication-requests'/f'{run_id}.json'
            raw=_owned_request_bytes(request_path,request_path.parent,32768,'Reserved immediate request')
            info=request_path.lstat()
            assert stat.S_IMODE(info.st_mode)==0o600 and info.st_nlink==1,'Reserved immediate request is not private and singly linked'
            assert timing.get('path')==str(request_path) and timing.get('sha256')==hashlib.sha256(raw).hexdigest()==approval.get('immediateRequestSha256') and approval.get('immediateRequest')==str(request_path),'Reserved immediate request changed'
            assert approval.get('independentReviewStatus')=='PASS' and approval.get('qualityExceptionUsed')is False,'Timing authorization must preserve independent PASS'
        seal=read(folder/'gate-inputs.json')
        assert isinstance(seal,dict) and seal,'Prepared release input seal is missing'
        for file,digest in seal.items():
            artifact=Path(file)
            assert artifact.is_absolute() and artifact.resolve()==artifact and artifact.is_relative_to(WORK) and artifact.is_file() and sha(artifact)==digest,'Prepared release evidence changed: '+str(file)
        assert read(project/'qa/production-review.json').get('status')=='PASS','Independent review changed'
        script_auth=re.search(r"^AUTHORIZATION_SHA256 = ['\"]([a-f0-9]{64})['\"]$",(project/'scripts/publish.py').read_text(),re.M)
        assert script_auth and script_auth.group(1)==preparation['authorization.json'],'Prepared publisher is not bound to the authorization'
        # Recheck after hashing evidence: no unowned/orphan helper may race this
        # local status correction. This action never calls a publisher or API.
        final_process_proof=_publication_process_snapshot(project,run_id)
        assert final_process_proof['sameUserProcessTableReadable'] is True and not final_process_proof['activeProjectProcesses'],'Exact project publication processes became active'
        assert sha(path)==run_sha and sha(ledger_path)==ledger_sha and {p.name:sha(p) for p in folder.iterdir()}==preparation,'Publication state changed during reconciliation'
        report=ROOT/'runs'/run_id/'preflight-interruption-reconciliation.json'
        assert not report.exists() and not report.is_symlink(),'Interruption was already audited'
        at=NOW().isoformat()
        audit={'schemaVersion':1,'status':'STOPPED_READ_ONLY_PREFLIGHT_FAILED','runId':run_id,'at':at,
               'projectPath':str(project),'videoSha256':run['videoSha256'],'originalRun':run,
               'originalRunSha256':run_sha,'originalLedger':dict(entry),'originalLedgerSha256':ledger_sha,
               'publicationPreparationSha256':preparation,'processProof':[process_proof,final_process_proof],
               'failureRecordedAt':error['at'],'uploadRoute':route,'networkActions':0,'apiMutationAttempts':0,
               'newUploadAuthorizedByReconciliation':False,'retryAuthorized':False,
               'nextAction':'Inspect the failed read-only inventory; preserve the existing reservation. No upload retry is authorized.'}
        write(report,audit);os.chmod(report,0o600)
        reconciliation={'auditPath':str(report),'auditSha256':sha(report),'recordedAt':at,
                        'originalPublishStartedAt':run['publishStartedAt'],'status':audit['status']}
        run.update(status='PUBLICATION_HELD',finishedAt=at,preflightInterruptionReconciliation=reconciliation,
                   failure='Read-only preflight failed after coordinator interruption; no upload attempted. Existing reservation retained; no retry authorized.')
        put(run);entry.update(status='PUBLICATION_HELD',preflightInterruptionReconciliation=reconciliation)
        write(ledger_path,ledger)
        notify('preflight-interruption-'+run_id,'attention',run['failure'],reports=[str(report),str(path)])
        return {'status':'PUBLICATION_HELD','runId':run_id,'audit':str(report),'uploaded':False,'retryAuthorized':False}

def _exact_missing_inventory_baseline_failure(run_id,run,project,error):
    """One exact stopped metadata failure before any upload; no generic retry."""
    return (run_id=='20261106T153929Z' and run.get('id')==run_id
            and run.get('videoSha256')=='e8499decf3c8f06ee3a6c43c71855a7259b4804db885426783f2a5614f332770'
            and Path(project).name=='remotion-auto-prince-perks-v4-20261106T153929Z'
            and error.get('type')=='FileNotFoundError'
            and error.get('message')=="[Errno 2] No such file or directory: '"+str(Path(project)/'research/facebook-inventory.json')+"'"
            and error.get('new_upload_retry_allowed') is False)

def _recover_preupload(run_id,read_only_preflight=False):
    assert_enabled()
    assert isinstance(run_id,str) and re.fullmatch(r'\d{8}T\d{6}Z',run_id),'Invalid run ID'
    with lock('publisher') as acquired:
        if not acquired:return {'status':'ALREADY_RUNNING'}
        path=ROOT/'runs'/run_id/'run.json';run=read(path)
        assert run.get('id')==run_id and run.get('status')=='PUBLICATION_HELD','Only a held publication can be audited'
        assert run.get('producerPhaseActive') is not True and run.get('publishStartedAt'),'Publication reservation or stopped state is missing'
        assert not run.get('receipt') and not run.get('ownerPublication') and not run.get('archive'),'Existing receipt, owner exception or archive requires its own reconciliation'
        project=Path(run.get('projectPath',''))
        assert project.is_absolute() and project.resolve()==project and project.parent==WORK and project.name.startswith('remotion-auto-') and project.is_dir(),'Unexpected publication project'
        publish_dir=project/'publish'
        assert not publish_dir.is_symlink(),'Publication directory cannot be a symlink'
        preparation={}
        if read_only_preflight:
            assert not run.get('preflightRecoveryHistory'),'Read-only preflight recovery was already used; inspect the new failure'
            expected={'cover-selection.json','gate-inputs.json','preflight-run.log','facebook-description.txt',
                      'facebook-upload.json','authorization.json','youtube-inventory.json','facebook-batch.json',
                      'youtube-upload.json','preflight-error.json'}
            assert publish_dir.is_dir() and publish_dir.stat().st_uid==os.getuid(),'Owned preparation directory is missing'
            assert {p.name for p in publish_dir.iterdir()}==expected,'Unexpected publication evidence; reconcile without uploading'
            for artifact in publish_dir.iterdir():
                info=artifact.lstat()
                assert stat.S_ISREG(info.st_mode) and info.st_uid==os.getuid() and not artifact.is_symlink(),'Unsafe preparation evidence'
                preparation[artifact.name]=sha(artifact)
            error=read(publish_dir/'preflight-error.json')
            missing_baseline=_exact_missing_inventory_baseline_failure(run_id,run,project,error)
            assert (missing_baseline or error.get('type')=='RuntimeError' and error.get('message')=='Facebook inventory page still fails after smaller read-only batches') and error.get('new_upload_retry_allowed')is False,'Not the supported read-only inventory failure'
            assert run.get('failure','').startswith('preflight failed;'),'Failure occurred beyond read-only preflight'
            log=[json.loads(line) for line in (publish_dir/'preflight-run.log').read_text().splitlines() if line.strip()]
            assert len(log)==2 and set(log[0])=={'exit_check','command_requested'} and log[0]['command_requested']is True and log[1]=={'error':error['type'],'message':error['message']},'Preflight trace is unknown or incomplete'
            route=log[0]['exit_check']
            approval=read(publish_dir/'authorization.json')
            if missing_baseline:
                normal=module('fls_exact_inventory_recovery_route',ROOT/'scripts/normal_route_policy.py')
                assert normal.recorded_route_ok(project,route,run.get('normalRoutePolicy')) and approval.get('normalRoutePolicy')==run.get('normalRoutePolicy') and route.get('transports')=='requests + httplib2','Original owner normal-route proof is missing'
            else:
                assert route.get('country')=='US' and route.get('expected_ip_matched')is True and route.get('transports')=='requests + httplib2','Original route proof is missing'
            assert approval.get('instruction')=='autonomous_post' and approval.get('runId')==run_id and approval.get('approvedSha256')==run.get('videoSha256'),'Original publication approval differs'
            assert approval.get('standingAuthorizationSha256')==sha(ROOT/'config/authorization.json') and approval.get('maximumNewUploadsPerPlatform')==1,'Original standing authorization changed'
            assert approval.get('requiredUploadCountry')==('IN' if missing_baseline else 'US') and approval.get('directFallbackAllowed')is False and approval.get('modifyExistingUploads')is False,'Original publication scope differs'
            metadata=approval.get('approvedMetadata',{})
            assert set(metadata)=={'youtube-upload.json','facebook-upload.json','facebook-batch.json','facebook-description.txt'} and all(preparation[name]==digest for name,digest in metadata.items()),'Original approved publication metadata changed'
            assert approval.get('facebookPageId')==read(ROOT/'config/authorization.json').get('facebookPageId') and approval.get('youtubeChannelId')==read(ROOT/'config/authorization.json').get('youtubeChannelId'),'Original publication account differs'
            assert read(project/'qa/production-review.json').get('status')=='PASS','Independent review is not PASS'
            sealed=read(publish_dir/'gate-inputs.json')
            assert isinstance(sealed,dict) and sealed,'Original release input seal is missing'
            for file,digest in sealed.items():
                artifact=Path(file)
                assert artifact.is_absolute() and artifact.resolve()==artifact and artifact.is_relative_to(WORK) and artifact.is_file() and sha(artifact)==digest,'Original publication input changed: '+str(file)
        elif publish_dir.exists():
            info=publish_dir.stat()
            assert stat.S_ISDIR(info.st_mode) and info.st_uid==os.getuid() and not any(publish_dir.iterdir()),'Publication preparation/attempt evidence exists; reconcile remotely without another upload'
        stories=ROOT/'runs'/run_id/'facebook-stories'
        assert not stories.is_symlink() and (not stories.exists() or stories.is_dir() and not any(stories.iterdir())),'Story evidence exists; reconcile it without another upload'
        ledger=publications();entries=[x for x in ledger if x.get('id')==run_id]
        assert len(entries)==1 and entries[0].get('projectPath')==str(project) and entries[0].get('sha256')==run.get('videoSha256'),'Publication reservation does not identify this exact reel'
        gate_path=project/'qa/autopilot-gate.json';gate=read(gate_path)
        assert gate.get('status')=='READY_TO_PUBLISH' and gate.get('videoSha256')==run.get('videoSha256'),'Exact reviewed release gate is missing'
        assert gate.get('authorizationSha256')==sha(ROOT/'config/authorization.json'),'Standing authorization changed'
        evidence=gate.get('evidenceSha256')
        assert isinstance(evidence,dict) and evidence,'Reviewed evidence seal is missing'
        for file,digest in evidence.items():
            artifact=Path(file)
            assert artifact.is_absolute() and artifact.resolve()==artifact and artifact.is_relative_to(WORK) and artifact.is_file() and sha(artifact)==digest,'Reviewed evidence changed: '+str(file)
        pub=module('fls_recovery_publisher',ROOT/'scripts/publisher.py')
        delivery=read(project/'delivery.json')
        video=pub.asset_path(project,delivery.get('video'),'Video')
        cover=pub.asset_path(project,delivery.get('cover'),'Cover')
        assert sha(video)==delivery.get('sha256')==run.get('videoSha256'),'Reviewed export changed'
        validator=module('fls_recovery_validation',ROOT/'production/validate.py')
        fresh_gate=validator.validate(project,ROOT/'config/authorization.json',WORK)
        assert fresh_gate['status']=='READY_TO_PUBLISH','Current release gate: '+json.dumps(fresh_gate.get('blockedReasons'))[:1200]
        # No publisher.prepare/action/API call occurs in this recovery command.
        at=NOW().isoformat();history_key='preflightRecoveryHistory' if read_only_preflight else 'preuploadRecoveryHistory'
        history=run.get(history_key,[])
        assert isinstance(history,list),'Invalid reservation history'
        report=ROOT/'runs'/run_id/('preupload-recovery-'+NOW().strftime('%Y%m%dT%H%M%S.%fZ')+'.json')
        audit={'status':'PREUPLOAD_ABORTED_VERIFIED','runId':run_id,'at':at,'runSha256':sha(path),'projectPath':str(project),'originalSlot':run.get('slot'),'originalPublishStartedAt':run['publishStartedAt'],'originalFailure':run.get('failure'),'originalLedger':entries[0],'gateSha256':sha(gate_path),'currentGate':fresh_gate,'videoSha256':sha(video),'coverSha256':sha(cover),'publisherSha256':sha(ROOT/'scripts/publisher.py'),'publicationDirectoryEmpty':True,'networkActions':0,'newUploadAuthorizedByRecovery':False,'nextAction':'Existing timer only; fresh US identity and duplicate preflight at a future due slot'}
        if read_only_preflight:
            archive=ROOT/'runs'/run_id/('preflight-recovery-evidence-'+NOW().strftime('%Y%m%dT%H%M%S.%fZ'))
            archive.mkdir(mode=0o700)
            preserved={}
            for name,digest in preparation.items():
                src=publish_dir/name;dest=archive/name
                assert sha(src)==digest,'Preparation evidence changed during recovery'
                shutil.copy2(src,dest);os.chmod(dest,0o600)
                assert sha(dest)==digest,'Preservation copy changed'
                preserved[str(dest)]=digest
            audit.update(status='READ_ONLY_PREFLIGHT_ABORTED_VERIFIED',publicationDirectoryEmpty=False,
                         apiMutationAttempts=0,previousNetworkReadActions=True,
                         originalPreparationSha256=preparation,preservedPreparationSha256=preserved,
                         recoveryKind='facebook_inventory_read_only',
                         nextAction='Canonical publisher only; fresh complete US account and duplicate inventory preflight required')
        write(report,audit)
        attempt={'slot':run.get('slot'),'publishStartedAt':run['publishStartedAt'],'status':audit['status'],'auditPath':str(report),'auditSha256':sha(report),'recoveredAt':at}
        run.update(status='READY',readyAt=at);run[history_key]=history+[attempt]
        for key in ('slot','publishStartedAt','failure','finishedAt'):run.pop(key,None)
        put(run)
        entries[0].update(status=audit['status']);entries[0]['preflightRecovery' if read_only_preflight else 'preuploadRecovery']=attempt
        write(ROOT/'state/publications.json',ledger)
        notify('preupload-recovery-'+run_id,'recovered','The approved reel was held before any upload. Its exact export is restored to the queue with the failed reservation preserved; the existing publisher must complete fresh preflight.',reports=[str(report)])
        return {'status':'READY','runId':run_id,'audit':str(report),'uploaded':False}

def _verify_preflight_recovery(run,entry):
    history=run.get('preflightRecoveryHistory',[])
    assert len(history)==1 and entry.get('status')=='READ_ONLY_PREFLIGHT_ABORTED_VERIFIED' and entry.get('preflightRecovery')==history[-1],'Existing reservation requires reconciliation'
    audit=history[-1];path=Path(audit.get('auditPath',''))
    raw=_owned_request_bytes(path,ROOT/'runs'/run['id'],256*1024,'Read-only preflight recovery audit');proof=json.loads(raw)
    assert hashlib.sha256(raw).hexdigest()==audit.get('auditSha256') and proof.get('status')==entry['status'] and proof.get('runId')==run['id'] and proof.get('projectPath')==run['projectPath'] and proof.get('videoSha256')==run['videoSha256'],'Read-only preflight recovery audit changed'
    assert proof.get('networkActions')==0 and proof.get('apiMutationAttempts')==0 and proof.get('previousNetworkReadActions')is True and proof.get('publicationDirectoryEmpty')is False and proof.get('recoveryKind')=='facebook_inventory_read_only','Recovery is not a proved read-only failure'
    preserved=proof.get('preservedPreparationSha256',{})
    assert len(preserved)>=10,'Preserved preparation evidence is incomplete'
    for file,digest in preserved.items():
        artifact=Path(file)
        assert artifact.is_absolute() and artifact.resolve()==artifact and artifact.is_relative_to(ROOT/'runs'/run['id']) and artifact.is_file() and sha(artifact)==digest,'Preserved preflight evidence changed'

def _reserved_timing_request(run,approval):
    """Recheck a reserved request without making it a new READY approval."""
    path=ROOT/'state/immediate-publication-requests'/f"{run['id']}.json"
    raw=_owned_request_bytes(path,path.parent,32768,'Reserved immediate publication request')
    info=path.lstat();request=json.loads(raw);now=NOW();timing=run.get('immediatePublicationRequest',{})
    assert stat.S_IMODE(info.st_mode)==0o600 and info.st_nlink==1,'Reserved timing request is not private and singly linked'
    digest=hashlib.sha256(raw).hexdigest()
    assert timing.get('path')==str(path) and timing.get('sha256')==digest==approval.get('immediateRequestSha256') and approval.get('immediateRequest')==str(path),'Reserved timing request changed'
    assert type(request.get('schemaVersion'))is int and request['schemaVersion']==1 and request.get('authorized')is True and request.get('publishNow')is True,'Reserved timing authorization is missing'
    assert request.get('runId')==run['id'] and request.get('projectPath')==run['projectPath'] and request.get('userInstruction')==timing.get('userInstruction'),'Reserved timing request identifies another release'
    production_timing=TIMING_AUTHORIZATION.validate(ROOT,run,request,now)
    if production_timing:
        assert timing.get('productionRequest')==approval.get('productionRequest')==production_timing['productionRequest'],'Reserved production timing provenance changed'
        assert approval.get('originalInstruction')==request['userInstruction'],'Reserved original owner instruction changed'
    requested=datetime.fromisoformat(request['requestedAt'].replace('Z','+00:00'));expires=datetime.fromisoformat(request['expiresAt'].replace('Z','+00:00'))
    assert requested.tzinfo and expires.tzinfo and requested-timedelta(seconds=60)<=now<expires and timedelta(0)<expires-requested<=timedelta(hours=2),'Reserved timing request is stale, future or unbounded'
    override=request.get('overrideMinimumGapForThisRun',False)
    assert type(override)is bool and timing.get('overrideMinimumGapForThisRun',False)==approval.get('overrideMinimumGapForThisRun',False)==override,'Reserved spacing authorization changed'
    assert request.get('authorizationSha256')==sha(ROOT/'config/authorization.json')==approval.get('standingAuthorizationSha256'),'Reserved standing authorization changed'
    project=Path(run['projectPath']);delivery=read(project/'delivery.json')
    video=(project/Path(delivery['video'])).resolve();cover=(project/Path(delivery['cover'])).resolve()
    assert video.is_relative_to(project) and cover.is_relative_to(project) and video.is_file() and cover.is_file(),'Reserved assets escaped or disappeared'
    hashes={'videoSha256':sha(video),'coverSha256':sha(cover),'deliverySha256':sha(project/'delivery.json'),
            'postDraftSha256':sha(project/'output/post-draft.json'),'independentReviewSha256':sha(project/'qa/production-review.json')}
    assert hashes['videoSha256']==run['videoSha256']==delivery['sha256']==approval.get('approvedSha256') and hashes['coverSha256']==approval.get('approvedCoverSha256'),'Reserved reviewed assets changed'
    assert all(request.get(key)==value for key,value in hashes.items()),'Reserved approved artifact hashes changed'
    assert read(project/'qa/production-review.json').get('status')=='PASS' and approval.get('independentReviewStatus')=='PASS' and approval.get('qualityExceptionUsed')is False,'Continuation never waives independent review'
    return {'path':str(path),'sha256':digest,'requestedAt':request['requestedAt'],'expiresAt':request['expiresAt'],
            'overrideMinimumGapForThisRun':override,'artifactSha256':hashes}

def _continuation_limits(run,c,ledger,binding):
    hold=ROOT/'state/platform-hold.json'
    assert not hold.exists() or NOW()>=datetime.fromisoformat(read(hold)['until']),'Platform cooldown remains active'
    day=date_local(NOW(),c)
    # This is completion of a reserved slot. Counting it twice would reject
    # the already accepted eighth reservation; a ninth still cannot continue.
    today=[entry for entry in ledger if date_local(datetime.fromisoformat(entry['at']),c)==day]
    completion_count=len(today)+(0 if any(entry.get('id')==run['id'] for entry in today) else 1)
    assert completion_count<=c['targetDailyReels'],'Daily publication reservation cap exceeded'
    others=[entry for entry in ledger if entry.get('id')!=run['id']]
    if others:
        latest=max(datetime.fromisoformat(entry['at']) for entry in others)
        if NOW()-latest<timedelta(minutes=c['minimumGapMinutes']):
            prior=run.get('immediateSpacingOverride',{})
            assert binding['overrideMinimumGapForThisRun'] and prior.get('requestSha256')==binding['sha256'] and prior.get('userInstruction')==binding['userInstruction'] and binding['userInstruction'] in {'post now','Post one now'},'Current publication gap is not covered by the reserved authorization'

def canonical_json_sha(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def _protected_publication_audit_bytes(path,root,label):
    raw=_owned_request_bytes(path,root,256*1024,label)
    info=Path(path).lstat()
    assert stat.S_IMODE(info.st_mode)==0o600 and info.st_nlink==1,label+' must be private and singly linked'
    return raw

def owner_renew_preflight(run_id,request_path):
    """A distinct, one-use later owner instruction after the known v1 failure.

    The old timing request and consumed continuation remain unchanged. No
    ordinary timer invokes this action, and it cannot recover an API attempt.
    """
    c=assert_enabled();version='complete_ids_then_metadata_100_v2'
    assert isinstance(run_id,str) and re.fullmatch(r'\d{8}T\d{6}Z',run_id),'Invalid run ID'
    registered=ROOT/'state/owner-preflight-renewals'/f'{run_id}.json'
    assert request_path and Path(request_path)==registered,'Registered new owner renewal request is required'
    with lock('publisher') as acquired:
        if not acquired:return {'status':'ALREADY_RUNNING'}
        path=ROOT/'runs'/run_id/'run.json';run=read(path);run_sha=sha(path)
        assert run.get('id')==run_id and run.get('status')=='PUBLICATION_HELD' and run.get('publishStartedAt'),'Only the original held reservation may use renewal'
        assert run.get('producerPhaseActive')is not True and not any(run.get(key)for key in ('receipt','ownerPublication','archive','ownerPreflightRenewal')),'Existing outcome or owner renewal requires reconciliation without another upload'
        project=Path(run.get('projectPath',''))
        assert project.is_absolute() and project.resolve()==project and project.parent==WORK and project.name.startswith('remotion-auto-') and project.is_dir(),'Unexpected owner renewal project'
        raw=_protected_owner_queue_bytes(registered,registered.parent,'New owner preflight renewal');request=json.loads(raw);request_sha=hashlib.sha256(raw).hexdigest()
        assert type(request.get('schemaVersion'))is int and request['schemaVersion']==1 and request.get('authorized')is True and request.get('publishNow')is True,'New owner renewal authorization is missing'
        assert request.get('runId')==run_id and request.get('projectPath')==str(project) and request.get('userInstruction')=='post now' and request.get('exactUserInstruction')=='Bro post' and request.get('repairVersion')==version,'New owner renewal scope differs'
        assert request.get('runSha256')==run_sha,'Renewal is not bound to the current held run'
        prior=run.get('preflightContinuation',{})
        assert prior.get('status')=='FINISHED' and prior.get('outcome')=='PUBLICATION_HELD' and prior.get('repairVersion')=='complete_ids_then_metadata_v1' and request.get('priorContinuation')==prior and run.get('finishedAt')==prior.get('finishedAt'),'The consumed v1 continuation changed or is unfinished'
        prior_path=ROOT/'runs'/run_id/'preflight-continuation-audit.json'
        old_raw=_protected_publication_audit_bytes(prior_path,prior_path.parent,'Consumed v1 continuation audit');old=json.loads(old_raw)
        assert prior.get('auditPath')==str(prior_path) and prior.get('auditSha256')==hashlib.sha256(old_raw).hexdigest()==request.get('priorContinuationAuditSha256'),'Consumed v1 audit changed'
        assert old.get('status')=='CONTINUATION_RESERVED' and old.get('runId')==run_id and old.get('projectPath')==str(project) and old.get('videoSha256')==run['videoSha256'] and old.get('repairVersion')=='complete_ids_then_metadata_v1' and old.get('existingReservationOnly')is True and old.get('maximumContinuations')==1 and old.get('qualityExceptionUsed')is False,'Prior action is not the supported sealed v1 continuation'
        assert prior.get('originalPublishStartedAt')==old.get('originalPublishStartedAt')==run['publishStartedAt'] and old.get('originalSlot')==run.get('slot'),'Original reservation changed'
        original=old.get('originalHeldRun',{});ignored={'status','updatedAt','failure','finishedAt','preflightContinuation'}
        assert {k:v for k,v in run.items()if k not in ignored}=={k:v for k,v in original.items()if k not in ignored},'Reserved run inputs or previous history changed'
        finished=datetime.fromisoformat(prior['finishedAt'].replace('Z','+00:00'))
        requested=datetime.fromisoformat(request['requestedAt'].replace('Z','+00:00'));expires=datetime.fromisoformat(request['expiresAt'].replace('Z','+00:00'))
        assert all(value.tzinfo for value in (finished,requested,expires)) and finished<requested<=NOW()<expires and timedelta(0)<expires-requested<=timedelta(hours=2),'Renewal must be a fresh owner instruction after the failed v1 outcome'
        process_proof=_publication_process_snapshot(project,run_id)
        assert process_proof['sameUserProcessTableReadable']is True and not process_proof['activeProjectProcesses'],'Exact project publication helpers are active'
        folder=project/'publish';expected={'cover-selection.json','gate-inputs.json','preflight-run.log','facebook-description.txt',
                  'facebook-upload.json','authorization.json','youtube-inventory.json','facebook-batch.json',
                  'youtube-upload.json','preflight-error.json'}
        assert not folder.is_symlink() and folder.is_dir() and folder.stat().st_uid==os.getuid() and {p.name for p in folder.iterdir()}==expected,'Upload, receipt or unknown evidence requires reconciliation'
        preparation={}
        for artifact in folder.iterdir():
            info=artifact.lstat();assert stat.S_ISREG(info.st_mode) and info.st_uid==os.getuid() and not artifact.is_symlink(),'Unsafe current preparation evidence'
            preparation[artifact.name]=sha(artifact)
        assert request.get('currentPublicationPreparationSha256')==preparation,'Current failed preparation differs from the renewed request'
        previous=old.get('publicationPreparationSha256',{})
        assert set(previous)==expected and all(preparation[name]==digest for name,digest in previous.items()if name not in {'preflight-error.json','preflight-run.log','youtube-inventory.json'}),'Prepared authorization or metadata changed during v1'
        preserved=old.get('preservedPreparationSha256',{});prefix=None
        assert len(preserved)==10,'Preserved v1 preparation is incomplete'
        for file,digest in preserved.items():
            artifact=Path(file)
            assert artifact.is_absolute() and artifact.resolve()==artifact and artifact.is_relative_to(ROOT/'runs'/run_id) and artifact.is_file() and sha(artifact)==digest,'Preserved v1 evidence changed'
            if artifact.name=='preflight-run.log':prefix=artifact.read_bytes()
        error=read(folder/'preflight-error.json');message='Facebook inventory page 46 failed after bounded read-only retries: HTTP 500 code=1'
        assert error.get('type')=='RuntimeError' and error.get('message')==message and error.get('new_upload_retry_allowed')is False and run.get('failure','').startswith('preflight failed;'),'V1 did not end at the supported zero-upload read-only failure'
        failed=datetime.fromisoformat(error['at'].replace('Z','+00:00'));started=datetime.fromisoformat(prior['reservedAt'].replace('Z','+00:00'))
        assert failed.tzinfo and started.tzinfo and started<failed<=finished<requested,'Failure is not tied to the finished v1 action'
        log_raw=(folder/'preflight-run.log').read_bytes();assert prefix and log_raw.startswith(prefix),'Original v1 preflight prefix changed'
        log=[json.loads(line)for line in log_raw[len(prefix):].decode().splitlines()if line.strip()]
        assert len(log)==2 and set(log[0])=={'exit_check','command_requested'} and log[0]['command_requested']is True and log[1]=={'error':'RuntimeError','message':message},'V1 failure trace is ambiguous or includes another action'
        route=log[0]['exit_check'];match=re.search(r"^EXPECTED_IP=['\"]([^'\"]+)['\"]$",(project/'scripts/us-route.py').read_text(),re.M)
        assert match and route.get('ip')==match.group(1) and route.get('country')=='US' and route.get('expected_ip_matched')is True and route.get('transports')=='requests + httplib2','V1 route proof differs'
        mtime=(folder/'preflight-run.log').stat().st_mtime
        assert started.timestamp()<=mtime<=NOW().timestamp()+1 and abs(mtime-failed.timestamp())<=1,'V1 failure log timestamp differs'
        stories=ROOT/'runs'/run_id/'facebook-stories'
        assert not stories.is_symlink() and (not stories.exists() or stories.is_dir() and not any(stories.iterdir())),'Story evidence requires separate reconciliation'
        ledger_path=ROOT/'state/publications.json';ledger=publications();ledger_sha=sha(ledger_path)
        entries=[entry for entry in ledger if entry.get('id')==run_id or entry.get('projectPath')==str(project)]
        assert len(entries)==1,'Exactly one original ledger reservation is required'
        entry=entries[0]
        assert request.get('ledgerEntrySha256')==canonical_json_sha(entry) and entry.get('status')=='PUBLICATION_HELD' and entry.get('preflightContinuation')==prior,'Renewal does not bind the exact finished v1 ledger entry'
        assert {k:v for k,v in entry.items()if k not in {'status','at','preflightContinuation'}}=={k:v for k,v in old['originalLedger'].items()if k not in {'status','at','preflightContinuation'}},'Original ledger reservation metadata changed'
        ledger_finished=datetime.fromisoformat(entry['at'].replace('Z','+00:00'))
        assert ledger_finished.tzinfo and finished<=ledger_finished<=NOW(),'Ledger does not record the finished v1 action'
        approval=read(folder/'authorization.json');standing=read(ROOT/'config/authorization.json')
        assert request.get('preparedAuthorizationSha256')==preparation['authorization.json'] and approval.get('instruction')=='owner_timing_post' and approval.get('runId')==run_id and approval.get('maximumNewUploadsPerPlatform')==1 and approval.get('requiredUploadCountry')=='US' and approval.get('directFallbackAllowed')is False and approval.get('modifyExistingUploads')is False,'Prepared original authorization differs'
        assert request.get('authorizationSha256')==sha(ROOT/'config/authorization.json') and approval.get('facebookPageId')==standing.get('facebookPageId') and approval.get('youtubeChannelId')==standing.get('youtubeChannelId'),'Renewed standing scope or account differs'
        metadata=approval.get('approvedMetadata',{})
        assert set(metadata)=={'youtube-upload.json','facebook-upload.json','facebook-batch.json','facebook-description.txt'} and all(preparation[name]==digest for name,digest in metadata.items()),'Original prepared metadata seal changed'
        binding=_reserved_timing_request(run,approval)
        assert request.get('originalImmediateRequestSha256')==binding['sha256'] and all(request.get(key)==value for key,value in binding['artifactSha256'].items()),'Renewal differs from the original exact approved artifacts'
        _continuation_limits(run,c,ledger,binding);_check_requested_artist(run,project);artist_hold=_artist_focus_publication_hold(run)
        if artist_hold:return artist_hold
        seal=read(folder/'gate-inputs.json');assert isinstance(seal,dict) and seal,'Original input seal is missing'
        gate_path=project/'qa/autopilot-gate.json';gate=read(gate_path)
        assert gate.get('status')=='READY_TO_PUBLISH' and gate.get('videoSha256')==run['videoSha256'] and gate.get('authorizationSha256')==sha(ROOT/'config/authorization.json'),'Original gate changed'
        for evidence in (gate.get('evidenceSha256'),seal):
            assert isinstance(evidence,dict) and evidence,'Original sealed evidence is incomplete'
            for file,digest in evidence.items():
                artifact=Path(file)
                assert artifact.is_absolute() and artifact.resolve()==artifact and artifact.is_relative_to(WORK) and artifact.is_file() and sha(artifact)==digest,'Original sealed evidence changed'
        validator=module('fls_owner_renewal_validation',ROOT/'production/validate.py');fresh_gate=validator.validate(project,ROOT/'config/authorization.json',WORK)
        assert fresh_gate.get('status')=='READY_TO_PUBLISH' and fresh_gate.get('videoSha256')==run['videoSha256'] and fresh_gate.get('authorizationSha256')==sha(ROOT/'config/authorization.json'),'Fresh full owner renewal gate did not pass'
        pub=module('fls_owner_renewal_publisher',ROOT/'scripts/publisher.py')
        assert getattr(pub,'FACEBOOK_INVENTORY_REPAIR_VERSION',None)==version and callable(getattr(pub,'publish_prepared',None)) and pub.pre_reservation_runtime(project).get('status')=='PASS','Required v2 prepared runtime is unavailable'
        delivery=read(project/'delivery.json');draft=read(project/'output/post-draft.json');video=pub.asset_path(project,delivery['video'],'Video')
        generated=pub._publisher_scripts(project,delivery,draft,video,read(project/'research/autopilot-topic.json'),preparation['authorization.json'])
        names={'publish.py','publish-job.py','us-route.py','reconcile_before_publish.py','verify-metadata.py','verify-covers.py'};scripts=project/'scripts'
        assert set(generated)==names and not scripts.is_symlink() and scripts.is_dir() and scripts.stat().st_uid==os.getuid(),'Unsafe generated publisher contract'
        before={};after={}
        for name,source in generated.items():
            artifact=scripts/name;info=artifact.lstat();assert stat.S_ISREG(info.st_mode) and info.st_uid==os.getuid() and not artifact.is_symlink(),'Unsafe existing generated script'
            before[name]=sha(artifact);after[name]=hashlib.sha256(source.encode()).hexdigest();compile(source,str(artifact),'exec')
            if name!='reconcile_before_publish.py':assert artifact.read_bytes()==source.encode(),'Only the v2 scanner may replace generated code'
        assert request.get('currentGeneratedScriptsSha256')==before==old.get('generatedScriptsAfterSha256') and before['reconcile_before_publish.py']!=after['reconcile_before_publish.py'],'Current generated code is not the sealed v1 result'
        original_scanner=Path(old.get('preservedOriginalScannerPath',''))
        assert original_scanner.is_absolute() and original_scanner.resolve()==original_scanner and original_scanner.is_relative_to(ROOT/'runs'/run_id) and original_scanner.is_file() and sha(original_scanner)==old['generatedScriptsBeforeSha256']['reconcile_before_publish.py'],'Preserved original scanner changed'
        # Both requests remain valid after the potentially lengthy local QA.
        assert _reserved_timing_request(run,approval)==binding and requested<=NOW()<expires,'A timing request expired during full renewal checks'
        _continuation_limits(run,assert_enabled(),ledger,binding);_check_requested_artist(run,project);artist_hold=_artist_focus_publication_hold(run)
        if artist_hold:return artist_hold
        final_process_proof=_publication_process_snapshot(project,run_id)
        assert final_process_proof['sameUserProcessTableReadable']is True and not final_process_proof['activeProjectProcesses'],'Exact project helpers became active'
        assert sha(path)==run_sha and sha(ledger_path)==ledger_sha and sha(registered)==request_sha and sha(prior_path)==prior['auditSha256'] and {p.name:sha(p)for p in folder.iterdir()}==preparation and {name:sha(scripts/name)for name in names}==before,'Renewal evidence changed during validation'
        report=ROOT/'runs'/run_id/'owner-preflight-renewal-audit.json';preserved_dir=report.parent/'owner-preflight-renewal-evidence'
        assert not report.exists() and not report.is_symlink() and not preserved_dir.exists() and not preserved_dir.is_symlink(),'Owner renewal was already reserved or partly audited'
        preserved_dir.mkdir(mode=0o700);copies={}
        for name,digest in preparation.items():
            dest=preserved_dir/name;shutil.copy2(folder/name,dest);os.chmod(dest,0o600)
            assert sha(dest)==digest,'Renewal evidence preservation changed';copies[str(dest)]=digest
        scanner_copy=preserved_dir/'reconcile_before_publish.py';shutil.copy2(scripts/scanner_copy.name,scanner_copy);os.chmod(scanner_copy,0o600)
        assert sha(scanner_copy)==before[scanner_copy.name],'V1 scanner preservation changed'
        at=NOW().isoformat();publisher_sha=sha(ROOT/'scripts/publisher.py')
        provenance={'mode':'explicit_owner_timing_renewal','userInstruction':'post now','exactUserInstruction':request['exactUserInstruction'],
                    'requestPath':str(registered),'requestSha256':request_sha,'requestedAt':request['requestedAt'],
                    'priorContinuationAuditSha256':prior['auditSha256'],'preparedAuthorizationSha256':preparation['authorization.json'],
                    'originalImmediateRequestSha256':binding['sha256'],'independentReviewStatus':'PASS','qualityExceptionUsed':False}
        audit={'schemaVersion':1,'status':'OWNER_RENEWAL_RESERVED','runId':run_id,'at':at,'projectPath':str(project),
               'originalHeldRun':run,'originalRunSha256':run_sha,'originalLedger':dict(entry),'priorContinuation':prior,
               'originalPublishStartedAt':run['publishStartedAt'],'originalSlot':run['slot'],'videoSha256':run['videoSha256'],
               'request':request,'requestPath':str(registered),'requestSha256':request_sha,'releaseAuthorization':provenance,
               'publicationPreparationSha256':preparation,'preservedPreparationSha256':copies,
               'preservedV1ScannerPath':str(scanner_copy),'generatedScriptsBeforeSha256':before,'generatedScriptsAfterSha256':after,
               'repairVersion':version,'publisherSha256':publisher_sha,'currentFullGate':fresh_gate,
               'processProof':[process_proof,final_process_proof],'maximumOwnerRenewals':1,'existingReservationOnly':True,
               'newUploadLimitPerPlatform':1,'requiredUploadCountry':'US','directFallbackAllowed':False,'facebookSchedulingAllowed':False}
        write(report,audit);os.chmod(report,0o600)
        renewal={'auditPath':str(report),'auditSha256':sha(report),'reservedAt':at,'status':'STARTED','repairVersion':version,
                 'requestPath':str(registered),'requestSha256':request_sha,'exactUserInstruction':request['exactUserInstruction'],
                 'originalPublishStartedAt':run['publishStartedAt'],'priorContinuationAuditSha256':prior['auditSha256']}
        for key in ('failure','finishedAt'):run.pop(key,None)
        run.update(status='PUBLISHING',ownerPreflightRenewal=renewal);put(run)
        entry.update(status='PUBLISHING',ownerPreflightRenewal=renewal);write(ledger_path,ledger)
        try:
            scanner=scripts/'reconcile_before_publish.py'
            assert sha(scanner)==before[scanner.name] and sha(ROOT/'scripts/publisher.py')==publisher_sha,'Scanner or publisher changed after renewal reservation'
            with tempfile.NamedTemporaryFile(mode='w',dir=scripts,prefix='owner-renewal-scanner.',suffix='.tmp',delete=False) as output:
                temporary=Path(output.name);os.fchmod(output.fileno(),0o600);output.write(generated[scanner.name]);output.flush();os.fsync(output.fileno())
            try:temporary.replace(scanner)
            finally:temporary.unlink(missing_ok=True)
            assert all(sha(scripts/name)==after[name]for name in names),'Renewed generated scripts changed'
            receipt=pub.publish_prepared(project,run)
            assert receipt.get('runId')==run_id and receipt.get('sha256')==run['videoSha256'] and str(receipt.get('status','')).startswith('PUBLISHED_VERIFIED'),'Prepared pipeline returned an unverified or different receipt'
            receipt['ownerRenewalAuthorization']=provenance;write(folder/'final-receipt.json',receipt)
            run.update(status=receipt['status'],receipt=receipt,finishedAt=NOW().isoformat())
        except Exception as error:
            run.update(status='PUBLICATION_HELD',failure=failure_text(error),finishedAt=NOW().isoformat())
            notify('owner-preflight-renewal-'+run_id,'attention','The one freshly authorized renewal needs reconciliation; no repeat upload is allowed. '+run['failure'],reports=[str(path),str(report)])
        run['ownerPreflightRenewal']=dict(renewal,status='FINISHED',finishedAt=run['finishedAt'],outcome=run['status'])
        put(run);entry.update(status=run['status'],at=NOW().isoformat(),ownerPreflightRenewal=run['ownerPreflightRenewal']);write(ledger_path,ledger)
        pending=_pending_story([run]);story_result=_share_story_locked(run_id,pending[1]) if pending else None
        if str(run['status']).startswith('PUBLISHED_VERIFIED'):
            notify('owner-preflight-renewal-'+run_id+'-verified','recovered','The freshly owner-requested, independently reviewed reel is verified public through the US route.',links=[run['receipt']['facebook'],run['receipt']['youtube']],reports=[str(path),str(report)])
        return dict(run,facebookStory=story_result) if story_result else run

def continue_preflight(run_id,request_path):
    """One operator continuation of the same proved unused reservation.

    No timer invokes this action. It requires a still-valid exact owner timing
    request, a reconciled read-only failure, fresh review gates and a specific
    complete-inventory repair. Any uncertain/API outcome consumes this action.
    """
    c=assert_enabled()
    assert isinstance(run_id,str) and re.fullmatch(r'\d{8}T\d{6}Z',run_id),'Invalid run ID'
    assert request_path and Path(request_path)==ROOT/'state/immediate-publication-requests'/f'{run_id}.json','Registered exact timing request is required'
    with lock('publisher') as acquired:
        if not acquired:return {'status':'ALREADY_RUNNING'}
        path=ROOT/'runs'/run_id/'run.json';run=read(path);run_sha=sha(path)
        assert run.get('id')==run_id and run.get('status')=='PUBLICATION_HELD' and run.get('publishStartedAt'),'Only the reconciled original reservation may continue'
        assert run.get('producerPhaseActive')is not True and not any(run.get(key) for key in ('receipt','ownerPublication','archive','preflightContinuation')),'Existing outcome or continuation requires reconciliation without another upload'
        project=Path(run.get('projectPath',''))
        assert project.is_absolute() and project.resolve()==project and project.parent==WORK and project.name.startswith('remotion-auto-') and project.is_dir(),'Unexpected continuation project'
        folder=project/'publish';record=run.get('preflightInterruptionReconciliation',{})
        audit_path=ROOT/'runs'/run_id/'preflight-interruption-reconciliation.json'
        raw=_protected_owner_queue_bytes(audit_path,audit_path.parent,'Stopped preflight reconciliation audit');proof=json.loads(raw)
        assert record.get('auditPath')==str(audit_path) and record.get('auditSha256')==hashlib.sha256(raw).hexdigest() and proof.get('status')=='STOPPED_READ_ONLY_PREFLIGHT_FAILED' and proof.get('runId')==run_id and proof.get('projectPath')==str(project) and proof.get('videoSha256')==run['videoSha256'],'Stopped preflight audit changed or differs'
        assert proof.get('networkActions')==0 and proof.get('apiMutationAttempts')==0 and proof.get('retryAuthorized')is False and proof.get('newUploadAuthorizedByReconciliation')is False,'Reconciliation is not a proved read-only failure'
        original=proof.get('originalRun',{})
        assert original.get('status')=='PUBLISHING' and original.get('publishStartedAt')==run['publishStartedAt']==record.get('originalPublishStartedAt') and original.get('slot')==run.get('slot'),'Original reservation changed'
        ignored={'status','updatedAt','failure','finishedAt','preflightInterruptionReconciliation'}
        assert {k:v for k,v in run.items()if k not in ignored}=={k:v for k,v in original.items()if k not in ignored},'Original reserved run inputs or history changed'
        process_proof=_publication_process_snapshot(project,run_id)
        assert process_proof['sameUserProcessTableReadable']is True and not process_proof['activeProjectProcesses'],'Exact project publication processes are active'
        preparation=proof.get('publicationPreparationSha256',{})
        expected={'cover-selection.json','gate-inputs.json','preflight-run.log','facebook-description.txt',
                  'facebook-upload.json','authorization.json','youtube-inventory.json','facebook-batch.json',
                  'youtube-upload.json','preflight-error.json'}
        assert set(preparation)==expected and not folder.is_symlink() and folder.is_dir() and folder.stat().st_uid==os.getuid() and {p.name for p in folder.iterdir()}==expected,'Upload, receipt or unknown preparation evidence exists'
        for name,digest in preparation.items():
            artifact=folder/name;info=artifact.lstat()
            assert stat.S_ISREG(info.st_mode) and info.st_uid==os.getuid() and not artifact.is_symlink() and sha(artifact)==digest,'Prepared evidence changed: '+name
        stories=ROOT/'runs'/run_id/'facebook-stories'
        assert not stories.is_symlink() and (not stories.exists() or stories.is_dir() and not any(stories.iterdir())),'Story evidence requires separate reconciliation'
        ledger_path=ROOT/'state/publications.json';ledger=publications();ledger_sha=sha(ledger_path)
        entries=[entry for entry in ledger if entry.get('id')==run_id or entry.get('projectPath')==str(project)]
        assert len(entries)==1,'Exactly one original reservation is required'
        entry=entries[0];expected_entry=dict(proof['originalLedger'],status='PUBLICATION_HELD',preflightInterruptionReconciliation=record)
        assert entry==expected_entry and entry.get('id')==run_id and entry.get('projectPath')==str(project) and entry.get('sha256')==run['videoSha256'],'Original ledger reservation changed'
        approval=read(folder/'authorization.json');standing=read(ROOT/'config/authorization.json')
        assert approval.get('instruction')=='owner_timing_post' and approval.get('runId')==run_id and approval.get('maximumNewUploadsPerPlatform')==1 and approval.get('requiredUploadCountry')=='US' and approval.get('directFallbackAllowed')is False and approval.get('modifyExistingUploads')is False,'Prepared continuation authorization differs'
        assert approval.get('facebookPageId')==standing.get('facebookPageId') and approval.get('youtubeChannelId')==standing.get('youtubeChannelId'),'Prepared publication account differs'
        metadata=approval.get('approvedMetadata',{})
        assert set(metadata)=={'youtube-upload.json','facebook-upload.json','facebook-batch.json','facebook-description.txt'} and all(preparation[name]==digest for name,digest in metadata.items()),'Prepared metadata seal changed'
        binding=_reserved_timing_request(run,approval);_continuation_limits(run,c,ledger,binding)
        _check_requested_artist(run,project);artist_hold=_artist_focus_publication_hold(run)
        if artist_hold:return artist_hold
        seal=read(folder/'gate-inputs.json')
        assert isinstance(seal,dict) and seal,'Prepared release evidence seal is missing'
        for file,digest in seal.items():
            artifact=Path(file)
            assert artifact.is_absolute() and artifact.resolve()==artifact and artifact.is_relative_to(WORK) and artifact.is_file() and sha(artifact)==digest,'Prepared reviewed input changed: '+str(file)
        gate_path=project/'qa/autopilot-gate.json';gate=read(gate_path)
        assert gate.get('status')=='READY_TO_PUBLISH' and gate.get('videoSha256')==run['videoSha256'] and gate.get('authorizationSha256')==sha(ROOT/'config/authorization.json'),'Original complete release gate changed'
        for file,digest in gate.get('evidenceSha256',{}).items():
            artifact=Path(file)
            assert artifact.is_absolute() and artifact.resolve()==artifact and artifact.is_relative_to(WORK) and artifact.is_file() and sha(artifact)==digest,'Original gate evidence changed'
        validator=module('fls_continuation_validation',ROOT/'production/validate.py')
        fresh_gate=validator.validate(project,ROOT/'config/authorization.json',WORK)
        assert fresh_gate.get('status')=='READY_TO_PUBLISH' and fresh_gate.get('videoSha256')==run['videoSha256'] and fresh_gate.get('authorizationSha256')==sha(ROOT/'config/authorization.json'),'Fresh full continuation gate did not pass'
        pub=module('fls_continuation_publisher',ROOT/'scripts/publisher.py')
        repair_version='complete_ids_then_metadata_v1'
        assert getattr(pub,'FACEBOOK_INVENTORY_REPAIR_VERSION',None)==repair_version and callable(getattr(pub,'publish_prepared',None)),'Required complete-inventory repair is unavailable'
        assert pub.pre_reservation_runtime(project).get('status')=='PASS','Prepared publisher runtime is not ready'
        delivery=read(project/'delivery.json');draft=read(project/'output/post-draft.json')
        video=pub.asset_path(project,delivery['video'],'Video')
        generated=pub._publisher_scripts(project,delivery,draft,video,read(project/'research/autopilot-topic.json'),preparation['authorization.json'])
        names={'publish.py','publish-job.py','us-route.py','reconcile_before_publish.py','verify-metadata.py','verify-covers.py'}
        assert set(generated)==names,'Generated publisher file set differs'
        scripts=project/'scripts';assert not scripts.is_symlink() and scripts.is_dir() and scripts.stat().st_uid==os.getuid(),'Unsafe prepared scripts directory'
        before={};after={}
        for name,source in generated.items():
            artifact=scripts/name;info=artifact.lstat()
            assert stat.S_ISREG(info.st_mode) and info.st_uid==os.getuid() and not artifact.is_symlink(),'Unsafe prepared publisher script'
            encoded=source.encode();compile(source,str(artifact),'exec')
            before[name]=sha(artifact);after[name]=hashlib.sha256(encoded).hexdigest()
            if name!='reconcile_before_publish.py':assert artifact.read_bytes()==encoded,'Continuation may replace only the repaired inventory scanner: '+name
        assert before['reconcile_before_publish.py']!=after['reconcile_before_publish.py'],'Inventory scanner is already changed; inspect its provenance'
        # Local validation may take minutes. Recheck all current permissions and
        # process/evidence bindings immediately before the durable one-use mark.
        current_binding=_reserved_timing_request(run,approval);assert current_binding==binding,'Reserved timing scope changed during validation'
        _continuation_limits(run,assert_enabled(),ledger,binding)
        _check_requested_artist(run,project);artist_hold=_artist_focus_publication_hold(run)
        if artist_hold:return artist_hold
        final_process_proof=_publication_process_snapshot(project,run_id)
        assert final_process_proof['sameUserProcessTableReadable']is True and not final_process_proof['activeProjectProcesses'],'Exact project publication processes became active'
        assert sha(path)==run_sha and sha(ledger_path)==ledger_sha and {p.name:sha(p)for p in folder.iterdir()}==preparation and {name:sha(scripts/name)for name in names}==before,'Continuation inputs changed during validation'
        report=ROOT/'runs'/run_id/'preflight-continuation-audit.json';preserved=report.parent/'preflight-continuation-evidence'
        assert not report.exists() and not report.is_symlink() and not preserved.exists() and not preserved.is_symlink(),'Continuation was already reserved or partly audited'
        preserved.mkdir(mode=0o700);copies={}
        for name,digest in preparation.items():
            dest=preserved/name;shutil.copy2(folder/name,dest);os.chmod(dest,0o600)
            assert sha(dest)==digest,'Continuation preparation preservation changed';copies[str(dest)]=digest
        scanner_before=preserved/'reconcile_before_publish.py';shutil.copy2(scripts/scanner_before.name,scanner_before);os.chmod(scanner_before,0o600)
        assert sha(scanner_before)==before[scanner_before.name],'Original scanner preservation changed'
        at=NOW().isoformat();publisher_sha=sha(ROOT/'scripts/publisher.py')
        audit={'schemaVersion':1,'status':'CONTINUATION_RESERVED','runId':run_id,'at':at,'projectPath':str(project),
               'videoSha256':run['videoSha256'],'originalPublishStartedAt':run['publishStartedAt'],'originalSlot':run['slot'],
               'originalRunSha256':run_sha,'originalHeldRun':run,'originalLedger':dict(entry),'reconciliationAuditPath':str(audit_path),
               'reconciliationAuditSha256':record['auditSha256'],'publicationPreparationSha256':preparation,
               'preservedPreparationSha256':copies,'preservedOriginalScannerPath':str(scanner_before),
               'generatedScriptsBeforeSha256':before,'generatedScriptsAfterSha256':after,'repairVersion':repair_version,
               'publisherSha256':publisher_sha,'currentTimingRequest':binding,'currentFullGate':fresh_gate,
               'processProof':[process_proof,final_process_proof],'maximumContinuations':1,'existingReservationOnly':True,
               'newUploadLimitPerPlatform':1,'qualityExceptionUsed':False,'requiredUploadCountry':'US',
               'directFallbackAllowed':False,'facebookSchedulingAllowed':False}
        write(report,audit);os.chmod(report,0o600)
        continuation={'auditPath':str(report),'auditSha256':sha(report),'reservedAt':at,
                      'originalPublishStartedAt':run['publishStartedAt'],'repairVersion':repair_version,
                      'requestSha256':binding['sha256'],'status':'STARTED'}
        for key in ('failure','finishedAt'):run.pop(key,None)
        run.update(status='PUBLISHING',preflightContinuation=continuation);put(run)
        entry.update(status='PUBLISHING',preflightContinuation=continuation);write(ledger_path,ledger)
        try:
            scanner=scripts/'reconcile_before_publish.py'
            assert sha(scanner)==before[scanner.name] and sha(ROOT/'scripts/publisher.py')==publisher_sha,'Scanner or canonical publisher changed after continuation reservation'
            with tempfile.NamedTemporaryFile(mode='w',dir=scripts,prefix='inventory-continuation.',suffix='.tmp',delete=False) as output:
                temporary=Path(output.name);os.fchmod(output.fileno(),0o600);output.write(generated[scanner.name]);output.flush();os.fsync(output.fileno())
            try:temporary.replace(scanner)
            finally:temporary.unlink(missing_ok=True)
            assert sha(scanner)==after[scanner.name] and all(sha(scripts/name)==after[name] for name in names),'Generated continuation scripts changed'
            # publish_prepared does a fresh complete US preflight before the
            # first mutation. It does not rewrite prepared authorizations.
            receipt=pub.publish_prepared(project,run)
            assert receipt.get('runId')==run_id and receipt.get('sha256')==run['videoSha256'] and str(receipt.get('status','')).startswith('PUBLISHED_VERIFIED'),'Prepared pipeline returned an unverified or different receipt'
            run.update(status=receipt['status'],receipt=receipt,finishedAt=NOW().isoformat())
        except Exception as error:
            run.update(status='PUBLICATION_HELD',failure=failure_text(error),finishedAt=NOW().isoformat())
            notify('preflight-continuation-'+run_id,'attention','The one continuation needs reconciliation; no additional upload or continuation is allowed. '+run['failure'],reports=[str(report),str(path)])
        run['preflightContinuation']=dict(continuation,status='FINISHED',finishedAt=run['finishedAt'],outcome=run['status'])
        put(run);entry.update(status=run['status'],at=NOW().isoformat(),preflightContinuation=run['preflightContinuation']);write(ledger_path,ledger)
        pending=_pending_story([run]);story_result=_share_story_locked(run_id,pending[1]) if pending else None
        if str(run['status']).startswith('PUBLISHED_VERIFIED'):
            notify('preflight-continuation-'+run_id+'-verified','recovered','The independently reviewed owner-requested reel is verified public after the complete-inventory repair, through the US route.',links=[run['receipt']['facebook'],run['receipt']['youtube']],reports=[str(path),str(report)])
        return dict(run,facebookStory=story_result) if story_result else run

def _immediate_request(path,run):
    expected=ROOT/'state/immediate-publication-requests'/f"{run['id']}.json"
    assert Path(path)==expected,'Immediate request must use its registered run path'
    raw=_owned_request_bytes(expected,expected.parent,32768,'Immediate publication request')
    request=json.loads(raw);now=NOW()
    assert type(request.get('schemaVersion')) is int and request['schemaVersion']==1 and request.get('authorized')is True and request.get('publishNow')is True,'Explicit immediate authorization is missing'
    spacing_override=request.get('overrideMinimumGapForThisRun',False)
    assert type(spacing_override)is bool,'Immediate spacing override must be an explicit boolean'
    assert stat.S_IMODE(expected.stat().st_mode)==0o600,'Immediate request must be protected mode0600'
    assert request.get('runId')==run['id'] and request.get('projectPath')==run['projectPath'],'Immediate request identifies another reel'
    production_timing=TIMING_AUTHORIZATION.validate(ROOT,run,request,now)
    requested=datetime.fromisoformat(request['requestedAt'].replace('Z','+00:00'))
    expires=datetime.fromisoformat(request['expiresAt'].replace('Z','+00:00'))
    assert requested.tzinfo and expires.tzinfo and requested-timedelta(seconds=60)<=now<expires and timedelta(0)<expires-requested<=timedelta(hours=2),'Immediate request is stale, future or unbounded'
    assert request.get('authorizationSha256')==sha(ROOT/'config/authorization.json'),'Standing authorization changed'
    assert run.get('status')=='READY' and run.get('producerPhaseActive')is not True and not run.get('ownerPublication'),'Immediate posting requires completed authorized release checks'
    assert not run.get('publishStartedAt') and not run.get('receipt'),'Publication already started; reconcile it without another upload'
    project=Path(run['projectPath'])
    assert project.is_absolute() and project==project.resolve() and project.parent==WORK and project.name.startswith('remotion-auto-'),'Unexpected immediate project'
    folder=project/'publish'
    assert not folder.is_symlink() and (not folder.exists() or folder.is_dir() and folder.stat().st_uid==os.getuid()),'Unsafe publication directory'
    assert not any(folder.glob('*-upload-attempt.json')) and not any(folder.glob('*-upload-receipt.json')) and not (folder/'final-receipt.json').exists(),'Existing upload evidence requires reconciliation'
    d=read(project/'delivery.json');pub=module('fls_immediate_assets',ROOT/'scripts/publisher.py')
    video=pub.asset_path(project,d.get('video'),'Video');cover=pub.asset_path(project,d.get('cover'),'Cover')
    policy=_producer_objective_policy(run)
    bindings={'videoSha256':sha(video),'coverSha256':sha(cover),'deliverySha256':sha(project/'delivery.json'),
              'postDraftSha256':sha(project/'output/post-draft.json')}
    if policy:bindings.update(releaseGateSha256=sha(project/'qa/autopilot-gate.json'),runReleasePolicySha256=policy['sha256'])
    else:bindings['independentReviewSha256']=sha(project/'qa/production-review.json')
    assert bindings['videoSha256']==run['videoSha256']==d['sha256'],'Immediate export differs from the reviewed run'
    assert all(request.get(k)==v for k,v in bindings.items()),'Immediate approved artifacts changed'
    validator=module('fls_immediate_validation',ROOT/'production/validate.py')
    gate=validator.validate(project,ROOT/'config/authorization.json',WORK,review_mode='producer_objective') if policy else validator.validate(project,ROOT/'config/authorization.json',WORK)
    assert gate['status']=='READY_TO_PUBLISH','Immediate release gate: '+json.dumps(gate.get('blockedReasons'))[:1500]
    # Timing approval is separate from editorial review and never waives it.
    result={'path':str(expected),'sha256':hashlib.sha256(raw).hexdigest(),'userInstruction':request['userInstruction'],'requestedAt':request['requestedAt'],'overrideMinimumGapForThisRun':spacing_override,'currentGate':gate}
    if policy:result['releaseReviewMode']='producer_objective'
    if production_timing:result.update(production_timing)
    return result
def publish_now(run_id,request_path):
    assert isinstance(run_id,str) and re.fullmatch(r'\d{8}T\d{6}Z',run_id),'A registered run ID is required'
    assert request_path,'A protected exact-reel timing request is required'
    return publish((run_id,request_path))
def _publication_runtime_hold(run):
    """Local runtime and US route readiness precede the durable API reservation."""
    try:
        pub=module('fls_auto_publisher',ROOT/'scripts/publisher.py')
        proof=pub.pre_reservation_runtime(Path(run['projectPath']))
        assert isinstance(proof,dict) and proof.get('status')=='PASS','Publisher runtime preflight did not pass'
        direct_helper=pub.direct_route_module() if callable(getattr(pub,'direct_route_module',None)) else None
        new_reservation=True
        if run.get('preuploadRecoveryHistory'):
            # The canonical recovery proved that this existing reservation made
            # no upload. Validate that proof before checking its SAME route;
            # the frozen route helper correctly rejects a second NEW reservation.
            assert run.get('status')=='READY' and not run.get('publishStartedAt') and not run.get('receipt'),'Recovered runtime is not stopped READY'
            history=run['preuploadRecoveryHistory'];audit=history[-1]
            audit_path=Path(audit.get('auditPath',''))
            raw=_owned_request_bytes(audit_path,ROOT/'runs'/run['id'],256*1024,'Recovered runtime reservation audit')
            proof=json.loads(raw)
            assert hashlib.sha256(raw).hexdigest()==audit.get('auditSha256'),'Recovered runtime audit changed'
            assert proof.get('status')=='PREUPLOAD_ABORTED_VERIFIED' and proof.get('runId')==run['id'] and proof.get('projectPath')==run['projectPath'] and proof.get('videoSha256')==run['videoSha256'] and proof.get('networkActions')==0 and proof.get('publicationDirectoryEmpty')is True,'Recovered runtime lacks proved unused reservation'
            entries=[item for item in publications() if item.get('id')==run['id'] or item.get('projectPath')==run['projectPath']]
            assert len(entries)==1 and entries[0].get('id')==run['id'] and entries[0].get('sha256')==run['videoSha256'] and entries[0].get('status')=='PREUPLOAD_ABORTED_VERIFIED' and entries[0].get('preuploadRecovery')==audit,'Recovered runtime ledger differs'
            new_reservation=False
        elif run.get('preflightRecoveryHistory'):
            assert run.get('status')=='READY' and not run.get('publishStartedAt') and not run.get('receipt'),'Recovered read-only preflight is not stopped READY'
            entries=[item for item in publications() if item.get('id')==run['id'] or item.get('projectPath')==run['projectPath']]
            assert len(entries)==1 and entries[0].get('id')==run['id'] and entries[0].get('sha256')==run['videoSha256'],'Recovered read-only preflight ledger differs'
            _verify_preflight_recovery(run,entries[0])
            new_reservation=False
        direct=direct_helper.exception_for(Path(run['projectPath']),new=new_reservation) if direct_helper else None
        if direct:
            route=direct_helper.check(Path(run['projectPath']))
            if not isinstance(route,dict) or route.get('status')!='PASS':
                return {'status':'ROUTE_NOT_READY','runId':run['id'],'runStatus':run['status'],'reason':'The owner-authorized normal VPS route did not pass its read-only check; no publication was reserved.'}
            binding_key=direct.get('bindingKey','oneRunDirectRoute')
            run[binding_key]={key:direct[key] for key in ('path','sha256')}
            return None
        route_helper=ROOT/'scripts/route_readiness.py'
        if route_helper.is_file():
            route=module('fls_route_readiness',route_helper).check(ROOT,WORK,pub.TEMPLATE,timeout_seconds=60)
            if not isinstance(route,dict) or route.get('status')!='PASS':
                reason=route.get('reason','Verified US route is not ready') if isinstance(route,dict) else 'Verified US route is not ready'
                result={'status':'ROUTE_NOT_READY','runId':run['id'],'runStatus':run['status'],'reason':reason}
                notify('publisher-runtime-'+run['id'],'attention','Publication held before its slot reservation: '+reason,reports=[str(ROOT/'runs'/run['id']/'run.json')])
                return result
    except Exception as error:
        result={'status':'PUBLISHER_RUNTIME_HELD','runId':run['id'],'runStatus':run['status'],'reason':failure_text(error)}
        notify('publisher-runtime-'+run['id'],'attention','Publication held before its slot reservation: '+result['reason'],reports=[str(ROOT/'runs'/run['id']/'run.json')])
        return result
    return None
def _queued_asap_timing(c,records):
    """Bind one explicit exact-run timing intent using the existing publisher.

    Unfinished work remains in the producer. This path cannot create a render,
    waive a release check, reset an upload attempt or add a publisher worker.
    """
    folder=ROOT/'state/asap-release-intents'
    if folder.exists() or folder.is_symlink():
        result=module('fls_asap_release_intent',ROOT/'scripts/asap_release_intent.py').select(c,records,types.SimpleNamespace(**globals()))
        if result:return result
    folder=ROOT/'state/creation-release-intents'
    if folder.exists() or folder.is_symlink():
        result=module('fls_creation_release_intent',ROOT/'scripts/creation_release_intent.py').select(c,records,types.SimpleNamespace(**globals()))
        if result:return result
    return _queued_when_done_timing(records)
def _queued_when_done_timing(records):
    """Consume an exact reviewed owner request through the existing publisher only.

    Invalid/expired requests are ignored. Normal spacing, caps, resource checks,
    route checks and durable one-upload reservations remain in publish().
    """
    for run in sorted(records,key=lambda item:item.get('id','')):
        if run.get('status')!='READY' or run.get('publishStartedAt') or run.get('receipt'):continue
        path=ROOT/'state/immediate-publication-requests'/f"{run['id']}.json"
        try:
            raw=_owned_request_bytes(path,path.parent,32768,'Queued release-when-done request')
            request=json.loads(raw)
            if request.get('userInstruction')!='Release when done':continue
            _immediate_request(path,run)
        except (OSError,ValueError,TypeError,KeyError,AssertionError):continue
        return (run['id'],str(path))
    return None
def _queued_publisher_activation_recovery(c):
    """Consume the exact owner's stopped, pre-upload provenance repair once."""
    path=ROOT/'state/publisher-activation-recovery-requests'/'20261012T091507Z.json'
    if not path.exists() and not path.is_symlink():return None
    adapter=module('fls_publisher_activation_recovery',ROOT/'scripts/publisher_activation_recovery.py')
    return adapter.consume(types.SimpleNamespace(**globals()),c)
def _queued_partial_publication_completion(c,records):
    """Only known accepted IDs may finish; the caller owns publisher locking."""
    path=ROOT/'scripts/partial_publication_completion.py'
    if not path.is_file() or not any(run.get('status')=='PUBLICATION_HELD' for run in records):return None
    adapter=module('fls_partial_publication_completion',path)
    return adapter.consume(types.SimpleNamespace(**globals()),c,publisher_lock_held=True)
def _normal_route_ready_priority(ready):
    """Prefer untouched future-policy reels without rewriting legacy routing.

    This is selection only. The existing slot, cap, review, runtime, reservation
    and one-upload gates still run for the selected reel. Explicit owner timing
    requests do not call this helper and retain their exact run selection.
    """
    activation=ROOT/'state/normal-route-policy/activation.json'
    if not activation.exists() and not activation.is_symlink():return ready
    normal=module('fls_ready_normal_route_policy',ROOT/'scripts/normal_route_policy.py')
    # Owner 7 Nov 2026: every finished reel uploads through the US proxy; no direct-route preference.
    if module('fls_ready_route_migration',ROOT/'scripts/route_migration.py').us_uploads_active(ROOT):return ready
    policy=normal.policy()
    if policy is None:return ready
    binding={key:policy[key] for key in ('path','sha256')}
    preferred=set()
    for candidate in ready:
        if candidate.get('normalRoutePolicy') is None:continue
        assert candidate['normalRoutePolicy']==binding,'READY normal-route policy binding differs from current owner policy'
        current=normal.exception_for(Path(candidate['projectPath']),new=True)
        assert (current and current.get('bindingKey')=='normalRoutePolicy'
                and {key:current[key] for key in ('path','sha256')}==binding),'READY normal-route candidate did not pass its protected binding and untouched-run checks'
        preferred.add(candidate['id'])
    # Stable sorting preserves the established oldest-first order within both
    # groups. No older run or original authorization record is changed.
    return sorted(ready,key=lambda candidate:candidate['id'] not in preferred)

def _owner_local_day_release_decision(c,records,ledger):
    path=ROOT/'state/owner-local-day-release-plans/2026-10-20.json'
    if not path.exists() and not path.is_symlink():return None
    try:
        helper=module('fls_owner_local_day_release_v1',ROOT/'scripts/owner_local_day_release_v1.py')
        return helper.select(types.SimpleNamespace(**globals()),c,records,ledger)
    except Exception as error:
        return {'status':'OWNER_LOCAL_DAY_PLAN_HELD','reason':failure_text(error),'publicationReserved':False}
def publish(immediate=None):
    c=assert_enabled()
    with lock('publisher') as acquired:
        if not acquired:return {'status':'ALREADY_RUNNING'}
        recovery=_queued_publisher_activation_recovery(c)
        if recovery is not None:return recovery
        queued=_queued_owner_publication(c)
        if queued is not None:return queued
        records=runs();pending=_pending_story(records);story_result=None
        if pending:story_result=_share_story_locked(pending[0]['id'],pending[1])
        hold=ROOT/'state/platform-hold.json'
        if hold.exists() and NOW()<datetime.fromisoformat(read(hold)['until']):
            return {'status':'PLATFORM_COOLDOWN','hold':read(hold),'facebookStory':story_result} if story_result else {'status':'PLATFORM_COOLDOWN','hold':read(hold)}
        day_decision=_owner_local_day_release_decision(c,records,reconcile_ledger())
        if day_decision:
            if day_decision['status']!='ELIGIBLE':return dict(day_decision,facebookStory=story_result) if story_result else day_decision
            if immediate is not None:return {'status':'OWNER_LOCAL_DAY_PLAN_ACTIVE','publicationReserved':False}
        if day_decision is None and immediate is None:immediate=_queued_asap_timing(c,records)
        if day_decision is None and immediate is None and not (any(run.get('status')=='READY' for run in records) and due_slot(NOW(),c,publications(),records)):
            completed=_queued_partial_publication_completion(c,records)
            if completed is not None:return completed
        ready=[x for x in records if x['status']=='READY' and (x['id']==day_decision['runId'] if day_decision else immediate is None or x['id']==immediate[0])]
        if not ready:return story_result or {'status':'NOTHING_READY'}
        try:artist_focus,_=_owner_artist_focus()
        except Exception as error:return _artist_focus_hold(error)
        if artist_focus:
            eligible=[];artist_holds=[]
            for candidate in ready:
                held=_artist_focus_publication_hold(candidate,artist_focus,immediate[1] if immediate else None)
                if held:artist_holds.append(held)
                else:eligible.append(candidate)
            if not eligible:return dict(artist_holds[0],heldRunIds=[item['runId'] for item in artist_holds])
            ready=eligible
        if immediate is None:
            try:ready=_normal_route_ready_priority(ready)
            except Exception as error:
                return {'status':'NORMAL_ROUTE_POLICY_HELD','reason':failure_text(error),'publicationReserved':False}
        ledger=reconcile_ledger();binding=None
        if immediate:
            run=ready[0];binding=_immediate_request(immediate[1],run);now=NOW();day=date_local(now,c)
            reservations=[entry for entry in ledger if entry.get('id')==run['id'] or entry.get('projectPath')==run['projectPath']]
            assert len(reservations)<=1,'Multiple existing publication reservations require reconciliation'
            if reservations:
                entry=reservations[0];history=run.get('preuploadRecoveryHistory',[])
                assert entry.get('id')==run['id'] and entry.get('projectPath')==run['projectPath'] and entry.get('sha256')==run['videoSha256'],'Existing publication reservation identifies another reel'
                if entry.get('status')=='READ_ONLY_PREFLIGHT_ABORTED_VERIFIED':_verify_preflight_recovery(run,entry)
                else:
                    assert history and entry.get('status')=='PREUPLOAD_ABORTED_VERIFIED' and entry.get('preuploadRecovery')==history[-1],'Existing publication reservation requires reconciliation'
                    audit=history[-1];audit_path=Path(audit.get('auditPath',''))
                    audit_raw=_owned_request_bytes(audit_path,ROOT/'runs'/run['id'],256*1024,'Preupload recovery audit')
                    proof=json.loads(audit_raw)
                    assert hashlib.sha256(audit_raw).hexdigest()==audit.get('auditSha256') and proof.get('status')=='PREUPLOAD_ABORTED_VERIFIED' and proof.get('runId')==run['id'] and proof.get('projectPath')==run['projectPath'] and proof.get('networkActions')==0 and proof.get('publicationDirectoryEmpty')is True,'Preupload reservation audit changed or is ambiguous'
            # A proved unused recovered reservation is this same release, not
            # another post. Its recovery proof was validated above. Count it
            # once for the daily cap and enforce spacing against OTHER runs.
            other_reservations=[entry for entry in ledger if entry.get('id')!=run['id']]
            if len([entry for entry in other_reservations if date_local(datetime.fromisoformat(entry['at']),c)==day])>=c['targetDailyReels']:return {'status':'DAILY_LIMIT','runId':run['id']}
            if other_reservations:
                latest=max(datetime.fromisoformat(entry['at']) for entry in other_reservations)
                if now-latest<timedelta(minutes=c['minimumGapMinutes']):
                    if not binding['overrideMinimumGapForThisRun']:return {'status':'WAITING_FOR_GAP','runId':run['id'],'nextEligibleAt':(latest+timedelta(minutes=c['minimumGapMinutes'])).isoformat()}
                    # A direct owner request can override only this reel's
                    # ordinary spacing. Cap, cooldown and release gates remain.
                    run['immediateSpacingOverride']={'userInstruction':binding['userInstruction'],'requestSha256':binding['sha256'],'minimumGapMinutes':c['minimumGapMinutes'],'previousPublicationAt':latest.isoformat(),'approvedAt':now.isoformat(),'elapsedMinutes':(now-latest).total_seconds()/60}
            slot='user-immediate:'+run['id']
            run['immediatePublicationRequest']=binding
        else:slot=day_decision['slot'] if day_decision else due_slot(NOW(),c,ledger,records)
        if not slot:return {'status':'WAITING_FOR_SLOT','facebookStory':story_result} if story_result else {'status':'WAITING_FOR_SLOT'}
        run=ready[0]
        if not immediate and run.get('preflightRecoveryHistory'):
            entries=[entry for entry in ledger if entry.get('id')==run['id']]
            assert len(entries)==1 and entries[0].get('projectPath')==run['projectPath'] and entries[0].get('sha256')==run['videoSha256'],'Recovered reservation differs'
            _verify_preflight_recovery(run,entries[0])
        runtime_hold=_publication_runtime_hold(run)
        if runtime_hold:return dict(runtime_hold,facebookStory=story_result) if story_result else runtime_hold
        if day_decision:
            helper=module('fls_owner_local_day_pre_reservation',ROOT/'scripts/owner_local_day_release_v1.py')
            run['ownerLocalDayReleasePlan']=helper.before_reservation(types.SimpleNamespace(**globals()),c,runs(),reconcile_ledger(),day_decision)
        run.update(status='PUBLISHING',slot=slot,publishStartedAt=NOW().isoformat());put(run)
        ledger=reconcile_ledger()
        for entry in ledger:
            if entry['id']==run['id']:entry.update(status='PUBLISHING',slot=slot,at=run['publishStartedAt'])
        write(ROOT/'state/publications.json',ledger)
        try:
            pub=module('fls_auto_publisher',ROOT/'scripts/publisher.py')
            receipt=pub.publish_project(Path(run['projectPath']),run)
            run.update(status=receipt['status'],receipt=receipt,finishedAt=NOW().isoformat());put(run)
            if str(receipt['status']).startswith('PUBLISHED_VERIFIED'):
                notify('reel-live-'+run['id'],'published','Reel live: '+run['title'],links=[x for x in (receipt.get('facebook'),receipt.get('youtube')) if x])
            if slot=='initial-immediate' and str(receipt['status']).startswith('PUBLISHED_VERIFIED'):
                route_label='the owner-authorized normal VPS connection' if receipt.get('normalRoutePolicy') else 'the owner-authorized one-reel normal VPS connection' if receipt.get('oneRunDirectRoute') else 'the configured US route'
                notify('first-autonomous-publication','recovered','The first autonomous Famous Last Stories reel passed its authorized release checks and is verified public on Facebook and YouTube through '+route_label+'. Facebook scheduling was not used. Report the real links, review mode and any regional restriction noted in its receipt.',links=[receipt['facebook'],receipt['youtube']],reports=[str(ROOT/'runs'/run['id']/'run.json')])
        except Exception as e:
            run.update(status='PUBLICATION_HELD',failure=failure_text(e),finishedAt=NOW().isoformat());put(run)
            notify('publish-'+run['id'],'attention','Publication needs attention; no duplicate upload will be attempted. '+run['failure'],reports=[str(ROOT/'runs'/run['id']/'run.json')])
        # Any accepted platform container consumes this slot and spacing, including partial success.
        p=Path(run['projectPath'])/'publish'
        for entry in ledger:
            if entry['id']==run['id']:entry.update(status=run['status'],at=NOW().isoformat())
        write(ROOT/'state/publications.json',ledger)
        # Supplementary Stories never downgrade a verified Reel/Short pair or
        # consume a second Reel slot. Any deferred Story is picked up by the
        # existing minute timer, including when there is nothing else READY.
        pending=_pending_story([run])
        # At most one bounded Story action per minute invocation. A prior
        # pending Story never blocks a READY Reel; its new Story can follow on
        # the next existing timer tick while archive retention protects bytes.
        if pending and story_result is None:story_result=_share_story_locked(run['id'],pending[1])
        if (ROOT/'notifications/telegram.json').is_file():pass  # the 'reel-live' message above already reported it
        elif immediate and str(run['status']).startswith('PUBLISHED_VERIFIED'):
            route_label='the owner-authorized normal VPS connection' if run['receipt'].get('normalRoutePolicy') else 'the owner-authorized one-reel normal VPS connection' if run['receipt'].get('oneRunDirectRoute') else 'the US route'
            notify('user-immediate-publish-'+run['id'],'recovered','The release-checked reel requested now is verified public on Facebook and YouTube through '+route_label+': '+run['title'],links=[run['receipt']['facebook'],run['receipt']['youtube']],reports=[str(ROOT/'runs'/run['id']/'run.json')])
        elif str(run['status']).startswith('PUBLISHED_VERIFIED') and (ROOT/'state/owner-fresh-chat-20261020T201315Z/sleeping-owner-continuation.json').is_file():
            notify('sleeping-owner-verified-release-'+run['id'],'recovered','A Famous Last Stories reel completed its release checks and is verified public on Facebook and YouTube: '+run['title']+'. Report the actual links and the separately recorded Facebook Story outcome.',links=[run['receipt']['facebook'],run['receipt']['youtube']],reports=[str(ROOT/'runs'/run['id']/'run.json')])
        return dict(run,facebookStory=story_result) if story_result else run
def maintain():
    c=assert_enabled()
    with lock('maintenance') as acquired:
        if not acquired:return {'status':'ALREADY_RUNNING'}
        now=NOW();local=now.astimezone(ZoneInfo(c['timezone']));day=local.date().isoformat()
        recover_stale_publication()
        state=read(ROOT/'state/maintenance.json') if (ROOT/'state/maintenance.json').exists() else {}
        # Owner snapshots at each local posting slot build actual 24/72-hour evidence.
        slot=next((s for s in c['slots'] if 0<=((local.hour*60+local.minute)-(int(s[:2])*60+int(s[3:])))<16),None)
        if slot and state.get('snapshotSlot')!=day+'T'+slot:
            state['snapshotSlot']=day+'T'+slot;write(ROOT/'state/maintenance.json',state)
            try:
                capture=subprocess.run([sys.executable,str(ROOT/'analytics/refresh.py'),'snapshot','--max-videos','80'],capture_output=True,text=True,timeout=1200)
                (ROOT/'state/snapshot-last.log').write_text(capture.stdout+'\n'+capture.stderr)
            except subprocess.TimeoutExpired:
                (ROOT/'state/snapshot-last.log').write_text('Snapshot timed out; no repeated request at this slot.\n')
        last=datetime.fromisoformat(state.get('analyticsAt','1970-01-01T00:00:00+00:00'))
        retry_after=datetime.fromisoformat(state.get('analyticsRetryAfter','1970-01-01T00:00:00+00:00'))
        if (now-last).total_seconds()>=c['analyticsEveryHours']*3600 and now>=retry_after:
            state['analyticsRetryAfter']=(now+timedelta(hours=3)).isoformat();write(ROOT/'state/maintenance.json',state)
            try:
                p=subprocess.run([sys.executable,str(ROOT/'analytics/refresh.py'),'refresh','--max-videos','100'],capture_output=True,text=True,timeout=2400)
                (ROOT/'state/analytics-last.log').write_text(p.stdout+'\n'+p.stderr)
                succeeded=p.returncode==0
            except subprocess.TimeoutExpired:
                succeeded=False;(ROOT/'state/analytics-last.log').write_text('Analytics collection timed out; next attempt after three hours.\n')
            if succeeded:
                state['analyticsAt']=NOW().isoformat();write(ROOT/'state/maintenance.json',state)
                try:adapt_strategy(c)
                except Exception as e:
                    write(ROOT/'state/strategy-error.json',{'at':NOW().isoformat(),'error':str(e)[:1500]})
                    notify('strategy-failure-'+day,'attention','The owner-data report completed, but the editorial strategy update failed. The previous strategy is retained.',reports=[str(ROOT/'state/strategy-error.json')])
                notify('analytics-'+day,'analytics_report','The 72-hour owner-data review is ready. Report actual Facebook earnings against the $50/day target, YouTube growth, matched-age winners, available/unknown metrics and recommended next tests. Do not assume causality or invent unavailable earnings.',reports=[str(ROOT/'analytics/latest.json')])
            else:notify('analytics-failure-'+day,'attention','The owner analytics refresh failed. Last known data is retained; no performance decisions were based on missing data.')
        if local.strftime('%H:%M')>=c['dailyDigestTime'] and state.get('digestDate')!=day:
            rec=runs();today=[x for x in publications() if date_local(datetime.fromisoformat(x['at']),c)==day]
            ready=sum(x['status']=='READY' for x in rec)
            links=[]
            for x in rec:
                if x.get('receipt') and date_local(datetime.fromisoformat(x.get('finishedAt',x['receipt'].get('verifiedAt',x['createdAt']))),c)==day:
                    links.extend(x['receipt'].get(k)for k in ['facebook','youtube'] if x['receipt'].get(k))
            notify('daily-'+day,'daily_summary',f'Famous Last Stories daily record: {len(today)} publication attempts/accepted uploads today against target {c["targetDailyReels"]}; {ready} release-ready reels. Distinguish verified dual-platform posts from partial/held runs using status.json. Summarize new links and only measured performance.',links=links[:16],reports=[str(ROOT/'state/status.json'),str(ROOT/'analytics/latest.json')])
            state['digestDate']=day;write(ROOT/'state/maintenance.json',state)
        return {'status':'MAINTAINED'}
def adapt_strategy(c):
    latest=read(ROOT/'analytics/latest.json')
    assert latest['validationAllPassed'],'Do not adapt from unvalidated analytics'
    folder=ROOT/'runs'/('strategy-'+NOW().strftime('%Y%m%dT%H%M%SZ'));folder.mkdir(exist_ok=True)
    activation=REVIEW_ACTIVATION.load(ROOT,c,NOW())
    prompt=(ROOT/'production/strategy-prompt.md').read_text()+'\n\nLatest validated report: '+latest['report']+'\nCurrent strategy: '+str(ROOT/'config/editorial-strategy.json')+'\nAuthoritative current target and review policy: '+json.dumps({'targetDailyReels':c['targetDailyReels'],'slots':c['slots'],'releaseReviewMode':'independent' if activation else c.get('releaseReviewMode','independent'),'legacyReleaseReviewMode':c.get('releaseReviewMode','independent'),'reviewActivation':activation['binding'] if activation else None,'authorization':str(ROOT/'config/authorization.json')})
    result=worker(prompt,folder/'strategy.json',folder/'strategy.log',c['model'],'high',10,ROOT/'production/strategy-output.schema.json',readonly=True)
    assert sum(x['dailyCount'] for x in result['artistMix'])==c['targetDailyReels']
    assert len(result['changes'])<=2 and result['keepPublicationCadence'] is True
    result['basedOnReport']=latest['report'];result['updatedAt']=NOW().isoformat()
    write(ROOT/'config/editorial-strategy.json',result)
def status(persist=False):
    c=settings();rec=runs()
    try:
        notification_config=read(ROOT/'notifications/config.json')
        if not isinstance(notification_config,dict):notification_config={}
    except (OSError,ValueError):notification_config={}
    try:
        channel=read(ROOT/'notifications/reporting-channel.json')
        if not isinstance(channel,dict):channel={}
    except (OSError,ValueError):channel={}
    # Same readiness rule as bridge.enqueue and the read-only Jordan helper.
    # A missing/invalid gate cannot activate Jordan, and a configured adapter
    # continues to report through Codex until verified handover evidence exists.
    enabled=notification_config.get('enabled')is True
    jordan=(channel.get('primary')=='jordan' and channel.get('jordanDeliveryEnabled')is True
            and bool(channel.get('confirmedScheduleIds')) and bool(channel.get('verifiedAt')))
    primary='disabled' if not enabled else 'jordan' if jordan else 'codex'
    label={'disabled':'Notification bridge disabled','jordan':'Jordan reporting tasks; pending events are not delivery confirmation','codex':'Codex chat; queued events are not delivery confirmation'}[primary]
    out={'at':NOW().isoformat(),'enabled':c['enabled'],'timezone':c['timezone'],'slots':c['slots'],'targetDailyReels':c['targetDailyReels'],'facebookPublicationMode':'immediate only; no platform schedules','requiredUploadCountry':'US','readyCount':sum(x['status']=='READY'for x in rec),'freeDiskGiB':round(shutil.disk_usage(WORK).free/1024**3,2),'runs':rec[-20:],'notifications':label,
         'notificationRouting':{'effectivePrimary':primary,'adapterEnabled':enabled,'codexQueueActive':primary=='codex','jordanGateVerified':jordan,'gatePath':str(ROOT/'notifications/reporting-channel.json'),'firstRecurringDeliveryVerified':channel.get('firstRecurringDeliveryVerified')is True}}
    network_path=ROOT/'state/normal-route-policy/activation.json'
    if network_path.exists() or network_path.is_symlink():
        try:
            network=module('fls_status_normal_route_policy',ROOT/'scripts/normal_route_policy.py').policy()
            out['legacyDefaultUploadCountry']='US'
            out['requiredUploadCountry']=network['record']['expectedExitCountry']
            out['newRunNetwork']={'status':'ACTIVE','mode':'direct','expectedCountry':network['record']['expectedExitCountry'],'expectedIp':network['record']['expectedExitIp'],'policyPath':network['path'],'policySha256':network['sha256'],'existingRunContractsPreserved':True}
        except Exception as error:
            out['newRunNetwork']={'status':'HELD','errorType':type(error).__name__,'directFallbackUsed':False}
    out['legacyReleaseReviewMode']=c.get('releaseReviewMode','independent');out['legacyIndependentReviewEnabled']=c.get('independentReviewEnabled',True)
    try:
        activation=REVIEW_ACTIVATION.load(ROOT,c,NOW())
        out['releaseReviewMode']='independent' if activation else out['legacyReleaseReviewMode']
        out['independentReviewEnabled']=True if activation else out['legacyIndependentReviewEnabled']
        if activation:out['newRunReviewActivation']={'status':'ACTIVE','binding':activation['binding'],'existingRunContractsPreserved':True}
    except (OSError,AssertionError,ValueError,TypeError,KeyError,AttributeError) as error:
        out['releaseReviewMode']=out['legacyReleaseReviewMode'];out['independentReviewEnabled']=out['legacyIndependentReviewEnabled']
        out['newRunReviewActivation']={'status':'HELD','reason':failure_text(error,500),'newRunProductionAllowed':False}
    out['productionReadiness']=_production_readiness(c,rec)
    out['editorialDeferredCount']=sum(x.get('status')=='EDITORIAL_DEFERRED' for x in rec)
    story_states=[]
    for run in rec:
        folder=story_folder(run);path=folder/'receipt.json' if (folder/'receipt.json').is_file() else folder/'coordinator.json'
        if not path.is_file():continue
        try:
            data=read(path);story_states.append({'runId':run['id'],'status':data.get('status'),'url':data.get('url'),'receipt':str(path)})
        except (OSError,ValueError):story_states.append({'runId':run['id'],'status':'STORY_STATE_UNREADABLE','receipt':str(path)})
    try:
        story_config=read(ROOT/'config/facebook-stories-authorization.json')
        if not isinstance(story_config,dict):raise ValueError('Invalid Stories configuration')
        story_config_readable=True
    except (OSError,ValueError):story_config={};story_config_readable=False
    out['facebookStories']={'authorization':str(ROOT/'config/facebook-stories-authorization.json'),'runs':story_states[-20:],
                            'enabled':story_config.get('authorized')is True and story_config.get('enabled')is True,
                            'futureReels':story_config.get('futureReels')is True,
                            'splitLongReels':story_config.get('splitLongReels')is True,
                            'configurationReadable':story_config_readable}
    try:
        out['privateMediaLibrary']=module('fls_coordinator_library_status',ROOT/'storage/library_status.py').summary(ROOT)
    except Exception:
        out['privateMediaLibrary']={'status':'LOCAL_STATUS_UNAVAILABLE','evidence':'Read-only local summary unavailable; no cloud verification performed'}
    if persist:write(ROOT/'state/status.json',out)
    return out
def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=['produce','publish','post-now','recover-preupload','recover-preflight','reconcile-preflight','continue-preflight','owner-renew-preflight','owner-recheck-gate','owner-post','share-story','maintain','status','pause','resume','repair','adopt-blocked-project','request-partial-repair','request-post-review-correction','request-john-post-review-correction','request-post-review-correction-review','request-owner-completion','request-manual-review-handoff','request-revolution-correction','request-revolution-boundary-completion','request-revolution-manual-review','request-capacity-continuation','request-disk-hold-repair','producer-exit']);p.add_argument('--run-id');p.add_argument('--owner-approval');p.add_argument('--immediate-request');p.add_argument('--renewal-request');p.add_argument('--adoption-request');p.add_argument('--partial-repair-request');p.add_argument('--post-review-correction-request');p.add_argument('--john-post-review-correction-request');p.add_argument('--post-review-correction-review-request');p.add_argument('--completion-request');p.add_argument('--gate-recheck-request');p.add_argument('--manual-review-handoff-request');p.add_argument('--revolution-correction-request');p.add_argument('--revolution-boundary-completion-request');p.add_argument('--revolution-manual-review-request');p.add_argument('--capacity-continuation-request');p.add_argument('--disk-hold-repair-request');a=p.parse_args()
    if a.action in ['pause','resume']:
        c=settings();c['enabled']=a.action=='resume';write(ROOT/'config/settings.json',c);result=status(persist=True)
    else:
        try:result=request_disk_hold_repair(a.run_id,a.disk_hold_repair_request) if a.action=='request-disk-hold-repair' else request_capacity_continuation(a.run_id,a.capacity_continuation_request) if a.action=='request-capacity-continuation' else owner_post(a.run_id,a.owner_approval) if a.action=='owner-post' else publish_now(a.run_id,a.immediate_request) if a.action=='post-now' else recover_preupload(a.run_id) if a.action=='recover-preupload' else recover_preflight(a.run_id) if a.action=='recover-preflight' else reconcile_preflight(a.run_id) if a.action=='reconcile-preflight' else continue_preflight(a.run_id,a.immediate_request) if a.action=='continue-preflight' else owner_renew_preflight(a.run_id,a.renewal_request) if a.action=='owner-renew-preflight' else owner_recheck_gate(a.run_id,a.gate_recheck_request) if a.action=='owner-recheck-gate' else repair_existing(a.run_id) if a.action=='repair' else adopt_blocked_project(a.run_id,a.adoption_request) if a.action=='adopt-blocked-project' else request_partial_repair(a.run_id,a.partial_repair_request) if a.action=='request-partial-repair' else request_post_review_correction(a.run_id,a.post_review_correction_request) if a.action=='request-post-review-correction' else request_john_post_review_correction(a.run_id,a.john_post_review_correction_request) if a.action=='request-john-post-review-correction' else request_post_review_correction_review(a.run_id,a.post_review_correction_review_request) if a.action=='request-post-review-correction-review' else request_owner_completion(a.run_id,a.completion_request) if a.action=='request-owner-completion' else request_manual_review_handoff(a.run_id,a.manual_review_handoff_request) if a.action=='request-manual-review-handoff' else request_revolution_correction(a.run_id,a.revolution_correction_request) if a.action=='request-revolution-correction' else request_revolution_boundary_completion(a.run_id,a.revolution_boundary_completion_request) if a.action=='request-revolution-boundary-completion' else request_revolution_manual_review(a.run_id,a.revolution_manual_review_request) if a.action=='request-revolution-manual-review' else share_story(a.run_id) if a.action=='share-story' else producer_exit() if a.action=='producer-exit' else globals()[a.action]()
        finally:
            if a.action!='status':status(persist=True)
    print(json.dumps(result,indent=2,ensure_ascii=False))
if __name__=='__main__':main()
