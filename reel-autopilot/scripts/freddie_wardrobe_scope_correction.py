"""One new, bounded wardrobe-only visual correction; never replay old allowances.

Standing creation and active keep-posting steering authorize this explicit new
scope. Earlier normal results, consumed reservations and deadlines remain true.
Enough unchanged reserve and bounded project headroom must precede intake. Only the existing producer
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

RUN_ID='20261019T195643Z'
PROJECT='remotion-auto-freddie-kind-of-magic-transformation-'+RUN_ID
FIELD='freddieWardrobeScopeCorrection'
RESULT='freddie-wardrobe-scope-correction-result.json'
PHASE='freddie_wardrobe_scope_correction_worker'
POLICY='owner_creation_freddie_wardrobe_scope_correction_v1'
BASE_SHA='6464fa116d431871c4eee66d4af0ca27942ce6d08e60eb75228238eec841089d'
SECONDS=1920
ADDITIONAL_BYTES=64*1024**2
RESERVE_BYTES=2097152000
SCOPE='Only s09/s12 visual replacement at output frames465..515 using existing source magic21.04..22.74; narration/audio/captions/other shots fixed'
HELD_SHA='8d57321843747c242668ea0610b0a3a014ce0d768308c724298be6ac05beeb43'
SOURCE_SHA='cda575fe264bb1c8074a77a5064f78d1aa8f4be9b64c2cc62a7a662270ad7957'
MUTABLE_MAPS=('src/timeline.json','research/final-edit-plan.json','research/final-clause-map.json')
CLIPS=('public/clips/s09.mp4','public/clips/s12.mp4')
INPUT_SHA={'src/timeline.json':'3c1c12e181077cb6bbd3060e8bb000477aff547f54fb7f65dc0f84933179ec7d','research/final-edit-plan.json':'b0d918ff566fa5ffb73ef149bf2ec8a1410cdc8c9018d0a7edbc425f607c0b9e','research/final-clause-map.json':'15dba430a7dc6cb1d6f10811a94171a419b3e7ae9e95d24744833a22a7cc42d2'}
CLIP_SHA={'public/clips/s09.mp4':'19b75c5c9af4a1780212d11db15f13b757190ea8140e0cbce15505a846629f87','public/clips/s12.mp4':'bc7b4aa8aa1747971402c2d1cf7c1a440cb695f39ab16179d723142b36440a45'}


def helpers(C):
    value=C._creative_repair_module()
    assert C.sha(Path(value.__file__))==BASE_SHA,'Frozen original evidence/lock helper changed'
    return value


def data(C,path):
    """Read immutable owned data, including existing verified shared inodes."""
    path=Path(path);before=path.lstat()
    assert path.is_absolute() and path==path.resolve() and path.is_relative_to(C.WORK),'Unsafe original data path'
    assert stat.S_ISREG(before.st_mode) and before.st_uid==os.getuid() and before.st_nlink>=1 and not before.st_mode&0o002 and 0<before.st_size<=128*1024**2,'Unsafe original data ownership/size'
    fields=('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns','st_uid','st_mode','st_nlink');sig=tuple(getattr(before,k)for k in fields)
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW),'rb')as f:
        assert tuple(getattr(os.fstat(f.fileno()),k)for k in fields)==sig,'Data changed before reading'
        raw=f.read();assert tuple(getattr(os.fstat(f.fileno()),k)for k in fields)==sig,'Data changed while reading'
    assert tuple(getattr(path.lstat(),k)for k in fields)==sig and hashlib.sha256(raw).hexdigest()==C.sha(path),'Data changed after reading'
    return raw


def no_publication(C,run,project):
    assert not any(run.get(k)for k in ('publishStartedAt','receipt','slot','ownerPublication','archive','facebookStory')),'Published or reserved reel is ineligible'
    assert not any(x.get('id')==RUN_ID or x.get('projectPath')==str(project)for x in C.publications()),'Publication reservation prevents correction'
    assert not(project/'publish').exists()and not(project/'publish').is_symlink(),'Publication directory requires reconciliation'
    assert not any('story'in p.name.lower()for p in paths(C)[0].iterdir()),'Story evidence prevents correction'


def require_held_producer(C):
    path=C.ROOT/'state/producer.lock';before=path.lstat();fd=os.open(path,os.O_RDWR|os.O_NOFOLLOW)
    try:
        current=os.fstat(fd)
        assert path==path.resolve() and stat.S_ISREG(current.st_mode) and current.st_uid==os.getuid() and current.st_nlink==1 and not current.st_mode&stat.S_IWOTH and (current.st_dev,current.st_ino)==(before.st_dev,before.st_ino),'Unsafe producer lock'
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        fcntl.flock(fd,fcntl.LOCK_UN);raise AssertionError('Canonical producer lock is not actually held')
    finally:os.close(fd)


def paths(C):return C.ROOT/'runs'/RUN_ID,C.WORK/PROJECT
def request_path(C):return C.ROOT/'state/freddie-wardrobe-scope-corrections'/(RUN_ID+'.json')



def allocation(C,run,folder):
    B=helpers(C)
    def header(name,seconds):
        raw=B._raw(C,folder/(name+'.log'),folder,32*1024**2)
        found=re.findall(rb'^\{"hardDeadlineUtc": .*?"maximumWorkerSeconds": [^}]+\}$',raw,re.M)
        assert len(found)==1,'Original worker timing header is not unique'
        h=json.loads(found[0]);assert h['maximumWorkerSeconds']==seconds,'Original worker grant changed'
        return B._time(h['hardDeadlineUtc'])-timedelta(seconds=seconds),B._time(h['hardDeadlineUtc'])
    initial,initial_deadline=header('producer',5700);review,_=header('reviewer',1200);repair,repair_deadline=header('repair',2100)
    started=B._time(run['productionWorkerStartedAt']);end=B._time(run['updatedAt']);phase=run['producerPhase']
    assert started<=initial<=started+timedelta(seconds=1),'Original producer start differs'
    initial_result=folder/'producer-result.json';repair_result=folder/'repair-result.json'
    initial_mtime=datetime.fromtimestamp(initial_result.stat().st_mtime_ns/1e9,timezone.utc);repair_mtime=datetime.fromtimestamp(repair_result.stat().st_mtime_ns/1e9,timezone.utc)
    assert C.read(initial_result).get('status')=='READY_FOR_REVIEW' and C.read(initial_result).get('projectPath')==str(C.WORK/PROJECT) and C.read(initial_result).get('provenance')=={'runId':RUN_ID},'Original normal initial handoff differs'
    assert started<initial_mtime<=review<=initial_deadline and phase['phase']=='repair_worker' and phase['workerGrantSeconds']==2100 and B._time(phase['phaseStartedAt'])<=repair<=B._time(phase['phaseStartedAt'])+timedelta(seconds=1),'Original producer/review/repair clocks differ'
    repair_start=B._time(phase['phaseStartedAt'])
    assert repair_start<repair_mtime<=end<=repair_deadline and end<=C.NOW() and end-repair_mtime<timedelta(seconds=30),'Original normal repair return is not established'
    initial_elapsed=math.ceil((review-started).total_seconds());repair_elapsed=math.ceil((end-repair_start).total_seconds())
    assert (initial_elapsed,repair_elapsed)==(4907,180) and SECONDS<=2100-repair_elapsed and initial_elapsed+repair_elapsed+SECONDS<=7800,'Conservative original runtime accounting changed'
    return {'policy':POLICY,'newScopedAllocation':True,'allocatedCorrectionSeconds':SECONDS,'authorizationBasis':'standing autonomous creation and explicit owner six-reel creation/publication instruction; new exact visual correction allocation, not old bankable allowance or interruption','originalInitialGrantSeconds':5700,'originalRepairGrantSeconds':2100,'initialStartedAt':started.isoformat(),'initialExitedBeforeReviewAt':review.isoformat(),'initialElapsedCeilSeconds':initial_elapsed,'repairStartedAt':repair_start.isoformat(),'repairNormallyReturnedAt':end.isoformat(),'repairElapsedCeilSeconds':repair_elapsed,'observedPriorWorkerElapsedCeilSeconds':initial_elapsed+repair_elapsed,'aggregateUpperBoundSeconds':initial_elapsed+repair_elapsed+SECONDS,'originalAggregateCeilingSeconds':7800,'oldGrantsDeadlinesAndConsumedReservationsUnmodified':True,'oldUnusedRuntimeWasNotPreviouslyBankable':True,'interruptionClaimed':False}


def approved_inputs(C,project):
    assert all(C.sha(project/name)==digest for name,digest in INPUT_SHA.items()),'Exact original visual inputs changed'
    timeline=json.loads(data(C,project/'src/timeline.json'));plan=json.loads(data(C,project/'research/final-edit-plan.json'));clauses=json.loads(data(C,project/'research/final-clause-map.json'))
    assert isinstance(timeline,list) and len(timeline)==20 and plan['shots']==timeline and plan['durationFrames']==720 and plan['fps']==30,'Exact held timeline/plan changed'
    rows={r['id']:r for r in timeline};assert len(rows)==20,'Timeline IDs are not unique'
    for sid,first,last,oldstart,newstart in (('s09',465,496,6.6,21.04),('s12',496,516,14.52,22.073333333333334)):
        row=rows[sid]
        assert row['startFrame']==first and row['endFrame']==last and row['sourceStart']==oldstart and row['sourceKey']=='magic' and row['sourceFile']=='public/source/magic-preview.m4v' and row['native']is False and row['clipStartFrame']==0 and (row['cropWidth'],row['cropHeight'],row['cropY'])==(270,480,0),'Only exact held visual rows may change'
        row.update(sourceStart=newstart,originalFullSourceStart=newstart,cropX=220,movingFootage=True,kind='video',reason='Exact same-video real Brian/Roger stage wardrobe; source21.04–22.74 contains the actual band in transformed costumes, not cartoon figures or a speaker.',claim='Actual band stage outfits in the exact A Kind of Magic video.')
    assert len(clauses)==4 and clauses[2]['text']=='First, the band changes into their stage outfits.','Exact wardrobe clause differs'
    for index,row in enumerate(clauses):
        row['shotIds']=[v for v in row['shotIds']if v not in ('s09','s12')]
        row['sourceClocks']=[v for v in row['sourceClocks']if v['shotId']not in ('s09','s12')]
        if index==2:
            row['shotIds']+=['s09','s12'];row['sourceClocks']+=[{'shotId':sid,'sourceKey':'magic','sourceRangeSeconds':[rows[sid]['sourceStart'],rows[sid]['sourceStart']+(rows[sid]['endFrame']-rows[sid]['startFrame'])/30]}for sid in ('s09','s12')]
            row['support']+=' Current correction directly illustrates the actual spoken15.50–16.706s clause with existing same-video Brian/Roger wardrobe views throughout both replacement rows. Exact source boundaries and face/caption clearance require a genuine new probe and current-export inspection; this map is not a QA PASS.'
    plan['shots']=timeline;plan['footageClassification']='All replacement pictures are real same-video band wardrobe; original source effects around the complete native transformation remain conservatively classified by actual frame inspection. No decorative or generated footage is added.'
    plan['criticalFrames']=sorted(set(plan['criticalFrames']+[484,485,486]))
    changed={str(project/name):(json.dumps(value,indent=2,ensure_ascii=False)+'\n').encode()for name,value in zip(MUTABLE_MAPS,(timeline,plan,clauses))}
    return changed,{k:hashlib.sha256(v).hexdigest()for k,v in changed.items()}


def snapshot(C,c):
    B=helpers(C);folder,project=paths(C);raw=B._raw(C,folder/'run.json',folder);run=json.loads(raw)
    assert run.get('id')==RUN_ID and run.get('projectPath')==str(project) and project==project.resolve() and run.get('status')=='BLOCKED' and run.get('producerPhaseActive')is False,'Exact inactive held Freddie run required'
    assert all(type(run.get(k))is int and run[k]==1 for k in ('productionAttempt','repairAttempts')) and not run.get('producerServiceExit') and run.get('failure')=='Repair did not finish the same reel','Original attempts/normal return changed'
    assert FIELD not in run and not any(p.exists()or p.is_symlink()for p in (folder/RESULT,folder/'freddie-wardrobe-scope-correction.log',project/'freddie-wardrobe-scope-correction-preserved')),'New correction already consumed or partially preserved'
    assert not any(r.get('status')in {'PRODUCING','REVIEWING'}or r.get('producerPhaseActive')is True for r in C.runs()),'Another producer is active'
    assert not any(run.get(k)for k in ('repairRequested','repairResumeRequested','produceResumeRequested','produceCapacityResumeRequested','ownerCompletionRequested','manualCompletionRequested','reviewHandoffRequested')),'Another recovery is pending'
    no_publication(C,run,project);review=C.read(folder/'reviewer-result.json');repair=C.read(folder/'repair-result.json');hold=C.read(project/'qa/repair-capacity-hold.json');delivery=C.read(project/'delivery.json')
    assert review.get('status')=='BLOCKED' and review.get('videoSha256')==run['videoSha256']==HELD_SHA==C.sha(project/'output/reel.mp4') and len(review.get('unresolvedIssues',[]))==1 and 'Exact visual coverage fails at 15.50–16.706 seconds' in review['unresolvedIssues'][0],'Only the genuine current wardrobe-coverage hold is eligible'
    assert repair.get('status')=='BLOCKED' and repair.get('projectPath')==str(project) and repair.get('videoPath')=='' and hold.get('newRenderStarted')is False and hold.get('heldExportSha256')==HELD_SHA and delivery.get('status')=='BLOCKED' and delivery.get('producerQAComplete')is False and delivery.get('published')is False,'Original incomplete repair evidence differs'
    auth=json.loads(B._raw(C,C.ROOT/'config/authorization.json',C.ROOT/'config'));assert all(auth.get(k)is True for k in ('authorized','autonomousCreation','autonomousReview'))and c==C.assert_enabled(),'Enabled standing authority absent'
    C.REVIEW_ACTIVATION.validate_run(C.ROOT,c,run,C.NOW());assert run['independentReviewActivation']['mode']=='independent','Actual fresh independent review is required'
    assert run.get('productionWorkerGrantSeconds')==5700 and all(C.sha(project/name)==digest for name,digest in CLIP_SHA.items()),'Original producer grant or held prepared clips changed'
    assert run['artistFocus']['artist']=='Freddie Mercury' and C.sha(project/'public/source/magic-preview.m4v')==SOURCE_SHA,'Original artist or exact source changed'
    changed,approved=approved_inputs(C,project);mutable={str(project/name)for name in MUTABLE_MAPS+CLIPS};fixed={};preserve={str(folder/'run.json'):{'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}};reviews={}
    for name in ('src','research','scripts','public'):
        for path in (project/name).rglob('*'):
            assert not path.is_symlink(),'Project input may not be symlinked'
            if path.is_file()and path.stat().st_size:
                value=data(C,path);digest=hashlib.sha256(value).hexdigest()
                if str(path)in mutable:preserve[str(path)]={'sha256':digest,'bytes':len(value)}
                else:fixed[str(path)]=digest
    for path in folder.iterdir():
        if path.is_file()and path.name!='run.json':
            value=B._raw(C,path,folder,32*1024**2);digest=hashlib.sha256(value).hexdigest()
            if path.name.startswith('reviewer'):reviews[str(path)]=digest;preserve[str(path)]={'sha256':digest,'bytes':len(value)}
            else:fixed[str(path)]=digest
    for parent in (project/'qa',project/'output'):
        for path in parent.rglob('*'):
            assert not path.is_symlink(),'Evidence may not be symlinked'
            if path.is_file()and path.stat().st_size and path.suffix not in {'.pid','.pyc'}:
                value=data(C,path);preserve[str(path)]={'sha256':hashlib.sha256(value).hexdigest(),'bytes':len(value)}
    for name in ('delivery.json','package.json','package-lock.json','tsconfig.json','remotion.config.ts'):
        path=project/name
        if path.is_file():
            value=data(C,path)
            if name=='delivery.json':preserve[str(path)]={'sha256':hashlib.sha256(value).hexdigest(),'bytes':len(value)}
            else:fixed[str(path)]=hashlib.sha256(value).hexdigest()
    focus=run['artistFocus'];normal=run['normalRoutePolicy'];bound=[C.ROOT/'config/authorization.json',C.ROOT/'config/settings.json',C.ROOT/'storage/library-config.json',C.ROOT/'scripts/control.py',Path(__file__),Path(B.__file__),Path(focus['focusPath']),Path(focus['briefPath']),Path(normal['path']),Path(run['independentReviewActivation']['path'])]
    bindings={str(p):hashlib.sha256(B._raw(C,p,C.ROOT,1024**2)).hexdigest()for p in bound}
    for path,expected in ((focus['focusPath'],focus['focusSha256']),(focus['briefPath'],focus['briefSha256']),(normal['path'],normal['sha256'])):assert bindings[path]==expected,'Original scope/policy changed'
    baseline=C._production_project_allocated_bytes(project);cap=c.get('maxDiskMBPerProject',350)*1024**2;library=C.read(C.ROOT/'storage/library-config.json')
    assert cap==367001600 and library.get('authorized')is True and library.get('enabled')is True and library.get('workspace')==str(C.WORK) and library.get('disk_reserve_bytes')==RESERVE_BYTES,'Global cap/reserve differs'
    ceiling=min(cap,baseline+ADDITIONAL_BYTES);assert ceiling-baseline==ADDITIONAL_BYTES,'Scoped64MiB project headroom is unavailable'
    assert C._blocked_project_process_snapshot(project,run).get('stoppedProducerAndProjectProcesses')is True,'Project helpers remain active'
    return {'runSha256':hashlib.sha256(raw).hexdigest(),'allocation':allocation(C,run,folder),'fixedSha256':fixed,'priorCoordinatorReviewSha256':reviews,'preserve':preserve,'approvedVisualInputSha256':approved,'bindingsSha256':bindings,'storage':{'baselineAllocatedProjectBytes':baseline,'maximumAdditionalBytes':ADDITIONAL_BYTES,'phaseProjectCeilingBytes':ceiling,'globalProjectCeilingBytes':cap,'hardReserveBytes':RESERVE_BYTES,'baselineNeverRebased':True}}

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
    folder,project=paths(C);audit_path=project/'freddie-wardrobe-scope-correction-preserved/audit.json'
    assert r['requestSha256']==digest and r['requestPath']==str(request_path(C)) and r['storage']==req['snapshot']['storage'] and r['allocatedCorrectionSeconds']==SECONDS and r['newScopedAllocation']is True,'Active scoped storage binding changed'
    assert r['auditPath']==str(audit_path) and C.sha(audit_path)==r['auditSha256'],'Active correction journal differs'
    audit=C.read(audit_path)
    assert audit['status']=='PRESERVED' and audit['requestSha256']==digest and audit['originalSnapshot']==req['snapshot'],'Active reservation lacks its preserved original snapshot'
    original=audit['entries'][str(folder/'run.json')]
    assert C.sha(Path(original['preservedPath']))==req['snapshot']['runSha256']==original['sha256'],'Preserved original run differs'
    old=C.read(Path(original['preservedPath']))
    for key in ('productionAttempt','repairAttempts','productionWorkerGrantSeconds','productionWorkerStartedAt','productionRequest','artistFocus','normalRoutePolicy','independentReviewActivation'):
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
    B=helpers(C);_,project=paths(C);folder=project/'freddie-wardrobe-scope-correction-preserved';folder.mkdir(mode=0o700)
    entries=json.loads(json.dumps(req['snapshot']['preserve']))
    for i,(name,row)in enumerate(entries.items()):row.update(preservedPath=str(folder/('artifact-'+str(i))),operation='rename'if Path(name).is_relative_to(project)and Path(name).suffix.lower()in B.MEDIA else'copy',state='PLANNED')
    record={'kind':POLICY,'requestSha256':digest,'originalSnapshot':req['snapshot'],'entries':entries,'status':'PRESERVING','coordinatorReviewPaths':'Privately copied unchanged before work; only canonical reviewer replaces live reviewer paths after producer return.'}
    path=folder/'audit.json';B._durable(path,(json.dumps(record,indent=2)+'\n').encode())
    for name,row in entries.items():
        raw=data(C,name);assert hashlib.sha256(raw).hexdigest()==row['sha256'],'Correction preservation source changed'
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
            # the exact authorized three-file visual/map delta after one-use reserve.
            changed,approved=approved_inputs(C,project);assert approved==req['snapshot']['approvedVisualInputSha256'],'Approved visual/map change differs'
            for name,raw in changed.items():
                path=Path(name)
                if path.suffix=='.json':C.write(path,json.loads(raw))
                else:
                    tmp=path.with_name(path.name+'.wardrobe-correction-tmp');B._durable(tmp,raw);tmp.replace(path)
                assert C.sha(path)==approved[name],'Visual input bytes differ from approved delta'
                sync_path(path)
            C._require_production_disk(c,project)
        prompt=(C.ROOT/'production/worker-prompt.md').read_text()+"\n\n"+WORKER_SCOPE+"\n"+json.dumps({'runId':RUN_ID,'projectPath':str(project),'normalRoutePolicy':run['normalRoutePolicy'],'protectedRequestPath':str(request_path(C)),'protectedRequestSha256':digest,'correctionAuditPath':str(audit_path),'correctionAuditSha256':audit_sha,'storage':reservation['storage'],'allocatedCorrectionSeconds':SECONDS,'outputResult':str(folder/RESULT)},indent=2)
        result=C.worker(prompt,folder/RESULT,folder/'freddie-wardrobe-scope-correction.log',c['model'],c['reasoningEffort'],SECONDS/60,C.ROOT/'production/worker-output.schema.json')
        fresh=C.read(folder/'run.json');mutable={'producerPhase','producerPhaseActive','productionWorkerStartedAt','updatedAt'}
        assert {k:v for k,v in fresh.items()if k not in mutable}=={k:v for k,v in run.items()if k not in mutable},'Correction worker changed coordinator/consumed history/counters'
        C._adopt_producer_phase(run);reservation.update(workerReturnedAt=C.NOW().isoformat(),allocatedCorrectionSecondsRemaining=0)
        assert all(C.sha(Path(p))==h for p,h in req['snapshot']['fixedSha256'].items()),'Correction changed frozen local source/history'
        assert all(C.sha(Path(p))==h for p,h in req['snapshot']['approvedVisualInputSha256'].items()),'Correction changed more than approved wardrobe inputs'
        assert all(C.sha(Path(p))==h for p,h in req['snapshot']['priorCoordinatorReviewSha256'].items()),'Producer rewrote prior independent review'
        assert c==C.assert_enabled() and all(C.sha(Path(p))==h for p,h in req['snapshot']['bindingsSha256'].items()),'Correction authority/code changed'
        audit=C.read(audit_path);assert C.sha(audit_path)==audit_sha and all(C.sha(Path(row['preservedPath']))==row['sha256']for row in audit['entries'].values()),'Preserved held export/review/QA changed'
        C._require_production_disk(c,project);no_publication(C,run,project)
        assert result.get('status')=='READY_FOR_REVIEW' and result.get('projectPath')==str(project),'Wardrobe correction did not complete the same reel'
        d=C.read(project/'delivery.json');assert d.get('producerQAComplete')is True and d.get('published')is False and d.get('status')=='READY_FOR_REVIEW' and d.get('projectPath')==str(project) and d['sha256']==result['videoSha256']==C.sha(project/'output/reel.mp4'),'Fresh corrected current handoff differs'
        C._check_requested_artist(run,project);run.update(status='REVIEWING',title=d['title'],videoSha256=d['sha256']);C.put(run);C.review_project(run,c)
        C._require_production_disk(c,project)
        assert C.sha(audit_path)==audit_sha and all(C.sha(Path(row['preservedPath']))==row['sha256']for row in audit['entries'].values()),'Canonical review changed retained old history'
        reservation.update(finishedAt=C.NOW().isoformat(),outcome='READY');run.update(status='READY',readyAt=C.NOW().isoformat());run.pop('failure',None);C.put(run);C._finish_production_request(run);return run
    except Exception as error:
        if FIELD not in locals().get('run',{}):return {'status':'FREDDIE_WARDROBE_CORRECTION_HELD','runId':RUN_ID,'reason':C.failure_text(error),'workerStarted':False}
        C._adopt_producer_phase(run);reservation.update(finishedAt=C.NOW().isoformat(),allocatedCorrectionSecondsRemaining=0,outcome='BLOCKED');run.update(status='BLOCKED',failure=C.failure_text(error));C.put(run)
        C.notify('freddie-wardrobe-correction-'+RUN_ID,'attention','Exact wardrobe correction held: '+run['failure'],reports=[str(folder/'run.json')]);return run


def active(C,run,phase,now,c):
    try:
        B=helpers(C);r=run[FIELD]
        if r.get('finishedAt') or run.get('producerPhaseActive')is not True or run.get('producerPhase')!=phase or phase.get('runId')!=RUN_ID:return False
        if phase['phase']==PHASE:return run['status']=='PRODUCING' and phase['workerGrantSeconds']==r['allocatedCorrectionSeconds']==SECONDS and r['aggregateUpperBoundSeconds']==7007 and B._time(r['reservedAt'])<=B._time(phase['phaseStartedAt'])<=now<B._time(phase['phaseStartedAt'])+timedelta(seconds=SECONDS)
        return phase['phase']=='independent_review' and run['status']=='REVIEWING' and r.get('workerReturnedAt') and 0<phase['workerGrantSeconds']<=c['maxReviewMinutes']*60 and B._time(r['workerReturnedAt'])<=B._time(phase['phaseStartedAt'])<=now<B._time(phase['phaseStartedAt'])+timedelta(seconds=phase['workerGrantSeconds'])
    except (KeyError,ValueError,TypeError):return False


WORKER_SCOPE="""EXACT NEW WARDROBE VISUAL CORRECTION. New explicit owner-authorized creation scope, NOT interruption recovery, replay, previous wallet, attempt reset or waiver. ONLY1920sec: conservative original producer4907+repair180+new1920=7007<=unchanged7800s ceiling. All old normal BLOCKED results/grants/deadlines remain consumed and immutable. Coordinator applied ONLY exact3JSON input deltas: timeline s09/s12 frames465..515 map to same existing magic-preview21.04..22.74s, crop220/0/270/480, real stage wardrobe, with corrected clause membership and inspection targets. All audio, voice, captions, fonts, animation, other shots/boundaries, source assets, primary/sealed maps, scripts and old evidence remain immutable. The old export shows cartoon figures/speaker under actual words their stage outfits15.50..16.706s. First regenerate ONLY the missing s09/s12 clips using frozen scripts/prepare.py selected IDs; old clips and old export/QA are preserved in the private journal. Inspect genuine full-size portrait source/clip probes over ALL465..515, actual internal source hard cut near21.72s and both outside edges464/465 and515/516. Prove Brian/Roger wardrobe is continuously visible through the complete spoken clause, faces clear, actual captions/ink/stroke/shadow<=Y1620. If the approved fixed crop/clocks cannot do this, truthful BLOCKED, no improvised scope. Record a transparent new research/wardrobe-correction-ledger.json identifying original sealed map/provenance and actual new supporting maps/probes without rewriting old locks or generating narration. All new QA-only helpers use new names; frozen scripts stay intact. Before and after EVERY heavy phase and extraction group measure actual allocated project bytes and root free against sealed baseline+64MiB ceiling and unchanged2,097,152,000B reserve. No rebase, global350MiB expansion, duplicate restoration or unsafe GOP splice. Sequential concurrency1 renderer/FFmpeg/browser/ASR, close owned browsers before ASR. Full720frame24s corrected export, fresh real decode/timestamp/CFR/AAC packet identity/native sync+ASR/caption/font/style/source/map/cover/visual/browser/metadata QA. Keep original soundtrack EXACTLY byte-identical, no recomposition. Inspect actual current whole contact, full-size endpoints/boundaries, and the exact changed clause/entire native effects. Count actual internal cuts as genuine views and retain natural-payoff pacing. Previously inspected old-source/test material is history, not approval of new export. Coordinator alone performs new independent review and release/publication. Return READY_FOR_REVIEW only with complete truthful fresh producer QA; otherwise BLOCKED before allowance expires."""
