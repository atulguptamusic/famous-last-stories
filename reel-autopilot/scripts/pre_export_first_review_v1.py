"""Reconcile the normal READY repair handoff, then use its unstarted review.

Only the existing producer coordinator launches the first independent review.
No new render, producer, repair, attempt reset, or editorial approval is added.
"""
from contextlib import ExitStack
from datetime import datetime,timedelta
from pathlib import Path
import os,re

RID='20261020T201437Z'
NAME='remotion-auto-beatles-paul-other-grandfather-'+RID
VIDEO='bce10831ac26721f7d8576bafc64047360160a315814471f09d3ee47e154a39b'
OWNER='01a15ae4-2575-76d0-9acb-10ab8860e685'
def paths(C):return C.ROOT/'state/grandfather-first-review-reconciliation-20261021',C.ROOT/'runs'/RID,C.WORK/NAME
def exclusive(C,path,value):
    assert not path.exists()and not path.is_symlink(),'One-use reconciliation record already exists'
    C.write(path,value);os.chmod(path,0o600)
def intake(C):return C.module('fls_reconciled_pre_export_intake',C.ROOT/'scripts/pre_export_repair_intake_v1.py')
def snapshot(C):
    S,F,P=paths(C);run,P2,F2=C._unpublished_repair_run(RID)
    assert P2==P and F2==F and run.get('producerPhaseActive')is False
    assert run.get('repairAttempts')==1 and run.get('repairRequested')is False and run.get('failure')==''
    assert not run.get('preExportFirstReview')and not run.get('reviewHandoffReservation')
    assert not any(F.glob('reviewer*'))and not (P/'qa/production-review.json').exists()and not (P/'qa/autopilot-gate.json').exists(),'Independent review was already started'
    result=C.read(F/'repair-result.json');d=C.read(P/'delivery.json')
    assert result['status']==d['status']=='READY_FOR_REVIEW'and result['blockedReasons']==d['blockedReasons']==[]
    assert result['projectPath']==str(P)and result['videoSha256']==d['sha256']==C.sha(P/'output/reel.mp4')==VIDEO
    assert d['producerQAComplete']is True and d['published']is False
    I=intake(C);proof=I.check(C,run,P,F)
    changes=[]
    for f,h in proof['immutableInputsSha256'].items():
        if C.sha(f)!=h:changes.append(I.nonstory_refresh(C,P,f,h))
    assert {Path(r['file']).relative_to(P).as_posix()for r in changes}=={'research/novelty.json','research/novelty-coverage.json','tsconfig.json'}
    m=C.read(P/'qa/producer-evidence-manifest.json')
    assert m['status']=='PRODUCER_QA_COMPLETE'and m['finalVideoSha256']==VIDEO
    for section in ('current','historical'):
        for f,h in m.get(section,{}).items():assert (P/f).is_file()and C.sha(P/f)==h,'Producer manifest drift: '+f
    assert run['producerPhase']['phase']=='repair_worker'and run['producerPhase']['workerGrantSeconds']==2100
    C.REVIEW_ACTIVATION.validate_run(C.ROOT,C.settings(),run,C.NOW())
    return dict(originalRun=run,runSha256=C.sha(F/'run.json'),repairResultSha256=C.sha(F/'repair-result.json'),
        handoffEvidenceSha256=C._review_handoff_evidence(P),nonstoryChanges=changes,
        settingsSha256=C.sha(C.ROOT/'config/settings.json'),authorizationSha256=C.sha(C.ROOT/'config/authorization.json'),
        intakeHelperSha256=C.sha(C.ROOT/'scripts/pre_export_repair_intake_v1.py'))
def prepare(C):
    S,F,P=paths(C)
    with ExitStack()as stack:
        for n in('producer','publisher','archive','maintenance'):assert stack.enter_context(C.lock(n)),'Existing '+n+' is busy'
        value=snapshot(C);C._require_production_disk(C.settings(),P)
        request=dict(schemaVersion=1,kind='exact_completed_repair_first_review_reconciliation',runId=RID,
            requestedAt=C.NOW().isoformat(),expiresAt=(C.NOW()+timedelta(hours=4)).isoformat(),
            authorizedBy=OWNER,exactUserInstruction='Release man',snapshot=value,
            helperSha256=C.sha(Path(__file__)),firstReviewSeconds=1200,
            producerWorkersStarted=0,renderWorkersStarted=0,newRepairAttempts=0,
            originalInitialGrantReset=False,normalRepairReturn=True,interruptionClaimed=False,
            publicationAuthorized=False,qualityExceptionUsed=False)
        exclusive(C,S/'request.json',request)
        run=value['originalRun'];run['preExportFirstReviewRequested']=True;C.put(run)
        return dict(status='FIRST_INDEPENDENT_REVIEW_QUEUED',runId=RID,renderWorkersStarted=0)
