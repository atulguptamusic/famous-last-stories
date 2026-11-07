"""One exact technical completion using a normally returned repair remainder.

No interruption is claimed and no attempt or worker grant is added. Only the
existing producer coordinator consumes this local, protected request.
"""
from contextlib import ExitStack
from datetime import datetime, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import stat

RUN_ID = '20261020T175351Z'
PROJECT = 'remotion-auto-freddie-onevision-lyric-fit-' + RUN_ID
REQUEST_ID = 'freddie-onevision-lyrics-owner-20261020'
INSTRUCTION = 'Keep posting in automation properly'
OWNER = 'User in Codex thread 01a08a03-13bf-79f3-bcc8-3b311d3759f4'
ORIGINAL_START = '2026-10-20T19:00:40.695135+00:00'
ORIGINAL_RETURN = '2026-10-20T19:07:22.795450+00:00'
ORIGINAL_RESULT_SHA = '970ccc9b0fea8ca6163e443309b454bb2351023afe8f6fb11811aa9e7bc43dc8'
ORIGINAL_PRODUCER_SHA = 'da930fe6c77a4b7205a663841400b3169c23d8b2aafd3019099a81f1a6a53215'
ORIGINAL_REVIEW_SHA = '71c9cfabce697fcb555266f01506844582b54a8673e14d6a525e331f15834641'
PREPARED_STATE_SHA = '0291415c336be6c2c92c1465e5e7f54a89c68c8a142003733199dfa440f5b91c'
CAPACITY_SHA = 'b506639224dae5e1bb0d4893e41c4393629f116ae7497adffffa894faba5eea9'
HELD_VIDEO_SHA = '710c1704bf65862f0a6350316e77cecacc13ae18f93c8a72d8b5d3ec4e602a3e'
ROOT_READONLY_SOURCES = {
    'remotion-queen-one-vision-drum-detail-20260930/source/one-vision-documentary.mp4': '01ab3e452bb423a8a79f9ea83a178c31ce3a5d4e71d14d37fa609d9d499fda44',
    'remotion-queen-one-vision-drum-detail-20260930/source/one-vision-extended.mp4': '76bfff26563f743c53c4a03cadd2cf57c6a33252cb168545fcdb8724a2c7f429',
}
RESULT = 'freddie-repair-capacity-result.json'
PHASE = 'freddie_repair_capacity_worker'
FIELD = 'freddieRepairCapacityContinuation'
MAX_PRESERVED_BYTES = 128 * 1024 ** 2
HARDLINK_ALLOWLIST_SHA = 'b1be5d803e0b26f8445b16df43c592c10997296b3d1ff008b4207cd9bbd847f8'
MEDIA = {'.mp4', '.m4a', '.mp3', '.wav', '.png', '.jpg', '.jpeg', '.webp'}


def request_path(C):
    return C.ROOT / 'state/freddie-repair-capacity-continuations' / (RUN_ID + '.json')


def _time(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    assert result.tzinfo is not None and result.utcoffset() == timedelta(0), 'Continuation requires UTC timestamps'
    return result


def _raw(C, path, parent, maximum=128 * 1024 ** 2):
    path = Path(path)
    s = path.lstat()
    assert s.st_nlink == 1 and stat.S_ISREG(s.st_mode), 'Continuation input must be singly linked and regular'
    raw = C._owned_request_bytes(path, parent, maximum, 'Technical completion input')
    assert C.sha(path) == hashlib.sha256(raw).hexdigest(), 'Continuation input changed'
    return raw


def _file(C, path, parent):
    path=Path(path); digest=_history_data(path,parent)
    return {'sha256': digest, 'bytes': path.stat().st_size}


def _data_owner_allowed(info,path,parent,expected):
    return info.st_uid==os.getuid() or (info.st_uid==0 and stat.S_IMODE(info.st_mode)==0o644 and ROOT_READONLY_SOURCES.get(str(Path(path).relative_to(parent)))==expected)


def _data(path, parent, expected):
    """Hash-bound media/data is distinct from protected control authority."""
    path = Path(path)
    before = path.lstat()
    assert path.is_absolute() and path == path.resolve() and path.is_relative_to(parent), 'Original data path is unsafe'
    assert stat.S_ISREG(before.st_mode) and _data_owner_allowed(before,path,parent,expected) and before.st_nlink == 1 and not before.st_mode & 0o002, 'Original data ownership/link/mode differs'
    assert 0 < before.st_size <= 128 * 1024 ** 2, 'Original data size exceeds its bound'
    fields = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns', 'st_uid', 'st_mode', 'st_nlink')
    signature = tuple(getattr(before, k) for k in fields)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as source:
        assert tuple(getattr(os.fstat(source.fileno()), k) for k in fields) == signature, 'Original data changed before reading'
        actual = hashlib.file_digest(source, 'sha256').hexdigest()
        assert tuple(getattr(os.fstat(source.fileno()), k) for k in fields) == signature, 'Original data changed while reading'
    assert tuple(getattr(path.lstat(), k) for k in fields) == signature and actual == expected, 'Original data hash/identity changed'
    return actual



def _history_data(path,parent,allowed_aliases=None):
    path=Path(path);before=path.lstat()
    assert path.is_absolute() and path==path.resolve() and path.is_relative_to(parent), 'History path unsafe'
    assert stat.S_ISREG(before.st_mode) and before.st_uid==os.getuid() and not before.st_mode&0o002 and 0<before.st_size<=128*1024**2, 'History identity/mode/size unsafe'
    if before.st_nlink!=1:
        binding=(allowed_aliases or {}).get(str(path))
        assert binding and before.st_nlink==2 and _signature(path)==binding['before'], 'Only exact sealed internal image aliases are permitted'
    fields=('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns','st_mode','st_uid','st_nlink');sig=tuple(getattr(before,k)for k in fields)
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW),'rb') as source:
        assert tuple(getattr(os.fstat(source.fileno()),k)for k in fields)==sig, 'History changed before read'
        digest=hashlib.file_digest(source,'sha256').hexdigest()
        assert tuple(getattr(os.fstat(source.fileno()),k)for k in fields)==sig, 'History changed during read'
    assert tuple(getattr(path.lstat(),k)for k in fields)==sig, 'History identity changed'
    if before.st_nlink!=1: assert digest==binding['sha256'], 'Sealed alias bytes differ'
    return digest



