"""Offline exact-run intent registration and shared timing proof regressions.

Real coordinator policy and immediate-request checks operate in owned temporary
directories. Only media inspection is mocked; no worker or publication API runs.
"""
import copy
import importlib.util
import json
import os
import stat
import sys
import types
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock, patch


BASE = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    sys.modules[name] = value
    spec.loader.exec_module(value)
    return value


F = load('asap_intent_coordinator_fixture', BASE / 'tests/test_producer_objective_coordinator.py')
A = load('asap_intent_under_test', BASE / 'scripts/asap_release_intent.py')
C, P = F.C, F.P


class ASAPReleaseIntentTests(unittest.TestCase):
    save_authority = F.ProducerObjectiveCoordinatorTests.save_authority
    prepare_fixture = F.ProducerObjectiveCoordinatorTests.prepare_fixture
    bind = F.ProducerObjectiveCoordinatorTests.bind
    gate = F.ProducerObjectiveCoordinatorTests.gate
    run_checks = F.ProducerObjectiveCoordinatorTests.run_checks

    def setUp(self):
        F.ProducerObjectiveCoordinatorTests.setUp(self)
        self.prepare_fixture()
        self.policy = self.bind()
        self.run_checks(self.gate())
        delivery = C.read(self.project / 'delivery.json')
        delivery.update(status='READY_FOR_REVIEW', published=False, qa={})
        for key in ('technical', 'browser', 'source', 'audio', 'captionFit', 'style', 'visual'):
            path = self.project / 'qa' / (key + '.json')
            C.write(path, {'offlineFixture': True, 'role': key})
            delivery['qa'][key] = str(path)
        C.write(self.project / 'delivery.json', delivery)
        self.gate_path = self.project / 'qa/autopilot-gate.json'
        gate = C.read(self.gate_path)
        for name in list(delivery['qa'].values()) + [str(self.video), str(self.project / 'output/cover.jpg'), str(self.project / 'delivery.json'), str(self.project / 'output/post-draft.json')]:
            gate['evidenceSha256'][name] = C.sha(Path(name))
        C.write(self.gate_path, gate)
        self.run.update(status='READY', producerPhaseActive=False)
        self.run['releaseChecks']['gateSha256'] = C.sha(self.gate_path)
        C.put(self.run)
        self.clock += timedelta(minutes=5)
        owner_time = self.clock - timedelta(minutes=3)
        self.intent = {
            'schemaVersion': 1, 'kind': 'owner_asap_release_intent', 'status': 'PENDING',
            'authorized': True, 'authorizedBy': A.OWNER, 'publishNow': True,
            'exactUserInstruction': A.INSTRUCTION, 'overrideMinimumGapForThisRun': True,
            'runId': self.run['id'], 'requestedAt': owner_time.isoformat(),
            'expiresAt': (owner_time + timedelta(hours=2)).isoformat(),
            'authorizationSha256': C.sha(self.root / 'config/authorization.json'),
            'runReleasePolicySha256': self.policy['sha256'],
        }
        self.intent_path = self.root / 'state/asap-release-intents' / (self.run['id'] + '.json')
        self.request_path = self.root / 'state/immediate-publication-requests' / (self.run['id'] + '.json')
        self.save_intent()
        self.inspection = Mock(side_effect=lambda *args, **kw: C.read(self.gate_path))
        def modules(name, path):
            if name == 'fls_immediate_assets':
                return P
            if name == 'fls_immediate_validation':
                return types.SimpleNamespace(validate=self.inspection)
            raise AssertionError('No other offline module may run: ' + name)
        item = patch.object(C, 'module', side_effect=modules)
        item.start(); self.addCleanup(item.stop)
        self.worker = Mock(side_effect=AssertionError('An ASAP intent cannot start a worker'))
        self.api = Mock(side_effect=AssertionError('An ASAP intent cannot upload'))
        for target, name, value in ((C, 'worker', self.worker), (P, 'action', self.api)):
            item = patch.object(target, name, value)
            item.start(); self.addCleanup(item.stop)
        self.control = types.SimpleNamespace(**vars(C))
        self.check_request = Mock(wraps=C._immediate_request)
        self.control._immediate_request = self.check_request

    def save_intent(self):
        C.write(self.intent_path, self.intent)
        self.intent_path.chmod(0o600)
        self.intent_path.parent.chmod(0o700)

    def select(self, records=None):
        result = A.select(self.cfg, [self.run] if records is None else records, self.control)
        self.worker.assert_not_called()
        self.api.assert_not_called()
        return result

    def assert_held_without_request(self):
        self.assertIsNone(self.select())
        self.assertFalse(self.request_path.exists())
        self.check_request.assert_not_called()
        self.inspection.assert_not_called()
        reports = list((self.root / 'state/asap-release-holds').glob('*.json'))
        self.assertTrue(reports)
        for path in reports:
            report = C.read(path)
            self.assertEqual(report['status'], 'HELD')
            self.assertEqual(report['networkActions'], 0)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_ready_registers_exact_cut_with_owner_time_and_true_proof(self):
        original_intent = self.intent_path.read_bytes()
        original_run = copy.deepcopy(self.run)
        self.assertEqual(self.select(), (self.run['id'], str(self.request_path)))
        request = C.read(self.request_path)
        self.assertEqual(request['userInstruction'], 'Post one now')
        self.assertEqual(request['ownerRequestedAt'], self.intent['requestedAt'])
        self.assertEqual(request['requestedAt'], self.clock.isoformat())
        self.assertEqual(request['expiresAt'], self.intent['expiresAt'])
        self.assertIs(request['overrideMinimumGapForThisRun'], True)
        self.assertEqual(request['intentSha256'], C.sha(self.intent_path))
        self.assertEqual(request['videoSha256'], C.sha(self.video))
        self.assertEqual(request['releaseGateSha256'], C.sha(self.gate_path))
        self.assertNotIn('productionRequest', request)
        self.assertEqual(stat.S_IMODE(self.request_path.stat().st_mode), 0o600)
        self.assertEqual(self.intent_path.read_bytes(), original_intent)
        self.assertEqual(self.run, original_run)
        self.check_request.assert_called_once()
        self.inspection.assert_called_once()
        self.assertFalse((self.project / 'publish').exists())

    def test_explicit_false_preserves_ordinary_spacing(self):
        self.intent['overrideMinimumGapForThisRun'] = False
        self.save_intent()
        self.assertIsNotNone(self.select())
        self.assertIs(C.read(self.request_path)['overrideMinimumGapForThisRun'], False)
        self.assertNotIn('immediateSpacingOverride', self.run)

    def test_busy_runs_are_quiet_and_register_nothing(self):
        for status, active in (('PRODUCING', True), ('REVIEWING', False), ('READY', True)):
            with self.subTest(status=status, active=active):
                self.run.update(status=status, producerPhaseActive=active)
                self.assertIsNone(self.select())
                self.assertFalse(self.request_path.exists())
                self.check_request.assert_not_called()
        self.assertFalse((self.root / 'state/asap-release-holds').exists())

    def test_reservation_terminal_and_receipt_never_register_or_repost(self):
        original = copy.deepcopy(self.run)
        for change in ({'status': 'PUBLISHING'}, {'status': 'PUBLISHED_VERIFIED'},
                       {'status': 'BLOCKED'}, {'publishStartedAt': self.clock.isoformat()},
                       {'receipt': {'status': 'PUBLISHED_VERIFIED'}}):
            with self.subTest(change=change):
                self.run.clear(); self.run.update(original); self.run.update(change)
                self.assertIsNone(self.select())
                self.assertFalse(self.request_path.exists())
                self.check_request.assert_not_called()

    def test_existing_upload_attempt_or_receipt_requires_reconciliation(self):
        folder = self.project / 'publish'
        folder.mkdir()
        for name in ('youtube-upload-attempt.json', 'facebook-upload-receipt.json', 'final-receipt.json'):
            with self.subTest(name=name):
                path = folder / name
                C.write(path, {'existing': True})
                self.assertIsNone(self.select())
                self.assertFalse(self.request_path.exists())
                self.check_request.assert_not_called()
                path.unlink()

    def test_expired_future_unaware_long_or_pre_run_intent_is_held(self):
        baseline = copy.deepcopy(self.intent)
        for changes in (
                {'expiresAt': self.clock.isoformat()},
                {'requestedAt': (self.clock + timedelta(seconds=1)).isoformat()},
                {'requestedAt': self.intent['requestedAt'].split('+')[0]},
                {'expiresAt': (self.clock + timedelta(hours=3)).isoformat()},
                {'requestedAt': (self.clock - timedelta(minutes=6)).isoformat()},
                {'createdAt': (self.clock + timedelta(seconds=1)).isoformat()}):
            with self.subTest(changes=changes):
                self.intent = dict(baseline, **changes); self.save_intent()
                self.assert_held_without_request()

    def test_owner_scope_exact_quote_hashes_and_explicit_bool_are_required(self):
        baseline = copy.deepcopy(self.intent)
        cases = [('authorized', False), ('publishNow', False), ('authorizedBy', 'another owner'),
                 ('exactUserInstruction', 'Post one now '), ('authorizationSha256', '0' * 64),
                 ('runReleasePolicySha256', '0' * 64), ('overrideMinimumGapForThisRun', 'true'),
                 ('overrideMinimumGapForThisRun', None), ('overrideMinimumGapForThisRun', 1),
                 ('status', 'CONSUMED'), ('schemaVersion', True)]
        for key, value in cases:
            with self.subTest(key=key, value=value):
                self.intent = dict(baseline, **{key: value}); self.save_intent()
                self.assert_held_without_request()

    def test_new_policy_and_current_six_reel_scope_are_required(self):
        for changes in ({'enabled': False}, {'targetDailyReels': 7},
                        {'releaseReviewMode': 'independent'}, {'independentReviewEnabled': True}):
            with self.subTest(changes=changes):
                baseline = self.cfg.copy(); self.cfg.update(changes)
                self.assert_held_without_request(); self.cfg.clear(); self.cfg.update(baseline)
        binding = self.run.pop('releaseReviewPolicy')
        self.assert_held_without_request()
        self.run['releaseReviewPolicy'] = binding

    def test_different_or_duplicate_run_cannot_consume_intent(self):
        for records in ([], [dict(self.run, id='20261011T130001Z')], [self.run, self.run]):
            with self.subTest(count=len(records)):
                self.assertIsNone(self.select(records))
                self.assertFalse(self.request_path.exists())
        self.intent['runId'] = '20261011T130001Z'; self.save_intent()
        self.assert_held_without_request()

    def test_missing_qa_changed_qa_or_unsealed_gate_cannot_register(self):
        delivery = C.read(self.project / 'delivery.json')
        audio = Path(delivery['qa']['audio'])
        original_audio = audio.read_bytes()
        audio.unlink(); self.assert_held_without_request()
        audio.write_bytes(original_audio + b'changed'); audio.chmod(0o600)
        self.assert_held_without_request()
        audio.write_bytes(original_audio)
        self.gate_path.write_bytes(self.gate_path.read_bytes() + b' ')
        self.assert_held_without_request()

    def test_different_video_and_cover_cut_are_held(self):
        for path in (self.video, self.project / 'output/cover.jpg'):
            with self.subTest(path=path.name):
                original = path.read_bytes(); path.write_bytes(original + b' changed')
                self.assert_held_without_request(); path.write_bytes(original)

    def test_private_single_link_real_intent_is_required(self):
        self.intent_path.chmod(0o644); self.assert_held_without_request()
        self.intent_path.chmod(0o600)
        alias = self.intent_path.with_suffix('.alias')
        alias.hardlink_to(self.intent_path); self.assert_held_without_request(); alias.unlink()
        self.intent_path.rename(alias); self.intent_path.symlink_to(alias)
        self.assert_held_without_request()

    def test_repeat_select_preserves_frozen_registration_bytes_and_expiry(self):
        self.assertIsNotNone(self.select())
        original = self.request_path.read_bytes()
        self.clock += timedelta(minutes=8)
        self.assertIsNotNone(self.select())
        self.assertEqual(self.request_path.read_bytes(), original)
        self.assertEqual(self.check_request.call_count, 2)

    def test_changed_intent_or_request_is_not_refreshed(self):
        self.assertIsNotNone(self.select())
        original = self.request_path.read_bytes()
        self.intent['expiresAt'] = (self.clock + timedelta(minutes=45)).isoformat()
        self.save_intent()
        self.assertIsNone(self.select())
        self.assertEqual(self.request_path.read_bytes(), original)
        self.assertEqual(self.check_request.call_count, 1)
        self.intent['expiresAt'] = C.read(self.request_path)['expiresAt']; self.save_intent()
        request = C.read(self.request_path)
        request['videoSha256'] = '0' * 64; C.write(self.request_path, request)
        tampered = self.request_path.read_bytes()
        self.assertIsNone(self.select())
        self.assertEqual(self.request_path.read_bytes(), tampered)
        self.assertEqual(self.check_request.call_count, 1)

    def test_publication_reservation_after_registration_prevents_replay(self):
        self.assertIsNotNone(self.select())
        original = self.request_path.read_bytes()
        self.run.update(status='PUBLISHING', publishStartedAt=self.clock.isoformat())
        self.assertIsNone(self.select())
        self.assertEqual(self.request_path.read_bytes(), original)
        self.assertEqual(self.check_request.call_count, 1)

    def test_fresh_objective_gate_failure_never_returns_release(self):
        self.inspection.return_value = None
        self.inspection.side_effect = lambda *a, **k: {'status': 'BLOCKED', 'blockedReasons': ['Offline failed actual gate']}
        self.assertIsNone(self.select())
        self.assertTrue(self.request_path.exists())
        self.assertFalse((self.project / 'publish').exists())
        self.assertEqual(self.run['status'], 'READY')

    def test_no_intent_is_a_noop_and_hold_does_not_select_another_run(self):
        self.intent_path.unlink()
        self.assertIsNone(self.select())
        self.assertFalse(self.request_path.exists())
        self.save_intent(); self.intent_path.write_text('{invalid-json')
        self.assertIsNone(self.select([self.run, dict(self.run, id='20261011T130001Z')]))
        self.assertFalse(self.request_path.exists())

    def registered_request(self):
        self.assertIsNotNone(self.select())
        return C.read(self.request_path)

    def validate_timing(self, request, run=None):
        return C.TIMING_AUTHORIZATION.validate(self.root, self.run if run is None else run, request, self.clock)

    def test_true_timing_proof_is_read_only_before_and_after_matching_gap_audit(self):
        request = self.registered_request()
        original_intent, original_request = self.intent_path.read_bytes(), self.request_path.read_bytes()
        self.assertIsNone(self.validate_timing(request))
        reserved = dict(self.run, status='PUBLISHING', immediateSpacingOverride={
            'userInstruction': 'Post one now', 'requestSha256': C.sha(self.request_path)})
        self.assertIsNone(self.validate_timing(request, reserved))
        self.assertEqual(self.intent_path.read_bytes(), original_intent)
        self.assertEqual(self.request_path.read_bytes(), original_request)

    def test_true_timing_without_proof_or_wrong_run_is_rejected(self):
        request = self.registered_request()
        for changes in ({'intentPath': None}, {'intentSha256': '0' * 64},
                        {'ownerRequestedAt': self.clock.isoformat()},
                        {'runId': '20261011T130001Z'}, {'productionRequest': {}},
                        {'authorized': False}, {'publishNow': False}, {'schemaVersion': True},
                        {'overrideMinimumGapForThisRun': 1}):
            with self.subTest(changes=changes), self.assertRaises((AssertionError, OSError, ValueError)):
                self.validate_timing(dict(request, **changes))
        self.intent_path.unlink()
        with self.assertRaises(OSError): self.validate_timing(request)

    def test_true_timing_rejects_tampered_expired_or_different_owner_evidence(self):
        request = self.registered_request()
        for path in (self.intent_path, Path(self.policy['path']), self.root / 'config/authorization.json'):
            with self.subTest(path=path.name):
                original = path.read_bytes(); path.write_bytes(original + b' ')
                with self.assertRaises(AssertionError): self.validate_timing(request)
                path.write_bytes(original)
        changed = dict(request, videoSha256='0' * 64)
        C.write(self.request_path, changed)
        with self.assertRaises(AssertionError): self.validate_timing(request)
        C.write(self.request_path, request)
        self.clock += timedelta(hours=2)
        with self.assertRaises(AssertionError): self.validate_timing(request)

    def test_true_timing_cannot_inherit_another_audit_or_quality_exception(self):
        request = self.registered_request()
        for changes in ({'ownerPublication': {'approved': True}},
                        {'immediateSpacingOverride': {'userInstruction': 'post now', 'requestSha256': C.sha(self.request_path)}},
                        {'immediateSpacingOverride': {'userInstruction': 'Post one now', 'requestSha256': '0' * 64}}):
            with self.subTest(changes=changes), self.assertRaises(AssertionError):
                self.validate_timing(request, dict(self.run, **changes))

    def test_false_and_legacy_timing_do_not_acquire_gap_exceptions(self):
        false = {'userInstruction': 'Post one now', 'overrideMinimumGapForThisRun': False}
        self.assertIsNone(self.validate_timing(false))
        with self.assertRaises(AssertionError): self.validate_timing({'userInstruction': 'Post one now'})
        with self.assertRaises(AssertionError):
            self.validate_timing(false, dict(self.run, immediateSpacingOverride={'approved': True}))
        self.assertIsNone(self.validate_timing({'userInstruction': 'post now'}))
        with self.assertRaises(AssertionError):
            self.validate_timing({'userInstruction': 'post one now', 'overrideMinimumGapForThisRun': True})


if __name__ == '__main__':
    unittest.main()
