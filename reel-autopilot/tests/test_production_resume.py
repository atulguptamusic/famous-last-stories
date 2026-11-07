"""Remaining original production time and service-exit reconciliation, offline."""
import importlib.util
from datetime import datetime,timezone
from pathlib import Path
import os
import tempfile
import types
import unittest
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('production_resume_control',BASE/'scripts/control.py')
C=importlib.util.module_from_spec(spec);spec.loader.exec_module(C)


class ProductionResumeFixture(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.work=Path(self.temp.name);self.root=self.work/'reel-autopilot'
        for name in ('runs','state','production'):(self.root/name).mkdir(parents=True)
        (self.root/'production/worker-prompt.md').write_text('Offline production contract')
        self.clock=datetime(2026,10,3,18,tzinfo=timezone.utc)
        self.cfg={'timezone':'UTC','producerQueueTarget':2,'minFreeDiskMB':1500,
                  'maximumProductionAttemptsPerDay':1,'maxProductionMinutes':95,
                  'maxReviewMinutes':20,'maxDiskMBPerProject':350,
                  'model':'fixture','reasoningEffort':'high'}
        self.workers=[];self.reviews=[];self.notices=[]
        for p in (patch.object(C,'ROOT',self.root),patch.object(C,'WORK',self.work),
                  patch.object(C,'NOW',lambda:self.clock),patch.object(C,'assert_enabled',lambda:self.cfg),
                  patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=2*1024**3)),
                  patch.object(C,'notify',lambda *a,**k:self.notices.append((a,k))),
                  patch.object(C,'worker',side_effect=self.worker),
                  patch.object(C,'review_project',side_effect=lambda run,c:self.reviews.append(run['id']))):
            p.start();self.addCleanup(p.stop)

    def record(self):
        rid='20261003T162010Z';project=self.work/('remotion-auto-fixture-'+rid)
        for name in ('source','research','src','output'):(project/name).mkdir(parents=True)
        (project/'source/clip.mp4').write_bytes(b'offline source')
        (project/'output/reel.mp4').write_bytes(b'offline complete export')
        C.write(project/'research/sources.json',{'sources':[{'file':'source/clip.mp4','sha256':C.sha(project/'source/clip.mp4')}]})
        for name in ('research/source-map.json','research/final-edit-plan.json','src/timeline.json'):C.write(project/name,{'offline':'fixed plan'})
        run={'id':rid,'status':'BLOCKED','createdAt':'2026-10-03T16:20:10.435175+00:00',
             'projectPath':str(project),'productionAttempt':1,'productionWorkerGrantSeconds':5700,
             'remainingProductionSeconds':2286,'failure':'Verified original producer OOM; no upload attempted'}
        audit={'schemaVersion':1,'action':'production_resume','phase':'production_worker',
               'runId':rid,'projectPath':str(project),'productionAttempt':1,'blockedFailure':run['failure'],
               'originalRunCreatedAt':run['createdAt'],'startedAt':run['createdAt'],
               'interruptedAt':'2026-10-03T17:17:04.022006+00:00','auditedAt':'2026-10-03T17:30:00+00:00',
               'userAuthorized':True,'interruptionVerified':True,'workerStopped':True,'oomKilled':True,
               'savedRenderComplete':True,'serviceResult':'oom-kill','grantedWorkerSeconds':5700,
               'elapsedWorkerSeconds':3414,'remainingWorkerSeconds':2286,
               'retainedEvidenceSha256':C._production_resume_evidence(project),'retainedVideoSha256':C.sha(project/'output/reel.mp4')}
        checkpoint=self.root/'runs'/rid/'production-interruption.json';C.write(checkpoint,audit)
        run.update(produceResumeRequested=True,produceResumeCheckpoint=str(checkpoint),produceResumeCheckpointSha256=C.sha(checkpoint))
        C.put(run);return run,project,checkpoint

    def audit_change(self,run,checkpoint,**changes):
        audit=C.read(checkpoint);audit.update(changes);C.write(checkpoint,audit)
        run=C.read(checkpoint.parent/'run.json');run['produceResumeCheckpointSha256']=C.sha(checkpoint);C.put(run)

    def worker(self,prompt,out,log,model,effort,minutes,schema=None,**kwargs):
        run=C.read(Path(out).parent/'run.json');self.workers.append((minutes*60,prompt))
        self.assertEqual(run['status'],'PRODUCING');self.assertFalse(run['produceResumeRequested'])
        self.assertEqual(run['produceResumeReservation']['workerSeconds'],2286)
        self.assertEqual(run['productionAttempt'],1);self.assertFalse(run.get('repairAttempts'))
        with C.lock('producer') as held:self.assertFalse(held)
        C.write(Path(run['projectPath'])/'delivery.json',{'title':'Retained fixture','sha256':'offline hash',
                'status':'READY_FOR_REVIEW','published':False,'projectPath':run['projectPath']})
        return {'status':'READY_FOR_REVIEW','projectPath':run['projectPath']}

