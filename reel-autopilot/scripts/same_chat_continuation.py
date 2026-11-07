"""Wake the owner's existing chat; never create threads, workers or uploads.

The existing maintenance timer invokes tick. A pending queue attempt, including
an ambiguous one, prevents another send. The receiving root must acknowledge it
and truthfully finish its one production cycle before another can be queued.
"""
from pathlib import Path
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
import re
import stat
import subprocess
import uuid

ROOT = Path(__file__).resolve().parents[1]
THREAD = '01a08a03-13bf-79f3-bcc8-3b311d3759f4'
CONFIG = ROOT / 'state/same-chat-continuation.json'
STATE = ROOT / 'state/same-chat-continuation'


def now():
    return datetime.now(timezone.utc)


def read(path):
    path = Path(path)
    s = path.lstat()
    assert stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid() and s.st_nlink == 1
    assert not s.st_mode & 0o022 and path == path.resolve()
    assert 0 < s.st_size < 4 * 1024 * 1024
    return json.loads(path.read_bytes())


def save(path, value):
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    assert not path.is_symlink()
    tmp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as out:
        json.dump(value, out, indent=2, ensure_ascii=False)
        out.write('\n')
        out.flush()
        os.fsync(out.fileno())
    os.replace(tmp, path)


def timestamp(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    assert result.tzinfo is not None
    return result


def configuration():
    cfg = read(CONFIG)
    assert cfg['schemaVersion'] == 1 and cfg['authorized'] is True
    assert cfg['threadId'] == THREAD and cfg['maximumPendingRequests'] == 1
    assert cfg['foregroundProductionOnly'] is True
    assert cfg['newThreadsAllowed'] is False and cfg['detachedProducerAllowed'] is False
    assert cfg['codexBinary'] == '/home/codexmobile/.local/bin/codex'
    assert 15 <= cfg['minimumWakeMinutes'] <= 120 and 60 <= cfg['activeLeaseMinutes'] <= 180
    raw = (ROOT / 'config/authorization.json').read_bytes()
    auth = json.loads(raw)
    assert hashlib.sha256(raw).hexdigest() == cfg['standingAuthorizationSha256']
    assert auth['authorized'] and auth['autonomousCreation'] and auth['autonomousPublishing']
    assert auth['maximumDailyReels'] == 6
    return cfg


def decision(cfg, settings, ledger, records, current, clock):
    """Pure admission decision; actual source/resource/release checks stay canonical."""
    if cfg['enabled'] is not True or settings['enabled'] is not True:
        return 'DISABLED'
    if current:
        phase = current['phase']
        if phase in {'ATTEMPTING', 'QUEUED', 'UNKNOWN', 'QUEUE_FAILED'}:
            return 'PENDING_ACKNOWLEDGEMENT'
        if phase == 'ACTIVE':
            age = clock - timestamp(current['heartbeatAt'])
            return 'ACTIVE' if age <= timedelta(minutes=cfg['activeLeaseMinutes']) else 'ACTIVE_LEASE_NEEDS_ATTENTION'
        assert phase == 'FINISHED', 'Unknown cycle phase; do not enqueue'
        if clock < timestamp(current['nextAllowedAt']):
            return 'WAITING'
    zone = ZoneInfo(settings['timezone'])
    day = clock.astimezone(zone).date()
    reservations = [r for r in ledger if timestamp(r['at']).astimezone(zone).date() == day]
    if len(reservations) >= min(6, settings['targetDailyReels']):
        return 'DAILY_CAP'
    ready = [r for r in records if r.get('status') == 'READY']
    if len(ready) >= min(settings.get('producerQueueTarget', 2), 6 - len(reservations)):
        return 'READY_QUEUE_FULL'
    attempts = [r for r in records if timestamp(r['createdAt']).astimezone(zone).date() == day]
    if len(attempts) >= settings.get('maximumProductionAttemptsPerDay', 12):
        return 'PRODUCTION_ATTEMPT_CAP'
    return 'ELIGIBLE'


def cycle_path(cycle_id):
    assert re.fullmatch(r'\d{8}T\d{6}Z-[a-f0-9]{12}', cycle_id)
    return STATE / 'cycles' / (cycle_id + '.json')


def message(cycle):
    return (
        '[FLS owner-authorized same-chat production continuation]\n'
        'The owner explicitly requested automatic creation and publishing in THIS existing chat without another Post message. '
        'This is one production wake-up, not a report-only event. First validate the saved activation and this exact pending cycle, then acknowledge it with:\n'
        f'python3 -B {__file__} ack --cycle-id {cycle["cycleId"]}\n'
        f'Activation: {CONFIG}\nCycle: {cycle_path(cycle["cycleId"])}\n'
        'If activation is disabled, the thread differs, or the cycle is not pending, do no production. '
        'Preserve any active owner task and steering. Read the current AGENTS.md and current source/edit guides. '
        'Root in this chat must research, script, edit and render ONE fresh eligible reel, or finish its already active foreground reel. '
        'Use the pinned Remotion toolchain, real matching footage, artist music and approved animated captions. '
        'Do not launch a detached producer, another user-facing thread, another scheduler or another uploader. '
        'Keep actual producer QA and real independent review; use the canonical coordinator for publication and verified Stories. '
        'Preserve normal-route authorization, all spacing/daily/resource/source/duplicate gates and old evidence. '
        'Pulse this cycle before long phases and bind its real run ID. When the cycle ends, finish it truthfully with this helper. '
        'If no further reel is eligible, record IDLE; if blocked, preserve the work and record BLOCKED with the actual reason. '
        'Do not promise virality, earnings or completed posting before public verification. '
        'Keep unchanged periodic checks quiet. This cycle authorizes one continuation only; the existing timer owns subsequent wake-ups.'
    )


def tick(runner=subprocess.run, clock=None, dry_run=False):
    clock = clock or now()
    cfg = configuration()
    settings = read(ROOT / 'config/settings.json')
    ledger = read(ROOT / 'state/publications.json')
    records = [read(p) for p in (ROOT / 'runs').glob('*/run.json')]
    current = read(STATE / 'current.json') if (STATE / 'current.json').exists() else None
    outcome = decision(cfg, settings, ledger, records, current, clock)
    stale_pending = (current and outcome == 'PENDING_ACKNOWLEDGEMENT'
                     and clock - timestamp(current['requestedAt']) > timedelta(hours=2))
    if not dry_run and (stale_pending or outcome == 'ACTIVE_LEASE_NEEDS_ATTENTION'):
        alert = STATE / 'alerts' / (current['cycleId'] + '.json')
        if not alert.exists():
            save(alert, {'status': 'ATTEMPTING', 'at': clock.isoformat(), 'cycleId': current['cycleId']})
            spec = importlib.util.spec_from_file_location('fls_continuation_reporting', ROOT / 'notifications/bridge.py')
            bridge = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(bridge)
            receipt = bridge.enqueue(dict(event_id='same-chat-continuation-' + current['cycleId'],
                kind='attention', summary='Same-chat FLS continuation needs attention: its queued request has not been acknowledged or its active heartbeat expired. No duplicate message, worker or upload was started. Inspect the exact cycle and preserve current work.',
                links=[], reports=[str(cycle_path(current['cycleId']))]))
            save(alert, {'status': 'REPORT_RECORDED', 'at': clock.isoformat(), 'report': receipt})
    if outcome != 'ELIGIBLE' or dry_run:
        return {'status': outcome, 'dryRun': dry_run, 'newProductionStarted': False}
    cycle_id = clock.strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:12]
    cycle = dict(schemaVersion=1, cycleId=cycle_id, threadId=THREAD, phase='ATTEMPTING',
                 requestedAt=clock.isoformat(), activationSha256=hashlib.sha256(CONFIG.read_bytes()).hexdigest(),
                 queueAttempts=1, deliveryConfirmed=False, productionStarted=False)
    cycle['messageSha256'] = hashlib.sha256(message(cycle).encode()).hexdigest()
    save(cycle_path(cycle_id), cycle)
    save(STATE / 'current.json', cycle)
    # Persist before sending. An ambiguous timeout/crash is never auto-retried.
    try:
        result = runner([cfg['codexBinary'], 'queue', '--thread', THREAD, '--message', message(cycle)],
                        cwd=ROOT.parent, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE, text=True, timeout=45, check=False)
        cycle.update(phase='QUEUED' if result.returncode == 0 else 'QUEUE_FAILED',
                     queueExitCode=result.returncode)
    except (subprocess.TimeoutExpired, OSError) as error:
        cycle.update(phase='UNKNOWN', errorType=type(error).__name__)
    cycle['queueFinishedAt'] = now().isoformat()
    save(cycle_path(cycle_id), cycle)
    save(STATE / 'current.json', cycle)
    return {'status': cycle['phase'], 'cycleId': cycle_id, 'threadId': THREAD,
            'deliveryConfirmed': False, 'newProductionStarted': False}


