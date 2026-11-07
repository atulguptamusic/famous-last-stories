"""Private cold backup of exact old, published coordinator working evidence.

This is not a publication archive or a source-library entry. It never edits a
run, producer/reviewer result, publication receipt, project or accepted helper.
Only the existing archive coordinator may reserve a worker and remove the
exact historical .log/media members after complete private remote byte proof
and a full RAM restoration test. Unknown uploads remain held without replay.
"""
from contextlib import ExitStack
from datetime import datetime, timedelta
from pathlib import Path
import copy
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

KIND = 'owner_private_terminal_run_history_v1'
BATCH_ID = 'published-through-20261018-01'
MAX_BYTES = 500 * 1024**2
MAX_FILES = 2048
MIN_BYTES = 256 * 1024
MIN_BATCH_BYTES = 400 * 1024**2
RAM_ROOT = Path('/dev/shm')
RAM_RESERVE = 512 * 1024**2
FRESH_SECONDS = 1800
WORKER_MINUTES = 30
LOG_LIMIT = 32 * 1024**2
WORKER_HEADROOM = 768 * 1024**2
INDEX_NAME = 'TERMINAL-RUN-HISTORY-RESTORE.json'
TERMINAL = {'PUBLISHED_VERIFIED', 'PUBLISHED_VERIFIED_WITH_REGIONAL_RESTRICTIONS'}
MEDIA = {'.mp4', '.m4a', '.wav', '.png', '.jpg', '.jpeg', '.webp'}
EXCLUDE_PARTS = {'facebook-stories', 'publish', 'archive', 'source', 'sources', 'raw', 'staging', 'node_modules', '.git'}
HISTORICAL_DIRS = {'post-review-correction-preserved', 'manual-correction-preserved',
    'revolution-post-review-correction-preserved', 'rain-post-review-correction-preserved',
    'retained-generated-exports-20261016', 'review-correction-runtime', 'partial-repair-benchmark',
    'metadata-label-correction-history', 'technical-repair-history'}
OWNER_INSTRUCTION = 'yes do it man so vps has storage use files from there maybe do something'


def require(value, reason):
    if not value:
        raise ValueError(reason)


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':')) + '\n').encode()


def paths(C):
    return C.ROOT / 'state/private-terminal-run-history' / BATCH_ID


def helper(C):
    return C.module('fls_terminal_history_archive', C.ROOT / 'storage/archive.py')


def private_json(C, path, maximum=4*1024**2):
    require(path.lstat().st_nlink==1,'Uniquely linked private metadata required')
    raw = C._owned_request_bytes(path, path.parent, maximum, 'Private terminal-history metadata')
    value = json.loads(raw)
    require(isinstance(value, dict), 'Terminal-history object required')
    return value, hashlib.sha256(raw).hexdigest()


def save(C, path, value, *, exclusive=False):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    require(path.parent.resolve() == path.parent and path.parent.stat().st_uid == os.geteuid()
            and stat.S_IMODE(path.parent.stat().st_mode) == 0o700, 'Private state directory required')
    raw = canonical(value)
    target = path if exclusive else path.with_name('.'+path.name+'.tmp')
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as output:
        output.write(raw); output.flush(); os.fsync(output.fileno())
    if not exclusive:
        os.replace(target, path)
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)


def _authority(C):
    cfg, cfg_sha = private_json(C, C.ROOT/'config/settings.json', 32768)
    library, library_sha = private_json(C, C.ROOT/'storage/library-config.json', 32768)
    require(cfg.get('enabled') is True and library.get('authorized') is True and library.get('enabled') is True
            and library.get('user_instruction') == OWNER_INSTRUCTION
            and library.get('workspace') == str(C.WORK), 'Existing private Drive storage authorization required')
    return {'settingsSha256': cfg_sha, 'storageAuthoritySha256': library_sha,
            'helperSha256': C.sha(Path(__file__)), 'archiveHelperSha256': C.sha(C.ROOT/'storage/archive.py'),
            'storyRouteHelperSha256': C.sha(C.ROOT/'scripts/archive_storage_continuity_v1.py'),
            'readerHelperSha256': C.sha(C.ROOT/'scripts/private_working_history.py'),
            'workerPromptSha256': C.sha(C.ROOT/'storage/terminal-run-history-worker-prompt.md'),
            'workerSchemaSha256': C.sha(C.ROOT/'storage/private-working-history-worker-output.schema.json')}


