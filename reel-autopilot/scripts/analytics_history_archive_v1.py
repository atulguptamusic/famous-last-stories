"""One bounded private backup of closed historical analytics raw JSON.

Uses canonical archive guards; no scheduler, content worker, or social actions.
All local removals require exact fresh private Drive readback and source leases.
"""
import datetime, gzip, hashlib, io, json, os, pathlib, shutil, sys, tarfile
import control as C

STATE=C.ROOT/'state/analytics-history-20261020T2115'
FOLDER='1CI43jG2iUm4W1jpFzrXXzj4bfX5Qv7cv'
NAME='fls-closed-analytics-raw-through-20261010-20261020T2115.tar.gz'
STAGE=pathlib.Path('/dev/shm')/NAME
OWNER='atulguptamusic@gmail.com'
A=C.module('analytics_archive_guards',C.ROOT/'storage/archive.py')
L=C.module('analytics_archive_readback',C.ROOT/'storage/library.py')
def save(name,value):
    p=STATE/name
    raw=(json.dumps(value,indent=2,sort_keys=True)+'\n').encode()
    fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb')as out:out.write(raw);out.flush();os.fsync(out.fileno())
def authority():
    assert C.settings()['enabled']is True
    cfg=C.read(C.ROOT/'storage/library-config.json')
    assert cfg['authorized']is True and cfg['enabled']is True and cfg['folder_id']==FOLDER and cfg['owner']==OWNER
    assert not any(r.get('status')in('PRODUCING','REVIEWING')for r in C.runs())
def stage():
    with A.canonical_idle_guards():
        authority();STATE.mkdir(mode=0o700,exist_ok=True);assert not any(STATE.iterdir())
        selected=[];total=0
        for p in sorted((C.ROOT/'analytics/runs').glob('*/raw/**/*.json')):
            if p.relative_to(C.ROOT/'analytics/runs').parts[0]>'20261010T235959Z':continue
            assert p.resolve()==p and p.is_file() and p.stat().st_uid==os.getuid() and p.stat().st_nlink==1
            if not 131072<p.stat().st_size<=3*1024**2:continue
            if total+p.stat().st_size>120*1024**2:break
            selected.append(p);total+=p.stat().st_size
            if total>=100*1024**2:break
        assert 60*1024**2<=total<=120*1024**2 and len(selected)<=256
        assert shutil.disk_usage('/dev/shm').free>total+536870912
        files=[]
        with A.guarded_files(selected)as guard:
            for p in selected:
                files.append(dict(path=str(p),member=str(p.relative_to(C.ROOT)),signature=A.signature(p),hashes=A.hashes(p)))
            index=dict(schemaVersion=1,kind='closed_analytics_raw_private_archive',createdAt=C.NOW().isoformat(),
                ownerInstruction='Im sleeping keep making and posting in automation viral reels',
                storageAuthority='Existing owner-authorized automatic VPS storage recovery and private Drive archive',
                files=files,originalBytes=total,sourceAndMediaFilesIncluded=False,
                publicationApprovalClaimed=False,folderId=FOLDER,remoteName=NAME)
            save('index.json',index)
            assert not STAGE.exists()
            with tarfile.open(STAGE,'w:gz',compresslevel=6)as tar:
                raw=(json.dumps(index,indent=2,sort_keys=True)+'\n').encode();info=tarfile.TarInfo('RESTORE-INDEX.json');info.size=len(raw);info.mode=0o600;tar.addfile(info,io.BytesIO(raw))
                for p in selected:guard.check(p);tar.add(p,arcname=str(p.relative_to(C.ROOT)),recursive=False);guard.check(p)
            os.chmod(STAGE,0o600)
            with tarfile.open(STAGE,'r:gz')as tar:
                for row in files:
                    src=tar.extractfile(row['member']);assert src is not None
                    assert hashlib.file_digest(src,'sha256').hexdigest()==row['hashes']['sha256']
            assert all(A.signature(pathlib.Path(r['path']))==r['signature']for r in files)
            manifest=dict(indexSha256=C.sha(STATE/'index.json'),stage=str(STAGE),stageHashes=A.hashes(STAGE),
                fileCount=len(files),originalBytes=total,uploadAttempted=False)
            save('manifest.json',manifest)
        print(json.dumps({k:manifest[k]for k in('stage','stageHashes','fileCount','originalBytes')}))
