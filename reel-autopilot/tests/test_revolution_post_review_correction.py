"""Offline security and budget regression tests; no platform/worker calls."""
import copy
import hashlib
import importlib.util
import json
import os
import tempfile
import unittest
import math
from array import array
from types import SimpleNamespace
from unittest.mock import patch
from datetime import datetime, timezone, timedelta
from pathlib import Path

SPEC = importlib.util.spec_from_file_location('revolution_correction_test', Path(__file__).resolve().parents[1] / 'scripts/revolution_post_review_correction.py')
M = importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(M)

def header(deadline, grant):
    return '\nCOORDINATOR WORKER TIME BOUND:\n' + json.dumps({'hardDeadlineUtc': deadline, 'handoffByUtc': deadline, 'maximumWorkerSeconds': grant}) + '\n'

def original():
    return {'id': M.RUN, 'status': 'BLOCKED', 'producerPhaseActive': False,
            'updatedAt': '2026-10-11T10:49:27.940501+00:00',
            'producerPhase': {'runId': M.RUN, 'phase': 'independent_review', 'workerGrantSeconds': 1200,
                'runStatus': 'REVIEWING', 'phaseStartedAt': '2026-10-11T10:39:44.181301+00:00',
                'invocationId': '9936db309b064e998ad57303f8eab58d', 'serviceMainPID': 727235}}

REPAIR = header('2026-10-11T11:00:15.759201+00:00', 2100)
REVIEW = header('2026-10-11T10:36:49.038225+00:00', 1200) + header('2026-10-11T10:59:44.183019+00:00', 1200)
NOW = datetime(2026, 10, 11, 11, tzinfo=timezone.utc)

class BudgetTests(unittest.TestCase):
    def test_real_normal_return_uses_only_remainders(self):
        b = M.budget(original(), REPAIR, REVIEW, NOW)
        self.assertEqual((b['remainingRepairWorkerSeconds'], b['remainingSecondReviewSeconds']), (1231, 616))
        self.assertEqual(b['newGrantSeconds'], 0); self.assertFalse(b['interruptionClaimed'])

    def test_active_review_cannot_authorize_recovery(self):
        r = original(); r['producerPhaseActive'] = True
        with self.assertRaises(AssertionError): M.budget(r, REPAIR, REVIEW, NOW)

    def test_not_blocked_is_rejected(self):
        r = original(); r['status'] = 'READY'
        with self.assertRaises(AssertionError): M.budget(r, REPAIR, REVIEW, NOW)

    def test_foreign_phase_is_rejected(self):
        r = original(); r['producerPhase']['runId'] = '20261010T101503Z'
        with self.assertRaises(AssertionError): M.budget(r, REPAIR, REVIEW, NOW)

    def test_exhausted_second_review_cannot_reset(self):
        r = original(); r['updatedAt'] = '2026-10-11T10:59:44.181301+00:00'
        with self.assertRaises(AssertionError): M.budget(r, REPAIR, REVIEW, NOW)

    def test_future_failure_time_is_rejected(self):
        with self.assertRaises(AssertionError): M.budget(original(), REPAIR, REVIEW, datetime(2026, 10, 11, 10, 45, tzinfo=timezone.utc))

    def test_missing_first_review_header_is_rejected(self):
        with self.assertRaises(AssertionError): M.budget(original(), REPAIR, header('2026-10-11T10:59:44.183019+00:00', 1200), NOW)

    def test_extra_review_header_is_not_a_new_budget(self):
        with self.assertRaises(AssertionError): M.budget(original(), REPAIR, REVIEW + header('2026-10-11T11:20:00+00:00', 1200), NOW)

    def test_changed_repair_deadline_cannot_increase_allowance(self):
        with self.assertRaises(AssertionError): M.budget(original(), header('2026-10-11T11:05:15.759201+00:00', 2100), REVIEW, NOW)

    def test_unzoned_timestamp_is_rejected(self):
        r = original(); r['updatedAt'] = '2026-10-11T10:49:27'
        with self.assertRaises(AssertionError): M.budget(r, REPAIR, REVIEW, NOW)

