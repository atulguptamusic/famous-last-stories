"""Bind the fresh-chat normal pre-export hold to its unused ordinary repair.

This never resumes or resets the consumed initial allocation. The coordinator
still owns the 35-minute repair, independent reviewer, and publication gate.
"""
from contextlib import ExitStack
from datetime import timedelta
from datetime import datetime
from pathlib import Path
import os, stat

RUN='20261020T201437Z'
PROJECT='remotion-auto-beatles-paul-other-grandfather-'+RUN
INSTRUCTION='Im sleeping keep making and posting in automation viral reels'
def paths(C):return C.ROOT/'runs'/RUN,C.WORK/PROJECT
def immutable(C,P):
    result={}
    for p in sorted(P.rglob('*')):
        rel=p.relative_to(P)
        if rel.parts[0]=='node_modules':continue
        assert not p.is_symlink(),'Unexpected project symlink'
        if p.is_file()and rel.parts[0]in('research','src','public'):
            assert p.stat().st_uid==os.getuid()and p.stat().st_nlink==1 and not p.stat().st_mode&0o022
            result[str(p)]=C.sha(p)
    for f in('package.json','package-lock.json','tsconfig.json','scripts/render.py','scripts/render-v2-media.py'):
        result[str(P/f)]=C.sha(P/f)
    return result
def history(C,F):return {str(F/n):C.sha(F/n)for n in('producer-result.json','producer.log','producer-prompt.md')}
def nonstory_refresh(C,P,path,expected):
    """Accept only preserved timestamp refreshes or diagnostic-only TS scope.

    The original frozen map and before bytes remain immutable. No claim,
    footage, caption, production import, compiler option, or duplicate finding
    may change through this narrow correction to the handoff checker.
    """
    path=Path(path);rel=path.relative_to(P).as_posix()
    assert rel in ('research/novelty.json','research/novelty-coverage.json','tsconfig.json'),'Frozen story/render input changed: '+rel
    old=P/'qa/history/repair-start-20261020T211723Z'/path.name
    assert old.is_file()and C.sha(old)==expected,'Original frozen metadata snapshot missing or changed'
    before=C.read(old);after=C.read(path)
    if rel.startswith('research/'):
        assert set(before)==set(after)and {k:v for k,v in before.items()if k!='checkedAt'}=={k:v for k,v in after.items()if k!='checkedAt'},'Novelty facts/findings changed'
        t=lambda s:datetime.fromisoformat(s.replace('Z','+00:00'))
        assert t(before['checkedAt']).tzinfo and t(after['checkedAt']).tzinfo
        assert t(before['checkedAt'])<=t(after['checkedAt'])<=t(C.read(P/'delivery.json')['createdAt']),'Novelty refresh time is invalid'
    else:
        assert set(before)==set(after)and {k:v for k,v in before.items()if k!='exclude'}=={k:v for k,v in after.items()if k!='exclude'},'Production compiler settings changed'
        assert before['exclude']==['remotion.config.ts']and after['exclude']==before['exclude']+['src/media-diagnostic.tsx','src/MediaDiagnostic.tsx'],'Only the two standalone diagnostic entries may be excluded'
        assert C.read(P/'qa/render-inputs.json')['tsconfig.json']==C.sha(path),'Current render does not bind the actual compiler scope'
        dep=C.read(P/'qa/dependency-version-check.json')
        assert dep['status']=='PASS'and dep['typecheckExitCode']==0,'Actual current production typecheck did not pass'
    return dict(file=str(path),beforeSha256=expected,afterSha256=C.sha(path),preservedOriginal=str(old),renderDrivingOrStoryChange=False)
