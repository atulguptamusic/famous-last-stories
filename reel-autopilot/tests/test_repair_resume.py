"""Audited remaining-time continuation; all workers/accounts are offline fakes."""
import importlib.util
from datetime import datetime,timezone
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('repair_resume_control',BASE/'scripts/control.py')
C=importlib.util.module_from_spec(spec);spec.loader.exec_module(C)


class RepairResumeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.work=Path(self.temp.name);self.root=self.work/'reel-autopilot'
        for name in ['runs','state','production']:(self.root/name).mkdir(parents=True)
        (self.root/'production/worker-prompt.md').write_text('Offline fixture contract')
        self.clock=datetime(2026,10,3,13,tzinfo=timezone.utc)
        self.cfg={'timezone':'UTC','producerQueueTarget':2,'minFreeDiskMB':10,
                  'maximumProductionAttemptsPerDay':12,'maxProductionMinutes':90,
                  'maxReviewMinutes':25,'maxDiskMBPerProject':350,
                  'model':'fixture','reasoningEffort':'high'}
        self.workers=[];self.reviews=[];self.notices=[]
        for p in [patch.object(C,'ROOT',self.root),patch.object(C,'WORK',self.work),
                  patch.object(C,'NOW',lambda:self.clock),patch.object(C,'assert_enabled',lambda:self.cfg),
                  patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=1024**3)),
                  patch.object(C,'notify',lambda *a,**k:self.notices.append((a,k))),
                  patch.object(C,'worker',side_effect=self.worker),
                  patch.object(C,'review_project',side_effect=lambda run,c:self.reviews.append(run['id']))]:
            p.start();self.addCleanup(p.stop)

    def record(self,rid='20261003T114755Z',resume=True,status='BLOCKED'):
        project=self.work/('remotion-auto-fixture-'+rid);(project/'publish').mkdir(parents=True)
        C.write(project/'delivery.json',{'title':'Finished retained fixture','sha256':'new-hash','published':False})
        run={'id':rid,'status':status,'createdAt':'2026-10-03T11:00:00+00:00','projectPath':str(project),
             'repairAttempts':1,'repairReason':'Original independent review: fix weak payoff',
             'failure':'Audited interruption to prioritize another user-requested reel'}
        checkpoint=self.root/'runs'/rid/'repair-interruption.json'
        audit={'schemaVersion':1,'runId':rid,'projectPath':str(project),'repairAttempt':1,
               'phase':'repair_worker','interruptionVerified':True,'workerStopped':True,
               'interruptedAt':'2026-10-03T12:40:11Z','grantedWorkerSeconds':2100,
               'elapsedWorkerSeconds':208,'remainingWorkerSeconds':1892}
        C.write(checkpoint,audit)
        run.update(repairResumeRequested=resume,repairResumeCheckpoint=str(checkpoint),remainingWorkerSeconds=1892)
        C.put(run);return run,project,checkpoint

    def saved(self,rid):return C.read(self.root/'runs'/rid/'run.json')

    def worker(self,prompt,out,log,model,effort,minutes,schema=None,**kwargs):
        run=C.read(Path(out).parent/'run.json')
        self.workers.append({'id':run['id'],'seconds':minutes*60,'file':Path(out).name,'prompt':prompt})
        self.assertEqual(run['repairAttempts'],1);self.assertEqual(run['status'],'REVIEWING')
        with C.lock('producer')as held:self.assertFalse(held)
        if Path(out).name.startswith('repair-resume-'):
            self.assertFalse(run['repairResumeRequested'])
            self.assertEqual(run['remainingWorkerSeconds'],minutes*60)
            self.assertEqual(run['repairResumeReservations'][-1]['workerSeconds'],minutes*60)
            self.assertEqual(run['repairWorkerGrantSeconds'],minutes*60)
            self.assertIn(run['repairReason'],prompt)
        return {'status':'READY_FOR_REVIEW','projectPath':run['projectPath']}

    def test_remaining_budget_and_one_attempt_complete_same_run_before_new_topic(self):
        run,project,_=self.record();self.cfg['maximumProductionAttemptsPerDay']=1
        result=C.produce()
        self.assertEqual(result['status'],'READY');self.assertEqual(result['id'],run['id'])
        self.assertEqual(result['projectPath'],str(project));self.assertEqual(result['repairAttempts'],1)
        self.assertEqual(len(C.runs()),1);self.assertEqual(self.reviews,[run['id']])
        self.assertEqual(self.workers[0]['seconds'],1892);self.assertEqual(result['remainingWorkerSeconds'],0)
        self.assertEqual(self.workers[0]['file'],'repair-resume-1-result.json')
        self.assertFalse(result['repairResumeRequested']);self.assertIn('finishedAt',result['repairResumeReservations'][0])

    def test_explicit_new_repair_has_priority_over_interrupted_continuation(self):
        deferred,_,_=self.record()
        first,_,_=self.record('20261003T110010Z',resume=False)
        first.update(repairAttempts=0,repairRequested=True);C.put(first)
        result=C.produce()
        self.assertEqual(result['id'],first['id']);self.assertEqual(self.workers[0]['file'],'repair-result.json')
        self.assertEqual(self.workers[0]['seconds'],2100)
        self.assertTrue(self.saved(deferred['id'])['repairResumeRequested'])
        self.assertNotIn('repairResumeReservations',self.saved(deferred['id']))

    def test_unknown_or_unrequested_interruption_is_not_resumed(self):
        run,_,_=self.record(resume=False);self.cfg['maximumProductionAttemptsPerDay']=1
        self.assertEqual(C.produce()['status'],'DAILY_PRODUCTION_BOUND');self.assertEqual(self.workers,[])
        run['repairResumeRequested']=True;run.pop('repairResumeCheckpoint');C.put(run)
        result=C.produce();self.assertEqual(result['status'],'BLOCKED')
        self.assertIn('checkpoint',result['repairResumeHoldReason']);self.assertEqual(self.workers,[])

    def test_low_disk_and_full_queue_leave_budget_and_request_pending(self):
        run,_,_=self.record()
        with patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=1)):
            self.assertEqual(C.produce()['status'],'LOW_DISK')
        self.record('20261003T100000Z',False,'READY');self.record('20261003T103000Z',False,'READY')
        self.assertEqual(C.produce()['status'],'QUEUE_SUFFICIENT')
        saved=self.saved(run['id']);self.assertTrue(saved['repairResumeRequested'])
        self.assertEqual(saved['remainingWorkerSeconds'],1892);self.assertNotIn('repairResumeReservations',saved)
        self.assertEqual(self.workers,[])

    def test_invalid_remaining_budgets_fail_closed(self):
        run,_,checkpoint=self.record()
        for value in [0,-1,2101,True,float('nan'),float('inf'),'1892']:
            with self.subTest(value=value):
                run=self.saved(run['id']);run['remainingWorkerSeconds']=value;C.put(run)
                audit=C.read(checkpoint);audit['remainingWorkerSeconds']=value;C.write(checkpoint,audit)
                result=C.produce();self.assertEqual(result['status'],'BLOCKED')
                self.assertTrue(result['repairResumeRequested']);self.assertEqual(result['repairAttempts'],1)
                self.assertNotIn('repairResumeReservations',result)
        self.assertEqual(self.workers,[])

    def test_checkpoint_budget_mismatch_and_overspend_are_rejected(self):
        run,_,checkpoint=self.record();audit=C.read(checkpoint)
        for changes in [{'remainingWorkerSeconds':1891},{'elapsedWorkerSeconds':209},{'grantedWorkerSeconds':2099}]:
            with self.subTest(changes=changes):
                C.write(checkpoint,dict(audit,**changes));result=C.produce()
                self.assertEqual(result['status'],'BLOCKED');self.assertTrue(result['repairResumeRequested'])
        self.assertEqual(self.workers,[])

    def test_unverified_or_running_checkpoint_is_rejected(self):
        run,_,checkpoint=self.record();audit=C.read(checkpoint)
        for changes in [{'interruptionVerified':False},{'workerStopped':False},{'phase':'independent_review'},{'runId':'other'},{'repairAttempt':2},{'interruptedAt':'2026-10-03T14:00:00Z'}]:
            with self.subTest(changes=changes):
                C.write(checkpoint,dict(audit,**changes));self.assertEqual(C.produce()['status'],'BLOCKED')
        self.assertEqual(self.workers,[])

    def test_checkpoint_must_belong_to_same_local_run(self):
        run,_,checkpoint=self.record();outside=self.root/'different-checkpoint.json';C.write(outside,C.read(checkpoint))
        run['repairResumeCheckpoint']=str(outside);C.put(run)
        result=C.produce();self.assertIn('inside this run',result['repairResumeHoldReason'])
        link=checkpoint.with_name('linked.json');link.symlink_to(checkpoint)
        run['repairResumeCheckpoint']=str(link);C.put(run)
        self.assertEqual(C.produce()['status'],'BLOCKED');self.assertEqual(self.workers,[])

    def test_exactly_one_reserved_attempt_and_original_issues_are_required(self):
        run,_,_=self.record()
        for attempt in [0,2,True]:
            with self.subTest(attempt=attempt):
                run['repairAttempts']=attempt;C.put(run)
                self.assertIn('exactly one',C.produce()['repairResumeHoldReason'])
        run['repairAttempts']=1;run.pop('repairReason');C.put(run)
        self.assertIn('issues are missing',C.produce()['repairResumeHoldReason']);self.assertEqual(self.workers,[])

    def test_publication_flags_receipts_and_ledger_prevent_continuation(self):
        run,project,_=self.record()
        run['publishStartedAt']='2026-10-03T12:00:00Z';C.put(run)
        self.assertIn('Publication already started',C.produce()['repairResumeHoldReason'])
        run.pop('publishStartedAt');C.put(run)
        receipt=project/'publish/youtube-upload-attempt.json';C.write(receipt,{'fixture':'ambiguous'})
        self.assertIn('Publication evidence',C.produce()['repairResumeHoldReason']);receipt.unlink()
        C.write(self.root/'state/publications.json',[{'id':run['id'],'projectPath':str(project)}])
        self.assertIn('ledger reserves',C.produce()['repairResumeHoldReason'])
        self.assertEqual(self.workers,[]);self.assertEqual(self.saved(run['id'])['remainingWorkerSeconds'],1892)

    def test_reservation_write_failure_never_launches_worker(self):
        run,_,_=self.record();original=C.put
        def fail_reservation(value):
            if value['status']=='REVIEWING':raise OSError('Offline reservation write failed')
            return original(value)
        with patch.object(C,'put',side_effect=fail_reservation):result=C.produce()
        self.assertEqual(result['status'],'BLOCKED');self.assertTrue(result['repairResumeRequested'])
        self.assertEqual(result['remainingWorkerSeconds'],1892);self.assertNotIn('repairResumeReservations',result)
        self.assertEqual(self.workers,[])

    def test_worker_failure_consumes_reservation_without_new_attempt(self):
        run,_,_=self.record()
        with patch.object(C,'worker',side_effect=OSError('Offline continuation launch failed'))as fake:
            result=C.produce()
        self.assertEqual(fake.call_count,1);self.assertEqual(result['status'],'BLOCKED')
        self.assertEqual(result['repairAttempts'],1);self.assertFalse(result['repairResumeRequested'])
        self.assertEqual(result['remainingWorkerSeconds'],0)
        self.assertEqual(result['repairResumeReservations'][0]['outcome'],'failed')
        self.assertEqual(self.reviews,[]);self.assertTrue(self.notices)

    def test_failed_independent_review_blocks_without_repair_retry(self):
        self.record()
        with patch.object(C,'review_project',side_effect=AssertionError('Payoff still incomplete')):result=C.produce()
        self.assertEqual(result['status'],'BLOCKED');self.assertEqual(result['failure'],'Payoff still incomplete')
        self.assertEqual(result['repairAttempts'],1);self.assertEqual(result['remainingWorkerSeconds'],0)
        self.assertEqual(len(self.workers),1);self.assertFalse(result['repairResumeRequested'])

    def test_consumed_checkpoint_cannot_be_replayed(self):
        run,_,checkpoint=self.record()
        run['repairResumeReservations']=[{'checkpointSha256':C.sha(checkpoint),'workerSeconds':2100,'reservedAt':'2026-10-03T12:00:00+00:00'}]
        C.put(run);result=C.produce()
        self.assertIn('already consumed',result['repairResumeHoldReason']);self.assertEqual(self.workers,[])

    def test_next_interruption_uses_prior_grant_not_fresh_35_minutes(self):
        run,_,checkpoint=self.record()
        run.update(repairWorkerGrantSeconds=1892,remainingWorkerSeconds=1800,
                   repairResumeReservations=[{'checkpointSha256':'a'*64,'workerSeconds':1892,'reservedAt':'2026-10-03T12:41:00+00:00'}])
        audit=C.read(checkpoint);audit.update(grantedWorkerSeconds=1892,elapsedWorkerSeconds=92,remainingWorkerSeconds=1800,interruptedAt='2026-10-03T12:45:00Z')
        C.write(checkpoint,audit);C.put(run)
        result=C.produce();self.assertEqual(result['status'],'READY');self.assertEqual(result['repairAttempts'],1)
        self.assertEqual(self.workers[0]['seconds'],1800);self.assertEqual(len(result['repairResumeReservations']),2)
        self.assertEqual(self.workers[0]['file'],'repair-resume-2-result.json')

    def test_prior_budget_cannot_be_reset_or_completed_worker_retried(self):
        run,_,checkpoint=self.record()
        run.update(repairWorkerGrantSeconds=1892,
                   repairResumeReservations=[{'checkpointSha256':'a'*64,'workerSeconds':1892,'reservedAt':'2026-10-03T12:00:00+00:00'}]);C.put(run)
        self.assertIn('reset or exceed',C.produce()['repairResumeHoldReason'])
        audit=C.read(checkpoint);audit.update(grantedWorkerSeconds=1892,elapsedWorkerSeconds=0);C.write(checkpoint,audit)
        run['repairResumeReservations'][0]['finishedAt']='2026-10-03T12:30:00Z';C.put(run)
        self.assertIn('already ended',C.produce()['repairResumeHoldReason']);self.assertEqual(self.workers,[])


if __name__=='__main__':unittest.main()
