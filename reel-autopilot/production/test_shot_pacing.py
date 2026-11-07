"""Pacing regressions use synthetic temp fixtures, never production evidence."""
import json
import hashlib
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import test_validate as fixtures
import validate as validator
from validate import frame_rgb_digest, frame_rgb_digests


class ShotPacingTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.ContractTests(methodName='runTest')
        self.fixture.setUp()
        self.p = self.fixture.p
        # Synthetic contract fixtures keep the existing per-frame test seam.
        self.batch_pixels = patch('validate.frame_rgb_digests', side_effect=lambda path, frames:
                                  {frame: validator.frame_rgb_digest(path, frame) for frame in sorted(frames)})
        self.batch_pixels.start()

    def tearDown(self):
        self.batch_pixels.stop()
        self.fixture.tearDown()

    def continuous(self, *, native=False, crop=False):
        def change(shots):
            shots[1]['native'] = shots[2]['native'] = native
            shots[2]['sourceStart'] = shots[1]['sourceStart'] + 2.2
            if crop:
                for shot in shots[1:3]:
                    shot.update(cropCenterStart=211, cropCenterEnd=213, cropHeight=394, cropY=0)
        self.fixture.change_shots(change)

    def pacing(self, **entries):
        pacing = {'videoSha256': self.fixture.sha('output/reel.mp4'), **entries}
        self.fixture.edit('qa/source-audit.json', lambda audit: audit.update(shotPacing=pacing))
        self.fixture.edit('qa/production-review.json', lambda review:
                          review['evidenceHashes'].update(sourceAudit=self.fixture.sha('qa/source-audit.json')))

    def boundary(self):
        before, after = 'qa/boundary-before.png', 'qa/boundary-after.png'
        for file in (before, after):
            self.fixture.file(file, fixtures.PNG)
        return {'beforeShotId': 1, 'afterShotId': 2, 'boundaryFrame': 96,
                'kind': 'source_cut', 'reason': 'TEST: original program cuts to the other speaker',
                'observations': 'TEST ONLY: meaningful source-view change, not a caption update',
                'before': {'file': before, 'sha256': self.fixture.sha(before), 'frame': 95},
                'after': {'file': after, 'sha256': self.fixture.sha(after), 'frame': 96}}

    def native_window(self, *, duration=4.4, shot_ids=None,
                      label='TEST ONLY: uninterrupted musical demonstration'):
        shot_ids = [1, 2] if shot_ids is None else shot_ids
        self.fixture.edit('research/final-edit-plan.json', lambda plan: plan.update(native=[
            {'start': 1, 'duration': duration, 'sourceKey': 'original', 'sourceStart': 3,
             'label': label}]))
        self.fixture.edit('qa/source-audit.json', lambda audit:
                          audit.update(planSha256=self.fixture.sha('research/final-edit-plan.json'),
                                       nativeWindows=[{'label': label,
                                                       'duration': duration, 'speed': 1, 'matchingVideoClock': True,
                                                       'continuousWithinSelectedWindow': True, 'shots': shot_ids}]))
        self.fixture.edit('qa/audio-plan.json', lambda audio: audio.update(speechWindows=[[0, .9], [6, 7]]))
        self.fixture.edit('qa/speech-verification.json', lambda speech: speech.update(
            videoSha256=self.fixture.sha('output/reel.mp4'), nativeWaveformChecks=[
                {'sourceKey': 'original', 'outputStart': 1, 'sourceStart': 3, 'duration': duration,
                 'correlation': .99, 'synchronizedToArchivalSource': True}]))
        self.fixture.edit('qa/production-review.json', lambda review: review['evidenceHashes'].update(
            sourceAudit=self.fixture.sha('qa/source-audit.json'), speechAudit=self.fixture.sha('qa/speech-verification.json')))

    def native_speech_non_waiver(self, value=True):
        self.fixture.edit('qa/source-audit.json', lambda audit: audit.update(
            actualShotAccounting={'ordinaryNativeSpeechNotListeningWaiver': value}))
        self.fixture.edit('qa/production-review.json', lambda review:
                          review['evidenceHashes'].update(sourceAudit=self.fixture.sha('qa/source-audit.json')))

    def top_level_non_waiver(self, value=True):
        self.fixture.edit('qa/source-audit.json', lambda audit: audit.update(
            ordinaryNativeSpeechNotListeningWaiver=value))
        self.fixture.edit('qa/production-review.json', lambda review:
                          review['evidenceHashes'].update(sourceAudit=self.fixture.sha('qa/source-audit.json')))

    def matched_pixels(self, path, frame=None):
        if frame is not None:
            return f'TEST EXPORT FRAME {frame}'
        return 'TEST EXPORT FRAME 95' if Path(path).name == 'boundary-before.png' else 'TEST EXPORT FRAME 96'

    def test_nominal_continuous_splits_without_crop_data_are_merged(self):
        self.continuous()
        self.fixture.blocked('SHOT_PACING')
        self.assertEqual(self.fixture.result()['shotPacing']['maximumOrdinaryShotSeconds'], 4.4)

    def test_oasis_identical_crop_split_cannot_conceal_long_view(self):
        self.continuous(crop=True)
        self.fixture.blocked('SHOT_PACING')

    def test_changed_crop_and_visual_cut_boolean_are_not_evidence(self):
        self.continuous(crop=True)
        self.fixture.change_shots(lambda shots: shots[2].update(cropCenterStart=650, visualCut=True))
        self.fixture.blocked('SHOT_PACING')

    def test_source_alias_with_same_hash_does_not_hide_continuity(self):
        self.continuous()
        self.fixture.edit('research/sources.json', lambda data:
                          data['sources'].append({**data['sources'][0], 'key': 'alias'}))
        self.fixture.change_shots(lambda shots: shots[2].update(sourceKey='alias'))
        self.fixture.blocked('SHOT_PACING')

    def test_existing_noncontiguous_source_map_remains_compatible(self):
        self.assertEqual(self.fixture.result()['status'], 'READY_TO_PUBLISH')

    def same_view(self):
        record = self.boundary()
        record.update(kind='same_view', reason='TEST: source-time jump retains the same participant view',
                      observations='TEST ONLY: modest position change without a meaningful new angle')
        return record

    def test_same_view_time_jump_is_conservatively_merged(self):
        self.pacing(sameViewMerges=[self.same_view()])
        with patch('validate.frame_rgb_digest', side_effect=self.matched_pixels):
            result = self.fixture.result()
        self.assertIn('SHOT_PACING', [reason['code'] for reason in result['blockedReasons']])
        self.assertEqual(result['shotPacing']['maximumOrdinaryShotSeconds'], 4.4)
        self.assertIn([1, 2], [group['shotIds'] for group in result['shotPacing']['actualViewGroups']])

    def test_same_view_merge_rejects_unrelated_export_frames(self):
        self.pacing(sameViewMerges=[self.same_view()])
        with patch('validate.frame_rgb_digest', side_effect=lambda path, frame=None:
                   'EXPORT' if frame is not None else 'UNRELATED'):
            self.fixture.blocked('SHOT_PACING_FRAME_EXPORT')

    def test_same_view_merge_rejects_stale_video_binding(self):
        self.pacing(sameViewMerges=[self.same_view()])
        self.fixture.edit('qa/source-audit.json', lambda audit: audit['shotPacing'].update(videoSha256='0' * 64))
        with patch('validate.frame_rgb_digest', side_effect=self.matched_pixels):
            self.fixture.blocked('SHOT_PACING_EVIDENCE')

    def test_same_view_merge_cannot_also_claim_a_cut(self):
        self.pacing(boundaries=[self.boundary()], sameViewMerges=[self.same_view()])
        with patch('validate.frame_rgb_digest', side_effect=self.matched_pixels):
            self.fixture.blocked('SHOT_PACING_EVIDENCE')

    def test_same_view_merge_accepts_identical_actual_pixels(self):
        self.pacing(sameViewMerges=[self.same_view()])
        with patch('validate.frame_rgb_digest', return_value='IDENTICAL ACTUAL PIXELS'):
            result = self.fixture.result()
        self.assertEqual(result['shotPacing']['maximumOrdinaryShotSeconds'], 4.4)
        self.assertNotIn('SHOT_PACING_EVIDENCE', [reason['code'] for reason in result['blockedReasons']])

    def test_real_boundary_requires_current_exact_export_frame_evidence(self):
        self.continuous()
        self.pacing(boundaries=[self.boundary()])
        with patch('validate.frame_rgb_digest', side_effect=self.matched_pixels) as pixels:
            result = self.fixture.result()
        self.assertEqual(result['status'], 'READY_TO_PUBLISH', result['blockedReasons'])
        self.assertEqual(result['shotPacing']['maximumOrdinaryShotSeconds'], 2.2)
        self.assertEqual(pixels.call_count, 4)

    def test_stale_video_binding_cannot_certify_cut(self):
        self.continuous()
        self.pacing(boundaries=[self.boundary()])
        self.fixture.edit('qa/source-audit.json', lambda audit: audit['shotPacing'].update(videoSha256='0' * 64))
        with patch('validate.frame_rgb_digest', return_value='TEST PIXELS'):
            self.fixture.blocked('SHOT_PACING_EVIDENCE')
            self.fixture.blocked('SHOT_PACING')

    def test_wrong_boundary_frame_is_not_an_exception(self):
        self.continuous()
        boundary = self.boundary(); boundary['after']['frame'] = 97
        self.pacing(boundaries=[boundary])
        with patch('validate.frame_rgb_digest', return_value='TEST PIXELS'):
            self.fixture.blocked('SHOT_PACING_EVIDENCE')
            self.fixture.blocked('SHOT_PACING')

    def test_changed_frame_file_is_rejected(self):
        self.continuous()
        boundary = self.boundary(); self.pacing(boundaries=[boundary])
        self.fixture.file(boundary['before']['file'], b'Changed after its claimed hash')
        with patch('validate.frame_rgb_digest', return_value='TEST PIXELS'):
            self.fixture.blocked('SHOT_PACING_FRAME_HASH')

    def test_hash_bound_unrelated_image_does_not_certify_cut(self):
        self.continuous()
        self.pacing(boundaries=[self.boundary()])
        def pixels(path, frame=None):
            return 'EXPORT' if frame is not None else 'UNRELATED IMAGE'
        with patch('validate.frame_rgb_digest', side_effect=pixels):
            self.fixture.blocked('SHOT_PACING_FRAME_EXPORT')
            self.fixture.blocked('SHOT_PACING')

    def test_jpeg_is_not_lossless_exact_frame_evidence(self):
        self.continuous()
        boundary = self.boundary()
        self.fixture.file('qa/boundary.jpg', fixtures.PNG)
        boundary['before'].update(file='qa/boundary.jpg', sha256=self.fixture.sha('qa/boundary.jpg'))
        self.pacing(boundaries=[boundary])
        self.fixture.blocked('SHOT_PACING_EVIDENCE')

    def test_duplicate_boundary_is_rejected(self):
        self.continuous()
        boundary = self.boundary(); self.pacing(boundaries=[boundary, boundary])
        with patch('validate.frame_rgb_digest', side_effect=self.matched_pixels):
            self.fixture.blocked('SHOT_PACING_EVIDENCE')

    def test_identical_exported_frames_cannot_certify_a_visual_cut(self):
        self.continuous()
        self.pacing(boundaries=[self.boundary()])
        with patch('validate.frame_rgb_digest', return_value='IDENTICAL ACTUAL PIXELS'):
            self.fixture.blocked('SHOT_PACING_EVIDENCE')
            self.fixture.blocked('SHOT_PACING')

    def test_justified_natural_native_listening_window_is_preserved(self):
        self.continuous(native=True)
        self.native_window()
        result = self.fixture.result()
        self.assertEqual(result['status'], 'READY_TO_PUBLISH', result['blockedReasons'])
        self.assertEqual(result['shotPacing']['maximumShotSeconds'], 4.4)
        self.assertEqual(result['shotPacing']['maximumOrdinaryShotSeconds'], 2.2)

    def test_reviewed_native_speech_non_waiver_accepts_conservative_ordinary_metric(self):
        def change(shots):
            shots[1].update(native=True, endFrame=114)
            shots[2]['startFrame'] = 114
        self.fixture.change_shots(change)
        self.native_window(duration=2.8, shot_ids=[1], label='TEST ONLY: original interview speech')
        self.native_speech_non_waiver()
        self.fixture.edit('qa/style-validation.json', lambda style: style.update(maximumOrdinaryShotSeconds=2.8))
        result = self.fixture.result()
        self.assertEqual(result['status'], 'READY_TO_PUBLISH', result['blockedReasons'])
        self.assertEqual(result['shotPacing']['maximumOrdinaryShotSeconds'], 2.8)
        self.assertEqual(result['shotPacing']['verifiedNativeListeningWindows'], [(30, 114)])

    def test_native_speech_non_waiver_keeps_actual_view_limit(self):
        self.continuous(native=True)
        self.native_window(label='TEST ONLY: original interview speech')
        self.native_speech_non_waiver()
        self.fixture.edit('qa/style-validation.json', lambda style: style.update(maximumOrdinaryShotSeconds=4.4))
        result = self.fixture.result()
        self.assertEqual(result['shotPacing']['maximumOrdinaryShotSeconds'], 4.4)
        self.assertEqual(result['shotPacing']['verifiedNativeListeningWindows'], [(30, 162)])
        self.assertEqual([reason['code'] for reason in result['blockedReasons']], ['SHOT_PACING'])

    def test_top_level_non_waiver_accepts_actual_ordinary_2_8_metric(self):
        def change(shots):
            shots[1].update(native=True, endFrame=114)
            shots[2]['startFrame'] = 114
        self.fixture.change_shots(change)
        self.native_window(duration=2.8, shot_ids=[1], label='TEST ONLY: original interview speech')
        self.top_level_non_waiver()
        self.fixture.edit('qa/style-validation.json', lambda style: style.update(
            maximumOrdinaryShotSeconds=2.8, ordinaryNativeSpeechNotListeningWaiver=True))
        result = self.fixture.result()
        self.assertEqual(result['status'], 'READY_TO_PUBLISH', result['blockedReasons'])
        self.assertEqual(result['shotPacing']['maximumOrdinaryShotSeconds'], 2.8)
        self.assertEqual(result['shotPacing']['verifiedNativeListeningWindows'], [(30, 114)])

    def test_top_level_true_counts_continuous_native_as_ordinary(self):
        self.continuous(native=True)
        self.native_window()
        self.top_level_non_waiver()
        self.fixture.edit('qa/style-validation.json', lambda style: style.update(maximumOrdinaryShotSeconds=4.4))
        result = self.fixture.result()
        self.assertEqual(result['shotPacing']['maximumOrdinaryShotSeconds'], 4.4)
        self.assertEqual(result['shotPacing']['verifiedNativeListeningWindows'], [(30, 162)])
        self.assertEqual([reason['code'] for reason in result['blockedReasons']], ['SHOT_PACING'])

    def test_equal_false_declarations_preserve_supported_native_passage(self):
        self.continuous(native=True)
        self.native_window()
        self.native_speech_non_waiver(False)
        self.top_level_non_waiver(False)
        result = self.fixture.result()
        self.assertEqual(result['status'], 'READY_TO_PUBLISH', result['blockedReasons'])
        self.assertEqual(result['shotPacing']['maximumOrdinaryShotSeconds'], 2.2)

    def test_conflicting_audit_declarations_fail_closed_in_both_directions(self):
        self.continuous(native=True)
        self.native_window()
        for top, nested in ((True, False), (False, True)):
            with self.subTest(top=top, nested=nested):
                self.native_speech_non_waiver(nested)
                self.top_level_non_waiver(top)
                result = self.fixture.result()
                codes = [reason['code'] for reason in result['blockedReasons']]
                self.assertIn('SHOT_PACING_EVIDENCE', codes)
                self.assertIn('SHOT_PACING', codes)
                self.assertEqual(result['shotPacing']['maximumOrdinaryShotSeconds'], 4.4)

    def test_invalid_top_level_types_cannot_grant_native_exclusions(self):
        self.continuous(native=True)
        self.native_window()
        for value in ('true', 1, None, [], {}):
            with self.subTest(value=value):
                self.top_level_non_waiver(value)
                result = self.fixture.result()
                codes = [reason['code'] for reason in result['blockedReasons']]
                self.assertIn('SHOT_PACING_EVIDENCE', codes)
                self.assertIn('SHOT_PACING', codes)
                self.assertEqual(result['shotPacing']['maximumOrdinaryShotSeconds'], 4.4)

    def test_top_level_true_preserves_native_visual_verification(self):
        self.continuous(native=True)
        self.native_window()
        self.top_level_non_waiver()
        self.fixture.change_shots(lambda shots: shots[2].update(sourceStart=8))
        result = self.fixture.result()
        self.assertIn('NATIVE_VISUAL_CLOCK', [reason['code'] for reason in result['blockedReasons']])
        self.assertEqual(result['shotPacing']['verifiedNativeListeningWindows'], [])

    def test_style_flag_cannot_override_audited_non_waiver(self):
        self.continuous(native=True)
        self.native_window()
        self.top_level_non_waiver()
        self.fixture.edit('qa/style-validation.json', lambda style: style.update(
            ordinaryNativeSpeechNotListeningWaiver=False, maximumOrdinaryShotSeconds=4.4))
        result = self.fixture.result()
        self.assertEqual(result['shotPacing']['maximumOrdinaryShotSeconds'], 4.4)
        self.assertIn('SHOT_PACING', [reason['code'] for reason in result['blockedReasons']])

    def test_style_only_flag_cannot_create_unsupported_native_exception(self):
        self.continuous(native=True)
        self.fixture.edit('qa/style-validation.json', lambda style: style.update(
            ordinaryNativeSpeechNotListeningWaiver=False, maximumOrdinaryShotSeconds=4.4))
        result = self.fixture.result()
        self.assertEqual(result['shotPacing']['verifiedNativeListeningWindows'], [])
        self.assertEqual(result['shotPacing']['maximumOrdinaryShotSeconds'], 4.4)
        self.assertIn('SHOT_PACING', [reason['code'] for reason in result['blockedReasons']])

    def test_native_speech_non_waiver_preserves_visual_clock_checks(self):
        self.continuous(native=True)
        self.native_window(label='TEST ONLY: original interview speech')
        self.native_speech_non_waiver()
        self.fixture.change_shots(lambda shots: shots[2].update(sourceStart=8))
        result = self.fixture.result()
        self.assertIn('NATIVE_VISUAL_CLOCK', [reason['code'] for reason in result['blockedReasons']])
        self.assertEqual(result['shotPacing']['verifiedNativeListeningWindows'], [])

    def test_malformed_native_speech_non_waiver_is_fail_closed(self):
        self.continuous(native=True)
        self.native_window()
        for value in ('true', 1, None):
            with self.subTest(value=value):
                self.native_speech_non_waiver(value)
                result = self.fixture.result()
                self.assertEqual(result['shotPacing']['maximumOrdinaryShotSeconds'], 4.4)
                codes = [reason['code'] for reason in result['blockedReasons']]
                self.assertIn('SHOT_PACING_EVIDENCE', codes)
                self.assertIn('SHOT_PACING', codes)

    def test_false_native_speech_non_waiver_preserves_supported_performance(self):
        self.continuous(native=True)
        self.native_window()
        self.native_speech_non_waiver(False)
        result = self.fixture.result()
        self.assertEqual(result['status'], 'READY_TO_PUBLISH', result['blockedReasons'])
        self.assertEqual(result['shotPacing']['maximumOrdinaryShotSeconds'], 2.2)
        self.fixture.edit('qa/speech-verification.json', lambda speech:
                          speech['nativeWaveformChecks'][0].update(correlation=.8))
        self.fixture.edit('qa/production-review.json', lambda review:
                          review['evidenceHashes'].update(speechAudit=self.fixture.sha('qa/speech-verification.json')))
        self.fixture.blocked('SHOT_PACING')

    def test_narrated_segment_cannot_claim_listening_exception(self):
        self.continuous(native=True)
        self.native_window()
        self.fixture.change_shots(lambda shots: shots[2].update(native=False))
        self.fixture.blocked('SHOT_PACING')

    def test_missing_audited_natural_speed_cannot_claim_listening(self):
        self.continuous(native=True)
        self.native_window()
        self.fixture.edit('qa/source-audit.json', lambda audit: audit['nativeWindows'][0].pop('speed'))
        self.fixture.blocked('SHOT_PACING')

    def test_changed_native_source_clock_cannot_claim_listening(self):
        self.continuous(native=True)
        self.native_window()
        self.fixture.change_shots(lambda shots: shots[2].update(sourceStart=8))
        self.fixture.blocked('NATIVE_VISUAL_CLOCK')
        self.assertEqual(self.fixture.result()['shotPacing']['verifiedNativeListeningWindows'], [])

    def test_partial_segment_native_exception_is_rejected(self):
        self.continuous(native=True)
        self.native_window()
        self.fixture.edit('research/final-edit-plan.json', lambda plan: plan['native'][0].update(start=1 + 1 / 30))
        self.fixture.blocked('SHOT_PACING')

    def test_nominal_style_maximum_does_not_hide_native_window(self):
        self.continuous(native=True)
        self.native_window()
        self.pacing(boundaries=[])
        self.fixture.edit('qa/style-validation.json', lambda style: style.update(maximumShotSeconds=2.2))
        self.fixture.blocked('SHOT_PACING_METRICS')

    def test_supported_legacy_native_passage_keeps_existing_segment_diagnostic(self):
        self.continuous(native=True)
        self.native_window()
        self.fixture.edit('qa/style-validation.json', lambda style: style.update(maximumShotSeconds=2.2))
        result = self.fixture.result()
        self.assertEqual(result['status'], 'READY_TO_PUBLISH', result['blockedReasons'])
        self.assertEqual(result['shotPacing']['maximumShotSeconds'], 4.4)
        self.assertEqual(result['shotPacing']['legacyNativeSegmentMetrics'], ['maximumShotSeconds'])

    def test_native_compatibility_cannot_conceal_ordinary_continuous_hold(self):
        self.continuous(native=True)
        self.native_window()
        self.fixture.change_shots(lambda shots: shots[5].update(sourceStart=shots[4]['sourceStart'] + 2.2))
        self.fixture.edit('qa/style-validation.json', lambda style: style.update(maximumShotSeconds=2.2))
        self.fixture.blocked('SHOT_PACING')
        self.fixture.blocked('SHOT_PACING_METRICS')

    def test_narration_overlap_disqualifies_native_listening(self):
        self.continuous(native=True)
        self.native_window()
        self.fixture.edit('qa/audio-plan.json', lambda audio: audio.update(speechWindows=[[0, 2]]))
        self.fixture.blocked('SHOT_PACING')

    def test_missing_exact_waveform_range_cannot_claim_native_listening(self):
        self.continuous(native=True)
        self.native_window()
        self.fixture.edit('qa/speech-verification.json', lambda speech:
                          speech['nativeWaveformChecks'][0].pop('outputStart'))
        self.fixture.blocked('SHOT_PACING')

    def test_low_native_waveform_correlation_cannot_claim_listening(self):
        self.continuous(native=True)
        self.native_window()
        self.fixture.edit('qa/speech-verification.json', lambda speech:
                          speech['nativeWaveformChecks'][0].update(correlation=.8))
        self.fixture.blocked('SHOT_PACING')

    def test_stale_native_export_cannot_claim_listening(self):
        self.continuous(native=True)
        self.native_window()
        self.fixture.edit('qa/speech-verification.json', lambda speech: speech.update(videoSha256='0' * 64))
        self.fixture.blocked('SHOT_PACING')

    def test_existing_native_array_range_schema_is_supported(self):
        self.continuous(native=True)
        self.native_window()
        self.fixture.edit('qa/source-audit.json', lambda audit: audit['nativeWindows'][0].update(
            naturalSpeed=1, originalOrderPreserved=True, shotIds=[1, 2]))
        self.fixture.edit('qa/speech-verification.json', lambda speech: speech.update(nativeWaveformChecks=[
            {'sourceKey': 'original', 'outputRangeSeconds': [1, 5.4], 'sourceRangeSeconds': [3, 7.4],
             'correlation': .99, 'synchronizedToArchivalSource': True}]))
        self.fixture.edit('qa/production-review.json', lambda review: review['evidenceHashes'].update(
            sourceAudit=self.fixture.sha('qa/source-audit.json'), speechAudit=self.fixture.sha('qa/speech-verification.json')))
        self.assertEqual(self.fixture.result()['status'], 'READY_TO_PUBLISH')

    def test_real_ffmpeg_pixels_match_only_exact_current_export_frame(self):
        video = self.p / 'output/test-pacing-only.mp4'
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i',
                        'color=c=red:s=1080x1920:r=30:d=0.1', '-f', 'lavfi', '-i',
                        'color=c=blue:s=1080x1920:r=30:d=0.1', '-filter_complex',
                        '[0:v][1:v]concat=n=2:v=1:a=0', '-filter_complex_threads', '1',
                        '-c:v', 'libx264', '-threads', '1', '-preset', 'ultrafast',
                        '-pix_fmt', 'yuv420p', str(video)], check=True, capture_output=True)
        image = self.p / 'qa/test-pacing-only.png'
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-threads', '1', '-i', str(video),
                        '-vf', 'select=eq(n\\,0)', '-frames:v', '1', '-pix_fmt', 'rgb24',
                        '-threads', '1', str(image)], check=True, capture_output=True)
        self.assertEqual(frame_rgb_digest(video, 0), frame_rgb_digest(image))
        self.assertNotEqual(frame_rgb_digest(video, 5), frame_rgb_digest(image))
        batch = frame_rgb_digests(video, [5, 0, 5])
        self.assertEqual(batch, {frame: frame_rgb_digest(video, frame) for frame in (0, 5)})
        with self.assertRaises(ValueError):
            frame_rgb_digests(video, [999])
        with self.assertRaises(ValueError):
            frame_rgb_digest(self.p / 'qa/inspect-opening.jpg')


