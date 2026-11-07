"""Offline finalization and bounded GET visibility retry; no platform API calls."""
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

BASE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('publisher_finalization_control', BASE / 'scripts/publisher.py')
P = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(P)
RUN = '20261008T064505Z'
FACEBOOK_ID = '2673752149724570'
YOUTUBE_ID = 'rbAr02Cfyqc'


class PublisherFinalizationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.work = Path(temp.name); self.root = self.work / 'reel-autopilot'
        self.project = self.work / ('remotion-auto-beatles-ringo-paul-piano-duet-' + RUN)
        self.publish = self.project / 'publish'; self.publish.mkdir(parents=True)
        (self.project / 'output').mkdir(); (self.root / 'state').mkdir(parents=True)
        mock = patch.object(P, 'ROOT', self.root); mock.start(); self.addCleanup(mock.stop)
        self.video = self.project / 'output/reel.mp4'; self.video.write_bytes(b'Synthetic approved export; never uploaded')
        self.digest = P.sha(self.video); self.cover = self.project / 'output/cover.jpg'
        image = P.Image.new('RGB', (30, 60))
        image.putdata([((x * 7 + y) % 256, (x + y * 3) % 256, (x * 5 + y * 2) % 256)
                       for y in range(60) for x in range(30)])
        image.save(self.cover)
        self.run = {'id': RUN, 'title': 'Ringo fixture', 'videoSha256': self.digest,
                    'projectPath': str(self.project), 'status': 'PUBLICATION_HELD'}
        self.save(self.publish / 'authorization.json', {'runId': RUN, 'approvedSha256': self.digest})
        self.save(self.publish / 'facebook-upload-attempt.json', {'state': 'publish-finalized', 'video_id': FACEBOOK_ID})
        self.save(self.publish / 'facebook-upload-receipt.json', {'success': True, 'video_id': FACEBOOK_ID, 'sha256': self.digest})
        self.save(self.publish / 'youtube-upload-attempt.json', {'state': 'uploaded', 'video_id': YOUTUBE_ID})
        self.save(self.publish / 'youtube-upload-receipt.json', {'success': True, 'video_id': YOUTUBE_ID, 'sha256': self.digest})
        self.save(self.project / 'delivery.json', {'status': 'READY_FOR_REVIEW', 'published': False,
            'video': str(self.video), 'cover': str(self.cover), 'sha256': self.digest})
        self.save(self.project / 'output/post-draft.json', {'title': self.run['title']})
        self.route = {'country': 'US', 'expected_ip_matched': True}
        for platform in ('facebook', 'youtube'):
            self.file(self.publish / (platform + '-run.log'), json.dumps({'exit_check': self.route}).encode() + b'\n')
        self.actions = []; self.action_mutation = None; self.allow_new = False

    def file(self, path, content):
        path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(content); path.chmod(0o600)

    def save(self, path, value):
        self.file(path, (json.dumps(value, indent=2) + '\n').encode())

    def fake_action(self, project, name, *args, **kwargs):
        self.assertEqual(project, self.project); self.actions.append(name)
        if name in ('preflight', 'facebook', 'youtube'):
            self.assertTrue(self.allow_new, 'Finalization must not start a platform upload or preflight')
        elif name == 'verify':
            self.save(self.publish / 'verification.json', {'status': 'PUBLISHED_VERIFIED',
                'both_published': True, 'covers_and_playlist_verified': True,
                'facebook': {'url': 'https://www.facebook.com/reel/' + FACEBOOK_ID + '/', 'status': {}},
                'youtube': {'url': 'https://www.youtube.com/shorts/' + YOUTUBE_ID}})
        elif name == 'metadata':
            self.save(self.publish / 'metadata-verification.json', {'status': 'PASS', 'facebook': {},
                'youtube': {'shortsPlaylistMembershipCount': 1}})
        elif name == 'covers':
            for platform in ('facebook', 'youtube'):
                shutil.copyfile(self.cover, self.publish / (platform + '-remote.jpg'))
            self.save(self.publish / 'remote-cover-check.json', {platform: {'file': 'publish/' + platform + '-remote.jpg'}
                for platform in ('facebook', 'youtube')})
        else: raise AssertionError('Unexpected publishing action ' + name)
        if self.action_mutation: self.action_mutation(name)

    def finalize(self):
        with patch.object(P, 'action', side_effect=self.fake_action):
            return P.finalize_prepared(self.project, self.run)

    def test_finalizer_only_verifies_existing_ids_and_records_original_receipts(self):
        originals = {name: (self.publish / name).read_bytes() for name in (
            'facebook-upload-attempt.json', 'facebook-upload-receipt.json',
            'youtube-upload-attempt.json', 'youtube-upload-receipt.json')}
        final = self.finalize()
        self.assertEqual(self.actions, ['verify', 'metadata', 'covers'])
        self.assertEqual(final['facebook'], 'https://www.facebook.com/reel/' + FACEBOOK_ID + '/')
        self.assertEqual(final['youtube'], 'https://www.youtube.com/shorts/' + YOUTUBE_ID)
        self.assertEqual(final['sha256'], self.digest); self.assertTrue(final['remoteCoversVerified'])
        self.assertEqual(final['shortsPlaylistMembershipCount'], 1)
        self.assertEqual(P.read(self.publish / 'final-receipt.json'), final)
        self.assertTrue(P.read(self.project / 'delivery.json')['published'])
        self.assertTrue(P.read(self.project / 'output/post-draft.json')['published'])
        for name, content in originals.items(): self.assertEqual((self.publish / name).read_bytes(), content)

    def test_normal_publish_prepared_keeps_preflight_facebook_youtube_then_same_finalizer_order(self):
        self.allow_new = True
        with patch.object(P, 'action', side_effect=self.fake_action): final = P.publish_prepared(self.project, self.run)
        self.assertEqual(self.actions, ['preflight', 'facebook', 'youtube', 'verify', 'metadata', 'covers'])
        self.assertEqual(final['status'], 'PUBLISHED_VERIFIED')

    def test_real_finalizer_requires_availability_metadata_us_route_copyright_cover_and_receipt_hash(self):
        for kind in ('availability', 'playlist', 'metadata', 'copyright', 'route', 'cover', 'receipt'):
            with self.subTest(kind=kind):
                self.file(self.publish / 'youtube-run.log', json.dumps({'exit_check': self.route}).encode() + b'\n')
                self.save(self.publish / 'youtube-upload-receipt.json', {'success': True, 'video_id': YOUTUBE_ID, 'sha256': self.digest})
                def fail(name):
                    if kind in ('availability', 'playlist') and name == 'verify':
                        data = P.read(self.publish / 'verification.json')
                        data['both_published' if kind == 'availability' else 'covers_and_playlist_verified'] = False
                        self.save(self.publish / 'verification.json', data)
                    elif kind == 'metadata' and name == 'metadata':
                        data = P.read(self.publish / 'metadata-verification.json'); data['status'] = 'BLOCKED'
                        self.save(self.publish / 'metadata-verification.json', data)
                    elif kind == 'copyright' and name == 'verify':
                        data = P.read(self.publish / 'verification.json')
                        data['facebook']['status'] = {'copyright_check_status': {'status': 'complete', 'matches_found': True}}
                        self.save(self.publish / 'verification.json', data)
                    elif kind == 'route' and name == 'covers':
                        self.file(self.publish / 'youtube-run.log', b'{"exit_check":{"country":"GB","expected_ip_matched":true}}\n')
                    elif kind == 'cover' and name == 'covers':
                        P.Image.new('RGB', (30, 60), (240, 10, 20)).save(self.publish / 'facebook-remote.jpg')
                    elif kind == 'receipt' and name == 'covers':
                        self.save(self.publish / 'youtube-upload-receipt.json', {'success': True, 'sha256': '0' * 64})
                self.action_mutation = fail
                with self.assertRaises(AssertionError): self.finalize()
                self.assertFalse((self.publish / 'final-receipt.json').exists())
                self.assertFalse(P.read(self.project / 'delivery.json')['published'])

    def test_extraction_keeps_explicit_timing_approval_provenance_and_spacing_override(self):
        self.run['immediatePublicationRequest'] = {'userInstruction': 'post now', 'path': '/owned/request.json',
            'sha256': 'a' * 64, 'overrideMinimumGapForThisRun': True}
        self.run['immediateSpacingOverride'] = {'approvedAt': 'fixture-time'}
        final = self.finalize(); approval = final['releaseApproval']
        self.assertEqual(approval['mode'], 'explicit_owner_timing'); self.assertEqual(approval['independentReviewStatus'], 'PASS')
        self.assertFalse(approval['qualityExceptionUsed']); self.assertTrue(approval['overrideMinimumGapForThisRun'])
        self.assertEqual(approval['spacingOverride'], self.run['immediateSpacingOverride'])

    def test_normal_youtube_failure_preserves_upload_limit_cooldown_and_skips_finalization(self):
        self.allow_new = True
        def fail(name):
            if name == 'youtube':
                self.save(self.publish / 'youtube-error.json', {'message': 'uploadLimitExceeded'})
                raise RuntimeError('Synthetic sole YouTube upload held')
        self.action_mutation = fail
        with patch.object(P, 'action', side_effect=self.fake_action):
            with self.assertRaises(RuntimeError): P.publish_prepared(self.project, self.run)
        self.assertEqual(self.actions, ['preflight', 'facebook', 'youtube'])
        self.assertIn('uploadLimitExceeded', P.read(self.root / 'state/platform-hold.json')['reason'])
        self.assertFalse((self.publish / 'final-receipt.json').exists())


