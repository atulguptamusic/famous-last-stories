"""Private cold backup of exact old BLOCKED-project output and QA media.

This is not a publication archive or a source-library entry. It never edits a
run, producer/reviewer result, publication receipt, project or accepted helper.
Only the existing archive coordinator, holding an audited idle window, may reserve a worker and remove the
exact historical .log/media members after complete private remote byte proof
and a full RAM restoration test. Unknown uploads remain held without replay.
"""
from contextlib import ExitStack, contextmanager
import fcntl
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

KIND = 'owner_private_blocked_project_media_v2'
BATCH_ID = 'blocked-output-through-20261018-01'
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
INDEX_NAME = 'BLOCKED-PROJECT-MEDIA-RESTORE.json'
ORIGIN_V1_SHA = 'ced010066a3bcf0b28b99f819ce016150dd68d0b8be22cce3cf6029f24676289'
INVENTORY_SHA = 'b3ec823d9ea11b1a1f10a10e12cabef2fe49191e9797fa09775e8fd2e1cd9dda'
SELECTED = {'remotion-auto-paul-simon-grammy-stevie-thanks-20261012T201503Z/output/reel.mp4': {'runId': '20261012T201503Z', 'sha256': '73571545c23ec224f79ccb2b0dca2969eb8bafc8cb3cbec264e9cc3d0573146a', 'md5': 'd07789a6c447e43be8987471400533ff', 'size': 42717994}, 'remotion-auto-paul-simon-colbert-whistle-20261011T205325Z/output/reel-before-final-visual-repair.mp4': {'runId': '20261011T205325Z', 'sha256': '7b630ae2593cc35f54a6ad78b3a6c6d66d48787b33390f88798cd5fc4f2c4c0a', 'md5': '8ac54e29f14e601f1bd432ffc4269d54', 'size': 39853223}, 'remotion-auto-paul-simon-colbert-whistle-20261011T205325Z/output/reel.mp4': {'runId': '20261011T205325Z', 'sha256': '31e0de350ed95d7e48b1eb61dad785bbcccfed8051eb1a9536e64c061ba4c4eb', 'md5': '7e0c0086569bf64eef50e2360299c3ac', 'size': 39540325}, 'remotion-auto-beatles-penny-lane-instrument-service-20261014T112746Z/qa/history/audio-opening-preface/reel.mp4': {'runId': '20261014T112746Z', 'sha256': '2c1d2c32403c020bb4101f806aa1d9bad771b45f7d01e1fab8467bf828cdab4e', 'md5': 'ac1680378e9cc196c3d2cc370815cc14', 'size': 31290770}, 'remotion-auto-beatles-penny-lane-instrument-service-20261014T112746Z/qa/history/repair-native-onset-20261014T1320Z/output/reel.mp4': {'runId': '20261014T112746Z', 'sha256': 'fceba6a396b8c514afa39c008b0f0f48d414247751a3d687b9053b7ed19fa5cc', 'md5': '6f8cba76308b814d7ec3f6698ecbffa7', 'size': 31290098}, 'remotion-auto-harris-two-finger-gallop-20261004T103000Z/output/reel-before-ending-repair.mp4': {'runId': '20261004T103000Z', 'sha256': 'a1cb017500e2ed07fc1af4db0159282537697b0d50c38dde9ac9384133c45eee', 'md5': '75032364f2509d7350ab0f5c021b9972', 'size': 30174346}, 'remotion-auto-harris-two-finger-gallop-20261004T103000Z/output/reel.mp4': {'runId': '20261004T103000Z', 'sha256': '0844b5215709e3d18fa438dab0059c1f22995e80dd2405d91a87311f3008e81d', 'md5': '725a75d4ca535385e26b1385c1829255', 'size': 28555935}, 'remotion-auto-paul-simon-fifty-ways-drum-opening-20261012T155536Z/output/reel.mp4': {'runId': '20261012T155536Z', 'sha256': '9ceac85b824deff360e7b640636e6c8c8d64ac148aaa8964f649f8a0e9abcd14', 'md5': '536bff4e304a120603f17db5f61db9f2', 'size': 28191494}, 'remotion-auto-paul-simon-grammy-stevie-thanks-20261012T201503Z/output/reel-before-musical-repair.mp4': {'runId': '20261012T201503Z', 'sha256': 'e2bd0e61ade87774c3c15992280fcc3c62af2d82f5c22ec49b579e5d3a49e58f', 'md5': '09f8971632f81caa9d1a7bd86f18be7d', 'size': 27857489}, 'remotion-auto-paul-simon-grammy-stevie-thanks-20261012T201503Z/output/reel-before-onset-repair.mp4': {'runId': '20261012T201503Z', 'sha256': 'd9930f9dd5d5610adc78b947c58c8727bcc607f864ca53a0841e91c06230de82', 'md5': '5f073cfad08ae02bfb3f3acf431b6101', 'size': 27850313}, 'remotion-auto-beatles-penny-lane-instrument-service-20261014T112746Z/output/reel.mp4': {'runId': '20261014T112746Z', 'sha256': '53aa376513cefd8c7ca7a147f8f385a402468672c6d68856ceaf587e3a7576c5', 'md5': 'fb11fbab9f99fa3844077290161a0b92', 'size': 27519272}, 'remotion-auto-beatles-mother-white-staircase-20261014T163221Z/qa/history/before-native-face-follow/reel.mp4': {'runId': '20261014T163221Z', 'sha256': 'fcd48ea23a0cd3057a2d018592c126d8c658d1cde1cd2b9e3a0335d4fe2f56c8', 'md5': 'e891437c25a00d5763138c02d39a9567', 'size': 25649343}, 'remotion-auto-beatles-john-george-wind-mind-20261005T141029Z/output/reel.mp4': {'runId': '20261005T141029Z', 'sha256': '52059e08cfd775531bf7aac235e43646798f421237512607d3b550d3886c3949', 'md5': '2e5b5c9dc67c7824518dc708527a3ac3', 'size': 25301078}, 'remotion-auto-beatles-mother-white-staircase-20261014T163221Z/qa/history/review-held-before-repair/output/reel.mp4': {'runId': '20261014T163221Z', 'sha256': '98d6167329835b220a51a5058430a31c312ddf5061c6af5364f52bba078b4346', 'md5': 'd9504ebf03e27914c06087e64b342e36', 'size': 25239733}, 'remotion-auto-beatles-john-george-wind-mind-20261005T141029Z/output/reel-before-pacing-crop-repair.mp4': {'runId': '20261005T141029Z', 'sha256': '7b04c3d36a4e5033a267cf05496b28d3425db5819a22ef411f6b7ebf68e41f10', 'md5': 'ac3b33ffc3c7802aaf03b06ce2dac21c', 'size': 25147763}, 'remotion-auto-paul-simon-olodum-drumline-20261012T144507Z/output/reel.mp4': {'runId': '20261012T144507Z', 'sha256': 'b1498cb8f59fd33251cf14eb4c84adfc45fb2cb3a57a47bd84c01f50eb10d52f', 'md5': 'd5e5d4b9e909fe6be18310d4ef69a5cf', 'size': 24423371}, 'remotion-auto-paul-simon-olodum-drumline-20261012T144507Z/output/reel-initial-silence-hold.mp4': {'runId': '20261012T144507Z', 'sha256': 'bf6032022c9e7a8d1f1e50ecb8ec1036c33f6d7eb21362e449d7698dd136de87', 'md5': '8a92326aa398964204278c3c00c4d73a', 'size': 24421430}, 'remotion-auto-beatles-father-mckenzie-name-20261006T131331Z/output/reel.mp4': {'runId': '20261006T131331Z', 'sha256': '64b71629cdc1262f09263a2017f22fbd6bb19c9f332e25350653e308f483bec9', 'md5': 'a5d4f1fa3f4b52f88adbe89fcbc2795e', 'size': 14837577}}
RUN_PROJECTS = {'20261012T201503Z': '/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/remotion-auto-paul-simon-grammy-stevie-thanks-20261012T201503Z', '20261011T205325Z': '/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/remotion-auto-paul-simon-colbert-whistle-20261011T205325Z', '20261014T112746Z': '/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/remotion-auto-beatles-penny-lane-instrument-service-20261014T112746Z', '20261004T103000Z': '/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/remotion-auto-harris-two-finger-gallop-20261004T103000Z', '20261012T155536Z': '/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/remotion-auto-paul-simon-fifty-ways-drum-opening-20261012T155536Z', '20261014T163221Z': '/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/remotion-auto-beatles-mother-white-staircase-20261014T163221Z', '20261005T141029Z': '/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/remotion-auto-beatles-john-george-wind-mind-20261005T141029Z', '20261012T144507Z': '/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/remotion-auto-paul-simon-olodum-drumline-20261012T144507Z', '20261006T131331Z': '/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/remotion-auto-beatles-father-mckenzie-name-20261006T131331Z'}
TERMINAL = {'BLOCKED'}
MEDIA = {'.mp4', '.m4a', '.wav', '.png', '.jpg', '.jpeg', '.webp'}
EXCLUDE_PARTS = {'facebook-stories', 'publish', 'archive', 'source', 'sources', 'raw', 'staging', 'node_modules', '.git'}
HISTORICAL_DIRS = {'post-review-correction-preserved', 'manual-correction-preserved',
    'revolution-post-review-correction-preserved', 'rain-post-review-correction-preserved',
    'retained-generated-exports-20261016', 'review-correction-runtime', 'partial-repair-benchmark',
    'metadata-label-correction-history', 'technical-repair-history'}
