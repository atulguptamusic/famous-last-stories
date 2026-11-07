"""A failed CLI must retain the actual systemd worker phase, offline."""
import contextlib
from datetime import datetime, timezone
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('producer_failure_control', BASE / 'scripts/control.py')
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)


class ProducerFailureTrackingTests(unittest.TestCase):
    def test_capacity_failure_preserves_actual_worker_invocation(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as guards:
            work = Path(tmp)
            root = work / 'reel-autopilot'
            (root / 'production').mkdir(parents=True)
            (root / 'runs').mkdir()
            (root / 'production/worker-prompt.md').write_text('Offline producer fixture')
            now = datetime(2026, 10, 12, 8, 45, 11, tzinfo=timezone.utc)
            config = {'timezone': 'UTC', 'producerQueueTarget': 1, 'maxProductionMinutes': 95,
                      'maxDiskMBPerProject': 350, 'model': 'gpt-6.1-sol', 'reasoningEffort': 'high'}
            values = {'ROOT': root, 'WORK': work, 'NOW': lambda: now}
            mocks = {'assert_enabled': config, 'lock': contextlib.nullcontext(True),
                     'recover_stale_production': None, 'runs': [],
                     '_production_disk_budget': {'minimumFreeBytes': 0},
                     '_pending_repair_project': None, '_owner_artist_focus': (None, None),
                     '_daily_editorial_focus': (None, None), '_production_requests': (None, None),
                     '_pending_production_request': (None, None, None), '_check_focus_selection': None,
                     '_production_capability_guard': None, '_production_resource_preflight': None,
                     '_bind_new_release_policy': None, '_finish_production_request': None, 'notify': None}
            for key, value in values.items():
                guards.enter_context(patch.object(C, key, value))
            for key, value in mocks.items():
                guards.enter_context(patch.object(C, key, return_value=value))
            guards.enter_context(patch.dict(C.os.environ, {'INVOCATION_ID': 'a' * 32}))

            def interrupted(prompt, out, log, model, effort, minutes, schema):
                C._track_producer_worker(out, minutes)
                raise AssertionError('Codex worker failed (1); inspect local run log')

            guards.enter_context(patch.object(C, 'worker', side_effect=interrupted))
            result = C.produce()
            saved = C.read(root / 'runs' / result['id'] / 'run.json')
            phase = C.read(root / 'state/producer-service-phase.json')
            self.assertEqual(saved['status'], 'BLOCKED')
            self.assertEqual(saved['producerPhase'], phase)
            self.assertEqual(saved['productionWorkerStartedAt'], phase['phaseStartedAt'])
            self.assertEqual(phase['invocationId'], 'a' * 32)
            self.assertEqual(phase['workerGrantSeconds'], 5700)
            self.assertEqual(saved['productionAttempt'], 1)
            self.assertIn('Codex worker failed (1)', saved['failure'])


if __name__ == '__main__':
    unittest.main()
