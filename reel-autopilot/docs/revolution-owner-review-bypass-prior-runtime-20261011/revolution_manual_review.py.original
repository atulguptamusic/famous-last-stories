"""One review-only handoff of the actual root-completed795frame Revolution.
No producer/render/repair worker, reset, new attempt, publisher or extra grant.
"""
from __future__ import annotations
import contextlib, hashlib, json, math, os, re, stat
from datetime import datetime, timedelta
from pathlib import Path
RUN='20261011T085734Z'
PROJECT='remotion-auto-beatles-revolution-live-vocal-20261011T085734Z'
PREFIX='revolution-manual-scope-review'
BOUNDARY='revolution-boundary-scope-completion'
INSTRUCTION='Post'
RESULT_SHA='b96f4a0f89763b22f8353339a99c5be6ad5c7f77d6ac40a15c5d841fed76e457'
LOG_SHA='a79aab5db4fb87684ff813e7ab2c9efa7e8c96d136df19252e63bcb3ceae4488'
CAPACITY_SHA='f1c0088a366b2c2417d988af2ba1e6dc8c9ad26e2f6459acbaf6b4f1fa747085'
KEYS={'schemaVersion','kind','authorized','runId','projectPath','exactUserInstruction','requestedAt','expiresAt','runSha256','authorizationSha256','settingsSha256','productionRequest','maximumReviews','maximumReviewSeconds','producerWorkers','newProductionAttempts','newRepairAttempts','newGrantSeconds','allowPublication','qualityExceptionUsed','priorReservationSha256','historicalRecordsSha256','handoffEvidenceSha256','manualCompletionEvidence','parentRuntimeSnapshotsSha256'}
def boundary(C):return C._revolution_boundary_module()
def parent(C):return C._revolution_correction_module()
def stamp(v):
    t=datetime.fromisoformat(v.replace('Z','+00:00'));assert t.tzinfo is not None, 'Zoned timestamp required';return t
def private(C,path,root,limit,label):return parent(C).private(C,path,root,limit,label)
def prior_digests(C,run):return {k:boundary(C).reservation_digest(run[k])for k in ('revolutionCorrectionReservation','revolutionBoundaryCompletionReservation')}
def records(C,folder):
    result=boundary(C).retained(C,folder)
    paths=[folder/(BOUNDARY+s)for s in ('-result.json','.log','-request-audit.json')]+[C.ROOT/'state/revolution-boundary-scope-completion-requests'/f'{RUN}.json']
    result.update({str(p):hashlib.sha256(private(C,p,C.ROOT,32*1024**2,'Actual boundary normal-return history')).hexdigest()for p in paths});return result

def failed_reservations(run):
    assert run['id']==RUN and run['productionAttempt']==run['repairAttempts']==1 and type(run['productionAttempt']) is int and type(run['repairAttempts']) is int, 'Manual review cannot add or reset attempts'
    assert run.get('revolutionCorrectionRequested') is False and run.get('revolutionBoundaryCompletionRequested') is False and run.get('remainingRevolutionCorrectionSeconds')==run.get('remainingRevolutionBoundaryCompletionSeconds')==0, 'Both consumed reservations must stay0'
    for key in ('revolutionCorrectionReservation','revolutionBoundaryCompletionReservation'):
        r=run[key];assert r['outcome']=='failed' and r.get('finishedAt') and r.get('workerReturnedAt') and r['normalReturn'] is True and r['interruptionClaimed'] is False and r['newGrantSeconds']==0 and r['publicationAuthorized'] is False and r['qualityExceptionUsed'] is False and r['reviewSeconds']==616 and not r.get('videoSha256') and not r.get('producerHandoffEvidenceSha256'), 'Only normally failed unreviewed reservations admitted'
    assert run['revolutionCorrectionReservation']['workerSeconds']==1231 and run['revolutionBoundaryCompletionReservation']['workerSeconds']==1057, 'Consumed worker grants differ'
    assert run['revolutionBoundaryCompletionReservation']['budget']['remainingOriginalSecondReviewSeconds']==run['revolutionCorrectionReservation']['budget']['remainingSecondReviewSeconds']==616, 'Original untouched review allowance differs'

