"""One exact held Puddle archive admission; no upload/cleanup implementation.

The original manifest, signatures, staged parts and known ID are unchanged.
This module only reserves one existing archive-coordinator worker. The ordinary
archive.py protocol owns every upload attempt, readback and guarded release.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re

RID = '20261018T111503Z'
NAME = 'remotion-auto-beatles-ringo-puddle-coat-' + RID
VIDEO = 'fa1ade3fc638333590a7ce397d44b6022ec8dbb448e90c38e42f5706b88bcaaf'
MANIFEST_SHA256 = '484ce80890c5f82e51a7dc29ef77649eedd5dad77f95e35f6cc54b717142e77a'
KNOWN = {1: '1-v5cnq1H5_6IdLjDR6AlB_8F43-wv52i'}
PERMITTED = [2, 3, 4, 5]
INSTRUCTION = 'Keep posting in automation properly'
OWNER = 'User in Codex thread 01a08a03-13bf-79f3-bcc8-3b311d3759f4'
VERIFIED = 'Private identity and size; full streamed SHA256 and MD5 readback'


def _sha(raw): return hashlib.sha256(raw).hexdigest()
def _encoded(value): return (json.dumps(value, indent=2, ensure_ascii=False) + '\n').encode()
def _time(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None: raise ValueError('Timezone-aware exact archive request required')
    return parsed

def request_path(A): return A.BASE.parent / 'state/archive-upload-puddle-requests' / (RID + '.json')
def reservation_path(A): return request_path(A).with_name(RID + '-reservation.json')
def _private(A, path):
    raw = A._private_budget_bytes(path, A.BASE.parent)
    return json.loads(raw), _sha(raw)
def _run_base(run): return {k: v for k, v in run.items() if k not in ('archive', 'archiveHistory', 'updatedAt')}

def _authority(A):
    root = A.BASE.parent
    auth, auth_sha = _private(A, root / 'config/authorization.json')
    if not (auth.get('authorized') is True and auth.get('autonomousPublishing') is True
            and auth.get('authorizedBy') == OWNER and auth.get('facebookSchedulingAllowed') is False):
        raise ValueError('Standing owner authority inactive')
    return {str(root / 'config/authorization.json'): auth_sha,
            str(A.POLICY_PATH): A.hashes(A.POLICY_PATH)['sha256'],
            str(A.BASE / 'archive.py'): A.hashes(A.BASE / 'archive.py')['sha256'],
            str(root / 'scripts/archive_runner.py'): A.hashes(root / 'scripts/archive_runner.py')['sha256'],
            str(A.BASE / 'archive_upload_puddle_continuation_v1.py'): A.hashes(A.BASE / 'archive_upload_puddle_continuation_v1.py')['sha256']}


def _scope(A, project, m):
    if project.name != NAME or project.parent != A.WORK or project != project.resolve():
        raise ValueError('Only exact111503 Puddle archive may continue')
    if (m.get('project') != str(project) or m.get('owner') != A.OWNER or m.get('folder_id') != A.FOLDER_ID
            or m.get('publication', {}).get('run_id') != RID or m['publication'].get('video_sha256') != VIDEO
            or A.publication(project) != m['publication']):
        raise ValueError('Exact verified publication/archive destination differs')
    if not isinstance(m.get('files'), list) or not 1 <= len(m['files']) <= 4000:
        raise ValueError('Bounded sealed member set required')
    if len({row['path'] for row in m['files']}) != len(m['files']): raise ValueError('Duplicate sealed member')
    if [p.get('index') for p in m.get('parts', [])] != [1, 2, 3, 4, 5] or not m['parts'][4].get('manifest_sidecar'):
        raise ValueError('Exact fourTARpart+sidecar shape required')
    if m.get('cleanup', {}).get('performed') is not False or any(row.get('offloaded_at') or row.get('offload_started_at') for row in m['files']):
        raise ValueError('Cleanup already attempted; exact upload continuation unavailable')
    first = A.part_for(m, 1)
    if first.get('status') != 'verified' or first.get('remote_id') != KNOWN[1] or first.get('verification') != VERIFIED:
        raise ValueError('Accepted part1 must retain exact known verified ID')
    for index in PERMITTED:
        part = A.part_for(m, index)
        if part.get('status') != 'staged' or any(part.get(k) for k in ('upload_attempt_at', 'remote_id', 'uploaded_at', 'verified_at')):
            raise ValueError('Only never-attempted parts2–5 may continue')
    known_ids = [p['remote_id'] for p in m['parts'] if p.get('remote_id')]
    if len(known_ids) != len(set(known_ids)): raise ValueError('Archive remote IDs must remain unique')
    run, _ = _private(A, A.BASE.parent / 'runs' / RID / 'run.json')
    if not str(run.get('status', '')).startswith('PUBLISHED_VERIFIED') or run.get('projectPath') != str(project) or run.get('videoSha256') != VIDEO:
        raise ValueError('Registered published run differs')
    return run


def _staging(A, part):
    path = Path(part['staging_path'])
    if path != path.resolve() or path.parent.parent != A.RAM_ROOT or not path.parent.name.startswith('fls-auto-archive-'):
        raise ValueError('Existing exact RAM archive staging required')
    if A.hashes(path) != part['hashes']: raise ValueError('Sealed TAR/sidecar bytes changed')
    return path


def _strict_bytes(A, project, m):
    # No ctime tolerance, override, repack or signature rewrite.
    A.unchanged(project, m)
    for index in PERMITTED: _staging(A, A.part_for(m, index))


def prepare_request(A, project):
    """Prepare only under actual four idle canonical locks and kernel leases."""
    project = A.project_path(project); path = request_path(A)
    with A.canonical_idle_guards():
        if path.exists() or path.is_symlink() or reservation_path(A).exists() or reservation_path(A).is_symlink():
            raise ValueError('Exact Puddle continuation already authorized or reserved')
        mp = A.manifest_path(project); raw = A._private_budget_bytes(mp, A.STATE)
        if _sha(raw) != MANIFEST_SHA256: raise ValueError('Exact original Puddle manifest changed')
        m = json.loads(raw); run = _scope(A, project, m)
        if run.get('archive', {}).get('status') != 'held': raise ValueError('Exact stopped archive hold required')
        paths = [A.safe_member(project, row['path']) for row in m['files']]
        paths += [_staging(A, A.part_for(m, index)) for index in PERMITTED]
        with A.guarded_files(paths) as guard:
            _strict_bytes(A, project, m); guard.check()
            if mp.read_bytes() != raw: raise ValueError('Manifest changed during authorization')
            now = datetime.now(timezone.utc)
            return dict(schemaVersion=1, kind='owner_exact_puddle_archive_continuation', authorized=True,
                        authorizedBy=OWNER, exactUserInstruction=INSTRUCTION, runId=RID,
                        requestedAt=now.isoformat(), expiresAt=(now + timedelta(hours=2)).isoformat(),
                        projectPath=str(project), originalManifestSha256=_sha(raw), originalManifest=m,
                        authoritySha256=_authority(A), publishedRunBase=_run_base(run),
                        originalHeldArchiveRecord=run['archive'], allowedNeverAttemptedParts=PERMITTED,
                        acceptedRemoteIds=KNOWN, maximumNewUploads=4, maximumWorkerReservations=1,
                        allowLocalCleanup=False, allowRepack=False, allowCtimeDrift=False)


def register(A, value):
    path = request_path(A); path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent != path.parent.resolve() or path.parent.stat().st_mode & 0o077:
        raise ValueError('Private request directory required')
    A._exclusive_bytes(path, _encoded(value))


def _request(A, project, m):
    value, digest = _private(A, request_path(A))
    if not (type(value.get('schemaVersion')) is int and value['schemaVersion'] == 1
            and value.get('kind') == 'owner_exact_puddle_archive_continuation'
            and value.get('authorized') is True and value.get('authorizedBy') == OWNER
            and value.get('exactUserInstruction') == INSTRUCTION and value.get('runId') == RID
            and value.get('projectPath') == str(project)):
        raise ValueError('Exact owner Puddle continuation authority differs')
    requested, expires = _time(value['requestedAt']), _time(value['expiresAt']); now = datetime.now(timezone.utc)
    if not requested <= now < expires <= requested + timedelta(hours=2): raise ValueError('Puddle continuation expired/future')
    if (value.get('allowedNeverAttemptedParts') != PERMITTED
            or {int(k): v for k, v in value.get('acceptedRemoteIds', {}).items()} != KNOWN
            or type(value.get('maximumNewUploads')) is not int or value['maximumNewUploads'] != 4
            or type(value.get('maximumWorkerReservations')) is not int or value['maximumWorkerReservations'] != 1
            or any(value.get(k) is not False for k in ('allowLocalCleanup', 'allowRepack', 'allowCtimeDrift'))):
        raise ValueError('Exact continuation cannot expand scope')
    raw = A._private_budget_bytes(A.manifest_path(project), A.STATE)
    if (value.get('originalManifestSha256') != MANIFEST_SHA256 or _sha(raw) != MANIFEST_SHA256
            or _sha(_encoded(value['originalManifest'])) != MANIFEST_SHA256 or json.loads(raw) != m):
        raise ValueError('Original sealed Puddle manifest changed')
    run = _scope(A, project, m)
    if value.get('publishedRunBase') != _run_base(run) or value.get('authoritySha256') != _authority(A):
        raise ValueError('Published run or exact helper authority changed')
    return value, digest


def eligible(A, project, m):
    if project.name != NAME or not request_path(A).exists() or reservation_path(A).exists() or reservation_path(A).is_symlink(): return False
    _request(A, project, m)
    _strict_bytes(A, project, m)
    return True


def _archive_owner_proof(A):
    invocation = os.environ.get('INVOCATION_ID', '')
    groups = [x.split(':', 2)[2] for x in Path('/proc/self/cgroup').read_text().splitlines() if x.startswith('0::')]
    if not re.fullmatch(r'[a-f0-9]{32}', invocation) or len(groups) != 1 or not groups[0].endswith('/fls-autopilot-archive.service'):
        raise ValueError('Existing archive service cgroup/invocation required')
    lock = A.BASE.parent / 'state/archive.lock'; sig = lock.stat(); owners = set()
    for line in Path('/proc/locks').read_text().splitlines():
        f = line.split()
        if len(f) >= 8 and f[1:4] == ['FLOCK', 'ADVISORY', 'WRITE']:
            major, minor, inode = f[5].split(':')
            if (int(major, 16), int(minor, 16), int(inode)) == (os.major(sig.st_dev), os.minor(sig.st_dev), sig.st_ino): owners.add(int(f[4]))
    if len(owners) != 1: raise ValueError('Actual existing archive flock owner missing/ambiguous')
    pid = owners.pop()
    if Path('/proc/' + str(pid)).stat().st_uid != os.geteuid() or ('0::' + groups[0]) not in Path('/proc/' + str(pid) + '/cgroup').read_text().splitlines():
        raise ValueError('Archive flock owner is outside this exact service')
    return {'invocationId': invocation, 'archiveFlockOwnerPID': pid, 'cgroup': groups[0],
            'archiveFlockDevice': sig.st_dev, 'archiveFlockInode': sig.st_ino}



def reserve(A, project, worker_folder, *, archive_lock_held=False):
    """One durable coordinator admission; never upload, release, or clear holds."""
    project = A.project_path(project)
    if archive_lock_held is not True: raise ValueError('Existing archive coordinator must own this continuation')
    owner = _archive_owner_proof(A)
    folder = Path(worker_folder)
    if folder.parent != A.BASE.parent / 'runs' / RID or folder != folder.resolve() or not re.fullmatch(r'archive-[0-9]{8}T[0-9]{6}Z', folder.name) or folder.exists() or folder.is_symlink():
        raise ValueError('Exact canonical worker evidence folder required')
    with A.canonical_idle_guards(archive_lock_held=True):
        if folder.exists() or folder.is_symlink(): raise ValueError('Worker evidence folder already exists')
        if reservation_path(A).exists() or reservation_path(A).is_symlink(): raise ValueError('Exact continuation worker was already reserved')
        mp = A.manifest_path(project); raw = A._private_budget_bytes(mp, A.STATE); m = json.loads(raw)
        value, request_sha = _request(A, project, m)
        paths = [A.safe_member(project, row['path']) for row in m['files']]
        paths += [_staging(A, A.part_for(m, index)) for index in PERMITTED]
        with A.guarded_files(paths) as guard:
            _strict_bytes(A, project, m); guard.check()
            if mp.read_bytes() != raw or owner != _archive_owner_proof(A): raise ValueError('Manifest/coordinator changed during admission')
            proof = dict(schemaVersion=1, status='EXACT_PUDDLE_CONTINUATION_RESERVED', runId=RID,
                         reservedAt=A.now(), requestSha256=request_sha, originalManifestSha256=_sha(raw),
                         projectPath=str(project), workerFolder=str(folder), coordinator=owner,
                         originalHeldArchiveRecord=value['originalHeldArchiveRecord'],
                         acceptedRemoteIds=KNOWN, allowedNeverAttemptedParts=PERMITTED,
                         maximumNewUploads=4, maximumWorkerReservations=1,
                         localFilesRemoved=0, uploadsStarted=0, ctimeExceptionUsed=False,
                         coreArchiveUnchanged=True, newCleanupAuthority=False)
            guard.check()
            if folder.exists() or folder.is_symlink(): raise ValueError('Worker evidence folder appeared before reservation')
            A._exclusive_bytes(reservation_path(A), _encoded(proof))
            if folder.exists() or folder.is_symlink(): raise ValueError('Worker evidence folder appeared during reservation; preserve the consumed reservation')
            return proof
