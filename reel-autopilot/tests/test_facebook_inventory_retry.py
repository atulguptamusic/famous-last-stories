"""Offline coverage of intermittent Meta reads and complete duplicate scans."""
import ast
import json
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import test_publisher_asset_paths as fixtures

P=fixtures.P

def response(status,data):
    return types.SimpleNamespace(status_code=status,json=lambda:data,raise_for_status=lambda:None)

class InventoryRetryTests(unittest.TestCase):
    def setUp(self):
        self.sleep=patch.object(P.time,'sleep').start()
        self.addCleanup(patch.stopall)

    def test_identical_cursor_recovers_and_preserves_request_fields(self):
        session=Mock()
        session.get.side_effect=[response(500,{'error':{'code':1,'message':'SECRET_TOKEN'}}),response(200,{'data':[{'id':'1','description':'all text'}]})]
        params={'after':'private-cursor','fields':'id,title,description,permalink_url'}
        result=P.facebook_inventory_page(session,'https://graph.facebook.com/v24.0/123/videos',params,36)
        self.assertEqual(result['data'][0]['description'],'all text')
        self.assertEqual(session.get.call_args_list[0],session.get.call_args_list[1])
        self.assertEqual(params,{'after':'private-cursor','fields':'id,title,description,permalink_url'})
        self.sleep.assert_called_once_with(1)

    def test_transient_exhaustion_is_bounded_and_redacted(self):
        session=Mock();session.get.return_value=response(500,{'error':{'code':1,'error_subcode':99,'message':'SECRET_TOKEN'}})
        with self.assertRaisesRegex(RuntimeError,'page 36.*code=1') as error:
            P.facebook_inventory_page(session,'https://graph.facebook.com/SECRET_TOKEN',{'after':'SECRET_TOKEN'},36)
        self.assertNotIn('SECRET_TOKEN',str(error.exception))
        self.assertEqual(session.get.call_count,9)
        self.assertEqual([c.kwargs['params']['limit'] for c in session.get.call_args_list],['10']*3+['5']*3+['1']*3)
        self.assertTrue(all(c.kwargs['params']['after']=='SECRET_TOKEN' for c in session.get.call_args_list))

    def test_id_only_scan_uses_proven_hundred_then_same_cursor_fallback(self):
        session=Mock();session.get.side_effect=[response(500,{'error':{'code':1}})]*3+[response(200,{'data':[{'id':'1'},{'id':'2'}]})]
        result=P.facebook_inventory_page(session,'https://graph.facebook.com/v24.0/123/videos',{'after':'same-cursor','fields':'id'},46)
        self.assertEqual([x['id'] for x in result['data']],['1','2'])
        self.assertEqual([c.kwargs['params']['limit'] for c in session.get.call_args_list],['100']*3+['10'])
        self.assertTrue(all(c.kwargs['params']['after']=='same-cursor' and c.kwargs['params']['fields']=='id' for c in session.get.call_args_list))

    def test_id_only_exhaustion_remains_bounded_without_skipping(self):
        session=Mock();session.get.return_value=response(500,{'error':{'code':1}})
        with self.assertRaisesRegex(RuntimeError,'page 46.*bounded'):P.facebook_inventory_page(session,'https://graph.facebook.com/videos',{'after':'private','fields':'id'},46)
        self.assertEqual(session.get.call_count,12)
        self.assertEqual([c.kwargs['params']['limit'] for c in session.get.call_args_list],['100']*3+['10']*3+['5']*3+['1']*3)

    def test_permission_and_unknown_client_errors_stop_immediately(self):
        for status in (400,401,403,404,429):
            with self.subTest(status=status):
                session=Mock();session.get.return_value=response(status,{'error':{'code':190,'message':'SECRET_TOKEN'}})
                with self.assertRaisesRegex(RuntimeError,'read rejected') as error:
                    P.facebook_inventory_page(session,'https://graph.facebook.com/SECRET_TOKEN',{},1)
                self.assertEqual(session.get.call_count,1)
                self.assertNotIn('SECRET_TOKEN',str(error.exception))

    def test_transient_transport_recovers_without_exposing_exception(self):
        session=Mock();session.get.side_effect=[requests.exceptions.Timeout('SECRET_TOKEN'),requests.exceptions.ConnectionError('SECRET_TOKEN'),response(200,{'data':[{'id':'1'}]})]
        self.assertEqual(P.facebook_inventory_page(session,'https://graph.facebook.com/videos',{},1)['data'][0]['id'],'1')
        self.assertEqual(session.get.call_count,3)

    def test_invalid_success_payload_cannot_be_completion(self):
        for payload in ({},{'data':[{}]},{'data':[{'id':'1'}],'error':{'code':1}},{'data':[{'id':'1'}],'paging':[]},{'data':[],'paging':{'next':42}},{'data':[],'paging':{'next':''}}):
            with self.subTest(payload=payload):
                session=Mock();session.get.return_value=response(200,payload)
                with self.assertRaises(RuntimeError):P.facebook_inventory_page(session,'https://graph.facebook.com/videos',{},1)
                self.assertEqual(session.get.call_count,1)

    def test_metadata_covers_exact_ids_and_splits_only_transient_failure(self):
        session=Mock();session.get.side_effect=[response(500,{'error':{'code':1}})]*3+[response(200,{'1':{'id':'1','description':'full text'}}),response(200,{'2':{'id':'2','title':'full title'}})]
        result=P.facebook_metadata_batch(session,['1','2'])
        self.assertEqual(set(result),{'1','2'})
        self.assertEqual([c.kwargs['params']['ids'] for c in session.get.call_args_list],['1,2']*3+['1','2'])
        self.assertTrue(all(c.kwargs['params']['fields']=='id,title,description' for c in session.get.call_args_list))

    def test_metadata_missing_error_extra_or_wrong_ids_cannot_pass(self):
        for payload in ({},{'1':{'id':'1'}},{'1':{'id':'1'},'2':{'error':{'code':100}}},{'1':{'id':'1'},'2':{'id':'999'}},{'1':{'id':'1'},'2':{'id':'2'},'3':{'id':'3'}}):
            with self.subTest(payload=payload):
                session=Mock();session.get.return_value=response(200,payload)
                with self.assertRaisesRegex(RuntimeError,'incomplete'):P.facebook_metadata_batch(session,['1','2'])
                self.assertEqual(session.get.call_count,1)

    def test_metadata_nontransient_failure_has_no_retry_split_or_private_text(self):
        session=Mock();session.get.return_value=response(403,{'error':{'code':190,'message':'SECRET_TOKEN'}})
        with self.assertRaisesRegex(RuntimeError,'HTTP 403') as error:P.facebook_metadata_batch(session,['1','2'])
        self.assertEqual(session.get.call_count,1)
        self.assertNotIn('SECRET_TOKEN',str(error.exception))