OWNER_INSTRUCTION = 'yes do it man so vps has storage use files from there maybe do something'


def held_reason(C, error):
    formatter=getattr(C,'failure_text',None)
    detail=formatter(error,1500) if callable(formatter) else (str(error).strip() or type(error).__name__)[:1500]
    detail=re.sub(r'https?://[^\s\"\']+', '[URL omitted]', detail)
    detail=re.sub(r'(?i)(url:\s*)[^\s\"\']+', r'\1[URL omitted]', detail)
    return type(error).__name__+': '+detail[:1400]


def require(value, reason):
    if not value:
        raise ValueError(reason)


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':')) + '\n').encode()


def paths(C):
    return C.ROOT / 'state/private-blocked-project-media' / BATCH_ID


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
    require(C.sha(C.ROOT/'scripts/terminal_run_history_v1.py') == ORIGIN_V1_SHA and C.sha(C.ROOT/'state/blocked-cold-inventory-20261020/inventory.json') == INVENTORY_SHA, 'Frozen origin or exact read-only inventory changed')
    cfg, cfg_sha = private_json(C, C.ROOT/'config/settings.json', 32768)
    library, library_sha = private_json(C, C.ROOT/'storage/library-config.json', 32768)
    require(cfg.get('enabled') is True and library.get('authorized') is True and library.get('enabled') is True
            and library.get('user_instruction') == OWNER_INSTRUCTION
            and library.get('workspace') == str(C.WORK), 'Existing private Drive storage authorization required')
    return {'settingsSha256': cfg_sha, 'storageAuthoritySha256': library_sha,
            'helperSha256': C.sha(Path(__file__)), 'archiveHelperSha256': C.sha(C.ROOT/'storage/archive.py'),
            'controlSha256': C.sha(C.ROOT/'scripts/control.py'),
            'archiveCoordinatorSha256': C.sha(C.ROOT/'scripts/archive_runner.py'),
            'storyRouteHelperSha256': C.sha(C.ROOT/'scripts/archive_storage_continuity_v1.py'),
            'readerHelperSha256': C.sha(C.ROOT/'scripts/private_working_history.py'),
            'frozenPublishedHistoryV1Sha256': C.sha(C.ROOT/'scripts/terminal_run_history_v1.py'),
            'scopeInventorySha256': C.sha(C.ROOT/'state/blocked-cold-inventory-20261020/inventory.json'),
            'workerPromptSha256': C.sha(C.ROOT/'storage/blocked-project-media-v2-worker-prompt.md'),
            'workerSchemaSha256': C.sha(C.ROOT/'storage/private-working-history-worker-output.schema.json')}


