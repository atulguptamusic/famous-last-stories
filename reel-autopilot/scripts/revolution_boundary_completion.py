"""One child scope completion of a normally returned, unrendered correction.
No attempt/grant reset, replay, standalone worker, or publication authority.
The parent failure, consumed allowance and all historical evidence stay frozen.
"""
from __future__ import annotations
import contextlib
import copy
import hashlib
import json
import math
import os
import re
import stat
import subprocess
from array import array
from datetime import timedelta
from pathlib import Path

RUN = '20261011T085734Z'
PROJECT = 'remotion-auto-beatles-revolution-live-vocal-20261011T085734Z'
PREFIX = 'revolution-boundary-scope-completion'
PARENT_PREFIX = 'revolution-post-review-correction'
INSTRUCTION = 'Post asap man'
RESULT_SHA = '6d9d9558809291cd25bdba67da9d8e1bc9f4e4975d2a0171f09b486bf2b98b8d'
LOG_SHA = 'fa0edd2581f98402ea8699e7b15684d5a0009718c7362e7992f447b5a22e6b6a'
PROOF_SHA = 'd9e4b9dd9317162d1496353bc804186c7841fe7abf9995a80b0f08b66e559243'
KEYS = {'schemaVersion','kind','authorized','runId','projectPath','exactUserInstruction',
 'requestedAt','expiresAt','runSha256','authorizationSha256','settingsSha256',
 'evidenceSha256','historicalRecordsSha256','productionRequest','budget',
 'maximumScopeCompletions','requiresFreshProducerQA','requiresIndependentReview',
 'allowPublication','qualityExceptionUsed','parentReservationSha256',
 'parentRequestSha256','parentAuditSha256','parentRuntimeSnapshotsSha256',
 'feasibilityProofSha256','scope'}
SCOPE = {'originalEarlyEndFrameExclusive':210,'earlyEndFrameExclusive':195,
 'removedOriginalSeconds':[6.5,7.0],'totalFrames':795,'durationSeconds':26.5,
 'originalSourceEndExclusive':43.3,'sourceOrDesignChangesAllowed':False}

def parent(C): return C._revolution_correction_module()
def stamp(v):
    from datetime import datetime
    t=datetime.fromisoformat(v.replace('Z','+00:00')); assert t.tzinfo is not None, 'Zoned time required'; return t

def reservation_digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()

def measured_budget(run, log, now):
    p=run['producerPhase']; r=run['revolutionCorrectionReservation']
    assert run['id']==RUN and run['status']=='BLOCKED' and run.get('producerPhaseActive') is False, 'Parent correction must be normally stopped BLOCKED'
    assert run.get('remainingRevolutionCorrectionSeconds')==0 and run.get('revolutionCorrectionRequested') is False and r.get('outcome')=='failed' and r.get('finishedAt') and r.get('workerReturnedAt'), 'Consumed parent reservation cannot be reset'
    assert all(type(run.get(k)) is int and run[k]==1 for k in ('productionAttempt','repairAttempts')), 'Original attempts differ'
    assert r['normalReturn'] is True and r['interruptionClaimed'] is False and r['newGrantSeconds']==0 and r['publicationAuthorized'] is False and r['qualityExceptionUsed'] is False and r['workerSeconds']==1231 and r['reviewSeconds']==616, 'Parent grant or authority differs'
    assert r['budget']['remainingRepairWorkerSeconds']==1231 and r['budget']['remainingSecondReviewSeconds']==616, 'Original measured grant differs'
    assert p['runId']==RUN and p['phase']=='revolution_correction_worker' and p['runStatus']=='REVIEWING' and p['workerGrantSeconds']==1231, 'Returned correction phase differs'
    assert re.fullmatch(r'[a-f0-9]{32}',p['invocationId']) and type(p['serviceMainPID']) is int and p['serviceMainPID']>0, 'Parent phase ownership missing'
    lines=re.findall(r'^\{"hardDeadlineUtc": .*?"maximumWorkerSeconds": [^}]+\}$',log,re.M)
    assert len(lines)==1 and log.count('\nCOORDINATOR WORKER TIME BOUND:\n')==1, 'One actual parent worker header required'
    b=json.loads(lines[0]); assert type(b['maximumWorkerSeconds']) in (int,float) and b['maximumWorkerSeconds']==1231, 'Parent header grant differs'
    start,end=stamp(p['phaseStartedAt']),stamp(run['updatedAt']); inferred=stamp(b['hardDeadlineUtc'])-timedelta(seconds=1231)
    assert stamp(r['reservedAt'])<=start<=inferred<=start+timedelta(seconds=1) and start<stamp(r['workerReturnedAt'])<=stamp(r['finishedAt'])<=end<=now and end<stamp(b['hardDeadlineUtc']), 'Parent actual normal-return clock differs'
    elapsed=(end-start).total_seconds(); left=math.floor(1231-elapsed); assert left==1057, 'Only measured unused parent worker allowance admitted'
    assert not r.get('videoSha256') and not r.get('producerHandoffEvidenceSha256'), 'Parent exported or reviewed, not this completion scope'
    return {'parentCorrectionWorkerGrantSeconds':1231,'parentCorrectionPhaseStartedAt':start.isoformat(),'parentCorrectionTerminalRecordedAt':end.isoformat(),'elapsedParentWorkerSeconds':elapsed,'remainingParentWorkerSeconds':left,'remainingOriginalSecondReviewSeconds':616,'normalReturn':True,'interruptionClaimed':False,'newGrantSeconds':0}