class CompleteScanTests(fixtures.PublisherAssetPathTests):
    def scan_fixture(self, sequence):
        folder=self.prepare_from_foreign_cwd()
        source=(self.project/'scripts/reconcile_before_publish.py').read_text()
        self.assertIn('Retry(total=0,backoff_factor=0)',source)
        tree=ast.parse(source)
        names={'normalized','facebook_inventory_page','facebook_metadata_batch','facebook_scan'}
        nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
        token=self.project/'fake-token';token.write_text('offline-token')
        session=Mock();session.headers={}
        session.get.side_effect=[response(200,{'id':'123','name':'Offline account'})]+sequence
        (self.project/'research/facebook-inventory.json').write_text(json.dumps({'complete':True,'pageId':'123','rows':[]}))
        for r in sequence:
            data=r.json()
            for item in data.get('data',[]):
                item.setdefault('created_time','2026-10-26T15:00:'+('50'if item.get('id')=='1'else'40')+'+0000')
        namespace={'PROJECT':self.project,'FACEBOOK_TOKEN':token,'PAGE_ID':'123','requests':types.SimpleNamespace(Session=lambda:session,exceptions=requests.exceptions),'time':types.SimpleNamespace(sleep=Mock(),time=lambda:1793028000),'HTTPAdapter':HTTPAdapter,'Retry':Retry,'json':json,'Any':object,'related':lambda text:'specific late topic phrase' in text,'urlsplit':__import__('urllib.parse',fromlist=['urlsplit']).urlsplit,'urlunsplit':__import__('urllib.parse',fromlist=['urlunsplit']).urlunsplit,'parse_qsl':__import__('urllib.parse',fromlist=['parse_qsl']).parse_qsl}
        exec(compile(ast.Module(body=nodes,type_ignores=[]),'<offline scanner>','exec'),namespace)
        return folder,session,namespace['facebook_scan']

    def test_future_clone_retains_late_description_duplicate_after_retry(self):
        next_url='https://graph.facebook.com/v24.0/123/videos?after=same-cursor&fields=id%2Ctitle%2Cdescription%2Cpermalink_url'
        folder,session,scan=self.scan_fixture([response(200,{'data':[{'id':'1'}],'paging':{'next':next_url}}),response(500,{'error':{'code':1}}),response(200,{'data':[{'id':'2'}]}),response(200,{'1':{'id':'1','title':'ordinary','description':'plain'},'2':{'id':'2','title':'ordinary','description':'specific late topic phrase'}})])
        result=scan('ignored')
        self.assertEqual(result['scanned'],2)
        self.assertEqual([x['video_id'] for x in result['topic_matches']],['2'])
        self.assertTrue(result['complete'])
        self.assertEqual(result['enumeratedIds'],2)
        self.assertEqual(session.get.call_args_list[1].kwargs['params']['limit'],'100')
        saved=json.loads((folder/'facebook-inventory.json').read_text())
        self.assertEqual([x['video_id'] for x in saved],['1','2'])
        self.assertEqual(session.get.call_args_list[2],session.get.call_args_list[3])

    def test_foreign_pagination_cannot_receive_authorization_header(self):
        for url in ('https://attacker.invalid/videos','http://graph.facebook.com/v24.0/123/videos','https://graph.facebook.com/v24.0/999/videos'):
            with self.subTest(url=url):
                folder,session,scan=self.scan_fixture([response(200,{'data':[{'id':'1'}],'paging':{'next':url}})])
                with self.assertRaisesRegex(RuntimeError,'unexpected pagination endpoint'):scan('ignored')
                self.assertEqual(session.get.call_count,2)
                self.assertFalse((folder/'facebook-inventory.json').exists())

    def test_repeated_time_boundary_cannot_finish_partial_inventory(self):
        url='https://graph.facebook.com/v24.0/123/videos?after=cursor'
        folder,session,scan=self.scan_fixture([response(200,{'data':[{'id':'1'}],'paging':{'next':url}}),response(200,{'data':[{'id':'1'}],'paging':{'next':url}})])
        with self.assertRaisesRegex(RuntimeError,'prove progress'):scan('ignored')
        self.assertEqual(session.get.call_count,3)
        self.assertFalse((folder/'facebook-inventory.json').exists())

    def test_unresolved_metadata_cannot_save_complete_inventory(self):
        folder,session,scan=self.scan_fixture([response(200,{'data':[{'id':'1'},{'id':'2'}]}),response(200,{'1':{'id':'1'}})])
        with self.assertRaisesRegex(RuntimeError,'incomplete'):scan('ignored')
        self.assertFalse((folder/'facebook-inventory.json').exists())

    def test_legitimately_empty_metadata_remains_in_complete_inventory(self):
        folder,session,scan=self.scan_fixture([response(200,{'data':[{'id':'1'},{'id':'2'}]}),response(200,{'1':{'id':'1'},'2':{'id':'2'}})])
        result=scan('ignored')
        self.assertTrue(result['complete'])
        self.assertEqual(result['scanned'],2)
        self.assertEqual(len(json.loads((folder/'facebook-inventory.json').read_text())),2)

if __name__=='__main__':unittest.main()
