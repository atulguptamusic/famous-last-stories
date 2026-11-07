"""Bind both actual selection and removal guards to every held source path.

The temporary V5 wrapper missed module-local guard bindings. Its overlapping
batch 28 is retained with truthful accepted IDs; no original was removed.
Only this foreground version may be used for the remaining bounded offload.
"""
from pathlib import Path
import sys,os,json,tempfile,tarfile,io,hashlib,shutil
import owner_legacy_cold_storage_v5 as P

V = P.V
FOUR = P.P
THREE = FOUR.P
AMENDMENT = V.BASE / 'selection-protection-correction.json'
BASE_AUTHORITY = P.authority
BASE_PROTECTION = P.BASE_PROTECTION
LIMIT = FOUR.LIMIT
Writer = FOUR.Writer
QUARANTINED = (6, 27, 28)


def held_paths():
    return {str(V.C.WORK / row['path'])
            for n in QUARANTINED for row in V.batch(n)['files']}


def protection_now():
    return BASE_PROTECTION() | held_paths()


def authority():
    q = BASE_AUTHORITY()
    a = V.private(AMENDMENT)
    V.require(a['originalRequestSha256'] == V.C.sha(V.REQUEST)
              and a['previousExecutorSha256'] == V.C.sha(Path(P.__file__))
              and a['executorSha256'] == V.C.sha(Path(__file__)),
              'Selection correction binding changed')
    V.require(a['quarantinedBatches'] == list(QUARANTINED)
              and a['unknownUploadReplayAllowed'] is False,
              'No replay authority')
    V.require(V.batch(28)['status'] == 'QUARANTINED_SELECTION_OVERLAP',
              'Overlapping selection must stay held')
    V.require(all(Path(path).is_file() for path in held_paths()),
              'Held originals must stay local')
    return q


# Static bounded selection retaining the original source and idle checks.
def _bounded_stage():
    q=authority();s=V.state()
    V.require(all(V.batch(n)['status']in {'OFFLOADED','QUARANTINED_UNRESOLVED_UPLOAD','QUARANTINED_SELECTION_OVERLAP'}for n in s['batches']),'Previous non-quarantined batch unresolved')
    if shutil.disk_usage(V.C.WORK).free>=q['targetFreeBytes']:return {'status':'TARGET_REACHED','freeBytes':shutil.disk_usage(V.C.WORK).free}
    used=set(s['offloadedPaths']);protected=set(q['protectedPaths'])|protection_now();busy=V.active_legacy();rows=[];size=0
    for original in V.private(V.PLAN)['files']:
        if original['path']in used or str(V.C.WORK/original['path'])in protected or original['path'].split('/')[0]in busy:continue
        if size+original['size']>LIMIT:continue
        try:
            p=V.member(original);V.require(V.H.signature(p)==original['signature']and THREE.writable_parent(p),'Changed or protected candidate');row=dict(original,hashes=V.H.hashes(p));V.require(V.H.signature(p)==row['signature'],'Candidate changed')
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


def stage():
    result = _bounded_stage()
    if result['status'] == 'STAGED':
        m = V.batch(result['batch'])
        V.require(not ({str(V.C.WORK / row['path']) for row in m['files']} & held_paths()),
                  'Held source overlap: no upload or removal allowed')
        m['transportProfile'].pop('quarantineExcludedBatch', None)
        m['transportProfile']['quarantinedBatches'] = list(QUARANTINED)
        m['transportProfile']['selectorAndRemovalProtectionExecutorSha256'] = V.C.sha(Path(__file__))
        V.commit(m)
    return result


FOUR.authority = authority
FOUR.stage = stage
FOUR.protection_now = protection_now
THREE.protection_now = protection_now
V.protection_now = protection_now

if __name__ == '__main__':
    V.require(sys.argv[1:] == ['serve'], 'Only foreground serve supported')
    FOUR.serve()
