"""Exact 141503 pre-connector reservation reconciliation; proposal, not active.

No network calls. Original archive/member seals and original part-1 attempt are
never reset. The first actual connector dispatch gets a separate one-use durable
admission. A subsequent attempted/no-ID outcome is ambiguous and never replayed.
Only unchanged canonical fresh-readback/reconcile/release owns local cleanup.
"""
from datetime import datetime, timedelta, timezone
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tarfile

RID = '20261015T141503Z'
NAME = 'remotion-auto-beatles-another-girl-instrument-swap-' + RID
VIDEO = '29bfd43c7e8831cdfb05f6acacf5b691d07cd1527e56a363d985600541228223'
MANIFEST_SHA = '9e53ab5ee47cdc09b77c5842a20c80b977a1eb768f72a6e8134ef8d262ce1fca'
RUN_SHA = '0c6fa5244922d8286c5261ab632366e4bb6ae830335c0c4513cd6210afeab46a'
FILE_COUNT = 567
PAYLOAD = 294807600
MODE = 'anothergirl_preconnector_continuation'
HELPER = 'archive_preconnector_141503_v1.py'
STAGE_DIR = 'fls-auto-archive-3x2y0uhf'
OWNER = 'User in Codex thread 01a08a03-13bf-79f3-bcc8-3b311d3759f4'
INSTRUCTION = 'Keep posting in automation properly'
STORAGE_INSTRUCTION = 'fix space issue properly make space continue automation try to post more im sleeping complete'
SESSION = Path('/home/codexmobile/.codex/sessions/2026/10/15/rollout-2026-10-15T20-05-11-01a1412b-2e1f-7ea0-9287-a037d506282b.jsonl')
SESSION_SHA = '44d1a9e0ca7cdf740443a8fde406677e74be27f9302702b62f9523ca01c81141'
CALLS = [
    (13, 'exec', 'call_1e5469bab4cb40d999c00c76f79b2d6e', '3c321b86377b3e78485fd0134c16387b461f72de2620babb978cf9409b2f0457'),
    (23, 'exec', 'call_23c94a06af294b7090b3999593c17abc', 'ee925d3a94eef39ccef38a29c883660ecfb76e0e0bf9f9a27ea943607bc400e4'),
    (30, 'exec', 'call_db7a7065c7b44564b96e158362423a4c', 'd53f2535cb62c1bb1f4ea35d082c3161f10385cca6328f20402658ca6efd020e'),
    (38, 'exec', 'call_e0031eb428e046248d5cb6648e79a940', '5dbbe2272a5cb086a1177ac5b0f22abcda50b010e539de3bf329c106809f9db7'),
    (45, 'exec', 'call_9183e44e9a46403eaac9409446ceab67', '61512922b944a3a1905008d7f00213c75ad67bdf7d4361b854453ef8a06f8a6a'),
    (52, 'exec', 'call_5701e3410f8e4c05a46b2ea84657dd38', '309b07b5131c1dc4c70fc5e63669f59f9af8eb0ce95650d9ca7f0646ff896733'),
]
PART_HASHES = [
    (94371840, 'baa7427213be274e297c94cc88df76a4078b5c7d17b49e160feec70962a63f07', 'abbcbef618b7a7f1837bfa55b05702cb'),
    (94371840, 'd73e4753425ebdf4173c0a0006335730071170ebe14b93f82973ed3262de1593', '5b436dfcc998867ab24263c1f27b0b5d'),
    (94371840, '2c0714820f0c8f2eab8bfb6d0a7bc69342de2311fea98620b12cdda24dafd23d', '31f44e6760f80c9c44daae4978eae777'),
    (12492800, '92ddd248bb5b348b9181f77ea88e3bc02306ce4c046290e710db75b2cc0291ae', 'f3589d1d8860eef63f48a58fa61d1680'),
    (294423, 'b2283c2372b7f1b4f33ce15723d65c0e2ceb8a454a1e2f9033c544a91c2ba435', 'eb30d0cfdba976bd49f164c6ff75f4d7'),
]
REQUEST_KEYS = {'schemaVersion','kind','authorized','authorizedBy','exactUserInstruction',
    'storageUserInstruction','runId','projectPath','requestedAt','expiresAt','originalManifest',
    'originalManifestSha256','originalRun','originalRunSha256','immutableSealSha256',
    'authoritySha256','closedWorkerProof','memberProof','maximumActualConnectorCalls',
    'allowedParts','allowLocalCleanup','allowRepack','allowSharing','allowRemoteDeletion',
    'allowProduction','allowPublication','originalPart1ReservationPreserved'}


