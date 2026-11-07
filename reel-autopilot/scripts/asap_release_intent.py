"""Register one exact owner's ASAP request for the existing minute publisher.

This adapter never produces, reviews, renders or uploads. Intent bytes remain
immutable; a protected exact-cut request is registered only after READY. Normal
publisher caps, cooldowns, US-route and fresh release gates still apply. A
minimum-gap exception is limited to the matching explicit owner intent.
"""
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import stat


INSTRUCTION = 'Post one now'
OWNER = 'User in Codex thread 01a08a03-13bf-79f3-bcc8-3b311d3759f4'
ID_PATTERN = r'\d{8}T\d{6}Z'
FIELDS = {'schemaVersion', 'kind', 'authorized', 'authorizedBy', 'publishNow',
          'exactUserInstruction', 'overrideMinimumGapForThisRun', 'runId',
          'requestedAt', 'expiresAt', 'authorizationSha256',
          'runReleasePolicySha256', 'status'}


class Hold(Exception):
    def __init__(self, code):
        self.code = code


def require(value, code):
    if not value:
        raise Hold(code)


def parsed_time(value):
    require(isinstance(value, str) and bool(value), 'INTENT_TIME')
    try:
        result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        raise Hold('INTENT_TIME') from None
    require(result.tzinfo is not None, 'INTENT_TIME')
    return result


def protected_bytes(control, path, parent, label):
    path = Path(path)
    raw = control._owned_request_bytes(path, parent, 32768, label)
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o600 and
            info.st_uid == os.getuid() and info.st_nlink == 1, 'PROTECTED_FILE')
    require(hashlib.sha256(raw).hexdigest() == control.sha(path), 'PROTECTED_FILE')
    return raw


def owned_directory(path):
    path = Path(path)
    require(path.parent == path.parent.resolve(), 'PROTECTED_DIRECTORY')
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    require(path == path.resolve() and stat.S_ISDIR(info.st_mode) and
            info.st_uid == os.getuid() and not info.st_mode & 0o022, 'PROTECTED_DIRECTORY')


def register(path, value):
    owned_directory(path.parent)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    with os.fdopen(os.open(path, flags, 0o600), 'w') as target:
        os.fchmod(target.fileno(), 0o600)
        target.write(json.dumps(value, indent=2, ensure_ascii=False) + '\n')
        target.flush()
        os.fsync(target.fileno())


def report_hold(control, path, intent_sha, code):
    """Local, sanitized and deduplicated; never sends a notification or blocks."""
    try:
        folder = Path(control.ROOT) / 'state/asap-release-holds'
        owned_directory(folder)
        rid = path.stem if re.fullmatch(ID_PATTERN, path.stem) else 'invalid-' + hashlib.sha256(path.name.encode()).hexdigest()[:16]
        report = folder / (rid + '.json')
        value = {'schemaVersion': 1, 'kind': 'owner_asap_release_intent_hold',
                 'status': 'HELD', 'intentPath': str(path), 'intentSha256': intent_sha,
                 'code': code, 'newWorkers': 0, 'networkActions': 0}
        if report.exists():
            old = json.loads(protected_bytes(control, report, folder, 'ASAP hold report'))
            if {key: old.get(key) for key in value} == value:
                return
            # Different evidence is a new private report, not an intent edit.
            report = folder / (rid + '-' + hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:16] + '.json')
            if report.exists():
                return
        value['checkedAt'] = control.NOW().isoformat()
        register(report, value)
    except (OSError, ValueError, TypeError, AssertionError, Hold):
        return


def asset(project, value):
    require(isinstance(value, str) and bool(value), 'RELEASE_EVIDENCE')
    path = (project / value).resolve()
    require(path.is_relative_to(project) and path.is_file(), 'RELEASE_EVIDENCE')
    return path


