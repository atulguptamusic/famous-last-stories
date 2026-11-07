from pathlib import Path
import tempfile,subprocess,os,shutil,json,hashlib
r=Path(__file__).resolve().parents[1]
p=json.loads((r/'research/final-edit-plan.json').read_text())
files=['src/Root.tsx','src/index.ts','research/final-edit-plan.json','src/Video.tsx','src/Captions.tsx','src/captions.json','src/caption-pages.json','src/timeline.json','public/audio/final-mix.m4a']+[f'public/{q["src"]}' for q in p['shots']]
(r/'qa/render-inputs.json').write_text(json.dumps({f:hashlib.sha256((r/f).read_bytes()).hexdigest() for f in files},indent=2))
with tempfile.TemporaryDirectory(prefix='fls-beatles-animals-',dir='/dev/shm') as tmp:
    env=os.environ.copy();env['TMPDIR']=tmp;env['NODE_OPTIONS']='--max-old-space-size=768'
    pub=Path(tmp)/'public';pub.mkdir()
    for folder in ['clips','fonts']:shutil.copytree(r/'public'/folder,pub/folder)
    (pub/'audio').mkdir();shutil.copy2(r/'public/audio/final-mix.m4a',pub/'audio/final-mix.m4a')
    args=[str(r/'node_modules/.bin/remotion'),'render','src/index.ts','BeatlesAnimalRule',tmp+'/picture.mp4','--public-dir='+str(pub),'--concurrency=2','--media-cache-size-in-bytes=268435456','--offthreadvideo-cache-size-in-bytes=67108864','--timeout=120000',f'--frames=0-{p["durationFrames"]-1}','--crf=18','--x264-preset=veryfast','--audio-bitrate=256K','--pixel-format=yuv420p','--browser-executable=/home/codexmobile/.cache/ms-playwright/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell','--gl=swangle','--bundle-cache=false']
    subprocess.run(args,cwd=r,env=env,check=True)
    subprocess.run(['ffmpeg','-v','error','-y','-i',tmp+'/picture.mp4','-i',str(r/'public/audio/final-mix.m4a'),'-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','copy','-movflags','+faststart',str(r/'output/beatles-animal-rule.mp4')],check=True)
print('Render complete',flush=True)
