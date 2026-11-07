"""Synthetic, offline guards for a normal-return correction within repair one."""
import importlib.util
import json
import os
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('post_review_correction_control', BASE / 'scripts/control.py')
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)


class PostReviewCorrectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.root = self.work / 'reel-autopilot'
        self.rid = C.POST_REVIEW_CORRECTION_RUN
        self.folder = self.root / 'runs' / self.rid
        self.project = self.work / C.PARTIAL_REPAIR_PROJECTS[self.rid]
        for name in ('state', 'runs', 'config', 'production', 'storage'):
            (self.root / name).mkdir(parents=True)
        self.folder.mkdir()
        self.clock = datetime(2026, 10, 8, 12, tzinfo=timezone.utc)
        self.cfg = {'enabled': True, 'timezone': 'UTC', 'producerQueueTarget': 2,
                    'maximumProductionAttemptsPerDay': 12, 'maxDiskMBPerProject': 350,
                    'minFreeDiskMB': 1500, 'model': 'offline', 'reasoningEffort': 'high',
                    'maxProductionMinutes': 95, 'maxReviewMinutes': 20,
                    'reviewModel': 'offline-review', 'reviewReasoningEffort': 'high'}
        self.focus = {'id': 'beatles-only', 'artist': 'The Beatles', 'focusSha256': 'f' * 64}
        self.calls = []
        for mock in (patch.object(C, 'ROOT', self.root), patch.object(C, 'WORK', self.work),
                     patch.object(C, 'NOW', lambda: self.clock),
                     patch.object(C, 'assert_enabled', return_value=self.cfg),
                     patch.object(C, '_owner_artist_focus', return_value=(self.focus, 'retained brief')),
                     patch.object(C, '_blocked_project_process_snapshot', return_value={'stoppedProducerAndProjectProcesses': True}),
                     patch.object(C.shutil, 'disk_usage', return_value=types.SimpleNamespace(free=4 * 1024**3)),
                     patch.object(C, 'notify'),
                     patch.object(C, 'worker', side_effect=lambda *args, **kwargs: self.calls.append(args))):
            mock.start()
            self.addCleanup(mock.stop)
        self.save(self.root / 'config/settings.json', self.cfg)
        self.save(self.root / 'config/authorization.json', {'authorized': True})
        self.file(self.root / 'production/worker-prompt.md', b'Offline canonical producer contract')
        for name in ('src/index.ts', 'src/Root.tsx', 'src/Video.tsx', 'src/Captions.tsx',
                     'public/audio/final-mix.m4a', 'public/audio/narration.mp3',
                     'public/source/source.mp4', 'public/clips/s00.mp4', 'public/fonts/Anton.ttf',
                     'scripts/render.py', 'package.json', 'package-lock.json', 'tsconfig.json'):
            self.file(self.project / name, name.encode())
        source = {'key': 'film', 'file': 'public/source/source.mp4',
                  'url': 'https://example.test/exact-session', 'sha256': C.sha(self.project / 'public/source/source.mp4')}
        self.save(self.project / 'research/sources.json', {'sources': [source]})
        self.save(self.project / 'research/source-map.json', {'clauses': [
            {'text': 'Ringo rises', 'sourceKey': 'film', 'sourceUrl': source['url'],
             'sourceSha256': source['sha256'], 'support': 'Exact original session', 'shotIds': ['s00'], 'uncertainties': []}]})
        self.shot = {'id': 's00', 'startFrame': 0, 'endFrame': 939, 'src': 'clips/s00.mp4',
                     'sourceKey': 'film', 'sourceFile': source['file'], 'sourceUrl': source['url']}
        self.shots = [dict(self.shot, endFrame=538)]
        for name, start, end, x in (('s08', 538, 837, 832), ('s09', 837, 939, 220)):
            self.shots.append(dict(self.shot, id=name, startFrame=start, endFrame=end,
                sourceStart=43.8 + (start - 381) / 30, preRange=[start - 381, end - 381],
                mediaTrimBefore=start - 381, crop={'w': 608, 'h': 1080, 'x': x, 'y': 0},
                reason='Original performer view', native=True, captionY=1280))
        self.plan = {'fps': 30, 'durationFrames': 939, 'durationSeconds': 31.3, 'shots': self.shots}
        self.save(self.project / 'research/final-edit-plan.json', self.plan)
        self.save(self.project / 'src/timeline.json', self.shots)
        self.captions = [{'text': ' Original', 'startMs': 100, 'endMs': 400}]
        self.captions += [{'text': text, 'startMs': start, 'endMs': end, 'timestampMs': None, 'confidence': .8}
            for text, start, end in ((' Well', 29800, 30460), (" that's", 30460, 30700),
                                    (' me', 30700, 30920), (' finished.', 30920, 31160))]
        self.pages = [{'startMs': 60, 'endMs': 450, 'words': self.captions[:1],
                       'fontSize': 64, 'captionY': 1280, 'lines': [[0]], 'kind': 'speech'},
                      {'startMs': 29760, 'endMs': 31210, 'words': self.captions[-4:],
                       'fontSize': 64, 'captionY': 1280, 'lines': [[0, 1, 2, 3]], 'kind': 'speech'}]
        self.save(self.project / 'src/captions.json', self.captions)
        self.save(self.project / 'src/caption-pages.json', self.pages)
        self.save(self.project / 'research/autopilot-topic.json', {'artistTerms': ['The Beatles']})
        self.draft = {'title': 'Ringo fixture', 'youtubeTitle': 'Ringo fixture',
            'facebookDescription': 'Ringo says “Well, that’s me finished.” Source credit retained.',
            'youtubeDescription': 'Ringo says “Well, that’s me finished.” Original audio retained.',
            'tags': ['The Beatles'], 'coverFrameSeconds': .7}
        self.save(self.project / 'output/post-draft.json', self.draft)
        for frame in range(1, 940):
            self.file(self.project / f'public/frames/f{frame:05d}.jpg', f'synthetic original frame {frame}'.encode())
        self.refresh_frame_map()
        self.save(self.project / 'qa/production-provenance.json', {
            'schemaVersion': 1, 'lockedMap': {'file': 'research/source-map.json',
                'sha256': C.sha(self.project / 'research/source-map.json'), 'lockedAt': '2026-10-08T07:00:00Z'},
            'narrationArtifacts': [{'file': 'public/audio/narration.mp3',
                'sha256': C.sha(self.project / 'public/audio/narration.mp3'),
                'createdAt': '2026-10-08T07:01:00Z', 'recordedAt': '2026-10-08T07:02:00Z'}]})
        self.delivery = {'status': 'BLOCKED', 'published': False, 'video': '', 'cover': '',
                         'sha256': '', 'bytes': 0, 'durationSeconds': 0, 'title': 'Ringo fixture'}
        self.save(self.project / 'delivery.json', self.delivery)
        original = {'id': self.rid, 'status': 'BLOCKED', 'createdAt': '2026-10-08T06:45:05+00:00',
                    'updatedAt': '2026-10-08T11:00:00+00:00', 'productionAttempt': 1,
                    'productionWorkerGrantSeconds': 5700, 'producerModel': 'offline',
                    'artistFocus': self.focus, 'producerBlockedReasons': ['RENDER_DEADLINE'], 'title': 'Ringo fixture'}
        self.save(self.folder / 'run.json', original)
        self.save(self.folder / 'producer-result.json', {'status': 'BLOCKED', 'reason': 'Original incomplete render'})
        self.file(self.folder / 'producer.log', b'Original producer log')
        self.file(self.folder / 'producer-prompt.md', b'Original producer prompt')
        evidence = C._partial_project_evidence(self.project)
        baseline = self.folder / 'partial-repair-benchmark/baseline.mp4'
        self.candidate = self.folder / 'partial-repair-benchmark/candidate.mp4'
        self.file(baseline, b'synthetic baseline'); self.file(self.candidate, b'synthetic old completed export')
        self.old_sha = C.sha(self.candidate)
        mock = patch.object(C, 'POST_REVIEW_CORRECTION_SHA', self.old_sha)
        mock.start(); self.addCleanup(mock.stop)
        browser = self.folder / 'runtime/browser'; renderer = self.folder / 'runtime/renderer.py'
        self.file(browser, b'synthetic browser'); self.file(renderer, b'synthetic renderer')
        required = ('src/index.ts', 'src/Root.tsx', 'src/Video.tsx', 'src/Captions.tsx',
                    'src/timeline.json', 'src/captions.json', 'src/caption-pages.json',
                    'scripts/render.py', 'package.json', 'package-lock.json', 'tsconfig.json')
        proof = {'schemaVersion': 1, 'kind': 'partial_repair_throughput', 'status': 'PASS',
                 'runId': self.rid, 'projectPath': str(self.project), 'checkedAt': '2026-10-08T11:00:00Z',
                 'finalFrames': 939, 'repairWorkerSeconds': 2100, 'qaReserveSeconds': 900,
                 'measurementMode': 'full_timeline', 'estimatedRenderSeconds': 37,
                 'codeSha256': {str(self.project / name): evidence[str(self.project / name)] for name in required},
                 'browserExecutable': str(browser), 'rendererRuntimeFiles': [str(renderer)],
                 'runtimeSha256': {str(browser): C.sha(browser), str(renderer): C.sha(renderer)}}
        for label, video, frames, elapsed in (('baseline', baseline, 12, 100), ('candidate', self.candidate, 939, 37)):
            proof[label] = {'command': ['verified-render', '--browser-executable=' + str(browser)],
                'frames': frames, 'elapsedSeconds': elapsed, 'returncode': 0, 'fullDecode': True,
                'videoPath': str(video), 'videoSha256': C.sha(video)}
        full = self.folder / 'partial-repair-benchmark/full.json'
        self.save(full, {'kind': 'full_timeline_caption_strip_measurement', 'status': 'PASS',
            'technicalOnly': True, 'productionQa': False, 'releaseApproval': False,
            'runId': self.rid, 'projectPath': str(self.project), 'videoSha256': self.old_sha,
            'decodedFrames': 939, 'sourceTimelineFrames': 939, 'width': 1080, 'height': 1920, 'fps': 30,
            'fullDecode': True, 'audioPacketIdentity': True, 'protectedInputsUnchanged': True,
            'captionComponentSha256': C.sha(self.project / 'src/Captions.tsx'),
            'exactAlphaEquivalence': True, 'allCaptionStatesInkMeasured': True,
            'captionInkUncropped': True, 'totalElapsedSeconds': 37})
        proof['fullTimelineVerification'] = {'path': str(full), 'sha256': C.sha(full)}
        throughput = self.folder / 'partial-repair-throughput.json'; self.save(throughput, proof)
        partial_path = self.root / 'state/partial-repair-requests' / (self.rid + '.json')
        partial = {'schemaVersion': 1, 'kind': 'owner_partial_project_repair', 'authorized': True,
            'runId': self.rid, 'projectPath': str(self.project), 'exactUserInstruction': C.PARTIAL_REPAIR_INSTRUCTION,
            'requestedAt': '2026-10-08T11:00:00Z', 'expiresAt': '2026-10-08T23:00:00Z',
            'runSha256': C.sha(self.folder / 'run.json'), 'maximumAdoptions': 1,
            'requestSameRunRepair': True, 'allowPublication': False, 'qualityExceptionUsed': False,
            'authorizationSha256': C.sha(self.root / 'config/authorization.json'),
            'settingsSha256': C.sha(self.root / 'config/settings.json'), 'evidenceSha256': evidence,
            'immutableInputsSha256': C._partial_immutable_inputs(self.project, evidence),
            'historicalRecordsSha256': C._partial_history(self.folder), 'throughputProofSha256': C.sha(throughput)}
        self.save(partial_path, partial)
        partial_audit = self.folder / 'partial-repair-request-audit.json'
        self.save(partial_audit, {'kind': 'partial_repair_request_audit', 'runId': self.rid,
            'projectPath': str(self.project), 'requestPath': str(partial_path),
            'requestSha256': C.sha(partial_path), 'exactUserInstruction': C.PARTIAL_REPAIR_INSTRUCTION,
            'originalRun': original, 'originalRunSha256': partial['runSha256'],
            'evidenceSha256': evidence, 'immutableInputsSha256': partial['immutableInputsSha256'],
            'historicalRecordsSha256': partial['historicalRecordsSha256'],
            'throughputProofSha256': partial['throughputProofSha256'], 'throughput': proof})
        self.file(self.project / 'output/reel.mp4', self.candidate.read_bytes())
        self.save(self.project / 'delivery.json', dict(self.delivery, sha256=self.old_sha))
        self.run = dict(original, projectPath=str(self.project), videoSha256=self.old_sha,
            repairAttempts=1, repairRequested=False, repairStartedAt='2026-10-08T11:34:53.813931Z',
            repairReason='Retained original work', producerPhaseActive=False,
            producerPhase={'runId': self.rid, 'phase': 'independent_review', 'workerGrantSeconds': 1200,
                'phaseStartedAt': '2026-10-08T11:44:40.029184Z', 'invocationId': 'a' * 32, 'serviceMainPID': 12345},
            partialRepairRequest={'requestPath': str(partial_path), 'requestSha256': C.sha(partial_path),
                'auditPath': str(partial_audit), 'auditSha256': C.sha(partial_audit)})
        self.save(self.folder / 'run.json', self.run)
        self.save(self.folder / 'repair-result.json', {'status': 'READY_FOR_REVIEW', 'projectPath': str(self.project),
            'videoPath': str(self.project / 'output/reel.mp4'), 'videoSha256': self.old_sha,
            'durationSeconds': 31.3, 'blockedReasons': []})
        self.file(self.folder / 'repair.log', ('COORDINATOR WORKER TIME BOUND:\n' + json.dumps({
            'hardDeadlineUtc': '2026-10-08T12:09:53.818477Z', 'handoffByUtc': '2026-10-08T12:07:53.818477Z',
            'maximumWorkerSeconds': 2100}) + '\nNormal completed handoff').encode())
        self.review = {'status': 'BLOCKED', 'videoSha256': self.old_sha, 'reviewedAt': '2026-10-08T11:54:25Z',
            'reviewer': {'role': 'independent_codex_reviewer', 'runId': self.rid + '-independent-review'},
            'unresolvedIssues': ['PAYOFF_ACTION_CROPPED: actual rise omitted', 'NATIVE_QUOTE_WORD_UNRESOLVED: remove unsupported interjection']}
        self.save(self.folder / 'reviewer-result.json', self.review)
        self.save(self.project / 'qa/production-review.json', self.review)
        self.file(self.folder / 'reviewer.log', b'Original reviewer log')
        self.file(self.folder / 'reviewer-prompt.md', b'Original independent review prompt')
        self.timing = self.project / 'qa/export-ending-context-beam5-asr.json'
        self.save(self.timing, {'fileSha256': self.old_sha, 'promptPolicy': 'No prompt or vocabulary supplied',
            'startSeconds': 28, 'segments': [{'words': [
                {'word': "That's", 'start': 2.66, 'end': 2.72, 'probability': .9282021224498749},
                {'word': 'me', 'start': 2.72, 'end': 2.90, 'probability': .9384981393814087},
                {'word': 'finished.', 'start': 2.90, 'end': 3.08, 'probability': .31874117255210876}]}]})
        helper = self.folder / 'correction-renderer/controller.py'; self.file(helper, b'synthetic owned correction helper')
        self.renderer_manifest = self.folder / 'correction-renderer/manifest.json'
        self.save(self.renderer_manifest, {'kind': 'post_review_correction_renderer', 'runId': self.rid,
            'projectPath': str(self.project), 'technicalOnly': True, 'allowedFrameRange': [774, 939],
            'frames': 939, 'width': 1080, 'height': 1920, 'fps': 30,
            'unchangedAudioSha256': C.sha(self.project / 'public/audio/final-mix.m4a'),
            'helperSha256': {str(helper): C.sha(helper)}, 'command': ['python3', str(helper)]})
        self.request_path = self.root / 'state/post-review-correction-requests' / (self.rid + '.json')
        budget = C._post_review_unused_budget(self.run, self.folder)
        self.request = {'schemaVersion': 1, 'kind': 'owner_post_review_correction', 'authorized': True,
            'runId': self.rid, 'projectPath': str(self.project), 'exactUserInstruction': C.PARTIAL_REPAIR_INSTRUCTION,
            'requestedAt': '2026-10-08T11:59:00Z', 'expiresAt': '2026-10-08T23:59:00Z',
            'runSha256': C.sha(self.folder / 'run.json'), 'partialRepairAuditSha256': C.sha(partial_audit),
            'repairResultSha256': C.sha(self.folder / 'repair-result.json'), 'repairLogSha256': C.sha(self.folder / 'repair.log'),
            'reviewerResultSha256': C.sha(self.folder / 'reviewer-result.json'), 'reviewerLogSha256': C.sha(self.folder / 'reviewer.log'),
            'producerReviewSha256': C.sha(self.project / 'qa/production-review.json'),
            'evidenceSha256': C._post_review_project_evidence(self.project),
            'authorizationSha256': C.sha(self.root / 'config/authorization.json'),
            'settingsSha256': C.sha(self.root / 'config/settings.json'), 'artistFocusSha256': self.focus['focusSha256'],
            'allowedFrameRange': [774, 939], 'maximumCorrections': 1, 'requestSameAttemptCorrection': True,
            'allowPublication': False, 'qualityExceptionUsed': False, 'requiresFreshProducerQA': True,
            'requiresIndependentReview': True, 'nativeWordTimingEvidence': {'path': str(self.timing), 'sha256': C.sha(self.timing)},
            'correctionRendererEvidence': {'path': str(self.renderer_manifest), 'sha256': C.sha(self.renderer_manifest)}}
        self.request.update({key: budget[key] for key in ('originalGrantSeconds', 'elapsedRepairWorkerSeconds', 'remainingRepairWorkerSeconds')})
        self.refresh_request()

    def file(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(value); path.chmod(0o600)

    def save(self, path, value):
        C.write(path, value); Path(path).chmod(0o600)

    def refresh_request(self):
        self.save(self.request_path, self.request)

    def refresh_frame_map(self):
        self.save(self.project / 'qa/predecoded-frame-inputs.json', {
            'frames': 939, 'fps': 30, 'sourceTimelineUnchanged': True,
            'planSha256': C.sha(self.project / 'research/final-edit-plan.json'),
            'frameFiles': {path.name: C.sha(path) for path in (self.project / 'public/frames').glob('*.jpg')}})

    def make_allowed_changes(self):
        plan = C.read(self.project / 'research/final-edit-plan.json')
        for shot in plan['shots']:
            if shot['id'] in ('s08', 's09'):
                shot['nativeCropTrack'] = C._post_review_crop_track(); shot['reason'] = 'Follow the actual rise'
        self.save(self.project / 'research/final-edit-plan.json', plan)
        self.save(self.project / 'src/timeline.json', plan['shots'])
        captions = json.loads(json.dumps(self.captions)); captions.pop(-4)
        for word, clocks, probability in zip(captions[-3:], ((30660, 30720), (30720, 30900), (30900, 31080)),
                (.9282021224498749, .9384981393814087, .31874117255210876)):
            word.update(startMs=clocks[0], endMs=clocks[1], confidence=probability)
        self.save(self.project / 'src/captions.json', captions)
        pages = json.loads(json.dumps(self.pages)); pages[-1].update(startMs=30620, endMs=31130,
            words=captions[-3:], lines=[[0, 1, 2]])
        self.save(self.project / 'src/caption-pages.json', pages)
        self.save(self.project / 'output/post-draft.json', {key: value.replace('Well, that’s me finished.', 'That’s me finished.')
            if key in ('facebookDescription', 'youtubeDescription') else value for key, value in self.draft.items()})
        self.file(self.project / 'public/frames/f00775.jpg', b'synthetic exact permitted reframe')
        self.refresh_frame_map()

    def bound_audit(self):
        self.invoke()
        return C.read(self.folder / 'post-review-correction-request-audit.json')

    def change_run(self, **changes):
        self.run.update(changes); self.save(self.folder / 'run.json', self.run)
        self.request['runSha256'] = C.sha(self.folder / 'run.json'); self.refresh_request()

    def invoke(self):
        return C.request_post_review_correction(self.rid, self.request_path)

    def refuse(self):
        before = (self.folder / 'run.json').read_bytes()
        with self.assertRaises((AssertionError, KeyError, ValueError, OSError, TypeError)):
            self.invoke()
        self.assertEqual((self.folder / 'run.json').read_bytes(), before)
        self.assertFalse((self.folder / 'post-review-correction-request-audit.json').exists())
        self.assertEqual(self.calls, [])

    def test_unused_budget_floors_conservative_normal_return_evidence(self):
        budget = C._post_review_unused_budget(self.run, self.folder)
        self.assertAlmostEqual(budget['elapsedRepairWorkerSeconds'], 586.215253)
        self.assertEqual(budget['remainingRepairWorkerSeconds'], 1513)
        self.assertTrue(budget['normalReturn']); self.assertFalse(budget['interruptionClaimed'])

    def test_binding_preserves_blocked_counts_and_every_historical_byte_without_launch(self):
        history = {name: Path(name).read_bytes() for name in C._post_review_history(self.folder)}
        before = dict(self.run); result = self.invoke(); saved = C.read(self.folder / 'run.json')
        self.assertEqual(result['status'], 'POST_REVIEW_CORRECTION_QUEUED')
        self.assertEqual(result['remainingRepairWorkerSeconds'], 1513)
        self.assertFalse(result['workerStarted']); self.assertFalse(result['publicationAuthorized'])
        self.assertEqual(self.calls, [])
        for key, value in before.items():
            if key != 'updatedAt': self.assertEqual(saved[key], value)
        self.assertEqual(saved['updatedAt'], self.clock.isoformat())
        self.assertTrue(saved['postReviewCorrectionRequested']); self.assertEqual(saved['status'], 'BLOCKED')
        audit_path = self.folder / 'post-review-correction-request-audit.json'; audit = C.read(audit_path)
        self.assertEqual(audit['originalRun'], before); self.assertEqual(audit_path.stat().st_mode & 0o777, 0o600)
        self.assertEqual((audit['newProductionAttempts'], audit['newRepairAttempts']), (0, 0))
        self.assertTrue(audit['normalReturn']); self.assertFalse(audit['interruptionClaimed'])
        for name, raw in history.items(): self.assertEqual(Path(name).read_bytes(), raw)

    def test_bound_request_cannot_replay_even_with_refreshed_outer_run_hash(self):
        self.invoke(); self.request['runSha256'] = C.sha(self.folder / 'run.json'); self.refresh_request()
        with self.assertRaisesRegex(AssertionError, 'already bound or consumed'): self.invoke()
        self.assertEqual(self.calls, [])

    def test_binding_crash_after_audit_cannot_replay(self):
        with patch.object(C, 'put', side_effect=RuntimeError('audit persisted; reservation failed')):
            with self.assertRaises(RuntimeError): self.invoke()
        with self.assertRaisesRegex(AssertionError, 'already bound or consumed'): self.invoke()
        self.assertEqual(self.calls, [])

    def test_no_added_grant_or_rounded_up_remaining_is_accepted(self):
        for key, value in (('originalGrantSeconds', 2101), ('elapsedRepairWorkerSeconds', 586),
                           ('remainingRepairWorkerSeconds', 1514), ('remainingRepairWorkerSeconds', 1513.8),
                           ('remainingRepairWorkerSeconds', True)):
            with self.subTest(key=key, value=value):
                old = self.request[key]; self.request[key] = value; self.refresh_request(); self.refuse()
                self.request[key] = old

    def test_private_request_rejects_symlink_hardlink_and_group_write(self):
        alias = self.request_path.with_suffix('.alias')
        os.link(self.request_path, alias); self.refuse(); alias.unlink()
        self.request_path.chmod(0o640); self.refuse(); self.request_path.chmod(0o600)
        self.request_path.rename(alias); self.request_path.symlink_to(alias); self.refuse()

    def test_request_expiry_future_naive_or_overlong_ttl_is_held(self):
        for changes in ({'expiresAt': self.clock.isoformat()}, {'requestedAt': (self.clock + timedelta(seconds=1)).isoformat()},
                        {'expiresAt': '2026-10-09T00:00:00Z'}, {'requestedAt': '2026-10-08T11:59:00'}):
            with self.subTest(changes=changes):
                old = dict(self.request); self.request.update(changes); self.refresh_request(); self.refuse(); self.request = old

    def test_unknown_fields_and_release_or_extra_correction_authority_are_held(self):
        for changes in ({'unknown': True}, {'allowPublication': True}, {'qualityExceptionUsed': True},
                        {'maximumCorrections': 2}, {'requiresIndependentReview': False}, {'requiresFreshProducerQA': False},
                        {'exactUserInstruction': 'publish anyway'}, {'authorized': False}, {'schemaVersion': True}):
            with self.subTest(changes=changes):
                old = dict(self.request); self.request.update(changes); self.refresh_request(); self.refuse(); self.request = old

    def test_changed_sources_audio_font_component_or_original_records_are_held(self):
        for path in (self.project / 'public/source/source.mp4', self.project / 'public/audio/final-mix.m4a',
                     self.project / 'public/audio/narration.mp3', self.project / 'research/source-map.json',
                     self.project / 'public/fonts/Anton.ttf', self.project / 'src/Captions.tsx',
                     self.folder / 'repair.log', self.folder / 'repair-result.json',
                     self.folder / 'reviewer-result.json', self.folder / 'reviewer.log'):
            with self.subTest(path=path.name):
                old = path.read_bytes(); self.file(path, b'changed'); self.refuse(); self.file(path, old)

    def test_changed_current_settings_or_authority_are_held(self):
        for path in (self.root / 'config/authorization.json', self.root / 'config/settings.json'):
            old = path.read_bytes(); self.file(path, b'{}'); self.refuse(); self.file(path, old)

    def test_interruption_other_attempt_active_producer_or_publication_scope_is_held(self):
        for changes in ({'repairAttempts': 2}, {'productionAttempt': 2}, {'repairResumeRequested': True},
                        {'producerPhaseActive': True}, {'producerServiceExit': {'serviceResult': 'signal'}},
                        {'publishStartedAt': self.clock.isoformat()}):
            with self.subTest(changes=changes):
                old = dict(self.run); self.change_run(**changes); self.refuse(); self.run = old; self.change_run()

    def test_publication_ledger_story_or_archive_evidence_is_held(self):
        paths = (self.root / 'state/publications.json', self.folder / 'facebook-stories/attempt.json',
                 self.root / 'storage/archives' / self.project.name)
        for path in paths:
            with self.subTest(path=path):
                self.save(path, [{'id': self.rid}] if path.name == 'publications.json' else {})
                self.refuse(); path.unlink()

    def test_changed_native_timing_renderer_or_wrong_frame_range_is_held(self):
        for path in (self.timing, self.renderer_manifest, self.folder / 'correction-renderer/controller.py'):
            old = path.read_bytes(); self.file(path, b'{}'); self.refuse(); self.file(path, old)
        self.request['allowedFrameRange'] = [777, 939]; self.refresh_request(); self.refuse()

    def test_supported_native_core_must_have_exact_unprompted_source_bound_clocks(self):
        self.assertEqual(C._post_review_timing(self.request, self.project, self.folder), [(30660, 30720), (30720, 30900), (30900, 31080)])
        original = C.read(self.timing)
        for change in ('prompted', 'other-audio', 'word-clock', 'missing-core'):
            with self.subTest(change=change):
                data = json.loads(json.dumps(original))
                if change == 'prompted': data['promptPolicy'] = 'Suggested Well'
                elif change == 'other-audio': data['fileSha256'] = '0' * 64
                elif change == 'word-clock': data['segments'][0]['words'][0]['start'] = 2.60
                else: data['segments'][0]['words'].pop()
                self.save(self.timing, data); self.request['nativeWordTimingEvidence']['sha256'] = C.sha(self.timing)
                with self.assertRaises(AssertionError): C._post_review_timing(self.request, self.project, self.folder)
        self.save(self.timing, original)

    def test_normal_worker_deadline_duplicate_budget_or_exhausted_time_is_held(self):
        original = (self.folder / 'repair.log').read_bytes()
        for raw in (b'No actual deadline', original + b'\n' + original, original.replace(b'2100', b'2101')):
            self.file(self.folder / 'repair.log', raw)
            with self.assertRaises(AssertionError): C._post_review_unused_budget(self.run, self.folder)
        self.file(self.folder / 'repair.log', original)
        phase = dict(self.run['producerPhase'], phaseStartedAt='2026-10-08T12:09:54Z')
        with self.assertRaises(AssertionError): C._post_review_unused_budget(dict(self.run, producerPhase=phase), self.folder)

    def test_original_review_timestamp_must_follow_its_phase_and_precede_now(self):
        for stamp in ('2026-10-08T11:44:39Z', '2026-10-08T12:00:01Z', '2026-10-08T11:54:25'):
            with self.subTest(stamp=stamp):
                self.save(self.folder / 'reviewer-result.json', dict(self.review, reviewedAt=stamp))
                self.save(self.project / 'qa/production-review.json', dict(self.review, reviewedAt=stamp))
                self.request['reviewerResultSha256'] = C.sha(self.folder / 'reviewer-result.json')
                self.request['producerReviewSha256'] = C.sha(self.project / 'qa/production-review.json')
                self.request['evidenceSha256'] = C._post_review_project_evidence(self.project)
                self.refresh_request(); self.refuse()

    def test_exact_semantic_crop_core_quote_and_frame_whitelist_is_accepted(self):
        audit = self.bound_audit(); self.make_allowed_changes()
        evidence = C._post_review_validate_changes(self.project, audit, self.request)
        self.assertEqual(evidence[str(self.project / 'public/frames/f00774.jpg')], audit['evidenceSha256'][str(self.project / 'public/frames/f00774.jpg')])
        self.assertNotEqual(evidence[str(self.project / 'public/frames/f00775.jpg')], audit['evidenceSha256'][str(self.project / 'public/frames/f00775.jpg')])
        self.assertEqual((self.project / 'public/audio/final-mix.m4a').read_bytes(), b'public/audio/final-mix.m4a')

    def test_semantic_guard_rejects_earlier_frames_source_audio_font_or_new_input(self):
        audit = self.bound_audit(); self.make_allowed_changes()
        for relative in ('public/frames/f00774.jpg', 'public/source/source.mp4', 'public/audio/final-mix.m4a',
                         'public/fonts/Anton.ttf', 'src/Captions.tsx', 'research/source-map.json'):
            with self.subTest(relative=relative):
                path = self.project / relative; old = path.read_bytes(); self.file(path, b'changed')
                with self.assertRaises(AssertionError): C._post_review_validate_changes(self.project, audit, self.request)
                self.file(path, old)
        self.file(self.project / 'public/new-source.mp4', b'unapproved source')
        with self.assertRaisesRegex(AssertionError, 'unapproved'): C._post_review_validate_changes(self.project, audit, self.request)

    def test_semantic_guard_keeps_shot_ids_source_clocks_ranges_static_crop_and_duration(self):
        audit = self.bound_audit(); self.make_allowed_changes(); original = C.read(self.project / 'research/final-edit-plan.json')
        for kind in ('id', 'startFrame', 'sourceStart', 'preRange', 'crop', 'track', 'duration', 'earlier'):
            with self.subTest(kind=kind):
                plan = json.loads(json.dumps(original)); shot = plan['shots'][1]
                if kind == 'track': shot['nativeCropTrack']['segments'][0]['startNativeFrame'] = 394
                elif kind == 'duration': plan['durationFrames'] = 940
                elif kind == 'earlier': plan['shots'][0]['reason'] = 'Changed earlier view'
                elif kind == 'crop': shot['crop']['x'] = 220
                elif kind == 'preRange': shot['preRange'][0] += 1
                elif kind == 'id': shot['id'] = 'new-shot'
                else: shot[kind] += 1
                self.save(self.project / 'research/final-edit-plan.json', plan); self.save(self.project / 'src/timeline.json', plan['shots'])
                with self.assertRaises(AssertionError): C._post_review_validate_changes(self.project, audit, self.request)
        self.save(self.project / 'research/final-edit-plan.json', original)

    def test_semantic_guard_keeps_stock_words_native_core_timings_font_and_page_position(self):
        audit = self.bound_audit(); self.make_allowed_changes()
        originals = {name: C.read(self.project / name) for name in ('src/captions.json', 'src/caption-pages.json')}
        for name, kind in (('src/captions.json', 'stock'), ('src/captions.json', 'native-clock'),
                           ('src/captions.json', 'interjection'), ('src/caption-pages.json', 'font'),
                           ('src/caption-pages.json', 'y'), ('src/caption-pages.json', 'page-clock')):
            with self.subTest(kind=kind):
                data = json.loads(json.dumps(originals[name]))
                if kind == 'stock': data[0]['text'] = ' Invented'
                elif kind == 'native-clock': data[-3]['startMs'] = 30659
                elif kind == 'interjection': data.insert(-3, dict(data[-3], text=' Oh'))
                elif kind == 'font': data[-1]['fontSize'] = 65
                elif kind == 'y': data[-1]['captionY'] = 1281
                else: data[-1]['startMs'] = 30619
                self.save(self.project / name, data)
                with self.assertRaises(AssertionError): C._post_review_validate_changes(self.project, audit, self.request)
                self.save(self.project / name, originals[name])

    def test_semantic_metadata_allows_only_interjection_deletion(self):
        audit = self.bound_audit(); self.make_allowed_changes(); original = C.read(self.project / 'output/post-draft.json')
        for changes in ({'title': 'New story'}, {'tags': ['New artist']},
                        {'facebookDescription': self.draft['facebookDescription']},
                        {'youtubeDescription': 'New unsupported facts'}, {'newField': True}):
            with self.subTest(changes=changes):
                self.save(self.project / 'output/post-draft.json', dict(original, **changes))
                with self.assertRaises(AssertionError): C._post_review_validate_changes(self.project, audit, self.request)

    def test_native_confidence_is_exactly_bound_to_original_unprompted_asr_probability(self):
        audit = self.bound_audit(); self.make_allowed_changes()
        original = C.read(self.project / 'src/captions.json')
        probabilities = [.9282021224498749, .9384981393814087, .31874117255210876]
        self.assertEqual([word['confidence'] for word in original[-3:]], probabilities)
        self.assertEqual(original[:-3], self.captions[:-4])
        C._post_review_validate_changes(self.project, audit, self.request)
        for index in (-3, -2, -1):
            with self.subTest(word=index):
                altered = json.loads(json.dumps(original)); altered[index]['confidence'] = .8
                self.save(self.project / 'src/captions.json', altered)
                with self.assertRaises(AssertionError):
                    C._post_review_validate_changes(self.project, audit, self.request)
        self.save(self.project / 'src/captions.json', original)
        pages = C.read(self.project / 'src/caption-pages.json')
        self.assertEqual([word['confidence'] for word in pages[-1]['words']], probabilities)
        pages[-1]['words'][-1]['confidence'] = .8
        self.save(self.project / 'src/caption-pages.json', pages)
        with self.assertRaises(AssertionError): C._post_review_validate_changes(self.project, audit, self.request)

    def test_semantic_frame_map_requires_exact_939_hashes_and_current_plan(self):
        audit = self.bound_audit(); self.make_allowed_changes(); original = C.read(self.project / 'qa/predecoded-frame-inputs.json')
        for kind in ('missing-frame', 'wrong-hash', 'plan', 'clock'):
            with self.subTest(kind=kind):
                data = json.loads(json.dumps(original))
                if kind == 'missing-frame': data['frameFiles'].pop('f00939.jpg')
                elif kind == 'wrong-hash': data['frameFiles']['f00775.jpg'] = '0' * 64
                elif kind == 'plan': data['planSha256'] = '0' * 64
                else: data['fps'] = 29
                self.save(self.project / 'qa/predecoded-frame-inputs.json', data)
                with self.assertRaises(AssertionError): C._post_review_validate_changes(self.project, audit, self.request)

    def handoff_evidence(self, project):
        # This workflow fixture has synthetic media; semantic/authority guards are real.
        return {str(path): C.sha(path) for path in (project / 'output/reel.mp4', project / 'delivery.json',
            project / 'qa/production-review.json', project / 'qa/autopilot-gate.json') if path.exists()}

    def complete(self, worker_mutation=None, review_mutation=None, old_review_hash=False):
        reviews = []
        def worker(prompt, out, log, model, effort, minutes, *args, **kwargs):
            C._track_producer_worker(out, minutes)
            self.calls.append(prompt); run = C.read(self.folder / 'run.json')
            self.assertEqual(minutes * 60, 1513)
            self.assertEqual((run['productionAttempt'], run['repairAttempts']), (1, 1))
            self.assertFalse(run['postReviewCorrectionRequested'])
            self.assertEqual(run['postReviewCorrectionReservation']['workerSeconds'], 1513)
            self.assertEqual(os.environ['FLS_CANONICAL_PRODUCER_OWNED'], '1')
            deadline = datetime.fromisoformat(os.environ['FLS_CORRECTION_HARD_DEADLINE_UTC'])
            self.assertEqual((deadline - self.clock).total_seconds(), 1513)
            self.assertEqual(os.environ['FLS_CORRECTION_ARCHIVE_DIR'], str(self.folder / 'post-review-correction-preserved'))
            self.assertIn('returned normally', prompt); self.assertIn('never claim interruption', prompt)
            self.assertEqual(Path(out).name, 'post-review-correction-result.json')
            with C.lock('producer') as held: self.assertFalse(held)
            self.make_allowed_changes(); self.file(self.project / 'output/reel.mp4', b'synthetic corrected export')
            current = C.sha(self.project / 'output/reel.mp4')
            delivery = dict(self.delivery, video=str(self.project / 'output/reel.mp4'), sha256=current,
                            durationSeconds=31.3, producerQAComplete=True)
            self.save(self.project / 'delivery.json', delivery)
            if worker_mutation: worker_mutation()
            result = {'status': 'READY_FOR_REVIEW', 'projectPath': str(self.project),
                    'videoPath': delivery['video'], 'videoSha256': current, 'durationSeconds': 31.3,
                    'title': delivery['title'], 'blockedReasons': []}
            self.save(Path(out), result)
            self.file(Path(log), b'Synthetic normally completed correction handoff')
            return result
        def review(run, config, review_label=None):
            C._track_producer_worker(self.folder / 'reviewer-post-review-correction-result.json', config['maxReviewMinutes'])
            C._adopt_producer_phase(run)
            reviews.append(review_label)
            current = self.old_sha if old_review_hash else C.sha(self.project / 'output/reel.mp4')
            self.save(self.project / 'qa/production-review.json', {'status': 'PASS', 'videoSha256': current})
            self.save(self.project / 'qa/autopilot-gate.json', {'status': 'READY_TO_PUBLISH', 'videoSha256': current})
            if review_mutation: review_mutation()
        with patch.dict(os.environ, {'INVOCATION_ID': 'b' * 32}), patch.object(C, 'worker', side_effect=worker), \
                patch.object(C, 'review_project', side_effect=review), \
                patch.object(C, '_review_handoff_evidence', side_effect=self.handoff_evidence):
            with C.lock('producer') as held:
                self.assertTrue(held); result = C._post_review_correction_locked(self.rid, self.cfg)
        return result, reviews

    def recovery_fixture(self):
        # Reproduce the already completed worker followed by the historical coordinator bug.
        # This injected old assertion establishes the saved handoff; recovery guards are real.
        for name in ('repair-pacing-frames.py.log', 'typecheck-final.log',
                     'typecheck.log', 'repair-music-identity.py.log'):
            self.file(self.project / 'qa' / name, b'')
        self.request['evidenceSha256'] = C._post_review_project_evidence(self.project)
        self.refresh_request(); self.bound_audit()
        with patch.object(C, '_post_review_preserved_matches',
                side_effect=AssertionError('Preserved failed delivery exceeds its size bound or is empty')):
            blocked, reviews = self.complete()
        self.assertEqual(blocked['status'], 'BLOCKED'); self.assertEqual(reviews, [])
        self.assertEqual(len(self.calls), 1)
        self.finished_reservation = json.loads(json.dumps(blocked['postReviewCorrectionReservation']))
        self.original_history = C._post_review_history(self.folder)
        self.corrected_sha = C.sha(self.project / 'output/reel.mp4')
        mock = patch.object(C, 'POST_REVIEW_CORRECTION_REVIEW_SHA', self.corrected_sha)
        mock.start(); self.addCleanup(mock.stop)
        self.recovery_path = self.root / 'state/post-review-correction-review-requests' / (self.rid + '.json')
        self.recovery = {'schemaVersion': 1, 'kind': 'owner_post_review_correction_review',
            'authorized': True, 'runId': self.rid, 'projectPath': str(self.project),
            'exactUserInstruction': C.POST_REVIEW_CORRECTION_REVIEW_INSTRUCTION,
            'requestedAt': self.clock.isoformat(), 'expiresAt': '2026-10-08T23:59:00Z',
            'runSha256': C.sha(self.folder / 'run.json'),
            'correctionRequestSha256': C.sha(self.request_path),
            'correctionAuditSha256': C.sha(self.folder / 'post-review-correction-request-audit.json'),
            'correctionReservationSha256': C._post_review_json_sha(self.finished_reservation),
            'correctionResultSha256': C.sha(self.folder / 'post-review-correction-result.json'),
            'correctionLogSha256': C.sha(self.folder / 'post-review-correction.log'),
            'videoSha256': self.corrected_sha,
            'handoffEvidenceSha256': self.handoff_evidence(self.project),
            'authorizationSha256': C.sha(self.root / 'config/authorization.json'),
            'settingsSha256': C.sha(self.root / 'config/settings.json'),
            'maximumReviews': 1, 'maximumReviewSeconds': 1200,
            'allowProduction': False, 'allowRender': False, 'allowPublication': False,
            'qualityExceptionUsed': False, 'requiresIndependentReview': True}
        self.save(self.recovery_path, self.recovery)

    def bind_recovery(self):
        with patch.object(C, '_post_review_correction_handoff', side_effect=self.handoff_evidence):
            return C.request_post_review_correction_review(self.rid, self.recovery_path)

    def refuse_recovery(self):
        before = (self.folder / 'run.json').read_bytes()
        with self.assertRaises((AssertionError, KeyError, ValueError, OSError, TypeError)):
            self.bind_recovery()
        self.assertEqual((self.folder / 'run.json').read_bytes(), before)
        self.assertEqual(len(self.calls), 1)

    def finish_recovery(self, mutation=None, old_review_hash=False):
        reviews = []
        def review(run, config, review_label=None):
            C._track_producer_worker(self.folder / 'reviewer-post-review-correction-recovery-result.json',
                                    config['maxReviewMinutes'])
            C._adopt_producer_phase(run); reviews.append(review_label)
            self.assertEqual(config['maxReviewMinutes'] * 60, 1200)
            self.assertEqual(run['postReviewCorrectionReservation'], self.finished_reservation)
            current = self.old_sha if old_review_hash else self.corrected_sha
            self.save(self.project / 'qa/production-review.json', {'status': 'PASS', 'videoSha256': current})
            self.save(self.project / 'qa/autopilot-gate.json', {'status': 'READY_TO_PUBLISH', 'videoSha256': current})
            if mutation: mutation()
        with patch.dict(os.environ, {'INVOCATION_ID': 'c' * 32}), \
                patch.object(C, '_post_review_correction_handoff', side_effect=self.handoff_evidence), \
                patch.object(C, 'worker', side_effect=AssertionError('Review-only recovery must not launch a producer')) as worker, \
                patch.object(C, 'review_project', side_effect=review):
            with C.lock('producer') as held:
                self.assertTrue(held); result = C._post_review_correction_review_locked(self.rid, self.cfg)
        self.assertEqual(worker.call_count, 0); self.assertEqual(len(self.calls), 1)
        return result, reviews

    def test_consumption_spends_only_1513_and_preserves_old_export_review_and_history(self):
        self.bound_audit(); history = C._post_review_history(self.folder); result, reviews = self.complete()
        self.assertEqual(result['status'], 'READY'); self.assertEqual(reviews, ['post-review-correction'])
        self.assertEqual((result['productionAttempt'], result['repairAttempts']), (1, 1))
        self.assertEqual(result['remainingPostReviewCorrectionSeconds'], 0)
        self.assertEqual(result['postReviewCorrectionReservation']['outcome'], 'ready')
        self.assertNotEqual(result['videoSha256'], self.old_sha); self.assertEqual(C._post_review_history(self.folder), history)
        preserved = self.folder / 'post-review-correction-preserved'
        self.assertEqual(C.sha(preserved / 'output/reel.mp4'), self.old_sha)
        self.assertEqual(C.read(preserved / 'qa/production-review.json'), self.review)
        with patch.dict(os.environ, {'INVOCATION_ID': 'b' * 32}):
            with self.assertRaisesRegex(AssertionError, 'already consumed'): C._post_review_correction_locked(self.rid, self.cfg)
        self.assertEqual(len(self.calls), 1)

    def test_completed_handoff_keeps_real_empty_historical_logs_and_reviews_once(self):
        names = ('repair-pacing-frames.py.log', 'typecheck-final.log',
                 'typecheck.log', 'repair-music-identity.py.log')
        for name in names: self.file(self.project / 'qa' / name, b'')
        self.request['evidenceSha256'] = C._post_review_project_evidence(self.project)
        self.refresh_request(); self.bound_audit()
        history = C._post_review_history(self.folder)
        result, reviews = self.complete()
        self.assertEqual(result['status'], 'READY')
        self.assertEqual(reviews, ['post-review-correction']); self.assertEqual(len(self.calls), 1)
        self.assertEqual(C._post_review_history(self.folder), history)
        self.assertEqual(result['postReviewCorrectionReservation']['workerSeconds'], 1513)
        for name in names:
            retained = self.folder / 'post-review-correction-preserved/qa' / name
            self.assertEqual(retained.read_bytes(), b'')
            self.assertEqual(C.sha(retained), 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855')
            self.assertEqual(retained.stat().st_mode & 0o777, 0o600)
            self.assertEqual(retained.stat().st_nlink, 1)

    def empty_preserved(self):
        path = self.folder / 'post-review-correction-preserved/qa/typecheck.log'
        self.file(path, b'')
        return path, {str(path): C.sha(path)}

    def test_preserved_empty_file_requires_exact_hash_and_private_regular_identity(self):
        _, preserved = self.empty_preserved()
        C._post_review_preserved_matches(self.folder, preserved)

    def test_preserved_empty_file_rejects_group_write_and_nonprivate_permissions(self):
        path, preserved = self.empty_preserved()
        for mode in (0o660, 0o640, 0o604):
            with self.subTest(mode=oct(mode)):
                path.chmod(mode)
                with self.assertRaises((AssertionError, OSError)):
                    C._post_review_preserved_matches(self.folder, preserved)
        path.chmod(0o600)

    def test_preserved_empty_file_rejects_symlink_even_when_target_hash_matches(self):
        path, preserved = self.empty_preserved()
        outside = self.folder / 'same-empty.log'; self.file(outside, b'')
        path.unlink(); path.symlink_to(outside)
        with self.assertRaises((AssertionError, OSError)):
            C._post_review_preserved_matches(self.folder, preserved)

    def test_preserved_empty_file_rejects_hardlink_even_when_map_hash_matches(self):
        path, preserved = self.empty_preserved()
        os.link(path, self.folder / 'same-empty.alias')
        with self.assertRaises((AssertionError, OSError)):
            C._post_review_preserved_matches(self.folder, preserved)

    def test_preserved_empty_file_rejects_unknown_extra_empty_history(self):
        _, preserved = self.empty_preserved()
        self.file(self.folder / 'post-review-correction-preserved/qa/unbound.log', b'')
        with self.assertRaises(AssertionError): C._post_review_preserved_matches(self.folder, preserved)

    def test_preserved_empty_file_rejects_changed_hash_or_changed_bytes(self):
        path, preserved = self.empty_preserved()
        with self.assertRaises(AssertionError):
            C._post_review_preserved_matches(self.folder, {str(path): '0' * 64})
        self.file(path, b'changed history')
        with self.assertRaises(AssertionError): C._post_review_preserved_matches(self.folder, preserved)

    def test_preserved_empty_file_rejects_noncanonical_map_path(self):
        path, preserved = self.empty_preserved()
        alias = str(path.parent / '..' / 'qa' / path.name)
        with self.assertRaises(AssertionError):
            C._post_review_preserved_matches(self.folder, {alias: preserved[str(path)]})

    def test_consumption_requires_canonical_invocation_and_exact_review_grant(self):
        self.bound_audit(); before = (self.folder / 'run.json').read_bytes()
        with patch.dict(os.environ, {'INVOCATION_ID': ''}):
            with self.assertRaisesRegex(AssertionError, 'canonical'): C._post_review_correction_locked(self.rid, self.cfg)
        with patch.dict(os.environ, {'INVOCATION_ID': 'b' * 32}):
            with self.assertRaises(AssertionError): C._post_review_correction_locked(self.rid, dict(self.cfg, maxReviewMinutes=21))
        self.assertEqual((self.folder / 'run.json').read_bytes(), before); self.assertEqual(self.calls, [])

    def test_consumption_prelaunch_source_or_request_drift_reserves_no_budget(self):
        self.bound_audit(); before = (self.folder / 'run.json').read_bytes()
        for path in (self.project / 'public/source/source.mp4', self.request_path,
                     self.folder / 'post-review-correction-request-audit.json'):
            with self.subTest(path=path.name):
                old = path.read_bytes(); self.file(path, b'changed')
                with patch.dict(os.environ, {'INVOCATION_ID': 'b' * 32}):
                    with self.assertRaises((AssertionError, ValueError)): C._post_review_correction_locked(self.rid, self.cfg)
                self.assertEqual((self.folder / 'run.json').read_bytes(), before); self.assertEqual(self.calls, [])
                self.file(path, old)

    def test_consumption_reservation_write_failure_never_launches_worker(self):
        self.bound_audit(); before = (self.folder / 'run.json').read_bytes(); put = C.put
        def fail(run):
            if run['status'] == 'REVIEWING': raise OSError('Offline durable reservation failure')
            return put(run)
        with patch.dict(os.environ, {'INVOCATION_ID': 'b' * 32}), patch.object(C, 'put', side_effect=fail):
            with self.assertRaises(OSError): C._post_review_correction_locked(self.rid, self.cfg)
        self.assertEqual((self.folder / 'run.json').read_bytes(), before); self.assertEqual(self.calls, [])

    def test_worker_failure_spends_reservation_once_without_new_attempt(self):
        self.bound_audit()
        with patch.dict(os.environ, {'INVOCATION_ID': 'b' * 32}), \
                patch.object(C, 'worker', side_effect=RuntimeError('Offline worker failed')) as worker:
            result = C._post_review_correction_locked(self.rid, self.cfg)
        self.assertEqual(worker.call_count, 1); self.assertEqual(result['status'], 'BLOCKED')
        self.assertFalse(result['postReviewCorrectionRequested']); self.assertEqual(result['remainingPostReviewCorrectionSeconds'], 0)
        self.assertEqual(result['postReviewCorrectionReservation']['outcome'], 'failed')
        self.assertEqual((result['productionAttempt'], result['repairAttempts']), (1, 1))

    def test_postworker_source_drift_blocks_before_independent_review(self):
        self.bound_audit(); result, reviews = self.complete(worker_mutation=lambda: self.file(self.project / 'public/source/source.mp4', b'changed'))
        self.assertEqual(result['status'], 'BLOCKED'); self.assertEqual(reviews, [])
        self.assertEqual(result['postReviewCorrectionReservation']['outcome'], 'failed')

    def test_postreview_history_or_source_drift_blocks_ready(self):
        self.bound_audit(); result, reviews = self.complete(review_mutation=lambda: self.file(self.folder / 'repair.log', b'changed history'))
        self.assertEqual(result['status'], 'BLOCKED'); self.assertEqual(reviews, ['post-review-correction'])
        self.assertEqual(result['postReviewCorrectionReservation']['outcome'], 'failed')

    def test_old_hash_review_cannot_approve_corrected_export(self):
        self.bound_audit(); result, reviews = self.complete(old_review_hash=True)
        self.assertEqual(result['status'], 'BLOCKED'); self.assertEqual(reviews, ['post-review-correction'])
        self.assertNotIn('readyAt', result); self.assertEqual(result['remainingPostReviewCorrectionSeconds'], 0)

    def test_worker_cannot_rewrite_attempt_or_tracked_phase(self):
        self.bound_audit()
        def drift():
            run = C.read(self.folder / 'run.json'); run['repairAttempts'] = 2
            run['producerPhase']['workerGrantSeconds'] = 2100; self.save(self.folder / 'run.json', run)
        result, reviews = self.complete(worker_mutation=drift)
        self.assertEqual(result['status'], 'BLOCKED'); self.assertEqual(reviews, [])
        self.assertEqual((result['productionAttempt'], result['repairAttempts']), (1, 1))

    def test_reviewer_cannot_rewrite_reserved_budget(self):
        self.bound_audit()
        def drift():
            run = C.read(self.folder / 'run.json'); run['postReviewCorrectionReservation']['workerSeconds'] = 1514
            self.save(self.folder / 'run.json', run)
        result, reviews = self.complete(review_mutation=drift)
        self.assertEqual(result['status'], 'BLOCKED'); self.assertEqual(reviews, ['post-review-correction'])
        self.assertEqual(result['postReviewCorrectionReservation']['workerSeconds'], 1513)

    def test_owner_expiry_during_worker_blocks_fresh_review(self):
        self.bound_audit()
        result, reviews = self.complete(worker_mutation=lambda: setattr(self, 'clock', self.clock + timedelta(hours=12)))
        self.assertEqual(result['status'], 'BLOCKED'); self.assertEqual(reviews, [])

    def test_canonical_renderer_environment_is_restored_after_worker(self):
        self.bound_audit()
        previous = {'FLS_CANONICAL_PRODUCER_OWNED': 'prior-owner',
                    'FLS_CORRECTION_HARD_DEADLINE_UTC': 'prior-deadline', 'FLS_CORRECTION_ARCHIVE_DIR': 'prior-archive'}
        with patch.dict(os.environ, previous):
            result, _ = self.complete()
            self.assertEqual(result['status'], 'READY')
            self.assertEqual({key: os.environ[key] for key in previous}, previous)

    def test_review_recovery_binding_keeps_completed_failed_reservation_and_history(self):
        self.recovery_fixture(); before = C.read(self.folder / 'run.json')
        result = self.bind_recovery(); saved = C.read(self.folder / 'run.json')
        self.assertEqual(result['status'], 'POST_REVIEW_CORRECTION_REVIEW_QUEUED')
        self.assertFalse(result['producerWorkerStarted']); self.assertFalse(result['renderWorkerStarted'])
        self.assertFalse(result['publicationAuthorized']); self.assertEqual(len(self.calls), 1)
        self.assertEqual(saved['postReviewCorrectionReservation'], self.finished_reservation)
        self.assertEqual(C._post_review_history(self.folder), self.original_history)
        self.assertEqual(saved['status'], 'BLOCKED'); self.assertTrue(saved['postReviewCorrectionReviewRequested'])
        for key, value in before.items():
            if key != 'updatedAt': self.assertEqual(saved[key], value)
        self.recovery['runSha256'] = C.sha(self.folder / 'run.json'); self.save(self.recovery_path, self.recovery)
        self.refuse_recovery()

    def test_review_recovery_launches_only_one_new_hash_review_without_producer_or_grant(self):
        self.recovery_fixture(); self.bind_recovery(); result, reviews = self.finish_recovery()
        self.assertEqual(result['status'], 'READY'); self.assertEqual(reviews, ['post-review-correction-recovery'])
        self.assertEqual(result['videoSha256'], self.corrected_sha)
        self.assertEqual(result['postReviewCorrectionReservation'], self.finished_reservation)
        self.assertEqual(C._post_review_history(self.folder), self.original_history)
        self.assertEqual((result['productionAttempt'], result['repairAttempts']), (1, 1))
        self.assertEqual(result['remainingPostReviewCorrectionSeconds'], 0)
        review = result['postReviewCorrectionReviewReservation']
        self.assertEqual(review['maximumReviewSeconds'], 1200); self.assertEqual(review['outcome'], 'ready')
        self.assertEqual((review['producerWorkers'], review['renderWorkers']), (0, 0))
        with self.assertRaises(AssertionError): self.finish_recovery()
        self.assertEqual(len(self.calls), 1)

    def test_review_recovery_requires_exact_failure_normally_returned_ready_and_finished_original_grant(self):
        self.recovery_fixture(); original = C.read(self.folder / 'run.json')
        for kind in ('failure', 'active', 'unfinished', 'interruption', 'remaining', 'phase', 'attempt', 'grant'):
            with self.subTest(kind=kind):
                run = json.loads(json.dumps(original))
                if kind == 'failure': run['failure'] = 'Different producer failure'
                elif kind == 'active': run['producerPhaseActive'] = True
                elif kind == 'unfinished': run['postReviewCorrectionReservation'].pop('finishedAt')
                elif kind == 'interruption': run['postReviewCorrectionReservation']['interruptionClaimed'] = True
                elif kind == 'remaining': run['remainingPostReviewCorrectionSeconds'] = 1513
                elif kind == 'phase': run['producerPhase']['phase'] = 'repair_worker'
                elif kind == 'attempt': run['repairAttempts'] = 2
                else: run['postReviewCorrectionReservation']['workerSeconds'] = 1514
                self.save(self.folder / 'run.json', run)
                self.recovery.update(runSha256=C.sha(self.folder / 'run.json'),
                    correctionReservationSha256=C._post_review_json_sha(run['postReviewCorrectionReservation']))
                self.save(self.recovery_path, self.recovery); self.refuse_recovery()
        self.save(self.folder / 'run.json', original)
        self.recovery.update(runSha256=C.sha(self.folder / 'run.json'),
            correctionReservationSha256=C._post_review_json_sha(original['postReviewCorrectionReservation']))
        result_path = self.folder / 'post-review-correction-result.json'
        self.save(result_path, dict(C.read(result_path), status='BLOCKED'))
        self.recovery['correctionResultSha256'] = C.sha(result_path)
        self.save(self.recovery_path, self.recovery); self.refuse_recovery()

    def test_review_recovery_owner_proof_cannot_expire_renew_scope_or_authorize_render_publication(self):
        self.recovery_fixture(); original = dict(self.recovery)
        for changes in ({'expiresAt': self.clock.isoformat()}, {'expiresAt': '2026-10-09T00:00:00+00:00'},
                        {'requestedAt': '2026-10-08T12:00:01+00:00'}, {'requestedAt': '2026-10-08T12:00:00'},
                        {'maximumReviews': 2}, {'maximumReviewSeconds': 1201}, {'allowProduction': True},
                        {'allowRender': True}, {'allowPublication': True}, {'qualityExceptionUsed': True},
                        {'requiresIndependentReview': False}, {'exactUserInstruction': 'Other instruction'}, {'unknown': 1}):
            with self.subTest(changes=changes):
                self.recovery = dict(original, **changes); self.save(self.recovery_path, self.recovery)
                self.refuse_recovery()

    def test_review_recovery_private_owner_proof_rejects_group_write_symlink_and_hardlink(self):
        self.recovery_fixture(); content = self.recovery_path.read_bytes()
        self.recovery_path.chmod(0o660); self.refuse_recovery(); self.recovery_path.chmod(0o600)
        other = self.root / 'state/same-recovery-proof.json'; self.file(other, content)
        self.recovery_path.unlink(); self.recovery_path.symlink_to(other); self.refuse_recovery()
        self.recovery_path.unlink(); self.file(self.recovery_path, content)
        os.link(self.recovery_path, self.root / 'state/recovery-proof.alias'); self.refuse_recovery()

    def test_review_recovery_prelaunch_bound_handoff_authority_and_preserved_drift_starts_no_review(self):
        self.recovery_fixture(); self.bind_recovery(); before = (self.folder / 'run.json').read_bytes()
        paths = (self.project / 'public/source/source.mp4', self.project / 'output/reel.mp4',
                 self.folder / 'post-review-correction-result.json', self.folder / 'post-review-correction.log',
                 self.recovery_path, self.folder / 'post-review-correction-review-request-audit.json',
                 self.folder / 'post-review-correction-preserved/qa/typecheck.log',
                 self.root / 'config/authorization.json', self.root / 'config/settings.json')
        for path in paths:
            with self.subTest(path=str(path.relative_to(self.work))):
                old = path.read_bytes(); self.file(path, b'changed')
                with self.assertRaises((AssertionError, ValueError)): self.finish_recovery()
                self.assertEqual((self.folder / 'run.json').read_bytes(), before)
                self.file(path, old)

    def test_review_recovery_durable_reservation_failure_starts_no_reviewer(self):
        self.recovery_fixture(); self.bind_recovery(); before = (self.folder / 'run.json').read_bytes()
        put = C.put
        def fail(run):
            if run['status'] == 'REVIEWING': raise OSError('Synthetic durable review reservation failure')
            return put(run)
        with patch.object(C, 'put', side_effect=fail), patch.object(C, 'review_project') as review:
            with self.assertRaises(OSError): self.finish_recovery()
        self.assertEqual(review.call_count, 0); self.assertEqual((self.folder / 'run.json').read_bytes(), before)

    def test_review_recovery_old_video_review_cannot_bypass_fresh_gate_or_reopen_reservation(self):
        self.recovery_fixture(); self.bind_recovery(); result, reviews = self.finish_recovery(old_review_hash=True)
        self.assertEqual(result['status'], 'BLOCKED'); self.assertEqual(reviews, ['post-review-correction-recovery'])
        self.assertNotIn('readyAt', result)
        self.assertEqual(result['postReviewCorrectionReservation'], self.finished_reservation)
        self.assertEqual(result['postReviewCorrectionReviewReservation']['outcome'], 'failed')
        with self.assertRaises(AssertionError): self.finish_recovery()

    def test_review_recovery_postreview_saved_result_drift_blocks_ready_and_keeps_original_reservation(self):
        self.recovery_fixture(); self.bind_recovery()
        result, reviews = self.finish_recovery(mutation=lambda: self.file(self.folder / 'post-review-correction.log', b'changed'))
        self.assertEqual(result['status'], 'BLOCKED'); self.assertEqual(reviews, ['post-review-correction-recovery'])
        self.assertNotIn('readyAt', result)
        self.assertEqual(result['postReviewCorrectionReservation'], self.finished_reservation)
        self.assertEqual(result['postReviewCorrectionReviewReservation']['outcome'], 'failed')

    def test_review_recovery_active_phase_requires_exact_1200_seconds_and_unexpired_tracked_deadline(self):
        self.recovery_fixture(); self.bind_recovery()
        def inspect_active():
            run = C.read(self.folder / 'run.json'); phase = run['producerPhase']
            self.assertTrue(C._active_post_review_correction_review(run, phase, self.clock, self.cfg))
            self.assertFalse(C._active_post_review_correction_review(run, phase, self.clock + timedelta(seconds=1200), self.cfg))
            self.assertFalse(C._active_post_review_correction_review(run, phase, self.clock - timedelta(seconds=1), self.cfg))
            for kind in ('phase-grant', 'reservation-grant', 'both-grants', 'original-reservation', 'finished'):
                with self.subTest(kind=kind):
                    drift = json.loads(json.dumps(run))
                    if kind in ('phase-grant', 'both-grants'): drift['producerPhase']['workerGrantSeconds'] = 1201
                    if kind in ('reservation-grant', 'both-grants'): drift['postReviewCorrectionReviewReservation']['maximumReviewSeconds'] = 1201
                    if kind == 'original-reservation': drift['postReviewCorrectionReservation']['workerSeconds'] = 1514
                    if kind == 'finished': drift['postReviewCorrectionReviewReservation']['finishedAt'] = self.clock.isoformat()
                    self.assertFalse(C._active_post_review_correction_review(drift, drift['producerPhase'], self.clock, self.cfg))
        result, _ = self.finish_recovery(mutation=inspect_active)
        self.assertEqual(result['status'], 'READY')


if __name__ == '__main__':
    unittest.main()
