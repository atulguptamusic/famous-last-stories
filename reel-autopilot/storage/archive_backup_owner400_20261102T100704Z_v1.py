"""Exact one-use private backup allowance; never a production/resource waiver."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import re
import stat
RUN = '20261102T100704Z'
PROJECT = 'remotion-auto-beatles-fresh-v3-20261102T100704Z'
VIDEO = 'f1f2806fa9565c1bafd2ea51c3e98bedddd1227e19d714cbdb6f5fda83608455'
PRIOR = 'archive-20261102T120107Z'
MAXIMUM = 419430400
PAYLOAD = 375936569
FILE_COUNT = 1175
INTERNAL_IMAGE_ALIASES = {frozenset({'qa/post-boundaries/frame-0057.png', 'initial-held-preserved/qa/post-boundaries/frame-0057.png'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0307.jpg', 'qa/final-frames/frame-0307.jpg'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0309.jpg', 'qa/final-frames/frame-0309.jpg'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0474.jpg', 'qa/final-frames/frame-0474.jpg'}), frozenset({'qa/final-frames/frame-0541.jpg', 'initial-held-preserved/qa/final-frames/frame-0541.jpg'}), frozenset({'qa/post-boundaries/frame-0685.png', 'initial-held-preserved/qa/post-boundaries/frame-0685.png'}), frozenset({'qa/post-boundaries/frame-0594.png', 'initial-held-preserved/qa/post-boundaries/frame-0594.png'}), frozenset({'qa/final-frames/frame-0473.jpg', 'initial-held-preserved/qa/final-frames/frame-0473.jpg'}), frozenset({'qa/final-frames/frame-0568.jpg', 'initial-held-preserved/qa/final-frames/frame-0568.jpg'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0176.jpg', 'qa/final-frames/frame-0176.jpg'}), frozenset({'qa/final-frames/frame-0667.jpg', 'initial-held-preserved/qa/final-frames/frame-0667.jpg'}), frozenset({'initial-held-preserved/qa/post-boundaries/frame-0558.png', 'qa/post-boundaries/frame-0558.png'}), frozenset({'qa/final-frames/frame-0245.jpg', 'initial-held-preserved/qa/final-frames/frame-0245.jpg'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0456.jpg', 'qa/final-frames/frame-0456.jpg'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0622.jpg', 'qa/final-frames/frame-0622.jpg'}), frozenset({'qa/caption-alpha/frame-0287.png', 'qa/caption-alpha/frame-0266.png'}), frozenset({'initial-held-preserved/qa/post-boundaries/frame-0274.png', 'qa/post-boundaries/frame-0274.png'}), frozenset({'initial-held-preserved/qa/caption-alpha/frame-0467.png', 'initial-held-preserved/qa/caption-alpha/frame-0476.png'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0312.jpg', 'qa/final-frames/frame-0312.jpg'}), frozenset({'initial-held-preserved/qa/post-boundaries/frame-0648.png', 'qa/post-boundaries/frame-0648.png'}), frozenset({'initial-held-preserved/qa/post-boundaries/frame-0432.png', 'qa/post-boundaries/frame-0432.png'}), frozenset({'qa/post-boundaries/frame-0559.png', 'initial-held-preserved/qa/post-boundaries/frame-0559.png'}), frozenset({'qa/caption-alpha/frame-0467.png', 'qa/caption-alpha/frame-0476.png'}), frozenset({'qa/final-frames/frame-0513.jpg', 'initial-held-preserved/qa/final-frames/frame-0513.jpg'}), frozenset({'qa/caption-alpha/frame-0051.png', 'qa/caption-alpha/frame-0002.png'}), frozenset({'qa/caption-alpha/frame-0223.png', 'qa/caption-alpha/frame-0232.png'}), frozenset({'qa/caption-alpha/frame-0325.png', 'qa/caption-alpha/frame-0317.png'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0347.jpg', 'qa/final-frames/frame-0347.jpg'}), frozenset({'qa/caption-alpha/frame-0584.png', 'qa/caption-alpha/frame-0591.png'}), frozenset({'qa/final-frames/frame-0308.jpg', 'initial-held-preserved/qa/final-frames/frame-0308.jpg'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0479.jpg', 'qa/final-frames/frame-0479.jpg'}), frozenset({'qa/post-boundaries/frame-0649.png', 'initial-held-preserved/qa/post-boundaries/frame-0649.png'}), frozenset({'qa/post-boundaries/frame-0192.png', 'initial-held-preserved/qa/post-boundaries/frame-0192.png'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0478.jpg', 'qa/final-frames/frame-0478.jpg'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0305.jpg', 'qa/final-frames/frame-0305.jpg'}), frozenset({'initial-held-preserved/qa/post-boundaries/frame-0378.png', 'qa/post-boundaries/frame-0378.png'}), frozenset({'qa/final-frames/frame-0246.jpg', 'initial-held-preserved/qa/final-frames/frame-0246.jpg'}), frozenset({'qa/final-frames/frame-0475.jpg', 'initial-held-preserved/qa/final-frames/frame-0475.jpg'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0480.jpg', 'qa/final-frames/frame-0480.jpg'}), frozenset({'qa/post-boundaries/frame-0021.png', 'initial-held-preserved/qa/post-boundaries/frame-0021.png'}), frozenset({'qa/post-boundaries/frame-0579.png', 'initial-held-preserved/qa/post-boundaries/frame-0579.png'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0006.jpg', 'qa/final-frames/frame-0006.jpg', 'qa/inspect-opening.jpg', 'initial-held-preserved/qa/inspect-opening.jpg'}), frozenset({'initial-held-preserved/qa/post-boundaries/frame-0433.png', 'qa/post-boundaries/frame-0433.png'}), frozenset({'initial-held-preserved/qa/post-boundaries/frame-0556.png', 'qa/post-boundaries/frame-0556.png'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0306.jpg', 'qa/final-frames/frame-0306.jpg'}), frozenset({'qa/inspect-ending.jpg', 'initial-held-preserved/qa/final-frames/frame-0725.jpg', 'initial-held-preserved/qa/inspect-ending.jpg', 'qa/final-frames/frame-0725.jpg'}), frozenset({'qa/post-boundaries/frame-0043.png', 'initial-held-preserved/qa/post-boundaries/frame-0043.png'}), frozenset({'initial-held-preserved/qa/caption-alpha/frame-0223.png', 'initial-held-preserved/qa/caption-alpha/frame-0232.png'}), frozenset({'initial-held-preserved/qa/post-boundaries/frame-0510.png', 'qa/post-boundaries/frame-0510.png'}), frozenset({'qa/post-boundaries/frame-0016.png', 'initial-held-preserved/qa/post-boundaries/frame-0016.png'}), frozenset({'qa/post-boundaries/frame-0379.png', 'initial-held-preserved/qa/post-boundaries/frame-0379.png'}), frozenset({'initial-held-preserved/qa/post-boundaries/frame-0010.png', 'qa/post-boundaries/frame-0010.png'}), frozenset({'initial-held-preserved/qa/caption-alpha/frame-0380.png', 'initial-held-preserved/qa/caption-alpha/frame-0373.png'}), frozenset({'qa/post-boundaries/frame-0015.png', 'initial-held-preserved/qa/post-boundaries/frame-0015.png'}), frozenset({'qa/caption-alpha/frame-0235.png', 'qa/caption-alpha/frame-0263.png'}), frozenset({'initial-held-preserved/qa/post-boundaries/frame-0511.png', 'qa/post-boundaries/frame-0511.png'}), frozenset({'qa/final-frames/frame-0406.jpg', 'initial-held-preserved/qa/final-frames/frame-0406.jpg'}), frozenset({'initial-held-preserved/qa/post-boundaries/frame-0316.png', 'qa/post-boundaries/frame-0316.png'}), frozenset({'initial-held-preserved/qa/caption-alpha/frame-0266.png', 'initial-held-preserved/qa/caption-alpha/frame-0287.png'}), frozenset({'initial-held-preserved/qa/caption-alpha/frame-0387.png', 'initial-held-preserved/qa/caption-alpha/frame-0400.png'}), frozenset({'qa/final-frames/frame-0310.jpg', 'initial-held-preserved/qa/final-frames/frame-0310.jpg'}), frozenset({'qa/post-boundaries/frame-0295.png', 'initial-held-preserved/qa/post-boundaries/frame-0295.png'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0533.jpg', 'qa/final-frames/frame-0533.jpg'}), frozenset({'initial-held-preserved/qa/caption-alpha/frame-0263.png', 'initial-held-preserved/qa/caption-alpha/frame-0235.png'}), frozenset({'initial-held-preserved/qa/post-boundaries/frame-0296.png', 'qa/post-boundaries/frame-0296.png'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0363.jpg', 'qa/inspect-middle.jpg', 'qa/final-frames/frame-0363.jpg', 'initial-held-preserved/qa/inspect-middle.jpg'}), frozenset({'initial-held-preserved/qa/caption-alpha/frame-0051.png', 'initial-held-preserved/qa/caption-alpha/frame-0002.png'}), frozenset({'initial-held-preserved/qa/caption-alpha/frame-0074.png', 'initial-held-preserved/qa/caption-alpha/frame-0143.png'}), frozenset({'initial-held-preserved/qa/post-boundaries/frame-0315.png', 'qa/post-boundaries/frame-0315.png'}), frozenset({'initial-held-preserved/qa/caption-alpha/frame-0536.png', 'initial-held-preserved/qa/caption-alpha/frame-0524.png'}), frozenset({'qa/final-frames/frame-0311.jpg', 'initial-held-preserved/qa/final-frames/frame-0311.jpg'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0000.jpg', 'qa/final-frames/frame-0000.jpg'}), frozenset({'qa/final-frames/frame-0542.jpg', 'initial-held-preserved/qa/final-frames/frame-0542.jpg'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0587.jpg', 'qa/final-frames/frame-0587.jpg'}), frozenset({'initial-held-preserved/qa/post-boundaries/frame-0317.png', 'qa/post-boundaries/frame-0317.png'}), frozenset({'qa/caption-alpha/frame-0524.png', 'qa/caption-alpha/frame-0536.png'}), frozenset({'initial-held-preserved/qa/post-boundaries/frame-0058.png', 'qa/post-boundaries/frame-0058.png'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0512.jpg', 'qa/final-frames/frame-0512.jpg'}), frozenset({'qa/final-frames/frame-0313.jpg', 'initial-held-preserved/qa/final-frames/frame-0313.jpg'}), frozenset({'initial-held-preserved/qa/post-boundaries/frame-0042.png', 'qa/post-boundaries/frame-0042.png'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0726.jpg', 'qa/final-frames/frame-0726.jpg'}), frozenset({'qa/final-frames/frame-0457.jpg', 'initial-held-preserved/qa/final-frames/frame-0457.jpg'}), frozenset({'qa/final-frames/frame-0472.jpg', 'initial-held-preserved/qa/final-frames/frame-0472.jpg'}), frozenset({'qa/post-boundaries/frame-0193.png', 'initial-held-preserved/qa/post-boundaries/frame-0193.png'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0402.jpg', 'qa/final-frames/frame-0402.jpg'}), frozenset({'initial-held-preserved/qa/post-boundaries/frame-0009.png', 'qa/post-boundaries/frame-0009.png'}), frozenset({'initial-held-preserved/output/cover.jpg', 'output/cover.jpg'}), frozenset({'qa/final-frames/frame-0469.jpg', 'initial-held-preserved/qa/final-frames/frame-0469.jpg'}), frozenset({'qa/final-frames/frame-0514.jpg', 'initial-held-preserved/qa/final-frames/frame-0514.jpg'}), frozenset({'qa/final-frames/frame-0471.jpg', 'initial-held-preserved/qa/final-frames/frame-0471.jpg'}), frozenset({'qa/caption-alpha/frame-0373.png', 'qa/caption-alpha/frame-0380.png'}), frozenset({'qa/post-boundaries/frame-0580.png', 'initial-held-preserved/qa/post-boundaries/frame-0580.png'}), frozenset({'initial-held-preserved/qa/caption-alpha/frame-0325.png', 'initial-held-preserved/qa/caption-alpha/frame-0317.png'}), frozenset({'qa/caption-alpha/frame-0387.png', 'qa/caption-alpha/frame-0400.png'}), frozenset({'qa/final-frames/frame-0455.jpg', 'initial-held-preserved/qa/final-frames/frame-0455.jpg'}), frozenset({'qa/post-boundaries/frame-0555.png', 'initial-held-preserved/qa/post-boundaries/frame-0555.png'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0706.jpg', 'qa/final-frames/frame-0706.jpg'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0295.jpg', 'qa/final-frames/frame-0295.jpg'}), frozenset({'qa/post-boundaries/frame-0160.png', 'initial-held-preserved/qa/post-boundaries/frame-0160.png'}), frozenset({'initial-held-preserved/qa/caption-alpha/frame-0591.png', 'initial-held-preserved/qa/caption-alpha/frame-0584.png'}), frozenset({'qa/post-boundaries/frame-0273.png', 'initial-held-preserved/qa/post-boundaries/frame-0273.png'}), frozenset({'qa/post-boundaries/frame-0595.png', 'initial-held-preserved/qa/post-boundaries/frame-0595.png'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0039.jpg', 'qa/final-frames/frame-0039.jpg'}), frozenset({'initial-held-preserved/qa/post-boundaries/frame-0020.png', 'qa/post-boundaries/frame-0020.png'}), frozenset({'initial-held-preserved/qa/post-boundaries/frame-0557.png', 'qa/post-boundaries/frame-0557.png'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0470.jpg', 'qa/final-frames/frame-0470.jpg'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0010.jpg', 'qa/final-frames/frame-0010.jpg'}), frozenset({'qa/final-frames/frame-0233.jpg', 'initial-held-preserved/qa/final-frames/frame-0233.jpg'}), frozenset({'qa/caption-motion-00.jpg', 'initial-held-preserved/qa/caption-motion-00.jpg'}), frozenset({'initial-held-preserved/qa/final-frames/frame-0247.jpg', 'qa/final-frames/frame-0247.jpg'}), frozenset({'initial-held-preserved/qa/post-boundaries/frame-0686.png', 'qa/post-boundaries/frame-0686.png'})}
INSTRUCTION = 'Allow these two backup exceptions'
STORAGE_INSTRUCTION = 'Verify these two already-published reels in the existing private Google Drive and offload eligible local media; production limits and release checks unchanged.'
HOLD = 'archive.py prepare returned held with ValueError; no manifest was created. Connected owner and private destination permissions passed. No uploads or cleanup occurred; local originals remain preserved.'
KEYS = {'schemaVersion', 'kind', 'authorized', 'runId', 'projectPath', 'finalVideoSha256', 'maximumArchiveBytes', 'partBytes', 'ownerEmail', 'folderId', 'requestedAt', 'expiresAt', 'exactUserInstruction', 'storageUserInstruction', 'maximumRetries', 'allowNewFolder', 'allowSharing', 'productionBudgetException', 'diskReserveException', 'snapshot', 'helperSha256', 'archiveSha256', 'runnerSha256'}

def _encoded(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + '\n').encode()

def _sha(raw):
    return hashlib.sha256(raw).hexdigest()

def _time(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    assert result.tzinfo is not None, 'Aware archive authority deadline required'
    return result

def _private(A, path):
    return A._private_budget_bytes(Path(path), A.BASE.parent)

def _file(A, path):
    path = Path(path)
    before = A.signature(path)
    assert path == path.resolve() and path.is_relative_to(A.WORK) and (before['uid'] == os.geteuid()) and (before['nlink'] == 1) and (not before['mode'] & 2), 'Unsafe backup data path'
    value = A.hashes(path)['sha256']
    assert A.signature(path) == before, 'Backup data changed'
    return value

def paths(A):
    return (A.BASE / 'project-archive-budget-authorizations' / f'{RUN}.json', A.BASE.parent / 'runs' / RUN / 'archive-backup-budget-owner400-20261102-audit.json')

def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value

def _control(A):
    return _module('fls_exact_backup_budget_control', A.BASE.parent / 'scripts/control.py')

def _lease_paths(A, project, files):
    result = [A.safe_member(project, row['path']) for row in files]
    for row in A.read(project / 'research/sources.json')['sources']:
        p = Path(row['file'])
        result.append(p if p.is_absolute() else project / p)
    representatives = {}
    for path in result:
        st = path.stat()
        representatives.setdefault((st.st_dev, st.st_ino), path)
    return list(representatives.values())

def _story(A, run, project, pub):
    C = _control(A)
    H = _module('fls_exact_backup_story_route', A.BASE.parent / 'scripts/archive_storage_continuity_v1.py')
    story_path = A.BASE.parent / 'runs' / RUN / 'facebook-stories/receipt.json'
    story = json.loads(_private(A, story_path))
    assert story.get('status') == 'PUBLISHED_VERIFIED' and story.get('success') is True and (story.get('completeCoverage') is True) and (story.get('runId') == RUN) and (story.get('sha256') == VIDEO), 'Complete exact published Story is required'
    final = project / 'publish/final-receipt.json'
    stub = {'files': [{'path': 'publish/final-receipt.json', 'hashes': A.hashes(final)}], 'publication': pub}
    H.verified_story_route(C, run, project, stub, story)
    return {str(story_path): _sha(_private(A, story_path))}

def _inventory(A, project, files=None, excluded=None):
    if files is None:
        files, excluded = A.collect_members(project)
    assert isinstance(files, list) and isinstance(excluded, list) and files, 'Complete sealed inventory required'
    inodes = {}
    for row in files:
        inodes.setdefault((row['signature']['dev'], row['signature']['ino']), []).append(row)
    for row in files:
        sig = row['signature']
        aliases = inodes[sig['dev'], sig['ino']]
        assert sig['uid'] == os.geteuid() and sig['nlink'] == len(aliases) and (not sig['mode'] & 2), 'Backup member ownership/external alias differs'
        if len(aliases) > 1:
            assert frozenset((r['path'] for r in aliases)) in INTERNAL_IMAGE_ALIASES and all((r['hashes'] == row['hashes'] for r in aliases)), 'Unreviewed internal backup alias'
        path = A.safe_member(project, row['path'])
        assert A.signature(path) == sig and A.hashes(path) == row['hashes'] and (A.signature(path) == sig), 'Captured backup member changed before stable admission'
    total = sum((row['hashes']['size'] for row in files))
    assert A.MAX_PROJECT_BYTES < total <= MAXIMUM, 'Only the exact backup overflow up to400MiB is permitted'
    assert total == PAYLOAD and len(files) == FILE_COUNT, 'Exact original held payload changed'
    by_path = {row['path']: row for row in files}
    sources = {}
    for source in A.read(project / 'research/sources.json')['sources']:
        path = Path(source['file'])
        path = path if path.is_absolute() else project / path
        assert _file(A, path) == source['sha256'], 'Original acquired/shared source changed'
        if path.is_relative_to(project):
            assert by_path.get(str(path.relative_to(project)), {}).get('hashes', {}).get('sha256') == source['sha256'], 'Local original absent from complete backup'
        sources[str(path)] = source['sha256']
    assert sources, 'Source identity missing'
    return dict(inventorySha256=A.archive_inventory_sha256(files, excluded), payloadBytes=total, fileCount=len(files), originalSourcesSha256=sources)

def snapshot(A, project, *, run=None, files=None, excluded=None, pub=None):
    project = A.project_path(project)
    assert project.name == PROJECT, 'Exact backup project required'
    folder = A.BASE.parent / 'runs' / RUN
    rp = folder / 'run.json'
    current = json.loads(_private(A, rp))
    run = current if run is None else run
    assert run == current and run.get('id') == RUN and (run.get('projectPath') == str(project)) and str(run.get('status', '')).startswith('PUBLISHED_VERIFIED') and (run.get('videoSha256') == VIDEO) and (run.get('producerPhaseActive') is False), 'Exact inactive published run differs'
    assert not (A.STATE / PROJECT).exists() and (not (A.STATE / PROJECT).is_symlink()), 'Any existing archive requires reconciliation'
    request_path, audit_path = paths(A)
    marker = run.get('archive', {}).get('budgetAuthorization')
    if marker:
        audit_raw = _private(A, audit_path)
        audit = json.loads(audit_raw)
        assert marker == {'auditPath': str(audit_path), 'auditSha256': _sha(audit_raw), 'requestPath': str(request_path), 'requestSha256': audit['requestSha256']}, 'Backup reservation changed'
        original = audit['originalRun']
        original_sha = audit['originalRunSha256']
        allowed = audit['retryFolder']
        assert {k: v for k, v in run.items() if k not in {'archive', 'archiveHistory', 'updatedAt'}} == {k: v for k, v in original.items() if k not in {'archive', 'archiveHistory', 'updatedAt'}}, 'Published history changed'
        assert run.get('archiveHistory') == original.get('archiveHistory', []) + [original['archive']] and run['archive'].get('status') == 'running' and (run['archive'].get('mode') == 'initial_archive'), 'Backup continuation already consumed'
        assert Path(allowed).is_dir() and Path(allowed).parent == folder, 'Canonical backup continuation folder differs'
    else:
        assert not audit_path.exists() and (not audit_path.is_symlink()), 'Backup reservation already exists; no replay'
        original = run
        original_sha = _sha(_private(A, rp))
        allowed = None
    record = original.get('archive', {})
    assert record.get('status') == 'held' and record.get('mode') == 'initial_archive' and (record.get('reason') == HOLD) and (record.get('manifestPath') == str(A.manifest_path(project))), 'Exact pre-upload capacity hold required'
    prior = folder / PRIOR
    assert set((p.name for p in prior.iterdir())) == {'result.json', 'worker.log'}, 'Unknown original archive transfer sidecar'
    result_raw = _private(A, prior / 'result.json')
    result = json.loads(result_raw)
    log_raw = _private(A, prior / 'worker.log')
    assert result == {'status': 'held', 'projectPath': str(project), 'manifestPath': str(A.manifest_path(project)), 'verifiedParts': 0, 'remoteIds': [], 'releasedLocalBytes': 0, 'reason': HOLD}, 'Original upload outcome is ambiguous'
    for child in folder.glob('archive-*'):
        assert not child.is_symlink() and (child.name in {PRIOR, audit_path.name} or str(child) == allowed), 'Another archive attempt requires reconciliation'
    pub = A.publication(project) if pub is None else pub
    assert pub.get('run_id') == RUN and pub.get('video_sha256') == VIDEO, 'Published export differs'
    inventory = _inventory(A, project, files, excluded)
    authorities = {str(p): _file(A, p) for p in [A.BASE.parent / 'config/authorization.json', A.POLICY_PATH, A.BASE / 'library-config.json', A.BASE.parent / 'config/settings.json', A.BASE.parent / 'config/facebook-stories-authorization.json', A.BASE.parent / 'scripts/control.py', A.BASE.parent / 'scripts/normal_route_policy.py', A.BASE.parent / 'scripts/archive_storage_continuity_v1.py', A.BASE / 'archive_upload_ctime_v1.py', A.BASE.parent / 'state/owner-two-backup400-20261102/owner-instruction.json']}
    library = A.read(A.BASE / 'library-config.json')
    assert library.get('authorized') is True and library.get('enabled') is True and (library.get('workspace') == str(A.WORK)), 'Existing private Drive authority required'
    return dict(originalRunSha256=original_sha, priorResultSha256=_sha(result_raw), priorWorkerLogSha256=_sha(log_raw), publication=pub, storySha256=_story(A, run, project, pub), authoritySha256=authorities, **inventory)

def prepare_request(A, project):
    with A.canonical_idle_guards():
        assert all((not p.exists() and (not p.is_symlink()) for p in paths(A))), 'Existing backup authority/reservation requires reconciliation'
        project = A.project_path(project)
        files, excluded = A.collect_members(project)
        with A.guarded_files(_lease_paths(A, project, files)) as guard:
            value = snapshot(A, project, files=files, excluded=excluded)
            guard.check()
        now = datetime.now(timezone.utc)
        return dict(schemaVersion=1, kind='owner_exact_private_backup_budget_400_v1', authorized=True, runId=RUN, projectPath=str(project), finalVideoSha256=VIDEO, maximumArchiveBytes=MAXIMUM, partBytes=A.PART_BYTES, ownerEmail=A.OWNER, folderId=A.FOLDER_ID, requestedAt=now.isoformat(), expiresAt=(now + timedelta(hours=12)).isoformat(), exactUserInstruction=INSTRUCTION, storageUserInstruction=STORAGE_INSTRUCTION, maximumRetries=1, allowNewFolder=False, allowSharing=False, productionBudgetException=False, diskReserveException=False, snapshot=value, helperSha256=_sha(Path(__file__).read_bytes()), archiveSha256=_file(A, A.BASE / 'archive.py'), runnerSha256=_file(A, A.BASE.parent / 'scripts/archive_runner.py'))

def register(A, value):
    path, _ = paths(A)
    path.parent.mkdir(mode=448, exist_ok=True)
    info = path.parent.lstat()
    assert path.parent == path.parent.resolve() and stat.S_IMODE(info.st_mode) == 448 and (info.st_uid == os.geteuid()), 'Private backup authority folder required'
    A._exclusive_bytes(path, _encoded(value))
    return _sha(_encoded(value))

def authorize(A, project, files=None, excluded=None, *, run=None, pub=None):
    project = A.project_path(project)
    if project.name != PROJECT:
        return None
    path, _ = paths(A)
    if not path.exists() and (not path.is_symlink()):
        return None
    raw = _private(A, path)
    value = json.loads(raw)
    assert set(value) == KEYS and type(value['schemaVersion']) is int and (value['schemaVersion'] == 1) and (value['kind'] == 'owner_exact_private_backup_budget_400_v1') and (value['authorized'] is True), 'Backup authority schema differs'
    assert value['runId'] == RUN and value['projectPath'] == str(project) and (value['finalVideoSha256'] == VIDEO) and (value['exactUserInstruction'] == INSTRUCTION) and (value['storageUserInstruction'] == STORAGE_INSTRUCTION), 'Backup scope differs'
    assert type(value['maximumArchiveBytes']) is int and value['maximumArchiveBytes'] == MAXIMUM and (type(value['maximumRetries']) is int) and (value['maximumRetries'] == 1) and (value['partBytes'] == A.PART_BYTES == 90 * A.MIB), 'Backup byte/part/attempt bound differs'
    assert value['ownerEmail'] == A.OWNER == 'atulguptamusic@gmail.com' and value['folderId'] == A.FOLDER_ID == '1Q05sGIemjKjl7dqtRrY2m7VE4WU0mqtv' and all((value[k] is False for k in ('allowNewFolder', 'allowSharing', 'productionBudgetException', 'diskReserveException'))), 'No new destination/resource authority'
    requested, expires = (_time(value['requestedAt']), _time(value['expiresAt']))
    assert requested <= datetime.now(timezone.utc) < expires <= requested + timedelta(hours=12), 'Expired backup authority'
    assert value['helperSha256'] == _sha(Path(__file__).read_bytes()) and value['archiveSha256'] == _file(A, A.BASE / 'archive.py') and (value['runnerSha256'] == _file(A, A.BASE.parent / 'scripts/archive_runner.py')), 'Reviewed archive code changed'
    actual = snapshot(A, project, run=run, files=files, excluded=excluded, pub=pub)
    assert actual == value['snapshot'], 'Sealed complete inventory/publication/Story/history changed'
    return dict(requestPath=str(path), requestSha256=_sha(raw), maximumArchiveBytes=MAXIMUM, payloadBytes=actual['payloadBytes'], inventorySha256=actual['inventorySha256'], originalRunSha256=actual['originalRunSha256'], runId=RUN, finalVideoSha256=VIDEO, expiresAt=value['expiresAt'])

def reserve(A, project, run, retry_folder):
    lock = A.BASE.parent / 'state/archive.lock'
    st = lock.stat()
    owners = set()
    for line in Path('/proc/locks').read_text().splitlines():
        f = line.split()
        if len(f) >= 8 and f[1:4] == ['FLOCK', 'ADVISORY', 'WRITE']:
            major, minor, inode = f[5].split(':')
            if (int(major, 16), int(minor, 16), int(inode)) == (os.major(st.st_dev), os.minor(st.st_dev), st.st_ino):
                owners.add(int(f[4]))
    assert owners == {os.getpid()}, 'Foreground canonical archive lock is not owned by this process'
    owner = {'execution': 'existing canonical archive coordinator', 'pid': os.getpid(), 'canonicalArchiveLockHeld': True, 'threadId': '01a08a03-13bf-79f3-bcc8-3b311d3759f4'}
    with A.canonical_idle_guards(archive_lock_held=True):
        project = A.project_path(project)
        files, excluded = A.collect_members(project)
        with A.guarded_files(_lease_paths(A, project, files)) as guard:
            proof = authorize(A, project, files, excluded, run=run)
            assert proof, 'Exact private backup authority required'
            folder = A.BASE.parent / 'runs' / RUN
            retry_folder = Path(retry_folder)
            assert retry_folder == retry_folder.resolve() and retry_folder.parent == folder and re.fullmatch('archive-\\d{8}T\\d{6}Z', retry_folder.name) and (not retry_folder.exists()), 'Unsafe/replayed archive continuation folder'
            _, audit_path = paths(A)
            audit = dict(schemaVersion=1, kind='owner_exact_private_backup_budget_400_v1_reservation', createdAt=A.now(), projectPath=str(project), requestPath=proof['requestPath'], requestSha256=proof['requestSha256'], originalRun=run, originalRunSha256=proof['originalRunSha256'], retryFolder=str(retry_folder), inventorySha256=proof['inventorySha256'], maximumArchiveBytes=MAXIMUM, archiveOwnerProof=owner, newProductionAttempts=0, newRepairAttempts=0, newProductionGrantSeconds=0, archiveWorkerMaximumSeconds=1800, uploadsStarted=0, localFilesRemoved=0, productionBudgetException=False, diskReserveException=False)
            raw = _encoded(audit)
            guard.check()
            A._exclusive_bytes(audit_path, raw)
            return dict(auditPath=str(audit_path), auditSha256=_sha(raw), requestPath=proof['requestPath'], requestSha256=proof['requestSha256'])