def _run_binding(C, run_id):
    require(run_id in RUN_PROJECTS, 'Only exact nine selected old BLOCKED runs are eligible')
    directory = C.ROOT/'runs'/run_id
    run, run_sha = private_json(C, directory/'run.json')
    project = Path(RUN_PROJECTS[run_id])
    require(run.get('id') == run_id and run.get('status') == 'BLOCKED'
            and run.get('producerPhaseActive') is False and run.get('projectPath') == str(project)
            and project.parent == C.WORK and project.resolve() == project and project.is_dir(),
            'Exact old inactive BLOCKED project required')
    require(not any(run.get(k) for k in ('publishStartedAt','receipt','slot','ownerPublication','archive','facebookStory'))
            and not any('Reservation' in k and value for k,value in run.items())
            and not any(k.endswith('Requested') and value is True for k,value in run.items()),
            'Publication or retained repair reservation excludes old project')
    require(not (project/'publish').exists() and not (project/'publish').is_symlink(), 'Publication artifacts exclude old project')
    require(not any(r.get('id') == run_id or r.get('projectPath') == str(project) for r in C.publications()), 'Any publication reservation excludes old project')
    retained = C.ROOT/'state/retained-production-inputs.json'
    retained_value = C.read(retained)
    own_paths = {str(C.WORK/name) for name,row in SELECTED.items() if row['runId'] == run_id}
    require(not any(row.get('path') in own_paths for row in retained_value.get('sources',[])), 'Retained-production-input pin excludes media')
    return {'runId':run_id, 'runPath':str(directory/'run.json'), 'runSha256':run_sha,
            'projectPath':str(project), 'originalRunStatus':'BLOCKED',
            'publicationApprovalClaimed':False, 'sourceLibraryClaimed':False,
            'retainedProductionInputsSha256':C.sha(retained)}


