"""Real TAR/lease/hash fixture tests; no real project, connector or uploads."""
import copy
from datetime import timedelta
import hashlib
import io
import json
from pathlib import Path
import shutil
import tarfile
import unittest
from unittest.mock import patch

import control as C
import private_working_history as W
import test_archive_storage_continuity_v1 as F


class WorkingHistoryTests(unittest.TestCase):
    def setUp(self):
        self.fx=F.StorageContinuityTests();self.fx.setUp();self.addCleanup(self.fx.doCleanups)
        self.fx.technical_history();f=self.fx.fx;self.f=f
        shutil.rmtree(f.project/'publish')  # Temporary fixture, never user project.
        f.run.update(status='BLOCKED',producerPhaseActive=False,videoSha256=f.final_sha)
        f.run.pop('receipt',None)
        f.run['initialTechnicalCompletion'].update(outcome='BLOCKED')
        C.write(f.root/'runs/pressure/run.json',f.run)
        delivery=C.read(f.project/'delivery.json')
        delivery.update(published=False,projectPath=str(f.project),sha256=f.final_sha)
        C.write(f.project/'delivery.json',delivery)
        C.write(f.project/'qa/ledger.json',{'fixture':'valid retained metadata'})
        shutil.copyfile(F.F.X.__file__,f.root/'storage/archive.py')
        self.ram=f.work/'ram';self.ram.mkdir()
        for name,value in [('RUN_ID','pressure'),('PROJECT',f.project.name),('RAM_ROOT',self.ram),
                ('RAM_RESERVE',65536),('MIN_SELECTED_BYTES',1024**2)]:
            self.enterContext(patch.object(W,name,value))
        self.enterContext(patch.object(C,'_blocked_project_process_snapshot',return_value={
            'stoppedProducerAndProjectProcesses':True}))

    def request(self):
        req=W.prepare_request(C);folder,_=W.paths(C)
        W.save(C,folder/'request.json',req,exclusive=True)
        return req

    def reserve(self):
        req=self.request();folder,project=W.paths(C);H=W.helper(C)
        W.save(C,folder/'manifest.json',{'kind':W.KIND,'status':'RESERVED','runId':W.RUN_ID,
            'projectPath':str(project),'requestSha256':C.sha(folder/'request.json'),'owner':H.OWNER,
            'folderId':H.FOLDER_ID,'files':copy.deepcopy(req['snapshot']['files']),'parts':[]})
        W.stage(C)
        return req

    def verify_all(self):
        folder,_=W.paths(C);m=W._manifest(C);H=W.helper(C)
        for row in m['parts']:
            transfer=W.begin_upload(C,row['index'])
            remote='fixture-working-id-'+str(row['index']).zfill(4)
            W.record_upload(C,row['index'],{'success':True,'id':remote,'name':row['name'],
                'parent_id':H.FOLDER_ID,'url':'https://drive.google.com/file/d/'+remote+'/view'})
            metadata={'id':remote,'name':row['name'],'size':row['hashes']['size'],
                'parent_ids':[H.FOLDER_ID],'permissions':[{'type':'user','role':'owner','emailAddress':H.OWNER}],
                'shared':False}
            fetched={'id':remote,'parent_ids':[H.FOLDER_ID],'file_size_bytes':row['hashes']['size'],
                'file_uri':{'download_url':'https://fixture.oaiusercontent.com/secret-reference'}}
            path=Path(transfer['file_uri'])
            W.verify_part(C,row['index'],{'metadata':metadata,'fetch':fetched},
                          chunks=lambda url,maximum,p=path:iter([p.read_bytes()]))
        W.restore_test(C)

    def test_pure_intake_selects_only_two_exact_historical_media_classes(self):
        value=W.snapshot(C)
        names={row['path']for row in value['files']}
        self.assertTrue(names)
        self.assertTrue(all(Path(name).parts[0]in W.S.HISTORY_DIRECTORIES for name in names))
        self.assertNotIn('public/source/source.mp4',names)
        self.assertNotIn('output/reel.mp4',names)
        self.assertFalse((W.paths(C)[0]/'request.json').exists())

    def test_current_history_keys_absolute_paths_and_semicolon_references_are_kept(self):
        name=W.S.HISTORY_DIRECTORY+'/artifact-0'
        other=W.S.TECHNICAL_HISTORY_DIRECTORY+'/artifact-0'
        C.write(self.f.project/'qa/current-bound.json',{'evidenceSha256':{name:'a'*64},
            'bundle':str(self.f.project/other)+'; '+name})
        value=W.snapshot(C)
        selected={row['path']for row in value['files']}
        self.assertNotIn(name,selected);self.assertNotIn(other,selected)
        self.assertIn(name,value['retainedPaths']);self.assertIn(other,value['retainedPaths'])

    def test_active_or_published_scope_is_never_storage_eligible(self):
        for change in ({'status':'PRODUCING'},{'producerPhaseActive':True},{'receipt':{'status':'PUBLISHED_VERIFIED'}}):
            C.write(self.f.root/'runs/pressure/run.json',dict(self.f.run,**change))
            with self.subTest(change=change),self.assertRaises(ValueError):W.snapshot(C)
        C.write(self.f.root/'runs/pressure/run.json',self.f.run)

    def test_unsupported_or_changed_audit_never_stages(self):
        self.request();folder,_=W.paths(C)
        before=(self.f.project/W.S.HISTORY_DIRECTORY/'audit.json').read_bytes()
        (self.f.project/W.S.HISTORY_DIRECTORY/'audit.json').write_bytes(before+b' ')
        with self.assertRaises(ValueError):W.coordinator(C,{},archive_lock_held=False)
        self.assertFalse((folder/'manifest.json').exists())

    def test_real_tar_stage_has_only_sealed_members_and_remotely_coverable_index(self):
        req=self.reserve();m=W._manifest(C)
        data=b''.join(Path(x['stagingPath']).read_bytes()for x in m['parts']if not x.get('sidecar'))
        with tarfile.open(fileobj=io.BytesIO(data))as archive:
            names=archive.getnames()
            self.assertEqual(set(names),{row['path']for row in req['snapshot']['files']}|{W.INDEX_NAME})
            self.assertTrue(all(x.isfile()and not x.issym()and not x.islnk()for x in archive.getmembers()))
        self.assertLessEqual(sum(x['hashes']['size']for x in m['parts']),W.MAX_BYTES)
        self.assertTrue(all(Path(x['stagingPath']).is_relative_to(self.ram)for x in m['parts']))

    def test_attempt_without_id_is_durable_and_cannot_repeat_upload(self):
        self.reserve();W.begin_upload(C,1)
        with self.assertRaisesRegex(ValueError,'already attempted'):W.begin_upload(C,1)
        m=W._manifest(C);self.assertEqual(m['parts'][0]['status'],'UPLOAD_ATTEMPTED')
        self.assertNotIn('remote_id',m['parts'][0])

    def test_changed_transport_response_or_readback_is_never_backup_proof(self):
        self.reserve();m=W._manifest(C);part=m['parts'][0];H=W.helper(C);W.begin_upload(C,1)
        with self.assertRaises(ValueError):W.record_upload(C,1,{'success':True,'id':'fixture-wrong-id',
            'name':'wrong-name','parent_id':H.FOLDER_ID,'url':'https://drive.google.com/file/d/fixture-wrong-id/view'})
        W.record_upload(C,1,{'success':True,'id':'fixture-right-id','name':part['name'],
            'parent_id':H.FOLDER_ID,'url':'https://drive.google.com/file/d/fixture-right-id/view'})
        payload={'metadata':{'id':'fixture-right-id','name':part['name'],'size':part['hashes']['size'],
            'parent_ids':[H.FOLDER_ID],'permissions':[{'type':'user','role':'owner','emailAddress':H.OWNER}]},
            'fetch':{'id':'fixture-right-id','parent_ids':[H.FOLDER_ID],'file_size_bytes':part['hashes']['size'],
                'file_uri':{'download_url':'https://fixture.oaiusercontent.com/secret-reference'}}}
        with self.assertRaisesRegex(ValueError,'readback mismatch'):
            W.verify_part(C,1,payload,chunks=lambda url,maximum:iter([b'bad']))
        self.assertNotEqual(W._manifest(C)['parts'][0]['status'],'VERIFIED')

    def test_full_private_readback_and_ram_restore_precede_any_offload(self):
        req=self.reserve()
        with self.assertRaises(ValueError):W.apply_offload(C)
        self.assertTrue(all((self.f.project/row['path']).exists()for row in req['snapshot']['files']))
        self.verify_all()
        m=W._manifest(C)
        self.assertEqual(m['restoreProof']['method'],'full_RAM_member_restoration_and_SHA256_MD5')
        self.assertEqual(len(m['restoreProof']['files']),len(req['snapshot']['files']))
        self.assertNotIn('secret-reference',json.dumps(m))

    def test_parent_offload_preserves_sources_current_export_and_every_original_journal(self):
        req=self.reserve();self.verify_all()
        before={row['path']:C.sha(self.f.project/row['path'])for row in req['snapshot']['protected']}
        evidence=W.apply_offload(C)
        self.assertTrue(all(not Path(row['path']).exists()for row in evidence['files']))
        self.assertEqual(before,{name:C.sha(self.f.project/name)for name in before})
        pointer=C.read(Path(evidence['restorePointerPath']))
        self.assertFalse(pointer['publicationClaimed'])
        self.assertTrue(all(part['remote_id']for part in pointer['backup']['parts']))
        self.assertEqual(evidence,W.verify_offload_evidence(C,self.f.run,require_fresh=True))
        self.assertEqual(evidence,W.verify_offload_evidence(C,dict(self.f.run,status='PRODUCING'),require_fresh=False))
        with self.assertRaises(ValueError):W.apply_offload(C)

    def test_stale_proof_and_changed_protected_file_never_unlink(self):
        req=self.reserve();self.verify_all();folder,_=W.paths(C);m=W._manifest(C)
        m['parts'][0]['verifiedAt']='2026-01-01T00:00:00+00:00'
        m['parts'][0]['verification']['checkedAt']=m['parts'][0]['verifiedAt'];W.save(C,folder/'manifest.json',m)
        with self.assertRaisesRegex(ValueError,'Fresh'):W.apply_offload(C)
        self.assertTrue(all((self.f.project/row['path']).exists()for row in req['snapshot']['files']))

    def test_changed_current_qa_after_backup_never_unlinks_history(self):
        req=self.reserve();self.verify_all()
        C.write(self.f.project/'qa/ledger.json',{'changed':'current evidence'})
        with self.assertRaisesRegex(ValueError,'protected input'):W.apply_offload(C)
        self.assertTrue(all((self.f.project/row['path']).exists()for row in req['snapshot']['files']))

    def test_restore_rejects_duplicate_unexpected_and_link_tar_members(self):
        self.reserve();folder,_=W.paths(C);baseline=W._manifest(C);H=W.helper(C)
        for bad in ('duplicate','unexpected','symlink','missing'):
            m=copy.deepcopy(baseline);part=m['parts'][0];path=Path(part['stagingPath'])
            with tarfile.open(path,'w')as archive:
                rows=m['files'][:-1] if bad=='missing' else m['files']
                for row in rows:
                    source=self.f.project/row['path'];info=tarfile.TarInfo(row['path']);info.size=row['hashes']['size']
                    with source.open('rb')as data:archive.addfile(info,data)
                raw=W.canonical(m['restoreIndex']);info=tarfile.TarInfo(W.INDEX_NAME);info.size=len(raw)
                archive.addfile(info,io.BytesIO(raw))
                if bad!='missing':
                    name=m['files'][0]['path'] if bad=='duplicate' else 'unexpected.bin'
                    info=tarfile.TarInfo(name)
                    if bad=='symlink':info.type=tarfile.SYMTYPE;info.linkname='/outside'
                    archive.addfile(info,io.BytesIO(b''))
            part['hashes']=H.hashes(path);W.save(C,folder/'manifest.json',m)
            with self.subTest(bad=bad),self.assertRaises(ValueError):self.verify_all()
            self.assertTrue(all((self.f.project/row['path']).exists()for row in m['files']))

    def test_declared_external_producer_lock_must_really_be_held(self):
        with self.assertRaises(ValueError):
            with W.idle_guards(C,archive_lock_held=True,producer_lock_held=True):pass
        with C.lock('producer')as producer,C.lock('archive')as archive:
            self.assertTrue(producer and archive)
            with W.idle_guards(C,archive_lock_held=True,producer_lock_held=True):pass

    def test_ram_limit_holds_without_root_staging_fallback(self):
        self.request();folder,project=W.paths(C);req,digest=W.request(C);H=W.helper(C)
        W.save(C,folder/'manifest.json',{'kind':W.KIND,'status':'RESERVED','runId':W.RUN_ID,'projectPath':str(project),
            'requestSha256':digest,'owner':H.OWNER,'folderId':H.FOLDER_ID,'files':req['snapshot']['files'],'parts':[]})
        with patch.object(W.shutil,'disk_usage',return_value=type('Disk',(),{'free':0})()):
            with self.assertRaisesRegex(ValueError,'RAM'):W.stage(C)
        self.assertFalse(list(self.ram.iterdir()))

    def test_existing_coordinator_has_one_worker_and_owns_only_actual_offload(self):
        self.request();calls=[]
        def worker(*args):
            calls.append(args)
            W.stage(C,archive_lock_held=True);self.verify_all();m=W._manifest(C)
            return {'status':'verified','manifestPath':str(W.paths(C)[0]/'manifest.json'),
                'remoteIds':[p['remote_id']for p in m['parts']],'verifiedParts':len(m['parts']),'releasedLocalBytes':0}
        prompt=self.f.root/'storage/private-working-history-worker-prompt.md';prompt.write_text('Fixture storage only.')
        with C.lock('archive')as held,patch.object(C,'worker',side_effect=worker):
            self.assertTrue(held)
            result=W.coordinator(C,{'model':'fixture','reasoningEffort':'high'},archive_lock_held=True)
            self.assertEqual(result['status'],'PRIVATE_WORKING_HISTORY_OFFLOADED')
            self.assertIsNone(W.coordinator(C,{},archive_lock_held=True))
        self.assertEqual(len(calls),1)

    def test_producer_handoff_keeps_root_lock_through_verified_offload(self):
        self.request();calls=[]
        def worker(*args):
            calls.append(args);W.stage(C,archive_lock_held=True,producer_lock_held=True)
            self.verify_all();m=W._manifest(C)
            return {'status':'verified','manifestPath':str(W.paths(C)[0]/'manifest.json'),
                'remoteIds':[p['remote_id']for p in m['parts']],'verifiedParts':len(m['parts']),'releasedLocalBytes':0}
        (self.f.root/'storage/private-working-history-worker-prompt.md').write_text('Fixture storage only.')
        with C.lock('producer')as producer:
            self.assertTrue(producer)
            with C.lock('archive')as archive,patch.object(C,'worker',side_effect=worker):
                self.assertTrue(archive)
                result=W.coordinator(C,{'model':'fixture'},archive_lock_held=True,producer_lock_held=True)
                self.assertEqual(result['status'],'PRIVATE_WORKING_HISTORY_OFFLOADED')
            with C.lock('producer')as unexpected:self.assertFalse(unexpected)
        self.assertEqual(len(calls),1)

    def test_reserved_unknown_transfer_does_not_replay_or_starve_other_archive_work(self):
        self.reserve();folder,_=W.paths(C);m=W._manifest(C)
        m['transportWorkerStartedAt']=C.NOW().isoformat();W.save(C,folder/'manifest.json',m)
        with C.lock('archive')as archive,patch.object(C,'worker')as worker:
            self.assertTrue(archive)
            self.assertIsNone(W.coordinator(C,{},archive_lock_held=True));worker.assert_not_called()


if __name__=='__main__':unittest.main()
