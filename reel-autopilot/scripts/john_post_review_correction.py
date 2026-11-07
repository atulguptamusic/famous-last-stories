"""One exact, audited John crop correction within the normally returned repair.

This module has no standalone action, scheduler or publisher. The canonical
controller supplies all filesystem, authority, worker and release-gate operations.
"""
from __future__ import annotations
import contextlib
import hashlib
import json
import math
import os
import re
import shutil
import stat
from datetime import datetime, timedelta
from pathlib import Path

RUN='20261008T044123Z'
FAILED_SHA='a0db29a2012710078b1b11ac29424ecaa6fc3df44616d2ecdb8289bd20786310'
REVIEW_RESULT_SHA='c388a11e5d11e5389079bf191d02da00c8122b68ee51e86d52e7c6273d7d2d75'
PRODUCER_REVIEW_SHA='0d3b5382244f07aa00b4ce2e47bb8cee80cfc55c3d889d41da693eeec3891cae'
REVIEW_SHA=PRODUCER_REVIEW_SHA # originalBlockedReviewSha256 identifies P/qa bytes
RANGE=[379,437]
PREFIX='john-post-review-correction'
JSON_INPUTS=('research/final-edit-plan.json','src/timeline.json')
MUTABLE=set(JSON_INPUTS)|{'public/clips/s08.mp4'}
CROP_KEYS={'cropX','cropY','cropWidth','cropHeight','cropXExpression','reason'}

def coordinator_bytes(C):
    return {str(p):C.sha(p)for p in (Path(C.__file__).resolve(),Path(__file__).resolve(),C.ROOT/'production/validate.py')}

def project_evidence(C,project):
    project=Path(project)
    assert project==C.WORK/C.PARTIAL_REPAIR_PROJECTS[RUN] and project==project.resolve() and project.is_dir(),'Exact John correction project differs'
    out={};seen=set()
    for p in sorted(project.rglob('*')):
        if p.relative_to(project).parts[0]=='node_modules':continue
        assert not p.is_symlink(),'John correction artifact symlink'
        if not p.is_file():continue
        st=p.lstat();identity=(st.st_dev,st.st_ino)
        assert stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and not st.st_mode&0o022 and st.st_nlink==1 and identity not in seen,'John correction artifact ownership or alias differs'
        seen.add(identity);out[str(p)]=C.sha(p)
    return out

def reference(C,ref,folder,label,maximum=8*1024*1024):
    assert isinstance(ref,dict) and set(ref)=={'path','sha256'},label+' identity required'
    p=Path(ref['path']);raw=C._owned_request_bytes(p,folder,maximum,label)
    assert p.stat().st_nlink==1 and hashlib.sha256(raw).hexdigest()==ref['sha256'],label+' changed or aliased'
    return raw

def planned_semantics(old_plan,plan,timeline):
    assert timeline==plan['shots'] and {k:v for k,v in plan.items()if k!='shots'}=={k:v for k,v in old_plan.items()if k!='shots'},'John correction changed story/audio/native clocks'
    assert len(plan['shots'])==len(old_plan['shots'])==12,'John correction changed shot count'
    changed=False
    for old,new in zip(old_plan['shots'],plan['shots']):
        if old['id']!='s08':assert new==old,'John correction changed another shot';continue
        assert (old['startFrame'],old['endFrame'],old['sourceStart'],old['src'])==(379,437,64,'clips/s08.mp4'),'Original John s08 clocks differ'
        assert {k:v for k,v in new.items()if k not in CROP_KEYS}=={k:v for k,v in old.items()if k not in CROP_KEYS},'John correction changed s08 claim/source/clock/style'
        assert set(new)-set(old)<=CROP_KEYS and isinstance(new.get('reason'),str) and new['reason'],'John correction crop metadata differs'
        assert all(type(new.get(k))in (int,float) and math.isfinite(new[k]) and new[k]>=0 for k in ('cropX','cropY')),'John correction crop origin malformed'
        assert all(type(new.get(k))in (int,float) and math.isfinite(new[k]) and new[k]>0 for k in ('cropWidth','cropHeight')),'John correction crop size malformed'
        if 'cropXExpression'in new:assert isinstance(new['cropXExpression'],str) and new['cropXExpression'] and new['cropXExpression']!='300+130*t','Failed John crop retained'
        changed=any(new.get(k)!=old.get(k) for k in CROP_KEYS-{'reason'})
    assert changed,'John correction must fix the actual crop'