def begin():
    with A.canonical_idle_guards():
        authority();m=C.read(STATE/'manifest.json');assert A.hashes(STAGE)==m['stageHashes']
        save('upload-attempt.json',dict(at=C.NOW().isoformat(),manifestSha256=C.sha(STATE/'manifest.json'),
            fileName=NAME,parentFolderId=FOLDER,mimeType='application/gzip'))
        print(json.dumps(dict(file_uri=str(STAGE),file_name=NAME,parent_folder_id=FOLDER,mime_type='application/gzip')))
def record(payload):
    assert (STATE/'upload-attempt.json').is_file()
    assert payload.get('success')is True and payload.get('id') and payload.get('parent_id',payload.get('parent_folder_id'))==FOLDER
    assert payload.get('title',payload.get('name'))==NAME
    save('upload-result.json',payload);print(json.dumps(dict(status='UPLOAD_ID_RECORDED',id=payload['id'])))
def verify(payload):
    with A.canonical_idle_guards():
        authority();m=C.read(STATE/'manifest.json');up=C.read(STATE/'upload-result.json')
        url=L._payload(dict(folder_id=FOLDER),dict(remote_id=up['id'],name=NAME,hashes=m['stageHashes']),payload)
        h=hashlib.sha256();md5=hashlib.md5();size=0
        for chunk in A.streamed_chunks(url,m['stageHashes']['size']):h.update(chunk);md5.update(chunk);size+=len(chunk)
        measured=dict(size=size,sha256=h.hexdigest(),md5=md5.hexdigest());assert measured==m['stageHashes']
        save('private-readback.json',dict(at=C.NOW().isoformat(),remoteId=up['id'],folderId=FOLDER,
            privateOwner=OWNER,completeReadback=True,measuredHashes=measured,
            metadata=payload['metadata'],manifestSha256=C.sha(STATE/'manifest.json')))
        print(json.dumps(dict(status='COMPLETE_PRIVATE_READBACK_VERIFIED',measuredHashes=measured)))
def release():
    with A.canonical_idle_guards():
        authority();m=C.read(STATE/'manifest.json');idx=C.read(STATE/'index.json');v=C.read(STATE/'private-readback.json')
        assert C.sha(STATE/'index.json')==m['indexSha256'] and v['manifestSha256']==C.sha(STATE/'manifest.json')
        assert v['completeReadback']is True and v['measuredHashes']==m['stageHashes']
        assert (C.NOW()-datetime.datetime.fromisoformat(v['at'])).total_seconds()<1800
        files=idx['files'];before=shutil.disk_usage(C.WORK).free
        allocated=sum(pathlib.Path(r['path']).stat().st_blocks*512 for r in files)
        with A.guarded_files([pathlib.Path(r['path'])for r in files])as guard:
            assert all(A.signature(pathlib.Path(r['path']))==r['signature']and A.hashes(pathlib.Path(r['path']))==r['hashes']for r in files)
            save('release-intent.json',dict(at=C.NOW().isoformat(),readbackSha256=C.sha(STATE/'private-readback.json'),files=files))
            for r in files:
                p=pathlib.Path(r['path']);guard.check(p);assert A.signature(p)==r['signature'];p.unlink()
        for folder in {pathlib.Path(r['path']).parents[2]for r in files}:
            # Each historical run keeps an explicit exact-path restoration locator.
            locator=folder/'RAW-DRIVE-RESTORE.json'
            assert not locator.exists();C.write(locator,dict(archive=str(STATE/'index.json'),remoteId=v['remoteId'],
                archiveSha256=m['stageHashes']['sha256'],restore='Fetch and verify the exact private archive, then restore only indexed original members without overwriting.'))
        save('release-receipt.json',dict(status='VERIFIED_PRIVATE_ANALYTICS_HISTORY_OFFLOADED',at=C.NOW().isoformat(),
            originalBytes=sum(r['hashes']['size']for r in files),releasedAllocatedBytes=allocated,
            actualFreeBeforeBytes=before,actualFreeAfterBytes=shutil.disk_usage(C.WORK).free,
            readbackSha256=C.sha(STATE/'private-readback.json'),sourceAndMediaFilesRemoved=0))
        assert A.hashes(STAGE)==m['stageHashes'];STAGE.unlink()
        print(json.dumps(C.read(STATE/'release-receipt.json')))
if __name__=='__main__':
    os.umask(0o077)
    action=sys.argv[1]
    if action in('record','verify'):globals()[action](A.read_payload())
    else:globals()[action]()