def _sha(raw): return hashlib.sha256(raw).hexdigest()
def _encoded(value): return (json.dumps(value, indent=2, ensure_ascii=False) + '\n').encode()
def _time(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None: raise ValueError('Timezone-aware exact authority required')
    return result
def _require(condition, reason):
    if not condition: raise ValueError(reason)
def request_path(A): return A.BASE.parent / 'state/archive-preconnector-requests' / (RID + '.json')
def _folder(A, project): return A.manifest_path(project).parent / 'preconnector-reconciliation-v1'
def _private(A, path):
    raw = A._private_budget_bytes(Path(path), A.BASE.parent)
    return json.loads(raw), _sha(raw)


def _sync_dir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)


def _exclusive(A,path,raw):
    path=Path(path);s=path.parent.lstat()
    _require(path.parent==path.parent.resolve() and s.st_uid==os.geteuid()
             and stat.S_ISDIR(s.st_mode) and stat.S_IMODE(s.st_mode)==0o700,
             'Exclusive audit parent must remain owned/private/canonical')
    A._exclusive_bytes(path,raw);_sync_dir(path.parent)


def closed_worker_proof():
    """Verify complete closed transport history; never copy private reasoning."""
    s = SESSION.lstat()
    _require(SESSION == SESSION.resolve() and stat.S_ISREG(s.st_mode) and s.st_uid == os.geteuid()
             and s.st_nlink == 1 and not s.st_mode & 0o077 and s.st_size <= 1024**2,
             'Owned private closed worker session required')
    raw = SESSION.read_bytes()
    current = SESSION.lstat()
    _require(all(getattr(current,'st_'+k)==getattr(s,'st_'+k) for k in
                 ('dev','ino','size','mode','uid','nlink','mtime_ns','ctime_ns')), 'Closed worker session changed')
    records = [json.loads(line) for line in raw.splitlines()]
    calls = []
    for i, event in enumerate(records, 1):
        p = event.get('payload', {})
        if event.get('type') == 'response_item' and p.get('type') in {'function_call','custom_tool_call'}:
            code = p.get('input', p.get('arguments', ''))
            _require(isinstance(code, str), 'Uninspectable closed worker tool call')
            _require(not re.search(r'upload_file', str(p.get('name', '')), re.I)
                     and not re.search(r'tools\.[A-Za-z0-9_]*upload_file\s*\(', code),
                     'Closed worker contains an actual connector upload call')
            calls.append((i, p.get('name'), p.get('call_id'), _sha(code.encode())))
    _require(_sha(raw) == SESSION_SHA and calls == CALLS and len(records) == 63,
             'Exact complete closed worker transport proof changed')
    error = records[47]
    _require(error.get('type') == 'response_item'
             and error['payload'].get('type') == 'custom_tool_call_output'
             and error['payload'].get('call_id') == CALLS[4][2]
             and 'Script failed' in str(error['payload'].get('output'))
             and 'Unable to store "beginSession". Only plain serializable objects can be stored.' in str(error['payload'].get('output')),
             'Exact pre-connector orchestration failure is missing')
    end = records[-1]
    _require(end.get('type') == 'event_msg' and end.get('payload', {}).get('type') == 'task_complete'
             and end.get('timestamp') == '2026-10-15T20:06:03.101Z',
             'Original worker is not demonstrably completed')
    return {'sessionPath': str(SESSION), 'sessionSha256': SESSION_SHA, 'completeRecordCount': 63,
            'allToolCalls': [list(row) for row in calls], 'failureOutputLine': 48,
            'completedLine': 63, 'originalConnectorUploadCalls': 0,
            'claimScope': 'This exact original completed worker only; no inference from absent remote IDs'}


def _seal(m):
    # Later canonical ctime/offload overlays are not rewritten history.
    return {'schema_version': m['schema_version'], 'project': m['project'], 'created_at': m['created_at'],
            'folder_id': m['folder_id'], 'owner': m['owner'], 'publication': m['publication'],
            'files': [{k:v for k,v in row.items() if k not in {'ctime_reconciled_local','offload_started_at','offloaded_at'}} for row in m['files']],
            'excluded': m['excluded'], 'format': m['format'],
            'parts': [{k:p[k] for k in ('index','name','staging_path','hashes')} |
                      ({'manifest_sidecar':True} if p.get('manifest_sidecar') else {}) for p in m['parts']],
            'cleanup_policy': m['cleanup']['policy']}


def _run_base(run): return {k:v for k,v in run.items() if k not in {'archive','archiveHistory','updatedAt'}}


