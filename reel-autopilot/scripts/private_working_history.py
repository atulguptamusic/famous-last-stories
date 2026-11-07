"""One private working-history backup for the inactive held Prince project.

This is storage truth, never a publication archive or editorial approval. The
existing archive coordinator owns one bounded Drive worker; this module uploads
nothing. Only that worker's connector records may supply a durable remote ID.
"""
from contextlib import contextmanager, ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path
import argparse
import copy
import fcntl
import hashlib
import io
import json
import os
import re
import shutil
import stat
import sys
import tarfile
import tempfile

import archive_storage_continuity_v1 as S

KIND = 'owner_private_working_history_v1'
RUN_ID = S.CONTINUATION_RUN
PROJECT = S.CONTINUATION_PROJECT
MAX_BYTES = 200 * 1024**2
MAX_FILES = 512
MIN_BYTES = 256 * 1024
MIN_SELECTED_BYTES = 100 * 1024**2
RAM_RESERVE = 512 * 1024**2
RAM_ROOT = Path('/dev/shm')
FRESH_SECONDS = 1800
INDEX_NAME = 'WORKING-HISTORY-RESTORE.json'
OWNER_INSTRUCTION = 'yes do it man so vps has storage use files from there maybe do something'


def require(value, reason):
    if not value:
        raise ValueError(reason)


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':')) + '\n').encode()


def paths(C):
    folder = C.ROOT / 'state/private-working-history' / RUN_ID
    return folder, C.WORK / PROJECT


def helper(C):
    return C.module('fls_private_working_history_archive_core', C.ROOT / 'storage/archive.py')


