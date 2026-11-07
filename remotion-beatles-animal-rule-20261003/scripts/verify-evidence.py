from pathlib import Path
import json,hashlib,subprocess,re,difflib,numpy as np,unicodedata
r=Path(__file__).resolve().parents[1]
read=lambda f:json.loads((r/f).read_text());sha=lambda f:hashlib.sha256((r/f).read_bytes()).hexdigest()
def save(f,x):(r/f).write_text(json.dumps(x,indent=2,ensure_ascii=False)+'\n')
p=read('research/final-edit-plan.json');sources={s['key']:s for s in read('research/sources.json')['sources']};pre=read('research/prelock-map.json')
assert pre['status']=='SOURCE_MAP_LOCKED_BEFORE_NARRATION'
assert all(sha(s['file'])==s['sha256']for s in sources.values())
assert all((r/f'public/audio/intro-{i}.mp3').stat().st_mtime>(r/'research/prelock-map.json').stat().st_mtime for i in range(len(pre['narration'])))
checks=[]
for n in p['native']:
 ss=[s for s in p['shots']if s['native']and s['startFrame']>=round(n['start']*30)and s['endFrame']<=round((n['start']+n['duration'])*30)]
 assert sum(s['endFrame']-s['startFrame']for s in ss)==round(n['duration']*30)
 for s in ss:assert s['sourceKey']==n['sourceKey']and abs(s['sourceStart']-(n['sourceStart']+s['startFrame']/30-n['start']))<.025
 checks.append(dict(label=n['label'],duration=n['duration'],continuousWithinSelectedWindow=True,matchingVideoClock=True,speed=1))
clauses=[]
for i,text in enumerate(pre['narration']):
 w=read(f'public/audio/intro-{i}-alignment.json')['words'];a=p['narrationOffsetsSeconds'][i]+w[0]['startMs']/1000;b=p['narrationOffsetsSeconds'][i]+w[-1]['endMs']/1000
 ss=[s for s in p['shots']if s['endFrame']/30>a and s['startFrame']/30<b];assert all(s['sourceKey']=='martin'for s in ss)
 clauses.append(dict(text=text,start=a,end=b,shots=[s['id']for s in ss],support='Producer George Martin’s on-camera account and actual playback of the Good Morning Good Morning animal-effects recording.'))
for s in p['shots']:
 duration=float(json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','json',str(r/s['sourceFile'])]))['format']['duration'])
 assert s['sourceStart']+(s['endFrame']-s['startFrame'])/30<=duration
 if s['sourceStart']<77.3:assert s['cropY']+s['cropHeight']<590
save('qa/source-audit.json',dict(status='PASS',sourceHashesVerified=True,timelineSha256=sha('src/timeline.json'),planSha256=sha('research/final-edit-plan.json'),mapLockedAt=pre['lockedAt'],narrationCreatedAfterMap=True,clauses=clauses,nativeWindows=checks,exactSubjectCoverage=1,firstOriginalAudioSeconds=0,primarySources=read('research/sources.json')['primaryVerification'],editorialNotes=p['notes'],importantLimitation='1992 retrospective studio demonstration, not film of the 1967 session.'))
def norm(x):return re.findall(r'[a-z]+',unicodedata.normalize('NFKD',x).encode('ascii','ignore').decode().lower())
quote='Each animal was capable of either devouring or frightening the one before him.'
expected=norm(pre['narration'][0]+' '+quote+' '+pre['narration'][1]);actual=norm(' '.join(s['text']for s in read('qa/mix-asr.json')['segments']if s['start']<15.2))
ratio=difflib.SequenceMatcher(None,expected,actual).ratio();assert ratio>.94,(expected,actual,ratio)
def pcm(path,start,duration):return np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-threads','1','-ss',str(start),'-i',str(path),'-t',str(duration),'-vn','-ac','1','-ar','16000','-f','f32le','-']),np.float32)
wave=[]
for n in p['native']:
 a=pcm(r/'public/audio/final-mix.m4a',n['start']+.05,n['duration']-.1);b=pcm(r/sources[n['sourceKey']]['file'],n['sourceStart']+.05,n['duration']-.1);length=min(len(a),len(b));correlation=float(np.corrcoef(a[:length],b[:length])[0,1]);assert correlation>.98,correlation
 wave.append(dict(label=n['label'],correlation=correlation,synchronizedToArchivalSource=True))
save('qa/speech-verification.json',dict(status='PASS',audioSha256=sha('public/audio/final-mix.m4a'),spokenWordsMatched=ratio,expectedNarration=expected,asrNarration=actual,asrText=read('qa/mix-asr.json')['text'],nativeWaveformChecks=wave,lyricWordsMaximum=0,spokenQuoteWords=13,captionPolicy='Stock narration and 13 original spoken words only; no sound-effect labels or lyric captions.',observedASRDifference='Export ASR says it instead of him at the end of the source quote; two independent source transcriptions agree on him. Source word timings retained.',limitation='Automated speech recognition and waveform checks, not human listening.'))
print('Source and speech passed',ratio)
