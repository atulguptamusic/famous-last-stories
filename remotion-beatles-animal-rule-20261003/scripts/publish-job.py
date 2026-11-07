from pathlib import Path
import sys,subprocess,json,datetime,os
r=Path(__file__).resolve().parents[1];w=r.parent
mode=sys.argv[1];action=sys.argv[2]
allowed={'preflight','youtube','facebook','verify','finish_youtube','finish_facebook','metadata','covers'}
assert action in allowed
status=r/f'publish/job-{action}.json';log=r/f'publish/{action}-run.log'
if mode=='start':
 if status.exists():
  previous=json.loads(status.read_text())
  if previous.get('state')=='RUNNING':
   try:os.kill(previous['pid'],0)
   except ProcessLookupError:pass
   else:raise SystemExit('Job is already running; inspect its receipt')
 with log.open('a') as f:
  p=subprocess.Popen([sys.executable,__file__,'run',action],cwd=r,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
 print(json.dumps({'job':action,'pid':p.pid,'log':str(log)}))
else:
 assert mode=='run'
 now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
 data={'action':action,'pid':os.getpid(),'state':'RUNNING','startedAt':now()};status.write_text(json.dumps(data,indent=2))
 if action in ['metadata','covers']:command=[sys.executable,str(r/f'scripts/verify-{action}.py')]
 else:command=[sys.executable,str(r/'scripts/publish.py'),action]
 code=subprocess.run([sys.executable,str(r/'scripts/us-route.py'),'--',*command],cwd=r).returncode
 data.update(state='SUCCEEDED' if code==0 else 'FAILED',exitCode=code,finishedAt=now());status.write_text(json.dumps(data,indent=2));print(json.dumps(data),flush=True)