def runtime_snapshots(C,audit,supplied):
    expected={}
    for name,digest in audit['coordinatorSha256'].items():
        p=C.ROOT/'docs/revolution-review-parent-runtime-20261011'/(Path(name).name+'.original')
        assert hashlib.sha256(private(C,p,p.parent,2*1024**2,'Actual boundary runtime snapshot')).hexdigest()==digest, 'Actual failed boundary runtime snapshot differs'
        expected[name]={'snapshotPath':str(p),'sha256':digest}
    assert supplied==expected, 'Exact pre-review runtime provenance required'

def preserved(C,run,request,folder):
    B=boundary(C);P=parent(C);failed_reservations(run)
    assert prior_digests(C,run)==request['priorReservationSha256'], 'Manual review changed a finished failed reservation'
    assert records(C,folder)==request['historicalRecordsSha256'], 'Manual review changed historical requests/audits/logs/results'
    assert C.sha(folder/(BOUNDARY+'-result.json'))==RESULT_SHA and C.sha(folder/(BOUNDARY+'.log'))==LOG_SHA and C.sha(C.WORK/PROJECT/'qa/scope-500ms-capacity-hold-20261011.json')==CAPACITY_SHA, 'Truthful capacity-held history differs'
    for prefix in (P.PREFIX,BOUNDARY):assert not any(folder.glob('reviewer-'+prefix+'*')), '616-second original review already launched'
    marker=run['revolutionBoundaryCompletionRequest'];audit=C.read(marker['auditPath']);source_request=C.read(marker['requestPath'])
    assert C.sha(marker['auditPath'])==marker['auditSha256'] and C.sha(marker['requestPath'])==marker['requestSha256']==audit['requestSha256'], 'Original boundary marker/request/audit differs'
    assert run['revolutionCorrectionReservation']==audit['originalRun']['revolutionCorrectionReservation'] and run['revolutionCorrectionRequest']==audit['originalRun']['revolutionCorrectionRequest'], 'Boundary original parent record differs'
    P.preserved_matches(C,run['revolutionCorrectionReservation']['preservedFailureSha256'])
    original_audit=C.read(run['revolutionCorrectionRequest']['auditPath']); B.runtime_snapshots(C,original_audit,source_request['parentRuntimeSnapshotsSha256']); B.feasibility(C,source_request['feasibilityProofSha256'])
    runtime_snapshots(C,audit,request['parentRuntimeSnapshotsSha256']);return audit,source_request

