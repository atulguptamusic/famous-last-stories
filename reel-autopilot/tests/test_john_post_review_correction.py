"""Offline, isolated admission and fail-closed tests; never run production."""
import copy
import importlib.util
import json
import os
import tempfile
import types
import unittest
import struct
import zlib
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
C=load('john_correction_test_control',BASE/'scripts/control.py')
J=load('john_correction_test_module',BASE/'scripts/john_post_review_correction.py')

class JohnCorrectionTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.work=Path(temp.name);self.root=self.work/'reel-autopilot';self.folder=self.root/'runs'/J.RUN;self.project=self.work/C.PARTIAL_REPAIR_PROJECTS[J.RUN]
        self.folder.mkdir(parents=True);self.clock=datetime(2026,10,9,9,tzinfo=timezone.utc)
        self.cfg={'timezone':'UTC','maxReviewMinutes':20,'maxDiskMBPerProject':350,'minFreeDiskMB':1500,'model':'offline','reasoningEffort':'high','reviewModel':'offline','reviewReasoningEffort':'high'}
        self.focus={'artist':'The Beatles','focusSha256':'f'*64}
        for p in (patch.object(C,'ROOT',self.root),patch.object(C,'WORK',self.work),patch.object(C,'NOW',lambda:self.clock),patch.object(C,'assert_enabled',return_value=self.cfg),patch.object(C,'_owner_artist_focus',return_value=(self.focus,'brief')),patch.object(C,'_partial_resume_proof',return_value=({},{})),patch.object(C,'_blocked_project_process_snapshot',return_value={'stoppedProducerAndProjectProcesses':True}),patch.object(C,'notify'),patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=4*1024**3))):p.start();self.addCleanup(p.stop)
        for n in ('config/settings.json','config/authorization.json','production/validate.py','production/worker-prompt.md'):self.file(self.root/n,b'{}\n')
        self.shots=[]
        ends=[36,90,156,231,268,298,352,379,437,499,545,731];start=0
        for i,end in enumerate(ends):
            self.shots.append({'id':f's{i:02d}','startFrame':start,'endFrame':end,'sourceStart':64 if i==8 else i,'src':f'clips/s{i:02d}.mp4','sourceSha256':'s'*64,'claim':'Fixed claim','native':i in (2,11),'cropX':300 if i==8 else 180,'cropY':0,'cropWidth':608,'cropHeight':1080,'reason':'Original view','captionY':150})
            self.file(self.project/f'public/clips/s{i:02d}.mp4',f'original clip {i}'.encode());start=end
        self.shots[8]['cropXExpression']='300+130*t'
        self.plan={'fps':30,'durationFrames':731,'durationSeconds':731/30,'native':[{'start':3,'duration':2.2},{'start':545/30,'duration':6.2}],'shots':self.shots}
        for n,v in (('research/final-edit-plan.json',self.plan),('src/timeline.json',self.shots),('src/captions.json',[{'text':'Fixed words'}]),('src/caption-pages.json',[{'fontSize':64}]),('qa/production-provenance.json',{'lockedMap':'unchanged'}),('output/post-draft.json',{'title':'John fixture'})):self.save(self.project/n,v)
        self.file(self.project/'public/audio/final-mix.m4a',b'original final audio');self.file(self.project/'public/source/film.mp4',b'original source');self.file(self.project/'scripts/render.py',b'original renderer')
        for i in range(89-21):self.file(self.project/f'public/fixed/{i}.dat',f'immutable {i}'.encode())
        immutable={str(p):C.sha(p)for p in self.project.rglob('*')if p.is_file()and p.relative_to(self.project).parts[0]in {'research','src','public'}}
        # 12 clips +2plan +2caption +2audio/source +68fixed=86; add three
        # independent source/design bytes for the exact original89-input map.
        while len(immutable)<89:
            p=self.project/f'public/fixed/pad{len(immutable)}.dat';self.file(p,b'fixed');immutable[str(p)]=C.sha(p)
        self.assertEqual(len(immutable),89)
        self.old_bytes=b'failed actual encoded export';self.file(self.project/'output/reel.mp4',self.old_bytes);old_sha=C.sha(self.project/'output/reel.mp4')
        p=patch.object(J,'FAILED_SHA',old_sha);p.start();self.addCleanup(p.stop)
        self.review={'status':'BLOCKED','videoSha256':old_sha,'reviewedAt':'2026-10-09T08:26:42Z','reviewer':{'role':'independent_codex_reviewer','runId':J.RUN+'-independent-review'},'unresolvedIssues':['Exact actual crop defect','Exact actual pacing defect']}
        self.save(self.project/'qa/production-review.json',self.review);self.file(self.folder/'reviewer-result.json',json.dumps(self.review,separators=(',',':')).encode());review_sha=C.sha(self.project/'qa/production-review.json');result_sha=C.sha(self.folder/'reviewer-result.json');p=patch.object(J,'REVIEW_SHA',review_sha);p.start();self.addCleanup(p.stop);p=patch.object(J,'REVIEW_RESULT_SHA',result_sha);p.start();self.addCleanup(p.stop)
        self.old_segments=[{'id':s['id'],'durationSeconds':(s['endFrame']-s['startFrame'])/30,'native':s['native'],'sourceStart':s['sourceStart']}for s in self.shots]
        self.save(self.project/'qa/source-audit.json',{'actualShotAccounting':self.old_segments,'shotPacing':{'boundaries':[]}})
        for n in ('producer-prompt.md','producer.log','reviewer.log','reviewer-prompt.md'):self.file(self.folder/n,b'Original history')
        self.save(self.folder/'producer-result.json',{'status':'BLOCKED'})
        self.save(self.folder/'partial-repair-request-audit.json',{'immutableInputsSha256':immutable})
        self.save(self.folder/'repair-result.json',{'status':'READY_FOR_REVIEW','projectPath':str(self.project),'videoPath':str(self.project/'output/reel.mp4'),'videoSha256':old_sha,'blockedReasons':[],'durationSeconds':731/30})
        self.file(self.folder/'repair.log',('COORDINATOR WORKER TIME BOUND:\n'+json.dumps({'hardDeadlineUtc':'2026-10-09T08:35:09.931692+00:00','handoffByUtc':'2026-10-09T08:33:09.931692+00:00','maximumWorkerSeconds':2100})+'\nNormal returned handoff').encode())
        self.run={'id':J.RUN,'status':'BLOCKED','createdAt':'2026-10-08T04:41:23+00:00','productionAttempt':1,'repairAttempts':1,'repairRequested':False,'repairStartedAt':'2026-10-09T08:00:09.921492+00:00','projectPath':str(self.project),'title':'John fixture','videoSha256':old_sha,'artistFocus':self.focus,'producerPhaseActive':False,'producerPhase':{'runId':J.RUN,'phase':'independent_review','workerGrantSeconds':1200,'phaseStartedAt':'2026-10-09T08:15:53.017511+00:00','invocationId':'a'*32,'serviceMainPID':12345}}
        self.save(self.folder/'run.json',self.run)
        prepared=self.folder/'partial-repair-benchmark/john-correction-prepared';prepared.mkdir(parents=True);self.planned=copy.deepcopy(self.plan);self.planned['shots'][8].update(cropX=100,cropWidth=900,reason='Preserves complete slide/thumb');self.planned['shots'][8].pop('cropXExpression')
        self.save(prepared/'plan.json',self.planned);self.save(prepared/'timeline.json',self.planned['shots']);self.file(prepared/'controller.py',b'prepared helper only')
        approved={'shotId':'s08','allowedFrameRange':J.RANGE,'sourceStart':64,'sourceSha256':'s'*64,'plannedShot':self.planned['shots'][8],'productionQa':False,'releaseApproval':False};self.save(prepared/'crop.json',approved)
        self.manifest={'kind':'john_post_review_correction_renderer','status':'PREPARED','runId':J.RUN,'projectPath':str(self.project),'technicalOnly':True,'productionQa':False,'releaseApproval':False,'allowedFrameRange':J.RANGE,'frames':731,'width':1080,'height':1920,'fps':30,'unchangedAudioSha256':C.sha(self.project/'public/audio/final-mix.m4a'),'originalBlockedReviewSha256':review_sha,'qaReserveSeconds':900,'maximumRenderSeconds':256,'helperSha256':{str(prepared/'controller.py'):C.sha(prepared/'controller.py')},'command':['python3',str(prepared/'controller.py')],'plannedFileSha256':{str(self.project/n):C.sha(prepared/f)for n,f in zip(J.JSON_INPUTS,['plan.json','timeline.json'])},'plannedFiles':{str(self.project/n):self.ref(prepared/f)for n,f in zip(J.JSON_INPUTS,['plan.json','timeline.json'])},'approvedCropPlanEvidence':self.ref(prepared/'crop.json')}
        self.manifest_path=prepared/'manifest.json';self.save(self.manifest_path,self.manifest)
        history=C._post_review_history(self.folder);self.request={'schemaVersion':1,'kind':'owner_john_post_review_correction','authorized':True,'runId':J.RUN,'projectPath':str(self.project),'exactUserInstruction':C.PARTIAL_REPAIR_INSTRUCTION,'requestedAt':'2026-10-09T08:45:00+00:00','expiresAt':'2026-10-09T20:45:00+00:00','runSha256':C.sha(self.folder/'run.json'),'partialRepairAuditSha256':history[str(self.folder/'partial-repair-request-audit.json')],'repairResultSha256':history[str(self.folder/'repair-result.json')],'repairLogSha256':history[str(self.folder/'repair.log')],'reviewerResultSha256':result_sha,'reviewerLogSha256':history[str(self.folder/'reviewer.log')],'producerReviewSha256':review_sha,'originalBlockedReviewSha256':review_sha,'evidenceSha256':J.project_evidence(C,self.project),'unchangedImmutableInputsSha256':immutable,'validatorSha256':C.sha(self.root/'production/validate.py'),'authorizationSha256':C.sha(self.root/'config/authorization.json'),'settingsSha256':C.sha(self.root/'config/settings.json'),'artistFocusSha256':self.focus['focusSha256'],'originalGrantSeconds':2100,'elapsedRepairWorkerSeconds':943.096019,'remainingRepairWorkerSeconds':1156,'allowedFrameRange':J.RANGE,'maximumCorrections':1,'requestSameAttemptCorrection':True,'allowPublication':False,'qualityExceptionUsed':False,'requiresFreshProducerQA':True,'requiresIndependentReview':True,'correctionRendererEvidence':self.ref(self.manifest_path)}
        self.request_path=self.root/'state/john-post-review-correction-requests'/f'{J.RUN}.json';self.save(self.request_path,self.request)

    def file(self,p,b):p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b);p.chmod(0o600)
    def save(self,p,v):self.file(p,(json.dumps(v,indent=2,ensure_ascii=False)+'\n').encode())
    def ref(self,p):return {'path':str(p),'sha256':C.sha(p)}
    def context(self):return J.request_context(C,self.run,self.request,self.folder)
    def fresh_fixture(self,audit):
        # Synthetic encoded bytes and generated lossless RGB PNGs exercise
        # coordinator bindings only. Media validation/review is mocked below.
        self.save(self.project/J.JSON_INPUTS[0],self.planned);self.save(self.project/J.JSON_INPUTS[1],self.planned['shots']);self.file(self.project/'public/clips/s08.mp4',b'corrected synthetic clip');self.file(self.project/'output/reel.mp4',b'new synthetic encoded export')
        current=C.sha(self.project/'output/reel.mp4');before=audit['evidenceSha256'];after=J.project_evidence(C,self.project)
        self.save(self.project/'qa/correction-ledger.json',{'schemaVersion':1,'kind':'john_s08_visual_correction','runId':J.RUN,'originalBlockedReviewSha256':J.REVIEW_SHA,'originalExportSha256':J.FAILED_SHA,'allowedFrameRange':J.RANGE,'originalImmutableInputsSha256':audit['immutableInputsSha256'],'beforeVisualInputsSha256':{str(self.project/n):before[str(self.project/n)]for n in sorted(J.MUTABLE)},'afterVisualInputsSha256':{str(self.project/n):after[str(self.project/n)]for n in sorted(J.MUTABLE)},'sourceClocksUnchanged':True,'audioUnchanged':True,'captionsUnchanged':True,'qualityExceptionUsed':False,'productionQa':False,'releaseApproval':False})
        def chunk(kind,data):return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data))
        records=[]
        for a,b in zip(self.shots,self.shots[1:]):
            boundary=b['startFrame'];record={'beforeShotId':a['id'],'afterShotId':b['id'],'boundaryFrame':boundary,'kind':'source_cut','reason':'Synthetic fixture view change','observations':'Isolated structural test; no production QA claim'}
            for key,frame in [('before',boundary-1),('after',boundary)]:
                pixel=bytes((frame%256,0,0));raw=zlib.compress((b'\0'+pixel*1080)*1920);png=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',1080,1920,8,2,0,0,0))+chunk(b'IDAT',raw)+chunk(b'IEND',b'');p=self.project/f'qa/boundaries/f{frame:04d}.png';self.file(p,png);record[key]={'file':str(p),'frame':frame,'sha256':C.sha(p)}
            records.append(record)
        self.save(self.project/'qa/source-audit.json',{'videoSha256':current,'actualShotAccounting':{'complete':True,'ordinaryNativeSpeechNotListeningWaiver':False,'timelineSegments':self.old_segments},'shotPacing':{'videoSha256':current,'boundaries':records,'sameViewMerges':[]}})
        self.save(self.project/'delivery.json',{'projectPath':str(self.project),'sha256':current,'video':str(self.project/'output/reel.mp4'),'title':'John fixture','durationSeconds':731/30,'producerQAComplete':True})
        return current
    def historical_fixture(self):
        required=('src/index.ts','src/Root.tsx','src/Video.tsx','src/Captions.tsx','src/timeline.json','src/captions.json','src/caption-pages.json','scripts/render.py','package.json','package-lock.json','tsconfig.json')
        for n in required:
            if not (self.project/n).exists():self.file(self.project/n,('Original '+n).encode())
        evidence=J.project_evidence(C,self.project);bench=self.folder/'partial-repair-benchmark/historical-fixture';browser=bench/'runtime/browser';self.file(browser,b'Synthetic browser bytes')
        runtime={str(browser):C.sha(browser),str(self.project/'src/timeline.json'):C.sha(self.project/'src/timeline.json')}
        for i in range(30):
            p=bench/f'runtime/dependency-{i}';self.file(p,f'Original runtime {i}'.encode());runtime[str(p)]=C.sha(p)
        baseline=bench/'baseline.mp4';candidate=bench/'candidate.mp4';self.file(baseline,b'Synthetic prior12frame benchmark');self.file(candidate,self.old_bytes)
        proof={'schemaVersion':1,'kind':'partial_repair_throughput','status':'PASS','runId':J.RUN,'projectPath':str(self.project),'checkedAt':'2026-10-09T08:00:00Z','finalFrames':731,'repairWorkerSeconds':2100,'qaReserveSeconds':900,'measurementMode':'full_timeline','estimatedRenderSeconds':37,'codeSha256':{str(self.project/n):evidence[str(self.project/n)]for n in required},'browserExecutable':str(browser),'rendererRuntimeFiles':[n for n in runtime if n!=str(browser)],'runtimeSha256':runtime}
        for label,video,frames,elapsed in [('baseline',baseline,12,100),('candidate',candidate,731,37)]:proof[label]={'command':['synthetic-owned-renderer','--browser-executable='+str(browser)],'frames':frames,'elapsedSeconds':elapsed,'returncode':0,'fullDecode':True,'videoPath':str(video),'videoSha256':C.sha(video)}
        report=bench/'full.json';self.save(report,{'kind':'full_timeline_caption_strip_measurement','status':'PASS','technicalOnly':True,'productionQa':False,'releaseApproval':False,'runId':J.RUN,'projectPath':str(self.project),'videoSha256':C.sha(candidate),'decodedFrames':731,'sourceTimelineFrames':731,'width':1080,'height':1920,'fps':30,'fullDecode':True,'audioPacketIdentity':True,'protectedInputsUnchanged':True,'captionComponentSha256':C.sha(self.project/'src/Captions.tsx'),'exactAlphaEquivalence':True,'allCaptionStatesInkMeasured':True,'captionInkUncropped':True,'totalElapsedSeconds':37});proof['fullTimelineVerification']=self.ref(report)
        proof_path=self.folder/'partial-repair-throughput.json';self.save(proof_path,proof);old_audit=C.read(self.folder/'partial-repair-request-audit.json');old_audit.update(evidenceSha256=evidence,throughput=proof,throughputProofSha256=C.sha(proof_path));self.save(self.folder/'partial-repair-request-audit.json',old_audit)
        self.request.update(partialRepairAuditSha256=C.sha(self.folder/'partial-repair-request-audit.json'),evidenceSha256=evidence);self.save(self.request_path,self.request);J.request_correction(C,J.RUN,self.request_path)
        audit=C.read(self.folder/(J.PREFIX+'-request-audit.json'));run=C.read(self.folder/'run.json');marker=run['postReviewCorrectionRequest'];reservation={'requestSha256':marker['requestSha256'],'auditSha256':marker['auditSha256'],'workerSeconds':1156,'originalGrantSeconds':2100,'elapsedRepairWorkerSeconds':943.096019,'normalReturn':True,'interruptionClaimed':False,'qualityExceptionUsed':False,'publicationAuthorized':False,'productionAttempt':1,'repairAttempts':1,'workerReturnedAt':self.clock.isoformat()}
        env=patch.dict(os.environ,{'INVOCATION_ID':'b'*32});env.start();self.addCleanup(env.stop)
        run.update(status='REVIEWING',postReviewCorrectionRequested=False,postReviewCorrectionReservation=reservation,remainingPostReviewCorrectionSeconds=0,producerPhaseActive=True,producerPhase={'runId':J.RUN,'phase':'john_post_review_correction_worker','workerGrantSeconds':1156,'phaseStartedAt':self.clock.isoformat(),'invocationId':'b'*32,'serviceMainPID':os.getpid(),'runStatus':'REVIEWING'});self.save(self.folder/'run.json',run);preserved=J.preserve(C,self.project,self.folder,audit,self.cfg);reservation['preservedFailureSha256']=preserved;self.save(self.folder/'run.json',run)
        self.save(self.project/'research/final-edit-plan.json',self.planned);self.save(self.project/'src/timeline.json',self.planned['shots'])
        ref={'preservedOriginal':{'path':str(self.folder/(J.PREFIX+'-preserved/project/src/timeline.json')),'sha256':runtime[str(self.project/'src/timeline.json')]},'plannedCurrent':self.manifest['plannedFiles'][str(self.project/'src/timeline.json')]}
        return evidence,proof_path,ref
    def test_truthful_original_budget_and_exact_accepted_preparation(self):
        p,b,e,h,m=self.context();self.assertEqual(b['remainingRepairWorkerSeconds'],1156);self.assertFalse(b['interruptionClaimed']);self.assertEqual(m['status'],'PREPARED');self.assertFalse(m['releaseApproval'])
    def test_bind_only_audits_and_queues_no_worker(self):
        with patch.object(C,'worker')as worker:
            result=J.request_correction(C,J.RUN,self.request_path);worker.assert_not_called()
        audit=C.read(self.folder/(J.PREFIX+'-request-audit.json'));self.assertEqual(result['newRepairAttempts'],0);self.assertEqual(audit['immutableInputsSha256'],self.request['unchangedImmutableInputsSha256']);self.assertEqual(C.sha(self.folder/'reviewer-result.json'),J.REVIEW_RESULT_SHA);self.assertNotEqual(J.REVIEW_RESULT_SHA,J.REVIEW_SHA)
        with self.assertRaises(AssertionError):J.request_correction(C,J.RUN,self.request_path)
    def test_copy_headroom_hold_precedes_any_binding_or_reservation(self):
        before=(self.folder/'run.json').read_bytes();request_before=self.request_path.read_bytes();evidence=J.project_evidence(C,self.project)
        minimum=C._production_disk_budget(self.cfg,self.project)['minimumFreeBytes']
        with patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=minimum+1)),patch.object(C,'put')as put,patch.object(C,'worker')as worker,patch.object(J,'preserve')as preserve:
            self.assertEqual(C._require_production_disk(self.cfg,self.project)['minimumFreeBytes'],minimum)
            with self.assertRaisesRegex(AssertionError,'before binding or reservation'):J.request_correction(C,J.RUN,self.request_path)
            put.assert_not_called();worker.assert_not_called();preserve.assert_not_called()
        self.assertEqual((self.folder/'run.json').read_bytes(),before);self.assertEqual(self.request_path.read_bytes(),request_before);self.assertEqual(J.project_evidence(C,self.project),evidence)
        self.assertFalse(any(self.folder.glob(J.PREFIX+'*')));self.assertNotIn('postReviewCorrectionReservation',C.read(self.folder/'run.json'))
    def test_copy_headroom_rechecked_before_consuming_bound_allowance(self):
        J.request_correction(C,J.RUN,self.request_path)
        before=(self.folder/'run.json').read_bytes();audit_path=self.folder/(J.PREFIX+'-request-audit.json');audit_before=audit_path.read_bytes()
        minimum=C._production_disk_budget(self.cfg,self.project)['minimumFreeBytes']
        with patch.dict(os.environ,{'INVOCATION_ID':'b'*32}),patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=minimum+1)),patch.object(C,'put')as put,patch.object(C,'worker')as worker,patch.object(J,'preserve')as preserve:
            with self.assertRaisesRegex(AssertionError,'before binding or reservation'):J.correction_locked(C,J.RUN,self.cfg)
            put.assert_not_called();worker.assert_not_called();preserve.assert_not_called()
        self.assertEqual((self.folder/'run.json').read_bytes(),before);self.assertEqual(audit_path.read_bytes(),audit_before)
        run=C.read(self.folder/'run.json');self.assertTrue(run['postReviewCorrectionRequested']);self.assertNotIn('postReviewCorrectionReservation',run);self.assertEqual((run['productionAttempt'],run['repairAttempts']),(1,1));self.assertFalse((self.folder/(J.PREFIX+'-preserved')).exists())
    def test_selective_preflight_accounts_actual_audit_and_reserved_run_writes(self):
        with patch.object(J,'preservation_preflight',wraps=J.preservation_preflight)as check:J.request_correction(C,J.RUN,self.request_path)
        self.assertEqual(check.call_count,1)
        args,kwargs=check.call_args;project,folder,_,cfg=args[1:];audit=C.read(folder/(J.PREFIX+'-request-audit.json'));projected=kwargs['projected_run'];pending=kwargs['pending_audit_bytes']
        self.assertEqual(pending,(folder/(J.PREFIX+'-request-audit.json')).stat().st_size)
        self.assertEqual(projected['postReviewCorrectionReservation']['workerSeconds'],1156);self.assertEqual((projected['productionAttempt'],projected['repairAttempts']),(1,1))
        selected=J.preservation_inputs(C,project,folder,audit);self.assertNotIn(str(project/'public/source/film.mp4'),selected)
        run_bytes=len(J.json_bytes(projected));copy=sum(Path(p).stat().st_size for p in selected if p!=str(folder/'run.json'))+run_bytes+len(J.json_bytes(audit['originalRun']))
        preflight=J.preservation_preflight(C,project,folder,audit,cfg,projected_run=projected)
        self.assertEqual(preflight['selectedCopyBytes'],copy);self.assertGreater(preflight['atomicRunWriteBytes'],run_bytes+4096);self.assertGreater(preflight['selectedAllocatedBytes'],copy);self.assertGreaterEqual(preflight['metadataAllowanceBytes'],preflight['preservedFileCount']*preflight['allocationUnitBytes']);self.assertEqual(preflight['storage']['futureCandidateAndQaReserveBytes'],80*1024**2);self.assertEqual(preflight['storage']['maximumBytes'],350*1024**2)
        old_bare_estimate=preflight['disk']['minimumFreeBytes']+copy+run_bytes+4096
        with patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=old_bare_estimate)),self.assertRaisesRegex(AssertionError,'before binding or reservation'):J.preservation_preflight(C,project,folder,audit,cfg,projected_run=projected)
        required=preflight['requiredFreeBytes']
        with patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=required)):
            self.assertEqual(J.preservation_preflight(C,project,folder,audit,cfg,projected_run=projected)['requiredFreeBytes'],required)
        with patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=required-1)),self.assertRaisesRegex(AssertionError,'before binding or reservation'):J.preservation_preflight(C,project,folder,audit,cfg,projected_run=projected)
        # An actual isolated copy must produce a map whose ensuing run write is
        # included in the preflight, rather than hidden by a fixed4KiB allowance.
        self.save(folder/'run.json',projected);preserved=J.preserve(C,project,folder,audit,cfg)
        after=dict(projected);after['postReviewCorrectionReservation']=dict(projected['postReviewCorrectionReservation'],preservedFailureSha256=preserved)
        self.assertEqual(preflight['preservedFileCount'],len(preserved));self.assertEqual(preflight['postPreservationRunBytes'],len(J.json_bytes(after)))
    def test_aggregate_overflow_holds_before_binding_and_reservation(self):
        oversized=self.folder/'partial-repair-benchmark/oversized.dat';oversized.parent.mkdir(exist_ok=True)
        before=(self.folder/'run.json').read_bytes()
        with oversized.open('wb')as f:f.truncate(350*1024**2)
        oversized.chmod(0o600)
        with patch.object(C,'put')as put,patch.object(C,'worker')as worker,self.assertRaisesRegex(AssertionError,'aggregate'):J.request_correction(C,J.RUN,self.request_path)
        put.assert_not_called();worker.assert_not_called();self.assertEqual((self.folder/'run.json').read_bytes(),before);self.assertFalse((self.folder/(J.PREFIX+'-request-audit.json')).exists())
        oversized.unlink();J.request_correction(C,J.RUN,self.request_path);before=(self.folder/'run.json').read_bytes()
        with oversized.open('wb')as f:f.truncate(350*1024**2)
        oversized.chmod(0o600)
        with patch.dict(os.environ,{'INVOCATION_ID':'b'*32}),patch.object(C,'put')as put,patch.object(C,'worker')as worker,self.assertRaisesRegex(AssertionError,'aggregate'):J.correction_locked(C,J.RUN,self.cfg)
        put.assert_not_called();worker.assert_not_called();self.assertEqual((self.folder/'run.json').read_bytes(),before);self.assertNotIn('postReviewCorrectionReservation',C.read(self.folder/'run.json'));self.assertFalse((self.folder/(J.PREFIX+'-preserved')).exists())
    def test_rejects_other_run_or_wrong_registered_path(self):
        for rid,path in [('20261008T064505Z',self.request_path),(J.RUN,self.folder/'request.json')]:
            with self.assertRaises(AssertionError):J.request_correction(C,rid,path)
    def test_rejects_grant_reset_attempt_and_publication_changes(self):
        for key,value in [('remainingRepairWorkerSeconds',1157),('originalGrantSeconds',2101),('elapsedRepairWorkerSeconds',0),('maximumCorrections',2),('allowPublication',True),('qualityExceptionUsed',True)]:
            old=self.request[key];self.request[key]=value
            with self.subTest(key=key),self.assertRaises(AssertionError):self.context()
            self.request[key]=old
        for key,value in [('repairAttempts',2),('productionAttempt',2),('slot','chosen-slot'),('producerServiceExit',{'interrupted':True})]:
            old=self.run.get(key);self.run[key]=value
            with self.subTest(key=key),self.assertRaises(AssertionError):self.context()
            if old is None:self.run.pop(key)
            else:self.run[key]=old
    def test_rejects_live_producer_and_ledger(self):
        p=self.root/'runs/20261009T083000Z/run.json';self.save(p,{'id':'20261009T083000Z','status':'PRODUCING'})
        with self.assertRaisesRegex(AssertionError,'producer remains active'):self.context()
        p.unlink();self.save(self.root/'state/publications.json',[{'id':J.RUN}])
        with self.assertRaisesRegex(AssertionError,'publication reservation'):self.context()
    def test_rejects_review_changes_and_unapproved_source_or_caption_changes(self):
        self.file(self.folder/'reviewer-result.json',b'{}')
        with self.assertRaises(AssertionError):self.context()
        self.file(self.folder/'reviewer-result.json',json.dumps(self.review,separators=(',',':')).encode())
        for n in ('public/source/film.mp4','src/captions.json'):
            p=self.project/n;old=p.read_bytes();self.file(p,b'changed')
            with self.subTest(n=n),self.assertRaises(AssertionError):self.context()
            self.file(p,old)
    def test_planned_semantics_reject_other_shot_clock_claim_and_caption(self):
        for field,value in [('startFrame',380),('sourceStart',65),('sourceSha256','changed'),('claim','Different claim'),('captionY',1400)]:
            plan=copy.deepcopy(self.planned);plan['shots'][8][field]=value
            with self.subTest(field=field),self.assertRaises(AssertionError):J.planned_semantics(self.plan,plan,plan['shots'])
        plan=copy.deepcopy(self.planned);plan['shots'][7]['cropX']=220
        with self.assertRaises(AssertionError):J.planned_semantics(self.plan,plan,plan['shots'])
    def test_manifest_rejects_paid_approval_or_consuming_qa_reserve_or_helper_mutation(self):
        for key,value in [('productionQa',True),('releaseApproval',True),('maximumRenderSeconds',257),('allowedFrameRange',[0,731])]:
            bad=copy.deepcopy(self.manifest);bad[key]=value;self.save(self.manifest_path,bad);self.request['correctionRendererEvidence']=self.ref(self.manifest_path)
            with self.subTest(key=key),self.assertRaises(AssertionError):J.renderer(C,self.request,self.project,self.folder)
        self.save(self.manifest_path,self.manifest);self.request['correctionRendererEvidence']=self.ref(self.manifest_path);self.file(Path(next(iter(self.manifest['helperSha256']))),b'changed')
        with self.assertRaises(AssertionError):J.renderer(C,self.request,self.project,self.folder)
    def test_rejects_aliases_private_request_modes_and_storage_overflow(self):
        alias=self.project/'public/source/alias.mp4';os.link(self.project/'public/source/film.mp4',alias)
        with self.assertRaises(AssertionError):J.project_evidence(C,self.project)
        alias.unlink();self.request_path.chmod(0o644)
        with self.assertRaises(AssertionError):J.request_correction(C,J.RUN,self.request_path)
        with self.assertRaises(AssertionError):J.storage_budget(C,self.project,self.folder,self.cfg,preservation_bytes=350*1024**2,reserve_future=True)
    def test_durable_single_reservation_before_preservation_failure_no_worker(self):
        J.request_correction(C,J.RUN,self.request_path)
        def fail(*args):
            disk=C.read(self.folder/'run.json');self.assertEqual(disk['postReviewCorrectionReservation']['workerSeconds'],1156);self.assertFalse(disk['postReviewCorrectionRequested']);raise ValueError('preservation failed')
        with patch.dict(os.environ,{'INVOCATION_ID':'b'*32}),patch.object(J,'preserve',side_effect=fail),patch.object(C,'worker')as worker:
            result=J.correction_locked(C,J.RUN,self.cfg);worker.assert_not_called()
        self.assertEqual(result['status'],'BLOCKED');self.assertEqual(result['remainingPostReviewCorrectionSeconds'],0);self.assertEqual(result['repairAttempts'],1)
        with patch.dict(os.environ,{'INVOCATION_ID':'b'*32}),self.assertRaises(AssertionError):J.correction_locked(C,J.RUN,self.cfg)
    def test_incomplete_producer_consumes_only1156_and_preserves_old_failure(self):
        J.request_correction(C,J.RUN,self.request_path)
        def incomplete(prompt,out,log,model,effort,minutes,schema):
            self.assertAlmostEqual(minutes*60,1156);self.assertEqual(os.environ['FLS_CORRECTION_RUN_ID'],J.RUN);self.assertEqual(os.environ['FLS_CORRECTION_SERVICE_MAIN_PID'],str(os.getpid()));C._track_producer_worker(out,minutes);return {'status':'BLOCKED','projectPath':str(self.project),'blockedReasons':['Incomplete real QA']}
        with patch.dict(os.environ,{'INVOCATION_ID':'b'*32}),patch.object(C,'worker',side_effect=incomplete):result=J.correction_locked(C,J.RUN,self.cfg)
        self.assertEqual(result['status'],'BLOCKED');self.assertEqual(result['postReviewCorrectionReservation']['outcome'],'failed');self.assertEqual(result['remainingPostReviewCorrectionSeconds'],0)
        preserved=result['postReviewCorrectionReservation']['preservedFailureSha256'];J.preserved_matches(C,self.folder,preserved);self.assertEqual((self.folder/(J.PREFIX+'-preserved/project/output/reel.mp4')).read_bytes(),self.old_bytes);self.assertFalse((self.folder/(J.PREFIX+'-preserved/project/public/source/film.mp4')).exists())
    def test_active_deadline_exact_grant_and_completed_reservation_rejected(self):
        run=copy.deepcopy(self.run);run.update(status='REVIEWING',producerPhaseActive=True,remainingPostReviewCorrectionSeconds=1156,postReviewCorrectionReservation={'originalGrantSeconds':2100,'workerSeconds':1156,'elapsedRepairWorkerSeconds':943.096019,'normalReturn':True,'interruptionClaimed':False,'qualityExceptionUsed':False,'publicationAuthorized':False,'reservedAt':'2026-10-09T08:58:00+00:00'})
        run['producerPhase'].update(phase='john_post_review_correction_worker',phaseStartedAt='2026-10-09T08:59:00+00:00',workerGrantSeconds=1156,runStatus='REVIEWING');phase=run['producerPhase'];self.assertTrue(J.active(C,run,phase,self.clock,self.cfg));self.assertFalse(J.active(C,run,phase,datetime(2026,10,9,10,tzinfo=timezone.utc),self.cfg))
        run['postReviewCorrectionReservation']['finishedAt']=self.clock.isoformat();self.assertFalse(J.active(C,run,phase,self.clock,self.cfg))
    def test_full_cut_schema_preserves_all_segments_and_rejects_missing230231(self):
        J.request_correction(C,J.RUN,self.request_path);audit=C.read(self.folder/(J.PREFIX+'-request-audit.json'));J.preserve(C,self.project,self.folder,audit,self.cfg);self.fresh_fixture(audit);J.validate_changes(C,self.project,audit,self.request)
        source=C.read(self.project/'qa/source-audit.json');source['shotPacing']['boundaries']=[r for r in source['shotPacing']['boundaries']if r['boundaryFrame']!=231];self.save(self.project/'qa/source-audit.json',source)
        with self.assertRaisesRegex(AssertionError,'eleven-cut evidence'):J.validate_changes(C,self.project,audit,self.request)
        self.fresh_fixture(audit);source=C.read(self.project/'qa/source-audit.json');source['actualShotAccounting']['ordinaryNativeSpeechNotListeningWaiver']=True;self.save(self.project/'qa/source-audit.json',source)
        with self.assertRaisesRegex(AssertionError,'waived ordinary speech'):J.validate_changes(C,self.project,audit,self.request)
    def test_successful_new_hash_handoff_requires_separate_review_and_gate(self):
        J.request_correction(C,J.RUN,self.request_path);audit=C.read(self.folder/(J.PREFIX+'-request-audit.json'));events=[]
        def producer(prompt,out,log,model,effort,minutes,schema):
            C._track_producer_worker(out,minutes);current=self.fresh_fixture(audit);events.append(('producer',minutes*60));return {'status':'READY_FOR_REVIEW','projectPath':str(self.project),'videoPath':str(self.project/'output/reel.mp4'),'videoSha256':current,'title':'John fixture','durationSeconds':731/30,'blockedReasons':[]}
        def reviewer(run,cfg,review_label=None):
            self.assertEqual(review_label,J.PREFIX);self.assertEqual(C.sha(self.project/'qa/production-review.json'),J.REVIEW_SHA);C._track_producer_worker(self.folder/('reviewer-'+review_label+'-result.json'),20);current=C.sha(self.project/'output/reel.mp4');events.append(('independent_review',current));self.save(self.project/'qa/production-review.json',{'status':'PASS','videoSha256':current});self.save(self.project/'qa/autopilot-gate.json',{'status':'READY_TO_PUBLISH','videoSha256':current})
        with patch.dict(os.environ,{'INVOCATION_ID':'b'*32}),patch.object(C,'worker',side_effect=producer),patch.object(C,'review_project',side_effect=reviewer),patch.object(C,'_review_handoff_evidence',side_effect=lambda p:J.project_evidence(C,p)),patch.object(J,'bound_authority')as authority:
            result=J.correction_locked(C,J.RUN,self.cfg)
        self.assertEqual(result['status'],'READY');self.assertEqual(result['productionAttempt'],1);self.assertEqual(result['repairAttempts'],1);self.assertEqual(result['remainingPostReviewCorrectionSeconds'],0);self.assertEqual(result['postReviewCorrectionReservation']['outcome'],'ready');self.assertNotEqual(result['videoSha256'],J.FAILED_SHA);self.assertEqual(events[0],('producer',1156));self.assertEqual(events[1][0],'independent_review');self.assertEqual(authority.call_count,2);self.assertEqual(C.sha(self.folder/'reviewer-result.json'),J.REVIEW_RESULT_SHA)
    def test_existing_producer_dispatches_exact_john_without_ringo_or_new_worker(self):
        J.request_correction(C,J.RUN,self.request_path)
        with patch.object(C,'_john_post_review_correction_locked',return_value={'status':'OFFLINE_JOHN_DISPATCH'})as john,patch.object(C,'_post_review_correction_locked')as ringo,patch.object(C,'worker')as worker:
            result=C.produce()
        self.assertEqual(result['status'],'OFFLINE_JOHN_DISPATCH');john.assert_called_once_with(J.RUN,self.cfg);ringo.assert_not_called();worker.assert_not_called()
    def test_canonical_crash_exit_consumes_only_john_reservation(self):
        phase={'runId':J.RUN,'invocationId':'b'*32,'serviceMainPID':os.getpid(),'phase':'john_post_review_correction_worker','phaseStartedAt':self.clock.isoformat(),'workerGrantSeconds':1156,'runStatus':'REVIEWING'}
        run=copy.deepcopy(self.run);run.update(status='REVIEWING',producerPhase=phase,producerPhaseActive=True,remainingPostReviewCorrectionSeconds=1156,postReviewCorrectionReservation={'workerSeconds':1156,'normalReturn':True});self.save(self.folder/'run.json',run);self.save(self.root/'state/producer-service-phase.json',phase)
        with patch.dict(os.environ,{'INVOCATION_ID':'b'*32,'SERVICE_RESULT':'oom-kill','EXIT_CODE':'killed','EXIT_STATUS':'TERM'}),patch.object(C,'worker')as worker:result=C.producer_exit();worker.assert_not_called()
        self.assertEqual(result['status'],'BLOCKED');self.assertEqual(result['postReviewCorrectionReservation']['outcome'],'service_failed');self.assertEqual(result['remainingPostReviewCorrectionSeconds'],0);self.assertEqual(result['productionAttempt'],1);self.assertEqual(result['repairAttempts'],1)
    def test_actual_review_wiring_checks_identity_hash_and_runs_unchanged_validator(self):
        self.file(self.root/'production/reviewer-prompt.md',b'Independent reviewer contract')
        for name in C.REVIEW_ROLES.values():self.file(self.project/name,b'Offline image fixture')
        current=self.fresh_fixture({'evidenceSha256':J.project_evidence(C,self.project),'immutableInputsSha256':self.request['unchangedImmutableInputsSha256']})
        self.save(self.project/'qa/visual-review.json',{'videoSha256':current,'actionInspection':{}})
        run=copy.deepcopy(self.run);run.pop('artistFocus');run['postReviewCorrectionReservation']={'videoSha256':current,'reservedAt':self.clock.isoformat(),'workerSeconds':1156}
        result={'status':'PASS','videoSha256':current,'reviewedAt':self.clock.isoformat(),'reviewer':{'role':'independent_codex_reviewer','runId':J.RUN+'-independent-review-'+J.PREFIX},'unresolvedIssues':[]}
        validator=types.SimpleNamespace(validate=lambda *args:{'status':'READY_TO_PUBLISH','videoSha256':current,'blockedReasons':[]})
        def worker(prompt,out,*args):
            context=json.loads(prompt.split('\n\n')[-1]);old=context['postReviewCorrection'];self.assertEqual(old['originalBlockedReview'],str(self.folder/'reviewer-result.json'));self.assertEqual(old['originalBlockedReviewSha256'],J.REVIEW_RESULT_SHA);self.assertEqual(old['originalBlockedProjectReviewSha256'],J.PRODUCER_REVIEW_SHA);self.assertEqual(out.name,'reviewer-'+J.PREFIX+'-result.json')
            images=args[5];self.assertEqual(len(images),27);self.assertEqual(context['actualNativeImageAttachments'],{str(p.relative_to(self.project)):C.sha(p)for p in images});self.assertTrue(args[6]);self.assertIn(self.project/'qa/boundaries/f0230.png',images);self.assertIn(self.project/'qa/boundaries/f0231.png',images);return result
        with patch.object(C,'_check_requested_artist'),patch.object(C,'_john_correction_module',return_value=J),patch.object(C,'worker',side_effect=worker),patch.object(C,'_adopt_producer_phase'),patch.object(C,'module',return_value=validator)as load_validator:C.review_project(run,self.cfg,J.PREFIX)
        self.assertEqual(load_validator.call_args.args[1],self.root/'production/validate.py');self.assertEqual(C.read(self.project/'qa/autopilot-gate.json')['status'],'READY_TO_PUBLISH')
        result['videoSha256']='wrong'
        with patch.object(C,'_check_requested_artist'),patch.object(C,'_john_correction_module',return_value=J),patch.object(C,'worker',return_value=result),patch.object(C,'_adopt_producer_phase'),self.assertRaisesRegex(AssertionError,'different export hash'):C.review_project(run,self.cfg,J.PREFIX)
    def test_historical_timeline_reads_real_preserved_bytes_without_rewriting_proof(self):
        evidence,path,ref=self.historical_fixture();before=path.read_bytes();old=ref['preservedOriginal']['sha256'];current=C.sha(self.project/'src/timeline.json');self.assertNotEqual(old,current)
        with self.assertRaisesRegex(AssertionError,'Benchmark runtime changed'):C._partial_throughput(self.project,J.RUN,evidence,completed_candidate_reuse=True)
        proof,digest=C._partial_throughput(self.project,J.RUN,evidence,completed_candidate_reuse=True,historical_timeline_evidence=ref);self.assertEqual(path.read_bytes(),before);self.assertEqual(digest,C.sha(path));self.assertEqual(proof['runtimeSha256'][str(self.project/'src/timeline.json')],old);self.assertEqual(C.sha(self.project/'src/timeline.json'),current)
    def test_historical_adapter_rejects_changed_other_runtime_old_or_current_timeline(self):
        evidence,path,ref=self.historical_fixture();proof=C.read(path)
        for p in [Path(ref['preservedOriginal']['path']),self.project/'src/timeline.json',Path(next(n for n in proof['runtimeSha256']if 'dependency-29'in n))]:
            original=p.read_bytes();self.file(p,b'Changed bytes')
            with self.subTest(p=p.name),self.assertRaises(AssertionError):C._partial_throughput(self.project,J.RUN,evidence,completed_candidate_reuse=True,historical_timeline_evidence=ref)
            self.file(p,original)
    def test_historical_adapter_rejects_unscoped_initial_ringo_and_reset_reservation(self):
        evidence,path,ref=self.historical_fixture()
        with self.assertRaises(AssertionError):C._partial_throughput(self.project,J.RUN,evidence,historical_timeline_evidence=ref)
        with self.assertRaises(AssertionError):C._john_historical_timeline(self.project,'20261008T064505Z',C.read(path),C.sha(path),ref)
        run=C.read(self.folder/'run.json');run['postReviewCorrectionReservation']['workerSeconds']=2100;self.save(self.folder/'run.json',run)
        with self.assertRaisesRegex(AssertionError,'reservation differs'):C._partial_throughput(self.project,J.RUN,evidence,completed_candidate_reuse=True,historical_timeline_evidence=ref)

if __name__=='__main__':unittest.main()
