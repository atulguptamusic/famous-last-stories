#!/usr/bin/env python3
"""Archive only published remotion-auto-* projects using the existing personal Drive connector.

No direct Drive credentials or private backend calls. Upload is delegated to the
documented Google Drive upload_file tool; this helper seals and verifies bytes.
All commands are explicit. Nothing runs on import, and no timer is installed.
"""
from __future__ import annotations
import argparse
import contextlib
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import html
import io
import json
import os
from pathlib import Path
import re
import resource
import shutil
import signal
import stat
import sys
import tarfile
import tempfile
import time
from urllib.parse import urlsplit

BASE = Path(__file__).resolve().parent
WORK = BASE.parent.parent
STATE = BASE / 'archives'
FOLDER_ID = '1Q05sGIemjKjl7dqtRrY2m7VE4WU0mqtv'
OWNER = 'atulguptamusic@gmail.com'
MIB = 1024**2
MAX_PROJECT_BYTES = 350 * MIB
ARCHIVE_BUDGET_RUN = '20261004T075112Z'
ARCHIVE_BUDGET_PROJECT = 'remotion-auto-paul-helter-unheard-challenge-20261004T075112Z'
ARCHIVE_BUDGET_FINAL_SHA = '2814ce529cc0438333bfd58c38cc5544f58c922f580053f6c88de22e09620ee2'
ARCHIVE_BUDGET_MAX_BYTES = 400 * MIB
ARCHIVE_BUDGET_PRIOR_FOLDER = 'archive-20261004T103500Z'
ARCHIVE_BUDGET_INSTRUCTION = 'check if posting is happening or not fix errors i need fast deployment'
ARCHIVE_BUDGET_STORAGE_INSTRUCTION = 'fix space issue properly make space continue automation try to post more im sleeping complete'
ARCHIVE_BUDGET_HOLD_REASON = 'archive.py prepare held because the project exceeds the 350 MiB archive budget. Publication checks passed; connected Drive owner and private destination folder were verified. No manifest was created, no uploads were attempted, and local originals remain intact.'
PART_BYTES = 90 * MIB  # Proven safe bound used by the existing personal archive workflow.
RAM_ROOT = Path('/dev/shm')
POLICY_PATH = BASE / 'policy.json'
EXCLUDED_DIRS = {'node_modules', '.git', '.secrets', '__pycache__', '.cache'}
TEXT_SUFFIXES = {'.py', '.js', '.ts', '.tsx', '.json', '.md', '.txt', '.sh', '.html', '.toml', '.yaml', '.yml', '.log'}
MEDIA_SUFFIXES = {'.mp4', '.mov', '.webm', '.mkv', '.m4a', '.mp3', '.wav', '.aac', '.flac', '.opus', '.png', '.jpg', '.jpeg', '.webp'}
POTENTIAL_SECRET = re.compile(rb'(?i)(?:access_token|refresh_token|client_secret)["\x27]?\s*[:=]\s*["\x27][A-Za-z0-9._~/-]{18,}|Bearer\s+[A-Za-z0-9._~-]{25,}|https?://[^\s/@]+:[^\s/@]+@')


def now(): return datetime.now(timezone.utc).isoformat()
def read(p): return json.loads(Path(p).read_text())
def read_payload():
    # Keep connector signed URLs out of terminal echo and local files.
    if not sys.stdin.isatty():return json.load(sys.stdin)
    import termios
    attributes=termios.tcgetattr(sys.stdin);quiet=attributes.copy();quiet[3]&=~termios.ECHO
    termios.tcsetattr(sys.stdin,termios.TCSANOW,quiet)
    print('Ready for one-line in-memory JSON.',file=sys.stderr,flush=True)
    try:return json.loads(sys.stdin.readline())
    finally:termios.tcsetattr(sys.stdin,termios.TCSANOW,attributes)

def save(p, data):
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp=p.with_name(p.name+'.tmp')
    fd=os.open(tmp, os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd,'w') as f:
        json.dump(data,f,indent=2,ensure_ascii=False);f.write('\n');f.flush();os.fsync(f.fileno())
    os.replace(tmp,p)


def signature(p):
    s=p.lstat()
    if not stat.S_ISREG(s.st_mode): raise ValueError('Expected regular file')
    return {k:getattr(s,'st_'+k)for k in ('dev','ino','size','mtime_ns','ctime_ns','mode','uid','nlink')}


def digest(chunks):
    sha,md5,size=hashlib.sha256(),hashlib.md5(),0
    for chunk in chunks:sha.update(chunk);md5.update(chunk);size+=len(chunk)
    return {'size':size,'sha256':sha.hexdigest(),'md5':md5.hexdigest()}


def hashes(p):
    with p.open('rb')as f:return digest(iter(lambda:f.read(MIB),b''))


def project_path(value):
    p=Path(value)
    if not p.is_absolute():p=WORK/p
    if p.parent!=WORK or not re.fullmatch(r'remotion-auto-[A-Za-z0-9-]+',p.name)or p.resolve()!=p or not p.is_dir():
        raise ValueError('Only new direct-child remotion-auto-* projects are eligible')
    return p


def safe_member(project,relative):
    p=project/relative
    if Path(relative).is_absolute()or '..'in Path(relative).parts or p.resolve()!=p:
        raise ValueError('Unsafe or symlinked member')
    return p


def delivery_asset(project,value):
    """Resolve release artifacts against their project, preserving archive guards."""
    if not isinstance(value,str)or not value.strip():
        raise ValueError('Final artifact path must be a nonempty string')
    path=Path(value)
    if path.is_absolute():
        try:path=path.relative_to(project)
        except ValueError as exc:
            raise ValueError('Final files must be local to this project')from exc
    return safe_member(project,path)


def publication(project, allow_offloaded=False):
    receipt=read(project/'publish/final-receipt.json')
    verify=read(project/'publish/verification.json')
    metadata=read(project/'publish/metadata-verification.json')
    delivery=read(project/'delivery.json')
    if not str(receipt.get('status','')).startswith('PUBLISHED_VERIFIED')or not verify.get('both_published')or metadata.get('status')!='PASS' or delivery.get('published')is not True:
        raise ValueError('Both platform publications must be verified')
    for key,host,prefix in [('facebook','www.facebook.com','/reel/'),('youtube','www.youtube.com','/shorts/')]:
        u=urlsplit(receipt.get(key,''))
        if u.scheme!='https'or u.netloc!=host or not u.path.startswith(prefix)or u.query or u.fragment:
            raise ValueError('Verified public platform URL missing')
    when=datetime.fromisoformat(receipt['verifiedAt'].replace('Z','+00:00'))
    if when.tzinfo is None:raise ValueError('Publication time must include timezone')
    video=delivery_asset(project,delivery['video']);cover=delivery_asset(project,delivery['cover'])
    if not allow_offloaded or video.exists():
        if video.resolve()!=video or hashes(video)['sha256']!=receipt['sha256']:raise ValueError('Published final hash mismatch')
    if cover.resolve()!=cover or not cover.is_file():raise ValueError('Selected cover missing')
    run_id=receipt.get('runId')
    run_path=BASE.parent/'runs'/str(run_id)/'run.json'
    if not run_id or not run_path.is_file()or Path(read(run_path).get('projectPath',''))!=project or not str(read(run_path).get('status','')).startswith('PUBLISHED_VERIFIED'):
        raise ValueError('Project not registered to an autopilot run')
    return {'receipt_sha256':hashes(project/'publish/final-receipt.json')['sha256'],
            'video_sha256':receipt['sha256'],'video':str(video.relative_to(project)),
            'cover':str(cover.relative_to(project)),'published_at':when.isoformat(),
            'facebook':receipt['facebook'],'youtube':receipt['youtube'],'run_id':run_id}


