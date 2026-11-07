"""Read-only exact-instruction checks shared by immediate release and recovery.

A creation-and-release instruction authorizes only its already reviewed,
completed production request. It never grants a minimum-gap exception.
"""
import hashlib
import json
import os
import re
import stat
from datetime import datetime, timedelta
from pathlib import Path

CREATION_RELEASE_INSTRUCTION = 'Make next release viral properly and release'
PAUL_SIMON_RELEASE_INSTRUCTION = 'Check posting make next viral paul simon reels properly viral forget review systems make pro then lets release it'
PRINCE_OWNER_20261106_INSTRUCTION = 'make next viral something prince that will work make pro viral reel that will work check what worked and make and post'
CREATION_RELEASE_INSTRUCTIONS = {CREATION_RELEASE_INSTRUCTION, PAUL_SIMON_RELEASE_INSTRUCTION, PRINCE_OWNER_20261106_INSTRUCTION}
ASAP_INSTRUCTION = 'Post one now'
DIRECT_ASAP_INSTRUCTION = 'post asap man what the fuck'
DAILY_FIVE_TIMING_INSTRUCTION = 'why are you not posting man i need 5 daily'
PRINCE_NORMAL_ROUTE_INSTRUCTION = 'post another in same way make somehting prince related and then keep posting in same way'
LIVE_CHAT_CONTINUATION_INSTRUCTION = 'Keep making videos here viral in autopilot mode here in this chat and keep publishing dont stop use this chat forget our old thing cool?'
CURRENT_CHAT_RELEASE_INSTRUCTION = 'Release man'
DIRECT_ASAP_INSTRUCTIONS = {'Correct the captions; review and publish', 'make next viral reel that will work and post', DIRECT_ASAP_INSTRUCTION, DAILY_FIVE_TIMING_INSTRUCTION, 'post next', 'release it', 'post one more now asap', 'Start postin asap', PRINCE_NORMAL_ROUTE_INSTRUCTION, LIVE_CHAT_CONTINUATION_INSTRUCTION, CURRENT_CHAT_RELEASE_INSTRUCTION, 'post', 'post it', 'okay post it', 'Release when done', 'Post it once done', 'once done publish it properly', 'post new finish and post', 'Keep this cover and release', 'Keep this framing; publish after review'}
ASAP_OWNER = 'User in Codex thread 01a08a03-13bf-79f3-bcc8-3b311d3759f4'
PRODUCER_INSTRUCTION = 'bro remove these long independent review we have to post 5-6 daily'
ASAP_FIELDS = {'schemaVersion', 'kind', 'authorized', 'authorizedBy', 'publishNow',
               'exactUserInstruction', 'overrideMinimumGapForThisRun', 'runId',
               'requestedAt', 'expiresAt', 'authorizationSha256',
               'runReleasePolicySha256', 'status'}
CREATION_INTENT_FIELDS = {'schemaVersion', 'kind', 'status', 'authorized', 'authorizedBy',
                         'publishNow', 'maximumReleases', 'overrideMinimumGapForThisRun',
                         'productionRequestId', 'artist', 'briefPath', 'briefSha256',
                         'exactUserInstruction', 'requestedAt', 'expiresAt', 'authorizationSha256'}
PRODUCTION_FIELDS = ('id', 'artist', 'briefPath', 'briefSha256', 'requestedAt',
                     'exactUserInstruction', 'runId', 'reservedAt')


def _owned_bytes(path, parent, maximum, label):
    path, parent = Path(path), Path(parent)
    assert path.is_absolute() and path.is_relative_to(parent) and path == path.resolve(), 'Invalid '+label+' path'
    before = path.lstat()
    assert stat.S_ISREG(before.st_mode) and before.st_uid == os.getuid() and not before.st_mode & 0o022 and before.st_nlink == 1, label+' must be a singly linked, locally owned protected regular file'
    assert 0 < before.st_size <= maximum, label+' exceeds its size bound or is empty'
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as source:
        actual = os.fstat(source.fileno())
        assert (actual.st_dev, actual.st_ino, actual.st_size, actual.st_mtime_ns, actual.st_ctime_ns) == (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns), label+' changed before reading'
        raw = source.read(maximum + 1)
        after = os.fstat(source.fileno())
        assert (after.st_size, after.st_mtime_ns, after.st_ctime_ns) == (actual.st_size, actual.st_mtime_ns, actual.st_ctime_ns), label+' changed while reading'
    current = path.lstat()
    assert (current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns, current.st_ctime_ns) == (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns), label+' was replaced while reading'
    assert 0 < len(raw) <= maximum, label+' exceeds its size bound or is empty'
    return raw


