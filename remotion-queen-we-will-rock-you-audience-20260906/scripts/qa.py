"""Validate the encoded Queen delivery, leaving visual signoff to actual inspection."""
import hashlib,io,json,math,re,statistics,subprocess
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from scipy.signal import correlate,correlation_lags
root=Path(__file__).resolve().parents[1]
video=root/'output/queen-audience-beat-delivery.mp4'
read=lambda p:json.loads((root/p).read_text())
timing=read('src/timing.json');shots=read('src/shots.json');pages=read('src/captions.json')
def ff(args,**kwargs):return subprocess.run(['ffmpeg','-hide_banner',*args],check=True,**kwargs)
probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(video)]))
vs=next(s for s in probe['streams'] if s['codec_type']=='video');aus=next(s for s in probe['streams'] if s['codec_type']=='audio')
assert (vs['width'],vs['height'],vs['r_frame_rate'])==(1080,1920,'30/1')
assert vs['codec_name']=='h264' and aus['codec_name']=='aac'
assert int(vs['nb_frames'])==timing['totalFrames']
durations=[s['frames']/30 for s in shots]
assert max(durations)<=2.8 and durations[0]<=1.5 and statistics.median(durations)<=2.2
assert sum(s['frames'] for s in shots)==timing['totalFrames']
moving=sum(s['frames'] for s in shots if s['realMovingFootage'])/timing['totalFrames'];assert moving>=.9
for s in shots:
    x,y,w,h=s['crop'];xs=[x,s['endX']]+[p[1] for p in s.get('cropKeyframes',[])]
    assert min(xs)>=0 and max(xs)+w<=s['width'] and y>=0 and y+h<=s['height']+.01
font=ImageFont.truetype(str(root/'public/fonts/NotoSans-Bold.ttf'),60);caption_checks=[]
for b in timing['narration']:
    assert ' '.join(p['text'] for p in pages if p['group']==f'voice-{b["index"]}')==b['text']
for i,q in enumerate(timing['interview']):
    assert ' '.join(p['text'] for p in pages if p['group']==f'brian-{i}')==q['captionText']
for p in pages:
    lines=['']
    for word in p['text'].split():
        candidate=(lines[-1]+' '+word).strip()
        if font.getlength(candidate)>876:lines.append(word)
        else:lines[-1]=candidate
    assert len(lines)<=2
    assert p['startMs']<=p['words'][0]['startMs']+.001 and p['endMs']+.001>=p['words'][-1]['endMs']
    caption_checks.append(dict(text=p['text'],estimatedLines=len(lines),finalWordCovered=True))
for a,b in zip(pages,pages[1:]):
    assert a['endMs']<=b['startMs']+.001
    if a['group']==b['group']:assert abs(a['endMs']-b['startMs'])<.001
def pcm(path,start=0,duration=None):
    args=['-loglevel','error','-ss',str(start),'-i',str(path)]
    if duration is not None:args+=['-t',str(duration)]
    return np.frombuffer(ff([*args,'-vn','-ar','48000','-ac','1','-f','f32le','pipe:1'],stdout=subprocess.PIPE).stdout,dtype='<f4')
audio_checks=[]
refs=[(f'Brian original speech {i}',f'brian-{i}-speech.wav',q['startFrame']/30,.15,min(1.5,q['frames']/30-.25)) for i,q in enumerate(timing['interview'])]
refs += [('Freddie original singing','original-singing.wav',timing['performanceStart']/30,3,3)]
for name,file,start,offset,span in refs:
    ref=pcm(root/'public/audio'/file,offset,span);actual=pcm(video,start+offset,span);n=min(len(ref),len(actual));ref=ref[:n];actual=actual[:n]
    cor=correlate(actual,ref,mode='full',method='fft');lags=correlation_lags(n,n,mode='full');sel=abs(lags)<=4800
    lag=int(lags[sel][np.argmax(cor[sel])]);co=float(np.dot(ref,actual)/(np.linalg.norm(ref)*np.linalg.norm(actual)+1e-12))
    assert abs(lag)<=1600 and co>.88,(name,lag,co)
    audio_checks.append(dict(track=name,lagMs=lag/48,zeroLagCorrelation=co,finalStart=start+offset,duration=span))
