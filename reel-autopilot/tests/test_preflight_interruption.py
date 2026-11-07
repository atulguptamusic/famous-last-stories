"""A stopped preflight can correct status, never requeue or upload.

Real files and hashes model the reservation; network-capable methods are
tripwires. Process-table checks are independently exercised with fake /proc.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parent))
import test_preupload_recovery as base

C=base.C


class PreflightInterruptionTests(unittest.TestCase):
    module=base.PreuploadRecoveryTests.module
    saved=base.PreuploadRecoveryTests.saved

    def setUp(self):
        base.PreuploadRecoveryTests.setUp(self)
        self.publish=self.project/'publish';(self.project/'scripts').mkdir()
        self.names={'cover-selection.json','gate-inputs.json','preflight-run.log','facebook-description.txt',
                    'facebook-upload.json','authorization.json','youtube-inventory.json','facebook-batch.json',
                    'youtube-upload.json','preflight-error.json'}
        for name in self.names:C.write(self.publish/name,{})
        C.write(self.publish/'gate-inputs.json',self.gate['evidenceSha256'])
        self.route={'country':'US','ip':'23.27.60.34','expected_ip_matched':True,'transports':'requests + httplib2'}
        (self.project/'scripts/us-route.py').write_text("EXPECTED_IP='23.27.60.34'\n")
        self.failed=self.clock-timedelta(seconds=30)
        self.message='Facebook inventory page still fails after smaller read-only batches'
        self.error={'at':self.failed.isoformat(),'type':'RuntimeError','message':self.message,'new_upload_retry_allowed':False}
        C.write(self.publish/'preflight-error.json',self.error)
        self.log=[{'exit_check':self.route,'command_requested':True},{'error':'RuntimeError','message':self.message}]
        self.write_log()
        self.approval={'instruction':'autonomous_post','runId':self.run_id,'approvedSha256':self.run['videoSha256'],
                       'authorizedAt':'2026-10-03T23:05:01+00:00',
                       'standingAuthorizationSha256':C.sha(self.root/'config/authorization.json'),
                       'maximumNewUploadsPerPlatform':1,'requiredUploadCountry':'US','directFallbackAllowed':False,
                       'modifyExistingUploads':False,'facebookPageId':self.auth['facebookPageId'],
                       'youtubeChannelId':self.auth['youtubeChannelId'],
                       'approvedMetadata':{name:C.sha(self.publish/name)for name in
                                          ['youtube-upload.json','facebook-upload.json','facebook-batch.json','facebook-description.txt']}}
        self.write_approval()
        self.run['status']='PUBLISHING';self.run.pop('failure');self.run.pop('finishedAt')
        C.write(self.root/'runs'/self.run_id/'run.json',self.run)
        self.ledger[0]['status']='PUBLISHING';C.write(self.root/'state/publications.json',self.ledger)
        self.process_proof={'sameUserProcessesScanned':3,'activeProjectProcesses':[],
                            'sameUserProcessTableReadable':True,'checkedAt':self.clock.isoformat()}
        self.processes=patch.object(C,'_publication_process_snapshot',return_value=self.process_proof).start()
        self.addCleanup(patch.stopall)

    def write_log(self):
        p=self.publish/'preflight-run.log';p.write_text('\n'.join(json.dumps(x)for x in self.log)+'\n')
        os.utime(p,(self.failed.timestamp(),self.failed.timestamp()))

    def write_approval(self):
        C.write(self.publish/'authorization.json',self.approval)
        (self.project/'scripts/publish.py').write_text("AUTHORIZATION_SHA256 = '"+C.sha(self.publish/'authorization.json')+"'\n")

    def reconcile(self):
        result=C.reconcile_preflight(self.run_id)
        self.action.assert_not_called();self.publish_project.assert_not_called();self.subprocess.assert_not_called()
        self.validator.assert_not_called()
        return result

    def refused(self):
        before=C.sha(self.root/'runs'/self.run_id/'run.json');ledger=C.sha(self.root/'state/publications.json')
        with self.assertRaises((AssertionError,ValueError)):self.reconcile()
        self.assertEqual(C.sha(self.root/'runs'/self.run_id/'run.json'),before)
        self.assertEqual(C.sha(self.root/'state/publications.json'),ledger)
        self.action.assert_not_called();self.publish_project.assert_not_called();self.subprocess.assert_not_called()

    def test_status_corrected_without_new_reservation_history_file_changes_or_network(self):
        files={p.name:C.sha(p)for p in self.publish.iterdir()}
        result=self.reconcile();self.assertEqual(result['status'],'PUBLICATION_HELD')
        self.assertFalse(result['uploaded']);self.assertFalse(result['retryAuthorized'])
        saved=self.saved();self.assertEqual(saved['publishStartedAt'],self.run['publishStartedAt'])
        self.assertEqual(saved['slot'],self.run['slot']);self.assertNotIn('readyAt',saved)
        entry=C.publications()[0];self.assertEqual(entry['at'],self.ledger[0]['at'])
        self.assertEqual(entry['slot'],self.ledger[0]['slot']);self.assertEqual(len(C.publications()),1)
        self.assertEqual(entry['status'],'PUBLICATION_HELD')
        self.assertEqual(files,{p.name:C.sha(p)for p in self.publish.iterdir()})
        audit=C.read(result['audit']);self.assertEqual(audit['originalRun'],self.run)
        self.assertEqual(audit['originalLedger'],self.ledger[0]);self.assertEqual(audit['networkActions'],0)
        self.assertEqual(audit['apiMutationAttempts'],0);self.assertFalse(audit['newUploadAuthorizedByReconciliation'])
        self.assertFalse(audit['retryAuthorized']);self.assertEqual(audit['publicationPreparationSha256'],files)
        self.assertEqual(os.stat(result['audit']).st_mode&0o777,0o600)
        self.assertEqual(self.processes.call_count,2)
        with self.assertRaises(AssertionError):self.reconcile()

    def test_live_or_unreadable_process_table_refuses(self):
        self.processes.return_value=dict(self.process_proof,activeProjectProcesses=[{'pid':99}]);self.refused()
        self.processes.return_value=dict(self.process_proof,sameUserProcessTableReadable=False);self.refused()
        self.processes.return_value=self.process_proof
        self.processes.side_effect=[self.process_proof,dict(self.process_proof,activeProjectProcesses=[{'pid':99}])]
        self.refused()

    def test_upload_story_unknown_artifact_and_symlink_refuse(self):
        for name in ('facebook-upload-attempt.json','youtube-upload-receipt.json','final-receipt.json','preflight.json','unknown.json'):
            with self.subTest(name=name):
                C.write(self.publish/name,{});self.refused();(self.publish/name).unlink()
        story=self.root/'runs'/self.run_id/'facebook-stories/attempt.json'
        C.write(story,{});self.refused();story.unlink()
        target=self.publish/'youtube-inventory.json';target.unlink();target.symlink_to(self.video);self.refused()

    def test_old_error_wrong_route_incomplete_log_and_old_authorization_refuse(self):
        C.write(self.publish/'preflight-error.json',dict(self.error,at=self.run['publishStartedAt']));self.refused()
        C.write(self.publish/'preflight-error.json',self.error)
        self.route['ip']='1.1.1.1';self.write_log();self.refused();self.route['ip']='23.27.60.34'
        self.log.append({'stage':'upload'});self.write_log();self.refused();self.log.pop();self.write_log()
        self.approval['authorizedAt']=self.run['createdAt'];self.write_approval();self.refused()

    def test_log_timestamp_precision_tolerance_does_not_accept_stale_trace(self):
        log=self.publish/'preflight-run.log'
        os.utime(log,(self.failed.timestamp()-2,self.failed.timestamp()-2));self.refused()
        os.utime(log,(self.failed.timestamp()-.001174,self.failed.timestamp()-.001174))
        self.assertEqual(self.reconcile()['status'],'PUBLICATION_HELD')

    def test_changed_seals_accounts_and_publisher_authorization_refuse(self):
        original=(self.publish/'facebook-upload.json').read_bytes()
        (self.publish/'facebook-upload.json').write_text('changed');self.refused()
        (self.publish/'facebook-upload.json').write_bytes(original)
        self.approval['facebookPageId']='wrong';self.write_approval();self.refused()
        self.approval['facebookPageId']=self.auth['facebookPageId'];self.write_approval()
        (self.project/'scripts/publish.py').write_text("AUTHORIZATION_SHA256 = '"+'0'*64+"'\n");self.refused()

    def test_ambiguous_reservation_and_invalid_state_refuse(self):
        C.write(self.root/'state/publications.json',self.ledger*2);self.refused()
        C.write(self.root/'state/publications.json',self.ledger)
        entry=dict(self.ledger[0],at=self.run['createdAt']);C.write(self.root/'state/publications.json',[entry]);self.refused()
        C.write(self.root/'state/publications.json',self.ledger)
        r=dict(self.run,status='READY');C.write(self.root/'runs'/self.run_id/'run.json',r);self.refused()

    def test_preserved_previous_failure_is_retained_and_not_counted_as_fresh(self):
        # Mimic the one permitted recovery's immutable copied artifacts. The
        # old prefix is authenticated separately from this reservation's log.
        archive=self.root/'runs'/self.run_id/'preserved';archive.mkdir()
        preserved={}
        for file in self.publish.iterdir():
            dest=archive/file.name;dest.write_bytes(file.read_bytes());preserved[str(dest)]=C.sha(dest)
        audit=self.root/'runs'/self.run_id/'original-recovery.json'
        C.write(audit,{'status':'READ_ONLY_PREFLIGHT_ABORTED_VERIFIED','runId':self.run_id,
                      'projectPath':str(self.project),'videoSha256':self.run['videoSha256'],
                      'preservedPreparationSha256':preserved})
        history=[{'auditPath':str(audit),'auditSha256':C.sha(audit),'status':'READ_ONLY_PREFLIGHT_ABORTED_VERIFIED'}]
        self.run['preflightRecoveryHistory']=history;self.ledger[0]['preflightRecovery']=history[0]
        C.write(self.root/'runs'/self.run_id/'run.json',self.run);C.write(self.root/'state/publications.json',self.ledger)
        self.refused() # The authenticated old trace alone is not a fresh pass.
        prefix=(archive/'preflight-run.log').read_bytes()
        (self.publish/'preflight-run.log').write_bytes(prefix+prefix)
        os.utime(self.publish/'preflight-run.log',(self.failed.timestamp(),self.failed.timestamp()))
        self.assertEqual(self.reconcile()['status'],'PUBLICATION_HELD')
        self.assertEqual(self.saved()['preflightRecoveryHistory'],history)
        self.assertEqual(C.publications()[0]['preflightRecovery'],history[0])
        with self.assertRaises(AssertionError):C.recover_preflight(self.run_id)

    def test_reserved_owner_timing_request_is_hash_bound(self):
        request=self.root/'state/immediate-publication-requests'/f'{self.run_id}.json'
        C.write(request,{'runId':self.run_id,'videoSha256':self.run['videoSha256']});os.chmod(request,0o600)
        self.run['immediatePublicationRequest']={'path':str(request),'sha256':C.sha(request)}
        C.write(self.root/'runs'/self.run_id/'run.json',self.run)
        self.approval.update(instruction='owner_timing_post',immediateRequest=str(request),
                             immediateRequestSha256=C.sha(request),independentReviewStatus='PASS',qualityExceptionUsed=False)
        self.write_approval();request.write_text('{}');self.refused()
        C.write(request,{'runId':self.run_id,'videoSha256':self.run['videoSha256']})
        self.assertEqual(self.reconcile()['status'],'PUBLICATION_HELD')

    def test_publisher_lock_blocks_reconciliation(self):
        with C.lock('publisher') as acquired:
            self.assertTrue(acquired);self.assertEqual(self.reconcile()['status'],'ALREADY_RUNNING')
        self.assertEqual(self.saved()['status'],'PUBLISHING');self.assertEqual(C.publications(),self.ledger)


class PublicationProcessSnapshotTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.proc=Path(temporary.name);self.project=self.proc/'remotion-auto-test';self.project.mkdir()
        self.run_id='20261007T020427Z'

    def process(self,pid,args,cwd=None):
        p=self.proc/str(pid);p.mkdir();(p/'cmdline').write_bytes(b'\0'.join(x.encode()for x in args)+b'\0')
        (p/'status').write_text('State:\t'+('R (running)' if args else 'Z (zombie)')+'\n')
        (p/'cwd').symlink_to(cwd or self.project,target_is_directory=True);return p

    def test_absolute_and_relative_project_helpers_detected_other_projects_ignored(self):
        self.process(70001,['python3',str(self.project/'scripts/us-route.py'),'--','python3',str(self.project/'scripts/publish.py'),'preflight'])
        self.process(70002,['python3','scripts/reconcile_before_publish.py'])
        self.process(70003,['python3','/other-project/scripts/publish.py','preflight'])
        result=C._publication_process_snapshot(self.project,self.run_id,self.proc)
        self.assertEqual([x['pid']for x in result['activeProjectProcesses']],[70001,70002])
        self.assertTrue(result['sameUserProcessTableReadable'])

    def test_exact_run_coordinator_detected_current_process_ignored(self):
        self.process(70004,['python3',str(C.ROOT/'scripts/control.py'),'post-now','--run-id',self.run_id])
        self.process(os.getpid(),['python3',str(self.project/'scripts/publish.py')])
        result=C._publication_process_snapshot(self.project,self.run_id,self.proc)
        self.assertEqual([x['pid']for x in result['activeProjectProcesses']],[70004])

    def test_empty_stopped_process_ignored(self):
        p=self.process(70005,[])
        self.assertFalse(C._publication_process_snapshot(self.project,self.run_id,self.proc)['activeProjectProcesses'])
        (p/'status').write_text('State:\tR (running)\n')
        with self.assertRaisesRegex(AssertionError,'no inspectable command line'):
            C._publication_process_snapshot(self.project,self.run_id,self.proc)

    def test_long_unrelated_inline_command_is_ignored(self):
        self.process(70007,['python3','-c','print("'+('x'*10000)+'")'])
        self.assertFalse(C._publication_process_snapshot(self.project,self.run_id,self.proc)['activeProjectProcesses'])

    def test_existing_process_with_unreadable_or_missing_state_fails_closed(self):
        p=self.process(70006,['python3','scripts/publish.py'])
        (p/'cwd').unlink()
        with self.assertRaisesRegex(AssertionError,'existing same-user process'):
            C._publication_process_snapshot(self.project,self.run_id,self.proc)
        (p/'cwd').symlink_to(self.project,target_is_directory=True)
        with patch.object(Path,'read_bytes',side_effect=PermissionError('denied')):
            with self.assertRaisesRegex(AssertionError,'Cannot prove'):
                C._publication_process_snapshot(self.project,self.run_id,self.proc)

    def test_unrelated_absolute_process_does_not_need_its_private_cwd(self):
        p=self.process(70008,['/usr/lib/systemd/systemd','--user'])
        (p/'cwd').unlink()
        self.assertFalse(C._publication_process_snapshot(self.project,self.run_id,self.proc)['activeProjectProcesses'])


if __name__=='__main__':unittest.main()
