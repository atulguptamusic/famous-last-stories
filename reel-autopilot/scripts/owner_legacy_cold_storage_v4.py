"""Disjoint cold batches with 30MiB parts; unresolved original upload stays held.

No batch6 original is removed or uploaded again. Future batches select different
files, with unchanged identity, private byte-readback, restore and lease checks.
New payloads are <=140MiB and data parts <=30MiB, below original bounds.
"""
from pathlib import Path
import os,json,time,termios,sys,re,tempfile,tarfile,io,hashlib,shutil
import owner_legacy_cold_storage_v3 as P
V=P.V
AMENDMENT=V.BASE/'small-disjoint-transfer-execution.json'
OLD_PROTECTION=V.protection_now
LIMIT=140*V.MIB
PART=30*V.MIB

def authority():
    q=P.authority();a=V.private(AMENDMENT)
    V.require(a['originalRequestSha256']==V.C.sha(V.REQUEST)and a['previousExecutorSha256']==V.C.sha(Path(P.__file__))and a['executorSha256']==V.C.sha(Path(__file__)),'Small transfer binding changed')
    V.require(a['quarantinedBatch']==6 and a['unknownUploadReplayAllowed']is False and a['maximumNewBatchBytes']==LIMIT and a['maximumNewPartBytes']==PART,'Transfer scope differs')
    held=V.batch(6);V.require(held['status']=='QUARANTINED_UNRESOLVED_UPLOAD'and all((V.C.WORK/r['path']).exists()for r in held['files']),'Unresolved originals must remain local')
    return q

def protection_now():
    return OLD_PROTECTION()|{str(V.C.WORK/r['path'])for r in V.batch(6)['files']}

V.protection_now=protection_now

class Writer:
    def __init__(self,directory,prefix):self.directory=directory;self.prefix=prefix;self.files=[];self.f=None;self.used=0
    def write(self,b):
        size=len(b);pos=0
        while pos<size:
            if self.f is None or self.used==PART:
                if self.f:self.f.close()
                p=self.directory/(self.prefix+'.tar.part-'+str(len(self.files)+1).zfill(3));fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600);self.f=os.fdopen(fd,'wb');self.files.append(p);self.used=0
            take=min(PART-self.used,size-pos);self.f.write(b[pos:pos+take]);self.used+=take;pos+=take
        return size
    def flush(self):
        if self.f:self.f.flush()
    def close(self):
        if self.f:self.f.close();self.f=None

