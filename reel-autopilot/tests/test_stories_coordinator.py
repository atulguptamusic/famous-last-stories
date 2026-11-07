"""Offline checks for supplementary Stories; no accounts or live workers."""
import contextlib
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

BASE=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('stories_coordinator_test',BASE/'scripts/control.py')
C=importlib.util.module_from_spec(spec);spec.loader.exec_module(C)

class StoriesCoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.work=Path(self.temp.name);self.root=self.work/'reel-autopilot'
        for folder in ['config','state','runs','scripts']:(self.root/folder).mkdir(parents=True)
        (self.root/'scripts/facebook_stories.py').write_text('# Offline fixture only')
        self.clock=datetime(2026,10,3,19,tzinfo=timezone.utc)
        self.config=json.loads((BASE/'tests/fixtures/legacy-settings.json').read_text())
        self.auth={'authorized':True,'enabled':True,'futureReels':True,'enabledAt':'2026-10-03T18:10:00+00:00',
                   'existingRunIds':['20261003T140305Z'],'requiredUploadCountry':'US','requiredExitIp':'23.27.60.34',
                   'facebookPageId':'fixture-page','directFallbackAllowed':False,'schedulingAllowed':False,
                   'maxNewStoryContainersPerRun':1}
        self.addCleanup(patch.stopall)
        patch.object(C,'ROOT',self.root).start();patch.object(C,'WORK',self.work).start()
        patch.object(C,'NOW',lambda:self.clock).start();patch.object(C,'assert_enabled',lambda:self.config).start()
        self.notice=Mock();patch.object(C,'notify',self.notice).start()
        C.write(self.root/'config/settings.json',self.config)
        C.write(self.root/'config/facebook-stories-authorization.json',self.auth)
        self.helper=Mock(return_value={'status':'PUBLISHED_VERIFIED','success':True,'url':'https://example.test/story'})
        patch.object(C,'module',lambda *args:types.SimpleNamespace(share_facebook_story=self.helper)).start()

    def record(self,rid='20261003T140305Z',when='2026-10-03T18:00:21+00:00',status='PUBLISHED_VERIFIED'):
        project=self.work/('remotion-auto-'+rid);project.mkdir()
        run={'id':rid,'status':status,'createdAt':'2026-10-03T14:03:05+00:00','projectPath':str(project),
             'receipt':{'status':status,'sha256':'approved-fixture','verifiedAt':when,'facebook':'https://www.facebook.com/reel/123/'},
             'archive':{'status':'complete','releasedLocalBytes':123},'title':'fixture'}
        C.put(run);return run

    def test_scope_current_explicit_and_future_publications_only(self):
        explicit=self.record();self.assertTrue(C.story_scope(explicit,self.auth))
        old=self.record('20261003T130000Z');self.assertFalse(C.story_scope(old,self.auth))
        future=self.record('20261003T162010Z','2026-10-03T18:11:00+00:00')
        self.assertTrue(C.story_scope(future,self.auth),'An existing producer published after authorization gets a Story')
        future['status']='READY';self.assertFalse(C.story_scope(future,self.auth))

    def test_success_never_changes_verified_run_archive_or_ledger(self):
        run=self.record();original=C.read(self.root/'runs'/run['id']/'run.json')
        C.write(self.root/'state/publications.json',[{'id':run['id'],'status':'PUBLISHED_VERIFIED'}])
        result=C.share_story(run['id'])
        self.assertEqual(result['status'],'PUBLISHED_VERIFIED');self.helper.assert_called_once()
        self.assertEqual(C.read(self.root/'runs'/run['id']/'run.json'),original)
        self.assertEqual(C.publications(),[{'id':run['id'],'status':'PUBLISHED_VERIFIED'}])
        self.assertEqual(self.notice.call_args.args[1],'recovered')

    def test_story_hold_preserves_core_publication(self):
        run=self.record();original=C.read(self.root/'runs'/run['id']/'run.json')
        self.helper.return_value={'status':'HELD','success':False}
        self.assertEqual(C.share_story(run['id'])['status'],'HELD')
        self.assertEqual(C.read(self.root/'runs'/run['id']/'run.json'),original)
        self.assertEqual(self.notice.call_args.args[1],'attention')

    def test_ram_cleanup_hold_reports_separately_from_successful_story(self):
        run=self.record()
        for cleanup_status in ['HELD','DEFERRED','COMPLETE_WITH_SAFE_HOLDS']:
            with self.subTest(status=cleanup_status):
                self.notice.reset_mock()
                self.helper.return_value={'status':'PUBLISHED_VERIFIED','success':True,'url':'https://www.facebook.com/stories/123/','ramCleanup':{'status':cleanup_status}}
                result=C.share_story(run['id'])
                self.assertEqual(result['status'],'PUBLISHED_VERIFIED')
                self.assertEqual(C.read(self.root/'runs'/run['id']/'run.json')['status'],'PUBLISHED_VERIFIED')
                self.assertEqual([call.args[1]for call in self.notice.call_args_list],['recovered','attention'])

    def test_helper_exception_backoff_does_not_repeat_immediately(self):
        run=self.record();self.helper.side_effect=RuntimeError('offline uncertainty')
        self.assertEqual(C.share_story(run['id'])['status'],'STORY_CHECK_HELD')
        self.assertIsNone(C._pending_story([run]));self.helper.assert_called_once()
        self.assertEqual(C.read(self.root/'runs'/run['id']/'run.json')['status'],'PUBLISHED_VERIFIED')

    def test_archive_lock_contention_defers_without_starting_helper(self):
        run=self.record()
        @contextlib.contextmanager
        def lock(name):yield name!='archive'
        with patch.object(C,'lock',lock):result=C.share_story(run['id'])
        self.assertEqual(result['status'],'DEFERRED_ARCHIVE');self.helper.assert_not_called()
        self.assertEqual(C.read(self.root/'runs'/run['id']/'run.json')['archive']['status'],'complete')

    def test_publisher_lock_contention_prevents_parallel_story(self):
        run=self.record()
        @contextlib.contextmanager
        def lock(name):yield False
        with patch.object(C,'lock',lock):self.assertEqual(C.share_story(run['id'])['status'],'ALREADY_RUNNING')
        self.helper.assert_not_called()

    def test_existing_minute_publisher_checks_story_with_no_ready_reels(self):
        self.record();result=C.publish()
        self.assertEqual(result['status'],'PUBLISHED_VERIFIED');self.helper.assert_called_once()
        self.assertFalse((self.root/'state/publications.json').exists(),'Story creates no extra Reel ledger entry')

    def test_youtube_cooldown_does_not_block_supplementary_story(self):
        self.record();C.write(self.root/'state/platform-hold.json',{'until':'2026-10-04T08:00:00+00:00'})
        result=C.publish();self.assertEqual(result['status'],'PLATFORM_COOLDOWN')
        self.assertEqual(result['facebookStory']['status'],'PUBLISHED_VERIFIED');self.helper.assert_called_once()

    def test_pending_or_reconciling_story_never_blocks_ready_reel_and_backs_off(self):
        old=self.record();future=self.record('20261003T162010Z',status='READY')
        publication={'status':'PUBLISHED_VERIFIED','sha256':'approved-fixture','verifiedAt':self.clock.isoformat(),
                     'facebook':'https://www.facebook.com/reel/123/','youtube':'https://www.youtube.com/shorts/fixture'}
        for story_status in ['PENDING','RECONCILE_REQUIRED']:
            with self.subTest(status=story_status):
                # Reset only isolated test fixtures; no live run is touched.
                fresh=dict(future,status='READY');C.put(fresh)
                (self.root/'state/publications.json').unlink(missing_ok=True)
                self.helper.reset_mock();self.helper.return_value={'status':story_status,'success':False}
                C.write(C.story_folder(old)/'receipt.json',{'status':story_status,'success':False,'runId':old['id'],'sha256':'approved-fixture'})
                (C.story_folder(old)/'coordinator.json').unlink(missing_ok=True)
                core=Mock(return_value=publication)
                with patch.object(C,'module',lambda *args:types.SimpleNamespace(pre_reservation_runtime=lambda project:{'status':'PASS'},publish_project=core,share_facebook_story=self.helper)):
                    result=C.publish()
                self.assertEqual(result['id'],future['id']);self.assertEqual(result['status'],'PUBLISHED_VERIFIED')
                self.assertEqual(result['facebookStory']['status'],story_status);core.assert_called_once()
                self.helper.assert_called_once() # A second Story cannot overrun the service's deadline.
                state=C.read(C.story_folder(old)/'coordinator.json')
                self.assertEqual(state['nextCheckAt'],'2026-10-03T19:15:00+00:00')
                self.assertFalse(C.story_due(old,self.auth))

    def test_future_core_post_gets_story_and_auxiliary_failure_does_not_downgrade_it(self):
        run=self.record('20261003T162010Z',status='READY')
        self.helper.side_effect=RuntimeError('offline Story helper failure')
        publication={'status':'PUBLISHED_VERIFIED','sha256':'approved-fixture','verifiedAt':self.clock.isoformat(),'facebook':'https://www.facebook.com/reel/123/','youtube':'https://www.youtube.com/shorts/fixture'}
        core=Mock(return_value=publication)
        with patch.object(C,'module',lambda *args:types.SimpleNamespace(pre_reservation_runtime=lambda project:{'status':'PASS'},publish_project=core,share_facebook_story=self.helper)):
            result=C.publish()
        self.assertEqual(result['status'],'PUBLISHED_VERIFIED');core.assert_called_once();self.helper.assert_called_once()
        self.assertEqual(C.read(self.root/'runs'/run['id']/'run.json')['receipt'],publication)
        self.assertEqual(len(C.publications()),1)

    def test_story_archive_deferral_does_not_stall_another_ready_core_reel(self):
        old=self.record();future=self.record('20261003T162010Z',status='READY')
        publication={'status':'PUBLISHED_VERIFIED','sha256':'approved-fixture','verifiedAt':self.clock.isoformat(),'facebook':'https://www.facebook.com/reel/123/','youtube':'https://www.youtube.com/shorts/fixture'}
        core=Mock(return_value=publication)
        @contextlib.contextmanager
        def lock(name):yield name!='archive'
        with patch.object(C,'lock',lock),patch.object(C,'module',lambda *args:types.SimpleNamespace(pre_reservation_runtime=lambda project:{'status':'PASS'},publish_project=core,share_facebook_story=self.helper)):
            result=C.publish()
        self.assertEqual(result['id'],future['id']);self.assertEqual(result['status'],'PUBLISHED_VERIFIED')
        core.assert_called_once();self.helper.assert_not_called()
        self.assertEqual(C.read(C.story_folder(old)/'coordinator.json')['status'],'DEFERRED_ARCHIVE')

    def test_unreadable_story_receipt_preserves_the_main_queue(self):
        run=self.record();folder=C.story_folder(run);folder.mkdir()
        (folder/'receipt.json').write_text('{interrupted')
        self.assertEqual(C.publish()['status'],'NOTHING_READY');self.helper.assert_not_called()
        self.assertEqual(C.read(folder/'coordinator.json')['status'],'STORY_STATE_UNREADABLE')

    def test_native_story_query_is_preserved_but_notification_uses_plain_reel_link(self):
        run=self.record();self.helper.return_value={'status':'PUBLISHED_VERIFIED','success':True,'url':'https://www.facebook.com/stories/123/456/?view_single=1'}
        C.share_story(run['id'])
        self.assertEqual(self.notice.call_args.kwargs['links'],[run['receipt']['facebook']])

    def test_held_or_verified_receipt_stops_automatic_replays(self):
        run=self.record();folder=C.story_folder(run)
        for status in ['PUBLISHED_VERIFIED','HELD','NEEDS_STORY_CUT']:
            C.write(folder/'receipt.json',{'status':status,'success':status=='PUBLISHED_VERIFIED','runId':run['id'],'sha256':'approved-fixture',
                                         'uploadRoute':{'country':'US','ip':'23.27.60.34','expected_ip_matched':True}})
            self.assertIsNone(C._pending_story([run]))
        self.helper.assert_not_called()

    def test_api_success_before_route_stamp_is_reconciled_read_only(self):
        run=self.record();C.write(C.story_folder(run)/'receipt.json',{'status':'PUBLISHED_VERIFIED','success':True,'runId':run['id'],'sha256':'approved-fixture'})
        self.assertEqual(C._pending_story([run])[0]['id'],run['id'])

    def test_status_reads_sidecars_without_archive_run_overwrite(self):
        run=self.record();C.write(C.story_folder(run)/'receipt.json',{'status':'PUBLISHED_VERIFIED','url':'https://example.test/story'})
        C.put(run) # Same stale snapshot the archive worker would store.
        status=C.status()
        self.assertEqual(status['facebookStories']['runs'][0]['status'],'PUBLISHED_VERIFIED')
        self.assertTrue(status['facebookStories']['enabled']);self.assertTrue(status['facebookStories']['futureReels'])
        self.assertTrue(status['facebookStories']['configurationReadable'])
        self.assertNotIn('facebookStory',C.read(self.root/'runs'/run['id']/'run.json'))

    def test_missing_or_bad_story_config_reports_disabled_without_hiding_main_status(self):
        self.record();path=self.root/'config/facebook-stories-authorization.json'
        for content in [None,'{interrupted','[]']:
            if content is None:path.unlink(missing_ok=True)
            else:path.write_text(content)
            status=C.status();stories=status['facebookStories']
            self.assertFalse(stories['configurationReadable']);self.assertFalse(stories['enabled'])
            self.assertFalse(stories['futureReels']);self.assertFalse(stories['splitLongReels'])
            self.assertTrue(status['enabled']);self.assertIn('runs',status)

    def test_absent_helper_and_disabled_scope_never_start_any_command(self):
        run=self.record();(self.root/'scripts/facebook_stories.py').unlink()
        self.assertIsNone(C._pending_story([run]));self.helper.assert_not_called()
        (self.root/'scripts/facebook_stories.py').write_text('# Offline fixture')
        self.auth['enabled']=False;C.write(self.root/'config/facebook-stories-authorization.json',self.auth)
        self.assertIsNone(C._pending_story([run]));self.helper.assert_not_called()

    def test_segment_authorization_accepts_only_one_container_per_segment(self):
        self.auth.pop('maxNewStoryContainersPerRun');self.auth.update(splitLongReels=True,maxNewStoryContainersPerSegment=1)
        C.write(self.root/'config/facebook-stories-authorization.json',self.auth)
        self.assertEqual(C.stories_authorization()['maxNewStoryContainersPerSegment'],1)
        self.auth['maxNewStoryContainersPerSegment']=2;C.write(self.root/'config/facebook-stories-authorization.json',self.auth)
        with self.assertRaises(AssertionError):C.stories_authorization()

if __name__=='__main__':unittest.main()
