"""Render bounded actual browser still batches; no producer approval or publishing."""
from pathlib import Path
import subprocess,json,math
p=Path.cwd();edit=json.load(open(p/'src/edit.json'));pages=json.load(open(p/'src/pages.json'))
picture={0}
for s in edit['shots']:
 picture.update([s['startFrame'],(s['startFrame']+s['endFrame']-1)//2,s['endFrame']-1])
 if s['startFrame']>0:picture.add(s['startFrame']-1)
 picture.update(s['startFrame']+n for n in s.get('inspectionLocalFrames',[]))
caption={f for pg in pages for f in [math.ceil((pg['startMs']+65)*edit['fps']/1000),math.ceil(pg['endMs']*edit['fps']/1000)-1,*[math.ceil(w['startMs']*edit['fps']/1000-1e-8)for w in pg['words']]]if 0<=f<edit['durationFrames']}
for kind,frames in [('picture',picture),('caption',caption)]:
 for offset in range(0,len(frames),20):subprocess.run(['node','scripts/render-still-batch.mjs',kind,str(offset),'20'],check=True)
subprocess.run(['python3','-B','scripts/check_caption_ink.py'],check=True)
print('Actual rasters generated. Open full moving preview and critical frames; this is not producer QA.')
