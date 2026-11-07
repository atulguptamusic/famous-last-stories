"""One explicit owner-approved normal-connection experiment, never a fallback.

The standing US authorization is preserved. This module can identify only the
named, reviewed reel and a protected, hash-bound approval from the same owner.
It does not upload anything; the canonical publisher still owns mutations.
"""
from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from datetime import datetime, timedelta, timezone

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT.parent
RUN = '20261019T090843Z'
PROJECT_NAME = 'remotion-auto-beatles-george-haircut-arthur-20261019T090843Z'
OWNER = 'User in Codex thread 01a08a03-13bf-79f3-bcc8-3b311d3759f4'
QUESTION = 'Do you want Facebook, YouTube and Stories posted through the VPS’s normal internet connection instead of the US proxy? Your saved authorization currently requires US-only uploads.'
PROXY_KEYS = ('HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy', 'ALL_PROXY', 'all_proxy')
MARKER_RUN = 'FLS_ONE_RUN_DIRECT_RUN'
MARKER_SHA = 'FLS_ONE_RUN_DIRECT_REQUEST_SHA'
LOCATION_URL = 'https://ipinfo.io/json'
FIELDS = {
    'schemaVersion', 'kind', 'authorized', 'authorizedBy', 'runId', 'projectPath',
    'exactUserInstruction', 'questionContext', 'requestedAt', 'expiresAt',
    'maximumReleases', 'maximumNewUploadsPerPlatform', 'facebookStories',
    'qualityExceptionUsed', 'overrideMinimumGapForThisRun', 'futureRouteChange',
    'expectedExitIp', 'expectedExitCountry', 'authorizationSha256',
    'storiesAuthorizationSha256', 'settingsSha256', 'videoSha256', 'coverSha256',
    'independentReviewSha256', 'deliverySha256', 'postDraftSha256',
}


def _sha(path):
    with Path(path).open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def _json(path, maximum=1024 * 1024, private=False):
    path = Path(path)
    assert path.is_absolute() and path == path.resolve(), 'Noncanonical direct-route evidence path'
    before = path.lstat()
    assert (stat.S_ISREG(before.st_mode) and before.st_uid == os.getuid()
            and before.st_nlink == 1 and not before.st_mode & 0o022
            and 0 < before.st_size <= maximum), 'Unsafe direct-route evidence file'
    if private:
        assert stat.S_IMODE(before.st_mode) == 0o600, 'Direct-route approval must be private'
    signature = lambda item: (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns,
                              item.st_ctime_ns, item.st_mode, item.st_uid, item.st_nlink)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as source:
        actual = os.fstat(source.fileno())
        assert signature(actual) == signature(before), 'Direct-route evidence changed before reading'
        raw = source.read(maximum + 1)
        assert signature(os.fstat(source.fileno())) == signature(actual), 'Direct-route evidence changed while reading'
    assert signature(path.lstat()) == signature(before) and len(raw) <= maximum, 'Direct-route evidence was replaced'
    value = json.loads(raw)
    assert isinstance(value, (dict, list)), 'Invalid direct-route evidence'
    return value, hashlib.sha256(raw).hexdigest()


def _time(value):
    assert isinstance(value, str), 'Direct-route timestamp is missing'
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    assert result.tzinfo is not None, 'Direct-route timestamps require a timezone'
    return result


def _artifact(project, value):
    assert isinstance(value, str) and value, 'Direct-route media locator is missing'
    path = project / value
    assert path == path.resolve() and path.is_relative_to(project) and path.is_file(), 'Direct-route media escapes the approved project'
    return path


