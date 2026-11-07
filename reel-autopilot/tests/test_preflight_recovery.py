"""Local recovery of an exactly proved read-only failure, never an API retry."""
import json
import sys
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0,str(Path(__file__).parent))
from test_preupload_recovery import C, PreuploadRecoveryTests as Fixture


class ReadOnlyPreflightRecoveryTests(unittest.TestCase):
    module=Fixture.module
    saved=Fixture.saved

    def setUp(self):
        Fixture.setUp(self)
        self.publish=self.project/'publish'
        self.names={'cover-selection.json','gate-inputs.json','preflight-run.log','facebook-description.txt',
                    'facebook-upload.json','authorization.json','youtube-inventory.json','facebook-batch.json',
                    'youtube-upload.json','preflight-error.json'}
        for name in self.names:C.write(self.publish/name,{})
        C.write(self.publish/'gate-inputs.json',self.gate['evidenceSha256'])
        C.write(self.publish/'authorization.json',{'instruction':'autonomous_post','runId':self.run_id,
                'approvedSha256':self.run['videoSha256'],'standingAuthorizationSha256':C.sha(self.root/'config/authorization.json'),
                'maximumNewUploadsPerPlatform':1,'requiredUploadCountry':'US','directFallbackAllowed':False,
                'modifyExistingUploads':False,'facebookPageId':self.auth['facebookPageId'],'youtubeChannelId':self.auth['youtubeChannelId'],
                'approvedMetadata':{name:C.sha(self.publish/name)for name in ['youtube-upload.json','facebook-upload.json','facebook-batch.json','facebook-description.txt']}})
        self.message='Facebook inventory page still fails after smaller read-only batches'
        self.error={'type':'RuntimeError','message':self.message,'new_upload_retry_allowed':False}
        C.write(self.publish/'preflight-error.json',self.error)
        self.log=[{'exit_check':{'country':'US','expected_ip_matched':True,'transports':'requests + httplib2'},'command_requested':True},
                  {'error':'RuntimeError','message':self.message}]
        self.write_log()
        self.run['failure']='preflight failed; reconcile existing receipt, see preflight-run.log'
        C.write(self.root/'runs'/self.run_id/'run.json',self.run)

    def write_log(self):
        (self.publish/'preflight-run.log').write_text('\n'.join(json.dumps(x)for x in self.log)+'\n')

    def recover(self):
        result=C.recover_preflight(self.run_id)
        self.action.assert_not_called();self.publish_project.assert_not_called();self.subprocess.assert_not_called()
        return result

    def assert_held(self):
        with self.assertRaises((AssertionError,ValueError)):self.recover()
        self.assertEqual(self.saved()['status'],'PUBLICATION_HELD')
        self.assertEqual(C.publications(),self.ledger)
        self.action.assert_not_called();self.publish_project.assert_not_called();self.subprocess.assert_not_called()

    def test_preserves_all_nonempty_preparation_and_reservation_without_network(self):
        before={p.name:C.sha(p)for p in self.publish.iterdir()}
        result=self.recover();self.assertEqual(result['status'],'READY');self.assertFalse(result['uploaded'])
        self.assertEqual(before,{p.name:C.sha(p)for p in self.publish.iterdir()})
        saved=self.saved();self.assertNotIn('publishStartedAt',saved)
        history=saved['preflightRecoveryHistory'];self.assertEqual(len(history),1)
        proof=C.read(history[0]['auditPath']);self.assertEqual(proof['apiMutationAttempts'],0)
        self.assertEqual(proof['networkActions'],0);self.assertFalse(proof['publicationDirectoryEmpty'])
        self.assertTrue(proof['previousNetworkReadActions']);self.assertFalse(proof['newUploadAuthorizedByRecovery'])
        self.assertEqual(proof['originalPreparationSha256'],before)
        self.assertEqual(len(proof['preservedPreparationSha256']),10)
        for p,digest in proof['preservedPreparationSha256'].items():self.assertEqual(C.sha(p),digest)
        self.assertEqual(C.publications()[0]['status'],'READ_ONLY_PREFLIGHT_ABORTED_VERIFIED')
        self.assertEqual(proof['originalLedger'],self.ledger[0])
        C._verify_preflight_recovery(saved,C.publications()[0])

    def test_any_attempt_receipt_unknown_artifact_or_directory_refuses_recovery(self):
        for name in ['facebook-upload-attempt.json','youtube-upload-receipt.json','verification.json','unknown.json']:
            with self.subTest(name=name):
                C.write(self.publish/name,{});self.assert_held();(self.publish/name).unlink()
        (self.publish/'unknown').mkdir();self.assert_held()

    def test_unknown_failure_and_incomplete_route_trace_refuse_recovery(self):
        C.write(self.publish/'preflight-error.json',dict(self.error,message='ambiguous upload'))
        self.assert_held();C.write(self.publish/'preflight-error.json',self.error)
        self.log[0]['exit_check']['country']='GB';self.write_log();self.assert_held()
        self.log[0]['exit_check']['country']='US';self.log.append({'stage':'upload'});self.write_log();self.assert_held()

    def test_changed_original_seal_or_approval_refuses_recovery(self):
        C.write(self.publish/'gate-inputs.json',{str(self.video):'0'*64});self.assert_held()
        C.write(self.publish/'gate-inputs.json',self.gate['evidenceSha256'])
        a=C.read(self.publish/'authorization.json');a['runId']='another';C.write(self.publish/'authorization.json',a)
        self.assert_held()

    def test_story_attempt_refuses_recovery(self):
        C.write(self.root/'runs'/self.run_id/'facebook-stories/attempt.json',{});self.assert_held()

    def test_failed_independent_review_refuses_recovery(self):
        C.write(self.project/'qa/production-review.json',{'status':'BLOCKED'});self.assert_held()

    def test_original_empty_recovery_cannot_accept_network_preparation(self):
        with self.assertRaises(AssertionError):C.recover_preupload(self.run_id)
        self.assertEqual(self.saved()['status'],'PUBLICATION_HELD')

    def test_tampered_preservation_and_repeated_operator_recovery_refuse(self):
        self.recover();saved=self.saved();entry=C.publications()[0]
        proof=C.read(saved['preflightRecoveryHistory'][0]['auditPath'])
        p=Path(next(iter(proof['preservedPreparationSha256'])));p.write_text('changed')
        with self.assertRaises(AssertionError):C._verify_preflight_recovery(saved,entry)
        with self.assertRaises(AssertionError):self.recover()

    def test_immediate_release_uses_the_preserved_reservation_once(self):
        self.recover();self.clock+=timedelta(hours=2)
        C.write(self.project/'output/post-draft.json',{'title':'Offline exact reviewed release'})
        request=self.root/'state/immediate-publication-requests'/f'{self.run_id}.json'
        C.write(request,{'schemaVersion':1,'authorized':True,'publishNow':True,'runId':self.run_id,'projectPath':str(self.project),
                        'userInstruction':'post now','requestedAt':self.clock.isoformat(),'expiresAt':(self.clock+timedelta(hours=1)).isoformat(),
                        'authorizationSha256':C.sha(self.root/'config/authorization.json'),'videoSha256':C.sha(self.video),
                        'coverSha256':C.sha(self.cover),'deliverySha256':C.sha(self.project/'delivery.json'),
                        'postDraftSha256':C.sha(self.project/'output/post-draft.json'),
                        'independentReviewSha256':C.sha(self.project/'qa/production-review.json')})
        self.publish_project.side_effect=None
        self.publish_project.return_value={'status':'PUBLISHED_VERIFIED','sha256':C.sha(self.video),
                                           'facebook':'https://example.invalid/fb','youtube':'https://example.invalid/yt'}
        result=C.publish_now(self.run_id,str(request));self.assertEqual(result['status'],'PUBLISHED_VERIFIED')
        self.assertEqual(len(C.publications()),1);self.assertEqual(C.publications()[0]['status'],'PUBLISHED_VERIFIED')
        self.assertEqual(self.saved()['preflightRecoveryHistory'][0]['status'],'READ_ONLY_PREFLIGHT_ABORTED_VERIFIED')
        self.assertEqual(C.publish_now(self.run_id,str(request))['status'],'NOTHING_READY')
        self.publish_project.assert_called_once();self.subprocess.assert_not_called()


if __name__=='__main__':unittest.main()
