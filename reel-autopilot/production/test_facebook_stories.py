"""Offline checks for Story ownership, approved media and uncertain mutations."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
import shutil
import subprocess
from unittest.mock import patch

import requests

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/facebook_stories.py'
spec = importlib.util.spec_from_file_location('fls_facebook_stories', SCRIPT)
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)


class FakeAPI:
    def __init__(self, story=None, wrong_page=False, fail=None):
        self.calls = []
        self.story = story
        self.wrong_page = wrong_page
        self.fail = fail
        self.finished = False

    def identity(self):
        self.calls.append(('GET', 'identity'))
        s.require(not self.wrong_page, 'WRONG_PAGE')

    def stories(self):
        self.calls.append(('GET', 'stories'))
        if self.story:
            return [self.story]
        if self.finished:
            return [story()]
        return []

    def start(self):
        self.calls.append(('POST', 'start'))
        if self.fail == 'start':
            raise s.StoryHold('UNCERTAIN_MUTATION')
        return '9002', 'https://rupload.facebook.com/video-upload/v24.0/9002'

    def transfer(self, url, file):
        self.calls.append(('POST', 'transfer'))
        if self.fail == 'transfer':
            raise s.StoryHold('UNCERTAIN_MUTATION')
        file.read()

    def ready(self, video_id, sleep=None):
        self.calls.append(('GET', 'ready'))
        return {'id': video_id, 'status': {'video_status': 'ready'}}

    def finish(self, video_id):
        self.calls.append(('POST', 'finish'))
        if self.fail == 'finish':
            raise s.StoryHold('UNCERTAIN_MUTATION')
        self.finished = True
        return '7003'

    def inspect(self, video_id):
        self.calls.append(('GET', 'inspect'))
        return {'id': video_id, 'status': {'video_status': 'processing'}}

    def remaining(self):
        return 100


def story(media='9002', post='7003', status='PUBLISHED'):
    return dict(media_id=media, post_id=post, status=status, media_type='video',
                url='https://www.facebook.com/stories/106862918927256/token/?view_single=1')


class StoriesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.work = Path(self.temp.name)
        self.root = self.work / 'reel-autopilot'
        self.project = self.work / 'project'
        self.run_id = '20261003T140305Z'
        self.evidence = self.root / 'runs' / self.run_id / 'facebook-stories'
        self.video = self.project / 'output/reel.mp4'
        self.video.parent.mkdir(parents=True)
        self.video.write_bytes(b'approved-source-video')
        import hashlib
        self.sha = hashlib.sha256(self.video.read_bytes()).hexdigest()
        self.context = dict(project=self.project, runId=self.run_id, pageId=s.PAGE_ID,
                            sha256=self.sha, sourceReelVideoId='8001', durationSeconds=26.3,
                            video=self.video, evidence=self.evidence, authorizationSha256='a' * 64)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, path, value):
        s.durable(path, value)

    def attempt(self, state='finish-requested', story_id='9002', post_id=None):
        attempt = dict(s.base_receipt(self.context), state=state)
        if story_id:
            attempt['storyVideoId'] = story_id
        if post_id:
            attempt['postId'] = post_id
        self.write(self.evidence / 'attempt.json', attempt)
        return attempt

    def execute(self, api):
        return s.execute(self.context, api, probe=lambda file: 26.3, sleep=lambda seconds: None)

    def test_success_one_fresh_container_and_api_returned_url(self):
        api = FakeAPI()
        receipt = self.execute(api)
        self.assertTrue(receipt['success'])
        self.assertEqual(receipt['storyVideoId'], '9002')
        self.assertEqual(receipt['sourceReelVideoId'], '8001')
        self.assertEqual(receipt['url'], story()['url'])
        self.assertEqual([name for method, name in api.calls if method == 'POST'], ['start', 'transfer', 'finish'])
        self.assertEqual(s.read(self.evidence / 'attempt.json')['state'], 'verified')

    def test_successful_attempt_reconciles_without_any_post(self):
        self.attempt('verified', post_id='7003')
        api = FakeAPI(story=story())
        self.video.unlink()  # Archived source is unnecessary for GET-only reconciliation.
        receipt = self.execute(api)
        self.assertTrue(receipt['success'])
        self.assertFalse(any(method == 'POST' for method, name in api.calls))

    def test_known_finish_response_can_be_reconciled_by_media_id(self):
        self.attempt('finish-requested')
        api = FakeAPI(story=story())
        self.assertTrue(self.execute(api)['success'])
        self.assertFalse(any(method == 'POST' for method, name in api.calls))

    def test_every_uncertain_state_forbids_a_second_post(self):
        for state in ['start-requested', 'container-created', 'transfer-requested', 'transferred', 'finish-requested', 'publish-finalized']:
            with self.subTest(state=state):
                self.attempt(state, story_id=None if state == 'start-requested' else '9002')
                api = FakeAPI()
                with self.assertRaises(s.StoryHold) as caught:
                    self.execute(api)
                self.assertEqual(caught.exception.code, 'UNCERTAIN_MUTATION')
                self.assertFalse(any(method == 'POST' for method, name in api.calls))

    def test_each_failed_mutation_records_uncertainty_before_call(self):
        for action, state in [('start', 'start-requested'), ('transfer', 'transfer-requested'), ('finish', 'finish-requested')]:
            with self.subTest(action=action):
                attempt = self.evidence / 'attempt.json'
                if attempt.exists():
                    attempt.unlink()
                api = FakeAPI(fail=action)
                with self.assertRaises(s.StoryHold):
                    self.execute(api)
                self.assertEqual(s.read(attempt)['state'], state)
                second = FakeAPI()
                with self.assertRaises(s.StoryHold):
                    self.execute(second)
                self.assertFalse(any(method == 'POST' for method, name in second.calls))

    def test_foreign_page_stops_before_attempt(self):
        with self.assertRaises(s.StoryHold) as caught:
            self.execute(FakeAPI(wrong_page=True))
        self.assertEqual(caught.exception.code, 'WRONG_PAGE')
        self.assertFalse((self.evidence / 'attempt.json').exists())

    def test_changed_source_stops_before_post(self):
        self.video.write_bytes(b'different')
        api = FakeAPI()
        with self.assertRaises(s.StoryHold) as caught:
            self.execute(api)
        self.assertEqual(caught.exception.code, 'SOURCE_CHANGED')
        self.assertFalse(any(method == 'POST' for method, name in api.calls))

    def test_existing_ui_shared_story_is_adopted_without_mutation(self):
        api = FakeAPI(story=story(media='8001'))
        result = self.execute(api)
        self.assertEqual(result['newStoryContainers'], 0)
        self.assertFalse(any(method == 'POST' for method, name in api.calls))

    def test_long_source_requires_approved_cut_before_attempt(self):
        self.context['durationSeconds'] = 60.001
        api = FakeAPI()
        with self.assertRaises(s.StoryHold) as caught:
            self.execute(api)
        self.assertEqual(caught.exception.code, 'NEEDS_STORY_CUT')
        self.assertFalse((self.evidence / 'attempt.json').exists())
        self.assertFalse(any(method == 'POST' for method, name in api.calls))

    def test_attempt_for_different_hash_never_mutates(self):
        attempt = self.attempt()
        attempt['sha256'] = 'b' * 64
        self.write(self.evidence / 'attempt.json', attempt)
        api = FakeAPI()
        with self.assertRaises(s.StoryHold) as caught:
            self.execute(api)
        self.assertEqual(caught.exception.code, 'ATTEMPT_MISMATCH')
        self.assertFalse(any(method == 'POST' for method, name in api.calls))

    def fixture_context_files(self):
        authorization = dict(authorized=True, enabled=True, facebookPageId=s.PAGE_ID,
            requiredUploadCountry='US', requiredExitIp='23.27.60.34', directFallbackAllowed=False,
            schedulingAllowed=False, modifyExistingReels=False, maxNewStoryContainersPerRun=1,
            uncertainMutationRetryAllowed=False, maxStoryDurationSeconds=60,
            existingRunIds=[self.run_id], futureReels=True, enabledAt='2026-10-03T18:01:00+00:00')
        final = dict(status='PUBLISHED_VERIFIED', runId=self.run_id, sha256=self.sha,
            facebook='https://www.facebook.com/reel/8001/', verifiedAt='2026-10-03T18:00:21+00:00',
            uploadRoutes={'facebook': {'country': 'US', 'expected_ip_matched': True, 'ip': '23.27.60.34'}})
        facebook = dict(success=True, page_id=s.PAGE_ID, video_id='8001', sha256=self.sha,
            inspection={'id': '8001', 'status': {'publishing_phase': {'publish_status': 'published'}}})
        delivery = dict(published=True, status='PUBLISHED_VERIFIED', sha256=self.sha,
            durationSeconds=26.3, video=str(self.video))
        run = dict(id=self.run_id, status='PUBLISHED_VERIFIED', projectPath=str(self.project),
            videoSha256=self.sha, receipt=final)
        for path, value in [(self.root / 'config/facebook-stories-authorization.json', authorization),
            (self.root / 'runs' / self.run_id / 'run.json', run),
            (self.project / 'publish/final-receipt.json', final),
            (self.project / 'publish/facebook-upload-receipt.json', facebook),
            (self.project / 'delivery.json', delivery)]:
            self.write(path, value)
        return authorization

    def test_disabled_gate_and_unscoped_old_run_stop(self):
        authorization = self.fixture_context_files()
        path = self.root / 'config/facebook-stories-authorization.json'
        for changes in [{'enabled': False}, {'authorized': False}, {'existingRunIds': []}]:
            self.write(path, dict(authorization, **changes))
            with self.assertRaises(s.StoryHold) as caught:
                s.load_context(self.root, self.work, self.project, self.run_id)
            self.assertEqual(caught.exception.code, 'DISABLED')

    def test_verified_receipt_source_hash_mismatch_stops(self):
        self.fixture_context_files()
        path = self.project / 'delivery.json'
        delivery = s.read(path)
        delivery['sha256'] = 'b' * 64
        self.write(path, delivery)
        with self.assertRaises(s.StoryHold) as caught:
            s.load_context(self.root, self.work, self.project, self.run_id)
        self.assertEqual(caught.exception.code, 'SOURCE_EVIDENCE_MISMATCH')

    def test_us_proxy_environment_required(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(s.StoryHold):
                s.proxy_environment()
        route = 'http://redacted:credential@example.test:8114'
        good = {key: route for key in ['HTTPS_PROXY', 'HTTP_PROXY', 'http_proxy', 'https_proxy']}
        good.update(NO_PROXY='', no_proxy='')
        with patch.dict(os.environ, good, clear=True):
            s.proxy_environment()
        with patch.dict(os.environ, dict(good, NO_PROXY='facebook.com'), clear=True):
            with self.assertRaises(s.StoryHold):
                s.proxy_environment()

    def test_token_owned_mode_is_required(self):
        path = self.work / '.secrets/facebook-access-token'
        path.parent.mkdir()
        path.write_text('fake-test-token')
        path.chmod(0o644)
        with self.assertRaises(s.StoryHold):
            s.token_value(self.work)
        path.chmod(0o600)
        self.assertEqual(s.token_value(self.work), 'fake-test-token')

    def test_error_output_does_not_include_tokens_or_raw_meta_message(self):
        class Response:
            ok = False
            status_code = 400
            def json(self):
                return {'error': {'message': 'SECRET_TOKEN proxy-user:proxy-password', 'code': 190, 'error_subcode': 463}}
        with self.assertRaises(s.StoryHold) as caught:
            s.Meta.response(Response())
        error = caught.exception
        output = json.dumps(dict(code=error.code, **error.safe_details))
        self.assertNotIn('SECRET_TOKEN', output)
        self.assertNotIn('proxy-password', output)
        self.assertEqual(error.safe_details, {'httpStatus': 400, 'metaCode': 190, 'metaSubcode': 463})

    def test_network_post_errors_are_safe_and_never_retried(self):
        api = s.Meta('fake-test-token')
        with patch.object(api.session, 'request', side_effect=requests.ConnectionError('SECRET_PASSWORD')) as request:
            with self.assertRaises(s.StoryHold) as caught:
                api.start()
        self.assertEqual(request.call_count, 1)
        self.assertEqual(caught.exception.code, 'UNCERTAIN_MUTATION')
        self.assertNotIn('SECRET_PASSWORD', str(caught.exception))

    def test_transfer_complete_is_sufficient_before_finish(self):
        api = s.Meta('fake-test-token')
        ready = {'id': '9002', 'status': {'video_status': 'processing',
            'uploading_phase': {'status': 'complete'}, 'processing_phase': {'status': 'not_started'}}}
        with patch.object(api, 'inspect', return_value=ready) as inspect:
            self.assertEqual(api.ready('9002', sleep=lambda seconds: None), ready)
        self.assertEqual(inspect.call_count, 1)

    def test_ram_source_reservation_sidecar_survives_local_offload(self):
        run_id = self.run_id + '-test-' + self.work.name
        context = dict(self.context, runId=run_id)
        reserved = Path('/dev/shm') / ('fls-facebook-stories-' + run_id)
        reserved.mkdir(mode=0o700)
        source = reserved / 'reel.mp4'
        source.write_bytes(self.video.read_bytes())
        self.video.unlink()
        reservation = dict(runId=run_id, sha256=self.sha, sourceVideo=str(source), size=source.stat().st_size)
        self.write(self.evidence / 'source-reservation.json', reservation)
        try:
            with s.approved_source(context) as file:
                self.assertEqual(s.digest_file(file), self.sha)
        finally:
            source.unlink()
            reserved.rmdir()

    def test_compound_post_identifier_and_native_url_remain_unchanged(self):
        value = story(post='106862918927256_7003')
        self.assertEqual(s.matching_story([value], '9002', value['post_id']), value)

    def multipart_fixture(self):
        import hashlib
        run_id = self.run_id + '-parts-' + self.work.name
        self.evidence = self.root / 'runs' / run_id / 'facebook-stories'
        context = dict(self.context, runId=run_id, evidence=self.evidence, durationSeconds=80.0, splitLongReels=True)
        parent = Path('/dev/shm') / ('fls-facebook-stories-' + run_id)
        staging = parent / 'segments' / ('story-parts-' + self.sha[:16])
        staging.mkdir(parents=True, mode=0o700)
        parent.chmod(0o700)
        staging.parent.chmod(0o700)
        assets = []
        durations = {}
        for index in [1, 2]:
            source = staging / f'part-{index:03d}.mp4'
            source.write_bytes(('approved-part-' + str(index)).encode())
            sha = hashlib.sha256(source.read_bytes()).hexdigest()
            durations[sha] = 40.0
            assets.append(dict(file=str(source), sha256=sha, index=index,
                startSeconds=(index - 1) * 40.0, endSeconds=index * 40.0,
                durationSeconds=40.0, startFrame=(index - 1) * 1200, endFrame=index * 1200,
                frameCount=1200, sourceFrameCount=2400, sourceDurationSeconds=80.0,
                approvedSha256=self.sha, fps='30/1'))
        def probe(file):
            sha = s.digest_file(file)
            return 80.0 if sha == self.sha else durations[sha]
        self.addCleanup(lambda: __import__('shutil').rmtree(parent))
        return context, assets, probe

    def test_long_reel_publishes_complete_consecutive_parts_once(self):
        context, assets, probe = self.multipart_fixture()
        class MultiAPI(FakeAPI):
            def __init__(self):
                super().__init__()
                self.published = []
                self.current = 0
            def stories(self):
                self.calls.append(('GET', 'stories'))
                return self.published
            def start(self):
                self.calls.append(('POST', 'start'))
                self.current += 1
                return str(9001 + self.current), f'https://rupload.facebook.com/video-upload/v24.0/{9001 + self.current}'
            def finish(self, video_id):
                self.calls.append(('POST', 'finish'))
                post = str(7002 + self.current)
                self.published.append(story(media=video_id, post=post))
                return post
        api = MultiAPI()
        with patch.object(s, 'prepare_assets', return_value=assets):
            result = s.execute_all(context, api, probe=probe, sleep=lambda seconds: None)
        self.assertEqual(result['partCount'], 2)
        self.assertEqual(result['sha256'], self.sha)
        self.assertTrue(result['completeCoverage'])
        self.assertEqual([p['index'] for p in result['parts']], [1, 2])
        self.assertEqual([p['storyVideoId'] for p in result['parts']], ['9002', '9003'])
        self.assertEqual([name for method, name in api.calls if method == 'POST'], ['start', 'transfer', 'finish'] * 2)
        self.assertTrue((self.evidence / 'part-001/attempt.json').exists())
        self.assertTrue((self.evidence / 'part-002/attempt.json').exists())
        before = len(api.calls)
        with patch.object(s, 'prepare_assets', side_effect=AssertionError('No source preparation on reconciliation')):
            verified = s.execute_all(context, api, probe=probe, sleep=lambda seconds: None)
        self.assertTrue(verified['success'])
        self.assertFalse(any(method == 'POST' for method, name in api.calls[before:]))

    def test_uncertain_second_part_never_repeats_or_skips_it(self):
        context, assets, probe = self.multipart_fixture()
        self.write(self.evidence / 'parts-plan.json', dict(runId=context['runId'], approvedSha256=self.sha, parts=assets))
        first = dict(context, evidence=self.evidence / 'part-001',
            segmentFile=Path(assets[0]['file']), segmentSha256=assets[0]['sha256'])
        second = dict(context, evidence=self.evidence / 'part-002',
            segmentFile=Path(assets[1]['file']), segmentSha256=assets[1]['sha256'])
        for child, asset in [(first, assets[0]), (second, assets[1])]:
            child.update({key: asset[key] for key in ['index', 'startFrame', 'endFrame']})
        self.write(first['evidence'] / 'attempt.json', dict(s.base_receipt(first),
            state='verified', storyVideoId='9002', postId='7003'))
        self.write(second['evidence'] / 'attempt.json', dict(s.base_receipt(second), state='start-requested'))
        api = FakeAPI(story=story())
        with self.assertRaises(s.StoryHold) as caught:
            s.execute_all(context, api, probe=probe, sleep=lambda seconds: None)
        self.assertEqual(caught.exception.code, 'UNCERTAIN_MUTATION')
        self.assertFalse(any(method == 'POST' for method, name in api.calls))
        self.assertEqual(len(context['partialParts']), 1)

    def test_gap_in_long_part_map_stops_before_any_api_mutation(self):
        context, assets, probe = self.multipart_fixture()
        assets[1]['startFrame'] += 1
        self.write(self.evidence / 'parts-plan.json', dict(runId=context['runId'], approvedSha256=self.sha, parts=assets))
        api = FakeAPI()
        with self.assertRaises(s.StoryHold) as caught:
            s.execute_all(context, api, probe=probe, sleep=lambda seconds: None)
        self.assertEqual(caught.exception.code, 'SOURCE_EVIDENCE_MISMATCH')
        self.assertFalse(any(method == 'POST' for method, name in api.calls))

    def test_execute_all_keeps_current_legacy_attempt_and_receipt(self):
        self.attempt('verified', post_id='7003')
        api = FakeAPI(story=story())
        result = s.execute_all(self.context, api, probe=lambda file: 26.3, sleep=lambda seconds: None)
        self.assertTrue(result['success'])
        self.assertEqual(result['partCount'], 1)
        self.assertFalse(any(method == 'POST' for method, name in api.calls))
        self.assertFalse((self.evidence / 'part-001/attempt.json').exists())

    def test_partial_verified_prefix_without_next_attempt_remains_pending(self):
        context = dict(self.context, activePartIndex=2, partialParts=[{'success': True}])
        self.assertEqual(s.held_status(context, s.StoryHold('DEADLINE')), 'PENDING')

    def test_known_finish_can_request_read_only_reconciliation(self):
        self.attempt('finish-requested')
        self.assertEqual(s.held_status(self.context, s.StoryHold('UNCERTAIN_MUTATION')), 'RECONCILE_REQUIRED')
        self.attempt('transfer-requested')
        self.assertEqual(s.held_status(self.context, s.StoryHold('UNCERTAIN_MUTATION')), 'HELD')

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg unavailable')
    def test_real_long_assets_integrate_with_source_hash_and_segment_paths(self):
        import hashlib
        context, unused_assets, unused_probe = self.multipart_fixture()
        subprocess.run(['ffmpeg', '-hide_banner', '-nostdin', '-v', 'error', '-y',
            '-f', 'lavfi', '-i', 'color=c=blue:s=540x960:r=30:d=61',
            '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000:duration=61',
            '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-threads', '1',
            '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-ac', '2', '-shortest',
            str(self.video)], check=True, capture_output=True, timeout=45)
        context.update(sha256=hashlib.sha256(self.video.read_bytes()).hexdigest(), durationSeconds=61.0)
        class RealAssetsAPI(FakeAPI):
            def __init__(self):
                super().__init__()
                self.published = []
                self.current = 0
            def stories(self):
                return self.published
            def start(self):
                self.calls.append(('POST', 'start'))
                self.current += 1
                return str(9001 + self.current), f'https://rupload.facebook.com/video-upload/v24.0/{9001 + self.current}'
            def finish(self, video_id):
                self.calls.append(('POST', 'finish'))
                post = str(7002 + self.current)
                self.published.append(story(media=video_id, post=post))
                return post
        # Match the CLI's script module search path without replacing the actual
        # Story-asset implementation or making any network calls.
        import sys
        with patch.object(sys, 'path', [str(SCRIPT.parent)] + sys.path):
            result = s.execute_all(context, RealAssetsAPI(), sleep=lambda seconds: None)
        plan = s.read(self.evidence / 'parts-plan.json')
        self.assertEqual(result['partCount'], 2)
        self.assertEqual(plan['parts'][0]['startFrame'], 0)
        self.assertEqual(plan['parts'][-1]['endFrame'], 1830)
        self.assertTrue(all(part['durationSeconds'] < 60 for part in plan['parts']))
        self.assertTrue(all(part['approvedSha256'] == context['sha256'] for part in plan['parts']))
        self.assertEqual(hashlib.sha256(self.video.read_bytes()).hexdigest(), context['sha256'])
        self.assertTrue(all(part['size'] == Path(part['file']).stat().st_size for part in plan['parts']))
        # Cleanup consumes the actual helper-generated plan, not a fabricated
        # size/path fixture. Only the network-derived receipt is mocked here.
        self.sha = context['sha256']
        authorization = self.fixture_context_files()
        authorization['existingRunIds'] = [context['runId']]
        self.write(self.root / 'config/facebook-stories-authorization.json', authorization)
        run = s.read(self.root / 'runs' / self.run_id / 'run.json')
        run.update(id=context['runId'])
        run['receipt']['runId'] = context['runId']
        self.write(self.root / 'runs' / context['runId'] / 'run.json', run)
        result['uploadRoute'] = {'country': 'US', 'expected_ip_matched': True, 'ip': '23.27.60.34'}
        self.write(context['evidence'] / 'receipt.json', result)
        cleaned = s.cleanup_success_assets(self.root, context['runId'])
        self.assertEqual(cleaned['status'], 'COMPLETE', cleaned)
        self.assertEqual(len(cleaned['removed']), 2)
        self.assertTrue(self.video.exists())

    def cleanup_fixture(self):
        authorization = self.fixture_context_files()
        run_id = self.run_id + '-cleanup-' + self.work.name
        evidence = self.root / 'runs' / run_id / 'facebook-stories'
        context = dict(self.context, runId=run_id, evidence=evidence)
        parent = Path('/dev/shm') / ('fls-facebook-stories-' + run_id)
        parent.mkdir(mode=0o700)
        source = parent / 'reel.mp4'
        source.write_bytes(self.video.read_bytes())
        unknown = parent / 'keep-unknown.txt'
        unknown.write_text('must remain')
        self.addCleanup(lambda: shutil.rmtree(parent))
        authorization['existingRunIds'] = [run_id]
        self.write(self.root / 'config/facebook-stories-authorization.json', authorization)
        run = s.read(self.root / 'runs' / self.run_id / 'run.json')
        run.update(id=run_id)
        run['receipt']['runId'] = run_id
        self.write(self.root / 'runs' / run_id / 'run.json', run)
        receipt = dict(s.base_receipt(context), status='PUBLISHED_VERIFIED', success=True,
            storyVideoId='9002', postId='7003', uploadRoute={'country': 'US',
            'expected_ip_matched': True, 'ip': '23.27.60.34'})
        self.write(evidence / 'receipt.json', receipt)
        self.write(evidence / 'attempt.json', dict(s.base_receipt(context),
            state='verified', storyVideoId='9002', postId='7003', durationSeconds=26.3))
        self.write(evidence / 'source-reservation.json', dict(runId=run_id,
            sha256=self.sha, sourceVideo=str(source), size=source.stat().st_size))
        return context, source, unknown

    def test_cleanup_verified_legacy_source_is_safe_and_idempotent(self):
        context, source, unknown = self.cleanup_fixture()
        result = s.cleanup_success_assets(self.root, context['runId'])
        self.assertEqual(result['status'], 'COMPLETE', result)
        self.assertEqual(len(result['removed']), 1)
        self.assertFalse(source.exists())
        self.assertEqual(unknown.read_text(), 'must remain')
        self.assertTrue((context['evidence'] / 'attempt.json').exists())
        again = s.cleanup_success_assets(self.root, context['runId'])
        self.assertEqual(again['status'], 'COMPLETE')
        self.assertEqual(len(again['missing']), 1)
        self.assertEqual(again['removed'], [])

    def test_cleanup_incomplete_or_non_us_receipt_never_removes_source(self):
        context, source, unknown = self.cleanup_fixture()
        path = context['evidence'] / 'receipt.json'
        receipt = s.read(path)
        for changed in [dict(receipt, success=False, status='HELD'),
                dict(receipt, completeCoverage=False),
                dict(receipt, uploadRoute={'country': 'GB', 'expected_ip_matched': True, 'ip': '23.27.60.34'}),
                dict(receipt, uploadRoute={'country': 'US', 'expected_ip_matched': False, 'ip': '23.27.60.34'})]:
            self.write(path, changed)
            result = s.cleanup_success_assets(self.root, context['runId'])
            self.assertEqual(result['status'], 'HELD')
            self.assertTrue(source.exists())
            self.assertEqual(result['removed'], [])

    def test_cleanup_hash_or_hardlink_mismatch_leaves_file(self):
        context, source, unknown = self.cleanup_fixture()
        source.write_bytes(b'x' * source.stat().st_size)
        result = s.cleanup_success_assets(self.root, context['runId'])
        self.assertEqual(result['status'], 'HELD')
        self.assertTrue(source.exists())
        source.write_bytes(self.video.read_bytes())
        other = source.parent / 'second-link.mp4'
        os.link(source, other)
        result = s.cleanup_success_assets(self.root, context['runId'])
        self.assertEqual(result['status'], 'HELD')
        self.assertTrue(source.exists())
        self.assertTrue(other.exists())

    def test_cleanup_symlink_and_wrong_parent_mode_leave_media(self):
        context, source, unknown = self.cleanup_fixture()
        source.unlink()
        source.symlink_to(self.video)
        result = s.cleanup_success_assets(self.root, context['runId'])
        self.assertEqual(result['status'], 'HELD')
        self.assertTrue(self.video.exists())
        source.unlink()
        source.write_bytes(self.video.read_bytes())
        source.parent.chmod(0o755)
        result = s.cleanup_success_assets(self.root, context['runId'])
        self.assertEqual(result['status'], 'HELD')
        self.assertTrue(source.exists())

    def test_cleanup_long_verified_parts_removes_only_bound_segments(self):
        context, assets, probe = self.multipart_fixture()
        authorization = self.fixture_context_files()
        authorization['existingRunIds'] = [context['runId']]
        self.write(self.root / 'config/facebook-stories-authorization.json', authorization)
        run = s.read(self.root / 'runs' / self.run_id / 'run.json')
        run.update(id=context['runId'])
        run['receipt']['runId'] = context['runId']
        self.write(self.root / 'runs' / context['runId'] / 'run.json', run)
        assets = [dict(a, size=Path(a['file']).stat().st_size) for a in assets]
        self.write(context['evidence'] / 'parts-plan.json', dict(runId=context['runId'], approvedSha256=self.sha, parts=assets))
        parts = [dict(s.base_receipt(context), index=a['index'], segmentSha256=a['sha256'],
            status='PUBLISHED_VERIFIED', success=True) for a in assets]
        receipt = dict(s.base_receipt(context), status='PUBLISHED_VERIFIED', success=True,
            parts=parts, partCount=2, completeCoverage=True,
            uploadRoute={'country': 'US', 'expected_ip_matched': True, 'ip': '23.27.60.34'})
        self.write(context['evidence'] / 'receipt.json', receipt)
        Path(assets[0]['file']).parent.parent.chmod(0o700)
        sentinel = Path(assets[0]['file']).parent / 'unknown.mp4'
        sentinel.write_bytes(b'keep')
        result = s.cleanup_success_assets(self.root, context['runId'])
        self.assertEqual(result['status'], 'COMPLETE', result)
        self.assertEqual(len(result['removed']), 2)
        self.assertTrue(sentinel.exists())
        self.assertTrue(self.video.exists())
        self.assertTrue((context['evidence'] / 'parts-plan.json').exists())
        self.attempt('start-requested', story_id=None)
        self.assertEqual(s.held_status(self.context, s.StoryHold('UNCERTAIN_MUTATION')), 'HELD')


if __name__ == '__main__':
    unittest.main()