def eligible_relative(relative):
    return isinstance(relative,str) and relative in SELECTED


def _member(C, relative):
    require(eligible_relative(relative), 'Only exact eighteen output/QA/history media members are eligible')
    path = C.WORK/relative
    require(path.resolve() == path and path.parent.resolve() == path.parent, 'Historical member is redirected')
    return path


def current_reference_guard(C):
    selected = {str(C.WORK/name) for name in SELECTED}
    roots = [C.ROOT/'requests']
    for run in C.runs():
        if run.get('status') in {'READY','PRODUCING','REVIEWING','PUBLISHING'} or run.get('producerPhaseActive') is True:
            if run.get('projectPath'):roots.append(Path(run['projectPath']))
    for root in roots:
        if not root.exists():continue
        for parent,dirs,names in os.walk(root,followlinks=False):
            dirs[:]=[name for name in dirs if name not in {'node_modules','.git','.cache','vendor-ytdlp'}]
            for name in names:
                path=Path(parent)/name
                if path.is_symlink() or path.suffix.lower() not in {'.json','.md','.py','.tsx','.ts','.txt','.yaml','.yml'}:continue
                before=path.lstat()
                if before.st_size>4*1024**2:continue
                raw=path.read_bytes();after=path.lstat()
                require((before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)==(after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns), 'Current request/input metadata changed during protection check')
                require(not any(name.encode() in raw for name in selected), 'Selected old media is referenced by a current request or retained project')
    # Every symlink consumer remains protected, even from another cold project.
    for root in C.WORK.iterdir():
        if not root.is_dir() or root.is_symlink() or not root.name.startswith('remotion-'):continue
        for parent,dirs,names in os.walk(root,followlinks=False):
            dirs[:]=[name for name in dirs if name not in {'node_modules','.git','.cache','vendor-ytdlp'}]
            for name in names+dirs:
                path=Path(parent)/name
                if path.is_symlink():require(str(path.resolve()) not in selected, 'Selected media has a protected symlink consumer')
    return True


