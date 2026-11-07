"""Offline future direct routing, existing publisher preparation and no replay."""
import importlib.util,json,os,sys,types,unittest
from pathlib import Path
from datetime import datetime,timedelta,timezone
from unittest.mock import patch,Mock
import test_publisher_runtime as runtime
import test_one_direct_route_stories as stories

BASE=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('future_normal_policy_tests',BASE/'scripts/normal_route_policy.py')
N=importlib.util.module_from_spec(spec);spec.loader.exec_module(N)


class FutureNormalRouteTests(unittest.TestCase):
    def setUp(self):
        self.fixture=runtime.PublisherRuntimeTests();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.work=self.fixture.work;self.root=self.fixture.root;self.project=self.fixture.project
        self.now=datetime.now(timezone.utc)
        self.patch=patch.multiple(N,ROOT=self.root,WORK=self.work);self.patch.start();self.addCleanup(self.patch.stop)
        auth=runtime.P.read(self.root/'config/authorization.json')
        auth.update(authorizedBy=N.OWNER,authorized=True,autonomousPublishing=True,requiredUploadCountry='US',directFallbackAllowed=False,facebookSchedulingAllowed=False)
        self.save(self.root/'config/authorization.json',auth)
        self.save(self.root/'config/settings.json',dict(enabled=True))
        self.save(self.root/'config/facebook-stories-authorization.json',dict(authorized=True,enabled=True,schedulingAllowed=False))
        self.record=dict(schemaVersion=1,kind='owner_future_normal_route_policy',authorized=True,authorizedBy=N.OWNER,exactUserInstruction=N.INSTRUCTION,
            effectiveAt=(self.now-timedelta(minutes=3)).isoformat(),requiredMode='direct',expectedExitIp='72.60.99.153',expectedExitCountry='IN',
            facebookStories=True,qualityExceptionUsed=False,overrideMinimumGapForThisRun=False,modifyExistingUploads=False,
            authorizationSha256=N._sha(self.root/'config/authorization.json'),storiesAuthorizationSha256=N._sha(self.root/'config/facebook-stories-authorization.json'))
        self.manifest=self.root/'state/normal-route-policy/activation.json';self.save(self.manifest,self.record)
        self.binding=dict(path=str(self.manifest),sha256=N._sha(self.manifest))
        self.run=dict(id='20261019T150000Z',status='READY',createdAt=(self.now-timedelta(minutes=1)).isoformat(),projectPath=str(self.project),videoSha256=N._sha(self.fixture.video),normalRoutePolicy=self.binding)
        self.run_path=self.root/'runs'/self.run['id']/'run.json';self.save(self.run_path,self.run)
        gate=runtime.P.read(self.project/'qa/autopilot-gate.json');gate['authorizationSha256']=self.record['authorizationSha256'];self.save(self.project/'qa/autopilot-gate.json',gate)
        for path in self.project.rglob('*.json'):path.chmod(0o600)

    def save(self,path,value):
        path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value));path.chmod(0o600)

    def proof(self,**changes):
        return dict(dict(mode='direct',proxyUsed=False,country='IN',ip='72.60.99.153',expected_ip_matched=True,transports='requests + httplib2',normalRoutePolicySha256=self.binding['sha256']),**changes)

    def test_new_binding_preserves_exact_owner_authority(self):
        self.assertEqual(N.policy_for_new_run(self.run['createdAt']),self.binding)
        value=N.exception_for(self.project,new=True)
        self.assertEqual(value['bindingKey'],'normalRoutePolicy')
        self.assertTrue(N.route_ok(self.project,self.proof()))

    def test_old_run_keeps_us_route_even_when_future_policy_exists(self):
        self.run.pop('normalRoutePolicy');self.save(self.run_path,self.run)
        self.assertIsNone(N.exception_for(self.project))
        with patch.object(runtime.P,'direct_route_module',return_value=N):folder=runtime.P.prepare(self.project,self.run)
        self.assertEqual(runtime.P.read(folder/'authorization.json')['requiredUploadCountry'],'US')
        self.assertIn('us_proxy.py',(self.project/'scripts/us-route.py').read_text())

    def test_predating_run_and_unsealed_binding_rejected(self):
        for change in ({'createdAt':(self.now-timedelta(hours=1)).isoformat()},{'normalRoutePolicy':dict(self.binding,sha256='0'*64)}):
            self.save(self.run_path,dict(self.run,**change))
            with self.assertRaises(AssertionError):N.exception_for(self.project,new=True)

    def test_real_preparation_under_group_write_umask(self):
        old=os.umask(0o002)
        try:
            with patch.object(runtime.P,'direct_route_module',return_value=N):folder=runtime.P.prepare(self.project,self.run)
        finally:os.umask(old)
        approval=runtime.P.read(folder/'authorization.json')
        self.assertEqual(approval['normalRoutePolicy'],self.binding)
        self.assertNotIn('oneRunDirectRoute',approval)
        self.assertEqual(approval['requiredUploadCountry'],'IN')
        self.assertEqual(approval['requiredExitIp'],'72.60.99.153')
        self.assertEqual((folder/'authorization.json').stat().st_mode&0o777,0o600)
        self.assertEqual(N.exception_for(self.project)['sha256'],self.binding['sha256'])
        self.assertFalse(approval['directFallbackAllowed'])
        self.assertEqual(approval['maximumNewUploadsPerPlatform'],1)
        generated=(self.project/'scripts/publish.py').read_text()
        launcher=(self.project/'scripts/us-route.py').read_text()
        self.assertIn('normal_route_policy.py',launcher)
        self.assertIn('normal_route_policy.py',generated)
        self.assertIn("standing['requiredUploadCountry']=='US'",generated)
        compile(generated,'<normal-publisher>','exec');compile(launcher,'<normal-launcher>','exec')
        provenance=runtime.P.attempt_authorization(approval,N._sha(folder/'authorization.json'))
        self.assertEqual(provenance['normalRoutePolicy'],self.binding)
        self.assertEqual(provenance['ownerRouteInstruction'],N.INSTRUCTION)

    def test_proxy_contamination_and_wrong_marker_rejected(self):
        env={N.MARKER_RUN:self.run['id'],N.MARKER_SHA:self.binding['sha256']}
        with patch.dict(os.environ,env,clear=True):self.assertIsNotNone(N.assert_environment(self.project))
        for extra in ({'HTTPS_PROXY':'http://wrong.invalid:8000'},{'ALL_PROXY':'wrong'},{'NO_PROXY':'*'},{N.MARKER_RUN:'other'}):
            with patch.dict(os.environ,dict(env,**extra),clear=True),self.assertRaises(AssertionError):N.assert_environment(self.project)

    def test_false_us_and_unbound_proofs_rejected(self):
        for change in ({'country':'US'},{'normalRoutePolicySha256':'0'*64},{'proxyUsed':True},{'ip':'23.27.60.34'},{'transports':'requests'}):
            self.assertFalse(N.route_ok(self.project,self.proof(**change)))

    def test_existing_upload_and_reservation_never_replayed(self):
        folder=self.project/'publish';folder.mkdir()
        for name in ('facebook-upload-attempt.json','youtube-upload-receipt.json'):
            path=folder/name;path.write_text('{}')
            with self.assertRaises(AssertionError):N.exception_for(self.project,new=True)
            path.unlink()
        self.save(self.root/'state/publications.json',[dict(id=self.run['id'])])
        with self.assertRaises(AssertionError):N.exception_for(self.project,new=True)

    def test_historical_proof_survives_offload_and_settings_change(self):
        self.fixture.video.unlink();self.save(self.root/'config/settings.json',dict(enabled=False))
        self.assertTrue(N.recorded_route_ok(self.project,self.proof(),self.binding))
        self.assertFalse(N.route_ok(self.project,self.proof()))
        self.assertFalse(N.recorded_route_ok(self.project,self.proof(country='US'),self.binding))

    def test_future_scope_cannot_rewrite_timing_or_review(self):
        for key,value in (('overrideMinimumGapForThisRun',True),('qualityExceptionUsed',True),('exactUserInstruction','keep posting'),('modifyExistingUploads',True)):
            self.save(self.manifest,dict(self.record,**{key:value}))
            with self.assertRaises(AssertionError):N.policy()
        self.save(self.manifest,self.record)

    def test_production_command_clears_proxy_and_preserves_run_binding(self):
        self.run['status']='PRODUCING';self.save(self.run_path,self.run)
        script=self.project/'scripts/make-narration.py';script.write_text('pass\n')
        result=dict(status='PASS',exit_check=self.proof())
        with patch.object(N,'_check_value',return_value=result),patch.object(N.subprocess,'run',return_value=types.SimpleNamespace(returncode=0)) as call,patch.dict(os.environ,{'HTTPS_PROXY':'sensitive','ALL_PROXY':'sensitive'},clear=True):
            self.assertEqual(N.production_command(self.run['id'],[sys.executable,str(script)]),0)
            environment=call.call_args.kwargs['env'];self.assertFalse(any(key in environment for key in N.PROXY_KEYS))
            self.assertEqual(environment[N.MARKER_SHA],self.binding['sha256'])

    def test_real_dual_transport_parameters_and_mismatch_hold(self):
        import requests,httplib2
        session=Mock();session.__enter__=Mock(return_value=session);session.__exit__=Mock(return_value=False)
        first=Mock(status_code=200,text=json.dumps({'ip':'72.60.99.153','country':'IN'}))
        session.get.return_value=first
        transport=Mock();transport.request.return_value=(types.SimpleNamespace(status=200),json.dumps({'ip':'72.60.99.153','country':'IN'}).encode())
        with patch.object(requests,'Session',return_value=session),patch.object(httplib2,'Http',return_value=transport) as factory:
            result=N.check(self.project)
            self.assertEqual(result['status'],'PASS')
            self.assertFalse(session.trust_env)
            self.assertEqual(session.get.call_args.kwargs['proxies'],{})
            self.assertTrue(session.get.call_args.kwargs['verify'])
            self.assertFalse(session.get.call_args.kwargs['allow_redirects'])
            self.assertIsNone(factory.call_args.kwargs['proxy_info'])
            self.assertFalse(factory.call_args.kwargs['disable_ssl_certificate_validation'])
            self.assertFalse(transport.follow_redirects)
            self.assertTrue(N.route_ok(self.project,result['exit_check']))
            transport.request.return_value=(types.SimpleNamespace(status=200),json.dumps({'ip':'23.27.60.34','country':'US'}).encode())
            result=N.check(self.project)
            self.assertEqual(result['status'],'ROUTE_NOT_READY')
            self.assertEqual(result['newUploads'],0)
            self.assertFalse(result['publicationReserved'])

    def test_production_cannot_call_publisher_or_inline_python(self):
        self.run['status']='PRODUCING';self.save(self.run_path,self.run)
        script=self.project/'scripts/publish.py';script.write_text('pass\n')
        for command in ([sys.executable,str(script)],[sys.executable,'-c','pass']):
            with patch.object(N.subprocess,'run') as call,self.assertRaises(AssertionError):N.production_command(self.run['id'],command)
            call.assert_not_called()


