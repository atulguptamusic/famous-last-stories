"""One review of a genuine manual correction, under the existing coordinator.

No producer, renderer, repair, publisher or new owner authorization is created.
The original workflow's unused second review is consumed before launch.
"""
from __future__ import annotations
import contextlib
import hashlib
import json
import os
import re
import stat
from datetime import datetime, timedelta
from pathlib import Path

PREFIX='manual-completion'
HISTORY=('producer-result.json','producer.log','producer-prompt.md','repair-result.json',
         'repair.log','reviewer-result.json','reviewer.log','reviewer-prompt.md')
CONFLICTS=('produceResumeRequested','produceResumeReservation','repairRequested','repairResumeRequested',
           'repairResumeReservations','reviewHandoffRequested','reviewHandoffReservation','ownerCompletionRequest',
           'ownerCompletionReservation','postReviewCorrectionRequest','postReviewCorrectionReservation',
           'postReviewCorrectionReviewReservation','metadataCorrectionReservation','partialRepairRequest',
           'producerServiceExit','publishStartedAt','receipt','slot','ownerPublication','archive')
KEYS={'schemaVersion','kind','runId','projectPath','requestedAt','expiresAt','productionRequestId',
      'runSha256','repairResultSha256','firstReviewResultSha256','preservedFailedExport',
      'manualCorrectionEvidence','handoffEvidenceSha256','historicalRecordsSha256','settingsSha256',
      'authorizationSha256','maximumReviews','maximumReviewSeconds','producerWorkers',
      'newProductionAttempts','newRepairAttempts','allowPublication','qualityExceptionUsed'}

def stamp(value):
    result=datetime.fromisoformat(value.replace('Z','+00:00'))
    assert result.tzinfo is not None,'Manual handoff timestamps require timezone'
    return result

def private(C,path,root,limit,label):
    raw=C._owned_request_bytes(path,root,limit,label);st=Path(path).stat()
    assert stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1,label+' must be private and singly linked'
    return raw

def reference(C,ref,root,limit,label):
    assert isinstance(ref,dict) and set(ref)=={'path','sha256'},label+' reference differs'
    path=Path(ref['path']);raw=private(C,path,root,limit,label)
    assert hashlib.sha256(raw).hexdigest()==ref['sha256'],label+' hash differs'
    return raw

def history(C,folder):
    return {str(folder/name):hashlib.sha256(private(C,folder/name,folder,64*1024*1024,'Original '+name)).hexdigest() for name in HISTORY}

def coordinator(C):
    return {str(p):C.sha(p)for p in (Path(C.__file__).resolve(),Path(__file__).resolve(),C.ROOT/'production/validate.py')}

def storage(C,project,folder,cfg,headroom=0):
    budget=C._require_production_disk(cfg,project);allocated=budget['existingProjectAllocatedBytes'];seen=set()
    for p in folder.rglob('*'):
        assert not p.is_symlink(),'Manual run storage cannot borrow symlinked artifacts'
        st=p.stat()
        if not stat.S_ISREG(st.st_mode):continue
        assert st.st_uid==os.getuid(),'Manual run artifact is not locally owned'
        identity=(st.st_dev,st.st_ino)
        if identity in seen:continue
        seen.add(identity);allocated+=min(st.st_size,st.st_blocks*512)
    assert allocated+headroom<=budget['projectBudgetBytes'],'Manual project plus retained run history exceeds the unchanged aggregate project budget'
    return dict(budget,aggregateProjectAndRunAllocatedBytes=allocated,reviewHeadroomBytes=headroom)

