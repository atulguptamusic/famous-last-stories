"""Actual file/lease fixtures for explicit ctime reconciliation; no connector."""
import copy
import os
from pathlib import Path
import resource
import unittest
from unittest.mock import patch

import control as C
import private_working_history as W
import private_working_history_transport_repair_ctime as R
import test_private_working_history as F


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.fixture=F.WorkingHistoryTests();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.original=self.fixture.reserve();self.old,self.project=W.paths(C)
        self.H=W.helper(C)
        self.enterContext(patch.object(R,'OLD_REQUEST_SHA',C.sha(self.old/'request.json')))
        rows=self.original['snapshot']['files']+self.original['snapshot']['protected']
        self.target=self.project/rows[0]['path']
        self.target.chmod(self.target.stat().st_mode&0o777)  # Exact temporary fixture only.
        changes=[]
        for row in rows:
            current=self.H.signature(self.project/row['path'])
            if current!=row['signature']:
                changes.append({'path':row['path'],'beforeSignature':row['signature'],
                    'afterSignature':current,'hashes':row['hashes'],'contentMatchesOriginal':True,
                    'changedSignatureFields':['ctime_ns']})
        observation={'kind':'read_only_actual_working_history_ctime_observation',
            'originalRequestSha256':C.sha(self.old/'request.json'),'totalFiles':len(rows),
            'changes':changes,'nonCtimeChanges':[],'sourceFilesMutatedByThisObservation':False}
        observed=C.ROOT/R.EVIDENCE_DIR/'ctime-only-observation.json'
        W.save(C,observed,observation,exclusive=True)
        self.enterContext(patch.object(R,'CTIME_OBSERVATION_SHA',C.sha(observed)))

    def test_real_leases_allow_only_explicit_exact_ctime_and_preserve_old_request(self):
        before=(self.old/'request.json').read_bytes();manifest=(self.old/'manifest.json').read_bytes()
        with self.assertRaises(ValueError):W._unchanged(C,self.original)
        prior_limit=resource.getrlimit(resource.RLIMIT_NOFILE)
        binding=R.make_ctime_audit(C,self.original)
        self.assertEqual(resource.getrlimit(resource.RLIMIT_NOFILE),prior_limit)
        R.effective_unchanged(C,self.original,binding=binding)
        self.assertEqual((self.old/'request.json').read_bytes(),before)
        self.assertEqual((self.old/'manifest.json').read_bytes(),manifest)
        self.assertEqual(self.H.hashes(self.target),self.original['snapshot']['files'][0]['hashes'])

    def test_future_ctime_drift_fails_without_ignoring_ctime(self):
        binding=R.make_ctime_audit(C,self.original)
        self.target.chmod(self.target.stat().st_mode&0o777)
        with self.assertRaises(ValueError):R.effective_unchanged(C,self.original,binding=binding)
        with self.assertRaises(ValueError):R.make_ctime_audit(C,self.original)

    def test_content_change_fails_even_when_size_and_mtime_restored(self):
        binding=R.make_ctime_audit(C,self.original)
        previous=self.target.stat();data=self.target.read_bytes()
        self.target.write_bytes(bytes([data[0]^1])+data[1:])
        os.utime(self.target,ns=(previous.st_atime_ns,previous.st_mtime_ns))
        with self.assertRaises(ValueError):R.effective_unchanged(C,self.original,binding=binding)

    def test_nonctime_metadata_change_is_never_reconciled(self):
        self.target.chmod(0o640)
        with self.assertRaises(ValueError):R.make_ctime_audit(C,self.original)
        self.assertFalse(R.ctime_audit_path(C).exists())

    def test_audit_is_hash_bound_and_cannot_silently_replace_current_identity(self):
        binding=R.make_ctime_audit(C,self.original)
        audit,_=W.private_json(C,R.ctime_audit_path(C))
        audit['files'][0]['effectiveSignature']['ino']+=1
        W.save(C,R.ctime_audit_path(C),audit)
        with self.assertRaises(ValueError):R.effective_unchanged(C,self.original,binding=binding)

    def test_bounded_fd_soft_raise_is_process_local_and_restored_after_failure(self):
        old=resource.getrlimit(resource.RLIMIT_NOFILE)
        if old[0]>2048:self.skipTest('Current process already has a broader unrelated limit')
        with self.assertRaises(RuntimeError):
            with R.bounded_descriptors(1500):
                self.assertLessEqual(resource.getrlimit(resource.RLIMIT_NOFILE)[0],2048)
                raise RuntimeError('fixture controlled failure')
        self.assertEqual(resource.getrlimit(resource.RLIMIT_NOFILE),old)
        with self.assertRaises(ValueError):
            with R.bounded_descriptors(1501):pass

    def test_actual_remote_equivalence_restore_and_offload_keep_old_identity_proof_compatible(self):
        binding=R.make_ctime_audit(C,self.original)
        before=(self.old/'request.json').read_bytes();m=W._manifest(C)
        original_signatures=[copy.deepcopy(row['signature'])for row in m['files']]
        m['producerLockHandoff']=False
        for part in m['parts']:
            part.update(uploadAttemptAt=C.NOW().isoformat(),status='UPLOAD_ATTEMPTED')
        W.save(C,self.old/'manifest.json',m)
        for part in m['parts']:
            index=part['index'];remote='fixture-effective-part-'+str(index)
            W.record_upload(C,index,{'success':True,'id':remote,'name':part['name'],
                'parent_id':self.H.FOLDER_ID,'url':'https://drive.google.com/file/d/'+remote+'/view'})
            metadata={'id':remote,'name':part['name'],'size':part['hashes']['size'],
                'parent_ids':[self.H.FOLDER_ID],'permissions':[{'type':'user','role':'owner','emailAddress':self.H.OWNER}],
                'shared':False}
            fetched={'id':remote,'parent_ids':[self.H.FOLDER_ID],'file_size_bytes':part['hashes']['size'],
                'file_uri':{'download_url':'https://fixture.oaiusercontent.com/private'}}
            path=Path(part['stagingPath'])
            W.verify_part(C,index,{'metadata':metadata,'fetch':fetched},
                chunks=lambda url,size,p=path:iter([p.read_bytes()]))
        W.restore_test(C)
        W.save(C,R.request_path(C),{'fixture':'explicit current-signature repair'},exclusive=True)
        with patch.object(R,'allocation',return_value=({'ctimeReconciliation':binding},'a'*64)):
            proof=R.apply_offload(C)
        self.assertEqual(len(proof['files']),len(m['files']))
        self.assertEqual((self.old/'request.json').read_bytes(),before)
        after=W._manifest(C)
        self.assertEqual([row['signature']for row in after['files']],original_signatures)
        self.assertTrue(all(not(self.project/row['path']).exists()for row in after['files']))
        self.assertEqual(W.verify_offload_evidence(C,self.original['snapshot']['run'],require_fresh=True),proof)


if __name__=='__main__':unittest.main()
