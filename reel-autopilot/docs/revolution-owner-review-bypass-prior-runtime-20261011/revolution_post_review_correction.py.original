"""One bounded correction of the normally returned Revolution repair.

No standalone worker, publisher, scheduler, or general retry authority exists.
Both grants are measured remainders of the original normally returned workers.
"""
from __future__ import annotations
import contextlib
import copy
import hashlib
import json
import math
import os
import re
import shutil
import stat
import subprocess
from array import array
from datetime import datetime, timedelta
from pathlib import Path

RUN = '20261011T085734Z'
PROJECT = 'remotion-auto-beatles-revolution-live-vocal-20261011T085734Z'
FAILED_SHA = 'd9223f1bfa51dc2c4d55cd327fdf9eddd6656e08abee88917a3e4d2e6ba997bb'
REVIEW_RESULT_SHA = 'dd69347f3c33f678f08ada6eb1931140d83ba050a08b7a4418526b7e073c2f2c'
REVIEW_SHA = '3bea8be547616922c7c67f2c2cb94721c5e14d39ec85097a09a4c6ba570728ac'
INSTRUCTION = 'Post asap man'
PREFIX = 'revolution-post-review-correction'
HISTORY = ('producer-prompt.md', 'producer-result.json', 'producer.log',
           'repair-result.json', 'repair.log', 'reviewer-result.json',
           'reviewer.log', 'reviewer-prompt.md')
JSON_INPUTS = ('src/timeline.json', 'src/captions.json', 'src/caption-pages.json',
               'research/final-edit-plan.json', 'output/post-draft.json')
MUTABLE = set(JSON_INPUTS) | {'src/Root.tsx', 'public/audio/final-mix.m4a',
                            'delivery.json', 'output/reel.mp4'}
KEYS = {'schemaVersion', 'kind', 'authorized', 'runId', 'projectPath',
        'exactUserInstruction', 'requestedAt', 'expiresAt', 'runSha256',
        'authorizationSha256', 'settingsSha256', 'evidenceSha256',
        'historicalRecordsSha256', 'productionRequest', 'budget',
        'maximumCorrections', 'requiresFreshProducerQA',
        'requiresIndependentReview', 'allowPublication', 'qualityExceptionUsed'}
CONFLICTS = ('publishStartedAt', 'receipt', 'slot', 'repairRequested',
             'repairResumeRequested', 'repairResumeReservations',
             'produceResumeRequested', 'produceResumeReservation',
             'reviewHandoffRequested', 'reviewHandoffReservation',
             'ownerCompletionRequest', 'ownerCompletionReservation',
             'postReviewCorrectionRequest', 'postReviewCorrectionReservation',
             'manualCompletionRequest', 'manualCompletionReservation',
             'producerServiceExit')
PROTECTED_REFERENCE_PATHS = {'qa/final-contact.jpg', 'qa/inspect-opening.jpg',
    'qa/inspect-middle.jpg', 'qa/inspect-ending.jpg', 'qa/action-before.png',
    'qa/action-during.png', 'qa/action-after.png', 'qa/early-endpoint-209.png',
    'qa/early-endpoint-210.png', 'qa/early-source-last-1094.png',
    'qa/production-review.json', 'qa/autopilot-gate.json'}
FUTURE_BYTES = 32_000_000  #26MB export +6MB net new QA; actual aggregate ceiling remains350MiB.

