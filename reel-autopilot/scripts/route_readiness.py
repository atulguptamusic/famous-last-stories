"""Check the existing US route before reserving a publication slot.

This optimization never starts an API command or replaces the uploader's own
mandatory route check. The parent reads no proxy or social credentials.
"""
import hashlib
import ipaddress
import json
import os
import signal
import stat
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


MAXIMUM_OUTPUT_BYTES = 16384
DEFAULT_TIMEOUT_SECONDS = 60
TEMPLATE_NAME = 'remotion-beatles-animal-rule-20261003'
MESSAGES = {
    'LOCAL_SCOPE_INVALID': 'The canonical route-check inputs are unavailable or unsafe.',
    'AUTHORIZATION_INACTIVE': 'Current authorization does not permit the required US route.',
    'ROUTE_CHECK_TIMEOUT': 'The read-only US route check timed out; no publication was reserved.',
    'ROUTE_CHECK_FAILED': 'The read-only US route check failed; no publication was reserved.',
    'ROUTE_PROOF_INVALID': 'The read-only check did not verify the required US exit with both transports.',
    'LOCAL_INPUT_CHANGED': 'Canonical route-check inputs changed during the read-only check.',
}


def _held(code):
    return {'status': 'ROUTE_NOT_READY', 'reasonCode': code, 'reason': MESSAGES[code],
            'checkedAt': datetime.now(timezone.utc).isoformat(),
            'checkOnly': True, 'publicationReserved': False, 'newUploads': 0}


def _directory(path):
    path = Path(path)
    if not path.is_absolute() or path != path.resolve():
        raise ValueError('Noncanonical directory')
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o002:
        raise ValueError('Unsafe directory')


def _owned_bytes(path, maximum, *, private=False):
    path = Path(path)
    if not path.is_absolute() or path != path.resolve():
        raise ValueError('Noncanonical file')
    before = path.lstat()
    if (not stat.S_ISREG(before.st_mode) or before.st_uid != os.getuid() or
            before.st_nlink != 1 or before.st_mode & 0o002 or
            private and stat.S_IMODE(before.st_mode) != 0o600 or
            not 0 < before.st_size <= maximum):
        raise ValueError('Unsafe file')
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as source:
        actual = os.fstat(source.fileno())
        signature = lambda item: (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns,
                                  item.st_ctime_ns, item.st_mode, item.st_uid, item.st_nlink)
        if signature(actual) != signature(before):
            raise ValueError('File changed before reading')
        raw = source.read(maximum + 1)
        if signature(os.fstat(source.fileno())) != signature(actual):
            raise ValueError('File changed while reading')
    if signature(path.lstat()) != signature(before) or not 0 < len(raw) <= maximum:
        raise ValueError('File changed after reading')
    return raw


def _inputs(root, workspace, template):
    root, workspace, template = Path(root), Path(workspace), Path(template)
    if root != workspace / 'reel-autopilot' or template != workspace / TEMPLATE_NAME:
        raise ValueError('Unexpected route-check scope')
    for path in (workspace, root, root / 'config', template, template / 'scripts',
                 workspace / 'upload-network'):
        _directory(path)
    paths = {
        root / 'config/authorization.json': (32768, True),
        root / 'config/settings.json': (65536, True),
        template / 'scripts/us-route.py': (65536, False),
        workspace / 'upload-network/us_proxy.py': (131072, False),
    }
    raw = {path: _owned_bytes(path, maximum, private=private)
           for path, (maximum, private) in paths.items()}
    authority = json.loads(raw[root / 'config/authorization.json'])
    settings = json.loads(raw[root / 'config/settings.json'])
    if not isinstance(authority, dict) or not isinstance(settings, dict):
        raise ValueError('Invalid route-check authority')
    signatures = {str(path): hashlib.sha256(value).hexdigest() for path, value in raw.items()}
    return authority, settings, signatures


def _stop_group(child):
    """Bound timeout cleanup to this newly created process group."""
    try:
        os.killpg(child.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        child.communicate(timeout=2)
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    child.communicate(timeout=2)


def check(root, workspace, template, *, timeout_seconds=DEFAULT_TIMEOUT_SECONDS):
    """Return sanitized PASS proof or ROUTE_NOT_READY, without reserving anything.

    ``root`` is the canonical reel-autopilot directory; ``workspace`` its parent;
    ``template`` is the existing publisher TEMPLATE. Call under the publisher
    lock before creating a reservation. Never persist subprocess output.
    """
    try:
        if type(timeout_seconds) not in (int, float) or not 0 < timeout_seconds <= 60:
            return _held('LOCAL_SCOPE_INVALID')
        authority, settings, signatures = _inputs(root, workspace, template)
        expected = ipaddress.ip_address(authority.get('requiredExitIp', ''))
        if (settings.get('enabled') is not True or
                settings.get('authorization') != 'config/authorization.json' or
                authority.get('authorized') is not True or
                authority.get('autonomousPublishing') is not True or
                authority.get('requiredUploadCountry') != 'US' or
                authority.get('directFallbackAllowed') is not False or
                not expected.is_global):
            return _held('AUTHORIZATION_INACTIVE')
    except Exception:
        return _held('LOCAL_SCOPE_INVALID')

    command = [sys.executable, '-B', str(Path(template) / 'scripts/us-route.py')]
    try:
        child = subprocess.Popen(command, cwd=str(workspace), stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 start_new_session=True, close_fds=True)
        try:
            stdout, stderr = child.communicate(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            _stop_group(child)
            return _held('ROUTE_CHECK_TIMEOUT')
        if child.returncode != 0:
            return _held('ROUTE_CHECK_FAILED')
        if (not isinstance(stdout, bytes) or not isinstance(stderr, bytes) or
                len(stdout) > MAXIMUM_OUTPUT_BYTES or len(stderr) > MAXIMUM_OUTPUT_BYTES):
            return _held('ROUTE_PROOF_INVALID')
        # Successful helpers emit exactly one JSON result. Ignore no surrounding
        # output that could be an untrusted credential-bearing diagnostic.
        lines = [line for line in stdout.splitlines() if line.strip()]
        if len(lines) != 1:
            return _held('ROUTE_PROOF_INVALID')
        result = json.loads(lines[0])
        proof = result.get('exit_check') if isinstance(result, dict) else None
        if (not isinstance(proof, dict) or result.get('command_requested') is not False or
                proof.get('country') != 'US' or proof.get('ip') != str(expected) or
                proof.get('expected_ip_matched') is not True or
                proof.get('transports') != 'requests + httplib2'):
            return _held('ROUTE_PROOF_INVALID')
    except Exception:
        return _held('ROUTE_PROOF_INVALID')
    finally:
        # Raw child diagnostics may contain authenticated proxy URLs. They are
        # never returned, logged, included in exceptions or written to disk.
        stdout = stderr = None

    try:
        if _inputs(root, workspace, template)[2] != signatures:
            return _held('LOCAL_INPUT_CHANGED')
    except Exception:
        return _held('LOCAL_INPUT_CHANGED')
    return {'status': 'PASS', 'checkedAt': datetime.now(timezone.utc).isoformat(),
            'checkOnly': True, 'publicationReserved': False, 'newUploads': 0,
            'exit_check': {'country': 'US', 'ip': str(expected),
                           'transports': 'requests + httplib2', 'expected_ip_matched': True},
            'uploaderRouteCheckStillRequired': True, 'inputSha256': signatures}
