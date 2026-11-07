"""Offline review-only safety tests; no live state, media, workers or APIs."""
import copy, hashlib, importlib.util, json, os, tempfile, unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
A=Path(__file__).resolve().parents[1]
def load(name,p):
 s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
M=load('manual_revolution_test',A/'scripts/revolution_manual_review.py');B=load('manual_revolution_boundary_test',A/'scripts/revolution_boundary_completion.py')
NOW=datetime(2026,10,11,12,tzinfo=timezone.utc)
def stopped():
 r={'normalReturn':True,'interruptionClaimed':False,'newGrantSeconds':0,'publicationAuthorized':False,'qualityExceptionUsed':False,'reviewSeconds':616,'workerReturnedAt':'2026-10-11T11:36:47.562557+00:00','finishedAt':'2026-10-11T11:36:47.563941+00:00','outcome':'failed'}
 return {'id':M.RUN,'productionAttempt':1,'repairAttempts':1,'status':'BLOCKED','producerPhaseActive':False,'projectPath':'/work/'+M.PROJECT,'videoSha256':'failed','updatedAt':'2026-10-11T11:36:47.563959+00:00','revolutionCorrectionRequested':False,'revolutionBoundaryCompletionRequested':False,'remainingRevolutionCorrectionSeconds':0,'remainingRevolutionBoundaryCompletionSeconds':0,'revolutionCorrectionReservation':dict(r,workerSeconds=1231,budget={'remainingSecondReviewSeconds':616}),'revolutionBoundaryCompletionReservation':dict(r,workerSeconds=1057,budget={'remainingOriginalSecondReviewSeconds':616})}
class PriorTests(unittest.TestCase):
 def test_normal_consumed_reservations_admitted(self):M.failed_reservations(stopped())
 def reject(self,change):
  r=stopped();change(r)
  with self.assertRaises(AssertionError):M.failed_reservations(r)
 def test_parent_remaining_not_reset(self):self.reject(lambda r:r.update(remainingRevolutionCorrectionSeconds=1231))
 def test_child_remaining_not_reset(self):self.reject(lambda r:r.update(remainingRevolutionBoundaryCompletionSeconds=1057))
 def test_parent_finished_failure_not_reopened(self):self.reject(lambda r:r['revolutionCorrectionReservation'].pop('finishedAt'))
 def test_child_finished_failure_not_reopened(self):self.reject(lambda r:r['revolutionBoundaryCompletionReservation'].update(outcome='ready'))
 def test_attempt_reset_rejected(self):self.reject(lambda r:r.update(repairAttempts=0))
 def test_new_attempt_rejected(self):self.reject(lambda r:r.update(productionAttempt=2))
 def test_extra_review_grant_rejected(self):self.reject(lambda r:r['revolutionBoundaryCompletionReservation'].update(reviewSeconds=1200))
 def test_prior_review_handoff_rejected(self):self.reject(lambda r:r['revolutionBoundaryCompletionReservation'].update(videoSha256='exported'))
class ActiveTests(unittest.TestCase):
 def state(self):
  r=stopped();c=SimpleNamespace(_revolution_boundary_module=lambda:B);r.update(status='REVIEWING',producerPhaseActive=True)
  r['revolutionManualReviewReservation']={'reservedAt':(NOW-timedelta(seconds=10)).isoformat(),'maximumReviewSeconds':616,'producerWorkers':0,'newProductionAttempts':0,'newRepairAttempts':0,'newGrantSeconds':0,'publicationAuthorized':False,'qualityExceptionUsed':False,'priorReservationSha256':M.prior_digests(c,r)}
  r['producerPhase']={'runId':M.RUN,'phase':'revolution_manual_scope_review','runStatus':'REVIEWING','phaseStartedAt':r['revolutionManualReviewReservation']['reservedAt'],'workerGrantSeconds':616,'invocationId':'a'*32,'serviceMainPID':123};return c,r
 def test_only_current616_second_review_active(self):
  c,r=self.state();self.assertTrue(M.active(c,r,r['producerPhase'],NOW,{'maxReviewMinutes':20}))
 def reject(self,change):
  c,r=self.state();change(r);self.assertFalse(M.active(c,r,r['producerPhase'],NOW,{'maxReviewMinutes':20}))
 def test_full_review_grant_rejected(self):self.reject(lambda r:r['producerPhase'].update(workerGrantSeconds=1200))
 def test_producer_phase_rejected(self):self.reject(lambda r:r['producerPhase'].update(phase='revolution_boundary_completion_worker'))
 def test_any_new_producer_worker_rejected(self):self.reject(lambda r:r['revolutionManualReviewReservation'].update(producerWorkers=1))
 def test_finished_review_cannot_replay(self):self.reject(lambda r:r['revolutionManualReviewReservation'].update(finishedAt=NOW.isoformat()))
 def test_old_reservation_changed_rejected(self):self.reject(lambda r:r['revolutionCorrectionReservation'].update(workerReturnedAt='invented'))
 def test_deadline_cannot_renew(self):
  c,r=self.state();self.assertFalse(M.active(c,r,r['producerPhase'],NOW+timedelta(seconds=616),{'maxReviewMinutes':20}))