def exception_for(project, new=False, now=None):
    """Validate the one sealed exception; other projects keep ordinary US routing.

    ``new`` is for the canonical pre-reservation check. Later actions may finish
    the same reservation after expiry, but cannot create another reservation.
    Delivery/draft publication updates require the sealed prepared approval.
    """
    project = Path(project)
    expected_project = WORK / PROJECT_NAME
    if project != expected_project:
        return None
    assert project == project.resolve() and project.is_dir(), 'Direct-route project is unsafe'
    path = ROOT / 'state/one-run-direct-route' / (RUN + '.json')
    if not path.exists() and not path.is_symlink():
        return None
    record, digest = _json(path, 32768, private=True)
    assert isinstance(record, dict) and set(record) == FIELDS, 'Unsupported direct-route approval schema'
    assert type(record['schemaVersion']) is int and record['schemaVersion'] == 1 and record['kind'] == 'owner_one_run_direct_route', 'Unsupported direct-route approval kind'
    assert record['authorized'] is True and record['authorizedBy'] == OWNER and record['exactUserInstruction'] == 'try one' and record['questionContext'] == QUESTION, 'Exact one-run owner authorization is missing'
    assert record['runId'] == RUN and record['projectPath'] == str(expected_project), 'Direct-route approval identifies another reel'
    assert (type(record['maximumReleases']) is int and record['maximumReleases'] == 1
            and type(record['maximumNewUploadsPerPlatform']) is int and record['maximumNewUploadsPerPlatform'] == 1
            and record['facebookStories'] is True and record['qualityExceptionUsed'] is False
            and record['overrideMinimumGapForThisRun'] is False and record['futureRouteChange'] is False), 'Direct-route approval cannot expand quality, timing or future scope'
    address = ipaddress.ip_address(record['expectedExitIp'])
    assert address.is_global and str(address) == record['expectedExitIp'], 'Direct-route expected public address is invalid'
    assert isinstance(record['expectedExitCountry'], str) and re.fullmatch(r'[A-Z]{2}', record['expectedExitCountry']), 'Direct-route actual country is invalid'
    now = now or datetime.now(timezone.utc)
    assert now.tzinfo is not None, 'Current direct-route time requires timezone'
    requested, expires = _time(record['requestedAt']), _time(record['expiresAt'])
    assert requested <= now and requested < expires <= requested + timedelta(hours=2), 'Direct-route approval is future or unbounded'
    run, _ = _json(ROOT / 'runs' / RUN / 'run.json', private=True)
    assert run.get('id') == RUN and run.get('projectPath') == str(project) and run.get('videoSha256') == record['videoSha256'], 'Direct-route run identity changed'
    assert not run.get('ownerPublication') and not run.get('immediateSpacingOverride'), 'Direct-route experiment cannot inherit quality or spacing exceptions'
    started = run.get('publishStartedAt')
    if new or not started:
        assert now < expires, 'Direct-route approval expired before reservation'
    else:
        assert requested <= _time(started) < expires and _time(started) <= now, 'Direct-route reservation predates or outlives its approval window'
    for key, relative in (
            ('authorizationSha256', 'config/authorization.json'),
            ('storiesAuthorizationSha256', 'config/facebook-stories-authorization.json'),
            ('settingsSha256', 'config/settings.json')):
        assert _sha(ROOT / relative) == record[key], 'Standing direct-route inputs changed'
    standing, _ = _json(ROOT / 'config/authorization.json', private=True)
    settings, _ = _json(ROOT / 'config/settings.json', private=True)
    assert standing.get('authorized') is True and standing.get('autonomousPublishing') is True and standing.get('authorizedBy') == OWNER and standing.get('requiredUploadCountry') == 'US' and standing.get('directFallbackAllowed') is False and standing.get('facebookSchedulingAllowed') is False and settings.get('enabled') is True, 'Standing US authorization must remain active and unchanged'
    delivery, _ = _json(project / 'delivery.json')
    paths = {
        'videoSha256': _artifact(project, delivery.get('video')),
        'coverSha256': _artifact(project, delivery.get('cover')),
        'independentReviewSha256': project / 'qa/production-review.json',
    }
    assert all(_sha(value) == record[key] for key, value in paths.items()), 'Approved direct-route media or review changed'
    review, _ = _json(paths['independentReviewSha256'])
    assert review.get('status') == 'PASS' and review.get('videoSha256') == record['videoSha256'], 'Actual current independent review is required'
    binding = {'path': str(path), 'sha256': digest}
    prepared_path = project / 'publish/authorization.json'
    if prepared_path.exists() or prepared_path.is_symlink():
        prepared, _ = _json(prepared_path)
        assert (prepared.get('oneRunDirectRoute') == binding and prepared.get('runId') == RUN
                and prepared.get('approvedSha256') == record['videoSha256']
                and prepared.get('standingAuthorizationSha256') == record['authorizationSha256']
                and not prepared.get('ownerApproval') and prepared.get('qualityExceptionUsed') is not True), 'Existing prepared publication conflicts with this exact normal-route exception'
    published_metadata_changed = any(_sha(project / relative) != record[key] for key, relative in (
        ('deliverySha256', 'delivery.json'), ('postDraftSha256', 'output/post-draft.json')))
    if published_metadata_changed:
        assert not new and started, 'Approved direct-route publication metadata changed before reservation'
        prepared, _ = _json(prepared_path)
        assert (prepared.get('oneRunDirectRoute') == binding and prepared.get('runId') == RUN
                and prepared.get('approvedSha256') == record['videoSha256']
                and prepared.get('standingAuthorizationSha256') == record['authorizationSha256']), 'Publication metadata updates lack a sealed direct-route authorization'
    if new:
        assert run.get('status') == 'READY' and run.get('producerPhaseActive') is not True and not started and not run.get('receipt'), 'Direct-route reservation requires an untouched READY reel'
        folder = project / 'publish'
        assert not folder.is_symlink(), 'Unsafe direct-route publication folder'
        assert not list(folder.glob('*-upload-attempt.json')) and not list(folder.glob('*-upload-receipt.json')), 'Existing upload requires reconciliation; never repeat it'
        ledger_path = ROOT / 'state/publications.json'
        if ledger_path.exists():
            ledger, _ = _json(ledger_path)
            assert isinstance(ledger, list) and not any(item.get('id') == RUN or item.get('projectPath') == str(project) for item in ledger), 'Direct-route reel already has a publication reservation'
    return dict(binding, record=record)


