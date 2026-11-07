"""Offline exact caption scope, remote history and stricter phase allocation."""
from datetime import datetime,timedelta,timezone
import copy
import importlib.util
import json
import os
from pathlib import Path
import types
import unittest
from unittest.mock import Mock,patch

BASE=Path(__file__).resolve().parents[1]
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
F=load('p08_initial_fixture',BASE/'tests/test_initial_grant_technical_completion.py')
S=load('p08_adapter',BASE/'scripts/prince_caption_scope_correction.py')
C=F.C
REAL_BUDGET=C._production_disk_budget


class CaptionScopeTests(unittest.TestCase):
    bytes=F.TechnicalTests.bytes
    write=F.TechnicalTests.write
    def setUp(self):
        F.TechnicalTests.setUp(self);self.clock=datetime(2026,10,19,19,0,tzinfo=timezone.utc)
        self.cfg.update(maxDiskMBPerProject=350,minFreeDiskMB=1500)
        self.write(self.root/'config/settings.json',self.cfg)
        self.write(self.root/'storage/library-config.json',{'schema_version':1,'authorized':True,'enabled':True,'workspace':str(self.work),'disk_reserve_bytes':S.RESERVE_BYTES})
        self.stack.enter_context(patch.object(C,'_initial_technical_module',return_value=F.S))
        self.stack.enter_context(patch.object(C,'_p08_caption_module',return_value=S))
        self.stack.enter_context(patch.object(C,'_production_disk_budget',REAL_BUDGET))
        self.disk.return_value=types.SimpleNamespace(free=10**10)
        self.bytes(self.project/'output/reel.mp4',b'latest normal reviewed held export')
        latest=self.project/'initial-technical-completion-preserved';latest.mkdir(mode=0o700)
        self.bytes(latest/'artifact-0',b'local retained technical history')
        self.write(latest/'audit.json',{'status':'PRESERVED','entries':{'original':{'preservedPath':str(latest/'artifact-0'),'sha256':C.sha(latest/'artifact-0')}}})
        self.run.update(failure='Independent review held this reel: caption face-clearance failure',videoSha256=C.sha(self.project/'output/reel.mp4'),producerPhase={'runId':S.RUN_ID,'phase':'independent_review','phaseStartedAt':'2026-10-19T18:16:33.578875+00:00','workerGrantSeconds':1200,'runStatus':'REVIEWING','serviceMainPID':99999999},
            initialTechnicalCompletion={'outcome':'BLOCKED','allocatedTechnicalSecondsRemaining':0,'allocatedTechnicalSeconds':3177,'newScopedAllocation':True,'reservedAt':'2026-10-19T18:03:20.782257+00:00','workerReturnedAt':'2026-10-19T18:16:33.206055+00:00','observedPriorWorkerElapsedCeilSeconds':4131,'aggregateUpperBoundSeconds':7308,'originalAggregateCeilingSeconds':7800,'auditPath':str(latest/'audit.json'),'auditSha256':C.sha(latest/'audit.json')})
        self.bytes(self.folder/'initial-technical-completion.log',b'COORDINATOR WORKER TIME BOUND:\n{"hardDeadlineUtc": "2026-10-19T18:56:17.789025+00:00", "handoffByUtc": "2026-10-19T18:54:17.789025+00:00", "maximumWorkerSeconds": 3177.0}\nNormal READY return then actual review hold.\n')
        self.write(self.folder/'initial-technical-completion-result.json',{'status':'READY_FOR_REVIEW','projectPath':str(self.project),'videoSha256':self.run['videoSha256']})
        self.write(self.folder/'reviewer-result.json',{'status':'BLOCKED','videoSha256':self.run['videoSha256'],'unresolvedIssues':['Caption face-clearance failure in shot c10: actual frame561 crosses lower face.']})
        self.write(self.project/'qa/production-review.json',C.read(self.folder/'reviewer-result.json'))
        self.bytes(self.project/'src/Captions.tsx',b"const style={top:shot?.captionY??p.captionY,fontSize:p.fontSize};\n")
        self.pages=[{'id':'p08','startMs':18300,'endMs':19100,'fontSize':60,'captionY':1300,'lines':[[0,1,2,3,4]],'words':[{'text':x}for x in ('But','how','do','you','survive')]},{'id':'p09','captionY':1300,'text':'unchanged following two-line question'}]
        self.write(self.project/'src/caption-pages.json',self.pages)
        private=self.root/'state/private-working-history'/S.RUN_ID;private.mkdir(parents=True,mode=0o700)
        self.write(private/'manifest.json',{'purpose':'owner_private_working_history_v1','publicationVerified':False})
        self.write(private/'offload-receipt.json',{'status':'OFFLOADED_VERIFIED','publicationVerified':False})
        remote=self.project/'creative-repair-continuation-preserved/artifact-0';digest=C.sha(remote);size=remote.stat().st_size;remote.unlink()
        self.proof={'receiptPath':str(private/'offload-receipt.json'),'receiptSha256':C.sha(private/'offload-receipt.json'),'manifestPath':str(private/'manifest.json'),'manifestSha256':C.sha(private/'manifest.json'),'files':[{'path':str(remote),'sha256':digest,'bytes':size,'backupMember':'creative-repair-continuation-preserved/artifact-0'}],'auditBindings':{}}
        helper=self.root/'scripts/private_working_history.py';self.bytes(helper,b'# Reviewed offline peer fixture only.\n')
        self.peer=types.SimpleNamespace(__file__=str(helper),verify_offload_evidence=Mock(return_value=copy.deepcopy(self.proof)))
        self.stack.enter_context(patch.object(S,'history_module',return_value=self.peer))
        self.write(self.folder/'run.json',self.run)
        self.old_marker=copy.deepcopy(self.run['initialTechnicalCompletion'])
        self.review.side_effect=self.fresh_review

    def fresh_review(self,*args,**kwargs):
        sha=C.sha(self.project/'output/reel.mp4');self.write(self.project/'qa/production-review.json',{'status':'PASS','videoSha256':sha});self.write(self.project/'qa/autopilot-gate.json',{'status':'READY_TO_PUBLISH','videoSha256':sha})
        self.bytes(self.folder/'reviewer.log',b'Actual new independent review')
        run=args[0];run.update(producerPhase={'runId':S.RUN_ID,'phase':'independent_review','workerGrantSeconds':1200},producerPhaseActive=False);C.put(run)
    def intake(self):
        req=S.prepare_request(C);p=S.request_path(C);p.parent.mkdir(mode=0o700);self.write(p,req);return req
    def consume(self):
        with C.lock('producer')as held:self.assertTrue(held);return S.consume_locked(C,self.cfg)
    def worker_ready(self,*args,**kwargs):
        r=C.read(self.folder/'run.json');self.assertEqual(r['initialTechnicalCompletion'],self.old_marker)
        self.assertEqual((r['productionAttempt'],r['repairAttempts']),(1,1));self.assertEqual(args[5],2384/60)
        self.assertEqual(C.read(self.project/'src/caption-pages.json')[0]['captionY'],1480)
        self.assertEqual(C.read(self.project/'src/caption-pages.json')[1],self.pages[1])
        self.assertIn(S.NEW_TOP,(self.project/'src/Captions.tsx').read_text())
        r.update(producerPhase={'runId':S.RUN_ID,'phase':S.PHASE,'workerGrantSeconds':S.SECONDS},producerPhaseActive=False);self.write(self.folder/'run.json',r)
        self.bytes(self.project/'output/reel.mp4',b'actual corrected current export fixture')
        self.write(self.project/'delivery.json',{'status':'READY_FOR_REVIEW','published':False,'producerQAComplete':True,'projectPath':str(self.project),'sha256':C.sha(self.project/'output/reel.mp4'),'title':'Prince phone'})
        return {'status':'READY_FOR_REVIEW','projectPath':str(self.project),'videoSha256':C.sha(self.project/'output/reel.mp4')}

    def test_exact_new_scope_remote_history_and_review_preserve_consumed_old_phase(self):
        req=self.intake();self.assertEqual(req['snapshot']['allocation']['allocatedCorrectionSeconds'],2384)
        self.assertEqual(req['snapshot']['allocation']['previousTechnicalElapsedCeilSeconds'],793)
        self.worker.side_effect=self.worker_ready;r=self.consume();self.assertEqual(r['status'],'READY')
        self.assertEqual(r['initialTechnicalCompletion'],self.old_marker);self.review.assert_called_once();self.assertIsNone(self.consume());self.worker.assert_called_once()
        self.assertTrue(any(x.kwargs.get('require_fresh')is False for x in self.peer.verify_offload_evidence.call_args_list))

    def test_private_offload_is_required_and_missing_member_never_pretended_local(self):
        self.peer.verify_offload_evidence.side_effect=AssertionError('No verified offload receipt')
        with self.assertRaisesRegex(AssertionError,'No verified'):S.prepare_request(C)
        self.worker.assert_not_called()

    def test_tampered_remote_locator_or_original_journal_refused(self):
        bad=copy.deepcopy(self.proof);bad['files'][0]['sha256']='a'*64;self.peer.verify_offload_evidence.return_value=bad
        with self.assertRaisesRegex(AssertionError,'locator'):S.prepare_request(C)
        self.worker.assert_not_called()

    def test_only_two_approved_layout_files_change_all_other_page_words_and_clocks_fixed(self):
        self.intake();self.worker.side_effect=self.worker_ready;before=(self.project/'src/timeline.json').read_bytes();r=self.consume()
        self.assertEqual(r['status'],'READY');self.assertEqual((self.project/'src/timeline.json').read_bytes(),before)
        after=C.read(self.project/'src/caption-pages.json');expected=copy.deepcopy(self.pages);expected[0]['captionY']=1480;self.assertEqual(after,expected)

    def test_worker_cannot_change_timing_font_music_or_old_outcome(self):
        self.intake()
        def bad(*a,**kw):
            r=self.worker_ready(*a,**kw);data=C.read(self.project/'src/caption-pages.json');data[0]['startMs']+=1;self.write(self.project/'src/caption-pages.json',data);return r
        self.worker.side_effect=bad;r=self.consume();self.assertEqual(r['status'],'BLOCKED');self.review.assert_not_called();self.assertIsNone(self.consume())

    def test_baseline_plus64_mib_is_stricter_no_other_project_budget_changes(self):
        req=self.intake();s=req['snapshot']['storage'];b=C._production_disk_budget(self.cfg,self.project)
        self.assertEqual(b['maximumAdditionalBytes'],64*1024**2);self.assertEqual(b['minimumFreeBytes'],S.RESERVE_BYTES+s['phaseProjectCeilingBytes']-b['existingProjectAllocatedBytes'])
        self.assertEqual(b['projectBudgetBytes'],350*1024**2)
        ordinary=C._production_disk_budget(self.cfg,None);self.assertNotIn('scopedCorrectionPolicy',ordinary)

    def test_baseline_reallocation_or_reserve_tamper_fails_before_worker(self):
        req=self.intake();bad=copy.deepcopy(req);bad['snapshot']['storage']['baselineAllocatedProjectBytes']+=1;self.write(S.request_path(C),bad)
        self.assertEqual(self.consume()['status'],'PRINCE_CAPTION_CORRECTION_HELD');self.worker.assert_not_called()

    def test_live_growth_uses_sealed_baseline_and_exceeding_phase_ceiling_holds(self):
        req=self.intake();s=req['snapshot']['storage'];self.worker.side_effect=self.worker_ready;self.consume()
        r=C.read(self.folder/'run.json');r['status']='PRODUCING';r['producerPhase']={'runId':S.RUN_ID,'phase':S.PHASE,'workerGrantSeconds':S.SECONDS};r[S.FIELD].pop('finishedAt');r[S.FIELD]['outcome']='active';self.write(self.folder/'run.json',r)
        ordinary={'existingProjectAllocatedBytes':s['phaseProjectCeilingBytes']+1,'projectBudgetBytes':350*1024**2,'libraryReserveBytes':S.RESERVE_BYTES,'configuredMinimumFreeBytes':1500*1024**2,'minimumFreeBytes':0}
        with self.assertRaisesRegex(AssertionError,'stricter'):S.scoped_budget(C,self.cfg,self.project,ordinary)

    def test_expired_or_added_seconds_does_not_reset_consumed_policy(self):
        req=self.intake();req['allocatedCorrectionSeconds']=2385;self.write(S.request_path(C),req)
        self.assertEqual(self.consume()['status'],'PRINCE_CAPTION_CORRECTION_HELD');self.worker.assert_not_called()

    def test_failed_launch_spends_once_preserves_held_review_and_old_reservation(self):
        self.intake();self.worker.side_effect=RuntimeError('Launch failed');r=self.consume()
        self.assertEqual(r['status'],'BLOCKED');self.assertEqual(r['initialTechnicalCompletion'],self.old_marker);self.assertEqual(r[S.FIELD]['allocatedCorrectionSecondsRemaining'],0)
        self.assertIsNone(self.consume());self.review.assert_not_called()

    def test_request_unknown_keys_boolean_attempts_and_scope_edits_fail_closed(self):
        req=self.intake()
        for field,value in (('newProductionAttempts',False),('maximumCorrections',True),('scope','Other caption'),('unknownPermission',True)):
            with self.subTest(field=field):
                bad=copy.deepcopy(req);bad[field]=value;self.write(S.request_path(C),bad)
                with self.assertRaises(AssertionError):S.read_request(C)
        self.worker.assert_not_called()

    def test_intake_uses_single_clock_read_for_two_hour_bound_and_held_producer(self):
        first=self.clock
        with C.lock('producer')as held:
            self.assertTrue(held)
            with patch.object(C,'NOW',side_effect=lambda:first+timedelta(microseconds=self.peer.verify_offload_evidence.call_count)):
                req=S.prepare_request(C,producer_held=True)
        self.assertEqual(datetime.fromisoformat(req['expiresAt'])-datetime.fromisoformat(req['requestedAt']),timedelta(hours=2))

    def test_live_scope_rejects_unrelated_phase_and_prior_counter_rewrite(self):
        self.intake();self.worker.side_effect=self.worker_ready;self.consume()
        original=C.read(self.folder/'run.json')
        for kind in ('phase','counter'):
            with self.subTest(kind=kind):
                r=copy.deepcopy(original);r['status']='PRODUCING';r[S.FIELD].pop('finishedAt');r['producerPhase']={'runId':S.RUN_ID,'phase':S.PHASE,'workerGrantSeconds':S.SECONDS}
                if kind=='phase':r['producerPhase']['phase']='unrelated_repair'
                else:r['repairAttempts']=0
                self.write(self.folder/'run.json',r)
                ordinary={'existingProjectAllocatedBytes':1000,'projectBudgetBytes':350*1024**2,'libraryReserveBytes':S.RESERVE_BYTES,'configuredMinimumFreeBytes':1500*1024**2,'minimumFreeBytes':0}
                with self.assertRaises(AssertionError):S.scoped_budget(C,self.cfg,self.project,ordinary)

    def test_claimed_producer_handoff_requires_real_canonical_flock(self):
        with C.lock('producer')as held:self.assertTrue(held)
        with self.assertRaisesRegex(AssertionError,'not actually held'):S.prepare_request(C,producer_held=True)
        self.worker.assert_not_called()


if __name__=='__main__':unittest.main()
