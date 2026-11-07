"""Offline process-supervision tests. No subprocess, upload or network starts."""
import importlib.util
import json
from pathlib import Path
import signal
import subprocess
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

spec=importlib.util.spec_from_file_location('publisher_under_test',Path(__file__).resolve().parents[1]/'scripts/publisher.py')
publisher=importlib.util.module_from_spec(spec);spec.loader.exec_module(publisher)


class PublisherTimeoutTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='offline-publisher-test-')
        self.project=Path(self.tmp.name);(self.project/'publish').mkdir()
        self.proc=Mock(pid=999999,returncode=0)
        self.start=patch.object(publisher.subprocess,'Popen',return_value=self.proc)
        self.popen=self.start.start()
        self.kill_patch=patch.object(publisher.os,'killpg')
        self.kill=self.kill_patch.start()

    def tearDown(self):
        self.start.stop();self.kill_patch.stop();self.tmp.cleanup()

    def test_youtube_budget_includes_processing_and_availability(self):
        publisher.action(self.project,'youtube')
        self.proc.wait.assert_called_once_with(timeout=1500)
        self.assertGreater(1500,90*10+6*15+2*12*5)
        self.assertTrue(self.popen.call_args.kwargs['start_new_session'])
        self.popen.assert_called_once();self.kill.assert_not_called()

    def test_finish_existing_youtube_uses_same_budget(self):
        publisher.action(self.project,'finish_youtube')
        self.proc.wait.assert_called_once_with(timeout=1500)
        self.popen.assert_called_once()

    def test_facebook_and_verification_keep_ten_minute_bound(self):
        for name in ['facebook','preflight','verify','metadata','covers']:
            with self.subTest(action=name):
                self.proc.wait.reset_mock();publisher.action(self.project,name)
                self.proc.wait.assert_called_once_with(timeout=600)

    def test_timeout_stops_whole_group_without_retry(self):
        self.proc.wait.side_effect=[subprocess.TimeoutExpired('offline-test',1500),None,None]
        with self.assertRaisesRegex(RuntimeError,'Reconcile receipt, never repeat'):
            publisher.action(self.project,'youtube')
        self.assertEqual(self.kill.call_args_list[0].args,(999999,signal.SIGTERM))
        self.assertEqual(self.kill.call_args_list[1].args,(999999,signal.SIGKILL))
        self.popen.assert_called_once()

    def test_process_exit_race_preserves_timeout_reconciliation(self):
        self.proc.wait.side_effect=[subprocess.TimeoutExpired('offline-test',1500),None,None]
        self.kill.side_effect=ProcessLookupError
        with self.assertRaisesRegex(RuntimeError,'Reconcile receipt, never repeat'):
            publisher.action(self.project,'youtube')
        self.popen.assert_called_once()

    def test_failing_child_does_not_retry(self):
        self.proc.returncode=1
        with self.assertRaisesRegex(AssertionError,'reconcile existing receipt'):
            publisher.action(self.project,'youtube')
        self.popen.assert_called_once()

    def test_invalid_timeout_never_starts_process(self):
        for timeout in [0,-1,float('nan'),float('inf'),True,'600']:
            with self.subTest(timeout=timeout),self.assertRaises(ValueError):
                publisher.action(self.project,'youtube',timeout=timeout)
        self.popen.assert_not_called()

class StoryPublisherTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='offline-story-publisher-test-');self.addCleanup(self.tmp.cleanup)
        self.work=Path(self.tmp.name);self.root=self.work/'reel-autopilot';self.project=self.work/'remotion-auto-fixture'
        self.rid='20261003T140305Z';self.folder=self.root/'runs'/self.rid/'facebook-stories'
        self.folder.mkdir(parents=True);(self.root/'config').mkdir();self.project.mkdir()
        (self.root/'config/facebook-stories-authorization.json').write_text(json.dumps({'requiredExitIp':'23.27.60.34'}))
        self.run={'id':self.rid,'receipt':{'sha256':'approved-fixture'}}
        self.receipt={'status':'PUBLISHED_VERIFIED','success':True,'runId':self.rid,'sha256':'approved-fixture'}
        self.route={'country':'US','ip':'23.27.60.34','expected_ip_matched':True}
        self.proc=Mock(pid=999999,returncode=0)
        self.addCleanup(patch.stopall)
        patch.object(publisher,'ROOT',self.root).start();patch.object(publisher,'WORK',self.work).start()
        self.popen=patch.object(publisher.subprocess,'Popen',return_value=self.proc).start()
        self.kill=patch.object(publisher.os,'killpg').start()
        self.cleanup=patch.object(publisher,'cleanup_story_ram',return_value={'status':'COMPLETE','removedBytes':10}).start()
    def store_receipt(self):
        (self.folder/'receipt.json').write_text(json.dumps(self.receipt))
        (self.folder/'route-run.log').write_text(json.dumps({'exit_check':self.route})+'\n')
    def test_story_uses_existing_us_wrapper_and_separate_sidecars(self):
        self.store_receipt();result=publisher.share_facebook_story(self.project,self.run)
        command=self.popen.call_args.args[0]
        self.assertEqual(command[1],str(self.project/'scripts/us-route.py'))
        self.assertIn(str(self.root/'scripts/facebook_stories.py'),command)
        self.assertIn('--run-id',command);self.assertEqual(result['uploadRoute'],self.route)
        self.cleanup.assert_called_once_with(self.rid)
        self.assertEqual(result['ramCleanup']['status'],'COMPLETE')
        self.proc.wait.assert_called_once_with(timeout=600)
        self.assertFalse((self.project/'publish').exists(),'Story does not modify the sealed delivery')
    def test_story_route_failure_never_repeats_child(self):
        self.proc.returncode=1
        with self.assertRaisesRegex(RuntimeError,'preserve any attempt'):publisher.share_facebook_story(self.project,self.run)
        self.popen.assert_called_once();self.kill.assert_not_called()
    def test_wrong_reel_identity_is_not_accepted(self):
        self.receipt['sha256']='different';self.store_receipt()
        with self.assertRaisesRegex(AssertionError,'identity differs'):publisher.share_facebook_story(self.project,self.run)
    def test_success_requires_current_exit_success_and_fixed_us_route(self):
        for failure in ['returncode','country','exit']:
            with self.subTest(failure=failure):
                self.proc.returncode=1 if failure=='returncode' else 0
                self.route.update(country='IN' if failure=='country' else 'US',ip='8.8.8.8' if failure=='exit' else '23.27.60.34')
                self.store_receipt()
                with self.assertRaises(AssertionError):publisher.share_facebook_story(self.project,self.run)
    def test_story_held_receipt_leaves_verified_reel_unchanged(self):
        self.receipt.update(status='HELD',success=False);self.proc.returncode=2;self.store_receipt()
        result=publisher.share_facebook_story(self.project,self.run)
        self.assertEqual(result['status'],'HELD');self.assertEqual(self.run['receipt']['sha256'],'approved-fixture')
        self.cleanup.assert_not_called()
    def test_cleanup_failure_cannot_downgrade_story_and_route_is_durable_first(self):
        self.store_receipt()
        def held_cleanup(run_id):
            saved=json.loads((self.folder/'receipt.json').read_text())
            self.assertEqual(saved['uploadRoute'],self.route)
            self.assertTrue(saved['success']);return {'status':'HELD','reason':'offline cleanup failure'}
        self.cleanup.side_effect=held_cleanup
        result=publisher.share_facebook_story(self.project,self.run)
        self.assertEqual(result['status'],'PUBLISHED_VERIFIED');self.assertTrue(result['success'])
        self.assertEqual(result['ramCleanup']['status'],'HELD')
    def test_story_timeout_stops_group_without_retry(self):
        self.proc.wait.side_effect=[subprocess.TimeoutExpired('offline-test',600),None,None]
        with self.assertRaisesRegex(RuntimeError,'verified Reel remains'):publisher.share_facebook_story(self.project,self.run)
        self.assertEqual(self.kill.call_args_list[0].args,(999999,signal.SIGTERM))
        self.assertEqual(self.kill.call_args_list[1].args,(999999,signal.SIGKILL))
        self.popen.assert_called_once()

class StoryRamCleanupAdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='offline-story-cleanup-adapter-');self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);(self.root/'scripts').mkdir()
        self.addCleanup(patch.stopall);patch.object(publisher,'ROOT',self.root).start()
    def test_absent_helper_defers_without_loading_any_code(self):
        with patch.object(publisher.importlib.util,'spec_from_file_location')as spec:
            self.assertEqual(publisher.cleanup_story_ram('fixture')['status'],'DEFERRED')
        spec.assert_not_called()
    def test_missing_cleanup_function_defers_and_exception_remains_auxiliary(self):
        (self.root/'scripts/facebook_stories.py').write_text('# Offline stub')
        spec=types.SimpleNamespace(loader=types.SimpleNamespace(exec_module=Mock()))
        with patch.object(publisher.importlib.util,'spec_from_file_location',return_value=spec),patch.object(publisher.importlib.util,'module_from_spec',return_value=types.SimpleNamespace()):
            self.assertEqual(publisher.cleanup_story_ram('fixture')['status'],'DEFERRED')
        helper=types.SimpleNamespace(cleanup_success_assets=Mock(side_effect=OSError('offline fixture')))
        with patch.object(publisher.importlib.util,'spec_from_file_location',return_value=spec),patch.object(publisher.importlib.util,'module_from_spec',return_value=helper):
            result=publisher.cleanup_story_ram('fixture')
        self.assertEqual(result['status'],'HELD');self.assertEqual(result['errorType'],'OSError')
        helper.cleanup_success_assets.assert_called_once_with(self.root,'fixture')


if __name__=='__main__':unittest.main()