class LedgerTests(unittest.TestCase):
 def fixture(self):
  t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);folder=Path(t.name);root=folder/'root-manual-completion';root.mkdir();receipt=root/'render-receipt.json'
  value={'kind':'root_direct_scoped_render','runId':M.RUN,'startedAt':'2026-10-11T11:41:24+00:00','finishedAt':'2026-10-11T11:43:53+00:00','exitCode':0,'modelProducerWorkers':0,'newGrantSeconds':0,'qualityApproval':False,'independentApproval':False,'publicationAuthorized':False,'durationFrames':795,'videoSha256':'current','videoBytes':123}
  receipt.write_text(json.dumps(value));evidence={'/actual-qa':'hash'};completion={'schemaVersion':1,'kind':'revolution_root_manual_scope_completion','runId':M.RUN,'projectPath':'/work/'+M.PROJECT,'scope':B.SCOPE,'videoSha256':'current','handoffEvidenceSha256':evidence,'producerWorkers':0,'newProductionAttempts':0,'newRepairAttempts':0,'newGrantSeconds':0,'interruptionClaimed':False,'qualityExceptionUsed':False,'publicationAuthorized':False,'modelProducerWorkers':0,'remotionRenderProcesses':1,'rootRenderEvidence':{'path':str(receipt),'sha256':hashlib.sha256(receipt.read_bytes()).hexdigest()},'startedAt':'2026-10-11T11:40:00+00:00','finishedAt':'2026-10-11T11:59:00+00:00'}
  p=folder/'revolution-root-manual-scope-completion.json';p.write_text(json.dumps(completion));request={'manualCompletionEvidence':{'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()},'requestedAt':NOW.isoformat()};c=SimpleNamespace(WORK=Path('/work'),_revolution_boundary_module=lambda:B);return c,request,stopped(),folder,evidence,{'sha256':'current','bytes':123},completion,value
 def check(self,f):
  with patch.object(M,'private',side_effect=lambda C,p,*a:Path(p).read_bytes()):return M.ledger(*f[:6])
 def change_ledger(self,f,change):
  change(f[6]);p=Path(f[1]['manualCompletionEvidence']['path']);p.write_text(json.dumps(f[6]));f[1]['manualCompletionEvidence']['sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
 def test_tool_renderer_distinguished_from_model_workers(self):self.assertEqual(self.check(self.fixture())['remotionRenderProcesses'],1)
 def test_finished_before_capacity_hold_rejected(self):
  f=self.fixture();self.change_ledger(f,lambda v:v.update(startedAt='2026-10-11T11:30:00+00:00'))
  with self.assertRaises(AssertionError):self.check(f)
 def test_changed_endpoint_scope_rejected(self):
  f=self.fixture();self.change_ledger(f,lambda v:v.update(scope=dict(B.SCOPE,totalFrames=807)))
  with self.assertRaises(AssertionError):self.check(f)
 def test_fake_worker_grant_rejected(self):
  f=self.fixture();self.change_ledger(f,lambda v:v.update(newGrantSeconds=900))
  with self.assertRaises(AssertionError):self.check(f)
 def test_changed_current_export_rejected(self):
  f=self.fixture();self.change_ledger(f,lambda v:v.update(videoSha256='different'))
  with self.assertRaises(AssertionError):self.check(f)
 def test_stale_producer_evidence_rejected(self):
  f=self.fixture();self.change_ledger(f,lambda v:v.update(handoffEvidenceSha256={}))
  with self.assertRaises(AssertionError):self.check(f)
 def test_render_receipt_cannot_claim_independent_approval(self):
  f=self.fixture();f[7]['independentApproval']=True;p=Path(f[6]['rootRenderEvidence']['path']);p.write_text(json.dumps(f[7]));self.change_ledger(f,lambda v:v['rootRenderEvidence'].update(sha256=hashlib.sha256(p.read_bytes()).hexdigest()))
  with self.assertRaises(AssertionError):self.check(f)
 def test_render_receipt_current_bytes_must_match(self):
  f=self.fixture();f[7]['videoSha256']='different';p=Path(f[6]['rootRenderEvidence']['path']);p.write_text(json.dumps(f[7]));self.change_ledger(f,lambda v:v['rootRenderEvidence'].update(sha256=hashlib.sha256(p.read_bytes()).hexdigest()))
  with self.assertRaises(AssertionError):self.check(f)
class SchemaTests(unittest.TestCase):
 def request(self):
  v={k:None for k in M.KEYS};v.update(schemaVersion=1,kind='revolution_manual_scope_review',authorized=True,runId=M.RUN,projectPath='/work/'+M.PROJECT,exactUserInstruction='Post',maximumReviews=1,maximumReviewSeconds=616,producerWorkers=0,newProductionAttempts=0,newRepairAttempts=0,newGrantSeconds=0,allowPublication=False,qualityExceptionUsed=False);return v
 def reject(self,change):
  request=self.request();change(request);c=SimpleNamespace(WORK=Path('/work'),_revolution_boundary_module=lambda:B,_revolution_correction_module=lambda:SimpleNamespace(FAILED_SHA='failed'))
  with self.assertRaises(AssertionError):M.context(c,stopped(),request,Path('/run'))
 def test_review_schema_cannot_add_a_producer(self):self.reject(lambda r:r.update(producerWorkers=1))
 def test_review_schema_cannot_add1200_seconds(self):self.reject(lambda r:r.update(maximumReviewSeconds=1200))
 def test_review_schema_cannot_authorize_publishing(self):self.reject(lambda r:r.update(allowPublication=True))
 def test_review_schema_cannot_waive_quality(self):self.reject(lambda r:r.update(qualityExceptionUsed=True))
 def test_review_schema_requires_exact_latest_userquote(self):self.reject(lambda r:r.update(exactUserInstruction='Post asap man'))
if __name__=='__main__':unittest.main()
