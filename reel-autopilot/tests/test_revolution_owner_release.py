"""Offline exact owner review exception guards; no worker or publication."""
import copy,importlib.util,tempfile,types,unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
A=Path(__file__).resolve().parents[1]
def load(name,p):
 s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
R=load('owner_release_unit',A/'scripts/revolution_owner_release.py')
P=load('owner_release_publisher_unit',A/'scripts/publisher.py')
class Guards(unittest.TestCase):
 def run_value(self):
  phase={'runId':R.RUN,'phase':'revolution_manual_scope_review','workerGrantSeconds':616.0,'runStatus':'REVIEWING','phaseStartedAt':'2026-10-11T12:05:57+00:00','invocationId':'a'*32,'serviceMainPID':1}
  return {'id':R.RUN,'projectPath':'/tmp/'+R.PROJECT,'status':'BLOCKED','producerPhaseActive':False,'videoSha256':R.PRIOR_VIDEO,'producerPhase':phase,'producerServiceExit':dict(phase,serviceResult='signal',exitCode='killed',exitStatus='TERM',recordedAt='2026-10-11T12:13:13+00:00',workerStopped=True),'updatedAt':'2026-10-11T12:13:15+00:00','revolutionManualReviewReservation':{'videoSha256':R.VIDEO,'outcome':'service_failed','finishedAt':'2026-10-11T12:13:14+00:00','serviceResult':'signal','maximumReviewSeconds':616,'producerWorkers':0,'newProductionAttempts':0,'newRepairAttempts':0,'newGrantSeconds':0,'publicationAuthorized':False,'qualityExceptionUsed':False}}
 def owner(self):return {'runId':R.RUN,'userInstruction':R.INSTRUCTION,'exceptionCode':R.EXCEPTION,'adoptedVideoSha256':R.VIDEO,'priorVideoSha256':R.PRIOR_VIDEO,'independentReviewStatus':R.STATUS,'historicalBlockedReviewStatus':'BLOCKED','independentApprovalClaimed':False,'contextPath':'/tmp/context.json','contextSha256':'a'*64}
 def gate(self):return {'status':'READY_TO_PUBLISH','blockedReasons':[],'videoSha256':R.VIDEO,'ownerApproval':self.owner()}
 def approval(self):return {'runId':R.RUN,'videoSha256':R.VIDEO,'priorVideoSha256':R.PRIOR_VIDEO,'userInstruction':R.INSTRUCTION,'acceptedExceptionCode':R.EXCEPTION}
 def test_exact_review_failures_only(self):R.ensure_errors(R.expected_errors('/tmp/p'),'/tmp/p')
 def test_objective_or_extra_review_failure_never_waived(self):
  for error in ({'code':'TECHNICAL','detail':'decode'},{'code':'STYLE_QA','detail':'crop'},{'code':'REVIEW_EVIDENCE_CHANGED','detail':'another'}):
   with self.subTest(error=error),self.assertRaises(AssertionError):R.ensure_errors(R.expected_errors('/tmp/p')+[error],'/tmp/p')
 def test_missing_or_retargeted_historical_review_failure_rejected(self):
  e=R.expected_errors('/tmp/p')
  for v in (e[:-1],R.expected_errors('/tmp/other'),list(reversed(e))):
   with self.assertRaises(AssertionError):R.ensure_errors(v,'/tmp/p')
 def test_exact_term_consumed_review_is_retained(self):
  r=self.run_value();before=copy.deepcopy(r);R.stopped(r);self.assertEqual(r,before)
 def test_active_replay_reserved_or_extra_grant_rejected(self):
  for change in ({'producerPhaseActive':True},{'status':'REVIEWING'},{'publishStartedAt':'once'},{'revolutionManualReviewRequested':True},{'videoSha256':R.VIDEO}):
   r=self.run_value();r.update(change)
   with self.assertRaises(AssertionError):R.stopped(r)
  for k,v in (('newGrantSeconds',616),('outcome','ready'),('publicationAuthorized',True),('maximumReviewSeconds',1200)):
   r=self.run_value();r['revolutionManualReviewReservation'][k]=v
   with self.assertRaises(AssertionError):R.stopped(r)
 def test_scope_adoption_records_old_hash_without_touching_history(self):
  r=self.run_value();prior=copy.deepcopy(r['revolutionManualReviewReservation']);R.adopt(r,self.gate(),self.approval(),Path(r['projectPath']));self.assertEqual(r['videoSha256'],R.VIDEO);self.assertEqual(r['ownerExportAdoption']['priorVideoSha256'],R.PRIOR_VIDEO);self.assertEqual(r['revolutionManualReviewReservation'],prior);self.assertIs(r['ownerExportAdoption']['independentApprovalClaimed'],False)
 def test_adoption_rejects_wrong_cut_quote_or_fake_review(self):
  for key,value in (('videoSha256','f'*64),('userInstruction','post'),('acceptedExceptionCode','AUDIO_PERCEPTION_UNAVAILABLE')):
   a=self.approval();a[key]=value;r=self.run_value();before=copy.deepcopy(r)
   with self.assertRaises(AssertionError):R.adopt(r,self.gate(),a,Path(r['projectPath']))
   self.assertEqual(r,before)
  g=self.gate();g['ownerApproval']['independentReviewStatus']='PASS'
  with self.assertRaises(AssertionError):R.adopt(self.run_value(),g,self.approval(),Path('/tmp')/R.PROJECT)
 def test_unready_objective_gate_cannot_adopt(self):
  g=self.gate();g['blockedReasons']=[{'code':'TECHNICAL'}]
  with self.assertRaises(AssertionError):R.adopt(self.run_value(),g,self.approval(),Path('/tmp')/R.PROJECT)
 def publication(self):return {'instruction':'owner_review_bypass_post','runId':R.RUN,'approvedSha256':R.VIDEO,'standingAuthorizationSha256':'b'*64,'originalInstruction':R.INSTRUCTION,'ownerApproval':'/tmp/a.json','ownerApprovalSha256':'c'*64,'exceptionCode':R.EXCEPTION,'independentReviewStatus':R.STATUS,'historicalBlockedReviewStatus':'BLOCKED','independentApprovalClaimed':False,'perceptualListeningClaimed':False}
 def test_publication_provenance_is_cancelled_not_pass_or_audio_hold(self):
  a=self.publication();before=copy.deepcopy(a);v=P.attempt_authorization(a,'d'*64);self.assertEqual(a,before);self.assertEqual(v['mode'],'explicit_owner_review_bypass');self.assertEqual(v['independentReviewStatus'],R.STATUS);self.assertEqual(v['historicalBlockedReviewStatus'],'BLOCKED');self.assertIs(v['independentApprovalClaimed'],False)
 def test_publication_provenance_no_cross_run_or_fake_pass(self):
  for key,value in (('runId','20261005T120000Z'),('approvedSha256','d'*64),('originalInstruction','post'),('independentReviewStatus','PASS'),('independentApprovalClaimed',True)):
   a=self.publication();a[key]=value
   with self.assertRaises(AssertionError):P.attempt_authorization(a,'d'*64)
 def test_protected_context_and_exact_scope_bindings(self):
  with tempfile.TemporaryDirectory()as d:
   w=Path(d);c=types.SimpleNamespace(WORK=w,ROOT=w/'reel-autopilot',sha=lambda p:'e'*64,read=lambda p:{'updatedAt':'2026-10-11T12:13:15+00:00'})
   context={'producerHandoffEvidenceSha256':{'/tmp/a':'a'*64},'historicalRecordsSha256':{'/tmp/history':'b'*64},'priorRuntimeSnapshotsSha256':{},'currentRuntimeSha256':{}}
   delivery={'cover':'output/cover.jpg','draftMetadata':'output/post-draft.json'}
   v=types.SimpleNamespace(OWNER_THREAD='owner',OWNER_ACCOUNT_SCOPE={'facebookPageId':'page'})
   at=datetime.now(timezone.utc).isoformat()
   with patch.object(R,'snapshot',return_value=(context,delivery)):
    approval,_=R.build_approval(c,v,at);ap=c.ROOT/'state/owner-publication-approvals'/f'{R.RUN}.json'
    v._owner_file=lambda p,*args,**kwargs:(context,approval['contextSha256'])if Path(p)==c.ROOT/R.CONTEXT else ({'facebookPageId':'page','requiredExitIp':'23.27.60.34'},'e'*64)
    result={'blockedReasons':R.expected_errors(c.WORK/R.PROJECT),'evidenceSha256':{},'publication':{},'limitations':[]}
    ready=R.validate(c,v,copy.deepcopy(result),approval,ap,'f'*64);self.assertEqual(ready['status'],'READY_TO_PUBLISH');self.assertEqual(ready['ownerApproval']['independentReviewStatus'],R.STATUS);self.assertNotIn(str(c.ROOT/'runs'/R.RUN/'run.json'),ready['evidenceSha256'])
    for key,value in (('userInstruction','post'),('contextSha256','0'*64),('videoSha256',R.PRIOR_VIDEO),('directFallbackAllowed',True),('currentReviewStatus','PASS')):
     a=copy.deepcopy(approval);a[key]=value
     with self.assertRaises(AssertionError):R.validate(c,v,copy.deepcopy(result),a,ap,'f'*64)
    with self.assertRaises(AssertionError):R.validate(c,v,copy.deepcopy(result),approval,ap.parent/'different.json','f'*64)
    v._owner_file=lambda *args,**kwargs:({'changed':True},approval['contextSha256'])
    with self.assertRaises(AssertionError):R.validate(c,v,copy.deepcopy(result),approval,ap,'f'*64)
