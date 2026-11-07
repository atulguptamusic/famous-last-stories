"""Active continuations retain only their original reserved allowance, offline."""
import copy
from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('stale_resume_control', BASE / 'scripts/control.py')
C = importlib.util.module_from_spec(spec); spec.loader.exec_module(C)


class StaleResumeGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'reel-autopilot'
        (self.root / 'state').mkdir(parents=True)
        self.clock = datetime(2026, 10, 3, 22, 10, tzinfo=timezone.utc)
        self.config = {'maxProductionMinutes': 95, 'maxReviewMinutes': 20}
        self.rid = '20261003T162010Z'
        self.phase = {'runId': self.rid, 'invocationId': '0d7a37d32f5f40c78e326e19eda7f453',
            'serviceMainPID': 1701060, 'phase': 'production_resume_worker',
            'phaseStartedAt': '2026-10-03T21:45:04+00:00', 'workerGrantSeconds': 2286.0,
            'runStatus': 'PRODUCING'}
        self.run = {'id': self.rid, 'status': 'PRODUCING',
            'createdAt': '2026-10-03T16:20:10+00:00', 'productionAttempt': 1,
            'productionWorkerGrantSeconds': 5700, 'remainingProductionSeconds': 2286,
            'produceResumeCheckpointSha256': 'a' * 64, 'producerPhaseActive': True,
            'producerPhase': self.phase,
            'produceResumeReservation': {'reservedAt': '2026-10-03T21:45:03+00:00',
                'productionAttempt': 1, 'originalWorkerGrantSeconds': 5700,
                'elapsedWorkerSeconds': 3414, 'workerSeconds': 2286,
                'checkpointSha256': 'a' * 64}}
        for context in (patch.object(C, 'ROOT', self.root), patch.object(C, 'NOW', lambda: self.clock),
                        patch.object(C, 'notify'), patch.object(C, '_finish_production_request')):
            mock = context.start(); self.addCleanup(context.stop)
            if context.attribute == 'notify': self.notify = mock
            if context.attribute == '_finish_production_request': self.finish = mock
        self.record()

    def record(self, run=None, phase=None):
        self.saved = copy.deepcopy(self.run if run is None else run)
        C.put(self.saved)
        C.write(self.root / 'state/producer-service-phase.json',
                self.saved['producerPhase'] if phase is None else phase)

    def recover(self):
        C.recover_stale_production(self.config)
        return C.read(self.root / 'runs' / self.rid / 'run.json')

    def test_old_run_with_live_bound_resume_is_unchanged(self):
        before = (self.root / 'runs' / self.rid / 'run.json').read_bytes()
        self.assertEqual(self.recover()['status'], 'PRODUCING')
        self.assertEqual(before, (self.root / 'runs' / self.rid / 'run.json').read_bytes())
        self.notify.assert_not_called(); self.finish.assert_not_called()

    def test_exact_reserved_deadline_recovers_without_resetting_allowance(self):
        self.clock = datetime(2026, 10, 3, 22, 23, 10, tzinfo=timezone.utc)
        result = self.recover()
        self.assertEqual(result['status'], 'BLOCKED')
        for key in ['remainingProductionSeconds', 'productionWorkerGrantSeconds',
                    'produceResumeReservation', 'produceResumeCheckpointSha256']:
            self.assertEqual(result[key], self.run[key])
        self.assertFalse(result['producerPhaseActive']); self.notify.assert_called_once()

    def test_missing_or_mismatched_authoritative_phase_recovers_orphan(self):
        path = self.root / 'state/producer-service-phase.json'
        path.unlink(); self.assertEqual(self.recover()['status'], 'BLOCKED')
        self.record(phase={**self.phase, 'invocationId': 'b' * 32})
        self.assertEqual(self.recover()['status'], 'BLOCKED')

    def test_future_or_naive_phase_never_extends_old_run(self):
        for started in [(self.clock + timedelta(minutes=1)).isoformat(), '2026-10-03T21:45:04']:
            with self.subTest(started=started):
                run = copy.deepcopy(self.run); run['producerPhase']['phaseStartedAt'] = started
                self.record(run); self.assertEqual(self.recover()['status'], 'BLOCKED')

    def test_bad_budget_or_scope_cannot_protect_stale_run(self):
        mutations = [
            lambda r: r.update(producerPhaseActive=False),
            lambda r: r.update(productionAttempt=2),
            lambda r: r.update(productionWorkerGrantSeconds=5701),
            lambda r: r.update(remainingProductionSeconds=2287),
            lambda r: r['producerPhase'].update(workerGrantSeconds=float('nan')),
            lambda r: r['producerPhase'].update(workerGrantSeconds=float('inf')),
            lambda r: r['producerPhase'].update(workerGrantSeconds=True),
            lambda r: r['producerPhase'].update(workerGrantSeconds=-1),
            lambda r: r['producerPhase'].update(runId='another-run'),
            lambda r: r['producerPhase'].update(runStatus='REVIEWING'),
            lambda r: r['producerPhase'].update(invocationId='invalid'),
            lambda r: r['producerPhase'].update(serviceMainPID=0),
            lambda r: r['produceResumeReservation'].update(elapsedWorkerSeconds=3413),
            lambda r: r['produceResumeReservation'].update(workerSeconds=2287),
            lambda r: r['produceResumeReservation'].update(originalWorkerGrantSeconds=6000),
            lambda r: r['produceResumeReservation'].update(productionAttempt=2),
            lambda r: r['produceResumeReservation'].update(checkpointSha256='b' * 64),
            lambda r: r['produceResumeReservation'].update(finishedAt=self.clock.isoformat()),
            lambda r: r['produceResumeReservation'].update(workerReturnedAt=self.clock.isoformat()),
            lambda r: r['produceResumeReservation'].update(reservedAt=self.clock.isoformat()),
        ]
        for index, mutation in enumerate(mutations):
            with self.subTest(index=index):
                run = copy.deepcopy(self.run); mutation(run); self.record(run)
                self.assertEqual(self.recover()['status'], 'BLOCKED')

    def test_current_other_run_does_not_protect_old_resume(self):
        self.record(phase={**self.phase, 'runId': '20261003T220005Z',
                           'invocationId': 'b' * 32, 'serviceMainPID': 7067})
        self.assertEqual(self.recover()['status'], 'BLOCKED')

    def test_fresh_ordinary_worker_uses_original_staleness_policy(self):
        run = copy.deepcopy(self.run); run['createdAt'] = (self.clock - timedelta(minutes=1)).isoformat()
        run['producerPhaseActive'] = False; self.record(run)
        self.assertEqual(self.recover()['status'], 'PRODUCING')

    def test_finished_and_publishing_states_are_untouched(self):
        for status in ['BLOCKED', 'READY', 'PUBLISHING', 'PUBLISHED_VERIFIED']:
            with self.subTest(status=status):
                run = copy.deepcopy(self.run); run['status'] = status; self.record(run)
                before = (self.root / 'runs' / self.rid / 'run.json').read_bytes()
                self.assertEqual(self.recover()['status'], status)
                self.assertEqual(before, (self.root / 'runs' / self.rid / 'run.json').read_bytes())

    def test_legacy_orphan_without_resume_metadata_still_recovers(self):
        run = copy.deepcopy(self.run); run.pop('producerPhase'); run.pop('produceResumeReservation')
        # Write directly because the fixture otherwise constructs its phase.
        C.put(run); self.assertEqual(self.recover()['status'], 'BLOCKED')


if __name__ == '__main__': unittest.main()
