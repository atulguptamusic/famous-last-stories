from pathlib import Path
import subprocess,json,numpy as np,wave
r=Path(__file__).resolve().parents[1];sr=48000;p=json.loads((r/'research/final-edit-plan.json').read_text());n=round(p['durationSeconds']*sr);mix=np.zeros((n,2),np.float32);events=[]
sources={s['key']:r/s['file'] for s in json.loads((r/'research/sources.json').read_text())['sources']}
def pcm(file,start=0,duration=None,target=-17):
 args=['ffmpeg','-v','error','-threads','1','-ss',str(start),'-i',str(file)]
 if duration is not None:args+=['-t',str(duration)]
 args+=['-vn','-af',f'loudnorm=I={target}:TP=-3:LRA=9','-ac','2','-ar',str(sr),'-f','f32le','-'];return np.frombuffer(subprocess.check_output(args),np.float32).reshape(-1,2).copy()
def add(q,offset,label,fade=.012):
 a=round(offset*sr);length=min(len(q),n-a);q=q[:length].copy();f=min(round(fade*sr),length//2)
 if f:q[:f]*=np.linspace(0,1,f)[:,None];q[-f:]*=np.linspace(1,0,f)[:,None]
 mix[a:a+length]+=q;events.append(dict(label=label,start=offset,end=offset+length/sr))
speech=[]
for i,off in enumerate(p['narrationOffsetsSeconds']):
 w=json.loads((r/f'public/audio/intro-{i}-alignment.json').read_text())['words'];speech.append((off+w[0]['startMs']/1000,off+w[-1]['endMs']/1000+.06))
# Only the instrumental lead-in; do not introduce competing lyric words.
for spec in p['musicBeds']:
 bed=pcm(sources[spec['sourceKey']],spec['sourceStart'],spec['duration']);fade=round(.10*sr)
 start,end=spec['window'];length=round((end-start)*sr);q=bed.copy()
 while len(q)<length:
  q[-fade:]*=np.linspace(1,0,fade)[:,None];z=bed.copy();z[:fade]*=np.linspace(0,1,fade)[:,None];q[-fade:]+=z[:fade];q=np.concatenate([q,z[fade:]])
 q=q[:length];t=start+np.arange(length)/sr;g=np.full(length,.38)
 for a,b in speech:
  influence=np.clip(np.minimum((t-a+.08)/.08,(b+.14-t)/.14),0,1);g*=1-.32*influence
 add(q*g[:,None],start,spec['label'],.04)
for d in p['native']:add(pcm(sources[d['sourceKey']],d['sourceStart'],d['duration']),d['start'],d['label'],.010)
for i,off in enumerate(p['narrationOffsetsSeconds']):
 end=json.loads((r/f'public/audio/intro-{i}-alignment.json').read_text())['words'][-1]['endMs']/1000+.07
 add(pcm(r/f'public/audio/intro-{i}.mp3',duration=end),off,'Stock Andrew narration',.008)
mix[-round(.08*sr):]*=np.linspace(1,0,round(.08*sr))[:,None];mix*=min(1,.96/float(np.max(abs(mix))))
with wave.open(str(r/'qa/premaster.wav'),'wb')as f:f.setnchannels(2);f.setsampwidth(2);f.setframerate(sr);f.writeframes((mix*32767).astype('<i2').tobytes())
z=subprocess.run(['ffmpeg','-hide_banner','-i',str(r/'qa/premaster.wav'),'-af','loudnorm=I=-16:TP=-2:LRA=9:print_format=json','-f','null','-'],capture_output=True,check=True).stderr.decode();m=json.loads(z[z.rfind('{'):]);af=f"loudnorm=I=-16:TP=-2:LRA=9:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,atrim=duration={p['durationSeconds']},asetpts=N/SR/TB"
subprocess.run(['ffmpeg','-v','error','-y','-i',str(r/'qa/premaster.wav'),'-af',af,'-ar',str(sr),'-ac','2','-c:a','aac','-b:a','256k',str(r/'public/audio/final-mix.m4a')],check=True)
(r/'qa/audio-plan.json').write_text(json.dumps(dict(events=events,speechWindows=speech,musicFromOpening=True,musicUnderNarration=True,noNarrationOverNativeWindows=True,lyricWordsMaximum=p['sungWordsMaximum'],originalQuoteWords=p['nativeSpokenQuoteWordCount'],stockVoice='Microsoft Andrew Multilingual',normalization=m),indent=2));print('Audio mixed')