def original(C,run,project,folder):
    assert run.get('status')=='BLOCKED' and run.get('failure')=='Repair did not finish the same reel','Manual handoff requires the normal returned repair failure'
    assert run.get('producerPhaseActive') is False and all(type(run.get(k))is int and run[k]==1 for k in ('productionAttempt','repairAttempts')),'Manual handoff must preserve idle first attempts'
    assert not any(run.get(k) for k in CONFLICTS),'Manual handoff conflicts with another recovery or publication'
    phase=run.get('producerPhase',{})
    assert phase.get('runId')==run['id'] and phase.get('phase')=='repair_worker' and phase.get('workerGrantSeconds')==2100 and phase.get('runStatus')=='REVIEWING','Original normal repair phase differs'
    assert re.fullmatch(r'[a-f0-9]{32}',phase.get('invocationId','')) and type(phase.get('serviceMainPID'))is int and phase['serviceMainPID']>0 and stamp(phase['phaseStartedAt'])<=C.NOW(),'Original canonical repair identity differs'
    binding=run.get('productionRequest',{})
    assert binding.get('exactUserInstruction')=='make next' and binding.get('runId')==run['id'],'Manual correction requires the existing bound make-next request'
    _,queue=C._production_requests()
    saved=next((q for q in queue['requests'] if q.get('id')==binding.get('id')),None) if queue else None
    assert saved and saved.get('runId')==run['id'] and saved.get('status')=='BLOCKED','Original request must remain bound and blocked'
    assert saved.get('exactUserInstruction')==binding['exactUserInstruction'] and saved.get('briefSha256')==binding.get('briefSha256'),'Original production request changed'
    brief=C._owned_request_bytes(binding['briefPath'],C.ROOT/'requests',32*1024,'Bound make-next brief')
    assert hashlib.sha256(brief).hexdigest()==binding['briefSha256'],'Original approved brief changed'
    C._check_requested_artist(run,project)
    initial=C.read(folder/'producer-result.json');repair=C.read(folder/'repair-result.json');review=C.read(folder/'reviewer-result.json')
    assert initial.get('status')=='READY_FOR_REVIEW' and initial.get('projectPath')==str(project) and initial.get('videoSha256')==run.get('videoSha256'),'Original producer handoff differs'
    assert repair.get('status')=='BLOCKED' and repair.get('projectPath')==str(project) and repair.get('videoPath')==str(project/'output/reel.mp4') and repair.get('blockedReasons'),'Original repair was not a normal BLOCKED handoff'
    assert review.get('status')=='BLOCKED' and review.get('videoSha256')==initial['videoSha256'] and review.get('reviewer')=={'role':'independent_codex_reviewer','runId':run['id']+'-independent-review'},'Original first independent review differs'
    # Default second review overwrites its result/log. Exactly one launch header
    # in the immutable log plus the retained BLOCKED first result proves it unused.
    log=private(C,folder/'reviewer.log',folder,64*1024*1024,'Original first review log').decode('utf-8')
    bounds=re.findall(r'^\{"hardDeadlineUtc": .*?"maximumWorkerSeconds": 1200\}$',log,re.M)
    assert len(bounds)==1 and log.count('\nCOORDINATOR WORKER TIME BOUND:\n')==1,'The original second review was already launched or its evidence differs'
    assert not any(p.name not in {'reviewer-result.json','reviewer-prompt.md'} for p in folder.glob('reviewer-*')) and not any(folder.glob('repair-resume-*')),'Another review or repair continuation already exists'
    archive=C.ROOT/'storage/archives'/project.name
    assert not archive.exists() and not archive.is_symlink() and not any(folder.glob('*archive*')),'An archive requires reconciliation'
    return repair,review

