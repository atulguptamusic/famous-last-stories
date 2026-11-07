"""Offline tests: all fixtures are isolated temporary directories."""
import contextlib
import hashlib
import json
import os
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import help_project_adoption as H


class AdoptionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.root = self.work / 'reel-autopilot'
        self.project = self.work / H.PROJECT
        self.folder = self.root / 'runs' / H.RUN
        self.request_path = self.root / 'state/blocked-project-adoptions' / (H.RUN + '.json')
        self.now = datetime(2030, 1, 1, tzinfo=timezone.utc)
        self.locks = []
        self.disk_calls = []
        self.process_calls = []
        self.writes = []
        self.ledger = []
        self.other_runs = []
        self.busy = None
        self.low_disk = False
        self.active_process = False
        self.make(self.project / 'output/reel.mp4', b'original exact video')
        self.video_sha = self.sha(self.project / 'output/reel.mp4')
        self.sha_patch = patch.object(H, 'VIDEO_SHA', self.video_sha)
        self.sha_patch.start()
        self.addCleanup(self.sha_patch.stop)
        self.make(self.project / 'output/cover.jpg', b'cover')
        self.make(self.project / 'public/source/help.mp4', b'exact real source')
        source_sha = self.sha(self.project / 'public/source/help.mp4')
        self.write(self.project / 'research/sources.json', {'sources': [{'key': 'help', 'file': 'public/source/help.mp4', 'sha256': source_sha}]})
        self.write(self.project / 'research/autopilot-topic.json', {'artistTerms': ['The Beatles']})
        self.qa = {'technical': 'qa/technical.json', 'browser': 'qa/browser.json', 'source': 'qa/source-audit.json', 'audio': 'qa/audio.json', 'captionFit': 'qa/captions.json', 'style': 'qa/style.json', 'visual': 'qa/visual.json'}
        for value in self.qa.values():
            self.write(self.project / value, {'status': 'BLOCKED'})
        self.write(self.project / 'qa/source-audit.json', {'status': 'PASS', 'videoSha256': self.video_sha, 'sourceHashesVerified': True, 'sourceHashes': {'help': source_sha}})
        self.make(self.project / 'qa/contact.jpg', b'real retained contact sheet')
        self.delivery = {'status': 'BLOCKED', 'published': False, 'projectPath': str(self.project), 'title': 'Help! umbrella', 'video': 'output/reel.mp4', 'sha256': self.video_sha, 'bytes': (self.project / 'output/reel.mp4').stat().st_size, 'cover': 'output/cover.jpg', 'coverSha256': self.sha(self.project / 'output/cover.jpg'), 'durationSeconds': 27.333333333333332, 'qa': self.qa, 'sources': 'research/sources.json'}
        self.write(self.project / 'delivery.json', self.delivery)
        self.authority_path = self.root / 'config/authorization.json'
        self.write(self.authority_path, {'authorized': True, 'autonomousCreation': True, 'autonomousReview': True, 'autonomousPublishing': True})
        self.focus_path = self.root / 'state/owner-artist-focus.json'
        self.write(self.focus_path, {'artist': 'The Beatles', 'id': 'same owner scope'})
        self.focus = {'artist': 'The Beatles', 'id': 'same owner scope', 'focusSha256': self.sha(self.focus_path)}
        reasons = ['VISUAL_QA: Frame 404 has a 26-pixel left black source edge. Crop repair and fresh export QA are required.', 'CAPACITY_HOLD: Retained export exceeds available headroom.']
        self.run = {'id': H.RUN, 'status': 'BLOCKED', 'productionAttempt': 1, 'productionWorkerGrantSeconds': 5700, 'producerPhaseActive': False, 'producerPhase': {'runId': H.RUN, 'phase': 'production_worker', 'workerGrantSeconds': 5700}, 'artistFocus': self.focus, 'failure': 'Normal retained blocked outcome', 'producerBlockedReasons': reasons, 'updatedAt': self.now.isoformat(), 'createdAt': (self.now - timedelta(days=2)).isoformat()}
        self.result = {'status': 'BLOCKED', 'projectPath': str(self.project), 'videoPath': str(self.project / 'output/reel.mp4'), 'videoSha256': self.video_sha, 'title': self.delivery['title'], 'durationSeconds': self.delivery['durationSeconds'], 'reason': self.run['failure'], 'blockedReasons': reasons}
        self.write(self.folder / 'run.json', self.run)
        self.write(self.folder / 'producer-result.json', self.result)
        self.request = {'schemaVersion': 1, 'kind': 'owner_help_project_adoption', 'authorized': True, 'runId': H.RUN, 'projectPath': str(self.project), 'exactUserInstruction': H.INSTRUCTION, 'requestedAt': self.now.isoformat(), 'expiresAt': (self.now + timedelta(hours=2)).isoformat(), 'runSha256': self.sha(self.folder / 'run.json'), 'producerResultSha256': self.sha(self.folder / 'producer-result.json'), 'deliverySha256': self.sha(self.project / 'delivery.json'), 'sourceAuditSha256': self.sha(self.project / 'qa/source-audit.json'), 'topicSha256': self.sha(self.project / 'research/autopilot-topic.json'), 'videoSha256': self.video_sha, 'authorizationSha256': self.sha(self.authority_path), 'artistFocusSha256': self.sha(self.focus_path), 'maximumAdoptions': 1, 'requestSameRunRepair': True, 'allowPublication': False, 'qualityExceptionUsed': False}
        self.save_request()
        self.C = types.SimpleNamespace(ROOT=self.root, WORK=self.work, NOW=lambda: self.now,
            assert_enabled=lambda: {'enabled': True}, lock=self.lock, _owned_request_bytes=self.owned,
            sha=self.sha, read=self.read, runs=lambda: [self.read(self.folder / 'run.json')] + self.other_runs,
            publications=lambda: self.ledger, _owner_artist_focus=lambda: (self.focus, ''),
            _check_requested_artist=self.artist, REVIEW_ROLES={'contact': 'qa/contact.jpg'},
            _require_production_disk=self.disk, _blocked_project_process_snapshot=self.processes, put=self.put)

    @staticmethod
    def sha(path):
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    @staticmethod
    def read(path):
        return json.loads(Path(path).read_text())

    def make(self, path, raw):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        path.chmod(0o600)

    def write(self, path, data):
        self.make(path, (json.dumps(data) + '\n').encode())

    def save_request(self):
        self.write(self.request_path, self.request)

    def owned(self, path, root, maximum, label):
        path = Path(path)
        info = path.lstat()
        assert path == path.resolve() and path.is_relative_to(root) and path.is_file() and not path.is_symlink()
        assert info.st_uid == os.getuid() and not info.st_mode & 0o022
        raw = path.read_bytes()
        assert 0 < len(raw) <= maximum
        return raw

    @contextlib.contextmanager
    def lock(self, name):
        self.locks.append(name)
        yield name != self.busy

    def artist(self, run, project):
        assert run['artistFocus']['artist'] in self.read(project / 'research/autopilot-topic.json')['artistTerms']

    def disk(self, config, project):
        self.disk_calls.append(str(project))
        assert not self.low_disk, 'Insufficient real production disk reserve'
        return {'minimumFreeBytes': 2129106271, 'freeBytes': 2200000000}

    def processes(self, project, run):
        self.process_calls.append(str(project))
        assert not self.active_process, 'Live exact-project process'
        return {'stoppedProducerAndProjectProcesses': True}

    def put(self, run):
        self.writes.append(dict(run))
        self.write(self.folder / 'run.json', run)

    def adopt(self):
        return H.adopt_help_project(self.C, H.RUN, self.request_path)

    def assert_rejected(self):
        original = (self.folder / 'run.json').read_bytes()
        with self.assertRaises((AssertionError, OSError, ValueError)):
            self.adopt()
        self.assertEqual((self.folder / 'run.json').read_bytes(), original)
        self.assertFalse((self.folder / 'help-project-adoption-audit').exists())
        self.assertEqual(self.writes, [])

    def test_success_preserves_bytes_qa_budgets_and_queues_only_one_repair(self):
        original_run = (self.folder / 'run.json').read_bytes()
        original_result = (self.folder / 'producer-result.json').read_bytes()
        original_delivery = (self.project / 'delivery.json').read_bytes()
        outcome = self.adopt()
        audit_directory = self.folder / 'help-project-adoption-audit'
        self.assertEqual((audit_directory / 'original-run.json').read_bytes(), original_run)
        self.assertEqual((audit_directory / 'original-producer-result.json').read_bytes(), original_result)
        self.assertEqual((self.folder / 'producer-result.json').read_bytes(), original_result)
        self.assertEqual((self.project / 'delivery.json').read_bytes(), original_delivery)
        bound = self.read(self.folder / 'run.json')
        self.assertEqual({k: bound[k] for k in self.run}, self.run)
        self.assertEqual(set(bound) - set(self.run), {'projectPath', 'title', 'videoSha256', 'repairRequested', 'repairReason'})
        self.assertEqual(bound['status'], 'BLOCKED')
        self.assertTrue(bound['repairRequested'])
        self.assertNotIn('repairAttempts', bound)
        self.assertFalse(outcome['workerStarted'])
        self.assertFalse(outcome['publicationAuthorized'])
        self.assertEqual(self.locks, ['producer', 'publisher', 'archive', 'maintenance'])
        self.assertEqual(len(self.disk_calls), 2)
        self.assertEqual(len(self.process_calls), 2)
        for path in audit_directory.iterdir():
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        proof = self.read(audit_directory / 'audit.json')
        self.assertFalse(proof['producerQAComplete'])
        self.assertFalse(proof['qualityExceptionUsed'])
        self.assertEqual(proof['newRepairAttempts'], 0)

    def test_rejects_existing_partial_audit_without_replay(self):
        (self.folder / 'help-project-adoption-audit').mkdir()
        before = (self.folder / 'run.json').read_bytes()
        with self.assertRaises(AssertionError):
            self.adopt()
        self.assertEqual((self.folder / 'run.json').read_bytes(), before)
        self.assertEqual(self.writes, [])

    def test_disk_rejection_does_not_consume_repair(self):
        self.low_disk = True
        self.assert_rejected()

    def test_busy_canonical_lock_does_not_bind(self):
        self.busy = 'archive'
        self.assert_rejected()

    def test_active_project_process_does_not_bind(self):
        self.active_process = True
        self.assert_rejected()

    def test_changed_source_is_rejected_even_with_old_pass_audit(self):
        self.make(self.project / 'public/source/help.mp4', b'changed actual source')
        self.assert_rejected()

    def test_unknown_request_authority_and_expiry_are_rejected(self):
        for key, value in [('allowPublication', True), ('qualityExceptionUsed', True), ('maximumAdoptions', 2), ('expiresAt', (self.now + timedelta(hours=3)).isoformat()), ('exactUserInstruction', 'Post now')]:
            with self.subTest(key=key):
                original = self.request[key]
                self.request[key] = value
                self.save_request()
                self.assert_rejected()
                self.request[key] = original
        self.request['unboundedExtraGrant'] = 35
        self.save_request()
        self.assert_rejected()

    def test_consumed_attempt_or_publication_evidence_is_rejected(self):
        self.run['repairAttempts'] = 1
        self.write(self.folder / 'run.json', self.run)
        self.request['runSha256'] = self.sha(self.folder / 'run.json')
        self.save_request()
        self.assert_rejected()
        self.run.pop('repairAttempts')
        self.write(self.folder / 'run.json', self.run)
        self.request['runSha256'] = self.sha(self.folder / 'run.json')
        self.save_request()
        self.make(self.project / 'publish/facebook-upload-attempt.json', b'{}')
        self.assert_rejected()

    def test_symlink_artifact_and_group_write_are_rejected(self):
        self.make(self.project / 'unsafe.txt', b'unsafe group writer')
        (self.project / 'unsafe.txt').chmod(0o664)
        self.assert_rejected()
        (self.project / 'unsafe.txt').unlink()
        (self.project / 'unsafe.txt').symlink_to(self.project / 'output/reel.mp4')
        self.assert_rejected()

    def test_malformed_qa_completion_and_substituted_toolchain_are_rejected(self):
        self.delivery['producerQAComplete'] = 'false'
        self.write(self.project / 'delivery.json', self.delivery)
        self.request['deliverySha256'] = self.sha(self.project / 'delivery.json')
        self.save_request()
        self.assert_rejected()
        self.delivery.pop('producerQAComplete')
        self.write(self.project / 'delivery.json', self.delivery)
        self.request['deliverySha256'] = self.sha(self.project / 'delivery.json')
        self.save_request()
        substitute = self.work / 'unrelated-node-modules'
        substitute.mkdir()
        (self.project / 'node_modules').symlink_to(substitute, target_is_directory=True)
        self.assert_rejected()

    def test_expiry_during_evidence_reads_does_not_bind(self):
        def expire_on_final_snapshot(project, run):
            proof = self.processes(project, run)
            if len(self.process_calls) == 2:
                self.now += timedelta(hours=2)
            return proof
        self.C._blocked_project_process_snapshot = expire_on_final_snapshot
        self.assert_rejected()

    def test_audit_write_failure_leaves_partial_audit_without_binding(self):
        original = (self.folder / 'run.json').read_bytes()
        with patch.object(H, '_exclusive', side_effect=OSError('Simulated audit write failure')):
            with self.assertRaises(OSError):
                self.adopt()
        self.assertEqual((self.folder / 'run.json').read_bytes(), original)
        self.assertTrue((self.folder / 'help-project-adoption-audit').is_dir())
        with self.assertRaises(AssertionError):
            self.adopt()
        self.assertEqual(self.writes, [])


if __name__ == '__main__':
    unittest.main()