class FramePixelBatchTests(unittest.TestCase):
    frame_bytes = 1080 * 1920 * 3

    def test_sorted_unique_frames_are_extracted_in_one_fresh_decode(self):
        payloads = [b'A' * self.frame_bytes, b'B' * self.frame_bytes]
        def run(command, **kwargs):
            self.assertIn('select=eq(n\\,0)+eq(n\\,2)', command)
            self.assertIn('-xerror', command)
            self.assertEqual(command[command.index('-vsync') + 1], '0')
            self.assertEqual(command[command.index('-frames:v') + 1], '3')
            kwargs['stdout'].write(b''.join(payloads))
            return subprocess.CompletedProcess(command, 0, stderr=b'')
        with patch('validate.subprocess.run', side_effect=run) as decoder:
            result = frame_rgb_digests('TEST ONLY', [2, 0, 2])
        self.assertEqual(decoder.call_count, 1)
        self.assertEqual(result, {frame: hashlib.sha256(payload).hexdigest()
                                  for frame, payload in zip((0, 2), payloads)})

    def test_empty_frame_request_needs_no_decode(self):
        with patch('validate.subprocess.run') as decoder:
            self.assertEqual(frame_rgb_digests('TEST ONLY', []), {})
        decoder.assert_not_called()

    def test_malformed_frame_indices_are_rejected_before_deduplication(self):
        for frames in ([1, True], [-1], [1.0], ['1']):
            with self.subTest(frames=frames), patch('validate.subprocess.run') as decoder:
                with self.assertRaises(ValueError):
                    frame_rgb_digests('TEST ONLY', frames)
                decoder.assert_not_called()

    def test_partial_extra_missing_or_error_output_is_rejected(self):
        for size, stderr in ((0, b''), (self.frame_bytes - 1, b''),
                             (self.frame_bytes + 1, b''), (self.frame_bytes * 2, b''),
                             (self.frame_bytes, b'actual decode error')):
            with self.subTest(size=size, stderr=stderr):
                def run(command, **kwargs):
                    kwargs['stdout'].truncate(size)
                    kwargs['stdout'].seek(size)
                    return subprocess.CompletedProcess(command, 0, stderr=stderr)
                with patch('validate.subprocess.run', side_effect=run), self.assertRaises(ValueError):
                    frame_rgb_digests('TEST ONLY', [0])

    def test_ffmpeg_failure_is_not_accepted(self):
        failure = subprocess.CalledProcessError(1, 'ffmpeg', stderr=b'decode failed')
        with patch('validate.subprocess.run', side_effect=failure), self.assertRaises(subprocess.CalledProcessError):
            frame_rgb_digests('TEST ONLY', [0])

    def test_large_request_is_bounded_and_second_batch_failure_is_not_accepted(self):
        batches = []
        def run(command, **kwargs):
            limit = int(command[command.index('-frames:v') + 1])
            batches.append(limit)
            if len(batches) == 2:
                raise subprocess.CalledProcessError(1, command, stderr=b'late decode failure')
            kwargs['stdout'].truncate((limit - 1) * self.frame_bytes)
            kwargs['stdout'].seek((limit - 1) * self.frame_bytes)
            return subprocess.CompletedProcess(command, 0, stderr=b'')
        with patch('validate.subprocess.run', side_effect=run), self.assertRaises(subprocess.CalledProcessError):
            frame_rgb_digests('TEST ONLY', range(21))
        self.assertEqual(batches, [21, 2])


if __name__ == '__main__':
    unittest.main()
