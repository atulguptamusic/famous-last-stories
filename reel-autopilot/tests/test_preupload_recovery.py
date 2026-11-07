"""Offline audit/recovery of an empty publisher preparation failure.

Real temporary files and hashes exercise evidence, slot and reservation rules.
The validator and network-capable actions are isolated; no account is contacted.
"""
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

BASE = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


C = load('preupload_coordinator_under_test', BASE / 'scripts/control.py')
P = load('preupload_publisher_under_test', BASE / 'scripts/publisher.py')


class PreuploadRecoveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        self.root = self.work / 'reel-autopilot'
        self.run_id = '20261003T220005Z'
        self.project = self.work / ('remotion-auto-fixture-' + self.run_id)
        for name in ('output', 'qa', 'publish'):
            (self.project / name).mkdir(parents=True)
        self.clock = datetime(2026, 10, 3, 23, 10, tzinfo=timezone.utc)
        self.cfg = {'enabled': True, 'timezone': 'America/New_York', 'targetDailyReels': 8,
                    'minimumGapMinutes': 105, 'missedSlotGraceMinutes': 75,
                    'publishNowFirstRun': False,
                    'slots': ['07:00', '09:00', '11:00', '13:00', '15:00', '17:00', '19:00', '21:00']}
        self.auth = json.loads((BASE / 'tests/fixtures/legacy-authorization.json').read_text())
        C.write(self.root / 'config/settings.json', self.cfg)
        C.write(self.root / 'config/authorization.json', self.auth)
        (self.root / 'scripts').mkdir()
        (self.root / 'scripts/publisher.py').write_bytes((BASE / 'scripts/publisher.py').read_bytes())
        self.video = self.project / 'output/reel.mp4'
        self.video.write_bytes(b'Offline exact reviewed export; never uploaded')
        self.cover = self.project / 'output/cover.jpg'
        self.cover.write_bytes(b'Offline reviewed cover')
        self.delivery = {'status': 'READY_FOR_REVIEW', 'published': False,
                         'projectPath': str(self.project), 'video': str(self.video),
                         'cover': 'output/cover.jpg', 'sha256': C.sha(self.video)}
        C.write(self.project / 'delivery.json', self.delivery)
        C.write(self.project / 'qa/production-review.json', {'status': 'PASS'})
        self.gate = {'status': 'READY_TO_PUBLISH', 'videoSha256': C.sha(self.video),
                     'authorizationSha256': C.sha(self.root / 'config/authorization.json'),
                     'evidenceSha256': {str(p): C.sha(p) for p in
                                       (self.project / 'delivery.json', self.video, self.cover,
                                        self.project / 'qa/production-review.json')}}
        C.write(self.project / 'qa/autopilot-gate.json', self.gate)
        self.run = {'id': self.run_id, 'status': 'PUBLICATION_HELD',
                    'createdAt': '2026-10-03T22:00:05+00:00',
                    'projectPath': str(self.project), 'videoSha256': C.sha(self.video),
                    'title': 'Offline Eddie fixture', 'producerPhaseActive': False,
                    'slot': '2026-10-03T19:00', 'publishStartedAt': '2026-10-03T23:05:00+00:00',
                    'finishedAt': '2026-10-03T23:05:01+00:00', 'failure': ''}
        C.write(self.root / 'runs' / self.run_id / 'run.json', self.run)
        self.ledger = [{'id': self.run_id, 'at': self.run['publishStartedAt'],
                        'title': self.run['title'], 'projectPath': str(self.project),
                        'sha256': self.run['videoSha256'], 'status': 'PUBLICATION_HELD',
                        'slot': self.run['slot']}]
        C.write(self.root / 'state/publications.json', self.ledger)
        self.validator = Mock(return_value=dict(self.gate, blockedReasons=[]))
        self.action = Mock(side_effect=AssertionError('No remote action is allowed in recovery'))
        self.publish_project = Mock(side_effect=AssertionError('No publishing is allowed in recovery'))
        self.runtime = Mock(return_value={'status': 'PASS'})
        self.notices = Mock()
        self.subprocess = Mock(side_effect=AssertionError('No subprocess is allowed in recovery'))
        for mock in (patch.object(C, 'ROOT', self.root), patch.object(C, 'WORK', self.work),
                     patch.object(C, 'NOW', lambda: self.clock), patch.object(C, 'notify', self.notices),
                     patch.object(C, 'module', side_effect=self.module),
                     patch.object(C.subprocess, 'run', self.subprocess),
                     patch.object(C.subprocess, 'Popen', self.subprocess),
                     patch.object(C, '_pending_story', return_value=None),
                     patch.object(P, 'ROOT', self.root), patch.object(P, 'WORK', self.work)):
            mock.start()
            self.addCleanup(mock.stop)

    def module(self, name, path):
        if Path(path) == self.root / 'scripts/publisher.py':
            return types.SimpleNamespace(asset_path=P.asset_path, publish_project=self.publish_project,
                                         action=self.action, pre_reservation_runtime=self.runtime)
        if Path(path) == self.root / 'production/validate.py':
            return types.SimpleNamespace(validate=self.validator)
        raise AssertionError('Unexpected module: ' + str(path))

    def saved(self):
        return C.read(self.root / 'runs' / self.run_id / 'run.json')

    def recover(self):
        result = C.recover_preupload(self.run_id)
        self.action.assert_not_called()
        self.publish_project.assert_not_called()
        self.subprocess.assert_not_called()
        return result

    def assert_held(self, message):
        with self.assertRaisesRegex(AssertionError, message):
            self.recover()
        self.assertEqual(self.saved()['status'], 'PUBLICATION_HELD')
        self.assertEqual(C.publications(), self.ledger)
        self.action.assert_not_called()
        self.publish_project.assert_not_called()
        self.subprocess.assert_not_called()

    def test_safe_empty_preparation_requeues_without_network_and_preserves_audit(self):
        result = self.recover()
        self.assertEqual(result['status'], 'READY')
        self.assertFalse(result['uploaded'])
        saved = self.saved()
        self.assertNotIn('publishStartedAt', saved)
        self.assertNotIn('slot', saved)
        attempt = saved['preuploadRecoveryHistory'][0]
        self.assertEqual(attempt['slot'], self.run['slot'])
        self.assertEqual(attempt['publishStartedAt'], self.run['publishStartedAt'])
        self.assertEqual(C.sha(attempt['auditPath']), attempt['auditSha256'])
        audit = C.read(attempt['auditPath'])
        self.assertEqual(audit['originalLedger'], self.ledger[0])
        self.assertEqual(audit['networkActions'], 0)
        self.assertFalse(audit['newUploadAuthorizedByRecovery'])
        self.assertEqual(C.publications()[0]['status'], 'PREUPLOAD_ABORTED_VERIFIED')
        self.validator.assert_called_once_with(self.project, self.root / 'config/authorization.json', self.work)

    def test_absent_preparation_directory_is_safe(self):
        (self.project / 'publish').rmdir()
        self.assertEqual(self.recover()['status'], 'READY')

    def test_any_publication_directory_artifact_is_held(self):
        for name in ('facebook-upload-attempt.json', 'youtube-upload-receipt.json',
                     'final-receipt.json', 'preflight-run.log', '.unknown-artifact'):
            with self.subTest(name=name):
                artifact = self.project / 'publish' / name
                artifact.write_text('{}')
                self.assert_held('preparation/attempt evidence exists')
                artifact.unlink()
        folder = self.project / 'publish/unknown-empty-folder'
        folder.mkdir()
        self.assert_held('preparation/attempt evidence exists')

    def test_prior_run_receipt_and_owner_exception_are_held(self):
        for key in ('receipt', 'ownerPublication', 'archive'):
            with self.subTest(key=key):
                C.write(self.root / 'runs' / self.run_id / 'run.json', dict(self.run, **{key: {'status': 'existing'}}))
                self.assert_held('Existing receipt, owner exception or archive')

    def test_changed_reviewed_export_or_cover_is_held(self):
        for artifact in (self.video, self.cover):
            with self.subTest(artifact=artifact.name):
                original = artifact.read_bytes()
                artifact.write_bytes(b'changed')
                self.assert_held('Reviewed evidence changed')
                artifact.write_bytes(original)

    def test_changed_authorization_is_held(self):
        C.write(self.root / 'config/authorization.json', dict(self.auth, extra='changed'))
        self.assert_held('Standing authorization changed')

    def test_outside_project_and_symlink_project_are_held(self):
        outside = self.work / 'outside/remotion-auto-fixture'
        outside.mkdir(parents=True)
        C.write(self.root / 'runs' / self.run_id / 'run.json', dict(self.run, projectPath=str(outside)))
        self.assert_held('Unexpected publication project')
        alias = self.work / 'remotion-auto-alias'
        alias.symlink_to(self.project, target_is_directory=True)
        C.write(self.root / 'runs' / self.run_id / 'run.json', dict(self.run, projectPath=str(alias)))
        self.assert_held('Unexpected publication project')

    def test_story_attempt_and_receipt_are_held(self):
        folder = self.root / 'runs' / self.run_id / 'facebook-stories'
        for name in ('attempt.json', 'receipt.json', 'coordinator.json', 'part-01/attempt.json'):
            with self.subTest(name=name):
                artifact = folder / name
                C.write(artifact, {'status': 'existing'})
                self.assert_held('Story')
                artifact.unlink()
                if artifact.parent != folder:
                    artifact.parent.rmdir()

    def test_changed_current_gate_is_held_without_replacing_review(self):
        self.validator.return_value = {'status': 'BLOCKED', 'blockedReasons': ['Current check failed']}
        review = (self.project / 'qa/production-review.json').read_bytes()
        self.assert_held('Current release gate')
        self.assertEqual((self.project / 'qa/production-review.json').read_bytes(), review)

    def test_old_slot_remains_consumed_even_without_ledger(self):
        self.recover()
        cfg = dict(self.cfg, minimumGapMinutes=0)
        self.assertIsNone(C.due_slot(self.clock, cfg, [], [self.saved()]))

    def test_initial_immediate_is_not_reused_after_recovery(self):
        self.run['slot'] = 'initial-immediate'
        self.ledger[0]['slot'] = 'initial-immediate'
        C.write(self.root / 'runs' / self.run_id / 'run.json', self.run)
        C.write(self.root / 'state/publications.json', self.ledger)
        self.recover()
        cfg = dict(self.cfg, publishNowFirstRun=True)
        early = datetime(2026, 10, 4, 8, tzinfo=timezone.utc)
        self.assertIsNone(C.due_slot(early, cfg, [], [self.saved()]))

    def test_timer_waits_then_enters_canonical_preflight_at_next_slot(self):
        self.recover()
        self.assertEqual(C.publish()['status'], 'WAITING_FOR_SLOT')
        self.publish_project.assert_not_called()
        self.clock = datetime(2026, 10, 4, 1, tzinfo=timezone.utc)
        prepared = Mock(return_value=self.project / 'publish')
        staged = Mock(side_effect=RuntimeError('Offline preflight sentinel; no upload'))
        real_publish = P.publish_project

        def canonical_publish(project, run):
            reserved = self.saved()
            self.assertEqual(reserved['status'], 'PUBLISHING')
            self.assertEqual(reserved['slot'], '2026-10-03T21:00')
            self.assertEqual(C.publications()[0]['at'], run['publishStartedAt'])
            self.assertEqual(C.publications()[0]['slot'], run['slot'])
            return real_publish(project, run)

        self.publish_project.side_effect = canonical_publish
        with patch.object(P, 'prepare', prepared), patch.object(P, 'action', staged):
            result = C.publish()
        self.assertEqual(result['status'], 'PUBLICATION_HELD')
        self.assertIn('Offline preflight sentinel', result['failure'])
        prepared.assert_called_once()
        staged.assert_called_once_with(self.project, 'preflight')
        self.assertEqual(len(C.publications()), 1)
        self.assertEqual(self.saved()['preuploadRecoveryHistory'][0]['slot'], '2026-10-03T19:00')
        self.subprocess.assert_not_called()

    def test_daily_cap_and_gap_remain_enforced(self):
        self.recover()
        record = self.saved()
        now = datetime(2026, 10, 4, 1, tzinfo=timezone.utc)
        counted = [dict(self.ledger[0], id=str(i), at='2026-10-03T20:00:00+00:00') for i in range(8)]
        self.assertIsNone(C.due_slot(now, self.cfg, counted, [record]))
        recent = [dict(self.ledger[0], at='2026-10-04T00:30:00+00:00')]
        self.assertIsNone(C.due_slot(now, self.cfg, recent, [record]))

    def test_duplicate_recovery_and_busy_lock_do_not_requeue(self):
        self.recover()
        with self.assertRaisesRegex(AssertionError, 'Only a held publication'):
            self.recover()
        saved = self.saved()
        with C.lock('publisher') as acquired:
            self.assertTrue(acquired)
            self.assertEqual(C.recover_preupload(self.run_id)['status'], 'ALREADY_RUNNING')
        self.assertEqual(self.saved(), saved)


if __name__ == '__main__':
    unittest.main()
