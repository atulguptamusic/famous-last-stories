"""Offline route-exception integration; no upload or network calls."""
import json
from pathlib import Path
import types
import unittest
from unittest.mock import Mock, patch

import test_publisher_runtime as runtime
import test_publisher_finalization as finalization
import test_route_readiness_hook as hook
import test_one_run_direct_route as authority


class DirectPublisherIntegration(unittest.TestCase):
    def fixture(self):
        value=runtime.PublisherRuntimeTests();value.setUp();self.addCleanup(value.doCleanups)
        return value

    def binding(self, fixture):
        path=fixture.root/'state/one-run-direct-route/fixture.json'
        path.parent.mkdir(parents=True);path.write_text('{"testOnly":true}')
        return {'path':str(path),'sha256':runtime.P.sha(path),
                'record':{'expectedExitCountry':'IN','expectedExitIp':'72.60.99.153'}}

    def test_prepared_exception_pins_route_authority_and_preserves_upload_guards(self):
        fixture=self.fixture();binding=self.binding(fixture)
        direct=types.SimpleNamespace(exception_for=lambda project:binding)
        with patch.object(runtime.P,'direct_route_module',return_value=direct):
            folder=fixture.prepare_from_foreign_cwd()
        approval=runtime.P.read(folder/'authorization.json')
        self.assertEqual(approval['oneRunDirectRoute'],{k:binding[k] for k in ('path','sha256')})
        self.assertEqual(approval['requiredUploadCountry'],'IN')
        self.assertEqual(approval['requiredExitIp'],'72.60.99.153')
        self.assertFalse(approval['directFallbackAllowed'])
        self.assertEqual(approval['maximumNewUploadsPerPlatform'],1)
        self.assertFalse(approval['modifyExistingUploads'])
        evidence=runtime.P.read(folder/'gate-inputs.json')
        self.assertEqual(evidence[binding['path']],binding['sha256'])
        helper=Path(runtime.P.__file__).with_name('one_run_direct_route.py')
        self.assertEqual(evidence[str(helper)],runtime.P.sha(helper))
        launcher=(fixture.project/'scripts/us-route.py').read_text()
        self.assertIn('one_run_direct_route.py',launcher)
        self.assertNotIn('us_proxy.py',launcher)
        generated=(fixture.project/'scripts/publish.py').read_text()
        self.assertIn('direct_route.assert_environment(PROJECT)',generated)
        self.assertIn("standing['requiredUploadCountry']=='US'",generated)
        self.assertIn("digest==DIGEST==approval['approvedSha256']",generated)
        self.assertIn("'Reviewed evidence changed: '",generated)
        self.assertIn(".open('x')",generated)
        compile(generated,'<direct-publisher-fixture>','exec')
        compile(launcher,'<direct-launcher-fixture>','exec')

    def test_unmatched_project_generates_original_us_route(self):
        fixture=self.fixture()
        folder=fixture.prepare_from_foreign_cwd()
        approval=runtime.P.read(folder/'authorization.json')
        self.assertNotIn('oneRunDirectRoute',approval)
        self.assertEqual(approval['requiredUploadCountry'],'US')
        self.assertIn('us_proxy.py',(fixture.project/'scripts/us-route.py').read_text())

    def test_real_helper_accepts_real_preparation_under_group_write_umask(self):
        fixture=authority.DirectRouteTests();fixture.setUp();self.addCleanup(fixture.tearDown)
        P=runtime.P;D=authority.D
        with patch.multiple(P,ROOT=fixture.root,WORK=fixture.work),patch.object(P,'direct_route_module',return_value=D):
            standing=P.read(fixture.root/'config/authorization.json')
            standing.update(userInstruction='standing owner test fixture',youtubeChannelId='fixture-channel',facebookPageId='fixture-page')
            fixture.save(fixture.root/'config/authorization.json',standing)
            fixture.record['authorizationSha256']=P.sha(fixture.root/'config/authorization.json')
            delivery=P.read(fixture.project/'delivery.json')
            delivery.update(compositionId='DirectFixture',title='George Harrison fixture',durationSeconds=24)
            fixture.save(fixture.project/'delivery.json',delivery)
            fixture.save(fixture.project/'output/post-draft.json',dict(title='George fixture',youtubeTitle='George fixture #Shorts',youtubeDescription='Fixture',facebookDescription='Fixture'))
            for key,relative in [('deliverySha256','delivery.json'),('postDraftSha256','output/post-draft.json')]:
                fixture.record[key]=P.sha(fixture.project/relative)
            fixture.save(fixture.manifest,fixture.record)
            fixture.save(fixture.project/'qa/autopilot-gate.json',dict(status='READY_TO_PUBLISH',videoSha256=fixture.record['videoSha256'],authorizationSha256=fixture.record['authorizationSha256'],evidenceSha256={}))
            fixture.save(fixture.project/'qa/cover-selection.json',dict(sha256=P.sha(fixture.cover)))
            fixture.save(fixture.project/'research/autopilot-topic.json',dict(artistTerms=['George Harrison'],duplicateTerms=['fixture haircut story','another fixture topic']))
            (fixture.project/'scripts').mkdir()
            import os
            old=os.umask(0o002)
            try:folder=P.prepare(fixture.project,fixture.run)
            finally:os.umask(old)
            self.assertEqual((folder/'authorization.json').stat().st_mode&0o777,0o600)
            self.assertEqual(D.exception_for(fixture.project)['sha256'],D._sha(fixture.manifest))
            self.assertTrue(D.route_ok(fixture.project,fixture.proof()))

    def test_finalizer_records_actual_normal_route_and_rejects_unverified_route(self):
        fixture=finalization.PublisherFinalizationTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        P=finalization.P
        binding={'path':'/fixture/authority.json','sha256':'a'*64,'record':{}}
        route={'mode':'direct','country':'IN','ip':'72.60.99.153','proxyUsed':False}
        for platform in ('facebook','youtube'):
            fixture.file(fixture.publish/(platform+'-run.log'),(json.dumps({'exit_check':route})+'\n').encode())
        direct=types.SimpleNamespace(exception_for=lambda project:binding,
                                     route_ok=lambda project,value:value==route)
        with patch.object(P,'direct_route_module',return_value=direct):
            result=fixture.finalize()
        self.assertEqual(result['uploadRoutes']['youtube']['country'],'IN')
        self.assertEqual(result['oneRunDirectRoute'],{k:binding[k] for k in ('path','sha256')})
        (fixture.publish/'final-receipt.json').unlink()
        fixture.file(fixture.publish/'youtube-run.log',b'{"exit_check":{"country":"US"}}\n')
        with patch.object(P,'direct_route_module',return_value=direct):
            with self.assertRaisesRegex(AssertionError,'normal upload route'):
                fixture.finalize()
        self.assertFalse((fixture.publish/'final-receipt.json').exists())

    def test_coordinator_exact_route_failure_spends_no_upload_or_slot(self):
        fixture=hook.RouteReadinessHookTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        binding={'path':'/fixture/authority.json','sha256':'a'*64}
        direct=types.SimpleNamespace(exception_for=Mock(return_value=binding),
                                     check=Mock(return_value={'status':'ROUTE_NOT_READY'}))
        fixture.pub.direct_route_module=lambda:direct
        result=hook.C.publish()
        self.assertEqual(result['status'],'ROUTE_NOT_READY')
        self.assertEqual(hook.C.publications(),[])
        fixture.publish.assert_not_called();fixture.route.assert_not_called()
        direct.exception_for.assert_called_once_with(fixture.project,new=True)

    def test_coordinator_direct_pass_uses_same_single_publisher(self):
        fixture=hook.RouteReadinessHookTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        binding={'path':'/fixture/authority.json','sha256':'a'*64}
        direct=types.SimpleNamespace(exception_for=Mock(return_value=binding),
                                     check=Mock(return_value={'status':'PASS'}))
        fixture.pub.direct_route_module=lambda:direct
        result=hook.C.publish()
        self.assertEqual(result['status'],'PUBLISHED_VERIFIED')
        fixture.publish.assert_called_once();fixture.route.assert_not_called()
        self.assertEqual(fixture.publish.call_args.args[1]['oneRunDirectRoute'],binding)
        self.assertEqual(len(hook.C.publications()),1)


if __name__=='__main__':unittest.main()