class ProductionResumeTests(ProductionResumeFixture):
    def test_original_remaining_time_same_run_then_independent_review(self):
        run,project,_=self.record();result=C.produce()
        self.assertEqual(result['status'],'READY');self.assertEqual(result['id'],run['id'])
        self.assertEqual(result['projectPath'],str(project));self.assertEqual(len(C.runs()),1)
        self.assertEqual(self.workers[0][0],2286);self.assertEqual(self.reviews,[run['id']])
        self.assertIn('--concurrency=1',self.workers[0][1]);self.assertEqual(result['remainingProductionSeconds'],0)
        self.assertEqual(result['produceResumeReservation']['outcome'],'ready');self.assertNotIn('repairAttempts',result)
        self.assertEqual(Path(result['produceResumeReservation']['preservedVideo']).read_bytes(),b'offline complete export')

    def test_budget_reset_false_authorization_and_different_phase_fail_before_launch(self):
        run,_,checkpoint=self.record();original=C.read(checkpoint)
        for changes in ({'elapsedWorkerSeconds':3413},{'grantedWorkerSeconds':5701},
                        {'remainingWorkerSeconds':2287},{'userAuthorized':False},
                        {'workerStopped':False},{'oomKilled':False},{'serviceResult':'timeout'},
                        {'phase':'independent_review'},{'productionAttempt':2},
                        {'startedAt':'2026-10-03T16:21:00Z'}):
            with self.subTest(changes=changes):
                C.write(checkpoint,original);self.audit_change(run,checkpoint,**changes)
                result=C.produce();self.assertEqual(result['status'],'BLOCKED')
                self.assertNotIn('produceResumeReservation',result);self.assertTrue(result['produceResumeRequested'])
        self.assertEqual(self.workers,[])

    def test_retained_export_or_plan_changed_after_audit_is_held(self):
        run,project,_=self.record();(project/'output/reel.mp4').write_bytes(b'changed export')
        self.assertIn('changed',C.produce()['produceResumeHoldReason']);self.assertEqual(self.workers,[])

    def test_source_change_during_continuation_blocks_before_review(self):
        run,project,_=self.record();original=self.worker
        def changed(*a,**k):
            result=original(*a,**k);(project/'source/clip.mp4').write_bytes(b'changed source');return result
        with patch.object(C,'worker',side_effect=changed):result=C.produce()
        self.assertEqual(result['status'],'BLOCKED');self.assertIn('source plan',result['failure'])
        self.assertEqual(self.reviews,[]);self.assertEqual(result['remainingProductionSeconds'],0)

    def test_low_disk_queue_and_lock_do_not_consume_request(self):
        run,_,_=self.record()
        with patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=1)):
            self.assertEqual(C.produce()['status'],'LOW_DISK')
        with C.lock('producer') as acquired:
            self.assertTrue(acquired);self.assertEqual(C.produce()['status'],'ALREADY_RUNNING')
        for rid in ('20261003T100000Z','20261003T110000Z'):
            C.put({'id':rid,'createdAt':'2026-10-03T10:00:00+00:00','status':'READY'})
        self.assertEqual(C.produce()['status'],'QUEUE_SUFFICIENT')
        saved=C.read(self.root/'runs'/run['id']/'run.json')
        self.assertTrue(saved['produceResumeRequested']);self.assertNotIn('produceResumeReservation',saved)
        self.assertEqual(self.workers,[])

    def test_checkpoint_bytes_symlink_and_permissions_are_bound(self):
        run,_,checkpoint=self.record();checkpoint.write_text(checkpoint.read_text()+'\n')
        self.assertIn('changed after',C.produce()['produceResumeHoldReason'])
        run['produceResumeCheckpointSha256']=C.sha(checkpoint);C.put(run)
        checkpoint.chmod(0o666);self.assertIn('writable by others',C.produce()['produceResumeHoldReason'])
        checkpoint.chmod(0o600);link=checkpoint.with_name('link.json');link.symlink_to(checkpoint)
        run['produceResumeCheckpoint']=str(link);C.put(run)
        self.assertIn('inside this exact run',C.produce()['produceResumeHoldReason']);self.assertEqual(self.workers,[])

    def test_publication_evidence_and_completed_handoff_are_never_resumed(self):
        run,project,_=self.record();run['publishStartedAt']='2026-10-03T17:00:00Z';C.put(run)
        self.assertIn('Publication already started',C.produce()['produceResumeHoldReason'])
        run.pop('publishStartedAt');C.put(run)
        C.write(project/'delivery.json',{'status':'READY_FOR_REVIEW','published':False})
        self.assertIn('Completed handoff',C.produce()['produceResumeHoldReason']);self.assertEqual(self.workers,[])

    def test_failed_launch_consumes_one_reservation_without_repeat(self):
        run,_,_=self.record()
        with patch.object(C,'worker',side_effect=OSError('Offline launch failure')) as fake:
            result=C.produce();second=C.produce()
        self.assertEqual(fake.call_count,1);self.assertEqual(result['status'],'BLOCKED')
        self.assertFalse(result['produceResumeRequested']);self.assertEqual(result['remainingProductionSeconds'],0)
        self.assertEqual(second['status'],'DAILY_PRODUCTION_BOUND')
        result['produceResumeRequested']=True;C.put(result)
        self.assertIn('already reserved',C.produce()['produceResumeHoldReason'])

    def test_independent_review_failure_blocks_without_repair(self):
        self.record()
        with patch.object(C,'review_project',side_effect=AssertionError('QA held')):result=C.produce()
        self.assertEqual(result['status'],'BLOCKED');self.assertEqual(result['failure'],'QA held')
        self.assertEqual(len(self.workers),1);self.assertNotIn('repairAttempts',result)
        self.assertNotIn('readyAt',result)

    def test_reservation_write_failure_never_launches(self):
        self.record();original=C.put
        def fail(run):
            if run['status']=='PRODUCING':raise OSError('Reservation write failed')
            original(run)
        with patch.object(C,'put',side_effect=fail):result=C.produce()
        self.assertEqual(result['status'],'BLOCKED');self.assertTrue(result['produceResumeRequested'])
        self.assertNotIn('produceResumeReservation',result);self.assertEqual(self.workers,[])


