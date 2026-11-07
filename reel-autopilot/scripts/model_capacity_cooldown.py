"""Read-only fresh-selection cooldown after a proven Codex capacity exit."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from datetime import datetime, timedelta, timezone

COOLDOWN = timedelta(minutes=30)
PHASE_LOGS = {
    'production_worker': 'producer.log',
    'repair_worker': 'repair.log',
    'independent_review': 'reviewer.log',
    'capacity_resume_worker': 'capacity-resume.log',
}


def _time(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    assert result.tzinfo is not None, 'Naive capacity timestamp'
    return result.astimezone(timezone.utc)


def _bytes(path, root, maximum):
    path, root = Path(path), Path(root)
    assert path.is_absolute() and path.is_relative_to(root) and path == path.resolve()
    before = path.lstat()
    assert stat.S_ISREG(before.st_mode) and before.st_uid == os.getuid()
    assert before.st_nlink == 1 and not before.st_mode & 0o077
    assert 0 < before.st_size <= maximum
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as handle:
        actual = os.fstat(handle.fileno())
        stamp = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
        assert stamp(actual) == stamp(before)
        data = handle.read(maximum + 1)
        assert stamp(os.fstat(handle.fileno())) == stamp(actual)
    assert len(data) == before.st_size
    return data


def _proof(C, candidate, model, now):
    rid = candidate.get('id')
    assert isinstance(rid, str) and re.fullmatch(r'\d{8}T\d{6}Z', rid)
    folder = Path(C.ROOT) / 'runs' / rid
    run_bytes = _bytes(folder / 'run.json', C.ROOT, 256 * 1024)
    run = json.loads(run_bytes)
    assert run.get('id') == rid and run.get('status') == 'BLOCKED'
    assert _time(run['updatedAt']) >= now - COOLDOWN
    assert run.get('producerPhaseActive') is not True
    phase = run['producerPhase']
    assert phase['runId'] == rid and phase['phase'] in PHASE_LOGS
    assert re.fullmatch(r'[a-f0-9]{32}', phase['invocationId'])
    assert type(phase['serviceMainPID']) is int and phase['serviceMainPID'] > 0
    assert type(phase['workerGrantSeconds']) in (int, float) and phase['workerGrantSeconds'] > 0
    expected_status = 'REVIEWING' if phase['phase'] in {'independent_review', 'repair_worker'} else 'PRODUCING'
    assert phase['runStatus'] == expected_status
    if phase['phase'] == 'production_worker':
        assert run.get('producerModel') == model
        assert phase['phaseStartedAt'] == run.get('productionWorkerStartedAt')
        assert phase['workerGrantSeconds'] == run.get('productionWorkerGrantSeconds')
    log_path = folder / PHASE_LOGS[phase['phase']]
    log_bytes = _bytes(log_path, folder, 64 * 1024 * 1024)
    header = log_bytes.decode('utf-8').split('\nuser\n', 1)[0]
    assert header.startswith('OpenAI Codex v') and len(header) <= 4096
    assert '\nmodel: ' + model + '\n' in header
    assert '\nworkdir: ' + str(C.WORK) + '\n' in header
    session = re.search(r'^session id: ([a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})$', header, re.M)
    assert session
    sid = session.group(1)
    sessions = Path(getattr(C, 'SESSIONS_ROOT', Path.home() / '.codex/sessions'))
    matches = list(sessions.glob('*/*/*/rollout-*-' + sid + '.jsonl'))
    assert len(matches) == 1
    rollout = _bytes(matches[0], sessions, 64 * 1024 * 1024)
    rows = [json.loads(line) for line in rollout.splitlines() if line.strip()]
    assert rows[0]['type'] == 'session_meta'
    assert rows[0]['payload']['id'] == sid and rows[0]['payload']['cwd'] == str(C.WORK)
    assert rows[0]['payload']['session_id'] == sid
    assert rows[0]['payload']['originator'] == 'codex_exec' and rows[0]['payload']['source'] == 'exec'
    ends = [i for i, row in enumerate(rows) if row.get('type') == 'event_msg'
            and row.get('payload', {}).get('type') == 'task_complete']
    assert ends
    end = rows[ends[-1]]
    for trailing in rows[ends[-1] + 1:]:
        assert trailing['type'] == 'event_msg'
        assert trailing['payload']['type'] in {'item_completed', 'token_count'}
        assert trailing['payload'].get('turn_id') in (None, end['payload']['turn_id'])
        assert _time(end['timestamp']) <= _time(trailing['timestamp']) <= now
    assert end['payload'].get('last_agent_message') is None
    assert end['payload'].get('error', {}).get('codex_error_info') == 'server_overloaded'
    starts = [row for row in rows[:ends[-1]] if row.get('type') == 'event_msg'
              and row.get('payload', {}).get('type') == 'task_started']
    assert starts and starts[-1]['payload']['turn_id'] == end['payload']['turn_id']
    began, completed = _time(starts[-1]['timestamp']), _time(end['timestamp'])
    phase_start = _time(phase['phaseStartedAt'])
    assert _time(run['createdAt']) <= phase_start <= began < completed
    assert completed <= _time(run['updatedAt']) <= now + timedelta(seconds=60)
    assert phase_start <= now and completed <= now
    assert completed - phase_start <= timedelta(seconds=phase['workerGrantSeconds'] + 60)
    return {'runId': rid, 'model': model, 'completedAt': completed,
            'rolloutPath': str(matches[0]), 'rolloutSha256': hashlib.sha256(rollout).hexdigest(),
            'logSha256': hashlib.sha256(log_bytes).hexdigest(),
            'runSha256': hashlib.sha256(run_bytes).hexdigest()}


def check(C, records, c, now=None):
    """Return a bounded hold or None; never allocate, resume, write, or probe."""
    now = (now or C.NOW()).astimezone(timezone.utc)
    model = c.get('model')
    if not isinstance(model, str) or not re.fullmatch(r'[A-Za-z0-9._-]{1,100}', model):
        return None
    proofs, recent = [], []
    for candidate in records:
        try:
            if candidate.get('status') == 'BLOCKED' and now - COOLDOWN <= _time(candidate['updatedAt']) <= now + timedelta(seconds=60):
                recent.append(candidate)
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    for candidate in sorted(recent, key=lambda row: _time(row['updatedAt']), reverse=True)[:24]:
        try:
            proof = _proof(C, candidate, model, now)
            if now < proof['completedAt'] + COOLDOWN:
                proofs.append(proof)
        except (AssertionError, OSError, ValueError, KeyError, TypeError, UnicodeError,
                AttributeError, IndexError):
            continue  # An unproven or stale failure never holds selection.
    if not proofs:
        return None
    latest = max(proofs, key=lambda row: row['completedAt'])
    return {'status': 'MODEL_CAPACITY_COOLDOWN', 'runId': latest['runId'], 'model': model,
            'capacityFailureAtUtc': latest['completedAt'].isoformat(),
            'nextEligibleAtUtc': (latest['completedAt'] + COOLDOWN).isoformat(),
            'workerStarted': False, 'newProductionAttempts': 0,
            'evidence': {key: latest[key] for key in ('rolloutPath', 'rolloutSha256',
                         'logSha256', 'runSha256')}}
