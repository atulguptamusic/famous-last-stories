"""Fresh owner10GB inactive-media backup. No old batch replay, scheduler or production changes."""
from pathlib import Path
from datetime import datetime,timezone,timedelta
from collections import defaultdict,Counter
import sys,os,json,stat,hashlib,shutil,tempfile,tarfile,io,time,re,termios
import control as C
import owner_legacy_cold_storage_v1 as OLD
BASE=C.ROOT/'state/owner-10gb-storage-20261029/fresh-v2'
REQUEST=BASE/'request.json'
PLAN=BASE/'candidates.json'
STATE=BASE/'state.json'
H=C.module('fls_new_10gb_archive_primitives',C.ROOT/'storage/archive.py')
KIND='owner10gb_fresh_inactive_media_20261029_v2'
INDEX='OWNER10GB-MEDIA-RESTORE.json'
MIB=1024**2
LIMIT=380*MIB
MAX_FILES=3000
MEDIA={'.mp4','.m4v','.mkv','.webm','.mov','.wav','.mp3','.m4a','.flac','.aac','.ogg','.jpg','.jpeg','.png','.webp'}
def require(v,why):
 if not v:raise ValueError(why)
def private(p):
 p=Path(p);s=p.lstat();require(stat.S_ISREG(s.st_mode)and s.st_uid==os.getuid()and s.st_nlink==1 and not p.is_symlink(),'Owned regular journal required')
 require(s.st_size<32*MIB,'Oversized journal');return json.loads(p.read_bytes())
def authority():
 q=private(REQUEST);require(q['authorized']is True and q['ownerInstruction']=='make 10 gbs of space in vps any how','Wrong owner scope')
 require(C.NOW()<datetime.fromisoformat(q['expiresAt']),'Owner scope expired')
 require(q['helperSha256']==C.sha(Path(__file__))and q['planSha256']==C.sha(PLAN)and q['archiveHelperSha256']==C.sha(C.ROOT/'storage/archive.py'),'Changed helper or plan')
 require(q['protectionHelperSha256']==C.sha(Path(OLD.__file__)),'Protection helper changed')
 require(q['externalOverlapReportSha256']==C.sha(Path(q['externalOverlapReport'])),'Overlap audit changed')
 overlap=private(Path(q['externalOverlapReport']));require(overlap['candidateSetSha256']==q['planSha256']and not overlap['matches'],'Unresolved staged overlap')
 require(q['batch9ReconciliationSha256']==C.sha(Path(q['batch9Reconciliation'])),'Batch9 reconciliation changed')
 prior=private(Path(q['batch9Reconciliation']));require(C.sha(Path(prior['originalManifest']))==prior['originalSha256']and prior['parts']==[]and prior['remoteIds']==[]and prior['uploadAttempts']==[],'Prior unknown upload not reconciled')
 require(q['priorStateSha256']==C.sha(Path(q['priorState'])),'Prior scope state changed')
 plan=private(PLAN);require(q['priorReleasedAllocatedBytes']+plan['scopeAllocatedBytes']<=q['maximumAllocatedBytes'],'Combined owner scope exceeded')
 require(q['foregroundSha256']==C.sha(C.ROOT/'state/current-owner-foreground-production.json'),'Foreground changed')
 require(q['folderId']==H.FOLDER_ID and q['owner']==H.OWNER and q['maximumAllocatedBytes']==4*1024**3,'Destination/scope changed')
 review=private(BASE/'independent-review.json');require(review['status']=='PASS'and review['helperSha256']==q['helperSha256']and review['planSha256']==q['planSha256'],'Independent scope tests required')
 return q

def member(row):
 r=Path(row['path']);require(not r.is_absolute()and'..'not in r.parts and len(r.parts)>=3,'Unsafe path')
 require(r.parts[0].startswith('remotion-')and'toolchain'not in r.parts[0]and r.suffix.lower()in MEDIA,'Only inactive reel media')
 require(not set(r.parts)&{'node_modules','.git','output','out','publish','.cache','.venv'},'Protected directory')
 return H.safe_member(C.WORK,r)

