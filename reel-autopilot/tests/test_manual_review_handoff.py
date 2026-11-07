"""Small offline fixtures: no production, rendering, network or real workers."""
import copy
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
spec=importlib.util.spec_from_file_location('manual_handoff_test_control',BASE/'scripts/control.py')
C=importlib.util.module_from_spec(spec);spec.loader.exec_module(C)
M=C._manual_completion_module()

class ManualFixture(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.work=Path(self.temp.name);self.root=self.work/'reel-autopilot';self.rid='20261010T101503Z'
        self.folder=self.root/'runs'/self.rid;self.project=self.work/('remotion-auto-fixture-'+self.rid)
        self.now=datetime(2026,10,10,12,30,tzinfo=timezone.utc)
        self.cfg={'enabled':True,'timezone':'UTC','maxReviewMinutes':20,'maxProductionMinutes':95,
                  'minFreeDiskMB':1,'maxDiskMBPerProject':350,'reviewModel':'offline','reviewReasoningEffort':'high'}
        self.workers=[];self.gates=[]
        for p in (patch.object(C,'ROOT',self.root),patch.object(C,'WORK',self.work),patch.object(C,'NOW',lambda:self.now),
                  patch.object(C,'assert_enabled',lambda:self.cfg),patch.object(C,'settings',lambda:self.cfg),
                  patch.object(C,'notify',lambda *a,**k:None),patch.object(C,'_blocked_project_process_snapshot',lambda *a:{'idle':True}),
                  patch.object(C,'worker',side_effect=self.worker),patch.object(C,'module',side_effect=self.module)):
            p.start();self.addCleanup(p.stop)
        for name in ('config','state','production','storage','requests'):(self.root/name).mkdir(parents=True)
        self.folder.mkdir(parents=True)
        for name in ('qa','output','src','research','public/audio','public/source'):(self.project/name).mkdir(parents=True)
        self.save(self.root/'config/settings.json',self.cfg);self.save(self.root/'config/authorization.json',{'standing':True})
        self.file(self.root/'production/validate.py',b'unchanged offline validator')
        self.file(self.root/'production/reviewer-prompt.md',b'ALL ordinary review gates')
        self.file(self.project/'output/reel.mp4',b'new manually corrected crop')
        self.file(self.project/'output/reel-before-manual.mp4',b'old failed repair')
        self.file(self.project/'output/cover.jpg',b'actual cover')
        for path in C.REVIEW_ROLES.values():
            if not (self.project/path).exists():self.file(self.project/path,path.encode())
        self.current=C.sha(self.project/'output/reel.mp4');self.failed=C.sha(self.project/'output/reel-before-manual.mp4')
        self.file(self.project/'public/source/source.mp4',b'fixed source');self.file(self.project/'public/audio/narration.mp3',b'fixed narration');self.file(self.project/'public/audio/final-mix.m4a',b'fixed audio')
        self.save(self.project/'research/source-map.json',{'fixed':'story'})
        self.save(self.project/'src/caption-pages.json',{'fixed':'captions'})
        self.save(self.project/'qa/production-provenance.json',{'lockedMap':{'file':'research/source-map.json','sha256':C.sha(self.project/'research/source-map.json')},'narrationArtifacts':[{'file':'public/audio/narration.mp3','sha256':C.sha(self.project/'public/audio/narration.mp3')}]})
        self.save(self.project/'research/sources.json',{'sources':[{'file':'public/source/source.mp4','sha256':C.sha(self.project/'public/source/source.mp4')}]})
        self.save(self.project/'research/novelty.json',{'checks':[]})
        for name in ('research/final-edit-plan.json','src/timeline.json','qa/audio-plan.json','qa/cover-selection.json','output/post-draft.json'):self.save(self.project/name,{'real':'artifact'})
        self.save(self.project/'research/autopilot-topic.json',{'artistTerms':['The Beatles']})
        qa={k:'qa/'+k+'.json' for k in ('technical','browser','source','audio','captionFit','style','visual')}
        for k,name in qa.items():self.save(self.project/name,{'status':'PASS','videoSha256':self.current})
        self.delivery={'status':'READY_FOR_REVIEW','published':False,'projectPath':str(self.project),'video':str(self.project/'output/reel.mp4'),'sha256':self.current,'bytes':(self.project/'output/reel.mp4').stat().st_size,'cover':str(self.project/'output/cover.jpg'),'coverSha256':C.sha(self.project/'output/cover.jpg'),'qa':qa,'sources':'research/sources.json','draftMetadata':'output/post-draft.json','title':'Retained same story','durationSeconds':32.3}
        self.save(self.project/'delivery.json',self.delivery)
        self.integrity()
        brief=self.root/'requests/brief.md';self.file(brief,b'Existing make next editorial scope')
        self.binding={'id':'existing-make-next','runId':self.rid,'artist':'The Beatles','exactUserInstruction':'make next','briefPath':str(brief),'briefSha256':C.sha(brief)}
        self.save(self.root/'state/user-production-requests.json',{'schemaVersion':1,'requests':[dict(self.binding,status='BLOCKED')]})
        self.initial='1'*64
        self.save(self.folder/'producer-result.json',{'status':'READY_FOR_REVIEW','projectPath':str(self.project),'videoSha256':self.initial})
        self.save(self.folder/'repair-result.json',{'status':'BLOCKED','projectPath':str(self.project),'videoPath':str(self.project/'output/reel.mp4'),'videoSha256':self.failed,'blockedReasons':['FACE_FRAMING']})
        self.review={'status':'BLOCKED','videoSha256':self.initial,'reviewer':{'role':'independent_codex_reviewer','runId':self.rid+'-independent-review'}}
        self.save(self.folder/'reviewer-result.json',self.review);self.save(self.project/'qa/production-review.json',self.review)
        for name in ('producer.log','producer-prompt.md','repair.log','reviewer-prompt.md'):self.file(self.folder/name,b'exact original '+name.encode())
        self.file(self.folder/'reviewer.log',b'Original first review\nCOORDINATOR WORKER TIME BOUND:\n{"hardDeadlineUtc": "2026-10-10T11:48:00+00:00", "maximumWorkerSeconds": 1200}\n')
        self.run={'id':self.rid,'status':'BLOCKED','createdAt':'2026-10-10T10:15:03+00:00','updatedAt':(self.now-timedelta(minutes=15)).isoformat(),'productionAttempt':1,'repairAttempts':1,'productionWorkerGrantSeconds':5700,'producerPhaseActive':False,'producerPhase':{'runId':self.rid,'phase':'repair_worker','workerGrantSeconds':2100,'runStatus':'REVIEWING','invocationId':'a'*32,'serviceMainPID':123456,'phaseStartedAt':'2026-10-10T11:40:00+00:00'},'projectPath':str(self.project),'productionRequest':self.binding,'videoSha256':self.initial,'failure':'Repair did not finish the same reel'}
        self.save(self.folder/'run.json',self.run)
        immutable={str(self.project/name):C.sha(self.project/name)for name in ('research/source-map.json','src/caption-pages.json','public/audio/final-mix.m4a','public/audio/narration.mp3','public/source/source.mp4')}
        self.preserved={'path':str(self.project/'output/reel-before-manual.mp4'),'sha256':self.failed}
        self.ledger={'schemaVersion':1,'kind':'manual_same_run_correction','runId':self.rid,'projectPath':str(self.project),'productionRequestId':self.binding['id'],'startedAt':(self.now-timedelta(minutes=12)).isoformat(),'finishedAt':(self.now-timedelta(minutes=2)).isoformat(),'maximumSeconds':900,'producerWorkers':0,'newProductionAttempts':0,'newRepairAttempts':0,'interruptionClaimed':False,'qualityExceptionUsed':False,'publicationAuthorized':False,'originalRepairResultSha256':C.sha(self.folder/'repair-result.json'),'preservedFailedExport':self.preserved,'immutableInputsSha256':immutable}
        self.ledger_path=self.folder/'manual-correction.json';self.save(self.ledger_path,self.ledger)
        self.request={'schemaVersion':1,'kind':'same_run_manual_review_handoff','runId':self.rid,'projectPath':str(self.project),'requestedAt':self.now.isoformat(),'expiresAt':(self.now+timedelta(hours=1)).isoformat(),'productionRequestId':self.binding['id'],'runSha256':C.sha(self.folder/'run.json'),'repairResultSha256':C.sha(self.folder/'repair-result.json'),'firstReviewResultSha256':C.sha(self.folder/'reviewer-result.json'),'preservedFailedExport':self.preserved,'manualCorrectionEvidence':{'path':str(self.ledger_path),'sha256':C.sha(self.ledger_path)},'handoffEvidenceSha256':C._review_handoff_evidence(self.project),'historicalRecordsSha256':M.history(C,self.folder),'settingsSha256':C.sha(self.root/'config/settings.json'),'authorizationSha256':C.sha(self.root/'config/authorization.json'),'maximumReviews':1,'maximumReviewSeconds':1200,'producerWorkers':0,'newProductionAttempts':0,'newRepairAttempts':0,'allowPublication':False,'qualityExceptionUsed':False}
        self.request_path=self.root/'state/manual-review-handoff-requests'/f'{self.rid}.json';self.save(self.request_path,self.request)

    def file(self,path,data):
        path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data);path.chmod(0o600)

    def save(self,path,value):
        C.write(path,value);path.chmod(0o600)

    def module(self,name,path):
        if name=='fls_validation':return types.SimpleNamespace(validate=self.gate)
        spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

    def gate(self,project,authorization,work):
        self.gates.append((project,authorization,work));return {'status':'READY_TO_PUBLISH','videoSha256':self.current}

    def worker(self,prompt,out,log,model,effort,minutes,schema,images,readonly):
        saved=C.read(self.folder/'run.json');self.assertFalse(saved['manualCompletionRequested']);self.assertEqual(saved['manualCompletionReservation']['reviewSlot'],2)
        self.assertEqual(minutes,20);self.assertTrue(readonly);self.assertEqual(out.name,'reviewer-manual-completion-result.json')
        self.assertIn('manually corrected exact current export',prompt);self.assertIn('exact requested artist',prompt)
        self.workers.append(out);C._track_producer_worker(out,minutes)
        result={'status':'PASS','videoSha256':self.current,'reviewer':{'role':'independent_codex_reviewer','runId':self.rid+'-independent-review-manual-completion'},'reviewedAt':self.now.isoformat()};self.save(out,result);return result

    def queue(self):return C.request_manual_review_handoff(self.rid,str(self.request_path))

    def execute(self):
        with patch.dict(os.environ,{'INVOCATION_ID':'b'*32}):return C._manual_completion_review_locked(self.rid,self.cfg)

    def refresh_request(self):self.save(self.request_path,self.request)

    def integrity(self):
        paths=[self.project/'delivery.json']+[self.project/path for path in self.delivery['qa'].values()]
        self.save(self.project/'qa/producer-integrity.json',{'status':'PASS','role':'producer_integrity_only','videoSha256':self.current,'errors':[],'evidenceHashes':{str(p):C.sha(p)for p in paths}})

    def refreshed_handoff(self):
        self.integrity();self.request['handoffEvidenceSha256']=C._review_handoff_evidence(self.project);self.request['authorizationSha256']=C.sha(self.root/'config/authorization.json');self.refresh_request()