def renderer(C,request,project,folder):
    manifest=json.loads(reference(C,request['correctionRendererEvidence'],folder,'John prepared renderer',256*1024))
    required={'kind','status','runId','projectPath','technicalOnly','productionQa','releaseApproval','allowedFrameRange','frames','width','height','fps','unchangedAudioSha256','originalBlockedReviewSha256','qaReserveSeconds','maximumRenderSeconds','helperSha256','command','plannedFileSha256','plannedFiles','approvedCropPlanEvidence'}
    assert required<=set(manifest) and set(manifest)<=required|{'preparationPlanEvidence'},'John prepared renderer schema differs'
    assert manifest['kind']=='john_post_review_correction_renderer' and manifest['status']=='PREPARED' and manifest['runId']==RUN and manifest['projectPath']==str(project),'John prepared renderer scope differs'
    assert manifest['technicalOnly']is True and manifest['productionQa']is False and manifest['releaseApproval']is False,'Preparation cannot claim QA or approval'
    assert manifest['allowedFrameRange']==RANGE and (manifest['frames'],manifest['width'],manifest['height'],manifest['fps'])==(731,1080,1920,30),'John renderer clocks/dimensions differ'
    assert manifest['unchangedAudioSha256']==C.sha(project/'public/audio/final-mix.m4a') and manifest['originalBlockedReviewSha256']==REVIEW_SHA,'John renderer audio/review binding differs'
    assert type(manifest['qaReserveSeconds'])is int and manifest['qaReserveSeconds']==900 and type(manifest['maximumRenderSeconds'])is int and manifest['maximumRenderSeconds']==request['remainingRepairWorkerSeconds']-900>0,'John renderer consumes required QA reserve'
    helpers=manifest['helperSha256'];command=manifest['command']
    assert isinstance(helpers,dict) and helpers and isinstance(command,list) and command and all(isinstance(x,str) and x for x in command),'John renderer command/helpers missing'
    for name,digest in helpers.items():reference(C,{'path':name,'sha256':digest},folder,'John renderer helper')
    assert any(name in command for name in helpers),'John command must execute a bound helper'
    targets={str(project/name)for name in JSON_INPUTS}
    assert set(manifest['plannedFiles'])==set(manifest['plannedFileSha256'])==targets,'John planned visual inputs differ'
    planned={}
    for target,ref in manifest['plannedFiles'].items():
        assert ref['sha256']==manifest['plannedFileSha256'][target],'John planned hash differs'
        planned[target]=json.loads(reference(C,ref,folder,'John planned visual JSON',1024*1024))
    plan=planned[str(project/JSON_INPUTS[0])];timeline=planned[str(project/JSON_INPUTS[1])]
    planned_semantics(C.read(project/JSON_INPUTS[0]),plan,timeline)
    approved=json.loads(reference(C,manifest['approvedCropPlanEvidence'],folder,'John approved crop plan',1024*1024))
    old=next(s for s in C.read(project/JSON_INPUTS[0])['shots']if s['id']=='s08');new=next(s for s in timeline if s['id']=='s08')
    assert approved.get('shotId')=='s08' and approved.get('allowedFrameRange')==RANGE and approved.get('sourceStart')==64 and approved.get('sourceSha256')==old['sourceSha256'] and approved.get('plannedShot')==new and approved.get('productionQa')is False and approved.get('releaseApproval')is False,'John crop approval changed source or grants QA'
    if 'preparationPlanEvidence'in manifest:reference(C,manifest['preparationPlanEvidence'],folder,'John preparation plan',1024*1024)
    return manifest

def no_publication(C,run,project,folder):
    forbidden=('slot','publishStartedAt','receipt','repairResumeRequested','repairResumeReservations','produceResumeRequested','produceResumeReservation','reviewHandoffRequested','reviewHandoffReservation','ownerCompletionRequest','ownerCompletionReservation','producerServiceExit','postReviewCorrectionReviewRequest','postReviewCorrectionReviewReservation')
    assert not any(run.get(k)for k in forbidden),'John correction conflicts with publication or another recovery'
    assert not any(r.get('id')==RUN or r.get('projectPath')==str(project)for r in C.publications()),'John correction has a publication reservation'
    assert not any((project/'publish').glob('*')) and not any((folder/'facebook-stories').glob('*')) and not (C.ROOT/'storage/archives'/project.name).exists() and not any(folder.glob('*archive*')),'John correction has upload/Story/archive evidence'

def request_context(C,run,request,folder):
    keys={'schemaVersion','kind','authorized','runId','projectPath','exactUserInstruction','requestedAt','expiresAt','runSha256','partialRepairAuditSha256','repairResultSha256','repairLogSha256','reviewerResultSha256','reviewerLogSha256','producerReviewSha256','originalBlockedReviewSha256','evidenceSha256','unchangedImmutableInputsSha256','validatorSha256','authorizationSha256','settingsSha256','artistFocusSha256','originalGrantSeconds','elapsedRepairWorkerSeconds','remainingRepairWorkerSeconds','allowedFrameRange','maximumCorrections','requestSameAttemptCorrection','allowPublication','qualityExceptionUsed','requiresFreshProducerQA','requiresIndependentReview','correctionRendererEvidence'}
    assert set(request)==keys and type(request['schemaVersion'])is int and request['schemaVersion']==1 and request['kind']=='owner_john_post_review_correction' and request['authorized']is True,'Unsupported John correction request'
    project=C.WORK/C.PARTIAL_REPAIR_PROJECTS[RUN]
    assert run['id']==request['runId']==RUN and run['projectPath']==request['projectPath']==str(project),'John correction run/project differs'
    assert request['exactUserInstruction']==C.PARTIAL_REPAIR_INSTRUCTION and type(request['maximumCorrections'])is int and request['maximumCorrections']==1 and request['requestSameAttemptCorrection']is True and request['allowPublication']is False and request['qualityExceptionUsed']is False and request['requiresFreshProducerQA']is True and request['requiresIndependentReview']is True,'John correction cannot add attempts/time/release authority'
    requested=datetime.fromisoformat(request['requestedAt']);expires=datetime.fromisoformat(request['expiresAt'])
    assert requested.tzinfo and expires.tzinfo and requested<=C.NOW()<expires<=requested+timedelta(hours=12),'John correction request expired'
    assert request['authorizationSha256']==C.sha(C.ROOT/'config/authorization.json') and request['settingsSha256']==C.sha(C.ROOT/'config/settings.json') and request['validatorSha256']==C.sha(C.ROOT/'production/validate.py'),'John authority/settings/validator changed'
    assert run['status']=='BLOCKED' and all(type(run.get(k))is int and run[k]==1 for k in ('productionAttempt','repairAttempts')) and run.get('repairRequested')is False and run['videoSha256']==FAILED_SHA,'John correction requires completed first repair'
    no_publication(C,run,project,folder)
    assert not any(r.get('status')in {'PRODUCING','REVIEWING'} or r.get('producerPhaseActive')is True for r in C.runs()),'Existing producer remains active'
    focus,_=C._owner_artist_focus();assert focus==run['artistFocus'] and request['artistFocusSha256']==focus['focusSha256'],'John correction focus differs'
    C._partial_resume_proof(run,project,folder,require_installed=True)
    original=C.read(folder/'partial-repair-request-audit.json')
    assert len(original['immutableInputsSha256'])==89 and request['unchangedImmutableInputsSha256']==original['immutableInputsSha256'],'John original 89 immutable bindings differ'
    history=C._post_review_history(folder)
    for key,name in (('partialRepairAuditSha256','partial-repair-request-audit.json'),('repairResultSha256','repair-result.json'),('repairLogSha256','repair.log'),('reviewerResultSha256','reviewer-result.json'),('reviewerLogSha256','reviewer.log')):assert request[key]==history[str(folder/name)],'John original worker/review history changed'
    assert request['reviewerResultSha256']==REVIEW_RESULT_SHA and request['originalBlockedReviewSha256']==request['producerReviewSha256']==REVIEW_SHA and C.sha(project/'qa/production-review.json')==REVIEW_SHA,'John exact BLOCKED review changed'
    review=C.read(folder/'reviewer-result.json');repair=C.read(folder/'repair-result.json')
    assert C.read(project/'qa/production-review.json')==review and review['status']=='BLOCKED' and review['videoSha256']==FAILED_SHA and review['reviewer']=={'role':'independent_codex_reviewer','runId':RUN+'-independent-review'} and len(review['unresolvedIssues'])==2,'John actual two-issue independent hold differs'
    reviewed=datetime.fromisoformat(review['reviewedAt'].replace('Z','+00:00'));started=datetime.fromisoformat(run['producerPhase']['phaseStartedAt'])
    assert reviewed.tzinfo and started<=reviewed<=C.NOW(),'John original independent review timestamp differs'
    assert repair['status']=='READY_FOR_REVIEW' and repair['projectPath']==str(project) and repair['videoPath']==str(project/'output/reel.mp4') and repair['videoSha256']==C.sha(project/'output/reel.mp4')==FAILED_SHA and repair['blockedReasons']==[] and math.isclose(repair['durationSeconds'],731/30),'John original normal handoff differs'
    budget=C._post_review_unused_budget(run,folder)
    for key in ('originalGrantSeconds','elapsedRepairWorkerSeconds','remainingRepairWorkerSeconds'):assert type(request[key])in (int,float) and math.isfinite(request[key]) and math.isclose(request[key],budget[key],rel_tol=0,abs_tol=.000001),'John unused original '+key+' differs'
    assert type(request['remainingRepairWorkerSeconds'])is int and request['remainingRepairWorkerSeconds']==1156 and math.isclose(budget['elapsedRepairWorkerSeconds'],943.096019,rel_tol=0,abs_tol=.000001) and request['allowedFrameRange']==RANGE,'John correction range/original remainder differs'
    evidence=project_evidence(C,project);assert evidence==request['evidenceSha256'],'John current project evidence changed'
    prepared=renderer(C,request,project,folder);C._blocked_project_process_snapshot(project,run)
    return project,budget,evidence,history,prepared

