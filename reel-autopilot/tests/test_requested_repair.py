"""Offline same-run repair queue tests; never starts Codex, renders or publishes."""
import importlib.util
import json
from datetime import datetime,timezone
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('requested_repair_control',BASE/'scripts/control.py')
C=importlib.util.module_from_spec(spec);spec.loader.exec_module(C)


class RequestedRepairTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.work=Path(self.temp.name);self.root=self.work/'reel-autopilot'
        for name in ['runs','state','production']:(self.root/name).mkdir(parents=True)
        (self.root/'production/worker-prompt.md').write_text('Offline fixture worker contract')
        self.clock=datetime(2026,10,3,12,tzinfo=timezone.utc)
        self.cfg={'timezone':'UTC','producerQueueTarget':2,'minFreeDiskMB':10,
                  'maximumProductionAttemptsPerDay':12,'maxProductionMinutes':90,
                  'maxReviewMinutes':25,'maxDiskMBPerProject':350,
                  'model':'fixture','reasoningEffort':'high'}
        self.notices=[];self.worker_calls=[];self.review_calls=[]
        self.original_module=C.module
        patches=[patch.object(C,'ROOT',self.root),patch.object(C,'WORK',self.work),
                 patch.object(C,'NOW',lambda:self.clock),patch.object(C,'assert_enabled',lambda:self.cfg),
                 patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=1024**3)),
                 patch.object(C,'notify',lambda *a,**k:self.notices.append((a,k))),
                 patch.object(C,'module',side_effect=self.fixture_module),
                 patch.object(C,'worker',side_effect=self.finished_worker),
                 patch.object(C,'review_project',side_effect=lambda run,c:self.review_calls.append(run['id']))]
        for p in patches:p.start();self.addCleanup(p.stop)

    def fixture_module(self,name,path):
        # Exercise the existing guard and genuine sampler with deterministic CPU
        # ticks. Other coordinator modules retain their ordinary loading path.
        if name!='fls_resource_health':return self.original_module(name,path)
        health=self.original_module(name,BASE/'scripts/resource_health.py')
        ticks=iter((100*i,0,0,0,0,0,0,0)for i in range(4))
        health._read_cpu_ticks=lambda:next(ticks)
        health._pressure=lambda:0.0
        health.time=types.SimpleNamespace(sleep=lambda seconds:None)
        return health

    def record(self,rid='20261003T080000Z',status='BLOCKED',requested=True):
        project=self.work/('remotion-auto-fixture-'+rid);(project/'publish').mkdir(parents=True)
        C.write(project/'delivery.json',{'title':'Repaired fixture','sha256':'new-fixture-hash','published':False})
        run={'id':rid,'status':status,'createdAt':'2026-10-03T08:00:00+00:00',
             'projectPath':str(project),'title':'Original fixture','videoSha256':'old-fixture-hash',
             'failure':'Replace redundant source replay and unfinished cover caption'}
        if requested:run['repairRequested']=True
        C.put(run);return run,project

    def saved(self,rid):return C.read(self.root/'runs'/rid/'run.json')

    def finished_worker(self,prompt,out,log,model,effort,minutes,schema=None,**kwargs):
        run=C.read(Path(out).parent/'run.json')
        self.worker_calls.append({'runId':run['id'],'out':Path(out).name,'minutes':minutes,'prompt':prompt})
        # Verify durable reservation/consumption occurs before launch, while the
        # coordinator's original producer lock is still held.
        self.assertEqual(run['status'],'REVIEWING');self.assertEqual(run['repairAttempts'],1)
        self.assertFalse(run.get('repairRequested',False))
        with C.lock('producer')as available:self.assertFalse(available)
        return {'status':'READY_FOR_REVIEW','projectPath':run['projectPath']}

    def test_explicit_request_precedes_new_topic_and_completes_same_run(self):
        run,project=self.record();self.cfg['maximumProductionAttemptsPerDay']=1
        result=C.produce()
        self.assertEqual(result['id'],run['id']);self.assertEqual(result['projectPath'],str(project))
        self.assertEqual(result['status'],'READY');self.assertEqual(result['videoSha256'],'new-fixture-hash')
        self.assertFalse(result['repairRequested']);self.assertEqual(result['repairAttempts'],1)
        self.assertNotIn('failure',result);self.assertIn('repairRequestConsumedAt',result)
        self.assertEqual(self.review_calls,[run['id']]);self.assertEqual(len(C.runs()),1)
        self.assertEqual([(x['out'],x['minutes'])for x in self.worker_calls],[('repair-result.json',35)])

    def test_unrequested_blocked_run_is_not_retried(self):
        run,_=self.record(requested=False);calls=[]
        def fail_new_worker(prompt,out,*args,**kwargs):
            calls.append((prompt,Path(out).name));raise RuntimeError('Offline new-topic fixture stop')
        with patch.object(C,'worker',side_effect=fail_new_worker):result=C.produce()
        self.assertNotEqual(result['id'],run['id'])
        self.assertEqual(calls[0][1],'producer-result.json')
        health=C.read(self.root/'state/resource-health.json')
        self.assertEqual(health['status'],'CPU_AVAILABLE');self.assertEqual(len(health['samples']),3)
        self.assertEqual(health['stealPercent'],0.0)
        self.assertNotIn('repairAttempts',self.saved(run['id']));self.assertEqual(self.review_calls,[])

    def test_full_queue_preserves_pending_request_without_a_worker(self):
        run,_=self.record()
        self.record('20261003T090000Z','READY',False);self.record('20261003T100000Z','READY',False)
        self.assertEqual(C.produce()['status'],'QUEUE_SUFFICIENT')
        self.assertTrue(self.saved(run['id'])['repairRequested'])
        self.assertNotIn('repairAttempts',self.saved(run['id']));self.assertEqual(self.worker_calls,[])

    def test_low_disk_preserves_pending_request_without_a_worker(self):
        run,_=self.record()
        with patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=1)):
            self.assertEqual(C.produce()['status'],'LOW_DISK')
        self.assertTrue(self.saved(run['id'])['repairRequested'])
        self.assertNotIn('repairAttempts',self.saved(run['id']));self.assertEqual(self.worker_calls,[])

    def test_active_producer_lock_leaves_request_untouched(self):
        run,_=self.record()
        with C.lock('producer')as held:
            self.assertTrue(held);self.assertEqual(C.produce()['status'],'ALREADY_RUNNING')
        self.assertTrue(self.saved(run['id'])['repairRequested']);self.assertEqual(self.worker_calls,[])

    def test_attempt_limit_holds_request_and_never_launches(self):
        run,_=self.record();run['repairAttempts']=1;C.put(run)
        result=C.produce()
        self.assertEqual(result['status'],'BLOCKED');self.assertTrue(result['repairRequested'])
        self.assertIn('Repair limit',result['repairRequestHoldReason']);self.assertEqual(self.worker_calls,[])
        with self.assertRaisesRegex(AssertionError,'Repair limit'):C.repair_existing(run['id'])

    def test_prior_publication_start_blocks_automatic_repair(self):
        run,_=self.record();run['publishStartedAt']='2026-10-03T09:00:00+00:00';C.put(run)
        result=C.produce()
        self.assertEqual(result['status'],'BLOCKED');self.assertTrue(result['repairRequested'])
        self.assertIn('Publication already started',result['repairRequestHoldReason'])
        self.assertNotIn('repairAttempts',result);self.assertEqual(self.worker_calls,[])

    def test_safety_rejection_preserves_concurrently_changed_run_state(self):
        run,_=self.record()
        def state_changed(*args,**kwargs):
            current=self.saved(run['id']);current.update(status='PUBLISHING',publishStartedAt='2026-10-03T12:00:00+00:00')
            C.put(current);raise AssertionError('Run changed before repair validation')
        with patch.object(C,'_repair_existing_locked',side_effect=state_changed):result=C.produce()
        self.assertEqual(result['status'],'PUBLISHING')
        self.assertEqual(self.saved(run['id'])['status'],'PUBLISHING')
        self.assertIn('publishStartedAt',self.saved(run['id']));self.assertEqual(self.worker_calls,[])

    def test_project_from_another_run_is_rejected(self):
        run,_=self.record();other,_=self.record('20261003T090000Z',requested=False)
        run['projectPath']=other['projectPath'];C.put(run)
        result=C.produce()
        self.assertEqual(result['status'],'BLOCKED');self.assertTrue(result['repairRequested'])
        self.assertIn('exact run',result['repairRequestHoldReason']);self.assertEqual(self.worker_calls,[])

    def test_local_ambiguous_upload_evidence_blocks_even_without_run_flag(self):
        for i,name in enumerate(['facebook-upload-attempt.json','youtube-upload-receipt.json','final-receipt.json']):
            with self.subTest(name=name):
                run,project=self.record('20261003T0800'+str(i).zfill(2)+'Z')
                C.write(project/'publish'/name,{'fixture':'existing or ambiguous remote attempt'})
                with self.assertRaisesRegex(AssertionError,'Publication evidence'):C.repair_existing(run['id'])
                self.assertNotIn('repairAttempts',self.saved(run['id']))
        self.assertEqual(self.worker_calls,[])

    def test_delivery_or_ledger_publication_blocks_repair(self):
        run,project=self.record()
        C.write(project/'delivery.json',{'published':True})
        with self.assertRaisesRegex(AssertionError,'already published'):C.repair_existing(run['id'])
        C.write(project/'delivery.json',{'published':False})
        C.write(self.root/'state/publications.json',[{'id':run['id'],'projectPath':str(project)}])
        with self.assertRaisesRegex(AssertionError,'ledger reserves'):C.repair_existing(run['id'])
        self.assertEqual(self.worker_calls,[])

    def test_wrong_project_worker_result_is_blocked_before_review(self):
        run,_=self.record()
        with patch.object(C,'worker',return_value={'status':'READY_FOR_REVIEW','projectPath':str(self.work/'remotion-auto-other')}):
            result=C.produce()
        self.assertEqual(result['status'],'BLOCKED');self.assertIn('same reel',result['failure'])
        self.assertEqual(result['repairAttempts'],1);self.assertFalse(result['repairRequested'])
        self.assertEqual(self.review_calls,[])

    def test_worker_launch_failure_consumes_reserved_attempt_and_reports_fact(self):
        run,_=self.record();self.cfg['maximumProductionAttemptsPerDay']=1
        with patch.object(C,'worker',side_effect=OSError('Offline launch failed'))as fake:
            result=C.produce();second=C.produce()
        self.assertEqual(result['status'],'BLOCKED');self.assertEqual(result['failure'],'Offline launch failed')
        self.assertEqual(result['repairAttempts'],1);self.assertFalse(result['repairRequested'])
        self.assertEqual(second['status'],'DAILY_PRODUCTION_BOUND');self.assertEqual(fake.call_count,1)
        self.assertEqual(self.review_calls,[]);self.assertTrue(self.notices)

    def test_failed_independent_review_does_not_retry_or_mark_ready(self):
        self.record()
        with patch.object(C,'review_project',side_effect=AssertionError('Independent review: repeated gesture remains')):
            result=C.produce()
        self.assertEqual(result['status'],'BLOCKED');self.assertIn('repeated gesture',result['failure'])
        self.assertEqual(result['repairAttempts'],1);self.assertFalse(result['repairRequested'])
        self.assertEqual(len(self.worker_calls),1);self.assertNotIn('readyAt',result)

    def test_manual_repair_still_works_without_pending_request(self):
        run,_=self.record(requested=False)
        result=C.repair_existing(run['id'])
        self.assertEqual(result['status'],'READY');self.assertEqual(result['repairAttempts'],1)
        self.assertEqual(self.review_calls,[run['id']]);self.assertEqual(len(self.worker_calls),1)


if __name__=='__main__':unittest.main()