class ReferenceTests(unittest.TestCase):
    def setUp(self):
        previous_umask = os.umask(0o077); self.addCleanup(os.umask, previous_umask)
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.p = Path(self.temp.name) / M.PROJECT; (self.p / 'qa/history-one').mkdir(parents=True)
        self.target = self.p / 'qa/history-one/canonical.png'; self.target.write_bytes(b'unchanged original evidence')
        self.ref = self.p / 'qa/history-one/duplicate.png'; self.ref.symlink_to('canonical.png')
        self.record = {'path': 'qa/history-one/duplicate.png', 'retainedCanonical': 'qa/history-one/canonical.png', 'sha256': hashlib.sha256(self.target.read_bytes()).hexdigest()}
        self.manifest = self.p / 'qa/historical-duplicate-consolidation.json'
        self.save()

    def save(self, **extra):
        self.manifest.write_text(json.dumps({'records': [self.record], **extra}))

    def test_sealed_read_only_reference_keeps_both_hash_paths(self):
        e, n = M.inventory(self.p)
        self.assertEqual(e[str(self.ref)], e[str(self.target)]); self.assertGreater(n, 0)

    def test_unlisted_reference_is_rejected(self):
        (self.p / 'qa/history-one/unlisted.png').symlink_to('canonical.png')
        with self.assertRaises(AssertionError): M.inventory(self.p)

    def test_external_canonical_is_rejected(self):
        self.record['retainedCanonical'] = '../outside'; self.save()
        with self.assertRaises(AssertionError): M.inventory(self.p)

    def test_absolute_reference_is_rejected(self):
        self.ref.unlink(); self.ref.symlink_to(self.target)
        with self.assertRaises(AssertionError): M.inventory(self.p)

    def test_changed_canonical_bytes_are_rejected(self):
        self.target.write_bytes(b'replaced evidence')
        with self.assertRaises(AssertionError): M.inventory(self.p)

    def test_alias_of_canonical_is_rejected(self):
        os.link(self.target, self.p / 'qa/history-one/alias.png')
        with self.assertRaises(AssertionError): M.inventory(self.p)

    def test_declared_stale_top_level_reference_is_verified(self):
        self.ref.unlink(); self.ref = self.p / 'qa/stale-probe.png'; self.ref.symlink_to('history-one/canonical.png')
        self.record['path'] = 'qa/stale-probe.png'; self.save(eligibleHistoricalTopLevelPaths=['qa/stale-probe.png'])
        self.assertIn(str(self.ref), M.inventory(self.p)[0])

    def test_required_current_image_cannot_be_aliased(self):
        self.ref.unlink(); self.ref = self.p / 'qa/action-after.png'; self.ref.symlink_to('history-one/canonical.png')
        self.record['path'] = 'qa/action-after.png'; self.save(eligibleHistoricalTopLevelPaths=['qa/action-after.png'])
        with self.assertRaises(AssertionError): M.inventory(self.p)

    def test_history_and_reference_targets_remain_immutable(self):
        e, _ = M.inventory(self.p); frozen = M.immutable(e, self.p)
        self.assertIn(str(self.ref), frozen); self.assertIn(str(self.target), frozen); self.assertIn(str(self.manifest), frozen)

    def test_generated_current_qa_is_the_only_broad_refresh_area(self):
        (self.p / 'qa/current-check.json').write_text('{}'); (self.p / 'output').mkdir(); (self.p / 'output/cover.jpg').write_bytes(b'cover')
        (self.p / 'scripts').mkdir(); (self.p / 'scripts/render.py').write_text('exact renderer')
        e, _ = M.inventory(self.p); frozen = M.immutable(e, self.p)
        self.assertNotIn(str(self.p / 'qa/current-check.json'), frozen)
        self.assertIn(str(self.p / 'output/cover.jpg'), frozen); self.assertIn(str(self.p / 'scripts/render.py'), frozen)

