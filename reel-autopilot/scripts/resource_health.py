#!/usr/bin/env python3
"""Bounded Linux CPU preflight for new production, without allocating a run."""
from datetime import datetime, timezone
from pathlib import Path
import math
import time


SAMPLE_COUNT = 3
INTERVAL_SECONDS = 1.0
STARVATION_STEAL_PERCENT = 70.0


def parse_cpu_ticks(raw):
    # guest/guest_nice are already included in user/nice; counting them again
    # would understate the share of time withheld by the hypervisor.
    line = next((line for line in raw.splitlines() if line.startswith('cpu ')), None)
    if line is None:
        raise ValueError('Aggregate Linux CPU counters unavailable')
    fields = line.split()[1:]
    if not 8 <= len(fields) <= 10:
        raise ValueError('Unexpected aggregate CPU counters')
    if any(not field.isdecimal() for field in fields):
        raise ValueError('Invalid aggregate CPU counters')
    return tuple(int(field) for field in fields[:8])


def cpu_interval(before, after):
    if len(before) != 8 or len(after) != 8:
        raise ValueError('Missing CPU interval counters')
    delta = [end - start for start, end in zip(before, after)]
    if any(value < 0 for value in delta):
        raise ValueError('CPU counters reset during preflight')
    total = sum(delta)
    if total <= 0:
        raise ValueError('No advancing CPU counters')
    return {'totalTicks': total, 'stealTicks': delta[7],
            'stealPercent': 100.0 * delta[7] / total}


def _read_cpu_ticks():
    raw = Path('/proc/stat').read_text()
    if len(raw) > 1024 * 1024:
        raise ValueError('CPU counter read exceeds bound')
    return parse_cpu_ticks(raw)


def _pressure():
    try:
        raw = Path('/proc/pressure/cpu').read_text()
        if len(raw) > 4096:
            return None
        fields = dict(item.split('=', 1) for item in raw.splitlines()[0].split()[1:])
        value = float(fields['avg10'])
        return value if math.isfinite(value) and 0 <= value <= 100 else None
    except (OSError, ValueError, KeyError, IndexError):
        return None


def sample_cpu_health():
    """Three one-second deltas. A hold spends no worker time or new attempt."""
    report = {'schemaVersion': 1, 'status': 'CPU_HEALTH_UNKNOWN',
              'sampleIntervalSeconds': INTERVAL_SECONDS, 'sampleCount': SAMPLE_COUNT,
              'thresholdStealPercent': STARVATION_STEAL_PERCENT, 'samples': []}
    try:
        before = _read_cpu_ticks()
        for _ in range(SAMPLE_COUNT):
            time.sleep(INTERVAL_SECONDS)
            after = _read_cpu_ticks()
            report['samples'].append(cpu_interval(before, after))
            before = after
        total = sum(sample['totalTicks'] for sample in report['samples'])
        stolen = sum(sample['stealTicks'] for sample in report['samples'])
        report['stealPercent'] = 100.0 * stolen / total
        report['status'] = ('CPU_STARVED' if all(sample['stealPercent'] >=
                           STARVATION_STEAL_PERCENT for sample in report['samples'])
                           else 'CPU_AVAILABLE')
        report['cpuPressureAvg10'] = _pressure()
    except (OSError, ValueError, TypeError) as error:
        report['reason'] = str(error)[:300] or type(error).__name__
    report['checkedAt'] = datetime.now(timezone.utc).isoformat()
    return report