@contextmanager
def idle_guards(C, *, archive_lock_held=False, producer_lock_held=False):
    """Atomic producer handoff: externally held locks must really be locked."""
    if not producer_lock_held:
        with helper(C).canonical_idle_guards(archive_lock_held=archive_lock_held):yield
        return
    require(archive_lock_held,'Producer handoff requires the existing archive lock too')
    with ExitStack() as stack:
        for name in ('producer','publisher','archive','maintenance'):
            path=C.ROOT/'state'/(name+'.lock')
            require(path.resolve()==path,'Canonical handoff lock is redirected')
            fd=os.open(path,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
            handle=stack.enter_context(os.fdopen(fd,'a+'))
            opened=os.fstat(fd)
            require(stat.S_ISREG(opened.st_mode) and opened.st_uid==os.geteuid()
                    and opened.st_nlink==1,'Canonical handoff lock identity differs')
            if name in {'producer','archive'}:
                try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError:continue
                fcntl.flock(handle,fcntl.LOCK_UN)
                raise ValueError('Declared external '+name+' lock is not held')
            try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError as error:raise ValueError('Canonical '+name+' lock is busy')from error
        yield


def private_json(C, path, maximum=2*1024**2):
    value, digest = S._private_json(C, path, path.parent, maximum)
    return value, digest


def save(C, path, value, exclusive=False):
    raw = canonical(value)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    require(path.parent.resolve() == path.parent and path.parent.stat().st_uid == os.geteuid()
            and stat.S_IMODE(path.parent.stat().st_mode) == 0o700, 'Private working history state directory differs')
    target = path if exclusive else path.with_name('.' + path.name + '.tmp')
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as output:
        output.write(raw); output.flush(); os.fsync(output.fileno())
    if not exclusive:
        os.replace(target, path)
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _scope(C, *, current=False):
    folder, project = paths(C)
    require(project.resolve() == project and project.parent == C.WORK and project.is_dir()
            and project.stat().st_uid == os.geteuid(), 'Exact owned Prince project is required')
    run, digest = private_json(C, C.ROOT / 'runs' / RUN_ID / 'run.json')
    require(run.get('id') == RUN_ID and run.get('projectPath') == str(project), 'Working history run mapping differs')
    if current:
        require(run.get('status') == 'BLOCKED' and run.get('producerPhaseActive') is False
                and not run.get('publishStartedAt') and not run.get('receipt')
                and not (project / 'publish').exists(), 'Only the inactive unpublished blocked Prince run is eligible')
        require(C._blocked_project_process_snapshot(project, run).get('stoppedProducerAndProjectProcesses') is True,
                'A project process is active')
        delivery=json.loads((project/'delivery.json').read_bytes())
        require(delivery.get('published') is False and delivery.get('projectPath')==str(project)
                and delivery.get('sha256')==run.get('videoSha256')==C.sha(project/'output/reel.mp4'),
                'Current held export identity differs')
    return run, digest, project


def _authority(C):
    settings, settings_sha = private_json(C, C.ROOT / 'config/settings.json', 32768)
    authority, authority_sha = private_json(C, C.ROOT / 'storage/library-config.json', 32768)
    require(settings.get('enabled') is True and authority.get('authorized') is True
            and authority.get('enabled') is True and authority.get('user_instruction') == OWNER_INSTRUCTION
            and authority.get('workspace') == str(C.WORK), 'Existing owner private storage authority is required')
    return {'settingsSha256': settings_sha, 'storageAuthoritySha256': authority_sha,
            'helperSha256': C.sha(Path(__file__)), 'archiveHelperSha256': C.sha(C.ROOT / 'storage/archive.py'),
            'historyClassifierSha256': C.sha(Path(S.__file__))}


def _keep(C, project, rows):
    """Conservative current evidence: every current QA image and literal history ref."""
    keep = set(); nodes = 0; total = 0
    for row in rows:
        relative = Path(row['path'])
        if relative.parts[0] in S.HISTORY_DIRECTORIES:
            continue
        if relative.parts[0] == 'qa' and relative.suffix.lower() in {'.png', '.jpg', '.jpeg', '.webp'}:
            keep.add(row['path'])
        if relative.suffix.lower() != '.json':
            continue
        require(row['hashes']['size'] <= 4*1024**2, 'Current JSON evidence exceeds bounded retention scan')
        total += row['hashes']['size']
        require(total <= 16*1024**2, 'Current JSON evidence set exceeds bounded retention scan')
        value = json.loads((project / relative).read_bytes())
        stack = [(value,0)]
        while stack:
            value,depth = stack.pop(); nodes += 1
            require(depth <= 32 and nodes <= 500000, 'Current evidence scan exceeds structural bounds')
            if isinstance(value, dict):
                stack.extend((child,depth+1)for child in value.keys())
                stack.extend((child,depth+1)for child in value.values())
            elif isinstance(value, list): stack.extend((child,depth+1)for child in value)
            elif isinstance(value, str):
                require(len(value)<=65536 and value.count(';')<=128, 'Current evidence string exceeds bounds')
                for name in S.HISTORY_DIRECTORIES:
                    keep.update(re.findall(re.escape(name) + r'/artifact-\d+', value))
    return keep


def snapshot(C):
    """Pure bounded intake. Root saves this request only after reviewing it."""
    run, run_sha, project = _scope(C, current=True)
    H = helper(C)
    rows, _ = H.collect_members(project)
    keep = _keep(C, project, rows)
    projected = {'files': rows}
    first, first_proof = S.continuation_media_paths(C, H, run, project, projected, keep)
    second, second_proof = S.technical_completion_media_paths(C, H, run, project, projected, keep,
                                                            storage_only_inactive_blocked=True)
    candidates = [row for row in rows if row['path'] in first | second
                  and row['signature']['nlink'] == 1 and row['hashes']['size'] >= MIN_BYTES]
    candidates.sort(key=lambda row: (-row['hashes']['size'], row['path']))
    selected, size = [], 0
    for row in candidates:
        # Includes generous TAR headers/index allowance, never exceeding200MiB.
        if len(selected) >= MAX_FILES or size + row['hashes']['size'] + (len(selected)+2)*2048 + 2*1024**2 > MAX_BYTES:
            continue
        row=copy.deepcopy(row);row['allocatedBytes']=(project/row['path']).stat().st_blocks*512
        selected.append(row); size += row['hashes']['size']
    require(selected and size >= MIN_SELECTED_BYTES, 'At least100MiB of exact historical media is required')
    names = {row['path'] for row in selected}
    protected = [row for row in rows if row['path'] not in names]
    return {'runSha256': run_sha, 'run': run, 'authority': _authority(C), 'files': selected,
            'protected': protected, 'retainedPaths': sorted(keep), 'logicalBytes': size,
            'allocatedBytes': sum((project / row['path']).stat().st_blocks*512 for row in selected),
            'auditBindings': [first_proof, second_proof]}


def prepare_request(C):
    with helper(C).canonical_idle_guards():
        folder, project = paths(C)
        require(not (folder / 'request.json').exists(), 'Working history request already exists')
        value = snapshot(C)
        now = C.NOW()
        return {'schemaVersion': 1, 'kind': KIND, 'authorized': True,
                'authorizationBasis': OWNER_INSTRUCTION, 'runId': RUN_ID, 'projectPath': str(project),
                'requestedAt': now.isoformat(), 'expiresAt': (now+timedelta(hours=2)).isoformat(),
                'maximumBytes': MAX_BYTES, 'maximumFiles': MAX_FILES, 'allowPublication': False,
                'qualityExceptionUsed': False, 'snapshot': value}


def request(C, *, historical=False):
    folder, project = paths(C)
    value, digest = private_json(C, folder / 'request.json')
    require(value.get('schemaVersion') == 1 and value.get('kind') == KIND and value.get('authorized') is True
            and value.get('authorizationBasis') == OWNER_INSTRUCTION and value.get('runId') == RUN_ID
            and value.get('projectPath') == str(project) and value.get('allowPublication') is False
            and value.get('qualityExceptionUsed') is False and value.get('maximumBytes') == MAX_BYTES
            and value.get('maximumFiles') == MAX_FILES, 'Working history request scope differs')
    start = datetime.fromisoformat(value['requestedAt']); end = datetime.fromisoformat(value['expiresAt'])
    require(start.tzinfo is not None and start < end <= start+timedelta(hours=2)
            and (historical or start <= C.NOW() < end), 'Working history request expired or future')
    if not historical:
        require(value['snapshot']['authority'] == _authority(C), 'Working history authority/code changed')
    else:
        authority = value['snapshot']['authority']
        require(all(isinstance(digest,str) and re.fullmatch('[a-f0-9]{64}',digest) for digest in authority.values())
                and authority['helperSha256'] == C.sha(Path(__file__))
                and authority['archiveHelperSha256'] == C.sha(C.ROOT / 'storage/archive.py')
                and authority['historyClassifierSha256'] == C.sha(Path(S.__file__)),
                'Recorded working history code binding changed')
    return value, digest


def _unchanged(C, req, *, allow_offloaded=False, manifest=None):
    run, digest, project = _scope(C, current=True)
    require(digest == req['snapshot']['runSha256'], 'Working history original run changed')
    H = helper(C)
    offloaded = {row['path'] for row in (manifest or {}).get('files', []) if row.get('offloadedAt')}
    started = {row['path'] for row in (manifest or {}).get('files', []) if row.get('offloadStartedAt')}
    for row in req['snapshot']['protected'] + req['snapshot']['files']:
        path = H.safe_member(project, row['path'])
        if allow_offloaded and row['path'] in offloaded | started and not path.exists():
            continue
        require(H.signature(path) == row['signature'] and H.hashes(path) == row['hashes'],
                'Working history candidate or protected input changed')
    for binding in req['snapshot']['auditBindings']:
        require(C.sha(Path(binding['auditPath'])) == binding['auditSha256']
                and C.sha(Path(binding['requestPath'])) == binding['requestSha256'], 'Original history journal changed')


def _manifest(C):
    folder, project = paths(C)
    m, _ = private_json(C, folder / 'manifest.json')
    req, digest = request(C, historical=True)
    require(m.get('kind') == KIND and m.get('runId') == RUN_ID and m.get('projectPath') == str(project)
            and m.get('requestSha256') == digest and m.get('owner') == helper(C).OWNER
            and m.get('folderId') == helper(C).FOLDER_ID, 'Working backup manifest identity differs')
    expected = req['snapshot']['files']
    require([{key: row[key] for key in ('path','signature','hashes')} for row in m['files']]
            == [{key: row[key] for key in ('path','signature','hashes')} for row in expected],
            'Working backup media inventory differs')
    return m


def stage(C, *, archive_lock_held=False, producer_lock_held=False):
    H = helper(C)
    with idle_guards(C,archive_lock_held=archive_lock_held,producer_lock_held=producer_lock_held):
        req, digest = request(C)
        _unchanged(C, req)
        folder, project = paths(C)
        m = _manifest(C)
        require(m.get('producerLockHandoff',False) is producer_lock_held,'Working producer handoff mode differs')
        if m.get('parts'):
            return {'status': 'ALREADY_STAGED', 'parts': m['parts']}
        require(m.get('status') == 'RESERVED', 'Working backup reservation is not stageable')
        maximum = req['snapshot']['logicalBytes'] + 2*1024**2 + len(req['snapshot']['files'])*2048
        require(maximum <= MAX_BYTES and shutil.disk_usage(RAM_ROOT).free >= maximum + RAM_RESERVE,
                'Insufficient bounded RAM staging reserve')
        mem = next(int(line.split()[1])*1024 for line in Path('/proc/meminfo').read_text().splitlines()
                   if line.startswith('MemAvailable:'))
        require(mem >= maximum + RAM_RESERVE, 'Insufficient available memory for staging')
        directory = Path(tempfile.mkdtemp(prefix='fls-working-history-', dir=RAM_ROOT)); directory.chmod(0o700)
        index = {'kind': KIND, 'runId': RUN_ID, 'projectPath': str(project), 'requestSha256': digest,
                 'purpose': 'Private historical working media only; no publication or editorial approval',
                 'files': req['snapshot']['files'], 'auditBindings': req['snapshot']['auditBindings']}
        documents=[]
        for binding in req['snapshot']['auditBindings']:
            for path_key,sha_key in (('auditPath','auditSha256'),('requestPath','requestSha256')):
                path=Path(binding[path_key]);raw=path.read_bytes()
                require(len(raw)<=2*1024**2 and hashlib.sha256(raw).hexdigest()==binding[sha_key],
                        'Original working history document changed')
                documents.append({'path':str(path),'sha256':binding[sha_key],'rawUtf8':raw.decode('utf-8')})
        index['originalJournalDocuments']=documents
        index_raw = canonical(index)
        require(len(index_raw)<=2*1024**2,'Working restore index exceeds2MiB')
        writer = H.SplitWriter(directory, KIND + '-' + RUN_ID)
        try:
            with H.guarded_files(project / row['path'] for row in req['snapshot']['files']) as guard:
                _unchanged(C, req)
                with tarfile.open(fileobj=writer, mode='w|', format=tarfile.PAX_FORMAT) as output:
                    for row in req['snapshot']['files']:
                        path = project / row['path']; guard.check(path)
                        info = tarfile.TarInfo(row['path']); info.size = row['hashes']['size']; info.mode = 0o600
                        with path.open('rb') as source: output.addfile(info, source)
                        guard.check(path)
                    info = tarfile.TarInfo(INDEX_NAME); info.size = len(index_raw); info.mode = 0o600
                    output.addfile(info, io.BytesIO(index_raw))
                guard.check(); _unchanged(C, req)
            writer.close()
            parts = [{'index': i, 'name': path.name, 'stagingPath': str(path), 'hashes': H.hashes(path),
                      'status': 'STAGED'} for i, path in enumerate(writer.files, 1)]
            require(sum(part['hashes']['size'] for part in parts) <= MAX_BYTES, 'Working TAR exceeds200MiB')
            sidecar = directory / (KIND + '-' + RUN_ID + '-restore.json')
            sidecar.write_bytes(index_raw); sidecar.chmod(0o600)
            parts.append({'index': len(parts)+1, 'name': sidecar.name, 'stagingPath': str(sidecar),
                          'hashes': H.hashes(sidecar), 'status': 'STAGED', 'sidecar': True})
            require(sum(part['hashes']['size'] for part in parts) <= MAX_BYTES, 'Working bundle exceeds200MiB')
            m.update(status='STAGED', parts=parts, stageDirectory=str(directory), restoreIndex=index,
                     restoreIndexSha256=hashlib.sha256(index_raw).hexdigest(), stagedAt=C.NOW().isoformat())
            save(C, folder / 'manifest.json', m)
            return {'status': 'STAGED', 'parts': parts}
        except BaseException:
            writer.close()
            # This exact newly-created, unuploaded RAM directory only.
            shutil.rmtree(directory)
            raise


def _part(m, index):
    rows = [row for row in m['parts'] if row['index'] == index]
    require(len(rows) == 1, 'Unknown working history part')
    return rows[0]


def _stage_path(C, m, part):
    H = helper(C); directory = Path(m['stageDirectory']); path = Path(part['stagingPath'])
    require(directory.parent == RAM_ROOT and directory.name.startswith('fls-working-history-')
            and directory.resolve() == directory and directory.stat().st_uid == os.geteuid()
            and stat.S_IMODE(directory.stat().st_mode) == 0o700 and path.parent == directory
            and path.name == part['name'] and path.resolve() == path
            and H.hashes(path) == part['hashes'], 'Working history RAM stage changed')
    return path


def begin_upload(C, index):
    req, _ = request(C); _unchanged(C, req)
    folder, _ = paths(C); m = _manifest(C); part = _part(m,index)
    require(not part.get('uploadAttemptAt') and not part.get('remote_id'),
            'Working upload already attempted; known-ID reconciliation only')
    path = _stage_path(C,m,part)
    part.update(status='UPLOAD_ATTEMPTED', uploadAttemptAt=C.NOW().isoformat())
    save(C,folder/'manifest.json',m)
    return {'file_uri':str(path),'file_name':part['name'],
            'mime_type':'application/json' if part.get('sidecar') else 'application/octet-stream',
            'parent_folder_id':m['folderId']}


def record_upload(C, index, response):
    folder,_ = paths(C); m = _manifest(C); part = _part(m,index)
    H = helper(C); remote_id=response.get('id')
    require(part.get('uploadAttemptAt') and response.get('success') is True
            and isinstance(remote_id,str) and re.fullmatch(r'[A-Za-z0-9_-]{10,200}',remote_id)
            and response.get('title',response.get('name')) == part['name']
            and response.get('parent_id',response.get('parent_folder_id')) == H.FOLDER_ID
            and response.get('url') == 'https://drive.google.com/file/d/'+remote_id+'/view'
            and part.get('remote_id') in (None,remote_id), 'Working upload response identity differs')
    part.update(status='UPLOADED',remote_id=remote_id,remote_url=response['url'],uploadedAt=C.NOW().isoformat())
    save(C,folder/'manifest.json',m)
    return {'status':'UPLOADED','remote_id':remote_id}


def verify_part(C, index, payload, *, chunks=None):
    """Full remote proof; signed connector references remain in memory only."""
    folder,_ = paths(C); m = _manifest(C); part = _part(m,index); H=helper(C)
    require(part.get('remote_id') and part.get('uploadAttemptAt'), 'Durable upload ID is required')
    H.check_metadata(payload['metadata'],part)
    fetched=payload['fetch']
    require(fetched.get('id') == part['remote_id'] and fetched.get('parent_ids') == [H.FOLDER_ID]
            and int(fetched.get('file_size_bytes',-1)) == part['hashes']['size'], 'Working fetched identity differs')
    url=fetched.get('file_uri',{}).get('download_url')
    require(isinstance(url,str), 'Working connector readback reference is missing')
    measured=H.digest((chunks or H.streamed_chunks)(url,part['hashes']['size']))
    require(measured == part['hashes'], 'Full working history remote readback mismatch')
    checked=C.NOW().isoformat()
    metadata=payload['metadata']
    part.update(status='VERIFIED',verifiedAt=checked,verification={
        'kind':'private_complete_streamed_sha256_md5','checkedAt':checked,'remoteId':part['remote_id'],
        'owner':H.OWNER,'folderId':H.FOLDER_ID,'hashes':measured,
        'metadata':{key:metadata[key] for key in ('id','title','name','size','parent_ids','permissions','shared','source_visibility_status','md5Checksum') if key in metadata},
        'fetchIdentity':{key:fetched.get(key) for key in ('id','parent_ids','file_size_bytes')}})
    save(C,folder/'manifest.json',m)
    return {'status':'VERIFIED','remote_id':part['remote_id']}


class _PartsReader(io.RawIOBase):
    def __init__(self, paths):
        self.paths=iter(paths); self.current=None
    def readable(self): return True
    def read(self, size=-1):
        require(0 <= size <= 2*1024**2, 'Unbounded TAR read is prohibited')
        data=bytearray()
        while len(data)<size:
            if self.current is None:
                try:self.current=next(self.paths).open('rb')
                except StopIteration:break
            chunk=self.current.read(size-len(data))
            if chunk:data.extend(chunk)
            else:self.current.close();self.current=None
        return bytes(data)
    def close(self):
        if self.current:self.current.close();self.current=None
        super().close()


def _backup_proof(C,m, *, fresh):
    H=helper(C)
    require(m.get('parts') and len(m['parts']) <= 4 and m['parts'][-1].get('sidecar') is True,
            'Working bundle parts/restore sidecar are incomplete')
    for part in m['parts']:
        proof=part.get('verification',{})
        require(part.get('status') == 'VERIFIED' and part.get('remote_id')
                and proof.get('kind') == 'private_complete_streamed_sha256_md5'
                and proof.get('checkedAt') == part.get('verifiedAt')
                and proof.get('remoteId') == part['remote_id'] and proof.get('owner') == H.OWNER
                and proof.get('folderId') == H.FOLDER_ID and proof.get('hashes') == part['hashes'],
                'Working remote byte proof is incomplete')
        H.check_metadata(proof['metadata'],part)
        fetched=proof.get('fetchIdentity',{})
        require(fetched.get('id')==part['remote_id'] and fetched.get('parent_ids')==[H.FOLDER_ID]
                and fetched.get('file_size_bytes')==part['hashes']['size'], 'Working recorded fetch identity differs')
        age=(C.NOW()-datetime.fromisoformat(part['verifiedAt'])).total_seconds()
        require(not fresh or 0 <= age <= FRESH_SECONDS, 'Fresh full working backup readback is required')


def restore_test(C):
    folder,_=paths(C);m=_manifest(C);_backup_proof(C,m,fresh=True);H=helper(C)
    data=[part for part in m['parts'] if not part.get('sidecar')]
    stages=[_stage_path(C,m,part) for part in data]
    sidecar=_stage_path(C,m,m['parts'][-1])
    require(hashlib.sha256(sidecar.read_bytes()).hexdigest()==m['restoreIndexSha256']
            and json.loads(sidecar.read_bytes())==m['restoreIndex'], 'Working remote-covered restore index differs')
    maximum=max(row['hashes']['size'] for row in m['files'])
    require(shutil.disk_usage(RAM_ROOT).free >= maximum+RAM_RESERVE, 'Insufficient RAM-only restore reserve')
    destination=Path(tempfile.mkdtemp(prefix='fls-working-restore-',dir=RAM_ROOT));destination.chmod(0o700)
    expected={row['path']:row for row in m['files']};seen=set();measured=[]
    reader=_PartsReader(stages)
    try:
        with tarfile.open(mode='r|',fileobj=reader) as archive:
            for member in archive:
                require(member.name not in seen and member.isfile() and not member.issym() and not member.islnk()
                        and (member.name in expected or member.name==INDEX_NAME), 'Unexpected or nonregular working TAR member')
                seen.add(member.name);source=archive.extractfile(member)
                require(source is not None, 'Working TAR member payload is missing')
                if member.name==INDEX_NAME:
                    raw=source.read(2*1024**2+1)
                    require(len(raw)==member.size and hashlib.sha256(raw).hexdigest()==m['restoreIndexSha256']
                            and json.loads(raw)==m['restoreIndex'], 'Working TAR restore metadata differs')
                    continue
                row=expected[member.name]
                require(member.size==row['hashes']['size'], 'Working TAR member size differs')
                target=H.safe_member(destination,member.name);target.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
                fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
                with os.fdopen(fd,'wb') as output:
                    remaining=member.size
                    while remaining:
                        chunk=source.read(min(1024**2,remaining));require(chunk,'Truncated working TAR member')
                        output.write(chunk);remaining-=len(chunk)
                hashes=H.hashes(target);require(hashes==row['hashes'],'Restored working member hash differs')
                measured.append({'path':row['path'],'hashes':hashes});target.unlink()
        require(seen==set(expected)|{INDEX_NAME},'Working TAR is missing a sealed member')
        m.update(status='BACKUP_VERIFIED',restoreProof={'status':'PASS','method':'full_RAM_member_restoration_and_SHA256_MD5',
            'checkedAt':C.NOW().isoformat(),'files':sorted(measured,key=lambda row:row['path']),
            'restoreIndexSha256':m['restoreIndexSha256'],'remotePartHashes':[part['hashes'] for part in m['parts']]})
        save(C,folder/'manifest.json',m)
        return {'status':'BACKUP_VERIFIED','restoredMembers':len(measured)}
    finally:
        reader.close();shutil.rmtree(destination)


def _restored_proof(C,m, *, fresh):
    _backup_proof(C,m,fresh=fresh)
    proof=m.get('restoreProof',{})
    require(hashlib.sha256(canonical(m['restoreIndex'])).hexdigest()==m.get('restoreIndexSha256')
            and proof.get('status')=='PASS' and proof.get('method')=='full_RAM_member_restoration_and_SHA256_MD5'
            and proof.get('files')==sorted([{'path':row['path'],'hashes':row['hashes']}for row in m['files']],key=lambda row:row['path'])
            and proof.get('restoreIndexSha256')==m.get('restoreIndexSha256')
            and proof.get('remotePartHashes')==[part['hashes']for part in m['parts']], 'Full working RAM member restore proof differs')
    age=(C.NOW()-datetime.fromisoformat(proof['checkedAt'])).total_seconds()
    require(not fresh or 0<=age<=FRESH_SECONDS,'Fresh full working RAM restore proof is required')


def _backup_identity(m):
    return {key:m[key] for key in ('kind','runId','projectPath','requestSha256','owner','folderId',
            'restoreIndex','restoreIndexSha256','restoreProof')} | {
        'files':[{key:row[key] for key in ('path','signature','hashes','allocatedBytes')} for row in m['files']],
        'parts':[{key:part[key] for key in ('index','name','hashes','remote_id','remote_url','verifiedAt','verification')}
                 | {'sidecar':part.get('sidecar',False)} for part in m['parts']]}


def apply_offload(C, *, archive_lock_held=False, producer_lock_held=False):
    """The coordinator alone unlinks exact old media after independent proofs."""
    H=helper(C)
    with idle_guards(C,archive_lock_held=archive_lock_held,producer_lock_held=producer_lock_held):
        folder,project=paths(C);req,_=request(C);m=_manifest(C)
        require(m.get('producerLockHandoff',False) is producer_lock_held,'Working producer handoff mode differs')
        require(not (folder/'offload-receipt.json').exists(), 'Working history already has a completed receipt')
        _restored_proof(C,m,fresh=True);_unchanged(C,req,allow_offloaded=True,manifest=m)
        identity=_backup_identity(m);identity_sha=hashlib.sha256(canonical(identity)).hexdigest()
        pointer_path=project/'PRIVATE-WORKING-HISTORY-BACKUP.json'
        pointer={'kind':KIND,'status':'VERIFIED_PRIVATE_WORKING_BACKUP_ONLY','runId':RUN_ID,
                 'backupManifestPath':str(folder/'manifest.json'),'backupIdentitySha256':identity_sha,
                 'backup':identity,'publicationClaimed':False,
                 'restoration':'Concatenate raw TAR parts in index order; use the verified restore index; verify each original member size, SHA256 and MD5.'}
        if pointer_path.exists():
            existing,_=private_json(C,pointer_path)
            require(existing==pointer,'Existing working restore pointer differs')
        else:
            # New restore pointer only; all original audits/reviews/code stay exact.
            H._exclusive_bytes(pointer_path,canonical(pointer))
        pending=[row for row in m['files'] if not row.get('offloadedAt')
                 and (project/row['path']).exists()]
        free_before=shutil.disk_usage(C.WORK).free
        with H.guarded_files(project/row['path'] for row in pending) as guard:
            guard.check();_restored_proof(C,m,fresh=True);_unchanged(C,req,allow_offloaded=True,manifest=m)
            m.update(status='OFFLOADING',offloadStartedAt=m.get('offloadStartedAt',C.NOW().isoformat()),
                     backupIdentitySha256=identity_sha,freeBeforeBytes=m.get('freeBeforeBytes',free_before))
            save(C,folder/'manifest.json',m)
            for row in m['files']:
                path=project/row['path']
                if row.get('offloadedAt'):
                    require(not path.exists(),'Previously offloaded working media unexpectedly exists')
                    continue
                if not path.exists():
                    require(row.get('offloadStartedAt'),'Missing working history was never reserved for offload')
                    row['recoveredAbsentAfterDurableOffloadStart']=True
                else:
                    guard.check(path)
                    require(H.signature(path)==row['signature'] and H.hashes(path)==row['hashes']
                            and path.stat().st_nlink==1,'Working media changed before guarded offload')
                    row['offloadStartedAt']=C.NOW().isoformat();save(C,folder/'manifest.json',m)
                    guard.check(path);path.unlink()
                    parent=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
                    try:os.fsync(parent)
                    finally:os.close(parent)
                row['offloadedAt']=C.NOW().isoformat();save(C,folder/'manifest.json',m)
            guard.check()
        _unchanged(C,req,allow_offloaded=True,manifest=m)
        stage_cleanup={'status':'RETAINED'}
        try:
            for part in m['parts']:_stage_path(C,m,part).unlink()
            Path(m['stageDirectory']).rmdir()
            stage_cleanup={'status':'REMOVED_OWNED_VERIFIED_RAM_STAGE'}
        except (OSError,ValueError):
            # RAM cleanup is optional; never repeat uploads or weaken backup truth.
            stage_cleanup={'status':'RETAINED_NEEDS_ATTENTION'}
        m.update(status='OFFLOADED',offloadFinishedAt=C.NOW().isoformat(),stageCleanup=stage_cleanup)
        save(C,folder/'manifest.json',m)
        receipt={'schemaVersion':1,'kind':KIND,'status':'VERIFIED_PRIVATE_HISTORY_OFFLOADED',
                 'runId':RUN_ID,'projectPath':str(project),'requestPath':str(folder/'request.json'),
                 'requestSha256':m['requestSha256'],'manifestPath':str(folder/'manifest.json'),
                 'backupIdentitySha256':identity_sha,'restorePointerPath':str(pointer_path),
                 'restorePointerSha256':C.sha(pointer_path),'finishedAt':m['offloadFinishedAt'],
                 'files':[{'path':str(project/row['path']),'backupMember':row['path'],
                           'sha256':row['hashes']['sha256'],'bytes':row['hashes']['size'],
                           'allocatedBytes':row['allocatedBytes']}for row in m['files']],
                 'releasedAllocatedBytes':sum(row['allocatedBytes']for row in m['files']),
                 'freeBeforeBytes':m['freeBeforeBytes'],'freeAfterBytes':shutil.disk_usage(C.WORK).free,
                 'auditBindings':req['snapshot']['auditBindings'],'publicationClaimed':False,
                 'socialApiMutations':0,'sourceLibraryClaimed':False}
        save(C,folder/'offload-receipt.json',receipt,exclusive=True)
        return verify_offload_evidence(C,req['snapshot']['run'],require_fresh=True)


def verify_offload_evidence(C, run, *, require_fresh=True):
    """Stable historical proof for the later correction; no transport or mutation.

    Freshness is checked, never asserted anew. Current run may now be producing,
    reviewing or published; original eviction required inactive BLOCKED admission.
    """
    folder,project=paths(C);req,req_sha=request(C,historical=True);m=_manifest(C)
    receipt,receipt_sha=private_json(C,folder/'offload-receipt.json')
    require(run.get('id')==RUN_ID and run.get('projectPath')==str(project)
            and all(run.get(key)==req['snapshot']['run'].get(key)
                    for key in ('creativeRepairContinuation','initialTechnicalCompletion')),
            'Working backup no longer belongs to the same original history')
    _restored_proof(C,m,fresh=require_fresh)
    identity_sha=hashlib.sha256(canonical(_backup_identity(m))).hexdigest()
    require(m.get('status')=='OFFLOADED' and receipt.get('kind')==KIND
            and receipt.get('status')=='VERIFIED_PRIVATE_HISTORY_OFFLOADED'
            and receipt.get('requestSha256')==req_sha==m['requestSha256']
            and receipt.get('backupIdentitySha256')==identity_sha==m['backupIdentitySha256']
            and receipt.get('runId')==RUN_ID and receipt.get('projectPath')==str(project)
            and receipt.get('publicationClaimed') is False and receipt.get('socialApiMutations')==0
            and receipt.get('sourceLibraryClaimed') is False,
            'Working offload receipt differs from full private backup')
    expected=[{'path':str(project/row['path']),'backupMember':row['path'],'sha256':row['hashes']['sha256'],
               'bytes':row['hashes']['size'],'allocatedBytes':row['allocatedBytes']}for row in m['files']]
    require(receipt.get('files')==expected
            and all(row.get('offloadedAt') and not (project/row['path']).exists() for row in m['files']),
            'Working offload coverage or current absence differs')
    pointer=project/'PRIVATE-WORKING-HISTORY-BACKUP.json'
    require(receipt.get('restorePointerPath')==str(pointer) and C.sha(pointer)==receipt.get('restorePointerSha256'),
            'Working restore pointer changed')
    for binding in req['snapshot']['auditBindings']:
        require(C.sha(Path(binding['auditPath']))==binding['auditSha256']
                and C.sha(Path(binding['requestPath']))==binding['requestSha256'],'Original history journal changed')
    return {'kind':KIND,'runId':RUN_ID,'projectPath':str(project),'receiptPath':str(folder/'offload-receipt.json'),
            'receiptSha256':receipt_sha,'manifestPath':str(folder/'manifest.json'),
            'manifestSha256':C.sha(folder/'manifest.json'),'requestPath':str(folder/'request.json'),
            'requestSha256':req_sha,'files':expected,'auditBindings':req['snapshot']['auditBindings'],
            'backupIdentitySha256':identity_sha,'restorePointerPath':str(pointer),
            'restorePointerSha256':receipt['restorePointerSha256'],
            'remoteIds':[part['remote_id']for part in m['parts']],
            'fullReadbackAt':[part['verifiedAt']for part in m['parts']],
            'memberRestoreCheckedAt':m['restoreProof']['checkedAt']}


def coordinator(C, c, *, archive_lock_held=False, producer_lock_held=False):
    """One pending exact request, selected by the existing archive coordinator."""
    folder,project=paths(C)
    if not (folder/'request.json').exists():return None
    if (folder/'offload-receipt.json').exists():return None
    require(archive_lock_held,'Existing archive coordinator lock is required')
    historical,_=request(C,historical=True)
    if C.NOW()>=datetime.fromisoformat(historical['expiresAt']):return None
    H=helper(C)
    resume=False
    with idle_guards(C,archive_lock_held=True,producer_lock_held=producer_lock_held):
        req,digest=request(C)
        if (folder/'manifest.json').exists():
            m=_manifest(C)
            if m.get('transportWorkerStartedAt'):
                # Never replay a worker/unknown upload. A completed byte proof
                # permits coordinator-only offload recovery; other held states
                # remain untouched without starving unrelated archive upkeep.
                if m.get('status') in {'BACKUP_VERIFIED','OFFLOADING','OFFLOADED'}:resume=True
                else:return None
            _unchanged(C,req,allow_offloaded=resume,manifest=m)
        else:
            _unchanged(C,req)
            m={'kind':KIND,'status':'RESERVED','runId':RUN_ID,'projectPath':str(project),
               'requestSha256':digest,'owner':H.OWNER,'folderId':H.FOLDER_ID,
               'files':copy.deepcopy(req['snapshot']['files']),'parts':[], 'reservedAt':C.NOW().isoformat(),
               'producerLockHandoff':producer_lock_held}
        if not resume:
            m['transportWorkerStartedAt']=C.NOW().isoformat();save(C,folder/'manifest.json',m)
    if resume:
        evidence=apply_offload(C,archive_lock_held=True,producer_lock_held=producer_lock_held)
        return {'status':'PRIVATE_WORKING_HISTORY_OFFLOADED','runId':RUN_ID,
                'releasedLocalBytes':sum(row['allocatedBytes']for row in evidence['files']),
                'receiptPath':evidence['receiptPath'],'receiptSha256':evidence['receiptSha256']}
    prompt=(C.ROOT/'storage/private-working-history-worker-prompt.md').read_text()+'\n\nEXACT PARENT CONTEXT:\n'+json.dumps({
        'runId':RUN_ID,'projectPath':str(project),'manifestPath':str(folder/'manifest.json'),
        'helperPath':str(Path(__file__)),'kind':KIND,'canonicalArchiveLockHeld':True,
        'producerLockHandoff':producer_lock_held,
        'maximumBytes':MAX_BYTES,'maximumNewWorkers':1,'uploadsOwnedByExistingArchiveWorker':True},indent=2)
    try:
        result=C.worker(prompt,folder/'worker-result.json',folder/'worker.log',c['model'],'high',30,
                        C.ROOT/'storage/private-working-history-worker-output.schema.json')
        current_request,current_digest=request(C)
        require(current_digest==digest and current_request==req,
                'Storage worker changed the protected working-history request')
        m=_manifest(C)
        require(result.get('status')=='verified' and result.get('manifestPath')==str(folder/'manifest.json')
                and set(result.get('remoteIds',[]))=={part['remote_id']for part in m['parts']}
                and result.get('verifiedParts')==len(m['parts']) and result.get('releasedLocalBytes')==0,
                'Working storage worker did not finish exact full backup')
        _restored_proof(C,m,fresh=True)
        evidence=apply_offload(C,archive_lock_held=True,producer_lock_held=producer_lock_held)
        return {'status':'PRIVATE_WORKING_HISTORY_OFFLOADED','runId':RUN_ID,
                'releasedLocalBytes':sum(row['allocatedBytes']for row in evidence['files']),
                'receiptPath':evidence['receiptPath'],'receiptSha256':evidence['receiptSha256']}
    except Exception as error:
        # Transport exception text may contain signed references; never expose it.
        return {'status':'PRIVATE_WORKING_HISTORY_HELD','runId':RUN_ID,'reason':type(error).__name__,
                'manifestPath':str(folder/'manifest.json'),'releasedLocalBytes':0}


def main():
    import control as C
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['stage','status','begin-upload','record-upload','verify','restore-test'])
    parser.add_argument('--part',type=int);parser.add_argument('--archive-lock-held',action='store_true')
    parser.add_argument('--producer-lock-held',action='store_true')
    args=parser.parse_args();os.umask(0o077)
    folder,_=paths(C)
    # CLI child only. Never alter the coordinator/global proxy environment.
    for key in ('HTTP_PROXY','HTTPS_PROXY','http_proxy','https_proxy','ALL_PROXY','all_proxy','NO_PROXY','no_proxy'):
        os.environ.pop(key,None)
    folder.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd=os.open(folder/'transport.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    import fcntl
    with os.fdopen(fd,'a+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.command=='stage':result=stage(C,archive_lock_held=args.archive_lock_held,producer_lock_held=args.producer_lock_held)
        elif args.command=='status':
            m=_manifest(C);result={key:m.get(key)for key in ('kind','status','runId','projectPath','parts')}
            result['restoreProofStatus']=m.get('restoreProof',{}).get('status')
        elif args.command=='begin-upload':result=begin_upload(C,args.part)
        elif args.command=='record-upload':result=record_upload(C,args.part,helper(C).read_payload())
        elif args.command=='verify':result=verify_part(C,args.part,helper(C).read_payload())
        else:result=restore_test(C)
        print(json.dumps(result))


if __name__=='__main__':
    try:main()
    except Exception as error:
        print(json.dumps({'status':'HELD','errorType':type(error).__name__,'localOriginalsUntouchedByTransport':True}))
        sys.exit(1)
