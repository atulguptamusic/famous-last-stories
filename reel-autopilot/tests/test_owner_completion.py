"""Offline owner completion reservations preserve automatic limits and quality."""
import copy
import importlib.util
import json
import os
import types
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('owner_completion_fixture',BASE/'tests/test_production_storage_adoption.py')
F=importlib.util.module_from_spec(spec);spec.loader.exec_module(F)
C=F.C

class OwnerCompletionFixture(F.Fixture):
    def setUp(self):
        super().setUp();self.cfg.update(reviewModel='offline-review',reviewReasoningEffort='high')
        self.rid=C.OWNER_COMPLETION_RUN;self.folder=self.root/'runs'/self.rid;self.folder.mkdir()
        self.project=self.work/('remotion-auto-beatles-ringo-elvis-shake-'+self.rid)
        for name in ('output','qa','research','src','public/source','scripts'):(self.project/name).mkdir(parents=True)
        for name in ('output/reel.mp4','output/reel-before-arrival-repair.mp4','qa/arrival-test.mp4','output/cover.jpg',
                     'qa/final-contact.jpg','qa/inspect-opening.jpg','qa/inspect-middle.jpg','qa/inspect-ending.jpg'):
            (self.project/name).write_bytes(name.encode());(self.project/name).chmod(0o600)
        self.video=self.project/'output/reel.mp4';self.cover=self.project/'output/cover.jpg'
        self.badsha=C.sha(self.video);self.oldsha=C.sha(self.project/'output/reel-before-arrival-repair.mp4')
        for p in (patch.object(C,'OWNER_COMPLETION_VIDEO_SHA',self.badsha),patch.object(C,'OWNER_COMPLETION_OLD_VIDEO_SHA',self.oldsha)):
            p.start();self.addCleanup(p.stop)
        qa={'technical':'qa/export-verification.json','browser':'qa/browser-playback.json','source':'qa/source-audit.json',
            'audio':'qa/speech-verification.json','captionFit':'qa/caption-layout.json','style':'qa/style-validation.json','visual':'qa/visual-review.json'}
        for path in qa.values():self.save(self.project/path,{'status':'BLOCKED','videoSha256':self.badsha})
        for path in ('research/source-map.json','research/source-map-visual-revision.json','research/final-edit-plan.json',
                     'research/novelty.json','src/timeline.json','src/caption-pages.json','qa/production-provenance.json',
                     'qa/arrival-test-inputs.json','output/post-draft.json'):
            self.save(self.project/path,{'fixture':'retained original input'})
        self.save(self.project/'research/autopilot-topic.json',{'artistTerms':['The Beatles']})
        source=self.project/'public/source/source.mp4';source.write_bytes(b'Original immutable source');source.chmod(0o600)
        self.save(self.project/'research/sources.json',{'sources':[{'file':str(source),'sha256':C.sha(source)}]})
        self.delivery={'status':'BLOCKED','published':False,'producerQAComplete':False,'projectPath':str(self.project),
                       'video':str(self.video),'sha256':self.badsha,'bytes':self.video.stat().st_size,
                       'cover':str(self.cover),'coverSha256':C.sha(self.cover),'qa':qa,'sources':'research/sources.json',
                       'draftMetadata':'output/post-draft.json','title':'Exact Ringo retained reel','durationSeconds':26.4}
        self.save(self.project/'delivery.json',self.delivery)
        self.result={'status':'BLOCKED','projectPath':str(self.project),'videoPath':str(self.video),
                     'videoSha256':self.badsha,'title':self.delivery['title'],'durationSeconds':26.4,
                     'blockedReasons':['EXPORT_TIMESTAMP_FAILURE: true defect','PRODUCER_QA_INCOMPLETE: truthful unfinished checks'],
                     'reason':'Actual normal blocked repair'}
        self.save(self.folder/'repair-result.json',self.result)
        for name in ('producer-result.json','producer.log','producer-prompt.md','repair.log','blocked-project-adoption-audit.json'):
            (self.folder/name).write_text('Exact retained original '+name);(self.folder/name).chmod(0o600)
        (self.project/'scripts/assemble-arrival-repair.py').write_text('Exact pre-audited continuous encoding recipe')
        (self.project/'scripts/assemble-arrival-repair.py').chmod(0o600)
        context=patch.object(C,'OWNER_COMPLETION_ASSEMBLY_SHA',C.sha(self.project/'scripts/assemble-arrival-repair.py'))
        context.start();self.addCleanup(context.stop)
        self.focus={'id':'beatles-only','artist':'The Beatles','focusSha256':'a'*64,'briefSha256':'b'*64}
        self.run={'id':self.rid,'status':'BLOCKED','createdAt':'2026-10-07T11:15:01+00:00','updatedAt':self.clock.isoformat(),
                  'productionAttempt':1,'productionWorkerGrantSeconds':5700,'producerModel':'offline','artistFocus':self.focus,
                  'projectPath':str(self.project),'videoSha256':self.oldsha,'repairAttempts':1,'repairRequested':False,
                  'producerPhase':{'runId':self.rid,'phase':'repair_worker','serviceMainPID':123456},
                  'producerPhaseActive':False,'failure':'Repair did not finish the same reel'}
        self.save(self.folder/'run.json',self.run)
        self.save(self.root/'config/authorization.json',{'unchanged':'standing authorization'})
        self.save(self.root/'config/settings.json',self.cfg)
        (self.root/'production/worker-prompt.md').write_text('Actual producer rules')
        self.path=self.root/'state/owner-completion-requests'/f'{self.rid}.json'
        self.request={'schemaVersion':1,'kind':'owner_same_project_completion','authorized':True,'runId':self.rid,
                      'projectPath':str(self.project),'exactUserInstruction':C.OWNER_COMPLETION_INSTRUCTION,
                      'requestedAt':(self.clock-timedelta(minutes=1)).isoformat(),'expiresAt':(self.clock+timedelta(hours=1)).isoformat(),
                      'runSha256':C.sha(self.folder/'run.json'),'repairResultSha256':C.sha(self.folder/'repair-result.json'),
                      'deliverySha256':C.sha(self.project/'delivery.json'),'videoSha256':self.badsha,
                      'settingsSha256':C.sha(self.root/'config/settings.json'),'authorizationSha256':C.sha(self.root/'config/authorization.json'),
                      'artistFocusSha256':self.focus['focusSha256'],'evidenceSha256':C._blocked_project_evidence(self.project),
                      'immutableInputsSha256':C._owner_completion_immutable_inputs(self.project),
                      'historicalRecordsSha256':C._owner_completion_history(self.folder),
                      'maximumCompletions':1,'maximumWorkerSeconds':2700,'allowNewTopic':False,'allowPublication':False,'qualityExceptionUsed':False}
        self.save(self.path,self.request)
        for p in (patch.object(C,'_owner_artist_focus',return_value=(self.focus,'unchanged owner brief')),
                  patch.object(C,'_blocked_project_process_snapshot',return_value={'activeProjectProcesses':[],'stoppedProducerAndProjectProcesses':True})):
            p.start();self.addCleanup(p.stop)

    def reserve(self):return C.request_owner_completion(self.rid,self.path)

    def consume(self):
        with patch.dict(os.environ,{'INVOCATION_ID':'a'*32}),C.lock('producer')as acquired:
            self.assertTrue(acquired);return C._owner_completion_locked(self.rid,self.cfg)

    def assert_refused(self):
        before=(self.folder/'run.json').read_bytes()
        with self.assertRaises((AssertionError,KeyError,ValueError)):self.reserve()
        self.assertEqual((self.folder/'run.json').read_bytes(),before)
        self.assertFalse((self.folder/'owner-completion-request-audit.json').exists());self.assertEqual(self.calls,[])

    def change_run(self,**values):
        self.run.update(values);self.save(self.folder/'run.json',self.run)
        self.request['runSha256']=C.sha(self.folder/'run.json');self.save(self.path,self.request)

