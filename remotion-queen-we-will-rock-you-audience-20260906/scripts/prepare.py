"""Prepare lightweight source trims and a source-synchronized music/dialogue mix."""
import io,json,math,subprocess
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from PIL import Image,ImageDraw
root=Path(__file__).resolve().parents[1]
timing=json.loads((root/'src/timing.json').read_text())
shots=json.loads((root/'src/shots.json').read_text())
def ff(args,**kwargs):return subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y',*args],check=True,**kwargs)
folder=root/'public/render-clips';folder.mkdir(exist_ok=True)
def prepare(item):
    index,s=item;target=folder/f'shot-{index:02}.mp4'
    ff(['-ss',str(s['sourceIn']),'-i',str(root/'public'/s['file']),'-t',str(s['frames']/30+.07),'-an',
        '-vf','fps=30,setsar=1','-c:v','libx264','-preset','fast','-crf','15','-g','15','-pix_fmt','yuv420p','-threads','2',
        '-movflags','+faststart',str(target)])
    s['renderFile']=str(target.relative_to(root/'public'))
    return index
with ThreadPoolExecutor(max_workers=2) as pool:
    for index in pool.map(prepare,enumerate(shots)):print('Prepared shot',index,flush=True)
(root/'src/shots.json').write_text(json.dumps(shots,indent=2)+'\n')
rate=48000;total=timing['totalFrames']*1600;mix=np.zeros((total,2),np.float32)
def decode(file,offset=0,duration=None,filters=None):
    args=['-ss',str(offset),'-i',str(root/'public'/file)]
    if duration is not None:args+=['-t',str(duration)]
    if filters:args+=['-af',filters]
    raw=ff([*args,'-vn','-ar','48000','-ac','2','-f','f32le','pipe:1'],stdout=subprocess.PIPE).stdout
    return np.frombuffer(raw,dtype='<f4').reshape(-1,2).copy()
def exact(pcm,n):return np.pad(pcm,((0,max(0,n-len(pcm))),(0,0)))[:n]
def save(name,pcm):ff(['-f','f32le','-ar','48000','-ac','2','-i','pipe:0','-c:a','pcm_s24le',str(root/'public/audio'/name)],input=pcm.astype('<f4').tobytes())
bed=timing['musicBed'];music=decode(bed['file'],bed['sourceIn'],bed['seconds'],'loudnorm=I=-16:TP=-1.8:LRA=8')
# A short equal-power seam preserves continuous percussion without a hard audio click.
fade=round(.05*rate);head=music[:fade].copy();tail=music[-fade:].copy()
joined=music.copy()
while len(joined)<bed['endFrame']*1600:
    weights=np.linspace(0,1,fade)[:,None]
    seam=joined[-fade:]*(1-weights)+head*weights
    joined=np.concatenate([joined[:-fade],seam,music[fade:]])
n=bed['endFrame']*1600;music=joined[:n];t=np.arange(n)/rate;end=n/rate
q0=timing['quoteStart']/30;q1=timing['handoffStart']/30
gain=np.interp(t,[0,.025,4.55,4.75,5.8,6.0,q0-.08,q0,q1-.04,q1+.08,end-.05,end],
               [.34,.40,.40,.68,.68,.40,.40,.22,.22,.40,.40,0])
music*=gain[:,None];mix[:n]+=music;save('music-bed-ridden.wav',music)
audit=[]
for b in timing['narration']:
    pcm=decode(b['file']);n=min(len(pcm),b['frames']*1600);start=b['startFrame']*1600
    mix[start:start+n]+=pcm[:n];audit.append(dict(type='stock narration',index=b['index'],startSample=start,samples=n))
for i,q in enumerate(timing['interview']):
    n=q['frames']*1600;duration=n/rate
    pcm=exact(decode(q['file'],q['sourceIn'],duration,'highpass=f=65,loudnorm=I=-15:TP=-1.5:LRA=6'),n)
    times=np.arange(n)/rate;pcm*=np.minimum(1,times/.006)[:,None]*np.minimum(1,(duration-times)/.025)[:,None]
    start=q['startFrame']*1600;mix[start:start+n]+=pcm;save(f'brian-{i}-speech.wav',pcm)
    audit.append(dict(type='Brian genuine original speech',sourceIn=q['sourceIn'],startSample=start,samples=n,speed=1))
p=timing['performance'];n=p['frames']*1600;duration=n/rate
pcm=exact(decode(p['file'],p['sourceIn'],duration,'loudnorm=I=-14.6:TP=-1.5:LRA=8'),n)
times=np.arange(n)/rate;pcm*=np.minimum(1,times/.008)[:,None]*np.minimum(1,(duration-times)/.14)[:,None]
start=p['startFrame']*1600;mix[start:start+n]+=pcm;save('original-singing.wav',pcm)
audit.append(dict(type='Freddie original singing; same source and timeline as picture',sourceIn=p['sourceIn'],startSample=start,samples=n,speed=1))
ff(['-f','f32le','-ar','48000','-ac','2','-i','pipe:0','-af','alimiter=limit=.89:level=0:latency=1',
    '-c:a','aac','-b:a','256k','-t',str(timing['totalSeconds']),str(root/'public/audio/final-mix.m4a')],input=mix.astype('<f4').tobytes())
(root/'review/audio-assembly.json').write_text(json.dumps(dict(sampleRate=rate,tracks=audit,
    musicBedGainUnderNarration=.4,musicBedGainUnderBrian=.22,naturalBeatGain=.68,
    note='Continuous original song percussion under narration, ducked under authentic interview, full original singing at the end. No pitch changes.'),indent=2)+'\n')
# Source-crop review uses exactly the geometry that the Remotion Shot component uses.
sheet=Image.new('RGB',(6*180,math.ceil(len(shots)/6)*344),'#141414');draw=ImageDraw.Draw(sheet)
for i,s in enumerate(shots):
    moment=s['frames']/60
    raw=ff(['-ss',str(moment),'-i',str(root/'public'/s['renderFile']),'-frames:v','1','-f','image2pipe','-vcodec','png','pipe:1'],stdout=subprocess.PIPE).stdout
    im=Image.open(io.BytesIO(raw));x,y,w,h=s['crop']
    points=s.get('cropKeyframes',[[0,x],[s['frames']-1,s['endX']]])
    x=float(np.interp(moment*30,[p[0] for p in points],[p[1] for p in points]))
    im=im.crop((round(x),round(y),round(x+w),round(y+h))).resize((180,320),Image.Resampling.LANCZOS)
    at=(i%6*180,i//6*344);sheet.paste(im,at);draw.text((at[0]+4,at[1]+322),f'{i}: {s["fromFrame"]/30:.1f}s',fill='white')
sheet.save(root/'review/crop-review.jpg',quality=95)
print('Source trims, aligned audio mix, and crop review prepared.',flush=True)
