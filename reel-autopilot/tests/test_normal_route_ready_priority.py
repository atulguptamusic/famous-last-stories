"""Offline coordinator ordering: future direct releases do not inherit a US hold."""
import json,types,unittest
from pathlib import Path
from unittest.mock import Mock,patch
import test_coordinator as fixtures
C=fixtures.C


class NormalReadyPriorityTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.CoordinatorStateTests();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.old,self.old_project=self.fixture.run_record('20261003T070000Z')
        self.new,self.new_project=self.fixture.run_record('20261003T080000Z')
        self.new['createdAt']='2026-10-03T08:00:00+00:00'
        self.activation=self.fixture.root/'state/normal-route-policy/activation.json'
        fixtures.write(self.activation,{'offline':True})
        self.binding=dict(path=str(self.activation),sha256='b'*64)
        self.new['normalRoutePolicy']=self.binding;C.put(self.new)
        self.old_path=self.fixture.root/'runs'/self.old['id']/'run.json';self.old_before=self.old_path.read_bytes()
        self.policy=dict(self.binding,record={'offline':True},bindingKey='normalRoutePolicy')
        self.normal=types.SimpleNamespace(policy=Mock(return_value=self.policy),exception_for=Mock(return_value=self.policy))
        self.publish=Mock(return_value=dict(status='PUBLISHED_VERIFIED',facebook='https://www.facebook.com/reel/123/',youtube='https://www.youtube.com/shorts/fixture'))
        self.pub=types.SimpleNamespace(pre_reservation_runtime=lambda project:{'status':'PASS'},publish_project=self.publish)
        patch.object(C,'module',side_effect=lambda name,path:self.normal if path.name=='normal_route_policy.py' else self.pub).start()

    def test_future_normal_first_old_us_record_unchanged(self):
        result=C.publish()
        self.assertEqual(result['id'],self.new['id'])
        self.assertEqual(result['status'],'PUBLISHED_VERIFIED')
        self.assertEqual(self.publish.call_args.args[1]['id'],self.new['id'])
        self.assertEqual(self.old_path.read_bytes(),self.old_before)
        self.assertEqual(C.publications()[0]['id'],self.new['id'])
        self.normal.exception_for.assert_called_once_with(self.new_project,new=True)

    def test_no_active_policy_preserves_original_oldest_order(self):
        self.activation.unlink()
        result=C.publish()
        self.assertEqual(result['id'],self.old['id'])
        self.normal.policy.assert_not_called();self.normal.exception_for.assert_not_called()
        self.assertEqual(self.publish.call_args.args[1]['id'],self.old['id'])

    def test_explicit_immediate_old_run_selection_unchanged(self):
        request=dict(overrideMinimumGapForThisRun=False,userInstruction='post now',sha256='c'*64)
        with patch.object(C,'_immediate_request',return_value=request):result=C.publish((self.old['id'],'/offline/immediate.json'))
        self.assertEqual(result['id'],self.old['id'])
        self.normal.policy.assert_not_called();self.normal.exception_for.assert_not_called()
        self.assertEqual(self.publish.call_args.args[1]['id'],self.old['id'])
        self.assertNotIn('normalRoutePolicy',self.publish.call_args.args[1])

    def test_malformed_policy_holds_without_upload_reservation_or_record_change(self):
        self.normal.policy.side_effect=AssertionError('Offline malformed protected policy')
        result=C.publish()
        self.assertEqual(result['status'],'NORMAL_ROUTE_POLICY_HELD')
        self.assertFalse(result['publicationReserved'])
        self.publish.assert_not_called();self.assertEqual(C.publications(),[])
        self.assertEqual(self.old_path.read_bytes(),self.old_before)
        self.assertEqual(C.read(self.fixture.root/'runs'/self.new['id']/'run.json')['status'],'READY')

    def test_mismatched_future_binding_holds_without_falling_back(self):
        self.normal.exception_for.return_value=dict(self.policy,sha256='0'*64)
        result=C.publish()
        self.assertEqual(result['status'],'NORMAL_ROUTE_POLICY_HELD')
        self.publish.assert_not_called();self.assertEqual(C.publications(),[])
        self.assertEqual(self.old_path.read_bytes(),self.old_before)

    def test_priority_does_not_override_missing_slot(self):
        with patch.object(C,'due_slot',return_value=None):result=C.publish()
        self.assertEqual(result['status'],'WAITING_FOR_SLOT')
        self.publish.assert_not_called();self.assertEqual(C.publications(),[])


if __name__=='__main__':unittest.main()
