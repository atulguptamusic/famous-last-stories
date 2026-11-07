"""Isolated coordinator regression tests. Never calls accounts, proxy or Codex.

Run: python3 -m unittest discover -s reel-autopilot/tests -p test_coordinator.py -v
"""
import ast
import importlib.util
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import types
import unittest
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    result=importlib.util.module_from_spec(spec);sys.modules[name]=result;spec.loader.exec_module(result);return result
C=load('coordinator_under_test',BASE/'scripts/control.py')
P=load('publisher_under_test',BASE/'scripts/publisher.py')
def dt(s):return datetime.fromisoformat(s)
def write(path,data):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(data))

class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.cfg={'timezone':'America/New_York','targetDailyReels':8,'minimumGapMinutes':105,'missedSlotGraceMinutes':75,'publishNowFirstRun':False,'slots':['07:00','09:00','11:00','13:00','15:00','17:00','19:00','21:00']}
    def test_initial_authorized_run_is_once(self):
        self.cfg['publishNowFirstRun']=True
        self.assertEqual(C.due_slot(dt('2026-10-03T09:00:00+00:00'),self.cfg,[],[]),'initial-immediate')
        self.assertIsNone(C.due_slot(dt('2026-10-03T09:00:00+00:00'),self.cfg,[],[{'slot':'initial-immediate','publishStartedAt':'2026-10-03T08:00:00+00:00'}]))
    def test_slot_uses_eastern_dst_offset(self):
        for clock,key in [('2026-10-31T11:00:00+00:00','2026-10-31T07:00'),('2026-11-01T12:00:00+00:00','2026-11-01T07:00'),('2027-03-14T11:00:00+00:00','2027-03-14T07:00')]:
            self.assertEqual(C.due_slot(dt(clock),self.cfg,[],[]),key)
    def test_missed_slot_expires_without_burst(self):
        self.assertIsNone(C.due_slot(dt('2026-10-03T12:16:00+00:00'),self.cfg,[],[]))
        self.assertEqual(C.due_slot(dt('2026-10-03T13:00:00+00:00'),self.cfg,[],[]),'2026-10-03T09:00')
    def test_attempted_slot_not_reused_even_without_ledger(self):
        self.assertIsNone(C.due_slot(dt('2026-10-03T11:01:00+00:00'),self.cfg,[],[{'slot':'2026-10-03T07:00','publishStartedAt':'2026-10-03T11:00:00+00:00'}]))
    def test_minimum_gap_spans_midnight(self):
        ledger=[{'at':'2026-10-03T10:30:00+00:00'}]
        self.assertIsNone(C.due_slot(dt('2026-10-03T11:00:00+00:00'),self.cfg,ledger,[]))
    def test_cap_counts_local_day_not_utc(self):
        ledger=[{'at':f'2026-10-03T{hour:02}:00:00+00:00'} for hour in range(4,12)]
        self.assertIsNone(C.due_slot(dt('2026-10-04T01:00:00+00:00'),self.cfg,ledger,[]))
        # UTC Oct3 at02:00 belongs to prior Eastern calendar date.
        ledger=[{'at':'2026-10-03T02:00:00+00:00'}]*8
        self.assertEqual(C.due_slot(dt('2026-10-03T11:00:00+00:00'),self.cfg,ledger,[]),'2026-10-03T07:00')

class CoordinatorStateTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.work=Path(self.temp.name);self.root=self.work/'reel-autopilot'
        for name in ['runs','state','config','production']:(self.root/name).mkdir(parents=True,exist_ok=True)
        self.cfg=json.loads((BASE/'tests/fixtures/legacy-settings.json').read_text());self.cfg.update(enabled=True,publishNowFirstRun=False,minFreeDiskMB=1)
        self.clock=dt('2026-10-03T11:00:00+00:00')
        self.addCleanup(patch.stopall)
        patch.object(C,'ROOT',self.root).start();patch.object(C,'WORK',self.work).start();patch.object(C,'NOW',lambda:self.clock).start()
        patch.object(C,'assert_enabled',lambda:self.cfg).start();patch.object(C,'notify',lambda *a,**k:None).start()
    def run_record(self,rid,status='READY'):
        project=self.work/('remotion-auto-'+rid);(project/'publish').mkdir(parents=True)
        record={'id':rid,'status':status,'createdAt':'2026-10-03T07:00:00+00:00','title':'Test '+rid,'projectPath':str(project),'videoSha256':'fake'}
        C.put(record);return record,project
    def test_simultaneous_status_writes_use_distinct_tempfiles(self):
        target=self.root/'state/status.json';barrier=threading.Barrier(2)
        original=Path.replace
        def synchronized_replace(source,destination):
            if Path(destination)==target:barrier.wait(timeout=3)
            return original(source,destination)
        with patch.object(Path,'replace',synchronized_replace),ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(C.write,target,{'writer':i,'payload':'x'*5000}) for i in range(2)]
            for future in futures:future.result()
        self.assertIn(json.loads(target.read_text())['writer'],[0,1])
    def test_partial_upload_consumes_slot_and_spacing(self):
        record,project=self.run_record('partial')
        def publish(project,run):
            write(project/'publish/facebook-upload-attempt.json',{'video_id':'fake-only'});raise RuntimeError('Simulated YouTube failure')
        patch.object(C,'module',lambda *a:types.SimpleNamespace(pre_reservation_runtime=lambda project:{'status':'PASS'},publish_project=publish)).start()
        result=C.publish();self.assertEqual(result['status'],'PUBLICATION_HELD')
        ledger=C.publications();self.assertEqual(len(ledger),1);self.assertEqual(ledger[0]['slot'],'2026-10-03T07:00')
        self.assertEqual(C.publish()['status'],'NOTHING_READY')
    def test_runtime_failure_keeps_ordinary_ready_without_slot_reservation(self):
        record,project=self.run_record('runtime-held')
        path=self.root/'runs'/record['id']/'run.json';before=path.read_bytes();calls=[]
        def runtime(project):raise RuntimeError('Offline runtime unavailable')
        with patch.object(C,'module',lambda *a:types.SimpleNamespace(pre_reservation_runtime=runtime,publish_project=lambda *a:calls.append(a))):
            result=C.publish()
        self.assertEqual(result['status'],'PUBLISHER_RUNTIME_HELD')
        self.assertEqual(path.read_bytes(),before);self.assertEqual(C.publications(),[]);self.assertEqual(calls,[])
        self.assertEqual(list((project/'publish').iterdir()),[])
    def test_crashed_inflight_upload_reserves_spacing(self):
        self.run_record('ready')
        record,_=self.run_record('crashed','PUBLISHING')
        record.update(slot='initial-immediate',publishStartedAt='2026-10-03T10:58:00+00:00');C.put(record)
        called=[]
        patch.object(C,'module',lambda *a:types.SimpleNamespace(pre_reservation_runtime=lambda project:{'status':'PASS'},publish_project=lambda *x:called.append(x))).start()
        self.assertEqual(C.publish()['status'],'WAITING_FOR_SLOT');self.assertEqual(called,[])
        self.assertEqual(len(C.publications()),1)
    def test_crashed_inflight_uploads_count_daily_cap(self):
        self.clock=dt('2026-10-04T01:00:00+00:00');self.run_record('ready')
        for i,hour in enumerate(range(5,13)):
            record,_=self.run_record('crashed-'+str(i),'PUBLISHING')
            record.update(slot='old'+str(i),publishStartedAt=f'2026-10-03T{hour:02}:00:00+00:00');C.put(record)
        called=[]
        patch.object(C,'module',lambda *a:types.SimpleNamespace(pre_reservation_runtime=lambda project:{'status':'PASS'},publish_project=lambda *x:called.append(x))).start()
        self.assertEqual(C.publish()['status'],'WAITING_FOR_SLOT');self.assertEqual(called,[])
        self.assertEqual(len(C.publications()),8)
    def test_platform_quota_hold_prevents_new_dual_upload(self):
        self.run_record('quota-held');write(self.root/'state/platform-hold.json',{'reason':'uploadLimitExceeded','until':'2026-10-04T08:00:00+00:00'})
        called=[]
        def publish(project,run):called.append(run['id']);return {'status':'PUBLISHED_VERIFIED'}
        patch.object(C,'module',lambda *a:types.SimpleNamespace(pre_reservation_runtime=lambda project:{'status':'PASS'},publish_project=publish)).start()
        C.publish();self.assertEqual(called,[],'Known upload quota hold must be honored before another Facebook/YouTube pair')
    def test_dead_producer_records_do_not_stall_queue_forever(self):
        for rid in ['old-a','old-b']:
            record,_=self.run_record(rid,'PRODUCING');record['createdAt']='2026-10-01T07:00:00+00:00';C.put(record)
        (self.root/'production/worker-prompt.md').write_text('Fake test prompt')
        patch.object(C,'worker',side_effect=RuntimeError('Fake worker never runs')).start()
        result=C.produce();self.assertNotEqual(result['status'],'QUEUE_SUFFICIENT','Orphaned PRODUCING records must be reconciled instead of permanently counting toward queue target')
    def test_failed_full_analytics_refresh_has_backoff(self):
        calls=[]
        def process(command,**kwargs):
            calls.append(command);return types.SimpleNamespace(returncode=1,stdout='simulated read failure',stderr='')
        patch.object(C.subprocess,'run',process).start()
        C.maintain();C.maintain()
        self.assertEqual(sum('refresh' in c for c in calls),1,'An API failure must not trigger a full audit at every maintenance wake')
    def test_strategy_failure_preserves_successful_analytics_notification(self):
        notices=[]
        patch.object(C,'notify',lambda event_id,kind,*a,**k:notices.append(kind)).start()
        patch.object(C.subprocess,'run',lambda *a,**k:types.SimpleNamespace(returncode=0,stdout='',stderr='')).start()
        patch.object(C,'adapt_strategy',side_effect=RuntimeError('simulated strategy worker failure')).start()
        result=C.maintain()
        self.assertEqual(result['status'],'MAINTAINED')
        self.assertIn('analytics_report',notices,'A strategy worker failure must not suppress the completed owner report')
    def test_repair_rejects_any_prior_upload(self):
        record,project=self.run_record('20261003T070000Z','BLOCKED')
        record['publishStartedAt']='2026-10-03T08:00:00+00:00';C.put(record)
        with self.assertRaises(AssertionError):C.repair_existing(record['id'])
    def test_repair_is_bounded_to_one_same_project_attempt(self):
        record,project=self.run_record('20261003T070000Z','BLOCKED')
        (self.root/'production/worker-prompt.md').write_text('Fixture repair contract')
        write(project/'delivery.json',{'title':'Fixed fixture','sha256':'fresh-fixture-hash'})
        patch.object(C,'worker',return_value={'status':'READY_FOR_REVIEW','projectPath':str(project)}).start()
        patch.object(C,'review_project',lambda *a:None).start()
        result=C.repair_existing(record['id'])
        self.assertEqual(result['status'],'READY');self.assertEqual(result['repairAttempts'],1)
        result['status']='BLOCKED';C.put(result)
        with self.assertRaises(AssertionError):C.repair_existing(record['id'])

class PublisherGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.work=Path(self.temp.name);self.root=self.work/'reel-autopilot';self.project=self.work/'remotion-auto-test'
        for path in [self.root/'config',self.project/'output',self.project/'scripts',self.project/'qa',self.project/'research']:path.mkdir(parents=True)
        self.addCleanup(patch.stopall);patch.object(P,'ROOT',self.root).start();patch.object(P,'WORK',self.work).start()
        self.auth=json.loads((BASE/'tests/fixtures/legacy-authorization.json').read_text());write(self.root/'config/authorization.json',self.auth);write(self.root/'config/settings.json',{'enabled':True})
        self.video=self.project/'output/test.mp4';self.video.write_bytes(b'local fixture only, never uploaded')
        self.cover=self.project/'output/cover.jpg';self.cover.write_bytes(b'fixture cover')
        self.d={'video':str(self.video),'cover':str(self.cover),'sha256':P.sha(self.video),'compositionId':'TestComposition','durationSeconds':28.2,'title':'Test title'}
        write(self.project/'delivery.json',self.d)
        self.draft={'title':'Test title','youtubeTitle':'Test title #Shorts','youtubeDescription':'test source https://example.test','facebookDescription':'test source https://example.test'}
        write(self.project/'output/post-draft.json',self.draft)
        write(self.project/'qa/cover-selection.json',{'sha256':P.sha(self.cover)})
        write(self.project/'research/autopilot-topic.json',{'artistTerms':['Beatles'],'duplicateTerms':['fixture story phrase','another fixture detail']})
        write(self.project/'qa/autopilot-gate.json',{'status':'READY_TO_PUBLISH','videoSha256':P.sha(self.video),'authorizationSha256':P.sha(self.root/'config/authorization.json'),'evidenceSha256':{str(self.project/'output/post-draft.json'):P.sha(self.project/'output/post-draft.json')}})
    def test_generated_manifests_never_schedule(self):
        p=P.prepare(self.project,{'id':'fixture'})
        for name in ['facebook-upload.json','youtube-upload.json','facebook-batch.json']:
            data=json.loads((p/name).read_text())
            self.assertTrue(set(data).isdisjoint({'publish_at','publishAt','scheduled_publish_time','scheduledPublishTime'}))
        self.assertEqual(json.loads((p/'youtube-upload.json').read_text())['privacy_status'],'private')
    def test_existing_attempt_blocks_duplicate_prepare(self):
        folder=self.project/'publish';folder.mkdir();write(folder/'facebook-upload-attempt.json',{'state':'pending'})
        with self.assertRaises(AssertionError):P.prepare(self.project,{'id':'fixture'})
    def test_changed_video_hash_blocks_prepare(self):
        self.video.write_bytes(b'modified')
        with self.assertRaises(AssertionError):P.prepare(self.project,{'id':'fixture'})
    def test_changed_evidence_blocks_runtime_assets(self):
        p=P.prepare(self.project,{'id':'fixture'})
        tree=ast.parse((self.project/'scripts/publish.py').read_text())
        fn=next(v for v in tree.body if isinstance(v,ast.FunctionDef) and v.name=='check_assets')
        config=types.SimpleNamespace(video=self.video,thumbnail=self.cover,title=self.draft['youtubeTitle'],privacy_status='private',publish_at=None)
        fake=types.SimpleNamespace(read=lambda path:json.loads(Path(path).read_text()),yt=types.SimpleNamespace(load_config=lambda path:config),MANIFEST=p/'youtube-upload.json',PUBLISH=p,CHANNEL=self.auth['youtubeChannelId'],PAGE=self.auth['facebookPageId'])
        env={'os':os,'Path':Path,'PROJECT':self.project,'p':fake,'sha':P.sha,'DIGEST':P.sha(self.video),'VIDEO':self.video,'TITLE':config.title,'AUTHORIZATION_SHA256':P.sha(p/'authorization.json')}
        exec(compile(ast.Module(body=[fn],type_ignores=[]),'isolated_asset_guard','exec'),env)
        with patch.dict(os.environ,{'HTTPS_PROXY':'http://fixture.test:1234','HTTP_PROXY':'http://fixture.test:1234','http_proxy':'http://fixture.test:1234','https_proxy':'http://fixture.test:1234','NO_PROXY':'','no_proxy':''}):
            env['check_assets']()
            (self.project/'output/post-draft.json').write_text('{"changed":true}')
            with self.assertRaises(AssertionError):env['check_assets']()
    def test_timeout_stops_uploader_descendants(self):
        """Real local processes demonstrate wrapper-timeout behavior; no network."""
        (self.project/'publish').mkdir();marker=self.project/'child-survived.txt';pidfile=self.project/'child.pid'
        child="import os,time;from pathlib import Path;Path("+repr(str(pidfile))+").write_text(str(os.getpid()));time.sleep(.65);Path("+repr(str(marker))+").write_text('survived')"
        wrapper="import subprocess,sys,time\np=subprocess.Popen([sys.executable,'-c',"+repr(child)+"])\ntime.sleep(5)\n"
        (self.project/'scripts/us-route.py').write_text(wrapper)
        try:
            with self.assertRaises((subprocess.TimeoutExpired,RuntimeError,AssertionError)):P.action(self.project,'facebook',timeout=.3)
            time.sleep(.8)
            self.assertFalse(marker.exists(),'Uploader child survived timeout; coordinator must terminate the process group')
        finally:
            if pidfile.exists():
                try:os.kill(int(pidfile.read_text()),signal.SIGKILL)
                except ProcessLookupError:pass
    def test_timeout_stops_descendant_that_ignores_sigterm(self):
        (self.project/'publish').mkdir();marker=self.project/'resistant-child-survived.txt';pidfile=self.project/'resistant-child.pid'
        child="import os,time,signal;from pathlib import Path;signal.signal(signal.SIGTERM,signal.SIG_IGN);Path("+repr(str(pidfile))+").write_text(str(os.getpid()));time.sleep(.65);Path("+repr(str(marker))+").write_text('survived')"
        wrapper="import subprocess,sys,time\np=subprocess.Popen([sys.executable,'-c',"+repr(child)+"])\ntime.sleep(5)\n"
        (self.project/'scripts/us-route.py').write_text(wrapper)
        try:
            with self.assertRaises((subprocess.TimeoutExpired,RuntimeError,AssertionError)):P.action(self.project,'facebook',timeout=.3)
            time.sleep(.8)
            self.assertFalse(marker.exists(),'Wrapper exited on TERM but descendant survived; group KILL must not depend solely on wrapper.wait timeout')
        finally:
            if pidfile.exists():
                try:os.kill(int(pidfile.read_text()),signal.SIGKILL)
                except ProcessLookupError:pass

if __name__=='__main__':unittest.main()
