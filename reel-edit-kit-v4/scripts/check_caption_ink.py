#!/usr/bin/env python3
"""Measure actual browser-rendered caption ink, including stroke and shadow.

This check tests the declared subject regions; it is NOT a face detector or a
substitute for looking at the moving footage and final exported frames.
"""
from pathlib import Path
import hashlib,json,sys
from PIL import Image
from layout import contains,intersects

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
project=Path.cwd();report=json.loads((project/'audit/latest-render.json').read_text())
for name,digest in report['inputs'].items():
    if name=='audio':continue
    assert sha(project/name)==digest,'Render inputs changed; inspect a current render'
pages=json.loads((project/'src/pages.json').read_text())
edit=json.loads((project/'src/edit.json').read_text())
files=sorted((Path(report['preview']).parent/'caption-ink').glob('frame-*.png'))
assert files,'Render --stills before measuring actual caption ink'
rows=[];zero=[]
for file in files:
    frame=int(file.stem.split('-')[1]);ms=frame*1000/edit['fps']
    page=next((p for p in pages if p['startMs']<=ms<p['endMs']),None)
    im=Image.open(file).convert('RGBA');assert im.size==(1080,1920)
    ink=im.getchannel('A').getbbox()
    if page is None:
        assert ink is None,'Unexpected caption outside the page interval'
        continue
    if ink is None and page['startMs']>0 and abs(ms-page['startMs'])<1e-7:
        zero.append(dict(frame=frame,page=page['id'],file=str(file),sha256=sha(file),reason='Actual zero-alpha raster at the exact65ms opacity fade origin; later word/page samples remain mandatory.'));continue
    assert ink is not None, f'Caption absent at frame {frame}'
    assert contains(page['inkEnvelope'],ink),f'Actual ink exceeds predicted envelope at {frame}: {ink}'
    assert 280<=ink[1]<ink[3]<=1600,f'Platform safe region exceeded at {frame}'
    for shot in edit['shots']:
        if shot['startFrame']<=frame<shot['endFrame']:
            assert not any(intersects(ink,r) for r in shot['protectedOutputRegions']),f'Caption overlaps inspected subject region at {frame}'
    rows.append(dict(frame=frame,page=page['id'],ink=list(ink),file=str(file),sha256=sha(file)))
assert set(r['page']for r in rows)==set(p['id']for p in pages),'Not every caption page was measured'
out=dict(status='PASS',scope='actual browser caption raster against declared regions',
         renderInputKey=report['renderInputKey'],videoSha256=report['videoSha256'],
         measuredFrames=rows,intentionalZeroOpacityFrames=zero,doesNotEstablishProducerQA=True)
(project/'audit/caption-ink.json').write_text(json.dumps(out,indent=2)+'\n')
print(json.dumps({'captionInk':'PASS','measuredFrames':len(rows),'pages':len(pages)}))
