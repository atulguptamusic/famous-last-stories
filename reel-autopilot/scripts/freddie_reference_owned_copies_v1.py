"""One-use exact eight-reference reconciliation. No render, uploads or target edits.

Only the existing owned symlinks are atomically replaced by hash-identical,
singly linked owned regular copies. Every target remains byte/stat identical.
A partial intent/receipt holds for human/coordinator reconciliation, never replay.
"""
from contextlib import contextmanager
from datetime import timedelta
import fcntl,hashlib,json,math,os,signal,stat
from pathlib import Path

RUN_ID='20261019T195643Z'
PROJECT='remotion-auto-freddie-kind-of-magic-transformation-'+RUN_ID
TARGET_PROJECT='remotion-auto-freddie-slightly-mad-video-20261019T120020Z'
KIND='freddie_exact_reference_owned_copies_v1'
RESERVE=2097152000
SCOPED_HEADROOM=64*1024**2
BASE_SHA='6464fa116d431871c4eee66d4af0ca27942ce6d08e60eb75228238eec841089d'
EXPECTED={
 'qa/runtime-packages/pulseaudio_1%3a16.1+dfsg1-2ubuntu10.1_amd64.deb':'d26b78e296e1efab12e35a2674b8e698966efd9c194cf840f7b00f8eb64e38c1',
 'qa/runtime-packages/libltdl7_2.4.7-7build1_amd64.deb':'02d0d2d7e1bf73f838a92f8df7a9b07b698c837e82bd89aee6a581cf793cd966',
 'qa/runtime-packages/libspeexdsp1_1.2.1-1ubuntu3_amd64.deb':'c16ccd12c2964ca5f30bd25670651550cce2d611cce2952c4807de44244da5a1',
 'qa/runtime-packages/liborc-0.4-0t64_1%3a0.4.38-1ubuntu0.1_amd64.deb':'a546ca6e237748693596ba469e84a2e0581bc39113abc62b718931df00a4c682',
 'qa/runtime-packages/pulseaudio-utils_1%3a16.1+dfsg1-2ubuntu10.1_amd64.deb':'3a6ade107e69849d3d98c592c8d16844fae449aa29cfc98c7b64c7dbe36a6d29',
 'qa/runtime-packages/libtdb1_1.4.10-1build1_amd64.deb':'5b647b74d61b8bfe32f7bc03ffd22bac146a557df0724bd8e361b09f55237860',
 'public/fonts/NotoSans-Bold.ttf':'e83493c945848ecd4a9ad0f6d19164541a0d3e23a9c952304a00a46e00272ac5',
 'public/fonts/Anton-Regular.ttf':'a4ba3a92350ebb031da0cb47630ac49eb265082ca1bc0450442f4a83ab947cab'}
STAT_FIELDS=('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns','st_uid','st_gid','st_mode','st_nlink')

def signature(value):return {k:getattr(value,k)for k in STAT_FIELDS}
def peer(C):
 B=C._creative_repair_module();assert C.sha(Path(B.__file__))==BASE_SHA,'Frozen lock/evidence helper changed';return B

def paths(C):
 folder=C.ROOT/'state/freddie-reference-owned-copies'/RUN_ID
 return folder/'request.json',folder/'receipt.json'

def sync_dir(path):
 fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY)
 try:os.fsync(fd)
 finally:os.close(fd)

def durable(C,path,value):
 C.write(path,value)
 with path.open('rb')as f:os.fsync(f.fileno())
 sync_dir(path.parent)

def guard(C):
 project=C.WORK/PROJECT;run=C.read(C.ROOT/'runs'/RUN_ID/'run.json')
 assert run.get('id')==RUN_ID and run.get('status')=='BLOCKED' and run.get('producerPhaseActive')is False and run.get('projectPath')==str(project),'Exact inactive blocked project required'
 assert not any(r.get('status')in {'PRODUCING','REVIEWING'}or r.get('producerPhaseActive')is True for r in C.runs()),'A producer is active'
 assert not any(run.get(k)for k in ('publishStartedAt','receipt','slot','ownerPublication','archive','facebookStory','freddieWardrobeScopeCorrection')),'Publication or correction reservation prevents reference change'
 assert not any(r.get('id')==RUN_ID or r.get('projectPath')==str(project)for r in C.publications()),'A publication is already reserved'
 assert not(project/'publish').exists()and not(project/'publish').is_symlink(),'Publication directory needs reconciliation'
 C.assert_enabled();return run,project

