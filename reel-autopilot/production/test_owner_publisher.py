"""Owner approval remains distinct from independent audio review; no uploads."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('owner_publisher_test', BASE/'scripts/publisher.py')
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)


class OwnerPublisherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.work = Path(self.tmp.name)
        self.root = self.work/'reel-autopilot'
        self.project = self.work/'remotion-auto-test'
        for path in [self.root/'config', self.root/'state/owner-publication-approvals',
                     self.project/'output', self.project/'scripts', self.project/'qa', self.project/'research']:
            path.mkdir(parents=True)
        self.addCleanup(patch.stopall)
        patch.object(P, 'ROOT', self.root).start()
        patch.object(P, 'WORK', self.work).start()
        self.write(self.root/'config/authorization.json', json.loads((BASE/'tests/fixtures/legacy-authorization.json').read_text()))
        video = self.project/'output/reel.mp4'; video.write_bytes(b'offline fixture, never uploaded')
        cover = self.project/'output/cover.jpg'; cover.write_bytes(b'offline fixture cover')
        self.delivery = {'video': str(video), 'cover': str(cover), 'sha256': P.sha(video),
                         'compositionId': 'Fixture', 'durationSeconds': 30, 'title': 'Fixture', 'status': 'BLOCKED'}
        self.write(self.project/'delivery.json', self.delivery)
        self.write(self.project/'output/post-draft.json', {'title': 'Fixture', 'youtubeTitle': 'Fixture #Shorts',
                   'youtubeDescription': 'Source https://example.test', 'facebookDescription': 'Source https://example.test'})
        self.write(self.project/'qa/cover-selection.json', {'sha256': P.sha(cover)})
        self.write(self.project/'qa/production-review.json', {'status': 'BLOCKED', 'unresolvedIssues': ['audio unavailable']})
        self.write(self.project/'research/autopilot-topic.json', {'artistTerms': ['Prince'],
                   'duplicateTerms': ['first fixture detail', 'second fixture detail']})
        self.rid = '20261003T204055Z'
        self.approval_path = self.root/'state/owner-publication-approvals'/f'{self.rid}.json'
        self.write(self.approval_path, {'authorized': True, 'publishNow': True, 'userInstruction': 'post it na',
                   'videoSha256': self.delivery['sha256'], 'postDraftSha256': P.sha(self.project/'output/post-draft.json'),
                   'independentReviewSha256': P.sha(self.project/'qa/production-review.json')})
        self.gate_path = self.project/'qa/owner-release-gate.json'
        self.write(self.gate_path, {'status': 'READY_TO_PUBLISH', 'videoSha256': self.delivery['sha256'],
                   'authorizationSha256': P.sha(self.root/'config/authorization.json'),
                   'evidenceSha256': {str(self.approval_path): P.sha(self.approval_path)},
                   'ownerApproval': {'path': str(self.approval_path), 'sha256': P.sha(self.approval_path),
                                     'runId': self.rid, 'independentReviewStatus': 'BLOCKED', 'perceptualListeningClaimed': False}})
        self.run = {'id': self.rid, 'ownerPublication': {'approvalPath': str(self.approval_path),
                    'approvalSha256': P.sha(self.approval_path), 'gatePath': str(self.gate_path),
                    'gateSha256': P.sha(self.gate_path)}}

    def write(self, path, data):
        path.write_text(json.dumps(data))

    def test_owner_publication_records_approval_and_retains_blocked_review(self):
        before = (self.project/'qa/production-review.json').read_bytes()
        folder = P.prepare(self.project, self.run)
        auth = P.read(folder/'authorization.json')
        self.assertEqual(auth['instruction'], 'owner_approved_post')
        self.assertEqual(auth['originalInstruction'], 'post it na')
        self.assertEqual(auth['independentReviewStatus'], 'BLOCKED')
        self.assertFalse(auth['perceptualListeningClaimed'])
        self.assertEqual(auth['maximumNewUploadsPerPlatform'], 1)
        self.assertEqual((self.project/'qa/production-review.json').read_bytes(), before)
        self.assertEqual(P.read(folder/'gate-inputs.json')[str(self.gate_path)], P.sha(self.gate_path))

    def test_changed_owner_evidence_fails_before_manifests(self):
        for path in [self.approval_path, self.gate_path, self.project/'qa/production-review.json',
                     self.project/'output/post-draft.json']:
            with self.subTest(path=path):
                before = path.read_bytes()
                path.write_bytes(before+b'\n')
                try:
                    with self.assertRaises(AssertionError):
                        P.prepare(self.project, self.run)
                    self.assertFalse((self.project/'publish').exists())
                finally:
                    path.write_bytes(before)

    def test_default_publisher_cannot_consume_owner_gate(self):
        with self.assertRaises(FileNotFoundError):
            P.prepare(self.project, {'id': self.rid})

    def test_owner_publication_still_rejects_existing_upload_attempt(self):
        (self.project/'publish').mkdir()
        self.write(self.project/'publish/facebook-upload-attempt.json', {'id': 'existing'})
        with self.assertRaises(AssertionError):
            P.prepare(self.project, self.run)

    def test_owner_publication_never_platform_schedules(self):
        folder = P.prepare(self.project, self.run)
        forbidden = {'publish_at', 'publishAt', 'scheduled_publish_time', 'scheduledPublishTime'}
        for name in ['youtube-upload.json', 'facebook-upload.json', 'facebook-batch.json']:
            self.assertTrue(set(P.read(folder/name)).isdisjoint(forbidden))
        self.assertEqual(P.read(folder/'youtube-upload.json')['privacy_status'], 'private')


if __name__ == '__main__':
    unittest.main()