class ManualReviewTests(ManualFixture):
    def test_normal_finalizer_schema_needs_current_bound_integrity_not_invented_flag(self):
        self.assertNotIn('producerQAComplete',self.delivery)
        self.assertEqual(self.queue()['status'],'MANUAL_COMPLETION_REVIEW_PENDING')

    def test_stale_or_unbound_integrity_rejected(self):
        path=self.project/'qa/producer-integrity.json';original=C.read(path)
        for field,value in [('status','FAIL'),('videoSha256','f'*64),('errors',['actual error']),('evidenceHashes',{})]:
            with self.subTest(field=field):
                bad=copy.deepcopy(original);bad[field]=value;self.save(path,bad)
                self.request['handoffEvidenceSha256']=C._review_handoff_evidence(self.project);self.refresh_request()
                with self.assertRaisesRegex(AssertionError,'integrity'):self.queue()
        self.assertEqual(self.workers,[])

    def test_gold_caption_exception_requires_existing_authorization_and_style_only(self):
        auth={k:True for k in ('authorized','autonomousCreation','autonomousReview','goldAnimatedCaptionsPreviouslyAuthorized')}
        self.save(self.root/'config/authorization.json',auth)
        style={'status':'PASS_WITH_USER_APPROVED_CAPTION_EXCEPTION','videoSha256':self.current,'kineticTypography':True,'exception':'Only user-approved compact gold voice-synced captions','captionOnlyText':True,'endScreen':False,'decorativeTextLayers':0,'graphicCards':0,'contactSheetReviewed':True,'sourceMapBeforeNarration':True,'artistMusicFromOpening':True,'artistMusicUnderNarration':True,'nativeAudioSynchronized':True}
        self.save(self.project/'qa/style.json',style);self.refreshed_handoff()
        for field in auth:
            denied=dict(auth);denied[field]=False;self.save(self.root/'config/authorization.json',denied);self.refreshed_handoff()
            with self.subTest(field=field),self.assertRaisesRegex(AssertionError,'standing authorization'):self.queue()
        self.save(self.root/'config/authorization.json',auth);self.refreshed_handoff()
        for role in ('technical','browser','source','audio','captionFit','visual'):
            path=self.project/self.delivery['qa'][role];saved=C.read(path);self.save(path,style);self.refreshed_handoff()
            with self.subTest(role=role),self.assertRaisesRegex(AssertionError,role+' QA'):self.queue()
            self.save(path,saved);self.refreshed_handoff()
        self.assertEqual(self.queue()['status'],'MANUAL_COMPLETION_REVIEW_PENDING');self.assertEqual(self.workers,[])

    def test_pending_request_allocates_no_worker_and_preserves_failure(self):
        self.assertEqual(self.queue()['status'],'MANUAL_COMPLETION_REVIEW_PENDING');saved=C.read(self.folder/'run.json')
        self.assertEqual(saved['status'],'BLOCKED');self.assertEqual(saved['repairAttempts'],1);self.assertEqual(self.workers,[])
        self.assertEqual(C._pending_repair_project([saved]),self.project)

    def test_only_unused_second_review_runs_and_normal_gate_pass_sets_ready(self):
        historical=M.history(C,self.folder);self.queue();saved=self.execute()
        self.assertEqual(saved['status'],'READY');self.assertEqual(saved['productionAttempt'],1);self.assertEqual(saved['repairAttempts'],1)
        self.assertEqual(len(self.workers),1);self.assertEqual(len(self.gates),1);self.assertEqual(M.history(C,self.folder),historical)
        self.assertEqual(saved['manualCompletionReservation']['outcome'],'ready')
        self.assertEqual(C.read(self.root/'state/user-production-requests.json')['requests'][0]['status'],'COMPLETED_READY')
        with self.assertRaises(AssertionError):self.execute()
        with self.assertRaises(AssertionError):self.queue()
        self.assertEqual(len(self.workers),1)

    def test_budget_attempt_or_publication_expansion_rejected_before_reservation(self):
        for key,value in [('maximumReviewSeconds',1201),('maximumReviewSeconds',True),('maximumReviews',2),('producerWorkers',1),('newRepairAttempts',1),('allowPublication',True),('qualityExceptionUsed',True)]:
            with self.subTest(key=key,value=value):
                request=copy.deepcopy(self.request);request[key]=value;self.save(self.request_path,request)
                with self.assertRaises(AssertionError):self.queue()
                self.assertNotIn('manualCompletionReservation',C.read(self.folder/'run.json'));self.assertEqual(self.workers,[])

    def test_incomplete_current_qa_rejected_even_with_fresh_hash_manifest(self):
        self.save(self.project/'qa/source.json',{'status':'BLOCKED','videoSha256':self.current})
        self.request['handoffEvidenceSha256']=C._review_handoff_evidence(self.project);self.refresh_request()
        with self.assertRaisesRegex(AssertionError,'source QA'):self.queue()

    def test_changed_original_record_or_immutable_source_rejected(self):
        self.file(self.folder/'repair.log',b'changed original record')
        with self.assertRaisesRegex(AssertionError,'history changed'):self.queue()
        self.request['historicalRecordsSha256']=M.history(C,self.folder);self.refresh_request()
        self.file(self.project/'public/audio/final-mix.m4a',b'changed audio')
        with self.assertRaisesRegex(AssertionError,'immutable'):self.queue()

    def test_two_original_review_launches_or_existing_supplemental_review_rejected(self):
        old=(self.folder/'reviewer.log').read_bytes();self.file(self.folder/'reviewer.log',old+old)
        self.request['historicalRecordsSha256']=M.history(C,self.folder);self.refresh_request()
        with self.assertRaisesRegex(AssertionError,'second review'):self.queue()
        self.file(self.folder/'reviewer.log',old);self.request['historicalRecordsSha256']=M.history(C,self.folder);self.refresh_request()
        self.save(self.folder/'reviewer-another-result.json',{'status':'BLOCKED'})
        with self.assertRaisesRegex(AssertionError,'Another review'):self.queue()

    def test_timeout_or_expired_request_or_manual_overtime_is_rejected(self):
        self.run['failure']='Bounded Codex worker timed out; no upload attempted';self.save(self.folder/'run.json',self.run)
        self.request['runSha256']=C.sha(self.folder/'run.json');self.refresh_request()
        with self.assertRaisesRegex(AssertionError,'normal returned'):self.queue()
        self.run['failure']='Repair did not finish the same reel';self.save(self.folder/'run.json',self.run)
        self.request['runSha256']=C.sha(self.folder/'run.json');self.request['expiresAt']=self.now.isoformat();self.refresh_request()
        with self.assertRaisesRegex(AssertionError,'expired'):self.queue()
        self.request['expiresAt']=(self.now+timedelta(hours=1)).isoformat();self.ledger['startedAt']=(self.now-timedelta(minutes=18)).isoformat();self.save(self.ledger_path,self.ledger)
        self.request['manualCorrectionEvidence']['sha256']=C.sha(self.ledger_path);self.refresh_request()
        with self.assertRaisesRegex(AssertionError,'local time bound'):self.queue()

    def test_request_edit_or_gate_hold_consumes_no_new_worker_budget(self):
        self.queue();self.request['maximumReviewSeconds']=1201;self.refresh_request()
        with self.assertRaisesRegex(AssertionError,'request/audit changed'):self.execute()
        self.request['maximumReviewSeconds']=1200;self.refresh_request()
        with patch.object(C,'module',side_effect=lambda name,path:types.SimpleNamespace(validate=lambda *a:{'status':'BLOCKED','videoSha256':self.current,'blockedReasons':['actual hold']}) if name=='fls_validation' else self.module(name,path)):
            saved=self.execute()
        self.assertEqual(saved['status'],'BLOCKED');self.assertEqual(saved['manualCompletionReservation']['outcome'],'failed')
        with self.assertRaises(AssertionError):self.execute()
        self.assertEqual(len(self.workers),1)

    def test_canonical_service_exit_consumes_review_and_never_replays(self):
        self.queue()
        def killed(*args,**kwargs):
            C._track_producer_worker(args[1],20);raise SystemExit('simulate service death')
        with patch.object(C,'worker',side_effect=killed),self.assertRaises(SystemExit):self.execute()
        with patch.dict(os.environ,{'INVOCATION_ID':'b'*32,'SERVICE_RESULT':'timeout','EXIT_CODE':'killed','EXIT_STATUS':'TERM'}):saved=C.producer_exit()
        self.assertEqual(saved['status'],'BLOCKED');self.assertFalse(saved['producerPhaseActive'])
        self.assertEqual(saved['manualCompletionReservation']['outcome'],'service_failed')
        with self.assertRaises(AssertionError):self.execute()

    def test_held_publisher_lock_private_request_and_aggregate_storage_are_enforced(self):
        with C.lock('publisher')as acquired:
            self.assertTrue(acquired)
            with self.assertRaisesRegex(AssertionError,'publisher'):self.queue()
        self.request_path.chmod(0o644)
        with self.assertRaisesRegex(AssertionError,'private'):self.queue()
        self.request_path.chmod(0o600)
        self.cfg['maxDiskMBPerProject']=2;self.save(self.root/'config/settings.json',self.cfg)
        self.request['settingsSha256']=C.sha(self.root/'config/settings.json');self.refresh_request()
        with self.assertRaisesRegex(AssertionError,'aggregate project budget'):self.queue()
        self.assertEqual(self.workers,[]);self.assertNotIn('manualCompletionRequest',C.read(self.folder/'run.json'))

    def test_active_deadline_requires_exact_live_phase_and_unexpired_1200_seconds(self):
        self.queue()
        def killed(*args,**kwargs):C._track_producer_worker(args[1],20);raise SystemExit()
        with patch.object(C,'worker',side_effect=killed),self.assertRaises(SystemExit):self.execute()
        run=C.read(self.folder/'run.json');phase=run['producerPhase']
        self.assertTrue(C._active_manual_completion_review(run,phase,self.now,self.cfg))
        self.assertFalse(C._active_manual_completion_review(run,phase,self.now+timedelta(seconds=1200),self.cfg))
        for key,value in [('workerGrantSeconds',1201),('workerGrantSeconds',True),('invocationId','invalid'),('serviceMainPID',0)]:
            broken=copy.deepcopy(run);broken['producerPhase'][key]=value
            self.assertFalse(C._active_manual_completion_review(broken,broken['producerPhase'],self.now,self.cfg))

if __name__=='__main__':unittest.main()
