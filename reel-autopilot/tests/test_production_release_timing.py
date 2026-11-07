"""Offline release timing for one completed, explicitly requested production.

The coordinator and publisher are real; the existing fixture isolates the
validator, subprocesses, and all publication API actions in a temporary root.
"""
import copy
import importlib.util
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'production_release_immediate_fixture', BASE / 'tests/test_immediate_publication.py')
F = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = F
spec.loader.exec_module(F)
C, P = F.C, F.P
INSTRUCTION = 'Make next release viral properly and release'


class ProductionReleaseTimingTests(unittest.TestCase):
    module = F.ImmediatePublicationTests.module
    saved = F.ImmediatePublicationTests.saved
    recover = F.ImmediatePublicationTests.recover
    write_request = F.ImmediatePublicationTests.write_request
    post = F.ImmediatePublicationTests.post
    assert_unpublished = F.ImmediatePublicationTests.assert_unpublished
    publisher_fixture = F.ImmediatePublicationTests.publisher_fixture
    recent_publication = F.ImmediatePublicationTests.recent_publication

    def setUp(self):
        F.ImmediatePublicationTests.setUp(self)
        self.brief = self.root / 'requests/next-release.md'
        self.brief.parent.mkdir()
        self.brief.write_text('One original Eddie Van Halen story, with verified sources.\n')
        self.brief.chmod(0o600)
        self.production = {
            'id': 'next-release-offline', 'artist': 'Eddie Van Halen',
            'briefPath': str(self.brief), 'briefSha256': C.sha(self.brief),
            'requestedAt': (self.clock - timedelta(minutes=45)).isoformat(),
            'exactUserInstruction': INSTRUCTION, 'runId': self.run_id,
            'reservedAt': (self.clock - timedelta(minutes=44)).isoformat(),
        }
        run = self.saved()
        run.update(productionRequest=copy.deepcopy(self.production),
                   createdAt=self.production['reservedAt'])
        C.put(run)
        self.queue_path = self.root / 'state/user-production-requests.json'
        self.queue = {'schemaVersion': 1, 'requests': [dict(
            self.production, status='COMPLETED_READY',
            finishedAt=(self.clock - timedelta(minutes=5)).isoformat())]}
        self.write_queue()
        self.request.update(userInstruction=INSTRUCTION,
                            requestedAt=self.clock.isoformat(),
                            overrideMinimumGapForThisRun=False,
                            productionRequest=copy.deepcopy(self.production))
        self.write_request()
        fixture = self

        class FrozenDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                return fixture.clock.astimezone(tz) if tz else fixture.clock.replace(tzinfo=None)

        clock = patch.object(P, 'datetime', FrozenDateTime)
        clock.start()
        self.addCleanup(clock.stop)
        action = patch.object(P, 'action', self.action)
        action.start()
        self.addCleanup(action.stop)

    def write_queue(self, queue=None):
        C.write(self.queue_path, self.queue if queue is None else queue)
        self.queue_path.chmod(0o600)

    def validate(self, run=None, request=None):
        return C.TIMING_AUTHORIZATION.validate(
            self.root, self.saved() if run is None else run,
            self.request if request is None else request, self.clock)

    def assert_no_api(self):
        self.action.assert_not_called()
        self.publish_project.assert_not_called()
        self.subprocess.assert_not_called()

    def test_shared_helper_seals_only_the_exact_bound_production_and_brief(self):
        before = self.queue_path.read_bytes()
        self.assertEqual(self.validate(), {
            'productionRequest': self.production,
            'evidenceSha256': {str(self.brief): C.sha(self.brief)},
        })
        self.assertEqual(self.queue_path.read_bytes(), before)
        self.assert_no_api()

    def test_post_now_remains_legacy_without_a_production_binding(self):
        self.queue_path.unlink()
        self.brief.unlink()
        self.assertIsNone(self.validate(run={'id': self.run_id}, request={'userInstruction': 'post now'}))
        self.assert_no_api()

    def test_same_run_immediate_release_preserves_exact_quote_and_ordinary_spacing(self):
        original_queue = self.queue_path.read_bytes()
        result = self.post()
        self.assertEqual(result['status'], 'PUBLISHED_VERIFIED')
        self.assertEqual(result['id'], self.run_id)
        timing = self.saved()['immediatePublicationRequest']
        self.assertEqual(timing['userInstruction'], INSTRUCTION)
        self.assertEqual(timing['productionRequest'], self.production)
        self.assertEqual(timing['evidenceSha256'], {str(self.brief): C.sha(self.brief)})
        self.assertIs(timing['overrideMinimumGapForThisRun'], False)
        self.assertNotIn('immediateSpacingOverride', self.saved())
        self.assertEqual(self.queue_path.read_bytes(), original_queue)
        self.assertEqual(self.post()['status'], 'NOTHING_READY')
        self.publish_project.assert_called_once()
        self.action.assert_not_called()
        self.subprocess.assert_not_called()

    def test_ordinary_gap_still_holds_the_same_ready_run(self):
        self.recent_publication()
        result = self.post()
        self.assertEqual(result['status'], 'WAITING_FOR_GAP')
        self.assertEqual(result['nextEligibleAt'], (self.clock + timedelta(minutes=75)).isoformat())
        self.assert_unpublished()

    def test_pending_reserved_and_blocked_production_requests_cannot_release(self):
        for status in ('PENDING', 'RESERVED', 'BLOCKED'):
            with self.subTest(status=status):
                queue = copy.deepcopy(self.queue)
                queue['requests'][0]['status'] = status
                self.write_queue(queue)
                with self.assertRaises(AssertionError):
                    self.post()
                self.assert_unpublished()
        self.write_queue()

    def test_every_production_binding_field_must_match_request_run_and_queue(self):
        for location in ('timing', 'run', 'queue'):
            for key in self.production:
                with self.subTest(location=location, field=key):
                    request = copy.deepcopy(self.request)
                    run = self.saved()
                    queue = copy.deepcopy(self.queue)
                    binding = {'timing': request['productionRequest'],
                               'run': run['productionRequest'],
                               'queue': queue['requests'][0]}[location]
                    binding[key] += '-changed'
                    self.write_queue(queue)
                    with self.assertRaises((AssertionError, ValueError)):
                        self.validate(run, request)
                    self.assert_no_api()
        self.write_queue()

    def test_missing_extra_or_non_mapping_timing_binding_is_rejected(self):
        for value in (None, [], {}, dict(self.production, extra='unapproved')):
            with self.subTest(value=value):
                request = dict(self.request, productionRequest=value)
                with self.assertRaises(AssertionError):
                    self.validate(request=request)
        for key in self.production:
            with self.subTest(missing=key):
                request = copy.deepcopy(self.request)
                del request['productionRequest'][key]
                with self.assertRaises(AssertionError):
                    self.validate(request=request)
        self.assert_no_api()

    def test_absent_duplicate_and_unsafe_queue_are_rejected(self):
        for requests in ([], self.queue['requests'] * 2):
            with self.subTest(requests=len(requests)):
                self.write_queue(dict(self.queue, requests=requests))
                with self.assertRaises(AssertionError):
                    self.validate()
        self.write_queue()
        self.queue_path.chmod(0o666)
        with self.assertRaises(AssertionError):
            self.validate()
        self.assert_no_api()

    def test_modified_or_unprotected_approved_brief_cannot_release(self):
        original = self.brief.read_bytes()
        self.brief.write_bytes(original + b'Changed after review.\n')
        with self.assertRaises(AssertionError):
            self.post()
        self.assert_unpublished()
        self.brief.write_bytes(original)
        self.brief.chmod(0o666)
        with self.assertRaises(AssertionError):
            self.post()
        self.assert_unpublished()

    def test_queue_and_brief_reject_symlinks_and_multiple_hardlinks(self):
        for artifact in (self.queue_path, self.brief):
            with self.subTest(artifact=artifact.name):
                alias = artifact.with_name(artifact.name + '.alias')
                alias.hardlink_to(artifact)
                with self.assertRaises(AssertionError):
                    self.validate()
                alias.unlink()
                artifact.rename(alias)
                artifact.symlink_to(alias)
                with self.assertRaises(AssertionError):
                    self.validate()
                artifact.unlink()
                alias.rename(artifact)
        self.assert_no_api()

    def test_creation_release_cannot_inherit_quality_or_spacing_exceptions(self):
        for key in ('ownerPublication', 'immediateSpacingOverride'):
            with self.subTest(exception=key):
                run = self.saved()
                run[key] = {'approved': True}
                with self.assertRaises(AssertionError):
                    self.validate(run=run)
        self.assert_no_api()

    def test_wrong_exact_instruction_and_non_false_gap_override_are_rejected(self):
        for instruction in ('Make next release viral properly', INSTRUCTION + ' ', INSTRUCTION.lower(), '', 'post now'):
            with self.subTest(instruction=instruction):
                self.write_request(userInstruction=instruction)
                with self.assertRaises(AssertionError):
                    self.post()
                self.assert_unpublished()
        for override in (True, 'false', 'true', 0, None):
            with self.subTest(override=override):
                self.write_request(overrideMinimumGapForThisRun=override)
                with self.assertRaises(AssertionError):
                    self.post()
                self.assert_unpublished()
        request = copy.deepcopy(self.request)
        del request['overrideMinimumGapForThisRun']
        C.write(self.request_path, request)
        with self.assertRaises(AssertionError):
            self.post()
        self.assert_unpublished()

    def test_fresh_ready_timing_preserves_the_older_original_production_request(self):
        original = (self.clock - timedelta(minutes=90)).isoformat()
        production = dict(self.production, requestedAt=original)
        run = self.saved()
        run['productionRequest'] = production
        C.put(run)
        self.queue['requests'][0].update(production)
        self.write_queue()
        self.request['productionRequest'] = production
        self.write_request()
        self.assertEqual(self.post()['status'], 'PUBLISHED_VERIFIED')
        timing = self.saved()['immediatePublicationRequest']
        self.assertEqual(timing['requestedAt'], self.clock.isoformat())
        self.assertEqual(timing['productionRequest']['requestedAt'], original)
        self.assertEqual(self.saved()['productionRequest']['requestedAt'], original)
        self.assertEqual(C.read(self.queue_path)['requests'][0]['requestedAt'], original)
        self.publish_project.assert_called_once()
        self.action.assert_not_called()
        self.subprocess.assert_not_called()

    def test_timing_materialization_requires_timezone_and_completion_before_now(self):
        for requested in ((self.clock - timedelta(minutes=6)).isoformat(),
                          (self.clock + timedelta(seconds=1)).isoformat(),
                          self.clock.replace(tzinfo=None).isoformat()):
            with self.subTest(requestedAt=requested):
                self.write_request(requestedAt=requested)
                with self.assertRaises((AssertionError, ValueError)):
                    self.post()
                self.assert_unpublished()

    def test_shared_helper_rejects_expired_or_unbounded_timing_registration(self):
        for expires in (self.clock.isoformat(),
                        (self.clock - timedelta(seconds=1)).isoformat(),
                        (self.clock + timedelta(hours=2, seconds=1)).isoformat(),
                        (self.clock + timedelta(hours=1)).replace(tzinfo=None).isoformat()):
            with self.subTest(expiresAt=expires):
                with self.assertRaises(AssertionError):
                    self.validate(request=dict(self.request, expiresAt=expires))
        self.assert_no_api()

    def test_production_timestamps_require_timezone_and_chronological_order(self):
        for key, value in (
            ('requestedAt', self.clock.replace(tzinfo=None).isoformat()),
            ('reservedAt', self.clock.replace(tzinfo=None).isoformat()),
            ('reservedAt', (self.clock - timedelta(hours=1)).isoformat()),
            ('requestedAt', (self.clock + timedelta(minutes=1)).isoformat()),
            ('reservedAt', (self.clock + timedelta(minutes=1)).isoformat()),
        ):
            with self.subTest(field=key, value=value):
                run = self.saved()
                request = copy.deepcopy(self.request)
                queue = copy.deepcopy(self.queue)
                for binding in (run['productionRequest'], request['productionRequest'], queue['requests'][0]):
                    binding[key] = value
                self.write_queue(queue)
                with self.assertRaises((AssertionError, ValueError)):
                    self.validate(run, request)
        for finished in (None, self.clock.replace(tzinfo=None).isoformat(),
                         (self.clock - timedelta(hours=1)).isoformat(),
                         (self.clock + timedelta(minutes=1)).isoformat()):
            with self.subTest(finishedAt=finished):
                queue = copy.deepcopy(self.queue)
                queue['requests'][0]['finishedAt'] = finished
                self.write_queue(queue)
                with self.assertRaises((AssertionError, ValueError)):
                    self.validate()
        self.assert_no_api()

    def test_publisher_approval_keeps_exact_quote_and_hash_seals_production_brief(self):
        run = self.publisher_fixture()
        folder = P.prepare(self.project, run)
        approval = C.read(folder / 'authorization.json')
        self.assertEqual(approval['instruction'], 'owner_timing_post')
        self.assertEqual(approval['originalInstruction'], INSTRUCTION)
        self.assertEqual(approval['productionRequest'], self.production)
        self.assertIs(approval['overrideMinimumGapForThisRun'], False)
        self.assertFalse(approval['qualityExceptionUsed'])
        self.assertEqual(approval['independentReviewStatus'], 'PASS')
        self.assertEqual(approval['maximumNewUploadsPerPlatform'], 1)
        self.assertFalse(approval['directFallbackAllowed'])
        attempt = P.attempt_authorization(approval, C.sha(folder / 'authorization.json'))
        self.assertEqual(attempt['mode'], 'explicit_owner_timing')
        self.assertEqual(attempt['userInstruction'], INSTRUCTION)
        self.assertIs(attempt['qualityExceptionUsed'], False)
        self.assertEqual(attempt['requestSha256'], C.sha(self.request_path))
        evidence = C.read(folder / 'gate-inputs.json')
        self.assertEqual(evidence[str(self.brief)], self.production['briefSha256'])
        self.assertEqual(evidence[str(self.request_path)], C.sha(self.request_path))
        self.assert_no_api()

    def test_publisher_rechecks_queue_after_timing_reservation(self):
        run = self.publisher_fixture()
        queue = copy.deepcopy(self.queue)
        queue['requests'][0]['status'] = 'BLOCKED'
        self.write_queue(queue)
        with self.assertRaises(AssertionError):
            P.prepare(self.project, run)
        self.assertFalse((self.project / 'publish/authorization.json').exists())
        self.assert_no_api()

    def test_publisher_rechecks_brief_after_timing_reservation(self):
        run = self.publisher_fixture()
        self.brief.write_text('Changed production brief after reservation.\n')
        with self.assertRaises(AssertionError):
            P.prepare(self.project, run)
        self.assertFalse((self.project / 'publish/authorization.json').exists())
        self.assert_no_api()

    def test_publisher_rechecks_expiry_after_timing_reservation(self):
        run = self.publisher_fixture()
        original = self.request_path.read_bytes()
        self.clock = datetime.fromisoformat(self.request['expiresAt'])
        with self.assertRaises(AssertionError):
            P.prepare(self.project, run)
        self.assertEqual(self.request_path.read_bytes(), original)
        self.assertFalse((self.project / 'publish/authorization.json').exists())
        self.assert_no_api()

    def test_final_receipt_preserves_exact_quote_without_quality_or_spacing_exception(self):
        final_spec = importlib.util.spec_from_file_location(
            'production_release_finalization_fixture', BASE / 'tests/test_publisher_finalization.py')
        final_fixture = importlib.util.module_from_spec(final_spec)
        final_spec.loader.exec_module(final_fixture)
        fixture = final_fixture.PublisherFinalizationTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.run['immediatePublicationRequest'] = {
            'userInstruction': INSTRUCTION,
            'path': str(fixture.root / 'state/immediate-publication-requests' / (fixture.run['id'] + '.json')),
            'sha256': 'a' * 64,
            'overrideMinimumGapForThisRun': False,
        }
        final = fixture.finalize()
        approval = final['releaseApproval']
        self.assertEqual(approval['mode'], 'explicit_owner_timing')
        self.assertEqual(approval['userInstruction'], INSTRUCTION)
        self.assertEqual(approval['independentReviewStatus'], 'PASS')
        self.assertIs(approval['qualityExceptionUsed'], False)
        self.assertIs(approval['overrideMinimumGapForThisRun'], False)
        self.assertNotIn('spacingOverride', approval)
        self.assertEqual(fixture.actions, ['verify', 'metadata', 'covers'])
        self.assertEqual(C.read(fixture.publish / 'final-receipt.json'), final)
        self.assert_no_api()

    def test_reserved_continuation_rechecks_same_production_and_brief(self):
        run = self.publisher_fixture()
        folder = P.prepare(self.project, run)
        approval = C.read(folder / 'authorization.json')
        run.update(status='PUBLICATION_HELD', publishStartedAt=self.clock.isoformat())
        binding = C._reserved_timing_request(run, approval)
        self.assertEqual(binding['sha256'], C.sha(self.request_path))
        self.assertIs(binding['overrideMinimumGapForThisRun'], False)
        self.queue['requests'][0]['status'] = 'RESERVED'
        self.write_queue()
        with self.assertRaises(AssertionError):
            C._reserved_timing_request(run, approval)
        self.assert_no_api()


if __name__ == '__main__':
    unittest.main()
