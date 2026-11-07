"""Exact caption-only correction using the original repair's unspent time.

Existing producer service only. Genuine first failed review and all original
attempts remain history. Its unused second review remains independent.
"""
from contextlib import ExitStack
from datetime import datetime,timedelta
from pathlib import Path
import math,os,re

RID='20261020T201437Z';NAME='remotion-auto-beatles-paul-other-grandfather-'+RID
HELD='bce10831ac26721f7d8576bafc64047360160a315814471f09d3ee47e154a39b'
LABEL='caption-word-correction';RESULT=LABEL+'-result.json';FIELD='captionWordCorrection'
def paths(C):return C.ROOT/'state/grandfather-caption-word-20261021',C.ROOT/'runs'/RID,C.WORK/NAME
def exclusive(C,path,value):
    assert not path.exists()and not path.is_symlink(),'Caption correction record already exists'
    C.write(path,value);os.chmod(path,0o600)
def deadline(scope):return datetime.fromisoformat(scope['operatorScopeStartedAt'])+timedelta(seconds=scope['unspentOriginalRepairSeconds'])
def fixed(C,P):
    result={}
    for base in('src','research','public'):
        for p in sorted((P/base).rglob('*')):
            if p.is_file()and p.relative_to(P).as_posix()not in('src/captions.json','src/caption-pages.json'):
                assert p==p.resolve()and p.stat().st_nlink==1
                result[str(p)]=C.sha(p)
    for name in('package.json','package-lock.json','tsconfig.json','scripts/render.py','scripts/render-v2-media.py'):
        result[str(P/name)]=C.sha(P/name)
    return result
def history(C,F):return {str(F/n):C.sha(F/n)for n in('producer-result.json','producer.log','producer-prompt.md','repair-result.json','repair.log','reviewer-result.json','reviewer.log','reviewer-prompt.md')}
def prepare(C):
    S,F,P=paths(C)
    with ExitStack()as stack:
        for n in('producer','publisher','archive','maintenance'):assert stack.enter_context(C.lock(n)),'Existing '+n+' is busy'
        run,project,folder=C._unpublished_repair_run(RID);assert project==P and folder==F
        assert run.get('producerPhaseActive')is False and run['productionAttempt']==run['repairAttempts']==1
        assert run['preExportFirstReview']['outcome']=='HELD'and not run.get(FIELD)
        review=C.read(F/'reviewer-result.json');assert review['status']=='BLOCKED'and len(review['unresolvedIssues'])==1 and 'startMs=endMs=3606.666667'in review['unresolvedIssues'][0]
        assert C.sha(P/'output/reel.mp4')==review['videoSha256']==HELD
        assert not(F/RESULT).exists()and not(F/('reviewer-'+LABEL+'-result.json')).exists()
        scope=C.read(S/'scope-budget.json');prior=C.read(C.ROOT/'state/grandfather-first-review-reconciliation-20261021/before-run.json')
        used=math.ceil((datetime.fromisoformat(prior['updatedAt'])-datetime.fromisoformat(prior['producerPhase']['phaseStartedAt'])).total_seconds())
        assert used==scope['elapsedOriginalRepairSeconds']==520 and used+scope['unspentOriginalRepairSeconds']==2100
        assert C.NOW()<deadline(scope)-timedelta(seconds=600),'Insufficient bounded correction remainder'
        align=C.read(S/'alignment-probe-lexical.json');assert align['methodIsForcedAlignment']is True
        samples=[]
        for row in align['results']:
            w=next(w for w in row['words']if w['word'].strip().lower()=="that's")
            shift=2.966666666666667 if row['startSeconds']in(67,2.966666666666667)else 0
            samples.append((w['start']+shift,w['end']+shift))
        assert len(samples)==9 and all(3.44<a<3.51 and 3.64<b<3.67 for a,b in samples),'Actual source/mix forced alignment disagrees'
        C._require_production_disk(C.settings(),P)
        req=dict(schemaVersion=1,runId=RID,kind='exact_caption_word_timing_correction',exactUserInstruction='Release man',
            requestedAt=C.NOW().isoformat(),originalRun=run,originalRunSha256=C.sha(F/'run.json'),
            scopeBudget=scope,scopeBudgetSha256=C.sha(S/'scope-budget.json'),hardDeadlineUtc=deadline(scope).isoformat(),
            fixedInputsSha256=fixed(C,P),historicalRecordsSha256=history(C,F),
            originalCaptions=C.read(P/'src/captions.json'),originalPages=C.read(P/'src/caption-pages.json'),
            allowedCorrection=dict(pageId='p01',wordIndex=3,word="that's",startMs=3486.666666666667,endMs=3646.666666666667,
                adjacentWordIndex=4,adjacentWord='my',adjacentStartMs=3646.666666666667),
            alignmentEvidence={str(S/n):C.sha(S/n)for n in('alignment-probe.json','alignment-probe-lexical.json')},
            heldVideoSha256=HELD,heldVideoPreservePath=str(P/'qa/history/caption-word-held-20261021/output/reel.mp4'),
            helperSha256=C.sha(Path(__file__)),newProductionAttempts=0,newRepairAttempts=0,newGrantSeconds=0,
            normalReturn=True,interruptionClaimed=False,secondReviewSeconds=1200,publicationAuthorized=False,qualityExceptionUsed=False)
        exclusive(C,S/'request.json',req);run['captionWordCorrectionRequested']=True;C.put(run)
        return dict(status='EXACT_CAPTION_CORRECTION_QUEUED',deadline=req['hardDeadlineUtc'],remainingSeconds=(deadline(scope)-C.NOW()).total_seconds())
