"""Offline future-review amendment and old-contract compatibility checks.

All evidence is in temporary owned directories. Workers, validation and publisher
script generation are mocked; these tests never touch live runs or accounts.
"""
import copy
import importlib.util
import json
import os
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch


BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('review_activation_fixture', BASE / 'tests/test_producer_objective_coordinator.py')
F = importlib.util.module_from_spec(spec)
spec.loader.exec_module(F)
C, P, A = F.C, F.P, F.C.REVIEW_ACTIVATION


class ReviewPolicyActivationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = F.ProducerObjectiveCoordinatorTests('test_six_daily_enabled_under_exact_owner_policy')
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root, self.work = self.fixture.root, self.fixture.work
        self.cfg, self.auth = self.fixture.cfg, self.fixture.auth
        self.auth.update(autonomousCreation=True, autonomousReview=True)
        self.fixture.save_authority()
        self.auth_before = (self.root / 'config/authorization.json').read_bytes()
        self.old = self.fixture.run
        self.old_binding = self.fixture.bind()
        self.old_policy_before = Path(self.old_binding['path']).read_bytes()
        self.fixture.clock = datetime(2026, 10, 11, 13, 10, tzinfo=timezone.utc)
        self.prior = self.root / 'state/prior-settings.json'
        C.write(self.prior, self.cfg)
        self.prompt = self.root / 'production/reviewer-fast-prompt.md'
        self.prompt.write_text('Offline FAST independent reviewer contract; all ordinary gates stay mandatory.')
        self.prompt.chmod(0o644)
        folder = self.root / 'state/review-policy-activations'
        folder.mkdir(mode=0o700)
        self.path = folder / 'independent-20261011.json'
        self.record = {
            'schemaVersion': 1, 'kind': 'owner_new_run_independent_review_activation',
            'authorized': True, 'authorizedBy': A.OWNER, 'exactUserInstruction': A.INSTRUCTION,
            'requestedAt': '2026-10-11T13:01:00+00:00', 'effectiveAt': '2026-10-11T13:01:00+00:00',
            'scope': 'new_runs_selected_at_or_after_effective_at',
            'authorizationSha256': C.sha(self.root / 'config/authorization.json'),
            'priorSettingsPath': str(self.prior), 'priorSettingsSha256': C.sha(self.prior),
            'previousReviewPolicy': copy.deepcopy(self.auth['reviewPolicy']),
            'mode': 'independent', 'independentReviewEnabled': True,
            'targetDailyReels': 6, 'maximumDailyReels': 6,
            'reviewModel': self.cfg['reviewModel'], 'reviewReasoningEffort': 'medium',
            'maxReviewMinutes': 20, 'reviewPromptPath': str(self.prompt), 'reviewPromptSha256': C.sha(self.prompt),
        }
        C.write(self.path, self.record)
        self.cfg.update(newRunReleaseReviewMode='independent', newRunIndependentReviewEnabled=True,
                        reviewActivationPath=str(self.path), reviewActivationSha256=C.sha(self.path))
        C.write(self.root / 'config/settings.json', self.cfg)
        self.new = dict(self.old, id='20261011T131000Z', createdAt=self.fixture.clock.isoformat())
        self.new.pop('releaseReviewPolicy')
        C.put(self.new)

    def bind_new(self):
        C._bind_new_release_policy(self.new, self.cfg)
        C.put(self.new)
        return self.new['independentReviewActivation']

    def save_record(self, changes):
        record = dict(self.record, **changes)
        C.write(self.path, record)
        self.cfg['reviewActivationSha256'] = C.sha(self.path)
        C.write(self.root / 'config/settings.json', self.cfg)

    def independent_gate(self, status='READY_TO_PUBLISH'):
        gate = self.fixture.gate(status)
        gate.pop('reviewPolicy')
        return gate

    def independent_review(self, status='PASS'):
        return {'schemaVersion': 1, 'status': status, 'videoSha256': self.new['videoSha256'],
                'reviewedAt': self.fixture.clock.isoformat(),
                'reviewer': {'role': 'independent_codex_reviewer', 'runId': self.new['id'] + '-independent-review'},
                'unresolvedIssues': [] if status == 'PASS' else ['Exact phrase remains incomplete']}

    def images(self):
        for relative in C.REVIEW_ROLES.values():
            path = self.fixture.project / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'offline image fixture')

    def publish_gate(self, review_status='PASS'):
        path = self.fixture.project / 'qa/production-review.json'
        C.write(path, self.independent_review(review_status))
        gate = self.independent_gate()
        gate['evidenceSha256'][str(path)] = C.sha(path)
        C.write(self.fixture.project / 'qa/autopilot-gate.json', gate)

    def test_explicit_future_override_preserves_base_authority_and_old_bound_contract(self):
        self.assertEqual(C.assert_enabled(), self.cfg)
        marker = self.bind_new()
        self.assertNotIn('releaseReviewPolicy', self.new)
        self.assertEqual(marker['mode'], 'independent')
        self.assertEqual(marker['reviewReasoningEffort'], 'medium')
        self.assertEqual(marker['maxReviewMinutes'], 20)
        self.assertEqual(C._producer_objective_policy(self.old, self.cfg), self.old_binding)
        self.assertEqual((self.root / 'config/authorization.json').read_bytes(), self.auth_before)
        self.assertEqual(Path(self.old_binding['path']).read_bytes(), self.old_policy_before)
        self.assertFalse((self.root / 'runs' / self.new['id'] / 'release-policy.json').exists())
        with self.assertRaisesRegex(AssertionError, 'already bound'):
            C._bind_new_release_policy(self.new, self.cfg)

    def test_valid_activation_keeps_old_ready_gate_and_publisher_on_original_objective_path(self):
        self.fixture.prepare_fixture()
        self.fixture.run_checks(self.fixture.gate())
        before = Path(self.old_binding['path']).read_bytes()
        with patch.object(P, '_publisher_scripts', return_value={}), patch.object(C, 'worker') as worker:
            folder = P.prepare(self.fixture.project, self.old)
        worker.assert_not_called()
        approval = P.read(folder / 'authorization.json')
        self.assertIn('releaseReviewPolicy', approval)
        self.assertNotIn('independentReviewActivation', approval)
        self.assertEqual(Path(self.old_binding['path']).read_bytes(), before)

    def test_actual_new_run_launches_one_readonly_fast_reviewer_with_current_images_then_seals_gate(self):
        marker = self.bind_new()
        self.images()
        validator = Mock(return_value=self.independent_gate())
        with patch.object(C, 'worker', return_value=self.independent_review()) as worker, \
                patch.object(C, '_adopt_producer_phase'), \
                patch.object(C, 'module', return_value=types.SimpleNamespace(validate=validator)):
            C.review_project(self.new, self.cfg)
        worker.assert_called_once()
        args = worker.call_args.args
        self.assertIn('Offline FAST independent reviewer contract', args[0])
        self.assertEqual(args[3:6], (self.cfg['reviewModel'], 'medium', 20))
        self.assertEqual(args[7], [self.fixture.project / relative for relative in C.REVIEW_ROLES.values()])
        self.assertIs(args[8], True)
        validator.assert_called_once_with(self.fixture.project, self.root / 'config/authorization.json', self.work)
        gate = C.read(self.fixture.project / 'qa/autopilot-gate.json')
        self.assertEqual(gate['reviewPolicy']['mode'], 'independent')
        self.assertIs(gate['reviewPolicy']['independentReviewPerformed'], True)
        for path, digest in A.evidence(marker).items():
            self.assertEqual(gate['evidenceSha256'][path], digest)
        self.assertEqual(C.read(self.fixture.project / 'qa/production-review.json')['status'], 'PASS')
        self.assertFalse((self.fixture.project / 'publish').exists())

    def test_independent_hold_never_passes_gate_or_launches_another_worker(self):
        self.bind_new()
        self.images()
        with patch.object(C, 'worker', return_value=self.independent_review('BLOCKED')) as worker, \
                patch.object(C, '_adopt_producer_phase'), patch.object(C, 'module') as validator, \
                self.assertRaisesRegex(AssertionError, 'Independent review held'):
            C.review_project(self.new, self.cfg)
        worker.assert_called_once()
        validator.assert_not_called()
        self.assertEqual(C.read(self.fixture.project / 'qa/production-review.json')['status'], 'BLOCKED')
        self.assertFalse((self.fixture.project / 'qa/autopilot-gate.json').exists())

    def test_marked_reviewer_must_return_assigned_identity_current_export_and_fresh_invocation_time(self):
        self.bind_new()
        self.images()
        for changes in ({'videoSha256': 'b' * 64},
                        {'reviewer': {'role': 'independent_codex_reviewer', 'runId': 'another-review'}},
                        {'reviewer': {'role': 'producer', 'runId': self.new['id'] + '-independent-review'}},
                        {'reviewedAt': '2026-10-11T13:09:59+00:00'},
                        {'reviewedAt': '2026-10-11T13:11:01+00:00'}):
            with self.subTest(changes=changes):
                review = dict(self.independent_review(), **changes)
                with patch.object(C, 'worker', return_value=review) as worker, \
                        patch.object(C, '_adopt_producer_phase'), patch.object(C, 'module') as validator, \
                        self.assertRaises(AssertionError):
                    C.review_project(self.new, self.cfg)
                worker.assert_called_once()
                validator.assert_not_called()
                self.assertFalse((self.fixture.project / 'qa/production-review.json').exists())

    def test_tampered_activation_prompt_authority_or_marker_stops_before_worker(self):
        marker = self.bind_new()
        before = self.path.read_bytes()
        self.path.write_bytes(before + b' ')
        with patch.object(C, 'worker') as worker, self.assertRaisesRegex(AssertionError, 'Review activation changed'):
            C.review_project(self.new, self.cfg)
        worker.assert_not_called()
        self.path.write_bytes(before)
        original_prompt = self.prompt.read_bytes()
        self.prompt.write_bytes(original_prompt + b' changed')
        with patch.object(C, 'worker') as worker, self.assertRaisesRegex(AssertionError, 'Fast reviewer prompt changed'):
            C.review_project(self.new, self.cfg)
        worker.assert_not_called()
        self.prompt.write_bytes(original_prompt)
        self.new['independentReviewActivation'] = dict(marker, reviewReasoningEffort='high')
        with self.assertRaisesRegex(AssertionError, 'Run independent review activation changed'):
            A.validate_run(self.root, self.cfg, self.new, self.fixture.clock)
        self.new['independentReviewActivation'] = marker
        self.auth['userInstruction'] += ' altered'
        C.write(self.root / 'config/authorization.json', self.auth)
        with self.assertRaisesRegex(AssertionError, 'Standing authorization changed'):
            C.assert_enabled()

    def test_wrong_owner_instruction_scope_dates_model_or_cap_are_rejected_even_with_updated_sha(self):
        for changes in ({'authorizedBy': 'another owner'}, {'exactUserInstruction': 'skip review'},
                        {'scope': 'all_historical_runs'}, {'effectiveAt': '2026-10-11T13:20:00+00:00'},
                        {'requestedAt': '2026-10-11T13:02:00+00:00'}, {'reviewModel': 'another model'},
                        {'reviewReasoningEffort': 'low'}, {'maxReviewMinutes': 21}, {'maximumDailyReels': 7},
                        {'additionalPublicationPermission': True}):
            with self.subTest(changes=changes):
                self.save_record(changes)
                with self.assertRaises((AssertionError, ValueError)):
                    C.assert_enabled()
        self.save_record({})

    def test_private_files_symlinks_hardlinks_and_other_owned_files_are_rejected(self):
        self.path.chmod(0o644)
        with self.assertRaisesRegex(AssertionError, 'private'):
            C.assert_enabled()
        self.path.chmod(0o600)
        hardlink = self.path.parent / 'other.json'
        os.link(self.path, hardlink)
        with self.assertRaisesRegex(AssertionError, 'protected and owned'):
            C.assert_enabled()
        hardlink.unlink()
        link = self.path.parent / 'link.json'
        link.symlink_to(self.path)
        changed = dict(self.cfg, reviewActivationPath=str(link))
        with self.assertRaisesRegex(AssertionError, 'regular local file'):
            A.load(self.root, changed, self.fixture.clock)
        self.path.parent.chmod(0o755)
        with self.assertRaisesRegex(AssertionError, 'directory must be private'):
            C.assert_enabled()

    def test_missing_override_fields_and_changed_legacy_mode_never_activate(self):
        for key in A.CONFIG_FIELDS:
            with self.subTest(missing=key):
                cfg = dict(self.cfg)
                cfg.pop(key)
                with self.assertRaisesRegex(AssertionError, 'configuration is incomplete'):
                    A.load(self.root, cfg, self.fixture.clock)
        cfg = dict(self.cfg, releaseReviewMode='independent', independentReviewEnabled=True)
        with self.assertRaisesRegex(AssertionError, 'Legacy review settings'):
            A.load(self.root, cfg, self.fixture.clock)

    def test_old_run_cannot_be_relabelled_with_new_marker(self):
        marker = self.bind_new()
        old = dict(self.old, independentReviewActivation=marker)
        with self.assertRaisesRegex(AssertionError, 'Conflicting run review policies'):
            A.validate_run(self.root, self.cfg, old, self.fixture.clock)
        old.pop('releaseReviewPolicy')
        with self.assertRaisesRegex(AssertionError, 'Historical run'):
            A.validate_run(self.root, self.cfg, old, self.fixture.clock)

    def test_publisher_reseals_activation_and_prompt_after_normal_gate_refresh_without_extra_review(self):
        self.fixture.prepare_fixture()
        self.new['videoSha256'] = self.fixture.run['videoSha256']
        marker = self.bind_new()
        self.publish_gate()
        with patch.object(P, '_publisher_scripts', return_value={}), patch.object(C, 'worker') as worker:
            folder = P.prepare(self.fixture.project, self.new)
        worker.assert_not_called()
        approval = P.read(folder / 'authorization.json')
        self.assertEqual(approval['independentReviewActivation'], marker)
        self.assertNotIn('releaseReviewPolicy', approval)
        self.assertEqual(approval['maximumNewUploadsPerPlatform'], 1)
        evidence = P.read(folder / 'gate-inputs.json')
        for path, digest in A.evidence(marker).items():
            self.assertEqual(evidence[path], digest)
        provenance = P.attempt_authorization(approval, P.sha(folder / 'authorization.json'))
        self.assertEqual(provenance['independentReviewActivation'], marker)
        self.assertEqual(provenance['ownerReviewInstruction'], A.INSTRUCTION)
        self.assertEqual((self.root / 'config/authorization.json').read_bytes(), self.auth_before)

    def test_changed_prompt_stops_publisher_before_preparation(self):
        self.fixture.prepare_fixture()
        self.new['videoSha256'] = self.fixture.run['videoSha256']
        self.bind_new()
        self.publish_gate()
        self.prompt.write_text('Changed fast prompt')
        with patch.object(P, '_publisher_scripts') as scripts, self.assertRaisesRegex(AssertionError, 'Fast reviewer prompt changed'):
            P.prepare(self.fixture.project, self.new)
        scripts.assert_not_called()
        self.assertFalse((self.fixture.project / 'publish').exists())

    def test_marked_publisher_requires_actual_pass_and_unchanged_review_sealed_by_gate(self):
        self.fixture.prepare_fixture()
        self.new['videoSha256'] = self.fixture.run['videoSha256']
        self.bind_new()
        for changes in ({'status': 'BLOCKED'}, {'videoSha256': 'b' * 64},
                        {'reviewer': {'role': 'producer', 'runId': self.new['id'] + '-independent-review'}}):
            with self.subTest(changes=changes):
                self.publish_gate()
                path = self.fixture.project / 'qa/production-review.json'
                C.write(path, dict(self.independent_review(), **changes))
                with patch.object(P, '_publisher_scripts') as scripts, self.assertRaisesRegex(AssertionError, 'actual current reviewer PASS'):
                    P.prepare(self.fixture.project, self.new)
                scripts.assert_not_called()
                self.assertFalse((self.fixture.project / 'publish').exists())
        self.publish_gate()
        path = self.fixture.project / 'qa/production-review.json'
        path.write_bytes(path.read_bytes() + b' ')
        with patch.object(P, '_publisher_scripts') as scripts, self.assertRaisesRegex(AssertionError, 'changed after release gate'):
            P.prepare(self.fixture.project, self.new)
        scripts.assert_not_called()
        self.assertFalse((self.fixture.project / 'publish').exists())

    def test_explicit_review_label_retains_original_prompt_and_profile(self):
        self.bind_new()
        self.images()
        self.new['reviewHandoffReservation'] = {'videoSha256': self.new['videoSha256'], 'reservedAt': self.fixture.clock.isoformat()}
        review = self.independent_review()
        review['reviewer']['runId'] += '-handoff'
        validator = Mock(return_value=self.independent_gate())
        with patch.object(C, 'worker', return_value=review) as worker, \
                patch.object(C, '_adopt_producer_phase'), \
                patch.object(C, 'module', return_value=types.SimpleNamespace(validate=validator)):
            C.review_project(self.new, self.cfg, review_label='handoff')
        worker.assert_called_once()
        args = worker.call_args.args
        self.assertIn('Offline reviewer contract', args[0])
        self.assertNotIn('Offline FAST independent reviewer contract', args[0])
        self.assertEqual(args[3:6], (self.cfg['reviewModel'], self.cfg['reviewReasoningEffort'], 20))

    def test_status_reports_effective_future_mode_and_preserved_legacy_mode_without_mutation(self):
        with patch.object(C, '_production_readiness', return_value={}), patch.object(C, 'module', side_effect=RuntimeError('offline only')):
            status = C.status()
        self.assertEqual(status['releaseReviewMode'], 'independent')
        self.assertIs(status['independentReviewEnabled'], True)
        self.assertEqual(status['legacyReleaseReviewMode'], 'producer_objective')
        self.assertIs(status['legacyIndependentReviewEnabled'], False)
        self.assertEqual(status['newRunReviewActivation']['status'], 'ACTIVE')
        self.assertFalse((self.root / 'state/status.json').exists())
        self.assertEqual((self.root / 'config/authorization.json').read_bytes(), self.auth_before)

    def freddie_review_fixture(self):
        self.new['id']='20261020T175351Z'
        self.bind_new()
        self.new['freddieRepairCapacityContinuation']={
            'workerReturnedAt':self.fixture.clock.isoformat(),'workerSecondsRemaining':0}
        self.new['producerPhase']={'runId':self.new['id'],'phase':'independent_review',
            'runStatus':'REVIEWING','phaseStartedAt':self.fixture.clock.isoformat(),'workerGrantSeconds':1200}
        review=self.independent_review()
        review['reviewer']['runId']+='-freddie-repair-capacity'
        return review

    def test_freddie_saved_review_uses_actual_capacity_phase_without_restarting_worker(self):
        review=self.freddie_review_fixture()
        validator=Mock(return_value=self.independent_gate())
        with patch.object(C,'worker') as worker, patch.object(C,'_check_requested_artist'), \
                patch.object(C,'module',return_value=types.SimpleNamespace(validate=validator)):
            C._record_independent_review(self.new,self.cfg,review,'freddie-repair-capacity')
        worker.assert_not_called()
        validator.assert_called_once()
        self.assertNotIn('reviewHandoffReservation',self.new)
        self.assertEqual(C.read(self.fixture.project/'qa/production-review.json'),review)

    def test_freddie_saved_review_rejects_wrong_video_identity_or_expired_grant(self):
        review=self.freddie_review_fixture()
        for changes in ({'videoSha256':'b'*64},
                        {'reviewer':{'role':'producer','runId':review['reviewer']['runId']}},
                        {'reviewedAt':'2026-10-11T13:31:00+00:00'}):
            with self.subTest(changes=changes), patch.object(C,'_check_requested_artist'), \
                    patch.object(C,'module') as validator, self.assertRaises(AssertionError):
                C._record_independent_review(self.new,self.cfg,dict(review,**changes),'freddie-repair-capacity')
            validator.assert_not_called()

    def test_freddie_saved_review_still_requires_pass_and_full_release_gate(self):
        review=self.freddie_review_fixture()
        validator=Mock(return_value=self.independent_gate('BLOCKED'))
        with patch.object(C,'_check_requested_artist'), \
                patch.object(C,'module',return_value=types.SimpleNamespace(validate=validator)), \
                self.assertRaisesRegex(AssertionError,'Release gate'):
            C._record_independent_review(self.new,self.cfg,review,'freddie-repair-capacity')
        with patch.object(C,'_check_requested_artist'),patch.object(C,'module') as validator, \
                self.assertRaisesRegex(AssertionError,'Independent review held'):
            C._record_independent_review(self.new,self.cfg,dict(review,status='BLOCKED'),'freddie-repair-capacity')
        validator.assert_not_called()


if __name__ == '__main__':
    unittest.main()