def _signature(path):
    fields=('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns','st_uid','st_mode','st_nlink')
    info=Path(path).lstat()
    return {k:getattr(info,k) for k in fields}


def _expected_hardlink_pairs(C,project):
    path=Path(__file__).with_name('freddie_repair_capacity_hardlinks.json')
    raw=C._owned_request_bytes(path,path.parent,256*1024,'Exact historical image alias allowlist')
    assert hashlib.sha256(raw).hexdigest()==HARDLINK_ALLOWLIST_SHA, 'Reviewed historical alias allowlist changed'
    value=json.loads(raw)
    assert value.get('schemaVersion')==1 and value.get('projectName')==PROJECT and value.get('maximumPairs')==130 and len(value['pairs'])==130 and value.get('logicalBytes')==13306333, 'Exact alias count/byte scope differs'
    return value['pairs']


def _hardlink_plan(C,project):
    pairs=_expected_hardlink_pairs(C,project);expected={};seen=set()
    for pair in pairs:
        assert set(pair)=={'current','held','sha256','before'}, 'Unexpected alias fields'
        current,held=project/pair['current'],project/pair['held']
        assert current==current.resolve() and held==held.resolve() and current.is_relative_to(project) and held.is_relative_to(project/'qa/held-review-r1'), 'Alias paths unsafe'
        assert held.relative_to(project/'qa/held-review-r1')==current.relative_to(project) and current.suffix.lower() in {'.png','.jpg','.jpeg','.webp'}, 'Only exact current-to-held image partners are permitted'
        assert current not in seen and held not in seen, 'Repeated alias path';seen.update((current,held))
        assert _signature(current)==_signature(held)==pair['before'] and pair['before']['st_nlink']==2, 'Exact initial alias identity differs'
        for path in (current,held):expected[str(path)]={'before':pair['before'],'sha256':pair['sha256']}
    actual=set()
    for root,dirs,files in os.walk(project,followlinks=False):
        dirs[:]=[name for name in dirs if name not in {'node_modules','.git'} and not (Path(root)/name).is_symlink()]
        for name in files:
            path=Path(root)/name;info=path.lstat()
            if stat.S_ISREG(info.st_mode) and info.st_nlink>1:actual.add(str(path))
    assert actual==set(expected), 'Unreviewed external or additional project hardlink alias'
    for path,binding in expected.items():assert _history_data(path,project,expected)==binding['sha256'], 'Exact hardlink bytes changed'
    return {'projectPath':str(project),'pairs':pairs,'byPath':expected,'maximumPairs':len(pairs),'logicalBytes':sum(p['before']['st_size'] for p in pairs)}


