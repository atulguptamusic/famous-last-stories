from pathlib import Path
import sys,subprocess,json,datetime,os
r=Path(__file__).resolve().parents[1];mode,action=sys.argv[1:3]
assert action in ['test-render','render','check-export','review-playback','transcribe-mix']
status=r/f'qa/job-{action}.json';log=r/f'qa/{action}-run.log'
if mode=='start':
 if status.exists():
  old=json.loads(status.read_text())
  if old.get('state')=='RUNNING':
   try:os.kill(old['pid'],0)
   except ProcessLookupError:pass
   else:raise SystemExit('Job is already running')
 with log.open('a')as f:p=subprocess.Popen([sys.executable,__file__,'run',action],cwd=r,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
 print(json.dumps({'action':action,'pid':p.pid,'log':str(log)}))
else:
 assert mode=='run';now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
 d={'action':action,'pid':os.getpid(),'state':'RUNNING','startedAt':now()};status.write_text(json.dumps(d,indent=2))
 code=subprocess.run([sys.executable,str(r/f'scripts/{action}.py')],cwd=r).returncode
 d.update(state='SUCCEEDED'if code==0 else'FAILED',exitCode=code,finishedAt=now());status.write_text(json.dumps(d,indent=2));print(json.dumps(d),flush=True)