def _scope(A, project, m):
    _require(project == project.resolve() and project.parent == A.WORK and project.name == NAME,
             'Only exact Another Girl 141503 archive is eligible')
    _require(m.get('project') == str(project) and m.get('owner') == A.OWNER and m.get('folder_id') == A.FOLDER_ID
             and m.get('publication', {}).get('run_id') == RID and m['publication'].get('video_sha256') == VIDEO
             and A.publication(project, allow_offloaded=True) == m['publication'],
             'Exact published media/private destination differs')
    _require(len(m.get('files', [])) == FILE_COUNT and sum(r['hashes']['size'] for r in m['files']) == PAYLOAD,
             'Exact original member inventory differs')
    _require([p.get('index') for p in m.get('parts', [])] == [1,2,3,4,5]
             and m['parts'][-1].get('manifest_sidecar') is True, 'Exact original archive shape differs')
    for i, part in enumerate(m['parts']):
        _require(part['hashes'] == dict(zip(('size','sha256','md5'), PART_HASHES[i])), 'Original archive part hashes differ')
        q = Path(part['staging_path'])
        _require(q.is_absolute() and q.parent.parent == A.RAM_ROOT and q.parent.name == STAGE_DIR
                 and q.name == part['name'] and q.name == NAME + '-' + VIDEO[:12] +
                 ('-restore-manifest.json' if i == 4 else '.tar.part-' + str(i+1).zfill(3)),
                 'Exact original RAM stage identity differs')
    _require(len({p['staging_path'] for p in m['parts']}) == 5, 'Duplicate archive stage path')
    run, _ = _private(A, A.BASE.parent / 'runs' / RID / 'run.json')
    _require(run.get('id') == RID and run.get('status') == 'PUBLISHED_VERIFIED'
             and run.get('projectPath') == str(project) and run.get('videoSha256') == VIDEO
             and run.get('producerPhaseActive') is False, 'Exact inactive published run differs')
    return run


def _authority(A):
    root = A.BASE.parent
    auth, _ = _private(A, root / 'config/authorization.json')
    _require(auth.get('authorized') is True and auth.get('autonomousPublishing') is True
             and auth.get('authorizedBy') == OWNER and auth.get('facebookSchedulingAllowed') is False,
             'Standing owner authority inactive')
    paths = [root/'config/authorization.json', root/'config/settings.json', A.POLICY_PATH,
             A.BASE/'library-config.json', A.BASE/'archive.py', root/'scripts/archive_runner.py', A.BASE/HELPER]
    return {str(p): _sha(A._private_budget_bytes(p, root)) for p in paths}


def _member_proof(A, project, m, signatures=None):
    changes = []; names = set()
    for row in m['files']:
        _require(row['path'] not in names, 'Duplicate sealed member'); names.add(row['path'])
        p = A.safe_member(project, row['path']); before = row['signature']; current = A.signature(p)
        _require(current['uid'] == os.geteuid() and current['nlink'] == 1 and current['mode'] & 0o777 == 0o600
                 and set(current) == set(before) and all(current[k] == before[k] for k in before if k != 'ctime_ns'),
                 'Original identity changed beyond ctime')
        measured = A.hashes(p)
        _require(measured == row['hashes'] and A.signature(p) == current, 'Original complete member bytes changed')
        if signatures is not None: signatures[row['path']] = current
        if current != before: changes.append({'path':row['path'],'before':before,'current':current,'hashes':measured})
    return {'fullMemberCount':len(m['files']), 'fullMemberBytes':sum(r['hashes']['size'] for r in m['files']),
            'ctimeOnlyChanges':changes,'contentConflicts':0,'metadataConflictsBeyondCtime':0}


def _stable(A, project, signatures):
    _require(all(A.signature(A.safe_member(project, p)) == s for p,s in signatures.items()),
             'Members changed while exact admission was inspected')


