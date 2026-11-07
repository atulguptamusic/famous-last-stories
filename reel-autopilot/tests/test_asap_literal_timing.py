"""Offline exact owner timing, retaining release gates and publication seals."""
import copy
import importlib.util
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'literal_asap_objective_fixture', BASE / 'tests/test_producer_objective_coordinator.py')
F = importlib.util.module_from_spec(spec)
spec.loader.exec_module(F)
C, P = F.C, F.P
INSTRUCTION = 'post asap man what the fuck'


class LiteralASAPTimingTests(unittest.TestCase):
    save_authority = F.ProducerObjectiveCoordinatorTests.save_authority
    prepare_fixture = F.ProducerObjectiveCoordinatorTests.prepare_fixture
    bind = F.ProducerObjectiveCoordinatorTests.bind
    gate = F.ProducerObjectiveCoordinatorTests.gate
    run_checks = F.ProducerObjectiveCoordinatorTests.run_checks
    timing_request = F.ProducerObjectiveCoordinatorTests.timing_request
    check_timing = F.ProducerObjectiveCoordinatorTests.check_timing

    def setUp(self):
        F.ProducerObjectiveCoordinatorTests.setUp(self)
        self.path, self.request = self.timing_request()
        self.request.update(userInstruction=INSTRUCTION, overrideMinimumGapForThisRun=False)
        C.write(self.path, self.request)

    def validate(self, request=None, run=None):
        return C.TIMING_AUTHORIZATION.validate(
            self.root, self.run if run is None else run,
            self.request if request is None else request, self.clock)

    def test_exact_quote_reaches_bound_publisher_approval_without_waivers(self):
        original_authority = (self.root / 'config/authorization.json').read_bytes()
        original_policy = Path(self.run['releaseReviewPolicy']['path']).read_bytes()
        self.run['immediatePublicationRequest'] = self.check_timing(self.path)
        self.assertEqual(self.run['immediatePublicationRequest']['userInstruction'], INSTRUCTION)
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
        self.assertNotIn('independentReviewStatus', approval)
        self.assertNotIn('spacingOverride', approval)
        self.assertEqual(approval['maximumNewUploadsPerPlatform'], 1)
        self.assertIs(approval['directFallbackAllowed'], False)
        self.assertEqual(provenance['requestSha256'], C.sha(self.path))
        inputs = P.read(folder / 'gate-inputs.json')
        self.assertEqual(inputs[str(self.path)], C.sha(self.path))
        self.assertEqual(inputs[str(self.project / 'qa/autopilot-gate.json')],
                         C.sha(self.project / 'qa/autopilot-gate.json'))
        self.assertEqual((self.root / 'config/authorization.json').read_bytes(), original_authority)
        self.assertEqual(Path(self.run['releaseReviewPolicy']['path']).read_bytes(), original_policy)

    def test_literal_timing_still_requires_fresh_complete_release_validation(self):
        validator = Mock(return_value=self.gate('BLOCKED'))
        def modules(name, path):
            if name == 'fls_immediate_assets':
                return P
            if name == 'fls_immediate_validation':
                return types.SimpleNamespace(validate=validator)
            raise AssertionError('Unexpected offline module')
        with patch.object(C, 'module', side_effect=modules), patch.object(C, 'worker') as worker, \
                self.assertRaisesRegex(AssertionError, 'Immediate release gate'):
            C._immediate_request(str(self.path), self.run)
        worker.assert_not_called()
        self.assertFalse((self.project / 'publish').exists())
        self.assertEqual(C.read(self.root / 'runs' / self.run['id'] / 'run.json')['status'], 'READY')

    def test_literal_timing_cannot_relabel_production_or_grant_gap_exception(self):
        for value in (True, None, 0, 'false'):
            with self.subTest(override=value), self.assertRaises(AssertionError):
                self.validate(request=dict(self.request, overrideMinimumGapForThisRun=value))
        request = copy.deepcopy(self.request)
        del request['overrideMinimumGapForThisRun']
        with self.assertRaises(AssertionError):
            self.validate(request=request)
        for value in ({}, {'id': 'different-production'}):
            with self.subTest(production=value), self.assertRaises(AssertionError):
                self.validate(request=dict(self.request, productionRequest=value))
        for key in ('immediateSpacingOverride', 'ownerPublication'):
            with self.subTest(exception=key), self.assertRaises(AssertionError):
                self.validate(run=dict(self.run, **{key: {'approved': True}}))

    def test_only_literal_owner_phrase_is_supported(self):
        for phrase in (INSTRUCTION + ' ', INSTRUCTION.upper(), 'post asap', ''):
            with self.subTest(phrase=phrase), self.assertRaises(AssertionError):
                self.validate(request=dict(self.request, userInstruction=phrase))


if __name__ == '__main__':
    unittest.main()