class OwnerCompletionReservationTests(OwnerCompletionFixture):
    def test_request_preserves_original_history_and_only_queues_completion(self):
        before=(self.folder/'repair-result.json').read_bytes();result=self.reserve();saved=C.read(self.folder/'run.json')
        for k,v in self.run.items():self.assertEqual(saved[k],v)
        self.assertEqual(saved['repairAttempts'],1);self.assertEqual(saved['productionAttempt'],1)
        self.assertTrue(saved['ownerCompletionRequested']);self.assertNotIn('ownerCompletionAttempts',saved)
        self.assertEqual(saved['videoSha256'],self.oldsha);self.assertEqual((self.folder/'repair-result.json').read_bytes(),before)
        self.assertEqual(self.calls,[]);self.assertFalse(result['workerStarted']);self.assertFalse(result['publicationAuthorizedByCompletion'])
        audit=self.folder/'owner-completion-request-audit.json';self.assertEqual(audit.stat().st_mode&0o777,0o600)
        self.assertEqual(C.read(audit)['originalRun'],self.run);self.assertEqual(saved['ownerCompletionRequest']['auditSha256'],C.sha(audit))

    def test_changed_result_refused(self):
        self.save(self.folder/'repair-result.json',{**self.result,'reason':'changed'});self.assert_refused()

    def test_changed_current_video_refused(self):
        self.video.write_bytes(b'changed damaged export');self.assert_refused()

    def test_changed_old_rendering_input_refused(self):
        (self.project/'output/reel-before-arrival-repair.mp4').write_bytes(b'changed prior input');self.assert_refused()

    def test_changed_source_refused(self):
        (self.project/'public/source/source.mp4').write_bytes(b'changed source');self.assert_refused()

    def test_changed_script_or_other_evidence_refused(self):
        (self.project/'scripts/unsafe-patch.py').write_text('new after request');self.assert_refused()

    def test_orphan_completion_sidecar_refused(self):
        self.save(self.folder/'owner-completion-result.json',{'earlier':'unknown completion'})
        self.assert_refused()

    def test_incomplete_qa_remains_blocked_after_request(self):
        self.reserve();self.assertEqual(C.read(self.project/'delivery.json')['status'],'BLOCKED')
        self.assertEqual(C.read(self.project/'qa/export-verification.json')['status'],'BLOCKED')

    def test_repair_count_or_recovery_change_refused(self):
        for values in ({'repairAttempts':0},{'repairAttempts':2},{'repairResumeRequested':True},{'producerPhaseActive':True}):
            with self.subTest(values=values):
                original=copy.deepcopy(self.run);self.change_run(**values);self.assert_refused();self.run=original;self.change_run()

    def test_exact_scope_limits_and_quality_waivers_refused(self):
        for key,value in [('maximumCompletions',2),('maximumWorkerSeconds',2701),('allowNewTopic',True),('allowPublication',True),('qualityExceptionUsed',True),('exactUserInstruction','different old message')]:
            with self.subTest(key=key):
                original=self.request[key];self.request[key]=value;self.save(self.path,self.request);self.assert_refused()
                self.request[key]=original;self.save(self.path,self.request)

    def test_request_must_be_private_and_single_link(self):
        self.path.chmod(0o640);self.assert_refused();self.path.chmod(0o600)
        os.link(self.path,self.root/'state/copied.json');self.assert_refused()

    def test_unauthorized_future_expired_or_long_request_refused(self):
        for values in ({'authorized':False},{'requestedAt':(self.clock+timedelta(seconds=1)).isoformat()},
                       {'expiresAt':self.clock.isoformat()},{'expiresAt':(self.clock+timedelta(hours=13)).isoformat()}):
            with self.subTest(values=values):
                original=copy.deepcopy(self.request);self.request.update(values);self.save(self.path,self.request);self.assert_refused()
                self.request=original;self.save(self.path,self.request)

    def test_settings_or_authorization_change_refused(self):
        self.save(self.root/'config/settings.json',{**self.cfg,'maximumProductionAttemptsPerDay':99});self.assert_refused()

    def test_review_allowance_cannot_expand(self):
        self.cfg['maxReviewMinutes']=21;self.assert_refused()

    def test_publication_or_ledger_evidence_refused(self):
        self.save(self.root/'state/publications.json',[{'id':self.rid}]);self.assert_refused()

    def test_other_worker_refused(self):
        self.save(self.root/'runs/20261007T123456Z/run.json',{'id':'20261007T123456Z','status':'REVIEWING'});self.assert_refused()

    def test_busy_canonical_guards_consume_no_completion(self):
        for name in ('producer','publisher','archive','maintenance'):
            with self.subTest(name=name),C.lock(name)as acquired:
                self.assertTrue(acquired);self.assert_refused()

    def test_low_disk_or_process_hold_consumes_no_completion(self):
        with patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=0)):self.assert_refused()
        with patch.object(C,'_blocked_project_process_snapshot',side_effect=AssertionError('worker active')):self.assert_refused()

    def test_rebinding_request_cannot_repeat_reservation(self):
        self.reserve();self.request['runSha256']=C.sha(self.folder/'run.json');self.save(self.path,self.request)
        with self.assertRaises(AssertionError):self.reserve()
        self.assertEqual(self.calls,[])

    def test_crash_after_immutable_audit_does_not_replay(self):
        with patch.object(C,'put',side_effect=RuntimeError('crash after audit')):
            with self.assertRaises(RuntimeError):self.reserve()
        self.assertTrue((self.folder/'owner-completion-request-audit.json').exists())
        with self.assertRaisesRegex(AssertionError,'reconciliation|already audited'):self.reserve()

