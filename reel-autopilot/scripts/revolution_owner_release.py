"""Exact 795-frame owner-requested review bypass, never an independent PASS.
Pure evidence/approval construction only; canonical owner-post owns publication.
"""
from __future__ import annotations
import hashlib, json, re
from datetime import datetime, timezone
from pathlib import Path
RUN='20261011T085734Z'
PROJECT='remotion-auto-beatles-revolution-live-vocal-20261011T085734Z'
VIDEO='63fb04453a3f7ca3c074d3cef94a3bd0a85d89567c5094234afe1585646efc4e'
PRIOR_VIDEO='d9223f1bfa51dc2c4d55cd327fdf9eddd6656e08abee88917a3e4d2e6ba997bb'
INSTRUCTION='Fuck the review post it'
EXCEPTION='OWNER_REQUESTED_REVIEW_BYPASS'
STATUS='CANCELLED_BY_OWNER'
CONTEXT='state/revolution-owner-post-context-20261011/owner-context.json'
GATE='state/revolution-owner-post-context-20261011/original-objective-gate.json'
GATE_SHA='167a68f3569e9f7c4e6aea02281324e0eb995ce45a0c1c3644ac0c1ff48d43cd'
STOPPED_RUN_SHA='9467ece09e03e5ae34e9f64bdb648d5b058dc11704c7044dfe9175a1257ecd32'
REVIEW_SHA='3bea8be547616922c7c67f2c2cb94721c5e14d39ec85097a09a4c6ba570728ac'
AUDIT_SHA='1d5bcc456852cfaf8dcd6e4dbc98295f6bd5ed6dd10e5bce6bb89f932e1491a2'
LEDGER_SHA='5455b49618a1c429a9a3152db4121150846f141f77e0427543ff2f04a7e6deb3'
LOG_SHA='0c2c336251faa0605ab9a77601e035f501c8ddcc61bedf9c235bc8717f48f845'
PROMPT_SHA='735d9e8e49a66434f83b9c1acbe7c2fb63dead5df5ace0a1beffd206ac78bef6'
PRIOR_RUNTIME={
 'scripts/control.py':'c40a790e5e6097ba645ad1f89132d7d918cefd501b6fee4ce23ad320d2ce06a3',
 'production/validate.py':'5f3072296815e56ebb4b9a9a98de6ed9e8e15571bcbd30809ed5ace614d18515',
 'scripts/publisher.py':'34c689e19557c6b3ccaf89a9f9a1ff8133e403294f7cfb17f7c40d8ac8ce0960',
 'scripts/revolution_manual_review.py':'1c3fea8a5c2009d14f815bcd8be052aed4a0e3a11b91239ccc748af1b54e4ead',
 'scripts/revolution_boundary_completion.py':'33008421bd00aea958fa47e824851ddab8bf8702605fd4333d393790e7b36b11',
 'scripts/revolution_post_review_correction.py':'143a2fb0694168a151b4205247dd85450285b526884c3c9a389cc1b8346097c6'}
ACCEPTED_CONTEXT='Owner explicitly requested cancelling independent review and posting this exact 795-frame cut. The interrupted reviewer raised a possible early native-phrase tail/end-clip issue; this review concern is accepted for this cut, not claimed resolved by listening. The prior d922 independent review remains BLOCKED; the current 63fb review was cancelled before completion. No independent approval is claimed.'
def encoded(v):return (json.dumps(v,indent=2,ensure_ascii=False)+'\n').encode()
def stamp(v):
 t=datetime.fromisoformat(v.replace('Z','+00:00'));assert t.tzinfo is not None,'Zoned owner timestamp required';return t

def expected_errors(project):
 p=Path(project)
 return [
 {'code':'INDEPENDENT_REVIEW','detail':'Independent review missing, stale or blocked'},
 {'code':'REVIEW_ISSUES','detail':'Review has unresolved issues'},
 *[{'code':'REVIEW_ARTIFACT_HASH','detail':str(p/'qa'/n)} for n in ('final-contact.jpg','inspect-opening.jpg','inspect-middle.jpg')],
 *[{'code':'REVIEW_EVIDENCE_CHANGED','detail':str(p/n)} for n in ('qa/source-audit.json','qa/speech-verification.json','qa/caption-layout.json','output/post-draft.json')]]