def _run_binding(C, run_id):
    require(re.fullmatch(r'202610(?:0[3-9]|1[0-8])T\d{6}Z', run_id), 'Only 3–18 October terminal runs are eligible')
    directory = C.ROOT/'runs'/run_id
    require(directory.resolve() == directory and directory.is_dir()
            and directory.stat().st_uid == os.geteuid(), 'Exact owned old run directory required')
    run, run_sha = private_json(C, directory/'run.json')
    require(run.get('id') == run_id and run.get('status') in TERMINAL
            and run.get('producerPhaseActive') is not True, 'Only inactive verified published runs are eligible')
    project = Path(run.get('projectPath', ''))
    require(project.is_absolute() and project.resolve() == project and project.parent == C.WORK
            and project.name.startswith('remotion-auto-'), 'Exact registered published project required')
    H = helper(C)
    publication = H.publication(project, allow_offloaded=True)
    require(publication.get('run_id') == run_id and publication.get('video_sha256') == run.get('videoSha256'),
            'Actual dual-platform publication differs from old run')
    story_path = directory/'facebook-stories/receipt.json'
    story, story_sha = private_json(C, story_path, 512*1024)
    require(story.get('status') == 'PUBLISHED_VERIFIED' and story.get('success') is True
            and story.get('completeCoverage') is True and story.get('runId') == run_id
            and story.get('sha256') == publication['video_sha256'], 'Complete verified Story coverage required')
    S = C.module('fls_terminal_history_story_routes', C.ROOT/'scripts/archive_storage_continuity_v1.py')
    route = S.verified_story_route(C, run, project, {'publication': publication}, story)
    return {'runId': run_id, 'runPath': str(directory/'run.json'), 'runSha256': run_sha,
            'projectPath': str(project), 'publication': publication,
            'publicationReceiptPath': str(project/'publish/final-receipt.json'),
            'publicationReceiptSha256': C.sha(project/'publish/final-receipt.json'),
            'storyReceiptPath': str(story_path), 'storyReceiptSha256': story_sha, 'storyRoute': route}


def eligible_relative(relative):
    p = Path(relative)
    if p.is_absolute() or '..' in p.parts or len(p.parts) < 2 or EXCLUDE_PARTS.intersection(p.parts[1:]):
        return False
    if any(part.startswith(('archive-', 'upload-', 'publish-', 'facebook-', 'youtube-', 'notification-'))
           for part in p.parts[1:]):
        return False
    if p.suffix.lower() == '.log':
        return True
    return p.suffix.lower() in MEDIA and HISTORICAL_DIRS.intersection(p.parts[1:-1]) != set()


def _member(C, relative):
    require(isinstance(relative, str) and eligible_relative(relative), 'Historical member class or relative path differs')
    p = C.ROOT/'runs'/relative
    require(p.resolve() == p and p.parent.resolve() == p.parent, 'Historical member is redirected')
    return p


def snapshot(C):
    H = helper(C); files = []; bindings = []
    for directory in sorted((C.ROOT/'runs').iterdir()):
        if not directory.is_dir() or directory.is_symlink() or not re.fullmatch(r'202610(?:0[3-9]|1[0-8])T\d{6}Z', directory.name):
            continue
        try: binding = _run_binding(C, directory.name)
        except (OSError, ValueError, KeyError, TypeError): continue
        selected = []
        for path in sorted(directory.rglob('*')):
            relative = str(path.relative_to(C.ROOT/'runs'))
            if path.is_symlink() or not eligible_relative(relative): continue
            s = path.lstat()
            if not (stat.S_ISREG(s.st_mode) and s.st_uid == os.geteuid() and s.st_nlink == 1
                    and not s.st_mode & 0o022 and s.st_size >= MIN_BYTES): continue
            before = H.signature(path); hashes = H.hashes(path)
            require(before == H.signature(path), 'Historical file changed during snapshot')
            selected.append({'path': relative, 'signature': before, 'hashes': hashes,
                             'allocatedBytes': s.st_blocks*512})
        if selected: bindings.append(binding); files.extend(selected)
    # Keep this first serial batch below 500MiB in the existing 2GiB archive
    # cgroup. Logs first, then largest preserved media; skipped cold originals
    # remain intact for a distinct later reviewed request, never a second worker.
    candidates = files
    files = []; selected_bytes = 0
    for row in sorted(candidates, key=lambda r:(Path(r['path']).suffix != '.log', -r['hashes']['size'], r['path'])):
        if selected_bytes + row['hashes']['size'] > MAX_BYTES - 4*1024**2: continue
        files.append(row); selected_bytes += row['hashes']['size']
    selected_runs = {Path(row['path']).parts[0] for row in files}
    bindings = [b for b in bindings if b['runId'] in selected_runs]
    require(1 <= len(files) <= MAX_FILES, 'Bounded historical file count required')
    total = sum(row['hashes']['size'] for row in files)
    require(MIN_BATCH_BYTES <= total <= MAX_BYTES - 4*1024**2, 'Meaningful bounded private batch required')
    return {'files': files, 'runBindings': bindings, 'bytes': total,
            'eligibleCandidateBytes': sum(r['hashes']['size'] for r in candidates),
            'eligibleCandidateCount': len(candidates),
            'allocatedBytes': sum(row['allocatedBytes'] for row in files),
            'authority': _authority(C), 'publicationApprovalClaimed': False,
            'scope': 'Exact old published-run logs and historical preserved working media only'}


