"""CPU pressure must not spend production attempts or affect publishing."""
import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location('resource_coordinator_test',
    Path(__file__).resolve().parents[1] / 'scripts/control.py')
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)


class ProducerResourceGuardTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        self.root = self.work / 'reel-autopilot'
        for name in ('state', 'runs'):
            (self.root / name).mkdir(parents=True)
        self.now = datetime(2026, 10, 8, 10, 50, tzinfo=timezone.utc)
        self.addCleanup(patch.stopall)
        patch.object(C, 'ROOT', self.root).start()
        patch.object(C, 'WORK', self.work).start()
        patch.object(C, 'NOW', return_value=self.now).start()
        self.notice = patch.object(C, 'notify').start()

    def helper(self, status):
        return types.SimpleNamespace(sample_cpu_health=lambda: {
            'schemaVersion': 1, 'status': status, 'stealPercent': 86,
            'samples': [{'stealPercent': 86}] * 3})

    def test_starved_cpu_creates_no_run_or_worker(self):
        config = {'timezone': 'America/New_York', 'producerQueueTarget': 2,
                  'maximumProductionAttemptsPerDay': 12}
        with patch.object(C, 'assert_enabled', return_value=config), \
                patch.object(C, 'recover_stale_production'), \
                patch.object(C, '_production_disk_budget', return_value={'minimumFreeBytes': 1}), \
                patch.object(C, '_owner_artist_focus', return_value=(None, None)), \
                patch.object(C, '_daily_editorial_focus', return_value=(None, None)), \
                patch.object(C, '_production_requests', return_value=(None, None)), \
                patch.object(C, '_pending_production_request', return_value=(None, None, None)), \
                patch.object(C, '_check_focus_selection'), \
                patch.object(C, '_production_capability_guard', return_value=None), \
                patch.object(C, '_model_capacity_hold', return_value=None), \
                patch.object(C, 'module', return_value=self.helper('CPU_STARVED')), \
                patch.object(C, 'worker') as worker:
            result = C.produce()
        self.assertEqual(result['status'], 'CPU_STARVED')
        self.assertFalse(result['workerStarted'])
        self.assertEqual(result['newProductionAttempts'], 0)
        self.assertEqual(list((self.root / 'runs').iterdir()), [])
        worker.assert_not_called()
        saved = self.root / 'state/resource-health.json'
        self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(saved.read_text())['status'], 'CPU_STARVED')

    def test_missing_sampler_fails_closed(self):
        with patch.object(C, 'module', side_effect=FileNotFoundError('missing sampler')):
            result = C._production_resource_preflight('2026-10-08')
        self.assertEqual(result['status'], 'RESOURCE_HEALTH_HELD')
        self.assertEqual(result['newProductionAttempts'], 0)
        self.notice.assert_not_called()

    def test_available_cpu_allows_normal_selection(self):
        with patch.object(C, 'module', return_value=self.helper('CPU_AVAILABLE')):
            self.assertIsNone(C._production_resource_preflight('2026-10-08'))

    def test_unpersisted_health_cannot_start_work(self):
        with patch.object(C, 'module', return_value=self.helper('CPU_AVAILABLE')), \
                patch.object(C, 'write', side_effect=OSError('disk unavailable')):
            result = C._production_resource_preflight('2026-10-08')
        self.assertEqual(result['status'], 'RESOURCE_HEALTH_HELD')
        self.assertFalse(result['workerStarted'])

    def test_reporting_never_resamples_cpu(self):
        with patch.object(C, 'module') as module:
            for minutes, expected in ((1, True), (21, False), (-1, False)):
                C.write(self.root / 'state/resource-health.json', {
                    'checkedAt': (self.now - timedelta(minutes=minutes)).isoformat(),
                    'status': 'CPU_STARVED'})
                self.assertEqual(C._saved_cpu_health() is not None, expected)
            module.assert_not_called()


if __name__ == '__main__':
    unittest.main()