def ensure_errors(actual,project):
 assert actual==expected_errors(project),'Owner exception cannot waive any new, missing or objective gate failure'

def stopped(run):
 assert run['id']==RUN and run['status']=='BLOCKED' and run.get('producerPhaseActive') is False and run['videoSha256']==PRIOR_VIDEO,'Exact inactive stopped run required'
 assert not any(run.get(k) for k in ('publishStartedAt','receipt','ownerPublication','revolutionManualReviewRequested')),'Already reserved or still pending owner cut'
 r=run['revolutionManualReviewReservation'];p=run['producerPhase'];e=run['producerServiceExit']
 assert r['videoSha256']==VIDEO and r['outcome']=='service_failed' and r.get('finishedAt') and r['serviceResult']=='signal' and r['maximumReviewSeconds']==616,'Original review reservation must remain consumed'
 assert all(type(r[k]) is int and r[k]==0 for k in ('producerWorkers','newProductionAttempts','newRepairAttempts','newGrantSeconds')) and r['publicationAuthorized'] is False and r['qualityExceptionUsed'] is False,'No extra worker, attempt or grant admitted'
 assert p['phase']=='revolution_manual_scope_review' and p['workerGrantSeconds']==616 and p['runStatus']=='REVIEWING' and p['runId']==RUN,'Actual interrupted review phase differs'
 assert e['workerStopped'] is True and e['serviceResult']=='signal' and e['exitCode']=='killed' and e['exitStatus']=='TERM' and all(e.get(k)==v for k,v in p.items()),'Actual TERM service exit required'
 assert stamp(p['phaseStartedAt'])<stamp(e['recordedAt'])<=stamp(r['finishedAt'])<=stamp(run['updatedAt']),'Stopped review clocks differ'