def update(action, cycle_id, run_id=None, result=None, reason=None):
    cfg = configuration()
    assert cfg['enabled'], 'Same-chat continuation is disabled'
    current = read(STATE / 'current.json')
    assert current['cycleId'] == cycle_id and current['threadId'] == THREAD
    assert current == read(cycle_path(cycle_id))
    assert current['activationSha256'] == hashlib.sha256(CONFIG.read_bytes()).hexdigest()
    if action == 'ack':
        assert current['phase'] in {'QUEUED', 'UNKNOWN', 'ATTEMPTING'}
        current.update(phase='ACTIVE', deliveryConfirmed=True, acknowledgedAt=now().isoformat())
    else:
        assert current['phase'] == 'ACTIVE'
    current['heartbeatAt'] = now().isoformat()
    if run_id:
        assert re.fullmatch(r'\d{8}T\d{6}Z', run_id)
        run = read(ROOT / 'runs' / run_id / 'run.json')
        assert run['foregroundProduction']['threadId'] == THREAD
        assert not current.get('runId') or current['runId'] == run_id
        current['runId'] = run_id
    if action == 'finish':
        assert result in {'READY', 'PUBLISHED', 'BLOCKED', 'IDLE'}
        if result in {'READY', 'PUBLISHED'}:
            assert current.get('runId')
            run = read(ROOT / 'runs' / current['runId'] / 'run.json')
            if result == 'READY':
                assert run['status'] == 'READY'
            else:
                assert run['status'].startswith('PUBLISHED_VERIFIED') and run.get('receipt')
        assert reason and len(reason) <= 2000
        delay = 60 if result == 'BLOCKED' else cfg['minimumWakeMinutes']
        current.update(phase='FINISHED', result=result, reason=reason, finishedAt=now().isoformat(),
                       nextAllowedAt=(now() + timedelta(minutes=delay)).isoformat())
    save(cycle_path(cycle_id), current)
    save(STATE / 'current.json', current)
    return {'status': current['phase'], 'cycleId': cycle_id, 'deliveryConfirmed': current['deliveryConfirmed']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['tick', 'ack', 'pulse', 'finish'])
    parser.add_argument('--cycle-id')
    parser.add_argument('--run-id')
    parser.add_argument('--result', choices=['READY', 'PUBLISHED', 'BLOCKED', 'IDLE'])
    parser.add_argument('--reason')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    STATE.mkdir(mode=0o700, exist_ok=True)
    with (STATE / 'coordinator.lock').open('a+') as handle:
        os.chmod(STATE / 'coordinator.lock', 0o600)
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        try:
            output = tick(dry_run=args.dry_run) if args.action == 'tick' else update(
                args.action, args.cycle_id, args.run_id, args.result, args.reason)
        except (ValueError, KeyError, AssertionError, OSError, TypeError) as error:
            output = {'status': 'HELD', 'reason': str(error)[:500], 'newProductionStarted': False}
        if args.action != 'tick' or args.dry_run or output['status'] in {'QUEUED', 'UNKNOWN', 'QUEUE_FAILED', 'HELD', 'ACTIVE_LEASE_NEEDS_ATTENTION'}:
            print(json.dumps(output))


if __name__ == '__main__':
    os.umask(0o077)
    main()
