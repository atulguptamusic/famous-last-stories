"""Offline exact-run continuation tests; never invokes a live worker/service."""
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

BASE = Path(__file__).resolve().parents[1]
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module
S = load('creative_repair_test_adapter', BASE / 'scripts/creative_repair_continuation.py')
C = load('creative_repair_test_control', BASE / 'scripts/control.py')
CLARIFICATION = (BASE / 'requests' / S.REQUEST_ID / 'repair-creative-clarification.md').read_bytes()


class ContinuationTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack(); self.addCleanup(self.stack.close)
        self.temp = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.work = Path(self.temp); self.root = self.work / 'reel-autopilot'
        self.folder = self.root / 'runs' / S.RUN_ID; self.project = self.work / S.PROJECT
        for p in [self.folder, self.root/'state', self.root/'scripts', self.root/'config', self.root/'production', self.project/'qa', self.project/'research', self.project/'src', self.project/'scripts', self.project/'output', self.project/'public/audio', self.project/'public/clips']:
            p.mkdir(parents=True, exist_ok=True)
        self.clock = datetime(2026, 10, 19, 17, 12, tzinfo=timezone.utc)
        self.finished = datetime.fromisoformat('2026-10-19T17:04:49.471070+00:00')
        self.cfg = {'enabled': True, 'model': 'offline', 'reasoningEffort': 'high', 'maxReviewMinutes': 20}
        for name,value in [('ROOT',self.root),('WORK',self.work),('NOW',lambda:self.clock)]:
            self.stack.enter_context(patch.object(C,name,value))
        self.stack.enter_context(patch.object(C,'assert_enabled',return_value=self.cfg))
        self.stack.enter_context(patch.object(C.REVIEW_ACTIVATION,'validate_run',return_value={'mode':'independent'}))
        self.process = self.stack.enter_context(patch.object(C,'_blocked_project_process_snapshot',return_value={'stoppedProducerAndProjectProcesses':True}))
        self.stack.enter_context(patch.object(C,'_require_production_disk'))
        self.stack.enter_context(patch.object(C,'_production_disk_budget',return_value={'minimumFreeBytes':1000}))
        self.disk = self.stack.enter_context(patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=10**9)))
        self.worker = self.stack.enter_context(patch.object(C,'worker',side_effect=AssertionError('No real worker permitted')))
        self.review = self.stack.enter_context(patch.object(C,'review_project'))
        self.stack.enter_context(patch.object(C,'_check_requested_artist'))
        self.stack.enter_context(patch.object(C,'_finish_production_request'))
        self.stack.enter_context(patch.object(C,'notify'))
        self.stack.enter_context(patch.object(C,'publish',side_effect=AssertionError('No publication permitted')))
        self.stack.enter_context(patch.object(C.subprocess,'Popen',side_effect=AssertionError('No subprocess permitted')))
        self.write(self.root/'config/authorization.json',{'authorized':True,'autonomousCreation':True,'autonomousReview':True})
        self.write(self.root/'config/settings.json',self.cfg)
        self.bytes(self.root/'scripts/control.py',b'# Offline generation.\n')
        self.bytes(self.root/'production/worker-prompt.md',b'Complete real QA; no publication.\n')
        self.brief = self.root/'requests'/S.REQUEST_ID/'repair-creative-clarification.md'
        self.bytes(self.brief,CLARIFICATION)
        original = self.brief.with_name('production-brief.md'); self.bytes(original,b'Original Prince phone story scope.\n')
        source = self.brief.parent/'research/original.mp4'; self.bytes(source,b'unchanged original interview',0o664)
        self.source = source
        self.write(self.project/'research/sources.json',{'sources':[{'file':str(source),'sha256':C.sha(source)}]})
        self.bytes(self.project/'public/audio/old-voice.mp3',b'old voice')
        self.bytes(self.project/'public/audio/final-mix.m4a',b'old canonical mix')
        self.bytes(self.project/'public/clips/old.mp4',b'old prepared clip')
        self.bytes(self.project/'output/reel.mp4',b'original held export')
        self.bytes(self.project/'qa/held-frame.jpg',b'original inspected image')
        self.write(self.project/'qa/production-review.json',{'status':'BLOCKED','unresolvedIssues':['Opening is too slow']})
        self.write(self.project/'delivery.json',{'status':'READY_FOR_REVIEW','published':False,'projectPath':str(self.project),'sha256':C.sha(self.project/'output/reel.mp4'),'title':'Prince phone'})
        self.focus = self.root/'state/focus.json'; self.write(self.focus,{'artist':'Prince'})
        self.focus_brief = self.root/'requests/focus.md'; self.bytes(self.focus_brief,b'Prince focus')
        self.normal = self.root/'state/normal.json'; self.write(self.normal,{'mode':'direct'})
        self.activation = self.root/'state/review.json'; self.write(self.activation,{'mode':'independent'})
        self.write(self.folder/'reviewer-result.json',{'status':'BLOCKED','unresolvedIssues':['Opening too late']})
        self.bytes(self.folder/'reviewer.log',b'Actual first review history')
        self.bytes(self.folder/'producer.log',b'Actual producer history')
        self.bytes(self.folder/'repair.log',b'Normal repair returned BLOCKED')
        self.write(self.folder/'repair-result.json',{'status':'BLOCKED','projectPath':str(self.project),'blockedReasons':['CONTRACT_CONFLICT: existing duration choice needs clarification.'],'reason':'No repair was performed'})
        os.utime(self.folder/'repair-result.json',(self.finished.timestamp()-.1,)*2)
        self.run={'id':S.RUN_ID,'status':'BLOCKED','productionAttempt':1,'repairAttempts':1,
                  'failure':'Repair did not finish the same reel','producerPhaseActive':False,
                  'createdAt':'2026-10-19T16:15:06+00:00','updatedAt':self.finished.isoformat(),
                  'projectPath':str(self.project),'videoSha256':C.sha(self.project/'output/reel.mp4'),
                  'producerPhase':{'runId':S.RUN_ID,'phase':'repair_worker','phaseStartedAt':'2026-10-19T17:02:18.675290+00:00','workerGrantSeconds':2100,'serviceMainPID':99999999,'runStatus':'REVIEWING'},
                  'productionRequest':{'id':S.REQUEST_ID,'runId':S.RUN_ID,'artist':'Prince','briefPath':str(original),'briefSha256':C.sha(original)},
                  'artistFocus':{'artist':'Prince','focusPath':str(self.focus),'focusSha256':C.sha(self.focus),'briefPath':str(self.focus_brief),'briefSha256':C.sha(self.focus_brief)},
                  'normalRoutePolicy':{'path':str(self.normal),'sha256':C.sha(self.normal)},
                  'independentReviewActivation':{'mode':'independent','path':str(self.activation),'sha256':C.sha(self.activation)}}
        self.write(self.folder/'run.json',self.run)

    def write(self,path,value):
        C.write(path,value);path.chmod(0o600)
    def bytes(self,path,value,mode=0o600):
        path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(value);path.chmod(mode)
    def intake(self):
        request=S.prepare_request(C,self.brief);p=S.request_path(C);p.parent.mkdir(mode=0o700);self.write(p,request);return request
    def consume(self):
        with C.lock('producer') as acquired:
            self.assertTrue(acquired);return S.consume_locked(C,self.cfg)
    def successful_worker(self,*args,**kwargs):
        run=C.read(self.folder/'run.json')
        self.assertEqual(run['productionAttempt'],1);self.assertEqual(run['repairAttempts'],1)
        marker=run[S.FIELD]
        self.assertEqual(marker['workerSeconds'],1949);self.assertTrue(Path(marker['auditPath']).is_file())
        self.assertEqual(args[5],1949/60)
        self.bytes(self.project/'output/reel.mp4',b'new complete creative export')
        self.bytes(self.project/'public/audio/final-mix.m4a',b'new canonical mix')
        self.write(self.project/'delivery.json',{'status':'READY_FOR_REVIEW','published':False,'projectPath':str(self.project),'sha256':C.sha(self.project/'output/reel.mp4'),'title':'Prince phone revised'})
        return {'status':'READY_FOR_REVIEW','projectPath':str(self.project),'videoSha256':C.sha(self.project/'output/reel.mp4')}

    def test_exact_unused_grant_from_normal_return_no_new_attempt_and_replay(self):
        request=self.intake();self.assertEqual(request['snapshot']['remainingWorkerSeconds'],1949)
        self.worker.side_effect=self.successful_worker
        result=self.consume();self.assertEqual(result['status'],'READY')
        self.assertEqual(result['productionAttempt'],1);self.assertEqual(result['repairAttempts'],1)
        self.review.assert_called_once();self.assertIsNone(self.consume());self.worker.assert_called_once()
        audit=C.read(Path(result[S.FIELD]['auditPath']))
        self.assertTrue(audit['normalReturn']);self.assertFalse(audit['interruptionClaimed'])
        self.assertEqual(json.loads(Path(audit['originalSnapshot']['preserve'][str(self.folder/'run.json')]['preservedPath']).read_text())['status'],'BLOCKED')

    def test_request_uses_one_timestamp_when_real_clock_advances_between_calls(self):
        ticks=iter(self.clock+timedelta(microseconds=n) for n in range(1000))
        with patch.object(C,'NOW',side_effect=lambda:next(ticks)):
            request=self.intake()
            self.assertEqual(S._time(request['expiresAt'])-S._time(request['requestedAt']),timedelta(hours=2))
            current,_=S._pending(C,self.cfg)
            self.assertEqual(current,request)
        self.worker.assert_not_called()

    def test_media_moved_once_metadata_baseline_copied_and_canonical_mix_can_change(self):
        before=C._production_project_allocated_bytes(self.project)
        self.intake();self.worker.side_effect=self.successful_worker;result=self.consume()
        self.assertEqual(result['status'],'READY')
        self.assertTrue(Path(result[S.FIELD]['auditPath']).is_relative_to(self.project))
        self.assertGreaterEqual(C._production_project_allocated_bytes(self.project),before)
        self.assertGreaterEqual(C._require_production_disk.call_count,3)
        audit=C.read(Path(result[S.FIELD]['auditPath']))
        for original in [self.project/'output/reel.mp4',self.project/'qa/held-frame.jpg',self.project/'public/audio/final-mix.m4a']:
            entry=audit['originalSnapshot']['preserve'][str(original)]
            self.assertEqual(entry['preservation'],'same_filesystem_rename');self.assertEqual(C.sha(Path(entry['preservedPath'])),entry['sha256'])
        self.assertFalse((self.project/'qa/held-frame.jpg').exists())
        self.assertEqual((self.project/'public/clips/old.mp4').read_bytes(),b'old prepared clip')
        self.assertEqual(self.source.stat().st_mode&0o777,0o664)

    def test_active_worker_or_busy_guard_never_launches(self):
        self.intake();self.run['producerPhaseActive']=True;self.write(self.folder/'run.json',self.run)
        self.assertEqual(self.consume()['status'],'CREATIVE_REPAIR_CONTINUATION_HELD');self.worker.assert_not_called()
        self.write(self.folder/'run.json',dict(self.run,producerPhaseActive=False))
        with C.lock('archive') as acquired:
            self.assertTrue(acquired);self.assertEqual(self.consume()['status'],'CREATIVE_REPAIR_CONTINUATION_HELD')
        self.worker.assert_not_called()

    def test_time_tamper_expiry_or_added_attempt_is_rejected(self):
        request=self.intake()
        for field,value in [('newRepairAttempts',1),('newProductionAttempts',1),('expiresAt',(self.clock-timedelta(seconds=1)).isoformat())]:
            modified=dict(request);modified[field]=value;self.write(S.request_path(C),modified)
            self.assertEqual(self.consume()['status'],'CREATIVE_REPAIR_CONTINUATION_HELD')
        modified=json.loads(json.dumps(request));modified['snapshot']['remainingWorkerSeconds']=2100;self.write(S.request_path(C),modified)
        self.assertEqual(self.consume()['status'],'CREATIVE_REPAIR_CONTINUATION_HELD');self.worker.assert_not_called()

    def test_tampered_clarification_policy_or_export_never_consumes(self):
        self.intake();self.bytes(self.brief,b'Changed creative scope')
        self.assertEqual(self.consume()['status'],'CREATIVE_REPAIR_CONTINUATION_HELD');self.worker.assert_not_called()
        self.assertFalse((self.project/'creative-repair-continuation-preserved').exists())

    def test_existing_attempt_artifacts_or_project_alias_ledger_fail_closed(self):
        self.intake();self.bytes(self.folder/S.RESULT,b'previous partial continuation')
        self.assertEqual(self.consume()['status'],'CREATIVE_REPAIR_CONTINUATION_HELD');self.worker.assert_not_called()
        (self.folder/S.RESULT).unlink();self.write(self.root/'state/publications.json',[{'id':'other','projectPath':str(self.project)}])
        self.assertEqual(self.consume()['status'],'CREATIVE_REPAIR_CONTINUATION_HELD');self.worker.assert_not_called()

    def test_worker_cannot_mutate_coordinator_counters_or_skip_real_review(self):
        self.intake()
        def tamper(*args,**kwargs):
            result=self.successful_worker(*args,**kwargs);run=C.read(self.folder/'run.json');run['repairAttempts']=0;self.write(self.folder/'run.json',run);return result
        self.worker.side_effect=tamper;result=self.consume()
        self.assertEqual(result['status'],'BLOCKED');self.review.assert_not_called()
        self.assertEqual(result['repairAttempts'],1);self.assertIsNone(self.consume())

    def test_failed_launch_spends_once_without_new_repair_or_replay(self):
        self.intake();self.worker.side_effect=RuntimeError('Launch failed')
        result=self.consume();self.assertEqual(result['status'],'BLOCKED');self.assertEqual(result['repairAttempts'],1)
        self.assertIsNone(self.consume());self.worker.assert_called_once();self.review.assert_not_called()

    def test_group_writable_data_is_hash_authenticated_but_changed_or_world_writable_is_rejected(self):
        digest=C.sha(self.source);self.assertEqual(S._data(self.source,self.work,digest),digest)
        self.bytes(self.source,b'changed source',0o664)
        with self.assertRaises(AssertionError):S._data(self.source,self.work,digest)
        self.source.chmod(0o666)
        with self.assertRaises(AssertionError):S._data(self.source,self.work,C.sha(self.source))

    def test_data_changed_during_stream_read_and_unsafe_authority_fail_closed(self):
        original=S.hashlib.file_digest;digest=C.sha(self.source)
        def changed(handle,algorithm):
            result=original(handle,algorithm);self.source.write_bytes(b'changed during read');return result
        with patch.object(S.hashlib,'file_digest',side_effect=changed):
            with self.assertRaises(AssertionError):S._data(self.source,self.work,digest)
        self.root.joinpath('config/authorization.json').chmod(0o664)
        with self.assertRaises(AssertionError):S.prepare_request(C,self.brief)
        self.worker.assert_not_called()

    def test_actual_reserved_phase_deadline_not_original_run_age_controls_liveness(self):
        phase={'runId':S.RUN_ID,'phase':S.PHASE,'phaseStartedAt':self.clock.isoformat(),'workerGrantSeconds':1949}
        reservation={'reservedAt':self.clock.isoformat(),'workerSeconds':1949,'elapsedWorkerSeconds':151}
        run={'status':'PRODUCING','producerPhaseActive':True,'producerPhase':phase,S.FIELD:reservation}
        self.assertTrue(S.active(C,run,phase,self.clock+timedelta(seconds=1948),self.cfg))
        self.assertFalse(S.active(C,run,phase,self.clock+timedelta(seconds=1949),self.cfg))


if __name__=='__main__':unittest.main()