def _journal(C,path,value):
    C.write(path,value)
    with Path(path).open('rb') as source:os.fsync(source.fileno())
    directory=os.open(Path(path).parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(directory)
    finally:os.close(directory)


def _verify_detachment(record):
    d=record['hardlinkDetachment']
    assert d['status']=='DETACHED_VERIFIED' and len(d['files'])==d['plannedPairCount'], 'Historical image isolation incomplete'
    for item in d['files']:
        held,current=Path(item['held']),Path(item['current'])
        assert _signature(held)==item['heldAfter'] and _history_data(held,Path(record['originalSnapshot']['hardlinkPlan']['projectPath']))==item['sha256'], 'Original held image identity/bytes changed after isolation'
        now=_signature(current)
        assert now['st_nlink']==1 and (now['st_dev'],now['st_ino'])!=(item['heldAfter']['st_dev'],item['heldAfter']['st_ino']), 'Current QA image shares a historical inode'


def _detach_hardlinks(C,project,plan,audit_path,record):
    # Only current aliases are replaced. The writer-excluding leases protect
    # original held inodes through each streamed copy and atomic replacement.
    archive=C.module('fls_freddie_exact_alias_leases',C.ROOT/'storage/archive.py')
    record['hardlinkDetachment']={'status':'DETACHING','scope':'exact internal image aliases only','files':[],
        'plannedPairCount':plan['maximumPairs'],'plannedLogicalBytes':plan['logicalBytes'],'originalHistoricalBytesRewritten':False}
    _journal(C,audit_path,record)
    with archive.guarded_files(project/p['held'] for p in plan['pairs']) as guard:
        for index,pair in enumerate(plan['pairs']):
            current,held=project/pair['current'],project/pair['held'];before=pair['before']
            assert _signature(current)==_signature(held)==before, 'Alias changed before leased detachment'
            assert _history_data(held,project,plan['byPath'])==pair['sha256'], 'Original held alias bytes changed'
            guard.check(held)
            temporary=current.with_name('.fls-freddie-cow-'+str(index).zfill(3)+'.tmp')
            assert not temporary.exists() and not temporary.is_symlink(), 'Existing COW scratch requires reconciliation'
            fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,stat.S_IMODE(before['st_mode']))
            try:
                with os.fdopen(fd,'wb') as target,os.fdopen(os.open(held,os.O_RDONLY|os.O_NOFOLLOW),'rb') as source:
                    assert _signature(held)==before, 'Held identity changed before copy'
                    while True:
                        block=source.read(1024*1024)
                        if not block:break
                        target.write(block)
                    target.flush();os.fsync(target.fileno())
                assert _history_data(temporary,project)==pair['sha256'] and temporary.stat().st_nlink==1, 'Independent image copy differs'
                guard.check(held)
                assert _signature(current)==_signature(held)==before, 'Alias changed before current-only replacement'
                os.replace(temporary,current)
                directory=os.open(current.parent,os.O_RDONLY|os.O_DIRECTORY)
                try:os.fsync(directory)
                finally:os.close(directory)
                guard.check(held)
                old,new=_signature(held),_signature(current)
                assert old['st_nlink']==new['st_nlink']==1 and (old['st_dev'],old['st_ino'])!=(new['st_dev'],new['st_ino']), 'Current image is not isolated from history'
                assert all(old[k]==before[k] for k in before if k not in {'st_nlink','st_ctime_ns'}), 'Historical image changed beyond recorded alias removal metadata'
                assert _history_data(held,project)==_history_data(current,project)==pair['sha256'], 'COW changed held/current image bytes'
                record['hardlinkDetachment']['files'].append({'current':str(current),'held':str(held),'sha256':pair['sha256'],'beforeSharedSignature':before,'heldAfter':old,'currentAfter':new,'currentIndependent':True,'oldHistoricalBytesRewritten':False,'ctimeChangeMeaning':'Observed kernel metadata from removing only the current hardlink; sealed historical report bytes are unchanged.'})
                _journal(C,audit_path,record)
            finally:
                # A leftover temp is retained as factual interrupted work; never
                # erase it or repeat a consumed detachment after failure.
                pass
    record['hardlinkDetachment']['status']='DETACHED_VERIFIED'
    record['hardlinkDetachment']['actualAllocatedCurrentCopyBytes']=sum((project/p['current']).stat().st_blocks*512 for p in plan['pairs'])
    _journal(C,audit_path,record)


def _producer_owner(C):
    invocation=os.environ.get('INVOCATION_ID','')
    groups=[x.split(':',2)[2]for x in Path('/proc/self/cgroup').read_text().splitlines()if x.startswith('0::')]
    assert len(invocation)==32 and all(ch in '0123456789abcdef'for ch in invocation) and len(groups)==1 and groups[0].endswith('/fls-autopilot-produce.service'), 'Actual existing producer service invocation required'
    sig=(C.ROOT/'state/producer.lock').stat();owners=set()
    for line in Path('/proc/locks').read_text().splitlines():
        f=line.split()
        if len(f)>=8 and f[1:4]==['FLOCK','ADVISORY','WRITE']:
            major,minor,inode=f[5].split(':')
            if (int(major,16),int(minor,16),int(inode))==(os.major(sig.st_dev),os.minor(sig.st_dev),sig.st_ino): owners.add(int(f[4]))
    assert owners=={os.getpid()}, 'Actual existing producer coordinator flock ownership required'
    return {'invocationId':invocation,'producerMainPID':os.getpid(),'cgroup':groups[0]}

def _paths(C):
    return C.ROOT / 'runs' / RUN_ID, C.WORK / PROJECT


def _no_publication(C, run, project):
    assert not any(run.get(k) for k in ('publishStartedAt', 'receipt', 'slot', 'ownerPublication', 'archive', 'facebookStory')), 'Publication/archive evidence prevents technical completion'
    assert not any(x.get('id') == RUN_ID or x.get('projectPath') == str(project) for x in C.publications()), 'Existing publication reservation prevents continuation'
    publish = project / 'publish'
    assert not publish.exists() and not publish.is_symlink(), 'Publication directory requires reconciliation'
    folder, _ = _paths(C)
    assert not any('story' in x.name.lower() for x in folder.iterdir()), 'Story evidence prevents continuation'


