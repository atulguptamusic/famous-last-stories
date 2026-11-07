"""Foreground, owner-requested legacy-media cold storage; no scheduler or social uploader.

Uses the existing archive lock, idle guards, kernel leases, private Drive identity
checks and streamed SHA256/MD5 verifier. Original helper and historical seals stay
unchanged. Each new batch has durable one-attempt upload journals and a full RAM
restore test before any local unlink. Never handles auto projects, images, code,
JSON, current masters, active projects, or cross-project source inputs.
"""
from pathlib import Path
from contextlib import ExitStack
from datetime import datetime, timezone
import sys, os, json, stat, hashlib, shutil, tempfile, tarfile, io, time, re, termios
import control as C

BASE=C.ROOT/'state/storage-owner-20261022'
REQUEST=BASE/'cold-storage-request.json'
PLAN=BASE/'legacy-cold-plan.json'
STATE=BASE/'cold-storage-state.json'
H=C.module('fls_owner_cold_archive_primitives',C.ROOT/'storage/archive.py')
KIND='owner_legacy_media_cold_storage_v1'
INDEX='LEGACY-MEDIA-RESTORE.json'
MIB=1024**2
LIMIT=440*MIB
MEDIA={'.mp4','.m4v','.mkv','.webm','.mov','.wav','.mp3','.m4a','.flac','.aac','.ogg'}
ALLOWED={'public','source','sources','raw','assets','audio','clips','review','render','revisions','repair','history','qa'}

def require(v,why):
    if not v:raise ValueError(why)

def raw(v):return (json.dumps(v,sort_keys=True,separators=(',',':'))+'\n').encode()

def save(p,v,exclusive=False):
    p.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    require(p.parent.resolve()==p.parent and p.parent.stat().st_uid==os.getuid(),'Unsafe journal parent')
    if exclusive:H._exclusive_bytes(p,raw(v))
    else:H.save(p,v)

def private(p):
    s=p.lstat();require(stat.S_ISREG(s.st_mode)and s.st_uid==os.getuid()and s.st_nlink==1 and stat.S_IMODE(s.st_mode)==0o600,'Private regular journal required')
    return json.loads(C._owned_request_bytes(p,BASE,8*MIB,'Owner cold-storage journal'))

def authority():
    q=private(REQUEST);now=C.NOW();start=datetime.fromisoformat(q['requestedAt']);end=datetime.fromisoformat(q['expiresAt'])
    require(q.get('kind')==KIND and q.get('authorized')is True and q.get('ownerInstruction')=='post ringo reel and then fix storage issue make atleast 7-8 gb free','Owner scope differs')
    require(start.tzinfo and end.tzinfo and start<=now<end and 0<(end-start).total_seconds()<=86400,'Owner request expired')
    require(q['planSha256']==C.sha(PLAN)and q['helperSha256']==C.sha(Path(__file__))and q['archiveHelperSha256']==C.sha(C.ROOT/'storage/archive.py'),'Frozen plan or helper changed')
    require(q['folderId']==H.FOLDER_ID and q['owner']==H.OWNER and q['targetFreeBytes']==8000000000 and q['maximumPayloadBytes']<=7*1024**3,'Bounds or destination differs')
    require(q['authorizationSha256']==C.sha(C.ROOT/'config/authorization.json')and C.settings()['enabled']is True,'Standing authorization changed')
    return q

def member(row):
    r=Path(row['path']);require(not r.is_absolute()and'..'not in r.parts and len(r.parts)>=3,'Unsafe member')
    require(r.parts[0].startswith('remotion-')and not r.parts[0].startswith('remotion-auto-')and'toolchain'not in r.parts[0]and r.parts[1]in ALLOWED,'Only frozen legacy media scope allowed')
    require(r.suffix.lower()in MEDIA and not any(x in r.parts for x in ['node_modules','.git','publish','output','out','dist','.cache','.venv']),'Protected member class')
    require(not any(x in r.name.lower()for x in ['final','master','delivery','reel']),'Possible master protected')
    p=H.safe_member(C.WORK,r);require(p.parent.is_dir(),'Missing parent');return p

