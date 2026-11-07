import React from 'react';
import {Composition} from 'remotion';
import {Reel, Captions} from './Reel';
import edit from './edit.json';
export const Root: React.FC=()=> <>
  <Composition id="FLSReel" component={Reel}
    durationInFrames={edit.durationFrames} fps={edit.fps} width={1080} height={1920}/>
  <Composition id="CaptionInk" component={Captions}
    durationInFrames={edit.durationFrames} fps={edit.fps} width={1080} height={1920}/>
</>;
