"""One exact local NameError recovery, consumed only under the publisher lock.

Request construction performs local reads only. Recovery preserves the failed
reservation and all preparation before changing the one generated scalar. It
does not clear an upload attempt or authorize a second platform upload.
"""
import ast
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat

RID = '20261012T091507Z'
PROJECT_NAME = 'remotion-auto-paul-simon-makeba-african-skies-' + RID
VIDEO_SHA = '2553d44ffac828f9709ef5743c375411cdfb6e41f3b4407369e82eec393f261c'
INSTRUCTION = 'Post next'
ERROR = "name 'REVIEW_ACTIVATION' is not defined"
PREPARATION = {'authorization.json', 'cover-selection.json', 'facebook-batch.json',
               'facebook-description.txt', 'facebook-error.json', 'facebook-inventory.json',
               'facebook-run.log', 'facebook-upload.json', 'gate-inputs.json',
               'preflight-run.log', 'preflight.json', 'youtube-inventory.json', 'youtube-upload.json'}


def _time(value):
    value = datetime.fromisoformat(value.replace('Z', '+00:00'))
    assert value.tzinfo is not None, 'Recovery time must be timezone aware'
    return value


def _owned(path, private=False):
    path = Path(path)
    info = path.lstat()
    assert path.is_absolute() and path == path.resolve() and stat.S_ISREG(info.st_mode), 'Recovery evidence must be a canonical regular file'
    assert info.st_uid == os.getuid() and info.st_nlink == 1 and not info.st_mode & 0o022, 'Recovery evidence must be owned and protected'
    if private:
        assert stat.S_IMODE(info.st_mode) == 0o600, 'Recovery request must be private'
    return path


def _seal(control, values):
    assert isinstance(values, dict) and values, 'Recovery evidence seal is missing'
    for name, digest in values.items():
        path = _owned(name)
        assert path.is_relative_to(control.WORK) and control.sha(path) == digest, 'Sealed recovery evidence changed'


def _module(control):
    return control.module('fls_activation_recovery_publisher', control.ROOT / 'scripts/publisher.py')


def _sync(path):
    """Persist local files/directories before the next irreversible boundary."""
    path = Path(path)
    flags = os.O_RDONLY | os.O_NOFOLLOW
    if path.is_dir():
        flags |= os.O_DIRECTORY
    fd = os.open(path, flags)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _original_execution_order(base):
    """The recorded NameError must precede attempt creation and client.start."""
    tree = ast.parse(base.read_text())
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'facebook')
    lines = [ast.unparse(node) for node in function.body]
    position = next(i for i, line in enumerate(lines) if line == "attempt = start_attempt('facebook', digest)")
    assert lines[position + 1] == 'video_id, upload_url = client.start()', 'Unsupported Facebook mutation order'
    before = '\n'.join(lines[:position])
    assert not any(word in before for word in ('client.start(', 'client.transfer(', 'client.finish(', 'client.set_thumbnail(')), 'Mutation precedes the local provenance check'