if __name__=='__main__':unittest.main()

F=load('owner_release_controller_fixture',A/'tests/test_owner_post.py')
class CanonicalAdoption(F.OwnerPostTests):
 def test_exact_adoption_only_after_ready_gate_before_durable_one_upload(self):
  self.clock=datetime(2026,10,11,12,21,tzinfo=timezone.utc)
  run,project,approval=self.record(rid=R.RUN,project_basename=R.PROJECT)
  original=Guards().run_value();original.update(projectPath=str(project),title=run['title']);run.update(original);F.C.put(run)
  data=F.C.read(approval);data.update(videoSha256=R.VIDEO,priorVideoSha256=R.PRIOR_VIDEO,userInstruction=R.INSTRUCTION,acceptedExceptionCode=R.EXCEPTION);F.C.write(approval,data);approval.chmod(0o600)
  preserved=copy.deepcopy(run['revolutionManualReviewReservation']);events=[]
  def gate(*args):
   events.append('gate');g=Guards().gate();g['ownerApproval'].update(path=str(approval),sha256=F.C.sha(approval),acceptedReviewContext=R.ACCEPTED_CONTEXT,currentReviewStatus=R.STATUS);return g
  self.validator.side_effect=gate
  def runtime(p):
   events.append('runtime');self.assertEqual(self.saved(R.RUN)['videoSha256'],R.PRIOR_VIDEO);return {'status':'PASS'}
  self.runtime.side_effect=runtime
  def published(p,r):
   events.append('publisher');saved=self.saved(R.RUN);self.assertEqual(saved['videoSha256'],R.VIDEO);self.assertEqual(saved['status'],'PUBLISHING');self.assertEqual(saved['ownerPublication']['independentReviewStatus'],R.STATUS);self.assertEqual(saved['ownerExportAdoption']['priorVideoSha256'],R.PRIOR_VIDEO);self.assertEqual(saved['revolutionManualReviewReservation'],preserved);self.assertEqual(len(F.C.publications()),1);return {'status':'PUBLISHED_VERIFIED','facebook':'https://example.com/fb','youtube':'https://example.com/yt'}
  self.publisher.side_effect=published
  base_module=self.module
  def dispatch(name,path):
   if Path(path)==self.root/'scripts/revolution_owner_release.py':return R
   return base_module(name,path)
  with patch.object(F.C,'module',side_effect=dispatch),patch.object(F.C,'_pending_story',return_value=None):result=F.C.owner_post(R.RUN,approval)
  self.assertEqual(result['status'],'PUBLISHED_VERIFIED');self.assertEqual(events,['gate','runtime','publisher']);self.publisher.assert_called_once();self.assertEqual(F.C.read(project/'qa/production-review.json')['status'],'BLOCKED')
  with self.assertRaises(AssertionError):F.C.owner_post(R.RUN,approval)
  self.publisher.assert_called_once()