def active_legacy():
    busy=set()
    for pd in Path('/proc').glob('[0-9]*'):
        try:
            if pd.stat().st_uid!=os.getuid():continue
            cwd=Path(os.readlink(pd/'cwd'))
            if cwd.is_relative_to(C.WORK):busy.add(cwd.relative_to(C.WORK).parts[0])
        except(OSError,ValueError,IndexError):continue
    return busy

def protection_now():
    """Retain current delivery assets and any absolute cross-project input path."""
    protected=set()
    def strings(v):
        if isinstance(v,str):yield v
        elif isinstance(v,list):
            for x in v:yield from strings(x)
        elif isinstance(v,dict):
            for x in v.values():yield from strings(x)
    for project in C.WORK.iterdir():
        if not project.is_dir()or project.is_symlink():continue
        for rel in ['research/sources.json','src/timeline.json','delivery.json','qa/production-provenance.json']:
            f=project/rel
            if not f.is_file()or f.stat().st_size>=8*MIB:continue
            try:value=json.loads(f.read_text())
            except(ValueError,UnicodeError):continue
            for s in strings(value):
                if len(s)>=4096 or '\n'in s:continue
                if s.startswith(str(C.WORK)+'/'):protected.add(str(Path(s).resolve()))
                elif '..'in Path(s).parts and not s.startswith(('https:','http:')):
                    candidate=(project/s).resolve()
                    if candidate.is_relative_to(C.WORK):protected.add(str(candidate))
                if rel=='delivery.json'and not s.startswith(('https:','http:')):
                    try:
                        candidate=(project/s).resolve()
                        if candidate.is_relative_to(project)and candidate.is_file()and candidate.suffix.lower()in MEDIA:protected.add(str(candidate))
                    except(OSError,ValueError):pass
    pins=C.ROOT/'state/retained-production-inputs.json'
    if pins.is_file():
        for row in json.loads(pins.read_text()).get('sources',[]):protected.add(str(Path(row['path']).resolve()))
    return protected

def check(row,with_hash=True):
    p=member(row);s=H.signature(p)
    require(s==row['signature']and s['uid']==os.getuid()and s['nlink']==1,'Local input changed or became shared')
    require(s['size']>=256*1024 and time.time()-s['mtime_ns']/1e9>=14*86400,'Recent input protected')
    require(Path(row['path']).parts[0]not in active_legacy(),'Live legacy project protected')
    if with_hash:require(H.hashes(p)==row['hashes'],'Local bytes changed')
    return p

def state():return private(STATE)if STATE.exists()else {'kind':KIND,'batches':[],'offloadedPaths':[],'releasedAllocatedBytes':0}

def batch(n):
    m=private(BASE/f'batch-{n:03d}.json');require(m['batch']==n and m['requestSha256']==C.sha(REQUEST),'Batch authority differs');return m

def commit(m):save(BASE/f"batch-{m['batch']:03d}.json",m)

