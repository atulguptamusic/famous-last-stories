from datetime import datetime,timezone,timedelta
import errno
import fcntl
import importlib.util
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tarfile
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('archive',Path(__file__).with_name('archive.py'))
archive=importlib.util.module_from_spec(spec);spec.loader.exec_module(archive)


class ArchiveTests(unittest.TestCase):
    def publication_fixture(self,root,relative=True):
        work=root/'work';base=root/'autopilot/storage';work.mkdir();base.mkdir(parents=True)
        project=work/'remotion-auto-publication-paths';project.mkdir()
        for folder in ['output','publish']:(project/folder).mkdir()
        video=project/'output/final.mp4';cover=project/'output/cover.jpg'
        video.write_bytes(b'approved final reel');cover.write_bytes(b'approved selected cover')
        delivery={'video':'output/final.mp4' if relative else str(video),
                  'cover':'output/cover.jpg' if relative else str(cover),'published':True}
        archive.save(project/'delivery.json',delivery)
        rid='20261004T090000Z'
        archive.save(project/'publish/final-receipt.json',{'status':'PUBLISHED_VERIFIED','verifiedAt':archive.now(),
            'runId':rid,'sha256':archive.hashes(video)['sha256'],
            'facebook':'https://www.facebook.com/reel/123','youtube':'https://www.youtube.com/shorts/test'})
        archive.save(project/'publish/verification.json',{'both_published':True})
        archive.save(project/'publish/metadata-verification.json',{'status':'PASS'})
        archive.save(base.parent/'runs'/rid/'run.json',{'projectPath':str(project),'status':'PUBLISHED_VERIFIED'})
        return work,base,project,delivery

    def test_publication_project_relative_assets_ignore_foreign_working_directory(self):
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);work,base,project,_=self.publication_fixture(root)
            foreign=root/'unrelated';foreign.mkdir();original=Path.cwd()
            try:
                os.chdir(foreign)
                with patch.multiple(archive,WORK=work,BASE=base):
                    result=archive.publication(project)
                self.assertEqual(result['video'],'output/final.mp4')
                self.assertEqual(result['cover'],'output/cover.jpg')
                self.assertEqual(result['video_sha256'],archive.hashes(project/'output/final.mp4')['sha256'])
            finally:os.chdir(original)

    def test_publication_absolute_local_assets_remain_compatible(self):
        with tempfile.TemporaryDirectory()as folder:
            work,base,project,_=self.publication_fixture(Path(folder),relative=False)
            with patch.multiple(archive,WORK=work,BASE=base):
                result=archive.publication(project)
            self.assertEqual((result['video'],result['cover']),('output/final.mp4','output/cover.jpg'))

    def test_publication_rejects_traversal_and_external_assets_for_both_keys(self):
        for key in ['video','cover']:
            for kind in ['relative_traversal','absolute_traversal','external']:
                with self.subTest(key=key,kind=kind),tempfile.TemporaryDirectory()as folder:
                    root=Path(folder);work,base,project,delivery=self.publication_fixture(root)
                    external=work/'external';external.mkdir();asset=external/'asset'
                    asset.write_bytes(b'approved final reel' if key=='video' else b'approved selected cover')
                    delivery[key]={'relative_traversal':'../external/asset',
                                   'absolute_traversal':str(project/'..'/'external/asset'),
                                   'external':str(asset)}[kind]
                    archive.save(project/'delivery.json',delivery)
                    with patch.multiple(archive,WORK=work,BASE=base),self.assertRaises(ValueError):
                        archive.publication(project)

    def test_publication_rejects_symlink_files_and_parent_directories(self):
        for key in ['video','cover']:
            for kind in ['file','parent','broken']:
                with self.subTest(key=key,kind=kind),tempfile.TemporaryDirectory()as folder:
                    root=Path(folder);work,base,project,delivery=self.publication_fixture(root)
                    source=project/('output/final.mp4' if key=='video' else 'output/cover.jpg')
                    if kind=='parent':
                        (project/'linked-output').symlink_to(project/'output',target_is_directory=True)
                        delivery[key]='linked-output/'+source.name
                    else:
                        link=project/('linked-'+source.name)
                        link.symlink_to(source if kind=='file' else project/'missing-file')
                        delivery[key]=link.name
                    archive.save(project/'delivery.json',delivery)
                    with patch.multiple(archive,WORK=work,BASE=base),self.assertRaises(ValueError):
                        archive.publication(project,allow_offloaded=True)

    def test_publication_offloaded_relative_video_preserves_verified_evidence(self):
        with tempfile.TemporaryDirectory()as folder:
            work,base,project,_=self.publication_fixture(Path(folder))
            with patch.multiple(archive,WORK=work,BASE=base):
                original=archive.publication(project)
                (project/'output/final.mp4').unlink()
                with self.assertRaises((ValueError,FileNotFoundError)):archive.publication(project)
                self.assertEqual(archive.publication(project,allow_offloaded=True),original)
                # Offloading skips only local video bytes, never remote publication evidence.
                archive.save(project/'publish/metadata-verification.json',{'status':'HELD'})
                with self.assertRaises(ValueError):archive.publication(project,allow_offloaded=True)

    def test_pending_story_keeps_final_under_pressure_but_offloads_sources(self):
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);base=root/'storage';base.mkdir()
            rid='20261003T140305Z';when=archive.now()
            config={'authorized':True,'enabled':True,'existingRunIds':[rid],'futureReels':True,
                    'enabledAt':when,'requiredExitIp':'23.27.60.34'}
            archive.save(root/'config/facebook-stories-authorization.json',config)
            row=lambda path:{'path':path,'signature':{'nlink':1},'hashes':{'size':2*archive.MIB}}
            final=row('output/reel.mp4');source=row('source/clip.mp4')
            m={'publication':{'published_at':when,'run_id':rid,'video_sha256':'approved',
                               'video':final['path'],'cover':'output/cover.jpg'},'files':[final,source],
               'cleanup':{'policy':{'retain_final_hours':48,'pressure_offload_enabled':True,'pressure_below_free_bytes':2*1024**3}}}
            with patch.object(archive,'BASE',base):
                self.assertEqual(archive.cleanup_candidates(m,free_bytes=1),[source])
                receipt={'status':'HELD','success':False,'runId':rid,'sha256':'approved'}
                path=root/'runs'/rid/'facebook-stories/receipt.json';archive.save(path,receipt)
                self.assertEqual(archive.cleanup_candidates(m,free_bytes=1),[source],'Unresolved Story hold retains its source video')
                receipt.update(status='PUBLISHED_VERIFIED',success=True,uploadRoute={'country':'US','ip':'23.27.60.34','expected_ip_matched':True})
                archive.save(path,receipt)
                self.assertEqual(archive.cleanup_candidates(m,free_bytes=1),[final,source])
                receipt['sha256']='different';archive.save(path,receipt)
                self.assertEqual(archive.cleanup_candidates(m,free_bytes=1),[source])

    def test_story_retention_only_scoped_and_unreadable_state_fails_closed(self):
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);base=root/'storage';base.mkdir();rid='20261003T140305Z'
            config={'authorized':True,'enabled':False,'existingRunIds':[],'futureReels':True,
                    'enabledAt':'2026-10-03T18:10:00+00:00','requiredExitIp':'23.27.60.34'}
            archive.save(root/'config/facebook-stories-authorization.json',config)
            m={'publication':{'run_id':rid,'published_at':'2026-10-03T18:00:00+00:00','video_sha256':'approved'}}
            with patch.object(archive,'BASE',base):
                self.assertFalse(archive.pending_story_requires_final(m),'Old unrequested publications are untouched')
                m['publication']['published_at']='2026-10-03T18:11:00+00:00'
                self.assertTrue(archive.pending_story_requires_final(m),'Pausing Story delivery does not discard pending media')
                path=root/'runs'/rid/'facebook-stories/receipt.json';path.parent.mkdir(parents=True);path.write_text('{interrupted')
                self.assertTrue(archive.pending_story_requires_final(m))
                config['authorized']=False;archive.save(root/'config/facebook-stories-authorization.json',config)
                self.assertFalse(archive.pending_story_requires_final(m))

    def request_nonblocking_writer(self,path):
        result=subprocess.run([sys.executable,'-c',
            'import errno,os,sys\n'
            'try:\n fd=os.open(sys.argv[1],os.O_WRONLY|os.O_NONBLOCK)\n'
            'except OSError as e:\n sys.exit(0 if e.errno in (errno.EAGAIN,errno.EWOULDBLOCK) else 2)\n'
            'else:\n os.close(fd)\n sys.exit(3)\n',str(path)],capture_output=True,timeout=5)
        self.assertEqual(result.returncode,0,'Kernel must reject a conflicting nonblocking writer')

    def test_read_lease_allows_verified_read_and_unlink_and_restores_handler(self):
        with tempfile.TemporaryDirectory()as folder:
            p=Path(folder)/'media.mp4';p.write_bytes(b'original')
            handler=signal.getsignal(signal.SIGIO)
            with archive.guarded_files([p])as guard:
                guard.check(p)
                self.assertEqual(p.read_bytes(),b'original')
                guard.check(p);p.unlink();guard.check()
            self.assertFalse(p.exists())
            self.assertEqual(signal.getsignal(signal.SIGIO),handler)

    def test_existing_writer_rejects_read_lease_without_removing_original(self):
        with tempfile.TemporaryDirectory()as folder:
            p=Path(folder)/'media.mp4';p.write_bytes(b'original')
            with p.open('ab'):
                with self.assertRaisesRegex(ValueError,'existing writer'):
                    with archive.guarded_files([p]):self.fail('Writer must prevent entering guard')
            self.assertEqual(p.read_bytes(),b'original')

    def test_new_writer_break_request_prevents_guarded_deletion(self):
        with tempfile.TemporaryDirectory()as folder:
            p=Path(folder)/'media.mp4';p.write_bytes(b'original')
            with archive.guarded_files([p])as guard:
                self.request_nonblocking_writer(p)
                with self.assertRaisesRegex(ValueError,'lease'):
                    guard.check(p)
                    p.unlink()
            self.assertEqual(p.read_bytes(),b'original')
            # The failed guard must release its descriptor/lease afterward.
            fd=os.open(p,os.O_WRONLY|os.O_NONBLOCK);os.close(fd)

    def test_candidate_replacement_is_rejected(self):
        with tempfile.TemporaryDirectory()as folder:
            p=Path(folder)/'media.mp4';old=Path(folder)/'original.mp4';p.write_bytes(b'original')
            with archive.guarded_files([p])as guard:
                p.rename(old);p.write_bytes(b'replacement')
                with self.assertRaisesRegex(ValueError,'replaced'):guard.check(p)
            self.assertEqual(old.read_bytes(),b'original');self.assertEqual(p.read_bytes(),b'replacement')

    def test_foreign_owner_and_symlinks_fail_closed(self):
        with tempfile.TemporaryDirectory()as folder:
            p=Path(folder)/'media.mp4';p.write_bytes(b'original')
            link=Path(folder)/'link.mp4';link.symlink_to(p)
            with patch.object(archive.os,'geteuid',return_value=os.geteuid()+1):
                with self.assertRaisesRegex(ValueError,'owned regular files'):
                    with archive.guarded_files([p]):self.fail('Foreign-owned files cannot be leased')
            with self.assertRaisesRegex(ValueError,'owned regular files'):
                with archive.guarded_files([link]):self.fail('Symlink candidate must be rejected')
            self.assertEqual(p.read_bytes(),b'original')

    def test_lost_lease_is_detected_even_without_a_signal(self):
        with tempfile.TemporaryDirectory()as folder:
            p=Path(folder)/'media.mp4';p.write_bytes(b'original')
            with archive.guarded_files([p])as guard:
                fcntl.fcntl(guard.files[p],fcntl.F_SETLEASE,fcntl.F_UNLCK)
                self.assertFalse(guard.break_requested)
                with self.assertRaisesRegex(ValueError,'lease no longer'):
                    guard.check(p)
                    p.unlink()
            self.assertEqual(p.read_bytes(),b'original')

    def test_unsupported_second_lease_releases_first_and_preserves_files(self):
        with tempfile.TemporaryDirectory()as folder:
            paths=[Path(folder)/name for name in ['one.mp4','two.mp4']]
            for p in paths:p.write_bytes(b'original')
            original_fcntl=fcntl.fcntl;acquired=0
            def unsupported_second(fd,operation,*args):
                nonlocal acquired
                if operation==fcntl.F_SETLEASE:
                    acquired+=1
                    if acquired==2:raise OSError(errno.EOPNOTSUPP,'Unsupported filesystem lease')
                return original_fcntl(fd,operation,*args)
            with patch.object(archive.fcntl,'fcntl',side_effect=unsupported_second):
                with self.assertRaisesRegex(ValueError,'lease unavailable'):
                    with archive.guarded_files(paths):self.fail('Unsupported leases must hold cleanup')
            for p in paths:
                self.assertEqual(p.read_bytes(),b'original')
                fd=os.open(p,os.O_WRONLY|os.O_NONBLOCK);os.close(fd)

    def test_old_project_and_symlink_are_never_eligible(self):
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);old=root/'remotion-beatles-old';old.mkdir();actual=root/'remotion-auto-real';actual.mkdir();(root/'remotion-auto-link').symlink_to(actual)
            with patch.object(archive,'WORK',root):
                for p in [old,root/'remotion-auto-link']:
                    with self.assertRaises(ValueError):archive.project_path(p)
                self.assertEqual(archive.project_path(actual),actual)

    def test_split_archive_reconstructs_original_regular_files(self):
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);data=b'archival-footage'*300
            with patch.object(archive,'PART_BYTES',2048):
                writer=archive.SplitWriter(root,'example')
                with tarfile.open(fileobj=writer,mode='w|')as tf:
                    info=tarfile.TarInfo('project/source/clip.mp4');info.size=len(data);tf.addfile(info,io.BytesIO(data))
                writer.close()
            reconstructed=b''.join(p.read_bytes()for p in writer.files)
            with tarfile.open(fileobj=io.BytesIO(reconstructed),mode='r:')as tf:
                self.assertEqual(tf.extractfile('project/source/clip.mp4').read(),data)
                self.assertTrue(all(m.isfile()for m in tf.getmembers()))
            self.assertTrue(all(p.stat().st_size<=2048 for p in writer.files))

    def test_retention_preserves_final_cover_metadata_and_images(self):
        today=datetime.now(timezone.utc)
        def row(path):return {'path':path,'signature':{'nlink':1},'hashes':{'size':2*archive.MIB}}
        m={'publication':{'published_at':(today-timedelta(days=1)).isoformat(),'video':'output/final.mp4','cover':'output/cover.jpg'},'files':[row(x)for x in ['output/final.mp4','output/cover.jpg','source/clip.mp4','qa/premaster.wav','qa/contact.jpg','research/sources.json','scripts/render.py']]}
        self.assertEqual({r['path']for r in archive.cleanup_candidates(m,today)},{'source/clip.mp4','qa/premaster.wav'})
        m['publication']['published_at']=(today-timedelta(days=8)).isoformat()
        self.assertIn('output/final.mp4',{r['path']for r in archive.cleanup_candidates(m,today)})
        self.assertNotIn('output/cover.jpg',{r['path']for r in archive.cleanup_candidates(m,today)})

    def test_full_readback_hash_and_private_owner_are_required(self):
        data=b'archive bytes';part={'remote_id':'id','name':'part','hashes':archive.digest([data])}
        meta={'id':'id','title':'part','parent_ids':[archive.FOLDER_ID],'size':str(len(data)),'shared':False,'permissions':[{'type':'user','role':'owner','emailAddress':archive.OWNER}]}
        archive.check_metadata(meta,part)
        meta['permissions'].append({'type':'anyone','role':'reader'})
        with self.assertRaises(ValueError):archive.check_metadata(meta,part)
        self.assertNotEqual(archive.digest([b'changed bytes']),part['hashes'])

    def test_secret_scan_and_symlink_skip(self):
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);(root/'source').mkdir();(root/'source/clip.mp4').write_bytes(b'clip');(root/'node_modules').symlink_to('/tmp');(root/'.env').write_text('private')
            rows,excluded=archive.collect(root)
            self.assertEqual([r['path']for r in rows],['source/clip.mp4'])
            self.assertEqual(len(excluded),2)
            (root/'oops.json').write_text('{"refresh_token":"abcdefghijklmnopqrstuvwxyz123"}')
            with self.assertRaises(ValueError):archive.collect(root)

    def test_pressure_and_hardlink_policy(self):
        today=datetime.now(timezone.utc)
        final={'path':'output/final.mp4','signature':{'nlink':1},'hashes':{'size':archive.MIB}}
        m={'publication':{'published_at':today.isoformat(),'video':final['path'],'cover':'output/cover.jpg'},'files':[final],'cleanup':{'policy':{'retain_final_hours':48,'pressure_offload_enabled':True,'pressure_below_free_bytes':2*1024**3}}}
        self.assertEqual(archive.cleanup_candidates(m,today,3*1024**3),[])
        self.assertEqual(archive.cleanup_candidates(m,today,1024**3),[final])
        final['signature']['nlink']=2
        self.assertEqual(archive.cleanup_candidates(m,today,1024**3),[])

    def test_verified_repair_media_are_eligible_but_images_and_metadata_remain(self):
        def row(path,size=2*archive.MIB):return {'path':path,'signature':{'nlink':1},'hashes':{'size':size}}
        eligible=['repair/before-caption-fix/output/reel.mp4','repair/first-repair/qa/premaster.wav']
        retained=['repair/before-caption-fix/output/cover.jpg','repair/first-repair/qa/contact.jpg','repair/first-repair/source-ledger.json','repair/first-repair/src/Reel.tsx']
        m={'publication':{'published_at':archive.now(),'video':'output/reel.mp4','cover':'output/cover.jpg'},'files':[row(p)for p in eligible+retained]+[row('repair/tiny.wav',100)]}
        self.assertEqual({r['path']for r in archive.cleanup_candidates(m)},set(eligible))

    def test_mocked_pipeline_backup_verification_and_pressure_offload(self):
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);work=root/'work';base=root/'autopilot/storage';ram=root/'ram'
            work.mkdir();base.mkdir(parents=True);ram.mkdir()
            p=work/'remotion-auto-example-20261003T095156Z';p.mkdir()
            for d in ['output','source','publish']:(p/d).mkdir()
            (p/'output/final.mp4').write_bytes(b'final reel')
            (p/'output/cover.jpg').write_bytes(b'cover')
            (p/'output/review.html').write_text('original local review')
            (p/'source/clip.mp4').write_bytes(b'x'*(2*archive.MIB))
            (p/'source/ledger.json').write_text('{"url":"https://example.com/official-source"}')
            runid='20261003T095156Z';published=archive.now()
            archive.save(p/'delivery.json',{'video':str(p/'output/final.mp4'),'cover':str(p/'output/cover.jpg'),'published':True})
            archive.save(p/'publish/final-receipt.json',{'status':'PUBLISHED_VERIFIED','verifiedAt':published,'runId':runid,'sha256':archive.hashes(p/'output/final.mp4')['sha256'],'facebook':'https://www.facebook.com/reel/123','youtube':'https://www.youtube.com/shorts/test'})
            archive.save(p/'publish/verification.json',{'both_published':True})
            archive.save(p/'publish/metadata-verification.json',{'status':'PASS'})
            archive.save(base.parent/'runs'/runid/'run.json',{'projectPath':str(p),'status':'PUBLISHED_VERIFIED'})
            policy={'retain_final_hours':48,'pressure_offload_enabled':True,'pressure_below_free_bytes':2*1024**3};archive.save(base/'policy.json',policy)
            with patch.multiple(archive,WORK=work,BASE=base,STATE=base/'archives',RAM_ROOT=ram,POLICY_PATH=base/'policy.json'),patch.object(archive.shutil,'disk_usage',return_value=SimpleNamespace(free=3*1024**3)):
                result=archive.prepare(p);self.assertEqual(result['status'],'staged')
                remote={}
                for part in result['parts']:
                    args=archive.begin_upload(p,part['index'])
                    with self.assertRaises(ValueError):archive.begin_upload(p,part['index'])
                    data=Path(args['file_uri']).read_bytes();remote[part['index']]=data
                    rid='remote-'+str(part['index'])
                    archive.record_upload(p,part['index'],{'success':True,'id':rid,'title':part['name'],'parent_id':archive.FOLDER_ID,'url':'https://drive.google.com/file/d/'+rid+'/view?usp=drivesdk'})
                    payload={'metadata':{'id':rid,'title':part['name'],'parent_ids':[archive.FOLDER_ID],'size':str(len(data)),'shared':False,'permissions':[{'type':'user','role':'owner','emailAddress':archive.OWNER}]},'fetch':{'id':rid,'parent_ids':[archive.FOLDER_ID],'file_size_bytes':len(data),'file_uri':{'download_url':'https://test.oaiusercontent.com/mock'}}}
                    with self.assertRaises(ValueError):archive.verify(p,part['index'],payload,chunks=lambda url,maximum:[b'wrong'])
                    self.assertTrue((p/'source/clip.mp4').exists())
                    archive.verify(p,part['index'],payload,chunks=lambda url,maximum,data=data:[data])
                # A verified archive is necessary but insufficient for deletion:
                # existing/new writers and unsupported leases must still stop it.
                source=p/'source/clip.mp4';sealed_hash=archive.hashes(source)
                with source.open('ab'):
                    with self.assertRaisesRegex(ValueError,'existing writer'):archive.release(p,apply=True)
                original_fcntl=fcntl.fcntl
                def unsupported(fd,operation,*args):
                    if operation==fcntl.F_SETLEASE:raise OSError(errno.EOPNOTSUPP,'Unsupported lease')
                    return original_fcntl(fd,operation,*args)
                with patch.object(archive.fcntl,'fcntl',side_effect=unsupported):
                    with self.assertRaisesRegex(ValueError,'lease unavailable'):archive.release(p,apply=True)
                original_unchanged=archive.unchanged
                def request_writer_under_guard(*args,**kwargs):
                    original_unchanged(*args,**kwargs)
                    if archive._LEASE_GUARD_ACTIVE:self.request_nonblocking_writer(source)
                with patch.object(archive,'unchanged',side_effect=request_writer_under_guard):
                    with self.assertRaisesRegex(ValueError,'lease'):archive.release(p,apply=True)
                self.assertEqual(archive.hashes(source),sealed_hash)
                self.assertTrue((p/'output/final.mp4').exists())
                self.assertFalse((p/'ARCHIVE.json').exists())
                self.assertFalse(archive.read(archive.manifest_path(p))['cleanup']['performed'])
                first=archive.release(p,apply=True)
                self.assertEqual(first['files'],['source/clip.mp4'])
                self.assertTrue((p/'output/final.mp4').exists());self.assertTrue((p/'source/ledger.json').exists())
                self.assertFalse(any(ram.iterdir()))
                with patch.object(archive.shutil,'disk_usage',return_value=SimpleNamespace(free=1024**3)):
                    second=archive.release(p,apply=True)
                self.assertEqual(second['files'],['output/final.mp4'])
                self.assertEqual(second['reason'],'disk_pressure_verified_offload')
                self.assertFalse((p/'output/final.mp4').exists());self.assertTrue((p/'output/cover.jpg').exists())
                self.assertFalse(archive.read(p/'delivery.json')['videoLocalAvailable'])
                self.assertIn('www.youtube.com/shorts/test',(p/'output/review.html').read_text())
                self.assertEqual(archive.release(p)['files'],[])


if __name__=='__main__':unittest.main()