def retained(C, folder):
    M=parent(C); paths=list(M.history(C,folder))
    paths += [str(folder/(PARENT_PREFIX+s)) for s in ('-result.json','.log','-request-audit.json')]
    paths += [str(C.ROOT/'state/revolution-post-review-correction-requests'/f'{RUN}.json')]
    return {p:hashlib.sha256(M.private(C,p,C.ROOT,32*1024**2,'Retained parent record')).hexdigest() for p in paths}

def runtime_snapshots(C, original_audit, supplied):
    M=parent(C); expected={}
    for name,digest in original_audit['coordinatorSha256'].items():
        snapshot=C.ROOT/'docs/revolution-boundary-parent-runtime-20261011'/(Path(name).name+'.original')
        raw=M.private(C,snapshot,snapshot.parent,2*1024**2,'Actual parent runtime snapshot')
        assert hashlib.sha256(raw).hexdigest()==digest, 'Parent runtime snapshot does not match actual failed coordinator'
        expected[name]={'snapshotPath':str(snapshot),'sha256':digest}
    assert supplied==expected, 'Exact parent runtime snapshots required'
    return expected

def feasibility(C, proof):
    M=parent(C); root=C.ROOT/'runs'/RUN/'boundary-feasibility'
    probe=root/'scope-probe.json'; assert str(probe) in proof, 'Actual feasibility probe required'
    report=json.loads(M.private(C,probe,root,32*1024,'Feasibility probe'))
    assert report['kind']=='root_sealed_read_only_boundary_feasibility' and report['producerQA'] is False and report['independentApproval'] is False and report['currentFailedExportSha256']==M.FAILED_SHA and report['sourceSha256']=='e6abc56a2fdc1b20a10e04cf187e17a6e7d56510f7775d9e104452596663793a' and report['sourceSha256']==C.sha(C.WORK/PROJECT/'public/source/revolution-official-000-058.mp4') and report['candidateEndOutputFrameExclusive']==195 and report['proposedTotalFrames']==795 and report['candidateNativeSourceEndExclusive']==43.3, 'Feasibility cannot claim approval or change candidate'
    expected={str(probe):C.sha(probe)}
    assert report['lastRetainedOutputFrame']==194 and report['pixelComparedSourceFrame']==1082, 'Actual pixel matching source frame differs'
    for item in report['artifacts']+[report[k] for k in ('mappingEvidence','actualImageObservations','originalProbe')]:
        p=Path(item['path']); assert p.parent==root and p==p.resolve(), 'Exact feasibility artifact path required'
        s=p.lstat(); assert stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and not s.st_mode&0o022 and s.st_nlink==1, 'Feasibility artifact ownership differs'
        assert C.sha(p)==item['sha256'], 'Actual feasibility pixels changed'; expected[str(p)]=item['sha256']
    assert expected==proof, 'Feasibility proof map differs'