def stage():
    q=authority();s=V.state()
    V.require(all(V.batch(n)['status']in {'OFFLOADED','QUARANTINED_UNRESOLVED_UPLOAD'}for n in s['batches']),'Previous non-quarantined batch unresolved')
    if shutil.disk_usage(V.C.WORK).free>=q['targetFreeBytes']:return {'status':'TARGET_REACHED','freeBytes':shutil.disk_usage(V.C.WORK).free}
    used=set(s['offloadedPaths']);protected=set(q['protectedPaths'])|protection_now();busy=V.active_legacy();rows=[];size=0
    for original in V.private(V.PLAN)['files']:
        if original['path']in used or str(V.C.WORK/original['path'])in protected or original['path'].split('/')[0]in busy:continue
        if size+original['size']>LIMIT:continue
        try:
            p=V.member(original);V.require(V.H.signature(p)==original['signature']and P.writable_parent(p),'Changed or protected candidate');row=dict(original,hashes=V.H.hashes(p));V.require(V.H.signature(p)==row['signature'],'Candidate changed')
            if row['hashes']['sha256']in q['protectedVideoHashes']:continue
            rows.append(row);size+=row['size']
        except(OSError,ValueError):continue
        if len(rows)>=1024:break
    V.require(rows and size<=LIMIT,'No remaining eligible legacy media')
    used_payload=sum(sum(r['size']for r in V.batch(n)['files'])for n in s['batches']);V.require(used_payload+size<=q['maximumPayloadBytes'],'Original owner total budget exceeded')
    needed=size+8*V.MIB+512*V.MIB;available=next(int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines()if l.startswith('MemAvailable:'))
    V.require(shutil.disk_usage('/dev/shm').free>=needed and available>=needed,'RAM reserve unavailable')
    with V.H.canonical_idle_guards(archive_lock_held=True):
        n=max(s['batches'],default=0)+1;directory=Path(tempfile.mkdtemp(prefix=f'fls-owner-legacy-{n:03d}-',dir='/dev/shm'));directory.chmod(0o700)
        m={'kind':V.KIND,'batch':n,'requestSha256':V.C.sha(V.REQUEST),'status':'STAGING','files':rows,'stageDirectory':str(directory),'parts':[],'createdAt':V.H.now(),'transportProfile':{'maximumBatchBytes':LIMIT,'maximumDataPartBytes':PART,'quarantineExcludedBatch':6}};V.commit(m);s['batches'].append(n);V.save(V.STATE,s)
        index={'kind':V.KIND,'batch':n,'root':str(V.C.WORK),'requestSha256':m['requestSha256'],'files':rows,'restore':'Verify every part. Concatenate data TAR parts in numeric order; extract only listed regular members into an empty directory. Verify size, SHA256 and MD5 before restoring an absent original path; never overwrite live work.'};data=V.raw(index);V.require(len(data)<2*V.MIB,'Restore index too large');writer=Writer(directory,f'fls-legacy-cold-20261022-b{n:03d}')
        try:
            with V.H.guarded_files(V.member(r)for r in rows)as guard:
                for r in rows:V.check(r);guard.check(V.member(r))
                with tarfile.open(fileobj=writer,mode='w|',format=tarfile.PAX_FORMAT)as out:
                    for r in rows:
                        p=V.check(r);guard.check(p);info=tarfile.TarInfo(r['path']);info.size=r['size'];info.mode=r['signature']['mode']&0o777;info.mtime=r['signature']['mtime_ns']/1e9
                        with p.open('rb')as src:out.addfile(info,src)
                        guard.check(p)
                    info=tarfile.TarInfo(V.INDEX);info.size=len(data);info.mode=0o600;out.addfile(info,io.BytesIO(data))
                guard.check()
            writer.close();parts=[{'index':i,'name':f.name,'stagingPath':str(f),'hashes':V.H.hashes(f),'status':'STAGED'}for i,f in enumerate(writer.files,1)];side=directory/f'fls-legacy-cold-20261022-b{n:03d}-restore.json';side.write_bytes(data);side.chmod(0o600);parts.append({'index':len(parts)+1,'name':side.name,'stagingPath':str(side),'hashes':V.H.hashes(side),'status':'STAGED','sidecar':True});V.require(2<=len(parts)<=7,'Original part-count bound exceeded');m.update(status='STAGED',parts=parts,restoreIndex=index,restoreIndexSha256=hashlib.sha256(data).hexdigest(),stagedAt=V.H.now());V.commit(m)
            return {'status':'STAGED','batch':n,'files':len(rows),'payloadBytes':size,'parts':len(parts)}
        finally:writer.close()

def serve():
    authority();start=time.monotonic()
    with V.C.lock('archive')as acquired:
        V.require(acquired,'Existing archive coordinator busy');original=None
        if sys.stdin.isatty():
            original=termios.tcgetattr(sys.stdin);a=original.copy();a[3]&=~(termios.ECHO|termios.ICANON);a[6][termios.VMIN]=1;a[6][termios.VTIME]=0;termios.tcsetattr(sys.stdin,termios.TCSANOW,a)
        print(json.dumps({'status':'READY','executor':'v4','archiveLockHeld':True,'pid':os.getpid()}),flush=True)
        try:
            for line in sys.stdin:
                try:
                    V.require(time.monotonic()-start<3*3600,'Storage window expired');authority();x=json.loads(line);action=x['action']
                    if action=='exit':print(json.dumps({'status':'CLOSED'}),flush=True);break
                    result=stage()if action=='stage'else V.begin(x['batch'],x['part'])if action=='begin'else V.record(x['batch'],x['part'],x['response'])if action=='record'else P.P.verify_many(x['batch'],x['jobs'])if action=='verify-many'else V.verify(x['batch'],x['part'],x['payload'])if action=='verify'else V.restore_test(x['batch'])if action=='restore-test'else P.finish(x['batch'])if action=='apply'else{'status':'UNKNOWN_ACTION'}
                    print(json.dumps(result),flush=True)
                except Exception as e:
                    reason=re.sub(r'https?://\S+','[URL omitted]',str(e));print(json.dumps({'status':'HELD','errorType':type(e).__name__,'reason':reason[:1000]}),flush=True)
        finally:
            if original is not None:termios.tcsetattr(sys.stdin,termios.TCSANOW,original)

if __name__=='__main__':
    V.require(sys.argv[1:]==['serve'],'Only foreground serve supported');serve()