def stage():
    q=authority();s=state()
    require(all(batch(n)['status']=='OFFLOADED'for n in s['batches']),'Previous batch unresolved; no replay')
    if shutil.disk_usage(C.WORK).free>=q['targetFreeBytes']:return {'status':'TARGET_REACHED','freeBytes':shutil.disk_usage(C.WORK).free}
    used=set(s['offloadedPaths']);rows=[];size=0;skipped=[]
    protected=set(q['protectedPaths'])|protection_now();busy=active_legacy()
    for original in private(PLAN)['files']:
        if original['path']in used or str(C.WORK/original['path'])in protected:continue
        if original['path'].split('/')[0]in busy:continue
        if size+original['size']>LIMIT:continue
        try:
            p=member(original);require(H.signature(p)==original['signature'],'Frozen candidate changed')
            row=dict(original,hashes=H.hashes(p));require(H.signature(p)==row['signature'],'Candidate changed while hashing')
            if row['hashes']['sha256']in q['protectedVideoHashes']:continue
            rows.append(row);size+=row['size']
        except(OSError,ValueError):skipped.append(original['path'])
        if len(rows)>=1024:break
    require(rows and size<=LIMIT,'No remaining eligible legacy media')
    require(s['releasedAllocatedBytes']+sum(r['allocatedBytes']for r in rows)<=q['maximumPayloadBytes'],'Owner total budget exceeded')
    needed=size+8*MIB+512*MIB
    available=next(int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines()if l.startswith('MemAvailable:'))
    require(shutil.disk_usage('/dev/shm').free>=needed and available>=needed,'RAM reserve unavailable')
    n=len(s['batches'])+1;folder=Path(tempfile.mkdtemp(prefix=f'fls-owner-legacy-{n:03d}-',dir='/dev/shm'));folder.chmod(0o700)
    m={'kind':KIND,'batch':n,'requestSha256':C.sha(REQUEST),'status':'STAGING','files':rows,'stageDirectory':str(folder),'parts':[],'createdAt':H.now(),'skippedChanged':skipped}
    commit(m);s['batches'].append(n);save(STATE,s)
    index={'kind':KIND,'batch':n,'root':str(C.WORK),'requestSha256':m['requestSha256'],'files':rows,'restore':'Verify every TAR part and this index. Concatenate data parts in index order; extract only listed regular files into an empty directory and verify each SHA256 and MD5 before restoring an absent original path. Never overwrite live media.'}
    data=raw(index);require(len(data)<2*MIB,'Restore index too large');writer=H.SplitWriter(folder,f'fls-legacy-cold-20261022-b{n:03d}')
    try:
        with H.canonical_idle_guards(archive_lock_held=True),H.guarded_files(member(r)for r in rows)as guard:
            for row in rows:check(row)
            with tarfile.open(fileobj=writer,mode='w|',format=tarfile.PAX_FORMAT)as out:
                for row in rows:
                    p=check(row);guard.check(p);info=tarfile.TarInfo(row['path']);info.size=row['size'];info.mode=stat.S_IMODE(row['signature']['mode']);info.mtime=row['signature']['mtime_ns']/1e9
                    with p.open('rb')as source:out.addfile(info,source)
                    guard.check(p)
                ti=tarfile.TarInfo(INDEX);ti.size=len(data);ti.mode=0o600;out.addfile(ti,io.BytesIO(data))
            guard.check()
            for row in rows:check(row)
        writer.close();parts=[{'index':i,'name':p.name,'stagingPath':str(p),'hashes':H.hashes(p),'status':'STAGED'}for i,p in enumerate(writer.files,1)]
        side=folder/f'fls-legacy-cold-20261022-b{n:03d}-restore.json';side.write_bytes(data);side.chmod(0o600);parts.append({'index':len(parts)+1,'name':side.name,'stagingPath':str(side),'hashes':H.hashes(side),'status':'STAGED','sidecar':True})
        m.update(status='STAGED',parts=parts,restoreIndex=index,restoreIndexSha256=hashlib.sha256(data).hexdigest(),stagedAt=H.now());commit(m)
        return {'status':'STAGED','batch':n,'files':len(rows),'payloadBytes':size,'parts':len(parts)}
    except BaseException:
        writer.close();raise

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

