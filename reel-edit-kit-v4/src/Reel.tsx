import React from 'react';
import {AbsoluteFill, Sequence, interpolate, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import {Video, Audio} from '@remotion/media';
import {loadFont} from '@remotion/fonts';
import edit from './edit.json';
import pages from './pages.json';

loadFont({family: 'FLS Noto', url: staticFile('fonts/NotoSans-Bold.ttf'), weight: '700'});

export const Captions: React.FC = () => {
  const frame=useCurrentFrame(); const {fps}=useVideoConfig(); const ms=frame*1000/fps;
  const page=pages.find(p=>ms>=p.startMs && ms<p.endMs);
  if(!page)return null;
  const opacity=page.startMs===0 ? 1 : interpolate(ms,[page.startMs,page.startMs+65],[0,1],{extrapolateLeft:'clamp',extrapolateRight:'clamp'});
  return <div data-caption={page.id} style={{position:'absolute',left:page.x,top:page.y,
    width:page.width,fontFamily:'FLS Noto',fontWeight:700,fontSize:page.fontSize,
    lineHeight:page.lineHeight,textAlign:'center',color:'#fff',opacity,
    WebkitTextStroke:'3px rgba(0,0,0,.88)',paintOrder:'stroke fill',
    textShadow:'0 3px 6px rgba(0,0,0,.7)'}}>
    {page.lines.map((line,row)=><div data-caption-line key={row} style={{whiteSpace:'nowrap'}}>
      {line.map((i,j)=><React.Fragment key={i}>{j>0?' ':''}<span data-word={i}
        style={{color:ms>=page.words[i].startMs && ms<page.words[i].endMs ? '#FFD54A':'#FFFFFF'}}>
        {page.words[i].text.trim()}</span></React.Fragment>)}
    </div>)}
  </div>;
};

// This is intentionally one data-controlled timeline. Source clocks, shots and
// caption clocks are regenerated together by compile.py; no arbitrary Studio retime.
// Optional per-shot punch-in (owner edit upgrade 7 Nov 2026): a slow, eased push from 1.0 to
// shot.punchIn across the shot, centred, on reaction/punchline shots only. Captions are not scaled.
const PunchIn: React.FC<{zoom?: number; frames: number; children: React.ReactNode}> = ({zoom, frames, children}) => {
  const frame=useCurrentFrame();
  const scale=zoom ? interpolate(frame,[0,Math.max(1,frames-1)],[1,zoom],{extrapolateLeft:'clamp',extrapolateRight:'clamp',easing:t=>1-Math.pow(1-t,2)}) : 1;
  return <AbsoluteFill style={{transform:`scale(${scale})`,transformOrigin:'50% 50%'}}>{children}</AbsoluteFill>;
};

export const Reel: React.FC = () => <AbsoluteFill style={{backgroundColor:'#111'}}>
  <AbsoluteFill style={{filter:(edit as any).grade && (edit as any).grade!=='none' ? (edit as any).grade : undefined}}>
  {edit.shots.map((s: any)=><Sequence key={s.id} from={s.startFrame} durationInFrames={s.endFrame-s.startFrame} name={s.id}>
    <PunchIn zoom={s.punchIn} frames={s.endFrame-s.startFrame}>
      <Video src={staticFile(s.src)} muted objectFit="cover" style={{width:'100%',height:'100%'}}/>
    </PunchIn>
  </Sequence>)}
  </AbsoluteFill>
  <Audio src={staticFile(edit.audio)}/><Captions/>
  <div style={{position:'absolute',left:84,top:1660,fontFamily:'Arial',fontSize:22,
    color:'rgba(255,255,255,.28)',textShadow:'0 1px 2px #111'}}>@famouslaststories</div>
</AbsoluteFill>;
