import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location('resource_health',
    Path(__file__).resolve().parents[1] / 'scripts/resource_health.py')
H = importlib.util.module_from_spec(spec)
spec.loader.exec_module(H)


class CPUHealthTests(unittest.TestCase):
    def test_guest_time_is_not_double_counted(self):
        self.assertEqual(H.parse_cpu_ticks('cpu 10 2 3 4 5 6 7 8 9 10\ncpu0 1'),
                         (10, 2, 3, 4, 5, 6, 7, 8))

    def test_missing_and_invalid_counters_hold(self):
        for raw in ('cpu0 1 2 3 4 5 6 7 8', 'cpu 1 2 3',
                    'cpu 1 2 3 4 5 6 7 -8', 'cpu a 2 3 4 5 6 7 8'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                H.parse_cpu_ticks(raw)

    def test_interval_measures_hypervisor_steal(self):
        result = H.cpu_interval((0,) * 8, (10, 0, 4, 0, 0, 0, 0, 86))
        self.assertEqual(result['stealPercent'], 86)
        self.assertEqual(result['totalTicks'], 100)

    def test_reset_and_nonadvancing_counters_hold(self):
        for before, after in (((1,) * 8, (0,) * 8), ((1,) * 8, (1,) * 8)):
            with self.subTest(before=before), self.assertRaises(ValueError):
                H.cpu_interval(before, after)

    def sample(self, increments):
        ticks = [(0,) * 8]
        for steal in increments:
            previous = ticks[-1]
            ticks.append(tuple(value + delta for value, delta in zip(previous,
                (100 - steal, 0, 0, 0, 0, 0, 0, steal))))
        with patch.object(H, '_read_cpu_ticks', side_effect=ticks), \
                patch.object(H.time, 'sleep') as sleep, patch.object(H, '_pressure', return_value=97):
            result = H.sample_cpu_health()
            self.assertEqual(sleep.call_count, 3)
        return result

    def test_sustained_starvation_holds(self):
        result = self.sample([85, 86, 87])
        self.assertEqual(result['status'], 'CPU_STARVED')
        self.assertEqual(result['stealPercent'], 86)
        self.assertEqual(len(result['samples']), 3)
        self.assertEqual(result['cpuPressureAvg10'], 97)

    def test_transient_spike_does_not_hold(self):
        self.assertEqual(self.sample([85, 12, 87])['status'], 'CPU_AVAILABLE')

    def test_available_cpu(self):
        self.assertEqual(self.sample([0, 2, 3])['status'], 'CPU_AVAILABLE')

    def test_threshold_requires_all_intervals(self):
        self.assertEqual(self.sample([70, 70, 70])['status'], 'CPU_STARVED')
        self.assertEqual(self.sample([70, 69, 70])['status'], 'CPU_AVAILABLE')

    def test_missing_proc_fails_closed(self):
        with patch.object(H, '_read_cpu_ticks', side_effect=OSError('unavailable')), \
                patch.object(H.time, 'sleep') as sleep:
            result = H.sample_cpu_health()
        self.assertEqual(result['status'], 'CPU_HEALTH_UNKNOWN')
        self.assertEqual(result['samples'], [])
        sleep.assert_not_called()


if __name__ == '__main__':
    unittest.main()
