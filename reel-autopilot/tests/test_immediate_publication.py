"""Offline tests for an exact reviewed reel's explicit publish-now timing request.

Real temporary artifacts and reservations exercise coordinator protection; the
validator and publisher are isolated, so these tests cannot contact an account.
"""
import importlib.util
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('immediate_preupload_fixture', BASE / 'tests/test_preupload_recovery.py')
F = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = F
spec.loader.exec_module(F)
C, P = F.C, F.P


class ImmediatePublicationTests(unittest.TestCase):
    module = F.PreuploadRecoveryTests.module
    saved = F.PreuploadRecoveryTests.saved
    recover = F.PreuploadRecoveryTests.recover

    def setUp(self):
        F.PreuploadRecoveryTests.setUp(self)
        self.recover()
        self.validator.reset_mock()
        self.clock = datetime(2026, 10, 4, 8, 50, tzinfo=timezone.utc)
        C.write(self.project / 'output/post-draft.json', {'title': 'Offline exact approved title'})
        self.request_path = self.root / 'state/immediate-publication-requests' / (self.run_id + '.json')
        self.request = {
            'schemaVersion': 1, 'authorized': True, 'publishNow': True,
            'runId': self.run_id, 'projectPath': str(self.project),
            'userInstruction': 'post now', 'requestedAt': self.clock.isoformat(),
            'expiresAt': (self.clock + timedelta(hours=1)).isoformat(),
            'authorizationSha256': C.sha(self.root / 'config/authorization.json'),
            'videoSha256': C.sha(self.video), 'coverSha256': C.sha(self.cover),
            'deliverySha256': C.sha(self.project / 'delivery.json'),
            'postDraftSha256': C.sha(self.project / 'output/post-draft.json'),
            'independentReviewSha256': C.sha(self.project / 'qa/production-review.json'),
        }
        self.write_request()
        self.receipt = {'status': 'PUBLISHED_VERIFIED', 'runId': self.run_id,
                        'sha256': C.sha(self.video), 'facebook': 'https://example.test/fb',
                        'youtube': 'https://example.test/yt'}
        self.publish_project.side_effect = None
        self.publish_project.return_value = self.receipt
        self.notices.reset_mock()

    def write_request(self, **changes):
        C.write(self.request_path, dict(self.request, **changes))
        self.request_path.chmod(0o600)

    def test_runtime_failure_preserves_ready_run_and_prior_ledger(self):
        run_path = self.root / 'runs' / self.run_id / 'run.json'
        before_run = run_path.read_bytes()
        before_ledger = C.publications()
        self.runtime.side_effect = RuntimeError('Offline runtime import unavailable')
        result = self.post()
        self.assertEqual(result['status'], 'PUBLISHER_RUNTIME_HELD')
        self.assertEqual(run_path.read_bytes(), before_run)
        self.assertEqual(C.publications(), before_ledger)
        self.assert_unpublished()
        self.runtime.assert_called_once_with(self.project)

    def post(self):
        return C.publish_now(self.run_id, str(self.request_path))

    def assert_unpublished(self):
        self.assertEqual(self.saved()['status'], 'READY')
        self.assertNotIn('publishStartedAt', self.saved())
        self.publish_project.assert_not_called()
        self.action.assert_not_called()
        self.subprocess.assert_not_called()

    def test_exact_timing_request_is_durable_before_canonical_api(self):
        expected_request_hash = C.sha(self.request_path)
        old_abort = C.publications()[0]['preuploadRecovery']

        def publish(project, run):
            self.assertEqual(project, self.project)
            saved = self.saved()
            self.assertEqual(saved['status'], 'PUBLISHING')
            self.assertEqual(saved['slot'], 'user-immediate:' + self.run_id)
            self.assertEqual(saved['immediatePublicationRequest']['sha256'], expected_request_hash)
            self.assertEqual(saved['immediatePublicationRequest']['currentGate']['status'], 'READY_TO_PUBLISH')
            ledger = C.publications()
            self.assertEqual(len(ledger), 1)
            self.assertEqual(ledger[0]['status'], 'PUBLISHING')
            self.assertEqual(ledger[0]['at'], saved['publishStartedAt'])
            self.assertEqual(ledger[0]['slot'], saved['slot'])
            self.assertEqual(ledger[0]['preuploadRecovery'], old_abort)
            return self.receipt

        self.publish_project.side_effect = publish
        result = self.post()
        self.assertEqual(result['status'], 'PUBLISHED_VERIFIED')
        self.assertEqual(self.saved()['receipt'], self.receipt)
        self.assertEqual(C.publications()[0]['status'], 'PUBLISHED_VERIFIED')
        self.assertEqual(self.saved()['preuploadRecoveryHistory'][0]['status'], 'PREUPLOAD_ABORTED_VERIFIED')
        self.validator.assert_called_once_with(self.project, self.root / 'config/authorization.json', self.work)
        self.publish_project.assert_called_once()
        self.subprocess.assert_not_called()

    def test_repeated_post_never_reuploads(self):
        self.assertEqual(self.post()['status'], 'PUBLISHED_VERIFIED')
        self.assertEqual(self.post()['status'], 'NOTHING_READY')
        self.publish_project.assert_called_once()
        self.assertEqual(len(C.publications()), 1)

    def test_failed_canonical_preflight_stays_held_and_does_not_retry(self):
        self.publish_project.side_effect = RuntimeError('Offline failed preflight')
        self.assertEqual(self.post()['status'], 'PUBLICATION_HELD')
        self.assertEqual(self.post()['status'], 'NOTHING_READY')
        self.publish_project.assert_called_once()
        self.assertIn('Offline failed preflight', self.saved()['failure'])
        self.assertEqual(C.publications()[0]['status'], 'PUBLICATION_HELD')

    def test_invalid_request_identity_and_authorization_rejected(self):
        for changes in ({'schemaVersion': 2}, {'schemaVersion': True}, {'authorized': False}, {'publishNow': False},
                        {'runId': '20261004T080000Z'}, {'projectPath': str(self.work)},
                        {'userInstruction': 'post later'}, {'authorizationSha256': '0' * 64}):
            with self.subTest(changes=changes):
                self.write_request(**changes)
                with self.assertRaises(AssertionError):
                    self.post()
                self.assert_unpublished()
        self.write_request()

    def test_expired_future_naive_and_unbounded_requests_rejected(self):
        for changes in (
                {'requestedAt': (self.clock - timedelta(hours=1)).isoformat(), 'expiresAt': self.clock.isoformat()},
                {'requestedAt': (self.clock + timedelta(minutes=2)).isoformat()},
                {'requestedAt': self.clock.replace(tzinfo=None).isoformat()},
                {'expiresAt': self.clock.replace(tzinfo=None).isoformat()},
                {'expiresAt': (self.clock + timedelta(hours=3)).isoformat()},
                {'expiresAt': self.clock.isoformat()}):
            with self.subTest(changes=changes):
                self.write_request(**changes)
                with self.assertRaises(AssertionError):
                    self.post()
                self.assert_unpublished()
        self.write_request()

    def test_wrong_request_path_symlink_unsafe_mode_and_oversize_rejected(self):
        alias = self.request_path.parent / 'alias.json'
        alias.symlink_to(self.request_path)
        with self.assertRaises(AssertionError):
            C.publish_now(self.run_id, str(alias))
        self.assert_unpublished()
        self.request_path.chmod(0o666)
        with self.assertRaisesRegex(AssertionError, 'not writable by others'):
            self.post()
        self.assert_unpublished()
        self.write_request()
        self.request_path.write_bytes(b' ' * 32769)
        with self.assertRaisesRegex(AssertionError, 'size bound'):
            self.post()
        self.assert_unpublished()
        self.write_request()
        original = self.request_path.read_bytes()
        self.request_path.unlink()
        target = self.work / 'symlink-request.json'
        target.write_bytes(original)
        target.chmod(0o600)
        self.request_path.symlink_to(target)
        with self.assertRaises(AssertionError):
            self.post()
        self.assert_unpublished()

    def test_changed_exact_artifacts_rejected(self):
        for artifact in (self.video, self.cover, self.project / 'delivery.json',
                         self.project / 'output/post-draft.json', self.project / 'qa/production-review.json'):
            with self.subTest(artifact=artifact.name):
                original = artifact.read_bytes()
                artifact.write_bytes(original + b' ')
                with self.assertRaisesRegex(AssertionError, 'differs|artifacts changed'):
                    self.post()
                self.assert_unpublished()
                artifact.write_bytes(original)

    def test_blocked_independent_review_is_not_waived_by_timing_request(self):
        C.write(self.project / 'qa/production-review.json', {'status': 'BLOCKED', 'unresolvedIssues': ['Repair needed']})
        self.write_request(independentReviewSha256=C.sha(self.project / 'qa/production-review.json'))
        self.validator.return_value = {'status': 'BLOCKED', 'blockedReasons': ['INDEPENDENT_REVIEW']}
        with self.assertRaisesRegex(AssertionError, 'Immediate release gate'):
            self.post()
        self.assert_unpublished()
        self.assertEqual(C.read(self.project / 'qa/production-review.json')['status'], 'BLOCKED')

    def test_active_and_owner_exception_runs_rejected(self):
        ready = self.saved()
        for changes in ({'producerPhaseActive': True}, {'ownerPublication': {'status': 'existing'}},
                        {'publishStartedAt': self.clock.isoformat()}, {'receipt': {'status': 'existing'}}):
            with self.subTest(changes=changes):
                C.write(self.root / 'runs' / self.run_id / 'run.json', dict(ready, **changes))
                with self.assertRaises(AssertionError):
                    self.post()
                self.publish_project.assert_not_called()
                C.write(self.root / 'runs' / self.run_id / 'run.json', ready)

    def test_existing_upload_attempt_receipt_and_final_receipt_rejected(self):
        for name in ('facebook-upload-attempt.json', 'youtube-upload-receipt.json', 'final-receipt.json'):
            with self.subTest(name=name):
                artifact = self.project / 'publish' / name
                artifact.write_text('{}')
                with self.assertRaisesRegex(AssertionError, 'Existing upload evidence'):
                    self.post()
                self.assert_unpublished()
                artifact.unlink()

    def test_publish_directory_symlink_rejected(self):
        (self.project / 'publish').rmdir()
        external = self.work / 'external-publication'
        external.mkdir()
        (self.project / 'publish').symlink_to(external, target_is_directory=True)
        with self.assertRaisesRegex(AssertionError, 'publication directory|publish|symlink'):
            self.post()
        self.assert_unpublished()
        self.assertEqual(list(external.iterdir()), [])

    def test_ambiguous_or_completed_same_run_ledger_never_overwritten(self):
        original = C.publications()
        for status in ('PUBLISHING', 'PUBLICATION_HELD', 'PUBLISHED_VERIFIED'):
            with self.subTest(status=status):
                record = dict(original[0], status=status)
                record.pop('preuploadRecovery', None)
                C.write(self.root / 'state/publications.json', [record])
                with self.assertRaisesRegex(AssertionError, 'ledger|reservation|recovery'):
                    self.post()
                self.assert_unpublished()
                self.assertEqual(C.publications()[0], record)
                C.write(self.root / 'state/publications.json', original)

    def test_daily_limit_gap_and_cooldown_keep_reel_ready(self):
        original = C.publications()
        today = [dict(original[0], id='other-' + str(i), at=self.clock.isoformat(),
                      status='PUBLISHED_VERIFIED', projectPath=str(self.work / ('other-project-' + str(i)))) for i in range(8)]
        C.write(self.root / 'state/publications.json', today)
        self.assertEqual(self.post()['status'], 'DAILY_LIMIT')
        self.assert_unpublished()
        C.write(self.root / 'state/publications.json', [dict(original[0], id='recent-other',
                    at=(self.clock - timedelta(minutes=30)).isoformat(), status='PUBLISHED_VERIFIED', projectPath=str(self.work / 'other-project'))])
        result = self.post()
        self.assertEqual(result['status'], 'WAITING_FOR_GAP')
        self.assertEqual(result['nextEligibleAt'], (self.clock + timedelta(minutes=75)).isoformat())
        self.assert_unpublished()
        C.write(self.root / 'state/publications.json', original)
        C.write(self.root / 'state/platform-hold.json', {'until': (self.clock + timedelta(hours=1)).isoformat()})
        self.assertEqual(self.post()['status'], 'PLATFORM_COOLDOWN')
        self.assert_unpublished()

    def recent_publication(self):
        """Keep the audited empty-abort reservation and add a different reel."""
        original = C.publications()
        recent = dict(original[0], id='recent-other',
                      at=(self.clock - timedelta(minutes=30)).isoformat(),
                      status='PUBLISHED_VERIFIED',
                      projectPath=str(self.work / 'other-project'))
        recent.pop('preuploadRecovery', None)
        C.write(self.root / 'state/publications.json', original + [recent])
        return recent

    def test_missing_or_false_one_run_gap_override_keeps_ordinary_gap(self):
        self.recent_publication()
        for changes in ({}, {'overrideMinimumGapForThisRun': False}):
            with self.subTest(changes=changes):
                self.write_request(**changes)
                result = self.post()
                self.assertEqual(result['status'], 'WAITING_FOR_GAP')
                self.assertEqual(result['nextEligibleAt'],
                                 (self.clock + timedelta(minutes=75)).isoformat())
                self.assert_unpublished()

    def test_true_one_run_gap_override_uses_same_canonical_publisher_once(self):
        recent = self.recent_publication()
        self.write_request(overrideMinimumGapForThisRun=True)
        request_hash = C.sha(self.request_path)

        def publish(project, run):
            self.assertEqual(project, self.project)
            saved = self.saved()
            self.assertEqual(saved['status'], 'PUBLISHING')
            self.assertEqual(saved['slot'], 'user-immediate:' + self.run_id)
            self.assertIs(saved['immediatePublicationRequest']['overrideMinimumGapForThisRun'], True)
            self.assertEqual(saved['immediatePublicationRequest']['sha256'], request_hash)
            self.assertEqual(saved['immediatePublicationRequest']['currentGate']['status'],
                             'READY_TO_PUBLISH')
            self.assertEqual(saved['immediateSpacingOverride'], {
                'userInstruction': 'post now', 'requestSha256': request_hash,
                'minimumGapMinutes': 105,
                'previousPublicationAt': recent['at'],
                'approvedAt': self.clock.isoformat(), 'elapsedMinutes': 30.0})
            self.assertEqual([entry for entry in C.publications()
                              if entry['id'] == recent['id']], [recent])
            return self.receipt

        self.publish_project.side_effect = publish
        self.assertEqual(self.post()['status'], 'PUBLISHED_VERIFIED')
        self.assertEqual(self.post()['status'], 'NOTHING_READY')
        self.publish_project.assert_called_once()
        self.validator.assert_called_once_with(self.project, self.root / 'config/authorization.json', self.work)
        self.action.assert_not_called()
        self.subprocess.assert_not_called()
        self.assertEqual(self.cfg['minimumGapMinutes'], 105)
        self.assertEqual(C.read(self.root / 'config/settings.json')['minimumGapMinutes'], 105)
        self.assertEqual(len(C.publications()), 2)

    def test_one_run_gap_override_rejects_non_boolean_values(self):
        self.recent_publication()
        for value in (None, 0, 1, 'true', 'false', [], {}):
            with self.subTest(value=value):
                self.write_request(overrideMinimumGapForThisRun=value)
                with self.assertRaisesRegex(AssertionError, 'override|Override|bool'):
                    self.post()
                self.assert_unpublished()

    def test_true_one_run_gap_override_preserves_daily_cap_and_platform_cooldown(self):
        original = C.publications()
        self.write_request(overrideMinimumGapForThisRun=True)
        today = [dict(original[0], id='other-' + str(i), at=self.clock.isoformat(),
                      status='PUBLISHED_VERIFIED',
                      projectPath=str(self.work / ('other-project-' + str(i))))
                 for i in range(8)]
        C.write(self.root / 'state/publications.json', today)
        self.assertEqual(self.post()['status'], 'DAILY_LIMIT')
        self.assert_unpublished()
        C.write(self.root / 'state/publications.json', original)
        self.recent_publication()
        C.write(self.root / 'state/platform-hold.json',
                {'until': (self.clock + timedelta(hours=1)).isoformat()})
        self.assertEqual(self.post()['status'], 'PLATFORM_COOLDOWN')
        self.assert_unpublished()

    def test_one_run_gap_override_does_not_change_normal_timer_spacing(self):
        self.clock = datetime(2026, 10, 4, 11, tzinfo=timezone.utc)
        self.recent_publication()
        self.write_request(overrideMinimumGapForThisRun=True)
        self.assertEqual(C.publish()['status'], 'WAITING_FOR_SLOT')
        self.assert_unpublished()

    def test_verified_recovery_audit_cannot_change_before_release(self):
        original = C.publications()
        audit_path = Path(original[0]['preuploadRecovery']['auditPath'])
        original_bytes = audit_path.read_bytes()
        audit_path.write_bytes(original_bytes + b' ')
        with self.assertRaisesRegex(AssertionError, 'audit changed|ambiguous'):
            self.post()
        self.assert_unpublished()
        self.assertEqual(C.publications(), original)

    def publisher_fixture(self):
        delivery = dict(self.delivery, compositionId='OfflineEddie', durationSeconds=26,
                        title='Offline exact Eddie title')
        C.write(self.project / 'delivery.json', delivery)
        C.write(self.project / 'output/post-draft.json',
                {'title': delivery['title'], 'youtubeTitle': delivery['title'] + ' #Shorts',
                 'youtubeDescription': 'Offline original-source metadata',
                 'facebookDescription': 'Offline original-source metadata'})
        C.write(self.project / 'qa/cover-selection.json', {'sha256': C.sha(self.cover)})
        C.write(self.project / 'research/autopilot-topic.json',
                {'artistTerms': ['Eddie Van Halen'],
                 'duplicateTerms': ['offline thank-you story', 'offline Les Paul tribute']})
        (self.project / 'scripts').mkdir(exist_ok=True)
        self.request.update(deliverySha256=C.sha(self.project / 'delivery.json'),
                            postDraftSha256=C.sha(self.project / 'output/post-draft.json'))
        self.write_request()
        binding = C._immediate_request(str(self.request_path), self.saved())
        return dict(self.saved(), immediatePublicationRequest=binding)

    def test_publisher_seals_exact_timing_request_for_every_api_asset_check(self):
        run = self.publisher_fixture()
        review_before = (self.project / 'qa/production-review.json').read_bytes()
        folder = P.prepare(self.project, run)
        approval = C.read(folder / 'authorization.json')
        self.assertEqual(approval['instruction'], 'owner_timing_post')
        self.assertEqual(approval['originalInstruction'], 'post now')
        self.assertEqual(approval['immediateRequestSha256'], C.sha(self.request_path))
        self.assertEqual(approval['independentReviewStatus'], 'PASS')
        self.assertFalse(approval['qualityExceptionUsed'])
        self.assertEqual(approval['maximumNewUploadsPerPlatform'], 1)
        self.assertFalse(approval['directFallbackAllowed'])
        self.assertEqual(C.read(folder / 'gate-inputs.json')[str(self.request_path)], C.sha(self.request_path))
        self.assertEqual((self.project / 'qa/production-review.json').read_bytes(), review_before)
        generated = (self.project / 'scripts/publish.py').read_text()
        self.assertIn("p.read(p.PUBLISH/'gate-inputs.json').items()", generated)
        self.action.assert_not_called()
        self.subprocess.assert_not_called()

    def test_actual_relative_cover_is_verified_from_coordinator_cwd(self):
        # Pixel inspection is entirely local. This catches a failure after the
        # uploads if the final checker interprets delivery's cover against cwd.
        image = P.Image.new('RGB', (180, 320), color=(50, 70, 90))
        for y in range(320):
            for x in range(180):
                image.putpixel((x, y), (x % 256, y % 256, (x + y) % 256))
        image.save(self.cover)
        for platform in ('facebook', 'youtube'):
            (self.project / ('output/remote-' + platform + '.jpg')).write_bytes(self.cover.read_bytes())
        C.write(self.project / 'publish/remote-cover-check.json',
                {platform: {'file': 'output/remote-' + platform + '.jpg'}
                 for platform in ('facebook', 'youtube')})
        old_cwd = Path.cwd()
        try:
            os.chdir(self.root)
            P.check_remote_covers(self.project)
        finally:
            os.chdir(old_cwd)
        result = C.read(self.project / 'publish/remote-cover-check.json')
        self.assertEqual(result['status'], 'VERIFIED_AGAINST_REVIEWED_COVER')
        self.assertTrue(all(row['matched'] for row in result['scores'].values()))
        self.action.assert_not_called()
        self.subprocess.assert_not_called()

    def test_timing_request_changed_after_reservation_stops_preparation_before_api(self):
        run = self.publisher_fixture()
        self.request_path.write_bytes(self.request_path.read_bytes() + b' ')
        with self.assertRaisesRegex(AssertionError, 'timing request changed'):
            P.prepare(self.project, run)
        self.action.assert_not_called()
        self.subprocess.assert_not_called()
        self.assertFalse((self.project / 'publish/authorization.json').exists())

    def test_one_run_gap_override_is_preserved_in_publisher_hash_bound_approval(self):
        self.request['overrideMinimumGapForThisRun'] = True
        run = self.publisher_fixture()
        run['immediateSpacingOverride'] = {
            'userInstruction': 'post now',
            'requestSha256': C.sha(self.request_path), 'minimumGapMinutes': 105,
            'previousPublicationAt': (self.clock - timedelta(minutes=30)).isoformat(),
            'approvedAt': self.clock.isoformat(), 'elapsedMinutes': 30.0}
        self.assertIs(run['immediatePublicationRequest']['overrideMinimumGapForThisRun'], True)
        folder = P.prepare(self.project, run)
        approval = C.read(folder / 'authorization.json')
        self.assertIs(approval['overrideMinimumGapForThisRun'], True)
        self.assertEqual(approval['spacingOverride'], run['immediateSpacingOverride'])
        self.assertEqual(approval['immediateRequestSha256'], C.sha(self.request_path))
        self.assertEqual(C.read(folder / 'gate-inputs.json')[str(self.request_path)],
                         C.sha(self.request_path))
        self.assertEqual(approval['independentReviewStatus'], 'PASS')
        self.assertFalse(approval['qualityExceptionUsed'])
        self.assertFalse(approval['directFallbackAllowed'])
        self.assertEqual(approval['maximumNewUploadsPerPlatform'], 1)
        self.action.assert_not_called()
        self.subprocess.assert_not_called()

    def test_one_run_gap_override_cannot_change_after_reservation(self):
        self.request['overrideMinimumGapForThisRun'] = True
        run = self.publisher_fixture()
        self.write_request(overrideMinimumGapForThisRun=False)
        with self.assertRaisesRegex(AssertionError, 'timing request changed'):
            P.prepare(self.project, run)
        self.action.assert_not_called()
        self.subprocess.assert_not_called()
        self.assertFalse((self.project / 'publish/authorization.json').exists())

    def test_spacing_audit_for_another_request_cannot_authorize_publisher(self):
        self.request['overrideMinimumGapForThisRun'] = True
        run = self.publisher_fixture()
        run['immediateSpacingOverride'] = {'userInstruction': 'post now',
                                          'requestSha256': '0' * 64}
        with self.assertRaisesRegex(AssertionError, 'Unapproved spacing override'):
            P.prepare(self.project, run)
        self.action.assert_not_called()
        self.subprocess.assert_not_called()
        self.assertFalse((self.project / 'publish/authorization.json').exists())

    def test_publisher_rejects_changed_blocked_review_even_with_current_timing_hash(self):
        run = self.publisher_fixture()
        C.write(self.project / 'qa/production-review.json', {'status': 'BLOCKED'})
        self.request['independentReviewSha256'] = C.sha(self.project / 'qa/production-review.json')
        self.write_request()
        run['immediatePublicationRequest']['sha256'] = C.sha(self.request_path)
        with self.assertRaisesRegex(AssertionError, 'never waives independent review'):
            P.prepare(self.project, run)
        self.action.assert_not_called()
        self.subprocess.assert_not_called()
        self.assertFalse((self.project / 'publish/authorization.json').exists())

    def test_busy_lock_and_normal_timer_do_not_release_early(self):
        with C.lock('publisher') as acquired:
            self.assertTrue(acquired)
            self.assertEqual(self.post()['status'], 'ALREADY_RUNNING')
        self.assert_unpublished()
        self.assertEqual(C.publish()['status'], 'WAITING_FOR_SLOT')
        self.assert_unpublished()
        self.clock = datetime(2026, 10, 4, 11, tzinfo=timezone.utc)
        result = C.publish()
        self.assertEqual(result['status'], 'PUBLISHED_VERIFIED')
        self.assertEqual(result['slot'], '2026-10-04T07:00')
        self.assertNotIn('immediatePublicationRequest', result)
        self.publish_project.assert_called_once()


if __name__ == '__main__':
    unittest.main()
