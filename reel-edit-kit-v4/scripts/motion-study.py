"""Decode every frame of ONE current shot into bounded, inspectable galleries.

No face detection, approval, retiming, generation or publication is performed.
"""
from pathlib import Path
import argparse, hashlib, json, math, subprocess, tempfile
from PIL import Image, ImageDraw

p=Path.cwd()
parser=argparse.ArgumentParser()
parser.add_argument('--shot',required=True)
args=parser.parse_args()
edit=json.load(open(p/'src/edit.json'))
shot=next(s for s in edit['shots']if s['id']==args.shot)
assert args.shot.replace('-','').replace('_','').isalnum()
render=json.load(open(p/'audit/latest-render.json'))
video=Path(render['preview'])
sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
assert sha(video)==render['videoSha256']
start,end=shot['startFrame'],shot['endFrame']
assert 0<end-start<=300,'Choose a bounded shot; retain full-length playback separately'
out=p/'qa'/('motion-study-'+render['renderInputKey'][:16])/args.shot
out.mkdir(parents=True,exist_ok=False)
galleries=[]
with tempfile.TemporaryDirectory(prefix='fls-motion-study-',dir='/dev/shm')as tmp:
    tmp=Path(tmp)
    subprocess.run(['ffmpeg','-nostdin','-v','error','-threads','1','-filter_threads','1',
                    '-i',str(video),'-vf',f'select=between(n\\,{start}\\,{end-1}),scale=270:480',
                    '-vsync','0','-q:v','3','-threads','1',str(tmp/'%04d.jpg')],check=True)
    frames=sorted(tmp.glob('*.jpg'))
    assert len(frames)==end-start
    for offset in range(0,len(frames),16):
        batch=frames[offset:offset+16]
        image=Image.new('RGB',(1080,math.ceil(len(batch)/4)*505),'#111')
        draw=ImageDraw.Draw(image)
        for i,file in enumerate(batch):
            x,y=i%4*270,i//4*505
            image.paste(Image.open(file),(x,y))
            n=start+offset+i
            draw.text((x+4,y+482),f'frame{n} | {n/edit["fps"]:.3f}s',fill='white')
        file=out/f'motion-{offset//16:02}.jpg'
        image.save(file,quality=88)
        galleries.append(dict(file=str(file.relative_to(p)),sha256=sha(file)))
index=dict(renderInputKey=render['renderInputKey'],videoSha256=render['videoSha256'],
           shotId=args.shot,frameRange=[start,end],allFramesDecoded=True,
           frames=end-start,galleries=galleries,producerApproval=False,
           scope='Inspect every pose, then full-size critical frames; no automatic face-clearance claim.')
(out/'index.json').write_text(json.dumps(index,indent=2)+'\n')
print(json.dumps(index))
