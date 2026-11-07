"""Offline exact ctime-only recovery tests; no cloud or live media actions."""
from datetime import datetime, timezone, timedelta
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('archive_ctime_tests',Path(__file__).with_name('archive.py'))
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)


class CtimeRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.work=self.root/'work';self.base=self.root/'autopilot/storage'
        self.work.mkdir();self.base.mkdir(parents=True)
        self.project=self.work/'remotion-auto-ctime-test';self.project.mkdir()
        for folder in ('output','publish'):(self.project/folder).mkdir()
        self.video=self.project/'output/reel.mp4';self.video.write_bytes(b'complete reviewed final')
        self.cover=self.project/'output/cover.jpg';self.cover.write_bytes(b'selected cover')
        a.save(self.project/'delivery.json',{'video':'output/reel.mp4','cover':'output/cover.jpg','published':True})
        a.save(self.project/'publish/final-receipt.json',{'status':'PUBLISHED_VERIFIED','verifiedAt':a.now(),'runId':'offline',
            'sha256':a.hashes(self.video)['sha256'],'facebook':'https://www.facebook.com/reel/123','youtube':'https://www.youtube.com/shorts/123'})
        a.save(self.project/'publish/verification.json',{'both_published':True})
        a.save(self.project/'publish/metadata-verification.json',{'status':'PASS'})
        a.save(self.base.parent/'runs/offline/run.json',{'status':'PUBLISHED_VERIFIED','projectPath':str(self.project)})
        self.patcher=patch.multiple(a,WORK=self.work,BASE=self.base,STATE=self.base/'archives');self.patcher.start();self.addCleanup(self.patcher.stop)
        self.manifest={'schema_version':1,'project':str(self.project),'status':'verified','folder_id':a.FOLDER_ID,'owner':a.OWNER,
            'publication':a.publication(self.project),'files':[],'parts':[],
            'format':'Offline verified parts','verified_at':a.now(),
            'cleanup':{'performed':False,'policy':{'retain_final_hours':0,'pressure_offload_enabled':False}}}
        for path in sorted(self.project.rglob('*')):
            if path.is_file():self.manifest['files'].append({'path':str(path.relative_to(self.project)),'signature':a.signature(path),'hashes':a.hashes(path)})
        for index in (1,2):self.manifest['parts'].append({'index':index,'status':'verified','remote_id':'remote-'+str(index),
            'name':'part-'+str(index),'remote_url':'https://drive.google.com/file/d/remote-'+str(index)+'/view',
            'verified_at':a.now(),'verification':'Private identity and size; full streamed SHA256 and MD5 readback',
            'hashes':{'size':1,'sha256':'a'*64,'md5':'b'*32},'staging_path':str(self.root/('absent-'+str(index))),
            'manifest_sidecar':index==2})
        self.mp=a.manifest_path(self.project);a.save(self.mp,self.manifest)
        self.original=self.mp.read_bytes()

    def row(self,name):return next(x for x in self.manifest['files'] if x['path']==name)
    def drift(self,path):os.chmod(path,path.stat().st_mode&0o777)
    def unchanged_manifest(self):self.assertEqual(self.mp.read_bytes(),self.original)

    def test_audited_metadata_and_final_ctime_preserve_original_seals_then_release(self):
        self.drift(self.project/'delivery.json');self.drift(self.video)
        result=a.reconcile_ctime(self.project)
        self.assertEqual(result['changedFiles'],2);self.assertEqual(result['localBytesRemoved'],0);self.assertEqual(result['apiMutations'],0)
        m=a.read(self.mp);audit=a.read(Path(result['auditPath']))
        self.assertEqual(Path(audit['prior_manifest_path']).read_bytes(),self.original)
        self.assertEqual(Path(result['auditPath']).stat().st_mode&0o777,0o600)
        for row in m['files']:
            self.assertEqual(row['signature'],self.row(row['path'])['signature'])
            self.assertEqual(row['hashes'],self.row(row['path'])['hashes'])
        a.unchanged(self.project,m)
        plan=a.release(self.project);self.assertEqual(plan['files'],['output/reel.mp4'])
        done=a.release(self.project,apply=True);self.assertEqual(done['files'],['output/reel.mp4'])
        self.assertFalse(self.video.exists());self.assertTrue(self.cover.exists())
        # Canonical delivery/review changes after final offload supersede only
        # their local ctime overlay, and the immutable audit remains retained.
        self.assertTrue(Path(result['auditPath']).is_file());a.unchanged(self.project,a.read(self.mp),allow_removed=True)

    def test_no_drift_has_no_manifest_or_audit_mutation(self):
        result=a.reconcile_ctime(self.project);self.assertEqual(result['status'],'UNCHANGED')
        self.unchanged_manifest();self.assertFalse((self.mp.parent/'ctime-reconciliations').exists())

    def test_changed_bytes_with_restored_mtime_are_rejected(self):
        path=self.cover;row=self.row('output/cover.jpg')
        raw=path.read_bytes();path.write_bytes(b'X'+raw[1:])
        os.utime(path,ns=(path.stat().st_atime_ns,row['signature']['mtime_ns']))
        with self.assertRaisesRegex(ValueError,'content'):a.reconcile_ctime(self.project)
        self.unchanged_manifest()

    def test_mode_mtime_hardlink_and_replaced_inode_are_rejected(self):
        for kind in ('mode','mtime','hardlink','replace'):
            with self.subTest(kind=kind):
                path=self.project/'output/cover.jpg';row=self.row('output/cover.jpg');old=path.read_bytes()
                if kind=='mode':os.chmod(path,0o400)
                elif kind=='mtime':os.utime(path,ns=(path.stat().st_atime_ns,row['signature']['mtime_ns']+10000))
                elif kind=='hardlink':os.link(path,self.root/'cover-link')
                else:
                    replacement=self.root/'new-cover';replacement.write_bytes(old);os.chmod(replacement,row['signature']['mode']&0o777)
                    os.utime(replacement,ns=(replacement.stat().st_atime_ns,row['signature']['mtime_ns']));os.replace(replacement,path)
                with self.assertRaisesRegex(ValueError,'identity or metadata'):a.reconcile_ctime(self.project)
                self.unchanged_manifest()
                # New isolated fixture for the next subcase.
                if kind!='replace':
                    if kind=='hardlink':(self.root/'cover-link').unlink()
                    os.chmod(path,row['signature']['mode']&0o777);os.utime(path,ns=(path.stat().st_atime_ns,row['signature']['mtime_ns']))
                    self.row('output/cover.jpg')['signature']=a.signature(path);a.save(self.mp,self.manifest);self.original=self.mp.read_bytes()

    def test_stale_future_missing_and_incomplete_remote_proof_are_rejected(self):
        self.drift(self.video)
        for kind in ('stale','future','remote_id','method','sidecar','owner'):
            with self.subTest(kind=kind):
                m=json.loads(self.original)
                if kind=='stale':m['parts'][0]['verified_at']=(datetime.now(timezone.utc)-timedelta(minutes=31)).isoformat()
                elif kind=='future':m['parts'][0]['verified_at']=(datetime.now(timezone.utc)+timedelta(minutes=1)).isoformat()
                elif kind=='remote_id':m['parts'][0]['remote_id']=''
                elif kind=='method':m['parts'][0]['verification']='size only'
                elif kind=='sidecar':m['parts'][-1]['manifest_sidecar']=False
                else:m['owner']='another-owner@example.test'
                a.save(self.mp,m);before=self.mp.read_bytes()
                with self.assertRaises(ValueError):a.reconcile_ctime(self.project)
                self.assertEqual(self.mp.read_bytes(),before)

    def test_busy_canonical_lock_and_unheld_external_archive_flag_rejected(self):
        self.drift(self.video)
        with self.assertRaisesRegex(ValueError,'not held'):a.reconcile_ctime(self.project,archive_lock_held=True)
        for name in ('producer','publisher','archive','maintenance'):
            with self.subTest(name=name):
                path=self.base.parent/'state'/(name+'.lock');path.parent.mkdir(exist_ok=True)
                with path.open('a+') as held:
                    fcntl.flock(held,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    with self.assertRaisesRegex(ValueError,'busy'):a.reconcile_ctime(self.project)
                    self.unchanged_manifest()

    def test_actual_parent_archive_lock_is_supported_without_releasing_it(self):
        self.drift(self.video);path=self.base.parent/'state/archive.lock';path.parent.mkdir(exist_ok=True)
        with path.open('a+') as held:
            fcntl.flock(held,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.assertEqual(a.reconcile_ctime(self.project,archive_lock_held=True)['changedFiles'],1)
            with path.open('a+') as probe:
                with self.assertRaises(BlockingIOError):fcntl.flock(probe,fcntl.LOCK_EX|fcntl.LOCK_NB)

    def test_existing_writer_prevents_audit_commit(self):
        self.drift(self.video)
        with self.video.open('r+b'):
            with self.assertRaisesRegex(ValueError,'lease'):a.reconcile_ctime(self.project)
        self.unchanged_manifest();self.assertFalse((self.mp.parent/'ctime-reconciliations').exists())

    def test_audit_tamper_and_override_content_metadata_are_rejected(self):
        self.drift(self.video);result=a.reconcile_ctime(self.project);m=a.read(self.mp)
        row=next(x for x in m['files'] if x['path']=='output/reel.mp4')
        for kind in ('mode','hashes','audit'):
            with self.subTest(kind=kind):
                changed=json.loads(json.dumps(row))
                if kind=='mode':changed['ctime_reconciled_local']['signature']['mode']^=0o100
                elif kind=='hashes':changed['ctime_reconciled_local']['hashes']['sha256']='0'*64
                else:changed['ctime_reconciled_local']['audit_sha256']='0'*64
                with self.assertRaises(ValueError):a.expected_local(changed)
        Path(result['auditPath']).write_text('{}')
        with self.assertRaisesRegex(ValueError,'audit changed'):a.unchanged(self.project,m)

    def test_second_legitimate_ctime_change_appends_history_keeps_prior_audit(self):
        self.drift(self.video);first=a.reconcile_ctime(self.project);first_bytes=Path(first['auditPath']).read_bytes()
        self.drift(self.video);second=a.reconcile_ctime(self.project)
        self.assertEqual(len(a.read(self.mp)['ctime_reconciliation_history']),2)
        self.assertEqual(Path(first['auditPath']).read_bytes(),first_bytes)
        self.assertNotEqual(first['auditPath'],second['auditPath'])
        a.unchanged(self.project,a.read(self.mp))


if __name__=='__main__':unittest.main()