def prepare_request(A, project):
    """Root-only preparation under real all-four idle guards, no stage or upload."""
    project = A.project_path(project)
    with A.canonical_idle_guards():
        _require(not request_path(A).exists() and not _folder(A,project).exists(), 'Exact request/reconciliation already exists')
        mp=A.manifest_path(project); raw=A._private_budget_bytes(mp,A.STATE); m=json.loads(raw); run=_scope(A,project,m)
        _require(_sha(raw)==MANIFEST_SHA and _sha(_encoded(run))==RUN_SHA, 'Original held run/manifest changed before intake')
        _require(run.get('archive',{}).get('status')=='held' and m.get('status')=='staged'
                 and m.get('cleanup',{}).get('performed') is False, 'Only the exact stopped original hold is eligible')
        p1=m['parts'][0]
        _require(p1.get('status')=='upload_attempted' and p1.get('upload_attempt_at')=='2026-10-15T20:05:41.617583+00:00'
                 and not any(p1.get(k) for k in ('remote_id','uploaded_at','verified_at','preconnector_dispatch_admission')),
                 'Original preflight reservation differs or dispatch already happened')
        for p in m['parts'][1:]:
            _require(p.get('status')=='staged' and not any(p.get(k) for k in ('upload_attempt_at','remote_id','uploaded_at','verified_at')),
                     'Parts2–5 must remain genuinely unattempted')
        _require(not Path(p1['staging_path']).parent.exists(), 'Original staging is present/partial; reconcile separately')
        paths=[A.safe_member(project,r['path']) for r in m['files']] + [mp,SESSION]
        with A.guarded_files(paths) as lease:
            signatures={}; proof=_member_proof(A,project,m,signatures); closed=closed_worker_proof(); authority=_authority(A)
            lease.check(); _stable(A,project,signatures)
            _require(mp.read_bytes()==raw and _sha(A._private_budget_bytes(A.BASE.parent/'runs'/RID/'run.json',A.BASE.parent))==RUN_SHA,
                     'Original run/manifest changed during preparation')
            now=datetime.now(timezone.utc)
            return dict(schemaVersion=1,kind='owner_exact_preconnector_archive_reconciliation',authorized=True,
                authorizedBy=OWNER,exactUserInstruction=INSTRUCTION,storageUserInstruction=STORAGE_INSTRUCTION,
                runId=RID,projectPath=str(project),requestedAt=now.isoformat(),expiresAt=(now+timedelta(hours=12)).isoformat(),
                originalManifest=m,originalManifestSha256=_sha(raw),originalRun=run,originalRunSha256=RUN_SHA,
                immutableSealSha256=_sha(_encoded(_seal(m))),authoritySha256=authority,closedWorkerProof=closed,
                memberProof=proof,maximumActualConnectorCalls=5,allowedParts=[1,2,3,4,5],
                allowLocalCleanup=False,allowRepack=False,allowSharing=False,allowRemoteDeletion=False,
                allowProduction=False,allowPublication=False,originalPart1ReservationPreserved=True)


def register(A, value):
    path=request_path(A); path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    _require(path.parent==path.parent.resolve() and path.parent.stat().st_uid==os.geteuid()
             and stat.S_IMODE(path.parent.stat().st_mode)==0o700,'Private exact request directory required')
    _exclusive(A,path,_encoded(value))