def authority(C, run, request, folder):
    M=parent(C); project=C.WORK/PROJECT; marker=run['revolutionCorrectionRequest']
    assert set(request)==KEYS and type(request['schemaVersion']) is int and request['schemaVersion']==1 and request['kind']=='revolution_boundary_scope_completion' and request['authorized'] is True, 'Child scope schema differs'
    assert run['id']==request['runId']==RUN and run['projectPath']==request['projectPath']==str(project) and run['videoSha256']==M.FAILED_SHA, 'Exact child identity differs'
    assert request['exactUserInstruction']==INSTRUCTION and type(request['maximumScopeCompletions']) is int and request['maximumScopeCompletions']==1 and request['scope']==SCOPE, 'Child user/scope differs'
    assert request['requiresFreshProducerQA'] is True and request['requiresIndependentReview'] is True and request['allowPublication'] is False and request['qualityExceptionUsed'] is False, 'Child cannot waive quality or authorize release'
    assert not any(run.get(k) for k in M.CONFLICTS) and not any(r.get('status') in {'PRODUCING','REVIEWING'} or r.get('producerPhaseActive') is True for r in C.runs()), 'Another worker/recovery/publisher owns run'
    assert not any(r.get('id')==RUN or r.get('projectPath')==str(project) for r in C.publications()) and not any((project/'publish').glob('*')) and not(folder/'facebook-stories').exists() and not any(folder.glob('*archive*')), 'Publication/archive already reserved'
    assert not any(folder.glob('reviewer-'+PARENT_PREFIX+'*')), 'Original 616-second review already started'
    assert marker['requestPath']==str(C.ROOT/'state/revolution-post-review-correction-requests'/f'{RUN}.json') and marker['auditPath']==str(folder/(PARENT_PREFIX+'-request-audit.json')), 'Actual parent marker paths differ'
    parent_request=C.read(marker['requestPath']); original_audit=C.read(marker['auditPath'])
    assert C.sha(marker['requestPath'])==marker['requestSha256']==request['parentRequestSha256'] and C.sha(marker['auditPath'])==marker['auditSha256']==request['parentAuditSha256'], 'Parent request/audit changed'
    assert reservation_digest(run['revolutionCorrectionReservation'])==request['parentReservationSha256'], 'Failed finished parent reservation changed'
    assert stamp(run['updatedAt'])<=stamp(request['requestedAt'])<=C.NOW()<stamp(request['expiresAt'])<=stamp(parent_request['expiresAt']) and stamp(request['expiresAt'])<=stamp(request['requestedAt'])+timedelta(hours=2), 'Child cannot renew original request window'
    assert request['authorizationSha256']==parent_request['authorizationSha256']==C.sha(C.ROOT/'config/authorization.json') and request['settingsSha256']==parent_request['settingsSha256']==C.sha(C.ROOT/'config/settings.json'), 'Standing authority changed'
    binding=run['productionRequest']; assert binding==request['productionRequest']==parent_request['productionRequest'], 'Original production request changed'
    _, queue=C._production_requests(); saved=next((r for r in queue['requests'] if r['id']==binding['id']),None)
    assert saved and saved['status']=='BLOCKED' and all(saved.get(k)==v for k,v in binding.items()), 'Original queue binding differs'
    raw=M.private(C,binding['briefPath'],C.ROOT/'requests',32*1024,'Original approved brief'); assert hashlib.sha256(raw).hexdigest()==binding['briefSha256'], 'Original brief changed'
    records=retained(C,folder); assert records==request['historicalRecordsSha256'] and C.sha(folder/(PARENT_PREFIX+'-result.json'))==RESULT_SHA and C.sha(folder/(PARENT_PREFIX+'.log'))==LOG_SHA, 'Actual parent normal-return history changed'
    result=C.read(folder/(PARENT_PREFIX+'-result.json'))
    assert result['status']=='BLOCKED' and result['projectPath']==str(project) and result['videoPath']==result['videoSha256']=='' and result['durationSeconds']==0 and len(result['blockedReasons'])==1 and result['blockedReasons'][0].startswith('FRAMING: The exact three-frame trim is insufficient.'), 'Only unrendered parent framing scope is eligible'
    assert C.sha(project/'qa/exact-three-frame-correction-blocked.json')==PROOF_SHA and C.sha(project/'qa/production-review.json')==M.REVIEW_SHA and C.sha(folder/'reviewer-result.json')==M.REVIEW_RESULT_SHA, 'Truthful failed source/independent evidence changed'
    M.preserved_matches(C,run['revolutionCorrectionReservation']['preservedFailureSha256'])
    preserved=run['revolutionCorrectionReservation']['preservedFailureSha256']; base=folder/(PARENT_PREFIX+'-preserved')/'project'
    assert preserved.get(str(base/'output/reel.mp4'))==M.FAILED_SHA and preserved.get(str(base/'public/audio/final-mix.m4a'))=='9f9e0faa5ce81be919599a28809d94648d2b3b2f80ee0fd9a62ec152a8231b49', 'Actual original27s export/audio preservation required'
    assert C.read(project/'qa/exact-three-frame-correction-blocked.json')['correctionAuditSha256']==C.sha(marker['auditPath']) and original_audit['requestSha256']==C.sha(marker['requestPath']), 'Actual parent scope proof provenance differs'
    assert not (project/'output/reel.mp4').exists() and not (project/'public/audio/final-mix.m4a').exists(), 'No new export/audio allowed at child admission'
    # Prior producer did only the already-approved public-copy cleanup.
    for name in M.JSON_INPUTS:
        expected=original_audit['originalJson'][name]
        if name=='output/post-draft.json': expected=M.corrected_copy(expected)
        assert C.read(project/name)==expected, 'Parent changed render-driving inputs or further public copy'
    assert (project/'src/Root.tsx').read_text()==original_audit['originalRoot'], 'Parent composition changed'
    evidence,_=M.inventory(project); assert evidence==request['evidenceSha256'], 'Current parent-failure evidence changed'
    for name,digest in original_audit['immutableInputsSha256'].items(): assert evidence.get(name)==digest, 'Parent immutable source/design/history changed'
    measured=measured_budget(run,(folder/(PARENT_PREFIX+'.log')).read_text(),C.NOW()); assert measured==request['budget'], 'Child cannot manufacture a new budget'
    runtime_snapshots(C,original_audit,request['parentRuntimeSnapshotsSha256']); feasibility(C,request['feasibilityProofSha256']); C._check_requested_artist(run,project)
    return project,measured,evidence,records,original_audit

def shifted(value):
    out = copy.deepcopy(value)
    if isinstance(out, dict):
        for key, val in list(out.items()):
            if key in {'startMs', 'endMs'} and type(val) in (int, float) and val >= 7000: out[key] = val - 500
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
    out[2]['endFrame'] = 195
    for s in out[3:]: s['startFrame'] -= 15; s['endFrame'] -= 15
    return out

