#!/usr/bin/env python3
"""Quiet automatic storage recovery, using the existing VPS coordinators.

Run before maintenance.lock is acquired. The admission command is an
ExecCondition: exit 1 skips a new producer invocation until the unchanged
canonical disk budget is available. It never stops an existing worker.
"""
from pathlib import Path
from datetime import datetime, timezone
import argparse
import contextlib
import fcntl
import hashlib
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import control as C

CONFIG = ROOT / 'storage/automatic-maintenance.json'
STATE = ROOT / 'state/automatic-storage.json'
LOCK = ROOT / 'state/automatic-storage.lock'
NOTICES = ROOT / 'state/automatic-storage-notices'
OWNER_INSTRUCTION = 'can you make auto storage fixation schedule task that will fix storage in vps so i dont have to manage it man'
GIB = 1024 ** 3


def now():
    return datetime.now(timezone.utc)


def owned_json(path, maximum=32768):
    s = path.lstat()
    if (path.resolve() != path or not stat.S_ISREG(s.st_mode)
            or s.st_uid != os.geteuid() or s.st_nlink != 1
            or s.st_mode & 0o022 or s.st_size > maximum):
        raise ValueError('Unsafe automatic storage metadata')
    raw = path.read_bytes()
    fields = ('st_dev', 'st_ino', 'st_mode', 'st_uid', 'st_nlink', 'st_size', 'st_mtime_ns', 'st_ctime_ns')
    after = path.lstat()
    if any(getattr(after, key) != getattr(s, key) for key in fields):
        raise ValueError('Automatic storage metadata changed during read')
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError('Automatic storage metadata must be an object')
    return value


def config():
    value = owned_json(CONFIG)
    if (type(value.get('schemaVersion')) is not int or value['schemaVersion'] != 1 or value.get('authorized') is not True
            or type(value.get('enabled')) is not bool
            or value.get('ownerInstruction') != OWNER_INSTRUCTION
            or value.get('workspace') != str(C.WORK)
            or value.get('pressureBelowFreeBytes') != 4 * GIB
            or value.get('archiveCooldownSeconds') != 900
            or value.get('unresolvedAlertAfterSeconds') != 7200
            or not isinstance(value.get('cacheModuleSha256'), str)
            or len(value['cacheModuleSha256']) != 64):
        raise ValueError('Automatic storage authorization or bounds differ')
    return value


def validate_archive_policy(value):
    # Archive selection, remote verification, member classes and Story gates
    # remain in the existing archive implementation, not this observer.
    helper = C.module('fls_auto_storage_archive', ROOT / 'storage/archive.py')
    policy, evidence = helper.cleanup_policy({'cleanup': {'policy': C.read(ROOT / 'storage/policy.json')}})
    if not evidence or policy.get('pressure_below_free_bytes') != value['pressureBelowFreeBytes']:
        raise ValueError('Proactive archive pressure policy is not active')


def free_bytes():
    value = os.statvfs(C.WORK)
    return value.f_bavail * value.f_frsize


def budget(c):
    return C._production_disk_budget(c, C._pending_repair_project(C.runs()))


def idle_available():
    helper = C.module('fls_auto_storage_idle', ROOT / 'storage/archive.py')
    try:
        with helper.canonical_idle_guards():
            return True
    except ValueError as error:
        if str(error).startswith('Canonical ') and str(error).endswith(' lock is busy'):
            return False
        raise