def context_check(rows):
 q=authority();plan=private(PLAN);busy=OLD.active_legacy();protected=set(q['protectedPaths'])|OLD.protection_now()
 for project in {Path(r['path']).parts[0]for r in rows}:
  require(project not in busy,'Live project protected')
  if project.startswith('remotion-auto-'):
   e=plan['eligibility'][project];run=C.read(Path(e['run']));require(run['status']==e['status']and run['status']in {'BLOCKED','FAILED','EDITORIAL_DEFERRED'}and not run.get('producerPhaseActive',False),'Terminal run changed')
 for r in rows:require(str(member(r))not in protected,'New input protection')

def check(row,removed=None,with_hash=True):
 p=member(row);actual=H.signature(p);expected=row['signature'];removed=removed or Counter();key=(expected['dev'],expected['ino'])
 require(all(actual[k]==expected[k]for k in ['dev','ino','size','mtime_ns','mode','uid'])and actual['nlink']==expected['nlink']-removed[key],'Local inode changed')
 require(actual['uid']==os.getuid(),'Wrong owner')
 if with_hash:require(H.hashes(p)==row['hashes'],'Local bytes changed')
 return p

def state():return private(STATE)if STATE.exists()else {'batches':[],'offloadedPaths':[],'releasedAllocatedBytes':0}
def batch(n):
 m=private(BASE/f'batch-{n:03d}.json');require(m['batch']==n and m['requestSha256']==C.sha(REQUEST),'Batch authority differs');return m
def commit(m):save(BASE/f"batch-{m['batch']:03d}.json",m)
def fsync_dir(p):
 fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
 try:os.fsync(fd)
 finally:os.close(fd)

def select_rows():
 q=authority();s=state();require(all(batch(n)['status']=='OFFLOADED'for n in s['batches']),'Unresolved batch retained; no replay')
 require({int(p.stem.split('-')[1])for p in BASE.glob('batch-[0-9][0-9][0-9].json')}==set(s['batches']),'Orphan batch retained; reconcile without replay')
 groups=defaultdict(list);used=set(s['offloadedPaths']);protected=set(q['protectedPaths'])|OLD.protection_now();busy=OLD.active_legacy()
 for x in private(PLAN)['files']:
  if x['relative']not in used:groups[tuple(x['ino'])].append(x)
 rows=[];payload=0;allocated=0
 for group in sorted(groups.values(),key=lambda g:-g[0]['allocated']):
  if len(group)!=group[0]['nlink']or len(rows)+len(group)>MAX_FILES or payload+sum(x['size']for x in group)>LIMIT:continue
  if any(x['path']in protected or x['project']in busy for x in group):continue
  chosen=[]
  try:
   for x in group:
    r={'path':x['relative'],'signature':x['signature'],'size':x['size'],'allocatedBytes':x['allocated'],'scope':x['scope']};p=member(r)
    require(H.signature(p)==r['signature']and r['signature']['uid']==os.getuid()and os.access(p.parent,os.W_OK),'Changed or non-owned original')
    r['hashes']=H.hashes(p);require(H.signature(p)==r['signature'],'Changed while hashing')
    require(r['hashes']['sha256']not in q['protectedHashes'],'Protected content');chosen.append(r)
  except(OSError,ValueError):continue
  rows.extend(chosen);payload+=sum(x['size']for x in group);allocated+=group[0]['allocated']
 require(rows and s['releasedAllocatedBytes']+allocated<=q['maximumAllocatedBytes'],'No bounded eligible files')
 context_check(rows);return rows,payload,allocated