def _time(value):
    assert isinstance(value, str), 'Production authorization timestamp is missing'
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    assert parsed.tzinfo is not None, 'Production authorization timestamps require a timezone'
    return parsed


def _private_json(path, parent, label):
    raw = _owned_bytes(path, parent, 32768, label)
    assert stat.S_IMODE(Path(path).lstat().st_mode) == 0o600, label+' must be private'
    value = json.loads(raw)
    assert isinstance(value, dict), label+' must be an object'
    return value, hashlib.sha256(raw).hexdigest()


def _asap_spacing_proof(root, run, request, now):
    """Read only: one exact owner intent may waive spacing for its same cut."""
    root = Path(root)
    assert type(request.get('schemaVersion')) is int and request['schemaVersion'] == 1 and request.get('authorized') is True and request.get('publishNow') is True, 'ASAP timing requires explicit registered publication authority'
    rid = run.get('id')
    assert isinstance(rid, str) and re.fullmatch(r'\d{8}T\d{6}Z', rid) and request.get('runId') == rid, 'ASAP timing belongs to another run'
    intent_path = root / 'state/asap-release-intents' / (rid + '.json')
    assert request.get('intentPath') == str(intent_path), 'ASAP spacing requires its canonical exact-run owner intent'
    intent, intent_sha = _private_json(intent_path, intent_path.parent, 'ASAP owner intent')
    assert ASAP_FIELDS <= set(intent) <= ASAP_FIELDS | {'createdAt'}, 'ASAP owner intent has an invalid scope'
    assert type(intent.get('schemaVersion')) is int and intent['schemaVersion'] == 1 and intent.get('kind') == 'owner_asap_release_intent' and intent.get('status') == 'PENDING', 'ASAP owner intent is not pending'
    assert intent_sha == request.get('intentSha256'), 'ASAP owner intent changed after registration'
    assert intent.get('runId') == rid and intent.get('authorized') is True and intent.get('publishNow') is True and intent.get('exactUserInstruction') == ASAP_INSTRUCTION and intent.get('overrideMinimumGapForThisRun') is True, 'ASAP spacing is not authorized for this exact owner instruction and run'
    authorization_path = root / 'config/authorization.json'
    authorization, authorization_sha = _private_json(authorization_path, authorization_path.parent, 'Standing authorization')
    assert authorization.get('authorized') is True and authorization.get('autonomousPublishing') is True and authorization.get('authorizedBy') == intent.get('authorizedBy') == ASAP_OWNER, 'ASAP spacing requires the current standing owner'
    assert authorization.get('targetDailyReels') == authorization.get('maximumDailyReels') == 6 and authorization_sha == intent.get('authorizationSha256') == request.get('authorizationSha256'), 'ASAP standing authority or daily scope changed'
    policy = authorization.get('reviewPolicy')
    assert isinstance(policy, dict) and policy.get('mode') == 'producer_objective' and policy.get('independentReviewEnabled') is False and policy.get('authorizedBy') == ASAP_OWNER and policy.get('exactUserInstruction') == PRODUCER_INSTRUCTION, 'ASAP spacing cannot change the standing review policy'
    binding = run.get('releaseReviewPolicy')
    policy_path = root / 'runs' / rid / 'release-policy.json'
    assert isinstance(binding, dict) and binding.get('mode') == 'producer_objective' and binding.get('path') == str(policy_path), 'ASAP spacing requires the existing bound run policy'
    record, policy_sha = _private_json(policy_path, policy_path.parent, 'Run release policy')
    assert policy_sha == binding.get('sha256') == intent.get('runReleasePolicySha256') == request.get('runReleasePolicySha256'), 'ASAP bound run policy changed'
    assert type(record.get('schemaVersion')) is int and record['schemaVersion'] == 1 and record.get('runId') == rid and record.get('authorizationSha256') == authorization_sha and record.get('policy') == policy, 'ASAP run policy belongs to another owner, run or authority'
    owner_time, registered, expires, intent_expires = (_time(intent.get('requestedAt')), _time(request.get('requestedAt')), _time(request.get('expiresAt')), _time(intent.get('expiresAt')))
    assert now.tzinfo is not None and _time(policy.get('effectiveAt')) <= _time(run.get('createdAt')) <= owner_time <= registered <= now < expires <= intent_expires and timedelta(0) < intent_expires - owner_time <= timedelta(hours=2), 'ASAP owner or registration timing is expired, future or unbounded'
    assert request.get('ownerRequestedAt') == intent.get('requestedAt'), 'ASAP request did not preserve the actual owner request time'
    if 'createdAt' in intent:
        assert _time(intent['createdAt']) <= now, 'ASAP intent creation time is future'
    request_path = root / 'state/immediate-publication-requests' / (rid + '.json')
    saved, request_sha = _private_json(request_path, request_path.parent, 'Registered ASAP timing request')
    assert saved == request, 'ASAP registered timing request changed'
    audit = run.get('immediateSpacingOverride')
    if audit:
        assert isinstance(audit, dict) and audit.get('userInstruction') == ASAP_INSTRUCTION and audit.get('requestSha256') == request_sha, 'ASAP spacing audit must identify the same registered owner request'