def _request(A, project, m, *, running=False):
    value,digest=_private(A,request_path(A))
    _require(set(value)==REQUEST_KEYS and type(value.get('schemaVersion')) is int and value.get('schemaVersion')==1 and value.get('kind')=='owner_exact_preconnector_archive_reconciliation'
             and value.get('authorized') is True and value.get('authorizedBy')==OWNER
             and value.get('exactUserInstruction')==INSTRUCTION and value.get('storageUserInstruction')==STORAGE_INSTRUCTION
             and value.get('runId')==RID and value.get('projectPath')==str(project),'Exact request scope/owner differs')
    now=datetime.now(timezone.utc);start,end=_time(value['requestedAt']),_time(value['expiresAt'])
    _require(start<=now<end<=start+timedelta(hours=12),'Exact request is expired/future')
    _require(type(value.get('maximumActualConnectorCalls')) is int and value.get('maximumActualConnectorCalls')==5
             and value.get('allowedParts')==[1,2,3,4,5] and all(type(i) is int for i in value['allowedParts'])
             and all(value[k] is False for k in ('allowLocalCleanup','allowRepack','allowSharing','allowRemoteDeletion','allowProduction','allowPublication'))
             and value.get('originalPart1ReservationPreserved') is True,'Reconciliation cannot expand dispatch/cleanup scope')
    _require(value.get('authoritySha256')==_authority(A) and value.get('closedWorkerProof')==closed_worker_proof(),
             'Frozen helper authority or complete closed proof changed')
    member=value.get('memberProof',{})
    _require(isinstance(member,dict) and member.get('fullMemberCount')==FILE_COUNT
             and member.get('fullMemberBytes')==PAYLOAD and member.get('contentConflicts')==0
             and member.get('metadataConflictsBeyondCtime')==0 and isinstance(member.get('ctimeOnlyChanges'),list)
             and len(member['ctimeOnlyChanges'])<=FILE_COUNT,'Original measured member proof is incomplete')
    original=value['originalManifest']
    _require(_sha(_encoded(original))==value.get('originalManifestSha256')==MANIFEST_SHA
             and _sha(_encoded(value['originalRun']))==value.get('originalRunSha256')==RUN_SHA
             and value.get('immutableSealSha256')==_sha(_encoded(_seal(original)))==_sha(_encoded(_seal(m))),
             'Original immutable archive/member/part seals changed')
    run=_scope(A,project,m)
    _require(_run_base(run)==_run_base(value['originalRun']),'Published run changed outside archive continuation')
    archive=run.get('archive',{})
    original_history=value['originalRun'].get('archiveHistory') or []
    history=run.get('archiveHistory') or []
    prefix=original_history+[value['originalRun']['archive']]
    continuation_history=(history[:len(prefix)]==prefix and all(isinstance(row,dict)
        and row.get('mode')==MODE and row.get('manifestPath')==str(A.manifest_path(project))
        and row.get('status') in {'held','cleanup_deferred','verified'} for row in history[len(prefix):]))
    if running:
        _require(archive.get('status')=='running' and archive.get('mode')==MODE
                 and archive.get('manifestPath')==str(A.manifest_path(project))
                 and continuation_history,
                 'Only genuine exact archive coordinator continuation may act')
    else:
        _require(archive==value['originalRun']['archive'] or
                 (archive.get('mode')==MODE and continuation_history),
                 'Original archive hold/history changed unexpectedly')
    _require(m['parts'][0].get('upload_attempt_at')==original['parts'][0]['upload_attempt_at'],
             'Original part1 preflight reservation must never be reset')
    for part in m['parts']:
        index=part['index'];binding=part.get('preconnector_dispatch_admission')
        audit=_folder(A,project)/('part-'+str(index).zfill(3)+'-dispatch-admission.json')
        if binding is not None:
            _require(isinstance(binding,dict) and binding.get('auditPath')==str(audit), 'Dispatch audit binding differs')
            proof,proof_sha=_private(A,audit)
            _require(binding.get('auditSha256')==proof_sha and proof.get('runId')==RID
                     and proof.get('partIndex')==index and proof.get('requestSha256')==digest
                     and proof.get('status')=='FIRST_ACTUAL_CONNECTOR_CALL_RESERVED'
                     and proof.get('maximumActualConnectorCallsForThisPart')==1
                     and proof.get('sealedPartHashes')==part['hashes'], 'Dispatch audit scope/hash differs')
        if part.get('remote_id'):
            _require(binding is not None and part.get('status') in {'uploaded','verified'},
                     'Known ID is not bound to this exact admitted first connector call')
        elif index!=1:
            _require(not part.get('upload_attempt_at') and binding is None and not audit.exists()
                     and part.get('status')=='staged', 'A later actual dispatch has no ID; reconcile, never replay')
        elif binding is not None or audit.exists():
            raise ValueError('Part1 actual connector dispatch was reserved without an ID; reconcile, never replay')
    return value,digest


def archive_owner_proof(A):
    """Current MainPID, actual flock owner and this process share one invocation."""
    invocation=os.environ.get('INVOCATION_ID','')
    group=[line[3:] for line in Path('/proc/self/cgroup').read_text().splitlines() if line.startswith('0::')]
    _require(re.fullmatch(r'[a-f0-9]{32}',invocation) and len(group)==1
             and group[0].endswith('/fls-autopilot-archive.service'),'Real archive service membership/invocation required')
    query=subprocess.run(['systemctl','--user','show','fls-autopilot-archive.service',
        '-p','ActiveState','-p','MainPID','-p','ControlGroup','-p','InvocationID'],check=True,capture_output=True,text=True,timeout=5)
    state=dict(line.split('=',1) for line in query.stdout.splitlines() if '=' in line)
    _require(state.get('ActiveState') in {'activating','active'} and state.get('ControlGroup')==group[0]
             and state.get('InvocationID')==invocation and state.get('MainPID','').isdecimal()
             and int(state['MainPID'])>0,'Live archive systemd invocation differs')
    lock=A.BASE.parent/'state/archive.lock';s=lock.lstat()
    _require(lock==lock.resolve() and stat.S_ISREG(s.st_mode) and s.st_uid==os.geteuid() and s.st_nlink==1,'Unsafe archive lock')
    owners=set()
    for line in Path('/proc/locks').read_text().splitlines():
        f=line.split()
        if len(f)>=8 and f[1:4]==['FLOCK','ADVISORY','WRITE']:
            major,minor,inode=f[5].split(':')
            if (int(major,16),int(minor,16),int(inode))==(os.major(s.st_dev),os.minor(s.st_dev),s.st_ino):owners.add(int(f[4]))
    _require(owners=={int(state['MainPID'])},'Actual archive service MainPID must own its unique flock')
    pid=int(state['MainPID']);proc=Path('/proc')/str(pid)
    _require(proc.stat().st_uid==os.geteuid() and ('0::'+group[0]) in (proc/'cgroup').read_text().splitlines()
             and str(A.BASE.parent/'scripts/archive_runner.py').encode() in (proc/'cmdline').read_bytes(),
             'Archive owner identity/command/cgroup differs')
    return {'invocationId':invocation,'serviceMainPID':pid,'archiveFlockOwnerPID':pid,'cgroup':group[0],
            'archiveLockDevice':s.st_dev,'archiveLockInode':s.st_ino}


