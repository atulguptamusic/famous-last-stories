"""Bind one requested finished production to the existing minute publisher.

There are no model, rendering, scheduler or upload actions here. Pending owner
intent and historical production records are never rewritten or replayed.
"""
from datetime import timedelta
import hashlib
import importlib.util
import json
from pathlib import Path
import re


def _sibling(name, filename):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


A = _sibling('fls_creation_intent_shared', 'asap_release_intent.py')
T = _sibling('fls_creation_intent_timing', 'timing_authorization.py')
INSTRUCTION = T.PAUL_SIMON_RELEASE_INSTRUCTION
FIELDS = T.CREATION_INTENT_FIELDS


def _hold(control, path, digest, code):
    """Private sanitized local evidence; a bad intent cannot block the queue."""
    try:
        folder = Path(control.ROOT) / 'state/creation-release-holds'
        A.owned_directory(folder)
        value = {'schemaVersion': 1, 'kind': 'owner_creation_release_intent_hold',
                 'status': 'HELD', 'intentPath': str(path), 'intentSha256': digest,
                 'code': code, 'newWorkers': 0, 'networkActions': 0}
        key = hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:24]
        target = folder / (key + '.json')
        if target.exists():
            return
        value['checkedAt'] = control.NOW().isoformat()
        A.register(target, value)
    except (OSError, AssertionError, ValueError, TypeError, A.Hold):
        return


