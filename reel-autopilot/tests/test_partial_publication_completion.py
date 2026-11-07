"""Existing-ID completion fixtures; no APIs, credentials or live state writes."""
import copy
from datetime import timedelta
import importlib.util
import json
from pathlib import Path
import types
import unittest
from unittest.mock import Mock, patch


BASE = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


F = load('partial_completion_review_fixture', BASE / 'tests/test_review_policy_activation.py')
M = load('partial_completion_under_test', BASE / 'scripts/partial_publication_completion.py')
C, P = F.C, F.P


class PartialCompletionTests(unittest.TestCase):
    def setUp(self):
        self.fixture = F.ReviewPolicyActivationTests(
            'test_explicit_future_override_preserves_base_authority_and_old_bound_contract')
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root, self.work, self.cfg = self.fixture.root, self.fixture.work, self.fixture.cfg
        self.fixture.auth['requiredExitIp'] = '23.27.60.34'
        C.write(self.root / 'config/authorization.json', self.fixture.auth)
        self.fixture.save_record({'authorizationSha256': C.sha(self.root / 'config/authorization.json')})
        self.fixture.fixture.prepare_fixture()
        self.run = self.fixture.new
        self.run['videoSha256'] = self.fixture.fixture.run['videoSha256']
        self.fixture.bind_new()
        self.fixture.publish_gate()
        self.project = self.fixture.fixture.project
        self.publish = P.prepare(self.project, self.run)
        self.fixture.fixture.clock += timedelta(minutes=30)
        self.run.update(status='PUBLICATION_HELD', title='Offline exact story',
                        slot='2026-10-11T10:00', producerPhaseActive=False,
                        publishStartedAt=(C.NOW() - timedelta(minutes=15)).isoformat(),
                        failure='Synthetic YouTube metadata timeout')
        C.put(self.run)
        self.entry = {'id': self.run['id'], 'projectPath': str(self.project),
                      'sha256': self.run['videoSha256'], 'status': 'PUBLICATION_HELD',
                      'at': (C.NOW() - timedelta(minutes=14)).isoformat(), 'slot': self.run['slot']}
        C.write(self.root / 'state/publications.json', [self.entry])
        approval = C.read(self.publish / 'authorization.json')
        provenance = P.attempt_authorization(approval, C.sha(self.publish / 'authorization.json'))
        self.fb_id, self.yt_id = '12345678901', 'Abcdefgh123'
        self.route = {'country': 'US', 'ip': '23.27.60.34', 'expected_ip_matched': True}
        for platform, video_id, state in [('facebook', self.fb_id, 'publish-finalized'),
                                          ('youtube', self.yt_id, 'uploaded')]:
            C.write(self.publish / (platform + '-upload-attempt.json'), {
                'state': state, 'sha256': self.run['videoSha256'], 'video_id': video_id,
                'authorizationProvenance': provenance})
            (self.publish / (platform + '-run.log')).write_text(json.dumps({'exit_check': self.route}) + '\n')
        C.write(self.publish / 'facebook-upload-receipt.json', {
            'success': True, 'video_id': self.fb_id, 'sha256': self.run['videoSha256'],
            'page_id': self.fixture.auth['facebookPageId'], 'state': 'PUBLISHED',
            'publish_at': None, 'thumbnail_applied': True,
            'inspection': {'status': {'copyright_check_status': {'status': 'complete', 'matches_found': False}}}})
        C.write(self.publish / 'youtube-upload-receipt.json', {
            'success': False, 'video_id': self.yt_id, 'sha256': self.run['videoSha256'],
            'shorts_url': 'https://www.youtube.com/shorts/' + self.yt_id,
            'thumbnail_uploaded': False, 'privacy_status': 'private'})
        self.receipt = {
            'status': 'PUBLISHED_VERIFIED', 'runId': self.run['id'], 'sha256': self.run['videoSha256'],
            'facebook': 'https://www.facebook.com/reel/' + self.fb_id + '/',
            'youtube': 'https://www.youtube.com/shorts/' + self.yt_id,
            'remoteCoversVerified': True, 'shortsPlaylistMembershipCount': 1,
            'facebookSchedulingUsed': False, 'newUploadsPerPlatform': 1,
            'uploadRoutes': {'facebook': self.route, 'youtube': self.route},
            'facebookCopyrightCheck': {'result': 'NO_MATCHES_REPORTED'},
            'verifiedAt': C.NOW().isoformat()}
        self.action = Mock()
        self.route_check = Mock(return_value={'status': 'PASS', 'exit_check': self.route})
        self.route_helper = types.SimpleNamespace(check=self.route_check)
        (self.root / 'scripts').mkdir(exist_ok=True)
        (self.root / 'scripts/route_readiness.py').write_text('# Offline route check fixture; no command execution.\n')

        def finalize(project, run):
            self.assertEqual((project, run), (self.project, self.run))
            C.write(self.publish / 'final-receipt.json', self.receipt)
            return copy.deepcopy(self.receipt)

        self.finalize = Mock(side_effect=finalize)
        for target, name, value in [
            (C, 'module', lambda name, path: self.route_helper if path.name == 'route_readiness.py' else P),
            (C, '_publication_process_snapshot', lambda *args: {
                'sameUserProcessTableReadable': True, 'activeProjectProcesses': []}),
            (C, '_owner_artist_focus', lambda: (None, None)),
            (C, 'notify', Mock()), (P, 'action', self.action),
            (P, 'finalize_prepared', self.finalize)]:
            item = patch.object(target, name, value); item.start(); self.addCleanup(item.stop)
        # Match the actual services' UMask=0077 rather than the invoking shell.
        for path in self.work.rglob('*'):
            if path.is_file() and not path.is_symlink():
                path.chmod(0o600)
            elif path.is_dir() and not path.is_symlink():
                path.chmod(0o700)
        (self.root / 'state/publisher.lock').touch(mode=0o600)

    def consume(self):
        with C.lock('publisher') as acquired:
            self.assertTrue(acquired)
            return M.consume(C, self.cfg, publisher_lock_held=True)

    def originals(self):
        names = ['facebook-upload-attempt.json', 'youtube-upload-attempt.json',
                 'authorization.json', 'gate-inputs.json']
        return {path: path.read_bytes() for path in [
            self.root / 'runs' / self.run['id'] / 'run.json',
            self.root / 'state/publications.json', *[self.publish / name for name in names]]}

    def assert_no_actions(self):
        self.action.assert_not_called(); self.finalize.assert_not_called()

    def test_success_only_finishes_existing_ids_and_preserves_original_reservation(self):
        before = self.originals()
        result = self.consume()
        self.assertEqual(result['status'], 'PUBLISHED_VERIFIED')
        self.assertEqual(result['newVideoUploads'], 0)
        self.action.assert_called_once_with(self.project, 'finish_youtube')
        self.finalize.assert_called_once()
        run = C.read(self.root / 'runs' / self.run['id'] / 'run.json')
        self.assertEqual(run['publishStartedAt'], self.run['publishStartedAt'])
        self.assertEqual(run['slot'], self.run['slot'])
        self.assertEqual(run['receipt'], self.receipt)
        self.assertNotIn('failure', run)
        entry = C.publications()[0]
        self.assertEqual(entry['at'], self.entry['at'])
        self.assertEqual(entry['slot'], self.entry['slot'])
        audit = C.read(Path(result['completion']['auditPath']))
        self.assertEqual(audit['originalRun'], self.run)
        self.assertEqual(audit['originalLedgerEntry'], self.entry)
        for path, raw in before.items():
            if path.name not in {'run.json', 'publications.json'}:
                self.assertEqual(path.read_bytes(), raw)
        self.assertIsNone(self.consume())
        self.assertEqual(self.action.call_count, 1)

    def test_failed_completion_keeps_held_state_and_waits_before_bounded_retry(self):
        self.action.side_effect = RuntimeError('Synthetic read timeout')
        before = self.originals()
        for number in range(1, 4):
            result = self.consume()
            self.assertEqual((result['status'], result['attempt']), ('PARTIAL_COMPLETION_HELD', number))
            self.assertEqual(self.action.call_count, number)
            self.assertIsNone(self.consume())
            self.assertEqual(self.action.call_count, number)
            for path, raw in before.items():
                self.assertEqual(path.read_bytes(), raw)
            self.fixture.fixture.clock += timedelta(minutes=15)
        self.assertIsNone(self.consume())
        self.assertEqual(self.action.call_count, 3)
        self.finalize.assert_not_called()

    def test_interrupted_attempt_is_never_replayed(self):
        self.action.side_effect = KeyboardInterrupt('Synthetic interruption')
        with self.assertRaises(KeyboardInterrupt):
            self.consume()
        self.fixture.fixture.clock += timedelta(hours=1)
        self.action.side_effect = None
        self.assertIsNone(self.consume())
        self.assertEqual(self.action.call_count, 1)

    def test_missing_mismatched_or_ambiguous_ids_authority_and_known_holds_exclude(self):
        changes = [
            ('youtube-upload-attempt.json', {'video_id': None}),
            ('youtube-upload-attempt.json', {'state': 'starting'}),
            ('youtube-upload-attempt.json', {'authorizationProvenance': {}}),
            ('youtube-upload-receipt.json', {'sha256': 'f' * 64}),
            ('facebook-upload-receipt.json', {'success': False}),
            ('facebook-upload-receipt.json', {'inspection': {'status': {
                'copyright_check_status': {'status': 'complete', 'matches_found': True}}}}),
            ('youtube-upload-receipt.json', {'regionRestriction': {'blocked': ['US']}}),
            ('authorization.json', {'instruction': 'owner_timing_post'}),
        ]
        for name, extra in changes:
            with self.subTest(name=name, extra=extra):
                path = self.publish / name; original = path.read_bytes()
                C.write(path, dict(C.read(path), **extra))
                self.assertIsNone(self.consume())
                self.assert_no_actions()
                path.write_bytes(original)
        extra = self.publish / 'youtube-upload-attempt-backup.json'
        C.write(extra, {})
        self.assertIsNone(self.consume()); self.assert_no_actions()

    def test_changed_source_review_or_generated_script_is_held_before_action(self):
        for path in [self.project / 'output/reel.mp4', self.project / 'qa/production-review.json',
                     self.project / 'scripts/publish.py']:
            with self.subTest(path=path):
                original = path.read_bytes(); path.write_bytes(original + b'\n')
                self.assertIsNone(self.consume()); self.assert_no_actions()
                path.write_bytes(original)

    def test_platform_cooldown_and_disk_reserve_preserve_attempt_budget(self):
        hold = self.root / 'state/platform-hold.json'
        C.write(hold, {'until': (C.NOW() + timedelta(minutes=1)).isoformat()})
        self.assertIsNone(self.consume()); self.assert_no_actions()
        hold.unlink()
        with patch.object(M.shutil, 'disk_usage', return_value=types.SimpleNamespace(free=1)):
            self.assertIsNone(self.consume()); self.assert_no_actions()
        self.assertFalse((self.root / 'runs' / self.run['id'] / 'partial-publication-completion').exists())

    def test_existing_publisher_guard_is_required_but_unrelated_archive_intake_does_not_block(self):
        self.assertIsNone(M.consume(C, self.cfg))
        (self.root / 'state/publisher.lock').touch()
        self.assertIsNone(M.consume(C, self.cfg, publisher_lock_held=True))
        self.assert_no_actions()
        with C.lock('archive') as archive:
            self.assertTrue(archive)
            self.assertEqual(self.consume()['status'], 'PUBLISHED_VERIFIED')

    def test_changed_or_nonverified_final_receipt_never_commits_success(self):
        self.receipt['status'] = 'PUBLICATION_INCOMPLETE'
        before = self.originals()
        result = self.consume()
        self.assertEqual(result['status'], 'PARTIAL_COMPLETION_HELD')
        for path, raw in before.items():
            self.assertEqual(path.read_bytes(), raw)
        self.assertIsNone(self.consume())
        self.assertEqual(self.action.call_count, 1)

    def test_final_identity_and_route_guards_reject_each_wrong_receipt(self):
        with C.lock('publisher') as held:
            self.assertTrue(held)
            snap = M._snapshot(C, self.cfg, self.run, P)
        for extra in [{'sha256': '0' * 64},
                      {'youtube': 'https://www.youtube.com/shorts/OtherId1234'},
                      {'facebook': 'https://www.facebook.com/reel/99999999999/'},
                      {'uploadRoutes': {'facebook': self.route, 'youtube': {'country': 'GB'}}},
                      {'youtubeRegionRestrictions': {'blocked': ['US']}},
                      {'remoteCoversVerified': False}, {'shortsPlaylistMembershipCount': 2}]:
            with self.subTest(extra=extra):
                receipt = dict(self.receipt, **extra)
                C.write(self.publish / 'final-receipt.json', receipt)
                with self.assertRaises(AssertionError):
                    M._final(C, snap, receipt)
        self.assert_no_actions()

    def test_unknown_restriction_schemas_fail_closed(self):
        for restriction in [False, 0, [], '', {'blocked': 'US'}, {'allowed': 'US'}]:
            with self.subTest(restriction=restriction), self.assertRaises(AssertionError):
                M._us_available(restriction)
        self.assertTrue(M._us_available(None))
        self.assertTrue(M._us_available({}))

    def test_verified_receipt_commit_failure_requires_reconciliation_without_retry(self):
        before = self.originals()
        with patch.object(C, 'put', side_effect=OSError('Offline durable commit failure')):
            result = self.consume()
        self.assertEqual(result['status'], 'COMMIT_RECONCILIATION_REQUIRED')
        self.assertFalse(result['automaticRetryAllowed'])
        self.assertNotIn('nextEligibleAt', result)
        for path, raw in before.items():
            self.assertEqual(path.read_bytes(), raw)
        self.fixture.fixture.clock += timedelta(hours=1)
        self.assertIsNone(self.consume())
        self.assertEqual(self.action.call_count, 1)

    def test_notification_failure_cannot_downgrade_verified_publication(self):
        with patch.object(C, 'notify', side_effect=RuntimeError('Offline notification failure')):
            self.assertEqual(self.consume()['status'], 'PUBLISHED_VERIFIED')
        self.assertEqual(C.read(self.root / 'runs' / self.run['id'] / 'run.json')['status'], 'PUBLISHED_VERIFIED')

    def install_hook_fixture(self):
        scripts = self.root / 'scripts'; scripts.mkdir(exist_ok=True)
        (scripts / 'partial_publication_completion.py').write_text('# Offline hook fixture; module is injected.\n')
        mock = patch.object(C, 'module', side_effect=lambda name, path:
                            M if path.name == 'partial_publication_completion.py'
                            else self.route_helper if path.name == 'route_readiness.py' else P)
        mock.start(); self.addCleanup(mock.stop)

    def ready_run(self):
        ready = dict(self.run, id='20261011T134000Z', status='READY',
                     projectPath=str(self.work / 'remotion-auto-another-ready'))
        for key in ('publishStartedAt', 'slot', 'failure'):
            ready.pop(key, None)
        C.put(ready)
        return ready

    def test_minute_publisher_completes_known_ids_when_no_ready_slot_is_due(self):
        self.install_hook_fixture()
        result = C.publish()
        self.assertEqual(result['status'], 'PUBLISHED_VERIFIED')
        self.assertEqual(result['newVideoUploads'], 0)
        self.action.assert_called_once_with(self.project, 'finish_youtube')

    def test_due_ready_release_has_priority_and_is_not_starved_by_completion(self):
        self.install_hook_fixture(); self.ready_run()
        with patch.object(C, 'due_slot', return_value='ordinary-slot'), \
                patch.object(C, '_publication_runtime_hold', return_value={'status': 'READY_PRIORITY'}), \
                patch.object(M, 'consume') as consume:
            self.assertEqual(C.publish()['status'], 'READY_PRIORITY')
        consume.assert_not_called(); self.assert_no_actions()

    def test_explicit_timing_platform_cooldown_and_busy_publisher_precede_completion(self):
        self.install_hook_fixture()
        ready = self.ready_run()
        with patch.object(C, '_immediate_request', return_value={'overrideMinimumGapForThisRun': False}), \
                patch.object(M, 'consume') as consume:
            self.assertEqual(C.publish(immediate=(ready['id'], 'offline-request'))['status'], 'WAITING_FOR_GAP')
            consume.assert_not_called()
        C.write(self.root / 'state/platform-hold.json', {'until': (C.NOW() + timedelta(minutes=1)).isoformat()})
        with patch.object(M, 'consume') as consume:
            self.assertEqual(C.publish()['status'], 'PLATFORM_COOLDOWN')
            consume.assert_not_called()
        with C.lock('publisher') as held, patch.object(M, 'consume') as consume:
            self.assertTrue(held)
            self.assertEqual(C.publish()['status'], 'ALREADY_RUNNING')
            consume.assert_not_called()
        self.assert_no_actions()

    def test_completion_failure_allows_ready_release_on_the_next_tick(self):
        self.install_hook_fixture()
        self.action.side_effect = RuntimeError('Offline GET timeout')
        self.assertEqual(C.publish()['status'], 'PARTIAL_COMPLETION_HELD')
        self.fixture.fixture.clock += timedelta(minutes=1)
        self.ready_run()
        with patch.object(C, 'due_slot', return_value='ordinary-slot'), \
                patch.object(C, '_publication_runtime_hold', return_value={'status': 'READY_PRIORITY'}):
            self.assertEqual(C.publish()['status'], 'READY_PRIORITY')
        self.assertEqual(self.action.call_count, 1)

    def test_route_outage_consumes_no_completion_attempt_or_journal(self):
        self.route_check.return_value = {'status': 'ROUTE_NOT_READY', 'reason': 'Offline proxy outage'}
        before = self.originals()
        for _ in range(2):
            result = self.consume()
            self.assertEqual((result['status'], result['completionAttemptsConsumed']), ('ROUTE_NOT_READY', 0))
            self.assert_no_actions()
        self.assertFalse((self.root / 'runs' / self.run['id'] / 'partial-publication-completion').exists())
        for path, raw in before.items():
            self.assertEqual(path.read_bytes(), raw)

    def test_route_timeout_preserves_budget_and_success_later_uses_attempt_one(self):
        self.route_check.side_effect = TimeoutError('Offline read timeout')
        self.assertEqual(self.consume()['completionAttemptsConsumed'], 0)
        self.assert_no_actions()
        self.route_check.side_effect = None
        result = self.consume()
        self.assertEqual(result['completion']['attempt'], 1)
        self.action.assert_called_once_with(self.project, 'finish_youtube')
        self.route_check.assert_called_with(C.ROOT, C.WORK, P.TEMPLATE, timeout_seconds=60)

    def test_successful_route_check_precedes_fresh_snapshot_and_durable_attempt(self):
        events = []
        original_snapshot = M._snapshot

        def snapshot(*args):
            events.append('snapshot')
            return original_snapshot(*args)

        def route(*args, **kwargs):
            events.append('route')
            self.assertFalse((self.root / 'runs' / self.run['id'] / 'partial-publication-completion').exists())
            return {'status': 'PASS', 'exit_check': self.route}

        self.route_check.side_effect = route
        self.action.side_effect = lambda *args: events.append('action')
        with patch.object(M, '_snapshot', side_effect=snapshot):
            self.assertEqual(self.consume()['status'], 'PUBLISHED_VERIFIED')
        self.assertEqual(events, ['snapshot', 'route', 'snapshot', 'action'])

    def test_source_change_during_route_check_fails_before_attempt_boundary(self):
        def change_source(*args, **kwargs):
            path = self.project / 'output/reel.mp4'
            path.write_bytes(path.read_bytes() + b'changed during readiness')
            return {'status': 'PASS', 'exit_check': self.route}

        self.route_check.side_effect = change_source
        result = self.consume()
        self.assertEqual((result['status'], result['completionAttemptsConsumed']), ('PARTIAL_COMPLETION_INPUTS_CHANGED', 0))
        self.assert_no_actions()
        self.assertFalse((self.root / 'runs' / self.run['id'] / 'partial-publication-completion').exists())

    def test_pause_during_route_check_is_revalidated_before_consuming_attempt(self):
        def pause(*args, **kwargs):
            C.write(self.root / 'config/settings.json', dict(self.cfg, enabled=False))
            return {'status': 'PASS', 'exit_check': self.route}

        self.route_check.side_effect = pause
        result = self.consume()
        self.assertEqual((result['status'], result['completionAttemptsConsumed']), ('PARTIAL_COMPLETION_INPUTS_CHANGED', 0))
        self.assert_no_actions()
        self.assertFalse((self.root / 'runs' / self.run['id'] / 'partial-publication-completion').exists())


if __name__ == '__main__':
    unittest.main()
