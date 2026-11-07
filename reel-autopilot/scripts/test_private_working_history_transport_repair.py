"""Offline transport correction regressions; no connector, upload or offload."""
import copy
from datetime import timedelta
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import control as C
import private_working_history as W
import private_working_history_transport_repair as R


class RepairTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.root.chmod(0o700)
        self.c=SimpleNamespace(ROOT=self.root,NOW=C.NOW,sha=C.sha,_owned_request_bytes=C._owned_request_bytes)
        self.part={'index':1,'name':'owner_private_working_history_v1-test.tar.part-001',
            'uploadAttemptAt':C.NOW().isoformat(),'hashes':{'size':123},'status':'UPLOAD_ATTEMPTED'}
        self.response={'success':True,'id':R.KNOWN_ID,'title':self.part['name'],
            'file_name':self.part['name'],'parent_id':'private-folder-id',
            'url':'https://drive.google.com/file/d/'+R.KNOWN_ID+'/view?usp=drivesdk'}
        self.response['structuredContent']=copy.deepcopy(self.response)

    def test_real_original_nested_tool_response_only_top_level_url_changes(self):
        # Actual evidence is read-only; the regression mirrors the failed tool format.
        source=C.ROOT/R.EVIDENCE_DIR/'actual-part1-upload-response.json'
        response=json.loads(source.read_bytes());before=copy.deepcopy(response)
        normalized=R.normalize_response(response,{'name':response['title']},response['parent_id'],known_id=R.KNOWN_ID)
        self.assertEqual(response,before)
        expected=copy.deepcopy(before);expected['url']=before['url'].removesuffix('?usp=drivesdk')
        self.assertEqual(normalized,expected)
        self.assertEqual(normalized['structuredContent'],before['structuredContent'])
        self.assertTrue(normalized['structuredContent']['url'].endswith('?usp=drivesdk'))

    def test_same_query_correction_is_valid_for_all_three_actual_part_names(self):
        for index in (1,2,3):
            response=copy.deepcopy(self.response);response['title']=response['file_name']='part-'+str(index)
            normalized=R.normalize_response(response,{'name':'part-'+str(index)},'private-folder-id')
            self.assertEqual(normalized['url'],'https://drive.google.com/file/d/'+R.KNOWN_ID+'/view')
            self.assertEqual(normalized['structuredContent'],response['structuredContent'])

    def test_nonliteral_query_host_path_fragment_and_id_are_rejected(self):
        urls=['http://drive.google.com/file/d/'+R.KNOWN_ID+'/view?usp=drivesdk',
            'https://evil.example/file/d/'+R.KNOWN_ID+'/view?usp=drivesdk',
            'https://drive.google.com:443/file/d/'+R.KNOWN_ID+'/view?usp=drivesdk',
            'https://drive.google.com/file/d/other-id-12345/view?usp=drivesdk',
            'https://drive.google.com/file/d/'+R.KNOWN_ID+'/edit?usp=drivesdk',
            'https://drive.google.com/file/d/'+R.KNOWN_ID+'/view?usp=sharing',
            'https://drive.google.com/file/d/'+R.KNOWN_ID+'/view?usp=drivesdk&x=1',
            'https://drive.google.com/file/d/'+R.KNOWN_ID+'/view?%75sp=drivesdk',
            'https://drive.google.com/file/d/'+R.KNOWN_ID+'/view?usp=drivesdk#secret']
        for url in urls:
            with self.subTest(url=url),self.assertRaises(ValueError):
                R.normalize_response(dict(self.response,url=url),self.part,'private-folder-id')

    def test_mismatched_identity_is_never_invented(self):
        for fields in ({'success':False},{'id':'wrong-known-id-123'}, {'title':'wrong-name'},
                {'file_name':'wrong-name'},{'parent_id':'wrong-parent'},{'url':None}):
            with self.subTest(fields=fields),self.assertRaises(ValueError):
                R.normalize_response(dict(self.response,**fields),self.part,'private-folder-id',known_id=R.KNOWN_ID)

    def test_canonical_url_is_also_preserved(self):
        response=dict(self.response,url=self.response['url'].removesuffix('?usp=drivesdk'))
        self.assertEqual(R.normalize_response(response,self.part,'private-folder-id'),response)

    def test_part_one_can_never_begin_an_upload(self):
        with patch.object(R,'allocation',return_value=({},'a'*64)),patch.object(W,'begin_upload')as begin:
            with self.assertRaises(ValueError):R.begin_upload(self.c,1)
            begin.assert_not_called()

    def test_remaining_begin_is_once_only_and_existing_response_prevents_replay(self):
        with patch.object(R,'allocation',return_value=({},'a'*64)),patch.object(W,'begin_upload',return_value={'status':'once'})as begin:
            self.assertEqual(R.begin_upload(self.c,2),{'status':'once'})
            W.save(self.c,R.folder(self.c)/'part-2-response-normalization.json',{'raw':'actual'},exclusive=True)
            with self.assertRaises(ValueError):R.begin_upload(self.c,2)
            self.assertEqual(begin.call_count,1)

    def test_actual_raw_response_is_durable_before_frozen_record_and_no_second_record(self):
        manifest={'folderId':'private-folder-id','parts':[dict(self.part,index=2)]}
        source=self.root/'old-manifest.json';source.write_text('{}');source.chmod(0o600)
        def record(c,index,response):
            value=json.loads((R.folder(c)/'part-2-response-normalization.json').read_bytes())
            self.assertEqual(value['actualStructuredResponse'],self.response)
            self.assertEqual(value['normalizedResponse'],response)
            self.assertEqual(value['actualResponseSha256'],R.sha_value(self.response))
            return {'status':'UPLOADED','remote_id':response['id']}
        old=self.root/'original';old.mkdir(mode=0o700)
        (old/'manifest.json').write_bytes(b'{}');(old/'manifest.json').chmod(0o600)
        with patch.object(R,'allocation',return_value=({'oldRequestSha256':'b'*64},'a'*64)),\
             patch.object(W,'_manifest',return_value=manifest),patch.object(W,'paths',return_value=(old,self.root)),\
             patch.object(W,'record_upload',side_effect=record)as recorded:
            self.assertEqual(R.record_response(self.c,2,self.response)['status'],'UPLOADED')
            with self.assertRaises(FileExistsError):R.record_response(self.c,2,self.response)
            self.assertEqual(recorded.call_count,1)

    def test_allocation_is_separate_bounded_and_cannot_extend_original_worker(self):
        req={'kind':R.KIND};digest='a'*64
        reserve={'kind':R.KIND,'requestSha256':digest,'maximumWorkerSeconds':600,
            'maximumNewWorkers':1,'startedAt':(C.NOW()-timedelta(seconds=601)).isoformat()}
        W.save(self.c,R.folder(self.c)/'reservation.json',reserve)
        with patch.object(R,'request',return_value=(req,digest)):
            with self.assertRaises(ValueError):R.allocation(self.c)
        reserve['startedAt']=C.NOW().isoformat();W.save(self.c,R.folder(self.c)/'reservation.json',reserve)
        with patch.object(R,'request',return_value=(req,digest)):
            self.assertEqual(R.allocation(self.c),(req,digest))

    def test_prepare_requires_actual_external_handoff_locks(self):
        # Real idle_guards detects absent producer flock before pure intake occurs.
        (self.root/'state').mkdir(mode=0o700)
        with patch.object(R,'_prepare_request')as intake:
            with self.assertRaises(ValueError):R.prepare_request(self.c)
            intake.assert_not_called()

    def test_existing_worker_gets_only_remaining_original_allocation_with_handoff(self):
        value={'startedAt':(C.NOW()-timedelta(seconds=120)).isoformat()}
        W.save(self.c,R.folder(self.c)/'reservation.json',value)
        with patch.object(R,'allocation',return_value=({},'a'*64)):
            minutes=R.worker_minutes(self.c)
        self.assertLessEqual(minutes,7)
        self.assertGreater(minutes,6.9)
        value['startedAt']=(C.NOW()-timedelta(seconds=500)).isoformat()
        W.save(self.c,R.folder(self.c)/'reservation.json',value)
        with patch.object(R,'allocation',return_value=({},'a'*64)),self.assertRaises(ValueError):R.worker_minutes(self.c)

    def test_completed_reservation_cannot_start_second_worker(self):
        W.save(self.c,R.folder(self.c)/'reservation.json',{'old':'preserved'})
        from contextlib import nullcontext
        self.c.worker=unittest.mock.Mock()
        with patch.object(W,'idle_guards',return_value=nullcontext()),\
             patch.object(R,'request',return_value=({},'a'*64)):
            outcome=R.coordinator(self.c,{'model':'fixture'},archive_lock_held=True,producer_lock_held=True)
        self.assertEqual(outcome['status'],'PRIVATE_WORKING_HISTORY_HELD')
        self.c.worker.assert_not_called()
        self.assertEqual(json.loads((R.folder(self.c)/'reservation.json').read_bytes()),{'old':'preserved'})


if __name__=='__main__':unittest.main()