def _snapshot(C, c):
    folder, project = _paths(C)
    run_raw = _raw(C, folder / 'run.json', folder)
    run = json.loads(run_raw)
    assert run.get('id') == RUN_ID and run.get('status') == 'BLOCKED' and run.get('producerPhaseActive') is False, 'Only the normally completed blocked run is eligible'
    assert run.get('productionAttempt') == 1 and type(run['productionAttempt']) is int and run.get('repairAttempts') == 1 and type(run['repairAttempts']) is int, 'Original attempt counters differ'
    assert run.get('failure') == 'Repair did not finish the same reel' and not run.get('producerServiceExit'), 'A normal repair return is required; no interruption recovery'
    assert FIELD not in run, 'Creative continuation is already consumed'
    assert not any(path.exists() or path.is_symlink() for path in (folder / RESULT, folder / 'freddie-repair-capacity.log', project / 'freddie-repair-capacity-preserved')), 'Existing continuation evidence requires reconciliation'
    assert run.get('projectPath') == str(project) and project == project.resolve() and project.parent == C.WORK, 'Exact retained project differs'
    assert all(r.get('status') not in {'PRODUCING', 'REVIEWING'} for r in C.runs()), 'Another production worker is active'
    forbidden = ('repairRequested', 'repairResumeRequested', 'produceResumeRequested', 'produceCapacityResumeRequested', 'manualCompletionRequested', 'ownerCompletionRequested', 'postReviewCorrectionRequested', 'reviewHandoffRequested')
    assert not any(run.get(k) for k in forbidden), 'Another saved recovery is pending'
    _no_publication(C, run, project)
    assert not any(run.get(k) for k in ('repairResumeCheckpoint','repairResumeReservations','produceResumeCheckpoint')), 'No fake interrupted checkpoint or alternate continuation'
    phase = run.get('producerPhase', {})
    assert phase.get('runId') == RUN_ID and phase.get('phase') == 'repair_worker' and phase.get('workerGrantSeconds') == 2100, 'Original repair phase/grant differs'
    assert phase.get('runStatus') == 'REVIEWING' and type(phase.get('serviceMainPID')) is int, 'Original repair phase is not registered'
    result_path = folder / 'repair-result.json'
    result = json.loads(_raw(C, result_path, folder))
    assert result.get('status') == 'BLOCKED' and result.get('projectPath') == str(project), 'A truthful same-project normal BLOCKED result is required'
    assert C.sha(result_path) == ORIGINAL_RESULT_SHA and C.sha(folder/'producer-result.json') == ORIGINAL_PRODUCER_SHA and C.sha(folder/'reviewer-result.json') == ORIGINAL_REVIEW_SHA, 'Exact normally returned repair/producer/reviewer history changed'
    assert any(isinstance(x, str) and x.startswith('CAPACITY_HOLD:') for x in result.get('blockedReasons', [])), 'Only the recorded capacity return is eligible'
    assert not result.get('videoPath') and not result.get('videoSha256') and result.get('durationSeconds') == 0, 'A repaired final export was not completed'
    log_raw = _raw(C, folder/'repair.log', folder, 8*1024**2).decode('utf-8')
    decoder=json.JSONDecoder(); closed=False
    for i in range(max(0,len(log_raw)-8192),len(log_raw)):
        if log_raw[i]!='{': continue
        try: final,n=decoder.raw_decode(log_raw[i:])
        except ValueError: continue
        if final==result and not log_raw[i+n:].strip(): closed=True
    assert closed, 'Closed normal CLI result is not established'
    assert phase.get('phaseStartedAt') == ORIGINAL_START and run.get('updatedAt') == ORIGINAL_RETURN, 'Exact normal-return timestamps differ'
    started, finished = _time(phase['phaseStartedAt']), _time(run['updatedAt'])
    result_finished = datetime.fromtimestamp(result_path.stat().st_mtime_ns / 1e9, finished.tzinfo)
    assert started <= result_finished <= finished <= C.NOW() and finished - result_finished < timedelta(seconds=30), 'Actual normal-return timing is not established'
    elapsed = math.ceil((finished - started).total_seconds())
    assert 0 < elapsed < 2100, 'The original repair grant has no usable remainder'
    request = run.get('productionRequest', {})
    assert request.get('id') == REQUEST_ID and request.get('runId') == RUN_ID and request.get('artist') == 'Freddie Mercury', 'Original requested story/artist differs'
    original_brief = Path(request['briefPath'])
    assert C.sha(original_brief) == request['briefSha256'], 'Original production brief changed'
    auth = json.loads(_raw(C, C.ROOT / 'config/authorization.json', C.ROOT / 'config'))
    assert auth.get('authorized') is True and auth.get('authorizedBy') == OWNER and auth.get('autonomousCreation') is True and auth.get('autonomousReview') is True, 'Standing creation/review authority is absent'
    assert c == C.assert_enabled(), 'Current enabled settings changed'
    C.REVIEW_ACTIVATION.validate_run(C.ROOT, c, run, C.NOW())
    assert run.get('independentReviewActivation', {}).get('mode') == 'independent', 'Actual independent review remains mandatory'
    focus = run['artistFocus']
    assert focus.get('artist') == 'Freddie Mercury' and C.sha(Path(focus['focusPath'])) == focus['focusSha256'] and C.sha(Path(focus['briefPath'])) == focus['briefSha256'], 'Current bound artist focus differs'
    normal = run['normalRoutePolicy']
    assert C.sha(Path(normal['path'])) == normal['sha256'], 'Current normal-route policy changed'
    sources = json.loads(_raw(C, project / 'research/sources.json', project))
    originals = {str(project / 'research/sources.json'): C.sha(project / 'research/sources.json')}
    assert isinstance(sources.get('sources'), list) and sources['sources'], 'Original sources are missing'
    primary = sources.get('primaryVerification', [])
    assert isinstance(primary,list) and all(isinstance(row,dict) or isinstance(row,str) and row.startswith('https://') for row in primary), 'Primary verification entries differ'
    for row in sources['sources'] + [row for row in primary if isinstance(row,dict)]:
        path = Path(row['file'])
        assert path.is_relative_to(C.WORK), 'Original source is outside the workspace'
        _data(path, C.WORK, row['sha256'])
        originals[str(path)] = row['sha256']
    for path in (project / 'public').rglob('*'):
        assert not path.is_symlink(), 'Immutable source/font/clip assets cannot be symlinked'
        if path.is_file() and path.stat().st_size and path != project / 'public/audio/final-mix.m4a':
            actual = C.sha(path)
            originals[str(path)] = _data(path, project, actual)
    delivery = json.loads(_raw(C, project / 'delivery.json', project))
    assert delivery.get('published') is False and delivery.get('status')=='BLOCKED' and delivery.get('producerQAComplete') is False and not delivery.get('sha256') and not delivery.get('videoPath') and delivery.get('heldExport')=={'file':'qa/held-review-r1/output/reel.mp4','sha256':HELD_VIDEO_SHA,'status':'HELD_BY_FIRST_INDEPENDENT_REVIEW'} and run['videoSha256']==HELD_VIDEO_SHA, 'Held export history differs'
    assert not (project/'output/reel.mp4').exists() and not (project/'output/reel.mp4').is_symlink(), 'Current corrected export already exists'
    assert C.sha(project/'qa/held-review-r1/output/reel.mp4') == HELD_VIDEO_SHA, 'Original held export not preserved'
    assert C.sha(project/'qa/repair-current-state.json') == PREPARED_STATE_SHA and C.sha(project/'qa/repair-capacity-hold.json') == CAPACITY_SHA, 'Exact prepared repair/capacity evidence differs'
    prepared=json.loads(_raw(C,project/'qa/repair-current-state.json',project))
    assert prepared.get('currentCompleteExport') is False and prepared.get('currentProducerQAPass') is False, 'Prepared repair cannot claim completed QA'
    for rel,sha in prepared['currentInputs'].items():
        assert _data(project/rel,project,sha)==sha, 'Prepared composition/audio/caption input changed'
        originals[str(project/rel)]=sha
    for path in (project/'research').glob('source-map*.json'):
        originals[str(path)] = _data(path,project,C.sha(path))
    for directory in ('src','scripts'):
        for path in (project/directory).rglob('*'):
            assert not path.is_symlink(), 'Prepared technical inputs cannot be symlinked'
            if path.is_file() and path.suffix not in {'.pyc','.log','.pid'} and path.stat().st_size:
                originals[str(path)]=_data(path,project,C.sha(path))
    # These are preparation evidence, never current-export QA approval.
    hardlinks=_hardlink_plan(C,project)
    allowed_aliases=hardlinks['byPath']
    prepared_evidence={}
    for path in (project/'qa').rglob('*'):
        rel=str(path.relative_to(project/'qa'))
        if path.is_file() and (rel.startswith('repair-r1-probe/') or rel.startswith('preflight-repair') or rel in {'repair-current-state.json','repair-capacity-hold.json'}):
            prepared_evidence[str(path)]=_history_data(path,project,allowed_aliases)
    # The prior failed export, source/QA frames and actual first independent review remain immutable history.
    history={}
    for path in (project/'qa/held-review-r1').rglob('*'):
        assert not path.is_symlink(), 'Held evidence cannot contain symlinks'
        if path.is_file() and path.stat().st_size: history[str(path)]=_history_data(path,project,allowed_aliases)
    for path in folder.iterdir():
        if path.is_file() and path.name!='run.json': history[str(path)]=_history_data(path,C.WORK)
    assert history, 'Immutable held history missing'
    process = C._blocked_project_process_snapshot(project, run)
    assert process.get('stoppedProducerAndProjectProcesses') is True, 'Project helpers have not stopped'
    preserve = {}
    paths = [x for x in folder.iterdir() if x.is_file() and not x.is_symlink()]
    for name in ('qa', 'research', 'src', 'scripts', 'output'):
        for path in (project / name).rglob('*'):
            assert not path.is_symlink(), 'Preserved evidence cannot contain symlinks'
            if path.is_file() and path.suffix not in {'.log', '.pid', '.pyc'} and path.stat().st_size and str(path) not in originals and str(path) not in history and str(path) not in prepared_evidence and str(path) not in allowed_aliases:
                paths.append(path)
    for name in ('delivery.json', 'package.json', 'package-lock.json', 'tsconfig.json', 'remotion.config.ts'):
        if (project / name).is_file():
            paths.append(project / name)
    for path in sorted(set(paths)):
        if path.stat().st_size:
            preserve[str(path)] = _file(C, path, C.WORK)
    preserved_bytes = sum(x['bytes'] for x in preserve.values())
    additional_bytes = sum(x['bytes'] for path, x in preserve.items() if not (Path(path).is_relative_to(project) and Path(path).suffix.lower() in MEDIA))
    assert 0 < preserved_bytes <= MAX_PRESERVED_BYTES, 'History preservation exceeds its bounded allocation'
    bindings = {str(path): C.sha(path) for path in (C.ROOT / 'config/authorization.json', C.ROOT / 'config/settings.json', Path(__file__), C.ROOT / 'scripts/control.py', original_brief, Path(focus['focusPath']), Path(focus['briefPath']), Path(normal['path']), Path(run['independentReviewActivation']['path']),Path(__file__).with_name('freddie_repair_capacity_hardlinks.json'),C.ROOT/'storage/archive.py')}
    assert elapsed == 403 and 2100-elapsed == 1697, 'Exact unused original repair remainder differs'
    return {'runSha256': hashlib.sha256(run_raw).hexdigest(), 'phase': phase,
            'normalReturnedAt': finished.isoformat(), 'repairResultMtimeNs': result_path.stat().st_mtime_ns,
            'originalWorkerGrantSeconds': 2100, 'elapsedWorkerSeconds': elapsed,
            'remainingWorkerSeconds': 2100 - elapsed, 'preserve': preserve,
            'preservedBytes': preserved_bytes, 'additionalPreservationBytes': additional_bytes,
            'originalSourcesSha256': originals, 'immutableHeldHistory': history, 'immutablePreparedEvidence':prepared_evidence, 'hardlinkPlan':hardlinks,
            'bindingsSha256': bindings}