def handoff(C,project):
    evidence=C._review_handoff_evidence(project);delivery=C.read(project/'delivery.json');current=delivery['sha256']
    integrity_path=project/'qa/producer-integrity.json';integrity=C.read(integrity_path)
    assert integrity.get('status')=='PASS' and integrity.get('role')=='producer_integrity_only' and integrity.get('videoSha256')==current and integrity.get('errors')==[],'Manual current-export producer integrity is incomplete or stale'
    bindings=integrity.get('evidenceHashes');assert isinstance(bindings,dict) and bindings.get(str(project/'delivery.json'))==evidence[str(project/'delivery.json')],'Manual producer integrity does not bind the ready delivery'
    for role in ('technical','browser','source','audio','captionFit','style','visual'):
        path=project/delivery['qa'][role];qa=C.read(path);status=qa.get('status')
        if role=='style' and status=='PASS_WITH_USER_APPROVED_CAPTION_EXCEPTION':
            auth=C.read(C.ROOT/'config/authorization.json');exception=qa.get('exception','')
            assert all(auth.get(k)is True for k in ('authorized','autonomousCreation','autonomousReview','goldAnimatedCaptionsPreviouslyAuthorized')) and isinstance(exception,str) and 'gold'in exception.lower() and 'user-approved'in exception.lower() and qa.get('kineticTypography')is True,'Manual caption exception is not covered by the standing authorization'
            assert all(qa.get(k)==v for k,v in {'captionOnlyText':True,'endScreen':False,'decorativeTextLayers':0,'graphicCards':0,'contactSheetReviewed':True,'sourceMapBeforeNarration':True,'artistMusicFromOpening':True,'artistMusicUnderNarration':True,'nativeAudioSynchronized':True}.items()),'Manual caption exception violates the ordinary style contract'
        else:assert status in {'PASS','COMPLETE'},'Manual current-export '+role+' QA is incomplete or stale'
        assert qa.get('videoSha256',qa.get('sha256'))==current,'Manual current-export '+role+' QA is incomplete or stale'
        assert bindings.get(str(path))==evidence[str(path)],'Manual producer integrity does not bind current '+role+' QA'
    for path,digest in evidence.items():
        p=Path(path);st=p.lstat()
        assert stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and not st.st_mode&0o022 and C.sha(p)==digest,'Manual handoff evidence is unprotected or changed'
    return evidence,delivery

def context(C,run,request,folder):
    assert isinstance(request,dict) and set(request)==KEYS and type(request['schemaVersion'])is int and request['schemaVersion']==1 and request['kind']=='same_run_manual_review_handoff','Manual review request schema differs'
    assert request['runId']==run['id'] and request['projectPath']==run['projectPath'],'Manual review request identity differs'
    assert type(request['maximumReviews'])is int and request['maximumReviews']==1 and type(request['maximumReviewSeconds'])is int and request['maximumReviewSeconds']==1200,'Manual handoff cannot allocate more than the unused second review'
    assert all(type(request[k])is int and request[k]==0 for k in ('producerWorkers','newProductionAttempts','newRepairAttempts')) and request['allowPublication']is False and request['qualityExceptionUsed']is False,'Manual handoff cannot add workers, attempts or publication'
    requested=stamp(request['requestedAt']);expires=stamp(request['expiresAt'])
    assert requested<=C.NOW()<expires<=requested+timedelta(hours=12),'Manual handoff request expired'
    assert request['settingsSha256']==C.sha(C.ROOT/'config/settings.json') and request['authorizationSha256']==C.sha(C.ROOT/'config/authorization.json'),'Manual handoff authority or settings changed'
    run_checked,project,actual_folder=C._unpublished_repair_run(run['id'])
    assert actual_folder==folder and run_checked==run,'Manual handoff run changed while checking'
    repair,review=original(C,run,project,folder)
    assert request['productionRequestId']==run['productionRequest']['id'],'Manual handoff cannot invent a new owner request'
    retained=history(C,folder)
    assert request['historicalRecordsSha256']==retained and request['repairResultSha256']==retained[str(folder/'repair-result.json')] and request['firstReviewResultSha256']==retained[str(folder/'reviewer-result.json')],'Original failed repair or review history changed'
    preserved=request['preservedFailedExport'];reference(C,preserved,C.WORK,64*1024*1024,'Preserved failed repair export')
    assert Path(preserved['path']).is_relative_to(project) or Path(preserved['path']).is_relative_to(folder),'Failed export must remain within its own project/run'
    assert preserved['path']!=str(project/'output/reel.mp4') and preserved['sha256']==repair['videoSha256'],'Manual correction did not preserve its exact failed export'
    ledger=json.loads(reference(C,request['manualCorrectionEvidence'],folder,2*1024*1024,'Manual correction ledger'))
    assert ledger.get('schemaVersion')==1 and ledger.get('kind')=='manual_same_run_correction' and ledger.get('runId')==run['id'] and ledger.get('projectPath')==str(project) and ledger.get('productionRequestId')==request['productionRequestId'],'Manual correction ledger scope differs'
    assert type(ledger.get('maximumSeconds'))is int and ledger['maximumSeconds']==900 and all(type(ledger.get(k))is int and ledger[k]==0 for k in ('producerWorkers','newProductionAttempts','newRepairAttempts')),'Manual correction cannot reopen an automatic repair budget'
    assert ledger.get('interruptionClaimed')is False and ledger.get('qualityExceptionUsed')is False and ledger.get('publicationAuthorized')is False and ledger.get('originalRepairResultSha256')==request['repairResultSha256'] and ledger.get('preservedFailedExport')==preserved,'Manual correction ledger changes failure or authority'
    start=stamp(ledger['startedAt']);end=stamp(ledger['finishedAt'])
    assert stamp(run['createdAt'])<=start<end<=requested and (end-start).total_seconds()<=900,'Manual correction exceeds its one local time bound'
    immutable=ledger.get('immutableInputsSha256');assert isinstance(immutable,dict) and immutable,'Manual immutable input evidence missing'
    provenance=C.read(project/'qa/production-provenance.json');sources=C.read(project/'research/sources.json')
    required=['research/source-map.json','src/caption-pages.json','public/audio/final-mix.m4a',provenance['lockedMap']['file']]
    required += [s['file'] for s in sources['sources']]+[n['file'] for n in provenance['narrationArtifacts']]
    for value in required:
        p=Path(value);p=p if p.is_absolute() else project/p
        assert str(p)in immutable,'Manual correction immutable input omitted: '+str(p)
    for name,digest in immutable.items():
        p=Path(name);assert p.is_absolute() and p==p.resolve() and p.is_relative_to(C.WORK) and C.sha(p)==digest,'Manual correction changed an immutable input'
    evidence,delivery=handoff(C,project)
    assert request['handoffEvidenceSha256']==evidence and delivery['sha256']!=repair['videoSha256'],'Manual corrected handoff differs or retained the failed export'
    return project,retained,evidence,delivery,ledger