@contextlib.contextmanager
def observer_lock():
    fd = os.open(LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        s = os.fstat(fd)
        if not stat.S_ISREG(s.st_mode) or s.st_uid != os.geteuid() or s.st_nlink != 1 or s.st_mode & 0o022:
            raise ValueError('Unsafe automatic storage lock')
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        current = LOCK.lstat()
        if (current.st_dev, current.st_ino) != (s.st_dev, s.st_ino) or LOCK.resolve() != LOCK:
            raise ValueError('Automatic storage lock changed')
        yield True
    finally:
        os.close(fd)


def save(value):
    if STATE.exists() or STATE.is_symlink():
        owned_json(STATE)
    C.write(STATE, value)
    os.chmod(STATE, 0o600)


def request_archive():
    """Request the original systemd service; never launch a worker ourselves."""
    unit = 'fls-autopilot-archive.service'
    result = subprocess.run(['systemctl', '--user', 'show', unit,
                             '--property=LoadState,ActiveState'],
                            capture_output=True, text=True, timeout=10, check=True)
    fields = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
    if fields.get('LoadState') != 'loaded':
        return {'status': 'ARCHIVE_SERVICE_UNAVAILABLE'}
    if fields.get('ActiveState') in {'active', 'activating', 'deactivating'}:
        return {'status': 'EXISTING_ARCHIVE_ALREADY_RUNNING'}
    result = subprocess.run(['systemctl', '--user', 'start', unit, '--no-block'],
                            capture_output=True, text=True, timeout=10)
    return {'status': 'EXISTING_ARCHIVE_REQUESTED' if result.returncode == 0 else 'ARCHIVE_REQUEST_FAILED',
            'reclaimedBytesClaimed': 0}


def clean_cache(cfg):
    path = ROOT / 'storage/cache_maintenance.py'
    if hashlib.sha256(path.read_bytes()).hexdigest() != cfg['cacheModuleSha256']:
        raise ValueError('Reviewed download-cache helper changed')
    helper = C.module('fls_auto_storage_cache', path)
    result = helper.run(apply=True)
    # The complete immutable per-file audit stays at the cache helper's receipt
    # path. A compact heartbeat must never grow with the number of cache files.
    return {key: result[key] for key in
            ('status', 'proposal', 'receipt', 'proposalPath', 'receiptPath',
             'removedFileCount', 'removedAllocatedBytes', 'errorType') if key in result}


def age(value, current):
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed > current:
        raise ValueError('Automatic storage state timestamp differs')
    return (current - parsed).total_seconds()


def notice_directory():
    NOTICES.mkdir(mode=0o700, exist_ok=True)
    s = NOTICES.lstat()
    if (NOTICES.resolve() != NOTICES or not stat.S_ISDIR(s.st_mode)
            or s.st_uid != os.geteuid() or s.st_mode & 0o077):
        raise ValueError('Unsafe automatic storage notice spool')


def attempt_notice(path):
    event = owned_json(path, 8192)
    event_id = event.get('eventId', '')
    if (not re.fullmatch(r'automatic-storage-\d{8}T\d{12}Z-(?:space-wait|unresolved|recovered)', event_id)
            or path.name != 'pending-' + event_id + '.json'
            or event.get('kind') not in {'attention', 'recovered'}
            or not isinstance(event.get('summary'), str) or len(event['summary']) > 1500):
        raise ValueError('Automatic storage notice identity differs')
    result = C.notify(event_id, event['kind'], event['summary'], reports=[str(STATE)])
    accepted = isinstance(result, dict) and (
        result.get('status') in {'queued', 'pending_jordan'} or (
            result.get('status') == 'duplicate_suppressed'
            and result.get('previous_status') in {'queued', 'pending_jordan'}))
    uncertain_attempt = isinstance(result, dict) and (
        result.get('status') in {'failed', 'unknown'} or (
            result.get('status') == 'duplicate_suppressed'
            and result.get('previous_status') in {'failed', 'unknown', 'attempting'}))
    event.update(lastAttemptAt=now().isoformat(),
                 status='ENQUEUED_NOT_DELIVERY_CONFIRMED' if accepted else
                        'UNCONFIRMED_RECONCILIATION_REQUIRED' if uncertain_attempt else 'PENDING',
                 bridgeStatus=result.get('status') if isinstance(result, dict) else 'NO_RESULT')
    if isinstance(result, dict) and result.get('status') == 'duplicate_suppressed':
        event['previousBridgeStatus'] = result.get('previous_status')
    C.write(path, event)
    os.chmod(path, 0o600)
    if accepted or uncertain_attempt:
        target = path.with_name(('queued-' if accepted else 'held-') + event_id + '.json')
        if target.exists() or target.is_symlink():
            raise ValueError('Automatic storage notice already reconciled')
        path.rename(target)
    # Failed/unknown/disabled bridges retain this exact event ID. Rechecking
    # cannot replay the bridge's already-attempted CLI delivery.
    return accepted


def flush_notices():
    if not NOTICES.exists() and not NOTICES.is_symlink():
        return
    notice_directory()
    # Rotate retries so old disabled/pre-enqueue failures cannot starve newer
    # notices. A bridge-recorded ambiguous attempt is preserved in held-* and
    # never resent or relabelled as accepted.
    pending = []
    for path in NOTICES.glob('pending-*.json'):
        event = owned_json(path, 8192)
        pending.append((event.get('lastAttemptAt', event.get('createdAt', '')), path))
    for _, path in sorted(pending)[:3]:
        attempt_notice(path)


def notice(state, name, summary, kind):
    notice_directory()
    event_id = 'automatic-storage-' + state['episodeId'] + '-' + name
    pending = NOTICES / ('pending-' + event_id + '.json')
    queued = NOTICES / ('queued-' + event_id + '.json')
    held = NOTICES / ('held-' + event_id + '.json')
    if queued.exists() or queued.is_symlink():
        owned_json(queued, 8192)
        return True
    if held.exists() or held.is_symlink():
        owned_json(held, 8192)
        return False
    if not pending.exists() and not pending.is_symlink():
        event = {'eventId': event_id, 'kind': kind, 'summary': summary,
                 'createdAt': now().isoformat(), 'status': 'PENDING'}
        fd = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'w') as handle:
            json.dump(event, handle)
            handle.flush()
            os.fsync(handle.fileno())
    return attempt_notice(pending)


