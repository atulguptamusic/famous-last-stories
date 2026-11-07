"""One protected continuation, with no prepare call or second reservation."""
import os
import sys
import types
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock,patch

sys.path.insert(0,str(Path(__file__).parent))
import test_preflight_interruption as hold

C=hold.C


class PreflightContinuationTests(unittest.TestCase):
    saved=hold.PreflightInterruptionTests.saved
    write_log=hold.PreflightInterruptionTests.write_log
    write_approval=hold.PreflightInterruptionTests.write_approval

    def module(self,name,path):
        if Path(path)==self.root/'scripts/publisher.py':return self.publisher
        if Path(path)==self.root/'production/validate.py':return types.SimpleNamespace(validate=self.validator)
        raise AssertionError('Unexpected module: '+str(path))

    def setUp(self):
        hold.PreflightInterruptionTests.setUp(self)
        C.write(self.project/'output/post-draft.json',{'title':'Protected exact export','youtubeTitle':'Protected exact export'})
        C.write(self.project/'research/autopilot-topic.json',{'artistTerms':['The Beatles'],'duplicateTerms':['specific story phrase','second story phrase']})
        self.request=self.root/'state/immediate-publication-requests'/f'{self.run_id}.json'
        self.request_data={'schemaVersion':1,'authorized':True,'publishNow':True,'runId':self.run_id,
                           'projectPath':str(self.project),'userInstruction':'post now',
                           'requestedAt':(self.clock-timedelta(minutes=10)).isoformat(),
                           'expiresAt':(self.clock+timedelta(hours=1)).isoformat(),
                           'overrideMinimumGapForThisRun':False,
                           'authorizationSha256':C.sha(self.root/'config/authorization.json'),
                           'videoSha256':C.sha(self.video),'coverSha256':C.sha(self.cover),
                           'deliverySha256':C.sha(self.project/'delivery.json'),
                           'postDraftSha256':C.sha(self.project/'output/post-draft.json'),
                           'independentReviewSha256':C.sha(self.project/'qa/production-review.json')}
        C.write(self.request,self.request_data);os.chmod(self.request,0o600)
        self.run['immediatePublicationRequest']={'path':str(self.request),'sha256':C.sha(self.request),
                                                'userInstruction':'post now','requestedAt':self.request_data['requestedAt'],
                                                'overrideMinimumGapForThisRun':False}
        self.approval.update(instruction='owner_timing_post',immediateRequest=str(self.request),
                             immediateRequestSha256=C.sha(self.request),independentReviewStatus='PASS',
                             qualityExceptionUsed=False,overrideMinimumGapForThisRun=False,
                             approvedCoverSha256=C.sha(self.cover))
        self.write_approval();C.write(self.root/'runs'/self.run_id/'run.json',self.run)
        for name in ('publish-job.py','reconcile_before_publish.py','verify-metadata.py','verify-covers.py'):
            (self.project/'scripts'/name).write_text('pass\n')
        result=C.reconcile_preflight(self.run_id);self.assertEqual(result['status'],'PUBLICATION_HELD')
        self.held=self.saved();self.held_ledger=C.publications()
        self.generated={file.name:file.read_text()for file in (self.project/'scripts').iterdir()}
        self.generated['reconcile_before_publish.py']="FACEBOOK_INVENTORY_REPAIR_VERSION='complete_ids_then_metadata_v1'\n"
        self.generator=Mock(return_value=self.generated)
        self.prepare=Mock(side_effect=AssertionError('Continuation must not prepare or replace approvals'))
        self.prepared=Mock(side_effect=self.complete)
        self.publisher=types.SimpleNamespace(asset_path=hold.base.P.asset_path,pre_reservation_runtime=self.runtime,
                                             prepare=self.prepare,publish_project=self.publish_project,
                                             publish_prepared=self.prepared,_publisher_scripts=self.generator,
                                             FACEBOOK_INVENTORY_REPAIR_VERSION='complete_ids_then_metadata_v1')
        self.artist_check=patch.object(C,'_check_requested_artist',return_value=None).start()
        self.artist_hold=patch.object(C,'_artist_focus_publication_hold',return_value=None).start()
        self.processes.reset_mock();self.validator.reset_mock();self.notices.reset_mock()

    def complete(self,project,run):
        saved=self.saved();ledger=C.publications()
        self.assertEqual(saved['status'],'PUBLISHING');self.assertEqual(saved['preflightContinuation']['status'],'STARTED')
        self.assertEqual(saved['publishStartedAt'],self.run['publishStartedAt']);self.assertEqual(saved['slot'],self.run['slot'])
        self.assertEqual(len(ledger),len(self.held_ledger));self.assertEqual(ledger[0]['at'],self.run['publishStartedAt'])
        proof=C.read(saved['preflightContinuation']['auditPath'])
        self.assertEqual(proof['originalHeldRun'],self.held)
        self.assertEqual(proof['currentTimingRequest']['sha256'],C.sha(self.request))
        self.assertEqual(proof['repairVersion'],'complete_ids_then_metadata_v1')
        self.assertEqual(proof['maximumContinuations'],1);self.assertTrue(proof['existingReservationOnly'])
        self.assertFalse(proof['qualityExceptionUsed'])
        for name,digest in proof['generatedScriptsAfterSha256'].items():
            self.assertEqual(C.sha(project/'scripts'/name),digest)
        for file,digest in proof['preservedPreparationSha256'].items():self.assertEqual(C.sha(file),digest)
        self.assertEqual(C.sha(proof['preservedOriginalScannerPath']),proof['generatedScriptsBeforeSha256']['reconcile_before_publish.py'])
        self.clock+=timedelta(seconds=20)
        return {'status':'PUBLISHED_VERIFIED','runId':self.run_id,'sha256':run['videoSha256'],
                'facebook':'https://example.invalid/fb','youtube':'https://example.invalid/yt'}

    def continue_once(self):
        result=C.continue_preflight(self.run_id,str(self.request))
        self.prepare.assert_not_called();self.publish_project.assert_not_called();self.action.assert_not_called();self.subprocess.assert_not_called()
        return result

    def refused(self):
        before=C.sha(self.root/'runs'/self.run_id/'run.json');ledger=C.sha(self.root/'state/publications.json')
        with self.assertRaises((AssertionError,ValueError)):self.continue_once()
        self.assertEqual(C.sha(self.root/'runs'/self.run_id/'run.json'),before)
        self.assertEqual(C.sha(self.root/'state/publications.json'),ledger)
        self.prepared.assert_not_called();self.prepare.assert_not_called();self.publish_project.assert_not_called();self.subprocess.assert_not_called()

    def test_success_uses_prepared_pipeline_once_and_preserves_original_reservation(self):
        other_scripts={p.name:C.sha(p)for p in (self.project/'scripts').iterdir()if p.name!='reconcile_before_publish.py'}
        result=self.continue_once();self.assertEqual(result['status'],'PUBLISHED_VERIFIED')
        self.prepared.assert_called_once();self.validator.assert_called_once()
        self.assertEqual(result['publishStartedAt'],self.held['publishStartedAt']);self.assertEqual(result['slot'],self.held['slot'])
        self.assertEqual(result['preflightInterruptionReconciliation'],self.held['preflightInterruptionReconciliation'])
        self.assertEqual(len(C.publications()),1);self.assertEqual(C.publications()[0]['at'],self.clock.isoformat())
        self.assertEqual(result['preflightContinuation']['originalPublishStartedAt'],self.held['publishStartedAt'])
        self.assertNotIn('failure',result);self.assertNotIn('readyAt',result)
        self.assertEqual(other_scripts,{name:C.sha(self.project/'scripts'/name)for name in other_scripts})
        with self.assertRaises(AssertionError):self.continue_once()
        self.prepared.assert_called_once()

    def test_changed_reconciliation_audit_preparation_and_history_refuse(self):
        audit=Path(self.held['preflightInterruptionReconciliation']['auditPath']);original=audit.read_bytes()
        audit.write_text('{}');self.refused();audit.write_bytes(original)
        p=self.publish/'facebook-upload.json';data=p.read_bytes();p.write_text('changed');self.refused();p.write_bytes(data)
        r=self.saved();r['preflightRecoveryHistory']=[{'changed':'history'}];C.write(self.root/'runs'/self.run_id/'run.json',r);self.refused()

    def test_expired_request_changed_request_and_nonpass_review_refuse(self):
        self.clock+=timedelta(hours=2);self.refused();self.clock-=timedelta(hours=2)
        request=self.request.read_bytes();self.request.write_text('{}');self.refused();self.request.write_bytes(request)
        C.write(self.project/'qa/production-review.json',{'status':'BLOCKED'});self.refused()

    def test_upload_attempt_story_or_active_helper_refuse(self):
        for name in ('facebook-upload-attempt.json','youtube-upload-receipt.json','preflight.json'):
            C.write(self.publish/name,{});self.refused();(self.publish/name).unlink()
        p=self.root/'runs'/self.run_id/'facebook-stories/attempt.json';C.write(p,{});self.refused();p.unlink()
        self.processes.return_value=dict(self.process_proof,activeProjectProcesses=[{'pid':123}]);self.refused()

    def test_any_other_script_regeneration_change_or_unknown_repair_refuse(self):
        old=self.generated['publish.py'];self.generated['publish.py']='pass\n';self.refused()
        self.generated['publish.py']=old;self.publisher.FACEBOOK_INVENTORY_REPAIR_VERSION='unknown';self.refused()

    def test_failed_full_gate_and_expiry_during_gate_refuse_before_reservation(self):
        self.validator.return_value=dict(self.gate,status='BLOCKED');self.refused()
        def expire(*args):self.clock+=timedelta(hours=2);return self.gate
        self.validator.side_effect=expire;self.refused()

    def test_daily_cap_includes_the_existing_eighth_without_counting_twice(self):
        extra=[dict(self.held_ledger[0],id='other'+str(n),projectPath='/other/'+str(n),
                    at=(self.clock-timedelta(hours=3)).isoformat())for n in range(7)]
        C.write(self.root/'state/publications.json',self.held_ledger+extra)
        self.held_ledger=C.publications();self.assertEqual(self.continue_once()['status'],'PUBLISHED_VERIFIED')
        self.assertEqual(len(C.publications()),8)

    def test_ninth_reservation_cooldown_and_recent_other_post_refuse(self):
        extra=[dict(self.held_ledger[0],id='other'+str(n),projectPath='/other/'+str(n),
                    at=(self.clock-timedelta(hours=3)).isoformat())for n in range(8)]
        C.write(self.root/'state/publications.json',self.held_ledger+extra);self.refused()
        C.write(self.root/'state/publications.json',self.held_ledger)
        p=self.root/'state/platform-hold.json';C.write(p,{'until':(self.clock+timedelta(minutes=5)).isoformat()});self.refused();p.unlink()
        extra[0]['at']=self.clock.isoformat();C.write(self.root/'state/publications.json',self.held_ledger+[extra[0]]);self.refused()

    def test_cross_day_completion_consumes_one_current_day_place(self):
        self.clock+=timedelta(hours=12)
        extra=[dict(self.held_ledger[0],id='other'+str(n),projectPath='/other/'+str(n),
                    at=(self.clock-timedelta(hours=3)).isoformat())for n in range(8)]
        binding={'overrideMinimumGapForThisRun':False}
        with self.assertRaisesRegex(AssertionError,'cap exceeded'):
            C._continuation_limits(self.held,self.cfg,self.held_ledger+extra,binding)
        C._continuation_limits(self.held,self.cfg,self.held_ledger+extra[:7],binding)

    def test_new_failure_is_held_and_consumes_the_continuation_without_second_attempt(self):
        def failed(project,run):
            self.assertEqual(self.saved()['preflightContinuation']['status'],'STARTED')
            raise RuntimeError('Read-only full inventory remains incomplete')
        self.prepared.side_effect=failed
        result=self.continue_once();self.assertEqual(result['status'],'PUBLICATION_HELD')
        self.assertEqual(result['preflightContinuation']['status'],'FINISHED')
        self.assertEqual(len(C.publications()),1)
        with self.assertRaises(AssertionError):self.continue_once()
        self.prepared.assert_called_once()

    def test_process_interruption_still_leaves_a_durable_consumed_marker(self):
        self.prepared.side_effect=SystemExit('Simulated coordinator process interruption')
        with self.assertRaises(SystemExit):self.continue_once()
        r=self.saved();self.assertEqual(r['status'],'PUBLISHING')
        self.assertEqual(r['preflightContinuation']['status'],'STARTED')
        self.assertEqual(len(C.publications()),1)
        self.assertEqual(C.publications()[0]['preflightContinuation']['status'],'STARTED')
        # A later stale-status hold cannot grant a second continuation.
        r['status']='PUBLICATION_HELD';C.write(self.root/'runs'/self.run_id/'run.json',r)
        with self.assertRaises(AssertionError):self.continue_once()
        self.prepared.assert_called_once();self.prepare.assert_not_called()

    def test_current_artist_focus_can_hold_without_consuming_continuation(self):
        self.artist_hold.return_value={'status':'ARTIST_FOCUS_HELD','runId':self.run_id}
        self.assertEqual(self.continue_once()['status'],'ARTIST_FOCUS_HELD')
        self.prepared.assert_not_called();self.assertNotIn('preflightContinuation',self.saved())

    def test_canonical_publisher_lock_is_required(self):
        with C.lock('publisher') as acquired:
            self.assertTrue(acquired);self.assertEqual(self.continue_once()['status'],'ALREADY_RUNNING')
        self.prepared.assert_not_called()


if __name__=='__main__':unittest.main()
