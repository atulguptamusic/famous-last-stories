"""Offline guards for owner-requested pre-export project repair; no live media or API work."""
import importlib.util
import json
import os
import tempfile
import types
import unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('partial_repair_control',BASE/'scripts/control.py')
C=importlib.util.module_from_spec(spec);spec.loader.exec_module(C)

class PartialRepairTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.work=Path(self.tmp.name);self.root=self.work/'reel-autopilot';self.rid='20261008T044123Z'
        for name in ('runs','state','config','production','storage'):(self.root/name).mkdir(parents=True)
        self.folder=self.root/'runs'/self.rid;self.folder.mkdir();self.project=self.work/C.PARTIAL_REPAIR_PROJECTS[self.rid]
        self.clock=datetime(2026,10,8,11,tzinfo=timezone.utc)
        self.cfg={'enabled':True,'timezone':'America/New_York','maxDiskMBPerProject':350,'minFreeDiskMB':1500,'model':'offline','reasoningEffort':'high'}
        self.calls=[];self.focus={'id':'beatles-only','artist':'The Beatles','focusSha256':'f'*64}
        for p in (patch.object(C,'ROOT',self.root),patch.object(C,'WORK',self.work),patch.object(C,'NOW',lambda:self.clock),
                  patch.object(C,'assert_enabled',return_value=self.cfg),patch.object(C,'_owner_artist_focus',return_value=(self.focus,'retained brief')),
                  patch.object(C,'_blocked_project_process_snapshot',return_value={'stoppedProducerAndProjectProcesses':True}),
                  patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=4*1024**3)),
                  patch.object(C,'notify',lambda *a,**k:None),patch.object(C,'worker',side_effect=lambda *a,**k:self.calls.append(a))):
            p.start();self.addCleanup(p.stop)
        self.save(self.root/'config/settings.json',self.cfg);self.save(self.root/'config/authorization.json',{'authorized':True})
        for name in ('src/index.ts','src/Root.tsx','src/Video.tsx','src/Captions.tsx','public/audio/final-mix.m4a','scripts/render.py','package.json','package-lock.json','tsconfig.json','public/source/source.mp4','public/clips/s00.mp4','public/audio/narration.mp3'):
            self.file(self.project/name,name.encode())
        source={'key':'film','file':'public/source/source.mp4','url':'https://example.com/actual-session','sha256':C.sha(self.project/'public/source/source.mp4')}
        self.save(self.project/'research/sources.json',{'sources':[source]})
        clause={'text':'Original Beatles story','sourceKey':'film','sourceUrl':source['url'],'sourceSha256':source['sha256'],'support':'Exact session footage','shotIds':['s00'],'uncertainties':[]}
        self.save(self.project/'research/source-map.json',{'narration':['Original Beatles story'],'clauses':[clause]})
        shot={'id':'s00','startFrame':0,'endFrame':731,'src':'clips/s00.mp4','sourceKey':'film','sourceFile':source['file'],'sourceUrl':source['url']}
        self.save(self.project/'research/final-edit-plan.json',{'fps':30,'durationFrames':731,'durationSeconds':731/30,'shots':[shot]})
        self.save(self.project/'src/timeline.json',[shot]);self.save(self.project/'src/captions.json',[]);self.save(self.project/'src/caption-pages.json',[])
        self.save(self.project/'research/autopilot-topic.json',{'artistTerms':['The Beatles']})
        self.save(self.project/'qa/production-provenance.json',{'schemaVersion':1,'lockedMap':{'file':'research/source-map.json','sha256':C.sha(self.project/'research/source-map.json'),'lockedAt':(self.clock-timedelta(hours=2)).isoformat()},'narrationArtifacts':[{'file':'public/audio/narration.mp3','sha256':C.sha(self.project/'public/audio/narration.mp3'),'createdAt':(self.clock-timedelta(hours=1)).isoformat(),'recordedAt':(self.clock-timedelta(minutes=59)).isoformat()}]})
        self.delivery={'status':'BLOCKED','published':False,'video':'','cover':'','sha256':'','bytes':0,'durationSeconds':0,'title':'Retained Beatles story'}
        self.save(self.project/'delivery.json',self.delivery)
        self.result={'status':'BLOCKED','projectPath':str(self.project),'title':self.delivery['title'],'videoPath':'','videoSha256':'','durationSeconds':0,'blockedReasons':['RENDER_DEADLINE'],'reason':'Retained incomplete export'}
        self.save(self.folder/'producer-result.json',self.result);os.utime(self.folder/'producer-result.json',(self.clock.timestamp()-1,)*2)
        self.file(self.folder/'producer.log',b'Original normal BLOCKED log');self.file(self.folder/'producer-prompt.md',b'Original instructions')
        self.run={'id':self.rid,'status':'BLOCKED','createdAt':(self.clock-timedelta(hours=3)).isoformat(),'updatedAt':self.clock.isoformat(),'productionAttempt':1,'productionWorkerGrantSeconds':5700,'producerModel':'offline','artistFocus':self.focus,'producerPhase':{'runId':self.rid,'phase':'production_worker','serviceMainPID':123456,'workerGrantSeconds':5700},'producerPhaseActive':False,'producerBlockedReasons':self.result['blockedReasons'],'failure':self.result['reason']}
        self.save(self.folder/'run.json',self.run);self.file(self.root/'production/worker-prompt.md',b'Canonical production instructions')
        self.proof_path=self.folder/'partial-repair-throughput.json'
        for name in ('baseline','candidate'):self.file(self.folder/'partial-repair-benchmark'/f'{name}.mp4',name.encode())
        required=('src/index.ts','src/Root.tsx','src/Video.tsx','src/Captions.tsx','src/timeline.json','src/captions.json','src/caption-pages.json','scripts/render.py','package.json','package-lock.json','tsconfig.json')
        self.browser=self.root/'benchmark-runtime/browser';self.renderer=self.root/'benchmark-runtime/renderer.js'
        self.file(self.browser,b'actual browser runtime');self.file(self.renderer,b'actual renderer runtime')
        self.proof={'schemaVersion':1,'kind':'partial_repair_throughput','status':'PASS','runId':self.rid,'projectPath':str(self.project),'checkedAt':self.clock.isoformat(),'finalFrames':731,'repairWorkerSeconds':2100,'qaReserveSeconds':900,'codeSha256':{str(self.project/f):C.sha(self.project/f)for f in required},'browserExecutable':str(self.browser),'rendererRuntimeFiles':[str(self.renderer)],'runtimeSha256':{str(self.browser):C.sha(self.browser),str(self.renderer):C.sha(self.renderer)},'estimatedRenderSeconds':731}
        for name,elapsed in [('baseline',60),('candidate',12)]:
            video=self.folder/'partial-repair-benchmark'/f'{name}.mp4';self.proof[name]={'command':['verified-render','--browser-executable='+str(self.browser),'--gl='+name],'frames':12,'elapsedSeconds':elapsed,'returncode':0,'fullDecode':True,'videoPath':str(video),'videoSha256':C.sha(video)}
        self.save(self.proof_path,self.proof)
        self.request_path=self.root/'state/partial-repair-requests'/f'{self.rid}.json'
        evidence=C._partial_project_evidence(self.project)
        self.request={'schemaVersion':1,'kind':'owner_partial_project_repair','authorized':True,'runId':self.rid,'projectPath':str(self.project),'exactUserInstruction':C.PARTIAL_REPAIR_INSTRUCTION,'requestedAt':(self.clock-timedelta(minutes=1)).isoformat(),'expiresAt':(self.clock+timedelta(hours=1)).isoformat(),'runSha256':C.sha(self.folder/'run.json'),'producerResultSha256':C.sha(self.folder/'producer-result.json'),'evidenceSha256':evidence,'immutableInputsSha256':C._partial_immutable_inputs(self.project,evidence),'historicalRecordsSha256':C._partial_history(self.folder),'throughputProofSha256':C.sha(self.proof_path),'settingsSha256':C.sha(self.root/'config/settings.json'),'authorizationSha256':C.sha(self.root/'config/authorization.json'),'artistFocusSha256':self.focus['focusSha256'],'maximumAdoptions':1,'requestSameRunRepair':True,'allowPublication':False,'qualityExceptionUsed':False}
        self.save(self.request_path,self.request)
    def file(self,path,data):
        path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data);path.chmod(0o600)
    def save(self,path,data):C.write(path,data);Path(path).chmod(0o600)
    def invoke(self):return C.request_partial_repair(self.rid,self.request_path)
    def refresh_request(self):self.save(self.request_path,self.request)
    def refuse(self):
        before=(self.folder/'run.json').read_bytes()
        with self.assertRaises((AssertionError,KeyError,ValueError)):self.invoke()
        self.assertEqual((self.folder/'run.json').read_bytes(),before);self.assertFalse((self.folder/'partial-repair-request-audit.json').exists());self.assertEqual(self.calls,[])
    def change_run(self,**values):
        self.run.update(values);self.save(self.folder/'run.json',self.run);self.request['runSha256']=C.sha(self.folder/'run.json');self.refresh_request()
    def change_proof(self):
        self.save(self.proof_path,self.proof);self.request['throughputProofSha256']=C.sha(self.proof_path);self.refresh_request()
    def whole_timeline_proof(self):
        self.proof.update(measurementMode='full_timeline',estimatedRenderSeconds=700)
        self.proof['candidate'].update(frames=731,elapsedSeconds=700)
        self.whole_report_path=self.folder/'partial-repair-benchmark/whole-timeline-verification.json'
        self.whole_report={'kind':'full_timeline_caption_strip_measurement','status':'PASS','technicalOnly':True,
            'productionQa':False,'releaseApproval':False,'runId':self.rid,'projectPath':str(self.project),
            'videoSha256':self.proof['candidate']['videoSha256'],'decodedFrames':731,'sourceTimelineFrames':731,
            'width':1080,'height':1920,'fps':30,'fullDecode':True,'audioPacketIdentity':True,
            'protectedInputsUnchanged':True,'captionComponentSha256':C.sha(self.project/'src/Captions.tsx'),
            'exactAlphaEquivalence':True,'allCaptionStatesInkMeasured':True,'captionInkUncropped':True,
            'totalElapsedSeconds':700}
        self.refresh_whole_report()
    def refresh_whole_report(self):
        self.save(self.whole_report_path,self.whole_report)
        self.proof['fullTimelineVerification']={'path':str(self.whole_report_path),'sha256':C.sha(self.whole_report_path)}
        self.change_proof()
    def test_actual_whole_timeline_queues_same_repair_without_short_sample_extrapolation(self):
        self.whole_timeline_proof();self.invoke()
        saved=C.read(self.folder/'run.json')
        instruction=C._partial_repair_instruction(saved,self.project,self.folder,self.cfg)
        self.assertIn('byte-for-byte copy',instruction)
        self.assertIn('ALL producer QA',instruction)
        self.assertEqual(saved['productionAttempt'],1)
        self.assertNotIn('repairAttempts',saved)
        self.assertEqual(self.calls,[])
    def test_whole_timeline_missing_final_frame_is_refused(self):
        self.whole_timeline_proof();self.proof['candidate']['frames']=730;self.change_proof();self.refuse()
    def test_whole_timeline_failed_audio_or_cropped_ink_is_refused(self):
        self.whole_timeline_proof()
        for key in ('audioPacketIdentity','exactAlphaEquivalence','captionInkUncropped','protectedInputsUnchanged'):
            with self.subTest(key=key):
                self.whole_report[key]=False;self.refresh_whole_report();self.refuse()
                self.whole_report[key]=True
    def test_whole_timeline_cannot_claim_producer_qa_or_release(self):
        self.whole_timeline_proof()
        for key in ('productionQa','releaseApproval'):
            with self.subTest(key=key):
                self.whole_report[key]=True;self.refresh_whole_report();self.refuse()
                self.whole_report[key]=False
    def test_whole_timeline_cannot_understate_measured_wall_time(self):
        self.whole_timeline_proof();self.whole_report['totalElapsedSeconds']=701;self.refresh_whole_report();self.refuse()
    def test_whole_timeline_still_requires_fifteen_minutes_of_qa(self):
        self.whole_timeline_proof();self.proof['candidate']['elapsedSeconds']=1201
        self.proof['estimatedRenderSeconds']=1201;self.change_proof();self.refuse()
    def test_changed_whole_timeline_proof_is_refused(self):
        self.whole_timeline_proof();self.file(self.whole_report_path,b'{}');self.refuse()
    def test_different_sample_counts_without_whole_timeline_proof_are_refused(self):
        self.proof['candidate']['frames']=731;self.proof['candidate']['elapsedSeconds']=700
        self.proof['estimatedRenderSeconds']=700;self.change_proof();self.refuse()
    def test_success_preserves_history_and_queues_without_launch_or_quality_claim(self):
        original={str(p):p.read_bytes()for p in self.folder.glob('producer*')};result=self.invoke();saved=C.read(self.folder/'run.json')
        self.assertEqual(saved['status'],'BLOCKED');self.assertTrue(saved['repairRequested']);self.assertEqual(saved['projectPath'],str(self.project));self.assertNotIn('repairAttempts',saved);self.assertNotIn('readyAt',saved)
        for k,v in self.run.items():self.assertEqual(saved[k],v)
        self.assertEqual(self.calls,[]);self.assertFalse(result['workerStarted']);self.assertFalse(result['publicationAuthorized'])
        audit=C.read(self.folder/'partial-repair-request-audit.json');self.assertEqual(audit['originalRun'],self.run);self.assertFalse(audit['producerQAComplete']);self.assertFalse(audit['independentReviewStarted']);self.assertEqual(audit['newProductionAttempts'],0);self.assertEqual(audit['newRepairAttempts'],0)
        self.assertEqual((self.folder/'partial-repair-request-audit.json').stat().st_mode&0o777,0o600)
        for p,raw in original.items():self.assertEqual(Path(p).read_bytes(),raw)
        self.assertIn('AUDITED PRE-EXPORT',C._partial_repair_instruction(saved,self.project,self.folder,self.cfg))
    def test_replay_cannot_allocate_another_repair(self):
        self.invoke();self.request['runSha256']=C.sha(self.folder/'run.json');self.refresh_request()
        with self.assertRaises(AssertionError):self.invoke()
        self.assertEqual(self.calls,[])
    def test_changed_producer_history_is_refused(self):
        self.file(self.folder/'producer.log',b'changed original log');self.refuse()
    def test_changed_source_is_refused_even_with_rebound_outer_evidence(self):
        self.file(self.project/'public/source/source.mp4',b'changed original source');self.refuse()
    def test_changed_narration_is_refused(self):
        self.file(self.project/'public/audio/narration.mp3',b'changed narration');self.refuse()
    def test_wrong_project_is_refused(self):
        self.request['projectPath']=str(self.work/'remotion-auto-other');self.refresh_request();self.refuse()
    def test_failed_benchmark_is_refused(self):
        self.proof['candidate']['returncode']=1;self.change_proof();self.refuse()
    def test_changed_actual_browser_runtime_is_refused(self):
        self.file(self.browser,b'changed browser');self.refuse()
    def test_command_with_unbound_browser_is_refused(self):
        self.proof['candidate']['command']=['verified-render','--browser-executable=/unbound/browser'];self.change_proof();self.refuse()
    def test_insufficient_measured_throughput_is_refused(self):
        self.proof['candidate']['elapsedSeconds']=30;self.proof['estimatedRenderSeconds']=30/12*731;self.change_proof();self.refuse()
    def test_insufficient_qa_reserve_is_refused(self):
        self.proof['qaReserveSeconds']=899;self.change_proof();self.refuse()
    def test_stale_benchmark_is_refused(self):
        self.proof['checkedAt']=(self.clock-timedelta(hours=2)).isoformat();self.change_proof();self.refuse()
    def test_changed_benchmark_export_is_refused(self):
        self.file(self.folder/'partial-repair-benchmark/candidate.mp4',b'changed export');self.refuse()
    def test_live_project_is_refused(self):
        with patch.object(C,'_blocked_project_process_snapshot',side_effect=AssertionError('live project')):self.refuse()
    def test_other_active_worker_is_refused(self):
        self.save(self.root/'runs/20261008T111111Z/run.json',{'id':'20261008T111111Z','status':'PRODUCING'});self.refuse()
    def test_publication_reservation_is_refused(self):
        self.save(self.root/'state/publications.json',[{'id':self.rid}]);self.refuse()
    def test_story_or_archive_is_refused(self):
        self.file(self.folder/'facebook-stories/attempt.json',b'{}');self.refuse()
    def test_adding_publication_authority_is_refused(self):
        self.request['allowPublication']=True;self.refresh_request();self.refuse()
    def test_changed_current_owner_instruction_is_refused(self):
        self.request['exactUserInstruction']='post another topic';self.refresh_request();self.refuse()
    def test_previous_repair_is_refused(self):self.change_run(repairAttempts=1);self.refuse()
    def test_changed_authorization_is_refused(self):self.save(self.root/'config/authorization.json',{'different':True});self.refuse()
    def test_expired_request_is_refused(self):self.request['expiresAt']=self.clock.isoformat();self.refresh_request();self.refuse()
    def test_source_alias_is_refused(self):
        os.link(self.project/'public/source/source.mp4',self.project/'public/source/alias.mp4');self.refuse()
    def test_request_alias_is_refused(self):
        os.link(self.request_path,self.root/'state/alias.json');self.refuse()
    def test_symlink_artifact_is_refused(self):
        (self.project/'src/alias.ts').symlink_to(self.project/'src/Video.tsx');self.refuse()
    def test_low_disk_does_not_consume_request(self):
        with patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=1)):self.refuse()
    def test_crash_after_audit_cannot_replay(self):
        with patch.object(C,'put',side_effect=RuntimeError('crash after audit')):
            with self.assertRaises(RuntimeError):self.invoke()
        self.assertTrue((self.folder/'partial-repair-request-audit.json').exists())
        with self.assertRaisesRegex(AssertionError,'already consumed'):self.invoke()
    def test_consumption_rechecks_source_before_reserving_repair(self):
        self.invoke();before=(self.folder/'run.json').read_bytes();self.file(self.project/'public/source/source.mp4',b'drift after binding')
        with self.assertRaises(AssertionError):C._repair_existing_locked(self.rid,self.cfg,True)
        self.assertEqual((self.folder/'run.json').read_bytes(),before);self.assertEqual(self.calls,[])
    def test_launch_failure_consumes_existing_one_repair_only(self):
        self.invoke()
        with patch.object(C,'worker',side_effect=RuntimeError('offline launch failed')):C._repair_existing_locked(self.rid,self.cfg,True)
        saved=C.read(self.folder/'run.json');self.assertEqual(saved['repairAttempts'],1);self.assertEqual(saved['productionAttempt'],1);self.assertEqual(saved['status'],'BLOCKED');self.assertFalse(saved['repairRequested'])
        with self.assertRaisesRegex(AssertionError,'Repair limit reached'):C._repair_existing_locked(self.rid,self.cfg)
    def prepare_partial_resume(self,whole=True):
        if whole:self.whole_timeline_proof()
        self.invoke();run=C.read(self.folder/'run.json')
        checkpoint=self.folder/'repair-interruption.json'
        self.save(checkpoint,{'schemaVersion':1,'runId':self.rid,'projectPath':str(self.project),'repairAttempt':1,
            'phase':'repair_worker','interruptionVerified':True,'workerStopped':True,
            'interruptedAt':(self.clock-timedelta(minutes=1)).isoformat(),'grantedWorkerSeconds':2100,
            'elapsedWorkerSeconds':600,'remainingWorkerSeconds':1500})
        run.update(repairAttempts=1,repairRequested=False,repairStartedAt=(self.clock-timedelta(minutes=10)).isoformat(),
            repairRequestConsumedAt=(self.clock-timedelta(minutes=10)).isoformat(),repairReason=run['failure'],
            repairResumeRequested=True,repairResumeCheckpoint=str(checkpoint),repairWorkerGrantSeconds=2100,
            remainingWorkerSeconds=1500,producerPhase={'runId':self.rid,'phase':'repair_worker','workerGrantSeconds':2100})
        self.save(self.folder/'run.json',run);return run,checkpoint
    def refuse_partial_resume(self):
        before=(self.folder/'run.json').read_bytes()
        with C.lock('producer') as acquired:
            self.assertTrue(acquired)
            with self.assertRaises((AssertionError,KeyError,ValueError,OSError)):C._resume_repair_locked(self.rid,self.cfg)
        self.assertEqual((self.folder/'run.json').read_bytes(),before);self.assertEqual(self.calls,[])
    def complete_partial_resume(self,mutate=None):
        reviews=[]
        def worker(prompt,out,log,model,effort,minutes,*args,**kwargs):
            self.calls.append(prompt);self.assertEqual(minutes*60,1500)
            self.assertIn('byte-for-byte copy',prompt);self.assertIn('Avoid rerendering',prompt)
            self.assertIn('"repairWorkerSeconds": 1500.0',prompt)
            self.assertNotIn('rebuild its bundle',prompt)
            self.file(self.project/'output/reel.mp4',(self.folder/'partial-repair-benchmark/candidate.mp4').read_bytes())
            self.save(self.project/'delivery.json',dict(self.delivery,sha256=C.sha(self.project/'output/reel.mp4')))
            if mutate:mutate()
            return {'status':'READY_FOR_REVIEW','projectPath':str(self.project)}
        with patch.object(C,'worker',side_effect=worker),patch.object(C,'review_project',side_effect=lambda *a:reviews.append(a[0]['id'])):
            with C.lock('producer') as acquired:
                self.assertTrue(acquired);result=C._resume_repair_locked(self.rid,self.cfg)
        return result,reviews
    def test_partial_continuation_preserves_candidate_and_only_remaining_grant(self):
        self.prepare_partial_resume();history=C._partial_history(self.folder)
        result,reviews=self.complete_partial_resume()
        self.assertEqual(result['status'],'READY');self.assertEqual(reviews,[self.rid]);self.assertEqual(len(self.calls),1)
        self.assertEqual(result['productionAttempt'],1);self.assertEqual(result['repairAttempts'],1)
        self.assertEqual(result['repairWorkerGrantSeconds'],1500);self.assertEqual(result['remainingWorkerSeconds'],0)
        self.assertEqual(result['repairResumeReservations'][0]['workerSeconds'],1500)
        self.assertEqual(C._partial_history(self.folder),history)
    def test_partial_continuation_prelaunch_source_or_history_drift_does_not_consume_checkpoint(self):
        self.prepare_partial_resume()
        for path in (self.project/'public/source/source.mp4',self.folder/'producer.log',self.folder/'producer-result.json'):
            with self.subTest(path=path.name):
                old=path.read_bytes();self.file(path,b'drift');self.refuse_partial_resume();self.file(path,old)
    def test_partial_continuation_changed_authority_audit_request_or_candidate_is_held(self):
        self.prepare_partial_resume()
        for path in (self.root/'config/settings.json',self.root/'config/authorization.json',self.request_path,
                     self.folder/'partial-repair-request-audit.json',self.proof_path,
                     self.folder/'partial-repair-benchmark/candidate.mp4',self.renderer):
            with self.subTest(path=path.name):
                old=path.read_bytes();self.file(path,b'{}');self.refuse_partial_resume();self.file(path,old)
    def test_partial_continuation_expired_request_is_held(self):
        self.prepare_partial_resume();self.clock+=timedelta(hours=2);self.refuse_partial_resume()
    def test_completed_partial_candidate_reuse_preserves_original_proof_time(self):
        self.request['expiresAt']=(self.clock+timedelta(hours=11,minutes=59)).isoformat();self.refresh_request()
        self.prepare_partial_resume();proof_bytes=self.proof_path.read_bytes();checked=C.read(self.proof_path)['checkedAt']
        self.clock+=timedelta(minutes=61);result,reviews=self.complete_partial_resume()
        self.assertEqual(result['status'],'READY');self.assertEqual(reviews,[self.rid])
        self.assertEqual(self.proof_path.read_bytes(),proof_bytes);self.assertEqual(C.read(self.proof_path)['checkedAt'],checked)
        self.assertEqual(result['repairWorkerGrantSeconds'],1500);self.assertEqual(result['repairAttempts'],1)
    def test_sampled_partial_continuation_stale_throughput_is_held(self):
        self.request['expiresAt']=(self.clock+timedelta(hours=11,minutes=59)).isoformat();self.refresh_request()
        self.prepare_partial_resume(whole=False);self.clock+=timedelta(minutes=61);self.refuse_partial_resume()
    def test_completed_partial_candidate_cannot_retimestamp_its_proof(self):
        self.prepare_partial_resume();self.proof['checkedAt']=(self.clock-timedelta(seconds=1)).isoformat()
        self.save(self.proof_path,self.proof);self.refuse_partial_resume()
    def test_partial_continuation_installed_export_must_be_exact_independent_copy(self):
        self.prepare_partial_resume();self.file(self.project/'output/reel.mp4',b'another export');self.refuse_partial_resume()
        (self.project/'output/reel.mp4').unlink()
        os.link(self.folder/'partial-repair-benchmark/candidate.mp4',self.project/'output/reel.mp4');self.refuse_partial_resume()
    def test_partial_continuation_checkpoint_or_request_alias_is_held(self):
        _,checkpoint=self.prepare_partial_resume()
        for path in (checkpoint,self.request_path,self.folder/'partial-repair-request-audit.json'):
            with self.subTest(path=path.name):
                alias=path.parent/(path.name+'.alias');os.link(path,alias);self.refuse_partial_resume();alias.unlink()
    def test_partial_continuation_changed_original_attempt_or_focus_is_held(self):
        run,_=self.prepare_partial_resume()
        for key,value in (('productionAttempt',2),('producerModel','another'),('artistFocus',{'artist':'Another'})):
            with self.subTest(key=key):
                changed=dict(run,**{key:value});self.save(self.folder/'run.json',changed);self.refuse_partial_resume()
                self.save(self.folder/'run.json',run)
    def test_sampled_partial_continuation_cannot_reset_render_plus_qa_budget(self):
        self.prepare_partial_resume(whole=False);self.refuse_partial_resume()
    def test_partial_continuation_another_recovery_scope_is_held(self):
        run,_=self.prepare_partial_resume();run['reviewHandoffRequested']=True
        self.save(self.folder/'run.json',run);self.refuse_partial_resume()
    def test_partial_continuation_existing_archive_guard_preserves_checkpoint(self):
        self.prepare_partial_resume()
        with C.lock('archive') as acquired:
            self.assertTrue(acquired);self.refuse_partial_resume()
    def test_partial_continuation_consumed_checkpoint_cannot_replay(self):
        run,checkpoint=self.prepare_partial_resume()
        run['repairResumeReservations']=[{'checkpointSha256':C.sha(checkpoint),'workerSeconds':2100,
            'reservedAt':(self.clock-timedelta(minutes=10)).isoformat()}]
        self.save(self.folder/'run.json',run);self.refuse_partial_resume()
    def test_partial_continuation_postworker_source_or_history_drift_blocks_review(self):
        self.prepare_partial_resume()
        result,reviews=self.complete_partial_resume(lambda:self.file(self.folder/'producer.log',b'changed history'))
        self.assertEqual(result['status'],'BLOCKED');self.assertEqual(reviews,[])
        self.assertEqual(result['repairAttempts'],1);self.assertEqual(result['remainingWorkerSeconds'],0)
        self.assertEqual(result['repairResumeReservations'][0]['outcome'],'failed')
    def test_partial_continuation_postworker_source_drift_blocks_review(self):
        self.prepare_partial_resume()
        result,reviews=self.complete_partial_resume(lambda:self.file(self.project/'public/source/source.mp4',b'changed source'))
        self.assertEqual(result['status'],'BLOCKED');self.assertEqual(reviews,[]);self.assertEqual(result['repairAttempts'],1)
    def test_partial_continuation_postworker_candidate_drift_blocks_review(self):
        self.prepare_partial_resume()
        result,reviews=self.complete_partial_resume(lambda:self.file(self.folder/'partial-repair-benchmark/candidate.mp4',b'changed candidate'))
        self.assertEqual(result['status'],'BLOCKED');self.assertEqual(reviews,[]);self.assertEqual(result['repairAttempts'],1)

if __name__=='__main__':unittest.main()
