"""Offline exact release intent retains independent review and publication gates."""
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch


BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'release_it_immediate_fixture', BASE / 'tests/test_immediate_publication.py')
F = importlib.util.module_from_spec(spec)
spec.loader.exec_module(F)
C, P = F.C, F.P
INSTRUCTION = 'post new finish and post'


class FinishAndPostLiteralTimingTests(unittest.TestCase):
    module = F.ImmediatePublicationTests.module
    saved = F.ImmediatePublicationTests.saved
    recover = F.ImmediatePublicationTests.recover
    write_request = F.ImmediatePublicationTests.write_request
    post = F.ImmediatePublicationTests.post
    assert_unpublished = F.ImmediatePublicationTests.assert_unpublished
    recent_publication = F.ImmediatePublicationTests.recent_publication

    def setUp(self):
        F.ImmediatePublicationTests.setUp(self)
        self.request.update(userInstruction=INSTRUCTION,
                            overrideMinimumGapForThisRun=False)
        self.write_request()

    def validate(self, request=None, run=None):
        return C.TIMING_AUTHORIZATION.validate(
            self.root, self.run if run is None else run,
            self.request if request is None else request, self.clock)

    def test_exact_literal_is_preserved_in_bound_timing_request(self):
        result = C._immediate_request(self.request_path, self.saved())
        self.assertEqual(result['userInstruction'], INSTRUCTION)
        self.assertIs(result['overrideMinimumGapForThisRun'], False)
        self.assertEqual(result['sha256'], C.sha(self.request_path))
        self.assertEqual(result['currentGate']['status'], 'READY_TO_PUBLISH')

    def test_only_the_exact_literal_is_supported(self):
        for phrase in ('Post new finish and post', 'post new finish and post ', ' post new finish and post',
                       'post new finish and post now', 'POST NEW FINISH AND POST', 'finish', ''):
            with self.subTest(phrase=phrase), self.assertRaises(AssertionError):
                self.validate(request=dict(self.request, userInstruction=phrase))

    def test_minimum_gap_override_must_be_explicitly_false(self):
        for value in (True, None, 0, 1, 'false'):
            with self.subTest(value=value), self.assertRaises(AssertionError):
                self.validate(request=dict(
                    self.request, overrideMinimumGapForThisRun=value))
        request = dict(self.request)
        del request['overrideMinimumGapForThisRun']
        with self.assertRaises(AssertionError):
            self.validate(request=request)

    def test_owner_quality_and_spacing_exceptions_are_rejected(self):
        for field in ('immediateSpacingOverride', 'ownerPublication'):
            with self.subTest(field=field), self.assertRaises(AssertionError):
                self.validate(run=dict(self.run, **{field: {'approved': True}}))

    def test_production_requests_cannot_be_relabelled(self):
        for binding in (None, {}, {'id': 'another-production'}):
            with self.subTest(binding=binding), self.assertRaises(AssertionError):
                self.validate(request=dict(self.request, productionRequest=binding))

    def test_existing_minimum_gap_and_daily_limit_still_hold(self):
        F.ImmediatePublicationTests.test_daily_limit_gap_and_cooldown_keep_reel_ready(self)

    def test_failed_independent_review_remains_held(self):
        F.ImmediatePublicationTests.test_blocked_independent_review_is_not_waived_by_timing_request(self)

    def test_exact_artifact_changes_are_rejected(self):
        F.ImmediatePublicationTests.test_changed_exact_artifacts_rejected(self)

    def test_request_expiry_and_protection_still_apply(self):
        F.ImmediatePublicationTests.test_expired_future_naive_and_unbounded_requests_rejected(self)

    def test_existing_upload_attempt_receipt_forbids_reupload(self):
        F.ImmediatePublicationTests.test_existing_upload_attempt_receipt_and_final_receipt_rejected(self)

    def test_repeated_release_does_not_reupload(self):
        F.ImmediatePublicationTests.test_repeated_post_never_reuploads(self)

    def test_publisher_preserves_review_seal_us_route_and_one_upload(self):
        C.write(self.project / 'output/post-draft.json', {
            'title': 'Offline exact title', 'youtubeTitle': 'Offline exact title',
            'youtubeDescription': 'Offline source-backed description',
            'facebookDescription': 'Offline source-backed description',
            'tags': ['Beatles']})
        delivery = C.read(self.project / 'delivery.json')
        delivery['compositionId'] = 'Fixture'
        C.write(self.project / 'delivery.json', delivery)
        C.write(self.project / 'qa/cover-selection.json', {'selectedFrameSeconds': 0})
        C.write(self.project / 'research/autopilot-topic.json', {'artist': 'The Beatles'})
        (self.project / 'scripts').mkdir(exist_ok=True)
        gate = C.read(self.project / 'qa/autopilot-gate.json')
        gate['evidenceSha256'].update({
            str(self.project / name): C.sha(self.project / name)
            for name in ('delivery.json', 'output/post-draft.json',
                         'qa/production-review.json')})
        C.write(self.project / 'qa/autopilot-gate.json', gate)
        self.request.update(
            deliverySha256=C.sha(self.project / 'delivery.json'),
            postDraftSha256=C.sha(self.project / 'output/post-draft.json'))
        self.write_request()
        current = self.saved()
        current['immediatePublicationRequest'] = C._immediate_request(
            self.request_path, current)
        authority = (self.root / 'config/authorization.json').read_bytes()
        review = (self.project / 'qa/production-review.json').read_bytes()
        with patch.object(P, '_publisher_scripts', return_value={}), \
                patch.object(P, 'action') as api:
            folder = P.prepare(self.project, current)
        api.assert_not_called()
        approval = P.read(folder / 'authorization.json')
        provenance = P.attempt_authorization(approval, P.sha(folder / 'authorization.json'))
        inputs = P.read(folder / 'gate-inputs.json')
        self.assertEqual(approval['originalInstruction'], INSTRUCTION)
        self.assertEqual(provenance['userInstruction'], INSTRUCTION)
        self.assertIs(approval['qualityExceptionUsed'], False)
        self.assertIs(approval['overrideMinimumGapForThisRun'], False)
        self.assertEqual(approval['requiredUploadCountry'], 'US')
        self.assertIs(approval['directFallbackAllowed'], False)
        self.assertEqual(approval['maximumNewUploadsPerPlatform'], 1)
        self.assertEqual(inputs[str(self.request_path)], C.sha(self.request_path))
        self.assertEqual(inputs[str(self.project / 'qa/production-review.json')],
                         C.sha(self.project / 'qa/production-review.json'))
        self.assertEqual((self.root / 'config/authorization.json').read_bytes(), authority)
        self.assertEqual((self.project / 'qa/production-review.json').read_bytes(), review)


if __name__ == '__main__':
    unittest.main()
