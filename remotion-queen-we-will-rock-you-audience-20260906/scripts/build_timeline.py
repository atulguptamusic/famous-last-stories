"""Source-led timeline, caption pages, and inspectable edit decisions."""
import json
import math
from pathlib import Path

root = Path(__file__).resolve().parents[1]
read = lambda p: json.loads((root / p).read_text())
write = lambda p, x: (root / p).write_text(json.dumps(x, indent=2, ensure_ascii=False) + '\n')
blocks = read('research/prelock-map.json')['narration_blocks']
align = [read(f'public/audio/narration-{i}-alignment.json') for i in range(3)]
voice_frames = [math.ceil((x['words'][-1]['endMs'] + 250) / 1000 * 30) for x in align]
intro_end = 180
setup_start = intro_end
quote_start = setup_start + voice_frames[1] + 3
question_frames, answer_frames = 42, 84
handoff_start = quote_start + question_frames + answer_frames + 4
performance_start = handoff_start + voice_frames[2] + 3
total = performance_start + 384
timing = dict(totalFrames=total, totalSeconds=total/30, introEnd=intro_end, quoteStart=quote_start,
              handoffStart=handoff_start, performanceStart=performance_start,
              narration=[dict(index=i, text=blocks[i], startFrame=start, frames=voice_frames[i], file=f'audio/narration-{i}.wav')
                         for i, start in enumerate([3, setup_start, handoff_start])],
              interview=[dict(startFrame=quote_start, frames=42, file='source/queen-greatest-11-press.mp4', sourceIn=89.44,
                              captionText='What could you ask them to do?'),
                         dict(startFrame=quote_start+42, frames=84, file='source/queen-greatest-11-press.mp4', sourceIn=93.94,
                              captionText='They can stamp their feet, they can clap their hands and they can sing.')],
              performance=dict(startFrame=performance_start, frames=384, file='source/queen-montreal-remaster.mp4', sourceIn=38.0),
              musicBed=dict(file='source/queen-montreal-remaster.mp4', sourceIn=9.2, seconds=10.7, endFrame=performance_start))
shots = []
P = 'source/queen-greatest-11-press.mp4'
M = 'source/queen-montreal-remaster.mp4'
L = 'source/queen-montreal-slow.mp4'
def shot(name, frames, file, source_in, x, end_x=None, crop_width=None):
    width, height = (1920,1080) if file == P else (848,480)
    cw = crop_width or (height-8)*9/16
    ch = cw*16/9
    y = max(0, (height-ch)/2)
    shots.append(dict(name=name, fromFrame=sum(s['frames'] for s in shots), frames=frames,
                      file=file, sourceIn=source_in, width=width, height=height,
                      crop=[x,y,cw,ch], endX=x if end_x is None else end_x,
                      realMovingFootage=True, grade='contrast(1.035) saturate(1.03) brightness(1.035)' if file!=P else 'contrast(1.025) saturate(1.02)'))
shot('Freddie invites the audience: recognizable subject in frame one',39,M,40.6,290,265)
shot('Actual audience during We Will Rock You',45,L,55.8,285,310)
shot('The stomping rhythm in the actual promotional film',51,P,99.2,400,480)
shot('The band claps in the actual promotional film',45,P,102.1,720,720)
shot('Brian explains the song he wrote',66,P,88.05,450,440)
shot('Packed Queen audience used by the official documentary',54,P,56.15,810,860)
shot('Back to the songwriter before his own voice',quote_start-sum(s['frames'] for s in shots),P,91.05,445,445)
shot('Brian asks what the crowd could do: original synchronized speech',42,P,89.44,435,435)
shot('Brian answers: original synchronized speech',84,P,93.94,470,470)
shot('The audience becomes the rhythm; picture leads narration by four frames',52,L,58.0,120,150)
shot('Freddie offers the words: first-verse stage shot under narration',performance_start-sum(s['frames'] for s in shots),M,24.0,70,100)
# Continuous source soundtrack and picture chronology for the sung payoff.
for duration, x, end_x in [(60,165,370),(66,320,250),(54,245,280),(66,280,365),(72,360,375),(66,350,350)]:
    source_in = 38 + (sum(s['frames'] for s in shots)-performance_start)/30
    shot('Original Montreal singing and crowd, continuous time',duration,M,source_in,x,end_x)
shots[11]['cropKeyframes']=[[0,165],[57,180],[58,370],[59,370]]
shots[14]['cropKeyframes']=[[0,280],[37,280],[38,365],[65,365]]
assert sum(s['frames'] for s in shots) == total
assert all(0 < s['frames'] <= 84 for s in shots)
pages=[]
def caption_pages(words, start, group, top='55%'):
    current=[]
    chunks=[]
    for w in words:
        current.append(w)
        terminal=w['text'].rstrip().endswith(('.', '?', '!'))
        if len(current)>=5 or (terminal and len(current)>=3):
            chunks.append(current);current=[]
    if current:chunks.append(current)
    for i, chunk in enumerate(chunks):
        moved=[dict(w, startMs=w['startMs']+start, endMs=w['endMs']+start,
                    timestampMs=(w['startMs']+w['endMs'])/2+start, confidence=w.get('confidence')) for w in chunk]
        stop=(chunks[i+1][0]['startMs'] if i+1<len(chunks) else chunk[-1]['endMs']+120)+start
        pages.append(dict(text=' '.join(w['text'] for w in moved), startMs=moved[0]['startMs'], endMs=stop,
                          words=moved, top=top, group=group))
for i,b in enumerate(timing['narration']):
    caption_pages(align[i]['words'],b['startFrame']/30*1000,f'voice-{i}')
transcript=read('review/interview-source.json')
all_words=[w for segment in transcript['segments'] for w in segment.get('words',[])]
for i,q in enumerate(timing['interview']):
    end=q['sourceIn']+q['frames']/30
    source_words=[w for w in all_words if q['sourceIn'] <= w['start'] < end and w['end'] <= end+.02]
    tokens=q['captionText'].split()
    assert len(tokens)==len(source_words),(tokens,source_words)
    words=[dict(text=token,startMs=round((w['start']-q['sourceIn'])*1000),endMs=round((w['end']-q['sourceIn'])*1000),confidence=w.get('probability')) for token,w in zip(tokens,source_words)]
    caption_pages(words,q['startFrame']/30*1000,f'brian-{i}',top='58%')
pages.sort(key=lambda p:p['startMs'])
for a,b in zip(pages,pages[1:]):
    a['endMs']=min(a['endMs'],b['startMs'])
write('src/timing.json',timing);write('src/shots.json',shots);write('src/captions.json',pages)
write('research/script-to-footage-map.json',dict(premise=read('research/prelock-map.json'),timeline=shots,
     performanceProvenance='https://www.dailymotion.com/video/x8rjlfq',
     note='The remaster press clip improves color/contrast but is served at 480p. All singing retains its own continuous picture and source soundtrack; no substituted lip sync.'))
print(dict(totalFrames=total,totalSeconds=total/30,shots=len(shots),quoteStart=quote_start,handoffStart=handoff_start,performanceStart=performance_start))
