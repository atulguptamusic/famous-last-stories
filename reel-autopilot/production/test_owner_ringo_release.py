"""Exact-cut Ringo owner exception tests; synthetic files, never uploads."""
import json
from unittest.mock import patch
import unittest

import validate as V
import test_owner_release as owner_fixtures


STYLE_AUDIO_ISSUE = (
    'Audio input is unsupported in this worker. Recognizable/audible musical presentation and a complete, satisfying phrase ending remain unverified perceptually; ASR, waveform identity and automated browser playback do not resolve this hold.'
)


class RingoOwnerReleaseTests(unittest.TestCase):
    def setUp(self):
        self.fixture = owner_fixtures.OwnerReleaseTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        f = self.fixture
        self.rid = V.OWNER_RINGO_CUT['runId']
        old_run = json.loads(f.run_path.read_text())
        f.run_path.unlink()
        f.run_path = f.w / 'reel-autopilot/runs' / self.rid / 'run.json'
        f.run_path.parent.mkdir(parents=True)
        f.run_path.write_text(json.dumps({**old_run, 'id': self.rid}))
        f.approval_path.unlink()
        f.approval_path = f.w / 'reel-autopilot/state/owner-publication-approvals' / (self.rid + '.json')
        self.issues = ['TEST ONLY: musical recognizability and ending require unavailable audio perception.']
        f.edit('qa/production-review.json', lambda d: d.update(
            unresolvedIssues=self.issues,
            reviewer={'role': 'independent_codex_reviewer', 'runId': self.rid + '-independent-review'}))
        f.edit('qa/style-validation.json', lambda d: d.update(
            status='BLOCKED', visualStyleStatus='PASS_WITH_USER_APPROVED_CAPTION_EXCEPTION',
            videoSha256=f.sha('output/reel.mp4'), unresolvedIssues=[STYLE_AUDIO_ISSUE]))
        # The production registry remains immutable; only these synthetic test
        # hashes and path are substituted while exercising the exact-cut rules.
        self.profile = {**V.OWNER_RINGO_CUT, 'projectName': f.p.name,
            'videoSha256': f.sha('output/reel.mp4'),
            'independentReviewSha256': f.sha('qa/production-review.json'),
            'styleQaSha256': f.sha('qa/style-validation.json'), 'unresolvedIssues': self.issues,
            'approvedPreviewVideoSha256': f.sha('output/reel.mp4'),
            'approvedAudioMixSha256': f.sha('public/audio/final-mix.m4a')}
        preview = f.w / 'reel-autopilot/requests/beatles-ticket-to-ride-owner-20261004/audio-review-current-cut.mp4'
        preview.parent.mkdir(parents=True)
        preview.write_bytes((f.p / 'output/reel.mp4').read_bytes())
        scope = patch.object(V, 'OWNER_RINGO_CUT', self.profile)
        scope.start(); self.addCleanup(scope.stop)
        f.approval.update(runId=self.rid, userInstruction='post', acceptedUnresolvedIssues=self.issues,
            independentReviewSha256=f.sha('qa/production-review.json'),
            styleQaSha256=f.sha('qa/style-validation.json'),
            approvedPreviewVideoSha256=self.profile['approvedPreviewVideoSha256'],
            approvedAudioMixSha256=self.profile['approvedAudioMixSha256'])
        f.write_approval()

    def test_exact_owner_cut_passes_without_claiming_audio_or_changing_qa(self):
        f = self.fixture
        before = {name: f.sha(name) for name in ['delivery.json', 'qa/production-review.json', 'qa/style-validation.json']}
        result = f.result()
        self.assertEqual(result['status'], 'READY_TO_PUBLISH', result['blockedReasons'])
        self.assertEqual(result['ownerApproval']['userInstruction'], 'post')
        self.assertFalse(result['ownerApproval']['perceptualListeningClaimed'])
        self.assertEqual(before, {name: f.sha(name) for name in before})

    def test_autonomous_gate_stays_blocked(self):
        f = self.fixture
        result = V.validate(f.p, f.auth, f.w, f.media)
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertEqual({x['code'] for x in result['blockedReasons']},
            {'DELIVERY_STATE', 'STYLE_QA', 'INDEPENDENT_REVIEW', 'REVIEW_ISSUES'})

    def test_relative_project_video_uses_same_safe_contract(self):
        f = self.fixture
        f.edit('delivery.json', lambda d: d.update(video='output/reel.mp4'))
        f.approval['deliverySha256'] = f.sha('delivery.json'); f.write_approval()
        self.assertEqual(f.result()['status'], 'READY_TO_PUBLISH')

    def test_relative_video_escape_is_rejected(self):
        f = self.fixture
        f.edit('delivery.json', lambda d: d.update(video='../escape.mp4'))
        f.approval['deliverySha256'] = f.sha('delivery.json'); f.write_approval()
        f.blocked()

    def test_changed_review_cannot_be_rebound_as_owner_acceptance(self):
        f = self.fixture
        f.edit('qa/production-review.json', lambda d: d['unresolvedIssues'].append('Incorrect fact'))
        f.approval.update(independentReviewSha256=f.sha('qa/production-review.json'),
            acceptedUnresolvedIssues=self.issues + ['Incorrect fact'])
        f.write_approval(); f.blocked()

    def test_changed_style_cannot_be_rebound_as_audio_only(self):
        f = self.fixture
        f.edit('qa/style-validation.json', lambda d: d.update(decorativeTextLayers=1))
        f.approval['styleQaSha256'] = f.sha('qa/style-validation.json'); f.write_approval()
        f.blocked()

    def test_other_visual_requirement_is_never_waived(self):
        f = self.fixture
        f.edit('qa/style-validation.json', lambda d: d.update(endScreen=True))
        # Even substituting a new profile seal in a synthetic fixture cannot
        # bypass the individual visual contract enforced by ordinary validate.
        self.profile['styleQaSha256'] = f.sha('qa/style-validation.json')
        f.approval['styleQaSha256'] = self.profile['styleQaSha256']; f.write_approval()
        f.blocked('STYLE_CONTRACT')

    def test_legacy_instruction_is_not_fabricated_for_new_cut(self):
        f = self.fixture
        f.approval['userInstruction'] = 'post it na'; f.write_approval(); f.blocked()

    def test_video_rebinding_cannot_approve_another_cut(self):
        f = self.fixture
        f.approval['videoSha256'] = '1' * 64; f.write_approval(); f.blocked()

    def test_changed_approved_soundtrack_cannot_be_rebound(self):
        f = self.fixture
        f.file('public/audio/final-mix.m4a', b'DIFFERENT TEST SOUNDTRACK')
        f.approval['approvedAudioMixSha256'] = f.sha('public/audio/final-mix.m4a')
        f.write_approval(); f.blocked()

    def test_uninitialized_profile_cannot_release(self):
        self.profile['unresolvedIssues'] = []
        self.fixture.blocked()

    def test_wrong_run_cannot_use_post_profile(self):
        approval = {**self.fixture.approval, 'runId': '20261004T151954Z'}
        instruction, issues, ringo = V._owner_exception_scope(approval, self.fixture.p)
        self.assertEqual(instruction, 'post it na')
        self.assertFalse(ringo)
        self.assertNotEqual(issues, self.issues)

    def visual_revision(self):
        f = self.fixture
        f.save('research/source-map.json', {'clauses': [{'text': 'TEST', 'shotIds': [0]}]})
        f.edit('qa/production-provenance.json', lambda d: d['lockedMap'].update(sha256=f.sha('research/source-map.json')))
        f.save('research/visual-revision.json', {'originalSealedMapPreserved': True,
            'narrationChanged': False, 'newNarrationCreated': False,
            'approvedAudioMixSha256': f.sha('public/audio/final-mix.m4a'),
            'clauseVisualRevisions': [{'text': 'TEST', 'shotIds': [0]}]})
        self.bind_revision()

    def bind_revision(self):
        f = self.fixture
        f.edit('qa/source-audit.json', lambda d: d.update(mapRevision={
            'file': 'research/visual-revision.json', 'sha256': f.sha('research/visual-revision.json')}))
        f.edit('qa/production-review.json', lambda d: d['evidenceHashes'].update(sourceAudit=f.sha('qa/source-audit.json')))
        self.profile['independentReviewSha256'] = f.sha('qa/production-review.json')
        f.approval['independentReviewSha256'] = self.profile['independentReviewSha256']
        f.write_approval()

    def test_visual_only_revision_preserves_original_claim_and_audio_gate(self):
        self.visual_revision()
        self.assertEqual(self.fixture.result()['status'], 'READY_TO_PUBLISH')

    def test_revision_bytes_are_hash_bound(self):
        self.visual_revision()
        f = self.fixture
        (f.p / 'research/visual-revision.json').write_text((f.p / 'research/visual-revision.json').read_text() + '\n')
        f.blocked('MAP_REVISION_HASH')

    def test_revision_cannot_introduce_new_narration_even_if_rebound(self):
        self.visual_revision()
        f = self.fixture
        f.edit('research/visual-revision.json', lambda d: d['clauseVisualRevisions'][0].update(text='NEW CLAIM'))
        self.bind_revision(); f.blocked('MAP_REVISION_SCOPE')


if __name__ == '__main__':
    unittest.main()
