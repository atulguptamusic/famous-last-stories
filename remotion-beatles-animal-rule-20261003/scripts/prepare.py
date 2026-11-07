from pathlib import Path
import json,subprocess,math,sys
from PIL import Image,ImageDraw
r=Path(__file__).resolve().parents[1];fps=30;end=28.2;shots=[]
read=lambda f:json.loads((r/f).read_text())
def save(f,j):(r/f).write_text(json.dumps(j,indent=2,ensure_ascii=False)+'\n')
sources={s['key']:s for s in read('research/sources.json')['sources']}
assert read('research/prelock-map.json')['status']=='SOURCE_MAP_LOCKED_BEFORE_NARRATION'
def shot(a,b,ss,c0,c1,h=576,y=4,cy=1430,reason='',kind='medium',native=False):
 i=len(shots);dur=b-a;source=sources['martin'];width=round(h*9/16/2)*2
 assert 0<dur<=2.8 and min(c0,c1)-width/2>=0 and max(c0,c1)+width/2<=1080 and y+h<=720
 # Embedded subtitles sit at y>=590 and disappear after the 'here' sentence.
 if ss<77.3:assert y+h<590
 x=f'{c0-width/2}+({c1-c0})*min(t/{dur},1)';vf=f"crop={width}:{h}:'{x}':{y},scale=720:1280:flags=lanczos,fps=30,setsar=1"
 out=r/f'public/clips/shot-{i:02}.mp4'
 if not sys.argv[1:]or str(i)in sys.argv[1:]:subprocess.run(['ffmpeg','-v','error','-y','-threads','1','-ss',str(ss),'-i',str(r/source['file']),'-t',str(dur),'-vf',vf,'-an','-c:v','libx264','-threads','1','-preset','veryfast','-crf','17','-pix_fmt','yuv420p','-movflags','+faststart',str(out)],check=True)
 shots.append(dict(id=i,startFrame=round(a*30),endFrame=round(b*30),src=str(out.relative_to(r/'public')),sourceKey='martin',sourceStart=ss,sourceFile=source['file'],sourceUrl=source['url'],sourceFileOffset=source['originalFileOffsetSeconds'],cropCenterStart=c0,cropCenterEnd=c1,cropHeight=h,cropY=y,captionY=cy,kind=kind,reason=reason,claim=reason,movingFootage=True,native=native));print('Prepared',i,flush=True)
shot(0,1.3,60.2,406,418,reason='Producer George Martin in the exact Good Morning Good Morning studio demonstration')
shot(1.3,3.4,67.8,421,405,h=520,y=18,reason='His gesture introduces the specific rule, directly from the source account')
# Uninterrupted original quote, only the picture framing changes.
for a,b,c0,c1,h in [(3.4,5.2,410,420,576),(5.2,7.2,425,415,540),(7.2,274/30,412,424,576)]:
 shot(a,b,69.38+a-3.4,c0,c1,h=h,reason='Synchronized original words: each animal could devour or frighten its predecessor',native=True)
shot(274/30,11.0,60.0,424,410,reason='Direct producer testimony identifies John Lennon’s instruction')
shot(11.0,13.0,1.0,418,430,h=560,y=10,reason='Same documentary chapter explicitly identifies the song Good Morning Good Morning')
shot(13.0,15.2,75.0,412,424,h=574,y=4,reason='Producer prepares to play the actual animal-effects track')
# Preserve the original sound sequence in full without rearranging animal calls.
for a,b,c0,c1,h,y,kind in [(15.2,17.2,438,447,600,22,'medium'),(17.2,19.4,620,680,500,208,'hands'),(19.4,21.6,440,427,626,10,'medium'),(21.6,23.8,710,665,476,230,'hands'),(23.8,26.0,438,427,620,12,'medium'),(26.0,28.2,436,450,626,10,'medium')]:
 shot(a,b,77.35+a-15.2,c0,c1,h=h,y=y,reason='Continuous original animal-effects playback; follow the producer’s listening and fader movements',kind=kind,native=True)