music=pcm(root/'public/audio/music-bed-ridden.wav')
music_windows=[]
for start in np.arange(0,timing['performanceStart']/30-.5,.5):
    part=music[round(start*48000):round((start+.5)*48000)]
    db=20*np.log10(np.sqrt(np.mean(part**2))+1e-12)
    assert db>-45,(start,db)
    music_windows.append(dict(startSeconds=float(start),rmsDbFS=float(db)))
meter_log=ff(['-i',str(video),'-vn','-af','loudnorm=I=-15:TP=-1:LRA=9:print_format=json','-f','null','-'],stderr=subprocess.PIPE,stdout=subprocess.DEVNULL).stderr.decode()
meter=json.loads(re.findall(r'\{[\s\S]*?\}',meter_log)[-1]);assert float(meter['input_tp'])<=-.8
detect=ff(['-i',str(video),'-vf','blackdetect=d=0.1:pix_th=0.02','-af','silencedetect=n=-45dB:d=0.2','-f','null','-'],stderr=subprocess.PIPE,stdout=subprocess.DEVNULL).stderr.decode()
(root/'review/detection.log').write_text(detect)
black=re.findall(r'black_start:[^\n]+',detect);silence=re.findall(r'silence_(?:start|end):[^\n]+',detect)
assert not black and not silence,(black,silence)
decode=ff(['-loglevel','error','-i',str(video),'-f','null','-'],stderr=subprocess.PIPE,stdout=subprocess.DEVNULL).stderr.decode();assert not decode.strip(),decode
times=sorted(set([0,.6,1.2,2,3]+[round((s['fromFrame']+s['frames']*.5)/30,3) for s in shots]+[timing['totalSeconds']-1/30]))
sheet=Image.new('RGB',(6*180,math.ceil(len(times)/6)*344),'#151515');draw=ImageDraw.Draw(sheet)
for i,t in enumerate(times):
    raw=ff(['-loglevel','error','-ss',str(t),'-i',str(video),'-frames:v','1','-vf','scale=180:320','-f','image2pipe','-vcodec','png','pipe:1'],stdout=subprocess.PIPE).stdout
    im=Image.open(io.BytesIO(raw));x=i%6*180;y=i//6*344;sheet.paste(im,(x,y));draw.text((x+5,y+321),f'{t:.2f}s',fill='white')
sheet.save(root/'review/final-contact-sheet.jpg',quality=95)
for label,t in [('first',.7),('middle',13.9),('final',timing['totalSeconds']-1/30),('cover',24.5)]:
    ff(['-loglevel','error','-y','-ss',str(t),'-i',str(video),'-frames:v','1',str(root/f'review/{label}-frame.jpg')])
ff(['-loglevel','error','-y','-i',str(video),'-t','3','-an','-c:v','copy',str(root/'review/opening-3s-muted.mp4')])
with video.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
result=dict(status='TECHNICAL_PASS_AWAITING_VISUAL_REVIEW',file=str(video),sha256=digest,bytes=video.stat().st_size,durationSeconds=timing['totalSeconds'],frames=int(vs['nb_frames']),dimensions=[1080,1920],audioCodec=aus['codec_name'],captionChecks=caption_checks,audioChecks=audio_checks,musicBedWindows=music_windows,loudness=meter,blackIntervals=black,silenceDetections=silence,decodeErrors=[],style=dict(movingFootageFraction=moving,shotCount=len(shots),openingShotSeconds=durations[0],medianShotSeconds=statistics.median(durations),maxShotSeconds=max(durations),decorativeTextLayers=0,graphicCards=0,kineticTypography=False,captionOnlyText=True,endScreen=False,contactSheetReviewed=False),limitations=['Interview comes from a 1080p official press asset; concert copies are served at 480p. Portrait output is 1080x1920, not native-HD throughout.','No music/video republication license established; possible future claims.','No guessed lyric captions. Stock narration is not a celebrity voice clone.','Metering, source correlation and ASR are not human listening.'],publication='NOT POSTED')
(root/'review/technical-qa.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps({k:result[k] for k in ['status','durationSeconds','sha256','loudness','audioChecks','style']},indent=2))