def _guards(C, producer_held=False):
    stack = ExitStack()
    try:
        for name in ('producer', 'publisher', 'archive', 'maintenance'):
            if name == 'producer' and producer_held:
                continue
            assert stack.enter_context(C.lock(name)), 'Canonical ' + name + ' lock is busy'
        return stack
    except BaseException:
        stack.close()
        raise


def prepare_request(C):
    """Read-only local intake; root saves the returned request privately once."""
    c = C.assert_enabled()
    with _guards(C):
        snapshot = _snapshot(C, c)
        assert not request_path(C).exists() and not request_path(C).is_symlink(), 'A request already exists'
        requested = C.NOW()
        return dict(schemaVersion=1, kind='standing_freddie_repair_capacity_remainder',
                    authorized=True, runId=RUN_ID, projectPath=str(C.WORK / PROJECT),
                    exactUserInstruction=INSTRUCTION, authorizedBy=OWNER,
                    requestedAt=requested.isoformat(), expiresAt=(requested + timedelta(hours=2)).isoformat(),
                    maximumContinuations=1, newProductionAttempts=0, newRepairAttempts=0,
                    newGrantSeconds=0, allowPublication=False, qualityExceptionUsed=False,
                    snapshot=snapshot)


def _pending(C, c):
    path = request_path(C)
    raw = _raw(C, path, path.parent, 1024 ** 2)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and stat.S_IMODE(path.parent.stat().st_mode) == 0o700 and path.parent.stat().st_uid == os.getuid() and path.parent == path.parent.resolve(), 'Continuation request must be private'
    req = json.loads(raw)
    expected = {'schemaVersion', 'kind', 'authorized', 'runId', 'projectPath', 'exactUserInstruction', 'authorizedBy', 'requestedAt', 'expiresAt', 'maximumContinuations', 'newProductionAttempts', 'newRepairAttempts', 'newGrantSeconds', 'allowPublication', 'qualityExceptionUsed', 'snapshot'}
    assert set(req) == expected and type(req.get('schemaVersion')) is int and req['schemaVersion'] == 1 and req.get('kind') == 'standing_freddie_repair_capacity_remainder' and req.get('authorized') is True, 'Unsupported technical request'
    assert req.get('runId') == RUN_ID and req.get('projectPath') == str(C.WORK / PROJECT), 'Technical request selects another run/project'
    assert type(req.get('maximumContinuations')) is int and req['maximumContinuations'] == 1 and all(type(req.get(k)) is int and req[k] == 0 for k in ('newProductionAttempts', 'newRepairAttempts', 'newGrantSeconds')), 'Technical request cannot add attempts/time'
    assert req.get('allowPublication') is False and req.get('qualityExceptionUsed') is False, 'Technical request cannot waive release checks'
    assert _time(req['requestedAt']) <= C.NOW() < _time(req['expiresAt']) <= _time(req['requestedAt']) + timedelta(hours=2), 'Technical request expired or future'
    assert req.get('exactUserInstruction') == INSTRUCTION and req.get('authorizedBy') == OWNER, 'Owner technical completion scope differs'
    assert _snapshot(C, c) == req['snapshot'], 'Technical completion request inputs changed'
    return req, hashlib.sha256(raw).hexdigest()