def apply(n):
    authority();m=batch(n);require(m['status']=='BACKUP_VERIFIED','Verified restore required');proof(m);rp=m['restoreProof'];require(rp['status']=='PASS'and(C.NOW()-datetime.fromisoformat(rp['checkedAt'])).total_seconds()<=1800,'Fresh restore proof required');require(sorted(rp['files'],key=lambda r:r['path'])==sorted([{'path':r['path'],'hashes':r['hashes']}for r in m['files']],key=lambda r:r['path']),'Incomplete member restore proof')
    with H.canonical_idle_guards(archive_lock_held=True),H.guarded_files(member(r)for r in m['files'])as guard:
        protected=set(private(REQUEST)['protectedPaths'])|protection_now()
        require(not any(str(member(r))in protected for r in m['files']),'A current delivery or cross-project input now protects this batch')
        for r in m['files']:check(r);guard.check(member(r))
        locator=BASE/f"batch-{n:03d}-RESTORE.json";require(not locator.exists(),'Offload already reserved; reconcile without replay');save(locator,{'kind':KIND,'status':'VERIFIED_PRIVATE_COLD_BACKUP','manifestPath':str(BASE/f'batch-{n:03d}.json'),'root':str(C.WORK),'restoreIndex':m['restoreIndex'],'parts':[{k:p[k]for k in ['index','name','hashes','remote_id','remote_url','verifiedAt','verification']}for p in m['parts']]},True)
        m.update(status='OFFLOADING',freeBeforeBytes=shutil.disk_usage(C.WORK).free,restoreLocator=str(locator),restoreLocatorSha256=C.sha(locator));commit(m)
        for r in m['files']:
            p=check(r);guard.check(p);r['offloadStartedAt']=H.now();commit(m);guard.check(p);p.unlink();fd=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY)
            try:os.fsync(fd)
            finally:os.close(fd)
            r['offloadedAt']=H.now();commit(m)
        guard.check();m.update(status='OFFLOADED',finishedAt=H.now(),releasedAllocatedBytes=sum(r['allocatedBytes']for r in m['files']),freeAfterBytes=shutil.disk_usage(C.WORK).free);commit(m)
        s=state();s['offloadedPaths']+= [r['path']for r in m['files']];s['releasedAllocatedBytes']+=m['releasedAllocatedBytes'];s['updatedAt']=H.now();save(STATE,s)
    for p in m['parts']:stagepath(m,p).unlink()
    Path(m['stageDirectory']).rmdir()
    return {'status':'OFFLOADED','batch':n,'files':len(m['files']),'releasedAllocatedBytes':m['releasedAllocatedBytes'],'totalReleasedAllocatedBytes':s['releasedAllocatedBytes'],'freeBytes':shutil.disk_usage(C.WORK).free}

def serve():
    authority();start=time.monotonic()
    with C.lock('archive')as acquired:
        require(acquired,'Existing archive coordinator busy')
        quiet=None
        if sys.stdin.isatty():
            quiet=termios.tcgetattr(sys.stdin);v=quiet.copy();v[3]&=~termios.ECHO;termios.tcsetattr(sys.stdin,termios.TCSANOW,v)
        print(json.dumps({'status':'READY','mode':'foreground_storage_only','archiveLockHeld':True,'pid':os.getpid()}),flush=True)
        try:
            for line in sys.stdin:
                try:
                    require(time.monotonic()-start<3*3600,'Foreground storage window expired');x=json.loads(line);action=x['action']
                    if action=='exit':print(json.dumps({'status':'CLOSED'}),flush=True);break
                    result=stage()if action=='stage'else begin(x['batch'],x['part'])if action=='begin'else record(x['batch'],x['part'],x['response'])if action=='record'else verify(x['batch'],x['part'],x['payload'])if action=='verify'else restore_test(x['batch'])if action=='restore-test'else apply(x['batch'])if action=='apply'else {'status':'UNKNOWN_ACTION'}
                    print(json.dumps(result),flush=True)
                except Exception as e:
                    reason=re.sub(r'https?://\S+','[URL omitted]',str(e));print(json.dumps({'status':'HELD','errorType':type(e).__name__,'reason':reason[:1000]}),flush=True)
        finally:
            if quiet is not None:termios.tcsetattr(sys.stdin,termios.TCSANOW,quiet)

if __name__=='__main__':
    require(sys.argv[1:]==['serve'],'Only explicit foreground serve is supported');serve()