def row(C,project,name,digest):
 link=project/name;target=C.WORK/TARGET_PROJECT/name
 assert link.parent==link.parent.resolve() and target==target.resolve() and link.is_symlink() and os.readlink(link)==str(target),'Exact reference link text/path differs'
 a=link.lstat();b=target.lstat()
 assert stat.S_ISLNK(a.st_mode) and a.st_uid==os.getuid() and a.st_nlink==1,'Unsafe original link ownership'
 assert stat.S_ISREG(b.st_mode) and b.st_uid==os.getuid() and b.st_nlink==1 and not b.st_mode&0o002 and 0<b.st_size<2*1024**2,'Unsafe original target ownership/size'
 fd=os.open(target,os.O_RDONLY|os.O_NOFOLLOW)
 try:
  assert signature(os.fstat(fd))==signature(b),'Target changed before verification'
  with os.fdopen(os.dup(fd),'rb')as f:actual=hashlib.file_digest(f,'sha256').hexdigest()
  assert signature(os.fstat(fd))==signature(b)==signature(target.lstat()) and signature(link.lstat())==signature(a) and actual==digest,'Original reference target changed'
 finally:os.close(fd)
 return dict(relativePath=name,linkPath=str(link),linkText=str(target),linkStat=signature(a),targetPath=str(target),targetStat=signature(b),sha256=digest,bytes=b.st_size)

def snapshot(C):
 run,project=guard(C);rows=[row(C,project,n,h)for n,h in EXPECTED.items()]
 assert len(rows)==8 and {str(p.relative_to(project))for p in project.rglob('*')if p.is_symlink()and p.relative_to(project).parts[0]!='node_modules'}==set(EXPECTED),'Only exact eight nondependency symlinks are supported'
 return dict(runSha256=C.sha(C.ROOT/'runs'/RUN_ID/'run.json'),controlSha256=C.sha(C.ROOT/'scripts/control.py'),helperSha256=C.sha(Path(__file__)),rows=rows,copyAllocationUpperBoundBytes=sum(math.ceil(r['bytes']/4096)*4096 for r in rows),reserveBytes=RESERVE,scopedHeadroomBytes=SCOPED_HEADROOM)

def prepare_request(C):
 with peer(C)._guards(C):
  request,receipt=paths(C);assert not request.exists()and not request.is_symlink()and not receipt.exists()and not receipt.is_symlink(),'Reference-copy request already exists'
  now=C.NOW();return dict(schemaVersion=1,kind=KIND,authorized=True,runId=RUN_ID,projectPath=str(C.WORK/PROJECT),requestedAt=now.isoformat(),expiresAt=(now+timedelta(hours=2)).isoformat(),maximumApplications=1,allowRender=False,allowPublication=False,snapshot=snapshot(C))

@contextmanager
def leased_targets(rows):
 handles={};broken=[];previous=signal.getsignal(signal.SIGIO);signal.signal(signal.SIGIO,lambda *_:broken.append(True))
 try:
  for r in rows:
   path=Path(r['targetPath']);fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW);handles[r['relativePath']]=fd
   assert signature(os.fstat(fd))==r['targetStat']==signature(path.lstat()),'Target changed before read lease'
   fcntl.fcntl(fd,fcntl.F_SETLEASE,fcntl.F_RDLCK)
  def check():
   assert not broken,'A target read lease was broken'
   for r in rows:
    fd=handles[r['relativePath']];assert fcntl.fcntl(fd,fcntl.F_GETLEASE)==fcntl.F_RDLCK and signature(os.fstat(fd))==r['targetStat']==signature(Path(r['targetPath']).lstat()),'Target changed under read lease'
  check();yield handles,check
 finally:
  for fd in handles.values():
   try:fcntl.fcntl(fd,fcntl.F_SETLEASE,fcntl.F_UNLCK)
   finally:os.close(fd)
  signal.signal(signal.SIGIO,previous)

