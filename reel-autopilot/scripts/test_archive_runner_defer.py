"""Offline archive deferral tests; no services, Drive or real media."""
import contextlib
import copy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
import control as C
import library_runner as L
import archive_runner as A


class ArchiveCleanupDeferTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.work=Path(self.temp.name);self.root=self.work/'autopilot';self.root.mkdir()
        self.project=self.work/'remotion-auto-defer';self.project.mkdir()
        self.mp=self.root/'storage/archives'/self.project.name/'manifest.json'
        self.clock=datetime(2026,10,8,0,0,tzinfo=timezone.utc)
        self.stack=contextlib.ExitStack();self.addCleanup(self.stack.close)
        for name,value in [('ROOT',self.root),('WORK',self.work),('NOW',lambda:self.clock)]:
            self.stack.enter_context(patch.object(C,name,value))
        self.helper=SimpleNamespace(ctime_reconciliation_plan=Mock(return_value={'status':'UNCHANGED'}),
                                    safe_member=lambda project,path:project/path)
        self.stack.enter_context(patch.object(C,'module',return_value=self.helper))
        self.busy=self.stack.enter_context(patch.object(L,'cleanup_available',return_value=False))
        self.worker=self.stack.enter_context(patch.object(C,'worker'))
        self.notify=self.stack.enter_context(patch.object(C,'notify'))
        self.policy={'retain_final_hours':48,'pressure_offload_enabled':True,'pressure_below_free_bytes':3*1024**3}
        C.write(self.root/'storage/policy.json',self.policy)
        (self.root/'storage/archive-worker-prompt.md').write_text('Offline exact archive')
        C.write(self.root/'storage/archive-worker-output.schema.json',{})
        self.manifest={'status':'verified','parts':[
            {'index':1,'status':'verified','remote_id':'rawKnown'},
            {'index':2,'status':'verified','remote_id':'sidecarKnown','manifest_sidecar':True}],
            'files':[{'path':'output/reel.mp4'}],
            'publication':{'video':'output/reel.mp4','published_at':self.clock.isoformat()},
            'cleanup':{'performed':False}}
        C.write(self.mp,self.manifest)
        self.run={'id':'defer','status':'PUBLISHED_VERIFIED','projectPath':str(self.project)}
        self.result={'status':'held','reason':A.GUARD_BUSY_REASON,'projectPath':str(self.project),
                     'manifestPath':str(self.mp),'verifiedParts':2,'remoteIds':['rawKnown','sidecarKnown'],
                     'releasedLocalBytes':0}

    def mark_defer(self):
        evidence=A.record_cleanup_defer(self.run,self.project,self.mp,self.result)
        self.assertIsNotNone(evidence)
        folder=self.root/'runs'/self.run['id']/'archive-20261008T000000Z';folder.mkdir(parents=True,exist_ok=True,mode=0o700)
        evidence=A.persist_cleanup_defer(self.run,self.project,self.mp,evidence,folder)
        self.run['archive']={'status':'cleanup_deferred','cleanupDeferred':evidence}
        return evidence

    def test_complete_fresh_bound_guard_busy_outcome_can_defer(self):
        evidence=self.mark_defer()
        self.assertEqual(evidence['reasonCode'],A.GUARD_BUSY_REASON)
        self.assertEqual(evidence['manifestSha256'],C.sha(self.mp))
        self.helper.ctime_reconciliation_plan.assert_called_once_with(self.project,self.manifest,require_fresh=True)
        self.worker.assert_not_called();self.notify.assert_not_called()

    def test_immutable_receipt_is_private_exclusive_and_hash_bound(self):
        evidence=self.mark_defer();receipt=Path(evidence['receiptPath'])
        self.assertEqual(receipt.stat().st_mode&0o777,0o600)
        with self.assertRaises(FileExistsError):
            A.persist_cleanup_defer(self.run,self.project,self.mp,{},receipt.parent)
        receipt.write_text('{}')
        self.assertFalse(A.eligible(self.run,self.policy))

    def test_mutable_run_marker_without_immutable_receipt_is_not_readmitted(self):
        evidence=A.record_cleanup_defer(self.run,self.project,self.mp,self.result)
        self.run['archive']={'status':'cleanup_deferred','cleanupDeferred':evidence}
        self.assertFalse(A.eligible(self.run,self.policy))

    def test_explicit_reason_paths_counts_and_zero_release_are_required(self):
        changes=[{'status':'verified'},{'reason':'Quota error'},{'reason':'Canonical guard busy'},
                 {'projectPath':str(self.work/'other')},{'manifestPath':str(self.root/'other.json')},
                 {'verifiedParts':1},{'verifiedParts':True},{'remoteIds':['other','sidecarKnown']},
                 {'remoteIds':['rawKnown','sidecarKnown','rawKnown']},
                 {'releasedLocalBytes':1},{'releasedLocalBytes':False}]
        for delta in changes:
            with self.subTest(delta=delta):
                self.assertIsNone(A.record_cleanup_defer(self.run,self.project,self.mp,dict(self.result,**delta)))
        self.helper.ctime_reconciliation_plan.assert_not_called()

    def test_busy_guard_must_be_measured_not_claimed(self):
        self.busy.return_value=True
        self.assertIsNone(A.record_cleanup_defer(self.run,self.project,self.mp,self.result))

    def test_partial_releases_keep_ordinary_hold(self):
        original=copy.deepcopy(self.manifest)
        for key in ['offload_started_at','offloaded_at']:
            self.manifest=copy.deepcopy(original);self.manifest['files'][0][key]=self.clock.isoformat();C.write(self.mp,self.manifest)
            try:defer=A.record_cleanup_defer(self.run,self.project,self.mp,self.result)
            except ValueError:defer=None
            self.assertIsNone(defer)
        self.manifest=copy.deepcopy(original);self.manifest['cleanup']['performed']=True;C.write(self.mp,self.manifest)
        self.assertIsNone(A.record_cleanup_defer(self.run,self.project,self.mp,self.result))
        self.helper.ctime_reconciliation_plan.assert_not_called()

    def test_completed_historical_offloads_allow_only_exact_unchanged_footprint(self):
        self.manifest['files'].append({'path':'public/source/old.mp4','offload_started_at':self.clock.isoformat(),
                                       'offloaded_at':self.clock.isoformat()})
        self.manifest['cleanup']['performed']=True;C.write(self.mp,self.manifest)
        prior=A.offload_footprint(self.manifest,self.project)
        evidence=A.record_cleanup_defer(self.run,self.project,self.mp,self.result,
                                        pre_worker_footprint=prior,pre_worker_manifest_sha=C.sha(self.mp))
        self.assertIsNotNone(evidence)
        self.assertEqual(evidence['preWorkerOffloadFootprint'],evidence['postWorkerOffloadFootprint'])
        self.manifest['files'][0]['offloaded_at']=self.clock.isoformat();C.write(self.mp,self.manifest)
        self.assertIsNone(A.record_cleanup_defer(self.run,self.project,self.mp,self.result,
                                              pre_worker_footprint=prior))

    def test_historical_done_marker_requires_actual_prior_absence(self):
        old=self.project/'public/source/old.mp4';old.parent.mkdir(parents=True);old.write_bytes(b'present')
        self.manifest['files'].append({'path':'public/source/old.mp4','offloaded_at':self.clock.isoformat()})
        with self.assertRaises(ValueError):A.offload_footprint(self.manifest,self.project)
        self.assertEqual(old.read_bytes(),b'present');self.worker.assert_not_called()

    def test_unknown_incomplete_duplicate_or_sidecarless_backups_cannot_defer(self):
        original=copy.deepcopy(self.manifest)
        mutations=[lambda m:m['parts'][0].update(status='staged',remote_id=None,upload_attempt_at=self.clock.isoformat()),
                   lambda m:m['parts'][1].update(manifest_sidecar=False),
                   lambda m:m['parts'][1].update(remote_id='rawKnown'),
                   lambda m:m['parts'][0].update(index=True)]
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                m=copy.deepcopy(original);mutate(m);C.write(self.mp,m)
                try:defer=A.record_cleanup_defer(self.run,self.project,self.mp,self.result)
                except (ValueError,TypeError):defer=None
                self.assertIsNone(defer)
        self.helper.ctime_reconciliation_plan.assert_not_called()

    def test_malformed_archive_and_deferral_shapes_fail_closed(self):
        original=copy.deepcopy(self.manifest)
        for delta in [{'parts':[None]},{'parts':None},{'files':[None]},{'files':None},{'cleanup':[]}]:
            m=dict(original,**delta);C.write(self.mp,m)
            try:defer=A.record_cleanup_defer(self.run,self.project,self.mp,self.result)
            except (ValueError,TypeError):defer=None
            self.assertIsNone(defer)
        C.write(self.mp,original)
        for record in [[],{'status':'cleanup_deferred','cleanupDeferred':[]}]:
            self.run['archive']=record;self.assertFalse(A.eligible(self.run,self.policy))

    def test_stale_or_changed_private_local_proof_cannot_defer(self):
        for error in ['stale complete readback','changed local bytes','wrong private owner']:
            with self.subTest(error=error):
                self.helper.ctime_reconciliation_plan.side_effect=ValueError(error)
                with self.assertRaises(ValueError):A.record_cleanup_defer(self.run,self.project,self.mp,self.result)

    def test_bound_defer_admits_unchanged_or_ctime_only_for_new_readback(self):
        self.mark_defer()
        for state in ['UNCHANGED','CTIME_ONLY_DRIFT']:
            self.helper.ctime_reconciliation_plan.return_value={'status':state}
            with patch.object(A.shutil,'disk_usage',return_value=SimpleNamespace(free=0)):
                self.assertTrue(A.eligible(self.run,self.policy))
        self.assertEqual(self.helper.ctime_reconciliation_plan.call_args.kwargs,{'require_fresh':False})

    def test_changed_manifest_or_forged_deferral_is_not_readmitted(self):
        evidence=self.mark_defer()
        for delta in [{'reasonCode':'other'},{'guardBusyMeasured':False},{'schemaVersion':2},
                      {'manifestSha256':'0'*64},{'observedAt':'2026-10-09T00:00:00+00:00'}]:
            self.run['archive']['cleanupDeferred']=dict(evidence,**delta)
            self.assertFalse(A.eligible(self.run,self.policy))
        self.run['archive']['cleanupDeferred']=evidence
        self.manifest['changed']=True;C.write(self.mp,self.manifest)
        self.assertFalse(A.eligible(self.run,self.policy))

    def test_ordinary_unchanged_hold_does_not_gain_defer_retry(self):
        self.mark_defer();self.run['archive']['status']='held'
        self.assertFalse(A.eligible(self.run,self.policy))

    def test_busy_preflight_retains_existing_archive_and_starts_no_worker(self):
        before=C.sha(self.mp)
        with patch.object(C,'assert_enabled',return_value={'model':'offline'}),patch.object(C,'runs',return_value=[self.run]):
            result=A.run_archive()
        self.assertEqual(result['status'],'DEFERRED');self.assertEqual(result['reasonCode'],A.GUARD_BUSY_REASON)
        self.assertNotIn('archive',self.run);self.assertEqual(C.sha(self.mp),before)
        self.worker.assert_not_called()

    def test_busy_producer_still_allows_one_raw_intake_tick(self):
        self.mp.unlink()
        with patch.object(C,'assert_enabled',return_value={'model':'offline'}),patch.object(C,'runs',return_value=[self.run]), \
             patch.object(L,'prearchive',return_value={'status':'VERIFIED'}) as intake:
            result=A.run_archive()
        self.assertEqual(result['status'],'VERIFIED');intake.assert_called_once()
        self.busy.assert_not_called();self.worker.assert_not_called();self.assertNotIn('archive',self.run)

    def test_busy_first_retention_candidate_does_not_starve_later_raw_intake(self):
        later_project=self.work/'remotion-auto-later';later_project.mkdir()
        later={'id':'later','status':'PUBLISHED_VERIFIED','projectPath':str(later_project)}
        with patch.object(C,'assert_enabled',return_value={'model':'offline'}), \
             patch.object(C,'runs',return_value=[self.run,later]), \
             patch.object(L,'prearchive',return_value={'status':'VERIFIED'}) as intake:
            result=A.run_archive()
        self.assertEqual(result['status'],'VERIFIED')
        intake.assert_called_once_with(later_project,{'model':'offline'})
        self.worker.assert_not_called();self.assertNotIn('archive',self.run)

    def test_busy_raw_intake_skips_only_stable_holds_without_upload_replay(self):
        projects=[self.work/'remotion-auto-money',self.work/'remotion-auto-dehra']
        for p in projects:p.mkdir()
        candidates=[{'id':p.name,'projectPath':str(p)} for p in projects]
        stable={'status':'HELD','reason':'An unchanged or ambiguous incomplete transfer needs reconciliation; no worker or upload replay'}
        with patch.object(L,'prearchive',side_effect=[stable,{'status':'VERIFIED'}]) as intake:
            self.assertEqual(A.intake_while_cleanup_busy(candidates,{'model':'offline'})['status'],'VERIFIED')
        self.assertEqual(intake.call_count,2);self.worker.assert_not_called()

    def test_busy_guard_after_worker_launch_records_bound_defer(self):
        self.busy.side_effect=[True,False];self.worker.return_value=self.result
        with patch.object(C,'assert_enabled',return_value={'model':'offline'}),patch.object(C,'runs',return_value=[self.run]):
            result=A.run_archive()
        self.assertEqual(result['status'],'cleanup_deferred')
        self.assertEqual(result['cleanupDeferred']['manifestSha256'],C.sha(self.mp))
        self.assertEqual(result['releasedLocalBytes'],0);self.notify.assert_not_called()

    def test_retention_preworker_local_proof_failure_starts_no_worker(self):
        self.busy.return_value=True;self.helper.ctime_reconciliation_plan.side_effect=ValueError('changed pre-worker bytes')
        with patch.object(C,'assert_enabled',return_value={'model':'offline'}),patch.object(C,'runs',return_value=[self.run]):
            result=A.run_archive()
        self.assertEqual(result['status'],'held');self.worker.assert_not_called()

    def test_nonbusy_or_noncanonical_worker_failure_is_an_ordinary_hold(self):
        for reason in ['Quota error',A.GUARD_BUSY_REASON]:
            with self.subTest(reason=reason):
                run=dict(self.run);run.pop('archive',None)
                self.busy.side_effect=None;self.busy.return_value=True;self.worker.return_value=dict(self.result,reason=reason)
                with patch.object(C,'assert_enabled',return_value={'model':'offline'}),patch.object(C,'runs',return_value=[run]):
                    result=A.run_archive()
                self.assertEqual(result['status'],'held');self.assertNotIn('cleanupDeferred',result)
                self.clock+=timedelta(seconds=1)


if __name__=='__main__':unittest.main()