def ready_bindings(control, run, policy, authorization_sha):
    project = Path(run['projectPath'])
    require(project.is_absolute() and project == project.resolve() and
            project.parent == Path(control.WORK) and project.name.startswith('remotion-auto-') and
            project.is_dir(), 'RUN_SCOPE')
    publish = project / 'publish'
    require(not publish.is_symlink() and (not publish.exists() or publish.is_dir() and
            publish.stat().st_uid == os.getuid()), 'RUN_SCOPE')
    if any(publish.glob('*upload-attempt.json')) or any(publish.glob('*upload-receipt.json')) or (publish / 'final-receipt.json').exists():
        return None
    delivery = control.read(project / 'delivery.json')
    require(delivery.get('status') in ('READY_FOR_REVIEW', 'READY_TO_PUBLISH') and
            delivery.get('published') is False and not delivery.get('facebookUrl') and
            not delivery.get('youtubeUrl'), 'RELEASE_EVIDENCE')
    video = asset(project, delivery.get('video'))
    cover = asset(project, delivery.get('cover'))
    gate_path = project / 'qa/autopilot-gate.json'
    gate = control.read(gate_path)
    checks = run.get('releaseChecks', {})
    require(checks.get('mode') == 'producer_objective' and checks.get('status') == 'READY_TO_PUBLISH' and
            checks.get('independentReviewPerformed') is False and checks.get('gateSha256') == control.sha(gate_path),
            'RELEASE_EVIDENCE')
    require(gate.get('status') == 'READY_TO_PUBLISH' and gate.get('videoSha256') ==
            delivery.get('sha256') == run.get('videoSha256') == control.sha(video) and
            gate.get('authorizationSha256') == authorization_sha, 'RELEASE_EVIDENCE')
    provenance = gate.get('reviewPolicy', {})
    require(provenance.get('mode') == 'producer_objective' and provenance.get('independentReviewPerformed') is False and
            provenance.get('runPolicyPath') == policy['path'] and provenance.get('runPolicySha256') == policy['sha256'],
            'RELEASE_EVIDENCE')
    evidence = gate.get('evidenceSha256')
    require(isinstance(evidence, dict) and evidence.get(policy['path']) == policy['sha256'], 'RELEASE_EVIDENCE')
    for path in (video, cover, project / 'delivery.json', project / 'output/post-draft.json'):
        require(evidence.get(str(path)) == control.sha(path), 'RELEASE_EVIDENCE')
    required_qa = {'technical', 'browser', 'source', 'audio', 'captionFit', 'style', 'visual'}
    qa = delivery.get('qa')
    require(isinstance(qa, dict) and required_qa <= set(qa), 'RELEASE_EVIDENCE')
    for key in required_qa:
        path = asset(project, qa[key])
        require(evidence.get(str(path)) == control.sha(path), 'RELEASE_EVIDENCE')
    for name, claimed in evidence.items():
        require(isinstance(name, str), 'RELEASE_EVIDENCE')
        path = Path(name)
        require(path.is_absolute() and path.resolve().is_relative_to(Path(control.WORK).resolve()) and
                path.is_file() and control.sha(path) == claimed, 'RELEASE_EVIDENCE')
    return {'projectPath': str(project), 'videoSha256': control.sha(video), 'coverSha256': control.sha(cover),
            'deliverySha256': control.sha(project / 'delivery.json'),
            'postDraftSha256': control.sha(project / 'output/post-draft.json'),
            'releaseGateSha256': control.sha(gate_path), 'runReleasePolicySha256': policy['sha256']}