def collect_members(project):
    rows,excluded=[],[]
    for root,dirs,files in os.walk(project,followlinks=False):
        for name in list(dirs):
            p=Path(root)/name
            if name in EXCLUDED_DIRS or p.is_symlink():
                dirs.remove(name);excluded.append({'path':str(p.relative_to(project)),'reason':'dependency_cache_or_symlink'})
        for name in sorted(files):
            p=Path(root)/name;rel=str(p.relative_to(project))
            if p.is_symlink()or name.startswith('.env')or name in {'.npmrc','ARCHIVE.json'}or p.suffix.lower()in {'.pem','.key','.p12','.sqlite','.sqlite3','.db'}or re.search(r'(?i)(?:access|refresh)[-_]?token|credentials|password',name):
                excluded.append({'path':rel,'reason':'symlink_or_sensitive_state'});continue
            sig=signature(p)
            if p.suffix.lower()in TEXT_SUFFIXES and sig['size']<=8*MIB:
                if POTENTIAL_SECRET.search(p.read_bytes()):raise ValueError('Potential credential in project; archive held')
            if name.endswith('.log')or name.endswith('.pid'):
                excluded.append({'path':rel,'reason':'volatile_runtime_log_or_pid'});continue
            row={'path':rel,'signature':sig,'hashes':hashes(p)}
            if signature(p)!=sig:raise ValueError('Project changed while sealing')
            rows.append(row)
    rows.sort(key=lambda x:x['path'])
    return rows,excluded

def archive_inventory_sha256(files,excluded):
    return hashlib.sha256(json.dumps({'files':files,'excluded':excluded},sort_keys=True,separators=(',',':')).encode()).hexdigest()


def _private_budget_bytes(path,root):
    path=Path(path);root=Path(root)
    if not path.is_absolute() or path.resolve()!=path or not path.is_relative_to(root):raise ValueError('Unsafe archive budget evidence path')
    before=signature(path)
    if before['uid']!=os.geteuid() or before['nlink']!=1 or stat.S_IMODE(before['mode'])!=0o600 or not 0<before['size']<=8*MIB:raise ValueError('Archive budget evidence must be private, owned and singly linked')
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW),'rb')as handle:
        opened=os.fstat(handle.fileno())
        if (opened.st_dev,opened.st_ino)!=(before['dev'],before['ino']):raise ValueError('Archive budget evidence changed before reading')
        raw=handle.read(8*MIB+1)
    if len(raw)!=before['size'] or signature(path)!=before:raise ValueError('Archive budget evidence changed while reading')
    return raw


def project_archive_budget_authorization(project,files=None,excluded=None,*,run=None,pub=None):
    """One exact private owner exception; never widen production or other archives."""
    project=project_path(project)
    owner400_nov2={'remotion-auto-freddie-rewarding-v3-20261102T074101Z': '20261102T074101Z', 'remotion-auto-beatles-fresh-v3-20261102T100704Z': '20261102T100704Z'}
    if project.name in owner400_nov2:
        import importlib.util,types
        rid=owner400_nov2[project.name]
        path=BASE/('archive_backup_owner400_'+rid+'_v1.py')
        if not path.is_file():return None
        spec=importlib.util.spec_from_file_location('fls_owner400_nov2_'+rid+'_authorize',path)
        helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
        return helper.authorize(types.SimpleNamespace(**globals()),project,files,excluded,run=run,pub=pub)
    if project.name=='remotion-auto-beatles-mother-dance-20261026T083419Z':
        import importlib.util
        path=BASE/'archive_backup_owner700_20261026T083419Z_v1.py'
        spec=importlib.util.spec_from_file_location('fls_exact_owner700_083419',path)
        helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
        return helper.authorize(__import__('types').SimpleNamespace(**globals()),project,files,excluded,run=run,pub=pub)
    if project.name=='remotion-auto-prince-grammy-albums-v3-20261026T165902Z':
        import importlib.util,types
        path=BASE/'archive_backup_owner700_20261026T165902Z_v1.py'
        if not path.is_file():return None
        spec=importlib.util.spec_from_file_location('fls_exact_owner700_prince_165902_authorize',path)
        helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
        return helper.authorize(types.SimpleNamespace(**globals()),project,files,excluded,run=run,pub=pub)
    owner550={
        'remotion-auto-freddie-fresh-20261022T143906Z':'20261022T143906Z',
        'remotion-auto-beatles-rain-smile-20261023T191123Z':'20261023T191123Z',
        'remotion-auto-prince-fresh-20261023T010259Z':'20261023T010259Z',
    }
    if project.name in owner550:
        import importlib.util
        path=BASE/('archive_backup_owner550_'+owner550[project.name]+'_v2.py')
        if not path.is_file():return None
        spec=importlib.util.spec_from_file_location('fls_exact_owner550_'+owner550[project.name],path)
        helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
        return helper.authorize(__import__('types').SimpleNamespace(**globals()),project,files,excluded,run=run,pub=pub)
    if project.name=='remotion-auto-beatles-ringo-ring-science-20261020T080321Z':
        import importlib.util
        path=BASE/'archive_backup_budget_v1.py'
        if not path.is_file():return None
        spec=importlib.util.spec_from_file_location('fls_exact_archive_backup_budget_v1',path)
        helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
        return helper.authorize(__import__('types').SimpleNamespace(**globals()),project,files,excluded,run=run,pub=pub)
    if project.name!=ARCHIVE_BUDGET_PROJECT:return None
    request_path=BASE/'project-archive-budget-authorizations'/f'{ARCHIVE_BUDGET_RUN}.json'
    if not request_path.exists() and not request_path.is_symlink():return None
    raw=_private_budget_bytes(request_path,request_path.parent);request=json.loads(raw);request_sha=hashlib.sha256(raw).hexdigest()
    if (type(request.get('schemaVersion'))is not int or request['schemaVersion']!=1 or request.get('kind')!='owner_project_archive_budget' or request.get('authorized')is not True
            or request.get('runId')!=ARCHIVE_BUDGET_RUN or request.get('projectPath')!=str(project) or request.get('finalVideoSha256')!=ARCHIVE_BUDGET_FINAL_SHA
            or request.get('exactUserInstruction')!=ARCHIVE_BUDGET_INSTRUCTION or request.get('storageUserInstruction')!=ARCHIVE_BUDGET_STORAGE_INSTRUCTION):raise ValueError('Exact archive budget owner scope differs')
    maximum=request.get('maximumArchiveBytes')
    if type(maximum)is not int or not MAX_PROJECT_BYTES<maximum<=ARCHIVE_BUDGET_MAX_BYTES or request.get('partBytes')!=90*MIB or PART_BYTES!=90*MIB:raise ValueError('Archive exception exceeds its narrow budget or changes part size')
    if request.get('ownerEmail')!=OWNER or request.get('folderId')!=FOLDER_ID or type(request.get('maximumRetries'))is not int or request['maximumRetries']!=1 or request.get('allowNewFolder')is not False or request.get('allowSharing')is not False or request.get('productionBudgetException')is not False:raise ValueError('Archive budget cannot add destination, sharing or production authority')
    requested=datetime.fromisoformat(request['requestedAt'].replace('Z','+00:00'));expires=datetime.fromisoformat(request['expiresAt'].replace('Z','+00:00'));stamp=datetime.now(timezone.utc)
    if requested.tzinfo is None or expires.tzinfo is None or not requested<=stamp<expires<=requested+timedelta(hours=12):raise ValueError('Archive budget authorization is stale or invalid')
    root=BASE.parent;folder=root/'runs'/ARCHIVE_BUDGET_RUN;run_path=folder/'run.json'
    current=read(run_path);run=current if run is None else run
    if run!=current or run.get('id')!=ARCHIVE_BUDGET_RUN or run.get('projectPath')!=str(project) or not str(run.get('status','')).startswith('PUBLISHED_VERIFIED') or run.get('videoSha256')!=ARCHIVE_BUDGET_FINAL_SHA:raise ValueError('Exact published archive run differs')
    archive_dir=STATE/project.name
    if archive_dir.exists() or archive_dir.is_symlink():raise ValueError('Existing staged or uploaded archive requires reconciliation')
    audit_path=folder/'archive-budget-authorization-audit.json';marker=run.get('archive',{}).get('budgetAuthorization')
    if marker:
        audit_raw=_private_budget_bytes(audit_path,folder);audit=json.loads(audit_raw)
        if marker!={'auditPath':str(audit_path),'auditSha256':hashlib.sha256(audit_raw).hexdigest(),'requestPath':str(request_path),'requestSha256':request_sha} or audit.get('requestSha256')!=request_sha:raise ValueError('Archive budget reservation changed')
        original=audit['originalRun']
        immutable={k:v for k,v in run.items()if k not in {'archive','archiveHistory','updatedAt'}}
        expected={k:v for k,v in original.items()if k not in {'archive','archiveHistory','updatedAt'}}
        if immutable!=expected or run.get('archiveHistory')!=original.get('archiveHistory',[])+[original['archive']] or run['archive'].get('status')!='running' or run['archive'].get('mode')!='initial_archive':raise ValueError('Archive retry changed original published history')
        allowed_folder=audit['retryFolder']
        if not Path(allowed_folder).is_dir() or Path(allowed_folder).parent!=folder:raise ValueError('Canonical archive retry folder differs')
        original_sha=audit['originalRunSha256']
    else:
        if audit_path.exists() or audit_path.is_symlink():raise ValueError('Archive budget retry was already reserved or partly audited')
        original=run;original_sha=hashes(run_path)['sha256'];allowed_folder=None
    if request.get('runSha256')!=original_sha or hashlib.sha256((json.dumps(original,indent=2,ensure_ascii=False)+'\n').encode()).hexdigest()!=original_sha:raise ValueError('Original archive-held run changed')
    record=original.get('archive',{})
    if record.get('status')!='held' or record.get('mode')!='initial_archive' or record.get('reason')!=ARCHIVE_BUDGET_HOLD_REASON or record.get('manifestPath')!=str(manifest_path(project)):raise ValueError('Only the exact pre-upload budget hold may retry')
    prior=folder/ARCHIVE_BUDGET_PRIOR_FOLDER
    result_raw=_private_budget_bytes(prior/'result.json',prior);result=json.loads(result_raw)
    log_raw=_private_budget_bytes(prior/'worker.log',prior)
    if request.get('priorResultSha256')!=hashlib.sha256(result_raw).hexdigest() or request.get('priorWorkerLogSha256')!=hashlib.sha256(log_raw).hexdigest():raise ValueError('Original budget hold history changed')
    if result!={'status':'held','projectPath':str(project),'manifestPath':str(manifest_path(project)),'verifiedParts':0,'remoteIds':[],'releasedLocalBytes':0,'reason':ARCHIVE_BUDGET_HOLD_REASON}:raise ValueError('Prior archive transfer outcome is ambiguous')
    if any(p.is_symlink() or p.name!=ARCHIVE_BUDGET_PRIOR_FOLDER and str(p)!=allowed_folder for p in folder.glob('archive-*') if p.name!='archive-budget-authorization-audit.json'):raise ValueError('Another archive attempt requires reconciliation')
    if any(prior.glob('*')) and set(p.name for p in prior.iterdir())!={'result.json','worker.log'}:raise ValueError('Unknown prior archive transfer sidecar')
    if request.get('authorizationSha256')!=hashes(root/'config/authorization.json')['sha256'] or request.get('policySha256')!=hashes(POLICY_PATH)['sha256']:raise ValueError('Standing archive authority or cleanup policy changed')
    pub=publication(project) if pub is None else pub
    if pub['run_id']!=ARCHIVE_BUDGET_RUN or pub['video_sha256']!=ARCHIVE_BUDGET_FINAL_SHA:raise ValueError('Verified archive publication differs')
    if files is None:files,excluded=collect_members(project)
    if not isinstance(files,list) or not isinstance(excluded,list):raise ValueError('Missing exact archive inventory')
    for row in files:
        sig=row['signature']
        if sig['uid']!=os.geteuid() or sig['nlink']!=1 or sig['mode']&0o022:raise ValueError('Unsafe archive exception member ownership or aliases')
    by_path={row['path']:row for row in files}
    sources=read(project/'research/sources.json')['sources']
    if not sources:raise ValueError('Original archive sources missing')
    for source in sources:
        p=Path(source['file']);p=p if p.is_absolute()else project/p
        if p.resolve()!=p or not p.is_relative_to(project):raise ValueError('Archive exception sources must remain original local files')
        row=by_path.get(str(p.relative_to(project)))
        if not row or row['hashes']['sha256']!=source['sha256']:raise ValueError('Original archive source hash changed or excluded')
    total=sum(row['hashes']['size']for row in files)
    if not MAX_PROJECT_BYTES<total<=maximum or request.get('payloadBytes')!=total or request.get('fileCount')!=len(files) or request.get('inventorySha256')!=archive_inventory_sha256(files,excluded):raise ValueError('Archive exception inventory or byte budget changed')
    return {'requestPath':str(request_path),'requestSha256':request_sha,'maximumArchiveBytes':maximum,'payloadBytes':total,'inventorySha256':request['inventorySha256'],'originalRunSha256':original_sha,'runId':ARCHIVE_BUDGET_RUN,'finalVideoSha256':ARCHIVE_BUDGET_FINAL_SHA,'expiresAt':request['expiresAt']}


