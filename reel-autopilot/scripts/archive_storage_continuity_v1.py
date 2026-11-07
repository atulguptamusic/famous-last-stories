"""Read-only eligibility for already archived, published storage recovery.

No network requests, uploads or unlink operations live here. The caller retains
the existing full private readback, idle locks, file leases and manifest journal.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat


CONTINUATION_RUN = '20261019T161506Z'
CONTINUATION_PROJECT = 'remotion-auto-prince-cellphone-answer-' + CONTINUATION_RUN
HISTORY_DIRECTORY = 'creative-repair-continuation-preserved'
TECHNICAL_HISTORY_DIRECTORY = 'initial-technical-completion-preserved'
HISTORY_DIRECTORIES = {HISTORY_DIRECTORY, TECHNICAL_HISTORY_DIRECTORY}
HISTORY_MEDIA = {'.mp4', '.m4a', '.mp3', '.wav', '.png', '.jpg', '.jpeg', '.webp'}
TECHNICAL_POLICY = 'owner_creation_scoped_technical_reallocation_v1'


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _private_json(C, path, root, maximum=1024**2):
    path = Path(path)
    info = path.lstat()
    _require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
             and info.st_nlink == 1 and stat.S_IMODE(info.st_mode) == 0o600,
             'Private storage continuity evidence is required')
    raw = C._owned_request_bytes(path, root, maximum, 'Storage continuity evidence')
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def _published_receipt_data(C, path, project, manifest):
    """A sealed data receipt may keep its original 0664 mode; never chmod it.

    This is not an authority reader. The canonical private run, sealed private
    archive manifest and publication receipt digest must bind these exact bytes.
    """
    _require(path == project / 'publish/final-receipt.json' and path.resolve() == path,
             'Published receipt data path differs')
    fields = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns', 'st_mode', 'st_uid', 'st_gid', 'st_nlink')
    signature = lambda value: tuple(getattr(value, key) for key in fields)
    before = path.lstat()
    _require(stat.S_ISREG(before.st_mode) and before.st_uid == os.geteuid()
             and before.st_gid == os.getegid() and before.st_nlink == 1
             and not before.st_mode & 0o002 and 0 < before.st_size <= 512 * 1024,
             'Published receipt data ownership or bounds differ')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as source:
        _require(signature(os.fstat(source.fileno())) == signature(before),
                 'Published receipt data changed while opening')
        raw = source.read(512 * 1024 + 1)
        _require(len(raw) == before.st_size
                 and signature(os.fstat(source.fileno())) == signature(before)
                 and signature(path.lstat()) == signature(before),
                 'Published receipt data changed while reading')
    digest = hashlib.sha256(raw).hexdigest()
    member = next((row for row in manifest['files'] if row['path'] == 'publish/final-receipt.json'), None)
    _require(member is not None and member['hashes']['sha256'] == digest
             and member['hashes']['size'] == len(raw)
             and manifest['publication']['receipt_sha256'] == digest,
             'Published receipt data differs from its immutable archive seal')
    return json.loads(raw), digest


def _recorded_route_ok(C, project, route, binding):
    """Use the frozen historical validator, never a live routing exception."""
    path = C.ROOT / 'scripts/normal_route_policy.py'
    spec = importlib.util.spec_from_file_location('fls_archive_storage_recorded_route_v1', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.recorded_route_ok(project, route, binding) is True


def verified_story_route(C, run, project, manifest, story):
    """Match normal/test receipts to the actual published run and frozen policy."""
    route = story.get('uploadRoute', {})
    final = run.get('receipt', {})
    direct_keys = [key for key in ('normalRoutePolicy', 'oneRunDirectRoute')
                   if final.get(key) is not None or run.get(key) is not None or story.get(key) is not None]
    if not direct_keys:
        authorization = C.read(C.ROOT / 'config/facebook-stories-authorization.json')
        _require(route.get('country') == 'US' and route.get('expected_ip_matched') is True
                 and route.get('ip') == authorization.get('requiredExitIp'),
                 'Complete verified US Story coverage is required before derived offload')
        return {'mode': 'legacy_verified_us'}
    _require(len(direct_keys) == 1, 'Conflicting archived Story route bindings')
    key = direct_keys[0]
    binding = final.get(key)
    _require(isinstance(binding, dict) and set(binding) == {'path', 'sha256'}
             and binding == run.get(key) == story.get(key), 'Archived Story route binding differs')
    canonical, _ = _private_json(C, C.ROOT / 'runs' / run['id'] / 'run.json', C.ROOT / 'runs')
    actual, actual_sha = _published_receipt_data(C, project / 'publish/final-receipt.json', project, manifest)
    _require(canonical == run and actual == final
             and actual_sha == manifest['publication']['receipt_sha256']
             and final.get('runId') == run['id']
             and final.get('sha256') == run.get('videoSha256') == manifest['publication']['video_sha256']
             and final.get('facebook') == manifest['publication']['facebook']
             == 'https://www.facebook.com/reel/' + str(story.get('sourceReelVideoId')) + '/',
             'Archived Story and final publication identities differ')
    for proof in (route, final.get('uploadRoutes', {}).get('facebook'),
                  final.get('uploadRoutes', {}).get('youtube')):
        _require(_recorded_route_ok(C, project, proof, binding), 'Archived direct route proof differs')
    return {'mode': key, 'binding': binding}


def continuation_media_paths(C, helper, run, project, manifest, keep):
    """Only this exact immutable historical relocation map adds media candidates.

    Metadata is never selected. Original acquired sources and current retained
    images remain outside this class. Every candidate is a sealed archive member
    whose original media name, byte count and SHA256 match the protected journal.
    """
    reservation = run.get('creativeRepairContinuation')
    if not reservation:
        return set(), None
    _require(run.get('id') == CONTINUATION_RUN and project == C.WORK / CONTINUATION_PROJECT,
             'Unsupported historical continuation scope')
    directory = project / HISTORY_DIRECTORY
    info = directory.lstat()
    _require(directory.resolve() == directory and stat.S_ISDIR(info.st_mode)
             and info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o700,
             'Historical continuation directory must remain private')
    audit_path = directory / 'audit.json'
    audit, audit_sha = _private_json(C, audit_path, project)
    _require(reservation.get('auditPath') == str(audit_path)
             and reservation.get('auditSha256') == audit_sha
             and reservation.get('normalReturn') is True
             and reservation.get('interruptionClaimed') is False
             and all(type(reservation.get(key)) is int and reservation[key] == 0
                     for key in ('newProductionAttempts', 'newRepairAttempts', 'newGrantSeconds')),
             'Historical continuation reservation differs')
    request_path = C.ROOT / 'state/creative-repair-continuations' / (run['id'] + '.json')
    request_parent = request_path.parent.lstat()
    _require(request_path.parent.resolve() == request_path.parent
             and stat.S_ISDIR(request_parent.st_mode) and request_parent.st_uid == os.geteuid()
             and stat.S_IMODE(request_parent.st_mode) == 0o700,
             'Historical continuation request directory must remain private')
    request, request_sha = _private_json(C, request_path, request_path.parent)
    _require(reservation.get('requestPath') == str(request_path)
             and reservation.get('requestSha256') == request_sha == audit.get('requestSha256')
             and request.get('runId') == run['id'] and request.get('projectPath') == str(project)
             and request.get('kind') == 'standing_creative_repair_clarification'
             and request.get('authorized') is True and request.get('allowPublication') is False
             and request.get('qualityExceptionUsed') is False,
             'Historical continuation request differs')
    snapshot = audit.get('originalSnapshot', {})
    original_snapshot = request.get('snapshot', {})
    _require(audit.get('status') == 'PRESERVED' and audit.get('schemaVersion') == 1
             and audit.get('normalReturn') is True and audit.get('interruptionClaimed') is False
             and audit.get('newGrantSeconds') == 0
             and {key: value for key, value in snapshot.items() if key != 'preserve'}
             == {key: value for key, value in original_snapshot.items() if key != 'preserve'},
             'Historical continuation audit differs from original request')
    rows = snapshot.get('preserve')
    originals = original_snapshot.get('preserve')
    _require(isinstance(rows, dict) and isinstance(originals, dict)
             and 1 <= len(rows) <= 1024 and set(rows) == set(originals),
             'Historical continuation map is malformed')
    immutable = snapshot.get('originalSourcesSha256')
    _require(isinstance(immutable, dict) and immutable, 'Immutable source identities are required')
    members = {row['path']: row for row in manifest['files']}
    audit_member = members.get(HISTORY_DIRECTORY + '/audit.json')
    _require(audit_member is not None and audit_member['hashes']['sha256'] == audit_sha,
             'Historical continuation audit is not archive covered')
    result = set()
    for index, (original, row) in enumerate(rows.items()):
        original_path = Path(original)
        expected_relative = HISTORY_DIRECTORY + '/artifact-' + str(index)
        expected = project / expected_relative
        _require(isinstance(row, dict) and isinstance(originals[original], dict)
                 and set(row) == set(originals[original]) | {'preservedPath', 'preservation', 'state'}
                 and {key: value for key, value in row.items()
                      if key not in {'preservedPath', 'preservation', 'state'}} == originals[original]
                 and row.get('preservedPath') == str(expected) and row.get('state') == 'PRESERVED_VERIFIED'
                 and isinstance(row.get('sha256'), str) and re.fullmatch(r'[0-9a-f]{64}', row['sha256'])
                 and type(row.get('bytes')) is int and row['bytes'] > 0,
                 'Historical continuation member mapping differs')
        member = members.get(expected_relative)
        _require(member is not None and member['hashes']['sha256'] == row['sha256']
                 and member['hashes']['size'] == row['bytes'],
                 'Historical continuation member is not archive covered')
        if row.get('preservation') != 'same_filesystem_rename':
            _require(row.get('preservation') == 'verified_small_baseline_copy',
                     'Unknown historical preservation class')
            continue
        _require(original_path.is_absolute() and original_path.is_relative_to(project)
                 and original_path.suffix.lower() in HISTORY_MEDIA
                 and original not in immutable, 'Historical media aliases an immutable acquired source')
        relative = original_path.relative_to(project)
        _require('..' not in relative.parts
                 and (relative.parts[0] in {'qa', 'review', 'research', 'output', 'render', 'repair'}
                      or str(relative) == 'public/audio/final-mix.m4a'),
                 'Historical media original path is outside the reviewed class')
        if expected_relative in keep or member.get('offloaded_at') or member['signature']['nlink'] != 1:
            continue
        _require(member['signature']['uid'] == os.geteuid()
                 and stat.S_ISREG(member['signature']['mode'])
                 and not member['signature']['mode'] & 0o002,
                 'Historical continuation media ownership or mode differs')
        helper.safe_member(project, expected_relative)
        _require(helper.signature(expected) == helper.expected_local(member)['signature']
                 and helper.hashes(expected) == helper.expected_local(member)['hashes'],
                 'Historical continuation media changed')
        result.add(expected_relative)
    return result, {'auditPath': str(audit_path), 'auditSha256': audit_sha,
                    'requestPath': str(request_path), 'requestSha256': request_sha,
                    'runId': run['id'], 'projectPath': str(project)}


def technical_completion_media_paths(C, helper, run, project, manifest, keep, *, storage_only_inactive_blocked=False):
    """Exact second journal, after successful technical completion and release.

    Only renamed historical QA/output media can be selected. The immutable
    source/design/public/history set, copied reports and current evidence stay
    protected; no new extension class or upload is introduced.
    """
    reservation = run.get('initialTechnicalCompletion')
    if not reservation:
        return set(), None
    _require(run.get('id') == CONTINUATION_RUN and project == C.WORK / CONTINUATION_PROJECT,
             'Unsupported technical history scope')
    directory = project / TECHNICAL_HISTORY_DIRECTORY
    info = directory.lstat()
    _require(directory.resolve() == directory and stat.S_ISDIR(info.st_mode)
             and info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o700,
             'Technical history directory must remain private')
    audit_path = directory / 'audit.json'
    audit, audit_sha = _private_json(C, audit_path, project)
    expected_outcome = 'BLOCKED' if storage_only_inactive_blocked else 'READY'
    if storage_only_inactive_blocked:
        _require(run.get('status') == 'BLOCKED' and run.get('producerPhaseActive') is False,
                 'Working history storage requires an inactive blocked run')
    _require(reservation.get('auditPath') == str(audit_path)
             and reservation.get('auditSha256') == audit_sha
             and reservation.get('policy') == TECHNICAL_POLICY
             and reservation.get('outcome') == expected_outcome and reservation.get('publicationAuthorized') is False
             and reservation.get('interruptionClaimed') is False
             and type(reservation.get('allocatedTechnicalSeconds')) is int
             and reservation['allocatedTechnicalSeconds'] == 3177
             and reservation.get('allocatedTechnicalSecondsRemaining') == 0
             and all(type(reservation.get(key)) is int and reservation[key] == 0
                     for key in ('newProductionAttempts', 'newAutomaticRepairAttempts')),
             'Technical history reservation differs')
    request_path = C.ROOT / 'state/initial-technical-completions' / (run['id'] + '.json')
    request_parent = request_path.parent.lstat()
    _require(request_path.parent.resolve() == request_path.parent
             and stat.S_ISDIR(request_parent.st_mode) and request_parent.st_uid == os.geteuid()
             and stat.S_IMODE(request_parent.st_mode) == 0o700,
             'Technical history request directory must remain private')
    request, request_sha = _private_json(C, request_path, request_path.parent)
    _require(reservation.get('requestPath') == str(request_path)
             and reservation.get('requestSha256') == request_sha == audit.get('requestSha256')
             and request.get('schemaVersion') == 1 and request.get('runId') == run['id']
             and request.get('projectPath') == str(project) and request.get('kind') == TECHNICAL_POLICY
             and request.get('authorized') is True and request.get('allowPublication') is False
             and request.get('qualityExceptionUsed') is False
             and request.get('maximumCompletions') == 1 and request.get('allocatedTechnicalSeconds') == 3177
             and all(type(request.get(key)) is int and request[key] == 0
                     for key in ('newProductionAttempts', 'newAutomaticRepairAttempts')),
             'Technical history request differs')
    snapshot = request.get('snapshot', {})
    timing = snapshot.get('timing', {})
    _require(audit.get('status') == 'PRESERVED' and audit.get('kind') == TECHNICAL_POLICY
             and audit.get('originalSnapshot') == snapshot
             and timing.get('policy') == TECHNICAL_POLICY
             and timing.get('allocatedTechnicalSeconds') == 3177
             and timing.get('interruptionClaimed') is False
             and all(reservation.get(key) == value for key, value in timing.items()),
             'Technical history snapshot differs')
    rows = audit.get('entries')
    originals = snapshot.get('preserve')
    immutable = snapshot.get('immutableSha256')
    _require(isinstance(rows, dict) and isinstance(originals, dict)
             and 1 <= len(rows) <= 1024 and set(rows) == set(originals)
             and isinstance(immutable, dict) and immutable,
             'Technical history map or immutable source set is malformed')
    members = {row['path']: row for row in manifest['files']}
    audit_member = members.get(TECHNICAL_HISTORY_DIRECTORY + '/audit.json')
    _require(audit_member is not None and audit_member['hashes']['sha256'] == audit_sha,
             'Technical history audit is not archive covered')
    result = set()
    for index, (original, row) in enumerate(rows.items()):
        original_path = Path(original)
        expected_relative = TECHNICAL_HISTORY_DIRECTORY + '/artifact-' + str(index)
        expected = project / expected_relative
        _require(isinstance(row, dict) and isinstance(originals[original], dict)
                 and set(row) == set(originals[original]) | {'preservedPath', 'operation', 'state'}
                 and {key: value for key, value in row.items()
                      if key not in {'preservedPath', 'operation', 'state'}} == originals[original]
                 and row.get('preservedPath') == str(expected) and row.get('state') == 'PRESERVED_VERIFIED'
                 and isinstance(row.get('sha256'), str) and re.fullmatch(r'[0-9a-f]{64}', row['sha256'])
                 and type(row.get('bytes')) is int and row['bytes'] > 0,
                 'Technical history member mapping differs')
        member = members.get(expected_relative)
        _require(member is not None and member['hashes']['sha256'] == row['sha256']
                 and member['hashes']['size'] == row['bytes'],
                 'Technical history member is not archive covered')
        if row.get('operation') != 'rename':
            _require(row.get('operation') == 'copy', 'Unknown technical history operation')
            continue
        _require(original_path.is_absolute() and original_path.is_relative_to(project)
                 and original_path.suffix.lower() in HISTORY_MEDIA and original not in immutable,
                 'Technical history aliases an immutable input')
        relative = original_path.relative_to(project)
        _require('..' not in relative.parts and relative.parts[0] in {'qa', 'output'},
                 'Technical historical media original path is outside QA/output')
        if expected_relative in keep or member.get('offloaded_at') or member['signature']['nlink'] != 1:
            continue
        _require(member['signature']['uid'] == os.geteuid()
                 and stat.S_ISREG(member['signature']['mode']) and not member['signature']['mode'] & 0o002,
                 'Technical history media ownership or mode differs')
        helper.safe_member(project, expected_relative)
        _require(helper.signature(expected) == helper.expected_local(member)['signature']
                 and helper.hashes(expected) == helper.expected_local(member)['hashes'],
                 'Technical history media changed')
        result.add(expected_relative)
    return result, {'auditPath': str(audit_path), 'auditSha256': audit_sha,
                    'requestPath': str(request_path), 'requestSha256': request_sha,
                    'runId': run['id'], 'projectPath': str(project)}