def request(C):
    S,_,_=paths(C);p=S/'request.json'
    raw=C._owned_request_bytes(p,S,2*1024**2,'Exact first-review reconciliation')
    assert p.stat().st_mode&0o777==0o600 and p.stat().st_nlink==1
    r=C.read(p)
    assert r['runId']==RID and r['kind']=='exact_completed_repair_first_review_reconciliation'
    assert r['authorizedBy']==OWNER and r['exactUserInstruction']=='Release man'
    assert r['helperSha256']==C.sha(Path(__file__))and r['firstReviewSeconds']==1200
    assert r['producerWorkersStarted']==r['renderWorkersStarted']==r['newRepairAttempts']==0
    assert r['originalInitialGrantReset']is False and r['qualityExceptionUsed']is False and r['publicationAuthorized']is False
    assert datetime.fromisoformat(r['requestedAt'])<=C.NOW()<datetime.fromisoformat(r['expiresAt'])
    return r,C.sha(p)
def pending_project(C,records):
    S,_,P=paths(C)
    if not (S/'request.json').exists():return None
    run=next((r for r in records if r['id']==RID),None)
    if run and run.get('preExportFirstReview'):return None
    request(C)
    assert run and run['status']=='BLOCKED'and run.get('preExportFirstReviewRequested')is True
    return P
def consume_locked(C,c):
    S,F,P=paths(C)
    if not(S/'request.json').exists():return None
    run=C.read(F/'run.json')
    if run.get('preExportFirstReview'):return None
    with ExitStack()as stack:
        for n in('publisher','archive','maintenance'):assert stack.enter_context(C.lock(n)),'Existing '+n+' is busy'
        req,digest=request(C)
        assert run.get('preExportFirstReviewRequested')is True
        # The queued flag/update timestamp are the only changes since admission.
        saved=req['snapshot']['originalRun'];current=dict(run)
        current.pop('preExportFirstReviewRequested',None);current['updatedAt']=saved['updatedAt']
        assert current==saved,'Original repair outcome changed after reconciliation'
        assert C.sha(F/'repair-result.json')==req['snapshot']['repairResultSha256']
        assert C._review_handoff_evidence(P)==req['snapshot']['handoffEvidenceSha256']
        assert C.sha(C.ROOT/'scripts/pre_export_repair_intake_v1.py')==req['snapshot']['intakeHelperSha256']
        assert C.sha(C.ROOT/'config/settings.json')==req['snapshot']['settingsSha256']and C.sha(C.ROOT/'config/authorization.json')==req['snapshot']['authorizationSha256']
        intake(C).check(C,run,P,F);C._require_production_disk(c,P)
        assert re.fullmatch(r'[a-f0-9]{32}',os.environ.get('INVOCATION_ID','')),'Canonical producer service required'
        marker=dict(requestSha256=digest,reservedAt=C.NOW().isoformat(),firstReviewSeconds=1200,
            videoSha256=VIDEO,producerWorkersStarted=0,renderWorkersStarted=0,newRepairAttempts=0)
        exclusive(C,S/'reservation.json',marker)
        run.update(status='REVIEWING',videoSha256=VIDEO,preExportFirstReviewRequested=False,preExportFirstReview=marker);C.put(run)
    try:
        C.review_project(run,c)
        C._adopt_producer_phase(run)
        ignored={str(P/'qa/production-review.json'),str(P/'qa/autopilot-gate.json')}
        after=C._review_handoff_evidence(P)
        assert {f:h for f,h in after.items()if f not in ignored}=={f:h for f,h in req['snapshot']['handoffEvidenceSha256'].items()if f not in ignored},'Saved producer handoff changed during review'
        marker.update(finishedAt=C.NOW().isoformat(),outcome='READY')
        run.update(status='READY',readyAt=C.NOW().isoformat());run.pop('failure',None)
    except Exception as error:
        C._adopt_producer_phase(run);marker.update(finishedAt=C.NOW().isoformat(),outcome='HELD')
        run.update(status='BLOCKED',failure='First independent review held: '+C.failure_text(error))
    C.put(run);return run
def active(C,run,phase,now,c):
    try:
        m=run['preExportFirstReview'];p=run['producerPhase'];start=datetime.fromisoformat(p['phaseStartedAt'])
        return(run['id']==RID and run['status']=='REVIEWING'and run.get('producerPhaseActive')is True
            and p==phase and p['phase']=='independent_review'and p['runId']==RID
            and p['workerGrantSeconds']==m['firstReviewSeconds']==1200 and not m.get('finishedAt')
            and datetime.fromisoformat(m['reservedAt'])<=start<=now<start+timedelta(seconds=1200))
    except(KeyError,TypeError,ValueError):return False
