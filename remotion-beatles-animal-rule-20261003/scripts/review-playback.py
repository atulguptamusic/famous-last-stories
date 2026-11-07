from pathlib import Path
import subprocess,tempfile,time,json,urllib.request,base64,hashlib
import websocket
r=Path(__file__).resolve().parents[1];chrome='/home/codexmobile/.cache/ms-playwright/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell'
with tempfile.TemporaryDirectory(prefix='fls-mayer-browser-')as profile:
 with (r/'qa/browser.log').open('w')as log:
  p=subprocess.Popen([chrome,'--no-sandbox','--disable-gpu','--remote-debugging-port=0','--user-data-dir='+profile,'--window-size=1200,1000','--autoplay-policy=no-user-gesture-required','about:blank'],stdout=log,stderr=subprocess.STDOUT)
  try:
   for _ in range(100):
    portfile=Path(profile)/'DevToolsActivePort'
    if portfile.exists():break
    time.sleep(.1)
   port=int(portfile.read_text().splitlines()[0]);pages=json.load(urllib.request.urlopen(f'http://127.0.0.1:{port}/json/list'));ws=websocket.create_connection(pages[0]['webSocketDebuggerUrl'],timeout=120,suppress_origin=True);counter=0
   def call(method,params=None):
    global counter
    counter+=1;ident=counter;ws.send(json.dumps({'id':ident,'method':method,'params':params or {}}))
    while True:
     q=json.loads(ws.recv())
     if q.get('id')==ident:
      if 'error'in q:raise RuntimeError(q['error'])
      return q.get('result',{})
   def evaluate(code):
    q=call('Runtime.evaluate',{'expression':code,'awaitPromise':True,'returnByValue':True})
    if q.get('exceptionDetails'):raise RuntimeError(q['exceptionDetails'])
    return q['result'].get('value')
   print('Browser started',flush=True);call('Page.enable');call('Runtime.enable');call('Page.navigate',{'url':(r/'output/review-url.txt').read_text().strip()})
   for _ in range(100):
    if evaluate('!!document.querySelector("video")'):break
    time.sleep(.1)
   info=evaluate('''(async()=>{const v=document.querySelector('video');if(v.readyState<2)await new Promise((yes,no)=>{v.onloadeddata=yes;v.onerror=()=>no(new Error('video decode failed'))});return {duration:v.duration,width:v.videoWidth,height:v.videoHeight};})()''')
   print('Media loaded',info,flush=True);opening=evaluate('''(async()=>{const v=document.querySelector('video');v.muted=true;v.currentTime=0;v.playbackRate=1;await v.play();await new Promise(resolve=>{const t=setInterval(()=>{if(v.currentTime>=3.05){clearInterval(t);v.pause();resolve()}},40)});return {time:v.currentTime,muted:v.muted,error:v.error?.message??null};})()''')
   print('Muted opening passed',flush=True);completed=evaluate('''(async()=>{const v=document.querySelector('video');v.currentTime=0;v.muted=false;v.playbackRate=1;await v.play();await new Promise((resolve,reject)=>{const timeout=setTimeout(()=>reject(new Error('Full playback timeout')),100000);v.addEventListener('ended',()=>{clearTimeout(timeout);resolve()},{once:true})});const q=v.getVideoPlaybackQuality();return {ended:v.ended,time:v.currentTime,muted:v.muted,error:v.error?.message??null,totalFrames:q.totalVideoFrames,droppedFrames:q.droppedVideoFrames};})()''')
   shot=call('Page.captureScreenshot',{'format':'jpeg','quality':88,'captureBeyondViewport':True});(r/'qa/review-page.jpg').write_bytes(base64.b64decode(shot['data']))
   assert info['width']==1080 and info['height']==1920 and abs(info['duration']-json.loads((r/'research/final-edit-plan.json').read_text())['durationSeconds'])<.05
   assert completed['ended']and not completed['error']and not opening['error']
   result={'status':'PASS','videoSha256':hashlib.sha256((r/'output/beatles-animal-rule.mp4').read_bytes()).hexdigest(),'initial':info,'silentOpening':opening,'completed':completed,'note':'Headless browser exercised complete playback with audio enabled. This is not a claim of human listening; speech recognition independently checks the exported mix.'}
   (r/'qa/browser-playback.json').write_text(json.dumps(result,indent=2));print(json.dumps(result));ws.close()
  finally:p.terminate();p.wait(timeout=10)
