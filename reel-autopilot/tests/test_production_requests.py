"""Offline explicit artist requests through the existing producer only."""
import importlib.util
import json
import os
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('production_requests_control',BASE/'scripts/control.py')
C=importlib.util.module_from_spec(spec);spec.loader.exec_module(C)


class SimulatedProcessCrash(BaseException):
    pass


class ProductionRequestTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.work=Path(self.temp.name);self.root=self.work/'reel-autopilot'
        for name in ('runs','state','config','requests','production'):(self.root/name).mkdir(parents=True)
        (self.root/'production/worker-prompt.md').write_text('Offline original production contract')
        self.queue_path=self.root/'state/user-production-requests.json'
        self.clock=datetime(2026,10,3,20,30,tzinfo=timezone.utc)
        self.cfg={'timezone':'UTC','producerQueueTarget':2,'minFreeDiskMB':1500,
                  'maximumProductionAttemptsPerDay':12,'maxProductionMinutes':95,
                  'maxReviewMinutes':20,'maxDiskMBPerProject':350,
                  'model':'offline-fixture','reasoningEffort':'high'}
        self.workers=[];self.reviews=[];self.notices=[]
        for p in (patch.object(C,'ROOT',self.root),patch.object(C,'WORK',self.work),
                  patch.object(C,'NOW',lambda:self.clock),patch.object(C,'assert_enabled',lambda:self.cfg),
                  patch.object(C,'_production_resource_preflight',return_value=None),
                  patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=2*1024**3)),
                  patch.object(C,'notify',lambda *a,**k:self.notices.append((a,k))),
                  patch.object(C,'worker',side_effect=self.worker),
                  patch.object(C,'review_project',side_effect=lambda run,c:self.reviews.append(run['id']))):
            p.start();self.addCleanup(p.stop)

    def request(self,rid='prince-owner-request',when=None):
        brief=self.root/'requests'/(rid+'.md');brief.write_text('Verified Prince story scope, with original footage and artist music.');brief.chmod(0o600)
        return {'id':rid,'artist':'Prince','briefPath':str(brief),'briefSha256':C.sha(brief),
                'requestedAt':(when or self.clock-timedelta(minutes=1)).isoformat(),
                'exactUserInstruction':'make another of prince','status':'PENDING'}

    def queue(self,*requests):
        C.write(self.queue_path,{'schemaVersion':1,'requests':list(requests)});self.queue_path.chmod(0o600)

    def saved_request(self,index=0):
        return C.read(self.queue_path)['requests'][index]

    def page(self):
        run={'id':'20261003T162010Z','status':'BLOCKED','createdAt':'2026-10-03T16:20:10+00:00',
             'projectPath':str(self.work/'remotion-auto-page-retained'),
             'produceResumeRequested':True,'remainingProductionSeconds':2286,
             'produceResumeCheckpoint':'retained exact checkpoint','produceResumeCheckpointSha256':'retained hash',
             'failure':'Audited interrupted Page worker'}
        C.put(run);path=self.root/'runs'/run['id']/'run.json'
        return run,path,path.read_bytes()

    def worker(self,prompt,out,log,model,effort,minutes,schema=None,**kwargs):
        self.workers.append((prompt,model,effort,minutes))
        run=C.read(Path(out).parent/'run.json')
        self.assertEqual(run['status'],'PRODUCING')
        self.assertEqual(run['productionAttempt'],1)
        saved=self.saved_request()
        self.assertEqual(saved['status'],'RESERVED');self.assertEqual(saved['runId'],run['id'])
        self.assertEqual(run['productionRequest']['id'],saved['id'])
        with C.lock('producer') as acquired:self.assertFalse(acquired)
        project=self.work/('remotion-auto-prince-fixture-'+run['id'])
        (project/'research').mkdir(parents=True,exist_ok=True)
        C.write(project/'research/autopilot-topic.json',{'artistTerms':['Prince']})
        C.write(project/'delivery.json',{'title':'Verified Prince fixture','sha256':'offline export hash'})
        return {'status':'READY_FOR_REVIEW','projectPath':str(project),'provenance':{'runId':run['id']}}

    def test_request_runs_before_page_without_changing_its_checkpoint_or_budget(self):
        request=self.request();self.queue(request);page,path,before=self.page()
        with patch.object(C,'_resume_production_locked',side_effect=AssertionError('Page must stay pending')) as resume:
            result=C.produce()
        self.assertEqual(result['status'],'READY');self.assertNotEqual(result['id'],page['id'])
        self.assertEqual(path.read_bytes(),before);resume.assert_not_called()
        self.assertEqual(self.saved_request()['status'],'COMPLETED_READY')
        self.assertEqual([a['status'] for a in self.saved_request()['audit']],['RESERVED','COMPLETED_READY'])
        self.assertEqual(self.reviews,[result['id']]);self.assertEqual(len(self.workers),1)
        self.assertEqual(self.workers[0][1:],('offline-fixture','high',95))

    def test_complete_bounded_brief_and_exact_artist_are_in_worker_context(self):
        request=self.request();brief=Path(request['briefPath']).read_text();self.queue(request)
        C.produce();prompt=self.workers[0][0]
        context=json.loads(prompt.split('RUN CONTEXT:\n',1)[1])
        self.assertEqual(context['requestedArtist'],'Prince')
        self.assertEqual(context['approvedProductionBrief'],brief)
        self.assertEqual(context['productionRequest']['briefSha256'],request['briefSha256'])
        self.assertIn('Do not select an alternate artist or topic',prompt)
        self.assertEqual(context['maximumProjectMB'],350)

    def test_oldest_pending_request_is_claimed_first(self):
        newer=self.request('newer',self.clock-timedelta(minutes=1))
        older=self.request('older',self.clock-timedelta(minutes=2));self.queue(newer,older)
        def record_context(prompt,out,*a,**k):
            self.workers.append(prompt);raise RuntimeError('Offline bounded stop')
        with patch.object(C,'worker',side_effect=record_context):result=C.produce()
        self.assertEqual(result['productionRequest']['id'],'older')
        self.assertEqual(self.saved_request(0)['status'],'PENDING');self.assertEqual(self.saved_request(1)['status'],'BLOCKED')

    def test_disk_queue_lock_and_daily_bound_leave_request_and_page_pending(self):
        self.queue(self.request());_,page_path,page_before=self.page();before=self.queue_path.read_bytes()
        for rid in ('20261003T190000Z','20261003T191000Z'):
            C.put({'id':rid,'status':'READY','createdAt':'2026-10-03T19:00:00+00:00'})
        with patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=1)):
            self.assertEqual(C.produce()['status'],'LOW_DISK')
        with C.lock('producer') as held:
            self.assertTrue(held);self.assertEqual(C.produce()['status'],'ALREADY_RUNNING')
        self.cfg['maximumProductionAttemptsPerDay']=3
        self.assertEqual(C.produce()['status'],'DAILY_PRODUCTION_BOUND')
        self.cfg['maximumProductionAttemptsPerDay']=12
        C.put({'id':'20261003T192000Z','status':'READY','createdAt':'2026-10-03T19:00:00+00:00'})
        self.assertEqual(C.produce()['status'],'QUEUE_SUFFICIENT')
        self.assertEqual(self.queue_path.read_bytes(),before);self.assertEqual(page_path.read_bytes(),page_before)
        self.assertEqual(self.workers,[])

    def test_ordinary_full_queue_does_not_launch_another_worker(self):
        for rid in ('20261003T190000Z','20261003T191000Z'):
            C.put({'id':rid,'status':'READY','createdAt':'2026-10-03T19:00:00+00:00'})
        before={r['id']:(self.root/'runs'/r['id']/'run.json').read_bytes() for r in C.runs()}
        self.assertEqual(C.produce()['status'],'QUEUE_SUFFICIENT')
        self.assertEqual(self.workers,[])
        self.assertEqual(len(C.runs()),2)
        for rid,data in before.items():self.assertEqual((self.root/'runs'/rid/'run.json').read_bytes(),data)

    def test_valid_owner_request_can_prepare_one_extra_reel_without_changing_ready_reels(self):
        request=self.request();self.queue(request)
        for rid in ('20261003T190000Z','20261003T191000Z'):
            C.put({'id':rid,'status':'READY','createdAt':'2026-10-03T19:00:00+00:00'})
        before={r['id']:(self.root/'runs'/r['id']/'run.json').read_bytes() for r in C.runs()}
        result=C.produce()
        self.assertEqual(result['status'],'READY')
        self.assertEqual(result['productionRequest']['id'],request['id'])
        self.assertEqual(self.saved_request()['status'],'COMPLETED_READY')
        self.assertEqual(len(C.runs()),3);self.assertEqual(len(self.workers),1)
        self.assertEqual(self.cfg['producerQueueTarget'],2)
        self.assertEqual(self.workers[0][1:],('offline-fixture','high',95))
        context=json.loads(self.workers[0][0].split('RUN CONTEXT:\n',1)[1])
        self.assertEqual(context['maximumProjectMB'],350)
        for rid,data in before.items():self.assertEqual((self.root/'runs'/rid/'run.json').read_bytes(),data)
        pending=self.request('second-owner-request');self.queue(self.saved_request(),pending)
        queued=self.queue_path.read_bytes()
        self.clock+=timedelta(seconds=1)
        self.assertEqual(C.produce()['status'],'QUEUE_SUFFICIENT')
        self.assertEqual(self.queue_path.read_bytes(),queued)
        self.assertEqual(len(C.runs()),3);self.assertEqual(len(self.workers),1)

    def test_disabled_authorization_never_reads_claims_or_launches_request(self):
        self.queue(self.request());before=self.queue_path.read_bytes()
        with patch.object(C,'assert_enabled',side_effect=AssertionError('Automation paused')):
            with self.assertRaisesRegex(AssertionError,'paused'):C.produce()
        self.assertEqual(self.queue_path.read_bytes(),before);self.assertEqual(C.runs(),[]);self.assertEqual(self.workers,[])

    def test_future_or_naive_request_time_is_held_without_allocation(self):
        for when in (self.clock+timedelta(seconds=1),self.clock.replace(tzinfo=None)):
            with self.subTest(when=when):
                self.queue(self.request(when=when));before=self.queue_path.read_bytes()
                self.assertEqual(C.produce()['status'],'REQUEST_HELD')
                self.assertEqual(self.queue_path.read_bytes(),before);self.assertEqual(C.runs(),[])
        self.assertEqual(self.workers,[])

    def test_changed_brief_hash_is_held_and_page_is_unchanged(self):
        request=self.request();self.queue(request);_,page_path,page_before=self.page()
        for rid in ('20261003T190000Z','20261003T191000Z'):
            C.put({'id':rid,'status':'READY','createdAt':'2026-10-03T19:00:00+00:00'})
        Path(request['briefPath']).write_text('Changed after verification')
        before=self.queue_path.read_bytes();result=C.produce()
        self.assertEqual(result['status'],'REQUEST_HELD');self.assertIn('changed after',result['reason'])
        self.assertEqual(self.queue_path.read_bytes(),before);self.assertEqual(page_path.read_bytes(),page_before)
        self.assertEqual(self.workers,[]);self.assertEqual(len(C.runs()),3);self.assertTrue(self.notices)

    def test_brief_symlink_outside_path_size_permissions_and_encoding_are_held(self):
        outside=self.work/'outside.md';outside.write_text('outside brief')
        for variant in ('symlink','outside','large','writable','encoding','directory'):
            with self.subTest(variant=variant):
                request=self.request('request-'+variant);brief=Path(request['briefPath'])
                if variant=='symlink':brief.unlink();brief.symlink_to(outside)
                elif variant=='outside':request['briefPath']=str(outside)
                elif variant=='large':brief.write_bytes(b'x'*(32*1024+1))
                elif variant=='writable':brief.chmod(0o666)
                elif variant=='encoding':brief.write_bytes(b'\xff');request['briefSha256']=C.sha(brief)
                elif variant=='directory':brief.unlink();brief.mkdir()
                self.queue(request);before=self.queue_path.read_bytes()
                self.assertEqual(C.produce()['status'],'REQUEST_HELD');self.assertEqual(self.queue_path.read_bytes(),before)
                self.assertEqual(C.runs(),[])
        self.assertEqual(self.workers,[])

    def test_malformed_queue_is_reported_without_resuming_page(self):
        self.queue_path.write_text('{not json');self.queue_path.chmod(0o600)
        _,page_path,page_before=self.page()
        for rid in ('20261003T190000Z','20261003T191000Z'):
            C.put({'id':rid,'status':'READY','createdAt':'2026-10-03T19:00:00+00:00'})
        with patch.object(C,'_resume_production_locked') as resume:
            self.assertEqual(C.produce()['status'],'REQUEST_HELD');resume.assert_not_called()
        self.assertEqual(page_path.read_bytes(),page_before);self.assertEqual(self.workers,[])

    def test_preallocation_failure_does_not_consume_request(self):
        self.queue(self.request());before=self.queue_path.read_bytes()
        folder=self.root/'runs'/self.clock.strftime('%Y%m%dT%H%M%SZ');folder.mkdir()
        result=C.produce()
        self.assertEqual(result['status'],'REQUEST_HELD');self.assertEqual(self.queue_path.read_bytes(),before)
        self.assertEqual(C.runs(),[]);self.assertEqual(self.workers,[])

    def test_reservation_write_failure_never_starts_worker(self):
        self.queue(self.request());before=self.queue_path.read_bytes();original=C.write
        def failed_write(path,data):
            if Path(path)==self.queue_path:raise OSError('Offline reservation write failed')
            return original(path,data)
        with patch.object(C,'write',side_effect=failed_write):result=C.produce()
        self.assertEqual(result['status'],'REQUEST_HELD');self.assertEqual(self.queue_path.read_bytes(),before)
        self.assertEqual(C.runs(),[]);self.assertEqual(self.workers,[])

    def test_failed_worker_consumes_request_and_next_turn_uses_saved_page(self):
        self.queue(self.request());page,page_path,page_before=self.page()
        with patch.object(C,'worker',side_effect=OSError('Offline launch failure')) as worker:
            result=C.produce()
            with patch.object(C,'_resume_production_locked',return_value={'status':'PAGE_CONTINUATION'}) as resume:
                self.assertEqual(C.produce()['status'],'PAGE_CONTINUATION')
        self.assertEqual(worker.call_count,1);resume.assert_called_once_with(page['id'],self.cfg)
        self.assertEqual(result['status'],'BLOCKED');self.assertEqual(self.saved_request()['status'],'BLOCKED')
        self.assertEqual(page_path.read_bytes(),page_before)

    def test_process_crash_leaves_consumed_reservation_without_replay(self):
        self.queue(self.request());page,_,_=self.page()
        with patch.object(C,'worker',side_effect=SimulatedProcessCrash) as worker:
            with self.assertRaises(SimulatedProcessCrash):C.produce()
            saved=self.saved_request();self.assertEqual(saved['status'],'RESERVED')
            self.assertEqual(C.read(self.root/'runs'/saved['runId']/'run.json')['productionRequest']['id'],saved['id'])
            with patch.object(C,'_resume_production_locked',return_value={'status':'PAGE_CONTINUATION'}):
                self.assertEqual(C.produce()['status'],'PAGE_CONTINUATION')
        self.assertEqual(worker.call_count,1);self.assertEqual(len(C.runs()),2)

    def test_crash_between_request_reservation_and_run_write_never_replays(self):
        self.queue(self.request());_,page_path,page_before=self.page();original=C.put
        def crash_before_run_write(run):
            if run.get('productionRequest'):raise SimulatedProcessCrash
            return original(run)
        with patch.object(C,'put',side_effect=crash_before_run_write):
            with self.assertRaises(SimulatedProcessCrash):C.produce()
        saved=self.saved_request();self.assertEqual(saved['status'],'RESERVED')
        self.assertFalse((self.root/'runs'/saved['runId']/'run.json').exists())
        with patch.object(C,'_resume_production_locked',return_value={'status':'PAGE_CONTINUATION'}):
            self.assertEqual(C.produce()['status'],'PAGE_CONTINUATION')
        self.assertEqual(self.workers,[]);self.assertEqual(len(C.runs()),1);self.assertEqual(page_path.read_bytes(),page_before)

    def test_daily_attempt_bound_precedes_reading_the_approved_brief(self):
        request=self.request();self.queue(request);self.page();self.cfg['maximumProductionAttemptsPerDay']=1
        Path(request['briefPath']).unlink();before=self.queue_path.read_bytes()
        self.assertEqual(C.produce()['status'],'DAILY_PRODUCTION_BOUND')
        self.assertEqual(self.queue_path.read_bytes(),before);self.assertEqual(self.workers,[])

    def test_reset_queue_status_cannot_allocate_another_run_for_consumed_id(self):
        self.queue(self.request());C.produce();saved=self.saved_request()
        saved.update(status='PENDING');saved.pop('reservedAt');saved.pop('runId');self.queue(saved)
        self.clock+=timedelta(seconds=1);before=self.queue_path.read_bytes()
        result=C.produce()
        self.assertEqual(result['status'],'REQUEST_HELD');self.assertIn('already belongs',result['reason'])
        self.assertEqual(self.queue_path.read_bytes(),before);self.assertEqual(len(self.workers),1);self.assertEqual(len(C.runs()),1)

    def test_alternate_artist_is_blocked_before_independent_review(self):
        self.queue(self.request());original=self.worker
        def alternate(*args,**kwargs):
            result=original(*args,**kwargs)
            C.write(Path(result['projectPath'])/'research/autopilot-topic.json',{'artistTerms':['Oasis']})
            return result
        with patch.object(C,'worker',side_effect=alternate):result=C.produce()
        self.assertEqual(result['status'],'BLOCKED');self.assertIn('another artist',result['failure'])
        self.assertEqual(self.saved_request()['status'],'BLOCKED');self.assertEqual(self.reviews,[]);self.assertEqual(len(self.workers),1)

    def test_no_pending_request_preserves_existing_page_continuation(self):
        page,page_path,page_before=self.page()
        with patch.object(C,'_resume_production_locked',return_value={'status':'PAGE_CONTINUATION'}) as resume:
            self.assertEqual(C.produce()['status'],'PAGE_CONTINUATION')
        resume.assert_called_once_with(page['id'],self.cfg)
        self.assertEqual(page_path.read_bytes(),page_before);self.assertEqual(self.workers,[])


if __name__=='__main__':unittest.main()