def prepare_request(C):
    H = helper(C)
    with H.canonical_idle_guards():
        value = snapshot(C); current = C.NOW()
        return {'schemaVersion': 1, 'kind': KIND, 'authorized': True, 'batchId': BATCH_ID,
                'ownerInstruction': OWNER_INSTRUCTION, 'requestedAt': current.isoformat(),
                'expiresAt': (current+timedelta(hours=6)).isoformat(), 'snapshot': value,
                'maximumNewWorkers': 1, 'workerMinutes': WORKER_MINUTES,
                'allowPublication': False, 'sourceLibraryClaimed': False}


def request(C, *, historical=False):
    require(stat.S_IMODE((paths(C)/'request.json').stat().st_mode)==0o600
            and stat.S_IMODE(paths(C).stat().st_mode)==0o700,'Protected one-use history request required')
    req, digest = private_json(C, paths(C)/'request.json')
    require(req.get('schemaVersion') == 1 and req.get('kind') == KIND and req.get('authorized') is True
            and req.get('batchId') == BATCH_ID and req.get('ownerInstruction') == OWNER_INSTRUCTION
            and req.get('maximumNewWorkers') == 1 and req.get('workerMinutes') == WORKER_MINUTES
            and req.get('allowPublication') is False and req.get('sourceLibraryClaimed') is False,
            'Private history request contract differs')
    start = datetime.fromisoformat(req['requestedAt']); end = datetime.fromisoformat(req['expiresAt'])
    require(start.tzinfo is not None and end.tzinfo is not None and 0 < (end-start).total_seconds() <= 21600,
            'Bounded zoned history request required')
    if not historical:
        require(start <= C.NOW() < end and req['snapshot']['authority'] == _authority(C),
                'History request expired or code/authority changed')
    files = req['snapshot']['files']
    require(1 <= len(files) <= MAX_FILES and len({row['path'] for row in files}) == len(files)
            and MIN_BATCH_BYTES <= sum(row['hashes']['size'] for row in files) <= MAX_BYTES-4*1024**2,
            'Historical batch bounds differ')
    return req, digest


def _unchanged(C, req, *, manifest=None):
    H = helper(C); states = {row['path']: row for row in (manifest or {}).get('files', [])}
    for binding in req['snapshot']['runBindings']:
        require(_run_binding(C, binding['runId']) == binding, 'Published run or Story authority changed')
    for row in req['snapshot']['files']:
        p = _member(C, row['path']); state = states.get(row['path'], {})
        if not p.exists() and state.get('offloadStartedAt'): continue
        require(p.exists() and H.signature(p) == row['signature'] and H.hashes(p) == row['hashes'],
                'Historical member content, identity or metadata changed')


def _manifest(C):
    m, _ = private_json(C, paths(C)/'manifest.json')
    req, digest = request(C, historical=True); H = helper(C)
    require(m.get('kind') == KIND and m.get('batchId') == BATCH_ID and m.get('requestSha256') == digest
            and m.get('owner') == H.OWNER and m.get('folderId') == H.FOLDER_ID
            and [{key: row[key] for key in ('path','signature','hashes','allocatedBytes')} for row in m['files']]
            == req['snapshot']['files'], 'Private working manifest identity differs')
    parts=m.get('parts',[])
    require(isinstance(parts,list)and len(parts)<=7 and [p.get('index')for p in parts]==list(range(1,len(parts)+1))
            and len({p.get('name')for p in parts})==len(parts),'Private part ordering or uniqueness differs')
    if m.get('restoreIndex'):
        index=m['restoreIndex']
        require(index.get('kind')==KIND and index.get('batchId')==BATCH_ID and index.get('requestSha256')==digest
                and index.get('root')==str(C.ROOT/'runs')and index.get('files')==req['snapshot']['files']
                and index.get('runBindings')==req['snapshot']['runBindings']
                and index.get('publicationApprovalClaimed')is False,'Restore index does not preserve exact original provenance')
    return m