class FutureNormalStoryTests(unittest.TestCase):
    def setUp(self):
        self.fixture=stories.OneDirectStoryTests();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        f=self.fixture;self.root=f.root;self.project=f.project;self.work=f.work
        patcher=patch.multiple(N,ROOT=f.root,WORK=f.work);patcher.start();self.addCleanup(patcher.stop)
        patch.object(stories.S,'_direct_route_module',return_value=N).start()
        self.record=dict(schemaVersion=1,kind='owner_future_normal_route_policy',authorized=True,authorizedBy=N.OWNER,exactUserInstruction=N.INSTRUCTION,
            effectiveAt=(f.clock-timedelta(minutes=10)).isoformat(),requiredMode='direct',expectedExitIp='72.60.99.153',expectedExitCountry='IN',
            facebookStories=True,qualityExceptionUsed=False,overrideMinimumGapForThisRun=False,modifyExistingUploads=False,
            authorizationSha256=N._sha(f.root/'config/authorization.json'),storiesAuthorizationSha256=N._sha(f.root/'config/facebook-stories-authorization.json'))
        manifest=f.root/'state/normal-route-policy/activation.json';f.write(manifest,self.record)
        self.binding=dict(path=str(manifest),sha256=N._sha(manifest))
        f.run.update(createdAt=(f.clock-timedelta(minutes=5)).isoformat(),normalRoutePolicy=self.binding)
        f.prepared.pop('oneRunDirectRoute');f.prepared['normalRoutePolicy']=self.binding
        f.write(f.project/'publish/authorization.json',f.prepared)
        f.final.pop('oneRunDirectRoute');f.final['normalRoutePolicy']=self.binding
        f.proof.pop('exceptionSha256');f.proof['normalRoutePolicySha256']=self.binding['sha256']
        f.final['uploadRoutes']={'facebook':f.proof};f.sync_final()

    def test_story_context_and_receipt_bind_future_policy(self):
        context=self.fixture.context();self.assertEqual(context['normalRoutePolicy'],self.binding)
        self.assertNotIn('oneRunDirectRoute',context)
        receipt=stories.S.base_receipt(context)
        self.assertEqual(receipt['normalRoutePolicy'],self.binding)
        self.assertNotIn('oneRunDirectRoute',receipt)

    def test_story_rejects_wrong_policy_and_false_us_proof(self):
        f=self.fixture
        for proof in (dict(f.proof,country='US'),dict(f.proof,normalRoutePolicySha256='0'*64)):
            f.final['uploadRoutes']['facebook']=proof;f.sync_final()
            with self.assertRaises(stories.S.StoryHold):f.context()

    def test_archive_recognizes_completed_future_story_after_offload(self):
        f=self.fixture
        scripts=self.root/'scripts';scripts.mkdir()
        for name in ('normal_route_policy.py','one_run_direct_route.py'):
            (scripts/name).write_text((BASE/'scripts'/name).read_text())
        receipt=dict(status='PUBLISHED_VERIFIED',success=True,runId=f.rid,sha256=f.sha,sourceReelVideoId='8001',normalRoutePolicy=self.binding,uploadRoute=f.proof)
        f.write(f.evidence/'receipt.json',receipt)
        spec=importlib.util.spec_from_file_location('future_normal_archive',BASE/'storage/archive.py');archive=importlib.util.module_from_spec(spec);spec.loader.exec_module(archive)
        publication=dict(run_id=f.rid,video_sha256=f.sha,published_at=f.final['verifiedAt'],facebook=f.final['facebook'])
        with patch.multiple(archive,BASE=self.root/'storage',WORK=self.work):
            self.assertFalse(archive.pending_story_requires_final({'publication':publication}))
            f.video.unlink();f.write(self.root/'config/settings.json',dict(enabled=False))
            self.assertFalse(archive.pending_story_requires_final({'publication':publication}))
            receipt['normalRoutePolicy']=dict(self.binding,sha256='0'*64);f.write(f.evidence/'receipt.json',receipt)
            self.assertTrue(archive.pending_story_requires_final({'publication':publication}))

    def test_coordinator_keeps_completed_future_story_completed(self):
        f=self.fixture;scripts=self.root/'scripts';scripts.mkdir()
        (scripts/'normal_route_policy.py').write_text('fixture only')
        spec=importlib.util.spec_from_file_location('future_normal_control',BASE/'scripts/control.py');C=importlib.util.module_from_spec(spec);spec.loader.exec_module(C)
        receipt=dict(status='PUBLISHED_VERIFIED',success=True,runId=f.rid,sha256=f.sha,normalRoutePolicy=self.binding,uploadRoute=f.proof)
        f.write(f.evidence/'receipt.json',receipt)
        with patch.object(C,'ROOT',self.root),patch.object(C,'module',return_value=N):
            self.assertFalse(C.story_due(f.run,f.auth))
            f.video.unlink();f.write(self.root/'config/settings.json',dict(enabled=False))
            self.assertFalse(C.story_due(f.run,f.auth))


if __name__=='__main__':unittest.main()