class ProducerExitTests(ProductionResumeFixture):
    def phase(self,run,phase='production_worker'):
        state={'runId':run['id'],'invocationId':'bound-invocation','serviceMainPID':12345,
               'phase':phase,'phaseStartedAt':'2026-10-03T16:20:11Z','workerGrantSeconds':5700,
               'runStatus':'PRODUCING'}
        run.update(status='PRODUCING',producerPhase=state,producerPhaseActive=True);C.put(run)
        C.write(self.root/'state/producer-service-phase.json',state)

    def exit(self,**env):
        with patch.dict(os.environ,dict(INVOCATION_ID='bound-invocation',SERVICE_RESULT='oom-kill',EXIT_CODE='killed',EXIT_STATUS='TERM',**env),clear=True):return C.producer_exit()

    def test_exact_failed_invocation_marks_active_run_blocked(self):
        run,_,_=self.record();self.phase(run);result=self.exit()
        self.assertEqual(result['status'],'BLOCKED');self.assertIn('oom-kill',result['failure'])
        self.assertFalse(result['producerPhaseActive']);self.assertTrue(result['producerServiceExit']['workerStopped'])
        self.assertEqual(self.workers,[])

    def test_success_new_invocation_and_finished_or_published_states_untouched(self):
        run,_,_=self.record();self.phase(run)
        with patch.dict(os.environ,{'INVOCATION_ID':'bound-invocation','SERVICE_RESULT':'success'},clear=True):
            self.assertEqual(C.producer_exit()['status'],'NO_FAILED_PRODUCER_EXIT')
        with patch.dict(os.environ,{'INVOCATION_ID':'different','SERVICE_RESULT':'oom-kill'},clear=True):
            self.assertEqual(C.producer_exit()['status'],'DIFFERENT_PRODUCER_INVOCATION')
        for status in ('READY','PUBLISHING','PUBLISHED_VERIFIED','BLOCKED'):
            run['status']=status;C.put(run);self.exit()
            self.assertEqual(C.read(self.root/'runs'/run['id']/'run.json')['status'],status)

    def test_failed_reserved_continuation_cannot_be_replayed(self):
        run,_,_=self.record();run['produceResumeReservation']={'workerSeconds':2286}
        self.phase(run,'production_resume_worker');result=self.exit()
        self.assertEqual(result['remainingProductionSeconds'],0)
        self.assertEqual(result['produceResumeReservation']['outcome'],'service_failed')
        self.assertIn('finishedAt',result['produceResumeReservation'])

    def test_worker_phase_is_durable_before_launch(self):
        run,_,_=self.record();run['status']='PRODUCING';C.put(run)
        with patch.dict(os.environ,{'INVOCATION_ID':'live-invocation'},clear=True):
            C._track_producer_worker(self.root/'runs'/run['id']/'producer-result.json',95)
        saved=C.read(self.root/'runs'/run['id']/'run.json');phase=C.read(self.root/'state/producer-service-phase.json')
        self.assertEqual(saved['producerPhase'],phase);self.assertEqual(phase['workerGrantSeconds'],5700)
        self.assertEqual(saved['productionWorkerStartedAt'],self.clock.isoformat());self.assertEqual(self.workers,[])


if __name__=='__main__':unittest.main()
