"""Offline policy dispatch and publication binding checks; no media or APIs.

Every fixture lives in an owned temporary directory. The model worker,
validator and script generator are replaced where the boundary is exercised.
"""
import copy
import importlib.util
import json
import stat
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch


BASE = Path(__file__).resolve().parents[1]
OWNER = 'User in Codex thread 01a08a03-13bf-79f3-bcc8-3b311d3759f4'
INSTRUCTION = 'bro remove these long independent review we have to post 5-6 daily'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


C = load('producer_objective_control_under_test', BASE / 'scripts/control.py')
P = load('producer_objective_publisher_under_test', BASE / 'scripts/publisher.py')


class ProducerObjectiveCoordinatorTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        self.root = self.work / 'reel-autopilot'
        for name in ('config', 'runs', 'state', 'production'):
            (self.root / name).mkdir(parents=True)
        self.clock = datetime(2026, 10, 11, 13, 0, tzinfo=timezone.utc)
        self.cfg = {
            'enabled': True, 'timezone': 'America/New_York',
            'targetDailyReels': 6, 'releaseReviewMode': 'producer_objective',
            'independentReviewEnabled': False, 'minimumGapMinutes': 105,
            'missedSlotGraceMinutes': 75, 'publishNowFirstRun': False,
            'slots': ['07:00', '10:00', '13:00', '16:00', '19:00', '22:00'],
            'maxReviewMinutes': 20, 'reviewModel': 'offline-review',
            'reviewReasoningEffort': 'high',
        }
        self.auth = {
            'authorized': True, 'authorizedBy': OWNER,
            'autonomousPublishing': True, 'maximumDailyReels': 6,
            'targetDailyReels': 6, 'facebookSchedulingAllowed': False,
            'directFallbackAllowed': False, 'requiredUploadCountry': 'US',
            'userInstruction': INSTRUCTION, 'youtubeChannelId': 'offline-channel',
            'facebookPageId': 'offline-page',
            'reviewPolicy': {
                'mode': 'producer_objective', 'independentReviewEnabled': False,
                'authorizedBy': OWNER, 'exactUserInstruction': INSTRUCTION,
                'effectiveAt': '2026-10-11T12:50:00+00:00',
            },
        }
        self.save_authority()
        for target in (C, P):
            for name, value in (('ROOT', self.root), ('WORK', self.work)):
                item = patch.object(target, name, value)
                item.start()
                self.addCleanup(item.stop)
        item = patch.object(C, 'NOW', lambda: self.clock)
        item.start()
        self.addCleanup(item.stop)
        item = patch.object(C, '_check_requested_artist')
        item.start()
        self.addCleanup(item.stop)
        (self.root / 'production/reviewer-prompt.md').write_text('Offline reviewer contract')
        self.run = {
            'id': '20261011T130000Z', 'createdAt': self.clock.isoformat(),
            'status': 'REVIEWING', 'videoSha256': 'a' * 64,
        }
        self.project = self.work / ('remotion-auto-offline-' + self.run['id'])
        for name in ('qa', 'output', 'scripts', 'research'):
            (self.project / name).mkdir(parents=True)
        self.run['projectPath'] = str(self.project)
        C.put(self.run)

    def save_authority(self):
        C.write(self.root / 'config/settings.json', self.cfg)
        C.write(self.root / 'config/authorization.json', self.auth)

    def bind(self):
        C._bind_new_release_policy(self.run, self.cfg)
        C.put(self.run)
        return self.run['releaseReviewPolicy']

    def gate(self, status='READY_TO_PUBLISH'):
        return {
            'schemaVersion': 1, 'status': status,
            'checkedAt': self.clock.isoformat(), 'videoSha256': self.run['videoSha256'],
            'authorizationSha256': C.sha(self.root / 'config/authorization.json'),
            'blockedReasons': [] if status == 'READY_TO_PUBLISH' else
                [{'code': 'CAPTION_OVERLAY', 'detail': 'Actual ink extends too low'}],
            'evidenceSha256': {},
            'reviewPolicy': {
                'mode': 'producer_objective', 'independentReviewPerformed': False,
                'producerVisualInspectionRequired': True,
                'authorizationSha256': C.sha(self.root / 'config/authorization.json'),
            },
        }

    def run_checks(self, gate):
        validator = Mock(return_value=copy.deepcopy(gate))
        with patch.object(C, 'module', return_value=types.SimpleNamespace(validate=validator)), \
                patch.object(C, 'worker') as worker:
            C.review_project(self.run, self.cfg)
        worker.assert_not_called()
        validator.assert_called_once_with(
            self.project, self.root / 'config/authorization.json', self.work,
            review_mode='producer_objective')
        return C.read(self.project / 'qa/autopilot-gate.json')

    def test_six_daily_enabled_under_exact_owner_policy(self):
        self.assertEqual(C.assert_enabled(), self.cfg)

    def test_daily_target_and_owner_policy_must_agree(self):
        cases = (
            ('configuration exceeds owner cap', {'targetDailyReels': 7}, {}),
            ('old eight-reel cap', {}, {'maximumDailyReels': 8}),
            ('larger matching cap cannot change the six-reel policy', {'targetDailyReels': 7},
             {'maximumDailyReels': 7, 'targetDailyReels': 7}),
            ('missing owner target', {}, {'targetDailyReels': None}),
            ('different claimed owner', {}, {'authorizedBy': 'another owner'}),
        )
        for label, cfg_changes, auth_changes in cases:
            with self.subTest(label=label):
                cfg = copy.deepcopy(self.cfg)
                auth = copy.deepcopy(self.auth)
                cfg.update(cfg_changes)
                auth.update(auth_changes)
                C.write(self.root / 'config/settings.json', cfg)
                C.write(self.root / 'config/authorization.json', auth)
                with self.assertRaises(AssertionError):
                    C.assert_enabled()
        self.save_authority()

    def test_review_policy_cannot_claim_another_scope_or_enable_review(self):
        for key, value in (('mode', 'independent'), ('independentReviewEnabled', True),
                           ('exactUserInstruction', 'post more without checking anything')):
            with self.subTest(key=key):
                auth = copy.deepcopy(self.auth)
                auth['reviewPolicy'][key] = value
                C.write(self.root / 'config/authorization.json', auth)
                with self.assertRaises(AssertionError):
                    C.assert_enabled()
        self.save_authority()

    def test_unknown_mode_or_silent_legacy_reenable_is_rejected(self):
        for mode in ('misspelled_mode', 'independent', None):
            with self.subTest(mode=mode):
                cfg = dict(self.cfg, releaseReviewMode=mode)
                C.write(self.root / 'config/settings.json', cfg)
                with self.assertRaises(AssertionError):
                    C.assert_enabled()
        self.save_authority()

    def test_boolean_target_and_disabled_or_direct_fallback_are_rejected(self):
        for changes in ({'targetDailyReels': True}, {'enabled': False}):
            with self.subTest(changes=changes):
                cfg = dict(self.cfg, **changes)
                C.write(self.root / 'config/settings.json', cfg)
                with self.assertRaises(AssertionError):
                    C.assert_enabled()
        self.save_authority()
        self.auth['directFallbackAllowed'] = True
        self.save_authority()
        with self.assertRaises(AssertionError):
            C.assert_enabled()

    def test_new_run_binds_private_immutable_current_owner_authority(self):
        binding = self.bind()
        path = Path(binding['path'])
        before = path.read_bytes()
        record = json.loads(before)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(record['runId'], self.run['id'])
        self.assertEqual(record['policy'], self.auth['reviewPolicy'])
        self.assertEqual(record['authorizationSha256'], C.sha(self.root / 'config/authorization.json'))
        self.assertEqual(binding['sha256'], C.sha(path))
        self.assertEqual(C._producer_objective_policy(self.run, self.cfg), binding)
        with self.assertRaisesRegex(AssertionError, 'already bound'):
            C._bind_new_release_policy(self.run, self.cfg)
        self.assertEqual(path.read_bytes(), before)

    def test_historical_run_gets_no_new_policy(self):
        self.run['createdAt'] = '2026-10-11T12:49:59+00:00'
        C._bind_new_release_policy(self.run, self.cfg)
        self.assertNotIn('releaseReviewPolicy', self.run)
        self.assertFalse((self.root / 'runs' / self.run['id'] / 'release-policy.json').exists())
        self.assertIsNone(C._producer_objective_policy(self.run, self.cfg))

    def test_policy_tamper_or_standing_authority_change_rejected_before_worker(self):
        binding = self.bind()
        path = Path(binding['path'])
        before = path.read_bytes()
        path.write_bytes(before + b' ')
        with patch.object(C, 'worker') as worker, self.assertRaisesRegex(AssertionError, 'policy changed'):
            C.review_project(self.run, self.cfg)
        worker.assert_not_called()
        path.write_bytes(before)
        self.auth['userInstruction'] += ' Changed authorization.'
        self.save_authority()
        with self.assertRaisesRegex(AssertionError, 'Standing release policy changed'):
            C._producer_objective_policy(self.run, self.cfg)

    def test_nonprivate_policy_or_historical_binding_is_rejected(self):
        binding = self.bind()
        path = Path(binding['path'])
        path.chmod(0o644)
        with self.assertRaisesRegex(AssertionError, 'Run release policy changed'):
            C._producer_objective_policy(self.run, self.cfg)
        path.chmod(0o600)
        self.run['createdAt'] = '2026-10-11T12:49:59+00:00'
        with self.assertRaisesRegex(AssertionError, 'Historical runs'):
            C._producer_objective_policy(self.run, self.cfg)

    def test_normal_bound_run_uses_objective_validator_without_writing_independent_review(self):
        binding = self.bind()
        historical = self.project / 'qa/production-review.json'
        historical.write_text('{"status":"BLOCKED","historicalVideoSha256":"old"}')
        before = historical.read_bytes()
        gate = self.run_checks(self.gate())
        self.assertEqual(historical.read_bytes(), before)
        self.assertEqual(gate['evidenceSha256'][binding['path']], binding['sha256'])
        self.assertEqual(gate['reviewPolicy']['runPolicyPath'], binding['path'])
        self.assertEqual(gate['reviewPolicy']['runPolicySha256'], binding['sha256'])
        checks = C.read(self.root / 'runs' / self.run['id'] / 'run.json')['releaseChecks']
        self.assertEqual(checks['mode'], 'producer_objective')
        self.assertIs(checks['independentReviewPerformed'], False)
        self.assertEqual(checks['gateSha256'], C.sha(self.project / 'qa/autopilot-gate.json'))
        self.assertFalse((self.root / 'runs' / self.run['id'] / 'reviewer-result.json').exists())

    def test_failed_objective_check_is_recorded_and_never_turned_into_ready_or_review_pass(self):
        self.bind()
        gate = self.gate('BLOCKED')
        with patch.object(C, 'module', return_value=types.SimpleNamespace(validate=lambda *a, **k: gate)), \
                patch.object(C, 'worker') as worker, \
                self.assertRaisesRegex(AssertionError, 'Producer release checks'):
            C.review_project(self.run, self.cfg)
        worker.assert_not_called()
        saved = C.read(self.project / 'qa/autopilot-gate.json')
        self.assertEqual(saved['status'], 'BLOCKED')
        self.assertEqual(self.run['status'], 'REVIEWING')
        self.assertEqual(self.run['releaseChecks']['status'], 'BLOCKED')
        self.assertFalse((self.project / 'qa/production-review.json').exists())

    def test_explicit_labelled_legacy_review_keeps_independent_worker_and_gate(self):
        self.run['createdAt'] = '2026-10-11T12:49:59+00:00'
        C._bind_new_release_policy(self.run, self.cfg)
        self.assertNotIn('releaseReviewPolicy', self.run)
        for relative in C.REVIEW_ROLES.values():
            path = self.project / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'offline image fixture')
        self.run['reviewHandoffReservation'] = {
            'videoSha256': self.run['videoSha256'],
            'reservedAt': self.clock.isoformat(),
        }
        review = {
            'status': 'PASS', 'videoSha256': self.run['videoSha256'],
            'reviewedAt': self.clock.isoformat(), 'unresolvedIssues': [],
            'reviewer': {'role': 'independent_codex_reviewer',
                         'runId': self.run['id'] + '-independent-review-handoff'},
        }
        validator = Mock(return_value={'status': 'READY_TO_PUBLISH', 'blockedReasons': []})
        with patch.object(C, 'worker', return_value=review) as worker, \
                patch.object(C, '_adopt_producer_phase'), \
                patch.object(C, 'module', return_value=types.SimpleNamespace(validate=validator)):
            C.review_project(self.run, self.cfg, review_label='handoff')
        worker.assert_called_once()
        self.assertIs(worker.call_args.args[-1], True)
        validator.assert_called_once_with(self.project, self.root / 'config/authorization.json', self.work)
        self.assertEqual(C.read(self.project / 'qa/production-review.json'), review)
        self.assertNotIn('releaseChecks', self.run)

    def test_new_policy_label_cannot_reenable_independent_worker(self):
        binding = self.bind()
        validator = Mock(return_value=self.gate())
        with patch.object(C, 'module', return_value=types.SimpleNamespace(validate=validator)), \
                patch.object(C, 'worker') as worker:
            C.review_project(self.run, self.cfg, review_label='handoff')
        worker.assert_not_called()
        validator.assert_called_once_with(
            self.project, self.root / 'config/authorization.json', self.work,
            review_mode='producer_objective')
        gate = C.read(self.project / 'qa/autopilot-gate.json')
        self.assertEqual(gate['reviewPolicy']['runPolicySha256'], binding['sha256'])
        self.assertFalse((self.project / 'qa/production-review.json').exists())

    def test_six_daily_reservations_reach_cap_and_five_allow_sixth_slot(self):
        now = datetime(2026, 10, 12, 2, 0, tzinfo=timezone.utc)
        ledger = [{'at': f'2026-10-11T{hour:02}:00:00+00:00'} for hour in (11, 14, 17, 20, 23)]
        self.assertEqual(C.due_slot(now, self.cfg, ledger, []), '2026-10-11T22:00')
        # Six reservations with the latest still three hours ago: failure must
        # come from the daily ceiling, rather than accidentally from spacing.
        ledger.insert(0, {'at': '2026-10-11T10:00:00+00:00'})
        self.assertIsNone(C.due_slot(now, self.cfg, ledger, []))

    def prepare_fixture(self):
        self.video = self.project / 'output/reel.mp4'
        self.video.write_bytes(b'Offline media fixture; never decoded or uploaded')
        cover = self.project / 'output/cover.jpg'
        cover.write_bytes(b'Offline cover fixture; never uploaded')
        self.run['videoSha256'] = P.sha(self.video)
        C.write(self.project / 'delivery.json', {
            'video': str(self.video), 'cover': str(cover),
            'sha256': self.run['videoSha256'], 'compositionId': 'OfflineComposition',
            'durationSeconds': 26, 'title': 'Offline exact story',
        })
        C.write(self.project / 'output/post-draft.json', {
            'title': 'Offline exact story', 'youtubeTitle': 'Offline exact story #Shorts',
            'facebookDescription': 'Source https://example.test/offline',
            'youtubeDescription': 'Source https://example.test/offline',
        })
        C.write(self.project / 'qa/cover-selection.json', {'sha256': P.sha(cover)})
        C.write(self.project / 'research/autopilot-topic.json', {
            'artistTerms': ['The Beatles'], 'duplicateTerms': ['offline exact story', 'offline session detail'],
        })

    def test_publisher_rejects_unbound_new_gate_before_preparation(self):
        self.prepare_fixture()
        C.write(self.project / 'qa/autopilot-gate.json', self.gate())
        with patch.object(P, '_publisher_scripts') as scripts, \
                self.assertRaisesRegex(AssertionError, 'Unbound producer review gate'):
            P.prepare(self.project, self.run)
        scripts.assert_not_called()
        self.assertFalse((self.project / 'publish').exists())

    def test_prepare_seals_bound_policy_without_independent_pass(self):
        self.prepare_fixture()
        binding = self.bind()
        self.run_checks(self.gate())
        with patch.object(P, '_publisher_scripts', return_value={}):
            folder = P.prepare(self.project, self.run)
        approval = P.read(folder / 'authorization.json')
        self.assertEqual(approval['instruction'], 'autonomous_post')
        self.assertIs(approval['releaseReviewPolicy']['independentReviewPerformed'], False)
        self.assertNotIn('independentReviewStatus', approval)
        self.assertEqual(P.read(folder / 'gate-inputs.json')[binding['path']], binding['sha256'])
        gate_path = self.project / 'qa/autopilot-gate.json'
        self.assertEqual(P.read(folder / 'gate-inputs.json')[str(gate_path)], P.sha(gate_path))
        self.assertEqual(approval['maximumNewUploadsPerPlatform'], 1)
        self.assertEqual(approval['requiredUploadCountry'], 'US')
        self.assertIs(approval['directFallbackAllowed'], False)
        self.assertEqual(P.read(folder / 'facebook-batch.json')['page_id'], 'offline-page')
        self.assertFalse((self.project / 'qa/production-review.json').exists())

    def test_prepare_rejects_changed_or_unsealed_policy_before_preparation(self):
        self.prepare_fixture()
        self.bind()
        self.run_checks(self.gate())
        gate_path = self.project / 'qa/autopilot-gate.json'
        gate = P.read(gate_path)
        gate['evidenceSha256'].clear()
        C.write(gate_path, gate)
        # Even a malformed coordinator READY record with a matching file hash
        # must not permit an independently unsealed policy at preparation.
        self.run['releaseChecks']['gateSha256'] = C.sha(gate_path)
        with self.assertRaisesRegex(AssertionError, 'Gate does not seal'):
            P.prepare(self.project, self.run)
        self.assertFalse((self.project / 'publish').exists())

    def test_prepare_rejects_changed_current_review_mode_or_ceiling(self):
        self.prepare_fixture()
        self.bind()
        self.run_checks(self.gate())
        for changes in ({'releaseReviewMode': 'independent'},
                        {'independentReviewEnabled': True}, {'targetDailyReels': 8}):
            with self.subTest(changes=changes):
                C.write(self.root / 'config/settings.json', dict(self.cfg, **changes))
                with self.assertRaises(AssertionError):
                    P.prepare(self.project, self.run)
                self.assertFalse((self.project / 'publish').exists())
        self.save_authority()

    def test_ready_gate_changed_after_coordinator_checks_rejected_before_preparation(self):
        self.prepare_fixture()
        self.bind()
        self.run_checks(self.gate())
        self.run.update(status='READY', producerPhaseActive=False)
        C.put(self.run)
        gate_path = self.project / 'qa/autopilot-gate.json'
        old_hash = self.run['releaseChecks']['gateSha256']
        original = gate_path.read_bytes()
        gate_path.write_bytes(original + b'\n')
        self.assertNotEqual(C.sha(gate_path), old_hash)
        with patch.object(P, '_publisher_scripts') as scripts, \
                self.assertRaisesRegex(AssertionError, 'Coordinator release gate changed'):
            P.prepare(self.project, self.run)
        scripts.assert_not_called()
        self.assertFalse((self.project / 'publish').exists())

    def test_missing_or_conflicting_coordinator_release_record_rejected(self):
        self.prepare_fixture()
        self.bind()
        self.run_checks(self.gate())
        original = copy.deepcopy(self.run['releaseChecks'])
        invalid = (
            {}, dict(original, mode='independent'), dict(original, status='BLOCKED'),
            dict(original, independentReviewPerformed=True),
            dict(original, gateSha256='0' * 64),
        )
        for checks in invalid:
            with self.subTest(checks=checks):
                self.run['releaseChecks'] = checks
                with self.assertRaisesRegex(AssertionError, 'Coordinator release gate changed'):
                    P.prepare(self.project, self.run)
                self.assertFalse((self.project / 'publish').exists())

    def timing_request(self):
        self.prepare_fixture()
        binding = self.bind()
        self.run_checks(self.gate())
        self.run.update(status='READY', producerPhaseActive=False)
        C.put(self.run)
        path = self.root / 'state/immediate-publication-requests' / (self.run['id'] + '.json')
        request = {
            'schemaVersion': 1, 'authorized': True, 'publishNow': True,
            'runId': self.run['id'], 'projectPath': str(self.project),
            'userInstruction': 'post now', 'requestedAt': self.clock.isoformat(),
            'expiresAt': (self.clock + timedelta(hours=1)).isoformat(),
            'authorizationSha256': C.sha(self.root / 'config/authorization.json'),
            'videoSha256': self.run['videoSha256'],
            'coverSha256': C.sha(self.project / 'output/cover.jpg'),
            'deliverySha256': C.sha(self.project / 'delivery.json'),
            'postDraftSha256': C.sha(self.project / 'output/post-draft.json'),
            'releaseGateSha256': C.sha(self.project / 'qa/autopilot-gate.json'),
            'runReleasePolicySha256': binding['sha256'],
        }
        C.write(path, request)
        path.chmod(0o600)
        return path, request

    def check_timing(self, path):
        validator = Mock(return_value=self.gate())
        def modules(name, module_path):
            if name == 'fls_immediate_assets':
                return P
            if name == 'fls_immediate_validation':
                return types.SimpleNamespace(validate=validator)
            raise AssertionError('Unexpected offline module: ' + name)
        with patch.object(C, 'module', side_effect=modules), patch.object(C, 'worker') as worker:
            result = C._immediate_request(str(path), self.run)
        worker.assert_not_called()
        validator.assert_called_once_with(
            self.project, self.root / 'config/authorization.json', self.work,
            review_mode='producer_objective')
        return result

    def test_new_policy_immediate_request_checks_gate_and_policy_without_independent_file(self):
        path, request = self.timing_request()
        self.assertNotIn('independentReviewSha256', request)
        self.assertFalse((self.project / 'qa/production-review.json').exists())
        result = self.check_timing(path)
        self.assertEqual(result['releaseReviewMode'], 'producer_objective')
        self.assertEqual(result['sha256'], C.sha(path))
        self.assertIs(result['overrideMinimumGapForThisRun'], False)

    def test_new_policy_timing_rejects_changed_gate_and_policy_before_validator(self):
        path, request = self.timing_request()
        for key in ('releaseGateSha256', 'runReleasePolicySha256'):
            with self.subTest(key=key):
                C.write(path, dict(request, **{key: '0' * 64}))
                with patch.object(C, 'module', return_value=P) as modules, \
                        self.assertRaisesRegex(AssertionError, 'Immediate approved artifacts changed'):
                    C._immediate_request(str(path), self.run)
                self.assertEqual(modules.call_count, 1, 'Only asset path helper may load before seal rejection')
                self.assertFalse((self.project / 'publish').exists())

    def test_publisher_new_policy_timing_preserves_seals_and_no_independent_pass(self):
        path, request = self.timing_request()
        self.run['immediatePublicationRequest'] = self.check_timing(path)
        with patch.object(P, '_publisher_scripts', return_value={}):
            folder = P.prepare(self.project, self.run)
        approval = P.read(folder / 'authorization.json')
        self.assertEqual(approval['instruction'], 'owner_timing_post')
        self.assertNotIn('independentReviewStatus', approval)
        self.assertIs(approval['qualityExceptionUsed'], False)
        self.assertEqual(P.read(folder / 'gate-inputs.json')[str(path)], P.sha(path))
        gate_path = self.project / 'qa/autopilot-gate.json'
        self.assertEqual(P.read(folder / 'gate-inputs.json')[str(gate_path)], P.sha(gate_path))
        provenance = P.attempt_authorization(approval, P.sha(folder / 'authorization.json'))
        self.assertEqual(provenance['mode'], 'explicit_owner_timing_producer_objective')
        self.assertIs(provenance['independentReviewPerformed'], False)
        self.assertEqual(provenance['requestSha256'], P.sha(path))
        self.assertFalse((self.project / 'qa/production-review.json').exists())