def select(c, records, control):
    """Return one canonical timing request, or None without production actions."""
    folder = Path(control.ROOT) / 'state/asap-release-intents'
    if not folder.exists() and not folder.is_symlink():
        return None
    if folder != folder.resolve() or not folder.is_dir() or folder.stat().st_uid != os.getuid() or folder.stat().st_mode & 0o022:
        return None
    paths = sorted(folder.glob('*.json'))
    if len(paths) > 64:
        return None
    for path in paths:
        intent_sha = None
        try:
            raw = protected_bytes(control, path, folder, 'ASAP release intent')
            intent_sha = hashlib.sha256(raw).hexdigest()
            intent = json.loads(raw)
            require(isinstance(intent, dict) and FIELDS <= set(intent) <= FIELDS | {'createdAt'} and
                    type(intent.get('schemaVersion')) is int and intent['schemaVersion'] == 1 and
                    intent.get('kind') == 'owner_asap_release_intent' and intent.get('status') == 'PENDING', 'INTENT_SCOPE')
            rid = intent['runId']
            require(isinstance(rid, str) and re.fullmatch(ID_PATTERN, rid) and path == folder / (rid + '.json'), 'INTENT_SCOPE')
            matches = [record for record in records if record.get('id') == rid]
            require(len(matches) == 1, 'RUN_SCOPE')
            run = matches[0]
            # A durable publication reservation is never another ASAP request.
            if run.get('publishStartedAt') or run.get('receipt') or run.get('status') not in ('PRODUCING', 'REVIEWING', 'READY'):
                continue
            now = control.NOW()
            requested, expires = parsed_time(intent['requestedAt']), parsed_time(intent['expiresAt'])
            require(now.tzinfo is not None and requested <= now < expires and
                    timedelta(0) < expires - requested <= timedelta(hours=2) and
                    parsed_time(run['createdAt']) <= requested, 'INTENT_TIME')
            if 'createdAt' in intent:
                require(parsed_time(intent['createdAt']) <= now, 'INTENT_TIME')
            require(intent.get('authorized') is True and intent.get('publishNow') is True and
                    type(intent.get('overrideMinimumGapForThisRun')) is bool and
                    intent.get('exactUserInstruction') == INSTRUCTION, 'INTENT_SCOPE')
            auth_path = Path(control.ROOT) / 'config/authorization.json'
            authorization_sha = control.sha(auth_path)
            authorization = control.read(auth_path)
            require(intent['authorizationSha256'] == authorization_sha and
                    authorization.get('authorized') is True and authorization.get('autonomousPublishing') is True and
                    intent.get('authorizedBy') == authorization.get('authorizedBy') == OWNER and
                    c.get('enabled') is True and c.get('releaseReviewMode') == 'producer_objective' and
                    c.get('independentReviewEnabled') is False and c.get('targetDailyReels') ==
                    authorization.get('targetDailyReels') == authorization.get('maximumDailyReels') == 6,
                    'AUTHORIZATION_SCOPE')
            policy = control._producer_objective_policy(run, c)
            require(policy and intent['runReleasePolicySha256'] == policy['sha256'], 'RUN_POLICY')
            if run['status'] != 'READY' or run.get('producerPhaseActive') is True:
                continue
            require(not run.get('ownerPublication') and not run.get('immediateSpacingOverride'), 'RUN_SCOPE')
            bindings = ready_bindings(control, run, policy, authorization_sha)
            if bindings is None:
                continue
            target = Path(control.ROOT) / 'state/immediate-publication-requests' / (rid + '.json')
            expected = {'schemaVersion': 1, 'authorized': True, 'publishNow': True, 'runId': rid,
                        'userInstruction': INSTRUCTION,
                        'overrideMinimumGapForThisRun': intent['overrideMinimumGapForThisRun'],
                        'authorizationSha256': authorization_sha, 'intentPath': str(path),
                        'intentSha256': intent_sha, 'ownerRequestedAt': intent['requestedAt'],
                        'requestedAt': now.isoformat(), 'expiresAt': intent['expiresAt'], **bindings}
            if target.exists() or target.is_symlink():
                saved = json.loads(protected_bytes(control, target, target.parent, 'Registered ASAP timing request'))
                require(isinstance(saved, dict) and requested <= parsed_time(saved.get('requestedAt')) <= now,
                        'REGISTERED_SCOPE')
                expected['requestedAt'] = saved['requestedAt']
                require(saved == expected, 'REGISTERED_SCOPE')
            else:
                try:
                    register(target, expected)
                except FileExistsError:
                    saved = json.loads(protected_bytes(control, target, target.parent, 'Registered ASAP timing request'))
                    require(saved == expected, 'REGISTERED_SCOPE')
            # Fresh existing release validation is mandatory. This does not
            # save QA, weaken an issue, refresh intent expiry or start an API.
            control._immediate_request(str(target), run)
            return rid, str(target)
        except Hold as error:
            report_hold(control, path, intent_sha, error.code)
        except (AssertionError, OSError, ValueError, TypeError, KeyError, AttributeError):
            report_hold(control, path, intent_sha, 'ASAP_RELEASE_CHECK_HELD')
    return None