def pending_project(C, records):
    if not request_path(C).exists() and not request_path(C).is_symlink():
        return None
    run = next((r for r in records if r.get('id') == RUN_ID), {})
    if FIELD in run:
        return None
    _pending(C, C.settings())
    return C.WORK / PROJECT


def _durable(path, raw):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as handle:
        handle.write(raw); handle.flush(); os.fsync(handle.fileno())
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _audit(C, request, digest):
    folder, project = _paths(C)
    # Keep every relocated byte and small baseline copy INSIDE this project.
    # Canonical allocation accounting therefore retains the original350MiB
    # aggregate and disk reserve; moving history never resets its budget.
    audit = project / 'freddie-repair-capacity-preserved'
    audit.mkdir(mode=0o700)
    snapshot = json.loads(json.dumps(request['snapshot']))
    for index, (source, binding) in enumerate(snapshot['preserve'].items()):
        binding.update(preservedPath=str(audit / ('artifact-' + str(index))),
                       preservation='same_filesystem_rename' if Path(source).is_relative_to(project) and Path(source).suffix.lower() in MEDIA else 'verified_small_baseline_copy', state='PLANNED')
    record = {'schemaVersion': 1, 'requestSha256': digest, 'originalSnapshot': snapshot,
              'normalReturn': True, 'interruptionClaimed': False, 'newGrantSeconds': 0,
              'status': 'PRESERVING', 'historicalPathMeaning': 'Original reports keep their exact original paths and bytes; this journal truthfully locates relocated historical media.'}
    path = audit / 'audit.json'
    _durable(path, (json.dumps(record, indent=2) + '\n').encode())
    _detach_hardlinks(C,project,request['snapshot']['hardlinkPlan'],path,record)
    for source, binding in snapshot['preserve'].items():
        assert _history_data(source,C.WORK)==binding['sha256'], 'Original history changed before preservation'
        raw = Path(source).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == binding['sha256'] and len(raw) == binding['bytes'], 'Original history changed before preservation'
        target = Path(binding['preservedPath'])
        if binding['preservation'] == 'same_filesystem_rename':
            assert Path(source).stat().st_dev == audit.stat().st_dev, 'History relocation must stay on the same filesystem'
            Path(source).rename(target)
            for directory in {Path(source).parent, audit}:
                fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
                try: os.fsync(fd)
                finally: os.close(fd)
        else:
            _durable(target, raw)
        assert C.sha(target) == binding['sha256'], 'Preserved history copy differs'
        binding['state'] = 'PRESERVED_VERIFIED'
        C.write(path, record)
        with path.open('rb') as handle: os.fsync(handle.fileno())
    _verify_detachment(record)
    record['status'] = 'PRESERVED'
    C.write(path, record)
    with path.open('rb') as handle: os.fsync(handle.fileno())
    fd = os.open(audit, os.O_RDONLY | os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)
    return path, C.sha(path)


