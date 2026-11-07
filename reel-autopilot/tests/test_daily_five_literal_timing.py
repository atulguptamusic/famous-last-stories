"""Offline exact daily-five timing preserves ordinary release authority."""
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch


BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'daily_five_literal_timing_fixture', BASE / 'tests/test_asap_literal_timing.py')
F = importlib.util.module_from_spec(spec)
spec.loader.exec_module(F)
C, P = F.C, F.P
INSTRUCTION = 'why are you not posting man i need 5 daily'


class DailyFiveLiteralTimingTests(unittest.TestCase):
    save_authority = F.LiteralASAPTimingTests.save_authority
    prepare_fixture = F.LiteralASAPTimingTests.prepare_fixture
    bind = F.LiteralASAPTimingTests.bind
    gate = F.LiteralASAPTimingTests.gate
    run_checks = F.LiteralASAPTimingTests.run_checks
    timing_request = F.LiteralASAPTimingTests.timing_request
    check_timing = F.LiteralASAPTimingTests.check_timing
    validate = F.LiteralASAPTimingTests.validate

    def setUp(self):
        F.LiteralASAPTimingTests.setUp(self)
        self.request['userInstruction'] = INSTRUCTION
        C.write(self.path, self.request)

    def test_exact_quote_reaches_publisher_without_changing_daily_or_review_authority(self):
        authority_path = self.root / 'config/authorization.json'
        policy_path = Path(self.run['releaseReviewPolicy']['path'])
        authority_before, policy_before = authority_path.read_bytes(), policy_path.read_bytes()
        self.run['immediatePublicationRequest'] = self.check_timing(self.path)
        with patch.object(P, '_publisher_scripts', return_value={}), patch.object(P, 'action') as api:
            folder = P.prepare(self.project, self.run)
        api.assert_not_called()
        approval = P.read(folder / 'authorization.json')
        provenance = P.attempt_authorization(approval, P.sha(folder / 'authorization.json'))
        self.assertEqual(approval['originalInstruction'], INSTRUCTION)
        self.assertEqual(provenance['userInstruction'], INSTRUCTION)
        self.assertEqual(provenance['mode'], 'explicit_owner_timing_producer_objective')
        self.assertIs(approval['overrideMinimumGapForThisRun'], False)
        self.assertIs(approval['qualityExceptionUsed'], False)
        self.assertNotIn('spacingOverride', approval)
        self.assertNotIn('productionRequest', approval)
        self.assertEqual(approval['maximumNewUploadsPerPlatform'], 1)
        self.assertIs(approval['directFallbackAllowed'], False)
        self.assertEqual(P.read(folder / 'gate-inputs.json')[str(self.path)], C.sha(self.path))
        self.assertEqual(authority_path.read_bytes(), authority_before)
        self.assertEqual(policy_path.read_bytes(), policy_before)
        for phrase in (INSTRUCTION + ' ', INSTRUCTION.upper(), 'i need 5 daily'):
            with self.subTest(phrase=phrase), self.assertRaises(AssertionError):
                self.validate(request=dict(self.request, userInstruction=phrase))

    def test_gap_override_must_be_explicitly_false(self):
        for value in (True, None, 0, 1, 'false'):
            with self.subTest(override=value), self.assertRaises(AssertionError):
                self.validate(request=dict(self.request, overrideMinimumGapForThisRun=value))
        request = dict(self.request)
        del request['overrideMinimumGapForThisRun']
        with self.assertRaises(AssertionError):
            self.validate(request=request)

    def test_cannot_relabel_a_production_request(self):
        for binding in (None, {}, {'id': 'another-production'}):
            with self.subTest(binding=binding), self.assertRaises(AssertionError):
                self.validate(request=dict(self.request, productionRequest=binding))

    def test_cannot_inherit_owner_quality_or_spacing_exceptions(self):
        for key in ('ownerPublication', 'immediateSpacingOverride'):
            with self.subTest(exception=key), self.assertRaises(AssertionError):
                self.validate(run=dict(self.run, **{key: {'approved': True}}))


if __name__ == '__main__':
    unittest.main()