class FacebookGetVisibilityTests(unittest.TestCase):
    def setUp(self):
        class UploadError(Exception): pass
        self.error_type = UploadError; self.helper = types.SimpleNamespace(UploadError=UploadError)
        self.client = object()

    def visibility_error(self, **changes):
        error = {'message': "Unsupported get request. Object with ID '" + FACEBOOK_ID + "' does not exist, cannot be loaded due to missing permissions, or does not support this operation.",
                 'code': 100, 'error_subcode': 33, 'type': 'GraphMethodException'}
        error.update(changes)
        # The uploader's api_response extracts data['error'] before stringifying.
        return self.error_type('Meta returned HTTP 400: ' + json.dumps(error))

    def invoke(self, inspector):
        return P.facebook_inspect_after_visibility(self.helper, inspector, self.client, FACEBOOK_ID, 'retained-argument', timeout=60)

    def test_ready_inspection_returns_immediately_without_sleep_or_mutation(self):
        inspector = Mock(return_value={'ready': True})
        with patch.object(P.time, 'sleep') as sleep: self.assertEqual(self.invoke(inspector), {'ready': True})
        inspector.assert_called_once_with(self.client, FACEBOOK_ID, 'retained-argument', timeout=60)
        sleep.assert_not_called()

    def test_same_object_get_visibility_retries_at_most_eight_times_with_seven_five_second_waits(self):
        inspector = Mock(side_effect=[self.visibility_error()] * 7 + [{'ready': True}])
        with patch.object(P.time, 'sleep') as sleep: self.assertEqual(self.invoke(inspector), {'ready': True})
        self.assertEqual(inspector.call_count, 8); self.assertEqual(sleep.call_count, 7)
        self.assertEqual([call.args for call in sleep.call_args_list], [(5,)] * 7)
        for call in inspector.call_args_list:
            self.assertEqual(call.args, (self.client, FACEBOOK_ID, 'retained-argument'))
            self.assertEqual(call.kwargs, {'timeout': 60})

    def test_exhausted_same_id_visibility_retry_reraises_original_error_without_ninth_get(self):
        error = self.visibility_error(); inspector = Mock(side_effect=error)
        with patch.object(P.time, 'sleep') as sleep:
            with self.assertRaises(self.error_type) as caught: self.invoke(inspector)
        self.assertIs(caught.exception, error); self.assertEqual(inspector.call_count, 8)
        self.assertEqual(sleep.call_count, 7)

    def test_unrelated_code_type_object_or_non_upload_error_is_never_retried(self):
        errors = [self.visibility_error(code=190), self.visibility_error(error_subcode=34),
            self.visibility_error(type='OAuthException'), self.visibility_error(message="Object with ID 'other' does not exist"),
            self.error_type('Meta returned HTTP 400: not-json'), self.error_type('Different error_subcode33 message'),
            self.visibility_error(message=None), self.visibility_error(code=True),
            self.error_type('Meta returned HTTP 400: ' + json.dumps({'error': {'code': 100, 'error_subcode': 33,
                'type': 'GraphMethodException', 'message': "Object with ID '" + FACEBOOK_ID + "'"}})),
            RuntimeError(str(self.visibility_error()))]
        for error in errors:
            with self.subTest(error=str(error)):
                inspector = Mock(side_effect=error)
                with patch.object(P.time, 'sleep') as sleep:
                    with self.assertRaises(type(error)) as caught: self.invoke(inspector)
                self.assertIs(caught.exception, error); self.assertEqual(inspector.call_count, 1); sleep.assert_not_called()

    def test_future_generated_publisher_uses_single_wrapper_without_multiplied_finish_loop(self):
        import test_publisher_runtime as runtime
        fixture = runtime.PublisherRuntimeTests(); fixture.setUp(); self.addCleanup(fixture.doCleanups)
        fixture.prepare_from_foreign_cwd(); generated = (fixture.project / 'scripts/publish.py').read_text()
        self.assertIn('facebook_inspect_after_visibility', generated)
        self.assertNotIn('for i in range(8):', generated)
        compile(generated, '<synthetic future publisher>', 'exec')


if __name__ == '__main__':
    unittest.main()