def handoff(C,project):
    P=parent(C);evidence=C._review_handoff_evidence(project);delivery=C.read(project/'delivery.json');current=delivery['sha256']
    assert delivery.get('producerQAComplete') is True and delivery.get('durationSeconds')==26.5 and current!=P.FAILED_SHA, 'Genuine current26.5sec producer handoff required'
    integrity=C.read(project/'qa/producer-integrity.json');bindings=integrity.get('evidenceHashes')
    assert integrity.get('status')=='PASS' and integrity.get('role')=='producer_integrity_only' and integrity.get('videoSha256')==current and integrity.get('errors')==[] and isinstance(bindings,dict), 'Actual current producer integrity incomplete'
    assert bindings.get(str(project/'delivery.json'))==evidence[str(project/'delivery.json')], 'Producer integrity does not bind actual delivery'
    for role in ('technical','browser','source','audio','captionFit','style','visual'):
        p=project/delivery['qa'][role];qa=C.read(p);status=qa.get('status')
        if role=='style' and status=='PASS_WITH_USER_APPROVED_CAPTION_EXCEPTION':
            auth=C.read(C.ROOT/'config/authorization.json');exception=qa.get('exception','')
            assert all(auth.get(k) is True for k in ('authorized','autonomousCreation','autonomousReview','goldAnimatedCaptionsPreviouslyAuthorized')) and 'gold' in exception.lower() and 'user-approved' in exception.lower() and qa.get('kineticTypography') is True, 'Standing gold caption authorization differs'
            assert all(qa.get(k)==v for k,v in {'captionOnlyText':True,'endScreen':False,'decorativeTextLayers':0,'graphicCards':0,'contactSheetReviewed':True,'sourceMapBeforeNarration':True,'artistMusicFromOpening':True,'artistMusicUnderNarration':True,'nativeAudioSynchronized':True}.items()), 'Ordinary style contract differs'
        else:assert status in {'PASS','COMPLETE'}, 'Current producer '+role+' QA incomplete'
        assert qa.get('videoSha256',qa.get('sha256'))==current and bindings.get(str(p))==evidence[str(p)], 'Current '+role+' QA integrity/hash differs'
    inventory,_=P.inventory(project)
    for name,digest in evidence.items():
        p=Path(name);s=p.lstat()
        if p.is_symlink(): assert inventory.get(name)==digest, 'Only verified historical references admitted'
        else:assert stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and not s.st_mode&0o022 and s.st_nlink==1 and C.sha(p)==digest, 'Current handoff alias/ownership/hash differs'
    return evidence,delivery

def ledger(C,request,run,folder,evidence,delivery):
    ref=request['manualCompletionEvidence'];assert isinstance(ref,dict) and set(ref)=={'path','sha256'}, 'Manual completion ledger reference differs'
    p=Path(ref['path']);assert p.parent==folder and p.name=='revolution-root-manual-scope-completion.json', 'Registered root completion ledger required'
    raw=private(C,p,folder,2*1024**2,'Actual root scope completion ledger');assert hashlib.sha256(raw).hexdigest()==ref['sha256'], 'Actual root completion ledger changed';v=json.loads(raw)
    assert v['schemaVersion']==1 and v['kind']=='revolution_root_manual_scope_completion' and v['runId']==RUN and v['projectPath']==str(C.WORK/PROJECT) and v['scope']==boundary(C).SCOPE and v['videoSha256']==delivery['sha256'] and v['handoffEvidenceSha256']==evidence, 'Root completion scope/handoff differs'
    assert all(type(v[k]) is int and v[k]==0 for k in ('producerWorkers','newProductionAttempts','newRepairAttempts','newGrantSeconds')) and v['interruptionClaimed'] is False and v['qualityExceptionUsed'] is False and v['publicationAuthorized'] is False, 'Root completion cannot add workers/grants/waivers/publication'
    assert type(v['modelProducerWorkers']) is int and v['modelProducerWorkers']==0 and type(v['remotionRenderProcesses']) is int and v['remotionRenderProcesses']==1, 'Root tool render must be distinguished from model workers'
    render=v['rootRenderEvidence'];assert isinstance(render,dict) and set(render)=={'path','sha256'} and render['path']==str(folder/'root-manual-completion/render-receipt.json'), 'Actual root render receipt required'
    render_raw=private(C,render['path'],folder,128*1024,'Actual root tool render receipt');assert hashlib.sha256(render_raw).hexdigest()==render['sha256'], 'Actual root render receipt changed'
    receipt=json.loads(render_raw);assert receipt['kind']=='root_direct_scoped_render' and receipt['runId']==RUN and receipt['exitCode']==0 and receipt['modelProducerWorkers']==receipt['newGrantSeconds']==0 and receipt['qualityApproval'] is False and receipt['independentApproval'] is False and receipt['publicationAuthorized'] is False and receipt['durationFrames']==795 and receipt['videoSha256']==delivery['sha256'] and receipt['videoBytes']==delivery['bytes'], 'Actual root render receipt does not bind current scoped bytes or claims approval'
    assert stamp(v['startedAt'])<=stamp(receipt['startedAt'])<stamp(receipt['finishedAt'])<=stamp(v['finishedAt']), 'Actual root render clocks differ'
    assert stamp(run['updatedAt'])<=stamp(v['startedAt'])<stamp(v['finishedAt'])<=stamp(request['requestedAt']), 'Root completion must follow genuine normal-return capacity hold'
    return v