def resource_check(total_bytes):
    """Use actual existing archive cgroup; never raise a service limit."""
    groups = [line.split(':',2)[2] for line in Path('/proc/self/cgroup').read_text().splitlines()
              if line.startswith('0::')]
    require(len(groups)==1 and groups[0].endswith('/fls-autopilot-archive.service'),
            'RAM staging requires the existing archive service cgroup')
    group = Path('/sys/fs/cgroup')/groups[0].lstrip('/')
    maximum = (group/'memory.max').read_text().strip()
    require(maximum.isdecimal() and int(maximum)==2*1024**3,'Existing two-GiB archive memory cap required')
    current = int((group/'memory.current').read_text().strip())
    require(current + total_bytes + 4*1024**2 + LOG_LIMIT + WORKER_HEADROOM <= int(maximum),
            'Archive cgroup stage and worker memory headroom unavailable')
    return {'group':str(group),'memoryMaxBytes':int(maximum),'memoryCurrentBytes':current,
            'maximumStageBytes':total_bytes+4*1024**2,'workerHeadroomBytes':WORKER_HEADROOM,
            'workerLogBoundBytes':LOG_LIMIT,'limitChanged':False}


def stage(C, *, archive_lock_held=False):
    H = helper(C); folder = paths(C)
    with H.canonical_idle_guards(archive_lock_held=archive_lock_held):
        req, digest = request(C); m = _manifest(C)
        require(m.get('status') == 'RESERVED' and not m.get('parts'), 'Stage already attempted; no replay')
        _unchanged(C, req)
        require(shutil.disk_usage(RAM_ROOT).free >= req['snapshot']['bytes']+4*1024**2+RAM_RESERVE,
                'RAM-only stage reserve unavailable')
        available = next((int(line.split()[1])*1024 for line in Path('/proc/meminfo').read_text().splitlines()
                          if line.startswith('MemAvailable:')), 0)
        require(available >= req['snapshot']['bytes']+4*1024**2+RAM_RESERVE, 'Physical RAM reserve unavailable')
        resources=resource_check(req['snapshot']['bytes'])
        directory = Path(tempfile.mkdtemp(prefix='fls-terminal-history-', dir=RAM_ROOT)); directory.chmod(0o700)
        index = {'kind': KIND, 'batchId': BATCH_ID, 'requestSha256': digest,
                 'root': str(C.ROOT/'runs'), 'files': req['snapshot']['files'],
                 'runBindings': req['snapshot']['runBindings'], 'publicationApprovalClaimed': False}
        raw = canonical(index); require(len(raw) <= 2*1024**2, 'Restore index exceeds two MiB')
        writer = H.SplitWriter(directory, KIND+'-'+BATCH_ID)
        try:
            with H.guarded_files(_member(C,row['path']) for row in req['snapshot']['files']) as guard:
                _unchanged(C, req)
                with tarfile.open(fileobj=writer, mode='w|', format=tarfile.PAX_FORMAT) as output:
                    for row in req['snapshot']['files']:
                        p = _member(C,row['path']); guard.check(p)
                        info = tarfile.TarInfo(row['path']); info.size=row['hashes']['size']; info.mode=0o600
                        with p.open('rb') as source: output.addfile(info,source)
                        guard.check(p)
                    info=tarfile.TarInfo(INDEX_NAME); info.size=len(raw); info.mode=0o600
                    output.addfile(info,io.BytesIO(raw))
                guard.check(); _unchanged(C,req)
            writer.close()
            parts=[{'index':i,'name':p.name,'stagingPath':str(p),'hashes':H.hashes(p),'status':'STAGED'}
                   for i,p in enumerate(writer.files,1)]
            sidecar=directory/(KIND+'-'+BATCH_ID+'-restore.json'); sidecar.write_bytes(raw); sidecar.chmod(0o600)
            parts.append({'index':len(parts)+1,'name':sidecar.name,'stagingPath':str(sidecar),
                          'hashes':H.hashes(sidecar),'status':'STAGED','sidecar':True})
            require(sum(part['hashes']['size']for part in parts) <= MAX_BYTES, 'Full bundle exceeds 500MiB')
            m.update(status='STAGED',parts=parts,stageDirectory=str(directory),restoreIndex=index,
                     restoreIndexSha256=hashlib.sha256(raw).hexdigest(),stagedAt=C.NOW().isoformat(),resources=resources)
            save(C,folder/'manifest.json',m)
            return {'status':'STAGED','parts':parts}
        except BaseException:
            writer.close(); shutil.rmtree(directory); raise


def _part(m, index):
    rows=[p for p in m['parts']if p['index']==index]
    require(len(rows)==1,'Unknown history part'); return rows[0]