def _snapshot(control, c):
    assert c.get('enabled') is True, 'Automation is paused'
    root, work = Path(control.ROOT), Path(control.WORK)
    run_path = _owned(root / 'runs' / RID / 'run.json')
    run = control.read(run_path)
    assert run.get('id') == RID and run.get('status') == 'PUBLICATION_HELD' and run.get('producerPhaseActive') is not True, 'Exact inactive held run required'
    assert run.get('publishStartedAt') == '2026-10-12T11:38:00.763531+00:00' and run.get('slot') == '2026-10-12T07:00', 'Original reservation changed'
    assert run.get('videoSha256') == VIDEO_SHA and not any(run.get(k) for k in ('receipt', 'ownerPublication', 'archive', 'publisherActivationRecovery')), 'Existing outcome cannot be retried'
    project = work / PROJECT_NAME
    assert run.get('projectPath') == str(project) and project == project.resolve() and project.is_dir(), 'Recovery project differs'
    folder = project / 'publish'
    assert folder == folder.resolve() and folder.is_dir() and folder.stat().st_uid == os.getuid() and {f.name for f in folder.iterdir()} == PREPARATION, 'Unexpected preparation or upload evidence'
    preparation = {name: control.sha(_owned(folder / name)) for name in sorted(PREPARATION)}
    error = control.read(folder / 'facebook-error.json')
    assert error.get('type') == 'NameError' and error.get('message') == ERROR and error.get('new_upload_retry_allowed') is False, 'Unsupported failure'
    assert run.get('failure') == 'facebook failed; reconcile existing receipt, see ' + str(folder / 'facebook-run.log'), 'Failure classification changed'
    trace = [json.loads(line) for line in (folder / 'facebook-run.log').read_text().splitlines() if line.strip()]
    assert len(trace) == 2 and set(trace[0]) == {'exit_check', 'command_requested'} and trace[0]['command_requested'] is True and trace[1] == {'error': 'NameError', 'message': ERROR}, 'Unknown Facebook trace'
    route = trace[0]['exit_check']
    assert route.get('country') == 'US' and route.get('ip') == '23.27.60.34' and route.get('expected_ip_matched') is True and route.get('transports') == 'requests + httplib2', 'Original US route differs'
    assert _time(run['publishStartedAt']) < _time(error['at']) <= control.NOW(), 'Invalid failure chronology'
    proof = control._publication_process_snapshot(project, RID)
    assert proof.get('sameUserProcessTableReadable') is True and not proof.get('activeProjectProcesses'), 'Project publication helpers remain active'
    stories = root / 'runs' / RID / 'facebook-stories'
    assert not stories.is_symlink() and (not stories.exists() or stories.is_dir() and not any(stories.iterdir())), 'Story evidence requires reconciliation'
    ledger_path = _owned(root / 'state/publications.json')
    ledger = control.publications()
    entries = [entry for entry in ledger if entry.get('id') == RID or entry.get('projectPath') == str(project)]
    assert len(entries) == 1 and entries[0].get('id') == RID and entries[0].get('status') == 'PUBLICATION_HELD' and entries[0].get('sha256') == VIDEO_SHA and entries[0].get('slot') == run['slot'], 'Original single reservation differs'
    auth_path = _owned(root / 'config/authorization.json')
    auth = control.read(auth_path)
    assert auth.get('authorized') is True and auth.get('autonomousPublishing') is True and auth.get('requiredUploadCountry') == 'US' and auth.get('directFallbackAllowed') is False and auth.get('facebookSchedulingAllowed') is False, 'Standing publication authority changed'
    assert c.get('targetDailyReels') == auth.get('targetDailyReels') == auth.get('maximumDailyReels') == 6 and c.get('minimumGapMinutes') == 105, 'Recovery cannot expand caps or override spacing'
    pub = _module(control)
    delivery = control.read(project / 'delivery.json')
    video = pub.asset_path(project, delivery.get('video'), 'Video')
    cover = pub.asset_path(project, delivery.get('cover'), 'Cover')
    assert control.sha(video) == delivery.get('sha256') == VIDEO_SHA, 'Reviewed export changed'
    review = control.read(project / 'qa/production-review.json')
    gate = control.read(project / 'qa/autopilot-gate.json')
    assert review.get('status') == 'PASS' and review.get('videoSha256') == VIDEO_SHA and gate.get('status') == 'READY_TO_PUBLISH' and gate.get('videoSha256') == VIDEO_SHA and gate.get('authorizationSha256') == control.sha(auth_path), 'Independent approval changed'
    activation = control.REVIEW_ACTIVATION.validate_run(root, c, run, control.NOW())
    approval = control.read(folder / 'authorization.json')
    assert activation and approval.get('independentReviewActivation') == activation and not approval.get('releaseReviewPolicy') and not approval.get('ownerApproval'), 'Independent activation scope changed'
    assert approval.get('instruction') == 'autonomous_post' and approval.get('runId') == RID and approval.get('approvedSha256') == VIDEO_SHA and approval.get('approvedCoverSha256') == control.sha(cover), 'Prepared approval differs'
    assert approval.get('standingAuthorizationSha256') == control.sha(auth_path) and approval.get('maximumNewUploadsPerPlatform') == 1 and approval.get('modifyExistingUploads') is False and approval.get('requiredUploadCountry') == 'US' and approval.get('directFallbackAllowed') is False, 'Prepared authority changed'
    assert approval.get('facebookPageId') == auth.get('facebookPageId') and approval.get('youtubeChannelId') == auth.get('youtubeChannelId'), 'Prepared accounts differ'
    assert set(approval.get('approvedMetadata', {})) == {'youtube-upload.json', 'facebook-upload.json', 'facebook-batch.json', 'facebook-description.txt'}, 'Prepared metadata seal differs'
    assert all(preparation[name] == digest for name, digest in approval['approvedMetadata'].items()), 'Prepared metadata changed'
    _seal(control, gate.get('evidenceSha256'))
    _seal(control, control.read(folder / 'gate-inputs.json'))
    preflight = control.read(folder / 'preflight.json')
    assert preflight.get('safe_to_upload') is True and preflight.get('sha256') == VIDEO_SHA and preflight.get('facebook', {}).get('complete') is True, 'Original complete preflight is missing'
    for platform in ('facebook', 'youtube'):
        assert preflight[platform].get('exact_title_matches') == [] and preflight[platform].get('topic_matches') == [], 'Original preflight found a duplicate'
    draft = control.read(project / 'output/post-draft.json')
    topic = control.read(project / 'research/autopilot-topic.json')
    generated = pub._publisher_scripts(project, delivery, draft, video, topic, control.sha(folder / 'authorization.json'))
    scripts = {name: control.sha(_owned(project / 'scripts' / name)) for name in pub.PUBLISHER_SCRIPT_NAMES}
    old = (project / 'scripts/publish.py').read_text()
    attempt = next(node for node in ast.parse(old).body if isinstance(node, ast.FunctionDef) and node.name == 'start_attempt')
    attempt_lines = [ast.unparse(node) for node in attempt.body]
    assert attempt_lines[3] == 'provenance = attempt_authorization(approval, AUTHORIZATION_SHA256)' and isinstance(attempt.body[5], ast.With), 'Original provenance failure must precede attempt-file creation'
    marker = 'AUTHORIZATION_SHA256 = ' + repr(control.sha(folder / 'authorization.json')) + '\n'
    assert old.count(marker) == 1 and old.count('REVIEW_ACTIVATION.INSTRUCTION') == 1, 'Original generated bug differs'
    expected = old.replace(marker, marker + 'REVIEW_INSTRUCTION = ' + repr(pub.REVIEW_INSTRUCTION) + '\n').replace('REVIEW_ACTIVATION.INSTRUCTION', 'REVIEW_INSTRUCTION')
    assert generated['publish.py'] == expected and expected != old, 'Generated fix exceeds the one scalar repair'
    for name in pub.PUBLISHER_SCRIPT_NAMES:
        if name != 'publish.py':
            assert generated[name].encode() == (project / 'scripts' / name).read_bytes(), 'Unrelated generated code changed'
    base = _owned(work / 'remotion-queen-we-will-rock-you-audience-20260906/scripts/publish.py')
    _original_execution_order(base)
    bindings = {'originalRunSha256': control.sha(run_path), 'originalLedgerSha256': control.sha(ledger_path),
                'authorizationSha256': control.sha(auth_path), 'preparedAuthorizationSha256': preparation['authorization.json'],
                'videoSha256': VIDEO_SHA, 'coverSha256': control.sha(cover), 'deliverySha256': control.sha(project / 'delivery.json'),
                'postDraftSha256': control.sha(project / 'output/post-draft.json'), 'independentReviewSha256': control.sha(project / 'qa/production-review.json'),
                'releaseGateSha256': control.sha(project / 'qa/autopilot-gate.json'), 'preparationSha256': preparation,
                'originalGeneratedScriptsSha256': scripts, 'fixedGeneratedScriptsSha256': {name: hashlib.sha256(value.encode()).hexdigest() for name, value in generated.items()},
                'publisherSha256': control.sha(root / 'scripts/publisher.py'), 'basePublisherSha256': control.sha(base)}
    return run, project, ledger, bindings, generated, proof