def context(C,run,request,folder):
    B=boundary(C);P=parent(C);project=C.WORK/PROJECT
    assert set(request)==KEYS and type(request['schemaVersion']) is int and request['schemaVersion']==1 and request['kind']=='revolution_manual_scope_review' and request['authorized'] is True, 'Review-only schema differs'
    assert run['id']==request['runId']==RUN and run['projectPath']==request['projectPath']==str(project) and request['exactUserInstruction']==INSTRUCTION and run['status']=='BLOCKED' and run.get('producerPhaseActive') is False and run['videoSha256']==P.FAILED_SHA, 'Exact idle manual-review identity/authority differs'
    assert type(request['maximumReviews']) is int and request['maximumReviews']==1 and type(request['maximumReviewSeconds']) is int and request['maximumReviewSeconds']==616, 'Only unused616-second review once admitted'
    assert all(type(request[k]) is int and request[k]==0 for k in ('producerWorkers','newProductionAttempts','newRepairAttempts','newGrantSeconds')) and request['allowPublication'] is False and request['qualityExceptionUsed'] is False, 'Review-only handoff cannot add worker/attempt/grant/publication'
    assert not any(run.get(k) for k in P.CONFLICTS) and not any(r.get('status') in {'PRODUCING','REVIEWING'} or r.get('producerPhaseActive') is True for r in C.runs()), 'Another canonical worker/recovery owns project'
    assert not any(r.get('id')==RUN or r.get('projectPath')==str(project) for r in C.publications()) and not any((project/'publish').glob('*')) and not(folder/'facebook-stories').exists() and not any(folder.glob('*archive*')), 'Publication/archive evidence exists'
    audit,previous_request=preserved(C,run,request,folder)
    assert stamp(run['updatedAt'])<=stamp(request['requestedAt'])<=C.NOW()<stamp(request['expiresAt'])<=stamp(previous_request['expiresAt']) and stamp(request['expiresAt'])<=stamp(request['requestedAt'])+timedelta(hours=2) and stamp(request['expiresAt']).tzinfo is not None, 'Review-only cannot extend original request expiry'
    assert request['authorizationSha256']==previous_request['authorizationSha256']==C.sha(C.ROOT/'config/authorization.json') and request['settingsSha256']==previous_request['settingsSha256']==C.sha(C.ROOT/'config/settings.json'), 'Standing review authority/runtime settings changed'
    binding=run['productionRequest'];assert request['productionRequest']==binding==previous_request['productionRequest'], 'Original production authority changed'
    _,queue=C._production_requests();saved=next((q for q in queue['requests'] if q['id']==binding['id']),None)
    assert saved and saved['status']=='BLOCKED' and all(saved.get(k)==v for k,v in binding.items()), 'Original queue binding changed'
    assert hashlib.sha256(private(C,binding['briefPath'],C.ROOT/'requests',32*1024,'Original approved brief')).hexdigest()==binding['briefSha256'], 'Original brief changed'
    assert run['failure']=='Boundary completion producer incomplete' and run['producerPhase']['phase']=='revolution_boundary_completion_worker' and run['producerPhase']['workerGrantSeconds']==1057, 'Actual normal-return capacity-held boundary differs'
    result=C.read(folder/(BOUNDARY+'-result.json'));assert result['status']=='BLOCKED' and result['videoSha256']==result['videoPath']=='' and result['durationSeconds']==0 and len(result['blockedReasons'])==1 and result['blockedReasons'][0].startswith('CAPACITY_HOLD:'), 'Review-only handoff requires actual unrendered capacity hold'
    assert C.sha(project/'public/audio/final-mix.m4a')==C.read(project/'qa/scope-500ms-capacity-hold-20261011.json')['retainedScopedInputs']['correctedMixSha256'], 'Root manual handoff changed the actual retained500ms scoped mix'
    B.validate_changes(C,project,audit);evidence,delivery=handoff(C,project)
    assert evidence==request['handoffEvidenceSha256'] and delivery['title']==run['title'], 'Root current producer evidence or identity differs'
    completion=ledger(C,request,run,folder,evidence,delivery);C._check_requested_artist(run,project)
    return project,audit,evidence,delivery,completion