def _stage_path(C,m,part):
    H=helper(C); directory=Path(m['stageDirectory']); p=Path(part['stagingPath'])
    require(directory.parent==RAM_ROOT and directory.name.startswith('fls-terminal-history-')
            and directory.resolve()==directory and directory.stat().st_uid==os.geteuid()
            and stat.S_IMODE(directory.stat().st_mode)==0o700 and p.parent==directory
            and p.name==part['name'] and p.resolve()==p and H.hashes(p)==part['hashes'], 'RAM stage changed')
    return p


def begin_upload(C,index):
    req,_=request(C); _unchanged(C,req); m=_manifest(C); part=_part(m,index)
    require(not part.get('uploadAttemptAt') and not part.get('remote_id'),'Upload attempted; known-ID reconciliation only')
    p=_stage_path(C,m,part); part.update(status='UPLOAD_ATTEMPTED',uploadAttemptAt=C.NOW().isoformat())
    save(C,paths(C)/'manifest.json',m)
    return {'file_uri':str(p),'file_name':part['name'],'mime_type':'application/json'if part.get('sidecar')else'application/octet-stream',
            'parent_folder_id':m['folderId']}


def record_upload(C,index,response):
    m=_manifest(C); part=_part(m,index); H=helper(C); remote=response.get('id')
    require(part.get('uploadAttemptAt') and response.get('success')is True
            and isinstance(remote,str)and re.fullmatch(r'[A-Za-z0-9_-]{10,200}',remote)
            and response.get('title',response.get('name'))==part['name']
            and response.get('parent_id',response.get('parent_folder_id'))==H.FOLDER_ID
            and part.get('remote_id')in(None,remote),'Actual successful upload identity required')
    # Preserve the actual response including benign provider query parameters.
    from urllib.parse import urlsplit
    u=urlsplit(response.get('url',''))
    require(u.scheme=='https'and u.netloc=='drive.google.com'and u.path=='/file/d/'+remote+'/view'
            and not u.fragment,'Unexpected actual upload URL')
    part.update(status='UPLOADED',remote_id=remote,remote_url='https://drive.google.com/file/d/'+remote+'/view',
                actualUploadResponse=copy.deepcopy(response),uploadedAt=C.NOW().isoformat())
    save(C,paths(C)/'manifest.json',m); return {'status':'UPLOADED','remote_id':remote}


def verify_part(C,index,payload,*,chunks=None):
    m=_manifest(C); part=_part(m,index); H=helper(C)
    require(part.get('remote_id')and part.get('uploadAttemptAt'),'Durable actual upload ID required')
    H.check_metadata(payload['metadata'],part); fetched=payload['fetch']
    require(fetched.get('id')==part['remote_id']and fetched.get('parent_ids')==[H.FOLDER_ID]
            and int(fetched.get('file_size_bytes',-1))==part['hashes']['size'],'Fetched identity differs')
    url=fetched.get('file_uri',{}).get('download_url'); require(isinstance(url,str),'Readback reference required')
    measured=H.digest((chunks or H.streamed_chunks)(url,part['hashes']['size']))
    require(measured==part['hashes'],'Full remote byte readback differs')
    at=C.NOW().isoformat(); metadata=payload['metadata']
    part.update(status='VERIFIED',verifiedAt=at,verification={'kind':'private_complete_streamed_sha256_md5',
        'checkedAt':at,'remoteId':part['remote_id'],'owner':H.OWNER,'folderId':H.FOLDER_ID,'hashes':measured,
        'metadata':{k:metadata[k]for k in ('id','title','name','size','parent_ids','permissions','shared','source_visibility_status','md5Checksum')if k in metadata},
        'fetchIdentity':{k:fetched.get(k)for k in ('id','parent_ids','file_size_bytes')}})
    save(C,paths(C)/'manifest.json',m); return {'status':'VERIFIED','remote_id':part['remote_id']}


def backup_proof(C,m,*,fresh=True):
    H=helper(C)
    require(2<=len(m.get('parts',[]))<=7 and m['parts'][-1].get('sidecar')is True,'Complete parts and sidecar required')
    for part in m['parts']:
        v=part.get('verification',{}); fetched=v.get('fetchIdentity',{})
        require(part.get('status')=='VERIFIED'and part.get('remote_id')and v.get('kind')=='private_complete_streamed_sha256_md5'
                and v.get('checkedAt')==part.get('verifiedAt')and v.get('remoteId')==part['remote_id']
                and v.get('owner')==H.OWNER and v.get('folderId')==H.FOLDER_ID and v.get('hashes')==part['hashes'],
                'Complete private measured readback required')
        H.check_metadata(v['metadata'],part)
        require(fetched=={'id':part['remote_id'],'parent_ids':[H.FOLDER_ID],'file_size_bytes':part['hashes']['size']},
                'Recorded fetch identity differs')
        age=(C.NOW()-datetime.fromisoformat(part['verifiedAt'])).total_seconds()
        require(not fresh or 0<=age<=FRESH_SECONDS,'Fresh complete private readback required')