def request(C):
    S,_,_=paths(C);p=S/'request.json';C._owned_request_bytes(p,S,4*1024**2,'Exact caption correction request')
    assert p.stat().st_mode&0o777==0o600
    r=C.read(p);assert r['runId']==RID and r['exactUserInstruction']=='Release man'and r['helperSha256']==C.sha(Path(__file__))
    assert r['newProductionAttempts']==r['newRepairAttempts']==r['newGrantSeconds']==0 and r['qualityExceptionUsed']is False and r['publicationAuthorized']is False
    assert r['hardDeadlineUtc']==deadline(r['scopeBudget']).isoformat()and r['secondReviewSeconds']==1200
    return r,C.sha(p)
def pending_project(C,records):
    S,_,P=paths(C)
    if not(S/'request.json').exists():return None
    run=next((r for r in records if r['id']==RID),None)
    if run and run.get(FIELD):return None
    req,_=request(C);assert C.NOW()<deadline(req['scopeBudget'])
    assert run and run['status']=='BLOCKED'and run.get('captionWordCorrectionRequested')is True
    return P
def verify_correction(C,r,P):
    assert all(Path(f).is_file()and C.sha(f)==h for f,h in r['fixedInputsSha256'].items()),'Caption correction changed frozen story/audio/source/render inputs'
    pages=C.read(P/'src/caption-pages.json');caps=C.read(P/'src/captions.json');old=r['originalPages'];flat=r['originalCaptions'];target=r['allowedCorrection']
    expected=__import__('copy').deepcopy(old);pg=next(p for p in expected if p['id']=='p01')
    assert pg['words'][3]['text'].strip().lower()=="that's"and pg['words'][4]['text'].strip().lower()=='my'
    pg['words'][3].update(startMs=target['startMs'],endMs=target['endMs']);pg['words'][4]['startMs']=target['adjacentStartMs']
    assert pages==expected,'Caption page changes exceed the two permitted word clocks'
    expectedFlat=__import__('copy').deepcopy(flat)
    for w in expectedFlat:
        if abs(w['startMs']-3606.6666666666692)<.001:
            if w['text'].strip().lower()=="that's":w.update(startMs=target['startMs'],endMs=target['endMs'])
            elif w['text'].strip().lower()=='my':w['startMs']=target['adjacentStartMs']
    assert caps==expectedFlat,'Flat caption changes exceed the permitted clocks'
    assert all(w['endMs']>w['startMs']for p in pages for w in p['words']),'A zero-duration caption remains'
    assert C.sha(Path(r['heldVideoPreservePath']))==HELD,'Original held export was not preserved'