def exclusive(path,value):
    raw=(json.dumps(value,indent=2,ensure_ascii=False)+'\n').encode()
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb')as f:f.write(raw);f.flush();os.fsync(f.fileno())
    return hashlib.sha256(raw).hexdigest()

def request_review(C,rid,path):
    cfg=C.assert_enabled();assert cfg['maxReviewMinutes']==20,'The second review allowance changed'
    expected=C.ROOT/'state/manual-review-handoff-requests'/f'{rid}.json'
    assert re.fullmatch(r'\d{8}T\d{6}Z',rid) and path and Path(path)==expected,'Registered manual handoff request required'
    with contextlib.ExitStack()as stack:
        for name in ('producer','publisher','archive','maintenance'):assert stack.enter_context(C.lock(name)),'Existing '+name+' owns manual review binding'
        raw=private(C,expected,expected.parent,8*1024*1024,'Manual review request');request=json.loads(raw)
        folder=C.ROOT/'runs'/rid;run_raw=private(C,folder/'run.json',folder,256*1024,'Original manual handoff run');run=json.loads(run_raw)
        assert hashlib.sha256(run_raw).hexdigest()==request['runSha256'],'Original blocked run changed'
        audit_path=folder/(PREFIX+'-request-audit.json')
        assert not any(run.get(k)for k in ('manualCompletionRequest','manualCompletionRequested','manualCompletionReservation')) and not audit_path.exists() and not audit_path.is_symlink(),'Manual handoff was already bound or consumed'
        assert not any(r.get('status')in {'PRODUCING','REVIEWING'} or r.get('producerPhaseActive')is True for r in C.runs()),'Another producer phase remains active'
        project,retained,evidence,delivery,ledger=context(C,run,request,folder)
        assert stamp(run['updatedAt'])<=stamp(ledger['startedAt']),'Manual correction began before the coordinator recorded the normal repair failure'
        C._blocked_project_process_snapshot(project,run);disk=storage(C,project,folder,cfg,2*1024**2)
        audit={'schemaVersion':1,'kind':'manual_review_handoff_audit','runId':rid,'projectPath':str(project),
               'requestSha256':hashlib.sha256(raw).hexdigest(),'originalRun':run,'originalRunSha256':request['runSha256'],
               'historicalRecordsSha256':retained,'handoffEvidenceSha256':evidence,'manualCorrectionLedger':ledger,
               'videoSha256':delivery['sha256'],'disk':disk,'at':C.NOW().isoformat(),'coordinatorSha256':coordinator(C),
               'normalReturn':True,'interruptionClaimed':False,'producerWorkers':0,'maximumReviewSeconds':1200,
               'newProductionAttempts':0,'newRepairAttempts':0,'publicationAuthorized':False,'qualityExceptionUsed':False}
        storage(C,project,folder,cfg,2*1024**2+len(json.dumps(audit).encode())+64*1024)
        assert (folder/'run.json').read_bytes()==run_raw and expected.read_bytes()==raw and history(C,folder)==retained and handoff(C,project)[0]==evidence,'Manual handoff changed before binding'
        marker={'requestPath':str(expected),'requestSha256':audit['requestSha256'],'auditPath':str(audit_path),'auditSha256':exclusive(audit_path,audit)}
        run.update(manualCompletionRequest=marker,manualCompletionRequested=True);C.put(run)
        return {'status':'MANUAL_COMPLETION_REVIEW_PENDING','runId':rid,'producerWorkers':0,'reviewerStarted':False,'publicationAuthorized':False}