def json_bytes(value):
    return (json.dumps(value,indent=2,ensure_ascii=False)+'\n').encode()

def exclusive_json(path,value):
    encoded=json_bytes(value)
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb')as f:f.write(encoded);f.flush();os.fsync(f.fileno())
    return hashlib.sha256(encoded).hexdigest()

def request_correction(C,rid,path):
    cfg=C.assert_enabled();assert rid==RUN,'Unsupported John correction run'
    expected=C.ROOT/'state/john-post-review-correction-requests'/f'{rid}.json';assert path and Path(path)==expected,'Registered John correction request required'
    with contextlib.ExitStack()as guards:
        for name in ('producer','publisher','archive','maintenance'):assert guards.enter_context(C.lock(name)),'Existing '+name+' owns John binding'
        raw=C._owned_request_bytes(expected,expected.parent,1024*1024,'John private correction request');st=expected.stat();assert stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1,'John request must be private and singly linked'
        request=json.loads(raw);folder=C.ROOT/'runs'/rid;run_path=folder/'run.json';run_raw=C._owned_request_bytes(run_path,folder,256*1024,'John original run');run=json.loads(run_raw)
        assert hashlib.sha256(run_raw).hexdigest()==request['runSha256'],'John blocked run changed'
        audit_path=folder/(PREFIX+'-request-audit.json')
        assert not any(run.get(k)for k in ('postReviewCorrectionRequest','postReviewCorrectionRequested','postReviewCorrectionReservation')) and not audit_path.exists() and not any(folder.glob(PREFIX+'*')) and not any(folder.glob('reviewer-'+PREFIX+'*')),'John correction already bound or consumed'
        project,budget,evidence,history,prepared=request_context(C,run,request,folder);disk=C._require_production_disk(cfg,project)
        audit={'schemaVersion':1,'kind':'john_post_review_correction_request_audit','runId':rid,'projectPath':str(project),'at':C.NOW().isoformat(),'requestSha256':hashlib.sha256(raw).hexdigest(),'originalRun':run,'originalRunSha256':request['runSha256'],'originalJson':{name:C.read(project/name)for name in JSON_INPUTS},'evidenceSha256':evidence,'immutableInputsSha256':request['unchangedImmutableInputsSha256'],'historicalRecordsSha256':history,'coordinatorSha256':coordinator_bytes(C),'budget':budget,'renderer':prepared,'disk':disk,'normalReturn':True,'interruptionClaimed':False,'newProductionAttempts':0,'newRepairAttempts':0,'publicationAuthorized':False,'qualityExceptionUsed':False}
        assert run_path.read_bytes()==run_raw and expected.read_bytes()==raw and project_evidence(C,project)==evidence and C._post_review_history(folder)==history,'John correction inputs changed before audit'
        marker={'requestPath':str(expected),'requestSha256':audit['requestSha256'],'auditPath':str(audit_path),'auditSha256':hashlib.sha256(json_bytes(audit)).hexdigest()}
        projected,_=reservation_run(C,run,marker,budget)
        preservation_preflight(C,project,folder,audit,cfg,projected_run=projected,pending_audit_bytes=len(json_bytes(audit)))
        digest=exclusive_json(audit_path,audit)
        assert digest==marker['auditSha256'],'John preflight audit serialization changed'
        run.update(postReviewCorrectionRequest=marker,postReviewCorrectionRequested=True);C.put(run)
        return {'status':'JOHN_POST_REVIEW_CORRECTION_QUEUED','runId':rid,'remainingRepairWorkerSeconds':budget['remainingRepairWorkerSeconds'],'workerStarted':False,'newProductionAttempts':0,'newRepairAttempts':0,'publicationAuthorized':False}