def coordinator(C):
    return {str(p):C.sha(p)for p in (Path(C.__file__).resolve(),Path(__file__).resolve(),Path(boundary(C).__file__).resolve(),Path(parent(C).__file__).resolve(),C.ROOT/'production/validate.py')}

def request_review(C,rid,path):
    P=parent(C);cfg=C.assert_enabled();expected=C.ROOT/'state/revolution-manual-scope-review-requests'/f'{RUN}.json';folder=C.ROOT/'runs'/RUN
    assert rid==RUN and path and Path(path)==expected and cfg['maxReviewMinutes']==20, 'Registered exact review-only request required'
    with contextlib.ExitStack()as locks:
        for name in ('producer','publisher','archive','maintenance'):assert locks.enter_context(C.lock(name)), 'Existing '+name+' owns manual review admission'
        raw=private(C,expected,expected.parent,4*1024**2,'Manual review request');request=json.loads(raw);run_raw=private(C,folder/'run.json',folder,512*1024,'Normally capacity-held run');run=json.loads(run_raw)
        assert hashlib.sha256(run_raw).hexdigest()==request['runSha256'], 'Actual capacity-held run changed'
        assert not any(run.get(k) for k in ('revolutionManualReviewRequest','revolutionManualReviewRequested','revolutionManualReviewReservation')) and not any(folder.glob(PREFIX+'*')) and not any(folder.glob('reviewer-'+PREFIX+'*')), 'Review-only allowance already bound or consumed'
        project,boundary_audit,evidence,delivery,completion=context(C,run,request,folder)
        C._blocked_project_process_snapshot(project,run);P.storage(C,project,folder,cfg,2*1024**2)
        audit={'schemaVersion':1,'kind':'revolution_manual_scope_review_audit','runId':RUN,'at':C.NOW().isoformat(),'originalRun':run,'requestSha256':hashlib.sha256(raw).hexdigest(),'originalRunSha256':request['runSha256'],'historicalRecordsSha256':request['historicalRecordsSha256'],'handoffEvidenceSha256':evidence,'projectEvidenceSha256':P.inventory(project)[0],'manualCompletionLedger':completion,'videoSha256':delivery['sha256'],'coordinatorSha256':coordinator(C),'producerWorkers':0,'maximumReviewSeconds':616,'newGrantSeconds':0,'qualityExceptionUsed':False,'publicationAuthorized':False}
        assert (folder/'run.json').read_bytes()==run_raw and expected.read_bytes()==raw and handoff(C,project)[0]==evidence and records(C,folder)==request['historicalRecordsSha256'], 'Manual review changed during admission'
        audit_path=folder/(PREFIX+'-request-audit.json');digest=P.exclusive(audit_path,audit)
        run.update(revolutionManualReviewRequest={'requestPath':str(expected),'requestSha256':audit['requestSha256'],'auditPath':str(audit_path),'auditSha256':digest},revolutionManualReviewRequested=True);C.put(run)
        return {'status':'REVOLUTION_MANUAL_REVIEW_PENDING','runId':RUN,'producerWorkers':0,'reviewerStarted':False,'maximumReviewSeconds':616,'publicationAuthorized':False}