def snapshot(C,V):
 """Read and strictly validate the frozen genuine handoff; no state writes."""
 M=C._revolution_manual_review_module();B=M.boundary(C);P=M.parent(C);folder=C.ROOT/'runs'/RUN;project=C.WORK/PROJECT
 run,run_hash=V._owner_file(folder/'run.json',C.WORK,max_bytes=512*1024)
 assert run_hash==STOPPED_RUN_SHA and run['projectPath']==str(project),'Exact actual stopped run bytes required'
 stopped(run);M.failed_reservations(run)
 marker=run['revolutionManualReviewRequest'];audit_path=folder/'revolution-manual-scope-review-request-audit.json';request_path=C.ROOT/'state/revolution-manual-scope-review-requests'/f'{RUN}.json'
 assert marker['requestPath']==str(request_path) and marker['auditPath']==str(audit_path),'Original manual review paths differ'
 audit,audit_hash=V._owner_file(audit_path,C.WORK,max_bytes=4*1024**2,mode=0o600);request,request_hash=V._owner_file(request_path,C.WORK,max_bytes=4*1024**2,mode=0o600)
 assert audit_hash==AUDIT_SHA==marker['auditSha256'] and request_hash==marker['requestSha256']==audit['requestSha256'],'Actual manual review request/audit changed'
 assert run['revolutionManualReviewReservation']['priorReservationSha256']==M.prior_digests(C,run),'Consumed producer histories changed'
 boundary_audit,_=M.preserved(C,run,request,folder);B.validate_changes(C,project,boundary_audit)
 evidence,delivery=M.handoff(C,project);inventory=P.inventory(project)[0]
 assert len(evidence)==714 and evidence==audit['handoffEvidenceSha256'] and inventory==audit['projectEvidenceSha256'],'Genuine full producer handoff or project bytes changed'
 assert delivery['sha256']==VIDEO and delivery['durationSeconds']==26.5 and delivery['bytes']==24357433,'Exact 795-frame rendered bytes required'
 completion=M.ledger(C,request,audit['originalRun'],folder,evidence,delivery)
 assert C.sha(folder/'revolution-root-manual-scope-completion.json')==LEDGER_SHA,'Actual root completion ledger changed'
 review,review_hash=V._owner_file(project/'qa/production-review.json',C.WORK,max_bytes=512*1024)
 assert review_hash==REVIEW_SHA and review['status']=='BLOCKED' and review['videoSha256']==PRIOR_VIDEO,'Historical blocked independent review must stay unchanged'
 history=M.records(C,folder)
 for path,digest in ((audit_path,AUDIT_SHA),(request_path,request_hash),(folder/'revolution-root-manual-scope-completion.json',LEDGER_SHA),(folder/'reviewer-revolution-manual-scope-review.log',LOG_SHA),(folder/'reviewer-revolution-manual-scope-review-prompt.md',PROMPT_SHA)):
  actual=V._owner_file(path,C.WORK);assert actual==digest,'Actual failed/cancelled review evidence changed';history[str(path)]=actual
 assert not (folder/'reviewer-revolution-manual-scope-review-result.json').exists(),'Cancelled review may not acquire a fabricated completed result'
 original,gate_hash=V._owner_file(C.ROOT/GATE,C.WORK,max_bytes=4*1024**2,mode=0o600)
 assert gate_hash==GATE_SHA and original['videoSha256']==VIDEO and original['status']=='BLOCKED','Actual objective gate context differs'
 ensure_errors(original['blockedReasons'],project)
 snapshots={}
 for rel,digest in PRIOR_RUNTIME.items():
  q=C.ROOT/'docs/revolution-owner-review-bypass-prior-runtime-20261011'/(Path(rel).name+'.original')
  assert V._owner_file(q,C.WORK,mode=0o600)==digest,'Actual pre-bypass runtime snapshot changed'
  snapshots[str(q)]=digest
 runtime={str(C.ROOT/rel):C.sha(C.ROOT/rel)for rel in PRIOR_RUNTIME};runtime[str(Path(__file__).resolve())]=C.sha(Path(__file__).resolve())
 return {'schemaVersion':1,'kind':'exact_owner_cancelled_review_context','runId':RUN,'projectPath':str(project),'videoSha256':VIDEO,'priorVideoSha256':PRIOR_VIDEO,'stoppedRunSha256':run_hash,'stoppedProducerPhase':run['producerPhase'],'actualServiceExit':run['producerServiceExit'],'consumedManualReviewReservation':run['revolutionManualReviewReservation'],'priorReservationSha256':M.prior_digests(C,run),'historicalRecordsSha256':history,'producerHandoffEvidenceSha256':evidence,'projectEvidenceSha256':inventory,'rootManualCompletionLedgerSha256':LEDGER_SHA,'originalObjectiveGateSha256':gate_hash,'priorRuntimeSnapshotsSha256':snapshots,'currentRuntimeSha256':runtime,'currentReviewStatus':STATUS,'historicalBlockedReviewStatus':'BLOCKED','acceptedReviewContext':ACCEPTED_CONTEXT,'newProducerWorkers':0,'newReviews':0,'newGrants':0,'independentApprovalClaimed':False},delivery

def build_approval(C,V,authorized_at):
 """Return approval/context for the caller to write once at registered0600 paths."""
 context,delivery=snapshot(C,V);project=C.WORK/PROJECT;context_path=C.ROOT/CONTEXT
 return {'schemaVersion':1,'authorized':True,'kind':'owner_directed_review_bypass_release','runId':RUN,'projectPath':str(project),'authorizedBy':V.OWNER_THREAD,'userInstruction':INSTRUCTION,'authorizedAt':authorized_at,'publishNow':True,'platforms':['facebook','youtube'],'facebookStories':True,'maximumNewUploadsPerPlatform':1,'modifyExistingUploads':False,'acceptedExceptionCode':EXCEPTION,'perceptualListeningClaimed':False,'independentApprovalClaimed':False,'currentReviewStatus':STATUS,'historicalBlockedReviewStatus':'BLOCKED','acceptedReviewContext':ACCEPTED_CONTEXT,'requiredUploadCountry':'US','requiredExitIp':'23.27.60.34','directFallbackAllowed':False,'facebookSchedulingAllowed':False,'standingAuthorizationSha256':C.sha(C.ROOT/'config/authorization.json'),'videoSha256':VIDEO,'priorVideoSha256':PRIOR_VIDEO,'deliverySha256':C.sha(project/'delivery.json'),'independentReviewSha256':REVIEW_SHA,'coverSha256':C.sha(project/delivery['cover']),'postDraftSha256':C.sha(project/delivery['draftMetadata']),'contextPath':str(context_path),'contextSha256':hashlib.sha256(encoded(context)).hexdigest()},context

