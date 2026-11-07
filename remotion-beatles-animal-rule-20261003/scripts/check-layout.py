from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
import json,hashlib
r=Path(__file__).resolve().parents[1];pages=json.loads((r/'src/caption-pages.json').read_text());report=[]
for p in pages:
 count=sum(len(w['text'].strip())for w in p['words']);singing=p['kind']=='singing';size=76 if singing else 68 if count>22 else 72 if count>18 else 78 if count>14 else 88
 words=p['words'];mid=(len(words)+1)//2;lines=[words[:mid],words[mid:]]if len(words)>3 and count>17 else[words]
 font=ImageFont.truetype(str(r/'public/fonts/Anton-Regular.ttf'),size)
 widths=[sum(font.getlength(w['text'].strip().upper())+max(0,len(w['text'].strip())-1)*.8 for w in line)+15*(len(line)-1)for line in lines]
 # Six-percent active word expansion plus a six-pixel outline must fit the 932px caption box.
 assert max(widths)*1.06+6<932,(p,widths)
 assert p['endMs']<=json.loads((r/'research/final-edit-plan.json').read_text())['durationSeconds']*1000 and len(lines)<=2
 report.append(dict(text=' '.join(w['text'].strip()for w in words),startMs=p['startMs'],endMs=p['endMs'],lineCount=len(lines),fontSize=size,widths=widths))
(r/'qa/caption-layout.json').write_text(json.dumps(dict(status='PASS',captionPagesSha256=hashlib.sha256((r/'src/caption-pages.json').read_bytes()).hexdigest(),pages=report,measurement='Actual Anton font metrics; margin for active-word 6% scale and stroke'),indent=2))
print('Caption fit passed:',len(report),'pages')
