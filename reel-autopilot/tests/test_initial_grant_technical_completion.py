"""Offline scoped technical reallocation; no real services, media or uploads."""
from datetime import datetime, timedelta, timezone
import copy
import importlib.util
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
F=load('technical_fixture',BASE/'tests/test_creative_repair_continuation.py')
S=load('technical_adapter',BASE/'scripts/initial_grant_technical_completion.py')
C=F.C


class TechnicalTests(unittest.TestCase):
    bytes=F.ContinuationTests.bytes
    write=F.ContinuationTests.write
    def setUp(self):
        F.ContinuationTests.setUp(self)
        self.clock=datetime(2026,10,19,18,0,tzinfo=timezone.utc)
        self.stack.enter_context(patch.object(C,'_creative_repair_module',return_value=F.S))
        self.stack.enter_context(patch.dict(os.environ,{'INVOCATION_ID':'f'*32}))
        self.bytes(self.folder/'producer.log',b'COORDINATOR WORKER TIME BOUND:\n{"hardDeadlineUtc": "2026-10-19T17:50:06.083318+00:00", "handoffByUtc": "2026-10-19T17:48:06.083318+00:00", "maximumWorkerSeconds": 5700}\nNormal READY return.\n')
        self.bytes(self.folder/'reviewer.log',b'COORDINATOR WORKER TIME BOUND:\n{"hardDeadlineUtc": "2026-10-19T17:17:08.997591+00:00", "handoffByUtc": "2026-10-19T17:15:08.997591+00:00", "maximumWorkerSeconds": 1200}\nActual first independent review.\n')
        self.write(self.folder/'producer-result.json',{'status':'READY_FOR_REVIEW','projectPath':str(self.project),'provenance':{'runId':S.RUN_ID}})
        t=datetime.fromisoformat('2026-10-19T16:57:08.815057+00:00').timestamp();os.utime(self.folder/'producer-result.json',(t,t))
        held=self.project/'output/reel-caption-timing-held.mp4';(self.project/'output/reel.mp4').rename(held)
        original=self.project/'creative-repair-continuation-preserved';original.mkdir(mode=0o700)
        self.bytes(original/'artifact-0',b'Original immutable history')
        self.write(original/'audit.json',{'status':'PRESERVED','originalSnapshot':{'preserve':{'original':{'preservedPath':str(original/'artifact-0'),'sha256':C.sha(original/'artifact-0')}}}})
        self.run.update(failure='Creative continuation did not complete the same reel',productionWorkerGrantSeconds=5700,productionWorkerStartedAt='2026-10-19T16:15:06.078644+00:00',
            producerPhase={'runId':S.RUN_ID,'phase':'creative_repair_continuation_worker','phaseStartedAt':'2026-10-19T17:24:00.228811+00:00','workerGrantSeconds':1949,'serviceMainPID':99999999,'runStatus':'PRODUCING'},
            creativeRepairContinuation={'outcome':'BLOCKED','workerSecondsRemaining':0,'normalReturn':True,'interruptionClaimed':False,'originalWorkerGrantSeconds':2100,'elapsedWorkerSeconds':151,'workerSeconds':1949,'reservedAt':'2026-10-19T17:24:00.221599+00:00','workerReturnedAt':'2026-10-19T17:48:17.158908+00:00','auditPath':str(original/'audit.json'),'auditSha256':C.sha(original/'audit.json')})
        self.write(self.folder/'run.json',self.run)
        self.write(self.folder/'creative-repair-continuation-result.json',{'status':'BLOCKED','projectPath':str(self.project),'blockedReasons':['CAPACITY_HOLD: exact corrected caption export did not fit.'],'videoPath':str(held),'videoSha256':C.sha(held)})
        self.write(self.project/'qa/continuation-capacity-hold.json',{'status':'BLOCKED','currentCaptionCorrectionRendered':False,'currentProducerQAComplete':False,'published':False,'heldVideo':{'sha256':C.sha(held)}})
        self.bytes(self.project/'src/captions.json',b'corrected But/how cue')
        self.bytes(self.project/'src/timeline.json',b'unchanged24.5second timeline')
        self.bytes(self.project/'scripts/render-current.py',b'unchanged renderer')
        self.old_marker=copy.deepcopy(self.run['creativeRepairContinuation'])

    def intake(self):
        req=S.prepare_request(C);p=S.request_path(C);p.parent.mkdir(mode=0o700);self.write(p,req);return req
    def consume(self):
        with C.lock('producer') as acquired:
            self.assertTrue(acquired);return S.consume_locked(C,self.cfg)
    def successful_worker(self,*args,**kwargs):
        r=C.read(self.folder/'run.json');marker=r[S.FIELD]
        self.assertEqual(marker['allocatedTechnicalSeconds'],3177);self.assertTrue(marker['newScopedAllocation'])
        self.assertEqual(marker['aggregateUpperBoundSeconds'],7308);self.assertNotIn('newGrantSeconds',marker)
        self.assertEqual(r['creativeRepairContinuation'],self.old_marker)
        self.assertEqual((r['productionAttempt'],r['repairAttempts']),(1,1));self.assertEqual(args[5],3177/60)
        self.bytes(self.project/'output/reel.mp4',b'fully corrected current export')
        self.write(self.project/'delivery.json',{'status':'READY_FOR_REVIEW','producerQAComplete':True,'published':False,'projectPath':str(self.project),'sha256':C.sha(self.project/'output/reel.mp4'),'title':'Prince phone'})
        return {'status':'READY_FOR_REVIEW','projectPath':str(self.project),'videoSha256':C.sha(self.project/'output/reel.mp4')}

    def test_new_scoped_allocation_is_honest_bounded_and_one_use(self):
        before=(self.folder/'producer-result.json').read_bytes();req=self.intake();timing=req['snapshot']['timing']
        self.assertEqual(timing['initialElapsedCeilSeconds'],2523);self.assertEqual(timing['allocatedTechnicalSeconds'],3177)
        self.assertEqual(timing['initialExitedBeforeFirstReviewAt'],'2026-10-19T16:57:08.997591+00:00')
        self.assertEqual(timing['originalAggregateCeilingSeconds'],7800);self.assertFalse(timing['interruptionClaimed'])
        self.worker.side_effect=self.successful_worker;r=self.consume();self.assertEqual(r['status'],'READY')
        self.assertEqual((self.folder/'producer-result.json').read_bytes(),before)
        self.review.assert_called_once();self.assertIsNone(self.consume());self.worker.assert_called_once()

    def test_original_timing_or_new_allocation_tamper_fails_closed(self):
        req=self.intake();bad=copy.deepcopy(req);bad['allocatedTechnicalSeconds']=3178;self.write(S.request_path(C),bad)
        self.assertEqual(self.consume()['status'],'INITIAL_TECHNICAL_COMPLETION_HELD')
        self.write(S.request_path(C),req);self.bytes(self.folder/'reviewer.log',b'No trustworthy original exit upper bound')
        self.assertEqual(self.consume()['status'],'INITIAL_TECHNICAL_COMPLETION_HELD');self.worker.assert_not_called()

    def test_changed_voice_source_corrected_captions_or_old_reservation_refused(self):
        self.intake();self.bytes(self.project/'src/captions.json',b'different source cue')
        self.assertEqual(self.consume()['status'],'INITIAL_TECHNICAL_COMPLETION_HELD');self.worker.assert_not_called()

    def test_worker_cannot_change_narration_design_or_prior_consumed_history(self):
        self.intake()
        def changed(*args,**kwargs):
            r=self.successful_worker(*args,**kwargs);self.bytes(self.project/'public/audio/old-voice.mp3',b'changed narration');return r
        self.worker.side_effect=changed;r=self.consume();self.assertEqual(r['status'],'BLOCKED');self.review.assert_not_called()
        self.assertEqual(r['creativeRepairContinuation'],self.old_marker);self.assertIsNone(self.consume())

    def test_busy_service_active_project_expiry_or_missing_invocation_no_consumption(self):
        self.intake()
        with C.lock('archive') as acquired:
            self.assertTrue(acquired);self.assertEqual(self.consume()['status'],'INITIAL_TECHNICAL_COMPLETION_HELD')
        with patch.dict(os.environ,{'INVOCATION_ID':''}):self.assertEqual(self.consume()['status'],'INITIAL_TECHNICAL_COMPLETION_HELD')
        self.run['producerPhaseActive']=True;self.write(self.folder/'run.json',self.run)
        self.assertEqual(self.consume()['status'],'INITIAL_TECHNICAL_COMPLETION_HELD');self.worker.assert_not_called()

    def test_partial_audit_or_prior_publication_alias_cannot_replay(self):
        self.intake();self.write(self.root/'state/publications.json',[{'id':'other','projectPath':str(self.project)}])
        self.assertEqual(self.consume()['status'],'INITIAL_TECHNICAL_COMPLETION_HELD');self.worker.assert_not_called()
        self.write(self.root/'state/publications.json',[]);(self.project/'initial-technical-completion-preserved').mkdir()
        self.assertEqual(self.consume()['status'],'INITIAL_TECHNICAL_COMPLETION_HELD');self.worker.assert_not_called()

    def test_launch_failure_consumes_new_scope_once_without_resetting_old_scope(self):
        self.intake();self.worker.side_effect=RuntimeError('real launch failed');r=self.consume()
        self.assertEqual(r['status'],'BLOCKED');self.assertEqual(r['creativeRepairContinuation'],self.old_marker)
        self.assertEqual(r[S.FIELD]['allocatedTechnicalSecondsRemaining'],0);self.assertIsNone(self.consume());self.worker.assert_called_once()

    def test_current_media_is_renamed_once_and_in_project_history_counts(self):
        before=C._production_project_allocated_bytes(self.project);self.intake();self.worker.side_effect=self.successful_worker;r=self.consume()
        a=C.read(Path(r[S.FIELD]['auditPath']));entry=a['entries'][str(self.project/'qa/held-frame.jpg')]
        self.assertEqual(entry['operation'],'rename');self.assertEqual(Path(entry['preservedPath']).read_bytes(),b'original inspected image')
        self.assertTrue(Path(r[S.FIELD]['auditPath']).is_relative_to(self.project));self.assertGreaterEqual(C._production_project_allocated_bytes(self.project),before)
        self.assertGreaterEqual(C._require_production_disk.call_count,3)

    def test_liveness_uses_only_new_real_reservation_and_unchanged_aggregate_cap(self):
        phase={'runId':S.RUN_ID,'phase':S.PHASE,'phaseStartedAt':self.clock.isoformat(),'workerGrantSeconds':3177}
        r={'status':'PRODUCING','producerPhaseActive':True,'producerPhase':phase,S.FIELD:{'reservedAt':self.clock.isoformat(),'allocatedTechnicalSeconds':3177,'aggregateUpperBoundSeconds':7308}}
        self.assertTrue(S.active(C,r,phase,self.clock+timedelta(seconds=3176),self.cfg));self.assertFalse(S.active(C,r,phase,self.clock+timedelta(seconds=3177),self.cfg))

    def test_canonical_review_can_replace_live_paths_after_preserved_boundary(self):
        original=(self.folder/'reviewer.log').read_bytes();self.intake();self.worker.side_effect=self.successful_worker
        def current_review(*args,**kwargs):
            self.bytes(self.folder/'reviewer.log',b'Actual fresh independent review of current export')
            self.write(self.folder/'reviewer-result.json',{'status':'PASS','videoSha256':C.sha(self.project/'output/reel.mp4')})
        self.review.side_effect=current_review;r=self.consume();self.assertEqual(r['status'],'READY')
        audit=C.read(Path(r[S.FIELD]['auditPath']));saved=Path(audit['entries'][str(self.folder/'reviewer.log')]['preservedPath'])
        self.assertEqual(saved.read_bytes(),original)

    def test_pending_project_accounts_existing_bytes_before_canonical_admission(self):
        ticks=iter(self.clock+timedelta(microseconds=i) for i in range(1000))
        with patch.object(C,'NOW',side_effect=lambda:next(ticks)):
            req=self.intake();self.assertEqual(F.S._time(req['expiresAt'])-F.S._time(req['requestedAt']),timedelta(hours=2))
            with patch.object(C,'_initial_technical_module',return_value=S):
                self.assertEqual(C._pending_repair_project(C.runs()),self.project)
        self.worker.assert_not_called()


if __name__=='__main__':unittest.main()