def _original_sidecar(m):
    value=copy.deepcopy(m);value['parts']=[copy.deepcopy(p) for p in m['parts'] if not p.get('manifest_sidecar')]
    for part in value['parts']:
        for k in ('upload_attempt_at','remote_id','remote_url','uploaded_at','verified_at','verification','preconnector_dispatch_admission'):
            part.pop(k,None)
        part['status']='staged'
    return (json.dumps(value,indent=2)+'\n').encode()


class _SplitWriter:
    def __init__(self,A,parts):self.A=A;self.parts=parts;self.index=0;self.handle=None;self.used=0
    def write(self,data):
        length=len(data)
        while data:
            if self.handle is None or self.used==self.A.PART_BYTES:
                if self.handle:self.handle.flush();os.fsync(self.handle.fileno());self.handle.close()
                _require(self.index<4,'Reconstruction exceeded exact original TAR part count')
                path=Path(self.parts[self.index]['staging_path']);fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
                self.handle=os.fdopen(fd,'wb');self.index+=1;self.used=0
            block=data[:self.A.PART_BYTES-self.used];self.handle.write(block);self.used+=len(block);data=data[len(block):]
        return length
    def flush(self):
        if self.handle:self.handle.flush()
    def close(self):
        if self.handle:self.handle.flush();os.fsync(self.handle.fileno());self.handle.close();self.handle=None


def _stage_proof(A,m):
    result=[]
    for part in m['parts']:
        path=Path(part['staging_path']);s=path.lstat()
        _require(path==path.resolve() and stat.S_ISREG(s.st_mode) and s.st_uid==os.geteuid()
                 and s.st_nlink==1 and stat.S_IMODE(s.st_mode)==0o600 and A.hashes(path)==part['hashes'],
                 'Exact original reconstructed staging changed')
        result.append({'index':part['index'],'signature':A.signature(path),'hashes':part['hashes']})
    return result


