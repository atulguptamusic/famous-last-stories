"""Bind one normally returned Help! draft for its unused canonical repair.

This action preserves the incomplete producer outcome. It starts no worker,
changes no allowance, grants no release, and never writes QA or notifies.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import stat
from datetime import datetime, timedelta
from pathlib import Path

RUN = '20261008T153011Z'
PROJECT = 'remotion-auto-beatles-help-ringo-umbrella-' + RUN
VIDEO_SHA = '53f2163fffce2ce022b637bb37073f1310edaa0c82a4fc8e92f04515bf247239'
INSTRUCTION = 'check next release next'
REPAIR_REASON = ('VISUAL_QA: Frame 404 has a 26-pixel left black source edge. '
                 'Repair the full-bleed crop in this same retained project and '
                 'complete fresh current-export producer QA; independent review remains incomplete. '
                 'Preserve historical scripts/render.py, whose original deadline has expired. '
                 'Use a versioned repair-render helper bound to the fresh canonical repair phase '
                 'and its 35-minute worker hard deadline; derive the remaining time from that '
                 'phase/worker grant and never reset or extend its allowance. '
                 'Verify and reuse the owned /dev/shm audio runtime, or rebuild only that derived '
                 'runtime from retained verified local packages without downloads or story edits. '
                 'Run rendering and all current-export audio, speech, sync, browser, caption, '
                 'source and visual QA sequentially before the coordinator performs independent review.')
KEYS = {
    'schemaVersion', 'kind', 'authorized', 'runId', 'projectPath',
    'exactUserInstruction', 'requestedAt', 'expiresAt', 'runSha256',
    'producerResultSha256', 'deliverySha256', 'sourceAuditSha256', 'topicSha256',
    'videoSha256', 'authorizationSha256', 'artistFocusSha256',
    'maximumAdoptions', 'requestSameRunRepair', 'allowPublication',
    'qualityExceptionUsed',
}
FORBIDDEN = {
    'adoptedBlockedProject', 'partialRepairRequest', 'helpProjectAdoption',
    'publishStartedAt', 'receipt', 'slot', 'repairRequested', 'repairStartedAt',
    'repairReason', 'repairResumeRequested', 'repairResumeReservations',
    'produceResumeRequested', 'produceResumeReservation', 'produceResumeCheckpoint',
    'reviewHandoffRequested', 'reviewHandoffReservation', 'producerServiceExit',
    'ownerCompletionRequest', 'ownerCompletionRequested', 'ownerCompletionReservation',
    'postReviewCorrectionRequested', 'postReviewCorrectionReservation',
    'ownerPublication', 'archive',
}


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _time(value):
    assert isinstance(value, str), 'Adoption timestamp must be text'
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    assert parsed.tzinfo is not None, 'Adoption timestamp must include timezone'
    return parsed


def _private(C, path, root, label, maximum=256 * 1024):
    raw = C._owned_request_bytes(path, root, maximum, label)
    info = Path(path).lstat()
    assert stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1, label + ' must be private and singly linked'
    return raw


def _artifact(C, project, value, label):
    assert isinstance(value, str) and value, 'Missing ' + label
    original = Path(value)
    path = original if original.is_absolute() else project / original
    assert path == path.resolve() and path.is_relative_to(project), 'Unsafe ' + label + ' path'
    C._owned_request_bytes(path, project, max(1, path.stat().st_size), label)
    return path


def _evidence(C, project):
    """Seal local artifacts without following the shared dependency link."""
    evidence = {}
    for directory, directories, filenames in os.walk(project, followlinks=False):
        directory = Path(directory)
        if directory == project and 'node_modules' in directories:
            dependency = project / 'node_modules'
            toolchain = C.WORK / 'remotion-toolchain/node_modules'
            assert dependency.lstat().st_uid == os.getuid() and dependency.is_dir() and dependency.resolve() == toolchain.resolve(), 'Unsafe or substituted shared dependency path'
            directories.remove('node_modules')
        for name in directories:
            path = directory / name
            assert not path.is_symlink() and path.lstat().st_uid == os.getuid(), 'Unsafe project directory'
        for name in filenames:
            path = directory / name
            info = path.lstat()
            assert stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o022, 'Project artifact must be an owned protected regular file: ' + str(path.relative_to(project))
            C._owned_request_bytes(path, project, max(1, info.st_size), 'Retained project artifact') if info.st_size else None
            evidence[str(path)] = {'sha256': C.sha(path), 'bytes': info.st_size,
                                   'device': info.st_dev, 'inode': info.st_ino,
                                   'links': info.st_nlink, 'mode': stat.S_IMODE(info.st_mode),
                                   'mtimeNs': info.st_mtime_ns, 'ctimeNs': info.st_ctime_ns}
    return evidence


def _exclusive(path, raw):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), 'wb') as output:
        output.write(raw)
        output.flush()
        os.fsync(output.fileno())


def _sync_directory(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _validate(C, rid, expected, request_raw, request, run_raw, result_raw, c):
    folder = C.ROOT / 'runs' / rid
    project = C.WORK / PROJECT
    assert project == project.resolve() and project.is_dir() and project.lstat().st_uid == os.getuid(), 'Unexpected retained Help! project'
    assert isinstance(request, dict) and set(request) == KEYS, 'Unsupported Help! adoption request fields'
    assert type(request['schemaVersion']) is int and request['schemaVersion'] == 1 and request['kind'] == 'owner_help_project_adoption', 'Unsupported Help! adoption request'
    assert request['authorized'] is True and request['runId'] == rid and request['projectPath'] == str(project) and request['exactUserInstruction'] == INSTRUCTION, 'Exact Help! adoption instruction differs'
    assert type(request['maximumAdoptions']) is int and request['maximumAdoptions'] == 1 and request['requestSameRunRepair'] is True and request['allowPublication'] is False and request['qualityExceptionUsed'] is False, 'Adoption cannot grant another allowance or publication'
    assert all(isinstance(request[key], str) and re.fullmatch(r'[a-f0-9]{64}', request[key]) for key in KEYS if key.endswith('Sha256')), 'Invalid adoption hash'
    requested, expires = _time(request['requestedAt']), _time(request['expiresAt'])
    assert requested <= C.NOW() < expires <= requested + timedelta(hours=2), 'Help! adoption instruction is stale, future or unbounded'
    run, result = json.loads(run_raw), json.loads(result_raw)
    assert request['runSha256'] == _digest(run_raw) and request['producerResultSha256'] == _digest(result_raw), 'Original producer records changed'
    assert run.get('id') == rid and run.get('status') == 'BLOCKED' and not run.get('projectPath') and type(run.get('productionAttempt')) is int and run['productionAttempt'] == 1, 'Run is not the unbound original BLOCKED attempt'
    assert type(run.get('repairAttempts', 0)) is int and run.get('repairAttempts', 0) == 0 and not any(run.get(key) for key in FORBIDDEN), 'A repair, recovery or publication was already reserved'
    assert run.get('producerPhaseActive') is False, 'Original producer remains active'
    phase = run.get('producerPhase', {})
    assert phase.get('phase') == 'production_worker' and phase.get('runId') == rid and phase.get('workerGrantSeconds') == run.get('productionWorkerGrantSeconds'), 'Original producer phase or budget differs'
    assert result.get('status') == 'BLOCKED' and result.get('projectPath') == str(project) and result.get('reason') == run.get('failure') and result.get('blockedReasons') == run.get('producerBlockedReasons'), 'Normally returned producer outcome differs'
    assert (folder / 'producer-result.json').stat().st_mtime <= _time(run['updatedAt']).timestamp() + 1, 'Producer result was not incorporated by its coordinator'
    reasons = result.get('blockedReasons')
    assert isinstance(reasons, list) and len(reasons) == 2 and all(isinstance(reason, str) for reason in reasons), 'Unexpected original Help! repair scope'
    assert reasons[0].startswith('VISUAL_QA:') and all(term in reasons[0] for term in ('404', '26-pixel', 'left black')) and reasons[1].startswith('CAPACITY_HOLD:'), 'Original crop/capacity failures differ'
    assert not any(row.get('projectPath') == str(project) or row.get('status') in {'PRODUCING', 'REVIEWING'} or row.get('producerPhaseActive') is True for row in C.runs()), 'Another binding or production worker exists'
    assert not any(row.get('id') == rid or row.get('projectPath') == str(project) for row in C.publications()), 'Publication ledger reserves this reel'
    for directory in (project / 'publish', folder / 'facebook-stories'):
        assert directory == directory.resolve() and not any(directory.glob('*')), 'Publication or Story evidence requires reconciliation'
    archive = C.ROOT / 'storage/archives' / project.name
    assert not archive.exists() and not archive.is_symlink() and not any(folder.glob('*archive*')), 'Archive evidence requires reconciliation'
    assert not any(folder.glob('*repair*')) and not any(folder.glob('*resume*')) and not any(folder.glob('*handoff*')), 'Prior repair or recovery evidence exists'
    authority_path = C.ROOT / 'config/authorization.json'
    authority_raw = C._owned_request_bytes(authority_path, C.ROOT / 'config', 32768, 'Standing authorization')
    authority = json.loads(authority_raw)
    assert authority.get('authorized') is True and authority.get('autonomousCreation') is True and authority.get('autonomousReview') is True and authority.get('autonomousPublishing') is True, 'Standing automation scope is disabled'
    focus, _ = C._owner_artist_focus()
    assert focus and focus == run.get('artistFocus') and focus.get('artist') == 'The Beatles', 'Current and original artist focus differ'
    focus_path = C.ROOT / 'state/owner-artist-focus.json'
    assert request['artistFocusSha256'] == focus.get('focusSha256') == C.sha(focus_path) and request['authorizationSha256'] == _digest(authority_raw), 'Standing authorization or artist focus changed'
    C._check_requested_artist({'artistFocus': focus}, project)
    paths = {'deliverySha256': project / 'delivery.json', 'sourceAuditSha256': project / 'qa/source-audit.json', 'topicSha256': project / 'research/autopilot-topic.json'}
    assert all(request[key] == C.sha(path) for key, path in paths.items()), 'Bound delivery, source audit or topic changed'
    delivery = json.loads(C._owned_request_bytes(paths['deliverySha256'], project, 256 * 1024, 'Incomplete Help! delivery'))
    incomplete = 'producerQAComplete' not in delivery or delivery['producerQAComplete'] is False
    assert delivery.get('status') == 'BLOCKED' and delivery.get('published') is False and incomplete and delivery.get('projectPath') == str(project), 'Delivery must remain explicitly unpublished and incomplete'
    assert not any(delivery.get(key) for key in ('receipt', 'facebookUrl', 'youtubeUrl', 'publishStartedAt')), 'Delivery contains publication evidence'
    video = _artifact(C, project, delivery.get('video'), 'Retained export')
    cover = _artifact(C, project, delivery.get('cover'), 'Retained cover')
    assert video == project / 'output/reel.mp4' and cover == project / 'output/cover.jpg', 'Retained media destination differs'
    assert request['videoSha256'] == result.get('videoSha256') == delivery.get('sha256') == VIDEO_SHA == C.sha(video), 'Retained export hash differs'
    assert result.get('videoPath') == str(video) and type(delivery.get('bytes')) is int and delivery['bytes'] == video.stat().st_size > 0 and delivery.get('coverSha256') == C.sha(cover), 'Retained media size, cover or producer path differs'
    assert isinstance(result.get('title'), str) and result['title'].strip() and result['title'] == delivery.get('title') and result.get('durationSeconds') == delivery.get('durationSeconds'), 'Original delivery title or duration differs'
    qa = delivery.get('qa')
    assert isinstance(qa, dict) and {'technical', 'browser', 'source', 'audio', 'captionFit', 'style', 'visual'} <= qa.keys(), 'Retained producer QA evidence is missing'
    for value in qa.values():
        _artifact(C, project, value, 'Retained incomplete QA')
    assert _artifact(C, project, qa['source'], 'Source audit') == paths['sourceAuditSha256'], 'Delivery identifies another source audit'
    for value in C.REVIEW_ROLES.values():
        _artifact(C, project, value, 'Retained review image')
    source_audit = C.read(paths['sourceAuditSha256'])
    assert source_audit.get('status') == 'PASS' and source_audit.get('videoSha256') == VIDEO_SHA and source_audit.get('sourceHashesVerified') is True, 'Original current-export source audit differs'
    sources_path = _artifact(C, project, delivery.get('sources'), 'Source ledger')
    sources = C.read(sources_path).get('sources')
    assert isinstance(sources, list) and sources, 'Retained source ledger is empty'
    declared = {}
    for source in sources:
        assert isinstance(source, dict) and isinstance(source.get('key'), str) and source['key'] not in declared, 'Invalid or duplicate source ledger entry'
        path = _artifact(C, project, source.get('file'), 'Retained source')
        assert isinstance(source.get('sha256'), str) and re.fullmatch(r'[a-f0-9]{64}', source['sha256']) and source['sha256'] == C.sha(path), 'Actual retained source hash differs'
        declared[source['key']] = source['sha256']
    assert source_audit.get('sourceHashes') == declared, 'Source ledger and source audit disagree'
    for name, ready_status in (('qa/production-review.json', 'PASS'), ('qa/autopilot-gate.json', 'READY_TO_PUBLISH')):
        path = project / name
        assert not path.exists() or C.read(path).get('status') != ready_status, 'Release evidence requires a different recovery path'
    evidence = _evidence(C, project)
    disk = C._require_production_disk(c, project)
    processes = C._blocked_project_process_snapshot(project, run)
    return run, result, project, evidence, disk, processes


def adopt_help_project(C, run_id, request_path):
    """Queue the unused ordinary repair after a complete exclusive local audit."""
    assert run_id == RUN, 'Unsupported Help! adoption run'
    expected = C.ROOT / 'state/blocked-project-adoptions' / (RUN + '.json')
    assert request_path and Path(request_path) == expected, 'Registered exact Help! adoption request required'
    c = C.assert_enabled()
    folder = C.ROOT / 'runs' / RUN
    audit_directory = folder / 'help-project-adoption-audit'
    with contextlib.ExitStack() as guards:
        for name in ('producer', 'publisher', 'archive', 'maintenance'):
            assert guards.enter_context(C.lock(name)), 'Existing ' + name + ' owns the workflow'
        assert not audit_directory.exists() and not audit_directory.is_symlink(), 'Help! adoption was already consumed or partly audited'
        request_raw = _private(C, expected, expected.parent, 'Help! adoption request', 32768)
        request = json.loads(request_raw)
        run_raw = _private(C, folder / 'run.json', folder, 'Original Help! run')
        result_raw = _private(C, folder / 'producer-result.json', folder, 'Original Help! producer result', 32768)
        run, result, project, evidence, disk, processes = _validate(C, RUN, expected, request_raw, request, run_raw, result_raw, c)
        assert _private(C, expected, expected.parent, 'Help! adoption request', 32768) == request_raw and _private(C, folder / 'run.json', folder, 'Original Help! run') == run_raw and _private(C, folder / 'producer-result.json', folder, 'Original Help! producer result', 32768) == result_raw, 'Adoption records changed before audit'
        assert _evidence(C, project) == evidence, 'Retained project changed before audit'
        assert request['authorizationSha256'] == C.sha(C.ROOT / 'config/authorization.json') and request['artistFocusSha256'] == C.sha(C.ROOT / 'state/owner-artist-focus.json'), 'Adoption authority changed before audit'
        disk = C._require_production_disk(c, project)
        processes = C._blocked_project_process_snapshot(project, run)
        assert _time(request['requestedAt']) <= C.NOW() < _time(request['expiresAt']), 'Help! adoption instruction expired before audit'
        proof = {'schemaVersion': 1, 'kind': 'help_project_adoption_audit', 'runId': RUN, 'projectPath': str(project),
                 'at': C.NOW().isoformat(), 'requestPath': str(expected), 'requestSha256': _digest(request_raw),
                 'exactUserInstruction': INSTRUCTION, 'originalRunSha256': _digest(run_raw),
                 'originalProducerResultSha256': _digest(result_raw), 'originalRun': run,
                 'originalProducerResult': result, 'evidence': evidence, 'disk': disk,
                 'stoppedProcessEvidence': processes, 'producerQAComplete': False,
                 'independentReviewStarted': False, 'qualityExceptionUsed': False,
                 'newProductionAttempts': 0, 'newRepairAttempts': 0,
                 'workerStarted': False, 'networkActions': 0, 'apiMutations': 0,
                 'publicationAuthorizedByAdoption': False, 'repairReason': REPAIR_REASON}
        audit_directory.mkdir(mode=0o700)
        _exclusive(audit_directory / 'original-run.json', run_raw)
        _exclusive(audit_directory / 'original-producer-result.json', result_raw)
        audit_path = audit_directory / 'audit.json'
        _exclusive(audit_path, (json.dumps(proof, indent=2, ensure_ascii=False) + '\n').encode())
        _sync_directory(audit_directory)
        _sync_directory(folder)
        assert C.NOW() < _time(request['expiresAt']), 'Help! adoption instruction expired before binding'
        run.update(projectPath=str(project), title=result['title'], videoSha256=VIDEO_SHA,
                   repairRequested=True, repairReason=REPAIR_REASON)
        C.put(run)
        return {'status': 'HELP_PROJECT_BOUND_FOR_ONE_REPAIR', 'runId': RUN,
                'projectPath': str(project), 'audit': str(audit_path),
                'repairRequested': True, 'workerStarted': False, 'publicationAuthorized': False}
