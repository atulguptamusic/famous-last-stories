"""A later explicit owner instruction does not reset an earlier attempt."""
import json
import os
import sys
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0,str(Path(__file__).parent))
import test_preflight_continuation as v1

C=v1.C


class OwnerPreflightRenewalTests(unittest.TestCase):
    saved=v1.PreflightContinuationTests.saved
    write_log=v1.PreflightContinuationTests.write_log
    write_approval=v1.PreflightContinuationTests.write_approval
    module=v1.PreflightContinuationTests.module
    complete=v1.PreflightContinuationTests.complete

    def fail_v1(self,project,run):
        self.clock+=timedelta(seconds=20)
        message='Facebook inventory page 46 failed after bounded read-only retries: HTTP 500 code=1'
        C.write(self.publish/'preflight-error.json',{'type':'RuntimeError','message':message,
                'at':self.clock.isoformat(),'new_upload_retry_allowed':False})
        with (self.publish/'preflight-run.log').open('a')as log:
            log.write(json.dumps({'exit_check':self.route,'command_requested':True})+'\n')
            log.write(json.dumps({'error':'RuntimeError','message':message})+'\n')
        os.utime(self.publish/'preflight-run.log',(self.clock.timestamp(),self.clock.timestamp()))
        C.write(self.publish/'youtube-inventory.json',[{'video_id':'old-existing-id','title':'Earlier unrelated upload'}])
        self.clock+=timedelta(seconds=2)
        raise RuntimeError('preflight failed; reconcile existing receipt, see preflight-run.log')

    def setUp(self):
        v1.PreflightContinuationTests.setUp(self)
        self.prepared.side_effect=self.fail_v1
        result=C.continue_preflight(self.run_id,str(self.request));self.assertEqual(result['status'],'PUBLICATION_HELD')
        self.old_marker=self.saved()['preflightContinuation'];self.old_audit=Path(self.old_marker['auditPath'])
        self.clock+=timedelta(minutes=10);self.held=self.saved();self.held_ledger=C.publications()
        names={'publish.py','publish-job.py','us-route.py','reconcile_before_publish.py','verify-metadata.py','verify-covers.py'}
        self.version='complete_ids_then_metadata_100_v2'
        self.renewal_path=self.root/'state/owner-preflight-renewals'/f'{self.run_id}.json'
        self.renewal={'schemaVersion':1,'authorized':True,'publishNow':True,'runId':self.run_id,
                      'projectPath':str(self.project),'userInstruction':'post now','exactUserInstruction':'Bro post',
                      'requestedAt':self.clock.isoformat(),'expiresAt':(self.clock+timedelta(minutes=90)).isoformat(),
                      'runSha256':C.sha(self.root/'runs'/self.run_id/'run.json'),
                      'ledgerEntrySha256':C.canonical_json_sha(self.held_ledger[0]),
                      'currentPublicationPreparationSha256':{p.name:C.sha(p)for p in self.publish.iterdir()},
                      'currentGeneratedScriptsSha256':{name:C.sha(self.project/'scripts'/name)for name in names},
                      'priorContinuation':self.old_marker,'priorContinuationAuditSha256':C.sha(self.old_audit),
                      'preparedAuthorizationSha256':C.sha(self.publish/'authorization.json'),
                      'originalImmediateRequestSha256':C.sha(self.request),
                      'authorizationSha256':C.sha(self.root/'config/authorization.json'),
                      'videoSha256':C.sha(self.video),'coverSha256':C.sha(self.cover),
                      'deliverySha256':C.sha(self.project/'delivery.json'),
                      'postDraftSha256':C.sha(self.project/'output/post-draft.json'),
                      'independentReviewSha256':C.sha(self.project/'qa/production-review.json'),'repairVersion':self.version}
        self.save_renewal()
        self.publisher.FACEBOOK_INVENTORY_REPAIR_VERSION=self.version
        self.generated['reconcile_before_publish.py']="FACEBOOK_INVENTORY_REPAIR_VERSION='"+self.version+"'\n"
        self.prepared.reset_mock();self.prepared.side_effect=self.complete_renewal
        self.generator.reset_mock();self.validator.reset_mock();self.processes.reset_mock();self.notices.reset_mock()

    def save_renewal(self):
        C.write(self.renewal_path,self.renewal);os.chmod(self.renewal_path,0o600)

    def complete_renewal(self,project,run):
        saved=self.saved();ledger=C.publications()
        self.assertEqual(saved['status'],'PUBLISHING');self.assertEqual(saved['ownerPreflightRenewal']['status'],'STARTED')
        self.assertEqual(saved['preflightContinuation'],self.old_marker)
        self.assertEqual(ledger[0]['preflightContinuation'],self.old_marker)
        self.assertEqual(saved['publishStartedAt'],self.held['publishStartedAt']);self.assertEqual(saved['slot'],self.held['slot'])
        self.assertEqual(len(ledger),1);self.assertEqual(ledger[0]['at'],self.held_ledger[0]['at'])
        audit=C.read(saved['ownerPreflightRenewal']['auditPath'])
        self.assertEqual(audit['originalHeldRun'],self.held);self.assertEqual(audit['priorContinuation'],self.old_marker)
        self.assertEqual(audit['requestSha256'],C.sha(self.renewal_path));self.assertEqual(audit['maximumOwnerRenewals'],1)
        self.assertEqual(audit['repairVersion'],self.version);self.assertTrue(audit['existingReservationOnly'])
        for file,digest in audit['preservedPreparationSha256'].items():self.assertEqual(C.sha(file),digest)
        for name,digest in audit['generatedScriptsAfterSha256'].items():self.assertEqual(C.sha(project/'scripts'/name),digest)
        self.clock+=timedelta(seconds=20)
        return {'status':'PUBLISHED_VERIFIED','runId':self.run_id,'sha256':saved['videoSha256'],
                'facebook':'https://example.invalid/fb','youtube':'https://example.invalid/yt',
                'releaseApproval':{'mode':'explicit_owner_timing','userInstruction':'post now','qualityExceptionUsed':False}}

    def renew(self):
        result=C.owner_renew_preflight(self.run_id,str(self.renewal_path))
        self.prepare.assert_not_called();self.publish_project.assert_not_called();self.action.assert_not_called();self.subprocess.assert_not_called()
        return result

    def refused(self):
        before=C.sha(self.root/'runs'/self.run_id/'run.json');ledger=C.sha(self.root/'state/publications.json')
        with self.assertRaises((AssertionError,ValueError)):self.renew()
        self.assertEqual(C.sha(self.root/'runs'/self.run_id/'run.json'),before)
        self.assertEqual(C.sha(self.root/'state/publications.json'),ledger)
        self.prepared.assert_not_called();self.prepare.assert_not_called();self.subprocess.assert_not_called()

    def test_success_uses_one_existing_reservation_and_keeps_consumed_v1_unchanged(self):
        old_audit_sha=C.sha(self.old_audit);request_sha=C.sha(self.request)
        result=self.renew();self.assertEqual(result['status'],'PUBLISHED_VERIFIED');self.prepared.assert_called_once()
        self.assertEqual(result['preflightContinuation'],self.old_marker)
        self.assertEqual(result['publishStartedAt'],self.held['publishStartedAt']);self.assertEqual(result['slot'],self.held['slot'])
        self.assertEqual(C.sha(self.old_audit),old_audit_sha);self.assertEqual(C.sha(self.request),request_sha)
        self.assertEqual(len(C.publications()),1);self.assertEqual(C.publications()[0]['preflightContinuation'],self.old_marker)
        self.assertEqual(C.publications()[0]['at'],self.clock.isoformat())
        provenance=result['receipt']['ownerRenewalAuthorization']
        self.assertEqual(provenance['exactUserInstruction'],'Bro post');self.assertEqual(provenance['requestSha256'],C.sha(self.renewal_path))
        self.assertEqual(provenance['independentReviewStatus'],'PASS');self.assertFalse(provenance['qualityExceptionUsed'])
        self.assertEqual(C.read(self.publish/'final-receipt.json')['ownerRenewalAuthorization'],provenance)
        with self.assertRaises(AssertionError):self.renew()
        self.prepared.assert_called_once()

    def test_new_request_must_follow_failure_and_remain_unexpired(self):
        self.renewal['requestedAt']=self.old_marker['finishedAt'];self.save_renewal();self.refused()
        self.renewal['requestedAt']=self.clock.isoformat();self.renewal['expiresAt']=self.clock.isoformat();self.save_renewal();self.refused()

    def test_old_original_scope_must_still_be_unexpired(self):
        self.clock+=timedelta(minutes=55);self.refused()

    def test_changed_scope_instruction_hash_or_repair_version_refuses(self):
        for key,value in [('exactUserInstruction','Old post instruction'),('repairVersion','unknown'),
                          ('preparedAuthorizationSha256','0'*64),('originalImmediateRequestSha256','0'*64),
                          ('ledgerEntrySha256','0'*64),('videoSha256','0'*64)]:
            with self.subTest(key=key):
                original=self.renewal[key];self.renewal[key]=value;self.save_renewal();self.refused()
                self.renewal[key]=original;self.save_renewal()

    def test_upload_attempt_story_active_helper_and_unsafe_request_refuse(self):
        for name in ('facebook-upload-attempt.json','youtube-upload-receipt.json','preflight.json'):
            C.write(self.publish/name,{});self.refused();(self.publish/name).unlink()
        story=self.root/'runs'/self.run_id/'facebook-stories/attempt.json';C.write(story,{});self.refused();story.unlink()
        self.processes.return_value=dict(self.process_proof,activeProjectProcesses=[{'pid':99}]);self.refused()
        self.processes.return_value=self.process_proof;os.chmod(self.renewal_path,0o644);self.refused()

    def test_changed_old_audit_marker_and_preparation_or_code_refuse(self):
        old=self.old_audit.read_bytes();self.old_audit.write_text('{}');self.refused();self.old_audit.write_bytes(old)
        r=self.saved();r['preflightContinuation']['outcome']='PUBLISHED_VERIFIED';C.write(self.root/'runs'/self.run_id/'run.json',r);self.refused()
        C.write(self.root/'runs'/self.run_id/'run.json',self.held)
        for path in (self.publish/'youtube-inventory.json',self.project/'scripts/reconcile_before_publish.py',self.project/'qa/production-review.json'):
            original=path.read_bytes();path.write_text('{}');self.refused();path.write_bytes(original)

    def test_wrong_v1_failure_refuses_even_when_current_request_is_rebound(self):
        error=C.read(self.publish/'preflight-error.json');error['message']='Facebook inventory page 3 failed after bounded read-only retries: HTTP 500 code=1'
        C.write(self.publish/'preflight-error.json',error)
        self.renewal['currentPublicationPreparationSha256']={p.name:C.sha(p)for p in self.publish.iterdir()};self.save_renewal()
        self.refused()

    def test_current_full_gate_and_other_generated_script_must_pass(self):
        self.validator.return_value=dict(self.gate,status='BLOCKED');self.refused()
        self.validator.return_value=self.gate;original=self.generated['publish.py'];self.generated['publish.py']='pass\n';self.refused()
        self.generated['publish.py']=original;self.publisher.FACEBOOK_INVENTORY_REPAIR_VERSION='unknown';self.refused()

    def test_later_failure_consumes_renewal_without_resetting_the_old_marker(self):
        self.prepared.side_effect=RuntimeError('Full US inventory remains incomplete')
        result=self.renew();self.assertEqual(result['status'],'PUBLICATION_HELD')
        self.assertEqual(result['ownerPreflightRenewal']['status'],'FINISHED');self.assertEqual(result['preflightContinuation'],self.old_marker)
        with self.assertRaises(AssertionError):self.renew()
        self.prepared.assert_called_once()

    def test_mid_validation_expiry_and_process_start_refuse_before_consumption(self):
        def expire(*args):self.clock+=timedelta(hours=2);return self.gate
        self.validator.side_effect=expire;self.refused()

    def test_large_hash_bound_audit_has_its_own_bounded_private_reader(self):
        p=self.root/'runs'/self.run_id/'large-audit.json'
        payload=json.dumps({'largeFullGate':'x'*40000}).encode();p.write_bytes(payload);os.chmod(p,0o600)
        self.assertEqual(C._protected_publication_audit_bytes(p,p.parent,'Audit'),payload)
        os.chmod(p,0o644)
        with self.assertRaises(AssertionError):C._protected_publication_audit_bytes(p,p.parent,'Audit')
        os.chmod(p,0o600);p.write_bytes(b'x'*(256*1024+1))
        with self.assertRaises(AssertionError):C._protected_publication_audit_bytes(p,p.parent,'Audit')


if __name__=='__main__':unittest.main()