def reconstruct_stages(A,project,*,archive_lock_held=False):
    project=A.project_path(project)
    _require(project.name==NAME and archive_lock_held is True,'Exact canonical archive context required')
    owner=archive_owner_proof(A)
    with A.canonical_idle_guards(archive_lock_held=True):
        mp=A.manifest_path(project);raw=A._private_budget_bytes(mp,A.STATE);m=json.loads(raw);value,request_sha=_request(A,project,m,running=True)
        directory=Path(m['parts'][0]['staging_path']).parent;folder=_folder(A,project)
        _require(not directory.exists() and not directory.is_symlink() and not folder.exists(),
                 'Stage reconstruction already attempted or staging partially exists; hold')
        _require(all(p['status']==value['originalManifest']['parts'][i]['status'] and
                     p.get('upload_attempt_at')==value['originalManifest']['parts'][i].get('upload_attempt_at') and not p.get('remote_id')
                     for i,p in enumerate(m['parts'])), 'An actual upload already happened; no reconstruction replay')
        total=sum(p['hashes']['size'] for p in m['parts'])
        _require(__import__('shutil').disk_usage(A.RAM_ROOT).free>=total+512*1024**2,
                 'Insufficient owned RAM staging; never fall back to root disk')
        paths=[A.safe_member(project,r['path']) for r in m['files']]+[mp,request_path(A),SESSION]
        with A.guarded_files(paths) as lease:
            sigs={};proof=_member_proof(A,project,m,sigs);lease.check();_stable(A,project,sigs)
            _require(owner==archive_owner_proof(A) and mp.read_bytes()==raw,'Coordinator/manifest changed before reconstruction')
            folder.mkdir(mode=0o700);_sync_dir(folder.parent)
            audit={'schemaVersion':1,'status':'EXACT_STAGE_RECONSTRUCTION_RESERVED','runId':RID,'createdAt':A.now(),
                   'requestSha256':request_sha,'originalManifestSha256':value['originalManifestSha256'],
                   'closedWorkerProof':value['closedWorkerProof'],'coordinator':owner,'memberProof':proof,
                   'originalPart1ReservationPreserved':True,'networkCalls':0,'localFilesRemoved':0,'allowCleanup':False}
            _exclusive(A,folder/'reconstruction-started.json',_encoded(audit))
            directory.mkdir(mode=0o700);_sync_dir(directory.parent)
            writer=_SplitWriter(A,m['parts'])
            try:
                with tarfile.open(fileobj=writer,mode='w|',format=tarfile.PAX_FORMAT) as tf:
                    for row in m['files']:
                        lease.check();p=A.safe_member(project,row['path']);_require(A.signature(p)==sigs[row['path']],'Member changed during exact reconstruction')
                        info=tarfile.TarInfo(project.name+'/'+row['path']);info.size=row['hashes']['size']
                        info.mode=stat.S_IMODE(row['signature']['mode']);info.mtime=int(row['signature']['mtime_ns']/1e9)
                        with p.open('rb') as handle:tf.addfile(info,handle)
                        _require(A.signature(p)==sigs[row['path']],'Member changed during exact reconstruction')
            finally:writer.close()
            _require(writer.index==4,'Exact four original TAR parts required')
            side=_original_sidecar(value['originalManifest'])
            _require(A.digest([side])==m['parts'][-1]['hashes'],'Original restore sidecar does not exactly reconstruct')
            _exclusive(A,Path(m['parts'][-1]['staging_path']),side);_sync_dir(directory)
            stages=_stage_proof(A,m);lease.check();_stable(A,project,sigs)
            _require(owner==archive_owner_proof(A) and mp.read_bytes()==raw,'Coordinator/manifest changed during reconstruction')
            result=dict(audit,status='ORIGINAL_STAGES_RECONSTRUCTED_BYTE_IDENTICALLY',completedAt=A.now(),stages=stages)
            _exclusive(A,folder/'reconstruction-complete.json',_encoded(result))
            return {'status':result['status'],'runId':RID,'stageCount':5,'repacked':False,'uploadsStarted':0,'localFilesRemoved':0}


def _reconstruction(A,project,m,request_sha):
    path=_folder(A,project)/'reconstruction-complete.json';proof,digest=_private(A,path)
    _require(proof.get('status')=='ORIGINAL_STAGES_RECONSTRUCTED_BYTE_IDENTICALLY' and proof.get('runId')==RID
             and proof.get('requestSha256')==request_sha and proof.get('networkCalls')==0 and proof.get('localFilesRemoved')==0,
             'Complete exact stage reconstruction proof required')
    _stage_proof(A,m)
    return {'path':str(path),'sha256':digest}


def eligible(A,project,m):
    if project.name!=NAME or not request_path(A).exists() or m.get('cleanup',{}).get('performed'):return False
    value,request_sha=_request(A,project,m)
    if m.get('status')=='verified':A._verified_archive(m,fresh=False);return True
    folder=_folder(A,project)
    if not folder.exists():
        _require(_sha(_encoded(m))==value['originalManifestSha256'],'Original preflight state changed before reconstruction')
        return True
    _require((folder/'reconstruction-complete.json').exists(),'Interrupted reconstruction is held; never recreate or overwrite')
    _reconstruction(A,project,m,request_sha)
    for part in m['parts']:
        index=part['index'];audit=folder/('part-'+str(index).zfill(3)+'-dispatch-admission.json')
        if part.get('remote_id'):
            _require(part.get('status') in {'uploaded','verified'},'Known remote part has contradictory state')
            continue
        if index==1 and not audit.exists():
            _require(part.get('status')=='upload_attempted' and not part.get('preconnector_dispatch_admission'),
                     'Only untouched original non-dispatched preflight reservation may be admitted')
            return True
        _require(not audit.exists() and not part.get('upload_attempt_at'),'Actual dispatch reserved without an ID; reconcile, never replay')
        _require(part.get('status')=='staged','Unexpected original part state')
        return True
    return True # known IDs only: verify/readback, never new upload