def validate(C,V,result,approval,approval_path,approval_hash):
 project=C.WORK/PROJECT;context_path=C.ROOT/CONTEXT
 approved=stamp(approval['authorizedAt']);age=(datetime.now(timezone.utc)-approved).total_seconds()
 assert 0<=age<=86400 and stamp(C.read(C.ROOT/'runs'/RUN/'run.json')['updatedAt'])<=approved,'Exact owner approval future-dated, expired or predates stopped review'
 expected,context=build_approval(C,V,approval['authorizedAt']);assert approval==expected,'Exact owner approval scope or evidence differs'
 assert Path(approval_path)==C.ROOT/'state/owner-publication-approvals'/f'{RUN}.json','Registered exact owner approval required'
 saved,context_hash=V._owner_file(context_path,C.WORK,max_bytes=4*1024**2,mode=0o600)
 assert saved==context and context_hash==approval['contextSha256'],'Protected owner context changed'
 standing=V._owner_file(C.ROOT/'config/authorization.json',C.WORK,max_bytes=131072)[0]
 assert all(standing.get(k)==v for k,v in V.OWNER_ACCOUNT_SCOPE.items()) and standing['requiredExitIp']=='23.27.60.34','Standing publication account/US route differs'
 ensure_errors(result['blockedReasons'],project)
 result['blockedReasons']=[];result['status']='READY_TO_PUBLISH';result['publication']['mode']='explicit_owner_immediate'
 result['ownerApproval']={'path':str(approval_path),'sha256':approval_hash,'runId':RUN,'userInstruction':INSTRUCTION,'exceptionCode':EXCEPTION,'independentReviewStatus':STATUS,'currentReviewStatus':STATUS,'historicalBlockedReviewStatus':'BLOCKED','perceptualListeningClaimed':False,'independentApprovalClaimed':False,'priorVideoSha256':PRIOR_VIDEO,'adoptedVideoSha256':VIDEO,'contextPath':str(context_path),'contextSha256':context_hash,'acceptedReviewContext':ACCEPTED_CONTEXT}
 result['limitations'].append(ACCEPTED_CONTEXT)
 result['evidenceSha256'].update(context['producerHandoffEvidenceSha256']);result['evidenceSha256'].update(context['historicalRecordsSha256']);result['evidenceSha256'].update(context['priorRuntimeSnapshotsSha256']);result['evidenceSha256'].update(context['currentRuntimeSha256']);result['evidenceSha256'].update({str(context_path):context_hash,str(approval_path):approval_hash,str(C.ROOT/GATE):GATE_SHA})
 return result

def adopt(run,gate,approval,project):
 """Canonical controller calls only after objective gate and runtime pass."""
 owner=gate['ownerApproval'];stopped(run)
 assert run['projectPath']==str(project) and Path(project).name==PROJECT and gate['status']=='READY_TO_PUBLISH' and not gate['blockedReasons'],'Unready owner adoption'
 assert approval['runId']==owner['runId']==RUN and approval['userInstruction']==owner['userInstruction']==INSTRUCTION and approval['acceptedExceptionCode']==owner['exceptionCode']==EXCEPTION,'Exact one-cut owner authority differs'
 assert gate['videoSha256']==approval['videoSha256']==owner['adoptedVideoSha256']==VIDEO and approval['priorVideoSha256']==owner['priorVideoSha256']==run['videoSha256']==PRIOR_VIDEO,'Exact owner adoption hashes differ'
 assert owner['independentReviewStatus']==STATUS and owner['historicalBlockedReviewStatus']=='BLOCKED' and owner['independentApprovalClaimed'] is False,'Owner adoption cannot claim completed review'
 run['ownerExportAdoption']={'priorVideoSha256':PRIOR_VIDEO,'videoSha256':VIDEO,'reason':EXCEPTION,'userInstruction':INSTRUCTION,'contextPath':owner['contextPath'],'contextSha256':owner['contextSha256'],'historicalBlockedReviewStatus':'BLOCKED','currentReviewStatus':STATUS,'independentApprovalClaimed':False}
 run['videoSha256']=VIDEO