def validate_changes(C, project, audit, after_review=False):
    M=parent(C)
    old = audit['originalJson']; actual = C.read(project / 'src/timeline.json'); expected = expected_timeline(old['src/timeline.json'])
    # Reason strings may truthfully explain the exact trim; all render-driving fields stay frozen.
    for s, e in zip(actual, expected):
        if s['id'] == 'native-variation-john': e['reason'] = s['reason']
    assert actual == expected, 'Correction changed anything beyond exact 15-frame tail removal and ripple'
    assert C.read(project / 'src/captions.json') == shifted(old['src/captions.json']) and C.read(project / 'src/caption-pages.json') == shifted(old['src/caption-pages.json']), 'Caption words/style or non-ripple timings changed'
    assert C.read(project / 'output/post-draft.json') == corrected_copy(old['output/post-draft.json']), 'Public copy changed beyond held private prose'
    assert (project / 'src/Root.tsx').read_text() == audit['originalRoot'].replace('durationInFrames={810}', 'durationInFrames={795}'), 'Composition changed beyond duration'
    plan = C.read(project / 'research/final-edit-plan.json'); before = old['research/final-edit-plan.json']
    assert plan['shots'] == actual and plan['durationFrames'] == 795 and math.isclose(plan['durationSeconds'], 26.5) and plan['fps'] == before['fps'], 'Corrected plan duration or shots differ'
    fixed = set(before) - {'shots', 'durationFrames', 'durationSeconds', 'narrationOffsetsSeconds', 'native', 'musicBeds', 'sourceReuseAudit', 'editorial'}
    assert {k: plan[k] for k in fixed} == {k: before[k] for k in fixed} and set(plan) == set(before), 'Corrected plan changed frozen semantics'
    assert all(math.isclose(a, b) for a, b in zip(plan['narrationOffsetsSeconds'], [0, 6.55, 10.35])) and len(plan['narrationOffsetsSeconds']) == 3, 'Narration moved beyond exact ripple'
    assert len(plan['native']) == 2 and plan['native'][0]['sourceStart'] == 39.3 and plan['native'][0]['start'] == 2.5 and math.isclose(plan['native'][0]['duration'], 4.0) and math.isclose(plan['native'][1]['start'], 14.5) and plan['native'][1]['sourceStart'] == 9.3 and plan['native'][1]['duration'] == 12, 'Native windows changed beyond exact tail trim'
    for i, n in enumerate(plan['native']):
        unchanged = set(before['native'][i]) - {'start', 'duration', 'purpose'}
        assert set(n) == set(before['native'][i]) and {k: n[k] for k in unchanged} == {k: before['native'][i][k] for k in unchanged}, 'Native source/order/speed semantics changed'
    assert len(plan['musicBeds']) == len(before['musicBeds']) == 2 and plan['musicBeds'][0] == before['musicBeds'][0], 'Artist music changed'
    bed = copy.deepcopy(before['musicBeds'][1]); bed['window'] = [6.5, 14.5]
    assert plan['musicBeds'][1] == bed, 'Artist bed changed beyond ripple'
    reuse = copy.deepcopy(before['sourceReuseAudit']); reuse['visualUniqueSourceSeconds'] = 26.5
    assert plan['sourceReuseAudit'] == reuse, 'Source reuse accounting differs'
    assert plan['editorial']['targetSeconds'] == 26.5 and plan['editorial']['actualNaturalTimingSeconds'] == 26.5 and plan['editorial']['originalAudioArrivalSeconds'] == 0 and plan['editorial']['firstUnnarratedNativeSeconds'] == 2.5, 'Corrected editorial accounting differs'
    current, _ = M.inventory(project)
    mutable = {str(project / p) for p in M.MUTABLE}
    for name, digest in audit['immutableInputsSha256'].items():
        if after_review and name == str(project / 'qa/production-review.json'): continue
        assert current.get(name) == digest, 'Correction changed immutable source/design/history: ' + name
    validate_new_artifacts(C, project, audit, current)
    if not after_review:
        assert C.sha(project / 'qa/production-review.json') == M.REVIEW_SHA, 'Producer overwrote genuine independent failure'
    # Complete audio/source integrity, last retained singing frame, and phoneme endpoint
    # remain actual producer and fresh independent QA requirements, never inferred here.

def validate_new_artifacts(C, project, audit, current):
    M=parent(C)
    for name in set(current)-set(audit['evidenceSha256']):
        rel=Path(name).relative_to(project)
        if rel.as_posix()=='public/audio/final-mix.m4a':
            # The parent moved this declared mutable input into genuine failure
            # preservation before child admission. Only its actual scoped mix
            # may reappear; no additional audio/source path is admitted.
            assert rel.as_posix() in M.MUTABLE and not Path(name).is_symlink(), 'Only regular declared mutable scoped mix may reappear'
            proof=project/'qa/scope-500ms-capacity-hold-20261011.json'
            assert C.sha(proof)=='f1c0088a366b2c2417d988af2ba1e6dc8c9ad26e2f6459acbaf6b4f1fa747085', 'Actual capacity-held scoped mix proof changed'
            recorded=C.read(proof)['retainedScopedInputs'];original='9f9e0faa5ce81be919599a28809d94648d2b3b2f80ee0fd9a62ec152a8231b49';scoped='a1b79e471ff24e4c52ea88e7aaa8042fd9a425f00f466412137814040404ab98'
            assert recorded['originalMixSha256']==original and recorded['correctedMixSha256']==current[name]==C.sha(name)==scoped, 'Regenerated audio differs from actual original/scoped500ms mix'
            old=C.ROOT/'runs'/RUN/(PARENT_PREFIX+'-preserved')/'project/public/audio/final-mix.m4a'
            assert audit['originalRun']['revolutionCorrectionReservation']['preservedFailureSha256'].get(str(old))==original, 'Audited original mix preservation mapping differs'
            M.preserved_matches(C,{str(old):original})
            continue
        assert rel.parts[0] in {'qa','output','scripts'} and not Path(name).is_symlink(), 'Unexpected new correction source/design artifact or reference'