def restore_test(C):
    m=_manifest(C); backup_proof(C,m); H=helper(C)
    W=C.module('fls_terminal_history_reader',C.ROOT/'scripts/private_working_history.py')
    stages=[_stage_path(C,m,p)for p in m['parts']if not p.get('sidecar')]
    sidecar=_stage_path(C,m,m['parts'][-1]); raw=sidecar.read_bytes()
    require(hashlib.sha256(raw).hexdigest()==m['restoreIndexSha256']and json.loads(raw)==m['restoreIndex'], 'Restore sidecar changed')
    require(shutil.disk_usage(RAM_ROOT).free>=max(r['hashes']['size']for r in m['files'])+RAM_RESERVE,'RAM restore reserve unavailable')
    destination=Path(tempfile.mkdtemp(prefix='fls-terminal-restore-',dir=RAM_ROOT)); destination.chmod(0o700)
    expected={r['path']:r for r in m['files']}; seen=set(); restored=[]; reader=W._PartsReader(stages)
    try:
        with tarfile.open(mode='r|',fileobj=reader)as archive:
            for member in archive:
                require(member.name not in seen and member.isfile()and not member.issym()and not member.islnk()
                        and(member.name in expected or member.name==INDEX_NAME),'Unexpected, duplicate or linked TAR member')
                seen.add(member.name); source=archive.extractfile(member); require(source is not None,'Missing member payload')
                if member.name==INDEX_NAME:
                    data=source.read(2*1024**2+1)
                    require(len(data)==member.size and data==raw,'TAR restore index differs'); continue
                row=expected[member.name]; require(member.size==row['hashes']['size'],'Restored member size differs')
                target=H.safe_member(destination,member.name);target.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
                fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
                with os.fdopen(fd,'wb')as output:
                    remaining=member.size
                    while remaining:
                        chunk=source.read(min(1024**2,remaining));require(chunk,'Truncated member');output.write(chunk);remaining-=len(chunk)
                hashes=H.hashes(target);require(hashes==row['hashes'],'Restored SHA256/MD5 differs')
                restored.append({'path':row['path'],'hashes':hashes});target.unlink()
        require(seen==set(expected)|{INDEX_NAME},'Missing sealed member')
        m.update(status='BACKUP_VERIFIED',restoreProof={'status':'PASS','method':'full_RAM_member_restoration_and_SHA256_MD5',
            'checkedAt':C.NOW().isoformat(),'files':sorted(restored,key=lambda r:r['path']),
            'restoreIndexSha256':m['restoreIndexSha256'],'remotePartHashes':[p['hashes']for p in m['parts']]})
        save(C,paths(C)/'manifest.json',m);return {'status':'BACKUP_VERIFIED','restoredMembers':len(restored)}
    finally:reader.close();shutil.rmtree(destination)


def restored_proof(C,m):
    backup_proof(C,m); p=m.get('restoreProof',{})
    require(p.get('status')=='PASS'and p.get('method')=='full_RAM_member_restoration_and_SHA256_MD5'
            and p.get('files')==sorted([{'path':r['path'],'hashes':r['hashes']}for r in m['files']],key=lambda r:r['path'])
            and p.get('restoreIndexSha256')==m.get('restoreIndexSha256')
            and hashlib.sha256(canonical(m['restoreIndex'])).hexdigest()==m['restoreIndexSha256']
            and p.get('remotePartHashes')==[part['hashes']for part in m['parts']]
            and 0<=(C.NOW()-datetime.fromisoformat(p['checkedAt'])).total_seconds()<=FRESH_SECONDS,
            'Fresh full RAM restoration proof required')