def consume_locked(C,c):
    S,F,P=paths(C)
    if not(S/'request.json').exists():return None
    run=C.read(F/'run.json')
    if run.get(FIELD):return None
    with ExitStack()as stack:
        for n in('publisher','archive','maintenance'):assert stack.enter_context(C.lock(n)),'Existing '+n+' is busy'
        req,digest=request(C);assert run.get('captionWordCorrectionRequested')is True and run['status']=='BLOCKED'
        assert history(C,F)==req['historicalRecordsSha256']and fixed(C,P)==req['fixedInputsSha256']
        assert all(C.sha(f)==h for f,h in req['alignmentEvidence'].items())
        assert C.sha(P/'output/reel.mp4')==HELD
        assert re.fullmatch(r'[a-f0-9]{32}',os.environ.get('INVOCATION_ID','')),'Canonical producer service required'
        C._require_production_disk(c,P)
        seconds=math.floor((deadline(req['scopeBudget'])-C.NOW()).total_seconds());assert 600<seconds<=1580
        marker=dict(requestSha256=digest,reservedAt=C.NOW().isoformat(),workerSeconds=seconds,
            originalRepairGrantSeconds=2100,originalRepairElapsedSeconds=520,scopeHardDeadlineUtc=req['hardDeadlineUtc'],
            secondReviewSeconds=1200,newProductionAttempts=0,newRepairAttempts=0,newGrantSeconds=0)
        exclusive(C,S/'reservation.json',marker)
        run.update(status='PRODUCING',captionWordCorrectionRequested=False,captionWordCorrection=marker);C.put(run)
    prompt=(C.ROOT/'production/worker-prompt.md').read_text()+'''\nEXACT POST-REVIEW CAPTION CORRECTION ON THE SAME FRESH REEL. User: Release man. This spends ONLY the measured unspent remainder of original35-minute repair; original normal return and first actual BLOCKED review remain historical. Root diagnostic/setup wallclock since00:23:34.703736UTC has ALREADY reduced your available time. Hard scope deadline00:49:54.703736UTC; never reset/extend it or any original allocation. No new story/source/narration/audio/design/footage or upload. The ONLY permitted production input changes are p01 word3 that's startMs=3486.666666666667/endMs=3646.666666666667 and adjacent word4 my startMs=3646.666666666667 in both src/caption-pages.json and src/captions.json; retain my end and every other field/word unchanged. These times are supported by actual mixed/source lexical forced alignment; verify the evidence independently. Punctuation-bearing attention alignment assigns time to comma tokens and collapses the contraction. Punctuation-free lexical DTW at widths3/5/7 across complete opening, isolated actual mix and original source gives target start3.4467–3.4867/end3.6467–3.66. Choose the fixed target above to meet the existing preceding one's end and avoid overlap with my; disclose uncertainty and that forced alignment uses the already verified transcript, NOT fresh unprompted recognition. Keep all nine actual comparisons and prior zero-length failures.\nBefore changing current files, preserve every replaced producer report/image/export and its hash under qa/history/caption-word-held-20261021, using moves/copies without hardlinks, NOT a duplicate of all historical preflights. Preserve failed output/reel.mp4 at the exact supplied heldVideoPreservePath; keep original first review records in the run folder unchanged. Read pinned Remotion captions skill; source/style/design fixed. Use the existing fast scripts/render-v2-media.py, actual prior73.72second723frame full render and current measured QA helpers to make a fresh honest budget including120second handoff, against YOUR actual shorter remaining deadline. Sequential heavy phases, concurrency1,3GiB,250%CPU, canonical350MiB cap and2097152000byte hard reserve remain. All metadata/story stays fixed.\nVerify the changed highlight in a real-media frame probe, including frames103/104/105/107/109/110/111: that's must be visibly gold through105..109 and my begins110, with no simultaneous active words. Then export the complete723frame24.1s reel and perform ALL genuine current-export producer QA: full decode, AAC identity including against the held export, unchanged native waveform clocks, full stock/native ASR and caption-word timing, full1x/muted opening browser/caption geometry, source/pacing/style/copy/cover and actually opened required images/boundary pairs/source comparisons. Adapt QA/finalization helpers ONLY as required to account for the strictly corrected clocks and new final hashes; do not run old verify-final-caption-clocks.py unchanged because it incorrectly accepted zero-duration words. Reject nonpositive caption intervals, retain existing source/provider evidence for all other words and add explicit actual forced alignment/real rendered highlight evidence for these two clocks. Historical observations are not new-export approvals. Existing current helper timings: decode5.45s,native-sync.76s,browser28.56s,full5-jobASR32.27s,image extraction31.05s; original full repair including render/QA actually returned within520s. Include honest visual inspection/finalization uncertainty and ALL required checks. Do not regenerate source or stock audio. No perceptual listening claim, review/gate fabrication, upload, deadline reset or added attempt. Independent second review is coordinator-owned after genuine READY_FOR_REVIEW.\n'''+__import__('json').dumps(dict(runId=RID,projectPath=str(P),requestPath=str(S/'request.json'),requestSha256=digest,alignmentEvidence=req['alignmentEvidence'],heldVideoPreservePath=req['heldVideoPreservePath'],workerSeconds=seconds,scopeHardDeadlineUtc=req['hardDeadlineUtc']),indent=2)
    try:
        result=C.worker(prompt,F/RESULT,F/(LABEL+'.log'),c['model'],c['reasoningEffort'],seconds/60,C.ROOT/'production/worker-output.schema.json')
        C._adopt_producer_phase(run);marker.update(workerReturnedAt=C.NOW().isoformat())
        assert result['status']=='READY_FOR_REVIEW'and result['projectPath']==str(P),'Exact caption correction did not complete'
        assert history(C,F)==req['historicalRecordsSha256'];verify_correction(C,req,P)
        d=C.read(P/'delivery.json');marker['videoSha256']=d['sha256'];run.update(status='REVIEWING',videoSha256=d['sha256']);C.put(run)
        C.review_project(run,c,review_label=LABEL);C._adopt_producer_phase(run)
        marker.update(finishedAt=C.NOW().isoformat(),outcome='READY');run.update(status='READY',readyAt=C.NOW().isoformat());run.pop('failure',None)
    except Exception as error:
        C._adopt_producer_phase(run);marker.update(finishedAt=C.NOW().isoformat(),outcome='HELD');run.update(status='BLOCKED',failure='Caption correction held: '+C.failure_text(error))
    C.put(run);return run
def active(C,run,phase,now,c):
    try:
        m=run[FIELD];p=run['producerPhase'];start=datetime.fromisoformat(p['phaseStartedAt'])
        if run['id']!=RID or run.get('producerPhaseActive')is not True or p!=phase or m.get('finishedAt'):return False
        if p['phase']=='caption_word_correction_worker':return p['workerGrantSeconds']==m['workerSeconds']and start<=now<datetime.fromisoformat(m['scopeHardDeadlineUtc'])
        return(p['phase']=='independent_review'and p['workerGrantSeconds']==m['secondReviewSeconds']==1200
            and datetime.fromisoformat(m['workerReturnedAt'])<=start<=now<start+timedelta(seconds=1200))
    except(KeyError,TypeError,ValueError):return False