def verify_audio_cut(C, project, old_mix):
    """Objective PCM identity after exactly500ms removal; no listening attestation."""
    def pcm(path):
        raw = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(path), '-ac', '1', '-ar', '24000', '-f', 'f32le', 'pipe:1'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=120).stdout
        result = array('f'); result.frombytes(raw)
        return result
    original, actual = pcm(old_mix), pcm(project / 'public/audio/final-mix.m4a')
    assert len(original) >= 648000 and len(actual) >= 636000, 'Corrected soundtrack is truncated'
    expected = original[:156000] + original[168000:648000]
    measurements = []
    for start, end in ((0, 60000), (60000, 156000), (156000, 348000), (348000, 636000)):
        x, y = expected[start:end], actual[start:end]
        mx, my = sum(x) / len(x), sum(y) / len(y)
        dot = sum((a - mx) * (b - my) for a, b in zip(x, y))
        xx = sum((a - mx)**2 for a in x); yy = sum((b - my)**2 for b in y)
        correlation = dot / math.sqrt(xx * yy)
        gain = math.sqrt(yy / xx)
        assert correlation >= .995 and .98 <= gain <= 1.02, 'Corrected soundtrack changed beyond the permitted temporal removal'
        measurements.append({'startSeconds': start / 24000, 'endSeconds': end / 24000, 'normalizedPcmCorrelation': correlation, 'rmsAmplitudeRatio': gain})
    report = {'kind': 'coordinator_audio_integrity_only', 'checkedAt': C.NOW().isoformat(), 'videoSha256': C.sha(project / 'output/reel.mp4'), 'oldMixSha256': C.sha(old_mix), 'currentMixSha256': C.sha(project / 'public/audio/final-mix.m4a'), 'removedOriginalSeconds': [6.5, 7.0], 'measurements': measurements, 'directAuditoryPerception': False, 'producerQaApproval': False, 'independentApproval': False}
    C.write(project / 'qa/boundary-completion-audio-identity.json', report)

def immutable(C,evidence,project):
    M=parent(C); frozen=M.immutable(evidence,project)
    proof=project/'qa/exact-three-frame-correction-blocked.json'
    frozen[str(proof)]=evidence[str(proof)]
    for record in C.read(proof)['artifactReviews']:
        name=str(project/record['file']); assert evidence.get(name)==record['sha256'], 'Actual failed scope pixels missing'
        frozen[name]=record['sha256']
    return frozen

def assert_retained(C,run,audit,request,folder):
    M=parent(C)
    assert run['revolutionCorrectionReservation']==audit['originalRun']['revolutionCorrectionReservation'] and run['remainingRevolutionCorrectionSeconds']==0 and run['revolutionCorrectionRequest']==audit['originalRun']['revolutionCorrectionRequest'] and run['revolutionCorrectionRequested'] is False, 'Child reset or modified consumed parent reservation'
    assert retained(C,folder)==audit['historicalRecordsSha256'] and not any(folder.glob('reviewer-'+PARENT_PREFIX+'*')), 'Child changed parent request/audit/history or spent old review label'
    M.preserved_matches(C,run['revolutionCorrectionReservation']['preservedFailureSha256'])
    runtime_snapshots(C,C.read(run['revolutionCorrectionRequest']['auditPath']),request['parentRuntimeSnapshotsSha256']); feasibility(C,request['feasibilityProofSha256'])
    assert all(C.sha(p)==h for p,h in audit['coordinatorSha256'].items()), 'Child runtime changed'

def bound_phase(C,run,folder,phase,seconds,audit,request):
    current=C.read(folder/'run.json'); ignored={'updatedAt','producerPhase','producerPhaseActive'}
    assert {k:v for k,v in current.items() if k not in ignored}=={k:v for k,v in run.items() if k not in ignored}, 'Worker changed canonical child authority'
    p=current['producerPhase']; r=run['revolutionBoundaryCompletionReservation']; marker=run['revolutionBoundaryCompletionRequest']; M=parent(C)
    assert current.get('producerPhaseActive') is True and p['runId']==RUN and p['phase']==phase and p['runStatus']=='REVIEWING' and math.isclose(p['workerGrantSeconds'],seconds,rel_tol=0,abs_tol=.000001), 'Returned child phase/grant differs'
    assert p['invocationId']==os.environ['INVOCATION_ID'] and p['serviceMainPID']==os.getpid() and stamp(r['reservedAt'])<=stamp(p['phaseStartedAt'])<=C.NOW(), 'Canonical child service ownership differs'
    assert hashlib.sha256(M.private(C,marker['requestPath'],C.ROOT/'state/revolution-boundary-scope-completion-requests',2*1024**2,'Bound child request')).hexdigest()==marker['requestSha256'], 'Child request changed'
    assert hashlib.sha256(M.private(C,marker['auditPath'],folder,4*1024**2,'Bound child audit')).hexdigest()==marker['auditSha256'], 'Child audit changed'
    assert request['authorizationSha256']==C.sha(C.ROOT/'config/authorization.json') and request['settingsSha256']==C.sha(C.ROOT/'config/settings.json') and stamp(request['requestedAt'])<=C.NOW()<stamp(request['expiresAt']), 'Bound child authority expired or changed'
    _,queue=C._production_requests(); binding=run['productionRequest']; saved=next((r for r in queue['requests'] if r['id']==binding['id']),None)
    assert saved and saved['status']=='BLOCKED' and all(saved.get(k)==v for k,v in binding.items()), 'Original queue changed during child'
    assert_retained(C,current,audit,request,folder); C._check_requested_artist(run,C.WORK/PROJECT)