class SemanticsTests(unittest.TestCase):
    def test_three_frame_trim_does_not_change_source_or_crop(self):
        old = [{'id': 's' + str(i), 'startFrame': 210 + 20 * i, 'endFrame': 230 + 20 * i, 'sourceStart': 8 + i, 'cropX': 500} for i in range(11)]
        old[2].update(id='native-variation-john', startFrame=75, endFrame=210)
        new = M.expected_timeline(old)
        self.assertEqual(new[2]['endFrame'], 207)
        self.assertEqual(new[3]['startFrame'], old[3]['startFrame'] - 3)
        for a, b in zip(old, new): self.assertEqual((a['sourceStart'], a['cropX']), (b['sourceStart'], b['cropX']))
        self.assertEqual(old[2]['endFrame'], 210)

    def test_caption_ripple_retains_words_and_design(self):
        old = [{'startMs': 0, 'endMs': 2300, 'text': 'live', 'fontSize': 64}, {'startMs': 7189, 'endMs': 8039, 'words': [{'text': 'promo', 'startMs': 7369, 'endMs': 7994}], 'fontSize': 68}]
        new = M.shifted(old)
        self.assertEqual(new[0], old[0]); self.assertEqual(new[1]['startMs'], 7089); self.assertEqual(new[1]['words'][0]['text'], 'promo'); self.assertEqual(new[1]['fontSize'], 68)

    def test_public_copy_removal_preserves_facts_credits_title(self):
        text = '4 September 1968. Each native passage preserves the official promo soundtrack, natural speed and original sequence.\nOriginal commentary and edit: Famous Last Stories. Archival camera closeups and motion blur are retained; this is an excerpt, not a complete song.\nhttps://www.thebeatles.com/revolution'
        old = {'facebookDescription': text, 'youtubeDescription': text, 'title': 'John live', 'tags': ['Beatles']}
        new = M.corrected_copy(old)
        self.assertIn('4 September 1968', new['facebookDescription']); self.assertIn('https://www.thebeatles.com/revolution', new['youtubeDescription'])
        self.assertNotIn('Each native', new['facebookDescription']); self.assertNotIn('motion blur', new['youtubeDescription'])
        self.assertEqual(new['title'], old['title']); self.assertEqual(new['tags'], old['tags'])

class ActiveTests(unittest.TestCase):
    def state(self, phase='revolution_correction_worker'):
        start = datetime(2026, 10, 11, 11, tzinfo=timezone.utc)
        b = M.budget(original(), REPAIR, REVIEW, NOW)
        r = {'reservedAt': start.isoformat(), 'workerSeconds': 1231, 'reviewSeconds': 616, 'budget': b, 'normalReturn': True, 'interruptionClaimed': False, 'newGrantSeconds': 0, 'publicationAuthorized': False, 'qualityExceptionUsed': False}
        p = {'runId': M.RUN, 'phase': phase, 'workerGrantSeconds': 1231, 'runStatus': 'REVIEWING', 'phaseStartedAt': start.isoformat(), 'invocationId': 'a' * 32, 'serviceMainPID': 123}
        run = {'id': M.RUN, 'status': 'REVIEWING', 'producerPhaseActive': True, 'productionAttempt': 1, 'repairAttempts': 1, 'producerPhase': p, 'revolutionCorrectionReservation': r, 'remainingRevolutionCorrectionSeconds': 1231}
        return run, p, start + timedelta(seconds=10)

    def test_current_bound_worker_is_protected_until_deadline(self):
        r, p, now = self.state(); self.assertTrue(M.active(None, r, p, now, {'maxReviewMinutes': 20}))

    def test_finished_reservation_cannot_be_replayed(self):
        r, p, now = self.state(); r['revolutionCorrectionReservation']['finishedAt'] = now.isoformat()
        self.assertFalse(M.active(None, r, p, now, {'maxReviewMinutes': 20}))

    def test_new_full_review_grant_is_rejected(self):
        r, p, now = self.state('revolution_correction_review'); r['revolutionCorrectionReservation']['workerReturnedAt'] = now.isoformat(); r['remainingRevolutionCorrectionSeconds'] = 0; p['workerGrantSeconds'] = 1200
        self.assertFalse(M.active(None, r, p, now, {'maxReviewMinutes': 20}))

    def test_only_measured_review_remainder_is_admitted(self):
        r, p, now = self.state('revolution_correction_review'); r['revolutionCorrectionReservation']['workerReturnedAt'] = now.isoformat(); r['remainingRevolutionCorrectionSeconds'] = 0; p['workerGrantSeconds'] = 616
        self.assertTrue(M.active(None, r, p, now, {'maxReviewMinutes': 20}))

    def test_elapsed_deadline_is_not_renewed(self):
        r, p, now = self.state(); self.assertFalse(M.active(None, r, p, now + timedelta(seconds=1231), {'maxReviewMinutes': 20}))

class AudioIntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old = array('f', (math.sin(i * .007) + .3 * math.sin(i * .019) for i in range(648000)))
        cls.expected = cls.old[:165600] + cls.old[168000:648000]

    def control(self):
        self.reports = []
        return SimpleNamespace(NOW=lambda: NOW, sha=lambda p: 'fixture-hash', write=lambda p, v: self.reports.append(v))

    def test_exact_temporal_cut_is_integrity_only(self):
        c = self.control()
        with patch.object(M.subprocess, 'run', side_effect=[SimpleNamespace(stdout=self.old.tobytes()), SimpleNamespace(stdout=self.expected.tobytes())]):
            M.verify_audio_cut(c, Path('/fixture'), Path('/old'))
        self.assertEqual(len(self.reports[0]['measurements']), 4)
        self.assertFalse(self.reports[0]['producerQaApproval']); self.assertFalse(self.reports[0]['independentApproval']); self.assertFalse(self.reports[0]['directAuditoryPerception'])

    def test_untrimmed_audio_is_rejected(self):
        c = self.control()
        with patch.object(M.subprocess, 'run', side_effect=[SimpleNamespace(stdout=self.old.tobytes()), SimpleNamespace(stdout=self.old.tobytes())]):
            with self.assertRaises(AssertionError): M.verify_audio_cut(c, Path('/fixture'), Path('/old'))

    def test_normalized_correlation_does_not_waive_changed_gain(self):
        changed = array('f', (v * 1.5 for v in self.expected))
        c = self.control()
        with patch.object(M.subprocess, 'run', side_effect=[SimpleNamespace(stdout=self.old.tobytes()), SimpleNamespace(stdout=changed.tobytes())]):
            with self.assertRaises(AssertionError): M.verify_audio_cut(c, Path('/fixture'), Path('/old'))

    def test_truncated_final_phrase_is_rejected(self):
        c = self.control()
        with patch.object(M.subprocess, 'run', side_effect=[SimpleNamespace(stdout=self.old.tobytes()), SimpleNamespace(stdout=self.expected[:-24000].tobytes())]):
            with self.assertRaises(AssertionError): M.verify_audio_cut(c, Path('/fixture'), Path('/old'))

class BoundPhaseTests(unittest.TestCase):
    def fixture(self):
        run, phase, _ = ActiveTests().state()
        phase['serviceMainPID'] = os.getpid()
        run['productionRequest'] = {'id': 'original', 'runId': M.RUN}
        run['revolutionCorrectionRequest'] = {'requestPath': '/control/state/revolution-post-review-correction-requests/request.json', 'requestSha256': hashlib.sha256(b'request').hexdigest(), 'auditPath': '/control/runs/' + M.RUN + '/audit.json', 'auditSha256': hashlib.sha256(b'audit').hexdigest()}
        current = copy.deepcopy(run)
        queue = {'requests': [{**run['productionRequest'], 'status': 'BLOCKED'}]}
        def sha(p):
            return 'auth' if str(p).endswith('authorization.json') else 'settings' if str(p).endswith('settings.json') else 'code'
        c = SimpleNamespace(ROOT=Path('/control'), WORK=Path('/work'), NOW=lambda: NOW,
            read=lambda p: current, sha=sha, _production_requests=lambda: (None, queue), _check_requested_artist=lambda *args: None)
        audit = {'coordinatorSha256': {'/immutable-code': 'code'}}
        request = {'authorizationSha256': 'auth', 'settingsSha256': 'settings', 'requestedAt': '2026-10-11T10:50:00+00:00', 'expiresAt': '2026-10-11T12:00:00+00:00'}
        return c, run, current, queue, audit, request

    def check(self, f):
        c, run, current, queue, audit, request = f
        with patch.dict(os.environ, {'INVOCATION_ID': 'a' * 32}), patch.object(M, 'private', side_effect=[b'request', b'audit']):
            M.bound_phase(c, run, Path('/control/runs') / M.RUN, 'revolution_correction_worker', 1231, audit, request)

    def test_exact_service_and_authority_are_accepted(self): self.check(self.fixture())

    def test_worker_cannot_rewrite_reserved_attempt(self):
        f = self.fixture(); f[2]['repairAttempts'] = 0
        with self.assertRaises(AssertionError): self.check(f)

    def test_worker_cannot_expand_grant(self):
        f = self.fixture(); f[2]['producerPhase']['workerGrantSeconds'] = 2100
        with self.assertRaises(AssertionError): self.check(f)

    def test_other_service_invocation_is_rejected(self):
        f = self.fixture(); f[2]['producerPhase']['invocationId'] = 'b' * 32
        with self.assertRaises(AssertionError): self.check(f)

    def test_premature_queue_success_is_rejected(self):
        f = self.fixture(); f[3]['requests'][0]['status'] = 'COMPLETED_READY'
        with self.assertRaises(AssertionError): self.check(f)

    def test_changed_request_bytes_are_rejected(self):
        f = self.fixture(); f[1]['revolutionCorrectionRequest']['requestSha256'] = '0' * 64; f[2]['revolutionCorrectionRequest']['requestSha256'] = '0' * 64
        with self.assertRaises(AssertionError): self.check(f)

if __name__ == '__main__': unittest.main()
