"""Finish known accepted platform IDs; never create or replay a video upload.

The existing minute publisher owns this path. Its publisher lock also excludes
all canonical source deletion, while unrelated private archive intake may run.
Only newly generated, standing-independent preparations are supported. Unknown
IDs, owner timing/quality exceptions and unfinished completion attempts require
manual reconciliation rather than an automatic retry.
"""
from datetime import datetime, timedelta
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat


MAX_ATTEMPTS = 3
COOLDOWN = timedelta(minutes=15)
MAX_AGE = timedelta(hours=24)
VERIFIED = {'PUBLISHED_VERIFIED', 'PUBLISHED_VERIFIED_WITH_REGIONAL_RESTRICTIONS'}
METADATA = {'youtube-upload.json', 'facebook-upload.json',
            'facebook-batch.json', 'facebook-description.txt'}


def _time(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    assert parsed.tzinfo is not None, 'Completion timestamps require a timezone'
    return parsed


def _owned(path, *, single=True):
    path = Path(path)
    info = path.lstat()
    assert (path.is_absolute() and path == path.resolve()
            and stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
            and not info.st_mode & 0o022 and (not single or info.st_nlink == 1)), 'Unsafe completion evidence'
    return path


def _json(path, *, maximum=1024 * 1024):
    path = _owned(path)
    assert path.stat().st_size <= maximum, 'Oversized completion evidence'
    value = json.loads(path.read_bytes())
    return value


def _publisher_guard(C):
    """Verify the caller already owns the canonical publisher boundary."""
    path = _owned(C.ROOT / 'state/publisher.lock')
    with path.open('a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        fcntl.flock(handle, fcntl.LOCK_UN)
    raise AssertionError('Canonical publisher lock must already be held')


def _exclusive(path, value):
    raw = (json.dumps(value, indent=2, ensure_ascii=False) + '\n').encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as handle:
        handle.write(raw); handle.flush(); os.fsync(handle.fileno())
    parent = os.open(Path(path).parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(parent)
    finally:
        os.close(parent)


def _journal(C, run):
    folder = C.ROOT / 'runs' / run['id'] / 'partial-publication-completion'
    if not folder.exists() and not folder.is_symlink():
        return folder, []
    info = folder.lstat()
    assert (folder == folder.resolve() and stat.S_ISDIR(info.st_mode)
            and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700), 'Unsafe completion journal'
    files = {path.name for path in folder.iterdir()}
    attempts = []
    for number in range(1, MAX_ATTEMPTS + 1):
        name = f'attempt-{number:03}.json'
        result_name = f'attempt-{number:03}.result.json'
        if name not in files:
            break
        attempt = _json(folder / name)
        assert (attempt.get('schemaVersion') == 1 and attempt.get('kind') == 'existing_id_completion_attempt'
                and attempt.get('runId') == run['id'] and attempt.get('attempt') == number), 'Completion journal identity changed'
        assert result_name in files, 'An unfinished completion attempt requires manual reconciliation'
        result = _json(folder / result_name)
        assert (result.get('attemptSha256') == C.sha(folder / name)
                and result.get('runId') == run['id'] and result.get('attempt') == number
                and result.get('status') in {'COMPLETION_HELD', *VERIFIED}
                and _time(attempt['startedAt']) <= _time(result['finishedAt']) <= C.NOW()), 'Completion result changed'
        assert result['status'] == 'COMPLETION_HELD', 'A completed publication must never replay'
        attempts.append((attempt, result))
    expected = {f'attempt-{n:03}{suffix}.json'
                for n in range(1, len(attempts) + 1) for suffix in ('', '.result')}
    assert files == expected, 'Unknown or noncontiguous completion journal'
    assert len(attempts) < MAX_ATTEMPTS, 'Completion attempt budget is spent'
    if attempts:
        assert C.NOW() >= _time(attempts[-1][1]['finishedAt']) + COOLDOWN, 'Completion cooldown remains active'
    return folder, attempts


def _seal(C, evidence):
    assert isinstance(evidence, dict) and evidence and len(evidence) <= 512, 'Missing bounded prepared evidence seal'
    for name, digest in evidence.items():
        path = _owned(name, single=False)
        assert path.is_relative_to(C.WORK) and re.fullmatch(r'[a-f0-9]{64}', digest), 'Prepared evidence escaped the workspace'
        assert C.sha(path) == digest, 'Prepared evidence changed'


def _us_available(restriction):
    if restriction is None:
        return True
    assert isinstance(restriction, dict), 'Unknown restriction evidence'
    blocked, allowed = restriction.get('blocked', []), restriction.get('allowed')
    assert isinstance(blocked, list) and (allowed is None or isinstance(allowed, list)), 'Unknown restriction evidence'
    return 'US' not in blocked and (allowed is None or 'US' in allowed)


def _route(folder, platform, auth):
    path = _owned(folder / (platform + '-run.log'))
    assert path.stat().st_size <= 8 * 1024 * 1024, 'Oversized route evidence'
    routes = []
    for line in path.read_text().splitlines():
        if not line.startswith('{'):
            continue
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict) and isinstance(value.get('exit_check'), dict):
            routes.append(value['exit_check'])
    assert routes and all(route.get('country') == 'US' and route.get('expected_ip_matched') is True
                          and route.get('ip') == auth['requiredExitIp'] for route in routes), 'Original upload route is unverified'


def _snapshot(C, c, run, pub):
    assert c.get('enabled') is True, 'Automation is paused'
    minimum = c.get('minFreeDiskMB', 1500)
    assert type(minimum) is int and minimum > 0 and shutil.disk_usage(C.WORK).free >= minimum * 1024**2, 'Publisher disk reserve is unavailable'
    hold = C.ROOT / 'state/platform-hold.json'
    assert not hold.exists() or C.NOW() >= _time(_json(hold)['until']), 'Platform cooldown remains active'
    rid = run['id']
    assert re.fullmatch(r'\d{8}T\d{6}Z', rid), 'Invalid run identity'
    run_path = _owned(C.ROOT / 'runs' / rid / 'run.json')
    assert _json(run_path) == run and run.get('status') == 'PUBLICATION_HELD', 'Held run changed'
    assert run.get('producerPhaseActive') is not True and not any(run.get(key) for key in (
        'receipt', 'ownerPublication', 'immediatePublicationRequest', 'archive',
        'preflightContinuation', 'preuploadRecoveryHistory', 'preflightRecoveryHistory',
        'publisherActivationRecovery', 'partialPublicationCompletion')), 'Unsupported recovery or existing outcome'
    assert timedelta(0) <= C.NOW() - _time(run['publishStartedAt']) <= MAX_AGE and run.get('slot'), 'Original reservation is stale or missing'
    project = Path(run['projectPath'])
    assert (project.parent == C.WORK and project == project.resolve()
            and project.name.startswith('remotion-auto-') and project.is_dir()
            and project.stat().st_uid == os.getuid() and not project.stat().st_mode & 0o022), 'Noncanonical completion project'
    archive = C.ROOT / 'storage/archives' / project.name
    assert not archive.exists() and not archive.is_symlink(), 'Archived publication needs manual reconciliation'
    folder = project / 'publish'
    assert folder == folder.resolve() and folder.is_dir() and folder.stat().st_uid == os.getuid() and not folder.stat().st_mode & 0o022, 'Unsafe preparation directory'
    children = list(folder.iterdir())
    assert len(children) <= 128, 'Unbounded preparation directory'
    for child in children:
        _owned(child)  # Optional future output paths cannot hide unsafe links.
    final_path = folder / 'final-receipt.json'
    assert not final_path.exists() and not final_path.is_symlink(), 'Existing final receipt requires commit reconciliation, never replay'
    expected_attempts = {platform + '-upload-attempt.json' for platform in ('facebook', 'youtube')}
    assert {path.name for path in folder.glob('*upload-attempt*.json')} == expected_attempts, 'Missing or ambiguous upload attempts'
    ledger = _json(C.ROOT / 'state/publications.json')
    entries = [entry for entry in ledger if entry.get('id') == rid or entry.get('projectPath') == str(project)]
    assert len(entries) == 1, 'The original reservation is missing or ambiguous'
    entry = entries[0]
    assert (entry.get('id') == rid and entry.get('projectPath') == str(project)
            and entry.get('sha256') == run.get('videoSha256') and entry.get('slot') == run['slot']
            and entry.get('status') == 'PUBLICATION_HELD'
            and _time(run['publishStartedAt']) <= _time(entry['at']) <= C.NOW()), 'Original ledger reservation differs'
    auth_path = _owned(C.ROOT / 'config/authorization.json')
    auth = _json(auth_path)
    assert (auth.get('authorized') is True and auth.get('autonomousPublishing') is True
            and auth.get('requiredUploadCountry') == 'US' and auth.get('directFallbackAllowed') is False
            and auth.get('facebookSchedulingAllowed') is False), 'Standing publication authority changed'
    delivery = _json(project / 'delivery.json')
    draft = _json(project / 'output/post-draft.json')
    video = pub.asset_path(project, delivery.get('video'), 'Video')
    cover = pub.asset_path(project, delivery.get('cover'), 'Cover')
    digest = C.sha(_owned(video, single=False))
    assert digest == delivery.get('sha256') == run.get('videoSha256'), 'Existing approved export changed'
    approval_path = _owned(folder / 'authorization.json')
    approval = _json(approval_path)
    assert (approval.get('instruction') == 'autonomous_post' and approval.get('runId') == rid
            and approval.get('approvedSha256') == digest and approval.get('approvedCoverSha256') == C.sha(_owned(cover, single=False))
            and approval.get('standingAuthorizationSha256') == C.sha(auth_path)
            and approval.get('maximumNewUploadsPerPlatform') == 1 and approval.get('modifyExistingUploads') is False
            and approval.get('requiredUploadCountry') == 'US' and approval.get('directFallbackAllowed') is False
            and approval.get('youtubeChannelId') == auth.get('youtubeChannelId')
            and approval.get('facebookPageId') == auth.get('facebookPageId')
            and set(approval.get('platforms', [])) == {'facebook', 'youtube'}
            and not approval.get('ownerApproval') and not approval.get('immediateRequest')
            and not approval.get('releaseReviewPolicy')), 'Prepared standing authority changed'
    activation = C.REVIEW_ACTIVATION.validate_run(C.ROOT, c, run, C.NOW())
    assert activation and approval.get('independentReviewActivation') == activation, 'Current independent contract is missing'
    gate_path = project / 'qa/autopilot-gate.json'
    gate = _json(gate_path)
    review_path = project / 'qa/production-review.json'
    review = _json(review_path)
    reviewer = review.get('reviewer', {})
    assert (gate.get('status') == 'READY_TO_PUBLISH' and gate.get('videoSha256') == digest
            and gate.get('authorizationSha256') == C.sha(auth_path)
            and review.get('status') == 'PASS' and review.get('videoSha256') == digest
            and reviewer.get('role') == 'independent_codex_reviewer'
            and str(reviewer.get('runId', '')).startswith(rid + '-independent-review')
            and gate.get('evidenceSha256', {}).get(str(review_path)) == C.sha(review_path)), 'Independent release evidence changed'
    _seal(C, gate.get('evidenceSha256'))
    prepared = _json(folder / 'gate-inputs.json')
    _seal(C, prepared)
    assert prepared.get(str(gate_path)) == C.sha(gate_path), 'Prepared release gate is unsealed'
    assert set(approval.get('approvedMetadata', {})) == METADATA, 'Metadata seal differs'
    for name, expected in approval['approvedMetadata'].items():
        assert C.sha(_owned(folder / name)) == expected, 'Prepared metadata changed'
    expected_provenance = pub.attempt_authorization(approval, C.sha(approval_path))
    attempts = {platform: _json(folder / (platform + '-upload-attempt.json')) for platform in ('facebook', 'youtube')}
    receipts = {platform: _json(folder / (platform + '-upload-receipt.json')) for platform in ('facebook', 'youtube')}
    for platform in attempts:
        attempt, receipt = attempts[platform], receipts[platform]
        assert (attempt.get('sha256') == receipt.get('sha256') == digest
                and attempt.get('video_id') == receipt.get('video_id')
                and attempt.get('authorizationProvenance') == expected_provenance), 'Upload identity or one-attempt authority changed'
        _route(folder, platform, auth)
    fb, yt = receipts['facebook'], receipts['youtube']
    assert (attempts['facebook'].get('state') == 'publish-finalized' and fb.get('success') is True
            and fb.get('page_id') == auth['facebookPageId'] and fb.get('state') == 'PUBLISHED'
            and fb.get('publish_at') is None and fb.get('thumbnail_applied') is True
            and re.fullmatch(r'\d{1,30}', str(fb.get('video_id', '')))), 'Facebook is not an exact successful immediate publication'
    assert (attempts['youtube'].get('state') == 'uploaded'
            and re.fullmatch(r'[A-Za-z0-9_-]{11}', str(yt.get('video_id', '')))
            and type(yt.get('thumbnail_uploaded')) is bool
            and yt.get('shorts_url') == 'https://www.youtube.com/shorts/' + yt['video_id']), 'YouTube upload has no exact accepted ID'
    assert _us_available(yt.get('regionRestriction')), 'Known US restriction excludes completion'
    observations = [fb.get('inspection', {})]
    for name in ('verification.json', 'metadata-verification.json'):
        if (folder / name).exists():
            observations.append(_json(folder / name).get('facebook', {}))
    assert all(pub.facebook_copyright_state(value.get('status', {}))['result'] != 'MATCHES_REPORTED'
               and value.get('copyrightCheck', {}).get('result') != 'MATCHES_REPORTED' for value in observations), 'Known copyright match excludes completion'
    if (folder / 'youtube-restriction-alert.json').exists():
        alert = _json(folder / 'youtube-restriction-alert.json')
        assert alert.get('usAvailable') is not False and _us_available(alert.get('restriction')), 'Known US restriction excludes completion'
    if (folder / 'youtube-prepublic-availability-checks.json').exists():
        checks = _json(folder / 'youtube-prepublic-availability-checks.json')
        assert isinstance(checks, list) and len(checks) <= 100 and all(_us_available(check.get('regionRestriction')) for check in checks), 'Known US restriction excludes completion'
    generated = pub._publisher_scripts(project, delivery, draft, video,
                                       _json(project / 'research/autopilot-topic.json'), C.sha(approval_path))
    script_hashes = {}
    for name, source in generated.items():
        path = _owned(project / 'scripts' / name)
        assert path.read_bytes() == source.encode(), 'Only exact current future publisher scripts may auto-complete'
        script_hashes[name] = C.sha(path)
    proof = C._publication_process_snapshot(project, rid)
    assert proof.get('sameUserProcessTableReadable') is True and not proof.get('activeProjectProcesses'), 'Project publication helpers remain active'
    focus, _ = C._owner_artist_focus()
    assert not focus or not C._artist_focus_publication_hold(run, focus), 'Owner artist focus changed'
    stable = {'authorizationSha256': C.sha(auth_path), 'preparedAuthorizationSha256': C.sha(approval_path),
              'videoSha256': digest, 'gateInputsSha256': C.sha(folder / 'gate-inputs.json'),
              'generatedScriptsSha256': script_hashes,
              'uploadAttemptsSha256': {name: C.sha(folder / (name + '-upload-attempt.json')) for name in attempts},
              'facebookReceiptSha256': C.sha(folder / 'facebook-upload-receipt.json'),
              'publishStartedAt': run['publishStartedAt'], 'slot': run['slot'],
              'ledgerReservationSha256': hashlib.sha256(json.dumps(entry, sort_keys=True).encode()).hexdigest(),
              'facebookId': fb['video_id'], 'youtubeId': yt['video_id']}
    return {'run': run, 'project': project, 'ledger': ledger, 'entry': entry,
            'bindings': stable, 'processProof': proof, 'auth': auth}


def _final(C, snap, receipt):
    binding = snap['bindings']
    assert (receipt.get('status') in VERIFIED and receipt.get('runId') == snap['run']['id']
            and receipt.get('sha256') == binding['videoSha256']
            and receipt.get('facebook') == 'https://www.facebook.com/reel/' + binding['facebookId'] + '/'
            and receipt.get('youtube') == 'https://www.youtube.com/shorts/' + binding['youtubeId']
            and receipt.get('remoteCoversVerified') is True
            and receipt.get('shortsPlaylistMembershipCount') == 1
            and receipt.get('facebookSchedulingUsed') is False
            and receipt.get('newUploadsPerPlatform') == 1
            and C.NOW() - timedelta(hours=1) <= _time(receipt.get('verifiedAt')) <= C.NOW()
            and _us_available(receipt.get('youtubeRegionRestrictions'))
            and receipt.get('facebookCopyrightCheck', {}).get('result') != 'MATCHES_REPORTED'), 'Final verified publication identity differs'
    for platform in ('facebook', 'youtube'):
        route = receipt.get('uploadRoutes', {}).get(platform, {})
        assert (route.get('country') == 'US' and route.get('expected_ip_matched') is True
                and route.get('ip') == snap['auth']['requiredExitIp']), 'Final US route is unverified'
        path = snap['project'] / 'publish' / (platform + '-upload-attempt.json')
        assert C.sha(_owned(path)) == binding['uploadAttemptsSha256'][platform], 'An original upload attempt changed'
    assert _json(snap['project'] / 'publish/final-receipt.json') == receipt, 'Final receipt is not durably recorded'
    return receipt


def consume(C, c, *, publisher_lock_held=False):
    """At most one bounded existing-ID completion under the minute publisher."""
    if publisher_lock_held is not True or c.get('enabled') is not True:
        return None
    try:
        _publisher_guard(C)
    except (AssertionError, OSError):
        return None
    pub = None
    for candidate in sorted(C.runs(), key=lambda run: run['id'], reverse=True)[:32]:
        if candidate.get('status') != 'PUBLICATION_HELD':
            continue
        try:
            folder, history = _journal(C, candidate)
            pub = pub or C.module('fls_partial_completion_publisher', C.ROOT / 'scripts/publisher.py')
            snap = _snapshot(C, c, candidate, pub)
            assert not history or history[0][0]['bindings'] == snap['bindings'], 'Original completion bindings changed'
        except (AssertionError, OSError, ValueError, KeyError, TypeError, AttributeError):
            continue  # An ineligible held reel must not block ordinary READY work.
        # A failed check-only proxy request has not entered the completion
        # command. Preserve the finite same-ID attempt allowance during an
        # outage, just as the normal publisher preserves READY reservations.
        try:
            route_path = C.ROOT / 'scripts/route_readiness.py'
            assert route_path.is_file(), 'Canonical route readiness helper is unavailable'
            route = C.module('fls_partial_completion_route_readiness', route_path).check(
                C.ROOT, C.WORK, pub.TEMPLATE, timeout_seconds=60)
            assert isinstance(route, dict) and route.get('status') == 'PASS', 'Verified US route is not ready'
        except Exception as error:
            return {'status': 'ROUTE_NOT_READY', 'runId': candidate['id'],
                    'reason': 'Verified US route is not ready for existing-ID completion',
                    'errorType': type(error).__name__, 'newVideoUploads': 0,
                    'completionAttemptsConsumed': 0}
        # The network check may take a minute. Revalidate local identity and
        # the unspent journal immediately before its durable one-use boundary.
        try:
            _publisher_guard(C)
            fresh_folder, fresh_history = _journal(C, candidate)
            fresh = _snapshot(C, C.assert_enabled(), candidate, pub)
            assert (fresh_folder == folder and fresh_history == history
                    and fresh['bindings'] == snap['bindings']
                    and fresh['run'] == snap['run'] and fresh['ledger'] == snap['ledger']), 'Completion inputs changed during route readiness'
            snap = fresh
        except (AssertionError, OSError, ValueError, KeyError, TypeError, AttributeError):
            return {'status': 'PARTIAL_COMPLETION_INPUTS_CHANGED', 'runId': candidate['id'],
                    'newVideoUploads': 0, 'completionAttemptsConsumed': 0}
        if not folder.exists():
            folder.mkdir(mode=0o700)
            parent_fd = os.open(folder.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(parent_fd)
            finally:
                os.close(parent_fd)
        number = len(history) + 1
        attempt_path = folder / f'attempt-{number:03}.json'
        result_path = folder / f'attempt-{number:03}.result.json'
        attempt = {'schemaVersion': 1, 'kind': 'existing_id_completion_attempt',
                   'runId': candidate['id'], 'attempt': number, 'startedAt': C.NOW().isoformat(),
                   'originalRun': candidate, 'originalLedgerEntry': snap['entry'],
                   'bindings': snap['bindings'], 'processProof': snap['processProof'],
                   'routeReadiness': {'status': route['status'], 'exit_check': route.get('exit_check')},
                   'allowedActions': ['finish_youtube', 'finalize_prepared'], 'newVideoUploads': 0}
        _exclusive(attempt_path, attempt)  # One-use boundary before any API command.
        final_verified = False
        try:
            pub.action(snap['project'], 'finish_youtube')
            receipt = _final(C, snap, pub.finalize_prepared(snap['project'], candidate))
            final_verified = True
            # Publication actions cannot silently change the original ledger or
            # run reservation. Commit only the genuine final verified receipt.
            assert _json(C.ROOT / 'runs' / candidate['id'] / 'run.json') == candidate, 'Run changed during completion'
            assert _json(C.ROOT / 'state/publications.json') == snap['ledger'], 'Ledger changed during completion'
            result = {'schemaVersion': 1, 'runId': candidate['id'], 'attempt': number,
                      'attemptSha256': C.sha(attempt_path), 'status': receipt['status'],
                      'finishedAt': C.NOW().isoformat(), 'receipt': receipt,
                      'newVideoUploads': 0}
            _exclusive(result_path, result)
            binding = {'attempt': number, 'auditPath': str(attempt_path),
                       'auditSha256': C.sha(attempt_path), 'resultPath': str(result_path),
                       'resultSha256': C.sha(result_path), 'verifiedAt': receipt['verifiedAt'],
                       'newVideoUploads': 0}
            run = dict(candidate, status=receipt['status'], receipt=receipt,
                       finishedAt=result['finishedAt'], partialPublicationCompletion=binding)
            run.pop('failure', None)  # Original failure remains in immutable attempt.originalRun.
            C.put(run)
            snap['entry'].update(status=receipt['status'], partialPublicationCompletion=binding)
            C.write(C.ROOT / 'state/publications.json', snap['ledger'])
            try:
                C.notify('partial-completion-' + candidate['id'], 'recovered',
                         'The existing Facebook Reel and YouTube Short are verified complete; no second video upload was created.',
                         links=[receipt['facebook'], receipt['youtube']], reports=[str(result_path)])
            except Exception:
                pass  # Reporting cannot downgrade already committed verified IDs.
            return {'status': receipt['status'], 'runId': candidate['id'],
                    'completion': binding, 'newVideoUploads': 0}
        except Exception as error:
            if final_verified:
                # The remote publication is verified. A local commit failure
                # needs reconciliation, never another finish command or timer
                # retry suggestion. The immutable attempt remains spent.
                if not result_path.exists():
                    _exclusive(result_path, {'schemaVersion': 1, 'runId': candidate['id'], 'attempt': number,
                                            'attemptSha256': C.sha(attempt_path),
                                            'status': 'COMMIT_RECONCILIATION_REQUIRED',
                                            'finishedAt': C.NOW().isoformat(), 'receipt': receipt,
                                            'errorType': type(error).__name__, 'newVideoUploads': 0})
                return {'status': 'COMMIT_RECONCILIATION_REQUIRED', 'runId': candidate['id'],
                        'attempt': number, 'newVideoUploads': 0, 'automaticRetryAllowed': False}
            if not result_path.exists():
                _exclusive(result_path, {'schemaVersion': 1, 'runId': candidate['id'], 'attempt': number,
                                        'attemptSha256': C.sha(attempt_path), 'status': 'COMPLETION_HELD',
                                        'finishedAt': C.NOW().isoformat(), 'errorType': type(error).__name__,
                                        'reason': 'Existing-ID completion failed; no upload may be replayed',
                                        'newVideoUploads': 0})
            return {'status': 'PARTIAL_COMPLETION_HELD', 'runId': candidate['id'],
                    'attempt': number, 'nextEligibleAt': (C.NOW() + COOLDOWN).isoformat(),
                    'newVideoUploads': 0}
    return None