def assert_environment(project):
    binding = exception_for(project)
    assert binding is not None, 'No one-run normal-route authority for this project'
    assert all(key not in os.environ for key in PROXY_KEYS), 'Normal-route child has contaminated proxy settings'
    assert os.environ.get('NO_PROXY', '') == os.environ.get('no_proxy', '') == '', 'Normal-route child has a bypass setting'
    assert os.environ.get(MARKER_RUN) == RUN and os.environ.get(MARKER_SHA) == binding['sha256'], 'Normal-route process lacks the exact owner exception binding'
    return binding


def route_ok(project, proof):
    try:
        binding = exception_for(project)
        if not binding or not isinstance(proof, dict):
            return False
        record = binding['record']
        return (proof.get('mode') == 'direct' and proof.get('proxyUsed') is False
                and proof.get('country') == record['expectedExitCountry']
                and proof.get('ip') == record['expectedExitIp']
                and proof.get('expected_ip_matched') is True
                and proof.get('transports') == 'requests + httplib2'
                and proof.get('exceptionSha256') == binding['sha256'])
    except Exception:
        return False


def recorded_route_ok(project, proof, binding):
    """Recognize a completed historical route proof; never authorize an action.

    A verified Story remains completed after files are offloaded, the approval
    expires, or current settings change. Its caller must independently match
    the already-completed run/final/Story identities and this same binding.
    This deliberately does not replace live ``exception_for`` or ``route_ok``.
    """
    try:
        project = Path(project)
        path = ROOT / 'state/one-run-direct-route' / (RUN + '.json')
        if (project != WORK / PROJECT_NAME or project != project.resolve()
                or not isinstance(binding, dict) or set(binding) != {'path', 'sha256'}
                or binding['path'] != str(path)):
            return False
        record, digest = _json(path, 32768, private=True)
        if (digest != binding['sha256'] or not isinstance(record, dict) or set(record) != FIELDS
                or type(record['schemaVersion']) is not int or record['schemaVersion'] != 1
                or record['kind'] != 'owner_one_run_direct_route' or record['authorized'] is not True
                or record['authorizedBy'] != OWNER or record['exactUserInstruction'] != 'try one'
                or record['questionContext'] != QUESTION or record['runId'] != RUN
                or record['projectPath'] != str(project)
                or type(record['maximumReleases']) is not int or record['maximumReleases'] != 1
                or type(record['maximumNewUploadsPerPlatform']) is not int or record['maximumNewUploadsPerPlatform'] != 1
                or record['facebookStories'] is not True or record['qualityExceptionUsed'] is not False
                or record['overrideMinimumGapForThisRun'] is not False or record['futureRouteChange'] is not False):
            return False
        requested, expires = _time(record['requestedAt']), _time(record['expiresAt'])
        if not requested < expires <= requested + timedelta(hours=2):
            return False
        for key in ('authorizationSha256', 'storiesAuthorizationSha256', 'settingsSha256',
                    'videoSha256', 'coverSha256', 'independentReviewSha256',
                    'deliverySha256', 'postDraftSha256'):
            if not isinstance(record[key], str) or not re.fullmatch(r'[a-f0-9]{64}', record[key]):
                return False
        address = ipaddress.ip_address(record['expectedExitIp'])
        if (not address.is_global or str(address) != record['expectedExitIp']
                or not isinstance(record['expectedExitCountry'], str)
                or not re.fullmatch(r'[A-Z]{2}', record['expectedExitCountry'])):
            return False
        return (isinstance(proof, dict) and proof.get('mode') == 'direct'
                and proof.get('proxyUsed') is False
                and proof.get('country') == record['expectedExitCountry']
                and proof.get('ip') == record['expectedExitIp']
                and proof.get('expected_ip_matched') is True
                and proof.get('transports') == 'requests + httplib2'
                and proof.get('exceptionSha256') == digest)
    except Exception:
        return False


