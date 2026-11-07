import importlib.util
import json
import os
from pathlib import Path
import tempfile
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import hashlib
import copy

SOURCE = Path(__file__).resolve().parents[1] / 'scripts/publisher_activation_recovery.py'
spec = importlib.util.spec_from_file_location('activation_recovery_tests', SOURCE)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.root = self.work / 'reel-autopilot'
        self.project = self.work / m.PROJECT_NAME
        self.now = datetime(2026, 10, 12, 12, 45, tzinfo=timezone.utc)
        self.config = {'enabled': True, 'timezone': 'UTC', 'targetDailyReels': 6, 'minimumGapMinutes': 105}
        self.run_path = self.root / 'runs' / m.RID / 'run.json'
        self.run = {'id': m.RID, 'status': 'PUBLICATION_HELD', 'projectPath': str(self.project),
                    'publishStartedAt': '2026-10-12T11:38:00.763531+00:00', 'slot': '2026-10-12T07:00',
                    'failure': 'local provenance NameError', 'videoSha256': m.VIDEO_SHA}
        self.ledger = [{'id': m.RID, 'at': '2026-10-12T11:38:38.213595+00:00', 'status': 'PUBLICATION_HELD'}]
        self.write(self.run_path, self.run)
        self.write(self.root / 'state/publications.json', self.ledger)
        for name in m.PREPARATION:
            self.write(self.project / 'publish' / name, {'preserved': name})
        self.generated = {'publish.py': 'fixed provenance', 'publish-job.py': 'unchanged wrapper'}
        for name in self.generated:
            file = self.project / 'scripts' / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text('original ' + name)
        self.bindings = {'originalRunSha256': self.sha(self.run_path),
                         'originalLedgerSha256': self.sha(self.root / 'state/publications.json'),
                         'videoSha256': m.VIDEO_SHA, 'releaseGateSha256': 'a' * 64,
                         'preparationSha256': {name: self.sha(self.project / 'publish' / name) for name in m.PREPARATION},
                         'originalGeneratedScriptsSha256': {name: self.sha(self.project / 'scripts' / name) for name in self.generated},
                         'fixedGeneratedScriptsSha256': {name: hashlib.sha256(value.encode()).hexdigest() for name, value in self.generated.items()}}
        self.publish = Mock(side_effect=self.publish_checked)
        self.pub = SimpleNamespace(publish_prepared=self.publish)
        self.validate = Mock(return_value={'status': 'READY_TO_PUBLISH', 'videoSha256': m.VIDEO_SHA})
        self.control = SimpleNamespace(ROOT=self.root, WORK=self.work, NOW=lambda: self.now,
             read=lambda p: json.loads(Path(p).read_text()), write=self.write, sha=self.sha,
             settings=lambda: self.config, put=lambda r: self.write(self.run_path, r),
             failure_text=lambda e: str(e), date_local=lambda dt, c: dt.date().isoformat(),
             _owner_artist_focus=lambda: (None, None), _artist_focus_publication_hold=Mock(return_value=None),
             _pending_story=Mock(return_value=None), _share_story_locked=Mock(), notify=Mock(),
             module=lambda name, p: SimpleNamespace(validate=self.validate) if Path(p).name == 'validate.py' else self.pub)
        self.snapshot = patch.object(m, '_snapshot', side_effect=self.snapshot_value)
        self.snapshot.start()
        self.addCleanup(self.snapshot.stop)

    @staticmethod
    def sha(path):
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    @staticmethod
    def write(path, value):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))

    def snapshot_value(self, *_):
        return self.control.read(self.run_path), self.project, self.control.read(self.root / 'state/publications.json'), copy.deepcopy(self.bindings), self.generated, {'sameUserProcessTableReadable': True, 'activeProjectProcesses': []}

    def request(self, **change):
        record = m.prepare_request(self.control, m.RID, m.INSTRUCTION)
        record.update(change)
        path = self.root / 'state/publisher-activation-recovery-requests' / (m.RID + '.json')
        self.write(path, record)
        os.chmod(path.parent, 0o700)
        os.chmod(path, 0o600)
        return path

    def publish_checked(self, project, run):
        evidence = self.root / 'runs' / m.RID / 'publisher-activation-recovery-evidence'
        audit = self.control.read(evidence / 'audit.json')
        self.assertEqual(audit['originalPublishStartedAt'], self.run['publishStartedAt'])
        self.assertEqual(self.control.read(evidence / 'original-run.json'), self.run)
        self.assertEqual(self.control.read(evidence / 'original-ledger.json'), self.ledger)
        self.assertEqual(len(audit['preservedSha256']), len(m.PREPARATION) + len(self.generated) + 3)
        for name, digest in audit['preservedSha256'].items():
            self.assertEqual(self.sha(name), digest)
            self.assertEqual(Path(name).stat().st_mode & 0o777, 0o600)
        self.assertEqual(run['status'], 'PUBLISHING')
        self.assertIn('publisherActivationRecovery', self.control.read(self.run_path))
        self.assertEqual((project / 'scripts/publish.py').read_text(), self.generated['publish.py'])
        self.assertEqual((project / 'scripts/publish-job.py').read_text(), 'original publish-job.py')
        return {'status': 'PUBLISHED_VERIFIED', 'facebook': 'https://example.com/fb', 'youtube': 'https://example.com/yt'}

    def test_request_construction_is_read_only(self):
        before = {str(p): self.sha(p) for p in self.work.rglob('*') if p.is_file()}
        result = m.prepare_request(self.control, m.RID, m.INSTRUCTION)
        self.assertEqual(result['exactUserInstruction'], 'Post next')
        self.assertEqual(result['expiresAt'], (self.now + timedelta(hours=2)).isoformat())
        self.assertEqual(before, {str(p): self.sha(p) for p in self.work.rglob('*') if p.is_file()})
        self.publish.assert_not_called()

    def test_success_preserves_evidence_before_single_publish(self):
        self.request()
        result = m.consume(self.control, self.config)
        self.assertEqual(result['status'], 'PUBLISHED_VERIFIED')
        self.assertNotIn('failure', result)
        self.assertEqual(result['publishStartedAt'], self.run['publishStartedAt'])
        self.assertEqual(result['slot'], self.run['slot'])
        self.assertEqual(self.validate.call_count, 1)
        self.publish.assert_called_once()
        self.assertIsNone(m.consume(self.control, self.config))
        self.publish.assert_called_once()

    def test_request_hash_tamper_cannot_publish(self):
        self.request(videoSha256='0' * 64)
        self.assertEqual(m.consume(self.control, self.config)['status'], 'PUBLISHER_ACTIVATION_RECOVERY_HELD')
        self.publish.assert_not_called()

    def test_expired_request_cannot_publish(self):
        self.request(requestedAt=(self.now - timedelta(hours=3)).isoformat(), expiresAt=(self.now - timedelta(hours=1)).isoformat())
        self.assertEqual(m.consume(self.control, self.config)['status'], 'PUBLISHER_ACTIVATION_RECOVERY_HELD')
        self.publish.assert_not_called()

    def test_public_request_cannot_publish(self):
        os.chmod(self.request(), 0o644)
        self.assertEqual(m.consume(self.control, self.config)['status'], 'PUBLISHER_ACTIVATION_RECOVERY_HELD')
        self.publish.assert_not_called()

    def test_cooldown_preserves_unspent_request(self):
        self.request()
        self.write(self.root / 'state/platform-hold.json', {'until': (self.now + timedelta(hours=1)).isoformat()})
        self.assertEqual(m.consume(self.control, self.config)['status'], 'PLATFORM_COOLDOWN')
        self.publish.assert_not_called()
        self.assertNotIn('publisherActivationRecovery', self.control.read(self.run_path))

    def test_spacing_excludes_only_original_never_uploaded_reservation(self):
        self.ledger.append({'id': 'other', 'at': (self.now - timedelta(minutes=20)).isoformat()})
        self.write(self.root / 'state/publications.json', self.ledger)
        self.request()
        self.assertEqual(m.consume(self.control, self.config)['status'], 'WAITING_FOR_GAP')
        self.publish.assert_not_called()

    def test_daily_cap_cannot_be_overridden(self):
        self.ledger.extend({'id': str(i), 'at': self.now.isoformat()} for i in range(6))
        self.write(self.root / 'state/publications.json', self.ledger)
        self.request()
        self.assertEqual(m.consume(self.control, self.config)['status'], 'PUBLISHER_ACTIVATION_RECOVERY_HELD')
        self.publish.assert_not_called()

    def test_fresh_validation_failure_cannot_publish(self):
        self.request()
        self.validate.return_value = {'status': 'BLOCKED', 'videoSha256': m.VIDEO_SHA}
        self.assertEqual(m.consume(self.control, self.config)['status'], 'PUBLISHER_ACTIVATION_RECOVERY_HELD')
        self.publish.assert_not_called()

    def test_changed_snapshot_during_validation_cannot_publish(self):
        self.request()
        self.validate.side_effect = lambda *_: (self.bindings.update(videoSha256='b' * 64) or {'status': 'READY_TO_PUBLISH', 'videoSha256': m.VIDEO_SHA})
        # The bound request must still agree when consume first enters.
        self.assertEqual(m.consume(self.control, self.config)['status'], 'PUBLISHER_ACTIVATION_RECOVERY_HELD')
        self.publish.assert_not_called()

    def test_api_failure_spends_one_use_and_never_retries(self):
        self.request()
        self.publish.side_effect = RuntimeError('recorded platform failure')
        self.assertEqual(m.consume(self.control, self.config)['status'], 'PUBLICATION_HELD')
        self.assertIsNone(m.consume(self.control, self.config))
        self.publish.assert_called_once()

    def test_unsupported_run_and_instruction(self):
        for rid, instruction in [('other', m.INSTRUCTION), (m.RID, 'post now')]:
            with self.assertRaises(AssertionError):
                m.prepare_request(self.control, rid, instruction)

    def test_execution_order_rejects_client_start_before_provenance(self):
        base = self.work / 'base.py'
        base.write_text("def facebook():\n    video_id, upload_url = client.start()\n    attempt = start_attempt('facebook', digest)\n    video_id, upload_url = client.start()\n")
        with self.assertRaises(AssertionError):
            m._original_execution_order(base)


if __name__ == '__main__':
    unittest.main()