def review_locked(C,rid,cfg):
    P=parent(C);B=boundary(C);assert rid==RUN and cfg['maxReviewMinutes']==20 and re.fullmatch(r'[a-f0-9]{32}',os.environ.get('INVOCATION_ID','')), 'Manual review needs canonical service only'
    folder=C.ROOT/'runs'/RUN;run=C.read(folder/'run.json');marker=run['revolutionManualReviewRequest'];expected=C.ROOT/'state/revolution-manual-scope-review-requests'/f'{RUN}.json';audit_path=folder/(PREFIX+'-request-audit.json')
    assert run.get('revolutionManualReviewRequested') is True and not run.get('revolutionManualReviewReservation'), 'Review-only request not pending or already consumed'
    with contextlib.ExitStack()as locks:
        for name in ('publisher','archive','maintenance'):assert locks.enter_context(C.lock(name)), 'Existing '+name+' owns manual review'
        assert marker['requestPath']==str(expected) and marker['auditPath']==str(audit_path), 'Manual review marker paths differ'
        raw=private(C,expected,expected.parent,4*1024**2,'Pending manual review request');ar=private(C,audit_path,folder,4*1024**2,'Pending manual review audit');request,audit=json.loads(raw),json.loads(ar)
        assert hashlib.sha256(raw).hexdigest()==marker['requestSha256']==audit['requestSha256'] and hashlib.sha256(ar).hexdigest()==marker['auditSha256'] and audit['coordinatorSha256']==coordinator(C), 'Manual review request/audit/runtime changed'
        ignored={'updatedAt','revolutionManualReviewRequest','revolutionManualReviewRequested','revolutionManualReviewHoldReason'};original=audit['originalRun']
        assert {k:v for k,v in run.items() if k not in ignored}=={k:v for k,v in original.items() if k!='updatedAt'}, 'Pending manual-review original run changed'
        project,boundary_audit,evidence,delivery,completion=context(C,original,request,folder)
        assert P.inventory(project)[0]==audit['projectEvidenceSha256'] and evidence==audit['handoffEvidenceSha256'] and completion==audit['manualCompletionLedger'] and delivery['sha256']==audit['videoSha256'], 'Audited genuine handoff changed'
        C._blocked_project_process_snapshot(project,run);P.storage(C,project,folder,cfg,2*1024**2)
        reservation={'reservedAt':C.NOW().isoformat(),'videoSha256':delivery['sha256'],'maximumReviewSeconds':616,'producerWorkers':0,'newProductionAttempts':0,'newRepairAttempts':0,'newGrantSeconds':0,'publicationAuthorized':False,'qualityExceptionUsed':False,'priorReservationSha256':request['priorReservationSha256']}
        run.update(status='REVIEWING',revolutionManualReviewRequested=False,revolutionManualReviewReservation=reservation);C.put(run)
        try:
            C.review_project(run,dict(cfg,maxReviewMinutes=616/60),review_label=PREFIX)
            phase=C.read(folder/'run.json');assert {k:v for k,v in phase.items() if k not in {'updatedAt','producerPhase','producerPhaseActive'}}=={k:v for k,v in run.items() if k not in {'updatedAt','producerPhase','producerPhaseActive'}}, 'Reviewer changed canonical run/reservations'
            p=phase['producerPhase'];assert phase.get('producerPhaseActive') is True and p['runId']==RUN and p['phase']=='revolution_manual_scope_review' and p['runStatus']=='REVIEWING' and p['workerGrantSeconds']==616 and p['invocationId']==os.environ['INVOCATION_ID'] and p['serviceMainPID']==os.getpid() and stamp(reservation['reservedAt'])<=stamp(p['phaseStartedAt'])<=C.NOW(), 'Genuine canonical616-second review phase differs'
            assert C.sha(expected)==marker['requestSha256'] and C.sha(audit_path)==marker['auditSha256'] and coordinator(C)==audit['coordinatorSha256'] and C.sha(C.ROOT/'config/authorization.json')==request['authorizationSha256'] and C.sha(C.ROOT/'config/settings.json')==request['settingsSha256'] and C.NOW()<stamp(request['expiresAt']), 'Review runtime/request/authority changed or expired'
            preserved(C,run,request,folder);B.validate_changes(C,project,boundary_audit,after_review=True)
            current_review,gate=C.read(project/'qa/production-review.json'),C.read(project/'qa/autopilot-gate.json');assert current_review['status']=='PASS' and gate['status']=='READY_TO_PUBLISH' and current_review['videoSha256']==gate['videoSha256']==delivery['sha256'], 'Review-only handoff failed genuine independent review/full gate'
            refreshed=handoff(C,project)[0];ignored={str(project/'qa'/n)for n in ('production-review.json','autopilot-gate.json')}
            assert {p:h for p,h in refreshed.items() if p not in ignored}=={p:h for p,h in evidence.items() if p not in ignored}, 'Actual producer evidence changed during review'
            inventory=P.inventory(project)[0];assert {p:h for p,h in inventory.items() if p not in ignored}=={p:h for p,h in audit['projectEvidenceSha256'].items() if p not in ignored}, 'Root completed project or new helper bytes changed during review'
            assert ledger(C,request,original,folder,evidence,delivery)==completion, 'Root completion ledger changed during review'
            _,queue=C._production_requests();binding=run['productionRequest'];saved=next((q for q in queue['requests'] if q['id']==binding['id']),None);assert saved and saved['status']=='BLOCKED' and all(saved.get(k)==v for k,v in binding.items()), 'Original bound production queue changed'
            P.storage(C,project,folder,cfg);reservation.update(finishedAt=C.NOW().isoformat(),outcome='ready',reviewSha256=C.sha(project/'qa/production-review.json'),gateSha256=C.sha(project/'qa/autopilot-gate.json'))
            run.update(status='READY',readyAt=C.NOW().isoformat(),videoSha256=delivery['sha256'],title=delivery['title']);run.pop('failure',None);C.put(run);C._finish_production_request(run)
        except Exception as error:
            C._adopt_producer_phase(run);reservation.update(finishedAt=C.NOW().isoformat(),outcome='failed');run.update(status='BLOCKED',failure=C.failure_text(error));C.put(run);C._finish_production_request(run)
            C.notify(PREFIX+'-held','attention','The one review-only scope handoff remains held: '+run['failure'],reports=[str(folder/'run.json')])
    return run