def preservation_inputs(C,project,folder,audit):
    # Unchanged original source/design bytes remain frozen in place. Independently
    # preserve every permitted mutable input and all old QA/delivery/scripts.
    selected={p:h for p,h in audit['evidenceSha256'].items()if Path(p).relative_to(project).parts[0]in {'qa','output','scripts'} or Path(p).relative_to(project).as_posix()in MUTABLE|{'delivery.json'}}
    selected.update(audit['historicalRecordsSha256'])
    selected[str(folder/'run.json')]=C.sha(folder/'run.json');selected.update(audit['coordinatorSha256'])
    return selected

def storage_budget(C,project,folder,cfg,preservation_bytes=0,reserve_future=False):
    def size(root):
        total=0
        for p in root.rglob('*'):
            if 'node_modules'in p.relative_to(root).parts:continue
            assert not p.is_symlink(),'John aggregate storage contains a symlink'
            if p.is_file():total+=p.stat().st_size
        return total
    maximum=cfg['maxDiskMBPerProject'];assert type(maximum)is int and maximum==350,'John aggregate project budget differs'
    project_bytes=size(project);run_bytes=size(folder)
    future=80*1024**2 if reserve_future else 0 #40 MiB candidate +40 MiB fresh QA
    total=project_bytes+run_bytes+preservation_bytes+future
    assert total<=maximum*1024**2,'John aggregate project/preservation/benchmark/fresh-QA budget exceeded'
    return {'projectBytes':project_bytes,'runBytes':run_bytes,'preservationBytes':preservation_bytes,'futureCandidateAndQaReserveBytes':future,'aggregateBytes':total,'maximumBytes':maximum*1024**2}

def reservation_run(C,run,marker,budget):
    reservation={'reservedAt':C.NOW().isoformat(),'requestSha256':marker['requestSha256'],'auditSha256':marker['auditSha256'],'originalGrantSeconds':2100,'elapsedRepairWorkerSeconds':budget['elapsedRepairWorkerSeconds'],'workerSeconds':budget['remainingRepairWorkerSeconds'],'productionAttempt':1,'repairAttempts':1,'normalReturn':True,'interruptionClaimed':False,'qualityExceptionUsed':False,'publicationAuthorized':False}
    projected=dict(run)
    projected.update(status='REVIEWING',postReviewCorrectionRequest=marker,postReviewCorrectionRequested=False,postReviewCorrectionReservation=reservation,remainingPostReviewCorrectionSeconds=reservation['workerSeconds'],updatedAt=C.NOW().isoformat())
    projected.pop('postReviewCorrectionHoldReason',None)
    return projected,reservation

def preservation_destination(source,project,folder,audit,target):
    if source.is_relative_to(project):rel=Path('project')/source.relative_to(project)
    elif source.is_relative_to(folder):rel=Path('history')/source.relative_to(folder)
    elif str(source)in audit['coordinatorSha256']:rel=Path('coordinator')/source.name
    else:rel=Path('external')/source.relative_to(project.parent)
    return target/rel

