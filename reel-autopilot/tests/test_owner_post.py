"""Offline exact-artifact owner publication tests; never uploads or starts workers.

Run: python3 -m unittest discover -s reel-autopilot/tests -p test_owner_post.py -v
"""
import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import Mock, patch


BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('owner_post_control_test', BASE / 'scripts/control.py')
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)


class OwnerPostTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.root = self.work / 'reel-autopilot'
        for folder in ['state/owner-publication-approvals', 'config', 'runs', 'production', 'scripts']:
            (self.root / folder).mkdir(parents=True)
        # 08:40 Eastern is outside the ordinary 07:00 slot's 75-minute grace.
        self.clock = datetime(2026, 10, 3, 12, 40, tzinfo=timezone.utc)
        self.cfg = json.loads((BASE / 'tests/fixtures/legacy-settings.json').read_text())
        self.cfg.update(enabled=True, publishNowFirstRun=False)
        self.auth = json.loads((BASE / 'tests/fixtures/legacy-authorization.json').read_text())
        self.auth.update(authorized=True, autonomousPublishing=True,
                         facebookSchedulingAllowed=False, directFallbackAllowed=False,
                         maximumDailyReels=8)
        self.next_id = 0
        self.events = []
        self.core_receipts = {}
        self.validator = Mock(side_effect=self.ready_gate)
        self.publisher = Mock(side_effect=self.published)
        self.runtime = Mock(return_value={'status': 'PASS'})
        self.story = Mock(side_effect=self.shared_story)
        self.notices = Mock()
        self.worker = Mock(side_effect=AssertionError('An owner post must not launch a worker'))
        self.producer = Mock(side_effect=AssertionError('An owner post must not start another producer'))
        self.reviewer = Mock(side_effect=AssertionError('An owner post must not replace independent review'))
        self.command = Mock(side_effect=AssertionError('No real subprocess is permitted in these tests'))
        patches = [patch.object(C, 'ROOT', self.root), patch.object(C, 'WORK', self.work),
                   patch.object(C, 'NOW', lambda: self.clock),
                   patch.object(C, 'notify', self.notices),
                   patch.object(C, 'module', side_effect=self.module),
                   patch.object(C, 'worker', self.worker),
                   patch.object(C, 'produce', self.producer),
                   patch.object(C, 'review_project', self.reviewer),
                   patch.object(C.subprocess, 'run', self.command),
                   patch.object(C, '_pending_story', side_effect=self.pending_story),
                   patch.object(C, '_share_story_locked', self.story)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        C.write(self.root / 'config/settings.json', self.cfg)
        C.write(self.root / 'config/authorization.json', self.auth)

    def tearDown(self):
        self.worker.assert_not_called()
        self.producer.assert_not_called()
        self.reviewer.assert_not_called()
        self.command.assert_not_called()

    def test_runtime_failure_preserves_owner_hold_without_reservation(self):
        run, project, approval = self.record()
        before = (self.root / 'runs' / run['id'] / 'run.json').read_bytes()
        self.runtime.side_effect = RuntimeError('Offline missing runtime dependency')
        result = C.owner_post(run['id'], str(approval))
        self.assertEqual(result['status'], 'PUBLISHER_RUNTIME_HELD')
        self.assertEqual((self.root / 'runs' / run['id'] / 'run.json').read_bytes(), before)
        self.assertEqual(C.publications(), [])
        self.assertFalse((project / 'qa/owner-release-gate.json').exists())
        self.publisher.assert_not_called()
        self.runtime.assert_called_once_with(project)

    def test_queued_runtime_hold_remains_pending_and_can_pass_later(self):
        run, project, approval, request = self.queued_record()
        before_request = request.read_bytes()
        before_run = (self.root / 'runs' / run['id'] / 'run.json').read_bytes()
        self.runtime.side_effect = RuntimeError('Offline runtime dependency unavailable')
        for _ in range(2):
            self.assertEqual(C.publish()['status'], 'PUBLISHER_RUNTIME_HELD')
            self.assertEqual(request.read_bytes(), before_request)
            self.assertEqual((self.root / 'runs' / run['id'] / 'run.json').read_bytes(), before_run)
            self.assertEqual(C.publications(), [])
        self.publisher.assert_not_called()
        self.runtime.side_effect = None
        self.assertEqual(C.publish()['status'], 'PUBLISHED_VERIFIED')
        self.assertEqual(C.read(request)['status'], 'CONSUMED')
        self.publisher.assert_called_once()

    def module(self, name, path):
        path = Path(path)
        if path == self.root / 'production/validate.py':
            return types.SimpleNamespace(validate_owner_release=self.validator)
        if path == self.root / 'scripts/publisher.py':
            return types.SimpleNamespace(publish_project=self.publisher, pre_reservation_runtime=self.runtime)
        raise AssertionError('Unexpected live-capable module dispatch: ' + str(path))

    def record(self, status='BLOCKED', *, rid=None, project_basename=None):
        when = datetime(2026, 10, 3, 8, tzinfo=timezone.utc) + timedelta(seconds=self.next_id)
        self.next_id += 1
        rid = rid or when.strftime('%Y%m%dT%H%M%SZ')
        project = self.work / (project_basename or 'remotion-auto-owner-fixture-' + rid)
        for folder in ['output', 'qa', 'publish']:
            (project / folder).mkdir(parents=True, exist_ok=True)
        video = project / 'output/reel.mp4'
        video.write_bytes(b'Offline exact-artifact fixture; never uploaded')
        review = {'status': 'BLOCKED', 'unresolvedIssues': ['Automatic reviewer cannot listen'],
                  'humanListeningClaimed': False}
        C.write(project / 'qa/production-review.json', review)
        C.write(project / 'qa/autopilot-gate.json', {'status': 'BLOCKED', 'blockedReasons': ['Audio listening unavailable']})
        C.write(project / 'delivery.json', {'published': False, 'status': 'READY_FOR_REVIEW',
                                          'projectPath': str(project), 'video': str(video),
                                          'sha256': C.sha(video), 'title': 'Offline Prince fixture'})
        run = {'id': rid, 'status': status, 'createdAt': when.isoformat(),
               'projectPath': str(project), 'videoSha256': C.sha(video),
               'title': 'Offline Prince fixture', 'producerPhaseActive': False,
               'failure': 'Independent review: automatic audio listening is unavailable'}
        C.put(run)
        approval = self.root / 'state/owner-publication-approvals' / (rid + '.json')
        C.write(approval, {'authorized': True, 'runId': rid, 'projectPath': str(project),
                           'videoSha256': C.sha(video), 'userInstruction': 'post it na',
                           'exceptionCode': 'OWNER_ACCEPTS_UNLISTENED_AUDIO',
                           'independentReviewStatus': 'BLOCKED',
                           'perceptualListeningClaimed': False})
        approval.chmod(0o600)
        return run, project, approval

    def queued_record(self):
        self.clock = datetime(2026, 10, 4, 16, 40, tzinfo=timezone.utc)
        run, project, approval = self.record(rid=C.QUEUED_OWNER_RUN,
                                            project_basename=C.QUEUED_OWNER_PROJECT)
        # Fixtures have no real media; only this isolated imported module's
        # exact hash constant is patched. The live coordinator is untouched.
        p = patch.object(C, 'QUEUED_OWNER_VIDEO_SHA', run['videoSha256'])
        p.start();self.addCleanup(p.stop)
        data = C.read(approval);data['userInstruction'] = 'post';C.write(approval, data)
        request = {'schemaVersion': 1, 'kind': 'owner_publication_request',
                   'authorized': True, 'status': 'PENDING', 'runId': run['id'],
                   'projectPath': str(project), 'videoSha256': run['videoSha256'],
                   'userInstruction': 'post', 'approvalPath': str(approval),
                   'approvalSha256': C.sha(approval),
                   'requestedAt': (self.clock-timedelta(minutes=1)).isoformat(),
                   'expiresAt': (self.clock+timedelta(hours=6)).isoformat()}
        path = self.root / 'state/owner-publication-requests' / (run['id']+'.json')
        C.write(path, request);path.chmod(0o600)
        return run, project, approval, path

    def saved(self, rid):
        return C.read(self.root / 'runs' / rid / 'run.json')

    def ready_gate(self, project, authorization, work, approval):
        self.assertEqual(Path(authorization), self.root / 'config/authorization.json')
        self.assertEqual(Path(work), self.work)
        approval = Path(approval)
        data = C.read(approval)
        self.assertEqual(Path(project), Path(data['projectPath']))
        self.events.append('validator')
        return {'status': 'READY_TO_PUBLISH', 'blockedReasons': [],
                'videoSha256': data['videoSha256'],
                'authorizationSha256': C.sha(authorization),
                'ownerApproval': {'path': str(approval), 'sha256': C.sha(approval),
                                  'runId': data['runId'], 'userInstruction': data['userInstruction'],
                                  'exceptionCode': data['exceptionCode'],
                                  'independentReviewStatus': 'BLOCKED',
                                  'perceptualListeningClaimed': False}}

    def published(self, project, run):
        # Verify reservation and hash binding are durable BEFORE the API wrapper.
        self.events.append('publisher')
        saved = self.saved(run['id'])
        self.assertEqual(saved['status'], 'PUBLISHING')
        self.assertEqual(saved['slot'], 'owner-immediate:' + run['id'])
        self.assertEqual(saved['publishStartedAt'], self.clock.isoformat())
        entries = [x for x in C.publications() if x['id'] == run['id']]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['status'], 'PUBLISHING')
        self.assertEqual(entries[0]['slot'], saved['slot'])
        bound = saved['ownerPublication']
        self.assertEqual(bound['approvalSha256'], C.sha(bound['approvalPath']))
        self.assertEqual(bound['gatePath'], str(Path(project) / 'qa/owner-release-gate.json'))
        self.assertEqual(bound['gateSha256'], C.sha(bound['gatePath']))
        self.assertEqual(bound['independentReviewStatus'], 'BLOCKED')
        self.assertIs(bound['perceptualListeningClaimed'], False)
        self.assertEqual(C.read(Path(project) / 'qa/production-review.json')['status'], 'BLOCKED')
        with C.lock('publisher') as available:
            self.assertFalse(available, 'Owner publisher must retain the original lock')
        receipt = {'status': 'PUBLISHED_VERIFIED', 'sha256': run['videoSha256'],
                   'verifiedAt': self.clock.isoformat(),
                   'facebook': 'https://www.facebook.com/reel/offline-fixture/',
                   'youtube': 'https://www.youtube.com/shorts/offline-fixture',
                   'uploadRoute': {'country': 'US', 'expected_ip_matched': True}}
        self.core_receipts[run['id']] = json.loads(json.dumps(receipt))
        return receipt

    def pending_story(self, records):
        candidates = [r for r in records if str(r.get('status', '')).startswith('PUBLISHED_VERIFIED')]
        return (candidates[0], {'authorized': True}) if candidates else None

    def shared_story(self, rid, authorization=None):
        self.events.append('story')
        run = self.saved(rid)
        self.assertTrue(run['status'].startswith('PUBLISHED_VERIFIED'))
        self.assertEqual(run['receipt']['facebook'], 'https://www.facebook.com/reel/offline-fixture/')
        self.assertEqual([x['status'] for x in C.publications() if x['id'] == rid], [run['status']])
        return {'status': 'PUBLISHED_VERIFIED', 'runId': rid}

    def assert_unreserved(self, run):
        saved = self.saved(run['id'])
        self.assertNotIn('publishStartedAt', saved)
        self.assertNotIn('ownerPublication', saved)
        self.assertFalse(any(x.get('id') == run['id'] for x in C.publications()))
        self.publisher.assert_not_called()
        self.story.assert_not_called()

    def test_disabled_automation_never_validates_or_uploads(self):
        run, _, approval = self.record()
        self.cfg['enabled'] = False
        C.write(self.root / 'config/settings.json', self.cfg)
        with self.assertRaises(AssertionError):
            C.owner_post(run['id'], approval)
        self.validator.assert_not_called()
        self.assert_unreserved(run)

    def test_busy_publisher_lock_never_validates_or_uploads(self):
        run, _, approval = self.record()
        with C.lock('publisher') as acquired:
            self.assertTrue(acquired)
            self.assertEqual(C.owner_post(run['id'], approval)['status'], 'ALREADY_RUNNING')
        self.validator.assert_not_called()
        self.assert_unreserved(run)

    def test_platform_cooldown_is_honored_before_reservation(self):
        run, _, approval = self.record()
        C.write(self.root / 'state/platform-hold.json', {'reason': 'uploadLimitExceeded',
                'until': (self.clock + timedelta(hours=2)).isoformat()})
        self.assertEqual(C.owner_post(run['id'], approval)['status'], 'PLATFORM_COOLDOWN')
        self.assert_unreserved(run)

    def test_owner_immediate_enforces_daily_limit(self):
        run, _, approval = self.record()
        ledger = [{'id': 'previous-' + str(i), 'at': (self.clock - timedelta(hours=3)).isoformat()}
                  for i in range(8)]
        C.write(self.root / 'state/publications.json', ledger)
        self.assertEqual(C.owner_post(run['id'], approval)['status'], 'DAILY_LIMIT')
        self.assert_unreserved(run)
        self.assertEqual(C.publications(), ledger)

    def test_owner_immediate_enforces_gap_for_partial_publication(self):
        run, _, approval = self.record()
        ledger = [{'id': 'partial-prior', 'at': (self.clock - timedelta(minutes=20)).isoformat(),
                   'status': 'PUBLICATION_HELD'}]
        C.write(self.root / 'state/publications.json', ledger)
        self.assertEqual(C.owner_post(run['id'], approval)['status'], 'WAITING_FOR_GAP')
        self.assert_unreserved(run)
        self.assertEqual(C.publications(), ledger)

    def test_inflight_record_is_reconciled_before_gap_check(self):
        run, _, approval = self.record()
        prior, _, _ = self.record(status='PUBLISHING')
        prior.update(publishStartedAt=(self.clock - timedelta(minutes=10)).isoformat(), slot='previous-slot')
        C.put(prior)
        self.assertEqual(C.owner_post(run['id'], approval)['status'], 'WAITING_FOR_GAP')
        self.assert_unreserved(run)
        self.assertEqual([x['id'] for x in C.publications()], [prior['id']])

    def test_only_blocked_run_can_use_owner_release(self):
        for status in ['READY', 'PRODUCING', 'REVIEWING', 'PUBLISHING', 'PUBLICATION_HELD', 'PUBLISHED_VERIFIED']:
            with self.subTest(status=status):
                run, _, approval = self.record(status)
                with self.assertRaises(AssertionError):
                    C.owner_post(run['id'], approval)
                self.assert_unreserved(run)
        self.validator.assert_not_called()

    def test_active_producer_phase_cannot_be_released(self):
        run, _, approval = self.record()
        run['producerPhaseActive'] = True
        # Write directly: put() correctly clears this flag for non-active states.
        C.write(self.root / 'runs' / run['id'] / 'run.json', run)
        with self.assertRaises(AssertionError):
            C.owner_post(run['id'], approval)
        self.assert_unreserved(run)

    def test_project_and_approval_must_belong_to_exact_requested_run(self):
        run, _, approval = self.record()
        other, _, other_approval = self.record()
        with self.assertRaises(AssertionError):
            C.owner_post(run['id'], other_approval)
        self.assert_unreserved(run)
        run['projectPath'] = other['projectPath']
        C.put(run)
        with self.assertRaises(AssertionError):
            C.owner_post(run['id'], approval)
        self.assert_unreserved(run)

    def test_prior_receipt_or_started_state_is_never_reposted(self):
        for field, value in [('receipt', {'status': 'PUBLISHED_VERIFIED'}),
                             ('publishStartedAt', self.clock.isoformat())]:
            with self.subTest(field=field):
                run, _, approval = self.record()
                run[field] = value
                C.put(run)
                with self.assertRaises(AssertionError):
                    C.owner_post(run['id'], approval)
                self.publisher.assert_not_called()
                self.story.assert_not_called()
        self.validator.assert_not_called()

    def test_prior_local_upload_evidence_is_never_reposted(self):
        for name in ['facebook-upload-attempt.json', 'youtube-upload-receipt.json', 'final-receipt.json']:
            with self.subTest(name=name):
                run, project, approval = self.record()
                C.write(project / 'publish' / name, {'state': 'ambiguous existing attempt'})
                with self.assertRaises(AssertionError):
                    C.owner_post(run['id'], approval)
                self.assert_unreserved(run)
        self.validator.assert_not_called()

    def test_existing_ledger_reservation_blocks_owner_post(self):
        run, project, approval = self.record()
        C.write(self.root / 'state/publications.json', [{'id': run['id'], 'projectPath': str(project),
                 'at': (self.clock - timedelta(hours=3)).isoformat(), 'status': 'PUBLICATION_HELD'}])
        with self.assertRaises(AssertionError):
            C.owner_post(run['id'], approval)
        self.publisher.assert_not_called()
        self.validator.assert_not_called()

    def test_ledger_reservation_for_same_project_blocks_alias_run(self):
        run, project, approval = self.record()
        C.write(self.root / 'state/publications.json', [{'id': 'different-fixture-id',
                'projectPath': str(project), 'at': (self.clock - timedelta(hours=3)).isoformat(),
                'status': 'PUBLICATION_HELD'}])
        with self.assertRaises(AssertionError):
            C.owner_post(run['id'], approval)
        self.publisher.assert_not_called()
        self.validator.assert_not_called()

    def test_owner_approval_requires_safe_owned_exact_json(self):
        run, project, approval = self.record()
        approval.chmod(0o666)
        with self.assertRaises(AssertionError):
            C.owner_post(run['id'], approval)
        approval.chmod(0o600)
        data = C.read(approval)
        data['authorized'] = False
        C.write(approval, data)
        with self.assertRaises(AssertionError):
            C.owner_post(run['id'], approval)
        data['authorized'] = True
        data['projectPath'] = str(self.work / 'remotion-auto-other-fixture')
        C.write(approval, data)
        with self.assertRaises(AssertionError):
            C.owner_post(run['id'], approval)
        self.validator.assert_not_called()
        self.assert_unreserved(run)

    def test_validator_blocked_never_reserves_or_forges_review_pass(self):
        run, project, approval = self.record()
        original = (project / 'qa/production-review.json').read_bytes()
        self.validator.side_effect = None
        self.validator.return_value = {'status': 'BLOCKED', 'blockedReasons': ['Changed footage hash']}
        with self.assertRaises(AssertionError):
            C.owner_post(run['id'], approval)
        self.validator.assert_called_once_with(project, self.root / 'config/authorization.json', self.work, approval)
        self.assert_unreserved(run)
        self.assertEqual((project / 'qa/production-review.json').read_bytes(), original)

    def test_exact_owner_post_reserves_before_one_upload_then_shares_story(self):
        run, project, approval = self.record()
        original = (project / 'qa/production-review.json').read_bytes()
        ordinary_gate = (project / 'qa/autopilot-gate.json').read_bytes()
        other, _, _ = self.record(status='READY')
        self.assertIsNone(C.due_slot(self.clock, self.cfg, [], C.runs()))
        result = C.owner_post(run['id'], str(approval))
        self.assertEqual(result['id'], run['id'])
        self.assertEqual(result['status'], 'PUBLISHED_VERIFIED')
        self.validator.assert_called_once_with(project, self.root / 'config/authorization.json', self.work, approval)
        self.publisher.assert_called_once()
        self.story.assert_called_once()
        self.assertEqual(self.events, ['validator', 'publisher', 'story'])
        saved = self.saved(run['id'])
        self.assertEqual(saved['receipt']['uploadRoute'], {'country': 'US', 'expected_ip_matched': True})
        self.assertEqual(saved['receipt'], self.core_receipts[run['id']])
        self.assertEqual(result['receipt'], self.core_receipts[run['id']])
        self.assertEqual(len(C.publications()), 1)
        self.assertEqual(self.saved(other['id'])['status'], 'READY')
        self.assertEqual((project / 'qa/production-review.json').read_bytes(), original)
        self.assertEqual((project / 'qa/autopilot-gate.json').read_bytes(), ordinary_gate)

    def test_publisher_error_holds_durable_reservation_without_retry(self):
        run, project, approval = self.record()
        before_upload = self.published
        def failed(project, reserved_run):
            before_upload(project, reserved_run)
            C.write(project / 'publish/facebook-upload-attempt.json', {'state': 'accepted but uncertain'})
            raise RuntimeError('Offline simulated API uncertainty')
        self.publisher.side_effect = failed
        result = C.owner_post(run['id'], approval)
        self.assertEqual(result['status'], 'PUBLICATION_HELD')
        self.assertEqual(self.saved(run['id'])['status'], 'PUBLICATION_HELD')
        self.assertEqual(len(C.publications()), 1)
        self.assertEqual(C.publications()[0]['status'], 'PUBLICATION_HELD')
        self.assertIn('publishStartedAt', self.saved(run['id']))
        self.assertIn('ownerPublication', self.saved(run['id']))
        self.story.assert_not_called()
        with self.assertRaises(AssertionError):
            C.owner_post(run['id'], approval)
        self.publisher.assert_called_once()
        self.assertEqual(C.publish()['status'], 'NOTHING_READY')
        self.publisher.assert_called_once()

    def test_nonverified_receipt_never_starts_supplementary_story(self):
        run, _, approval = self.record()
        self.publisher.side_effect = None
        self.publisher.return_value = {'status': 'PUBLICATION_HELD', 'sha256': run['videoSha256']}
        result = C.owner_post(run['id'], approval)
        self.assertEqual(result['status'], 'PUBLICATION_HELD')
        self.assertEqual(self.saved(run['id'])['receipt'], self.publisher.return_value)
        self.publisher.assert_called_once()
        self.story.assert_not_called()

    def test_default_timer_does_not_auto_consume_owner_approval(self):
        run, _, _ = self.record()
        self.assertEqual(C.publish()['status'], 'NOTHING_READY')
        self.validator.assert_not_called()
        self.assert_unreserved(run)
        ready, _, _ = self.record(status='READY')
        self.assertEqual(C.publish()['status'], 'WAITING_FOR_SLOT')
        self.assert_unreserved(ready)
        self.assertEqual(self.saved(run['id'])['status'], 'BLOCKED')

    def test_queued_owner_waits_for_gap_blocks_ordinary_then_consumes_once(self):
        run, project, approval, path = self.queued_record()
        other, _, _ = self.record(status='READY')
        old_review = (project/'qa/production-review.json').read_bytes()
        queued = path.read_bytes();other_before = self.saved(other['id'])
        previous = self.clock-timedelta(minutes=20)
        C.write(self.root/'state/publications.json', [{'id':'prior','at':previous.isoformat()}])
        with patch.object(C, 'due_slot', side_effect=AssertionError('Ordinary queue must wait')):
            result = C.publish()
        self.assertEqual(result['status'], 'WAITING_FOR_GAP')
        self.assertEqual(result['nextEligibleAt'], (previous+timedelta(minutes=105)).isoformat())
        self.assertEqual(path.read_bytes(), queued);self.assert_unreserved(run)
        self.validator.assert_not_called();self.assertEqual(self.saved(other['id']), other_before)
        self.clock = previous+timedelta(minutes=105, seconds=1)
        with patch.object(C, 'due_slot', side_effect=AssertionError('Owner request has priority')):
            result = C.publish()
        self.assertEqual(result['status'], 'PUBLISHED_VERIFIED')
        saved = C.read(path);self.assertEqual(saved['status'], 'CONSUMED')
        self.assertEqual(saved['resultSha256'], C.sha(saved['resultPath']))
        self.assertTrue(C.read(saved['resultPath'])['publicationReserved'])
        self.publisher.assert_called_once();self.story.assert_called_once()
        self.assertEqual((project/'qa/production-review.json').read_bytes(), old_review)
        with patch.object(C, '_pending_story', return_value=None), patch.object(C, 'due_slot', return_value=None):
            self.assertEqual(C.publish()['status'], 'WAITING_FOR_SLOT')
        self.publisher.assert_called_once();self.assertEqual(self.saved(other['id']), other_before)

    def test_queued_owner_cooldown_and_daily_limit_keep_request_pending(self):
        run, _, _, path = self.queued_record();before = path.read_bytes()
        C.write(self.root/'state/platform-hold.json', {'until':(self.clock+timedelta(hours=2)).isoformat()})
        self.assertEqual(C.publish()['status'], 'PLATFORM_COOLDOWN')
        (self.root/'state/platform-hold.json').unlink()
        C.write(self.root/'state/publications.json', [{'id':str(i),'at':(self.clock-timedelta(hours=3)).isoformat()} for i in range(8)])
        self.assertEqual(C.publish()['status'], 'DAILY_LIMIT')
        self.assertEqual(path.read_bytes(), before);self.assert_unreserved(run)
        self.validator.assert_not_called()

    def test_queued_owner_invalid_marker_holds_once_then_allows_ordinary_queue(self):
        for change in ['malformed','expired','future','instruction','run','video','project','approval','fieldtype','permissions','extra']:
            with self.subTest(change=change):
                run, _, _, path = self.queued_record();data = C.read(path)
                if change=='malformed':path.write_text('{not json')
                else:
                    if change=='expired':data['expiresAt']=(self.clock-timedelta(seconds=1)).isoformat()
                    elif change=='future':data['requestedAt']=(self.clock+timedelta(seconds=1)).isoformat()
                    elif change=='instruction':data['userInstruction']='post now'
                    elif change=='run':data['runId']='20261004T151954Z'
                    elif change=='video':data['videoSha256']='0'*64
                    elif change=='project':data['projectPath']=str(self.work/'remotion-auto-other')
                    elif change=='approval':data['approvalPath']=str(self.root/'state/owner-publication-approvals/other.json')
                    elif change=='fieldtype':data['requestedAt']=123
                    elif change=='extra':data['overrideMinimumGapForThisRun']=True
                    C.write(path,data)
                    if change=='permissions':path.chmod(0o666)
                before = path.read_bytes()
                self.assertEqual(C.publish()['status'], 'OWNER_REQUEST_HELD')
                self.assertEqual(path.read_bytes(), before);self.assert_unreserved(run)
                self.validator.assert_not_called()
                held = C.read(self.root/'state/owner-publication-request-held.json')
                self.assertEqual(held['requestPath'], str(path))
                self.assertEqual(C.publish()['status'], 'NOTHING_READY')

    def test_queued_owner_changed_approval_is_held_without_repeated_validation(self):
        run, _, approval, path = self.queued_record()
        data = C.read(approval);data['unexpected']='changed';C.write(approval,data)
        self.assertEqual(C.publish()['status'], 'OWNER_REQUEST_HELD')
        self.assertEqual(C.read(path)['status'], 'HELD');self.assert_unreserved(run)
        self.validator.assert_not_called()
        other, _, _ = self.record(status='READY')
        self.publisher.side_effect=lambda project,reserved:{'status':'PUBLISHED_VERIFIED',
            'sha256':reserved['videoSha256'],'facebook':'https://www.facebook.com/reel/offline-fixture/',
            'youtube':'https://www.youtube.com/shorts/offline-fixture'}
        with patch.object(C, 'due_slot', return_value='offline-next-slot'):
            result = C.publish()
        self.assertEqual(result['id'], other['id']);self.assertEqual(result['status'], 'PUBLISHED_VERIFIED')

    def test_queued_owner_gate_failure_preserves_hold_and_never_claims_listening(self):
        run, project, _, path = self.queued_record()
        review = (project/'qa/production-review.json').read_bytes()
        self.validator.side_effect=None
        self.validator.return_value={'status':'BLOCKED','blockedReasons':['New objective failure']}
        self.assertEqual(C.publish()['status'], 'OWNER_REQUEST_HELD')
        self.assertEqual(C.read(path)['status'], 'HELD')
        self.assertEqual((project/'qa/production-review.json').read_bytes(), review)
        self.assert_unreserved(run);self.assertEqual(self.validator.call_count,1)
        self.assertEqual(C.publish()['status'], 'NOTHING_READY')
        self.assertEqual(self.validator.call_count,1)

    def test_queued_owner_reservation_survives_crash_without_another_upload(self):
        run, _, _, path = self.queued_record()
        class SimulatedCrash(BaseException):pass
        def crash(project,reserved):
            self.published(project,reserved)
            raise SimulatedCrash('Offline crash after durable reservation')
        self.publisher.side_effect=crash
        with self.assertRaises(SimulatedCrash):C.publish()
        self.assertEqual(C.read(path)['status'], 'PENDING')
        result=C.publish()
        self.assertEqual(result['status'],'RESERVATION_REQUIRES_RECONCILIATION')
        self.assertEqual(C.read(path)['status'],'CONSUMED');self.publisher.assert_called_once()
        self.assertEqual(C.publish()['status'],'NOTHING_READY');self.publisher.assert_called_once()

    def test_queued_owner_uncertain_upload_consumed_once(self):
        run, _, _, path = self.queued_record()
        def failed(project,reserved):
            self.published(project,reserved)
            raise RuntimeError('Offline uncertain API result')
        self.publisher.side_effect=failed
        self.assertEqual(C.publish()['status'],'PUBLICATION_HELD')
        self.assertEqual(C.read(path)['status'],'CONSUMED')
        self.assertEqual(C.publish()['status'],'NOTHING_READY');self.publisher.assert_called_once()

    def test_consumed_owner_request_does_not_expire_or_upload_again(self):
        _, _, _, path = self.queued_record()
        self.assertEqual(C.publish()['status'],'PUBLISHED_VERIFIED')
        consumed=path.read_bytes();self.clock+=timedelta(hours=25)
        with patch.object(C,'_pending_story',return_value=None):
            self.assertEqual(C.publish()['status'],'NOTHING_READY')
        self.assertEqual(path.read_bytes(),consumed);self.publisher.assert_called_once()

    def test_queued_approval_changed_during_validation_never_reserves(self):
        run, _, approval, path = self.queued_record()
        def changed_gate(project,authorization,work,approved):
            data=C.read(approval);data['changedDuringValidation']=True;C.write(approval,data)
            return self.ready_gate(project,authorization,work,approved)
        self.validator.side_effect=changed_gate
        self.assertEqual(C.publish()['status'],'OWNER_REQUEST_HELD')
        self.assertEqual(C.read(path)['status'],'HELD');self.assert_unreserved(run)

    def test_queued_owner_busy_disabled_and_unsealed_hash_never_dispatch(self):
        run, _, _, path = self.queued_record();before=path.read_bytes()
        with C.lock('publisher') as acquired:
            self.assertTrue(acquired);self.assertEqual(C.publish()['status'],'ALREADY_RUNNING')
        self.cfg['enabled']=False;C.write(self.root/'config/settings.json',self.cfg)
        with self.assertRaises(AssertionError):C.publish()
        self.cfg['enabled']=True;C.write(self.root/'config/settings.json',self.cfg)
        self.assertEqual(path.read_bytes(),before)
        with patch.object(C,'QUEUED_OWNER_VIDEO_SHA',''):
            self.assertEqual(C.publish()['status'],'OWNER_REQUEST_HELD')
        self.assert_unreserved(run);self.validator.assert_not_called()


if __name__ == '__main__':
    unittest.main()
