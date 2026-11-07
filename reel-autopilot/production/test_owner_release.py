"""Owner-release contract tests; synthetic local files, no API or publishing."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import unittest

import test_validate as fixtures
from validate import (OWNER_ACCOUNT_SCOPE, OWNER_AUDIO_PERCEPTION_ISSUES,
                      OWNER_THREAD, digest, validate, validate_owner_release)


class OwnerReleaseTests(unittest.TestCase):
    # Reuse only fixture construction/helpers, not the default gate test cases.
    file = fixtures.ContractTests.file
    save = fixtures.ContractTests.save
    edit = fixtures.ContractTests.edit
    sha = fixtures.ContractTests.sha

    def setUp(self):
        fixtures.ContractTests.setUp(self)
        self.rid = '20261003T204055Z'
        self.auth.write_text(json.dumps({**json.loads(self.auth.read_text()),
            **OWNER_ACCOUNT_SCOPE, 'requiredExitIp': '23.27.60.34'}))
        self.edit('delivery.json', lambda d: d.update(status='BLOCKED'))
        self.edit('qa/production-review.json', lambda d: d.update(
            status='BLOCKED', reviewer={'role': 'independent_codex_reviewer',
                                       'runId': self.rid + '-independent-review'},
            unresolvedIssues=list(OWNER_AUDIO_PERCEPTION_ISSUES)))
        self.run_path = self.w / 'reel-autopilot/runs' / self.rid / 'run.json'
        self.run_path.parent.mkdir(parents=True)
        self.run_path.write_text(json.dumps({'id': self.rid, 'status': 'BLOCKED',
            'projectPath': str(self.p), 'videoSha256': self.sha('output/reel.mp4'),
            'producerPhaseActive': False}))
        self.approval_path = self.w / 'reel-autopilot/state/owner-publication-approvals' / (self.rid + '.json')
        self.approval_path.parent.mkdir(parents=True)
        self.approval = {
            'schemaVersion': 1, 'authorized': True,
            'kind': 'owner_directed_audio_hold_release', 'runId': self.rid,
            'projectPath': str(self.p), 'authorizedAt': self.now.isoformat(),
            'authorizedBy': OWNER_THREAD, 'userInstruction': 'post it na',
            'publishNow': True, 'platforms': ['facebook', 'youtube'],
            'facebookStories': True, 'maximumNewUploadsPerPlatform': 1,
            'modifyExistingUploads': False, 'videoSha256': self.sha('output/reel.mp4'),
            'coverSha256': self.sha('output/cover.jpg'), 'deliverySha256': self.sha('delivery.json'),
            'postDraftSha256': self.sha('output/post-draft.json'),
            'independentReviewSha256': self.sha('qa/production-review.json'),
            'standingAuthorizationSha256': digest(self.auth),
            'acceptedUnresolvedIssues': list(OWNER_AUDIO_PERCEPTION_ISSUES),
            'acceptedExceptionCode': 'AUDIO_PERCEPTION_UNAVAILABLE',
            'perceptualListeningClaimed': False, 'requiredUploadCountry': 'US',
            'requiredExitIp': '23.27.60.34', 'directFallbackAllowed': False,
            'facebookSchedulingAllowed': False, **OWNER_ACCOUNT_SCOPE,
        }
        self.write_approval()

    def tearDown(self):
        fixtures.ContractTests.tearDown(self)

    def write_approval(self):
        self.approval_path.write_text(json.dumps(self.approval))
        self.approval_path.chmod(0o600)

    @staticmethod
    def media(_):
        return dict(streams=[dict(codec_type='video', codec_name='h264', width=1080,
            height=1920, avg_frame_rate='30/1'), dict(codec_type='audio', codec_name='aac')],
            format=dict(duration='24.0'), decodePassed=True)

    def result(self, approval=None):
        return validate_owner_release(self.p, self.auth, self.w,
            self.approval_path if approval is None else approval, self.media)

    def blocked(self, code='OWNER_APPROVAL', **kwargs):
        result = self.result(**kwargs)
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertIn(code, [error['code'] for error in result['blockedReasons']])
        return result

    def test_bound_owner_exception_passes_without_rewriting_review_or_delivery(self):
        before = {name: self.sha(name) for name in ['delivery.json', 'qa/production-review.json']}
        result = self.result()
        self.assertEqual(result['status'], 'READY_TO_PUBLISH')
        self.assertEqual(result['blockedReasons'], [])
        self.assertEqual(result['publication']['mode'], 'explicit_owner_immediate')
        self.assertEqual(result['ownerApproval']['independentReviewStatus'], 'BLOCKED')
        self.assertFalse(result['ownerApproval']['perceptualListeningClaimed'])
        self.assertEqual(result['evidenceSha256'][str(self.approval_path)], digest(self.approval_path))
        self.assertEqual(before, {name: self.sha(name) for name in before})
        self.assertEqual(json.loads((self.p / 'qa/production-review.json').read_text())['status'], 'BLOCKED')

    def test_default_gate_cannot_consume_owner_exception(self):
        result = validate(self.p, self.auth, self.w, self.media)
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertEqual({x['code'] for x in result['blockedReasons']},
                         {'DELIVERY_STATE', 'INDEPENDENT_REVIEW', 'REVIEW_ISSUES'})
        self.assertNotIn('ownerApproval', result)

    def test_missing_owner_record_fails(self):
        self.approval_path.unlink(); self.blocked()

    def test_changed_review_issue_cannot_be_rebound_into_exception(self):
        issues = list(OWNER_AUDIO_PERCEPTION_ISSUES) + ['Wrong song or factual claim']
        self.edit('qa/production-review.json', lambda d: d.update(unresolvedIssues=issues))
        self.approval.update(independentReviewSha256=self.sha('qa/production-review.json'),
                             acceptedUnresolvedIssues=issues)
        self.write_approval(); self.blocked()

    def test_owner_acceptance_must_match_all_disclosed_issues(self):
        self.approval['acceptedUnresolvedIssues'].pop(); self.write_approval(); self.blocked()

    def test_changed_final_video_fails(self):
        self.file('output/reel.mp4', b'CHANGED TEST VIDEO'); self.blocked()

    def test_changed_cover_fails(self):
        self.file('output/cover.jpg', b'CHANGED TEST COVER'); self.blocked()

    def test_changed_metadata_fails(self):
        self.edit('output/post-draft.json', lambda d: d.update(title='CHANGED')); self.blocked()

    def test_changed_delivery_fails(self):
        self.edit('delivery.json', lambda d: d.update(title='CHANGED')); self.blocked()

    def test_changed_review_bytes_fail(self):
        self.edit('qa/production-review.json', lambda d: d.update(summary='CHANGED')); self.blocked()

    def test_changed_standing_authorization_fails(self):
        d = json.loads(self.auth.read_text()); d['userInstruction'] = 'CHANGED'
        self.auth.write_text(json.dumps(d)); self.blocked()

    def test_different_account_even_rebound_fails(self):
        d = json.loads(self.auth.read_text()); d['facebookPageId'] = 'OTHER'
        self.auth.write_text(json.dumps(d))
        self.approval.update(standingAuthorizationSha256=digest(self.auth), facebookPageId='OTHER')
        self.write_approval(); self.blocked()

    def test_wrong_owner_platform_scope_fails(self):
        self.approval['platforms'] = ['facebook']; self.write_approval(); self.blocked()

    def test_broad_or_false_listening_scope_fails(self):
        for key, value in [('userInstruction', 'automate'), ('perceptualListeningClaimed', True),
                           ('maximumNewUploadsPerPlatform', 2), ('facebookSchedulingAllowed', True)]:
            with self.subTest(key=key):
                original = self.approval[key]; self.approval[key] = value
                self.write_approval(); self.blocked(); self.approval[key] = original

    def test_expired_and_future_approval_fail(self):
        for offset in [timedelta(days=-2), timedelta(minutes=1)]:
            with self.subTest(offset=offset):
                self.approval['authorizedAt'] = (datetime.now(timezone.utc) + offset).isoformat()
                self.write_approval(); self.blocked()

    def test_wrong_record_location_fails(self):
        other = self.w / 'elsewhere.json'; shutil.copy2(self.approval_path, other)
        self.blocked(approval=other)

    def test_symlink_owner_record_fails(self):
        target = self.approval_path.with_suffix('.retained')
        self.approval_path.rename(target); self.approval_path.symlink_to(target)
        self.blocked()

    def test_symlink_parent_directory_fails(self):
        parent = self.approval_path.parent; target = parent.with_name('redirected')
        parent.rename(target); parent.symlink_to(target, target_is_directory=True)
        self.blocked()

    def test_hardlinked_owner_record_fails(self):
        os.link(self.approval_path, self.w / 'second-owner-record.json')
        self.blocked()

    def test_wrong_mode_and_oversize_record_fail(self):
        self.approval_path.chmod(0o644); self.blocked()
        self.approval_path.chmod(0o600); self.approval_path.write_text(' ' * 32769); self.blocked()

    def test_active_producer_or_review_fails(self):
        original = json.loads(self.run_path.read_text())
        for mutation in [{'producerPhaseActive': True}, {'status': 'PRODUCING'}, {'status': 'REVIEWING'},
                         {'status': 'PUBLISHING'}, {'status': 'PUBLICATION_HELD'}, {'status': 'READY'}]:
            with self.subTest(mutation=mutation):
                self.run_path.write_text(json.dumps({**original, **mutation})); self.blocked()

    def test_mismatched_run_fails(self):
        d = json.loads(self.run_path.read_text()); d['projectPath'] = str(self.w / 'OTHER')
        self.run_path.write_text(json.dumps(d)); self.blocked()

    def test_objective_loudness_failure_is_never_waived(self):
        self.edit('qa/export-verification.json', lambda d: d.update(audioLUFS=-30))
        self.blocked('LOUDNESS')

    def test_decode_failure_is_never_waived(self):
        def failed_decode(path):
            value = self.media(path); value.update(decodePassed=False, decodeError='TEST DECODER FAILURE'); return value
        result = validate_owner_release(self.p, self.auth, self.w, self.approval_path, failed_decode)
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertIn('INDEPENDENT_DECODE', [x['code'] for x in result['blockedReasons']])

    def test_existing_upload_attempt_is_never_waived(self):
        self.save('publish/youtube-upload-attempt.json', {}); self.blocked('RECONCILE_EXISTING_UPLOAD')

    def test_other_review_failure_is_never_waived(self):
        self.edit('qa/production-review.json', lambda d: d['artifactReviews'].pop())
        self.approval['independentReviewSha256'] = self.sha('qa/production-review.json')
        self.write_approval(); self.blocked('REVIEW_ARTIFACTS')


if __name__ == '__main__':
    unittest.main()
