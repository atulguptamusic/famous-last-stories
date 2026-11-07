import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {bundle} from '@remotion/bundler';
import {openBrowser, selectComposition, renderMedia, renderStill} from '@remotion/renderer';

const project=process.cwd(), args=new Set(process.argv.slice(2));
if(args.has('--final')){
  if(fs.existsSync('output/reel.mp4'))throw Error('Existing export must be preserved; no overwrite');
  execFileSync('python3',['-B','scripts/production_preflight.py','--project',project,'--plan','research/final-edit-plan.json','--check-resources'],{stdio:'inherit'});
}
const compiled=JSON.parse(fs.readFileSync('audit/compiled.json','utf8'));
const edit=JSON.parse(fs.readFileSync('src/edit.json','utf8'));
const sha=f=>crypto.createHash('sha256').update(fs.readFileSync(f)).digest('hex');
if(sha('research/final-edit-plan.json')!==compiled.planSha256)throw Error('Edit plan changed; recompile before rendering');
const scratch=compiled.scratch;
const free=p=>{const s=fs.statfsSync(p);return Number(s.bavail)*Number(s.bsize);};
if(!scratch.startsWith('/dev/shm/fls-') || free(scratch)<560*1024**2)throw Error('Bounded RAM reserve unavailable');
for(const row of compiled.clips)if(sha(row.file)!==row.sha256)throw Error('Prepared clip changed; recompile');
const inputs={};
for(const f of ['src/index.tsx','src/Root.tsx','src/Reel.tsx','src/edit.json','src/pages.json','scripts/render.mjs','scripts/production_preflight.py','public/fonts/NotoSans-Bold.ttf'])inputs[f]=sha(f);
inputs.audio=sha(path.join(compiled.publicDir,edit.audio));
const key=crypto.createHash('sha256').update(JSON.stringify({inputs,clips:compiled.clips.map(r=>r.sha256)})).digest('hex');
if(args.has('--final')){
  if(compiled.previewOnly)throw Error('Technical preview cannot be promoted to a production export');
  const approval=JSON.parse(fs.readFileSync('audit/preflight-inspection.json','utf8'));
  if(approval.status!=='PASS' || approval.renderInputKey!==key || approval.actuallyInspected!==true)throw Error('Inspect the actual current preview and full-size frames before full export');
}
const dir=path.join(scratch,'bundle-'+key.slice(0,16)),marker=path.join(dir,'complete.json');
const bundleHashes=()=>Object.fromEntries(fs.readdirSync(dir,{recursive:true}).filter(f=>f!=='complete.json'&&fs.statSync(path.join(dir,f)).isFile()).sort().map(f=>[f,sha(path.join(dir,f))]));
const started=Date.now();let bundleReused=false;
if(fs.existsSync(marker)){
  const saved=JSON.parse(fs.readFileSync(marker));
  if(saved.key!==key || JSON.stringify(saved.files)!==JSON.stringify(bundleHashes()))throw Error('Bundle binding mismatch; retain and inspect this cache');
  bundleReused=true;
}else{
  if(fs.existsSync(dir))throw Error('Incomplete bundle retained; inspect it before retrying');
  await bundle({entryPoint:path.join(project,'src/index.tsx'),publicDir:compiled.publicDir,outDir:dir,enableCaching:false,webpackOverride:c=>({...c,cache:false})});
  // The renderer's static server rejects files that resolve outside its root.
  // Materialize only the already-verified, bounded render assets in this bundle.
  for(const relative of [edit.audio,...edit.shots.map(s=>s.src)]){
    const staged=path.join(dir,'public',relative);
    if(fs.lstatSync(staged).isSymbolicLink()){
      const source=fs.realpathSync(staged);fs.unlinkSync(staged);
      fs.copyFileSync(source,staged,fs.constants.COPYFILE_EXCL);
    }
  }
  fs.writeFileSync(marker,JSON.stringify({key,inputs,files:bundleHashes()}));
}
const bundleSeconds=(Date.now()-started)/1000;