def request_completion(C,rid,path):
    M=parent(C); cfg=C.assert_enabled(); expected=C.ROOT/'state/revolution-boundary-scope-completion-requests'/f'{RUN}.json'; folder=C.ROOT/'runs'/RUN
    assert rid==RUN and path and Path(path)==expected, 'Registered exact child completion request required'
    with contextlib.ExitStack() as locks:
        for name in ('producer','publisher','archive','maintenance'): assert locks.enter_context(C.lock(name)), 'Existing '+name+' owns child binding'
        raw=M.private(C,expected,expected.parent,2*1024**2,'Child request'); request=json.loads(raw)
        run_raw=M.private(C,folder/'run.json',folder,512*1024,'Normally blocked parent run'); run=json.loads(run_raw)
        assert hashlib.sha256(run_raw).hexdigest()==request['runSha256'], 'Normally blocked parent run changed'
        assert not any(run.get(k) for k in ('revolutionBoundaryCompletionRequest','revolutionBoundaryCompletionRequested','revolutionBoundaryCompletionReservation')) and not any(folder.glob(PREFIX+'*')) and not any(folder.glob('reviewer-'+PREFIX+'*')), 'One child completion already bound or consumed'
        project,measured,evidence,records,original_audit=authority(C,run,request,folder)
        stopped=C._blocked_project_process_snapshot(project,run); M.storage(C,project,folder,cfg,M.FUTURE_BYTES)
        audit={'schemaVersion':1,'kind':'revolution_boundary_scope_completion_audit','runId':RUN,'at':C.NOW().isoformat(),'originalRun':run,'requestSha256':hashlib.sha256(raw).hexdigest(),'originalRunSha256':request['runSha256'],'budget':measured,'scope':SCOPE,'evidenceSha256':evidence,'historicalRecordsSha256':records,'immutableInputsSha256':immutable(C,evidence,project),'originalJson':original_audit['originalJson'],'originalRoot':original_audit['originalRoot'],'coordinatorSha256':{str(p):C.sha(p) for p in (Path(C.__file__).resolve(),Path(__file__).resolve(),Path(M.__file__).resolve(),C.ROOT/'production/validate.py')},'stoppedProcesses':stopped}
        assert (folder/'run.json').read_bytes()==run_raw and expected.read_bytes()==raw and M.inventory(project)[0]==evidence and retained(C,folder)==records, 'Child admission changed during binding'
        audit_path=folder/(PREFIX+'-request-audit.json'); digest=M.exclusive(audit_path,audit)
        run.update(revolutionBoundaryCompletionRequest={'requestPath':str(expected),'requestSha256':audit['requestSha256'],'auditPath':str(audit_path),'auditSha256':digest},revolutionBoundaryCompletionRequested=True); C.put(run)
        return {'status':'REVOLUTION_BOUNDARY_COMPLETION_QUEUED','runId':RUN,'workerStarted':False,'newProductionAttempts':0,'newRepairAttempts':0,'publicationAuthorized':False,'budget':measured}

