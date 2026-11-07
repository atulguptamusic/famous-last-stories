"""V2 foreground executor with stronger directory protection and truthful partial resume.

Never chmods media or existing directories. An inaccessible, newly referenced or
active path remains local. Previously completed unlinks retain their original
timestamps; only verified remaining members can be removed. Original helpers,
requests, upload IDs and failure snapshots are preserved.
"""
from pathlib import Path
from datetime import datetime
import os, json, shutil, sys, time, termios, re
import owner_legacy_cold_storage_v2 as P
V=P.V
AMENDMENT=V.BASE/'directory-protection-execution.json'
ORIGINAL_PROTECTION=V.protection_now

def authority():
    q=P.authority();a=V.private(AMENDMENT)
    V.require(a['originalRequestSha256']==V.C.sha(V.REQUEST)and a['previousExecutorSha256']==V.C.sha(Path(P.__file__))and a['executorSha256']==V.C.sha(Path(__file__)),'Directory-protection execution binding changed')
    V.require(a['permissionExpansionAllowed']is False and a['newUploadAuthority']is False and a['allOriginalChecksRetained']is True,'Protection amendment differs')
    return q

def writable_parent(path):
    return path.parent.stat().st_uid==os.getuid()and os.access(path.parent,os.W_OK|os.X_OK)

def protection_now():
    result=ORIGINAL_PROTECTION();s=V.state()
    result.update(str(V.C.WORK/p)for p in s.get('retainedPaths',[]))
    for row in V.private(V.PLAN)['files']:
        p=V.C.WORK/row['path']
        if p.exists()and not writable_parent(p):result.add(str(p))
    return result

V.protection_now=protection_now

def finish(n):
    authority();m=V.batch(n)
    V.require(m['status']in {'BACKUP_VERIFIED','OFFLOADING'},'Unfinished verified batch required')
    V.proof(m);rp=m['restoreProof'];V.require(rp['status']=='PASS'and 0<=(V.C.NOW()-datetime.fromisoformat(rp['checkedAt'])).total_seconds()<=1800,'Fresh restore proof required')
    V.require(sorted(rp['files'],key=lambda r:r['path'])==sorted([{'path':r['path'],'hashes':r['hashes']}for r in m['files']],key=lambda r:r['path']),'Full member restore proof differs')
    with V.H.canonical_idle_guards(archive_lock_held=True):
        protected=set(V.private(V.REQUEST)['protectedPaths'])|protection_now();busy=V.active_legacy();pending=[]
        for row in m['files']:
            p=V.member(row)
            if row.get('offloadedAt'):
                V.require(not p.exists(),'Completed original unexpectedly reappeared');continue
            if not p.exists():
                V.require(row.get('offloadStartedAt'),'Unreserved absent member');row['offloadedAt']=V.H.now();row['reconciledAbsentAfterDurableStart']=True;continue
            reason='parent_not_owned_or_writable'if not writable_parent(p)else'current_delivery_or_input'if str(p)in protected else'active_project'if Path(row['path']).parts[0]in busy else None
            if reason:
                row['retainedLocally']=True;row['retentionReason']=reason;continue
            V.check(row);pending.append(row)
        locator=V.BASE/f'batch-{n:03d}-RESTORE.json'
        if locator.exists():V.require(m.get('restoreLocatorSha256')==V.C.sha(locator),'Existing restore locator changed')
        else:
            V.save(locator,{'kind':V.KIND,'status':'VERIFIED_PRIVATE_COLD_BACKUP','manifestPath':str(V.BASE/f'batch-{n:03d}.json'),'root':str(V.C.WORK),'restoreIndex':m['restoreIndex'],'parts':[{k:p[k]for k in ['index','name','hashes','remote_id','remote_url','verifiedAt','verification']}for p in m['parts']],'executorSha256':V.C.sha(Path(__file__))},True)
            m.update(restoreLocator=str(locator),restoreLocatorSha256=V.C.sha(locator))
        before=shutil.disk_usage(V.C.WORK).free
        with V.H.guarded_files(V.member(row)for row in pending)as guard:
            V.proof(m)
            for row in pending:V.check(row);V.require(writable_parent(V.member(row)),'Directory permissions changed');guard.check(V.member(row))
            m.update(status='OFFLOADING',freeBeforeBytes=m.get('freeBeforeBytes',before),directoryProtectionExecutorSha256=V.C.sha(Path(__file__)),completionResumedAt=V.H.now());V.commit(m)
            for row in pending:
                p=V.check(row);V.require(writable_parent(p),'Directory permissions changed');guard.check(p)
                if not row.get('offloadStartedAt'):row['offloadStartedAt']=V.H.now()
                V.commit(m);guard.check(p);p.unlink();fd=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY)
                try:os.fsync(fd)
                finally:os.close(fd)
                row['offloadedAt']=V.H.now();V.commit(m)
            guard.check()
        removed=[r for r in m['files']if r.get('offloadedAt')];retained=[r for r in m['files']if r.get('retainedLocally')]
        V.require(len(removed)+len(retained)==len(m['files']),'Unaccounted member')
        m.update(status='OFFLOADED',cleanupStatus='COMPLETED_WITH_RETAINED_FILES'if retained else'COMPLETED',finishedAt=V.H.now(),releasedAllocatedBytes=sum(r['allocatedBytes']for r in removed),retainedFilesCount=len(retained),freeAfterBytes=shutil.disk_usage(V.C.WORK).free);V.commit(m)
        s=V.state();old=set(s['offloadedPaths']);new=[r for r in removed if r['path']not in old];s['offloadedPaths']+=[r['path']for r in new];s['releasedAllocatedBytes']+=sum(r['allocatedBytes']for r in new);s['retainedPaths']=sorted(set(s.get('retainedPaths',[]))|{r['path']for r in retained});s['updatedAt']=V.H.now();V.save(V.STATE,s)
        receipt=V.BASE/f'batch-{n:03d}-completion.json';V.save(receipt,{'status':m['cleanupStatus'],'batch':n,'completedAt':m['finishedAt'],'manifestSha256':V.C.sha(V.BASE/f'batch-{n:03d}.json'),'removedPaths':[r['path']for r in removed],'retainedPaths':[{'path':r['path'],'reason':r['retentionReason']}for r in retained],'releasedAllocatedBytes':m['releasedAllocatedBytes'],'totalReleasedAllocatedBytes':s['releasedAllocatedBytes'],'permissionChanges':0,'newUploadAttempts':0},True)
    for p in m['parts']:V.stagepath(m,p).unlink()
    Path(m['stageDirectory']).rmdir()
    return {'status':'OFFLOADED','batch':n,'files':len(removed),'retainedFiles':len(retained),'releasedAllocatedBytes':m['releasedAllocatedBytes'],'totalReleasedAllocatedBytes':s['releasedAllocatedBytes'],'freeBytes':shutil.disk_usage(V.C.WORK).free}