def stage():
 q=authority()
 if shutil.disk_usage(C.WORK).free>=q['targetFreeBytes']:return {'status':'TARGET_REACHED'}
 with H.canonical_idle_guards(archive_lock_held=True):
  rows,size,allocated=select_rows();needed=2*size+1024*MIB
  avail=next(int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines()if l.startswith('MemAvailable:'))
  require(shutil.disk_usage('/dev/shm').free>=needed and avail>=needed,'RAM buffer unavailable')
  s=state();n=len(s['batches'])+1;require(not (BASE/f'batch-{n:03d}.json').exists(),'Existing batch must never be overwritten');folder=Path(tempfile.mkdtemp(prefix='fls-owner-legacy-10gb-v2-',dir='/dev/shm'));folder.chmod(0o700)
  m={'kind':KIND,'batch':n,'requestSha256':C.sha(REQUEST),'status':'STAGING','files':rows,'stageDirectory':str(folder),'parts':[],'createdAt':H.now(),'uniqueAllocatedBytes':allocated};commit(m);s['batches'].append(n);save(STATE,s)
  index={'kind':KIND,'root':str(C.WORK),'files':rows,'batch':n,'restore':'Verify all parts and concatenate TAR parts in order. Restore listed regular members into absent paths only, preserving historical hashes and aliases. Never overwrite current work.'};data=raw(index);require(len(data)<4*MIB,'Index too large');writer=H.SplitWriter(folder,f'fls-owner10gb-v2-20261029-b{n:03d}')
  try:
   with H.guarded_files(member(r)for r in rows)as guard:
    for r in rows:check(r);guard.check(member(r))
    with tarfile.open(fileobj=writer,mode='w|',format=tarfile.PAX_FORMAT)as out:
     for r in rows:
      p=check(r);guard.check(p);info=tarfile.TarInfo(r['path']);info.size=r['size'];info.mode=stat.S_IMODE(r['signature']['mode']);info.mtime=r['signature']['mtime_ns']/1e9
      with p.open('rb')as f:out.addfile(info,f)
     info=tarfile.TarInfo(INDEX);info.size=len(data);info.mode=0o600;out.addfile(info,io.BytesIO(data))
    guard.check()
   writer.close();parts=[{'index':i,'name':p.name,'stagingPath':str(p),'hashes':H.hashes(p),'status':'STAGED'}for i,p in enumerate(writer.files,1)]
   side=folder/f'fls-owner10gb-v2-20261029-b{n:03d}-restore.json';side.write_bytes(data);side.chmod(0o600);parts.append({'index':len(parts)+1,'name':side.name,'stagingPath':str(side),'hashes':H.hashes(side),'status':'STAGED','sidecar':True})
   require(2<=len(parts)<=7,'Part count exceeded');m.update(status='STAGED',parts=parts,restoreIndex=index,restoreIndexSha256=hashlib.sha256(data).hexdigest());commit(m)
   return {'status':'STAGED','batch':n,'files':len(rows),'payloadBytes':size,'allocatedBytes':allocated,'parts':len(parts)}
  finally:writer.close()

def apply(n):
 q=authority();m=batch(n);require(m['status']=='BACKUP_VERIFIED','Full restore required');proof(m);rp=m['restoreProof'];require(rp['status']=='PASS'and(C.NOW()-datetime.fromisoformat(rp['checkedAt'])).total_seconds()<=1800,'Fresh restore required')
 require(sorted(rp['files'],key=lambda x:x['path'])==sorted([{'path':r['path'],'hashes':r['hashes']}for r in m['files']],key=lambda x:x['path']),'Incomplete restore')
 with H.canonical_idle_guards(archive_lock_held=True):
  context_check(m['files']);groups=Counter((r['signature']['dev'],r['signature']['ino'])for r in m['files']);require(all(groups[(r['signature']['dev'],r['signature']['ino'])]==r['signature']['nlink']for r in m['files']),'Incomplete alias group')
  with H.guarded_files(member(r)for r in m['files'])as guard:
   for r in m['files']:check(r);guard.check(member(r))
   locator=BASE/f'batch-{n:03d}-RESTORE.json';save(locator,{'kind':KIND,'manifestPath':str(BASE/f'batch-{n:03d}.json'),'restoreIndex':m['restoreIndex'],'parts':[{k:p[k]for k in ['index','name','hashes','remote_id','remote_url','verifiedAt','verification']}for p in m['parts']]},True)
   for project in {Path(r['path']).parts[0]for r in m['files']}:
    save(C.WORK/project/f'COLD-MEDIA-RESTORE-20261029-V2-B{n:03d}.json',{'manifestPath':str(locator),'manifestSha256':C.sha(locator),'scope':'Only actually unlinked paths in batch durable journal; all code/JSON/masters remain','journal':str(BASE/f'batch-{n:03d}-unlink.jsonl')},True)
   m.update(status='OFFLOADING',restoreLocator=str(locator),restoreLocatorSha256=C.sha(locator),freeBeforeBytes=shutil.disk_usage(C.WORK).free);commit(m);removed=Counter();done=[]
   try:
    with (BASE/f'batch-{n:03d}-unlink.jsonl').open('x')as j:
     os.chmod(j.name,0o600);fsync_dir(BASE)
     for r in m['files']:
      p=check(r,removed,with_hash=False);guard.check();j.write(json.dumps({'event':'unlink-intent','path':r['path'],'sha256':r['hashes']['sha256']})+'\n');j.flush();os.fsync(j.fileno());p.unlink();fsync_dir(p.parent);removed[(r['signature']['dev'],r['signature']['ino'])]+=1;done.append(r['path']);j.write(json.dumps({'event':'unlinked','path':r['path']})+'\n');j.flush();os.fsync(j.fileno())
    guard.check();m.update(status='OFFLOADED',releasedAllocatedBytes=m['uniqueAllocatedBytes'],finishedAt=H.now());s=state();s['offloadedPaths']+=done;s['releasedAllocatedBytes']+=m['uniqueAllocatedBytes'];save(STATE,s)
   finally:m['actuallyRemovedPaths']=done;commit(m)
 for p in m['parts']:stagepath(m,p).unlink()
 Path(m['stageDirectory']).rmdir()
 return {'status':'OFFLOADED','batch':n,'releasedAllocatedBytes':m['uniqueAllocatedBytes'],'freeBytes':shutil.disk_usage(C.WORK).free}