def hold(C,rid,error):
    run=C.read(C.ROOT/'runs'/rid/'run.json')
    if run.get('status')=='BLOCKED' and run.get('revolutionManualReviewRequested') is True:run['revolutionManualReviewHoldReason']=C.failure_text(error);C.put(run)
    return {'status':'REVOLUTION_MANUAL_REVIEW_HELD','runId':rid,'reviewerStarted':False,'reason':C.failure_text(error)}

def active(C,run,phase,now,cfg):
    try:
        failed_reservations(run);p=run['producerPhase'];r=run['revolutionManualReviewReservation']
        if run['status']!='REVIEWING' or run.get('producerPhaseActive') is not True or p!=phase or p['runId']!=RUN or p['phase']!='revolution_manual_scope_review' or p['runStatus']!='REVIEWING' or r.get('finishedAt'):return False
        if cfg['maxReviewMinutes']!=20 or p['workerGrantSeconds']!=616 or r['maximumReviewSeconds']!=616 or any(type(r[k]) is not int or r[k]!=0 for k in ('producerWorkers','newProductionAttempts','newRepairAttempts','newGrantSeconds')) or r['publicationAuthorized'] is not False or r['qualityExceptionUsed'] is not False:return False
        if not re.fullmatch(r'[a-f0-9]{32}',p['invocationId']) or type(p['serviceMainPID']) is not int or p['serviceMainPID']<=0 or prior_digests(C,run)!=r['priorReservationSha256']:return False
        return stamp(r['reservedAt'])<=stamp(p['phaseStartedAt'])<=now<stamp(p['phaseStartedAt'])+timedelta(seconds=616)
    except (KeyError,TypeError,ValueError,AssertionError,OverflowError):return False
