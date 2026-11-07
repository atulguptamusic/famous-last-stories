"""The service must allow every bounded uploader phase to finish safely."""
import importlib.util
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('publisher_budget', ROOT / 'scripts/publisher.py')
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)


class ServiceBudgetTests(unittest.TestCase):
    def test_service_covers_all_phase_timeouts_and_shutdown_grace(self):
        phases = ('preflight', 'facebook', 'youtube', 'verify', 'metadata', 'covers')
        phase_seconds = sum(publisher.ACTION_TIMEOUT_SECONDS.get(p, publisher.DEFAULT_ACTION_TIMEOUT_SECONDS)
                            for p in phases)
        shutdown_seconds = 20 * len(phases)
        unit = (ROOT / 'systemd/fls-autopilot-publish.service').read_text()
        match = re.search(r'^TimeoutStartSec=(\d+)(min|s)$', unit, re.M)
        self.assertIsNotNone(match)
        service_seconds = int(match[1]) * (60 if match[2] == 'min' else 1)
        self.assertGreaterEqual(service_seconds, phase_seconds + shutdown_seconds)


if __name__ == '__main__':
    unittest.main()
