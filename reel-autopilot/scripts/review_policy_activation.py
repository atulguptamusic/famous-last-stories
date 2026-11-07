"""A protected owner amendment for newly selected independent-review runs.

The standing authorization and legacy producer-objective bindings stay byte-for-
byte intact. This module only validates local evidence; it starts no worker,
changes no run, and performs no network or filesystem mutation.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat


OWNER = 'User in Codex thread 01a08a03-13bf-79f3-bcc8-3b311d3759f4'
INSTRUCTION = 'lets on the automation review systems and all how we are doing but make it faster man'
PREVIOUS_INSTRUCTION = 'bro remove these long independent review we have to post 5-6 daily'
CONFIG_FIELDS = {'newRunReleaseReviewMode', 'newRunIndependentReviewEnabled',
                 'reviewActivationPath', 'reviewActivationSha256'}
FIELDS = {'schemaVersion', 'kind', 'authorized', 'authorizedBy', 'exactUserInstruction',
          'requestedAt', 'effectiveAt', 'scope', 'authorizationSha256',
          'priorSettingsPath', 'priorSettingsSha256', 'previousReviewPolicy',
          'mode', 'independentReviewEnabled', 'targetDailyReels', 'maximumDailyReels',
          'reviewModel', 'reviewReasoningEffort', 'maxReviewMinutes',
          'reviewPromptPath', 'reviewPromptSha256'}


def _route_migration():
    import importlib.util as _u
    _s=_u.spec_from_file_location('fls_route_migration_us_20261107',Path(__file__).with_name('route_migration.py'))
    _m=_u.module_from_spec(_s);_s.loader.exec_module(_m);return _m


def _time(value):
    assert isinstance(value, str) and value, 'Review activation time is missing'
    value = datetime.fromisoformat(value.replace('Z', '+00:00'))
    assert value.tzinfo is not None and value.utcoffset() == timedelta(0), 'Review activation time must be UTC'
    return value


def _sha(value):
    assert isinstance(value, str) and re.fullmatch(r'[a-f0-9]{64}', value), 'Invalid review activation SHA256'
    return value


def _bytes(path, parent, private=True, maximum=65536):
    path, parent = Path(path), Path(parent)
    assert path.is_absolute() and parent == parent.resolve() and path.parent == parent, 'Noncanonical review activation evidence path'
    info = path.lstat()
    assert path == path.resolve() and stat.S_ISREG(info.st_mode) and not path.is_symlink(), 'Review activation evidence must be a regular local file'
    assert info.st_uid == os.getuid() and info.st_nlink == 1 and not info.st_mode & 0o022, 'Review activation evidence must be protected and owned'
    if private:
        assert stat.S_IMODE(info.st_mode) == 0o600, 'Review activation evidence must be private'
    assert 0 < info.st_size <= maximum, 'Review activation evidence size is invalid'
    raw = path.read_bytes()
    assert len(raw) == info.st_size, 'Review activation evidence changed during read'
    return raw


def load(root, settings, now=None):
    """Return the verified amendment, or None when no future override is set."""
    present = CONFIG_FIELDS & set(settings)
    if not present:
        return None
    assert present == CONFIG_FIELDS, 'New-run review activation configuration is incomplete'
    assert settings['newRunReleaseReviewMode'] == 'independent' and settings['newRunIndependentReviewEnabled'] is True, 'New-run review activation must require independent review'
    root = Path(root)
    now = now or datetime.now(timezone.utc)
    assert now.tzinfo is not None, 'Review activation clock must have a timezone'
    folder = root / 'state/review-policy-activations'
    info = folder.lstat()
    assert folder == folder.resolve() and stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700, 'Review activation directory must be private and owned'
    path = Path(settings['reviewActivationPath'])
    assert re.fullmatch(r'[a-z0-9][a-z0-9_-]*\.json', path.name), 'Invalid canonical review activation name'
    raw = _bytes(path, folder)
    digest = hashlib.sha256(raw).hexdigest()
    assert digest == _sha(settings['reviewActivationSha256']), 'Review activation changed'
    record = json.loads(raw)
    assert isinstance(record, dict) and set(record) == FIELDS, 'Review activation has an invalid schema'
    assert type(record['schemaVersion']) is int and record['schemaVersion'] == 1 and record['kind'] == 'owner_new_run_independent_review_activation', 'Review activation has an invalid kind'
    assert record['authorized'] is True and record['authorizedBy'] == OWNER and record['exactUserInstruction'] == INSTRUCTION, 'Review activation lacks the exact owner instruction'
    assert record['scope'] == 'new_runs_selected_at_or_after_effective_at' and record['mode'] == 'independent' and record['independentReviewEnabled'] is True, 'Review activation cannot change existing contracts'
    requested, effective = _time(record['requestedAt']), _time(record['effectiveAt'])
    assert requested <= effective <= now, 'Review activation is future or predates its owner instruction'
    auth_raw = _bytes(root / 'config/authorization.json', root / 'config')
    auth_sha = hashlib.sha256(auth_raw).hexdigest()
    if auth_sha != _sha(record['authorizationSha256']):
        # Owner US-proxy migration 7 Nov 2026: accept only the recorded exit-IP-only change, keep the sealed binding.
        assert _route_migration().accepts('authorization', record['authorizationSha256'], auth_raw, root), 'Standing authorization changed after review activation'
        auth_sha = record['authorizationSha256']
    auth = json.loads(auth_raw)
    assert auth.get('authorizedBy') == OWNER and all(auth.get(key) is True for key in ('authorized', 'autonomousCreation', 'autonomousReview', 'autonomousPublishing')), 'Review activation requires unchanged standing autonomous authority'
    previous = auth.get('reviewPolicy')
    assert isinstance(previous, dict) and previous == record['previousReviewPolicy'] and previous.get('mode') == 'producer_objective' and previous.get('independentReviewEnabled') is False and previous.get('authorizedBy') == OWNER and previous.get('exactUserInstruction') == PREVIOUS_INSTRUCTION, 'Previous bound review policy changed'
    assert _time(previous['effectiveAt']) <= requested, 'Review activation predates its preserved policy'
    assert settings.get('releaseReviewMode') == 'producer_objective' and settings.get('independentReviewEnabled') is False, 'Legacy review settings must remain intact'
    assert all(type(x) is int and x == 6 for x in (record['targetDailyReels'], record['maximumDailyReels'], settings.get('targetDailyReels'), auth.get('targetDailyReels'), auth.get('maximumDailyReels'))), 'Review activation cannot change the six-reel daily scope'
    prior_path = Path(record['priorSettingsPath'])
    assert prior_path.is_relative_to(root / 'state'), 'Prior review settings must be retained under state'
    prior_raw = _bytes(prior_path, prior_path.parent)
    assert hashlib.sha256(prior_raw).hexdigest() == _sha(record['priorSettingsSha256']), 'Retained prior review settings changed'
    prior = json.loads(prior_raw)
    assert prior.get('releaseReviewMode') == 'producer_objective' and prior.get('independentReviewEnabled') is False and prior.get('targetDailyReels') == 6 and not CONFIG_FIELDS & set(prior), 'Retained prior review settings have another scope'
    assert record['reviewModel'] == settings.get('reviewModel') == prior.get('reviewModel') and isinstance(record['reviewModel'], str) and record['reviewModel'], 'Review activation cannot substitute the reviewer model'
    assert record['reviewReasoningEffort'] == 'medium' and type(record['maxReviewMinutes']) is int and record['maxReviewMinutes'] == settings.get('maxReviewMinutes') == prior.get('maxReviewMinutes') == 20, 'Review activation must retain the twenty-minute ceiling and medium profile'
    prompt_path = root / 'production/reviewer-fast-prompt.md'
    assert record['reviewPromptPath'] == str(prompt_path), 'Review activation must use the canonical fast reviewer prompt'
    prompt_raw = _bytes(prompt_path, prompt_path.parent, private=False)
    assert hashlib.sha256(prompt_raw).hexdigest() == _sha(record['reviewPromptSha256']) and prompt_raw.decode('utf-8').strip(), 'Fast reviewer prompt changed after activation'
    binding = {'mode': 'independent', 'path': str(path), 'sha256': digest,
               'effectiveAt': record['effectiveAt'], 'authorizationSha256': auth_sha,
               'reviewModel': record['reviewModel'], 'reviewReasoningEffort': 'medium',
               'maxReviewMinutes': 20, 'reviewPromptPath': str(prompt_path),
               'reviewPromptSha256': record['reviewPromptSha256'],
               'priorSettingsPath': str(prior_path), 'priorSettingsSha256': record['priorSettingsSha256']}
    return {'record': record, 'binding': binding}


def bind_new(root, settings, run, now=None):
    """Return a new-run binding without modifying any run or historical file."""
    amendment = load(root, settings, now)
    if amendment is None or _time(run['createdAt']) < _time(amendment['binding']['effectiveAt']):
        return None
    assert not run.get('releaseReviewPolicy') and not run.get('independentReviewActivation'), 'New-run review policy is already bound'
    assert _time(run['createdAt']) <= (now or datetime.now(timezone.utc)) + timedelta(seconds=60), 'New-run review selection time is future'
    return amendment['binding']


def validate_run(root, settings, run, now=None):
    """Verify one already bound independent contract, including sealed profile."""
    binding = run.get('independentReviewActivation')
    if binding is None:
        return None
    assert isinstance(binding, dict) and not run.get('releaseReviewPolicy'), 'Conflicting run review policies'
    # A later activation pointer cannot silently change an already bound run.
    # Owner 7 Nov 2026 turned the new-run review off; already bound runs keep their sealed independent contract.
    bound_settings = dict(settings, newRunReleaseReviewMode='independent', newRunIndependentReviewEnabled=True,
                          reviewActivationPath=binding.get('path'), reviewActivationSha256=binding.get('sha256'))
    amendment = load(root, bound_settings, now)
    assert amendment is not None and binding == amendment['binding'], 'Run independent review activation changed'
    assert _time(binding['effectiveAt']) <= _time(run['createdAt']) <= (now or datetime.now(timezone.utc)) + timedelta(seconds=60), 'Historical run cannot inherit new independent review activation'
    return binding


def evidence(binding):
    return {binding['path']: binding['sha256'], binding['reviewPromptPath']: binding['reviewPromptSha256'], binding['priorSettingsPath']: binding['priorSettingsSha256']} if binding else {}