def healthy(state, actual):
    previous = state.get('status')
    state.update(status='HEALTHY', actualFreeBytes=actual)
    if previous in {'RECOVERING', 'PRODUCTION_SPACE_WAIT'} and state.get('episodeId'):
        gain = actual - state.get('episodeInitialFreeBytes', actual)
        if state.get('productionSpaceBlocked') or gain >= 64 * 1024 ** 2:
            notice(state, 'recovered', f'Automatic storage check: disk headroom has recovered to {actual/GIB:.2f} GiB. Existing production can continue on its usual timer.', 'recovered')
    state.pop('episodeId', None)
    state.pop('episodeStartedAt', None)
    save(state)
    return {'status': 'HEALTHY', 'actualFreeBytes': actual, 'newArchiveRequest': False}


def tick():
    cfg = config()
    c = C.settings()
    if not cfg['enabled'] or c.get('enabled') is not True:
        return {'status': 'PAUSED', 'storageActionsStarted': False}
    validate_archive_policy(cfg)
    with observer_lock() as acquired:
        if not acquired:
            return {'status': 'OBSERVER_ALREADY_RUNNING'}
        flush_notices()
        current = now()
        before = free_bytes()
        required = budget(c)['minimumFreeBytes']
        state = owned_json(STATE) if STATE.exists() else {}
        state.update(schemaVersion=1, checkedAt=current.isoformat(), freeBeforeBytes=before,
                     minimumProductionFreeBytes=required, pressureBelowFreeBytes=cfg['pressureBelowFreeBytes'],
                     cleanup={'status': 'NOT_NEEDED'}, archiveAction={'status': 'NOT_REQUESTED'})
        if before >= cfg['pressureBelowFreeBytes']:
            return healthy(state, before)
        if not state.get('episodeId'):
            state.update(episodeId=current.strftime('%Y%m%dT%H%M%S%fZ'),
                         episodeStartedAt=current.isoformat(), episodeInitialFreeBytes=before,
                         noticeAttempts=[], productionSpaceBlocked=False)
        state['status'] = 'PRODUCTION_SPACE_WAIT' if before < required else 'RECOVERING'
        save(state)
        if idle_available():
            try:
                state['cleanup'] = clean_cache(cfg)
            except Exception as error:
                state['cleanup'] = {'status': 'HELD', 'errorType': type(error).__name__}
            after_cache = free_bytes()
            if after_cache < cfg['pressureBelowFreeBytes']:
                last = state.get('lastArchiveRequestAttemptAt')
                if not last or age(last, current) >= cfg['archiveCooldownSeconds']:
                    state['lastArchiveRequestAttemptAt'] = current.isoformat()
                    save(state)  # Durable attempt/cooldown before a dispatch.
                    try:
                        state['archiveAction'] = request_archive()
                    except Exception as error:
                        state['archiveAction'] = {'status': 'ARCHIVE_REQUEST_FAILED', 'errorType': type(error).__name__}
                else:
                    state['archiveAction'] = {'status': 'COOLDOWN'}
        else:
            state['cleanup'] = {'status': 'DEFERRED_ACTIVE_WORK', 'deletedFiles': 0}
            state['archiveAction'] = {'status': 'WAIT_FOR_NATURAL_IDLE_WINDOW'}
        actual = free_bytes()
        state.update(actualFreeBytes=actual, measuredFreeDeltaBytes=actual-before)
        if actual >= cfg['pressureBelowFreeBytes']:
            return healthy(state, actual)
        if actual < required:
            state.update(status='PRODUCTION_SPACE_WAIT', productionSpaceBlocked=True)
            notice(state, 'space-wait', 'Automatic storage recovery is waiting for a safe cleanup window or verified Drive offload. New renders wait for the existing disk reserve; active work and published posts are retained.', 'attention')
        if age(state['episodeStartedAt'], current) >= cfg['unresolvedAlertAfterSeconds']:
            notice(state, 'unresolved', 'Automatic storage recovery has not restored its buffer after two hours. Protected or unverified files remain intact; inspect the storage report and existing archive holds.', 'attention')
        save(state)
        return {'status': state['status'], 'actualFreeBytes': actual,
                'minimumProductionFreeBytes': required, 'cleanupStatus': state['cleanup'].get('status'),
                'archiveStatus': state['archiveAction'].get('status'),
                'measuredFreeDeltaBytes': state['measuredFreeDeltaBytes']}


