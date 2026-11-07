from pathlib import Path
import subprocess,os,tempfile,json
r=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='fls-mayer-test-',dir='/dev/shm')as tmp:
 env=os.environ.copy();env['TMPDIR']=tmp;env['NODE_OPTIONS']='--max-old-space-size=512'
 subprocess.run([str(r/'node_modules/.bin/remotion'),'render','src/index.ts','BeatlesAnimalRule',str(r/'qa/test-render.mp4'),'--concurrency=1','--media-cache-size-in-bytes=268435456','--offthreadvideo-cache-size-in-bytes=67108864','--timeout=120000','--frames=0-89','--crf=20','--x264-preset=veryfast','--browser-executable=/home/codexmobile/.cache/ms-playwright/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell','--gl=swangle','--bundle-cache=false'],cwd=r,env=env,check=True)
 j=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(r/'qa/test-render.mp4')]))
 assert abs(float(j['format']['duration'])-3)<.1
 (r/'qa/test-render-verification.json').write_text(json.dumps(dict(status='PASS',actualRealFootageRender=True,duration=j['format']['duration']),indent=2));print('Real-footage test render passed',flush=True)