def serve():
 authority()
 with C.lock('archive')as lock:
  require(lock,'Archive busy');a=termios.tcgetattr(sys.stdin);v=a.copy();v[3]&=~(termios.ECHO|termios.ICANON);v[6][termios.VMIN]=1;v[6][termios.VTIME]=0;termios.tcsetattr(sys.stdin,termios.TCSANOW,v)
  print(json.dumps({'status':'READY'}),flush=True)
  try:
   for line in sys.stdin:
    try:
     x=json.loads(line);action=x['action'];authority()
     if action=='exit':break
     result=stage()if action=='stage'else begin(x['batch'],x['part'])if action=='begin'else record(x['batch'],x['part'],x['response'])if action=='record'else verify(x['batch'],x['part'],x['payload'])if action=='verify'else restore_test(x['batch'])if action=='restore-test'else apply(x['batch'])if action=='apply'else {'status':'UNKNOWN_ACTION'}
     print(json.dumps(result),flush=True)
    except Exception as e:print(json.dumps({'status':'HELD','type':type(e).__name__,'reason':re.sub(r'https?://\S+','[URL]',str(e))[:400]}),flush=True)
  finally:termios.tcsetattr(sys.stdin,termios.TCSANOW,a)

def raw(v):return (json.dumps(v,sort_keys=True,separators=(',',':'))+'\n').encode()

def save(p,v,exclusive=False):
    p.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    require(p.parent.resolve()==p.parent and p.parent.stat().st_uid==os.getuid(),'Unsafe journal parent')
    if exclusive:H._exclusive_bytes(p,raw(v))
    else:H.save(p,v)

def part_of(m,i):
    matches=[p for p in m['parts']if p['index']==i];require(len(matches)==1,'Unknown part');return matches[0]

def stagepath(m,p):
    f=Path(p['stagingPath']);d=Path(m['stageDirectory']);require(d.parent==Path('/dev/shm')and d.name.startswith('fls-owner-legacy-')and d.resolve()==d and f.parent==d and f.name==p['name']and f.resolve()==f and H.hashes(f)==p['hashes'],'RAM stage changed');return f

def begin(n,i):
    authority();m=batch(n);p=part_of(m,i);require(not p.get('uploadAttemptAt')and not p.get('remote_id'),'Attempt already exists; never replay upload');f=stagepath(m,p)
    p.update(uploadAttemptAt=H.now(),status='UPLOAD_ATTEMPTED');commit(m)
    return {'file_uri':str(f),'file_name':p['name'],'mime_type':'application/json'if p.get('sidecar')else'application/octet-stream','parent_folder_id':H.FOLDER_ID}