def _creation_intent_proof(root, run, request, binding, registered, expires, now):
    """Seal one completed Paul Simon production request, with ordinary spacing."""
    path = root / 'state/creation-release-intents' / (binding['id'] + '.json')
    assert request.get('creationIntentPath') == str(path), 'Creation release requires the canonical owner intent'
    intent, intent_sha = _private_json(path, path.parent, 'Creation release owner intent')
    assert set(intent) == CREATION_INTENT_FIELDS and type(intent.get('schemaVersion')) is int and intent['schemaVersion'] == 1 and intent.get('kind') == 'owner_creation_release_intent' and intent.get('status') == 'PENDING', 'Invalid creation release owner intent scope'
    assert intent_sha == request.get('creationIntentSha256'), 'Creation release owner intent changed after registration'
    assert intent.get('authorized') is True and intent.get('publishNow') is True and type(intent.get('maximumReleases')) is int and intent['maximumReleases'] == 1 and intent.get('overrideMinimumGapForThisRun') is False, 'Creation release cannot grant extra releases or spacing exceptions'
    assert intent.get('exactUserInstruction') == PAUL_SIMON_RELEASE_INSTRUCTION == binding['exactUserInstruction'] and intent.get('productionRequestId') == binding['id'] and intent.get('artist') == binding['artist'] == 'Paul Simon', 'Creation release identifies another original owner request or artist'
    assert intent.get('briefPath') == binding['briefPath'] and intent.get('briefSha256') == binding['briefSha256'], 'Creation release approved brief changed'
    authorization_path = root / 'config/authorization.json'
    authorization, authorization_sha = _private_json(authorization_path, authorization_path.parent, 'Standing authorization')
    assert authorization.get('authorized') is True and authorization.get('autonomousPublishing') is True and authorization.get('authorizedBy') == intent.get('authorizedBy') == ASAP_OWNER, 'Creation release requires the current standing owner'
    assert authorization.get('targetDailyReels') == authorization.get('maximumDailyReels') == 6 and authorization_sha == intent.get('authorizationSha256') == request.get('authorizationSha256'), 'Creation release standing authority changed'
    policy = authorization.get('reviewPolicy')
    assert isinstance(policy, dict) and policy.get('mode') == 'producer_objective' and policy.get('independentReviewEnabled') is False and policy.get('authorizedBy') == ASAP_OWNER and policy.get('exactUserInstruction') == PRODUCER_INSTRUCTION, 'Creation release cannot alter the standing review policy'
    run_policy = run.get('releaseReviewPolicy')
    policy_path = root / 'runs' / run['id'] / 'release-policy.json'
    assert isinstance(run_policy, dict) and run_policy.get('mode') == 'producer_objective' and run_policy.get('path') == str(policy_path), 'Creation release requires the existing run policy'
    policy_record, policy_sha = _private_json(policy_path, policy_path.parent, 'Run release policy')
    assert policy_sha == run_policy.get('sha256') == request.get('runReleasePolicySha256') and policy_record.get('schemaVersion') == 1 and policy_record.get('runId') == run['id'] and policy_record.get('authorizationSha256') == authorization_sha and policy_record.get('policy') == policy, 'Creation release run policy changed'
    owner, intent_expires = _time(intent.get('requestedAt')), _time(intent.get('expiresAt'))
    assert intent.get('requestedAt') == binding['requestedAt'] == request.get('ownerRequestedAt') and _time(policy.get('effectiveAt')) <= _time(run.get('createdAt')) and owner <= _time(run['createdAt']) <= registered <= now < expires <= intent_expires and timedelta(0) < intent_expires - owner <= timedelta(hours=12), 'Creation release intent is expired, future or outside its original production window'
    return {str(path): intent_sha}