def completion_locked(C,rid,cfg):
    M=parent(C); assert rid==RUN and cfg['maxReviewMinutes']==20 and re.fullmatch(r'[a-f0-9]{32}',os.environ.get('INVOCATION_ID','')), 'Child requires canonical producer service'
    folder=C.ROOT/'runs'/RUN; run=C.read(folder/'run.json'); marker=run['revolutionBoundaryCompletionRequest']; expected=C.ROOT/'state/revolution-boundary-scope-completion-requests'/f'{RUN}.json'; audit_path=folder/(PREFIX+'-request-audit.json')
    assert run.get('revolutionBoundaryCompletionRequested') is True and not run.get('revolutionBoundaryCompletionReservation'), 'Child scope already consumed'
    with contextlib.ExitStack() as locks:
        for name in ('publisher','archive','maintenance'): assert locks.enter_context(C.lock(name)), 'Existing '+name+' owns child reservation'
        assert marker['requestPath']==str(expected) and marker['auditPath']==str(audit_path), 'Child marker paths differ'
        raw=M.private(C,expected,expected.parent,2*1024**2,'Pending child request'); ar=M.private(C,audit_path,folder,4*1024**2,'Pending child audit')
        assert hashlib.sha256(raw).hexdigest()==marker['requestSha256'] and hashlib.sha256(ar).hexdigest()==marker['auditSha256'], 'Child request/audit changed'
        request,audit=json.loads(raw),json.loads(ar); original=audit['originalRun']; ignored={'updatedAt','revolutionBoundaryCompletionRequest','revolutionBoundaryCompletionRequested','revolutionBoundaryCompletionHoldReason'}
        assert {k:v for k,v in run.items() if k not in ignored}=={k:v for k,v in original.items() if k!='updatedAt'}, 'Pending normally blocked parent run changed'
        project,measured,evidence,records,_=authority(C,original,request,folder)
        assert measured==audit['budget'] and evidence==audit['evidenceSha256'] and records==audit['historicalRecordsSha256'] and all(C.sha(p)==h for p,h in audit['coordinatorSha256'].items()), 'Child audited provenance changed'
        M.storage(C,project,folder,cfg,M.FUTURE_BYTES)
        reservation={'reservedAt':C.NOW().isoformat(),'workerSeconds':measured['remainingParentWorkerSeconds'],'reviewSeconds':measured['remainingOriginalSecondReviewSeconds'],'budget':measured,'scope':SCOPE,'productionAttempt':1,'repairAttempts':1,'normalReturn':True,'interruptionClaimed':False,'newGrantSeconds':0,'publicationAuthorized':False,'qualityExceptionUsed':False,'parentReservationSha256':request['parentReservationSha256']}
        run.update(status='REVIEWING',revolutionBoundaryCompletionRequested=False,revolutionBoundaryCompletionReservation=reservation,remainingRevolutionBoundaryCompletionSeconds=reservation['workerSeconds']); C.put(run)
    target=folder/(PARENT_PREFIX+'-preserved'); prompt=(C.ROOT/'production/worker-prompt.md').read_text()+'''\n\nEXACT REVOLUTION BOUNDARY SCOPE COMPLETION of the same consumed correction. Parent returned normally BLOCKED without rendering: the first three-frame trim was insufficient. Never reset its failed finished reservation or remaining0, add attempts, claim interruption, publish, or change coordinator/history. Spend ONLY the measured1057sec unused parent worker allowance; original unstarted independent review616sec remains separate. Build from original27s JSON in parent audit/preserved inputs. Native-variation-john end210→195 (15frames/500ms total removal); later shot frames/captions/narration/music/native starts−500ms; duration810→795frames/26.5s. Narration starts0,6.55,10.35; final complete12sec native starts14.5. Original sourceStart/crops/clip/source/narration/font/design bytes stay unchanged; Root duration alone changes. Current public descriptions already have precisely the approved cleanup and MUST stay identical. Final audio is original preserved27s mix[0,6.5]+[7,27], retaining ducking/gain and natural speed. Re-encode accurately; coordinator checks decoded PCM correlation+gain. Generate genuine current export/action/opening/middle/ending/contact/cut images and ALL actual producer QA at new duration, fresh full decode/ASR/caption/native source reuse/head motion/pacing/browser/cover. All pre-existing scripts remain immutable; add uniquely named adapted helpers for old810/807 assumptions. Inspect whole retained early vocal face and complete audio phrase, not only a guessed source time. Generate exact qa/early-endpoint-194.png and195.png; actual source last matching frame1082/43.28s qa/early-source-last-1082.png. Derive and prove actual source-to-export matching despite25→30fps conversion. Root feasibility is NOT producer/review approval. Preserve qa/exact-three-frame-correction-blocked.json and all of its inspected pictures, prior failed independent review, historical refs/lossless storage contracts and inputs. No listening claims/fake PASS. If the retained phrase or face remains incomplete, return truthfulBLOCKED. Do not expand endpoint/source/crop/design scope. Render/QA sequentially concurrency1 within unchanged350MiB aggregate and storage reserve. Return READY_FOR_REVIEW only after ALL genuine current-export QA; independent review/full gate mandatory.\n'''+json.dumps({'runId':RUN,'projectPath':str(project),'scopeCompletionAudit':str(audit_path),'originalCorrectionAudit':run['revolutionCorrectionRequest']['auditPath'],'maximumWorkerSeconds':reservation['workerSeconds'],'maximumIndependentReviewSeconds':reservation['reviewSeconds'],'preservedOriginal27sDirectory':str(target),'feasibilityProof':request['feasibilityProofSha256'],'newGrantSeconds':0},indent=2)
    try:
        result=C.worker(prompt,folder/(PREFIX+'-result.json'),folder/(PREFIX+'.log'),cfg['model'],cfg['reasoningEffort'],reservation['workerSeconds']/60,C.ROOT/'production/worker-output.schema.json')
        bound_phase(C,run,folder,'revolution_boundary_completion_worker',reservation['workerSeconds'],audit,request)
        C._adopt_producer_phase(run); reservation['workerReturnedAt']=C.NOW().isoformat(); run['remainingRevolutionBoundaryCompletionSeconds']=0; C.put(run)
        assert result['status']=='READY_FOR_REVIEW' and result['projectPath']==str(project) and result['blockedReasons']==[], 'Boundary completion producer incomplete'
        assert_retained(C,run,audit,request,folder); validate_changes(C,project,audit); M.storage(C,project,folder,cfg)
        verify_audio_cut(C,project,target/'project/public/audio/final-mix.m4a')
        handoff=C._review_handoff_evidence(project); delivery=C.read(project/'delivery.json'); current=C.sha(project/'output/reel.mp4')
        assert current!=M.FAILED_SHA and delivery['sha256']==result['videoSha256']==current and delivery['published'] is False and delivery['producerQAComplete'] is True and delivery['durationSeconds']==result['durationSeconds']==26.5, 'Boundary completion genuine producer handoff differs'
        assert delivery['title']==result['title']==original['title'] and delivery['video']==result['videoPath']==str(project/'output/reel.mp4'), 'Boundary completion identity changed'
        reservation.update(videoSha256=current,producerHandoffEvidenceSha256=handoff); run.update(videoSha256=current,title=delivery['title']); C.put(run)
        C.review_project(run,dict(cfg,maxReviewMinutes=reservation['reviewSeconds']/60),review_label=PREFIX)
        bound_phase(C,run,folder,'revolution_boundary_completion_review',reservation['reviewSeconds'],audit,request)
        review,gate=C.read(project/'qa/production-review.json'),C.read(project/'qa/autopilot-gate.json')
        assert review['status']=='PASS' and gate['status']=='READY_TO_PUBLISH' and review['videoSha256']==gate['videoSha256']==current, 'Boundary completion failed genuine review/full gate'
        refreshed=C._review_handoff_evidence(project); ignored={str(project/'qa'/n) for n in ('production-review.json','autopilot-gate.json')}
        assert {p:h for p,h in handoff.items() if p not in ignored}=={p:h for p,h in refreshed.items() if p not in ignored}, 'Producer evidence changed during review'
        validate_changes(C,project,audit,after_review=True); assert_retained(C,run,audit,request,folder); M.storage(C,project,folder,cfg)
        reservation.update(finishedAt=C.NOW().isoformat(),outcome='ready',reviewSha256=C.sha(project/'qa/production-review.json'),gateSha256=C.sha(project/'qa/autopilot-gate.json'))
        run.update(status='READY',readyAt=C.NOW().isoformat()); run.pop('failure',None); C.put(run); C._finish_production_request(run)
        C.notify(PREFIX+'-ready','recovered','The exact boundary completion passed genuine independent review and the full gate; canonical publication rules apply.',reports=[str(folder/'run.json')])
    except Exception as error:
        C._adopt_producer_phase(run); reservation.update(finishedAt=C.NOW().isoformat(),outcome='failed'); run.update(status='BLOCKED',failure=C.failure_text(error),remainingRevolutionBoundaryCompletionSeconds=0); C.put(run); C._finish_production_request(run)
        C.notify(PREFIX+'-held','attention','The one bounded boundary completion remains held: '+run['failure'],reports=[str(folder/'run.json')])
    return run

