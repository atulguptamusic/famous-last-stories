"""Offline saved-handoff regressions for newly bound producer-objective runs.

The original handoff audit/hash guards are real. Only the final media validator
is replaced: synthetic fixture media must never become release QA or uploads.
"""
import copy
import importlib.util
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch


BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('producer_objective_handoff_fixture', BASE / 'tests/test_review_handoff.py')
F = importlib.util.module_from_spec(spec)
spec.loader.exec_module(F)
C = F.C
OWNER = 'User in Codex thread 01a08a03-13bf-79f3-bcc8-3b311d3759f4'
INSTRUCTION = 'bro remove these long independent review we have to post 5-6 daily'


class ProducerObjectiveHandoffTests(unittest.TestCase):
    def setUp(self):
        self.fixture = F.ReviewHandoffTests()
        # Build one October 11 subject whose ID/creation/audit/policy clocks
        # agree, rather than attaching the new policy to an October 3 run.
        def fresh_record():
            self.fixture.clock = datetime(2026, 10, 11, 13, tzinfo=timezone.utc)
            return F.ReviewHandoffTests.record(self.fixture, rid='20261011T110000Z')
        self.fixture.record = fresh_record
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root, self.project = self.fixture.root, self.fixture.project
        self.fixture.cfg.update(enabled=True, targetDailyReels=6,
                                releaseReviewMode='producer_objective', independentReviewEnabled=False)
        C.write(self.root / 'config/settings.json', self.fixture.cfg)
        C.write(self.root / 'config/authorization.json', {
            'authorized': True, 'authorizedBy': OWNER, 'autonomousPublishing': True,
            'targetDailyReels': 6, 'maximumDailyReels': 6, 'userInstruction': INSTRUCTION,
            'reviewPolicy': {'mode': 'producer_objective', 'independentReviewEnabled': False,
                             'authorizedBy': OWNER, 'exactUserInstruction': INSTRUCTION,
                             'effectiveAt': '2026-10-11T10:50:00+00:00'},
        })
        run = self.fixture.saved()
        C._bind_new_release_policy(run, self.fixture.cfg)
        C.put(run)
        self.fixture.run = run
        (self.project / 'qa/production-review.json').unlink()
        self.fixture.change_audit(handoffEvidenceSha256=C._review_handoff_evidence(self.project))
        self.before = C._review_handoff_evidence(self.project)
        self.gate = {
            'schemaVersion': 1, 'status': 'READY_TO_PUBLISH',
            'checkedAt': self.fixture.clock.isoformat(),
            'videoSha256': C.sha(self.project / 'output/reel.mp4'),
            'authorizationSha256': C.sha(self.root / 'config/authorization.json'),
            'blockedReasons': [], 'evidenceSha256': {},
            'reviewPolicy': {'mode': 'producer_objective', 'independentReviewPerformed': False,
                             'producerVisualInspectionRequired': True,
                             'authorizationSha256': C.sha(self.root / 'config/authorization.json')},
        }
        self.validator = Mock(side_effect=lambda *a, **k: copy.deepcopy(self.gate))

    def produce(self):
        with patch.object(C, 'module', return_value=types.SimpleNamespace(validate=self.validator)), \
                patch.object(C, 'worker') as worker:
            result = C.produce()
        worker.assert_not_called()
        self.assertEqual(self.fixture.workers, [])
        self.assertFalse((self.project / 'qa/production-review.json').exists())
        self.assertEqual(C.publications(), [])
        self.assertEqual(list((self.project / 'publish').iterdir()), [])
        return result

    def test_completed_timeout_handoff_with_no_independent_file_becomes_ready(self):
        result = self.produce()
        self.assertEqual(result['status'], 'READY')
        self.assertEqual(result['videoSha256'], self.gate['videoSha256'])
        self.assertNotIn('failure', result)
        self.assertEqual(result['repairAttempts'], 1)
        self.assertEqual(result['repairWorkerGrantSeconds'], 2100)
        self.assertEqual(result['remainingWorkerSeconds'], 0)
        self.assertFalse(result['reviewHandoffRequested'])
        reservation = result['reviewHandoffReservation']
        self.assertEqual(reservation['outcome'], 'ready')
        self.assertEqual(reservation['releaseReviewMode'], 'producer_objective')
        self.assertIs(reservation['independentReviewPerformed'], False)
        self.assertNotIn('reviewSha256', reservation)
        gate_path = self.project / 'qa/autopilot-gate.json'
        self.assertEqual(reservation['gateSha256'], C.sha(gate_path))
        self.assertEqual(result['releaseChecks']['gateSha256'], C.sha(gate_path))
        self.assertIs(result['releaseChecks']['independentReviewPerformed'], False)
        self.validator.assert_called_once_with(self.project, self.root / 'config/authorization.json',
                                               self.fixture.work, review_mode='producer_objective')
        after = C._review_handoff_evidence(self.project)
        gate_name = str(gate_path)
        self.assertEqual({p: h for p, h in self.before.items() if p != gate_name},
                         {p: h for p, h in after.items() if p != gate_name})
        history = self.root / 'runs' / result['id'] / 'review-handoff-history'
        self.assertTrue((history / 'autopilot-gate.json').exists())
        self.assertFalse((history / 'production-review.json').exists())

    def test_checks_predating_handoff_reservation_cannot_mark_ready_or_repeat(self):
        self.gate['checkedAt'] = (self.fixture.clock - timedelta(seconds=1)).isoformat()
        result = self.produce()
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertIn('predate this handoff reservation', result['failure'])
        self.assertNotIn('readyAt', result)
        self.assertFalse(result['reviewHandoffRequested'])
        self.assertEqual(result['reviewHandoffReservation']['outcome'], 'failed')
        self.assertEqual(result['remainingWorkerSeconds'], 0)
        self.assertEqual(self.produce()['status'], 'DAILY_PRODUCTION_BOUND')
        self.assertEqual(self.validator.call_count, 1)

    def test_failed_objective_gate_stays_blocked_without_independent_fallback(self):
        self.gate.update(status='BLOCKED', blockedReasons=[{
            'code': 'CAPTION_ANIMATED_INK', 'detail': 'Synthetic bad lower caption bounds'}])
        result = self.produce()
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertIn('Producer release checks', result['failure'])
        self.assertEqual(result['releaseChecks']['status'], 'BLOCKED')
        self.assertEqual(C.read(self.project / 'qa/autopilot-gate.json')['status'], 'BLOCKED')
        self.assertEqual(result['reviewHandoffReservation']['outcome'], 'failed')
        self.assertNotIn('readyAt', result)

    def test_changed_producer_evidence_during_checks_prevents_ready(self):
        changed = self.project / 'qa/caption-layout.json'
        def mutate_and_check(*args, **kwargs):
            changed.write_bytes(changed.read_bytes() + b'\n')
            return copy.deepcopy(self.gate)
        self.validator.side_effect = mutate_and_check
        result = self.produce()
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertIn('Saved handoff evidence changed during review', result['failure'])
        self.assertEqual(result['videoSha256'], 'a' * 64)
        self.assertEqual(result['reviewHandoffReservation']['outcome'], 'failed')
        self.assertEqual(result['remainingWorkerSeconds'], 0)
        self.assertNotIn('readyAt', result)


if __name__ == '__main__':
    unittest.main()