pages=[];captions=[]
def page(ws,kind='speech'):
 for i,w in enumerate(ws):w.update(timestampMs=None,confidence=None,pageBreakAfter=i==len(ws)-1);captions.append(w)
 pages.append(dict(startMs=ws[0]['startMs'],endMs=min(round(end*1000),ws[-1]['endMs']+40),words=ws,kind=kind))
for part,off,groups in [(0,0,[(0,2),(2,4),(4,6),(6,8)]),(1,9.2,[(0,3),(3,7),(7,11),(11,14),(14,17)])]:
 words=read(f'public/audio/intro-{part}-alignment.json')['words']
 for a,b in groups:page([dict(text=w['text'],startMs=round(w['startMs']+off*1000),endMs=round(w['endMs']+off*1000))for w in words[a:b]])
raw=[w for s in read('research/quote-verified.json')['segments']for w in s.get('words',[])if 69.39<=w['start']+59<75]
assert len(raw)==13,raw
for a,b in [(0,2),(2,5),(5,7),(7,9),(9,13)]:page([dict(text=w['word'].strip(),startMs=round((w['start']+59-69.38+3.4)*1000),endMs=round((w['end']+59-69.38+3.4)*1000))for w in raw[a:b]])
pages.sort(key=lambda p:p['startMs']);captions.sort(key=lambda p:p['startMs'])
save('src/timeline.json',shots);save('src/captions.json',captions);save('src/caption-pages.json',pages)
plan=dict(durationSeconds=end,durationFrames=846,fps=30,shots=shots,narrationOffsetsSeconds=[0,9.2],native=[dict(start=3.4,sourceKey='martin',sourceStart=69.38,duration=172/30,label='George Martin’s original 13-word explanation of the rule'),dict(start=15.2,sourceKey='martin',sourceStart=77.35,duration=13,label='Original unbroken animal-effects playback')],musicBeds=[dict(sourceKey='music',sourceStart=2,duration=3.4,window=[0,3.4],label='The Beatles Good Morning Good Morning instrumental opening'),dict(sourceKey='music',sourceStart=6,duration=6.0667,window=[274/30,15.2],label='Exact song instrumental under the identifying context')],sungWordsMaximum=0,nativeSpokenQuoteWordCount=13,firstOriginalAudioSeconds=0,firstForegroundPerformanceSeconds=15.2,firstOriginalVoiceSeconds=3.4,notes=['100% original moving footage from the source-matched studio documentary.','George Martin demonstrates the actual sound-effects recording in 1992; this is not footage of the 1967 session.','The rule includes frightening as well as eating; the edit does not misrepresent it as a literal biological food chain.','No replacement animal sounds, added order or speed change.','One archival camera is reframed for portrait viewing; the original footage is not modern HD.','Embedded Spanish subtitles excluded with crops; user-approved compact gold word captions retained.'])
save('research/final-edit-plan.json',plan)
(r/'src/Root.tsx').write_text('import React from "react";\nimport {Composition} from "remotion";\nimport {BeatlesAnimalRule} from "./Video";\nexport const Root: React.FC = () => <Composition id="BeatlesAnimalRule" component={BeatlesAnimalRule} durationInFrames={846} fps={30} width={1080} height={1920}/>;\n')
sheet=Image.new('RGB',(1100,425*math.ceil(len(shots)/5)),'#10151b');draw=ImageDraw.Draw(sheet)
for i,s in enumerate(shots):
 f=r/f'qa/crop-{i:02}.jpg';subprocess.run(['ffmpeg','-v','error','-y','-threads','1','-ss',str((s['endFrame']-s['startFrame'])/60),'-i',str(r/'public'/s['src']),'-frames:v','1','-vf','scale=210:-1','-threads','1',str(f)],check=True);sheet.paste(Image.open(f),(i%5*220+5,i//5*425+30));draw.text((i%5*220+5,i//5*425+7),f'{i} @ {s["sourceStart"]:.2f}',fill='white')
sheet.save(r/'qa/crop-contact.jpg');print('Prepared',len(shots),'shots;',end,'seconds')
