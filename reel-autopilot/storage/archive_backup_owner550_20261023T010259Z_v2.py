"""Exact one-use private backup allowance; never a production/resource waiver."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import re
import stat

RUN = '20261023T010259Z'
PROJECT = 'remotion-auto-prince-fresh-20261023T010259Z'
VIDEO = '86b2d4d32d3935ae8b88d06454332a0b55ce2bcd85b5b62422275e9c0bc1930e'
PRIOR = 'archive-20261024T210316Z'
MAXIMUM = 550 * 1024**2
PAYLOAD = 387776232
FILE_COUNT = 1452
INTERNAL_IMAGE_ALIASES = {frozenset(pair) for pair in (('qa/final-v2-held-history/qa/post-boundaries/frame-0039.png', 'qa/post-boundaries/frame-0039.png'), ('qa/final-v2-held-history/qa/post-boundaries/frame-0040.png', 'qa/post-boundaries/frame-0040.png'), ('qa/final-v2-held-history/qa/post-boundaries/frame-0080.png', 'qa/post-boundaries/frame-0080.png'), ('qa/final-v2-held-history/qa/post-boundaries/frame-0081.png', 'qa/post-boundaries/frame-0081.png'), ('qa/final-v2-held-history/qa/post-boundaries/frame-0203.png', 'qa/post-boundaries/frame-0203.png'), ('qa/final-v2-held-history/qa/post-boundaries/frame-0204.png', 'qa/post-boundaries/frame-0204.png'), ('qa/final-v2-held-history/qa/post-boundaries/frame-0245.png', 'qa/post-boundaries/frame-0245.png'), ('qa/final-v2-held-history/qa/post-boundaries/frame-0246.png', 'qa/post-boundaries/frame-0246.png'), ('qa/final-v2-held-history/qa/post-boundaries/frame-0308.png', 'qa/post-boundaries/frame-0308.png'), ('qa/final-v2-held-history/qa/post-boundaries/frame-0309.png', 'qa/post-boundaries/frame-0309.png'), ('qa/final-v2-held-history/qa/post-boundaries/frame-0350.png', 'qa/post-boundaries/frame-0350.png'), ('qa/final-v2-held-history/qa/post-boundaries/frame-0351.png', 'qa/post-boundaries/frame-0351.png'), ('qa/final-v2-held-history/qa/post-boundaries/frame-0395.png', 'qa/post-boundaries/frame-0395.png'), ('qa/final-v2-held-history/qa/post-boundaries/frame-0396.png', 'qa/post-boundaries/frame-0396.png'), ('qa/final-v2-held-history/qa/post-boundaries/frame-0467.png', 'qa/post-boundaries/frame-0467.png'), ('qa/final-v2-held-history/qa/post-boundaries/frame-0468.png', 'qa/post-boundaries/frame-0468.png'), ('qa/final-v2-held-history/qa/post-boundaries/frame-0491.png', 'qa/post-boundaries/frame-0491.png'), ('qa/final-v2-held-history/qa/post-boundaries/frame-0492.png', 'qa/post-boundaries/frame-0492.png'), ('qa/final-v2-held-history/qa/post-boundaries/frame-0515.png', 'qa/post-boundaries/frame-0515.png'), ('qa/final-v2-held-history/qa/post-boundaries/frame-0516.png', 'qa/post-boundaries/frame-0516.png'))}
INSTRUCTION = 'Allow this one backup exception'
STORAGE_INSTRUCTION = 'The two approved backups are complete. May I apply the same backup-only exception to the already-published 23 October Prince reel? Its 388 MB backup exceeds the saved 350 MiB archive limit; after private Drive verification, the existing cleanup rules can recover about 175 MB. This additional project was not included in your two-project approval.'
HOLD = 'archive.py prepare held: payload is 387776232 bytes, exceeding the 367001600-byte archive budget; no project budget exception is authorized. Publication checks passed, and the connected Drive owner and private folder permissions were verified. No manifest was created, no uploads were attempted, and all local originals remain intact.'
KEYS = {'schemaVersion','kind','authorized','runId','projectPath','finalVideoSha256','maximumArchiveBytes',
        'partBytes','ownerEmail','folderId','requestedAt','expiresAt','exactUserInstruction','storageUserInstruction',
        'maximumRetries','allowNewFolder','allowSharing','productionBudgetException','diskReserveException',
        'snapshot','helperSha256','archiveSha256','runnerSha256'}


def _encoded(value): return (json.dumps(value, indent=2, ensure_ascii=False)+'\n').encode()
def _sha(raw): return hashlib.sha256(raw).hexdigest()
def _time(value):
    result=datetime.fromisoformat(value.replace('Z','+00:00'))
    assert result.tzinfo is not None, 'Aware archive authority deadline required'
    return result
def _private(A,path): return A._private_budget_bytes(Path(path),A.BASE.parent)
def _file(A,path):
    path=Path(path);before=A.signature(path)
    assert path==path.resolve() and path.is_relative_to(A.WORK) and before['uid']==os.geteuid() and before['nlink']==1 and not before['mode']&0o002, 'Unsafe backup data path'
    value=A.hashes(path)['sha256'];assert A.signature(path)==before, 'Backup data changed'
    return value
def paths(A):
    return A.BASE/'project-archive-budget-authorizations'/f'{RUN}.json', A.BASE.parent/'runs'/RUN/'archive-backup-budget-owner550-20261025-audit.json'
def _module(name,path):
    spec=importlib.util.spec_from_file_location(name,path);value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value
def _control(A): return _module('fls_exact_backup_budget_control',A.BASE.parent/'scripts/control.py')
def _lease_paths(A,project,files):
    result=[A.safe_member(project,row['path'])for row in files]
    for row in A.read(project/'research/sources.json')['sources']:
        p=Path(row['file']);result.append(p if p.is_absolute()else project/p)
    representatives={}
    for path in result:
        st=path.stat();representatives.setdefault((st.st_dev,st.st_ino),path)
    return list(representatives.values())


def _story(A,run,project,pub):
    C=_control(A);H=_module('fls_exact_backup_story_route',A.BASE.parent/'scripts/archive_storage_continuity_v1.py')
    story_path=A.BASE.parent/'runs'/RUN/'facebook-stories/receipt.json'
    story=json.loads(_private(A,story_path))
    assert story.get('status')=='PUBLISHED_VERIFIED' and story.get('success') is True and story.get('completeCoverage') is True and story.get('runId')==RUN and story.get('sha256')==VIDEO, 'Complete exact published Story is required'
    # The sealed data receipt is a genuine publication, not new storage authority.
    final=project/'publish/final-receipt.json'
    stub={'files':[{'path':'publish/final-receipt.json','hashes':A.hashes(final)}], 'publication':pub}
    H.verified_story_route(C,run,project,stub,story)
    return {str(story_path):_sha(_private(A,story_path))}


def _inventory(A,project,files=None,excluded=None):
    if files is None: files,excluded=A.collect_members(project)
    assert isinstance(files,list) and isinstance(excluded,list) and files, 'Complete sealed inventory required'
    inodes={}
    for row in files:inodes.setdefault((row['signature']['dev'],row['signature']['ino']),[]).append(row)
    for row in files:
        sig=row['signature']
        aliases=inodes[(sig['dev'],sig['ino'])]
        assert sig['uid']==os.geteuid() and sig['nlink']>=len(aliases) and not sig['mode']&0o002, 'Backup member ownership/external alias differs'
        if len(aliases)>1:
            assert frozenset(r['path']for r in aliases) in INTERNAL_IMAGE_ALIASES and all(r['hashes']==row['hashes']for r in aliases), 'Unreviewed internal backup alias'
        path=A.safe_member(project,row['path'])
        assert A.signature(path)==sig and A.hashes(path)==row['hashes'] and A.signature(path)==sig, 'Captured backup member changed before stable admission'
    total=sum(row['hashes']['size']for row in files)
    assert A.MAX_PROJECT_BYTES<total<=MAXIMUM, 'Only the exact backup overflow up to550MiB is permitted'
    assert total==PAYLOAD and len(files)==FILE_COUNT, 'Exact original held payload changed'
    by_path={row['path']:row for row in files};sources={}
    for source in A.read(project/'research/sources.json')['sources']:
        path=Path(source['file']);path=path if path.is_absolute()else project/path
        assert _file(A,path)==source['sha256'], 'Original acquired/shared source changed'
        if path.is_relative_to(project):
            assert by_path.get(str(path.relative_to(project)),{}).get('hashes',{}).get('sha256')==source['sha256'], 'Local original absent from complete backup'
        sources[str(path)]=source['sha256']
    assert sources, 'Source identity missing'
    return dict(inventorySha256=A.archive_inventory_sha256(files,excluded), payloadBytes=total,
                fileCount=len(files), originalSourcesSha256=sources)


def snapshot(A,project,*,run=None,files=None,excluded=None,pub=None):
    project=A.project_path(project);assert project.name==PROJECT, 'Exact backup project required'
    folder=A.BASE.parent/'runs'/RUN;rp=folder/'run.json'
    current=json.loads(_private(A,rp));run=current if run is None else run
    assert run==current and run.get('id')==RUN and run.get('projectPath')==str(project) and str(run.get('status','')).startswith('PUBLISHED_VERIFIED') and run.get('videoSha256')==VIDEO and run.get('producerPhaseActive') is False, 'Exact inactive published run differs'
    assert not (A.STATE/PROJECT).exists() and not (A.STATE/PROJECT).is_symlink(), 'Any existing archive requires reconciliation'
    request_path,audit_path=paths(A);marker=run.get('archive',{}).get('budgetAuthorization')
    if marker:
        audit_raw=_private(A,audit_path);audit=json.loads(audit_raw)
        assert marker=={'auditPath':str(audit_path),'auditSha256':_sha(audit_raw),'requestPath':str(request_path),'requestSha256':audit['requestSha256']}, 'Backup reservation changed'
        original=audit['originalRun'];original_sha=audit['originalRunSha256'];allowed=audit['retryFolder']
        assert {k:v for k,v in run.items()if k not in {'archive','archiveHistory','updatedAt'}}=={k:v for k,v in original.items()if k not in {'archive','archiveHistory','updatedAt'}}, 'Published history changed'
        assert run.get('archiveHistory')==original.get('archiveHistory',[])+[original['archive']] and run['archive'].get('status')=='running' and run['archive'].get('mode')=='initial_archive', 'Backup continuation already consumed'
        assert Path(allowed).is_dir() and Path(allowed).parent==folder, 'Canonical backup continuation folder differs'
    else:
        assert not audit_path.exists() and not audit_path.is_symlink(), 'Backup reservation already exists; no replay'
        original=run;original_sha=_sha(_private(A,rp));allowed=None
    record=original.get('archive',{})
    assert record.get('status')=='held' and record.get('mode')=='initial_archive' and record.get('reason')==HOLD and record.get('manifestPath')==str(A.manifest_path(project)), 'Exact pre-upload capacity hold required'
    prior=folder/PRIOR
    assert set(p.name for p in prior.iterdir())=={'result.json','worker.log'}, 'Unknown original archive transfer sidecar'
    result_raw=_private(A,prior/'result.json');result=json.loads(result_raw);log_raw=_private(A,prior/'worker.log')
    assert result=={'status':'held','projectPath':str(project),'manifestPath':str(A.manifest_path(project)),'verifiedParts':0,'remoteIds':[],'releasedLocalBytes':0,'reason':HOLD}, 'Original upload outcome is ambiguous'
    for child in folder.glob('archive-*'):
        assert not child.is_symlink() and (child.name in {PRIOR,audit_path.name} or str(child)==allowed), 'Another archive attempt requires reconciliation'
    pub=A.publication(project) if pub is None else pub
    assert pub.get('run_id')==RUN and pub.get('video_sha256')==VIDEO, 'Published export differs'
    inventory=_inventory(A,project,files,excluded)
    authorities={str(p):_file(A,p)for p in [A.BASE.parent/'config/authorization.json',A.POLICY_PATH,A.BASE/'library-config.json',A.BASE.parent/'config/settings.json',A.BASE.parent/'config/facebook-stories-authorization.json',A.BASE.parent/'scripts/control.py',A.BASE.parent/'scripts/normal_route_policy.py',A.BASE.parent/'scripts/archive_storage_continuity_v1.py',A.BASE/'archive_upload_ctime_v1.py', A.BASE.parent/'state/owner-prince-backup-exception-20261025/approval.json']}
    library=A.read(A.BASE/'library-config.json')
    assert library.get('authorized') is True and library.get('enabled') is True and library.get('workspace')==str(A.WORK), 'Existing private Drive authority required'
    return dict(originalRunSha256=original_sha,priorResultSha256=_sha(result_raw),priorWorkerLogSha256=_sha(log_raw),
                publication=pub,storySha256=_story(A,run,project,pub),authoritySha256=authorities,**inventory)


def prepare_request(A,project):
    with A.canonical_idle_guards():
        assert all(not p.exists() and not p.is_symlink()for p in paths(A)), 'Existing backup authority/reservation requires reconciliation'
        project=A.project_path(project);files,excluded=A.collect_members(project)
        with A.guarded_files(_lease_paths(A,project,files)) as guard:
            value=snapshot(A,project,files=files,excluded=excluded);guard.check()
        now=datetime.now(timezone.utc)
        return dict(schemaVersion=1,kind='owner_exact_private_backup_budget_550_v2',authorized=True,runId=RUN,projectPath=str(project),finalVideoSha256=VIDEO,
                    maximumArchiveBytes=MAXIMUM,partBytes=A.PART_BYTES,ownerEmail=A.OWNER,folderId=A.FOLDER_ID,requestedAt=now.isoformat(),expiresAt=(now+timedelta(hours=12)).isoformat(),
                    exactUserInstruction=INSTRUCTION,storageUserInstruction=STORAGE_INSTRUCTION,maximumRetries=1,allowNewFolder=False,allowSharing=False,productionBudgetException=False,diskReserveException=False,
                    snapshot=value,helperSha256=_sha(Path(__file__).read_bytes()),archiveSha256=_file(A,A.BASE/'archive.py'),runnerSha256=_file(A,A.BASE.parent/'scripts/archive_runner.py'))


def register(A,value):
    path,_=paths(A);path.parent.mkdir(mode=0o700,exist_ok=True)
    info=path.parent.lstat();assert path.parent==path.parent.resolve() and stat.S_IMODE(info.st_mode)==0o700 and info.st_uid==os.geteuid(), 'Private backup authority folder required'
    A._exclusive_bytes(path,_encoded(value));return _sha(_encoded(value))


def authorize(A,project,files=None,excluded=None,*,run=None,pub=None):
    project=A.project_path(project)
    if project.name!=PROJECT:return None
    path,_=paths(A)
    if not path.exists() and not path.is_symlink():return None
    raw=_private(A,path);value=json.loads(raw)
    assert set(value)==KEYS and type(value['schemaVersion']) is int and value['schemaVersion']==1 and value['kind']=='owner_exact_private_backup_budget_550_v2' and value['authorized'] is True, 'Backup authority schema differs'
    assert value['runId']==RUN and value['projectPath']==str(project) and value['finalVideoSha256']==VIDEO and value['exactUserInstruction']==INSTRUCTION and value['storageUserInstruction']==STORAGE_INSTRUCTION, 'Backup scope differs'
    assert type(value['maximumArchiveBytes']) is int and value['maximumArchiveBytes']==MAXIMUM and type(value['maximumRetries']) is int and value['maximumRetries']==1 and value['partBytes']==A.PART_BYTES==90*A.MIB, 'Backup byte/part/attempt bound differs'
    assert value['ownerEmail']==A.OWNER=='atulguptamusic@gmail.com' and value['folderId']==A.FOLDER_ID=='1Q05sGIemjKjl7dqtRrY2m7VE4WU0mqtv' and all(value[k] is False for k in ('allowNewFolder','allowSharing','productionBudgetException','diskReserveException')), 'No new destination/resource authority'
    requested,expires=_time(value['requestedAt']),_time(value['expiresAt']);assert requested<=datetime.now(timezone.utc)<expires<=requested+timedelta(hours=12), 'Expired backup authority'
    assert value['helperSha256']==_sha(Path(__file__).read_bytes()) and value['archiveSha256']==_file(A,A.BASE/'archive.py') and value['runnerSha256']==_file(A,A.BASE.parent/'scripts/archive_runner.py'), 'Reviewed archive code changed'
    actual=snapshot(A,project,run=run,files=files,excluded=excluded,pub=pub)
    assert actual==value['snapshot'], 'Sealed complete inventory/publication/Story/history changed'
    return dict(requestPath=str(path),requestSha256=_sha(raw),maximumArchiveBytes=MAXIMUM,payloadBytes=actual['payloadBytes'],inventorySha256=actual['inventorySha256'],originalRunSha256=actual['originalRunSha256'],runId=RUN,finalVideoSha256=VIDEO,expiresAt=value['expiresAt'])


def reserve(A,project,run,retry_folder):
    # Same existing archive service, never a caller-supplied ownership flag alone.
    owner=_module('fls_existing_archive_ownership',A.BASE/'archive_upload_ctime_v1.py')._archive_owner_proof(A)
    with A.canonical_idle_guards(archive_lock_held=True):
        project=A.project_path(project);files,excluded=A.collect_members(project)
        with A.guarded_files(_lease_paths(A,project,files)) as guard:
            proof=authorize(A,project,files,excluded,run=run);assert proof, 'Exact private backup authority required'
            folder=A.BASE.parent/'runs'/RUN;retry_folder=Path(retry_folder)
            assert retry_folder==retry_folder.resolve() and retry_folder.parent==folder and re.fullmatch(r'archive-\d{8}T\d{6}Z',retry_folder.name) and not retry_folder.exists(), 'Unsafe/replayed archive continuation folder'
            _,audit_path=paths(A)
            audit=dict(schemaVersion=1,kind='owner_exact_private_backup_budget_550_v2_reservation',createdAt=A.now(),projectPath=str(project),requestPath=proof['requestPath'],requestSha256=proof['requestSha256'],originalRun=run,originalRunSha256=proof['originalRunSha256'],retryFolder=str(retry_folder),inventorySha256=proof['inventorySha256'],maximumArchiveBytes=MAXIMUM,archiveOwnerProof=owner,newProductionAttempts=0,newRepairAttempts=0,newProductionGrantSeconds=0,archiveWorkerMaximumSeconds=1800,uploadsStarted=0,localFilesRemoved=0,productionBudgetException=False,diskReserveException=False)
            raw=_encoded(audit);guard.check();A._exclusive_bytes(audit_path,raw)
            return dict(auditPath=str(audit_path),auditSha256=_sha(raw),requestPath=proof['requestPath'],requestSha256=proof['requestSha256'])