def select(c, records, control):
    """Return the exact registered request only after completed normal checks."""
    folder = Path(control.ROOT) / 'state/creation-release-intents'
    if not folder.exists() and not folder.is_symlink():
        return None
    try:
        A.owned_directory(folder)
    except (OSError, A.Hold):
        return None
    paths = sorted(folder.glob('*.json'))
    if len(paths) > 64:
        return None
    for path in paths:
        digest = None
        try:
            raw = A.protected_bytes(control, path, folder, 'Creation release owner intent')
            digest = hashlib.sha256(raw).hexdigest()
            intent = json.loads(raw)
            A.require(isinstance(intent, dict) and set(intent) == FIELDS and
                      type(intent.get('schemaVersion')) is int and intent['schemaVersion'] == 1 and
                      intent.get('kind') == 'owner_creation_release_intent' and intent.get('status') == 'PENDING', 'INTENT_SCOPE')
            request_id = intent['productionRequestId']
            A.require(isinstance(request_id, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,100}', request_id) and
                      path == folder / (request_id + '.json'), 'INTENT_SCOPE')
            _, queue = control._production_requests()
            matches = [entry for entry in queue['requests'] if entry.get('id') == request_id] if queue else []
            A.require(len(matches) == 1, 'PRODUCTION_SCOPE')
            production = matches[0]
            bound_runs = [run for run in records if run.get('productionRequest', {}).get('id') == request_id]
            A.require(len(bound_runs) <= 1, 'PRODUCTION_SCOPE')
            run = bound_runs[0] if bound_runs else None
            if run and (run.get('publishStartedAt') or run.get('receipt') or run.get('status') not in ('PRODUCING', 'REVIEWING', 'READY')):
                continue
            now = control.NOW()
            owner, expires = A.parsed_time(intent['requestedAt']), A.parsed_time(intent['expiresAt'])
            A.require(now.tzinfo is not None and owner <= now < expires and
                      timedelta(0) < expires - owner <= timedelta(hours=12), 'INTENT_TIME')
            A.require(intent.get('authorized') is True and intent.get('authorizedBy') == A.OWNER and
                      intent.get('publishNow') is True and type(intent.get('maximumReleases')) is int and
                      intent['maximumReleases'] == 1 and intent.get('overrideMinimumGapForThisRun') is False and
                      intent.get('artist') == 'Paul Simon' and intent.get('exactUserInstruction') == INSTRUCTION,
                      'INTENT_SCOPE')
            A.require(all(intent.get(key) == production.get(key) for key in
                          ('artist', 'briefPath', 'briefSha256', 'requestedAt', 'exactUserInstruction')), 'PRODUCTION_SCOPE')
            brief = A.protected_bytes(control, Path(intent['briefPath']), Path(control.ROOT) / 'requests', 'Approved creation release brief')
            A.require(hashlib.sha256(brief).hexdigest() == intent['briefSha256'] and brief.decode('utf-8').strip(), 'PRODUCTION_SCOPE')
            auth_path = Path(control.ROOT) / 'config/authorization.json'
            auth_sha = control.sha(auth_path)
            auth = control.read(auth_path)
            A.require(intent['authorizationSha256'] == auth_sha and auth.get('authorized') is True and
                      auth.get('autonomousPublishing') is True and auth.get('authorizedBy') == A.OWNER and
                      c.get('enabled') is True and c.get('releaseReviewMode') == 'producer_objective' and
                      c.get('independentReviewEnabled') is False and c.get('targetDailyReels') ==
                      auth.get('targetDailyReels') == auth.get('maximumDailyReels') == 6, 'AUTHORIZATION_SCOPE')
            if production['status'] in ('PENDING', 'RESERVED'):
                continue
            if production['status'] == 'BLOCKED':
                continue
            A.require(production['status'] == 'COMPLETED_READY' and run and run.get('id') == production.get('runId'), 'PRODUCTION_SCOPE')
            A.require(run.get('productionRequest') == {key: production[key] for key in T.PRODUCTION_FIELDS}, 'PRODUCTION_SCOPE')
            if run['status'] != 'READY' or run.get('producerPhaseActive') is True:
                continue
            A.require(not run.get('ownerPublication') and not run.get('immediateSpacingOverride'), 'PRODUCTION_SCOPE')
            policy = control._producer_objective_policy(run, c)
            A.require(policy, 'RUN_POLICY')
            bindings = A.ready_bindings(control, run, policy, auth_sha)
            if bindings is None:
                continue
            target = Path(control.ROOT) / 'state/immediate-publication-requests' / (run['id'] + '.json')
            expected = {'schemaVersion': 1, 'authorized': True, 'publishNow': True,
                        'runId': run['id'], 'userInstruction': INSTRUCTION,
                        'overrideMinimumGapForThisRun': False, 'authorizationSha256': auth_sha,
                        'creationIntentPath': str(path), 'creationIntentSha256': digest,
                        'ownerRequestedAt': intent['requestedAt'], 'productionRequest': dict(run['productionRequest']),
                        'requestedAt': now.isoformat(), 'expiresAt': min(expires, now + timedelta(hours=2)).isoformat(), **bindings}
            if target.exists() or target.is_symlink():
                saved = json.loads(A.protected_bytes(control, target, target.parent, 'Registered creation release request'))
                A.require(isinstance(saved, dict) and owner <= A.parsed_time(saved.get('requestedAt')) <= now and
                          now < A.parsed_time(saved.get('expiresAt')) <= expires, 'REGISTERED_SCOPE')
                expected['requestedAt'] = saved['requestedAt']
                expected['expiresAt'] = min(expires, A.parsed_time(saved['requestedAt']) + timedelta(hours=2)).isoformat()
                A.require(saved == expected, 'REGISTERED_SCOPE')
            else:
                try:
                    A.register(target, expected)
                except FileExistsError:
                    saved = json.loads(A.protected_bytes(control, target, target.parent, 'Registered creation release request'))
                    A.require(saved == expected, 'REGISTERED_SCOPE')
            control._immediate_request(str(target), run)
            return run['id'], str(target)
        except A.Hold as error:
            _hold(control, path, digest, error.code)
        except (OSError, AssertionError, ValueError, TypeError, KeyError, AttributeError):
            _hold(control, path, digest, 'CREATION_RELEASE_CHECK_HELD')
    return None