def reserve_project_archive_budget(project,run,retry_folder):
    """Exclusive immutable local reservation before the sole canonical retry."""
    project=project_path(project)
    owner400_nov2={'remotion-auto-freddie-rewarding-v3-20261102T074101Z': '20261102T074101Z', 'remotion-auto-beatles-fresh-v3-20261102T100704Z': '20261102T100704Z'}
    if project.name in owner400_nov2:
        import importlib.util,types
        rid=owner400_nov2[project.name]
        path=BASE/('archive_backup_owner400_'+rid+'_v1.py')
        if not path.is_file():return None
        spec=importlib.util.spec_from_file_location('fls_owner400_nov2_'+rid+'_reserve',path)
        helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
        return helper.reserve(types.SimpleNamespace(**globals()),project,run,retry_folder)
    if project.name=='remotion-auto-beatles-mother-dance-20261026T083419Z':
        import importlib.util
        path=BASE/'archive_backup_owner700_20261026T083419Z_v1.py'
        spec=importlib.util.spec_from_file_location('fls_exact_owner700_083419',path)
        helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
        return helper.reserve(__import__('types').SimpleNamespace(**globals()),project,run,retry_folder)
    if project.name=='remotion-auto-prince-grammy-albums-v3-20261026T165902Z':
        import importlib.util,types
        path=BASE/'archive_backup_owner700_20261026T165902Z_v1.py'
        if not path.is_file():return None
        spec=importlib.util.spec_from_file_location('fls_exact_owner700_prince_165902_reserve',path)
        helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
        return helper.reserve(types.SimpleNamespace(**globals()),project,run,retry_folder)
    owner550={
        'remotion-auto-freddie-fresh-20261022T143906Z':'20261022T143906Z',
        'remotion-auto-beatles-rain-smile-20261023T191123Z':'20261023T191123Z',
        'remotion-auto-prince-fresh-20261023T010259Z':'20261023T010259Z',
    }
    if project.name in owner550:
        import importlib.util
        path=BASE/('archive_backup_owner550_'+owner550[project.name]+'_v2.py')
        spec=importlib.util.spec_from_file_location('fls_exact_owner550_reserve_'+owner550[project.name],path)
        helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
        return helper.reserve(__import__('types').SimpleNamespace(**globals()),project,run,retry_folder)
    if project.name=='remotion-auto-beatles-ringo-ring-science-20261020T080321Z':
        import importlib.util
        spec=importlib.util.spec_from_file_location('fls_exact_archive_backup_budget_v1',BASE/'archive_backup_budget_v1.py')
        helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
        return helper.reserve(__import__('types').SimpleNamespace(**globals()),project,run,retry_folder)
    proof=project_archive_budget_authorization(project,run=run)
    if proof is None:raise ValueError('Private project archive budget authorization required')
    folder=BASE.parent/'runs'/ARCHIVE_BUDGET_RUN;retry_folder=Path(retry_folder)
    if retry_folder.resolve()!=retry_folder or retry_folder.parent!=folder or not re.fullmatch(r'archive-\d{8}T\d{6}Z',retry_folder.name) or retry_folder.exists():raise ValueError('Unsafe or existing archive retry folder')
    audit_path=folder/'archive-budget-authorization-audit.json'
    audit={'schemaVersion':1,'kind':'owner_project_archive_budget_reservation','createdAt':now(),'projectPath':str(project),'requestPath':proof['requestPath'],'requestSha256':proof['requestSha256'],'originalRun':run,'originalRunSha256':proof['originalRunSha256'],'retryFolder':str(retry_folder),'inventorySha256':proof['inventorySha256'],'maximumArchiveBytes':proof['maximumArchiveBytes'],'newProductionAttempts':0,'uploadsStarted':0,'localFilesRemoved':0}
    raw=(json.dumps(audit,indent=2,ensure_ascii=False)+'\n').encode()
    with os.fdopen(os.open(audit_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb')as handle:handle.write(raw);handle.flush();os.fsync(handle.fileno())
    return {'auditPath':str(audit_path),'auditSha256':hashlib.sha256(raw).hexdigest(),'requestPath':proof['requestPath'],'requestSha256':proof['requestSha256']}


def collect(project):
    rows,excluded=collect_members(project)
    if sum(row['hashes']['size']for row in rows)>MAX_PROJECT_BYTES:
        if project_archive_budget_authorization(project,rows,excluded) is None:raise ValueError('Project exceeds350MiB archive budget')
    return rows,excluded


class SplitWriter:
    def __init__(self,directory,prefix):self.directory=directory;self.prefix=prefix;self.files=[];self.f=None;self.n=0;self.used=0
    def write(self,data):
        original=len(data)
        while data:
            if self.f is None or self.used==PART_BYTES:
                if self.f:self.f.close()
                self.n+=1;self.used=0;p=self.directory/f'{self.prefix}.tar.part-{self.n:03d}'
                self.f=p.open('wb');self.files.append(p)
            chunk=data[:PART_BYTES-self.used];self.f.write(chunk);self.used+=len(chunk);data=data[len(chunk):]
        return original
    def flush(self):
        if self.f:self.f.flush()
    def close(self):
        if self.f:self.f.close();self.f=None


def manifest_path(project):return STATE/project.name/'manifest.json'

def expected_local(row):
    """Keep the immutable archive seal; accept only a separately audited ctime."""
    original=row.get('retained_local_update',row)
    current=row.get('ctime_reconciled_local')
    if current is None:return original
    before,after=original['signature'],current.get('signature',{})
    if (set(before)!=set(after) or any(before[k]!=after[k] for k in before if k!='ctime_ns')
            or current.get('hashes')!=original['hashes']
            or not isinstance(current.get('audit_path'),str)
            or not re.fullmatch(r'[a-f0-9]{64}',str(current.get('audit_sha256','')))):
        raise ValueError('Local ctime reconciliation differs from the immutable content seal')
    audit=Path(current['audit_path'])
    if (audit.resolve()!=audit or audit.parent.name!='ctime-reconciliations'
            or audit.parent.parent.parent!=STATE or not audit.is_file()):
        raise ValueError('Local ctime audit path is not owned archive evidence')
    value=audit.lstat()
    if (not stat.S_ISREG(value.st_mode) or value.st_uid!=os.geteuid() or value.st_nlink!=1
            or value.st_mode&0o022 or value.st_size>8*MIB):
        raise ValueError('Unsafe local ctime audit')
    raw=audit.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=current['audit_sha256']:
        raise ValueError('Local ctime audit changed')
    proof=json.loads(raw);matches=[item for item in proof.get('changes',[]) if item.get('path')==row['path']]
    if (proof.get('status')!='VERIFIED_CTIME_ONLY_RECONCILIATION' or len(matches)!=1
            or matches[0].get('after')!={'signature':after,'hashes':current['hashes']}
            or matches[0].get('before',{}).get('hashes')!=original['hashes']):
        raise ValueError('Local ctime override is not covered by its immutable audit')
    return current


def _verified_archive(m, *, fresh=False):
    if (m.get('status')!='verified' or m.get('folder_id')!=FOLDER_ID or m.get('owner')!=OWNER
            or not isinstance(m.get('parts'),list) or not m['parts']
            or not m['parts'][-1].get('manifest_sidecar')):
        raise ValueError('Complete private archive and restore manifest are required')
    stamp=datetime.now(timezone.utc)
    for part in m['parts']:
        if (part.get('status')!='verified' or not part.get('remote_id')
                or part.get('verification')!='Private identity and size; full streamed SHA256 and MD5 readback'):
            raise ValueError('Complete measured private archive readback is required')
        at=datetime.fromisoformat(part['verified_at'].replace('Z','+00:00'))
        if at.tzinfo is None or fresh and not 0<=(stamp-at).total_seconds()<=1800:
            raise ValueError('Fresh complete remote readback is required')


def ctime_reconciliation_plan(project, m=None, *, require_fresh=True):
    """Read-only exact drift proof; any content/identity/metadata drift holds."""
    project=project_path(project);m=m if m is not None else read(manifest_path(project))
    _verified_archive(m,fresh=require_fresh)
    if m.get('project')!=str(project) or publication(project,allow_offloaded=True)!=m['publication']:
        raise ValueError('Publication evidence changed')
    if not isinstance(m.get('files'),list) or not 1<=len(m['files'])<=4000:
        raise ValueError('Unbounded archive member set')
    changed=[];seen=set()
    for row in m['files']:
        if row['path'] in seen:raise ValueError('Duplicate archive member')
        seen.add(row['path']);p=safe_member(project,row['path'])
        if row.get('offloaded_at') and not p.exists():continue
        expected=expected_local(row);before=expected['signature'];actual=signature(p)
        if (actual['uid']!=os.geteuid() or set(actual)!=set(before)
                or any(actual[k]!=before[k] for k in before if k!='ctime_ns')):
            raise ValueError('Archived local identity or metadata changed beyond ctime')
        measured=hashes(p)
        if measured!=expected['hashes'] or signature(p)!=actual:
            raise ValueError('Archived local content changed')
        if actual!=before:
            changed.append({'path':row['path'],'before':{'signature':before,'hashes':expected['hashes']},
                            'after':{'signature':actual,'hashes':measured}})
    return {'status':'CTIME_ONLY_DRIFT' if changed else 'UNCHANGED',
            'projectPath':str(project),'changes':changed,'publication':m['publication']}


@contextlib.contextmanager
def canonical_idle_guards(*, archive_lock_held=False):
    """Independent idle locks; a coordinator may already own only archive."""
    with contextlib.ExitStack() as stack:
        for name in ('producer','publisher','archive','maintenance'):
            path=BASE.parent/'state'/(name+'.lock')
            path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            if path.resolve()!=path:raise ValueError('Canonical lock is symlinked')
            fd=os.open(path,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
            handle=stack.enter_context(os.fdopen(fd,'a+'))
            if name=='archive' and archive_lock_held:
                try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError:continue
                fcntl.flock(handle,fcntl.LOCK_UN)
                raise ValueError('The external archive coordinator lock is not held')
            try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError as error:raise ValueError('Canonical '+name+' lock is busy') from error
        yield


def _exclusive_bytes(path,raw):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
    with os.fdopen(fd,'wb') as handle:
        handle.write(raw);handle.flush();os.fsync(handle.fileno())


def reconcile_ctime(project, *, archive_lock_held=False):
    """Audit ctime-only drift after fresh backup proof; never deletes/uploads."""
    project=project_path(project);mp=manifest_path(project)
    with canonical_idle_guards(archive_lock_held=archive_lock_held):
        value=mp.lstat()
        if (mp.resolve()!=mp or not stat.S_ISREG(value.st_mode) or value.st_uid!=os.geteuid()
                or value.st_nlink!=1 or value.st_mode&0o022 or value.st_size>8*MIB):
            raise ValueError('Unsafe archive manifest')
        raw=mp.read_bytes();m=json.loads(raw)
        before=ctime_reconciliation_plan(project,m)
        if not before['changes']:return {'status':'UNCHANGED','projectPath':str(project),'changedFiles':0,'localBytesRemoved':0,'apiMutations':0}
        paths=[safe_member(project,row['path']) for row in m['files']
               if not (row.get('offloaded_at') and not safe_member(project,row['path']).exists())]
        # Metadata is leased here because reconciliation changes only the
        # separate archive manifest/audit, never a sealed project member.
        with guarded_files(paths) as guard:
            guard.check();proof=ctime_reconciliation_plan(project,m)
            if proof!=before or mp.read_bytes()!=raw:
                raise ValueError('Archive changed during ctime reconciliation')
            folder=mp.parent/'ctime-reconciliations'
            folder.mkdir(mode=0o700,exist_ok=True)
            if folder.resolve()!=folder or folder.stat().st_uid!=os.geteuid() or folder.stat().st_mode&0o022:
                raise ValueError('Unsafe reconciliation evidence directory')
            stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
            preserved=folder/(stamp+'-manifest-before.json');audit=folder/(stamp+'-audit.json')
            report={'schema_version':1,'status':'VERIFIED_CTIME_ONLY_RECONCILIATION',
                    'created_at':now(),'projectPath':str(project),'publication':m['publication'],
                    'prior_manifest_path':str(preserved),'prior_manifest_sha256':hashlib.sha256(raw).hexdigest(),
                    'changes':proof['changes'],'fresh_verified_parts':[{k:p[k] for k in ('index','remote_id','hashes','verified_at','verification')} for p in m['parts']],
                    'original_archive_content_changed':False,'api_mutations':0,'local_bytes_removed':0}
            audit_raw=(json.dumps(report,indent=2,ensure_ascii=False)+'\n').encode()
            guard.check();_exclusive_bytes(preserved,raw);_exclusive_bytes(audit,audit_raw)
            audit_sha=hashlib.sha256(audit_raw).hexdigest();by_path={x['path']:x for x in proof['changes']}
            for row in m['files']:
                if row['path'] in by_path:
                    row['ctime_reconciled_local']=dict(by_path[row['path']]['after'],audit_path=str(audit),audit_sha256=audit_sha)
            m.setdefault('ctime_reconciliation_history',[]).append({'audit_path':str(audit),'audit_sha256':audit_sha,
                'prior_manifest_path':str(preserved),'prior_manifest_sha256':report['prior_manifest_sha256'],'changed_files':len(proof['changes']),'at':report['created_at']})
            guard.check();unchanged(project,m,allow_removed=True)
            if mp.read_bytes()!=raw:raise ValueError('Archive manifest changed before reconciliation commit')
            guard.check();save(mp,m)
            return {'status':report['status'],'projectPath':str(project),'changedFiles':len(proof['changes']),
                    'auditPath':str(audit),'auditSha256':audit_sha,'localBytesRemoved':0,'apiMutations':0}


def unchanged(project,m,allow_removed=False):
    if publication(project,allow_offloaded=allow_removed)!=m['publication']:raise ValueError('Publication evidence changed')
    for row in m['files']:
        p=safe_member(project,row['path'])
        if row.get('offloaded_at')and allow_removed and not p.exists():continue
        expected=expected_local(row)
        if signature(p)!=expected['signature']or hashes(p)!=expected['hashes']:raise ValueError('Archived local input changed')


_LEASE_GUARD_ACTIVE = False


class _ReadLeaseGuard:
    def __init__(self):
        self.files = {}
        self.break_requested = False

    def on_break(self, signum, frame):
        # Never release a lease here: the caller must abort before its next mutation.
        self.break_requested = True

    def check(self, path=None):
        """Fail closed on requested/forced breaks, or a replaced candidate path."""
        if self.break_requested or signal.SIGIO in signal.sigpending():
            raise ValueError('Archive cleanup held: a writer requested a file lease break')
        for fd in self.files.values():
            try:
                held = fcntl.fcntl(fd, fcntl.F_GETLEASE)
            except OSError as exc:
                raise ValueError('Archive cleanup cannot verify its file leases') from exc
            # Linux reports the target state as soon as a break is requested,
            # even before its timeout forces an unlock.
            if held != fcntl.F_RDLCK:
                raise ValueError('Archive cleanup held: file lease no longer exclusive of writers')
        if path is not None:
            fd = self.files.get(Path(path))
            if fd is None:
                raise ValueError('Archive cleanup candidate is not guarded')
            original, current = os.fstat(fd), Path(path).lstat()
            if not stat.S_ISREG(current.st_mode) or (original.st_dev, original.st_ino) != (current.st_dev, current.st_ino):
                raise ValueError('Archive cleanup candidate was replaced')


@contextlib.contextmanager
def guarded_files(paths):
    """Hold Linux read leases on owned regular files until the guarded work ends.

    The kernel rejects an existing writer and reports new writer requests via
    SIGIO/F_GETLEASE. No process inventory, elevated access, or unguarded fallback
    is used. Call check() immediately before mutations. Use only cleanup media,
    never metadata that this process itself needs to rewrite while guarded.
    """
    global _LEASE_GUARD_ACTIVE
    if _LEASE_GUARD_ACTIVE:
        raise ValueError('Archive file lease guards cannot be nested')
    if not all(hasattr(fcntl, name) for name in ('F_SETLEASE', 'F_GETLEASE', 'F_SETOWN')):
        raise ValueError('Kernel file leases are unavailable; cleanup held')
    paths = list(dict.fromkeys(Path(p) for p in paths))
    # Retain simultaneous writer-excluding leases for complete archived projects.
    # Only this process's soft descriptor ceiling may rise, never the hard limit,
    # production concurrency/memory/disk budgets or the global service settings.
    original_limits = resource.getrlimit(resource.RLIMIT_NOFILE)
    soft, hard = original_limits
    required = len(paths) + max(64, len(os.listdir('/proc/self/fd')) + 32)
    if required > 4096 or (hard != resource.RLIM_INFINITY and required > hard):
        raise ValueError('Bounded archive descriptor envelope unavailable')
    raised = False
    guard = _ReadLeaseGuard()
    previous_handler = signal.signal(signal.SIGIO, guard.on_break)
    _LEASE_GUARD_ACTIVE = True
    try:
        if soft != resource.RLIM_INFINITY and soft < required:
            resource.setrlimit(resource.RLIMIT_NOFILE, (required, hard))
            raised = True
        for path in paths:
            before = path.lstat()
            if not stat.S_ISREG(before.st_mode) or before.st_uid != os.geteuid():
                raise ValueError('Archive file leases require owned regular files')
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
            guard.files[path] = fd
            opened = os.fstat(fd)
            if not stat.S_ISREG(opened.st_mode) or opened.st_uid != os.geteuid() or (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino):
                raise ValueError('Archive cleanup candidate changed while acquiring its lease')
            try:
                fcntl.fcntl(fd, fcntl.F_SETOWN, os.getpid())
                fcntl.fcntl(fd, fcntl.F_SETLEASE, fcntl.F_RDLCK)
            except OSError as exc:
                raise ValueError('File lease unavailable or an existing writer is active; cleanup held') from exc
            guard.check(path)
        yield guard
    finally:
        # Close only our descriptors. Closing releases leases even after an error.
        # Keep our SIGIO handler installed until every lease has been released.
        try:
            for fd in guard.files.values():
                os.close(fd)
        finally:
            try:
                signal.signal(signal.SIGIO, previous_handler)
                _LEASE_GUARD_ACTIVE = False
            finally:
                # Every owned lease descriptor has closed before restoration.
                if raised:resource.setrlimit(resource.RLIMIT_NOFILE, original_limits)


def prepare(project):
    project=project_path(project);mp=manifest_path(project)
    if mp.exists():
        m=read(mp)
        return {'status':m['status'],'manifest':str(mp),'parts':m['parts']}
    # Preparation never removes originals. The sealed signatures and hashes are
    # checked before/after packaging and again in unchanged() before committing.
    pub=publication(project);files,excluded=collect(project)
    budget=project_archive_budget_authorization(project,files,excluded,pub=pub) if sum(row['hashes']['size']for row in files)>MAX_PROJECT_BYTES else None
    if budget and not read(BASE.parent/'runs'/budget['runId']/'run.json').get('archive',{}).get('budgetAuthorization'):raise ValueError('Canonical archive budget reservation required before staging')
    total=sum(x['hashes']['size']for x in files)+len(files)*2048+10240
    if shutil.disk_usage(RAM_ROOT).free<total+512*MIB:raise ValueError('Insufficient RAM staging; no disk fallback')
    stage=Path(tempfile.mkdtemp(prefix='fls-auto-archive-',dir=RAM_ROOT));prefix=project.name+'-'+pub['video_sha256'][:12]
    writer=SplitWriter(stage,prefix)
    try:
        with tarfile.open(fileobj=writer,mode='w|',format=tarfile.PAX_FORMAT)as tf:
            for row in files:
                p=safe_member(project,row['path'])
                if signature(p)!=row['signature']:raise ValueError('Input changed before packaging')
                info=tarfile.TarInfo(project.name+'/'+row['path']);info.size=row['hashes']['size'];info.mode=stat.S_IMODE(row['signature']['mode']);info.mtime=int(row['signature']['mtime_ns']/1e9)
                with p.open('rb')as f:tf.addfile(info,f)
                if signature(p)!=row['signature']:raise ValueError('Input changed during packaging')
        writer.close()
        parts=[{'index':i,'name':p.name,'staging_path':str(p),'hashes':hashes(p),'status':'staged'}for i,p in enumerate(writer.files,1)]
        m={'schema_version':1,'status':'staged','created_at':now(),'project':str(project),'folder_id':FOLDER_ID,'owner':OWNER,'publication':pub,'files':files,'excluded':excluded,'parts':parts,'cleanup':{'policy':read(POLICY_PATH),'performed':False},'format':'Concatenate tar.part files in index order, then extract TAR; all members are regular files.'}
        if budget:m['archive_budget_authorization']=budget
        unchanged(project,m);save(mp,m)
        # Save the exact metadata sidecar on Drive too; it is small and essential for restoration.
        sidecar=stage/(prefix+'-restore-manifest.json');sidecar.write_text(json.dumps(m,indent=2)+'\n')
        m['parts'].append({'index':len(parts)+1,'name':sidecar.name,'staging_path':str(sidecar),'hashes':hashes(sidecar),'status':'staged','manifest_sidecar':True})
        save(mp,m)
        return {'status':'staged','manifest':str(mp),'parts':m['parts']}
    except Exception:
        writer.close()
        # Only our newly created unuploaded RAM scratch, never any project file.
        shutil.rmtree(stage)
        if mp.exists():mp.unlink()
        raise


def part_for(m,index):
    matches=[p for p in m['parts']if p['index']==index]
    if len(matches)!=1:raise ValueError('Unknown archive part')
    return matches[0]


def begin_upload(project,index,*,archive_lock_held=False):
    project=project_path(project);mp=manifest_path(project);m=read(mp);part=part_for(m,index)
    exact=BASE/'archive_preconnector_141503_v1.py'
    if exact.is_file():
        import importlib.util,types
        spec=importlib.util.spec_from_file_location('fls_exact_preconnector_141503_begin',exact)
        helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
        result=helper.begin_upload(types.SimpleNamespace(**globals()),project,index,archive_lock_held=archive_lock_held)
        if result is not None:return result
    if part.get('upload_attempt_at')or part.get('remote_id'):raise ValueError('Upload already attempted; reconcile rather than retry')
    try:unchanged(project,m)
    except ValueError:
        path=BASE/'archive_upload_ctime_v1.py'
        if not path.is_file():raise
        import importlib.util,types
        spec=importlib.util.spec_from_file_location('fls_archive_upload_ctime_v1',path)
        helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
        result=helper.begin_upload(types.SimpleNamespace(**globals()),project,index,archive_lock_held=archive_lock_held)
        if result is None:raise
        return result
    path=Path(part['staging_path'])
    if path.parent.parent!=RAM_ROOT or not path.parent.name.startswith('fls-auto-archive-')or path.resolve()!=path or hashes(path)!=part['hashes']:raise ValueError('Staging bytes changed')
    part.update(status='upload_attempted',upload_attempt_at=now());save(mp,m)
    return {'file_uri':str(path),'file_name':part['name'],'mime_type':'application/json'if part.get('manifest_sidecar')else'application/octet-stream','parent_folder_id':FOLDER_ID}


def record_upload(project,index,response):
    project=project_path(project);mp=manifest_path(project);m=read(mp);part=part_for(m,index)
    remote_id=response.get('id');name=response.get('title',response.get('name'));parent=response.get('parent_id',response.get('parent_folder_id'))
    if not response.get('success')or not remote_id or name!=part['name']or parent!=FOLDER_ID:raise ValueError('Upload response identity mismatch')
    if part.get('remote_id')not in (None,remote_id):raise ValueError('Different upload already recorded')
    if not part.get('upload_attempt_at'):raise ValueError('Upload must have durable prior attempt')
    u=urlsplit(response['url'])
    if u.scheme!='https'or u.netloc!='drive.google.com'or u.path!='/file/d/'+remote_id+'/view':raise ValueError('Unexpected archive URL')
    part.update(status='uploaded',remote_id=remote_id,remote_url='https://drive.google.com'+u.path,uploaded_at=now());save(mp,m)
    return {'status':'uploaded','remote_id':remote_id}


def check_metadata(meta,part):
    permissions={(p.get('type'),p.get('role'),p.get('emailAddress','').lower())for p in meta.get('permissions',[])}
    if permissions!={('user','owner',OWNER)}or meta.get('shared')is True or meta.get('source_visibility_status')in {'public','shared'}:
        raise ValueError('Archive must remain private to existing owner')
    if meta.get('id')!=part['remote_id']or meta.get('title',meta.get('name'))!=part['name']or meta.get('parent_ids')!=[FOLDER_ID]or int(meta.get('size',-1))!=part['hashes']['size']:
        raise ValueError('Remote file identity, parent, or size mismatch')
    if meta.get('md5Checksum')and meta['md5Checksum']!=part['hashes']['md5']:raise ValueError('Remote MD5 mismatch')


def streamed_chunks(url,maximum):
    import requests
    u=urlsplit(url)
    if u.scheme!='https'or not u.hostname or not u.hostname.endswith('.oaiusercontent.com')or u.username or u.password or u.port not in (None,443):raise ValueError('Unexpected connector download host')
    with requests.get(url,stream=True,timeout=(15,60),allow_redirects=False,headers={'Accept-Encoding':'identity'})as r:
        if r.status_code!=200:raise ValueError('Connector readback unavailable')
        count=0
        for chunk in r.iter_content(MIB):
            count+=len(chunk)
            if count>maximum:raise ValueError('Readback exceeds sealed archive size')
            yield chunk


def verify(project,index,payload,chunks=streamed_chunks):
    project=project_path(project);mp=manifest_path(project);m=read(mp);part=part_for(m,index)
    if not part.get('remote_id'):raise ValueError('Durable upload response required')
    check_metadata(payload['metadata'],part);fetched=payload['fetch']
    if fetched.get('id')!=part['remote_id']or fetched.get('parent_ids')!=[FOLDER_ID]or int(fetched.get('file_size_bytes',-1))!=part['hashes']['size']:raise ValueError('Fetched archive identity mismatch')
    url=fetched.get('file_uri',{}).get('download_url')
    if not url:raise ValueError('Streamed connector readback reference missing')
    if digest(chunks(url,part['hashes']['size']))!=part['hashes']:raise ValueError('Full remote SHA256/MD5 readback mismatch')
    part.update(status='verified',verified_at=now(),verification='Private identity and size; full streamed SHA256 and MD5 readback')
    if all(p['status']=='verified'for p in m['parts']):m.update(status='verified',verified_at=now())
    save(mp,m)
    return {'status':part['status'],'all_parts_verified':m['status']=='verified','remote_id':part['remote_id']}


def pending_story_requires_final(m):
    """Keep approved video bytes until their separately authorized Story succeeds.

    Archive sealing/readback and source offload can continue. Only the final
    video gets this extra retention gate; Story evidence stays outside the
    sealed project and cannot alter its publication receipt.
    """
    config=BASE.parent/'config/facebook-stories-authorization.json'
    if not config.is_file() or not m.get('publication',{}).get('run_id'):return False
    try:
        a=read(config);publication=m['publication'];rid=publication['run_id']
        if a.get('authorized')is not True:return False
        scoped=rid in a.get('existingRunIds',[])
        if not scoped and a.get('futureReels')is True:
            scoped=datetime.fromisoformat(publication['published_at'])>=datetime.fromisoformat(a['enabledAt'])
        if not scoped:return False
        receipt=BASE.parent/'runs'/rid/'facebook-stories/receipt.json'
        if not receipt.is_file():return True
        r=read(receipt);route=r.get('uploadRoute',{})
        if route.get('mode')=='direct':
            import importlib.util
            helper=BASE.parent/'scripts/normal_route_policy.py'
            spec=importlib.util.spec_from_file_location('fls_archive_recorded_normal_route',helper)
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            run=read(BASE.parent/'runs'/rid/'run.json');final=run.get('receipt',{})
            project=Path(run.get('projectPath',''))
            key='normalRoutePolicy' if final.get('normalRoutePolicy') else 'oneRunDirectRoute'
            binding=final.get(key)
            return not (r.get('status')=='PUBLISHED_VERIFIED' and r.get('success')is True
                        and run.get('id')==rid and str(run.get('status','')).startswith('PUBLISHED_VERIFIED')
                        and r.get('runId')==rid and r.get('sha256')==publication['video_sha256']==final.get('sha256')==run.get('videoSha256')
                        and final.get('facebook')==publication.get('facebook')==f"https://www.facebook.com/reel/{r.get('sourceReelVideoId')}/"
                        and r.get(key)==binding and isinstance(binding,dict)
                        and module.recorded_route_ok(project,route,binding))
        return not (r.get('status')=='PUBLISHED_VERIFIED' and r.get('success')is True
                    and r.get('runId')==rid and r.get('sha256')==publication['video_sha256']
                    and route.get('country')=='US' and route.get('expected_ip_matched')is True
                    and route.get('ip')==a['requiredExitIp'])
    except (OSError,ValueError,KeyError,TypeError,AssertionError,AttributeError,ImportError):
        # Unreadable Story state is not evidence that the final is expendable.
        return True

def cleanup_policy(m):
    """Apply an owned live pressure budget while preserving the archived policy."""
    original=dict(m.get('cleanup',{}).get('policy',{'retain_final_hours':48,'pressure_offload_enabled':False}))
    path=BASE/'policy.json'
    if not path.exists() and not path.is_symlink():return original,None
    info=path.lstat()
    if (path.resolve()!=path or not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid()
            or info.st_nlink!=1 or info.st_mode&0o022 or info.st_size>32768):
        raise ValueError('Unsafe live archive pressure policy')
    raw=path.read_bytes();current=json.loads(raw)
    # Only an explicitly recorded owner storage recovery may widen pressure
    # headroom. It never changes retention age or eligible member classes.
    if 'pressurePolicyOwnerInstruction' not in current:return original,None
    authorization=read(BASE.parent/'config/authorization.json')
    settings=read(BASE.parent/'config/settings.json')
    if (settings.get('enabled')is not True or authorization.get('authorized')is not True or authorization.get('autonomousPublishing')is not True
            or authorization.get('facebookSchedulingAllowed')is not False
            or authorization.get('directFallbackAllowed')is not False
            or current['pressurePolicyOwnerInstruction']!='fix space issue properly make space continue automation try to post more im sleeping complete'
            or current.get('require_both_platform_publication_verified')is not True
            or current.get('require_full_fresh_archive_readback')is not True
            or current.get('skip_hardlinked_files')is not True
            or current.get('preserve_cover_and_light_evidence')is not True
            or current.get('retain_final_hours')!=48 or current.get('pressure_offload_enabled')is not True
            or type(current.get('pressure_below_free_bytes'))is not int
            or not 2*1024**3<=current['pressure_below_free_bytes']<=4*1024**3):
        raise ValueError('Live pressure policy exceeds the authorized storage recovery')
    if path.read_bytes()!=raw:raise ValueError('Live pressure policy changed during inspection')
    effective=dict(original,pressure_offload_enabled=True,
                   pressure_below_free_bytes=max(original.get('pressure_below_free_bytes',0),current['pressure_below_free_bytes']))
    return effective,{'path':str(path),'sha256':hashlib.sha256(raw).hexdigest(),
                      'ownerInstruction':current['pressurePolicyOwnerInstruction'],'effectivePolicy':effective}


def cleanup_candidates(m,at=None,free_bytes=None):
    at=at or datetime.now(timezone.utc)
    age=(at-datetime.fromisoformat(m['publication']['published_at'])).total_seconds()
    policy,_=cleanup_policy(m)
    pressure=policy.get('pressure_offload_enabled')is True and free_bytes is not None and free_bytes<policy['pressure_below_free_bytes']
    rows=[];retain_for_story=pending_story_requires_final(m)
    pinned=set();pin_path=BASE.parent/'state/retained-production-inputs.json'
    if pin_path.exists() or pin_path.is_symlink():
        info=pin_path.lstat()
        if (pin_path.resolve()!=pin_path or not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid()
                or info.st_nlink!=1 or info.st_mode&0o077 or info.st_size>32768):
            raise ValueError('Unsafe retained production input registry')
        pins=read(pin_path)
        if pins.get('schemaVersion')!=1 or pins.get('authorized')is not True or not isinstance(pins.get('sources'),list) or len(pins['sources'])>32:
            raise ValueError('Invalid retained production input registry')
        for pin in pins['sources']:
            source=Path(pin['path'])
            if not source.is_absolute() or source.resolve()!=source or not source.is_relative_to(WORK) or hashes(source)['sha256']!=pin.get('sha256'):
                raise ValueError('Retained production source changed')
            pinned.add(source)
    for row in m['files']:
        rel=Path(row['path'])
        if m.get('project') and Path(m['project'])/rel in pinned:continue
        if row.get('offloaded_at')or row['signature']['nlink']!=1:continue
        if row['path']==m['publication']['cover']:continue
        if row['path']==m['publication']['video']:
            if retain_for_story:continue
            if age>=policy['retain_final_hours']*3600 or pressure:rows.append(row)
            continue
        # Keep every source ledger, script, caption, review, receipt, image, and small file.
        if row['hashes']['size']<MIB or rel.suffix.lower()not in MEDIA_SUFFIXES or rel.suffix.lower()in {'.png','.jpg','.jpeg','.webp'}:continue
        if rel.parts[0]in {'source','sources','public','qa','review','render','research','repair'}:rows.append(row)
    return rows


def release(project,apply=False,*,archive_lock_held=False):
    with canonical_idle_guards(archive_lock_held=archive_lock_held):
        return _release_locked(project,apply)


def _release_locked(project,apply=False):
    project=project_path(project);mp=manifest_path(project);m=read(mp)
    if m['status']!='verified'or not all(p['status']=='verified'for p in m['parts']):raise ValueError('Every archive part and restore manifest must be verified')
    # Require fresh remote readback on each cleanup, including retention/pressure transitions.
    if any((datetime.now(timezone.utc)-datetime.fromisoformat(p['verified_at'])).total_seconds()>1800 for p in m['parts']):raise ValueError('Fresh remote readback required before cleanup')
    # Reconcile only a previously recorded removal after a complete verified archive.
    for row in m['files']:
        p=safe_member(project,row['path'])
        if row.get('offload_started_at')and not row.get('offloaded_at')and not p.exists():
            if not (project/'ARCHIVE.json').is_file():raise ValueError('Recovery pointer missing after interrupted cleanup')
            row.update(offloaded_at=now(),recovered_after_interruption=True);save(mp,m)
    unchanged(project,m,allow_removed=True);free_bytes=shutil.disk_usage(project).free;candidates=cleanup_candidates(m,free_bytes=free_bytes)
    policy,policy_evidence=cleanup_policy(m);pressure=policy.get('pressure_offload_enabled')is True and free_bytes<policy['pressure_below_free_bytes']
    reason='disk_pressure_verified_offload'if pressure else'retention_and_verified_derivatives'
    if not apply:return {'status':'cleanup_plan','files':[r['path']for r in candidates],'bytes':sum(r['hashes']['size']for r in candidates),'free_before_bytes':free_bytes,'reason':reason,'policy':policy}
    removed=[]
    # Acquire the entire candidate set before any cleanup mutation. Metadata,
    # covers and scripts are intentionally not leased: they are retained, and
    # delivery/review metadata may need an atomic local update after offload.
    with guarded_files(safe_member(project,row['path']) for row in candidates) as guard:
        unchanged(project,m,allow_removed=True)
        guard.check()
        if [row['path'] for row in cleanup_candidates(m,free_bytes=free_bytes)]!=[row['path'] for row in candidates]:
            raise ValueError('Cleanup retention policy changed after planning')
        if policy_evidence and hashes(Path(policy_evidence['path']))['sha256']!=policy_evidence['sha256']:
            raise ValueError('Live pressure policy changed before cleanup')
        m['cleanup'].update(free_before_bytes=free_bytes,reason=reason)
        if policy_evidence:m['cleanup']['appliedPressurePolicy']=policy_evidence
        save(mp,m)
        pointer={'status':'VERIFIED_PRIVATE_ARCHIVE','manifest':str(mp),'project':project.name,'published':m['publication'],'parts':[{k:p[k]for k in ('index','name','remote_id','remote_url','hashes')}for p in m['parts']], 'restoration':m['format'],'verified_at':m['verified_at']}
        guard.check();save(project/'ARCHIVE.json',pointer)
        for row in candidates:
            p=safe_member(project,row['path'])
            guard.check(p)
            expected=expected_local(row)
            if signature(p)!=expected['signature']or hashes(p)!=expected['hashes']:raise ValueError('Source changed before cleanup')
            guard.check(p);row['offload_started_at']=now();save(mp,m)
            guard.check(p);p.unlink()
            row['offloaded_at']=now();removed.append(row['path']);save(mp,m)
    final_row=next(r for r in m['files']if r['path']==m['publication']['video'])
    if final_row.get('offloaded_at')and not(project/final_row['path']).exists():
        d=read(project/'delivery.json');d.update(videoLocalAvailable=False,archiveManifest=str(mp),previewUrl=m['publication']['youtube']);save(project/'delivery.json',d)
        # Preserve original review page in backup before replacing its dead local video element.
        review=project/'output/review.html'
        if review.exists():
            review.write_text('<!doctype html><meta charset="utf-8"><title>Archived reel</title><h1>Published reel</h1><p>The original file is in the verified private archive.</p>'+''.join('<p><a href="'+html.escape(m['publication'][k],quote=True)+'">Watch on '+k.title()+'</a></p>'for k in ['facebook','youtube']))
        for row in m['files']:
            if row['path']in {'delivery.json','output/review.html'}:
                p=project/row['path'];row['retained_local_update']={'signature':signature(p),'hashes':hashes(p)}
                row.pop('ctime_reconciled_local',None)
    m['cleanup'].update(performed=True,last_cleanup_at=now(),free_after_bytes=shutil.disk_usage(project).free);save(mp,m)
    # Once remotely verified, staged copies can be discarded independently of project retention.
    for part in m['parts']:
        p=Path(part['staging_path'])
        if p.exists()and p.resolve()==p and p.parent.parent==RAM_ROOT and p.parent.name.startswith('fls-auto-archive-'):
            if hashes(p)==part['hashes']:p.unlink()
    for directory in {Path(p['staging_path']).parent for p in m['parts']}:
        if directory.parent==RAM_ROOT and directory.name.startswith('fls-auto-archive-')and directory.resolve()==directory:
            try:directory.rmdir()
            except OSError:pass # Never recursively delete unrecognized content.
    return {'status':'offloaded_verified_members','files':removed,'bytes':sum(r['hashes']['size']for r in candidates),'reason':reason,'free_before_bytes':free_bytes,'free_after_bytes':m['cleanup']['free_after_bytes']}


SAFE_VALUE_ERROR_CODES = {
    'Archive must remain private to existing owner': 'REMOTE_PRIVACY_MISMATCH',
    'Remote file identity, parent, or size mismatch': 'REMOTE_IDENTITY_MISMATCH',
    'Remote MD5 mismatch': 'REMOTE_MD5_MISMATCH',
    'Durable upload response required': 'MISSING_DURABLE_REMOTE_ID',
    'Fetched archive identity mismatch': 'FETCH_IDENTITY_MISMATCH',
    'Streamed connector readback reference missing': 'MISSING_READBACK_REFERENCE',
    'Unexpected connector download host': 'UNEXPECTED_DOWNLOAD_HOST',
    'Connector readback unavailable': 'CONNECTOR_READBACK_UNAVAILABLE',
    'Readback exceeds sealed archive size': 'READBACK_SIZE_EXCEEDED',
    'Full remote SHA256/MD5 readback mismatch': 'REMOTE_READBACK_HASH_MISMATCH',
    'Archived local identity or metadata changed beyond ctime': 'LOCAL_IDENTITY_CHANGED',
    'Archived local content changed': 'LOCAL_CONTENT_CHANGED',
    'Fresh complete remote readback is required': 'STALE_REMOTE_READBACK',
}


def safe_failure(error):
    """Only fixed code literals; never exception text or signed transport URLs."""
    result = {'status': 'held', 'error_type': type(error).__name__,
              'local_originals_preserved_unless_already_verified': True}
    if type(error) is ValueError and len(error.args) == 1 and isinstance(error.args[0], str):
        code = SAFE_VALUE_ERROR_CODES.get(error.args[0])
        if code:
            result['error_code'] = code
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=['prepare','status','begin-upload','record-upload','verify','release','reconcile-ctime','finish-upload-ctime','reconstruct-exact-preconnector-141503','finish-exact-preconnector-141503']);parser.add_argument('project');parser.add_argument('--part',type=int);parser.add_argument('--apply',action='store_true');parser.add_argument('--archive-lock-held',action='store_true');args=parser.parse_args()
    os.umask(0o077);STATE.mkdir(parents=True,exist_ok=True)
    with (STATE/'.lock').open('a')as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        p=project_path(args.project)
        if args.command=='prepare':result=prepare(p)
        elif args.command=='status':result=read(manifest_path(p))
        elif args.command=='begin-upload':result=begin_upload(p,args.part,archive_lock_held=args.archive_lock_held)
        elif args.command=='record-upload':result=record_upload(p,args.part,read_payload())
        elif args.command=='verify':result=verify(p,args.part,read_payload())
        elif args.command=='reconcile-ctime':result=reconcile_ctime(p,archive_lock_held=args.archive_lock_held)
        elif args.command in {'reconstruct-exact-preconnector-141503','finish-exact-preconnector-141503'}:
            import importlib.util,types
            spec=importlib.util.spec_from_file_location('fls_exact_preconnector_141503_command',BASE/'archive_preconnector_141503_v1.py')
            helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
            action=helper.reconstruct_stages if args.command=='reconstruct-exact-preconnector-141503' else helper.finish_cleanup
            keywords={'archive_lock_held':args.archive_lock_held}
            if args.command=='finish-exact-preconnector-141503':keywords['apply']=args.apply
            result=action(types.SimpleNamespace(**globals()),p,**keywords)
        elif args.command=='finish-upload-ctime':
            import importlib.util,types
            spec=importlib.util.spec_from_file_location('fls_archive_finish_upload_ctime',BASE/'archive_upload_ctime_v1.py')
            helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
            result=helper.finish_cleanup(types.SimpleNamespace(**globals()),p,apply=args.apply,archive_lock_held=args.archive_lock_held)
        else:result=release(p,apply=args.apply,archive_lock_held=args.archive_lock_held)
        print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':
    try:main()
    except Exception as e:
        # Transport exceptions can include signed download URLs. Do not serialize them.
        print(json.dumps(safe_failure(e)));sys.exit(1)
