import asyncio,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'remotion-queen-ay-oh-crowd-20260904/vendor-edge-tts'))
import edge_tts
R=Path(__file__).resolve().parents[1]
async def main():
 p=json.loads((R/'research/prelock-map.json').read_text());assert p['status']=='SOURCE_MAP_LOCKED_BEFORE_NARRATION'
 for i,text in enumerate(p['narration']):
  if (R/f'public/audio/intro-{i}-alignment.json').exists() and (R/f'public/audio/intro-{i}.mp3').stat().st_size>1000: continue
  words=[];out=R/f'public/audio/intro-{i}.mp3'
  with out.open('wb') as f:
   async for chunk in edge_tts.Communicate(text,voice='en-US-AndrewMultilingualNeural',rate='-10%',pitch='-1Hz',boundary='WordBoundary').stream():
    if chunk['type']=='audio':f.write(chunk['data'])
    elif chunk['type']=='WordBoundary':words.append(dict(text=chunk['text'],startMs=round(chunk['offset']/10000),endMs=round((chunk['offset']+chunk['duration'])/10000),timestampMs=None,confidence=None))
  (R/f'public/audio/intro-{i}-alignment.json').write_text(json.dumps(dict(text=text,voice='Microsoft stock Andrew Multilingual',words=words),indent=2));print(json.dumps(dict(part=i,words=len(words),endMs=words[-1]['endMs'])),flush=True)
asyncio.run(main())