def consume_locked(C, c):
    """Called only inside the original producer lock, before topic rotation."""
    if not request_path(C).exists() and not request_path(C).is_symlink():
        return None
    folder, project = _paths(C)
    current = C.read(folder / 'run.json')
    if FIELD in current:
        return None
    try:
        owner=_producer_owner(C)
        with _guards(C, producer_held=True):
            req, digest = _pending(C, c)
            C._require_production_disk(c, project)
            run = C.read(folder / 'run.json')
            audit_path, audit_sha = _audit(C, req, digest)
            C._require_production_disk(c, project)
            assert C._production_project_allocated_bytes(project) <= c.get('maxDiskMBPerProject', 350) * 1024 ** 2, 'Preserved and working project exceed the original aggregate budget'
            assert C.sha(folder / 'run.json') == req['snapshot']['runSha256'], 'Run changed before reservation'
            reservation = {'requestPath': str(request_path(C)), 'requestSha256': digest,
                           'auditPath': str(audit_path), 'auditSha256': audit_sha,
                           'reservedAt': C.NOW().isoformat(), 'workerSeconds': req['snapshot']['remainingWorkerSeconds'],
                           'originalWorkerGrantSeconds': 2100, 'elapsedWorkerSeconds': req['snapshot']['elapsedWorkerSeconds'],
                           'newProductionAttempts': 0, 'newRepairAttempts': 0, 'newGrantSeconds': 0,
                           'normalReturn': True, 'interruptionClaimed': False, 'coordinator':owner}
            run.update(status='PRODUCING', **{FIELD: reservation})
            C.put(run)
            with (folder / 'run.json').open('rb') as handle:
                os.fsync(handle.fileno())
        prompt = (C.ROOT/'production/worker-prompt.md').read_text() + '\n\nEXACT SAME-RUN FREDDIE TECHNICAL COMPLETION; ONLY UNUSED ORIGINAL REPAIR TIME.\n'
        prompt += 'Owner instruction: Keep posting in automation properly. The ordinary repair returned normally BLOCKED for CAPACITY_HOLD; it was NOT interrupted. Original repair budget2100s, conservative elapsed403s, maximum remaining1697s; use only the reservation actual workerSeconds. No new attempt, grant reset, other topic, publication or quality/resource exception. Complete ONLY the already prepared24-second R1 same-story pacing correction. src/, existing scripts/, public source clips/fonts/narration/final-mix, source maps, captions and all snapshot originalSourcesSha256 bytes are immutable. No new creative, footage, narration, caption wording or source clocks. New QA-only scripts may use new names. Source/plan fixes require BLOCKED, not another creative pass.\n'
        prompt += 'Preserved failed review/export/history stays immutable in qa/held-review-r1 and at the audit relocation map. Original reports/hashes retain their historical meaning. Existing preparation probes remain preparation only. Regenerate complete current preflight, short test, full render, sequential technical/native-sync/export-ASR/normal1x browser/animated-caption/actual-image inspection and every ordinary producer evidence/delivery/cover/acyclic manifest requirement. Use safe new/current filenames; never overwrite historical hardlinked images. No hearing claims. Existing render inputs stay immutable; use NEW QA script names when needed. No rerun narration or replacing the prepared final mix.\n'
        prompt += 'The audit hardlinkDetachment journal proves bounded current/held image isolation before your launch. All exact current image paths are independent singly linked copies and may be overwritten with fresh QA bytes, including output/cover.jpg. Do not delete, move away or re-hardlink these current aliases; every held partner remains immutable at its original path. Frozen R1 preparation probes remain input evidence and must use fresh names for new preflight output.\n'
        prompt += 'Read qa/repair-current-state.json and qa/repair-capacity-hold.json, preserved original independent finding and the audit. Full corrected export and producer QA were absent at admission. Current resource checks remain mandatory, including canonical minimumFreeBytes and350MiB aggregate accounting INCLUDING history. The coordinator alone runs a fresh independent review under its usual allowance and later publishing. You must not call reviewers or publishers.\n'
        prompt += json.dumps({'runId':RUN_ID,'projectPath':str(project),'auditPath':str(audit_path),'requestPath':str(request_path(C)),'normalRoutePolicy':run['normalRoutePolicy'],'remainingWorkerSeconds':reservation['workerSeconds'],'productionAttempt':1,'repairAttempt':1,'outputResult':str(folder/RESULT)},indent=2)
        result = C.worker(prompt, folder / RESULT, folder / 'freddie-repair-capacity.log', c['model'], c['reasoningEffort'], reservation['workerSeconds'] / 60, C.ROOT / 'production/worker-output.schema.json')
        fresh = C.read(folder / 'run.json')
        mutable = {'producerPhase', 'producerPhaseActive', 'productionWorkerStartedAt', 'updatedAt'}
        assert {k: v for k, v in fresh.items() if k not in mutable} == {k: v for k, v in run.items() if k not in mutable}, 'Continuation worker changed coordinator bindings/history/counters'
        C._adopt_producer_phase(run)
        reservation.update(workerReturnedAt=C.NOW().isoformat(), workerSecondsRemaining=0)
        C._require_production_disk(c, project)
        assert C._production_project_allocated_bytes(project) <= c.get('maxDiskMBPerProject', 350) * 1024 ** 2, 'Working export plus retained history exceeds the original project budget'
        assert run['productionAttempt'] == run['repairAttempts'] == 1, 'Continuation changed attempt counters'
        assert result.get('status') == 'READY_FOR_REVIEW' and result.get('projectPath') == str(project), 'Technical completion did not finish the same reel'
        assert all(_data(Path(path), C.WORK, sha) == sha for path, sha in req['snapshot']['originalSourcesSha256'].items()), 'Continuation changed immutable prepared inputs'
        assert all(_history_data(Path(path),C.WORK)==sha for path,sha in req['snapshot']['immutablePreparedEvidence'].items()), 'Prepared probe evidence changed'
        assert all(_history_data(Path(path),C.WORK)==sha for path,sha in req['snapshot']['immutableHeldHistory'].items()), 'Original producer/repair/reviewer/held history changed'
        audit = C.read(audit_path)
        _verify_detachment(audit)
        assert C.sha(audit_path) == audit_sha and all(C.sha(Path(b['preservedPath'])) == b['sha256'] for b in audit['originalSnapshot']['preserve'].values()), 'Original preserved history changed'
        assert c == C.assert_enabled() and all(C.sha(Path(path)) == sha for path, sha in req['snapshot']['bindingsSha256'].items()), 'Creative continuation authority/code changed'
        _no_publication(C, run, project)
        delivery = C.read(project / 'delivery.json')
        assert delivery.get('published') is False and delivery.get('projectPath') == str(project) and delivery.get('status') == 'READY_FOR_REVIEW', 'Current unpublished producer QA handoff is missing'
        assert delivery['sha256'] == result['videoSha256'] == C.sha(project / 'output/reel.mp4'), 'New export/result/delivery hash differs'
        C._check_requested_artist(run, project)
        run.update(status='REVIEWING', title=delivery['title'], videoSha256=delivery['sha256']); C.put(run)
        C.review_project(run, c, review_label='freddie-repair-capacity')
        reservation.update(finishedAt=C.NOW().isoformat(), outcome='READY')
        run.update(status='READY', readyAt=C.NOW().isoformat()); run.pop('failure', None); C.put(run)
        C._finish_production_request(run)
        return run
    except Exception as error:
        if FIELD not in locals().get('run', {}):
            return {'status': 'FREDDIE_REPAIR_CAPACITY_HELD', 'runId': RUN_ID, 'reason': C.failure_text(error), 'workerStarted': False}
        C._adopt_producer_phase(run)
        reservation.update(finishedAt=C.NOW().isoformat(), workerSecondsRemaining=0, outcome='BLOCKED')
        run.update(status='BLOCKED', failure=C.failure_text(error)); C.put(run)
        C.notify('freddie-repair-capacity-' + RUN_ID, 'attention', 'Same-run repair capacity completion held: ' + run['failure'], reports=[str(folder / 'run.json'), str(audit_path)])
        return run


def active(C, run, phase, now, c):
    """Respect the actual reserved remainder, including the later normal review."""
    try:
        r = run[FIELD]
        if r.get('finishedAt') or run.get('producerPhaseActive') is not True or run.get('producerPhase') != phase or phase.get('runId') != RUN_ID:
            return False
        if phase['phase'] == PHASE:
            return run['status'] == 'PRODUCING' and phase['workerGrantSeconds'] == r['workerSeconds'] and r['workerSeconds'] + r['elapsedWorkerSeconds'] == 2100 and _time(r['reservedAt']) <= _time(phase['phaseStartedAt']) <= now < _time(phase['phaseStartedAt']) + timedelta(seconds=r['workerSeconds'])
        return phase['phase'] == 'independent_review' and run['status'] == 'REVIEWING' and r.get('workerReturnedAt') and 0 < phase['workerGrantSeconds'] <= c['maxReviewMinutes'] * 60 and _time(r['workerReturnedAt']) <= _time(phase['phaseStartedAt']) <= now < _time(phase['phaseStartedAt']) + timedelta(seconds=phase['workerGrantSeconds'])
    except (KeyError, ValueError, TypeError):
        return False