def _location(body, record):
    data = json.loads(body)
    assert isinstance(data, dict) and data.get('country') == record['expectedExitCountry'], 'Normal-route country did not match the owner-approved observed exit'
    address = ipaddress.ip_address(data.get('ip', ''))
    assert address.is_global and str(address) == record['expectedExitIp'], 'Normal-route address did not match the owner-approved observed exit'
    return str(address), data['country']


def check(project):
    """Read-only TLS/exit checks with both uploader libraries and no social keys."""
    try:
        binding = exception_for(project)
        assert binding is not None, 'No direct-route exception'
        record = binding['record']
        import requests
        import httplib2
        with requests.Session() as session:
            session.trust_env = False
            response = session.get(LOCATION_URL, proxies={}, timeout=(10, 15), verify=True, allow_redirects=False)
            try:
                assert response.status_code == 200, 'Normal-route read-only location check failed'
                first = _location(response.text, record)
            finally:
                response.close()
        transport = httplib2.Http(proxy_info=None, timeout=15, disable_ssl_certificate_validation=False)
        transport.follow_redirects = False
        try:
            response, body = transport.request(LOCATION_URL, 'GET')
            assert int(response.status) == 200, 'Normal-route second transport location check failed'
            second = _location(body.decode('utf-8'), record)
        finally:
            transport.close()
        assert first == second, 'Normal-route exit changed between transport checks'
        assert exception_for(project)['sha256'] == binding['sha256'], 'Direct-route approval changed during check'
        proof = {'mode': 'direct', 'proxyUsed': False, 'country': first[1], 'ip': first[0],
                 'expected_ip_matched': True, 'transports': 'requests + httplib2',
                 'location_service': LOCATION_URL, 'exceptionSha256': binding['sha256']}
        return {'status': 'PASS', 'checkOnly': True, 'publicationReserved': False,
                'newUploads': 0, 'exit_check': proof}
    except Exception as error:
        # Exception text can contain endpoint/transport secrets; return only its class.
        return {'status': 'ROUTE_NOT_READY', 'checkOnly': True, 'publicationReserved': False,
                'newUploads': 0, 'reason': 'The owner-approved normal route did not pass its read-only dual-transport check.',
                'errorType': type(error).__name__}


def _command(project, command):
    assert len(command) >= 2 and Path(command[0]).resolve() == Path(sys.executable).resolve() and not command[1].startswith('-'), 'An explicit canonical Python publisher is required'
    script = Path(command[1])
    allowed = {Path(project) / 'scripts' / name for name in (
        'publish.py', 'verify-metadata.py', 'verify-covers.py')}
    allowed.add(ROOT / 'scripts/facebook_stories.py')
    assert script in allowed and script == script.resolve() and script.is_file(), 'Normal-route command is outside this one publisher scope'
    if script == ROOT / 'scripts/facebook_stories.py':
        assert '--run-id' in command and command[command.index('--run-id') + 1] == RUN, 'Normal-route Story command identifies another run'
        assert '--project' in command and command[command.index('--project') + 1] == str(project), 'Normal-route Story command identifies another project'
    return command


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, required=True)
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ['--'] else args.command
    try:
        binding = exception_for(args.project)
        assert binding is not None, 'No one-run direct-route authority'
        if command:
            command = _command(args.project, command)
        result = check(args.project)
        assert result['status'] == 'PASS', 'Normal-route verification failed; no command was started'
        print(json.dumps({'exit_check': result['exit_check'], 'command_requested': bool(command)}), flush=True)
        if not command:
            return 0
        child_environment = dict(os.environ)
        for key in PROXY_KEYS + ('NO_PROXY', 'no_proxy'):
            child_environment.pop(key, None)
        child_environment.update({MARKER_RUN: RUN, MARKER_SHA: binding['sha256']})
        return subprocess.run(command, env=child_environment).returncode
    except Exception as error:
        print(json.dumps({'status': 'DIRECT_ROUTE_HELD', 'errorType': type(error).__name__,
                          'reason': 'The exact owner-approved normal-route command was not started or could not complete.'}), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