def validate(root, run, request, now):
    """Return sealed production provenance, or None for unchanged legacy timing."""
    instruction = request.get('userInstruction')
    if instruction in DIRECT_ASAP_INSTRUCTIONS:
        # Preserve this owner's literal timing request through the existing
        # publisher. It grants neither a gap exception nor a review exception.
        assert 'productionRequest' not in request, 'Direct ASAP timing cannot relabel a bound creation-and-release request'
        assert request.get('overrideMinimumGapForThisRun') is False, 'Direct ASAP timing preserves the ordinary minimum gap'
        assert not run.get('immediateSpacingOverride') and not run.get('ownerPublication'), 'Direct ASAP timing cannot inherit spacing or quality exceptions'
        return None
    if instruction == 'post now':
        assert 'productionRequest' not in request, 'Legacy timing cannot relabel a bound creation-and-release request'
        return None
    if instruction == ASAP_INSTRUCTION:
        assert 'productionRequest' not in request, 'ASAP timing cannot relabel a creation-and-release request'
        assert type(request.get('overrideMinimumGapForThisRun')) is bool, 'ASAP timing requires an explicit boolean minimum-gap instruction'
        assert not run.get('ownerPublication'), 'ASAP timing cannot use a quality exception'
        if request['overrideMinimumGapForThisRun']:
            _asap_spacing_proof(root, run, request, now)
        else:
            assert not run.get('immediateSpacingOverride'), 'ASAP timing without owner proof preserves the ordinary minimum gap'
        return None
    assert instruction in CREATION_RELEASE_INSTRUCTIONS, 'Immediate request must preserve a supported exact user instruction'
    assert request.get('overrideMinimumGapForThisRun') is False, 'Creation-and-release timing requires an explicit false minimum-gap override'
    assert not run.get('ownerPublication') and not run.get('immediateSpacingOverride'), 'Creation-and-release timing cannot use a quality or spacing exception'
    binding = run.get('productionRequest')
    assert isinstance(binding, dict) and set(binding) == set(PRODUCTION_FIELDS), 'A complete bound production request is required'
    supplied = request.get('productionRequest')
    assert isinstance(supplied, dict) and supplied == binding, 'Immediate production request binding changed'
    assert all(isinstance(binding[key], str) and binding[key] for key in PRODUCTION_FIELDS), 'Invalid production request binding field'
    assert re.fullmatch(r'[A-Za-z0-9_-]{1,100}', binding['id']), 'Invalid production request ID'
    assert re.fullmatch(r'\d{8}T\d{6}Z', binding['runId']) and binding['runId'] == run.get('id') == request.get('runId'), 'Production request belongs to another run'
    assert len(binding['artist']) <= 120 and binding['artist'].strip() == binding['artist'] and all(ord(c) >= 32 for c in binding['artist']), 'Invalid production request artist'
    assert binding['exactUserInstruction'] == instruction, 'Production instruction differs from the original owner request'
    assert re.fullmatch(r'[a-f0-9]{64}', binding['briefSha256']), 'Invalid production brief hash'
    assert now.tzinfo is not None and _time(binding['requestedAt']) <= _time(binding['reservedAt']) <= now, 'Production request timestamps are future or out of order'
    root = Path(root)
    queue_path = root / 'state/user-production-requests.json'
    queue = json.loads(_owned_bytes(queue_path, root / 'state', 128 * 1024, 'Production request queue'))
    assert isinstance(queue, dict) and type(queue.get('schemaVersion')) is int and queue['schemaVersion'] == 1, 'Unsupported production request queue'
    entries = queue.get('requests')
    assert isinstance(entries, list) and len(entries) <= 64 and all(isinstance(entry, dict) for entry in entries), 'Invalid production request list'
    ids = [entry.get('id') for entry in entries]
    assert all(isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,100}', value) for value in ids) and len(ids) == len(set(ids)), 'Invalid or duplicate production request ID'
    matching = [entry for entry in entries if entry['id'] == binding['id']]
    assert len(matching) == 1, 'Bound production request is missing'
    saved = matching[0]
    assert saved.get('status') == 'COMPLETED_READY', 'Production request has not completed release checks'
    assert {key: saved.get(key) for key in PRODUCTION_FIELDS} == binding, 'Completed production request binding changed'
    registered = _time(request.get('requestedAt'))
    assert _time(binding['reservedAt']) <= _time(saved.get('finishedAt')) <= registered <= now, 'Production completion or timing registration timestamp is future or out of order'
    expires = _time(request.get('expiresAt'))
    assert now < expires and timedelta(0) < expires - registered <= timedelta(hours=2), 'Production timing registration is expired or unbounded'
    brief = _owned_bytes(binding['briefPath'], root / 'requests', 32 * 1024, 'Approved production brief')
    digest = hashlib.sha256(brief).hexdigest()
    assert digest == binding['briefSha256'] and brief.decode('utf-8').strip(), 'Approved production brief changed or is blank'
    evidence = {binding['briefPath']: digest}
    if instruction == PAUL_SIMON_RELEASE_INSTRUCTION:
        evidence.update(_creation_intent_proof(root, run, request, binding, registered, expires, now))
    return {'productionRequest': dict(binding), 'evidenceSha256': evidence}
