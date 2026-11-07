"""Publisher artifact paths must match the validator, regardless of service cwd.

These tests prepare local fixtures only; they never invoke remote actions.
"""
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('publisher_asset_paths_under_test', BASE / 'scripts/publisher.py')
P = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(P)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


class PublisherAssetPathTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        self.root = self.work / 'reel-autopilot'
        self.project = self.work / 'remotion-auto-test'
        for path in (self.root / 'config', self.project / 'output', self.project / 'scripts',
                     self.project / 'qa', self.project / 'research'):
            path.mkdir(parents=True)
        for key, value in (('ROOT', self.root), ('WORK', self.work)):
            mock = patch.object(P, key, value)
            mock.start()
            self.addCleanup(mock.stop)
        self.auth = json.loads((BASE / 'tests/fixtures/legacy-authorization.json').read_text())
        write(self.root / 'config/authorization.json', self.auth)
        self.video = self.project / 'output/reel.mp4'
        self.video.write_bytes(b'local video fixture, never uploaded')
        self.cover = self.project / 'output/cover.jpg'
        self.cover.write_bytes(b'local cover fixture, never uploaded')
        self.delivery = {'video': str(self.video), 'cover': str(self.cover),
                         'sha256': P.sha(self.video), 'compositionId': 'TestComposition',
                         'durationSeconds': 26, 'title': 'Test title'}
        write(self.project / 'delivery.json', self.delivery)
        write(self.project / 'output/post-draft.json',
              {'title': 'Test title', 'youtubeTitle': 'Test title #Shorts',
               'youtubeDescription': 'Fixture source https://example.test',
               'facebookDescription': 'Fixture source https://example.test'})
        write(self.project / 'qa/cover-selection.json', {'sha256': P.sha(self.cover)})
        write(self.project / 'research/autopilot-topic.json',
              {'artistTerms': ['Eddie Van Halen'],
               'duplicateTerms': ['fixture story phrase', 'another fixture detail']})
        self.gate = {'status': 'READY_TO_PUBLISH', 'videoSha256': P.sha(self.video),
                     'authorizationSha256': P.sha(self.root / 'config/authorization.json'),
                     'evidenceSha256': {}}
        write(self.project / 'qa/autopilot-gate.json', self.gate)

    def prepare_from_foreign_cwd(self):
        old_cwd = Path.cwd()
        try:
            os.chdir(self.root)
            return P.prepare(self.project, {'id': 'fixture'})
        finally:
            os.chdir(old_cwd)

    def change_asset(self, kind, value):
        self.delivery[kind] = value
        write(self.project / 'delivery.json', self.delivery)

    def test_relative_video_and_cover_resolve_against_project(self):
        self.change_asset('video', 'output/reel.mp4')
        self.change_asset('cover', 'output/cover.jpg')
        publish = self.prepare_from_foreign_cwd()
        manifest = json.loads((publish / 'youtube-upload.json').read_text())
        self.assertEqual((publish / manifest['video']).resolve(), self.video)
        self.assertEqual((publish / manifest['thumbnail']).resolve(), self.cover)
        self.assertEqual(manifest['privacy_status'], 'private')
        self.assertNotIn('publish_at', manifest)

    def test_actual_held_shape_absolute_video_relative_cover(self):
        self.change_asset('cover', 'output/cover.jpg')
        publish = self.prepare_from_foreign_cwd()
        approval = json.loads((publish / 'authorization.json').read_text())
        self.assertEqual(approval['approvedSha256'], P.sha(self.video))
        self.assertEqual(approval['approvedCoverSha256'], P.sha(self.cover))
        self.assertEqual(approval['maximumNewUploadsPerPlatform'], 1)
        self.assertFalse(approval['directFallbackAllowed'])

    def test_absolute_assets_remain_supported(self):
        self.assertTrue((self.prepare_from_foreign_cwd() / 'authorization.json').is_file())

    def assert_rejected_before_preparation(self, kind, value, message):
        self.change_asset(kind, value)
        with self.assertRaisesRegex(AssertionError, message):
            self.prepare_from_foreign_cwd()
        self.assertFalse((self.project / 'publish').exists())

    def test_relative_traversal_rejected_for_both_assets(self):
        outside = self.work / 'outside.bin'
        outside.write_bytes(b'outside')
        for kind in ('video', 'cover'):
            with self.subTest(kind=kind):
                original = self.delivery[kind]
                self.assert_rejected_before_preparation(kind, '../outside.bin', 'escapes the reviewed project')
                self.change_asset(kind, original)

    def test_absolute_outside_asset_rejected(self):
        outside = self.work / 'outside.jpg'
        outside.write_bytes(b'outside')
        self.assert_rejected_before_preparation('cover', str(outside), 'escapes the reviewed project')

    def test_symlink_escape_rejected(self):
        outside = self.work / 'outside.jpg'
        outside.write_bytes(b'outside')
        link = self.project / 'output/escape.jpg'
        link.symlink_to(outside)
        self.assert_rejected_before_preparation('cover', 'output/escape.jpg', 'escapes the reviewed project')

    def test_missing_asset_rejected_descriptively(self):
        self.assert_rejected_before_preparation('cover', 'output/missing.jpg', 'missing or is not a regular file')

    def test_directory_asset_rejected(self):
        self.assert_rejected_before_preparation('cover', 'output', 'missing or is not a regular file')

    def test_empty_or_nonstring_asset_rejected(self):
        for value in ('', ' ', None, 123):
            with self.subTest(value=value):
                self.assert_rejected_before_preparation('cover', value, 'path is missing or invalid')

    def test_gate_mismatch_is_descriptive_before_preparation(self):
        self.gate['videoSha256'] = '0' * 64
        write(self.project / 'qa/autopilot-gate.json', self.gate)
        with self.assertRaisesRegex(AssertionError, 'Release gate, delivery and video hashes differ'):
            self.prepare_from_foreign_cwd()
        self.assertFalse((self.project / 'publish').exists())


if __name__ == '__main__':
    unittest.main()
