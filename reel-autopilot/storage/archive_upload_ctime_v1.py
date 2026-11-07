"""Exact upload-only continuation of sealed092251 parts3–5; never cleanup.

Original member signatures remain immutable. Every exceptional admission gets
its own complete ctime-only/full-byte proof. Canonical complete fresh readback,
reconcile-ctime and release remain the only route to removal.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat

RID = '20261020T092251Z'
NAME = 'remotion-auto-beatles-john-spaghetti-shovel-' + RID
VIDEO = '6dd645b60a2cf174ead152cba7513a54d05734fb33c8ea1e1c9b52bbf963821b'
KNOWN = {1: '184VA2jxHN3UX663qDs8jxriwaUmTai7L', 2: '1Li7g4izw0pI9N4vSZrRTB0WeMu_sQ5zf'}
PERMITTED = [3, 4, 5]
INSTRUCTION = 'post man keep posting'
OWNER = 'User in Codex thread 01a08a03-13bf-79f3-bcc8-3b311d3759f4'
VERIFIED = 'Private identity and size; full streamed SHA256 and MD5 readback'


def _sha(raw): return hashlib.sha256(raw).hexdigest()
def _encoded(value): return (json.dumps(value, indent=2, ensure_ascii=False) + '\n').encode()
def _time(s):
    t = datetime.fromisoformat(s.replace('Z', '+00:00'))
    if t.tzinfo is None: raise ValueError('Timezone-aware archive request required')
    return t


def request_path(A): return A.BASE.parent / 'state/archive-upload-ctime-requests' / (RID + '.json')


def _private(A, path):
    raw = A._private_budget_bytes(path, A.BASE.parent)
    return json.loads(raw), _sha(raw)


def _authority(A):
    root = A.BASE.parent
    a, auth_sha = _private(A, root / 'config/authorization.json')
    if not (a.get('authorized') is True and a.get('autonomousPublishing') is True
            and a.get('authorizedBy') == OWNER and a.get('facebookSchedulingAllowed') is False):
        raise ValueError('Standing owner authority inactive')
    return {str(root / 'config/authorization.json'): auth_sha,
            str(A.POLICY_PATH): A.hashes(A.POLICY_PATH)['sha256'],
            str(A.BASE / 'archive.py'): A.hashes(A.BASE / 'archive.py')['sha256'],
            str(root / 'scripts/archive_runner.py'): A.hashes(root / 'scripts/archive_runner.py')['sha256'],
            str(A.BASE / 'archive_upload_ctime_v1.py'): A.hashes(A.BASE / 'archive_upload_ctime_v1.py')['sha256']}


def _seal(m):
    return {'schema_version': m['schema_version'], 'project': m['project'],
            'created_at': m['created_at'], 'folder_id': m['folder_id'], 'owner': m['owner'],
            'publication': m['publication'], 'files': [{k: v for k, v in row.items() if k != 'ctime_reconciled_local'} for row in m['files']], 'excluded': m['excluded'],
            'format': m['format'], 'parts': [{k: p[k] for k in ('index', 'name', 'staging_path', 'hashes')}
                | ({'manifest_sidecar': True} if p.get('manifest_sidecar') else {}) for p in m['parts']],
            'cleanup_policy': m['cleanup']['policy']}


def _run_base(run): return {k: v for k, v in run.items() if k not in ('archive', 'archiveHistory', 'updatedAt')}


def _scope(A, project, m):
    if project.name != NAME or project.parent != A.WORK or project != project.resolve():
        raise ValueError('Only exact092251 archive may use this upload exception')
    if (m.get('project') != str(project) or m.get('owner') != A.OWNER or m.get('folder_id') != A.FOLDER_ID
            or m.get('publication', {}).get('run_id') != RID or m['publication'].get('video_sha256') != VIDEO
            or A.publication(project) != m['publication']):
        raise ValueError('Exact verified publication/archive destination differs')
    if not isinstance(m.get('files'), list) or not 1 <= len(m['files']) <= 4000:
        raise ValueError('Bounded sealed member set required')
    if [p.get('index') for p in m.get('parts', [])] != [1, 2, 3, 4, 5] or not m['parts'][4].get('manifest_sidecar'):
        raise ValueError('Exact fourTARpart+sidecar shape required')
    if m.get('cleanup', {}).get('performed') is not False or any(row.get('offloaded_at') or row.get('offload_started_at') for row in m['files']):
        raise ValueError('Cleanup already attempted; upload-only scope unavailable')
    for index, remote_id in KNOWN.items():
        part = A.part_for(m, index)
        if part.get('status') != 'verified' or part.get('remote_id') != remote_id or part.get('verification') != VERIFIED:
            raise ValueError('Accepted parts1–2 must retain exact known verified IDs')
    known_ids = [p['remote_id'] for p in m['parts'] if p.get('remote_id')]
    if len(known_ids) != len(set(known_ids)): raise ValueError('Archive remote IDs must remain unique')
    run, _ = _private(A, A.BASE.parent / 'runs' / RID / 'run.json')
    if not str(run.get('status', '')).startswith('PUBLISHED_VERIFIED') or run.get('projectPath') != str(project) or run.get('videoSha256') != VIDEO:
        raise ValueError('Registered published run differs')
    return run


def _member_proof(A, project, m, *, signatures=None):
    changes = []; seen = set()
    for row in m['files']:
        if row['path'] in seen: raise ValueError('Duplicate sealed member')
        seen.add(row['path']); p = A.safe_member(project, row['path'])
        expected = A.expected_local(row); before = expected['signature']; actual = A.signature(p)
        if actual['uid'] != os.geteuid() or set(actual) != set(before) or any(actual[k] != before[k] for k in before if k != 'ctime_ns'):
            raise ValueError('Sealed local identity changed beyond ctime')
        measured = A.hashes(p)
        if measured != expected['hashes'] or A.signature(p) != actual: raise ValueError('Sealed local bytes changed')
        if signatures is not None: signatures[row['path']] = actual
        if actual != before: changes.append({'path': row['path'], 'before': expected, 'after': {'signature': actual, 'hashes': measured}})
    return changes


def _stable(A, project, signatures):
    if any(A.signature(A.safe_member(project, name)) != sig for name, sig in signatures.items()):
        raise ValueError('Local metadata changed during this exact admission')


def _staging(A, part):
    p = Path(part['staging_path'])
    if p != p.resolve() or p.parent.parent != A.RAM_ROOT or not p.parent.name.startswith('fls-auto-archive-'):
        raise ValueError('Exact existing RAM archive staging required')
    if A.hashes(p) != part['hashes']: raise ValueError('Sealed TAR/sidecar bytes changed')
    return p


def prepare_request(A, project):
    """Root operator read preparation under actual four idle canonical locks."""
    project = A.project_path(project); path = request_path(A)
    with A.canonical_idle_guards():
        if path.exists() or path.is_symlink(): raise ValueError('Upload continuation already authorized')
        mp = A.manifest_path(project); raw = A._private_budget_bytes(mp, A.STATE)
        m = json.loads(raw); run = _scope(A, project, m)
        if run.get('archive', {}).get('status') != 'held': raise ValueError('Exact stopped archive hold required for owner continuation')
        for index in PERMITTED:
            part = A.part_for(m, index)
            if part.get('status') != 'staged' or any(part.get(k) for k in ('upload_attempt_at', 'remote_id', 'uploaded_at', 'verified_at')):
                raise ValueError('Only never-attempted parts3–5 may be authorized')
            _staging(A, part)
        paths = [A.safe_member(project, row['path']) for row in m['files']]
        with A.guarded_files(paths) as guard:
            signatures = {}; changes = _member_proof(A, project, m, signatures=signatures); guard.check()
            if not changes: raise ValueError('No ctime drift; use unchanged ordinary archive path')
            _stable(A, project, signatures)
            if mp.read_bytes() != raw: raise ValueError('Manifest changed during authorization')
            now = datetime.now(timezone.utc)
            return dict(schemaVersion=1, kind='owner_exact_archive_upload_ctime', authorized=True,
                        authorizedBy=OWNER, exactUserInstruction=INSTRUCTION, runId=RID,
                        requestedAt=now.isoformat(), expiresAt=(now + timedelta(hours=12)).isoformat(),
                        projectPath=str(project), originalManifestSha256=_sha(raw),
                        originalManifest=m, immutableSealSha256=_sha(_encoded(_seal(m))),
                        authoritySha256=_authority(A), publishedRunBase=_run_base(run),
                        originalHeldArchiveRecord=run['archive'],
                        allowedNeverAttemptedParts=PERMITTED, acceptedRemoteIds=KNOWN,
                        maximumNewUploads=3, allowLocalCleanup=False, allowRepack=False,
                        observedCtimeOnlyChanges=changes)


def register(A, value):
    p = request_path(A); p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if p.parent != p.parent.resolve() or p.parent.stat().st_mode & 0o077: raise ValueError('Private request directory required')
    A._exclusive_bytes(p, _encoded(value))


def _request(A, project, m):
    value, request_sha = _private(A, request_path(A))
    if not (value.get('schemaVersion') == 1 and value.get('kind') == 'owner_exact_archive_upload_ctime'
            and value.get('authorized') is True and value.get('authorizedBy') == OWNER
            and value.get('exactUserInstruction') == INSTRUCTION and value.get('runId') == RID
            and value.get('projectPath') == str(project)):
        raise ValueError('Exact owner upload-only authority differs')
    requested, expires = _time(value['requestedAt']), _time(value['expiresAt']); stamp = datetime.now(timezone.utc)
    if not requested <= stamp < expires <= requested + timedelta(hours=12): raise ValueError('Upload-only authority expired/future')
    if (value.get('allowedNeverAttemptedParts') != PERMITTED or {int(k): v for k, v in value.get('acceptedRemoteIds', {}).items()} != KNOWN
            or value.get('maximumNewUploads') != 3 or value.get('allowLocalCleanup') is not False or value.get('allowRepack') is not False):
        raise ValueError('Upload-only authority cannot expand scope')
    run = _scope(A, project, m)
    if value.get('publishedRunBase') != _run_base(run) or value.get('authoritySha256') != _authority(A):
        raise ValueError('Published run or archive helper authority changed')
    if value.get('immutableSealSha256') != _sha(_encoded(_seal(m))) or _sha(_encoded(value['originalManifest'])) != value.get('originalManifestSha256'):
        # Canonical save() uses this exact pretty-JSON encoding.
        raise ValueError('Original sealed archive history changed')
    return value, request_sha


def eligible(A, project, m):
    if project.name != NAME or not request_path(A).exists() or m.get('cleanup', {}).get('performed') is True: return False
    if m.get('status') == 'verified':
        _request(A, project, m); A._verified_archive(m, fresh=False)
        return True  # known readback+unchanged canonical finish only, no new upload
    if not any(p.get('index') in PERMITTED and p.get('status') == 'staged' and not p.get('upload_attempt_at') and not p.get('remote_id') for p in m['parts']): return False
    _request(A, project, m)
    if any(p.get('upload_attempt_at') and not p.get('remote_id') for p in m['parts']): raise ValueError('Ambiguous earlier upload requires reconciliation')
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


def begin_upload(A, project, index, *, archive_lock_held=False):
    """Only fallback from strict unchanged(); no files are removed or repacked."""
    if project.name != NAME or not request_path(A).exists(): return None
    if archive_lock_held is not True: raise ValueError('Existing archive coordinator must own this continuation')
    owner = _archive_owner_proof(A)
    with A.canonical_idle_guards(archive_lock_held=True):
        mp = A.manifest_path(project); raw = A._private_budget_bytes(mp, A.STATE); m = json.loads(raw)
        value, request_sha = _request(A, project, m); part = A.part_for(m, index)
        if index not in PERMITTED or part.get('status') != 'staged' or any(part.get(k) for k in ('upload_attempt_at', 'remote_id', 'uploaded_at', 'verified_at')):
            raise ValueError('Never repeat an accepted or ambiguous upload')
        if any(p.get('status') != 'verified' for p in m['parts'] if p['index'] < index):
            raise ValueError('Earlier known parts must be verified before advancing')
        stage = _staging(A, part)
        paths = [A.safe_member(project, row['path']) for row in m['files']] + [stage]
        with A.guarded_files(paths) as guard:
            signatures = {}; changes = _member_proof(A, project, m, signatures=signatures); _staging(A, part); guard.check()
            _stable(A, project, signatures)
            if mp.read_bytes() != raw or owner != _archive_owner_proof(A): raise ValueError('Manifest/coordinator changed during admission')
            folder = mp.parent / 'upload-ctime-admissions'; folder.mkdir(mode=0o700, exist_ok=True)
            if folder != folder.resolve() or folder.stat().st_mode & 0o077: raise ValueError('Private upload admission directory required')
            audit = folder / ('part-' + str(index).zfill(3) + '-audit.json')
            previous = folder / ('part-' + str(index).zfill(3) + '-manifest-before.json')
            report = dict(schemaVersion=1, status='UPLOAD_ONLY_CTIME_ADMITTED', runId=RID,
                          createdAt=A.now(), requestSha256=request_sha, projectPath=str(project),
                          priorManifestPath=str(previous), priorManifestSha256=_sha(raw),
                          immutableSealSha256=value['immutableSealSha256'], partIndex=index,
                          sealedPartHashes=part['hashes'], changes=changes, coordinator=owner,
                          fullMemberHashesMeasured=len(m['files']), localFilesRemoved=0,
                          localCleanupAuthorized=False, repacked=False, remoteUploadsStarted=0)
            guard.check(); A._exclusive_bytes(previous, raw); A._exclusive_bytes(audit, _encoded(report))
            guard.check(); _stable(A, project, signatures)
            if mp.read_bytes() != raw: raise ValueError('Manifest changed before durable upload attempt')
            part.update(status='upload_attempted', upload_attempt_at=A.now(),
                        upload_only_ctime_admission={'auditPath': str(audit), 'auditSha256': A.hashes(audit)['sha256']})
            A.save(mp, m)
            return {'file_uri': str(stage), 'file_name': part['name'],
                    'mime_type': 'application/json' if part.get('manifest_sidecar') else 'application/octet-stream',
                    'parent_folder_id': A.FOLDER_ID}


def finish_cleanup(A, project, *, apply=False, archive_lock_held=False):
    """One process, two unchanged canonical guarded functions; no API gap.

    The request grants upload admission only. Ordinary release retains its own
    independent policy, freshness, all-four-lock and leased removal authority.
    """
    project = A.project_path(project)
    if project.name != NAME or archive_lock_held is not True: raise ValueError('Exact existing archive coordinator required')
    _archive_owner_proof(A)
    m = A.read(A.manifest_path(project)); _request(A, project, m)
    A._verified_archive(m, fresh=True)
    reconciled = A.reconcile_ctime(project, archive_lock_held=True)
    released = A.release(project, apply=apply, archive_lock_held=True)
    return {'status': released['status'], 'ctimeReconciliation': reconciled,
            'ordinaryRelease': released, 'uploadsStarted': 0,
            'cleanupAuthorityExpanded': False}
