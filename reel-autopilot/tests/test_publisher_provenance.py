"""Offline publication provenance and conservative copyright reporting tests.

Only pure publisher helpers are called; no accounts, credentials or APIs are used.
"""
import copy
import importlib.util
import unittest
from pathlib import Path


BASE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'publisher_provenance_under_test', BASE / 'scripts/publisher.py')
P = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(P)


class AttemptAuthorizationTests(unittest.TestCase):
    def approval(self, instruction='autonomous_post', **extra):
        value = {
            'instruction': instruction,
            'runId': '20261005T120000Z',
            'approvedSha256': 'a' * 64,
            'standingAuthorizationSha256': 'b' * 64,
            'originalInstruction': 'Create and publish approved reels',
        }
        value.update(extra)
        return value

    def result(self, approval):
        before = copy.deepcopy(approval)
        result = P.attempt_authorization(approval, 'c' * 64)
        self.assertEqual(approval, before, 'Provenance must not mutate approval')
        self.assertEqual(result['schemaVersion'], 1)
        self.assertEqual(result['runId'], approval['runId'])
        self.assertEqual(result['videoSha256'], approval['approvedSha256'])
        self.assertEqual(result['authorizationSha256'], 'c' * 64)
        self.assertEqual(result['standingAuthorizationSha256'], 'b' * 64)
        self.assertEqual(result['userInstruction'], approval['originalInstruction'])
        self.assertIsInstance(result['summary'], str)
        self.assertTrue(result['summary'])
        return result

    def timing(self, **extra):
        value = self.approval(
            'owner_timing_post', originalInstruction='post now',
            immediateRequest='/offline/immediate-publication-request.json',
            immediateRequestSha256='d' * 64,
            independentReviewStatus='PASS', qualityExceptionUsed=False)
        value.update(extra)
        return value

    def quality_exception(self, **extra):
        value = self.approval(
            'owner_approved_post', originalInstruction='post',
            ownerApproval='/offline/owner-publication-approval.json',
            ownerApprovalSha256='e' * 64,
            independentReviewStatus='BLOCKED', perceptualListeningClaimed=False)
        value.update(extra)
        return value

    def test_autonomous_publication_is_standing_authorization_without_preview_claim(self):
        result = self.result(self.approval())
        self.assertEqual(result['mode'], 'standing_autonomous')
        self.assertEqual(result['summary'],
                         'Standing owner authorization for autonomous publication')
        self.assertNotIn('preview', result['summary'].casefold())
        for key in ('approvalPath', 'approvalSha256', 'requestPath', 'requestSha256',
                    'independentReviewStatus', 'perceptualListeningClaimed'):
            self.assertNotIn(key, result)

    def test_owner_timing_preserves_passed_review_without_quality_exception(self):
        approval = self.timing()
        result = self.result(approval)
        self.assertEqual(result['mode'], 'explicit_owner_timing')
        self.assertEqual(result['requestPath'], approval['immediateRequest'])
        self.assertEqual(result['requestSha256'], approval['immediateRequestSha256'])
        self.assertEqual(result['independentReviewStatus'], 'PASS')
        self.assertIs(result['qualityExceptionUsed'], False)
        self.assertNotIn('approvalPath', result)
        self.assertNotIn('perceptualListeningClaimed', result)

    def test_owner_exception_preserves_blocked_review_without_listening_claim(self):
        approval = self.quality_exception()
        result = self.result(approval)
        self.assertEqual(result['mode'], 'explicit_owner_quality_exception')
        self.assertEqual(result['approvalPath'], approval['ownerApproval'])
        self.assertEqual(result['approvalSha256'], approval['ownerApprovalSha256'])
        self.assertEqual(result['independentReviewStatus'], 'BLOCKED')
        self.assertIs(result['perceptualListeningClaimed'], False)
        self.assertNotIn('requestPath', result)

    def test_timing_requires_request_hash_passed_review_and_explicit_false_exception(self):
        invalid = {
            'immediateRequest': (None, ''),
            'immediateRequestSha256': (None, ''),
            'independentReviewStatus': (None, 'BLOCKED'),
            'qualityExceptionUsed': (None, True, 0, 'false'),
        }
        for key, values in invalid.items():
            for value in values:
                with self.subTest(key=key, value=value):
                    approval = self.timing(**{key: value})
                    with self.assertRaises(AssertionError):
                        P.attempt_authorization(approval, 'c' * 64)
            with self.subTest(missing=key):
                approval = self.timing()
                approval.pop(key)
                with self.assertRaises(AssertionError):
                    P.attempt_authorization(approval, 'c' * 64)

    def test_quality_exception_requires_approval_hash_blocked_review_and_no_listening(self):
        invalid = {
            'ownerApproval': (None, ''),
            'ownerApprovalSha256': (None, ''),
            'independentReviewStatus': (None, 'PASS'),
            'perceptualListeningClaimed': (None, True, 0, 'false'),
        }
        for key, values in invalid.items():
            for value in values:
                with self.subTest(key=key, value=value):
                    approval = self.quality_exception(**{key: value})
                    with self.assertRaises(AssertionError):
                        P.attempt_authorization(approval, 'c' * 64)
            with self.subTest(missing=key):
                approval = self.quality_exception()
                approval.pop(key)
                with self.assertRaises(AssertionError):
                    P.attempt_authorization(approval, 'c' * 64)

    def test_conflicting_instruction_modes_are_rejected(self):
        conflicting = (
            self.approval(ownerApproval='/offline/owner.json'),
            self.approval(immediateRequest='/offline/timing.json'),
            self.timing(ownerApproval='/offline/owner.json'),
            self.quality_exception(immediateRequest='/offline/timing.json'),
        )
        for approval in conflicting:
            with self.subTest(instruction=approval['instruction'], approval=approval):
                with self.assertRaises(AssertionError):
                    P.attempt_authorization(approval, 'c' * 64)

    def test_unknown_or_missing_instruction_is_rejected(self):
        for instruction in (None, '', 'post', 'owner_preview_post'):
            with self.subTest(instruction=instruction):
                with self.assertRaises(AssertionError):
                    P.attempt_authorization(self.approval(instruction), 'c' * 64)
        approval = self.approval()
        approval.pop('instruction')
        with self.assertRaises(AssertionError):
            P.attempt_authorization(approval, 'c' * 64)