def review_locked(C,rid,cfg):
    assert re.fullmatch(r'[a-f0-9]{32}',os.environ.get('INVOCATION_ID','')) and cfg['maxReviewMinutes']==20,'Manual review requires the canonical producer service and unused1200-second allowance'
    run,project,folder=C._unpublished_repair_run(rid)
    assert run.get('manualCompletionRequested')is True and not run.get('manualCompletionReservation'),'Manual review is not pending or was already consumed'
    with contextlib.ExitStack()as stack:
        for name in ('publisher','archive','maintenance'):assert stack.enter_context(C.lock(name)),'Existing '+name+' owns manual review'
        marker=run['manualCompletionRequest'];expected=C.ROOT/'state/manual-review-handoff-requests'/f'{rid}.json'
        assert marker.get('requestPath')==str(expected),'Manual review request path changed'
        raw=private(C,expected,expected.parent,8*1024*1024,'Manual review request');request=json.loads(raw)
        audit_path=folder/(PREFIX+'-request-audit.json');assert marker.get('auditPath')==str(audit_path),'Manual review audit path changed'
        audit_raw=private(C,audit_path,folder,16*1024*1024,'Manual review audit');audit=json.loads(audit_raw)
        assert hashlib.sha256(raw).hexdigest()==marker['requestSha256']==audit['requestSha256'] and hashlib.sha256(audit_raw).hexdigest()==marker['auditSha256'],'Manual review request/audit changed'
        assert audit.get('kind')=='manual_review_handoff_audit' and audit.get('runId')==rid and audit.get('projectPath')==str(project) and audit.get('originalRunSha256')==request['runSha256'],'Manual review audit scope changed'
        assert audit.get('coordinatorSha256')==coordinator(C),'Manual handoff coordinator or validator changed after audit'
        base={k:v for k,v in run.items()if k not in {'manualCompletionRequest','manualCompletionRequested','manualCompletionHoldReason','updatedAt'}}
        assert base=={k:v for k,v in audit['originalRun'].items()if k!='updatedAt'},'Pending manual review run changed'
        project,retained,evidence,delivery,ledger=context(C,run,request,folder)
        assert stamp(audit['originalRun']['updatedAt'])<=stamp(ledger['startedAt']),'Audited manual correction predates the normal repair failure'
        assert retained==audit['historicalRecordsSha256'] and evidence==audit['handoffEvidenceSha256'] and ledger==audit['manualCorrectionLedger'] and delivery['sha256']==audit['videoSha256'],'Audited manual handoff changed'
        storage(C,project,folder,cfg,2*1024**2);C._blocked_project_process_snapshot(project,run)
        reservation={'reservedAt':C.NOW().isoformat(),'requestSha256':marker['requestSha256'],'auditSha256':marker['auditSha256'],
                     'videoSha256':delivery['sha256'],'maximumReviewSeconds':1200,'reviewSlot':2,'producerWorkers':0,
                     'newProductionAttempts':0,'newRepairAttempts':0,'publicationAuthorized':False,'qualityExceptionUsed':False}
        run.update(status='REVIEWING',manualCompletionRequested=False,manualCompletionReservation=reservation);run.pop('manualCompletionHoldReason',None);C.put(run)
        # Keep all four locks through the actual review and evidence comparison.
        try:
            C.review_project(run,cfg,review_label=PREFIX)
            review=C.read(project/'qa/production-review.json');gate=C.read(project/'qa/autopilot-gate.json')
            assert review.get('status')=='PASS' and gate.get('status')=='READY_TO_PUBLISH' and review.get('videoSha256')==gate.get('videoSha256')==delivery['sha256'],'Manual review did not pass the unchanged release gate'
            ignored={str(project/'qa'/n)for n in ('production-review.json','autopilot-gate.json')}
            refreshed=handoff(C,project)[0]
            assert {p:h for p,h in refreshed.items()if p not in ignored}=={p:h for p,h in evidence.items()if p not in ignored} and history(C,folder)==retained,'Manual producer evidence/history changed during review'
            storage(C,project,folder,cfg)
            reservation.update(finishedAt=C.NOW().isoformat(),outcome='ready',reviewSha256=C.sha(project/'qa/production-review.json'),gateSha256=C.sha(project/'qa/autopilot-gate.json'))
            run.update(status='READY',readyAt=C.NOW().isoformat(),title=delivery['title'],videoSha256=delivery['sha256']);run.pop('failure',None);C.put(run);C._finish_production_request(run)
        except Exception as error:
            C._adopt_producer_phase(run);reservation.update(finishedAt=C.NOW().isoformat(),outcome='failed');run.update(status='BLOCKED',failure=C.failure_text(error));C.put(run);C._finish_production_request(run)
            C.notify('manual-completion-'+rid+'-held','attention','The one manual completion review remains held: '+run['failure'],reports=[str(folder/'run.json')])
        return run

