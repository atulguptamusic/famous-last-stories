"""Exercise the generated YouTube finisher without credentials or API calls."""
import ast
import contextlib
import copy
import importlib.util
import io
import json
import re
import socket
import types
import unittest
from pathlib import Path


BASE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'publisher_thumbnail_processing_under_test', BASE / 'scripts/publisher.py')
P = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(P)


class GeneratedYouTubeProcessingTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.saved = {}
        self.request_calls = []
        self.member_present = True
        self.video_id = 'existing-video-id'
        self.digest = 'a' * 64
        self.processing_error = None
        self.thumbnail_error = None
        self.current = {
            'id': self.video_id,
            'snippet': {'channelId': 'owned-channel', 'title': 'Offline title #Shorts',
                        'description': 'Offline description'},
            'status': {'privacyStatus': 'private', 'uploadStatus': 'processed'},
            'processingDetails': {'processingStatus': 'succeeded'},
            'contentDetails': {'duration': 'PT26S'},
        }
        self.receipt = {'sha256': self.digest, 'video_id': self.video_id,
                        'thumbnail_uploaded': False, 'success': False}
        config = types.SimpleNamespace(
            thumbnail=Path('/offline/project/output/cover.jpg'),
            title=self.current['snippet']['title'],
            description=self.current['snippet']['description'])

        def execute(value, kind):
            def request(**kwargs):
                self.request_calls.append((kind, kwargs))
                self.assertEqual(kwargs, {'num_retries': 2} if kind in {'inspect', 'membership'} else {})
                return copy.deepcopy(value)
            return types.SimpleNamespace(execute=request)

        def inspect(**kwargs):
            self.assertEqual(kwargs['id'], self.video_id)
            self.events.append('inspect')
            return execute({'items': [self.current]}, 'inspect')

        def visibility(**kwargs):
            self.events.append('visibility')
            self.assertEqual(kwargs['body']['id'], self.video_id)
            self.current['status']['privacyStatus'] = kwargs['body']['status']['privacyStatus']
            return execute(self.current, 'visibility')

        def membership(**kwargs):
            self.events.append('playlist')
            self.assertEqual(kwargs['videoId'], self.video_id)
            return execute({'items': [{'id': 'existing-membership'}] if self.member_present else []}, 'membership')

        def insert_membership(**kwargs):
            self.events.append('playlist-insert')
            self.assertEqual(kwargs['body']['snippet']['resourceId']['videoId'], self.video_id)
            self.member_present = True
            return execute({'id': 'inserted-membership'}, 'playlist-insert')

        self.service = types.SimpleNamespace(
            videos=lambda: types.SimpleNamespace(list=inspect, update=visibility),
            playlistItems=lambda: types.SimpleNamespace(list=membership, insert=insert_membership))

        def wait(service, video_id):
            self.assertIs(service, self.service)
            self.assertEqual(video_id, self.video_id)
            self.events.append('wait')
            if self.processing_error:
                raise self.processing_error
            return copy.deepcopy(self.current)

        def thumbnail(service, video_id, image):
            self.assertIs(service, self.service)
            self.assertEqual((video_id, image), (self.video_id, config.thumbnail))
            self.events.append('thumbnail')
            if self.thumbnail_error:
                raise self.thumbnail_error

        def read(path):
            self.assertEqual(path, Path('/offline/project/publish/youtube-upload-receipt.json'))
            return copy.deepcopy(self.receipt)

        def save(name, value):
            self.events.append('save:' + name)
            self.saved[name] = copy.deepcopy(value)
            if name == 'youtube-upload-receipt.json':
                self.receipt = copy.deepcopy(value)

        helper = types.SimpleNamespace(
            PUBLISH=Path('/offline/project/publish'), CHANNEL='owned-channel',
            PLAYLIST='owned-playlist', read=read, save=save, now=lambda: 'offline-time',
            service=lambda: self.service, yt=types.SimpleNamespace(upload_thumbnail=thumbnail),
            module=lambda *args: types.SimpleNamespace(wait_until_processed=wait))
        template_before = (P.TEMPLATE / 'scripts/publish.py').read_bytes()
        self.source = P._publisher_scripts(
            Path('/offline/project'),
            {'compositionId': 'Offline', 'title': 'Offline title',
             'sha256': self.digest, 'durationSeconds': 26},
            {'youtubeTitle': config.title}, Path('/offline/project/output/reel.mp4'),
            {'duplicateTerms': ['offline story detail', 'another exact detail'],
             'artistTerms': ['The Beatles']}, 'b' * 64)['publish.py']
        self.assertEqual((P.TEMPLATE / 'scripts/publish.py').read_bytes(), template_before)
        nodes = [node for node in ast.parse(self.source).body
                 if isinstance(node, ast.FunctionDef)
                 and node.name in {'yt_inspect', 'finish_youtube'}]
        self.assertEqual(len(nodes), 2)
        namespace = dict(p=helper, re=re, json=json,
                         check_assets=lambda: (config, self.digest),
                         time=types.SimpleNamespace(sleep=lambda _: None))
        exec(compile(ast.Module(body=nodes, type_ignores=[]),
                     '<actual generated YouTube finisher>', 'exec'), namespace)
        self.finish = namespace['finish_youtube']

    def finish_silently(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.finish()

    def assert_no_mutation(self):
        self.assertNotIn('thumbnail', self.events)
        self.assertNotIn('playlist', self.events)
        self.assertNotIn('visibility', self.events)
        self.assertEqual(self.saved, {})
        self.assertFalse(self.receipt['thumbnail_uploaded'])
        self.assertFalse(self.receipt['success'])

    def test_wait_and_owned_processed_inspection_precede_first_thumbnail(self):
        self.finish_silently()
        self.assertEqual(self.events[:3], ['wait', 'inspect', 'thumbnail'])
        self.assertEqual(self.events.count('wait'), 1)
        self.assertEqual(self.events.count('thumbnail'), 1)
        self.assertEqual(self.events.count('visibility'), 1)
        self.assertTrue(self.receipt['thumbnail_uploaded'])
        self.assertTrue(self.receipt['success'])
        self.assertEqual(self.receipt['video_id'], self.video_id)
        self.assertEqual(self.receipt['sha256'], self.digest)
        self.assertEqual(self.receipt['privacy_status'], 'public')
        self.assertEqual(len(self.saved['youtube-prepublic-availability-checks.json']), 7)

    def test_processing_wait_failure_prevents_thumbnail_and_publication(self):
        self.processing_error = RuntimeError('Processing timed out')
        with self.assertRaisesRegex(RuntimeError, 'Processing timed out'):
            self.finish_silently()
        self.assertEqual(self.events, ['wait'])
        self.assert_no_mutation()

    def test_fresh_processing_inspection_must_confirm_both_processed_states(self):
        for path, key, value in [('status', 'uploadStatus', 'uploaded'),
                                 ('processingDetails', 'processingStatus', 'processing')]:
            with self.subTest(path=path):
                original = self.current[path][key]
                self.current[path][key] = value
                self.events.clear()
                with self.assertRaisesRegex(AssertionError, 'has not confirmed'):
                    self.finish_silently()
                self.assertEqual(self.events, ['wait', 'inspect'])
                self.assert_no_mutation()
                self.current[path][key] = original

    def test_processed_response_must_belong_to_the_authorized_channel(self):
        self.current['snippet']['channelId'] = 'another-channel'
        with self.assertRaises(AssertionError):
            self.finish_silently()
        self.assertEqual(self.events, ['wait', 'inspect'])
        self.assert_no_mutation()

    def test_processed_response_must_identify_the_same_existing_video(self):
        self.current['id'] = 'another-video-id'
        with self.assertRaisesRegex(AssertionError, 'has not confirmed'):
            self.finish_silently()
        self.assert_no_mutation()

    def test_recorded_thumbnail_is_not_uploaded_again(self):
        self.receipt['thumbnail_uploaded'] = True
        self.finish_silently()
        self.assertEqual(self.events[:2], ['wait', 'inspect'])
        self.assertNotIn('thumbnail', self.events)
        self.assertTrue(self.receipt['success'])

    def test_only_read_requests_retry_while_playlist_and_visibility_writes_do_not(self):
        self.member_present = False
        self.finish_silently()
        self.assertIn(('playlist-insert', {}), self.request_calls)
        self.assertIn(('visibility', {}), self.request_calls)
        self.assertTrue(all(kwargs == {'num_retries': 2}
                            for name, kwargs in self.request_calls
                            if name in {'inspect', 'membership'}))
        tree = ast.parse(self.source)
        upload = next(node for node in tree.body
                      if isinstance(node, ast.FunctionDef) and node.name == 'youtube')
        inserts = [node for node in ast.walk(upload)
                   if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                   and node.func.attr == 'execute'
                   and '.videos().insert(' in ast.unparse(node)]
        self.assertEqual(len(inserts), 1)
        self.assertEqual([(kw.arg, ast.literal_eval(kw.value))
                          for kw in inserts[0].keywords], [('num_retries', 0)])

    def test_thumbnail_failure_preserves_false_receipt_and_private_video(self):
        self.thumbnail_error = RuntimeError('Thumbnail rejected')
        with self.assertRaisesRegex(RuntimeError, 'Thumbnail rejected'):
            self.finish_silently()
        self.assertEqual(self.events, ['wait', 'inspect', 'thumbnail'])
        self.assertEqual(self.saved, {})
        self.assertFalse(self.receipt['thumbnail_uploaded'])
        self.assertFalse(self.receipt['success'])
        self.assertEqual(self.current['status']['privacyStatus'], 'private')


class InstalledReadRetryTests(unittest.TestCase):
    def test_installed_client_retries_socket_timeout_with_bounded_attempts(self):
        from googleapiclient.http import _retry_request
        self.assertIs(socket.timeout, TimeoutError)
        calls, sleeps = [], []

        def request(*args, **kwargs):
            calls.append(1)
            if len(calls) <= 2:
                raise TimeoutError('Offline read timeout')
            return types.SimpleNamespace(status=200), b'{}'

        response, body = _retry_request(
            types.SimpleNamespace(request=request), 2, 'test-read', sleeps.append,
            lambda: 0, 'https://offline.invalid/owned-video', 'GET')
        self.assertEqual((response.status, body, len(calls), len(sleeps)), (200, b'{}', 3, 2))

    def test_installed_client_stops_after_two_read_retries(self):
        from googleapiclient.http import _retry_request
        calls = []

        def request(*args, **kwargs):
            calls.append(1)
            raise TimeoutError('Offline read timeout')

        with self.assertRaisesRegex(TimeoutError, 'Offline read timeout'):
            _retry_request(types.SimpleNamespace(request=request), 2, 'test-read',
                           lambda _: None, lambda: 0, 'https://offline.invalid/owned-video', 'GET')
        self.assertEqual(len(calls), 3)


if __name__ == '__main__':
    unittest.main()