def serve():
    authority();start=time.monotonic()
    with V.C.lock('archive')as acquired:
        V.require(acquired,'Existing archive coordinator busy');original=None
        if sys.stdin.isatty():
            original=termios.tcgetattr(sys.stdin);a=original.copy();a[3]&=~(termios.ECHO|termios.ICANON);a[6][termios.VMIN]=1;a[6][termios.VTIME]=0;termios.tcsetattr(sys.stdin,termios.TCSANOW,a)
        print(json.dumps({'status':'READY','mode':'foreground_storage_only','executor':'v3','archiveLockHeld':True,'pid':os.getpid()}),flush=True)
        try:
            for line in sys.stdin:
                try:
                    V.require(time.monotonic()-start<3*3600,'Storage execution window expired');authority();x=json.loads(line);action=x['action']
                    if action=='exit':print(json.dumps({'status':'CLOSED'}),flush=True);break
                    result=V.stage()if action=='stage'else V.begin(x['batch'],x['part'])if action=='begin'else V.record(x['batch'],x['part'],x['response'])if action=='record'else P.verify_many(x['batch'],x['jobs'])if action=='verify-many'else V.verify(x['batch'],x['part'],x['payload'])if action=='verify'else V.restore_test(x['batch'])if action=='restore-test'else finish(x['batch'])if action=='apply'else{'status':'UNKNOWN_ACTION'}
                    print(json.dumps(result),flush=True)
                except Exception as e:
                    reason=re.sub(r'https?://\S+','[URL omitted]',str(e));print(json.dumps({'status':'HELD','errorType':type(e).__name__,'reason':reason[:1000]}),flush=True)
        finally:
            if original is not None:termios.tcsetattr(sys.stdin,termios.TCSANOW,original)

if __name__=='__main__':
    V.require(sys.argv[1:]==['serve'],'Only foreground serve supported');serve()