def apply(C,request_path):
 request,receipt=paths(C);assert Path(request_path)==request,'Exact protected request required'
 B=peer(C)
 with B._guards(C):
  assert not receipt.exists()and not receipt.is_symlink(),'Prior intent/receipt prevents replay, including partial holds'
  assert request.parent==request.parent.resolve() and stat.S_IMODE(request.parent.stat().st_mode)==0o700 and stat.S_IMODE(request.stat().st_mode)==0o600,'Request must remain private'
  raw=B._raw(C,request,request.parent,128*1024);req=json.loads(raw)
  assert set(req)=={'schemaVersion','kind','authorized','runId','projectPath','requestedAt','expiresAt','maximumApplications','allowRender','allowPublication','snapshot'}and type(req['schemaVersion'])is int and req['schemaVersion']==1 and req['kind']==KIND and req['authorized']is True and req['runId']==RUN_ID and req['projectPath']==str(C.WORK/PROJECT)and type(req['maximumApplications'])is int and req['maximumApplications']==1 and req['allowRender']is False and req['allowPublication']is False,'Unsupported reference-copy authority'
  assert B._time(req['requestedAt'])<=C.NOW()<B._time(req['expiresAt'])<=B._time(req['requestedAt'])+timedelta(hours=2),'Reference-copy request expired/future'
  assert snapshot(C)==req['snapshot'],'Exact original reference snapshot changed'
  s=req['snapshot'];free=C.shutil.disk_usage(C.WORK).free;minimum=RESERVE+SCOPED_HEADROOM+s['copyAllocationUpperBoundBytes'];assert free>=minimum,'Insufficient reserve plus owned-copy and scoped repair headroom'
  record=dict(schemaVersion=1,kind=KIND,status='STARTED',requestSha256=hashlib.sha256(raw).hexdigest(),startedAt=C.NOW().isoformat(),freeBeforeBytes=free,minimumFreeBytes=minimum,originalSnapshot=s,items=[])
  durable(C,receipt,record)
  try:
   with leased_targets(s['rows'])as (fds,check):
    for r in s['rows']:
     check();link=Path(r['linkPath']);assert signature(link.lstat())==r['linkStat']and os.readlink(link)==r['linkText'],'Original symlink changed before copy'
     temp=link.with_name(link.name+'.owned-copy-tmp');item=dict(relativePath=r['relativePath'],state='COPY_INTENT',temporaryPath=str(temp),sha256=r['sha256'],bytes=r['bytes']);record['items'].append(item);durable(C,receipt,record)
     fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
     with os.fdopen(fd,'wb')as out:
      source=fds[r['relativePath']];os.lseek(source,0,os.SEEK_SET)
      while chunk:=os.read(source,1024**2):out.write(chunk)
      out.flush();os.fsync(out.fileno())
     sync_dir(temp.parent);check();assert not temp.is_symlink()and temp.stat().st_nlink==1 and temp.stat().st_uid==os.getuid()and temp.stat().st_size==r['bytes']and C.sha(temp)==r['sha256'],'Owned-copy readback differs'
     item.update(state='REPLACE_INTENT',copyStat=signature(temp.lstat()));durable(C,receipt,record)
     assert signature(link.lstat())==r['linkStat']and os.readlink(link)==r['linkText'],'Original link changed before atomic replacement'
     check();os.replace(temp,link);sync_dir(link.parent)
     assert not link.is_symlink()and stat.S_ISREG(link.lstat().st_mode)and link.stat().st_nlink==1 and link.stat().st_uid==os.getuid()and link.stat().st_size==r['bytes']and C.sha(link)==r['sha256'],'Reconciled regular copy differs'
     check();item.update(state='REPLACED_VERIFIED',newCopyStat=signature(link.lstat()));durable(C,receipt,record)
    check()
   assert all(signature(Path(r['targetPath']).lstat())==r['targetStat']and C.sha(r['targetPath'])==r['sha256']for r in s['rows']),'An original target changed'
   assert C.sha(C.ROOT/'runs'/RUN_ID/'run.json')==s['runSha256']and C.sha(C.ROOT/'scripts/control.py')==s['controlSha256']and C.sha(Path(__file__))==s['helperSha256'],'Coordinator/helper/run changed during exact copy'
   free=C.shutil.disk_usage(C.WORK).free;assert free>=RESERVE+SCOPED_HEADROOM,'Owned copies consumed protected reserve/headroom'
   record.update(status='COMPLETE',finishedAt=C.NOW().isoformat(),freeAfterBytes=free,targetsUnmodified=True,regularCopies=8,noRenderOrPublication=True);durable(C,receipt,record);return record
  except Exception as error:
   record.update(status='HOLD',heldAt=C.NOW().isoformat(),reason=C.failure_text(error),replayAllowed=False);durable(C,receipt,record);raise