def hold(C,rid,error):
    run=C.read(C.ROOT/'runs'/rid/'run.json')
    if run.get('status')=='BLOCKED': run['revolutionBoundaryCompletionHoldReason']=C.failure_text(error); C.put(run)
    return {'status':'REVOLUTION_BOUNDARY_COMPLETION_HELD','runId':rid,'workerStarted':False,'reason':C.failure_text(error)}

def active(C,run,phase,now,cfg):
    try:
        p=run['producerPhase']; r=run['revolutionBoundaryCompletionReservation']; old=run['revolutionCorrectionReservation']
        if run['id']!=RUN or run['status']!='REVIEWING' or run.get('producerPhaseActive') is not True or p!=phase or p['runId']!=RUN or p['runStatus']!='REVIEWING' or r.get('finishedAt'): return False
        if old.get('outcome')!='failed' or not old.get('finishedAt') or run.get('remainingRevolutionCorrectionSeconds')!=0 or reservation_digest(old)!=r['parentReservationSha256']: return False
        if not re.fullmatch(r'[a-f0-9]{32}',p['invocationId']) or type(p['serviceMainPID']) is not int or p['serviceMainPID']<=0 or cfg['maxReviewMinutes']!=20: return False
        if any(type(run.get(k)) is not int or run[k]!=1 for k in ('productionAttempt','repairAttempts')) or r['normalReturn'] is not True or r['interruptionClaimed'] is not False or r['newGrantSeconds']!=0 or r['publicationAuthorized'] is not False or r['qualityExceptionUsed'] is not False: return False
        if r['scope']!=SCOPE or r['workerSeconds']!=1057 or r['workerSeconds']!=r['budget']['remainingParentWorkerSeconds'] or r['reviewSeconds']!=616 or r['reviewSeconds']!=r['budget']['remainingOriginalSecondReviewSeconds']: return False
        if p['phase']=='revolution_boundary_completion_worker':
            if not math.isclose(p['workerGrantSeconds'],1057) or r.get('workerReturnedAt') or run.get('remainingRevolutionBoundaryCompletionSeconds')!=1057: return False
        elif p['phase']=='revolution_boundary_completion_review':
            if not math.isclose(p['workerGrantSeconds'],616) or not r.get('workerReturnedAt') or run.get('remainingRevolutionBoundaryCompletionSeconds')!=0: return False
        else: return False
        return stamp(r['reservedAt'])<=stamp(p['phaseStartedAt'])<=now<stamp(p['phaseStartedAt'])+timedelta(seconds=p['workerGrantSeconds'])
    except (KeyError,TypeError,ValueError,OverflowError): return False