def prepare_request(control, run_id, instruction):
    """Return exact protected-request contents; do not write or contact APIs."""
    assert run_id == RID and instruction == INSTRUCTION, 'Unsupported recovery scope'
    _, project, _, bindings, _, _ = _snapshot(control, control.settings())
    now = control.NOW()
    return dict(schemaVersion=1, kind='exact_publisher_activation_recovery', authorized=True, publishNow=True,
                runId=RID, projectPath=str(project), exactUserInstruction=INSTRUCTION,
                requestedAt=now.isoformat(), expiresAt=(now + timedelta(hours=2)).isoformat(), **bindings)


def consume(control, c):
    """Called by the existing coordinator with its publisher lock held."""
    path = control.ROOT / 'state/publisher-activation-recovery-requests' / (RID + '.json')
    if not path.exists() and not path.is_symlink():
        return None
    run_path = control.ROOT / 'runs' / RID / 'run.json'
    current = control.read(run_path)
    if current.get('publisherActivationRecovery'):
        return None  # One use remains spent, including a later API failure.
    evidence = control.ROOT / 'runs' / RID / 'publisher-activation-recovery-evidence'
    if evidence.exists() or evidence.is_symlink():
        return {'status': 'PUBLISHER_ACTIVATION_RECOVERY_HELD', 'runId': RID,
                'reason': 'Existing incomplete one-use audit requires reconciliation', 'networkActions': 0}
    try:
        info = path.parent.lstat()
        assert path.parent == path.parent.resolve() and stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o022, 'Unsafe recovery request directory'
        _owned(path, private=True)
        assert path.stat().st_size <= 32768, 'Recovery request is oversized'
        request = control.read(path)
        run, project, ledger, bindings, generated, process_proof = _snapshot(control, c)
        requested, expires = _time(request['requestedAt']), _time(request['expiresAt'])
        assert requested <= control.NOW() < expires and timedelta(0) < expires - requested <= timedelta(hours=2), 'Recovery instruction expired'
        expected = dict(schemaVersion=1, kind='exact_publisher_activation_recovery', authorized=True, publishNow=True,
                        runId=RID, projectPath=str(project), exactUserInstruction=INSTRUCTION,
                        requestedAt=request['requestedAt'], expiresAt=request['expiresAt'], **bindings)
        assert request == expected, 'Recovery request or exact artifacts changed'
        hold = control.ROOT / 'state/platform-hold.json'
        if hold.exists() and control.NOW() < _time(control.read(hold)['until']):
            return {'status': 'PLATFORM_COOLDOWN', 'runId': RID}
        others = [entry for entry in ledger if entry['id'] != RID]
        day = control.date_local(control.NOW(), c)
        assert 1 + sum(control.date_local(_time(entry['at']), c) == day for entry in others) <= c['targetDailyReels'], 'Daily cap exceeded'
        if others:
            next_at = max(_time(entry['at']) for entry in others) + timedelta(minutes=c['minimumGapMinutes'])
            if control.NOW() < next_at:
                return {'status': 'WAITING_FOR_GAP', 'runId': RID, 'nextEligibleAt': next_at.isoformat()}
        focus, _ = control._owner_artist_focus()
        assert not focus or not control._artist_focus_publication_hold(run, focus), 'Owner artist focus changed'
        validator = control.module('fls_activation_recovery_validate', control.ROOT / 'production/validate.py')
        fresh = validator.validate(project, control.ROOT / 'config/authorization.json', control.WORK)
        assert fresh.get('status') == 'READY_TO_PUBLISH' and fresh.get('videoSha256') == VIDEO_SHA, 'Fresh release validation failed'
        # Recheck local identity after potentially lengthy validation, before
        # committing the one-use audit and before any preparation/code changes.
        assert control.NOW() < expires and _snapshot(control, c)[3] == bindings, 'Recovery evidence changed during validation'
    except (AssertionError, OSError, ValueError, KeyError, TypeError, AttributeError, StopIteration) as error:
        return {'status': 'PUBLISHER_ACTIVATION_RECOVERY_HELD', 'runId': RID,
                'reason': str(error) if isinstance(error, AssertionError) else type(error).__name__, 'networkActions': 0}
    assert not evidence.exists() and not evidence.is_symlink(), 'Recovery audit already exists; reconcile without another attempt'
    evidence.mkdir(mode=0o700)
    preserved = {}
    for group, names, source in [('preparation', PREPARATION, project / 'publish'),
                                 ('scripts', generated, project / 'scripts')]:
        target = evidence / group
        target.mkdir(mode=0o700)
        for name in sorted(names):
            dest = target / name
            shutil.copyfile(source / name, dest)
            os.chmod(dest, 0o600)
            expected_sha = bindings['preparationSha256' if group == 'preparation' else 'originalGeneratedScriptsSha256'][name]
            assert control.sha(dest) == expected_sha == control.sha(source / name), 'Preserved recovery copy differs from original binding'
            _sync(dest)
            preserved[str(dest)] = control.sha(dest)
        _sync(target)
    for name, source in [('original-run.json', run_path), ('original-ledger.json', control.ROOT / 'state/publications.json'), ('request.json', path)]:
        dest = evidence / name
        shutil.copyfile(source, dest)
        os.chmod(dest, 0o600)
        expected_sha = {'original-run.json': bindings['originalRunSha256'], 'original-ledger.json': bindings['originalLedgerSha256'], 'request.json': control.sha(path)}[name]
        assert control.sha(dest) == expected_sha == control.sha(source), 'Preserved original state differs from recovery binding'
        _sync(dest)
        preserved[str(dest)] = control.sha(dest)
    audit_path = evidence / 'audit.json'
    audit = dict(schemaVersion=1, kind='exact_publisher_activation_recovery_audit', runId=RID,
                 requestedAt=request['requestedAt'], startedAt=control.NOW().isoformat(), requestPath=str(path),
                 requestSha256=control.sha(path), originalSlot=run['slot'], originalPublishStartedAt=run['publishStartedAt'],
                 originalFailure=run['failure'], originalBindings=bindings, preservedSha256=preserved,
                 processSnapshot=process_proof, freshReleaseGate=fresh,
                 executionOrder='start_attempt provenance fails before attempt-file creation and client.start',
                 independentReviewBypassed=False, maximumNewUploadsPerPlatform=1, spacingOverride=False)
    control.write(audit_path, audit)
    os.chmod(audit_path, 0o600)
    _sync(audit_path)
    _sync(evidence)
    _sync(evidence.parent)
    run['publisherActivationRecovery'] = {'auditPath': str(audit_path), 'auditSha256': control.sha(audit_path), 'requestSha256': control.sha(path), 'startedAt': audit['startedAt']}
    run['status'] = 'PUBLISHING'
    control.put(run)  # Durable one-use marker before touching generated code.
    _sync(run_path)
    _sync(run_path.parent)
    try:
        (project / 'scripts/publish.py').write_text(generated['publish.py'])
        assert control.sha(project / 'scripts/publish.py') == bindings['fixedGeneratedScriptsSha256']['publish.py'], 'Written publisher repair differs from exact generated code'
        _sync(project / 'scripts/publish.py')
        _sync(project / 'scripts')
        for entry in ledger:
            if entry['id'] == RID:
                entry.update(status='PUBLISHING', at=control.NOW().isoformat())
        control.write(control.ROOT / 'state/publications.json', ledger)
        _sync(control.ROOT / 'state/publications.json')
        _sync(control.ROOT / 'state')
        assert control.NOW() < expires, 'Recovery timing authorization expired before preflight'
        receipt = _module(control).publish_prepared(project, run)
        run.update(status=receipt['status'], receipt=receipt, finishedAt=control.NOW().isoformat())
        if str(receipt['status']).startswith('PUBLISHED_VERIFIED'):
            run.pop('failure', None)
    except Exception as error:
        run.update(status='PUBLICATION_HELD', failure=control.failure_text(error), finishedAt=control.NOW().isoformat())
    control.put(run)
    for entry in ledger:
        if entry['id'] == RID:
            entry.update(status=run['status'], at=control.NOW().isoformat())
    control.write(control.ROOT / 'state/publications.json', ledger)
    story = None
    pending = control._pending_story([run])
    if pending:
        story = control._share_story_locked(RID, pending[1])
    if str(run['status']).startswith('PUBLISHED_VERIFIED'):
        control.notify('publisher-activation-recovery-' + RID, 'recovered', 'The independently reviewed reel is verified public after the local publisher repair.',
                       links=[run['receipt']['facebook'], run['receipt']['youtube']], reports=[str(run_path), str(audit_path)])
    else:
        control.notify('publisher-activation-recovery-' + RID, 'attention', 'Publication remains held after its one-use local recovery; reconcile recorded attempts without another upload.', reports=[str(run_path), str(audit_path)])
    return dict(run, facebookStory=story) if story else run