class OwnerCompletionConsumptionTests(OwnerCompletionFixture):
    def test_normal_blocked_result_durably_consumes_one_completion_not_repair(self):
        self.reserve();old_result=(self.folder/'repair-result.json').read_bytes();old_run=C.read(self.folder/'run.json')
        def blocked(*args,**kwargs):
            current=C.read(self.folder/'run.json');self.assertEqual(current['ownerCompletionAttempts'],1)
            self.assertFalse(current['ownerCompletionRequested']);self.assertEqual(current['repairAttempts'],1)
            self.assertEqual(C.sha(self.project/'output/reel-before-owner-completion.mp4'),self.badsha)
            self.assertEqual(args[5],45);self.calls.append(args);return {'status':'BLOCKED','projectPath':str(self.project)}
        with patch.object(C,'worker',side_effect=blocked):result=self.consume()
        self.assertEqual(result['status'],'BLOCKED');self.assertEqual(result['ownerCompletionAttempts'],1)
        self.assertEqual(result['ownerCompletionReservation']['outcome'],'failed');self.assertEqual(result['repairAttempts'],1)
        self.assertEqual(result['productionAttempt'],1);self.assertEqual(result['createdAt'],old_run['createdAt'])
        self.assertEqual((self.folder/'repair-result.json').read_bytes(),old_result);self.assertEqual(len(self.calls),1)
        with self.assertRaises(AssertionError):self.consume()

    def test_failed_worker_launch_is_consumed_without_replay(self):
        self.reserve()
        with patch.object(C,'worker',side_effect=OSError('launch failed')):result=self.consume()
        self.assertEqual(result['status'],'BLOCKED');self.assertEqual(result['ownerCompletionAttempts'],1)
        with self.assertRaises(AssertionError):self.consume()

    def test_untracked_manual_launch_is_refused_without_consumption(self):
        self.reserve()
        with patch.dict(os.environ,{'INVOCATION_ID':''}),C.lock('producer')as acquired:
            self.assertTrue(acquired)
            with self.assertRaisesRegex(AssertionError,'existing tracked producer service'):C._owner_completion_locked(self.rid,self.cfg)
        self.assertNotIn('ownerCompletionAttempts',C.read(self.folder/'run.json'));self.assertEqual(self.calls,[])

    def test_changed_pending_evidence_or_request_refused_without_consumption(self):
        self.reserve();self.video.write_bytes(b'changed after audit')
        with self.assertRaises(AssertionError):self.consume()
        run=C.read(self.folder/'run.json');self.assertTrue(run['ownerCompletionRequested']);self.assertNotIn('ownerCompletionAttempts',run)
        self.assertEqual(self.calls,[])

    def test_busy_consumer_keeps_request_pending(self):
        self.reserve()
        with C.lock('publisher')as acquired:
            self.assertTrue(acquired)
            with self.assertRaises(AssertionError):self.consume()
        self.assertNotIn('ownerCompletionAttempts',C.read(self.folder/'run.json'));self.assertEqual(self.calls,[])

    def test_audit_mode_or_link_change_refused_without_consumption(self):
        self.reserve();audit=self.folder/'owner-completion-request-audit.json';audit.chmod(0o640)
        with self.assertRaisesRegex(AssertionError,'private and singly linked'):self.consume()
        audit.chmod(0o600);os.link(audit,self.folder/'linked-audit.json')
        with self.assertRaisesRegex(AssertionError,'private and singly linked'):self.consume()
        self.assertNotIn('ownerCompletionAttempts',C.read(self.folder/'run.json'))

    def test_ready_handoff_still_requires_independent_review(self):
        self.reserve()
        def producer(*args,**kwargs):
            self.video.write_bytes(b'fixed export with continuous timestamps');d=copy.deepcopy(self.delivery)
            d.update(status='READY_FOR_REVIEW',sha256=C.sha(self.video),bytes=self.video.stat().st_size,producerQAComplete=True)
            self.save(self.project/'delivery.json',d);return {'status':'READY_FOR_REVIEW','projectPath':str(self.project),
                'videoPath':str(self.video),'videoSha256':d['sha256'],'title':d['title'],'durationSeconds':d['durationSeconds']}
        def evidence(project):
            return {str(self.video):C.sha(self.video),str(self.project/'delivery.json'):C.sha(self.project/'delivery.json')}
        with patch.object(C,'worker',side_effect=producer),patch.object(C,'_review_handoff_evidence',side_effect=evidence),patch.object(C,'review_project',side_effect=AssertionError('Independent review held'))as review:
            result=self.consume()
        self.assertEqual(result['status'],'BLOCKED');review.assert_called_once()
        self.assertEqual(review.call_args.kwargs['review_label'],'owner-completion');self.assertNotIn('readyAt',result)

    def test_independent_pass_and_fresh_gate_are_required_for_ready(self):
        self.reserve()
        def producer(*args,**kwargs):
            self.video.write_bytes(b'fixed continuous export');d=copy.deepcopy(self.delivery)
            d.update(status='READY_FOR_REVIEW',sha256=C.sha(self.video),bytes=self.video.stat().st_size,producerQAComplete=True)
            self.save(self.project/'delivery.json',d);return {'status':'READY_FOR_REVIEW','projectPath':str(self.project),
                'videoPath':str(self.video),'videoSha256':d['sha256'],'title':d['title'],'durationSeconds':d['durationSeconds']}
        def evidence(project):return {str(self.video):C.sha(self.video),str(self.project/'delivery.json'):C.sha(self.project/'delivery.json')}
        def reviewer(run,c,review_label):
            self.assertEqual(review_label,'owner-completion');vh=C.sha(self.video)
            self.save(self.project/'qa/production-review.json',{'status':'PASS','videoSha256':vh})
            self.save(self.project/'qa/autopilot-gate.json',{'status':'READY_TO_PUBLISH','videoSha256':vh})
        with patch.object(C,'worker',side_effect=producer),patch.object(C,'_review_handoff_evidence',side_effect=evidence),patch.object(C,'review_project',side_effect=reviewer):result=self.consume()
        self.assertEqual(result['status'],'READY');self.assertEqual(result['ownerCompletionReservation']['outcome'],'ready')
        self.assertEqual(result['repairAttempts'],1);self.assertEqual(result['ownerCompletionAttempts'],1)
        self.assertFalse(result['ownerCompletionReservation']['publicationAuthorizedByCompletion']);self.assertNotIn('publishStartedAt',result)

    def test_composition_change_is_held_before_independent_review(self):
        self.reserve()
        def producer(*args,**kwargs):
            self.save(self.project/'src/timeline.json',{'unapproved':'different edit'})
            return {'status':'READY_FOR_REVIEW','projectPath':str(self.project)}
        with patch.object(C,'worker',side_effect=producer),patch.object(C,'review_project')as review:result=self.consume()
        self.assertEqual(result['status'],'BLOCKED');self.assertIn('immutable inputs',result['failure']);review.assert_not_called()

    def test_recipe_mutation_is_held_before_independent_review(self):
        self.reserve()
        def producer(*args,**kwargs):
            (self.project/'scripts/assemble-arrival-repair.py').write_text('different unsafe recipe')
            return {'status':'READY_FOR_REVIEW','projectPath':str(self.project)}
        with patch.object(C,'worker',side_effect=producer),patch.object(C,'review_project')as review:result=self.consume()
        self.assertEqual(result['status'],'BLOCKED');self.assertIn('assembly recipe changed',result['failure']);review.assert_not_called()

    def test_historical_repair_mutation_is_held_before_independent_review(self):
        self.reserve()
        def producer(*args,**kwargs):
            (self.folder/'repair.log').write_text('rewritten historical record')
            return {'status':'READY_FOR_REVIEW','projectPath':str(self.project)}
        with patch.object(C,'worker',side_effect=producer),patch.object(C,'review_project')as review:result=self.consume()
        self.assertEqual(result['status'],'BLOCKED');self.assertIn('historical producer records',result['failure']);review.assert_not_called()

    def test_selection_at_daily_cap_uses_existing_completion_before_new_attempts(self):
        self.reserve()
        for i in range(11):
            rid=f'20261007T12{i:02d}00Z';self.save(self.root/'runs'/rid/'run.json',{'id':rid,'status':'BLOCKED','createdAt':'2026-10-07T12:00:00+00:00'})
        with patch.object(C,'_owner_completion_locked',return_value={'status':'completion-selected'})as completion:
            result=C.produce()
        self.assertEqual(result['status'],'completion-selected');completion.assert_called_once_with(self.rid,self.cfg)
        self.assertEqual(len(C.runs()),12);self.assertEqual(self.calls,[])

    def test_old_completion_bound_phase_retains_only_its_exact_deadline(self):
        reservation={'reservedAt':self.clock.isoformat(),'maximumWorkerSeconds':2700,'qualityExceptionUsed':False,'publicationAuthorizedByCompletion':False}
        phase={'runId':self.rid,'runStatus':'REVIEWING','serviceMainPID':123,'invocationId':'a'*32,'phase':'owner_completion_worker','workerGrantSeconds':2700,'phaseStartedAt':self.clock.isoformat()}
        run={**self.run,'status':'REVIEWING','ownerCompletionAttempts':1,'producerPhaseActive':True,'producerPhase':phase,'ownerCompletionReservation':reservation}
        self.assertTrue(C._active_owner_completion_within_deadline(run,phase,self.clock+timedelta(minutes=44),self.cfg))
        self.assertFalse(C._active_owner_completion_within_deadline(run,phase,self.clock+timedelta(minutes=45),self.cfg))
        self.assertFalse(C._active_owner_completion_within_deadline(run,{**phase,'invocationId':'b'*32},self.clock,self.cfg))
        phase['phase']='owner_completion_review';phase['workerGrantSeconds']=1200;reservation['workerReturnedAt']=self.clock.isoformat()
        self.assertTrue(C._active_owner_completion_within_deadline(run,phase,self.clock+timedelta(minutes=19),self.cfg))
        self.assertFalse(C._active_owner_completion_within_deadline(run,phase,self.clock+timedelta(minutes=20),self.cfg))

    def test_completion_review_rejects_wrong_identity_hash_or_stale_time(self):
        (self.root/'production/reviewer-prompt.md').write_text('Independent reviewer rules')
        run={**self.run,'status':'REVIEWING','ownerCompletionReservation':{'videoSha256':self.badsha,'reservedAt':self.clock.isoformat()}}
        run.pop('artistFocus');self.save(self.folder/'run.json',run)
        expected={'status':'PASS','videoSha256':self.badsha,'reviewer':{'role':'independent_codex_reviewer','runId':self.rid+'-independent-review-owner-completion'},'reviewedAt':self.clock.isoformat()}
        for values in ({'videoSha256':'f'*64},{'reviewer':{'role':'producer','runId':'wrong'}},
                       {'reviewedAt':(self.clock-timedelta(seconds=1)).isoformat()}):
            with self.subTest(values=values),patch.object(C,'worker',return_value={**expected,**values}),self.assertRaises(AssertionError):
                C.review_project(run,self.cfg,review_label='owner-completion')
        self.assertFalse((self.project/'qa/production-review.json').exists())

if __name__=='__main__':unittest.main()