class ProducerObjectiveProvenanceTests(unittest.TestCase):
    def approval(self, **extra):
        value = {
            'instruction': 'autonomous_post', 'runId': '20261011T130000Z',
            'approvedSha256': 'a' * 64, 'standingAuthorizationSha256': 'b' * 64,
            'originalInstruction': INSTRUCTION,
            'releaseReviewPolicy': {
                'mode': 'producer_objective', 'independentReviewPerformed': False,
                'producerVisualInspectionRequired': True,
                'authorizationSha256': 'b' * 64,
                'runPolicyPath': '/offline/run/release-policy.json', 'runPolicySha256': 'd' * 64,
            },
        }
        value.update(extra)
        return value

    def test_standing_provenance_truthfully_reports_no_independent_review(self):
        approval = self.approval()
        before = copy.deepcopy(approval)
        result = P.attempt_authorization(approval, 'c' * 64)
        self.assertEqual(approval, before)
        self.assertEqual(result['mode'], 'standing_producer_objective')
        self.assertIs(result['independentReviewPerformed'], False)
        self.assertNotIn('independentReviewStatus', result)
        self.assertNotIn('perceptualListeningClaimed', result)
        self.assertEqual(result['releaseReviewPolicy'], approval['releaseReviewPolicy'])
        self.assertEqual(result['authorizationSha256'], 'c' * 64)

    def test_invalid_policy_provenance_is_rejected(self):
        invalid = (
            ('mode', 'independent'), ('independentReviewPerformed', True),
            ('producerVisualInspectionRequired', False),
            ('authorizationSha256', 'e' * 64), ('runPolicyPath', ''),
            ('runPolicySha256', 'short'),
        )
        for key, value in invalid:
            with self.subTest(key=key):
                approval = self.approval()
                approval['releaseReviewPolicy'][key] = value
                with self.assertRaises(AssertionError):
                    P.attempt_authorization(approval, 'c' * 64)

    def test_fast_provenance_rejects_conflicting_independent_pass_or_owner_modes(self):
        for extra in ({'independentReviewStatus': 'PASS'},
                      {'independentReviewPerformed': True},
                      {'qualityExceptionUsed': True},
                      {'ownerApproval': '/offline/owner.json'},
                      {'immediateRequest': '/offline/timing.json'}):
            with self.subTest(extra=extra), self.assertRaises(AssertionError):
                P.attempt_authorization(self.approval(**extra), 'c' * 64)

    def test_owner_timing_objective_provenance_cannot_claim_independent_pass(self):
        approval = self.approval(
            instruction='owner_timing_post', originalInstruction='post now',
            immediateRequest='/offline/request.json', immediateRequestSha256='e' * 64,
            qualityExceptionUsed=False)
        result = P.attempt_authorization(approval, 'c' * 64)
        self.assertEqual(result['mode'], 'explicit_owner_timing_producer_objective')
        self.assertIs(result['independentReviewPerformed'], False)
        self.assertNotIn('independentReviewStatus', result)
        for extra in ({'independentReviewStatus': 'PASS'},
                      {'independentReviewPerformed': True},
                      {'ownerApproval': '/offline/owner.json'}):
            with self.subTest(extra=extra), self.assertRaises(AssertionError):
                P.attempt_authorization(dict(approval, **extra), 'c' * 64)

    def test_objective_timing_requires_explicit_false_quality_exception_and_run_policy_seal(self):
        valid = self.approval(
            instruction='owner_timing_post', originalInstruction='post now',
            immediateRequest='/offline/request.json', immediateRequestSha256='e' * 64,
            qualityExceptionUsed=False)
        for value in (None, True, 0, 'false'):
            with self.subTest(qualityExceptionUsed=value), self.assertRaises(AssertionError):
                P.attempt_authorization(dict(valid, qualityExceptionUsed=value), 'c' * 64)
        missing = copy.deepcopy(valid)
        missing.pop('qualityExceptionUsed')
        with self.assertRaises(AssertionError):
            P.attempt_authorization(missing, 'c' * 64)
        for key, value in (('runPolicyPath', ''), ('runPolicyPath', None),
                           ('runPolicySha256', 'short'), ('runPolicySha256', None)):
            with self.subTest(key=key, value=value):
                approval = copy.deepcopy(valid)
                approval['releaseReviewPolicy'][key] = value
                with self.assertRaises(AssertionError):
                    P.attempt_authorization(approval, 'c' * 64)


if __name__ == '__main__':
    unittest.main()
