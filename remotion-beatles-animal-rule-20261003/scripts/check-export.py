from pathlib import Path
import subprocess,json,hashlib,statistics,re
from PIL import Image,ImageDraw
r=Path(__file__).resolve().parents[1];file=r/'output/beatles-animal-rule.mp4';plan=json.loads((r/'research/final-edit-plan.json').read_text());duration=plan['durationSeconds'];frames=plan['durationFrames']
def run(args):return subprocess.run(args,check=True,capture_output=True)
probe=json.loads(run(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(file)]).stdout)
(r/'qa/final-probe.json').write_text(json.dumps(probe,indent=2))
v=next(s for s in probe['streams'] if s['codec_type']=='video');a=next(s for s in probe['streams'] if s['codec_type']=='audio')
assert (v['width'],v['height'],v['codec_name'],v['r_frame_rate'])==(1080,1920,'h264','30/1')
assert a['codec_name']=='aac' and a['sample_rate']=='48000' and a['channels']==2
assert abs(float(probe['format']['duration'])-duration)<.05
scan=run(['ffmpeg','-hide_banner','-i',str(file),'-vf','blackdetect=d=0.12:pix_th=0.04','-af','silencedetect=n=-48dB:d=0.20,loudnorm=I=-16:TP=-2:LRA=9:print_format=json','-f','null','-']).stderr.decode()
(r/'qa/decode-and-loudness.log').write_text(scan)
audio=json.loads(scan[scan.rfind('{'):]);blacks=re.findall(r'black_start:[^\n]+',scan);silence=re.findall(r'silence_(?:start|end):[^\n]+',scan)
assert not blacks,blacks
assert not silence,silence
assert -17.2<float(audio['input_i'])<-14.8,audio
assert float(audio['input_tp'])<=-1.0,audio
def packets(path):
    z=json.loads(run(['ffprobe','-v','error','-select_streams','a:0','-show_packets','-show_data_hash','sha256','-show_entries','packet=data_hash','-of','json',str(path)]).stdout)
    return [q['data_hash'] for q in z['packets']]
assert packets(file)==packets(r/'public/audio/final-mix.m4a'),'Delivery mix differs'
shots=json.loads((r/'src/timeline.json').read_text());last=0
for s in shots:
    assert s['startFrame']==last;last=s['endFrame']
assert last==frames
coverage=sum(s['endFrame']-s['startFrame'] for s in shots if s['movingFootage'])/frames
durations=[(s['endFrame']-s['startFrame'])/30 for s in shots]
assert coverage>=.90 and max(durations)<=2.8 and statistics.median(durations)<=2.2 and durations[0]<=1.5
inputs=json.loads((r/'qa/render-inputs.json').read_text())
assert all(hashlib.sha256((r/f).read_bytes()).hexdigest()==h for f,h in inputs.items())
times=sorted(set([.10,.70,duration-.12]+[(s['startFrame']+s['endFrame'])/60 for s in shots]))
sheet=Image.new('RGB',(240*5,456*((len(times)+4)//5)),'#101721');draw=ImageDraw.Draw(sheet)
for i,t in enumerate(times):
    p=r/f'qa/final-{i:02}.jpg'
    run(['ffmpeg','-v','error','-y','-ss',str(t),'-i',str(file),'-frames:v','1','-vf','scale=228:405','-q:v','2',str(p)])
    with Image.open(p)as im:sheet.paste(im,(i%5*240+6,i//5*456+28))
    draw.text((i%5*240+8,i//5*456+8),f'{t:.2f}s',fill='white')
sheet.save(r/'qa/final-contact.jpg',quality=92)
run(['ffmpeg','-v','error','-y','-ss','2.85','-i',str(file),'-frames:v','1','-q:v','2',str(r/'output/cover.jpg')])
report=dict(status='TECHNICAL_PASS_PENDING_VISUAL_REVIEW',duration=float(probe['format']['duration']),width=v['width'],height=v['height'],fps=v['r_frame_rate'],codec=v['codec_name'],audioCodec=a['codec_name'],audioLUFS=float(audio['input_i']),truePeakDbTP=float(audio['input_tp']),audioPacketIdentity=True,fullDecode=True,blackIntervals=blacks,silentIntervals=silence,realMovingFootageCoverage=coverage,openingShotSeconds=durations[0],medianShotSeconds=statistics.median(durations),maximumShotSeconds=max(durations),sourceInputsUnchanged=True,sha256=hashlib.sha256(file.read_bytes()).hexdigest(),bytes=file.stat().st_size)
(r/'qa/export-verification.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report),flush=True)