class FacebookCopyrightStateTests(unittest.TestCase):
    def check(self, status, phase='unknown', matches=None, result='UNKNOWN'):
        before = copy.deepcopy(status)
        actual = P.facebook_copyright_state(status)
        self.assertEqual(actual,
                         {'status': phase, 'matchesFound': matches, 'result': result})
        self.assertIs(actual['matchesFound'], matches)
        self.assertEqual(status, before, 'Copyright reporting must not mutate API data')

    def test_absent_copyright_evidence_is_unknown(self):
        for status in ({}, {'copyright_check_status': {}}, None, [], 'complete'):
            with self.subTest(status=status):
                self.check(status)

    def test_in_progress_false_or_missing_matches_are_not_a_clean_result(self):
        for phase in ('in_progress', 'pending', 'processing'):
            for matches in (None, False):
                with self.subTest(phase=phase, matches=matches):
                    self.check({'copyright_check_status':
                                {'status': phase, 'matches_found': matches}},
                               phase=phase, matches=matches)

    def test_complete_false_is_the_only_no_matches_result(self):
        self.check({'copyright_check_status':
                    {'status': 'complete', 'matches_found': False}},
                   phase='complete', matches=False, result='NO_MATCHES_REPORTED')
        self.check({'copyright_check_status': {'status': 'complete'}},
                   phase='complete')
        self.check({'copyright_check_status': {'matches_found': False}},
                   matches=False)

    def test_true_matches_are_reported_even_before_completion(self):
        for phase in ('complete', 'in_progress', None):
            with self.subTest(phase=phase):
                self.check({'copyright_check_status':
                            {'status': phase, 'matches_found': True}},
                           phase=phase or 'unknown', matches=True,
                           result='MATCHES_REPORTED')

    def test_invalid_copyright_container_is_unknown(self):
        for value in (None, [], 'complete', False, 1):
            with self.subTest(value=value):
                self.check({'copyright_check_status': value})

    def test_non_boolean_matches_never_imply_clean_or_matched_result(self):
        for value in (None, 0, 1, 'false', 'true', [], {}):
            with self.subTest(value=value):
                self.check({'copyright_check_status':
                            {'status': 'complete', 'matches_found': value}},
                           phase='complete')

    def test_non_string_phase_is_unknown_even_with_false_matches(self):
        for value in (None, False, 1, [], {}):
            with self.subTest(value=value):
                self.check({'copyright_check_status':
                            {'status': value, 'matches_found': False}},
                           matches=False)


if __name__ == '__main__':
    unittest.main()