const browser=await openBrowser('chrome');
const stamp=new Date().toISOString().replace(/[:.]/g,'-'),out=path.join(scratch,'renders',stamp);fs.mkdirSync(out,{recursive:true});
let renderSeconds=0,frames=[],captionFrames=[];
try{
  const common={serveUrl:dir,puppeteerInstance:browser,logLevel:'error',mediaCacheSizeInBytes:256*1024**2,offthreadVideoCacheSizeInBytes:64*1024**2,timeoutInMilliseconds:120000};
  const composition=await selectComposition({...common,id:'FLSReel'});
  const scale=args.has('--fullsize') || args.has('--final')?1:0.5;
  const t=Date.now();
  await renderMedia({...common,composition,outputLocation:path.join(out,'picture.mp4'),codec:'h264',crf:18,x264Preset:'veryfast',concurrency:1,muted:true,scale,jpegQuality:95});
  renderSeconds=(Date.now()-t)/1000;
  execFileSync('ffmpeg',['-nostdin','-v','error','-i',path.join(out,'picture.mp4'),'-i',path.join(compiled.publicDir,edit.audio),'-map','0:v:0','-map','1:a:0','-t',String(edit.durationFrames/edit.fps),'-c','copy','-movflags','+faststart',path.join(out,'preview.mp4')]);
  if(args.has('--stills')){
    frames=[...new Set([0,...edit.shots.flatMap(s=>[...(s.startFrame>0?[s.startFrame-1]:[]),s.startFrame,Math.floor((s.startFrame+s.endFrame-1)/2),s.endFrame-1,...(s.inspectionLocalFrames??[]).map(n=>s.startFrame+n)])])].sort((a,b)=>a-b);
    if(frames.length>80)throw Error('Inspect a bounded number of shots per production; frame set too large');
    for(const frame of frames){
      if(free(scratch)<536870912)throw Error('RAM reserve reached; preserve current output');
      await renderStill({...common,composition,frame,imageFormat:'png',output:path.join(out,`frame-${String(frame).padStart(4,'0')}.png`)});
    }
    const pages=JSON.parse(fs.readFileSync('src/pages.json','utf8'));
    const captionComp=await selectComposition({...common,id:'CaptionInk'});
    captionFrames=[...new Set(pages.flatMap(p=>[Math.ceil((p.startMs+65)*edit.fps/1000),Math.ceil(p.endMs*edit.fps/1000)-1,...p.words.map(w=>Math.ceil(w.startMs*edit.fps/1000-1e-8))]))].filter(f=>f>=0&&f<edit.durationFrames).sort((a,b)=>a-b);
    fs.mkdirSync(path.join(out,'caption-ink'));
    for(const frame of captionFrames){
      if(free(scratch)<536870912)throw Error('RAM reserve reached; preserve current output');
      await renderStill({...common,composition:captionComp,frame,imageFormat:'png',output:path.join(out,'caption-ink',`frame-${String(frame).padStart(4,'0')}.png`)});
    }
  }
}finally{await browser.close({silent:true});}
const report={at:new Date().toISOString(),renderInputKey:key,inputs,bundleReused,bundleSeconds,renderSeconds,elapsedSeconds:(Date.now()-started)/1000,frames:edit.durationFrames,concurrency:1,crf:18,preset:'veryfast',jpegQuality:95,mode:args.has('--final')?'producer-export':'unpublished-technical-preview',scale:args.has('--fullsize')||args.has('--final')?1:.5,preview:path.join(out,'preview.mp4'),videoSha256:sha(path.join(out,'preview.mp4')),inspectionFrames:frames.map(f=>({frame:f,file:path.join(out,`frame-${String(f).padStart(4,'0')}.png`),sha256:sha(path.join(out,`frame-${String(f).padStart(4,'0')}.png`))})),producerQAComplete:false,publicationAuthorizedByThisReport:false};
if(args.has('--final')){
  const target=path.join(project,'output/reel.mp4'),size=fs.statSync(report.preview).size;
  if(fs.existsSync(target))throw Error('Existing export must be preserved; no overwrite');
  if(free(project)-size<2*1024**3)throw Error('Root reserve unavailable; export retained in RAM, not published');
  fs.mkdirSync(path.dirname(target),{recursive:true});fs.copyFileSync(report.preview,target,fs.constants.COPYFILE_EXCL);
  if(sha(target)!==report.videoSha256)throw Error('Export copy verification failed');
  report.deliveryFile=target;
}
fs.writeFileSync(path.join(out,'measurement.json'),JSON.stringify(report,null,2));
fs.writeFileSync('audit/latest-render.json',JSON.stringify(report,null,2));
console.log(JSON.stringify({bundleReused,bundleSeconds,renderSeconds,preview:report.preview,inspectionFrames:frames.length}));
