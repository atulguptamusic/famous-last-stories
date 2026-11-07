"""Offline narrow archive budget recovery; no connector, services or live media."""
import contextlib
from datetime import datetime,timedelta,timezone
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch

BASE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('archive_budget_test_helper',BASE/'archive.py')
H=importlib.util.module_from_spec(spec);spec.loader.exec_module(H)
SCRIPTS=BASE.parent/'scripts'
if str(SCRIPTS)not in sys.path:sys.path.insert(0,str(SCRIPTS))
import control as C
import archive_runner as A
import library_runner as L

class ArchiveBudgetTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.work=Path(self.tmp.name);self.root=self.work/'reel-autopilot';self.base=self.root/'storage';self.base.mkdir(parents=True)
        self.project=self.work/H.ARCHIVE_BUDGET_PROJECT;self.project.mkdir();self.rid=H.ARCHIVE_BUDGET_RUN;self.folder=self.root/'runs'/self.rid;self.folder.mkdir(parents=True)
        self.clock=datetime.now(timezone.utc);self.stack=contextlib.ExitStack();self.addCleanup(self.stack.close)
        for p in (patch.multiple(H,WORK=self.work,BASE=self.base,STATE=self.base/'archives',POLICY_PATH=self.base/'policy.json',MAX_PROJECT_BYTES=10),patch.multiple(C,WORK=self.work,ROOT=self.root),patch.object(C,'NOW',lambda:self.clock),patch.object(C,'module',return_value=H),patch.object(C,'notify'),patch.object(C,'assert_enabled',return_value={'model':'offline'})):
            self.stack.enter_context(p)
        self.worker=self.stack.enter_context(patch.object(C,'worker'))
        self.policy={'retain_final_hours':48,'pressure_offload_enabled':True,'pressure_below_free_bytes':3*1024**3};self.save(self.base/'policy.json',self.policy);self.save(self.root/'config/authorization.json',{'authorized':True})
        self.file(self.project/'output/reel.mp4',b'published original video');self.file(self.project/'output/cover.jpg',b'original selected cover');self.file(self.project/'source/original.mp4',b'original factual archival source')
        self.final=H.hashes(self.project/'output/reel.mp4')['sha256'];self.stack.enter_context(patch.object(H,'ARCHIVE_BUDGET_FINAL_SHA',self.final))
        self.save(self.project/'research/sources.json',{'sources':[{'file':'source/original.mp4','sha256':H.hashes(self.project/'source/original.mp4')['sha256']}]})
        self.save(self.project/'delivery.json',{'published':True,'video':'output/reel.mp4','cover':'output/cover.jpg'})
        receipt={'status':'PUBLISHED_VERIFIED','runId':self.rid,'verifiedAt':self.clock.isoformat(),'sha256':self.final,'facebook':'https://www.facebook.com/reel/123','youtube':'https://www.youtube.com/shorts/example'}
        self.save(self.project/'publish/final-receipt.json',receipt);self.save(self.project/'publish/verification.json',{'both_published':True});self.save(self.project/'publish/metadata-verification.json',{'status':'PASS'})
        self.mp=self.base/'archives'/self.project.name/'manifest.json'
        self.prior={'status':'held','mode':'initial_archive','manifestPath':str(self.mp),'reason':H.ARCHIVE_BUDGET_HOLD_REASON,'startedAt':'2026-10-04T10:35:00+00:00','finishedAt':'2026-10-04T10:35:48+00:00'}
        self.run={'id':self.rid,'status':'PUBLISHED_VERIFIED','projectPath':str(self.project),'videoSha256':self.final,'productionAttempt':1,'repairAttempts':1,'archive':self.prior,'updatedAt':self.clock.isoformat()};self.save(self.folder/'run.json',self.run)
        self.result={'status':'held','projectPath':str(self.project),'manifestPath':str(self.mp),'verifiedParts':0,'remoteIds':[],'releasedLocalBytes':0,'reason':H.ARCHIVE_BUDGET_HOLD_REASON}
        prior=self.folder/H.ARCHIVE_BUDGET_PRIOR_FOLDER;self.save(prior/'result.json',self.result);self.file(prior/'worker.log',b'Only diagnosis; no uploads before prepare budget failure')
        self.file(self.base/'archive-worker-prompt.md',b'Existing archive instructions')
        rows,excluded=H.collect_members(self.project)
        self.request_path=self.base/'project-archive-budget-authorizations'/f'{self.rid}.json'
        self.request={'schemaVersion':1,'kind':'owner_project_archive_budget','authorized':True,'runId':self.rid,'projectPath':str(self.project),'finalVideoSha256':self.final,'maximumArchiveBytes':400*H.MIB,'partBytes':90*H.MIB,'ownerEmail':H.OWNER,'folderId':H.FOLDER_ID,'requestedAt':(self.clock-timedelta(minutes=1)).isoformat(),'expiresAt':(self.clock+timedelta(hours=1)).isoformat(),'exactUserInstruction':H.ARCHIVE_BUDGET_INSTRUCTION,'storageUserInstruction':H.ARCHIVE_BUDGET_STORAGE_INSTRUCTION,'runSha256':H.hashes(self.folder/'run.json')['sha256'],'priorResultSha256':H.hashes(prior/'result.json')['sha256'],'priorWorkerLogSha256':H.hashes(prior/'worker.log')['sha256'],'inventorySha256':H.archive_inventory_sha256(rows,excluded),'payloadBytes':sum(row['hashes']['size']for row in rows),'fileCount':len(rows),'authorizationSha256':H.hashes(self.root/'config/authorization.json')['sha256'],'policySha256':H.hashes(self.base/'policy.json')['sha256'],'maximumRetries':1,'allowNewFolder':False,'allowSharing':False,'productionBudgetException':False}
        self.save(self.request_path,self.request)
    def file(self,path,data):path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data);path.chmod(0o600)
    def save(self,path,data):H.save(path,data)
    def refresh(self):self.save(self.request_path,self.request)
    def authorize(self):return H.project_archive_budget_authorization(self.project,run=H.read(self.folder/'run.json'))
    def refuse(self):
        before=(self.folder/'run.json').read_bytes()
        with self.assertRaises((ValueError,KeyError,TypeError)):self.authorize()
        self.assertEqual(before,(self.folder/'run.json').read_bytes());self.assertFalse(A.eligible(H.read(self.folder/'run.json'),self.policy));self.worker.assert_not_called()
    def test_scoped_hold_can_be_selected_without_upload_or_history_reset(self):
        proof=self.authorize();self.assertEqual(proof['maximumArchiveBytes'],400*H.MIB);self.assertTrue(A.eligible(self.run,self.policy));self.assertFalse(self.mp.exists());self.worker.assert_not_called()
        rows,_=H.collect(self.project);self.assertEqual(len(rows),self.request['fileCount']);self.assertEqual(H.read(self.folder/'run.json'),self.run);self.assertEqual(H.PART_BYTES,90*H.MIB)
    def test_other_projects_keep_default_bound(self):
        other=self.work/'remotion-auto-unrelated';other.mkdir();self.file(other/'large.mp4',b'x'*30)
        with self.assertRaisesRegex(ValueError,'350MiB'):H.collect(other)
    def test_without_scope_file_default_bound_remains(self):
        self.request_path.unlink()
        with self.assertRaisesRegex(ValueError,'350MiB'):H.collect(self.project)
        self.assertFalse(A.eligible(self.run,self.policy))
    def test_wrong_final_sha_is_refused(self):self.request['finalVideoSha256']='a'*64;self.refresh();self.refuse()
    def test_inventory_content_drift_is_refused(self):self.file(self.project/'source/original.mp4',b'changed source');self.refuse()
    def test_inventory_metadata_drift_is_refused(self):
        os.chmod(self.project/'output/cover.jpg',0o640);self.refuse()
    def test_expired_or_extended_authorization_is_refused(self):
        for expires in [(self.clock-timedelta(seconds=1)).isoformat(),(self.clock+timedelta(hours=13)).isoformat()]:
            self.request['expiresAt']=expires;self.refresh();self.refuse()
    def test_broader_budget_or_part_size_is_refused(self):
        for key,value in [('maximumArchiveBytes',401*H.MIB),('partBytes',100*H.MIB),('productionBudgetException',True),('allowSharing',True),('allowNewFolder',True)]:
            old=self.request[key];self.request[key]=value;self.refresh();self.refuse();self.request[key]=old;self.refresh()
    def test_unsafe_private_scope_file_is_refused(self):
        self.request_path.chmod(0o644);self.refuse()
    def test_aliased_scope_or_source_is_refused(self):
        os.link(self.project/'source/original.mp4',self.project/'source/alias.mp4');self.refuse()
    def test_staged_or_unknown_archive_is_never_readmitted(self):
        self.save(self.mp,{'status':'staged','parts':[{'status':'uploading'}]});self.refuse()
    def test_empty_canonical_archive_directory_requires_reconciliation(self):
        self.mp.parent.mkdir(parents=True);self.refuse()
    def test_unknown_prior_upload_outcome_is_refused(self):
        prior=self.folder/H.ARCHIVE_BUDGET_PRIOR_FOLDER;result=dict(self.result,remoteIds=['unknownRemote'],verifiedParts=1);self.save(prior/'result.json',result);self.request['priorResultSha256']=H.hashes(prior/'result.json')['sha256'];self.refresh();self.refuse()
    def test_unregistered_archive_attempt_is_refused(self):
        self.save(self.folder/'archive-20261008T010101Z/result.json',{'status':'held'});self.refuse()
    def test_changed_original_hold_log_is_refused(self):
        self.file(self.folder/H.ARCHIVE_BUDGET_PRIOR_FOLDER/'worker.log',b'changed history');self.refuse()
    def test_first_prearchive_library_gate_still_blocks_retry(self):
        with patch.object(L,'guarded_call',return_value={'status':'HELD','reason':'Missing individually reusable source backup'}),patch.object(L,'cleanup_available',return_value=True):
            self.assertEqual(A.run_archive()['status'],'HELD')
        self.worker.assert_not_called();self.assertFalse((self.folder/'archive-budget-authorization-audit.json').exists());self.assertEqual(H.read(self.folder/'run.json'),self.run)
    def test_one_retry_preserves_old_hold_and_uses_immutable_audit(self):
        with patch.object(L,'guarded_call',return_value={'status':'PREARCHIVE_READY'}),patch.object(L,'cleanup_available',return_value=True):
            self.worker.side_effect=RuntimeError('offline launch failure')
            result=A.run_archive()
        saved=H.read(self.folder/'run.json');self.assertEqual(result['status'],'held');self.assertEqual(saved['archiveHistory'],[self.prior]);self.assertEqual(saved['productionAttempt'],1);self.assertEqual(saved['repairAttempts'],1)
        audit=H.read(self.folder/'archive-budget-authorization-audit.json');self.assertEqual(audit['originalRun'],self.run);self.assertEqual(audit['uploadsStarted'],0);self.assertEqual(saved['archive']['budgetAuthorization']['auditSha256'],H.hashes(self.folder/'archive-budget-authorization-audit.json')['sha256']);self.assertFalse(A.eligible(saved,self.policy));self.assertEqual(self.worker.call_count,1)
    def test_scope_file_alone_cannot_stage_outside_canonical_retry(self):
        with self.assertRaisesRegex(ValueError,'Canonical archive budget reservation'):H.prepare(self.project)
        self.assertFalse(self.mp.parent.exists());self.worker.assert_not_called()
    def test_consumed_authorization_prepares_complete_bounded_archive(self):
        retry=self.folder/'archive-20261008T123456Z';marker=H.reserve_project_archive_budget(self.project,self.run,retry);retry.mkdir()
        running=dict(self.run,archiveHistory=[self.prior],archive={'status':'running','mode':'initial_archive','budgetAuthorization':marker,'manifestPath':str(self.mp)})
        self.save(self.folder/'run.json',running)
        ram=self.work/'ram';ram.mkdir()
        with patch.object(H,'RAM_ROOT',ram),patch.object(H.shutil,'disk_usage',return_value=SimpleNamespace(free=2*1024**3)):
            result=H.prepare(self.project)
        manifest=H.read(self.mp);self.assertEqual(result['status'],'staged');self.assertEqual(manifest['archive_budget_authorization']['maximumArchiveBytes'],400*H.MIB);self.assertEqual(len(manifest['files']),self.request['fileCount']);self.assertTrue(manifest['parts'][-1]['manifest_sidecar']);self.assertTrue(all(part['hashes']['size']<=90*H.MIB for part in manifest['parts']));self.assertTrue((self.project/'source/original.mp4').exists());self.worker.assert_not_called()
    def test_partial_reservation_cannot_replay(self):
        retry=self.folder/'archive-20261008T123456Z';H.reserve_project_archive_budget(self.project,self.run,retry)
        with self.assertRaisesRegex(ValueError,'already reserved'):self.authorize()
        self.assertFalse(A.eligible(self.run,self.policy))

if __name__=='__main__':unittest.main()