def begin_upload(A,project,index,*,archive_lock_held=False):
    """Dedicated admission, never a retry/reset of the old part1 reservation."""
    if project.name!=NAME or not request_path(A).exists():return None
    _require(archive_lock_held is True,'Existing canonical archive coordinator required')
    owner=archive_owner_proof(A)
    with A.canonical_idle_guards(archive_lock_held=True):
        mp=A.manifest_path(project);raw=A._private_budget_bytes(mp,A.STATE);m=json.loads(raw);value,request_sha=_request(A,project,m,running=True)
        _require(type(index) is int and index in [1,2,3,4,5],'Only original parts1–5 allowed');part=A.part_for(m,index)
        _require(not part.get('remote_id'),'Accepted remote ID must never be uploaded again')
        if index==1:
            _require(part.get('status')=='upload_attempted' and part.get('upload_attempt_at')==value['originalManifest']['parts'][0]['upload_attempt_at']
                     and not part.get('preconnector_dispatch_admission'),'Original non-dispatched preflight reservation already consumed/changed')
        else:
            _require(part.get('status')=='staged' and not any(part.get(k) for k in ('upload_attempt_at','remote_id','uploaded_at','verified_at')),
                     'Never repeat an attempted/accepted part')
        _require(all(p.get('status')=='verified' and p.get('remote_id') for p in m['parts'] if p['index']<index),
                 'Earlier accepted parts must be fully verified before advancing')
        reconstruction=_reconstruction(A,project,m,request_sha);stage=Path(part['staging_path'])
        folder=_folder(A,project);audit=folder/('part-'+str(index).zfill(3)+'-dispatch-admission.json')
        previous=folder/('part-'+str(index).zfill(3)+'-manifest-before.json')
        _require(not audit.exists() and not previous.exists(),'Dispatch admission already exists; no second actual call')
        # The manifest is committed by canonical atomic replacement below, so
        # never lease metadata this same process must rewrite. Its exact bytes
        # are compared immediately before commit while all four guards are held.
        paths=[A.safe_member(project,r['path']) for r in m['files']]+[stage,request_path(A),SESSION]
        with A.guarded_files(paths) as lease:
            sigs={};proof=_member_proof(A,project,m,sigs);_stage_proof(A,m);lease.check();_stable(A,project,sigs)
            _require(owner==archive_owner_proof(A) and mp.read_bytes()==raw,'Coordinator/manifest changed before dispatch admission')
            report=dict(schemaVersion=1,status='FIRST_ACTUAL_CONNECTOR_CALL_RESERVED',runId=RID,partIndex=index,createdAt=A.now(),
                requestSha256=request_sha,originalManifestSha256=value['originalManifestSha256'],priorManifestPath=str(previous),
                priorManifestSha256=_sha(raw),coordinator=owner,reconstruction=reconstruction,memberProof=proof,
                sealedPartHashes=part['hashes'],maximumActualConnectorCallsForThisPart=1,
                originalPart1ReservationPreserved=True,originalPart1ReservationAt=value['originalManifest']['parts'][0]['upload_attempt_at'],
                originalWorkerConnectorUploadCalls=0,remoteUploadsClaimed=0,localFilesRemoved=0,localCleanupAuthorized=False)
            lease.check();_exclusive(A,previous,raw);_exclusive(A,audit,_encoded(report))
            lease.check();_stable(A,project,sigs)
            _require(owner==archive_owner_proof(A) and mp.read_bytes()==raw,'Coordinator/manifest changed before durable dispatch binding')
            binding={'auditPath':str(audit),'auditSha256':A.hashes(audit)['sha256']}
            if index==1:part['preconnector_dispatch_admission']=binding
            else:part.update(status='upload_attempted',upload_attempt_at=A.now(),preconnector_dispatch_admission=binding)
            A.save(mp,m);_sync_dir(mp.parent)
            return {'file_uri':str(stage),'file_name':part['name'],
                    'mime_type':'application/json' if part.get('manifest_sidecar') else 'application/octet-stream',
                    'parent_folder_id':A.FOLDER_ID}


def finish_cleanup(A,project,*,apply=False,archive_lock_held=False):
    project=A.project_path(project)
    _require(project.name==NAME and archive_lock_held is True,'Exact canonical archive context required')
    archive_owner_proof(A);m=A.read(A.manifest_path(project));_request(A,project,m,running=True)
    A._verified_archive(m,fresh=True) # all original parts incl sidecar, real known IDs/full private readback
    reconciled=A.reconcile_ctime(project,archive_lock_held=True)
    released=A.release(project,apply=apply,archive_lock_held=True)
    return {'status':released['status'],'ctimeReconciliation':reconciled,'ordinaryRelease':released,
            'uploadsStarted':0,'cleanupAuthorityExpanded':False}