def admission():
    c = C.settings()
    if c.get('enabled') is not True:
        return False, {'status': 'PAUSED'}
    required = budget(c)['minimumFreeBytes']
    before = free_bytes()
    if before >= required:
        return True, {'status': 'DISK_ADMITTED', 'actualFreeBytes': before,
                      'minimumProductionFreeBytes': required}
    # An observer configuration problem must not stop a healthy producer.
    # Below the unchanged canonical minimum, it must not waive that reserve.
    cfg = config()
    if not cfg['enabled']:
        return False, {'status': 'CANONICAL_DISK_BUDGET_WAIT_AUTOMATIC_RECOVERY_DISABLED',
                       'actualFreeBytes': before, 'minimumProductionFreeBytes': required}
    result = tick()
    actual = free_bytes()
    return actual >= required, dict(result, productionAdmitted=actual >= required,
                                     actualFreeBytes=actual)


def configuration_event_id(error):
    # Unchanged failures stay quiet; a different configuration/code generation
    # gets its own alert. Never put exception text or configuration bytes in it.
    digest = hashlib.sha256(type(error).__name__.encode())
    for path in (Path(__file__), CONFIG):
        try:
            s = path.lstat()
            identity = [s.st_dev, s.st_ino, s.st_uid, s.st_mode, s.st_size, s.st_mtime_ns, s.st_ctime_ns]
            digest.update(json.dumps(identity).encode())
            if stat.S_ISREG(s.st_mode) and s.st_uid == os.geteuid() and s.st_size <= 32768:
                digest.update(path.read_bytes())
        except OSError:
            digest.update(b'unavailable')
    return 'automatic-storage-configuration-held-' + digest.hexdigest()[:24]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['tick', 'admission'])
    args = parser.parse_args()
    try:
        if args.action == 'admission':
            allowed, result = admission()
            code = 0 if allowed else 1
        else:
            result, code = tick(), 0
    except Exception as error:
        result = {'status': 'AUTOMATIC_STORAGE_HELD', 'errorType': type(error).__name__,
                  'storageActionsClaimed': False}
        C.notify(configuration_event_id(error), 'attention',
                 'Automatic storage maintenance could not validate its configuration. Files were retained; inspect the VPS storage helper.', reports=[str(CONFIG)])
        code = 1 if args.action == 'admission' else 0
    print(json.dumps(result))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