def record(n,i,response):
    authority();m=batch(n);p=part_of(m,i);rid=response.get('id');require(p.get('uploadAttemptAt')and response.get('success')is True and re.fullmatch(r'[A-Za-z0-9_-]{10,200}',rid or'')and response.get('title',response.get('name'))==p['name']and response.get('parent_id',response.get('parent_folder_id'))==H.FOLDER_ID,'Actual upload identity differs');require(p.get('remote_id')in(None,rid),'Different ID already exists')
    p.update(status='UPLOADED',remote_id=rid,remote_url=f'https://drive.google.com/file/d/{rid}/view',actualUploadResponse=response,uploadedAt=H.now());commit(m);return {'status':'UPLOADED','remote_id':rid}

def verify(n,i,payload):
    authority();m=batch(n);p=part_of(m,i);require(p.get('remote_id'),'No durable remote ID');meta=payload['metadata'];f=payload['fetch'];H.check_metadata(meta,p)
    require(f.get('id')==p['remote_id']and f.get('parent_ids')==[H.FOLDER_ID]and int(f.get('file_size_bytes',-1))==p['hashes']['size'],'Fetch identity differs')
    measured=H.digest(H.streamed_chunks(f['file_uri']['download_url'],p['hashes']['size']));require(measured==p['hashes'],'Full cloud SHA256/MD5 readback differs')
    p.update(status='VERIFIED',verifiedAt=H.now(),verification={'kind':'private_complete_streamed_sha256_md5','metadata':meta,'fetchIdentity':{k:f.get(k)for k in ['id','parent_ids','file_size_bytes']},'hashes':measured});commit(m);return {'status':'VERIFIED','batch':n,'part':i,'remote_id':p['remote_id']}

def proof(m):
    require(2<=len(m['parts'])<=7 and m['parts'][-1].get('sidecar')is True,'Complete data and restore sidecar required')
    for p in m['parts']:
        require(p['status']=='VERIFIED'and(C.NOW()-datetime.fromisoformat(p['verifiedAt'])).total_seconds()<=1800,'Fresh complete readback required')
        H.check_metadata(p['verification']['metadata'],p);require(p['verification']['hashes']==p['hashes'],'Proof hash mismatch')

def restore_test(n):
    authority();m=batch(n);proof(m);data=raw(m['restoreIndex']);require(hashlib.sha256(data).hexdigest()==m['restoreIndexSha256'],'Restore index changed')
    reader_module=C.module('fls_owner_cold_parts_reader',C.ROOT/'scripts/private_working_history.py');reader=reader_module._PartsReader([stagepath(m,p)for p in m['parts']if not p.get('sidecar')]);expected={r['path']:r for r in m['files']};seen=set();observed=[]
    try:
        with tarfile.open(fileobj=reader,mode='r|')as arc:
            for item in arc:
                require(item.isfile()and not item.issym()and not item.islnk()and item.name not in seen and(item.name in expected or item.name==INDEX),'Unexpected TAR member');seen.add(item.name);source=arc.extractfile(item);require(source is not None,'Missing member data')
                if item.name==INDEX:require(source.read()==data,'Embedded restore index mismatch');continue
                row=expected[item.name];require(item.size==row['hashes']['size'],'Member size differs');measured=H.digest(iter(lambda:source.read(MIB),b''));require(measured==row['hashes'],'Restored member hashes differ');observed.append({'path':item.name,'hashes':measured})
        require(seen==set(expected)|{INDEX},'Missing TAR members')
    finally:reader.close()
    require(stagepath(m,m['parts'][-1]).read_bytes()==data,'Separate sidecar differs');m['restoreProof']={'status':'PASS','method':'full_TAR_member_streamed_restoration_SHA256_MD5','checkedAt':H.now(),'files':observed,'indexSha256':m['restoreIndexSha256']};m['status']='BACKUP_VERIFIED';commit(m);return {'status':'BACKUP_VERIFIED','batch':n,'restoredMembers':len(observed)}
if __name__=='__main__':
 require(sys.argv[1:]==['serve'],'Foreground serve only');serve()