def snapshot(C):
    H = helper(C); current_reference_guard(C)
    bindings = [_run_binding(C,rid) for rid in sorted(RUN_PROJECTS)]
    files = []
    for relative,expected in sorted(SELECTED.items()):
        path = _member(C,relative); info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid() and info.st_nlink == 1
                and not info.st_mode & 0o022, 'Only owned singly linked protected media is eligible')
        before = H.signature(path); hashes = H.hashes(path)
        require(before == H.signature(path) and hashes == {k:expected[k] for k in ('sha256','md5','size')}, 'Exact old media content or identity changed')
        files.append({'path':relative,'signature':before,'hashes':hashes,'allocatedBytes':info.st_blocks*512})
    require(len(files) == 18 and MIN_BATCH_BYTES <= sum(r['hashes']['size'] for r in files) <= MAX_BYTES-4*1024**2, 'Exact bounded eighteen-file batch required')
    return {'files':files,'runBindings':bindings,'bytes':sum(r['hashes']['size'] for r in files),
            'allocatedBytes':sum(r['allocatedBytes'] for r in files),'authority':_authority(C),
            'publicationApprovalClaimed':False,'sourceLibraryClaimed':False,
            'scope':'Exact eighteen old BLOCKED-project output/QA/history media; no sources/music/JSON'}


def prepare_request(C):
    # Read-only preparation may occur while the unrelated current reel is active.
    # No allocation is consumed until coordinator obtains all four idle locks.
    value = snapshot(C); current = C.NOW()
    return {'schemaVersion':1,'kind':KIND,'authorized':True,'batchId':BATCH_ID,
            'ownerInstruction':OWNER_INSTRUCTION,'requestedAt':current.isoformat(),
            'expiresAt':(current+timedelta(hours=6)).isoformat(),'snapshot':value,
            'maximumNewWorkers':1,'workerMinutes':WORKER_MINUTES,
            'allowPublication':False,'sourceLibraryClaimed':False}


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
    require({row['path'] for row in files} == set(SELECTED) and len(files) == len(SELECTED), 'Exact selected media set required')
    require(all(row['hashes'] == {key:SELECTED[row['path']][key] for key in ('sha256','md5','size')} for row in files), 'Selected media full hashes differ')
    bindings = req['snapshot']['runBindings']
    require(isinstance(bindings,list) and len(bindings) == len(RUN_PROJECTS)
            and {row['runId'] for row in bindings} == set(RUN_PROJECTS), 'Every exact old BLOCKED run binding is required')
    return req, digest