def request(C):
    with ExitStack()as stack:
        for name in('producer','publisher','archive','maintenance'):assert stack.enter_context(C.lock(name)),'Canonical '+name+' is busy'
        F,P=paths(C);run=C.read(F/'run.json');result=C.read(F/'producer-result.json')
        assert run['id']==RUN and run['status']=='BLOCKED'and run['producerPhaseActive']is False
        assert run['productionAttempt']==1 and not run.get('repairAttempts')and not run.get('repairRequested')and not run.get('projectPath')
        assert not any(run.get(k)for k in('publishStartedAt','receipt','archive','produceResumeReservation','capacityContinuationReservation','preExportRepairIntakeV1'))
        assert result['status']=='BLOCKED'and result['reason']==run['failure']and result['reason'].startswith('CAPACITY_HOLD:')
        assert result['projectPath']==str(P)and result['videoPath']==result['videoSha256']==''and result['durationSeconds']==0
        assert run['productionWorkerGrantSeconds']==5700 and run['producerPhase']['phase']=='production_worker'
        assert not any(r.get('status')in('PRODUCING','REVIEWING')for r in C.runs())
        assert not any(r.get('id')==RUN or r.get('projectPath')==str(P)for r in C.publications())
        assert not (P/'output/reel.mp4').exists()and not any((P/'publish').glob('*'))
        assert not any(F.glob('*repair*'))and not any(F.glob('*resume*'))
        d=C.read(P/'delivery.json');assert d['status']=='BLOCKED'and d['published']is False and d['bytes']==0 and d['producerQAComplete']is False
        C._check_requested_artist(run,P);C.REVIEW_ACTIVATION.validate_run(C.ROOT,C.settings(),run,C.NOW())
        assert all(C.sha(P/s['file'])==s['sha256']for s in C.read(P/'research/sources.json')['sources'])
        diag=C.read(P/'qa/media-video-diagnostic/measurement.json')
        assert diag['exitCode']==0 and diag['frames']==108 and diag['renderedFPS']>5 and diag['editInputsUnchanged']is True
        assert C.sha(P/'qa/media-video-diagnostic/diagnostic.mp4')==diag['diagnosticSha256']
        disk=C._require_production_disk(C.settings(),P)
        before=P/'qa/history/initial-normal-capacity-hold';before.mkdir(parents=True,exist_ok=True)
        assert not (before/'delivery.json').exists()
        proof=dict(schemaVersion=1,kind='normal_pre_export_hold_ordinary_repair_v1',runId=RUN,projectPath=str(P),
            at=C.NOW().isoformat(),expiresAt=(C.NOW()+timedelta(hours=4)).isoformat(),exactUserInstruction=INSTRUCTION,
            originalRun=run,originalRunSha256=C.sha(F/'run.json'),historicalRecordsSha256=history(C,F),
            immutableInputsSha256=immutable(C,P),originalBlockedDeliverySha256=C.sha(P/'delivery.json'),
            disk=disk,normalReturn=True,interruptionClaimed=False,initialGrantReset=False,
            ordinaryRepairSeconds=2100,newProductionAttempts=0,newRepairAttempts=0,
            producerQAComplete=False,independentReviewStarted=False,qualityExceptionUsed=False,publicationAuthorized=False)
        audit=F/'pre-export-intake-audit-v1.json';assert not audit.exists();C.write(audit,proof);os.chmod(audit,0o600)
        (P/'delivery.json').rename(before/'delivery.json')
        run.update(projectPath=str(P),title=result['title'],repairRequested=True,
            preExportRepairIntakeV1=dict(auditPath=str(audit),auditSha256=C.sha(audit),ordinaryRepairSeconds=2100))
        C.put(run)
        return dict(status='NORMAL_PRE_EXPORT_HOLD_BOUND_FOR_UNUSED_ORDINARY_REPAIR',runId=RUN,disk=disk)
def check(C,run,P,F):
    assert run['id']==RUN and P==C.WORK/PROJECT
    marker=run['preExportRepairIntakeV1'];audit=F/'pre-export-intake-audit-v1.json'
    assert marker['auditPath']==str(audit)and C.sha(audit)==marker['auditSha256']
    p=C.read(audit)
    assert p['normalReturn']is True and p['interruptionClaimed']is False and p['initialGrantReset']is False
    assert p['ordinaryRepairSeconds']==2100 and p['qualityExceptionUsed']is False and p['publicationAuthorized']is False
    assert history(C,F)==p['historicalRecordsSha256']
    for f,h in p['immutableInputsSha256'].items():
        assert Path(f).is_file(),'Frozen input is missing: '+f
        if C.sha(f)!=h:nonstory_refresh(C,P,f,h)
    return p
def instruction(C,run,P,F):
    p=check(C,run,P,F)
    assert C.NOW().isoformat()<p['expiresAt']
    return '''\nAUDITED NORMAL PRE-EXPORT CAPACITY HOLD: Use only this run's UNUSED ordinary35-minute repair. The initial95-minute attempt returned normally BLOCKED and remains consumed; never claim an interruption, reset its grant or reopen an older draft. Retain the same fresh-chat story, all source/audio/caption/timeline assets and immutable code. No new source or narration. The measured equivalent @remotion/media Video diagnostic renders108frames in26.13s,8.30renderedfps; it is a technical test, not the final reel or complete QA. Its critical626frame was actually opened by the live operator and preserves John's face/clear captions. Current production Video.tsx now uses that equivalent documented media engine; use ONLY scripts/render-v2-media.py for new test/preflight/full exports. Original renderer/history remains preserved.\nPreserve initial pre-render-budget/capacity-hold evidence in qa/history, then measure current capacity against the ACTUAL new repair phase start and its2100seconds. Do not reuse the initial deadline. Finish the723frame24.1s story with unchanged CRF20/veryfast1080x1920p30, music/dialogue/native clocks and design. Required full-render+all producer QA+120s handoff must fit; retain uncertainty and measured helper provenance. Use one render/browser/FFmpeg/ASR phase at a time, concurrency1, existing3GiB/250% limits and canonical350MiB cap/hard disk reserve. Do not rerun a heavy test if the already measured identical-code108frame test and bound helper measurements suffice for honest capacity admission.\nComplete genuine current-export final decode/black/silence/levels/ASR/native-source synchronization, browser1x/muted opening/caption geometry, source/style/pacing/caption-word clocks, exact metadata/cover and all actual opened image inspections. The original planned/source proof and technical preflight are historical aids only. Build truthful producer evidence/delivery for this new exact MP4, retaining all defects and limitations. Producer evidence manifests must distinguish current final inputs from immutable historical preflight snapshots. No fake listening or QA, review waiver, upload, new topic or resource exception. Return READY_FOR_REVIEW only after all actual producer QA; canonical independent review follows.\n'''
def verify_completed(C,run,F):check(C,run,C.WORK/PROJECT,F)