def stamp(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    assert result.tzinfo is not None, 'Correction timestamps need timezone'
    return result

def encoded(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + '\n').encode()

def exclusive(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = encoded(value)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())
    return hashlib.sha256(raw).hexdigest()

def private(C, path, root, limit, label):
    raw = C._owned_request_bytes(path, root, limit, label)
    s = Path(path).lstat()
    assert stat.S_IMODE(s.st_mode) == 0o600 and s.st_nlink == 1, label + ' must be private and singly linked'
    return raw

def inventory(project):
    """Read-only historical refs are admitted solely by verified consolidation receipts."""
    project = Path(project)
    assert project.name == PROJECT and project == project.resolve(), 'Exact Revolution project required'
    refs = {}
    for manifest in sorted((project / 'qa').glob('historical-duplicate-consolidation*.json')):
        ms = manifest.lstat()
        assert stat.S_ISREG(ms.st_mode) and ms.st_uid == os.getuid() and not ms.st_mode & 0o022 and ms.st_nlink == 1, 'Historical receipt ownership differs'
        assert ms.st_size <= 2 * 1024**2, 'Historical receipt is too large'
        records = json.loads(manifest.read_bytes()).get('records')
        assert isinstance(records, list), 'Historical receipt records missing'
        for record in records:
            name, canonical, digest = record['path'], record['retainedCanonical'], record['sha256']
            p, target = project / name, project / canonical
            parts = Path(name).parts
            eligible = json.loads(manifest.read_bytes()).get('eligibleHistoricalTopLevelPaths', [])
            historical = len(parts) >= 3 and parts[0] == 'qa' and parts[1].startswith('history-')
            declared_stale = len(parts) == 2 and parts[0] == 'qa' and name in eligible and name not in PROTECTED_REFERENCE_PATHS and not name.endswith('.json')
            assert not Path(name).is_absolute() and '..' not in parts and (historical or declared_stale), 'Only explicitly sealed historical leaf references are admitted'
            assert target.is_relative_to(project) and target == target.resolve() and target.is_file() and not target.is_symlink(), 'Historical canonical must be an internal regular file'
            ts = target.lstat()
            assert stat.S_ISREG(ts.st_mode) and ts.st_uid == os.getuid() and not ts.st_mode & 0o022 and ts.st_nlink == 1, 'Historical canonical ownership differs'
            assert hashlib.sha256(target.read_bytes()).hexdigest() == digest, 'Historical canonical bytes changed'
            if p.is_symlink():
                assert not p.readlink().is_absolute() and p.resolve() == target, 'Historical reference target differs'
                assert str(p) not in refs or refs[str(p)] == digest, 'Conflicting historical receipt'
                refs[str(p)] = digest
    evidence, allocated, seen = {}, 0, set()
    for p in sorted(project.rglob('*')):
        rel = p.relative_to(project)
        if rel.parts[0] == 'node_modules': continue
        s = p.lstat()
        if p.is_symlink():
            assert str(p) in refs and p.parent == p.parent.resolve(), 'Unknown project symlink'
            evidence[str(p)] = refs[str(p)]; allocated += s.st_blocks * 512
            continue
        if not stat.S_ISREG(s.st_mode):
            assert stat.S_ISDIR(s.st_mode), 'Special project artifact'
            continue
        assert s.st_uid == os.getuid() and not s.st_mode & 0o022 and s.st_nlink == 1 and p == p.resolve(), 'Project artifact ownership or alias differs'
        key = s.st_dev, s.st_ino
        assert key not in seen, 'Project alias'
        seen.add(key); allocated += min(s.st_size, s.st_blocks * 512)
        evidence[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
    return evidence, allocated

def worker_bounds(log, grant, expected_count):
    lines = re.findall(r'^\{"hardDeadlineUtc": .*?"maximumWorkerSeconds": [^}]+\}$', log, re.M)
    bounds = [json.loads(line) for line in lines]
    assert len(bounds) == expected_count and all(type(b['maximumWorkerSeconds']) is int and b['maximumWorkerSeconds'] == grant for b in bounds), 'Original worker headers differ'
    assert log.count('\nCOORDINATOR WORKER TIME BOUND:\n') == expected_count, 'Original worker header count differs'
    return bounds

def budget(run, repair_log, reviewer_log, now):
    phase = run.get('producerPhase', {})
    assert run.get('status') == 'BLOCKED' and run.get('producerPhaseActive') is False, 'Original review must have normally returned and stopped'
    assert phase.get('runId') == RUN and phase.get('phase') == 'independent_review' and phase.get('workerGrantSeconds') == 1200 and phase.get('runStatus') == 'REVIEWING', 'Original second review phase differs'
    assert re.fullmatch(r'[a-f0-9]{32}', phase.get('invocationId', '')) and type(phase.get('serviceMainPID')) is int and phase['serviceMainPID'] > 0, 'Canonical phase identity missing'
    rb = worker_bounds(repair_log, 2100, 1)[0]
    vb = worker_bounds(reviewer_log, 1200, 2)[1]
    repair_start = stamp(rb['hardDeadlineUtc']) - timedelta(seconds=2100)
    review_start, end = stamp(phase['phaseStartedAt']), stamp(run['updatedAt'])
    inferred_review = stamp(vb['hardDeadlineUtc']) - timedelta(seconds=1200)
    assert review_start <= inferred_review <= review_start + timedelta(seconds=1), 'Second review header does not match canonical phase'
    assert repair_start < review_start < end <= now and review_start <= stamp(rb['hardDeadlineUtc']) and end <= stamp(vb['hardDeadlineUtc']), 'Normal returned worker timing invalid or exhausted'
    repair_elapsed, review_elapsed = (review_start - repair_start).total_seconds(), (end - review_start).total_seconds()
    repair_left, review_left = math.floor(2100 - repair_elapsed), math.floor(1200 - review_elapsed)
    assert repair_left == 1231 and 0 < review_left <= 616, 'Measured original remainder differs'
    return {'originalRepairGrantSeconds': 2100, 'repairHeaderDerivedStartAt': repair_start.isoformat(),
            'repairNormalHandoffAt': review_start.isoformat(), 'elapsedRepairWorkerSeconds': repair_elapsed,
            'remainingRepairWorkerSeconds': repair_left, 'originalSecondReviewGrantSeconds': 1200,
            'secondReviewPhaseStartedAt': review_start.isoformat(), 'secondReviewTerminalRecordedAt': end.isoformat(),
            'elapsedSecondReviewWorkerSeconds': review_elapsed, 'remainingSecondReviewSeconds': review_left,
            'normalReturn': True, 'interruptionClaimed': False, 'newGrantSeconds': 0}

def history(C, folder):
    return {str(folder / name): hashlib.sha256(private(C, folder / name, folder, 32 * 1024**2, 'Original correction history')).hexdigest() for name in HISTORY}

def immutable(evidence, project):
    """Freeze every pre-existing artifact except exact inputs and current generated QA."""
    frozen = {}
    for name, digest in evidence.items():
        rel = Path(name).relative_to(project)
        if rel.as_posix() in MUTABLE: continue
        current_generated_qa = rel.parts[0] == 'qa' and len(rel.parts) == 2 and not rel.name.startswith('historical-duplicate-consolidation') and rel.as_posix() != 'qa/production-review.json'
        if not current_generated_qa: frozen[name] = digest
    # Historical targets and reference paths stay frozen, even when a target lives
    # in a top-level QA path that would otherwise be refreshed.
    for manifest in (project / 'qa').glob('historical-duplicate-consolidation*.json'):
        for record in json.loads(manifest.read_bytes())['records']:
            for key in ('path', 'retainedCanonical'):
                name = str(project / record[key])
                assert name in evidence, 'Historical reference artifact missing'
                frozen[name] = evidence[name]
    return frozen

def authority(C, run, request, folder):
    assert set(request) == KEYS and type(request['schemaVersion']) is int and request['schemaVersion'] == 1 and request['kind'] == 'revolution_same_attempt_correction' and request['authorized'] is True, 'Correction schema differs'
    project = C.WORK / PROJECT
    assert run.get('id') == request['runId'] == RUN and run.get('projectPath') == request['projectPath'] == str(project), 'Exact correction identity differs'
    assert request['exactUserInstruction'] == INSTRUCTION and request['maximumCorrections'] == 1 and type(request['maximumCorrections']) is int, 'Correction user authority differs'
    assert request['requiresFreshProducerQA'] is True and request['requiresIndependentReview'] is True and request['allowPublication'] is False and request['qualityExceptionUsed'] is False, 'Correction cannot waive gates or authorize release'
    assert stamp(request['requestedAt']) <= C.NOW() < stamp(request['expiresAt']) <= stamp(request['requestedAt']) + timedelta(hours=2), 'Correction request expired'
    assert request['authorizationSha256'] == C.sha(C.ROOT / 'config/authorization.json') and request['settingsSha256'] == C.sha(C.ROOT / 'config/settings.json'), 'Correction standing authority changed'
    assert all(type(run.get(k)) is int and run[k] == 1 for k in ('productionAttempt', 'repairAttempts')) and run.get('videoSha256') == FAILED_SHA, 'Correction cannot add attempts or change failed export'
    assert not any(run.get(k) for k in CONFLICTS), 'Correction conflicts with another recovery or publication'
    assert not any(r.get('id') == RUN or r.get('projectPath') == str(project) for r in C.publications()), 'Publication already reserved'
    assert not any(r.get('status') in {'PRODUCING', 'REVIEWING'} or r.get('producerPhaseActive') is True for r in C.runs()), 'Another producer is active'
    assert not any((project / 'publish').glob('*')) and not (folder / 'facebook-stories').exists() and not any(folder.glob('*archive*')), 'Upload, Story or archive evidence exists'
    binding = run.get('productionRequest')
    assert binding == request['productionRequest'] and binding.get('id') == 'beatles-revolution-live-vocal-owner-20261011' and binding.get('exactUserInstruction') == 'Make next release viral properly and release', 'Original production authority differs'
    _, queue = C._production_requests()
    saved = next((r for r in queue['requests'] if r['id'] == binding['id']), None)
    assert saved and saved.get('status') == 'BLOCKED' and all(saved.get(k) == v for k, v in binding.items()), 'Original queue must remain bound and blocked'
    brief = private(C, binding['briefPath'], C.ROOT / 'requests', 32 * 1024, 'Original approved brief')
    assert hashlib.sha256(brief).hexdigest() == binding['briefSha256'], 'Original production brief changed'
    retained = history(C, folder)
    assert retained == request['historicalRecordsSha256'] and C.sha(folder / 'reviewer-result.json') == REVIEW_RESULT_SHA and C.sha(project / 'qa/production-review.json') == REVIEW_SHA, 'Original normal failure history changed'
    review = C.read(folder / 'reviewer-result.json')
    assert review == C.read(project / 'qa/production-review.json') and review['status'] == 'BLOCKED' and review['videoSha256'] == FAILED_SHA and review['reviewer'] == {'role': 'independent_codex_reviewer', 'runId': RUN + '-independent-review'}, 'Original independent result differs'
    assert len(review['unresolvedIssues']) == 2 and {s.split(':', 1)[0] for s in review['unresolvedIssues']} == {'FRAMING', 'PUBLIC_COPY'}, 'Correction only admits actual two held issues'
    repair = C.read(folder / 'repair-result.json')
    assert repair['status'] == 'READY_FOR_REVIEW' and repair['projectPath'] == str(project) and repair['videoSha256'] == FAILED_SHA, 'Original repair did not return normally ready'
    measured = budget(run, (folder / 'repair.log').read_text(), (folder / 'reviewer.log').read_text(), C.NOW())
    assert measured == request['budget'] and stamp(run['updatedAt']) <= stamp(request['requestedAt']), 'Original unused budgets changed or request predates failure'
    evidence, _ = inventory(project)
    assert evidence == request['evidenceSha256'] and C.sha(project / 'output/reel.mp4') == FAILED_SHA, 'Original project evidence changed'
    C._check_requested_artist(run, project)
    return project, measured, evidence, retained

def shifted(value):
    out = copy.deepcopy(value)
    if isinstance(out, dict):
        for key, val in list(out.items()):
            if key in {'startMs', 'endMs'} and type(val) in (int, float) and val >= 7000: out[key] = val - 100
            else: out[key] = shifted(val)
    elif isinstance(out, list): out = [shifted(item) for item in out]
    return out

def corrected_copy(old):
    out = copy.deepcopy(old)
    for key in ('facebookDescription', 'youtubeDescription'):
        out[key] = out[key].replace(' Each native passage preserves the official promo soundtrack, natural speed and original sequence.', '').replace(' Archival camera closeups and motion blur are retained; this is an excerpt, not a complete song.', '')
    return out

def expected_timeline(old):
    out = copy.deepcopy(old)
    assert len(out) == 11 and out[2]['id'] == 'native-variation-john' and out[2]['startFrame'] == 75 and out[2]['endFrame'] == 210, 'Original exact early timeline differs'
    out[2]['endFrame'] = 207
    for s in out[3:]: s['startFrame'] -= 3; s['endFrame'] -= 3
    return out

def validate_changes(C, project, audit, after_review=False):
    old = audit['originalJson']; actual = C.read(project / 'src/timeline.json'); expected = expected_timeline(old['src/timeline.json'])
    # Reason strings may truthfully explain the exact trim; all render-driving fields stay frozen.
    for s, e in zip(actual, expected):
        if s['id'] == 'native-variation-john': e['reason'] = s['reason']
    assert actual == expected, 'Correction changed anything beyond exact 3-frame tail removal and ripple'
    assert C.read(project / 'src/captions.json') == shifted(old['src/captions.json']) and C.read(project / 'src/caption-pages.json') == shifted(old['src/caption-pages.json']), 'Caption words/style or non-ripple timings changed'
    assert C.read(project / 'output/post-draft.json') == corrected_copy(old['output/post-draft.json']), 'Public copy changed beyond held private prose'
    assert (project / 'src/Root.tsx').read_text() == audit['originalRoot'].replace('durationInFrames={810}', 'durationInFrames={807}'), 'Composition changed beyond duration'
    plan = C.read(project / 'research/final-edit-plan.json'); before = old['research/final-edit-plan.json']
    assert plan['shots'] == actual and plan['durationFrames'] == 807 and math.isclose(plan['durationSeconds'], 26.9) and plan['fps'] == before['fps'], 'Corrected plan duration or shots differ'
    fixed = set(before) - {'shots', 'durationFrames', 'durationSeconds', 'narrationOffsetsSeconds', 'native', 'musicBeds', 'sourceReuseAudit', 'editorial'}
    assert {k: plan[k] for k in fixed} == {k: before[k] for k in fixed} and set(plan) == set(before), 'Corrected plan changed frozen semantics'
    assert all(math.isclose(a, b) for a, b in zip(plan['narrationOffsetsSeconds'], [0, 6.95, 10.75])) and len(plan['narrationOffsetsSeconds']) == 3, 'Narration moved beyond exact ripple'
    assert len(plan['native']) == 2 and plan['native'][0]['sourceStart'] == 39.3 and plan['native'][0]['start'] == 2.5 and math.isclose(plan['native'][0]['duration'], 4.4) and math.isclose(plan['native'][1]['start'], 14.9) and plan['native'][1]['sourceStart'] == 9.3 and plan['native'][1]['duration'] == 12, 'Native windows changed beyond exact tail trim'
    for i, n in enumerate(plan['native']):
        unchanged = set(before['native'][i]) - {'start', 'duration', 'purpose'}
        assert set(n) == set(before['native'][i]) and {k: n[k] for k in unchanged} == {k: before['native'][i][k] for k in unchanged}, 'Native source/order/speed semantics changed'
    assert len(plan['musicBeds']) == len(before['musicBeds']) == 2 and plan['musicBeds'][0] == before['musicBeds'][0], 'Artist music changed'
    bed = copy.deepcopy(before['musicBeds'][1]); bed['window'] = [6.9, 14.9]
    assert plan['musicBeds'][1] == bed, 'Artist bed changed beyond ripple'
    reuse = copy.deepcopy(before['sourceReuseAudit']); reuse['visualUniqueSourceSeconds'] = 26.9
    assert plan['sourceReuseAudit'] == reuse, 'Source reuse accounting differs'
    assert plan['editorial']['targetSeconds'] == 26.9 and plan['editorial']['actualNaturalTimingSeconds'] == 26.9 and plan['editorial']['originalAudioArrivalSeconds'] == 0 and plan['editorial']['firstUnnarratedNativeSeconds'] == 2.5, 'Corrected editorial accounting differs'
    current, _ = inventory(project)
    mutable = {str(project / p) for p in MUTABLE}
    for name, digest in audit['immutableInputsSha256'].items():
        if after_review and name == str(project / 'qa/production-review.json'): continue
        assert current.get(name) == digest, 'Correction changed immutable source/design/history: ' + name
    for name in set(current) - set(audit['evidenceSha256']):
        rel = Path(name).relative_to(project)
        assert rel.parts[0] in {'qa', 'output', 'scripts'} and not Path(name).is_symlink(), 'Unexpected new correction source/design artifact or reference'
    if not after_review:
        assert C.sha(project / 'qa/production-review.json') == REVIEW_SHA, 'Producer overwrote genuine independent failure'
    # Complete audio/source integrity, last retained singing frame, and phoneme endpoint
    # remain actual producer and fresh independent QA requirements, never inferred here.

def storage(C, project, folder, cfg, extra=0):
    _, allocated = inventory(project)
    run_bytes = sum(p.stat().st_size for p in folder.rglob('*') if p.is_file() and not p.is_symlink())
    assert cfg['maxDiskMBPerProject'] == 350 and allocated + run_bytes + extra <= 350 * 1024**2, 'Correction aggregate project/history/candidate budget exceeded'
    C._require_production_disk(cfg, project)
    return {'projectAllocatedBytes': allocated, 'runBytes': run_bytes, 'extraBytes': extra, 'maximumBytes': 350 * 1024**2}

def preserve_selection(C, project, evidence, frozen):
    result = {}
    review = C.read(project / 'qa/production-review.json')
    images = {a['file'] for a in review['artifactReviews']} | {'qa/action-before.png', 'qa/action-during.png', 'qa/action-after.png', 'qa/early-endpoint-209.png', 'qa/early-endpoint-210.png', 'qa/early-source-last-1094.png'}
    for name, digest in evidence.items():
        rel = Path(name).relative_to(project)
        if rel.as_posix() in MUTABLE or rel.as_posix() in images or rel.parts[0] == 'qa' and len(rel.parts) == 2 and rel.suffix == '.json':
            result[name] = digest
    moves = {name for name in result if name not in frozen and (Path(name).relative_to(project).as_posix() in {'output/reel.mp4', 'public/audio/final-mix.m4a'} or Path(name).relative_to(project).as_posix() in images and Path(name).relative_to(project).parts[0] == 'qa')}
    return result, moves

def request_correction(C, rid, path):
    cfg = C.assert_enabled(); expected = C.ROOT / 'state/revolution-post-review-correction-requests' / f'{RUN}.json'
    assert rid == RUN and path and Path(path) == expected, 'Registered exact correction request required'
    with contextlib.ExitStack() as locks:
        for name in ('producer', 'publisher', 'archive', 'maintenance'): assert locks.enter_context(C.lock(name)), 'Existing ' + name + ' owns correction binding'
        raw = private(C, expected, expected.parent, 2 * 1024**2, 'Correction request'); request = json.loads(raw); folder = C.ROOT / 'runs' / RUN
        run_raw = private(C, folder / 'run.json', folder, 512 * 1024, 'Original blocked run'); run = json.loads(run_raw)
        assert hashlib.sha256(run_raw).hexdigest() == request['runSha256'], 'Original blocked run changed'
        assert not any(run.get(k) for k in ('revolutionCorrectionRequest', 'revolutionCorrectionRequested', 'revolutionCorrectionReservation')) and not any(folder.glob(PREFIX + '*')) and not any(folder.glob('reviewer-' + PREFIX + '*')), 'Correction already bound or consumed'
        project, measured, evidence, retained = authority(C, run, request, folder)
        stopped = C._blocked_project_process_snapshot(project, run)
        frozen = immutable(evidence, project)
        selected, moves = preserve_selection(C, project, evidence, frozen)
        preserve_bytes = sum(Path(p).stat().st_size for p in selected if p not in moves)
        storage(C, project, folder, cfg, preserve_bytes + FUTURE_BYTES)
        audit = {'schemaVersion': 1, 'kind': 'revolution_correction_audit', 'runId': RUN, 'at': C.NOW().isoformat(), 'originalRun': run,
                 'requestSha256': hashlib.sha256(raw).hexdigest(), 'originalRunSha256': request['runSha256'], 'budget': measured,
                 'evidenceSha256': evidence, 'historicalRecordsSha256': retained, 'preservationInputsSha256': selected, 'preservationMovePaths': sorted(moves),
                 'immutableInputsSha256': frozen,
                 'originalJson': {p: C.read(project / p) for p in JSON_INPUTS}, 'originalRoot': (project / 'src/Root.tsx').read_text(),
                 'coordinatorSha256': {str(p): C.sha(p) for p in (Path(C.__file__).resolve(), Path(__file__).resolve(), C.ROOT / 'production/validate.py')}, 'stoppedProcesses': stopped}
        assert (folder / 'run.json').read_bytes() == run_raw and expected.read_bytes() == raw and inventory(project)[0] == evidence and history(C, folder) == retained, 'Correction changed during admission'
        audit_path = folder / (PREFIX + '-request-audit.json'); digest = exclusive(audit_path, audit)
        run.update(revolutionCorrectionRequest={'requestPath': str(expected), 'requestSha256': audit['requestSha256'], 'auditPath': str(audit_path), 'auditSha256': digest}, revolutionCorrectionRequested=True); C.put(run)
        return {'status': 'REVOLUTION_CORRECTION_QUEUED', 'runId': RUN, 'workerStarted': False, 'newProductionAttempts': 0, 'newRepairAttempts': 0, 'publicationAuthorized': False, 'budget': measured}

def preserved_matches(C, preserved):
    for name, digest in preserved.items():
        p = Path(name); s = p.lstat()
        assert stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid() and stat.S_IMODE(s.st_mode) == 0o600 and s.st_nlink == 1 and C.sha(p) == digest, 'Preserved genuine failure changed'

def bound_phase(C, run, folder, phase, seconds, audit, request):
    current = C.read(folder / 'run.json')
    excluded = {'updatedAt', 'producerPhase', 'producerPhaseActive'}
    assert {k: v for k, v in current.items() if k not in excluded} == {k: v for k, v in run.items() if k not in excluded}, 'Worker changed canonical reservation/run authority'
    p = current['producerPhase']
    assert current.get('producerPhaseActive') is True and p['runId'] == RUN and p['phase'] == phase and p['runStatus'] == 'REVIEWING' and math.isclose(p['workerGrantSeconds'], seconds, rel_tol=0, abs_tol=.000001), 'Returned canonical phase/grant differs'
    assert p['invocationId'] == os.environ['INVOCATION_ID'] and p['serviceMainPID'] == os.getpid() and stamp(run['revolutionCorrectionReservation']['reservedAt']) <= stamp(p['phaseStartedAt']) <= C.NOW(), 'Returned canonical service ownership differs'
    marker = run['revolutionCorrectionRequest']
    assert hashlib.sha256(private(C, marker['requestPath'], C.ROOT / 'state/revolution-post-review-correction-requests', 2 * 1024**2, 'Bound correction request')).hexdigest() == marker['requestSha256'], 'Bound owner correction request changed'
    assert hashlib.sha256(private(C, marker['auditPath'], folder, 4 * 1024**2, 'Bound correction audit')).hexdigest() == marker['auditSha256'], 'Bound correction audit changed'
    assert request['authorizationSha256'] == C.sha(C.ROOT / 'config/authorization.json') and request['settingsSha256'] == C.sha(C.ROOT / 'config/settings.json') and all(C.sha(p) == h for p, h in audit['coordinatorSha256'].items()), 'Bound authority/runtime changed'
    assert stamp(request['requestedAt']) <= C.NOW() < stamp(request['expiresAt']), 'Bound correction request expired'
    _, queue = C._production_requests(); binding = run['productionRequest']
    saved = next((r for r in queue['requests'] if r['id'] == binding['id']), None)
    assert saved and saved.get('status') == 'BLOCKED' and all(saved.get(k) == v for k, v in binding.items()), 'Bound original production request changed'
    C._check_requested_artist(run, C.WORK / PROJECT)

def verify_audio_cut(C, project, old_mix):
    """Objective PCM identity after exactly100ms removal; no listening attestation."""
    def pcm(path):
        raw = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(path), '-ac', '1', '-ar', '24000', '-f', 'f32le', 'pipe:1'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=120).stdout
        result = array('f'); result.frombytes(raw)
        return result
    original, actual = pcm(old_mix), pcm(project / 'public/audio/final-mix.m4a')
    assert len(original) >= 648000 and len(actual) >= 645600, 'Corrected soundtrack is truncated'
    expected = original[:165600] + original[168000:648000]
    measurements = []
    for start, end in ((0, 60000), (60000, 165600), (165600, 357600), (357600, 645600)):
        x, y = expected[start:end], actual[start:end]
        mx, my = sum(x) / len(x), sum(y) / len(y)
        dot = sum((a - mx) * (b - my) for a, b in zip(x, y))
        xx = sum((a - mx)**2 for a in x); yy = sum((b - my)**2 for b in y)
        correlation = dot / math.sqrt(xx * yy)
        gain = math.sqrt(yy / xx)
        assert correlation >= .995 and .98 <= gain <= 1.02, 'Corrected soundtrack changed beyond the permitted temporal removal'
        measurements.append({'startSeconds': start / 24000, 'endSeconds': end / 24000, 'normalizedPcmCorrelation': correlation, 'rmsAmplitudeRatio': gain})
    report = {'kind': 'coordinator_audio_integrity_only', 'checkedAt': C.NOW().isoformat(), 'videoSha256': C.sha(project / 'output/reel.mp4'), 'oldMixSha256': C.sha(old_mix), 'currentMixSha256': C.sha(project / 'public/audio/final-mix.m4a'), 'removedOriginalSeconds': [6.9, 7.0], 'measurements': measurements, 'directAuditoryPerception': False, 'producerQaApproval': False, 'independentApproval': False}
    C.write(project / 'qa/correction-audio-identity.json', report)

def correction_locked(C, rid, cfg):
    assert rid == RUN and cfg['maxReviewMinutes'] == 20 and re.fullmatch(r'[a-f0-9]{32}', os.environ.get('INVOCATION_ID', '')), 'Correction requires canonical producer service'
    folder = C.ROOT / 'runs' / RUN; run = C.read(folder / 'run.json'); marker = run['revolutionCorrectionRequest']
    assert run.get('revolutionCorrectionRequested') is True and not run.get('revolutionCorrectionReservation'), 'Correction already consumed'
    expected = C.ROOT / 'state/revolution-post-review-correction-requests' / f'{RUN}.json'; audit_path = folder / (PREFIX + '-request-audit.json')
    with contextlib.ExitStack() as locks:
        for name in ('publisher', 'archive', 'maintenance'): assert locks.enter_context(C.lock(name)), 'Existing ' + name + ' owns correction reservation'
        assert marker['requestPath'] == str(expected) and marker['auditPath'] == str(audit_path), 'Correction marker paths differ'
        raw = private(C, expected, expected.parent, 2 * 1024**2, 'Pending correction request'); ar = private(C, audit_path, folder, 4 * 1024**2, 'Pending correction audit')
        assert hashlib.sha256(raw).hexdigest() == marker['requestSha256'] and hashlib.sha256(ar).hexdigest() == marker['auditSha256'], 'Correction request/audit changed'
        request, audit = json.loads(raw), json.loads(ar); original = audit['originalRun']
        ignored = {'updatedAt', 'revolutionCorrectionRequest', 'revolutionCorrectionRequested', 'revolutionCorrectionHoldReason'}
        assert {k: v for k, v in run.items() if k not in ignored} == {k: v for k, v in original.items() if k != 'updatedAt'}, 'Pending original run changed'
        project, measured, evidence, retained = authority(C, original, request, folder)
        assert measured == audit['budget'] and evidence == audit['evidenceSha256'] and retained == audit['historicalRecordsSha256'] and all(C.sha(p) == h for p, h in audit['coordinatorSha256'].items()), 'Correction audited provenance changed'
        selection = audit['preservationInputsSha256']; moves = set(audit['preservationMovePaths'])
        assert (selection, moves) == preserve_selection(C, project, evidence, audit['immutableInputsSha256']), 'Preservation selection differs'
        storage(C, project, folder, cfg, sum(Path(p).stat().st_size for p in selection if p not in moves) + FUTURE_BYTES)
        reservation = {'reservedAt': C.NOW().isoformat(), 'workerSeconds': measured['remainingRepairWorkerSeconds'], 'reviewSeconds': measured['remainingSecondReviewSeconds'], 'budget': measured, 'productionAttempt': 1, 'repairAttempts': 1, 'normalReturn': True, 'interruptionClaimed': False, 'newGrantSeconds': 0, 'publicationAuthorized': False, 'qualityExceptionUsed': False}
        run.update(status='REVIEWING', revolutionCorrectionRequested=False, revolutionCorrectionReservation=reservation, remainingRevolutionCorrectionSeconds=reservation['workerSeconds']); C.put(run)
        preserved = {}; target = folder / (PREFIX + '-preserved')
        try:
            for name, digest in selection.items():
                p = Path(name); destination = target / ('project' if p.is_relative_to(project) else 'coordinator') / p.relative_to(project if p.is_relative_to(project) else folder)
                assert C.sha(p) == digest and not p.is_symlink(), 'Preserved input changed'
                destination.parent.mkdir(parents=True, exist_ok=True)
                if name in moves:
                    assert not destination.exists() and not destination.is_symlink() and p.stat().st_dev == destination.parent.stat().st_dev, 'Preservation move is not exclusive same-filesystem'
                    p.rename(destination); os.chmod(destination, 0o600)
                else:
                    with os.fdopen(os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as f:
                        f.write(p.read_bytes()); f.flush(); os.fsync(f.fileno())
                assert C.sha(destination) == digest, 'Preservation copy differs'; preserved[str(destination)] = digest
            reservation['preservedFailureSha256'] = preserved; C.put(run)
        except Exception as error:
            reservation.update(finishedAt=C.NOW().isoformat(), outcome='preservation_failed'); run.update(status='BLOCKED', failure=C.failure_text(error), remainingRevolutionCorrectionSeconds=0); C.put(run); C._finish_production_request(run); return run
    prompt = (C.ROOT / 'production/worker-prompt.md').read_text() + '\n\nEXACT REVOLUTION SAME-ATTEMPT CORRECTION. Original repair and second review returned normally; never claim interruption, add attempts, reset grants or publish. Spend ONLY the measured original repair remainder. Remove exactly the last3frames of native-variation-john: end210→207. Ripple every subsequent shot/caption/narration/music/native start by−3frames (100ms), duration810→807frames/26.9s. Keep all sourceStart values, original clip/source bytes, crops, narration bytes/text, fonts, composition/caption design unchanged; Root duration alone changes. Preserve final complete12second phrase. Remove only the two held private production sentences from both descriptions; title/facts/date/credits/tags stay exact. The adapter checks these precise semantic edits. Complete native wording/audio phrase and visible singing face through final retained frame206 MUST be proven by actual source/current-export motion and unprompted endpoint evidence; if3frame trim is insufficient, return BLOCKED. Do not add replacement sources/angles or expand scope. Rebuild final audio only by the exact temporal100ms removal/ripple; retain the repaired speech ducking and source natural speed. Preserve old independent review bytes and all source/sealed narration provenance; do not edit coordinator requests/history/audit/reservations. All pre-existing scripts stay byte-identical. Add uniquely named adapted QA helpers when old810-frame/offset assumptions need repair; never rerun stale scripts unchanged or mutate them. Some current review-bound generated pictures/audio/export were moved to the preserved directory, while immutable original source images and cover stay in place. Regenerate genuine current-export pictures at their ordinary paths; additionally generate qa/early-endpoint-206.png, qa/early-endpoint-207.png and exact-source qa/early-source-last-1091.png with current hashes. Fresh current-export producer QA must cover full decode, ASR100% narration, native sync/source reuse, actual pacing, caption bounds/browser, cover, complete face/head motion, exact adjacent cut PNGs, and actual opened image inspection. No listening claims or fabricated approval. Render/QA sequentially with concurrency1 and unchanged limits; use RAM scratch only within remaining aggregate350MiB budget and finish with current artifact accounting. Return READY_FOR_REVIEW only after ALL real producer QA; the separate coordinator independent review and full gate remain mandatory.\n' + json.dumps({'runId': RUN, 'projectPath': str(project), 'correctionAudit': str(audit_path), 'maximumWorkerSeconds': reservation['workerSeconds'], 'maximumIndependentReviewSeconds': reservation['reviewSeconds'], 'newGrantSeconds': 0, 'preservedFailureDirectory': str(target)}, indent=2)
    try:
        result = C.worker(prompt, folder / (PREFIX + '-result.json'), folder / (PREFIX + '.log'), cfg['model'], cfg['reasoningEffort'], reservation['workerSeconds'] / 60, C.ROOT / 'production/worker-output.schema.json')
        bound_phase(C, run, folder, 'revolution_correction_worker', reservation['workerSeconds'], audit, request)
        C._adopt_producer_phase(run); reservation['workerReturnedAt'] = C.NOW().isoformat(); run['remainingRevolutionCorrectionSeconds'] = 0; C.put(run)
        assert result['status'] == 'READY_FOR_REVIEW' and result['projectPath'] == str(project) and result['blockedReasons'] == [], 'Correction producer incomplete'
        preserved_matches(C, preserved); validate_changes(C, project, audit); storage(C, project, folder, cfg)
        verify_audio_cut(C, project, target / 'project/public/audio/final-mix.m4a')
        assert history(C, folder) == retained and all(C.sha(p) == h for p, h in audit['coordinatorSha256'].items()), 'Correction changed canonical history/code'
        handoff = C._review_handoff_evidence(project); delivery = C.read(project / 'delivery.json'); current = C.sha(project / 'output/reel.mp4')
        assert current != FAILED_SHA and delivery['sha256'] == result['videoSha256'] == current and delivery['published'] is False and delivery['producerQAComplete'] is True and math.isclose(delivery['durationSeconds'], 26.9) and math.isclose(result['durationSeconds'], 26.9), 'Correction producer handoff differs'
        assert delivery['title'] == result['title'] == original['title'] and delivery['video'] == result['videoPath'] == str(project / 'output/reel.mp4'), 'Correction identity changed'
        reservation.update(videoSha256=current, producerHandoffEvidenceSha256=handoff); run.update(videoSha256=current, title=delivery['title']); C.put(run)
        review_cfg = dict(cfg, maxReviewMinutes=reservation['reviewSeconds'] / 60)
        C.review_project(run, review_cfg, review_label=PREFIX)
        bound_phase(C, run, folder, 'revolution_correction_review', reservation['reviewSeconds'], audit, request)
        review, gate = C.read(project / 'qa/production-review.json'), C.read(project / 'qa/autopilot-gate.json')
        assert review['status'] == 'PASS' and gate['status'] == 'READY_TO_PUBLISH' and review['videoSha256'] == gate['videoSha256'] == current, 'Correction failed genuine review/full gate'
        refreshed = C._review_handoff_evidence(project); ignored = {str(project / 'qa' / n) for n in ('production-review.json', 'autopilot-gate.json')}
        assert {p: h for p, h in handoff.items() if p not in ignored} == {p: h for p, h in refreshed.items() if p not in ignored}, 'Producer evidence changed during review'
        # Validate source/design/metadata again; the genuine current reviewer now owns its review file.
        validate_changes(C, project, audit, after_review=True)
        original_review = C.sha(project / 'qa/production-review.json')
        assert original_review != REVIEW_SHA and history(C, folder) == retained, 'Fresh review/history differs'
        preserved_matches(C, preserved); storage(C, project, folder, cfg)
        reservation.update(finishedAt=C.NOW().isoformat(), outcome='ready', reviewSha256=original_review, gateSha256=C.sha(project / 'qa/autopilot-gate.json'))
        run.update(status='READY', readyAt=C.NOW().isoformat()); run.pop('failure', None); C.put(run); C._finish_production_request(run)
        C.notify(PREFIX + '-ready', 'recovered', 'The corrected Revolution reel passed genuine independent review and the full release gate; canonical publication rules apply.', reports=[str(folder / 'run.json')])
    except Exception as error:
        C._adopt_producer_phase(run); reservation.update(finishedAt=C.NOW().isoformat(), outcome='failed'); run.update(status='BLOCKED', failure=C.failure_text(error), remainingRevolutionCorrectionSeconds=0); C.put(run); C._finish_production_request(run)
        C.notify(PREFIX + '-held', 'attention', 'The one bounded Revolution correction remains held: ' + run['failure'], reports=[str(folder / 'run.json')])
    return run

def hold(C, rid, error):
    run = C.read(C.ROOT / 'runs' / rid / 'run.json')
    if run.get('status') == 'BLOCKED': run['revolutionCorrectionHoldReason'] = C.failure_text(error); C.put(run)
    return {'status': 'REVOLUTION_CORRECTION_HELD', 'runId': rid, 'reason': C.failure_text(error), 'workerStarted': False}

def active(C, run, phase, now, cfg):
    try:
        p, r = run['producerPhase'], run['revolutionCorrectionReservation']
        if run['id'] != RUN or run['status'] != 'REVIEWING' or run.get('producerPhaseActive') is not True or p != phase or p['runId'] != RUN or p['runStatus'] != 'REVIEWING' or r.get('finishedAt'): return False
        if not re.fullmatch(r'[a-f0-9]{32}', p.get('invocationId', '')) or type(p.get('serviceMainPID')) is not int or p['serviceMainPID'] <= 0: return False
        if any(type(run.get(k)) is not int or run[k] != 1 for k in ('productionAttempt', 'repairAttempts')) or r['normalReturn'] is not True or r['interruptionClaimed'] is not False or r['newGrantSeconds'] != 0 or r['publicationAuthorized'] is not False or r['qualityExceptionUsed'] is not False: return False
        if r['workerSeconds'] != r['budget']['remainingRepairWorkerSeconds'] or r['workerSeconds'] != 1231 or r['reviewSeconds'] != r['budget']['remainingSecondReviewSeconds'] or type(r['reviewSeconds']) is not int or not 0 < r['reviewSeconds'] <= 616: return False
        if p['phase'] == 'revolution_correction_worker':
            if not math.isclose(p['workerGrantSeconds'], r['workerSeconds']) or r.get('workerReturnedAt') or run.get('remainingRevolutionCorrectionSeconds') != r['workerSeconds']: return False
        elif p['phase'] == 'revolution_correction_review':
            if not math.isclose(p['workerGrantSeconds'], r['reviewSeconds']) or not r.get('workerReturnedAt') or run.get('remainingRevolutionCorrectionSeconds') != 0 or cfg['maxReviewMinutes'] != 20: return False
        else: return False
        return stamp(r['reservedAt']) <= stamp(p['phaseStartedAt']) <= now < stamp(p['phaseStartedAt']) + timedelta(seconds=p['workerGrantSeconds'])
    except (KeyError, TypeError, ValueError, OverflowError): return False