def _unchanged(C, req, *, manifest=None):
    current_reference_guard(C)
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
    remote_ids=[part['remote_id']for part in parts if part.get('remote_id')]
    require(len(remote_ids)==len(set(remote_ids)), 'One distinct actual Drive object per part required')
    if m.get('restoreIndex'):
        index=m['restoreIndex']
        require(index.get('kind')==KIND and index.get('batchId')==BATCH_ID and index.get('requestSha256')==digest
                and index.get('root')==str(C.WORK)and index.get('files')==req['snapshot']['files']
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


def stage_locked(C, window):
    H = helper(C); folder = paths(C)
    window.check()
    req, digest = request(C); m = _manifest(C)
    require(m.get('status') == 'RESERVED' and not m.get('parts'), 'Stage already attempted; no replay')
    _unchanged(C, req)
    require(shutil.disk_usage(RAM_ROOT).free >= req['snapshot']['bytes']+4*1024**2+RAM_RESERVE,
            'RAM-only stage reserve unavailable')
    available = next((int(line.split()[1])*1024 for line in Path('/proc/meminfo').read_text().splitlines()
                      if line.startswith('MemAvailable:')), 0)
    require(available >= req['snapshot']['bytes']+4*1024**2+RAM_RESERVE, 'Physical RAM reserve unavailable')
    resources=resource_check(req['snapshot']['bytes'])
    directory = Path(tempfile.mkdtemp(prefix='fls-blocked-media-', dir=RAM_ROOT)); directory.chmod(0o700)
    index = {'kind': KIND, 'batchId': BATCH_ID, 'requestSha256': digest,
             'root': str(C.WORK), 'files': req['snapshot']['files'],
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
    require(directory.parent==RAM_ROOT and directory.name.startswith('fls-blocked-media-')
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
    destination=Path(tempfile.mkdtemp(prefix='fls-blocked-restore-',dir=RAM_ROOT)); destination.chmod(0o700)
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


def apply_offload_locked(C, window):
    H=helper(C); folder=paths(C)
    window.check()
    req,digest=request(C);m=_manifest(C);restored_proof(C,m);_unchanged(C,req,manifest=m)
    require(not(folder/'offload-receipt.json').exists(),'Offload already completed')
    identity={k:m[k]for k in ('kind','batchId','requestSha256','owner','folderId','restoreIndex','restoreIndexSha256','restoreProof','parts')}
    identity['parts']=[{k:p[k]for k in ('index','name','hashes','remote_id','remote_url','verifiedAt','verification')}|{'sidecar':p.get('sidecar',False)}for p in m['parts']]
    identity_sha=hashlib.sha256(canonical(identity)).hexdigest()
    pointer={'kind':KIND,'status':'VERIFIED_PRIVATE_WORKING_BACKUP_ONLY','manifestPath':str(folder/'manifest.json'),
             'backupIdentitySha256':identity_sha,'backup':identity,'publicationApprovalClaimed':False,
             'restore':'Concatenate data TAR parts in index order; verify full part hashes and restore-index member size/SHA256/MD5. Restore only absent exact paths beneath the recorded workspace root.'}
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
    receipt={'schemaVersion':1,'kind':KIND,'status':'VERIFIED_PRIVATE_BLOCKED_MEDIA_OFFLOADED','batchId':BATCH_ID,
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
    return {'status':'PRIVATE_BLOCKED_MEDIA_OFFLOADED','releasedLocalBytes':receipt['releasedAllocatedBytes'],
            'receiptPath':str(folder/'offload-receipt.json'),'receiptSha256':C.sha(folder/'offload-receipt.json')}


class IdleBusy(ValueError):
    pass


_ACTIVE_WINDOWS = {}


def _lock_signature(path):
    require(path == path.resolve(), 'Canonical lock path is redirected')
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
            and info.st_nlink == 1 and not info.st_mode & 0o022, 'Canonical owned lock identity required')
    return {'device':info.st_dev,'inode':info.st_ino,'owner':info.st_uid}


def _flock_owners():
    owners = {}
    for line in Path('/proc/locks').read_text().splitlines():
        fields = line.split()
        if len(fields) < 8 or fields[1] != 'FLOCK' or fields[2:4] != ['ADVISORY','WRITE']:
            continue
        major, minor, inode = fields[5].split(':')
        key = (int(major,16),int(minor,16),int(inode))
        owners.setdefault(key,set()).add(int(fields[4]))
    return owners


def _check_lock_snapshot(C, proof):
    pid = proof.get('parentPid'); require(type(pid) is int and pid > 0, 'Actual parent PID required')
    require(proof.get('invocationId') == os.environ.get('INVOCATION_ID')
            and re.fullmatch(r'[a-f0-9]{32}',proof.get('invocationId','')), 'Existing archive invocation differs')
    signatures = proof.get('locks')
    require(isinstance(signatures,dict) and set(signatures) == {'producer','publisher','archive','maintenance'}, 'All four canonical lock identities required')
    owners = _flock_owners()
    for name, expected in signatures.items():
        path = C.ROOT/'state'/(name+'.lock')
        current = _lock_signature(path)
        require(current == expected, 'Canonical lock inode changed')
        key = (os.major(current['device']),os.minor(current['device']),current['inode'])
        require(owners.get(key) == {pid}, 'Actual parent no longer owns every canonical flock')
    return True


class _Window:
    def __init__(self,C,proof):
        self.C=C;self.proof=proof;self.active=True
    def check(self):
        require(self.active and _ACTIVE_WINDOWS.get(id(self)) is self
                and self.proof['parentPid'] == os.getpid(), 'Only the actual parent-owned live window may offload')
        _check_lock_snapshot(self.C,self.proof)


@contextmanager
def canonical_window(C, *, archive_lock_held=False):
    require(archive_lock_held is True, 'Existing archive coordinator must own its lock')
    handles=[]; window=None
    try:
        # Borrow only the existing parent's archive flock; never claim or unlock it.
        archive=C.ROOT/'state/archive.lock'; signature=_lock_signature(archive)
        key=(os.major(signature['device']),os.minor(signature['device']),signature['inode'])
        require(_flock_owners().get(key) == {os.getpid()}, 'Actual parent does not own canonical archive flock')
        for name in ('producer','publisher','maintenance'):
            path=C.ROOT/'state'/(name+'.lock')
            fd=os.open(path,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
            handles.append(fd)
            try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError as error:raise IdleBusy('Canonical '+name+' lock is busy; no worker reserved') from error
        proof={'parentPid':os.getpid(),'invocationId':os.environ.get('INVOCATION_ID'),
               'locks':{name:_lock_signature(C.ROOT/'state'/(name+'.lock')) for name in ('producer','publisher','archive','maintenance')}}
        window=_Window(C,proof);_ACTIVE_WINDOWS[id(window)]=window;window.check()
        yield window
    finally:
        if window is not None:
            window.active=False;_ACTIVE_WINDOWS.pop(id(window),None)
        for fd in handles:
            os.close(fd)


def transport_guard(C):
    m=_manifest(C)
    _check_lock_snapshot(C,m.get('coordinatorWindow',{}))
    return True


def publication_priority_hold(C):
    pending=[]
    for run in C.runs():
        if not run.get('normalRoutePolicy'):continue
        if run.get('status') in {'READY','PRODUCING','REVIEWING','PUBLISHING'} or run.get('producerPhaseActive') is True:
            pending.append(run['id']);continue
        if run.get('status') in {'PUBLISHED_VERIFIED','PUBLISHED_VERIFIED_WITH_REGIONAL_RESTRICTIONS'}:
            path=C.ROOT/'runs'/run['id']/'facebook-stories/receipt.json'
            if not path.exists():pending.append(run['id']);continue
            story=C.read(path)
            if not (story.get('status')=='PUBLISHED_VERIFIED' and story.get('success') is True
                    and story.get('completeCoverage') is True and story.get('runId')==run['id']
                    and story.get('sha256')==run.get('videoSha256')):pending.append(run['id'])
    return sorted(set(pending))


def coordinator(C,c,*,archive_lock_held=False):
    folder=paths(C)
    if not(folder/'request.json').exists()or(folder/'offload-receipt.json').exists():return None
    require(archive_lock_held,'Existing archive coordinator required')
    priority=publication_priority_hold(C)
    if priority:return {'status':'PRIVATE_BLOCKED_MEDIA_DEFERRED','reason':'Current normal-route production/publication/Stories take priority','priorityRunIds':priority,'newWorkers':0,'releasedLocalBytes':0}
    historical,_=request(C,historical=True)
    if C.NOW()>=datetime.fromisoformat(historical['expiresAt']):return None
    try:
        with canonical_window(C,archive_lock_held=True)as window:
            priority=publication_priority_hold(C)
            if priority:return {'status':'PRIVATE_BLOCKED_MEDIA_DEFERRED','reason':'Current normal-route publication/Stories became ready before reservation','priorityRunIds':priority,'newWorkers':0,'releasedLocalBytes':0}
            req,digest=request(C); H=helper(C)
            if(folder/'manifest.json').exists():
                m=_manifest(C)
                if m.get('workerStartedAt'):
                    if m.get('status')in{'BACKUP_VERIFIED','OFFLOADING','OFFLOADED'}:
                        m.setdefault('coordinatorWindowHistory',[]).append(m.get('coordinatorWindow'))
                        m['coordinatorWindow']=window.proof;save(C,folder/'manifest.json',m)
                        return apply_offload_locked(C,window)
                    return {'status':'PRIVATE_BLOCKED_MEDIA_HELD','reason':'Existing one-worker reservation needs known-ID reconciliation; no worker/upload replay','releasedLocalBytes':0}
            else:
                m={'kind':KIND,'batchId':BATCH_ID,'status':'RESERVED','requestSha256':digest,
                   'owner':H.OWNER,'folderId':H.FOLDER_ID,'files':copy.deepcopy(req['snapshot']['files']),
                   'parts':[],'coordinatorWindow':window.proof}
                _unchanged(C,req);window.check();save(C,folder/'manifest.json',m)
            # The parent stages before reserving its sole model worker. All four
            # locks remain held through staging, transport, restore and offload.
            if m.get('status')=='RESERVED':stage_locked(C,window)
            m=_manifest(C);require(m.get('status')=='STAGED'and not m.get('workerStartedAt'),'Already staged/attempted state requires reconciliation')
            window.check();_unchanged(C,req)
            m['workerStartedAt']=C.NOW().isoformat();save(C,folder/'manifest.json',m)
            prompt=(C.ROOT/'storage/blocked-project-media-v2-worker-prompt.md').read_text()+'\n\nEXACT CONTEXT:\n'+json.dumps({
                'kind':KIND,'batchId':BATCH_ID,'helperPath':str(Path(__file__)),
                'manifestPath':str(folder/'manifest.json'),'actualStageStatus':'STAGED',
                'coordinatorWindow':window.proof,'maximumNewWorkers':1,'maximumBytes':MAX_BYTES,
                'workerMinutes':WORKER_MINUTES,'projectPath':str(C.WORK)},indent=2)
            scratch=Path(tempfile.mkdtemp(prefix='fls-blocked-media-worker-',dir=RAM_ROOT));scratch.chmod(0o700)
            log=scratch/'worker.log';result_path=scratch/'worker-result.json'
            fd=os.open(log,os.O_RDWR|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600);os.close(fd)
            m['workerLogPath']=str(log);m['workerResultPath']=str(result_path);m['workerScratchDirectory']=str(scratch)
            save(C,folder/'manifest.json',m)
            try:
                result=C.worker(prompt,result_path,log,c['model'],'high',WORKER_MINUTES,
                                C.ROOT/'storage/private-working-history-worker-output.schema.json')
                require(log.stat().st_size<=LOG_LIMIT,'Native worker transcript exceeds reviewed RAM allowance')
                window.check();require(request(C)==(req,digest),'Worker changed protected request');m=_manifest(C)
                require(result.get('status')=='verified'and result.get('manifestPath')==str(folder/'manifest.json')
                        and result.get('projectPath')==str(C.WORK)and result.get('verifiedParts')==len(m['parts'])
                        and set(result.get('remoteIds',[]))=={p['remote_id']for p in m['parts']}
                        and result.get('releasedLocalBytes')==0,'Worker did not complete exact private backup')
                restored_proof(C,m)
                save(C,folder/'worker-result.json',{'status':'verified','manifestPath':str(folder/'manifest.json'),
                    'remoteIds':[p['remote_id']for p in m['parts']],'verifiedParts':len(m['parts']),
                    'releasedLocalBytes':0,'reason':'Private full readback and RAM restoration verified under one parent idle window'})
                return apply_offload_locked(C,window)
            except Exception as error:
                return {'status':'PRIVATE_BLOCKED_MEDIA_HELD','reason':held_reason(C,error),
                        'releasedLocalBytes':0,'manifestPath':str(folder/'manifest.json')}
            # Native RAM stdout/result retained byte-for-byte for reconciliation;
            # never truncate, rotate or launch another worker after normal hold.
    except IdleBusy:
        return {'status':'PRIVATE_BLOCKED_MEDIA_DEFERRED','reason':'Canonical work is active; no worker reservation consumed','releasedLocalBytes':0}


def main():
    import control as C
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['status','begin-upload','record-upload','verify','restore-test'])
    parser.add_argument('--part',type=int)
    args=parser.parse_args();os.umask(0o077)
    for key in('HTTP_PROXY','HTTPS_PROXY','http_proxy','https_proxy','ALL_PROXY','all_proxy','NO_PROXY','no_proxy'):
        os.environ.pop(key,None)
    folder=paths(C);require(folder.is_dir(),'Existing parent-staged state required')
    fd=os.open(folder/'transport.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'a+')as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.command=='status':
            m=_manifest(C);result={k:m.get(k)for k in('kind','status','batchId','parts')};result['restoreProofStatus']=m.get('restoreProof',{}).get('status')
        else:
            transport_guard(C)
            if args.command=='begin-upload':result=begin_upload(C,args.part)
            elif args.command=='record-upload':result=record_upload(C,args.part,helper(C).read_payload())
            elif args.command=='verify':result=verify_part(C,args.part,helper(C).read_payload())
            else:result=restore_test(C)
        print(json.dumps(result))


if __name__=='__main__':
    try:main()
    except Exception as error:
        print(json.dumps({'status':'HELD','errorType':type(error).__name__,'reason':held_reason(None,error),'localOriginalsUntouchedByTransport':True}));sys.exit(1)
