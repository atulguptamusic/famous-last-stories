"""One new, bounded p08-only caption correction; never replay old allowances.

Standing creation and active keep-posting steering authorize this explicit new
scope. Earlier normal results, consumed reservations and deadlines remain true.
Verified private history offload must precede intake. Only the existing producer
service consumes the request; complete fresh QA and independent review follow.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import fcntl
import json
import math
import os
from pathlib import Path
import re
import stat

RUN_ID='20261019T161506Z'
PROJECT='remotion-auto-prince-cellphone-answer-'+RUN_ID
FIELD='princeCaptionScopeCorrection'
RESULT='prince-caption-scope-correction-result.json'
PHASE='prince_caption_scope_correction_worker'
POLICY='owner_creation_p08_caption_scope_correction_v1'
INITIAL_SHA='7beabc6bcceff76b69fa344940a7dad35cba52418d0c1db9a92221f9dd8aac03'
HISTORY_SHA='c2ad9b95fdb84be15f61ca7feb0f0a3da0eabbb53dfbfd3c6ad9999ff95d7bde'
SECONDS=2384
ADDITIONAL_BYTES=64*1024**2
RESERVE_BYTES=2097152000
OLD_TOP='top:shot?.captionY??p.captionY'
NEW_TOP="top:shot?.id==='c10'&&p.id==='p08'?p.captionY:(shot?.captionY??p.captionY)"
SCOPE='Only p08 captionY1300→1480 with conditional p08/c10 component override; every other timed text/source/voice/music/crop/default stays fixed'


def helpers(C):
    prior=C._initial_technical_module()
    assert C.sha(Path(prior.__file__))==INITIAL_SHA,'Frozen initial technical policy changed'
    return prior.base(C)


def history_module(C):
    path=C.ROOT/'scripts/private_working_history.py'
    raw=helpers(C)._raw(C,path,C.ROOT/'scripts',1024**2)
    assert hashlib.sha256(raw).hexdigest()==HISTORY_SHA,'Reviewed private working-history helper differs'
    return C.module('fls_p08_private_history',path)


def paths(C):return C.ROOT/'runs'/RUN_ID,C.WORK/PROJECT
def request_path(C):return C.ROOT/'state/prince-caption-scope-corrections'/(RUN_ID+'.json')


def require_held_producer(C):
    """Verify actual canonical flock contention before skipping acquisition."""
    path=C.ROOT/'state/producer.lock'
    assert path==path.resolve() and path.parent==path.parent.resolve(),'Producer lock path is not canonical'
    before=path.lstat();fd=os.open(path,os.O_RDWR|os.O_NOFOLLOW)
    try:
        current=os.fstat(fd)
        assert stat.S_ISREG(current.st_mode) and current.st_uid==os.getuid() and current.st_nlink==1 and not current.st_mode&stat.S_IWOTH and (current.st_dev,current.st_ino)==(before.st_dev,before.st_ino),'Producer handoff lock is not owned, regular and stable'
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        fcntl.flock(fd,fcntl.LOCK_UN)
        raise AssertionError('Canonical producer lock is not actually held')
    finally:os.close(fd)


def history_evidence(C,run,require_fresh=True):
    H=history_module(C);proof=H.verify_offload_evidence(C,run,require_fresh=require_fresh)
    assert isinstance(proof,dict) and proof.get('files'),'Complete offloaded historical media proof is required'
    for name in ('receipt','manifest'):
        path=Path(proof[name+'Path']);helpers(C)._raw(C,path,C.ROOT/'state',8*1024**2)
        assert C.sha(path)==proof[name+'Sha256'],'Private history receipt/manifest changed'
    remote={}
    _,project=paths(C)
    for row in proof['files']:
        path=Path(row['path'])
        assert path.is_absolute() and path==path.resolve() and any(path.is_relative_to(project/name) for name in ('creative-repair-continuation-preserved','initial-technical-completion-preserved')),'Offload may cover only the two older historical journals'
        assert not path.exists() and not path.is_symlink() and re.fullmatch(r'[a-f0-9]{64}',row['sha256']) and type(row['bytes']) is int and row['bytes']>0 and isinstance(row['backupMember'],str),'Offloaded history must have an honest missing-local verified locator'
        assert str(path) not in remote,'Duplicate offloaded member'
        remote[str(path)]=row['sha256']
    local={}
    for field,dirname,entries in (('creativeRepairContinuation','creative-repair-continuation-preserved','creative'),('initialTechnicalCompletion','initial-technical-completion-preserved','technical')):
        path=project/dirname/'audit.json';audit=C.read(path)
        assert C.sha(path)==run[field]['auditSha256'],'Original historical journal changed'
        rows=audit['originalSnapshot']['preserve'] if entries=='creative' else audit['entries']
        local[str(path)]=C.sha(path)
        for row in rows.values():
            p=Path(row['preservedPath']);expected=row['sha256']
            if str(p) in remote:assert remote[str(p)]==expected,'Offload locator differs from exact historical bytes'
            else:local[str(p)]=helpers(C)._data(p,C.WORK,expected)
    assert set(remote)<=set(str(Path(v['preservedPath']))for field,dirname,kind in (('creativeRepairContinuation','creative-repair-continuation-preserved','creative'),('initialTechnicalCompletion','initial-technical-completion-preserved','technical')) for v in (C.read(project/dirname/'audit.json')['originalSnapshot']['preserve'] if kind=='creative' else C.read(project/dirname/'audit.json')['entries']).values()),'Offload contains an unregistered historical member'
    return proof,local


def allocation(C,run,folder):
    B=helpers(C);old=run['initialTechnicalCompletion']
    assert old.get('outcome')=='BLOCKED' and old.get('allocatedTechnicalSecondsRemaining')==0 and old.get('allocatedTechnicalSeconds')==3177 and old.get('newScopedAllocation') is True,'Earlier scoped technical reservation must remain consumed'
    log=B._raw(C,folder/'initial-technical-completion.log',folder,32*1024**2)
    headers=re.findall(rb'^\{"hardDeadlineUtc": .*?"maximumWorkerSeconds": [^}]+\}$',log,re.M)
    assert len(headers)==1,'Previous normal worker bound is not unique'
    header=json.loads(headers[0]);assert header['maximumWorkerSeconds']==3177,'Earlier technical phase grant changed'
    start=B._time(header['hardDeadlineUtc'])-timedelta(seconds=3177)
    end=B._time(old['workerReturnedAt']);elapsed=math.ceil((end-start).total_seconds())
    assert start>=B._time(old['reservedAt']) and start<end<=B._time(header['hardDeadlineUtc']) and end<=C.NOW() and elapsed==793 and 3177-elapsed==SECONDS,'Conservative actual technical elapsed accounting changed'
    assert old['observedPriorWorkerElapsedCeilSeconds']==4131 and old['aggregateUpperBoundSeconds']==7308 and old['originalAggregateCeilingSeconds']==7800,'Original aggregate worker accounting changed'
    return {'policy':POLICY,'newScopedAllocation':True,'allocatedCorrectionSeconds':SECONDS,
        'authorizationBasis':'standing autonomous creation and current keep-posting steering; new caption-only correction allocation, not an interruption or previously bankable wallet',
        'previousTechnicalWorkerStartedAt':start.isoformat(),'previousTechnicalNormallyReturnedAt':end.isoformat(),
        'previousTechnicalElapsedCeilSeconds':elapsed,'measuredUnusedTechnicalRuntimeUpperBoundSeconds':SECONDS,
        'observedPriorWorkerElapsedCeilSeconds':4924,'aggregateUpperBoundSeconds':4924+SECONDS,
        'originalAggregateCeilingSeconds':7800,'oldGrantsDeadlinesAndConsumedReservationsUnmodified':True,'interruptionClaimed':False}


def approved_inputs(C,project):
    B=helpers(C);component=project/'src/Captions.tsx';pages=project/'src/caption-pages.json'
    raw=B._raw(C,component,project,1024**2)
    assert raw.count(OLD_TOP.encode())==1 and NEW_TOP.encode() not in raw,'Exact caption component baseline differs'
    data=json.loads(B._raw(C,pages,project,1024**2));assert isinstance(data,list),'Caption pages must remain an array'
    rows=[row for row in data if row.get('id')=='p08'];assert len(rows)==1,'Exact pagep08 missing'
    p=rows[0]
    assert p.get('captionY')==1300 and p.get('startMs')==18300 and p.get('endMs')==19100 and p.get('fontSize')==60 and p.get('lines')==[[0,1,2,3,4]] and [x['text'].strip().lower()for x in p['words']]==['but','how','do','you','survive'],'Only the exact one-line timed p08 may move'
    p['captionY']=1480
    changed={str(component):raw.replace(OLD_TOP.encode(),NEW_TOP.encode()),str(pages):(json.dumps(data,indent=2,ensure_ascii=False)+'\n').encode()}
    return changed,{name:hashlib.sha256(value).hexdigest()for name,value in changed.items()}


def snapshot(C,c):
    B=helpers(C);folder,project=paths(C);raw=B._raw(C,folder/'run.json',folder);run=json.loads(raw)
    assert run.get('id')==RUN_ID and run.get('projectPath')==str(project) and project==project.resolve() and run.get('status')=='BLOCKED' and run.get('producerPhaseActive') is False,'Exact inactive blocked Prince run required'
    assert all(type(run.get(k)) is int and run[k]==1 for k in ('productionAttempt','repairAttempts')) and not run.get('producerServiceExit'),'Prior attempts and normal returns must remain intact'
    assert FIELD not in run and not any(p.exists() or p.is_symlink()for p in (folder/RESULT,folder/'prince-caption-scope-correction.log',project/'prince-caption-scope-correction-preserved')),'Caption correction was consumed or partially preserved'
    assert not any(r.get('status') in {'PRODUCING','REVIEWING'} or r.get('producerPhaseActive') is True for r in C.runs()),'Another producer remains active'
    assert not any(run.get(k)for k in ('repairRequested','repairResumeRequested','produceResumeRequested','produceCapacityResumeRequested','ownerCompletionRequested','manualCompletionRequested','reviewHandoffRequested')),'Another recovery is pending'
    B._no_publication(C,run,project)
    review=C.read(folder/'reviewer-result.json')
    assert review.get('status')=='BLOCKED' and review.get('videoSha256')==run['videoSha256']==C.sha(project/'output/reel.mp4') and len(review.get('unresolvedIssues',[]))==1 and 'Caption face-clearance failure in shot c10' in review['unresolvedIssues'][0],'Only the actual current c10 face-clearance hold is eligible'
    assert run['producerPhase']['phase']=='independent_review' and run['initialTechnicalCompletion'].get('workerReturnedAt'),'Completed actual technical review is required'
    auth=json.loads(B._raw(C,C.ROOT/'config/authorization.json',C.ROOT/'config'))
    assert all(auth.get(k) is True for k in ('authorized','autonomousCreation','autonomousReview')) and c==C.assert_enabled(),'Current standing creation/review authority is absent'
    C.REVIEW_ACTIVATION.validate_run(C.ROOT,c,run,C.NOW());assert run['independentReviewActivation']['mode']=='independent','Fresh actual independent review remains mandatory'
    proof,history=history_evidence(C,run);changed,approved=approved_inputs(C,project)
    fixed=dict(history);sources=C.read(project/'research/sources.json')
    for row in sources['sources']+sources.get('primaryVerification',[]):fixed[row['file']]=B._data(Path(row['file']),C.WORK,row['sha256'])
    for name in ('src','research','scripts','public'):
        for path in (project/name).rglob('*'):
            assert not path.is_symlink(),'Fixed input cannot be symlinked'
            if path.is_file() and path.stat().st_size and str(path)not in changed:fixed[str(path)]=B._data(path,C.WORK,C.sha(path))
    for name in ('package.json','package-lock.json','tsconfig.json','remotion.config.ts','output/post-draft.json','qa/production-provenance.json'):
        path=project/name
        if path.is_file():fixed[str(path)]=B._data(path,C.WORK,C.sha(path))
    # Older test/preflight/source frames are immutable reusable history, never
    # a substitute for NEW current-export frames or the new full-lean probe.
    for path in (project/'qa').rglob('*'):
        if path.is_file() and path.stat().st_size and (path.is_relative_to(project/'qa/continuation-source') or path.name.startswith(('test-','preflight-'))):fixed[str(path)]=B._data(path,C.WORK,C.sha(path))
    preserve={str(folder/'run.json'):B._file(C,folder/'run.json',folder)};reviews={}
    for path in folder.iterdir():
        if path.is_file() and path.name!='run.json':
            digest=hashlib.sha256(B._raw(C,path,folder,32*1024**2)).hexdigest()
            if path.name.startswith('reviewer'):
                reviews[str(path)]=digest;preserve[str(path)]=B._file(C,path,folder)
            else:fixed[str(path)]=digest
    for parent in (project/'qa',project/'output'):
        for path in parent.rglob('*'):
            assert not path.is_symlink(),'Current evidence cannot be symlinked'
            if path.is_file() and path.stat().st_size and str(path)not in fixed and path.suffix not in {'.pid','.pyc'}:preserve[str(path)]=B._file(C,path,project)
    for name in ('delivery.json','src/Captions.tsx','src/caption-pages.json'):
        path=project/name;preserve[str(path)]=B._file(C,path,project)
    focus=run['artistFocus'];request=run['productionRequest'];normal=run['normalRoutePolicy']
    assert request['id']=='prince-spoken-replacement-owner-20261019' and request['artist']==focus['artist']=='Prince','Original story/artist scope changed'
    bindings={str(p):C.sha(p)for p in (C.ROOT/'config/authorization.json',C.ROOT/'config/settings.json',C.ROOT/'storage/library-config.json',C.ROOT/'scripts/control.py',Path(__file__),Path(C._initial_technical_module().__file__),Path(B.__file__),Path(history_module(C).__file__),Path(proof['receiptPath']),Path(proof['manifestPath']),Path(request['briefPath']),Path(focus['focusPath']),Path(focus['briefPath']),Path(normal['path']),Path(run['independentReviewActivation']['path']))}
    for path,expected in ((request['briefPath'],request['briefSha256']),(focus['focusPath'],focus['focusSha256']),(focus['briefPath'],focus['briefSha256']),(normal['path'],normal['sha256'])):assert bindings[path]==expected,'Bound scope/policy differs'
    baseline=C._production_project_allocated_bytes(project);global_cap=c.get('maxDiskMBPerProject',350)*1024**2
    library=json.loads(B._raw(C,C.ROOT/'storage/library-config.json',C.ROOT/'storage',32768))
    assert global_cap==367001600 and library.get('authorized')is True and library.get('enabled')is True and library.get('workspace')==str(C.WORK) and library.get('disk_reserve_bytes')==RESERVE_BYTES,'Unchanged global budget/reserve required'
    ceiling=min(global_cap,baseline+ADDITIONAL_BYTES)
    assert ceiling-baseline==ADDITIONAL_BYTES,'Verified history offload has not restored the required scoped64MiB headroom'
    assert C._blocked_project_process_snapshot(project,run).get('stoppedProducerAndProjectProcesses')is True,'Project helpers remain active'
    return {'runSha256':hashlib.sha256(raw).hexdigest(),'allocation':allocation(C,run,folder),'historyEvidence':proof,'fixedSha256':fixed,'priorCoordinatorReviewSha256':reviews,'preserve':preserve,'approvedCaptionInputSha256':approved,'bindingsSha256':bindings,'storage':{'baselineAllocatedProjectBytes':baseline,'maximumAdditionalBytes':ADDITIONAL_BYTES,'phaseProjectCeilingBytes':ceiling,'globalProjectCeilingBytes':global_cap,'hardReserveBytes':RESERVE_BYTES,'baselineNeverRebased':True}}


def prepare_request(C,producer_held=False):
    c=C.assert_enabled()
    assert type(producer_held)is bool,'Producer handoff flag must be boolean'
    if producer_held:require_held_producer(C)
    with helpers(C)._guards(C,producer_held=producer_held):
        v=snapshot(C,c);assert not request_path(C).exists() and not request_path(C).is_symlink(),'Correction request already exists'
        now=C.NOW()
        return {'schemaVersion':1,'kind':POLICY,'authorized':True,'runId':RUN_ID,'projectPath':str(C.WORK/PROJECT),'requestedAt':now.isoformat(),'expiresAt':(now+timedelta(hours=2)).isoformat(),'maximumCorrections':1,'allocatedCorrectionSeconds':SECONDS,'newProductionAttempts':0,'newAutomaticRepairAttempts':0,'allowPublication':False,'qualityExceptionUsed':False,'scope':SCOPE,'snapshot':v}


def read_request(C):
    B=helpers(C);path=request_path(C);raw=B._raw(C,path,path.parent,2*1024**2);req=json.loads(raw)
    assert isinstance(req,dict) and set(req)=={'schemaVersion','kind','authorized','runId','projectPath','requestedAt','expiresAt','maximumCorrections','allocatedCorrectionSeconds','newProductionAttempts','newAutomaticRepairAttempts','allowPublication','qualityExceptionUsed','scope','snapshot'},'Unsupported correction request fields'
    assert path.parent==path.parent.resolve() and path.parent.stat().st_uid==os.getuid() and stat.S_IMODE(path.parent.stat().st_mode)==0o700 and stat.S_IMODE(path.stat().st_mode)==0o600,'Correction request must be private'
    assert type(req.get('schemaVersion'))is int and req['schemaVersion']==1 and req.get('kind')==POLICY and req.get('authorized')is True and req.get('runId')==RUN_ID and req.get('projectPath')==str(C.WORK/PROJECT) and req.get('scope')==SCOPE,'Exact correction policy/run differs'
    assert all(type(req.get(k))is int for k in ('allocatedCorrectionSeconds','maximumCorrections','newProductionAttempts','newAutomaticRepairAttempts')) and req['allocatedCorrectionSeconds']==SECONDS and req['maximumCorrections']==1 and req['newProductionAttempts']==req['newAutomaticRepairAttempts']==0 and req.get('allowPublication')is False and req.get('qualityExceptionUsed')is False,'Correction cannot expand scope/attempts or publication authority'
    assert B._time(req['requestedAt'])<=C.NOW()<B._time(req['expiresAt'])<=B._time(req['requestedAt'])+timedelta(hours=2),'Correction request expired or future'
    return req,hashlib.sha256(raw).hexdigest()


def sync_path(path):
    with Path(path).open('rb')as handle:os.fsync(handle.fileno())
    fd=os.open(Path(path).parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)


def active_binding(C,run,r,req,digest):
    """The tighter budget applies only to this durable live reservation."""
    folder,project=paths(C);audit_path=project/'prince-caption-scope-correction-preserved/audit.json'
    assert r['requestSha256']==digest and r['requestPath']==str(request_path(C)) and r['storage']==req['snapshot']['storage'] and r['allocatedCorrectionSeconds']==SECONDS and r['newScopedAllocation']is True,'Active scoped storage binding changed'
    assert r['auditPath']==str(audit_path) and C.sha(audit_path)==r['auditSha256'],'Active correction journal differs'
    audit=C.read(audit_path)
    assert audit['status']=='PRESERVED' and audit['requestSha256']==digest and audit['originalSnapshot']==req['snapshot'],'Active reservation lacks its preserved original snapshot'
    original=audit['entries'][str(folder/'run.json')]
    assert C.sha(Path(original['preservedPath']))==req['snapshot']['runSha256']==original['sha256'],'Preserved original run differs'
    old=C.read(Path(original['preservedPath']))
    for key in ('productionAttempt','repairAttempts','creativeRepairContinuation','initialTechnicalCompletion','productionRequest','artistFocus','normalRoutePolicy','independentReviewActivation'):
        assert run.get(key)==old.get(key),'Active correction changed prior coordinator binding: '+key
    phase=run.get('producerPhase',{})
    # The coordinator checks disk after reservation, before C.worker writes its
    # new phase. This short prelaunch state is bound to the original phase.
    prelaunch=not r.get('workerReturnedAt') and run.get('producerPhaseActive')is False and phase==old.get('producerPhase')
    own_phase=phase.get('runId')==RUN_ID and ((run['status']=='PRODUCING' and phase.get('phase')==PHASE and phase.get('workerGrantSeconds')==SECONDS)or(run['status']=='REVIEWING' and phase.get('phase')=='independent_review' and 0<phase.get('workerGrantSeconds',0)<=C.settings()['maxReviewMinutes']*60))
    # Normal worker/reviewer return legitimately marks its own phase inactive
    # before the coordinator performs its final disk check. No new phase or
    # rebased budget is admitted by that handoff.
    assert prelaunch or own_phase,'Scoped allocation is outside its exact producer/reviewer phase'


def pending(C,c):
    req,digest=read_request(C);assert snapshot(C,c)==req['snapshot'],'Correction inputs changed after intake';return req,digest


def pending_project(C,records):
    if not request_path(C).exists() and not request_path(C).is_symlink():return None
    if FIELD in next((r for r in records if r.get('id')==RUN_ID),{}):return None
    pending(C,C.settings());return C.WORK/PROJECT


def scoped_budget(C,c,project,ordinary):
    """Only this exact protected pending/live scope narrows extra allocation."""
    if Path(project)!=C.WORK/PROJECT or not request_path(C).exists():return ordinary
    run=C.read(paths(C)[0]/'run.json');r=run.get(FIELD)
    if r and r.get('finishedAt'):return ordinary
    if r:
        assert run.get('status')in {'PRODUCING','REVIEWING'} and not run.get('publishStartedAt'),'Invalid active correction budget state'
        req,digest=read_request(C);active_binding(C,run,r,req,digest)
        assert all(C.sha(Path(p))==h for p,h in req['snapshot']['bindingsSha256'].items()),'Active scoped authority changed'
    else:req,_=pending(C,c)
    s=req['snapshot']['storage'];assert s['maximumAdditionalBytes']==ADDITIONAL_BYTES and s['hardReserveBytes']==ordinary['libraryReserveBytes']==RESERVE_BYTES and s['globalProjectCeilingBytes']==ordinary['projectBudgetBytes']==367001600 and s['phaseProjectCeilingBytes']==min(367001600,s['baselineAllocatedProjectBytes']+ADDITIONAL_BYTES),'Scoped budget baseline/allocation drift'
    allocated=ordinary['existingProjectAllocatedBytes'];assert allocated<=s['phaseProjectCeilingBytes'],'Scoped correction exceeded its stricter allocated-byte ceiling'
    remaining=max(0,s['phaseProjectCeilingBytes']-allocated)
    return dict(ordinary,minimumFreeBytes=max(ordinary['configuredMinimumFreeBytes'],RESERVE_BYTES+remaining),scopedCorrectionPolicy=POLICY,scopedBaselineAllocatedProjectBytes=s['baselineAllocatedProjectBytes'],scopedProjectCeilingBytes=s['phaseProjectCeilingBytes'],remainingScopedBudgetBytes=remaining,maximumAdditionalBytes=ADDITIONAL_BYTES)


def preserve(C,req,digest):
    B=helpers(C);_,project=paths(C);folder=project/'prince-caption-scope-correction-preserved';folder.mkdir(mode=0o700)
    entries=json.loads(json.dumps(req['snapshot']['preserve']))
    for i,(name,row)in enumerate(entries.items()):row.update(preservedPath=str(folder/('artifact-'+str(i))),operation='rename'if Path(name).is_relative_to(project)and Path(name).suffix.lower()in B.MEDIA else'copy',state='PLANNED')
    record={'kind':POLICY,'requestSha256':digest,'originalSnapshot':req['snapshot'],'entries':entries,'status':'PRESERVING','coordinatorReviewPaths':'Privately copied unchanged before work; only canonical reviewer replaces live reviewer paths after producer return.'}
    path=folder/'audit.json';B._durable(path,(json.dumps(record,indent=2)+'\n').encode())
    for name,row in entries.items():
        raw=B._raw(C,name,C.WORK);assert hashlib.sha256(raw).hexdigest()==row['sha256'],'Correction preservation source changed'
        target=Path(row['preservedPath'])
        if row['operation']=='rename':
            assert Path(name).stat().st_dev==folder.stat().st_dev,'Preservation must remain on same filesystem'
            Path(name).rename(target)
            for parent in {Path(name).parent,folder}:
                fd=os.open(parent,os.O_RDONLY|os.O_DIRECTORY)
                try:os.fsync(fd)
                finally:os.close(fd)
        else:B._durable(target,raw)
        assert C.sha(target)==row['sha256'],'Historical bytes differ after preservation'
        row['state']='PRESERVED_VERIFIED';C.write(path,record)
    record['status']='PRESERVED';C.write(path,record)
    with path.open('rb')as f:os.fsync(f.fileno())
    fd=os.open(folder,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)
    return path,C.sha(path)


def consume_locked(C,c):
    if not request_path(C).exists() and not request_path(C).is_symlink():return None
    B=helpers(C);folder,project=paths(C)
    if FIELD in C.read(folder/'run.json'):return None
    try:
        assert re.fullmatch(r'[a-f0-9]{32}',os.environ.get('INVOCATION_ID','')),'Only existing tracked producer service may consume correction'
        require_held_producer(C)
        with B._guards(C,producer_held=True):
            req,digest=pending(C,c);C._require_production_disk(c,project);run=C.read(folder/'run.json')
            audit_path,audit_sha=preserve(C,req,digest)
            assert C.sha(folder/'run.json')==req['snapshot']['runSha256'],'Run changed before correction reservation'
            reservation=dict(req['snapshot']['allocation'],storage=req['snapshot']['storage'],requestPath=str(request_path(C)),requestSha256=digest,auditPath=str(audit_path),auditSha256=audit_sha,reservedAt=C.NOW().isoformat(),newProductionAttempts=0,newAutomaticRepairAttempts=0,publicationAuthorized=False)
            run.update(status='PRODUCING',**{FIELD:reservation});C.put(run)
            sync_path(folder/'run.json')
            # The request's source baseline has already been audited. Apply only
            # the exact authorized two-file layout delta after one-use reserve.
            changed,approved=approved_inputs(C,project);assert approved==req['snapshot']['approvedCaptionInputSha256'],'Approved caption change differs'
            for name,raw in changed.items():
                path=Path(name)
                if path.suffix=='.json':C.write(path,json.loads(raw))
                else:
                    tmp=path.with_name(path.name+'.p08-correction-tmp');B._durable(tmp,raw);tmp.replace(path)
                assert C.sha(path)==approved[name],'Caption override bytes differ from approved delta'
                sync_path(path)
            C._require_production_disk(c,project)
        prompt=(C.ROOT/'production/worker-prompt.md').read_text()+'''\n\nEXACT NEW P08-ONLY CAPTION CORRECTION. This is new bounded coordinator-authorized scope, NOT interruption recovery, an old wallet, attempt reset or a publication waiver. Old normally BLOCKED reviews and consumed reservations remain intact. You have ONLY2384sec; observed prior workerceil4924+2384=7308<=unchanged7800aggregate ceiling. The coordinator has applied the ONLY approved input changes: p08 captionY1480, effective solely when pagep08/shotc10 match; every other text/timing/font/colour/animation/source/voice/music/crop/shot/default is immutable. Do not modify source/style inputs or existing scripts. Current held504d export had a real face/chin collision. First perform a genuine new full-size p08 probe through ALL18.3–19.1s animation/lean, especially555/561/570/572 and transition573, inspect the actual images and measure the ENTIRE rendered ink/stroke/shadow<=Y1620 and below Hall's whole mouth/chin. Expected old one-line lower bound1419.01+180=1599.01 is only a hypothesis, never proof. Leave following p09/two-line captionY1300 unchanged. If this exact correction cannot clear the face and margins, return truthfulBLOCKED; no improvised extra design/framing change. Then full735frame/24.5s render and ALL genuine fresh current-export decode/PTS/DTS/CFR/AAC/native/ASR/caption/source/pacing/cover/browser/visual QA and real current contact/full-size/boundary inspections. No unsafe GOP splice or stale QA reuse. Historical/source/test artifacts may be read at original locations or verified private locators; never pretend offloaded old media is local or old-export evidence approves the new export. Full boundary PNGs losslesslevel9 with decoded pixel identity. NEW QA-only helpers may adapt effective p08placement/resource accounting; frozen originals stay intact. NormalVPS route remains bound. Before AND after every heavy task and each extraction group, measure actual allocated project bytes/root free against the SEALED baseline+64MiB phase ceiling and unchanged2,097,152,000B reserve; never rebaseline, enlarge350MiBglobalcap, or blindly restore historical galleries. All retained local history counts; private offload is validated historical storage, not deletion of evidence. Use new helper names; process render/FFmpeg/browser/ASR sequentially, renderconcurrency1,3GiBmemorycap, close owned browsers beforeASR. Coordinator alone runs actual fresh independent review, release gate and publication. Return READY_FOR_REVIEW only after full true producer QA, otherwiseBLOCKED.\n'''+json.dumps({'runId':RUN_ID,'projectPath':str(project),'normalRoutePolicy':run['normalRoutePolicy'],'protectedRequestPath':str(request_path(C)),'protectedRequestSha256':digest,'correctionAuditPath':str(audit_path),'correctionAuditSha256':audit_sha,'storage':reservation['storage'],'allocatedCorrectionSeconds':SECONDS,'outputResult':str(folder/RESULT)},indent=2)
        result=C.worker(prompt,folder/RESULT,folder/'prince-caption-scope-correction.log',c['model'],c['reasoningEffort'],SECONDS/60,C.ROOT/'production/worker-output.schema.json')
        fresh=C.read(folder/'run.json');mutable={'producerPhase','producerPhaseActive','productionWorkerStartedAt','updatedAt'}
        assert {k:v for k,v in fresh.items()if k not in mutable}=={k:v for k,v in run.items()if k not in mutable},'Correction worker changed coordinator/consumed history/counters'
        C._adopt_producer_phase(run);reservation.update(workerReturnedAt=C.NOW().isoformat(),allocatedCorrectionSecondsRemaining=0)
        assert all(C.sha(Path(p))==h for p,h in req['snapshot']['fixedSha256'].items()),'Correction changed frozen local source/history'
        assert all(C.sha(Path(p))==h for p,h in req['snapshot']['approvedCaptionInputSha256'].items()),'Correction changed more than approved p08 layout'
        assert all(C.sha(Path(p))==h for p,h in req['snapshot']['priorCoordinatorReviewSha256'].items()),'Producer rewrote prior independent review'
        # The immutable historical receipt was fresh at intake/offload. Do not
        # misrepresent a second remote readback or expire preserved history
        # merely because the measured correction itself took time.
        assert history_evidence(C,run,require_fresh=False)[0]==req['snapshot']['historyEvidence'],'Verified remote historical proof changed'
        assert c==C.assert_enabled() and all(C.sha(Path(p))==h for p,h in req['snapshot']['bindingsSha256'].items()),'Correction authority/code changed'
        audit=C.read(audit_path);assert C.sha(audit_path)==audit_sha and all(C.sha(Path(row['preservedPath']))==row['sha256']for row in audit['entries'].values()),'Preserved held export/review/QA changed'
        C._require_production_disk(c,project);B._no_publication(C,run,project)
        assert result.get('status')=='READY_FOR_REVIEW' and result.get('projectPath')==str(project),'P08 correction did not complete the same reel'
        d=C.read(project/'delivery.json');assert d.get('producerQAComplete')is True and d.get('published')is False and d.get('status')=='READY_FOR_REVIEW' and d.get('projectPath')==str(project) and d['sha256']==result['videoSha256']==C.sha(project/'output/reel.mp4'),'Fresh corrected current handoff differs'
        C._check_requested_artist(run,project);run.update(status='REVIEWING',title=d['title'],videoSha256=d['sha256']);C.put(run);C.review_project(run,c)
        C._require_production_disk(c,project)
        assert C.sha(audit_path)==audit_sha and all(C.sha(Path(row['preservedPath']))==row['sha256']for row in audit['entries'].values()),'Canonical review changed retained old history'
        reservation.update(finishedAt=C.NOW().isoformat(),outcome='READY');run.update(status='READY',readyAt=C.NOW().isoformat());run.pop('failure',None);C.put(run);C._finish_production_request(run);return run
    except Exception as error:
        if FIELD not in locals().get('run',{}):return {'status':'PRINCE_CAPTION_CORRECTION_HELD','runId':RUN_ID,'reason':C.failure_text(error),'workerStarted':False}
        C._adopt_producer_phase(run);reservation.update(finishedAt=C.NOW().isoformat(),allocatedCorrectionSecondsRemaining=0,outcome='BLOCKED');run.update(status='BLOCKED',failure=C.failure_text(error));C.put(run)
        C.notify('prince-caption-correction-'+RUN_ID,'attention','Exact p08 correction held: '+run['failure'],reports=[str(folder/'run.json')]);return run


def active(C,run,phase,now,c):
    try:
        B=helpers(C);r=run[FIELD]
        if r.get('finishedAt') or run.get('producerPhaseActive')is not True or run.get('producerPhase')!=phase or phase.get('runId')!=RUN_ID:return False
        if phase['phase']==PHASE:return run['status']=='PRODUCING' and phase['workerGrantSeconds']==r['allocatedCorrectionSeconds']==SECONDS and r['aggregateUpperBoundSeconds']==7308 and B._time(r['reservedAt'])<=B._time(phase['phaseStartedAt'])<=now<B._time(phase['phaseStartedAt'])+timedelta(seconds=SECONDS)
        return phase['phase']=='independent_review' and run['status']=='REVIEWING' and r.get('workerReturnedAt') and 0<phase['workerGrantSeconds']<=c['maxReviewMinutes']*60 and B._time(r['workerReturnedAt'])<=B._time(phase['phaseStartedAt'])<=now<B._time(phase['phaseStartedAt'])+timedelta(seconds=phase['workerGrantSeconds'])
    except (KeyError,ValueError,TypeError):return False