def hold(C,rid,error):
    run=C.read(C.ROOT/'runs'/rid/'run.json')
    if run.get('status')=='BLOCKED' and run.get('manualCompletionRequested')is True:run['manualCompletionHoldReason']=C.failure_text(error);C.put(run)
    return run

def active(C,run,phase,now,cfg):
    try:
        p=run['producerPhase'];r=run['manualCompletionReservation']
        if run.get('status')!='REVIEWING' or run.get('producerPhaseActive')is not True or p!=phase or p.get('phase')!='manual_completion_review' or p.get('runId')!=run['id'] or p.get('runStatus')!='REVIEWING':return False
        if not re.fullmatch(r'[a-f0-9]{32}',p.get('invocationId','')) or type(p.get('serviceMainPID'))is not int or p['serviceMainPID']<=0 or type(p.get('workerGrantSeconds'))not in (int,float) or p['workerGrantSeconds']!=1200 or cfg['maxReviewMinutes']!=20:return False
        if r.get('finishedAt') or r.get('maximumReviewSeconds')!=1200 or r.get('reviewSlot')!=2 or any(type(run.get(k))is not int or run[k]!=1 for k in ('productionAttempt','repairAttempts')):return False
        if any(type(r.get(k))is not int or r[k]!=0 for k in ('producerWorkers','newProductionAttempts','newRepairAttempts')) or r.get('publicationAuthorized')is not False or r.get('qualityExceptionUsed')is not False:return False
        return stamp(r['reservedAt'])<=stamp(p['phaseStartedAt'])<=now<stamp(p['phaseStartedAt'])+timedelta(seconds=1200)
    except (KeyError,TypeError,ValueError,AssertionError,OverflowError):return False