def preservation_preflight(C,project,folder,audit,cfg,projected_run=None,pending_audit_bytes=0):
    """Fail before binding/reservation when the exact selective copy cannot fit."""
    assert type(pending_audit_bytes)is int and pending_audit_bytes>=0,'John pending audit byte count differs'
    selected=preservation_inputs(C,project,folder,audit)
    run_path=folder/'run.json';current_run_bytes=run_path.stat().st_size
    future_run_bytes=len(json_bytes(projected_run)) if projected_run is not None else current_run_bytes
    original_run_bytes=len(json_bytes(audit['originalRun']))
    target=folder/(PREFIX+'-preserved')
    sizes={p:(future_run_bytes if p==str(run_path)else Path(p).stat().st_size)for p in selected}
    copy_bytes=sum(sizes.values())+original_run_bytes
    # Project the immediate post-copy hash-map write without claiming that any
    # future bytes have already been preserved. Digest values only size the JSON.
    planned_map={str(preservation_destination(Path(p),project,folder,audit,target)):h for p,h in selected.items()}
    planned_map[str(target/'history/run-before.json')]=audit['originalRunSha256']
    assert len(planned_map)==len(selected)+1,'John preservation destination collision'
    post_run=dict(projected_run if projected_run is not None else C.read(run_path))
    if isinstance(post_run.get('postReviewCorrectionReservation'),dict):
        post_run['postReviewCorrectionReservation']=dict(post_run['postReviewCorrectionReservation'],preservedFailureSha256=planned_map)
        atomic_run_bytes=max(future_run_bytes,len(json_bytes(post_run)))
    else:atomic_run_bytes=future_run_bytes if projected_run is not None else 0
    final_run_bytes=max(future_run_bytes,len(json_bytes(post_run)))
    run_growth=max(0,final_run_bytes-current_run_bytes)
    bookkeeping=4096 # bounded timestamp/serialization growth after projection
    storage=storage_budget(C,project,folder,cfg,preservation_bytes=copy_bytes+pending_audit_bytes+run_growth+bookkeeping,reserve_future=True)
    disk=C._require_production_disk(cfg,project)
    fs=os.statvfs(folder);block=fs.f_frsize or fs.f_bsize
    assert type(block)is int and 0<block<=1024**2,'John filesystem allocation unit differs'
    rounded=lambda count:((count+block-1)//block)*block
    allocated_copy=sum(rounded(n)for n in sizes.values())+rounded(original_run_bytes)
    directories=set()
    for destination in planned_map:
        parent=Path(destination).parent
        while parent.is_relative_to(target):
            directories.add(parent)
            if parent==target:break
            parent=parent.parent
    # Reserve one allocation unit per new file/directory plus binding metadata;
    # keep physical allocation separate from the unchanged logical aggregate cap.
    metadata=block*(len(planned_map)+len(directories)+4)
    before_copy_growth=max(0,rounded(future_run_bytes)-rounded(current_run_bytes))
    required=disk['minimumFreeBytes']+allocated_copy+rounded(pending_audit_bytes)+before_copy_growth+rounded(atomic_run_bytes)+metadata+bookkeeping
    free=C.shutil.disk_usage(C.WORK).free
    assert free>=required,'Disk cannot preserve John failure before binding or reservation: '+str(free)+' < '+str(required)+' bytes'
    return {'selectedCopyBytes':copy_bytes,'selectedAllocatedBytes':allocated_copy,'originalRunBytes':original_run_bytes,'projectedRunBytes':future_run_bytes,'postPreservationRunBytes':final_run_bytes,'preservedFileCount':len(planned_map),'pendingAuditBytes':pending_audit_bytes,'atomicRunWriteBytes':atomic_run_bytes,'allocationUnitBytes':block,'metadataAllowanceBytes':metadata,'bookkeepingBytes':bookkeeping,'requiredFreeBytes':required,'freeBytes':free,'storage':storage,'disk':disk}

def preserve(C,project,folder,audit,cfg):
    target=folder/(PREFIX+'-preserved');selected=preservation_inputs(C,project,folder,audit)
    preservation_preflight(C,project,folder,audit,cfg)
    target.mkdir(mode=0o700);out={}
    for name,digest in selected.items():
        source=Path(name)
        dest=preservation_destination(source,project,folder,audit,target);dest.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        with os.fdopen(os.open(dest,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb')as f:
            with os.fdopen(os.open(source,os.O_RDONLY|os.O_NOFOLLOW),'rb')as src:shutil.copyfileobj(src,f,1024*1024)
            f.flush();os.fsync(f.fileno())
        assert C.sha(dest)==digest and dest.stat().st_nlink==1,'John preserved bytes differ';out[str(dest)]=digest
    # The original pre-binding run is separately preserved exactly, without the
    # new reservation. Its canonical bytes are bound by the request SHA.
    original=target/'history/run-before.json';assert exclusive_json(original,audit['originalRun'])==audit['originalRunSha256'],'John original run serialization changed';out[str(original)]=audit['originalRunSha256']
    return out

def preserved_matches(C,folder,preserved):
    target=folder/(PREFIX+'-preserved');assert target==target.resolve() and target.is_dir() and not target.is_symlink(),'Unsafe John preserved directory'
    actual={}
    for p in target.rglob('*'):
        assert not p.is_symlink(),'John preserved symlink'
        if p.is_dir():continue
        st=p.lstat();assert p==p.resolve() and stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1 and str(p)in preserved and 0<=st.st_size<=64*1024*1024,'John preserved ownership/size/inventory differs'
        actual[str(p)]=C.sha(p)
    assert actual==preserved,'John original failure bytes changed'

def bound_authority(C,run,project,folder,audit,request):
    marker=run['postReviewCorrectionRequest'];expected=C.ROOT/'state/john-post-review-correction-requests'/f'{RUN}.json';audit_path=folder/(PREFIX+'-request-audit.json')
    assert marker['requestPath']==str(expected) and marker['auditPath']==str(audit_path),'John request/audit path changed'
    assert json.loads(reference(C,{'path':str(expected),'sha256':marker['requestSha256']},expected.parent,'John bound request',1024*1024))==request and json.loads(reference(C,{'path':str(audit_path),'sha256':marker['auditSha256']},folder,'John bound audit'))==audit,'John request/audit content changed'
    assert all(stat.S_IMODE(p.stat().st_mode)==0o600 for p in (expected,audit_path)),'John authority must remain private'
    requested=datetime.fromisoformat(request['requestedAt']);expiry=datetime.fromisoformat(request['expiresAt']);assert requested.tzinfo and expiry.tzinfo and requested<=C.NOW()<expiry<=requested+timedelta(hours=12),'John request expired'
    assert request['authorizationSha256']==C.sha(C.ROOT/'config/authorization.json') and request['settingsSha256']==C.sha(C.ROOT/'config/settings.json') and request['validatorSha256']==C.sha(C.ROOT/'production/validate.py'),'John standing authority/validator changed'
    assert coordinator_bytes(C)==audit['coordinatorSha256'],'John canonical coordinator bytes changed during correction'
    assert all(type(run.get(k))is int and run[k]==1 for k in ('productionAttempt','repairAttempts')),'John attempt counters changed'
    no_publication(C,run,project,folder)
    focus,_=C._owner_artist_focus();assert focus==run['artistFocus']==audit['originalRun']['artistFocus'] and request['artistFocusSha256']==focus['focusSha256'],'John focus changed'
    assert C._post_review_history(folder)==audit['historicalRecordsSha256'],'John correction rewrote original history'
    original=C.read(folder/'partial-repair-request-audit.json');marker=run['partialRepairRequest'];assert marker==audit['originalRun']['partialRepairRequest'] and C.sha(folder/'partial-repair-request-audit.json')==marker['auditSha256'],'John partial adoption changed'
    path=C.ROOT/'state/partial-repair-requests'/f'{RUN}.json';raw=C._owned_request_bytes(path,path.parent,1024*1024,'John original partial authority');partial=json.loads(raw)
    assert hashlib.sha256(raw).hexdigest()==marker['requestSha256']==original['requestSha256'] and stat.S_IMODE(path.stat().st_mode)==0o600 and path.stat().st_nlink==1,'John original partial request changed'
    selected=datetime.fromisoformat(partial['requestedAt']);expires=datetime.fromisoformat(partial['expiresAt']);assert selected.tzinfo and expires.tzinfo and selected<=C.NOW()<expires<=selected+timedelta(hours=12) and partial['authorizationSha256']==request['authorizationSha256'] and partial['settingsSha256']==request['settingsSha256'],'John original authority expired'
    target=str(project/'src/timeline.json');timeline_evidence={'preservedOriginal':{'path':str(folder/(PREFIX+'-preserved/project/src/timeline.json')),'sha256':original['immutableInputsSha256'][target]},'plannedCurrent':audit['renderer']['plannedFiles'][target]}
    proof,digest=C._partial_throughput(project,RUN,original['evidenceSha256'],completed_candidate_reuse=True,historical_timeline_evidence=timeline_evidence);assert proof==original['throughput'] and digest==original['throughputProofSha256'],'John original candidate/runtime proof changed'
    assert original['immutableInputsSha256']==audit['immutableInputsSha256']==request['unchangedImmutableInputsSha256'] and len(original['immutableInputsSha256'])==89,'John immutable map changed'
    for name,digest in original['immutableInputsSha256'].items():
        p=Path(name)
        if p.is_relative_to(project) and p.relative_to(project).as_posix()in MUTABLE:continue
        assert p.is_absolute() and p==p.resolve() and p.is_file() and p.stat().st_uid==os.getuid() and not p.stat().st_mode&0o022 and p.stat().st_nlink==1 and C.sha(p)==digest,'John immutable source/audio/design changed'
    # Revalidate all private helper/planned/crop references against the original
    # plan, because the live plan has now received the approved crop patch.
    proxy=type('ReadProxy',(),{})();proxy.__dict__.update(C.__dict__)
    proxy.read=lambda p:audit['originalJson'][Path(p).relative_to(project).as_posix()] if Path(p)in {project/n for n in JSON_INPUTS} else C.read(p)
    assert renderer(proxy,request,project,folder)==audit['renderer'],'John prepared renderer changed'

def validate_changes(C,project,audit,request):
    evidence=project_evidence(C,project);before=audit['evidenceSha256']
    for name,digest in before.items():
        rel=Path(name).relative_to(project).as_posix();top=Path(rel).parts[0]
        protected=top in {'research','src','public'} or rel in {'scripts/render.py','package.json','package-lock.json','tsconfig.json','remotion.config.ts','qa/production-provenance.json','output/post-draft.json'}
        if protected and rel not in MUTABLE:assert evidence.get(name)==digest,'John changed protected input: '+rel
    for name in evidence:
        rel=Path(name).relative_to(project)
        if rel.parts[0]in {'research','src','public'}:assert name in before,'John added story/source/design input'
    plan=C.read(project/JSON_INPUTS[0]);timeline=C.read(project/JSON_INPUTS[1]);planned_semantics(audit['originalJson'][JSON_INPUTS[0]],plan,timeline)
    assert all(C.sha(project/name)==audit['renderer']['plannedFileSha256'][str(project/name)]for name in JSON_INPUTS),'John visual patch differs from prepared bytes'
    assert evidence[str(project/'public/clips/s08.mp4')]!=before[str(project/'public/clips/s08.mp4')],'John failed s08 clip was not corrected'
    ledger=C.read(project/'qa/correction-ledger.json')
    assert ledger=={'schemaVersion':1,'kind':'john_s08_visual_correction','runId':RUN,'originalBlockedReviewSha256':REVIEW_SHA,'originalExportSha256':FAILED_SHA,'allowedFrameRange':RANGE,'originalImmutableInputsSha256':audit['immutableInputsSha256'],'beforeVisualInputsSha256':{str(project/n):before[str(project/n)]for n in sorted(MUTABLE)},'afterVisualInputsSha256':{str(project/n):evidence[str(project/n)]for n in sorted(MUTABLE)},'sourceClocksUnchanged':True,'audioUnchanged':True,'captionsUnchanged':True,'qualityExceptionUsed':False,'productionQa':False,'releaseApproval':False},'John transparent correction ledger differs'
    old_audit_path=C.ROOT/'runs'/RUN/(PREFIX+'-preserved/project/qa/source-audit.json')
    source=C.read(project/'qa/source-audit.json');accounting=source.get('actualShotAccounting')
    assert isinstance(accounting,dict) and accounting.get('complete')is True and accounting.get('ordinaryNativeSpeechNotListeningWaiver')is False and accounting.get('timelineSegments')==C.read(old_audit_path)['actualShotAccounting'],'John actual-shot object lost original measured records or waived ordinary speech'
    pacing=source.get('shotPacing',{});records=pacing.get('boundaries',[])+pacing.get('sameViewMerges',[])
    expected={(a['id'],b['id']):b['startFrame']for a,b in zip(timeline,timeline[1:])}
    assert pacing.get('videoSha256')==C.sha(project/'output/reel.mp4') and len(records)==11 and {(r['beforeShotId'],r['afterShotId']):r['boundaryFrame']for r in records}==expected,'John full eleven-cut evidence missing or stale'
    for record in records:
        boundary=record['boundaryFrame']
        assert record.get('reason') and record.get('observations'),'John actual boundary observations absent'
        for key,frame in (('before',boundary-1),('after',boundary)):
            ref=record[key];p=Path(ref['file']);p=p if p.is_absolute()else project/p
            raw=C._owned_request_bytes(p,project,16*1024*1024,'John lossless boundary frame')
            assert ref['frame']==frame and p.suffix.lower()=='.png' and hashlib.sha256(raw).hexdigest()==ref['sha256'] and raw[:8]==b'\x89PNG\r\n\x1a\n' and int.from_bytes(raw[16:20],'big')==1080 and int.from_bytes(raw[20:24],'big')==1920,'John lossless adjacent frame identity/dimensions differ'
    return evidence

def hold(C,rid,error):
    run=C.read(C.ROOT/'runs'/rid/'run.json');reason=C.failure_text(error);run['postReviewCorrectionHoldReason']=reason;C.put(run)
    C.notify(PREFIX+'-'+rid+'-binding-held','attention','The audited John correction is held before launch: '+reason,reports=[str(C.ROOT/'runs'/rid/'run.json')])
    return {'status':'JOHN_POST_REVIEW_CORRECTION_HELD','runId':rid,'reason':reason,'workerStarted':False}

def correction_locked(C,rid,cfg):
    assert rid==RUN and cfg['maxReviewMinutes']==20 and re.fullmatch(r'[a-f0-9]{32}',os.environ.get('INVOCATION_ID','')),'John correction requires existing canonical producer service'
    folder=C.ROOT/'runs'/rid;run=C.read(folder/'run.json');marker=run['postReviewCorrectionRequest'];expected=C.ROOT/'state/john-post-review-correction-requests'/f'{rid}.json';audit_path=folder/(PREFIX+'-request-audit.json')
    assert run.get('postReviewCorrectionRequested')is True and not run.get('postReviewCorrectionReservation'),'John correction already consumed'
    with contextlib.ExitStack()as guards:
        for name in ('publisher','archive','maintenance'):assert guards.enter_context(C.lock(name)),'Existing '+name+' owns John reservation'
        assert marker['requestPath']==str(expected) and marker['auditPath']==str(audit_path),'John pending paths differ'
        request=json.loads(reference(C,{'path':str(expected),'sha256':marker['requestSha256']},expected.parent,'John pending request',1024*1024));audit=json.loads(reference(C,{'path':str(audit_path),'sha256':marker['auditSha256']},folder,'John pending audit'))
        assert all(stat.S_IMODE(p.stat().st_mode)==0o600 for p in (expected,audit_path)),'John pending authority privacy differs'
        assert audit['kind']=='john_post_review_correction_request_audit' and audit['runId']==RUN and audit['requestSha256']==marker['requestSha256'] and audit['normalReturn']is True and audit['interruptionClaimed']is False and audit['newProductionAttempts']==audit['newRepairAttempts']==0 and audit['publicationAuthorized']is False and audit['qualityExceptionUsed']is False,'John pending audit scope differs'
        ignored={'postReviewCorrectionRequest','postReviewCorrectionRequested','postReviewCorrectionHoldReason','updatedAt'}
        assert {k:v for k,v in run.items()if k not in ignored}=={k:v for k,v in audit['originalRun'].items()if k!='updatedAt'} and C._post_review_json_sha(audit['originalRun'])==request['runSha256']==audit['originalRunSha256'],'John original run changed'
        project,budget,evidence,history,prepared=request_context(C,run,request,folder)
        assert evidence==audit['evidenceSha256'] and history==audit['historicalRecordsSha256'] and budget==audit['budget'] and prepared==audit['renderer'] and coordinator_bytes(C)==audit['coordinatorSha256'],'John audited binding changed'
        projected,reservation=reservation_run(C,run,marker,budget)
        preservation_preflight(C,project,folder,audit,cfg,projected_run=projected)
        run=projected;C.put(run)
        try:preserved=preserve(C,project,folder,audit,cfg);reservation['preservedFailureSha256']=preserved;C.put(run)
        except Exception as error:
            reservation.update(finishedAt=C.NOW().isoformat(),outcome='preservation_failed');run.update(status='BLOCKED',failure=C.failure_text(error),remainingPostReviewCorrectionSeconds=0);C.put(run);return run
    prompt=(C.ROOT/'production/worker-prompt.md').read_text()+'\n\nAUDITED JOHN SAME-ATTEMPT POST-REVIEW CORRECTION. Earlier repair returned normally. Spend only the remaining1156 seconds of its original2100 grant, including rendering and ALL producer QA. No new attempt, time extension, source, narration, music/audio, caption words/design, story, source clock, upload, schedule or publication. Original independent BLOCKED review is preserved history, never PASS. Fix only s08 output frames379..436 with the exact hash-bound planned crop/clip and matching visual metadata. Retain sourceStart64 and every source identity, claim, native window, shot boundary and all other shot/input bytes. FIRST use inline file-copy commands to install only the exact two planned JSONs and independently copy the hash-bound approved58-frame s08 probe into public/clips/s08.mp4. THEN execute the bound prepared controller before adding or adapting ANY project scripts or QA helpers: its before/after inventory intentionally freezes all original scripts while rendering. Only AFTER the controller returns technically complete may fresh QA helpers/scripts be added or adapted; scripts/render.py remains immutable. Execute only the bound prepared renderer command/helpers with sequential concurrency1. Do not run the stale slow render pipeline. Preserve original source-map/provenance and controller history; add the exact transparent qa/correction-ledger.json described by scripts/john_post_review_correction.py.\nGenerate actual fresh hash-bound full-export QA. Inspect the complete slide/thumb action, especially425/436; collect full-size lossless current-export PNG pairs for ALL eleven cuts, including230/231. Record real view changes/same-view merges and measured actual-shot statistics. actualShotAccounting must be an object, complete with boolean ordinaryNativeSpeechNotListeningWaiver:false: preserve separately evidenced purposeful native listening windows, never waive ordinary speech shots. Run decode731frames, audio packet identity, whole native-window synchronization/correlation, unprompted ASR, captions/fonts/browser/cover/visual/style/source/metadata checks. Never claim auditory perception or opened images that did not occur. QA reserve900 seconds; render must fit256 seconds. Keep old independent review byte-identical until the coordinator launches its separate new reviewer. Return READY_FOR_REVIEW only with complete truthful new-export producer QA; the unchanged release validator and fresh independent reviewer remain mandatory.\n'+json.dumps({'runId':RUN,'projectPath':str(project),'correctionAudit':str(audit_path),'correctionAuditSha256':marker['auditSha256'],'rendererManifest':request['correctionRendererEvidence'],'maximumWorkerSeconds':reservation['workerSeconds'],'qaReserveSeconds':900,'maximumRenderSeconds':256,'originalGrantSeconds':2100,'allowedOutputFrameRange':RANGE,'preservedFailureDirectory':str(folder/(PREFIX+'-preserved')),'outputResult':str(folder/(PREFIX+'-result.json'))},indent=2)
    try:
        env={'FLS_CANONICAL_PRODUCER_OWNED':'1','FLS_CORRECTION_HARD_DEADLINE_UTC':(C.NOW()+timedelta(seconds=reservation['workerSeconds'])).isoformat(),'FLS_CORRECTION_ARCHIVE_DIR':str(folder/(PREFIX+'-preserved')),'FLS_CORRECTION_RUN_ID':RUN,'FLS_CORRECTION_INVOCATION_ID':os.environ['INVOCATION_ID'],'FLS_CORRECTION_SERVICE_MAIN_PID':str(os.getpid())};previous={k:os.environ.get(k)for k in env}
        try:os.environ.update(env);result=C.worker(prompt,folder/(PREFIX+'-result.json'),folder/(PREFIX+'.log'),cfg['model'],cfg['reasoningEffort'],reservation['workerSeconds']/60,C.ROOT/'production/worker-output.schema.json')
        finally:
            for k,v in previous.items():
                if v is None:os.environ.pop(k,None)
                else:os.environ[k]=v
        C._post_review_run_matches(run,folder,'john_post_review_correction_worker',reservation['workerSeconds']);C._adopt_producer_phase(run);reservation['workerReturnedAt']=C.NOW().isoformat();run['remainingPostReviewCorrectionSeconds']=0;C.put(run)
        assert result.get('status')=='READY_FOR_REVIEW' and result.get('projectPath')==str(project) and result.get('blockedReasons')==[],'John correction producer remains incomplete'
        bound_authority(C,run,project,folder,audit,request);preserved_matches(C,folder,preserved);validate_changes(C,project,audit,request);storage_budget(C,project,folder,cfg)
        assert C.sha(project/'qa/production-review.json')==REVIEW_SHA,'John producer altered original independent review'
        handoff=C._review_handoff_evidence(project);delivery=C.read(project/'delivery.json');current=C.sha(project/'output/reel.mp4')
        assert current!=FAILED_SHA and delivery.get('sha256')==result.get('videoSha256')==current and result.get('videoPath')==delivery.get('video')==str(project/'output/reel.mp4') and result.get('title')==delivery.get('title')==audit['originalRun']['title'] and math.isclose(result.get('durationSeconds',0),731/30) and math.isclose(delivery.get('durationSeconds',0),731/30) and delivery.get('producerQAComplete')is True,'John corrected producer handoff/export differs'
        reservation.update(videoSha256=current,producerHandoffEvidenceSha256=handoff);run.update(videoSha256=current,title=delivery['title']);C.put(run)
        C.review_project(run,cfg,review_label=PREFIX);C._post_review_run_matches(run,folder,'john_post_review_correction_review',1200)
        review=C.read(project/'qa/production-review.json');gate=C.read(project/'qa/autopilot-gate.json')
        assert review.get('status')=='PASS' and review.get('videoSha256')==current and gate.get('status')=='READY_TO_PUBLISH' and gate.get('videoSha256')==current,'John correction failed fresh independent review/full gate'
        refreshed=C._review_handoff_evidence(project);review_paths={str(project/'qa'/n)for n in ('production-review.json','autopilot-gate.json')}
        assert {p:h for p,h in refreshed.items()if p not in review_paths}=={p:h for p,h in handoff.items()if p not in review_paths},'John handoff changed during independent review'
        bound_authority(C,run,project,folder,audit,request);preserved_matches(C,folder,preserved);validate_changes(C,project,audit,request);storage_budget(C,project,folder,cfg)
        reservation.update(finishedAt=C.NOW().isoformat(),outcome='ready',reviewSha256=C.sha(project/'qa/production-review.json'),gateSha256=C.sha(project/'qa/autopilot-gate.json'));run.update(status='READY',readyAt=C.NOW().isoformat());run.pop('failure',None);C.put(run)
        C.notify(PREFIX+'-'+RUN+'-ready','recovered','John crop correction passed fresh independent review and the unchanged release gate; canonical publication rules apply.',reports=[str(folder/'run.json')])
    except Exception as error:
        C._adopt_producer_phase(run);reservation.update(finishedAt=C.NOW().isoformat(),outcome='failed');run.update(status='BLOCKED',failure=C.failure_text(error),remainingPostReviewCorrectionSeconds=0);C.put(run);C.notify(PREFIX+'-'+RUN+'-held','attention','John correction remains held: '+run['failure'],reports=[str(folder/'run.json')])
    return run

def active(C,run,phase,now,cfg):
    try:
        p=run['producerPhase'];r=run['postReviewCorrectionReservation'];grant=p['workerGrantSeconds']
        if run.get('id')!=RUN or run.get('status')!='REVIEWING' or run.get('producerPhaseActive')is not True or p!=phase or p.get('runId')!=RUN or p.get('runStatus')!='REVIEWING' or not re.fullmatch(r'[a-f0-9]{32}',p.get('invocationId','')) or type(p.get('serviceMainPID'))is not int or p['serviceMainPID']<=0 or r.get('finishedAt'):return False
        if any(type(run.get(k))is not int or run[k]!=1 for k in ('productionAttempt','repairAttempts')) or r.get('originalGrantSeconds')!=2100 or r.get('normalReturn')is not True or r.get('interruptionClaimed')is not False or r.get('qualityExceptionUsed')is not False or r.get('publicationAuthorized')is not False:return False
        elapsed=r['elapsedRepairWorkerSeconds'];seconds=r['workerSeconds']
        if type(seconds)is not int or seconds!=1156 or type(elapsed)not in (int,float) or not math.isfinite(elapsed) or seconds!=math.floor(2100-elapsed):return False
        if p['phase']=='john_post_review_correction_worker':
            if type(grant)not in (int,float) or not math.isfinite(grant) or not math.isclose(grant,seconds,rel_tol=0,abs_tol=.000001) or r.get('workerReturnedAt') or run.get('remainingPostReviewCorrectionSeconds')!=seconds:return False
        elif p['phase']=='john_post_review_correction_review':
            if grant!=1200 or cfg['maxReviewMinutes']!=20 or not r.get('workerReturnedAt') or run.get('remainingPostReviewCorrectionSeconds')!=0:return False
        else:return False
        reserved=datetime.fromisoformat(r['reservedAt']);started=datetime.fromisoformat(p['phaseStartedAt']);return reserved.tzinfo and started.tzinfo and reserved<=started<=now<started+timedelta(seconds=grant)
    except (KeyError,TypeError,ValueError,OverflowError):return False
