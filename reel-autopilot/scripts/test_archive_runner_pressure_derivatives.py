"""Offline tests for bounded derived offload; no services, Drive or real media."""
import contextlib
import copy
from datetime import datetime, timedelta, timezone
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
import control as C
import archive_runner as R
spec=importlib.util.spec_from_file_location('derived_archive_fixture',Path(__file__).resolve().parents[1]/'storage/archive.py')
X=importlib.util.module_from_spec(spec);spec.loader.exec_module(X)


class DerivedPressureTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.work=Path(self.temp.name);self.root=self.work/'autopilot';self.root.mkdir()
        self.project=self.work/'remotion-auto-pressure';self.project.mkdir()
        self.stack=contextlib.ExitStack();self.addCleanup(self.stack.close)
        for obj,name,value in [(C,'ROOT',self.root),(C,'WORK',self.work),(X,'WORK',self.work),
                (X,'BASE',self.root/'storage'),(X,'STATE',self.root/'storage/archives'),(X,'POLICY_PATH',self.root/'storage/policy.json')]:
            self.stack.enter_context(patch.object(obj,name,value))
        self.stack.enter_context(patch.object(C,'module',return_value=X))
        self.stack.enter_context(patch.object(R.shutil,'disk_usage',return_value=type('Disk',(),{'free':2*1024**3})()))
        self.c={'enabled':True,'archiveDerivedPressureOffloadEnabled':True}
        C.write(self.root/'config/settings.json',self.c)
        C.write(self.root/'config/authorization.json',{'authorized':True,'autonomousPublishing':True,
            'facebookSchedulingAllowed':False,'directFallbackAllowed':False})
        C.write(self.root/'storage/library-config.json',{'enabled':True,'authorized':True,'workspace':str(self.work),
            'user_instruction':R.DRIVE_STORAGE_OWNER_INSTRUCTION})
        self.policy={'retain_final_hours':48,'pressure_offload_enabled':True,'pressure_below_free_bytes':3*1024**3,
            'require_both_platform_publication_verified':True,'require_full_fresh_archive_readback':True,
            'skip_hardlinked_files':True,'preserve_cover_and_light_evidence':True,
            'pressurePolicyOwnerInstruction':R.DERIVED_PRESSURE_OWNER_INSTRUCTION}
        C.write(self.root/'storage/policy.json',self.policy)
        C.write(self.root/'config/facebook-stories-authorization.json',{'authorized':True,'requiredExitIp':'23.27.60.34'})
        self.run={'id':'pressure','status':'PUBLISHED_VERIFIED','projectPath':str(self.project),'producerPhaseActive':False}
        C.write(self.root/'runs/pressure/run.json',self.run)
        self.write('output/reel.mp4',b'video')
        for name in ['qa/contact.jpg','qa/opening.jpg','qa/middle.jpg','qa/ending.jpg','output/cover.jpg']:
            self.write(name,b'fixture-image'*30000)
        final_sha=C.sha(self.project/'output/reel.mp4');self.final_sha=final_sha
        C.write(self.project/'delivery.json',{'video':'output/reel.mp4','cover':'output/cover.jpg','published':True})
        C.write(self.project/'publish/final-receipt.json',{'status':'PUBLISHED_VERIFIED','runId':'pressure','sha256':final_sha,
            'verifiedAt':X.now(),'facebook':'https://www.facebook.com/reel/123/','youtube':'https://www.youtube.com/shorts/abc'})
        C.write(self.project/'publish/verification.json',{'both_published':True})
        C.write(self.project/'publish/metadata-verification.json',{'status':'PASS'})
        artifacts=[{'file':name,'role':role,'actuallyOpened':True,'videoSha256':final_sha,'sha256':C.sha(self.project/name)}
            for name,role in [('qa/contact.jpg','contact_sheet'),('qa/opening.jpg','opening'),('qa/middle.jpg','middle'),('qa/ending.jpg','ending'),('output/cover.jpg','cover')]]
        C.write(self.project/'qa/visual-review.json',{'status':'PASS','videoSha256':final_sha,'artifactReviews':artifacts,
            'inspectedFullSize':[x['file']for x in artifacts],'contactSheet':'qa/contact.jpg'})
        C.write(self.project/'qa/cover-selection.json',{'file':'output/cover.jpg','videoSha256':final_sha,
            'sha256':C.sha(self.project/'output/cover.jpg'),'visuallyReviewed':True})
        self.story={'status':'PUBLISHED_VERIFIED','success':True,'completeCoverage':True,'runId':'pressure','sha256':final_sha,
            'uploadRoute':{'country':'US','ip':'23.27.60.34','expected_ip_matched':True}}
        C.write(self.root/'runs/pressure/facebook-stories/receipt.json',self.story)
        for name in ['qa/unselected.png','qa/history-first/large.png','research/motion.png','output/reel-first.mp4',
                'qa/history-lossless/versions.tar.zst','public/source/source.mp4','qa/ledger.json','src/Composition.tsx']:
            self.write(name,b'x'*(R.DERIVED_PRESSURE_MIN_BYTES+100))
        self.mp=X.manifest_path(self.project)
        self.reseal()

    def write(self,name,content):
        path=self.project/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(content)
        return path

    def reseal(self):
        files,excluded=X.collect(self.project)
        part=lambda i,sidecar:{'index':i,'status':'verified','remote_id':'fixture'+str(i),'name':'fixture-part'+str(i),
            'remote_url':'https://drive.google.com/file/d/fixture'+str(i)+'/view','hashes':{'size':1,'sha256':'0'*64,'md5':'0'*32},
            'verified_at':X.now(),'verification':'Private identity and size; full streamed SHA256 and MD5 readback','manifest_sidecar':sidecar}
        self.m={'status':'verified','project':str(self.project),'folder_id':X.FOLDER_ID,'owner':X.OWNER,
            'parts':[part(1,False),part(2,True)],'files':files,'excluded':excluded,'publication':X.publication(self.project),
            'cleanup':{'policy':self.policy,'performed':False},'format':'Offline fixture TAR restoration','verified_at':X.now()}
        C.write(self.mp,self.m)

    def plan(self,**kwargs):return R.derived_pressure_plan(self.run,self.project,self.m,self.c,**kwargs)

    def test_selects_only_manifest_covered_derived_members(self):
        paths={r['path']for r in self.plan()['files']}
        self.assertEqual(paths,{'qa/unselected.png','qa/history-first/large.png','research/motion.png',
            'output/reel-first.mp4','qa/history-lossless/versions.tar.zst'})
        self.assertNotIn('public/source/source.mp4',paths)
        self.assertNotIn('qa/ledger.json',paths)
        self.assertNotIn('src/Composition.tsx',paths)

    def test_never_selects_current_cover_or_actually_inspected_final_images(self):
        plan=self.plan();selected={r['path']for r in plan['files']}
        for path in plan['retainedImagePaths']:self.assertNotIn(path,selected)

    def test_opt_in_disabled_has_no_evidence_or_deletion(self):
        self.assertEqual(R.release_derived_pressure(self.run,self.project,{},apply=True)['status'],'DISABLED')
        self.assertFalse((self.mp.parent/'derived-pressure-offloads').exists())

    def test_live_flag_and_owner_storage_authority_required(self):
        for relative,value in [('config/settings.json',{'enabled':True}),('storage/library-config.json',{'authorized':False})]:
            original=C.read(self.root/relative);C.write(self.root/relative,value)
            with self.assertRaises(ValueError):self.plan()
            C.write(self.root/relative,original)

    def test_no_pressure_selects_nothing(self):
        result=self.plan(free_bytes=3*1024**3)
        self.assertEqual(result['status'],'NO_PRESSURE');self.assertEqual(result['files'],[])

    def test_unpublished_or_active_project_is_never_eligible(self):
        for change in [{'status':'READY'},{'producerPhaseActive':True},{'projectPath':str(self.work/'other')}]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                R.derived_pressure_plan(dict(self.run,**change),self.project,self.m,self.c)

    def test_unverified_archive_or_wrong_private_owner_refuses(self):
        for change in [{'status':'staged'},{'owner':'another@example.test'},{'folder_id':'another'}]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                R.derived_pressure_plan(self.run,self.project,dict(self.m,**change),self.c)

    def test_story_coverage_and_exact_us_route_required(self):
        for change in [{'status':'HELD'},{'success':False},{'completeCoverage':False},{'sha256':'0'*64},
                {'uploadRoute':dict(self.story['uploadRoute'],country='GB')},{'uploadRoute':dict(self.story['uploadRoute'],ip='1.2.3.4')}]:
            C.write(self.root/'runs/pressure/facebook-stories/receipt.json',dict(self.story,**change))
            with self.subTest(change=change),self.assertRaises(ValueError):self.plan()

    def test_stale_readback_never_unlinks_even_when_plan_due(self):
        for p in self.m['parts']:p['verified_at']=(datetime.now(timezone.utc)-timedelta(hours=1)).isoformat()
        C.write(self.mp,self.m)
        self.assertTrue(self.plan()['files'])
        with self.assertRaises(ValueError):R.release_derived_pressure(self.run,self.project,self.c,apply=True)
        self.assertTrue((self.project/'qa/unselected.png').exists())
        self.assertFalse((self.mp.parent/'derived-pressure-offloads').exists())

    def test_changed_member_never_unlinks(self):
        self.write('qa/unselected.png',b'changed')
        with self.assertRaises(ValueError):R.release_derived_pressure(self.run,self.project,self.c,apply=True)
        self.assertTrue((self.project/'qa/unselected.png').exists())

    def test_hardlinked_members_are_protected(self):
        os.link(self.project/'qa/unselected.png',self.project/'qa/duplicate.png');self.reseal()
        paths={r['path']for r in self.plan()['files']}
        self.assertNotIn('qa/unselected.png',paths);self.assertNotIn('qa/duplicate.png',paths)

    def test_pinned_input_is_protected(self):
        path=self.project/'qa/unselected.png'
        C.write(self.root/'state/retained-production-inputs.json',{'schemaVersion':1,'authorized':True,
            'sources':[{'path':str(path),'sha256':C.sha(path)}]})
        self.assertNotIn('qa/unselected.png',{r['path']for r in self.plan()['files']})

    def test_bound_maximum_is_enforced_without_large_fixture_allocation(self):
        m=copy.deepcopy(self.m)
        for row in m['files']:
            if row['path']=='qa/unselected.png':row['hashes']['size']=R.DERIVED_PRESSURE_MAX_BYTES+1
        result=R.derived_pressure_plan(self.run,self.project,m,self.c)
        self.assertLessEqual(result['bytes'],R.DERIVED_PRESSURE_MAX_BYTES)
        self.assertNotIn('qa/unselected.png',{r['path']for r in result['files']})

    def test_apply_retains_metadata_and_light_images_and_records_exact_restore_proof(self):
        protected={p:C.sha(self.project/p)for p in ['delivery.json','publish/final-receipt.json','qa/visual-review.json',
            'qa/cover-selection.json','qa/ledger.json','src/Composition.tsx','output/cover.jpg','qa/contact.jpg','qa/opening.jpg','qa/middle.jpg','qa/ending.jpg']}
        result=R.release_derived_pressure(self.run,self.project,self.c,apply=True)
        self.assertEqual(result['status'],'VERIFIED_DERIVED_PRESSURE_OFFLOADED')
        self.assertEqual(len(result['files']),5)
        self.assertGreater(result['releasedLocalBytes'],0)
        self.assertEqual(result['remoteUploadsStarted'],0);self.assertEqual(result['socialApiMutations'],0)
        self.assertEqual({p:C.sha(self.project/p)for p in protected},protected)
        for name in result['files']:self.assertFalse((self.project/name).exists())
        after=C.read(self.mp)
        self.assertEqual(after['publication'],self.m['publication'])
        self.assertEqual(after['parts'],self.m['parts'])
        for row in after['files']:
            if row['path']in result['files']:
                self.assertIn('offloaded_at',row);self.assertEqual(row['derived_pressure_audit_sha256'],result['auditSha256'])
        audit=Path(result['auditPath']);receipt=Path(result['receiptPath'])
        self.assertEqual(audit.stat().st_mode&0o777,0o600);self.assertEqual(receipt.stat().st_mode&0o777,0o600)
        self.assertEqual(C.sha(audit),result['auditSha256']);self.assertEqual(C.sha(receipt),result['receiptSha256'])
        snapshot=Path(C.read(audit)['priorManifestPath'])
        self.assertEqual(C.sha(snapshot),C.read(audit)['priorManifestSha256'])
        self.assertFalse(C.read(audit)['independentReviewClaimed'])
        self.assertEqual(C.read(self.project/'ARCHIVE.json')['restoration'],self.m['format'])
        second=R.release_derived_pressure(self.run,self.project,self.c,apply=True)
        self.assertEqual(second['releasedLocalBytes'],0)

    def test_complete_archive_can_return_only_for_its_own_remaining_bounded_derivatives(self):
        run=dict(self.run,archive={'status':'complete'})
        self.assertTrue(R.eligible(run,self.policy,self.c))
        self.assertFalse(R.eligible(run,self.policy,{}))

    def legacy_fixture(self,*,missing_cover_fields=False):
        visual=C.read(self.project/'qa/visual-review.json')
        original=copy.deepcopy(visual['artifactReviews'])
        # Historical producer rows really omitted these fields; do not add
        # current actual-view claims while reconciling storage retention.
        visual.pop('inspectedFullSize',None)
        for row in visual['artifactReviews']:
            row.pop('actuallyOpened');row.pop('videoSha256');row['role']='current_export_visual'
        extra={'file':'qa/unselected.png','sha256':C.sha(self.project/'qa/unselected.png'),
            'role':'supplemental_prior_image','observations':'Existing historical fixture observation; no new tool view asserted.'}
        for row in original:
            row.pop('actuallyOpened');row.pop('videoSha256');row['observations']='Existing historical fixture observation; no new tool view asserted.'
        original.append(extra)
        prior={'schemaVersion':1,'status':'PASS','videoSha256':self.final_sha,'unresolvedIssues':[],
            'reviewer':{'role':'independent_codex_reviewer','runId':'pressure-prior'},'artifactReviews':original}
        C.write(self.project/'qa/visual-review.json',visual);C.write(self.project/'qa/production-review.json',prior)
        if missing_cover_fields:
            selected=C.read(self.project/'qa/cover-selection.json');selected.pop('file');selected.pop('videoSha256')
            C.write(self.project/'qa/cover-selection.json',selected)
        self.reseal()
        return prior

    def test_legacy_retention_preserves_every_producer_and_existing_current_review_image(self):
        prior=self.legacy_fixture(missing_cover_fields=True)
        before=C.sha(self.project/'qa/production-review.json')
        plan=self.plan();selected={r['path']for r in plan['files']}
        for row in prior['artifactReviews']:self.assertNotIn(row['file'],selected)
        self.assertIn('qa/history-first/large.png',selected)
        self.assertEqual(C.sha(self.project/'qa/production-review.json'),before)
        self.assertNotIn('actuallyOpened',C.read(self.project/'qa/visual-review.json')['artifactReviews'][0])

    def test_legacy_inspected_records_retain_all_hash_bound_paths_without_new_view_claims(self):
        prior=self.legacy_fixture(missing_cover_fields=True)
        visual=C.read(self.project/'qa/visual-review.json')
        visual.pop('artifactReviews');visual['inspectedFullSize']=prior['artifactReviews']
        C.write(self.project/'qa/visual-review.json',visual);self.reseal()
        before=C.sha(self.project/'qa/visual-review.json');plan=self.plan()
        for row in prior['artifactReviews']:
            self.assertIn(row['file'],plan['retainedImagePaths'])
            self.assertNotIn(row['file'],{r['path']for r in plan['files']})
        self.assertEqual(C.sha(self.project/'qa/visual-review.json'),before)
        self.assertNotIn('actuallyOpened',C.read(self.project/'qa/visual-review.json')['inspectedFullSize'][0])

    def test_legacy_inspected_records_reject_changed_hash_video_or_malformed_path(self):
        prior=self.legacy_fixture()
        original=C.read(self.project/'qa/visual-review.json')
        for change in [{'sha256':'0'*64},{'videoSha256':'0'*64},{'file':None}]:
            visual=copy.deepcopy(original)
            visual['inspectedFullSize']=[dict(prior['artifactReviews'][0],**change)]
            C.write(self.project/'qa/visual-review.json',visual)
            with self.subTest(change=change),self.assertRaises(ValueError):self.plan()

    def test_legacy_storage_fallback_does_not_accept_blocked_stale_or_fabricated_reviewer(self):
        original=self.legacy_fixture()
        for change in [{'status':'BLOCKED'},{'videoSha256':'0'*64},{'unresolvedIssues':['held']},
                {'reviewer':{'role':'producer'}}]:
            C.write(self.project/'qa/production-review.json',dict(original,**change))
            with self.subTest(change=change),self.assertRaises(ValueError):self.plan()

    def test_legacy_storage_fallback_rejects_missing_role_or_changed_image_binding(self):
        original=self.legacy_fixture()
        for change in ['missing_role','changed_hash']:
            prior=copy.deepcopy(original)
            if change=='missing_role':prior['artifactReviews'][0]['role']='other'
            else:prior['artifactReviews'][0]['sha256']='0'*64
            C.write(self.project/'qa/production-review.json',prior)
            with self.subTest(change=change),self.assertRaises(ValueError):self.plan()

    def test_old_cover_without_file_or_video_needs_existing_current_cover_artifact(self):
        original=self.legacy_fixture(missing_cover_fields=True)
        original['artifactReviews'][4]['file']='qa/contact.jpg';original['artifactReviews'][4]['sha256']=C.sha(self.project/'qa/contact.jpg')
        C.write(self.project/'qa/production-review.json',original)
        with self.assertRaises(ValueError):self.plan()

    def test_busy_guard_blocks_offload_before_an_audit_or_remove(self):
        with C.lock('producer')as acquired:
            self.assertTrue(acquired)
            with self.assertRaises(ValueError):R.release_derived_pressure(self.run,self.project,self.c,apply=True)
        self.assertTrue((self.project/'qa/unselected.png').exists())
        self.assertFalse((self.mp.parent/'derived-pressure-offloads').exists())

    def priority_run(self,name,extra_bytes):
        project=self.work/('remotion-auto-'+name)
        shutil.copytree(self.project,project)
        extra=project/'qa/priority-extra.png';extra.write_bytes(b'z'*extra_bytes)
        run=dict(self.run,id=name,projectPath=str(project),archive={'status':'complete'})
        C.write(self.root/'runs'/name/'run.json',run)
        receipt=C.read(project/'publish/final-receipt.json');receipt['runId']=name
        C.write(project/'publish/final-receipt.json',receipt)
        C.write(self.root/'runs'/name/'facebook-stories/receipt.json',dict(self.story,runId=name))
        m=copy.deepcopy(self.m);m['project']=str(project);m['publication']=X.publication(project)
        m['files'],m['excluded']=X.collect(project)
        C.write(X.manifest_path(project),m)
        return run

    def test_pressure_priority_uses_positive_bound_bytes_and_preserves_initial_fallback_order(self):
        small=self.priority_run('small',R.DERIVED_PRESSURE_MIN_BYTES)
        large=self.priority_run('large',2*R.DERIVED_PRESSURE_MIN_BYTES)
        initial_project=self.work/'remotion-auto-initial';initial_project.mkdir()
        initial=dict(self.run,id='initial',projectPath=str(initial_project));initial.pop('archive',None)
        self.assertTrue(R.eligible(initial,self.policy,self.c))
        original=[small,initial,large]
        before=copy.deepcopy(original)
        result=R.pressure_prioritized_candidates(original,self.policy,self.c)
        self.assertEqual([r['id']for r in result],['large','small','initial'])
        self.assertEqual(original,before)
        self.assertEqual(R.pressure_prioritized_candidates([initial],self.policy,self.c),[initial])

    def test_pressure_priority_disabled_or_no_pressure_keeps_historical_order(self):
        small=self.priority_run('small',R.DERIVED_PRESSURE_MIN_BYTES)
        large=self.priority_run('large',2*R.DERIVED_PRESSURE_MIN_BYTES);original=[small,large]
        self.assertEqual(R.pressure_prioritized_candidates(original,self.policy,{}),original)
        self.assertEqual(R.pressure_prioritized_candidates(original,dict(self.policy,pressure_offload_enabled=False),self.c),original)
        with patch.object(R.shutil,'disk_usage',return_value=type('Disk',(),{'free':3*1024**3})()):
            self.assertEqual(R.pressure_prioritized_candidates(original,self.policy,self.c),original)

    def test_pressure_priority_retains_a_hold_without_promoting_or_revalidating_it(self):
        held=self.priority_run('held',3*R.DERIVED_PRESSURE_MIN_BYTES)
        valid=self.priority_run('valid',R.DERIVED_PRESSURE_MIN_BYTES)
        receipt=self.root/'runs/held/facebook-stories/receipt.json'
        C.write(receipt,dict(C.read(receipt),completeCoverage=False))
        before=copy.deepcopy(held)
        self.assertFalse(R.eligible(held,self.policy,self.c))
        ordered=R.pressure_prioritized_candidates([held,valid],self.policy,self.c)
        self.assertEqual([r['id']for r in ordered],['valid','held'])
        self.assertEqual(held,before)

    def test_busy_priority_does_not_start_worker_and_preserves_later_initial_intake(self):
        large=self.priority_run('large',2*R.DERIVED_PRESSURE_MIN_BYTES)
        initial_project=self.work/'remotion-auto-initial';initial_project.mkdir()
        initial=dict(self.run,id='initial',projectPath=str(initial_project));initial.pop('archive',None)
        with patch.object(C,'assert_enabled',return_value=self.c),patch.object(C,'runs',return_value=[initial,large]), \
                patch.object(R.L,'cleanup_available',return_value=False), \
                patch.object(R.L,'prearchive',return_value={'status':'VERIFIED'})as intake, \
                patch.object(C,'worker')as worker:
            result=R.run_archive()
        self.assertEqual(result['status'],'VERIFIED')
        intake.assert_called_once_with(initial_project,self.c);worker.assert_not_called()


if __name__=='__main__':unittest.main()
