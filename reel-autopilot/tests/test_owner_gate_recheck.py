"""Offline validator-only recovery preserves completed production and review."""
import copy
import importlib.util
import json
import types
import unittest
from pathlib import Path
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('gate_recheck_completion_fixture',BASE/'tests/test_owner_completion.py')
F=importlib.util.module_from_spec(spec);spec.loader.exec_module(F)
C=F.C

class GateRecheckFixture(F.OwnerCompletionFixture):
    def setUp(self):
        super().setUp();self.reserve()
        run=C.read(self.folder/'run.json');owner=copy.deepcopy(self.request)
        (self.project/'output/reel-before-owner-completion.mp4').write_bytes(self.video.read_bytes())
        self.video.write_bytes(b'Completed fixed continuous export');self.fixedsha=C.sha(self.video)
        p=patch.object(C,'OWNER_GATE_RECHECK_VIDEO_SHA',self.fixedsha);p.start();self.addCleanup(p.stop)
        self.delivery.update(status='READY_FOR_REVIEW',producerQAComplete=True,sha256=self.fixedsha,bytes=self.video.stat().st_size)
        self.save(self.project/'delivery.json',self.delivery)
        self.groups=[{'shotIds':['native-interview'],'startFrame':0,'endFrame':84,'durationSeconds':2.8}]
        self.save(self.project/'qa/source-audit.json',{'status':'PASS','actualShotAccounting':{
            'complete':True,'ordinaryNativeSpeechNotListeningWaiver':True,'actualViewGroups':self.groups}})
        self.result.update(status='READY_FOR_REVIEW',videoSha256=self.fixedsha)
        self.save(self.folder/'owner-completion-result.json',self.result)
        for name in ('owner-completion.log','reviewer-owner-completion.log','reviewer-owner-completion-prompt.md'):
            (self.folder/name).write_text('Completed exact '+name);(self.folder/name).chmod(0o600)
        self.validator_path=self.root/'production/validate.py';self.validator_path.write_text('Repaired whole validator');self.validator_path.chmod(0o600)
        def evidence(project):return {str(p):C.sha(p)for p in project.rglob('*')if p.is_file()}
        self.evidence=evidence
        handoff=evidence(self.project)
        marker=run['ownerCompletionRequest']
        self.reservation={'reservedAt':self.clock.isoformat(),'requestSha256':marker['requestSha256'],'auditSha256':marker['auditSha256'],
            'maximumWorkerSeconds':2700,'videoSha256':self.fixedsha,'immutableInputsSha256':owner['immutableInputsSha256'],
            'historicalRecordsSha256':owner['historicalRecordsSha256'],'producerHandoffEvidenceSha256':handoff,
            'repairAttemptsPreserved':1,'productionAttemptPreserved':1,'qualityExceptionUsed':False,'publicationAuthorizedByCompletion':False,
            'workerReturnedAt':self.clock.isoformat(),'finishedAt':self.clock.isoformat(),'outcome':'failed'}
        self.reasons=[{'code':'SHOT_PACING_METRICS','detail':'maximumOrdinaryShotSeconds counts nominal segments instead of actual views'}]
        run.update(ownerCompletionRequested=False,ownerCompletionAttempts=1,ownerCompletionReservation=self.reservation,
            videoSha256=self.fixedsha,failure='Release gate: '+json.dumps(self.reasons),producerPhase={'phase':'owner_completion_review','runId':self.rid})
        self.run=run;self.save(self.folder/'run.json',run)
        self.review={'schemaVersion':1,'status':'PASS','reviewedAt':self.clock.isoformat(),'videoSha256':self.fixedsha,
            'reviewer':{'role':'independent_codex_reviewer','runId':self.rid+'-independent-review-owner-completion'},'unresolvedIssues':[]}
        self.review_path=self.project/'qa/production-review.json';self.reviewer_path=self.folder/'reviewer-owner-completion-result.json'
        self.save(self.review_path,self.review);self.save(self.reviewer_path,self.review)
        self.gate_path=self.project/'qa/autopilot-gate.json'
        self.gate={'schemaVersion':1,'status':'BLOCKED','videoSha256':self.fixedsha,'authorizationSha256':owner['authorizationSha256'],
            'blockedReasons':self.reasons,'shotPacing':{'actualViewGroups':self.groups}}
        self.save(self.gate_path,self.gate)
        self.path=self.root/'state/owner-gate-recheck-requests'/f'{self.rid}.json'
        self.request={'schemaVersion':1,'kind':'owner_reviewed_gate_recheck','authorized':True,'runId':self.rid,
            'projectPath':str(self.project),'exactUserInstruction':C.OWNER_COMPLETION_INSTRUCTION,
            'requestedAt':owner['requestedAt'],'expiresAt':owner['expiresAt'],'runSha256':C.sha(self.folder/'run.json'),
            'gateSha256':C.sha(self.gate_path),'reviewerSha256':C.sha(self.reviewer_path),'reviewSha256':C.sha(self.review_path),
            'validatorSha256':C.sha(self.validator_path),'settingsSha256':owner['settingsSha256'],'authorizationSha256':owner['authorizationSha256'],
            'handoffEvidenceSha256':evidence(self.project),'repairKind':C.OWNER_GATE_RECHECK_REPAIR,'maximumRechecks':1,
            'allowNewTopic':False,'allowProduction':False,'allowReview':False,'allowPublication':False,'qualityExceptionUsed':False}
        self.save(self.path,self.request)
        self.fresh={'schemaVersion':1,'status':'READY_TO_PUBLISH','videoSha256':self.fixedsha,
            'authorizationSha256':owner['authorizationSha256'],'blockedReasons':[]}
        self.validator=types.SimpleNamespace(validate=lambda *args:copy.deepcopy(self.fresh))
        for p in (patch.object(C,'_review_handoff_evidence',side_effect=evidence),
                  patch.object(C,'_gate_recheck_idle',return_value={'units':'inactive','projectProcesses':'stopped'}),
                  patch.object(C,'module',return_value=self.validator)):
            p.start();self.addCleanup(p.stop)

    def act(self):return C.owner_recheck_gate(self.rid,self.path)

    def rebind(self):
        self.request.update(runSha256=C.sha(self.folder/'run.json'),gateSha256=C.sha(self.gate_path),
            reviewSha256=C.sha(self.review_path),reviewerSha256=C.sha(self.reviewer_path),handoffEvidenceSha256=self.evidence(self.project))
        self.save(self.path,self.request)

    def refused(self):
        before=(self.folder/'run.json').read_bytes()
        with self.assertRaises((AssertionError,KeyError,ValueError)):self.act()
        self.assertEqual((self.folder/'run.json').read_bytes(),before)
        self.assertFalse((self.folder/'owner-gate-recheck-history').exists());self.assertEqual(self.calls,[])

