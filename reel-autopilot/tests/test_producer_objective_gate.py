"""Synthetic-only tests for the owner's faster, truthful release contract.

The reused fixture is never a production QA record, and the media probe is
mocked. These tests exercise the actual validator, without uploads or renders.
"""
from datetime import timedelta
import importlib.util
import json
from pathlib import Path
import sys
import unittest


BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / 'production'))
import validate as V

spec = importlib.util.spec_from_file_location('producer_objective_contract_fixture', BASE / 'production/test_validate.py')
F = importlib.util.module_from_spec(spec)
spec.loader.exec_module(F)


class ProducerObjectiveGateTests(unittest.TestCase):
    def setUp(self):
        self.fixture = F.ContractTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.p, self.w, self.auth = self.fixture.p, self.fixture.w, self.fixture.auth
        self.now = self.fixture.now
        self.authorize()
        self.prepare_visual()
        self.prepare_caption_bounds()
        self.reseal()

    def authorize(self):
        auth = json.loads(self.auth.read_text())
        auth.update(authorizedBy=V.OWNER_THREAD, targetDailyReels=6, maximumDailyReels=6,
                    reviewPolicy=dict(mode='producer_objective', independentReviewEnabled=False,
                                      authorizedBy=V.OWNER_THREAD,
                                      exactUserInstruction=V.PRODUCER_OBJECTIVE_INSTRUCTION,
                                      effectiveAt=self.now.isoformat()))
        self.auth.write_text(json.dumps(auth))

    def prepare_visual(self):
        records = json.loads((self.p / 'qa/production-review.json').read_text())['artifactReviews']
        for artifact in records:
            artifact.update(videoSha256=self.fixture.sha('output/reel.mp4'), actuallyOpened=True,
                            tool='TEST ONLY mocked image inspection')
        self.fixture.edit('qa/visual-review.json', lambda x: x.update(
            reviewedAt=self.now.isoformat(), artifactReviews=records, unresolvedIssues=[]))

    def prepare_caption_bounds(self):
        def update(layout):
            layout.update(videoSha256=self.fixture.sha('output/reel.mp4'),
                          animatedInkIncludesStrokeAndShadow=True,
                          measurement='TEST ONLY synthetic full animated ink measurement')
            for page in layout['pages']:
                page.update(animatedInkBounds=dict(left=440, right=640, top=1450, bottom=1550),
                            sampledRenderedFrames=30)
        self.fixture.edit('qa/caption-layout.json', update)

    def reseal(self):
        self.fixture.edit('qa/visual-review.json', lambda x: x.update(evidenceHashes={
            key: self.fixture.sha(path) for key, path in {
                'sourceAudit': 'qa/source-audit.json', 'speechAudit': 'qa/speech-verification.json',
                'captionLayout': 'qa/caption-layout.json', 'postDraft': 'output/post-draft.json'}.items()}))

    def edit_auth(self, mutation):
        auth = json.loads(self.auth.read_text())
        mutation(auth)
        self.auth.write_text(json.dumps(auth))

    def result(self, mode='producer_objective'):
        return V.validate(self.p, self.auth, self.w, media_inspector=lambda _: dict(
            streams=[dict(codec_type='video', codec_name='h264', width=1080, height=1920, avg_frame_rate='30/1'),
                     dict(codec_type='audio', codec_name='aac')],
            format=dict(duration='24.0'), decodePassed=True), review_mode=mode)

    def blocked(self, code):
        result = self.result()
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertIn(code, [reason['code'] for reason in result['blockedReasons']])

    def test_complete_producer_evidence_accepts_without_independent_file_or_writes(self):
        (self.p / 'qa/production-review.json').unlink()
        before = {str(p): V.digest(p) for p in self.p.rglob('*') if p.is_file()}
        result = self.result()
        self.assertEqual(result['blockedReasons'], [])
        self.assertEqual(result['status'], 'READY_TO_PUBLISH')
        self.assertEqual(result['reviewPolicy'], dict(mode='producer_objective', independentReviewPerformed=False,
                         producerVisualInspectionRequired=True, authorizationSha256=V.digest(self.auth)))
        self.assertIn('no independent editorial review was performed', result['limitations'][0])
        self.assertEqual(before, {str(p): V.digest(p) for p in self.p.rglob('*') if p.is_file()})
        self.assertNotIn(str(self.p / 'qa/production-review.json'), result['evidenceSha256'])

    def test_stale_independent_history_is_not_relabelled_or_used(self):
        self.fixture.edit('qa/production-review.json', lambda x: x.update(status='BLOCKED', unresolvedIssues=['TEST historical']))
        old_hash = self.fixture.sha('qa/production-review.json')
        result = self.result()
        self.assertEqual(result['status'], 'READY_TO_PUBLISH')
        self.assertEqual(self.fixture.sha('qa/production-review.json'), old_hash)
        self.assertFalse(result['reviewPolicy']['independentReviewPerformed'])

    def test_default_remains_independent_even_with_new_owner_policy(self):
        (self.p / 'qa/production-review.json').unlink()
        result = V.validate(self.p, self.auth, self.w)
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertIn('EDITORIAL_REVIEW', [x['code'] for x in result['blockedReasons']])
        self.assertNotIn('reviewPolicy', result)

    def test_unknown_modes_fail_closed(self):
        for mode in ('skip', '', None, True, {}, []):
            with self.subTest(mode=mode):
                result = self.result(mode)
                self.assertEqual(result['status'], 'BLOCKED')
                self.assertIn('REVIEW_POLICY', [x['code'] for x in result['blockedReasons']])

    def test_missing_review_policy_rejected(self):
        self.edit_auth(lambda x: x.pop('reviewPolicy'))
        self.blocked('REVIEW_POLICY')

    def test_policy_requires_exact_owner_scope(self):
        original = self.auth.read_text()
        mutations = [lambda x: x.update(authorizedBy='Different owner'),
                     lambda x: x['reviewPolicy'].update(authorizedBy='Different owner'),
                     lambda x: x['reviewPolicy'].update(exactUserInstruction='skip reviews'),
                     lambda x: x['reviewPolicy'].update(mode='independent'),
                     lambda x: x['reviewPolicy'].update(independentReviewEnabled=True),
                     lambda x: x.update(targetDailyReels=8),
                     lambda x: x.update(maximumDailyReels=8),
                     lambda x: x.update(targetDailyReels=True),
                     lambda x: x.update(maximumDailyReels=6.0)]
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                self.auth.write_text(original)
                self.edit_auth(mutation)
                self.blocked('REVIEW_POLICY')

    def test_policy_time_must_be_present_utc_and_not_future(self):
        original = self.auth.read_text()
        for value in (None, {}, '', 'invalid-date', self.now.replace(tzinfo=None).isoformat(),
                      '2026-10-11T10:00:00+05:30', (self.now + timedelta(hours=1)).isoformat()):
            with self.subTest(value=value):
                self.auth.write_text(original)
                self.edit_auth(lambda x: x['reviewPolicy'].update(effectiveAt=value))
                self.blocked('REVIEW_POLICY')

    def test_invalid_policy_object_rejected(self):
        for value in (None, [], 'producer_objective'):
            with self.subTest(value=value):
                self.edit_auth(lambda x: x.update(reviewPolicy=value))
                self.blocked('REVIEW_POLICY')

    def test_each_required_actual_visual_role_is_required(self):
        original = (self.p / 'qa/visual-review.json').read_text()
        for role in ('contact_sheet', 'opening', 'middle', 'ending', 'cover'):
            with self.subTest(role=role):
                (self.p / 'qa/visual-review.json').write_text(original)
                self.fixture.edit('qa/visual-review.json', lambda x: x.update(
                    artifactReviews=[a for a in x['artifactReviews'] if a['role'] != role]))
                self.blocked('PRODUCER_VISUAL_ARTIFACTS')

    def test_actual_open_tool_observation_and_current_export_are_required(self):
        original = (self.p / 'qa/visual-review.json').read_text()
        for fields in (dict(actuallyOpened=False), dict(actuallyOpened=1), dict(tool=' '),
                       dict(tool=None), dict(observations=' '), dict(videoSha256='old export')):
            with self.subTest(fields=fields):
                (self.p / 'qa/visual-review.json').write_text(original)
                self.fixture.edit('qa/visual-review.json', lambda x: x['artifactReviews'][0].update(fields))
                self.blocked('PRODUCER_VISUAL_OBSERVATIONS')

    def test_producer_images_are_hash_bound(self):
        self.fixture.file('qa/inspect-ending.jpg', F.PNG + b'changed')
        self.blocked('PRODUCER_VISUAL_ARTIFACT_HASH')

    def test_non_image_artifact_rejected(self):
        self.fixture.file('qa/inspect-ending.jpg', b'NOT AN IMAGE')
        self.fixture.edit('qa/visual-review.json', lambda x: x['artifactReviews'][3].update(
            sha256=self.fixture.sha('qa/inspect-ending.jpg')))
        self.blocked('PRODUCER_VISUAL_IMAGE')

    def test_final_contact_sheet_must_be_the_inspected_one(self):
        self.fixture.file('qa/other-contact.jpg', F.PNG + b'other')
        self.fixture.edit('qa/visual-review.json', lambda x: x.update(contactSheet='qa/other-contact.jpg'))
        self.blocked('PRODUCER_CONTACT_SHEET')

    def test_selected_cover_must_be_the_inspected_one(self):
        self.fixture.file('qa/other-cover.jpg', F.PNG + b'other')
        self.fixture.edit('qa/visual-review.json', lambda x: x['artifactReviews'][4].update(
            file='qa/other-cover.jpg', sha256=self.fixture.sha('qa/other-cover.jpg')))
        self.blocked('PRODUCER_COVER_REVIEW')

    def test_producer_inspection_age_and_issues_rejected(self):
        original = (self.p / 'qa/visual-review.json').read_text()
        for stamp in (None, '', 'invalid-date', self.now.replace(tzinfo=None).isoformat(),
                      '2026-10-11T10:00:00+05:30', (self.now - timedelta(days=8)).isoformat(),
                      (self.now + timedelta(hours=1)).isoformat()):
            with self.subTest(stamp=stamp):
                (self.p / 'qa/visual-review.json').write_text(original)
                self.fixture.edit('qa/visual-review.json', lambda x: x.update(reviewedAt=stamp))
                self.blocked('PRODUCER_VISUAL_AGE')
        (self.p / 'qa/visual-review.json').write_text(original)
        self.fixture.edit('qa/visual-review.json', lambda x: x.update(unresolvedIssues=['TEST cropping problem']))
        self.blocked('PRODUCER_VISUAL_ISSUES')

    def test_each_producer_evidence_hash_must_be_current(self):
        paths = ('qa/source-audit.json', 'qa/speech-verification.json', 'qa/caption-layout.json', 'output/post-draft.json')
        for path in paths:
            with self.subTest(path=path):
                original = (self.p / path).read_bytes()
                (self.p / path).write_bytes(original + b'\n')
                self.blocked('PRODUCER_EVIDENCE_CHANGED')
                (self.p / path).write_bytes(original)

    def test_missing_producer_evidence_hash_cannot_fall_back_to_old_review(self):
        self.fixture.edit('qa/visual-review.json', lambda x: x['evidenceHashes'].pop('captionLayout'))
        self.blocked('EDITORIAL_REVIEW')

    def test_full_animated_caption_ink_not_nominal_y_is_enforced(self):
        def mutation(layout):
            layout['pages'][0].update(nominalCaptionY=1450, verticalSafe=True)
            layout['pages'][0]['animatedInkBounds']['bottom'] = 1640
        self.fixture.edit('qa/caption-layout.json', mutation)
        self.reseal()
        self.blocked('CAPTION_ANIMATED_INK')

    def test_invalid_or_unmeasured_caption_bounds_rejected(self):
        original = (self.p / 'qa/caption-layout.json').read_text()
        for fields in (dict(left=-1), dict(right=1001), dict(top=-1), dict(bottom=1621),
                       dict(right=440), dict(bottom=1400), dict(bottom=float('nan')),
                       dict(bottom=float('inf')), dict(left=True)):
            with self.subTest(fields=fields):
                (self.p / 'qa/caption-layout.json').write_text(original)
                self.fixture.edit('qa/caption-layout.json', lambda x: x['pages'][0]['animatedInkBounds'].update(fields))
                self.reseal()
                self.blocked('CAPTION_ANIMATED_INK')

    def test_caption_bounds_require_actual_sampling_and_stroke_shadow_accounting(self):
        original = (self.p / 'qa/caption-layout.json').read_text()
        mutations = [lambda x: x.pop('animatedInkIncludesStrokeAndShadow'),
                     lambda x: x.update(animatedInkIncludesStrokeAndShadow=False),
                     lambda x: x.update(measurement=' '),
                     lambda x: x['pages'][0].pop('animatedInkBounds'),
                     lambda x: x['pages'][0].update(sampledRenderedFrames=0),
                     lambda x: x['pages'][0].update(sampledRenderedFrames=True)]
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                (self.p / 'qa/caption-layout.json').write_text(original)
                self.fixture.edit('qa/caption-layout.json', mutation)
                self.reseal()
                self.blocked('CAPTION_ANIMATED_INK')

    def test_caption_measurement_bound_to_current_export(self):
        self.fixture.edit('qa/caption-layout.json', lambda x: x.update(videoSha256='old export'))
        self.reseal()
        self.blocked('CAPTION_EXPORT_BINDING')

    def test_objective_native_audio_source_and_schedule_guards_remain(self):
        self.fixture.edit('qa/speech-verification.json', lambda x: x['nativeWaveformChecks'][0].update(correlation=.5))
        self.fixture.file('source/original.mp4', b'changed source')
        self.fixture.edit('output/post-draft.json', lambda x: x.update(scheduled_publish_time=123))
        self.reseal()
        result = self.result()
        self.assertEqual(result['status'], 'BLOCKED')
        codes = {x['code'] for x in result['blockedReasons']}
        self.assertTrue({'NATIVE_SYNC', 'SOURCE_HASH', 'SCHEDULE_FORBIDDEN'} <= codes)

    def test_existing_upload_attempt_still_requires_reconciliation(self):
        self.fixture.save('publish/youtube-upload-attempt.json', {})
        self.blocked('RECONCILE_EXISTING_UPLOAD')

    def test_released_or_duplicate_export_is_still_rejected(self):
        self.fixture.edit('delivery.json', lambda x: x.update(published=True, youtubeUrl='https://example.test/already'))
        self.blocked('ALREADY_PUBLISHED')
        self.fixture.edit('delivery.json', lambda x: x.update(published=False, youtubeUrl=None))
        other = self.w / 'other-project'
        other.mkdir()
        (other / 'delivery.json').write_text(json.dumps(dict(sha256=self.fixture.sha('output/reel.mp4'))))
        self.blocked('DUPLICATE_VIDEO')


if __name__ == '__main__':
    unittest.main()
