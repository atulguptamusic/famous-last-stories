"""Versioned foreground executor: unchanged v1 guards, three parallel full readbacks.

No uploader lives here. V1 code, original request, plan and prior batch journals
are retained. Independent network reads run concurrently; only the main thread
updates the one current manifest. Every byte, private-owner check, restore test,
canonical lock and kernel lease is still required.
"""
import sys, os, json, time, termios, re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
import owner_legacy_cold_storage_v1 as V

AMENDMENT=V.BASE/'parallel-readback-execution.json'

def authority():
    q=V.authority();a=V.private(AMENDMENT)
    V.require(a['originalRequestSha256']==V.C.sha(V.REQUEST)and a['originalHelperSha256']==V.C.sha(Path(V.__file__))and a['executorSha256']==V.C.sha(Path(__file__)),'Versioned execution binding changed')
    V.require(a['readbackConcurrency']==3 and a['newUploadAuthority']is False and a['scopeChanged']is False and a['allOriginalChecksRetained']is True,'Execution amendment scope differs')
    return q

def download_checked(p,payload):
    meta=payload['metadata'];f=payload['fetch'];V.H.check_metadata(meta,p)
    V.require(f.get('id')==p['remote_id']and f.get('parent_ids')==[V.H.FOLDER_ID]and int(f.get('file_size_bytes',-1))==p['hashes']['size'],'Fetch identity differs')
    measured=V.H.digest(V.H.streamed_chunks(f['file_uri']['download_url'],p['hashes']['size']))
    V.require(measured==p['hashes'],'Full cloud SHA256/MD5 readback differs')
    return measured

def verify_many(n,jobs):
    authority();m=V.batch(n);V.require(1<=len(jobs)<=7 and len({j['part']for j in jobs})==len(jobs),'Unique bounded part list required')
    def read(j):
        p=V.part_of(m,j['part']);V.require(p.get('remote_id')and p.get('uploadAttemptAt'),'Durable actual upload ID required')
        return j,download_checked(p,j['payload'])
    verified=[];failures=[]
    with ThreadPoolExecutor(max_workers=3)as pool:
        futures={pool.submit(read,j):j['part']for j in jobs}
        for future in as_completed(futures):
            try:
                j,measured=future.result();p=V.part_of(m,j['part']);f=j['payload']['fetch'];p.update(status='VERIFIED',verifiedAt=V.H.now(),verification={'kind':'private_complete_streamed_sha256_md5','metadata':j['payload']['metadata'],'fetchIdentity':{k:f.get(k)for k in ['id','parent_ids','file_size_bytes']},'hashes':measured,'executorSha256':V.C.sha(Path(__file__)),'readbackConcurrency':3});V.commit(m);verified.append(j['part'])
                print(json.dumps({'status':'PART_VERIFIED','batch':n,'part':j['part']}),flush=True)
            except Exception as e:failures.append({'part':futures[future],'errorType':type(e).__name__})
    return {'status':'VERIFIED'if not failures else'HELD','batch':n,'verifiedParts':sorted(verified),'failures':failures}

def serve():
    authority();start=time.monotonic()
    with V.C.lock('archive')as acquired:
        V.require(acquired,'Existing archive coordinator busy');original=None
        if sys.stdin.isatty():
            original=termios.tcgetattr(sys.stdin);attrs=original.copy();attrs[3]&=~(termios.ECHO|termios.ICANON);attrs[6][termios.VMIN]=1;attrs[6][termios.VTIME]=0;termios.tcsetattr(sys.stdin,termios.TCSANOW,attrs)
        print(json.dumps({'status':'READY','mode':'foreground_storage_only','archiveLockHeld':True,'executor':'v2','pid':os.getpid()}),flush=True)
        try:
            for line in sys.stdin:
                try:
                    V.require(time.monotonic()-start<3*3600,'Storage execution window expired');authority();x=json.loads(line);action=x['action']
                    if action=='exit':print(json.dumps({'status':'CLOSED'}),flush=True);break
                    result=V.stage()if action=='stage'else V.begin(x['batch'],x['part'])if action=='begin'else V.record(x['batch'],x['part'],x['response'])if action=='record'else verify_many(x['batch'],x['jobs'])if action=='verify-many'else V.verify(x['batch'],x['part'],x['payload'])if action=='verify'else V.restore_test(x['batch'])if action=='restore-test'else V.apply(x['batch'])if action=='apply'else{'status':'UNKNOWN_ACTION'}
                    print(json.dumps(result),flush=True)
                except Exception as e:
                    reason=re.sub(r'https?://\S+','[URL omitted]',str(e));print(json.dumps({'status':'HELD','errorType':type(e).__name__,'reason':reason[:1000]}),flush=True)
        finally:
            if original is not None:termios.tcsetattr(sys.stdin,termios.TCSANOW,original)

if __name__=='__main__':
    V.require(sys.argv[1:]==['serve'],'Only foreground serve supported');serve()