class OwnerGateRecheckTests(GateRecheckFixture):
    def test_complete_gate_recheck_preserves_attempts_completed_review_and_failed_completion(self):
        old_run=(self.folder/'run.json').read_bytes();old_gate=self.gate_path.read_bytes();old_review=self.review_path.read_bytes()
        with patch.object(C,'review_project')as reviewer:result=self.act()
        saved=C.read(self.folder/'run.json');self.assertEqual(result['status'],'READY');self.assertNotIn('failure',saved)
        self.assertEqual(saved['ownerCompletionReservation'],self.reservation)
        for key in ('productionAttempt','repairAttempts','ownerCompletionAttempts'):self.assertEqual(saved[key],1)
        self.assertEqual(self.review_path.read_bytes(),old_review);reviewer.assert_not_called();self.assertEqual(self.calls,[])
        self.assertFalse(result['uploaded']);self.assertFalse(result['reviewerStarted']);self.assertNotIn('publishStartedAt',saved)
        history=self.folder/'owner-gate-recheck-history'
        self.assertEqual((history/'run-before.json').read_bytes(),old_run);self.assertEqual((history/'blocked-gate.json').read_bytes(),old_gate)
        for p in history.iterdir():self.assertEqual(p.stat().st_mode&0o777,0o600)
        self.assertEqual(saved['gateRecheckReservation']['status'],'READY')

    def test_no_replay_even_if_owner_request_rebound(self):
        self.act();self.rebind()
        with self.assertRaises(AssertionError):self.act()
        self.assertEqual(self.calls,[])

    def test_failed_full_gate_is_consumed_and_preserves_original_blocked_gate(self):
        old_gate=self.gate_path.read_bytes();self.fresh.update(status='BLOCKED',blockedReasons=[{'code':'NEW_TRUE_FAILURE'}])
        result=self.act();self.assertEqual(result['status'],'BLOCKED');self.assertEqual(result['gateRecheck']['status'],'HELD')
        self.assertEqual(self.gate_path.read_bytes(),old_gate);self.assertEqual(C.read(self.folder/'run.json')['ownerCompletionReservation'],self.reservation)
        with self.assertRaises(AssertionError):self.act()

    def test_validator_is_called_once_without_media_inspector_override_after_reservation(self):
        def validate(*args,**kwargs):
            self.assertEqual(C.read(self.folder/'run.json')['gateRecheckReservation']['status'],'STARTED')
            self.assertEqual(args,(self.project,self.root/'config/authorization.json',self.work));self.assertEqual(kwargs,{})
            return self.fresh
        with patch.object(self.validator,'validate',side_effect=validate)as validate:self.act()
        validate.assert_called_once()

    def test_real_extra_gate_failure_refused_even_with_rebound_owner_request(self):
        self.gate['blockedReasons'].append({'code':'INDEPENDENT_DECODE','detail':'Corrupt file'})
        self.save(self.gate_path,self.gate);self.rebind();self.refused()

    def test_ordinary_native_view_over_limit_needs_editorial_repair(self):
        self.groups[0]['durationSeconds']=2.81
        self.save(self.project/'qa/source-audit.json',{'actualShotAccounting':{'complete':True,
            'ordinaryNativeSpeechNotListeningWaiver':True,'actualViewGroups':self.groups}})
        self.save(self.gate_path,{**self.gate,'shotPacing':{'actualViewGroups':self.groups}});self.rebind();self.refused()

    def test_pass_identity_or_result_mismatch_refused(self):
        self.save(self.review_path,{**self.review,'reviewer':{'role':'producer','runId':self.rid}});self.rebind();self.refused()

    def test_changed_handoff_or_original_history_refused_before_validation(self):
        self.video.write_bytes(b'changed completed export');self.rebind();self.refused()

    def test_historical_record_change_refused(self):
        (self.folder/'repair.log').write_text('rewritten historical failure');self.refused()

    def test_owner_instruction_cannot_be_extended_or_grant_production(self):
        self.request['allowProduction']=True;self.save(self.path,self.request);self.refused()

    def test_busy_guards_or_active_services_do_not_consume_request(self):
        with C.lock('publisher')as acquired:self.assertTrue(acquired);self.refused()
        with patch.object(C,'_gate_recheck_idle',side_effect=AssertionError('service active')):self.refused()

    def test_validator_or_review_mutation_during_validation_is_held_without_committing(self):
        old_gate=self.gate_path.read_bytes()
        def validate(*args):self.validator_path.write_text('Changed validator after running');return self.fresh
        with patch.object(self.validator,'validate',side_effect=validate):result=self.act()
        self.assertEqual(result['status'],'BLOCKED');self.assertEqual(result['gateRecheck']['status'],'HELD')
        self.assertEqual(self.gate_path.read_bytes(),old_gate)

    def test_completed_producer_record_mutation_during_validation_is_held(self):
        def validate(*args):(self.folder/'owner-completion-result.json').write_text('{}');return self.fresh
        with patch.object(self.validator,'validate',side_effect=validate):result=self.act()
        self.assertEqual(result['status'],'BLOCKED');self.assertIn('Completed producer',result['gateRecheck']['reason'])

    def test_settings_drift_during_validation_is_held(self):
        def validate(*args):self.save(self.root/'config/settings.json',{**self.cfg,'enabled':False});return self.fresh
        with patch.object(self.validator,'validate',side_effect=validate):result=self.act()
        self.assertEqual(result['status'],'BLOCKED');self.assertEqual(result['gateRecheck']['status'],'HELD')
        self.assertEqual(C.read(self.gate_path)['status'],'BLOCKED')

    def test_private_request_and_original_expiry_are_required(self):
        self.path.chmod(0o640);self.refused();self.path.chmod(0o600)
        self.request['expiresAt']='2099-01-01T00:00:00+00:00';self.save(self.path,self.request);self.refused()

    def test_ready_write_failure_restores_blocked_gate_and_consumes_recheck(self):
        old_gate=self.gate_path.read_bytes();original_put=C.put
        def put(run):
            if run['status']=='READY':raise OSError('READY commit failed')
            return original_put(run)
        with patch.object(C,'put',side_effect=put):result=self.act()
        self.assertEqual(result['status'],'BLOCKED');self.assertEqual(result['gateRecheck']['status'],'HELD')
        self.assertEqual(self.gate_path.read_bytes(),old_gate)
        self.assertEqual(C.read(self.folder/'run.json')['status'],'BLOCKED')

    def test_service_idle_helper_rejects_uninspectable_or_running_units(self):
        # Call the original implementation captured outside the fixture patch.
        with patch.object(C.subprocess,'run',return_value=types.SimpleNamespace(returncode=0,stdout='ActiveState=active\nSubState=running\nMainPID=123\n')):
            with self.assertRaisesRegex(AssertionError,'remains active'):REAL_IDLE(self.project,self.run)

REAL_IDLE=C._gate_recheck_idle

if __name__=='__main__':unittest.main()
