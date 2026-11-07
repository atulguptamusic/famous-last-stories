"""Offline exact-scope tests; no services, real media gate or network actions."""
import hashlib
import importlib.util
import json
import os
import stat
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

SPEC = importlib.util.spec_from_file_location('artist_exception_tested', Path(__file__).resolve().parents[1] / 'scripts/artist_publication_exception.py')
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


class ExceptionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.root = self.work / 'reel-autopilot'
        self.project = self.work / M.PROJECT
        self.folder = self.root / 'runs' / M.RUN
        self.approval_path = self.root / 'state/artist-publication-exceptions' / (M.RUN + '.json')
        self.timing = self.root / 'state/immediate-publication-requests' / (M.RUN + '.json')
        self.gate_path = self.folder / 'current-owner-publication-gate.json'
        self.now = datetime(2026, 10, 9, 14, 0, tzinfo=timezone.utc)
        self.calls = 0
        self.write(self.root / 'state/owner-artist-focus.json', {'artist': 'The Beatles'})
        self.write(self.root / 'config/authorization.json', {'authorized': True})
        for name in ('output/reel.mp4', 'output/cover.jpg', 'delivery.json', 'output/post-draft.json'):
            self.write(self.project / name, b'approved video' if name.endswith('reel.mp4') else b'approved bytes')
        self.write(self.project / 'research/autopilot-topic.json', {'artistTerms': ['Mark Knopfler', 'Dire Straits']})
        self.write(self.project / 'qa/production-review.json', {'status': 'PASS', 'videoSha256': M.VIDEO_SHA, 'unresolvedIssues': [], 'reviewer': {'role': 'independent_codex_reviewer', 'runId': M.RUN + '-independent-review'}})
        self.gate = {'status': 'READY_TO_PUBLISH', 'videoSha256': M.VIDEO_SHA, 'blockedReasons': [], 'checkedAt': self.now.isoformat(), 'projectPath': str(self.project), 'authorizationSha256': self.sha(self.root / 'config/authorization.json')}
        self.write(self.gate_path, self.gate)
        self.write(self.timing, {'expiresAt': (self.now + timedelta(hours=1)).isoformat()})
        self.focus = {'artist': 'The Beatles', 'focusSha256': self.sha(self.root / 'state/owner-artist-focus.json')}
        self.run = {'id': M.RUN, 'projectPath': str(self.project), 'videoSha256': M.VIDEO_SHA, 'status': 'READY', 'producerPhaseActive': False}
        self.approval = {
            'schemaVersion': 1, 'kind': 'owner_artist_publication_exception', 'authorized': True, 'actor': 'user_thread',
            'runId': M.RUN, 'projectPath': str(self.project), 'artist': 'Mark Knopfler', 'exactUserInstruction': 'Post it now',
            'questionContext': 'Post this Knopfler reel as a one-time exception, keeping future reels Beatles-only?',
            'requestedAt': self.now.isoformat(), 'expiresAt': (self.now + timedelta(minutes=45)).isoformat(),
            'currentArtistFocusSha256': self.focus['focusSha256'], 'immediateRequestPath': str(self.timing),
            'immediateRequestSha256': self.sha(self.timing), 'topicSha256': self.sha(self.project / 'research/autopilot-topic.json'),
            'videoSha256': M.VIDEO_SHA, 'coverSha256': self.sha(self.project / 'output/cover.jpg'),
            'deliverySha256': self.sha(self.project / 'delivery.json'), 'postDraftSha256': self.sha(self.project / 'output/post-draft.json'),
            'independentReviewSha256': self.sha(self.project / 'qa/production-review.json'),
            'gatePath': str(self.gate_path), 'gateSha256': self.sha(self.gate_path),
            'qualityExceptionUsed': False, 'futureArtistFocusChange': False, 'maximumPublications': 1,
        }
        self.save_approval()
        self.C = types.SimpleNamespace(ROOT=self.root, WORK=self.work, NOW=lambda: self.now, sha=self.sha, read=lambda path: json.loads(Path(path).read_text()), _owned_request_bytes=self.owned, _immediate_request=self.immediate)

    def write(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value if isinstance(value, bytes) else (json.dumps(value) + '\n').encode())
        path.chmod(0o600)

    def sha(self, path):
        path = Path(path)
        raw = path.read_bytes()
        # Fixture stands in for the known approved video; no real-media work.
        return M.VIDEO_SHA if path == self.project / 'output/reel.mp4' and raw == b'approved video' else hashlib.sha256(raw).hexdigest()

    def owned(self, path, root, maximum, label):
        path = Path(path)
        assert path.is_absolute() and path.is_relative_to(root) and path == path.resolve()
        st = path.lstat()
        assert stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and not st.st_mode & 0o022 and 0 < st.st_size <= maximum
        return path.read_bytes()

    def immediate(self, path, run):
        self.calls += 1
        assert Path(path) == self.timing and run == self.run
        return {'path': str(path), 'sha256': self.sha(path), 'currentGate': self.gate}

    def save_approval(self):
        self.write(self.approval_path, self.approval)
        self.run['artistPublicationException'] = {'path': str(self.approval_path), 'sha256': self.sha(self.approval_path)}

    def check(self):
        return M.validate(self.C, self.run, self.focus, self.timing)

    def test_exact_approval_passes_without_global_focus_write(self):
        before = (self.root / 'state/owner-artist-focus.json').read_bytes()
        self.assertTrue(self.check())
        self.assertEqual(self.calls, 1)
        self.assertEqual(before, (self.root / 'state/owner-artist-focus.json').read_bytes())

    def test_absent_marker_has_no_exception(self):
        self.run.pop('artistPublicationException')
        self.assertFalse(self.check())
        self.assertEqual(self.calls, 0)

    def test_ordinary_timer_has_no_exception(self):
        self.assertFalse(M.validate(self.C, self.run, self.focus, None))
        self.assertEqual(self.calls, 0)

    def test_other_run_has_no_exception(self):
        self.run['id'] = '20261009T082750Z'
        self.assertFalse(self.check())

    def test_changed_approval_holds(self):
        self.write(self.approval_path, dict(self.approval, actor='automation'))
        with self.assertRaises(AssertionError): self.check()

    def test_changed_artifact_holds(self):
        for name in ('output/reel.mp4', 'output/cover.jpg', 'delivery.json', 'output/post-draft.json'):
            path = self.project / name
            before = path.read_bytes()
            self.write(path, b'changed')
            with self.subTest(name=name), self.assertRaises(AssertionError): self.check()
            self.write(path, before)

    def test_changed_timing_holds(self):
        self.write(self.timing, {'expiresAt': (self.now + timedelta(minutes=30)).isoformat()})
        with self.assertRaises(AssertionError): self.check()

    def test_changed_focus_holds(self):
        self.write(self.root / 'state/owner-artist-focus.json', {'artist': 'Queen'})
        with self.assertRaises(AssertionError): self.check()

    def test_expired_future_or_unbounded_approval_holds(self):
        original = dict(self.approval)
        for patch in ({'expiresAt': self.now.isoformat()}, {'requestedAt': (self.now + timedelta(seconds=1)).isoformat()}, {'expiresAt': (self.now + timedelta(hours=3)).isoformat()}):
            self.approval = dict(original, **patch); self.save_approval()
            with self.subTest(patch=patch), self.assertRaises(AssertionError): self.check()

    def test_exception_cannot_outlive_timing(self):
        self.write(self.timing, {'expiresAt': (self.now + timedelta(minutes=20)).isoformat()})
        self.approval['immediateRequestSha256'] = self.sha(self.timing); self.save_approval()
        with self.assertRaises(AssertionError): self.check()

    def test_different_topic_artist_holds_even_with_new_topic_hash(self):
        self.write(self.project / 'research/autopilot-topic.json', {'artistTerms': ['Prince']})
        self.approval['topicSha256'] = self.sha(self.project / 'research/autopilot-topic.json'); self.save_approval()
        with self.assertRaises(AssertionError): self.check()

    def test_changed_review_holds(self):
        self.write(self.project / 'qa/production-review.json', {'status': 'BLOCKED'})
        self.approval['independentReviewSha256'] = self.sha(self.project / 'qa/production-review.json'); self.save_approval()
        with self.assertRaises(AssertionError): self.check()

    def test_changed_or_blocked_stored_gate_holds(self):
        self.write(self.gate_path, dict(self.gate, status='BLOCKED', blockedReasons=['issue']))
        self.approval['gateSha256'] = self.sha(self.gate_path); self.save_approval()
        with self.assertRaises(AssertionError): self.check()

    def test_stale_stored_gate_holds(self):
        self.write(self.gate_path, dict(self.gate, checkedAt=(self.now - timedelta(minutes=6)).isoformat()))
        self.approval['gateSha256'] = self.sha(self.gate_path); self.save_approval()
        with self.assertRaises(AssertionError): self.check()

    def test_current_canonical_gate_must_pass(self):
        self.gate = dict(self.gate, status='BLOCKED', blockedReasons=['new issue'])
        with self.assertRaises(AssertionError): self.check()

    def test_unprotected_or_hardlinked_approval_holds(self):
        self.approval_path.chmod(0o644)
        with self.assertRaises(AssertionError): self.check()
        self.approval_path.chmod(0o600)
        os.link(self.approval_path, self.approval_path.parent / 'alias.json')
        with self.assertRaises(AssertionError): self.check()

    def test_no_quality_future_focus_extra_schema_or_actor_permission(self):
        original = dict(self.approval)
        for patch in ({'qualityExceptionUsed': True}, {'futureArtistFocusChange': True}, {'maximumPublications': 2}, {'actor': 'automation'}, {'extra': 'grant'}, {'exactUserInstruction': 'post'}, {'questionContext': 'post anything'}):
            self.approval = dict(original, **patch); self.save_approval()
            with self.subTest(patch=patch), self.assertRaises(AssertionError): self.check()

    def test_published_active_owner_exception_or_deferred_run_holds(self):
        original = dict(self.run)
        for patch in ({'status': 'EDITORIAL_DEFERRED'}, {'producerPhaseActive': True}, {'publishStartedAt': 'now'}, {'receipt': {'success': True}}, {'ownerPublication': {'authorized': True}}):
            self.run = dict(original, **patch)
            with self.subTest(patch=patch), self.assertRaises(AssertionError): self.check()


if __name__ == '__main__':
    unittest.main(verbosity=2)