def apply_offload(C,*,archive_lock_held=False):
    H=helper(C); folder=paths(C)
    with H.canonical_idle_guards(archive_lock_held=archive_lock_held):
        req,digest=request(C);m=_manifest(C);restored_proof(C,m);_unchanged(C,req,manifest=m)
        require(not(folder/'offload-receipt.json').exists(),'Offload already completed')
        identity={k:m[k]for k in ('kind','batchId','requestSha256','owner','folderId','restoreIndex','restoreIndexSha256','restoreProof','parts')}
        identity['parts']=[{k:p[k]for k in ('index','name','hashes','remote_id','remote_url','verifiedAt','verification')}|{'sidecar':p.get('sidecar',False)}for p in m['parts']]
        identity_sha=hashlib.sha256(canonical(identity)).hexdigest()
        pointer={'kind':KIND,'status':'VERIFIED_PRIVATE_WORKING_BACKUP_ONLY','manifestPath':str(folder/'manifest.json'),
                 'backupIdentitySha256':identity_sha,'backup':identity,'publicationApprovalClaimed':False,
                 'restore':'Concatenate data TAR parts in index order; verify full part hashes and restore-index member size/SHA256/MD5. Restore only absent exact paths beneath the recorded runs root.'}
        pointer_path=folder/'RESTORE-LOCATOR.json'
        if pointer_path.exists():require(private_json(C,pointer_path)[0]==pointer,'Existing restore locator differs')
        else:save(C,pointer_path,pointer,exclusive=True)
        pending=[r for r in m['files']if not r.get('offloadedAt')and _member(C,r['path']).exists()]
        before=shutil.disk_usage(C.WORK).free
        with H.guarded_files(_member(C,r['path'])for r in pending)as guard:
            guard.check();restored_proof(C,m);_unchanged(C,req,manifest=m)
            m.update(status='OFFLOADING',backupIdentitySha256=identity_sha,freeBeforeBytes=m.get('freeBeforeBytes',before))
            save(C,folder/'manifest.json',m)
            for row in m['files']:
                p=_member(C,row['path'])
                if row.get('offloadedAt'):require(not p.exists(),'Offloaded member unexpectedly restored');continue
                if not p.exists():require(row.get('offloadStartedAt'),'Unreserved missing original');row['recoveredAbsentAfterDurableStart']=True
                else:
                    guard.check(p);require(H.signature(p)==row['signature']and H.hashes(p)==row['hashes'],'Member changed before unlink')
                    row['offloadStartedAt']=C.NOW().isoformat();save(C,folder/'manifest.json',m)
                    guard.check(p);p.unlink();fd=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY)
                    try:os.fsync(fd)
                    finally:os.close(fd)
                row['offloadedAt']=C.NOW().isoformat();save(C,folder/'manifest.json',m)
            guard.check()
        _unchanged(C,req,manifest=m);m.update(status='OFFLOADED',finishedAt=C.NOW().isoformat())
        save(C,folder/'manifest.json',m)
        receipt={'schemaVersion':1,'kind':KIND,'status':'VERIFIED_PRIVATE_HISTORY_OFFLOADED','batchId':BATCH_ID,
                 'manifestPath':str(folder/'manifest.json'),'requestSha256':digest,'backupIdentitySha256':identity_sha,
                 'restorePointerPath':str(pointer_path),'restorePointerSha256':C.sha(pointer_path),'finishedAt':m['finishedAt'],
                 'files':[{'path':str(_member(C,r['path'])),'backupMember':r['path'],'sha256':r['hashes']['sha256'],
                           'bytes':r['hashes']['size'],'allocatedBytes':r['allocatedBytes']}for r in m['files']],
                 'releasedAllocatedBytes':sum(r['allocatedBytes']for r in m['files']),
                 'actualFreeBeforeBytes':before,'actualFreeAfterBytes':shutil.disk_usage(C.WORK).free,
                 'publicationApprovalClaimed':False,'sourceLibraryClaimed':False,'socialApiMutations':0}
        save(C,folder/'offload-receipt.json',receipt,exclusive=True)
        # Exact owned fully verified RAM stage only; optional cleanup cannot replay uploads.
        try:
            for part in m['parts']:_stage_path(C,m,part).unlink()
            Path(m['stageDirectory']).rmdir()
        except(OSError,ValueError):pass
        return {'status':'PRIVATE_TERMINAL_HISTORY_OFFLOADED','releasedLocalBytes':receipt['releasedAllocatedBytes'],
                'receiptPath':str(folder/'offload-receipt.json'),'receiptSha256':C.sha(folder/'offload-receipt.json')}


