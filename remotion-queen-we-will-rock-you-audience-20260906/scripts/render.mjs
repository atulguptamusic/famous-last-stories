import {mkdtempSync,mkdirSync,existsSync,readFileSync,writeFileSync} from 'node:fs';
import {spawnSync} from 'node:child_process';import path from 'node:path';
const statePath='review/render-state.json';
const state=existsSync(statePath)?JSON.parse(readFileSync(statePath,'utf8')):{scratch:mkdtempSync('/tmp/fls-queen-audience-render-')};
if(!state.scratch.startsWith('/tmp/fls-queen-audience-render-'))throw new Error('Unexpected render scratch');
mkdirSync(state.scratch,{recursive:true});writeFileSync(statePath,JSON.stringify(state,null,2)+'\n');
const env={...process.env,TMPDIR:state.scratch};
const browser='/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/remotion-queen-ay-oh-crowd-20260904/node_modules/.remotion/chrome-headless-shell/linux64/chrome-headless-shell-linux64/chrome-headless-shell';
const common=['--bundle-cache=false','--concurrency','1','--timeout','120000','--offthreadvideo-cache-size-in-bytes','134217728','--media-cache-size-in-bytes','268435456','--browser-executable',browser];
if(process.argv.includes('--still')){
 const frame=Number(process.argv[process.argv.indexOf('--still')+1]??20);
 const r=spawnSync('npx',['remotion','still','src/index.ts','QueenAudienceBeat',`review/preview-${frame}.jpg`,'--frame',String(frame),'--image-format','jpeg','--jpeg-quality','94',...common],{stdio:'inherit',env});process.exit(r.status??1);
}
const timing=JSON.parse(readFileSync('src/timing.json','utf8'));const chunks=[];
const forceChunk=process.argv.includes('--force-chunk')?Number(process.argv[process.argv.indexOf('--force-chunk')+1]):-1;
for(let a=0;a<timing.totalFrames;a+=300)chunks.push([a,Math.min(a+299,timing.totalFrames-1)]);
for(const [start,end] of chunks){
 const output=path.join(state.scratch,`frames-${start}-${end}.mp4`);
 if(existsSync(output)&&!process.argv.includes('--force')&&start!==forceChunk){
  const p=spawnSync('ffprobe',['-v','error','-select_streams','v:0','-show_entries','stream=nb_frames','-of','json',output],{encoding:'utf8'});
  if(p.status===0&&Number(JSON.parse(p.stdout).streams?.[0]?.nb_frames)===end-start+1)continue;
 }
 const r=spawnSync('npx',['remotion','render','src/index.ts','QueenAudienceBeat',output,'--frames',`${start}-${end}`,'--muted','--codec','h264','--crf','18','--image-format','jpeg','--jpeg-quality','94',...common],{stdio:'inherit',env});
 if(r.status!==0)process.exit(r.status??1);
}
const list=path.join(state.scratch,'concat.txt');writeFileSync(list,chunks.map(([a,b])=>`file 'frames-${a}-${b}.mp4'`).join('\n')+'\n');
const r=spawnSync('ffmpeg',['-hide_banner','-loglevel','error','-y','-f','concat','-safe','0','-i',list,'-i','public/audio/final-mix.m4a','-map','0:v:0','-map','1:a:0','-c','copy','-t',String(timing.totalSeconds),'-movflags','+faststart','output/queen-audience-beat-delivery.mp4'],{stdio:'inherit'});process.exit(r.status??1);
