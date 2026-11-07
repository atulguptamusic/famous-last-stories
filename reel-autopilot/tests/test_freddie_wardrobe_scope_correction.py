"""Offline scoped visual correction safety. No real rendering/services/uploads."""
from contextlib import ExitStack
from datetime import datetime,timedelta,timezone
import copy,hashlib,importlib.util,json,os,tempfile,types,unittest
from pathlib import Path
from unittest.mock import Mock,patch
BASE=Path(__file__).resolve().parents[1]
def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
S=load('freddie_wardrobe_tests_adapter',BASE/'scripts/freddie_wardrobe_scope_correction.py')
B=load('freddie_wardrobe_tests_base',BASE/'scripts/creative_repair_continuation.py')
C=load('freddie_wardrobe_tests_control',BASE/'scripts/control.py')
FIXTURE=BASE/'tests/fixtures/freddie-wardrobe-held-20261019'
GOLD={name:(FIXTURE/name).read_bytes()for name in S.MUTABLE_MAPS}

class WardrobeTests(unittest.TestCase):
 def setUp(self):
  self.stack=ExitStack();self.addCleanup(self.stack.close);self.work=Path(self.stack.enter_context(tempfile.TemporaryDirectory()));self.root=self.work/'reel-autopilot';self.folder=self.root/'runs'/S.RUN_ID;self.project=self.work/S.PROJECT;self.clock=datetime(2026,10,20,4,0,tzinfo=timezone.utc)
  for n,v in [('ROOT',self.root),('WORK',self.work),('NOW',lambda:self.clock)]:self.stack.enter_context(patch.object(C,n,v))
  self.cfg={'enabled':True,'model':'offline','reasoningEffort':'high','maxReviewMinutes':20,'maxDiskMBPerProject':350,'minFreeDiskMB':1500}
  self.stack.enter_context(patch.object(C,'assert_enabled',return_value=self.cfg));self.stack.enter_context(patch.object(C,'settings',return_value=self.cfg));self.stack.enter_context(patch.object(C.REVIEW_ACTIVATION,'validate_run'))
  self.stack.enter_context(patch.object(C,'_blocked_project_process_snapshot',return_value={'stoppedProducerAndProjectProcesses':True}));self.stack.enter_context(patch.object(C,'_require_production_disk'));self.stack.enter_context(patch.object(C,'_finish_production_request'));self.stack.enter_context(patch.object(C,'_check_requested_artist'));self.stack.enter_context(patch.object(C,'notify'))
  self.worker=self.stack.enter_context(patch.object(C,'worker',side_effect=AssertionError('No real worker')));self.review=self.stack.enter_context(patch.object(C,'review_project',side_effect=self.review_ready))
  self.stack.enter_context(patch.object(C,'publish',side_effect=AssertionError('No upload')));self.stack.enter_context(patch.dict(os.environ,{'INVOCATION_ID':'f'*32}))
  self.bytes(self.root/'scripts/correction.py',Path(S.__file__).read_bytes());self.stack.enter_context(patch.object(S,'__file__',str(self.root/'scripts/correction.py')));self.bytes(self.root/'scripts/control.py',b'fixture control');self.bytes(self.root/'scripts/base.py',Path(B.__file__).read_bytes());self.peer=types.SimpleNamespace(**vars(B));self.peer.__file__=str(self.root/'scripts/base.py');self.stack.enter_context(patch.object(S,'helpers',return_value=self.peer))
  self.write(self.root/'config/settings.json',self.cfg);self.write(self.root/'config/authorization.json',dict(authorized=True,autonomousCreation=True,autonomousReview=True));self.write(self.root/'storage/library-config.json',dict(authorized=True,enabled=True,workspace=str(self.work),disk_reserve_bytes=S.RESERVE_BYTES));self.bytes(self.root/'production/worker-prompt.md',b'Genuine QA required')
  for name,raw in GOLD.items():self.bytes(self.project/name,raw)
  for name in ('public/source/magic-preview.m4v','public/clips/s09.mp4','public/clips/s12.mp4','public/audio/final-mix.m4a','public/audio/voice.mp3','public/clips/unchanged.mp4','src/Captions.tsx','scripts/render.py','qa/held-frame.jpg','qa/production-provenance.json','output/reel.mp4','output/post-draft.json'):self.bytes(self.project/name,('unchanged '+name).encode())
  self.stack.enter_context(patch.object(S,'CLIP_SHA',{name:C.sha(self.project/name)for name in S.CLIPS}));self.stack.enter_context(patch.object(S,'HELD_SHA',C.sha(self.project/'output/reel.mp4')));self.stack.enter_context(patch.object(S,'SOURCE_SHA',C.sha(self.project/'public/source/magic-preview.m4v')))
  self.write(self.project/'delivery.json',dict(status='BLOCKED',producerQAComplete=False,published=False));self.write(self.project/'qa/repair-capacity-hold.json',dict(newRenderStarted=False,heldExportSha256=S.HELD_SHA))
  for name in ('focus.json','normal.json','review.json'):self.write(self.root/'state'/name,dict(approved=True))
  self.bytes(self.root/'requests/focus.md',b'Existing Freddie scope')
  self.run=dict(id=S.RUN_ID,status='BLOCKED',projectPath=str(self.project),productionAttempt=1,repairAttempts=1,productionWorkerGrantSeconds=5700,productionWorkerStartedAt='2026-10-19T19:56:43.314114+00:00',producerPhaseActive=False,failure='Repair did not finish the same reel',videoSha256=S.HELD_SHA,updatedAt='2026-10-19T21:26:10.934908+00:00',producerPhase=dict(runId=S.RUN_ID,phase='repair_worker',phaseStartedAt='2026-10-19T21:23:11.473432+00:00',workerGrantSeconds=2100,serviceMainPID=99999999,runStatus='REVIEWING'),artistFocus=dict(artist='Freddie Mercury',focusPath=str(self.root/'state/focus.json'),focusSha256=C.sha(self.root/'state/focus.json'),briefPath=str(self.root/'requests/focus.md'),briefSha256=C.sha(self.root/'requests/focus.md')),normalRoutePolicy=dict(path=str(self.root/'state/normal.json'),sha256=C.sha(self.root/'state/normal.json')),independentReviewActivation=dict(mode='independent',path=str(self.root/'state/review.json')))
  self.write(self.folder/'run.json',self.run)
  self.write(self.folder/'producer-result.json',dict(status='READY_FOR_REVIEW',projectPath=str(self.project),provenance={'runId':S.RUN_ID}));self.write(self.folder/'repair-result.json',dict(status='BLOCKED',projectPath=str(self.project),videoPath=''));self.write(self.folder/'reviewer-result.json',dict(status='BLOCKED',videoSha256=S.HELD_SHA,unresolvedIssues=['Exact visual coverage fails at 15.50–16.706 seconds: wardrobe mismatch']))
  for name,deadline,seconds in [('producer','2026-10-19T21:31:43.315542+00:00',5700),('reviewer','2026-10-19T21:38:29.784993+00:00',1200),('repair','2026-10-19T21:58:11.475575+00:00',2100)]:self.bytes(self.folder/(name+'.log'),(json.dumps(dict(hardDeadlineUtc=deadline,maximumWorkerSeconds=seconds))+'\n').encode())
  for name,dt in [('producer','2026-10-19T21:18:29.621997+00:00'),('repair','2026-10-19T21:26:10.731185+00:00')]:t=datetime.fromisoformat(dt).timestamp();os.utime(self.folder/(name+'-result.json'),(t,t))
 def bytes(self,path,raw,mode=0o600):path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw);path.chmod(mode)
 def write(self,path,value):self.bytes(path,(json.dumps(value,indent=2)+'\n').encode())
 def intake(self):
  req=S.prepare_request(C);p=S.request_path(C);p.parent.mkdir(mode=0o700);self.write(p,req);return req
 def consume(self):
  with C.lock('producer')as held:self.assertTrue(held);return S.consume_locked(C,self.cfg)
 def worker_ready(self,*args):
  r=C.read(self.folder/'run.json');self.assertEqual(args[5],32);self.assertEqual((r['productionAttempt'],r['repairAttempts']),(1,1));self.assertEqual(r[S.FIELD]['aggregateUpperBoundSeconds'],7007)
  for f in S.CLIPS:self.bytes(self.project/f,('new '+f).encode())
  self.bytes(self.project/'output/reel.mp4',b'Corrected actual export fixture');self.write(self.project/'delivery.json',dict(status='READY_FOR_REVIEW',producerQAComplete=True,published=False,projectPath=str(self.project),title='Freddie wardrobe',sha256=C.sha(self.project/'output/reel.mp4')))
  r.update(producerPhase=dict(runId=S.RUN_ID,phase=S.PHASE,workerGrantSeconds=S.SECONDS),producerPhaseActive=False);C.put(r)
  return dict(status='READY_FOR_REVIEW',projectPath=str(self.project),videoSha256=C.sha(self.project/'output/reel.mp4'))
 def review_ready(self,run,c):
  self.write(self.folder/'reviewer-result.json',dict(status='PASS',videoSha256=C.sha(self.project/'output/reel.mp4')));run.update(producerPhase=dict(runId=S.RUN_ID,phase='independent_review',workerGrantSeconds=1200),producerPhaseActive=False);C.put(run)
 def test_exact_delta_only_two_visual_rows_and_correct_clause_membership(self):
  changed,_=S.approved_inputs(C,self.project);old=json.loads(GOLD['src/timeline.json']);new=json.loads(changed[str(self.project/'src/timeline.json')]);self.assertEqual([a['id']for a,b in zip(old,new)if a!=b],['s09','s12']);self.assertEqual([(r['startFrame'],r['endFrame'])for r in old],[(r['startFrame'],r['endFrame'])for r in new]);self.assertEqual(new[15]['sourceStart'],21.04);self.assertTrue(new[15]['movingFootage']);clauses=json.loads(changed[str(self.project/'research/final-clause-map.json')]);self.assertNotIn('s09',clauses[1]['shotIds']);self.assertIn('s09',clauses[2]['shotIds'])
 def test_one_use_new_scope_keeps_original_results_and_requires_real_review(self):
  req=self.intake();before=(self.folder/'repair-result.json').read_bytes();self.assertEqual(req['snapshot']['allocation']['observedPriorWorkerElapsedCeilSeconds'],5087);self.worker.side_effect=self.worker_ready;r=self.consume();self.assertEqual(r['status'],'READY');self.review.assert_called_once();self.assertIsNone(self.consume());self.assertEqual((self.folder/'repair-result.json').read_bytes(),before);audit=C.read(Path(r[S.FIELD]['auditPath']));self.assertEqual(C.sha(Path(audit['entries'][str(self.project/'output/reel.mp4')]['preservedPath'])),S.HELD_SHA)
 def test_timing_tamper_and_active_old_worker_prevent_intake(self):
  self.run['producerPhaseActive']=True;self.write(self.folder/'run.json',self.run)
  with self.assertRaises(AssertionError):self.intake()
  self.run['producerPhaseActive']=False;self.run['updatedAt']='2026-10-19T21:30:00+00:00';self.write(self.folder/'run.json',self.run)
  with self.assertRaises(AssertionError):self.intake()
  self.worker.assert_not_called()
 def test_voice_or_caption_change_blocks_worker_handoff(self):
  self.intake()
  def bad(*a):
   result=self.worker_ready(*a);self.bytes(self.project/'public/audio/voice.mp3',b'illegal replacement');return result
  self.worker.side_effect=bad;r=self.consume();self.assertEqual(r['status'],'BLOCKED');self.review.assert_not_called();self.assertIsNone(self.consume())
 def test_launch_failure_consumed_once_without_old_reset(self):
  self.intake();self.worker.side_effect=RuntimeError('Launch failed');r=self.consume();self.assertEqual(r['status'],'BLOCKED');self.assertEqual(r[S.FIELD]['allocatedCorrectionSecondsRemaining'],0);self.assertEqual(r['repairAttempts'],1);self.assertIsNone(self.consume());self.worker.assert_called_once()
 def test_protected_request_unknown_fields_more_seconds_rejected(self):
  req=self.intake()
  for k,v in [('allocatedCorrectionSeconds',1921),('newProductionAttempts',False),('allowPublication',True),('scope','free editing'),('unknown',True)]:
   bad=copy.deepcopy(req);bad[k]=v;self.write(S.request_path(C),bad)
   with self.assertRaises(AssertionError):S.read_request(C)
 def test_fixed_baseline_storage_budget_and_foreign_project_unchanged(self):
  req=self.intake();storage=req['snapshot']['storage'];ordinary=dict(projectBudgetBytes=350*1024**2,libraryReserveBytes=S.RESERVE_BYTES,configuredMinimumFreeBytes=1500*1024**2,existingProjectAllocatedBytes=storage['baselineAllocatedProjectBytes'],minimumFreeBytes=0)
  b=S.scoped_budget(C,self.cfg,self.project,ordinary);self.assertEqual(b['minimumFreeBytes'],S.RESERVE_BYTES+64*1024**2);self.assertEqual(S.scoped_budget(C,self.cfg,self.work/'foreign',ordinary),ordinary)
  ordinary['existingProjectAllocatedBytes']=storage['phaseProjectCeilingBytes']+1
  with self.assertRaises(AssertionError):S.scoped_budget(C,self.cfg,self.project,ordinary)
 def test_prior_publication_and_fake_producer_handoff_fail_closed(self):
  self.write(self.root/'state/publications.json',[dict(id=S.RUN_ID)])
  with self.assertRaises(AssertionError):self.intake()
  self.write(self.root/'state/publications.json',[])
  with self.assertRaisesRegex(AssertionError,'not actually held'):S.prepare_request(C,producer_held=True)
  self.worker.assert_not_called()
if __name__=='__main__':unittest.main()