def coordinator(C,c,*,archive_lock_held=False):
    folder=paths(C)
    if not(folder/'request.json').exists()or(folder/'offload-receipt.json').exists():return None
    require(archive_lock_held,'Existing archive coordinator required')
    historical,_=request(C,historical=True)
    if C.NOW()>=datetime.fromisoformat(historical['expiresAt']):return None
    H=helper(C);resume=False
    with H.canonical_idle_guards(archive_lock_held=True):
        req,digest=request(C)
        if(folder/'manifest.json').exists():
            m=_manifest(C)
            if m.get('workerStartedAt'):
                if m.get('status')in{'BACKUP_VERIFIED','OFFLOADING','OFFLOADED'}:resume=True
                else:return None
        else:m={'kind':KIND,'batchId':BATCH_ID,'status':'RESERVED','requestSha256':digest,'owner':H.OWNER,
                'folderId':H.FOLDER_ID,'files':copy.deepcopy(req['snapshot']['files']),'parts':[]}
        _unchanged(C,req,manifest=m)
        if not resume:m['workerStartedAt']=C.NOW().isoformat();save(C,folder/'manifest.json',m)
    if resume:return apply_offload(C,archive_lock_held=True)
    prompt=(C.ROOT/'storage/terminal-run-history-worker-prompt.md').read_text()+'\n\nEXACT CONTEXT:\n'+json.dumps({
        'kind':KIND,'batchId':BATCH_ID,'helperPath':str(Path(__file__)),'manifestPath':str(folder/'manifest.json'),
        'canonicalArchiveLockHeld':True,'maximumNewWorkers':1,'maximumBytes':MAX_BYTES,
        'workerMinutes':WORKER_MINUTES,'projectPath':str(C.ROOT/'runs')},indent=2)
    scratch=Path(tempfile.mkdtemp(prefix='fls-terminal-history-worker-',dir=RAM_ROOT));scratch.chmod(0o700)
    log=scratch/'worker.log';result_path=scratch/'worker-result.json'
    fd=os.open(log,os.O_RDWR|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600);os.close(fd)
    # Preserve the native worker transcript byte-for-byte. Existing cgroup and
    # timeout bounds remain authoritative; an oversized transcript is a truthful
    # hold after return, never truncation, rotation or another upload attempt.
    try:
        result=C.worker(prompt,result_path,log,c['model'],'high',WORKER_MINUTES,
                        C.ROOT/'storage/private-working-history-worker-output.schema.json')
        require(log.stat().st_size<=LOG_LIMIT,'Native worker transcript exceeds reviewed RAM allowance')
        require(request(C)==(req,digest),'Worker changed protected request');m=_manifest(C)
        require(result.get('status')=='verified'and result.get('manifestPath')==str(folder/'manifest.json')
                and result.get('projectPath')==str(C.ROOT/'runs')and result.get('verifiedParts')==len(m['parts'])
                and set(result.get('remoteIds',[]))=={p['remote_id']for p in m['parts']}
                and result.get('releasedLocalBytes')==0,'Worker did not complete exact backup')
        restored_proof(C,m)
        save(C,folder/'worker-result.json',{'status':'verified','manifestPath':str(folder/'manifest.json'),
            'remoteIds':[p['remote_id']for p in m['parts']],'verifiedParts':len(m['parts']),
            'releasedLocalBytes':0,'reason':'Full private remote readback and full RAM restoration verified'})
        return apply_offload(C,archive_lock_held=True)
    except Exception as error:
        return {'status':'PRIVATE_TERMINAL_HISTORY_HELD','reason':type(error).__name__,'releasedLocalBytes':0,
                'manifestPath':str(folder/'manifest.json')}
    finally:
        # Unconfirmed transport data stay only in this private RAM scratch.
        # Retaining it is deliberate for known-ID reconciliation; no replay.
        pass


def main():
    import control as C
    import argparse,fcntl
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['stage','status','begin-upload','record-upload','verify','restore-test'])
    parser.add_argument('--part',type=int);parser.add_argument('--archive-lock-held',action='store_true')
    args=parser.parse_args();os.umask(0o077)
    for key in('HTTP_PROXY','HTTPS_PROXY','http_proxy','https_proxy','ALL_PROXY','all_proxy','NO_PROXY','no_proxy'):
        os.environ.pop(key,None)
    folder=paths(C);folder.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd=os.open(folder/'transport.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'a+')as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.command=='stage':result=stage(C,archive_lock_held=args.archive_lock_held)
        elif args.command=='status':
            m=_manifest(C);result={k:m.get(k)for k in('kind','status','batchId','parts')};result['restoreProofStatus']=m.get('restoreProof',{}).get('status')
        elif args.command=='begin-upload':result=begin_upload(C,args.part)
        elif args.command=='record-upload':result=record_upload(C,args.part,helper(C).read_payload())
        elif args.command=='verify':result=verify_part(C,args.part,helper(C).read_payload())
        else:result=restore_test(C)
        print(json.dumps(result))


if __name__=='__main__':
    try:main()
    except Exception as error:
        print(json.dumps({'status':'HELD','errorType':type(error).__name__,'localOriginalsUntouchedByTransport':True}));sys.exit(1)
