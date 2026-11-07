"""One owner-requested cold-history recovery using existing verified archives.

No new remote upload, account, scheduler, publication or production-policy edit.
Only already-published projects are eligible under the new 10 GB storage request. Every archive part must first pass
the unchanged archive.verify private full-byte readback. Current covers and all JSON, code and receipts stay local; media is recoverable from verified archives.
All original ledger/QA/code bytes remain unchanged; retired image/media bytes are
recoverable from the same known private TAR parts and immutable sidecar.
"""
from pathlib import Path
import collections,datetime,hashlib,json,os,re,shutil,sys
BASE=Path(__file__).resolve().parent;A=BASE.parent;W=A.parent
sys.path.insert(0,str(A/'scripts'));import control as C
sys.path.insert(0,str(BASE));import archive as H
ROOT=A/'state/owner-10gb-storage-20261029'
RUNS=['20261021T111607Z', '20261022T040248Z', '20261023T062634Z', '20261028T073653Z', '20261026T150634Z', '20261021T163016Z', '20261026T113601Z', '20261018T161334Z', '20261018T185707Z', '20261021T182559Z', '20261024T091611Z', '20261004T151953Z', '20261028T153159Z', '20261022T123119Z', '20261024T134057Z', '20261016T101934Z', '20261022T101839Z', '20261025T000855Z', '20261004T075112Z', '20261023T130425Z', '20261022T143906Z', '20261020T201437Z', '20261020T080321Z', '20261015T124211Z', '20261018T111503Z', '20261008T064505Z', '20261015T141503Z', '20261025T023611Z', '20261019T090843Z', '20261017T085317Z', '20261018T082834Z', '20261017T190008Z', '20261027T083106Z', '20261017T234507Z', '20261025T081645Z', '20261016T160009Z', '20261020T150611Z', '20261018T071445Z', '20261025T110951Z', '20261015T165723Z', '20261024T162841Z', '20261019T161506Z', '20261010T101503Z', '20261021T084543Z', '20261020T092251Z', '20261019T074506Z', '20261007T111501Z', '20261020T175351Z', '20261021T051608Z', '20261012T091507Z', '20261024T211236Z', '20261023T010259Z', '20261017T074508Z', '20261026T083419Z', '20261011T165828Z', '20261011T190011Z', '20261008T153011Z', '20261017T103121Z', '20261009T082750Z', '20261024T042140Z', '20261006T154210Z', '20261026T165902Z', '20261006T111443Z', '20261014T223134Z', '20261012T180953Z', '20261023T191123Z', '20261013T040011Z', '20261007T020427Z', '20261014T134931Z', '20261011T085734Z', '20261004T213005Z', '20261006T213356Z', '20261005T161615Z', '20261006T175112Z', '20261011T151503Z', '20261022T223319Z', '20261012T114503Z', '20261007T004317Z', '20261017T173003Z', '20261006T050241Z', '20261006T230655Z', '20261004T194500Z', '20261011T131020Z', '20261006T200037Z', '20261003T204055Z', '20261003T114755Z', '20261003T095156Z', '20261003T220005Z', '20261004T140005Z', '20261004T091427Z', '20261004T161235Z', '20261003T110010Z', '20261005T122902Z', '20261003T140305Z', '20261008T132327Z', '20261006T040004Z', '20261004T123745Z', '20261004T115728Z']
MAX_BYTES=6*1024**3
def sha(f):
 with Path(f).open('rb')as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def fsync_dir(f):
 fd=os.open(f,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
 try:os.fsync(fd)
 finally:os.close(fd)
def exclusive(f,j):
 f=Path(f);f.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
 with os.fdopen(os.open(f,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'w')as out:
  json.dump(j,out,indent=2);out.write('\n');out.flush();os.fsync(out.fileno())
 fsync_dir(f.parent)
def exclusive_bytes(f,value):
 with os.fdopen(os.open(f,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb')as out:out.write(value);out.flush();os.fsync(out.fileno())
 fsync_dir(Path(f).parent)
def durable_save(f,value):
 H.save(f,value)
 with Path(f).open('rb')as stream:os.fsync(stream.fileno())
 fsync_dir(Path(f).parent)
def private(f):return json.loads(C._owned_request_bytes(Path(f),ROOT,8*1024**2,'Cold-history recovery scope'))
def closed_media(rel):
 p=Path(rel)
 return not p.is_absolute() and '..'not in p.parts and p.suffix.lower() in {'.mp4','.mov','.m4a','.wav','.png','.jpg','.jpeg','.webp','.mp3'}
def immutable(m):
 return hashlib.sha256(json.dumps(dict(project=m['project'],folder=m['folder_id'],owner=m['owner'],publication=m['publication'],files=[dict(path=r['path'],hashes=r['hashes'])for r in m['files']],parts=[dict(index=p['index'],name=p['name'],hashes=p['hashes'],remote_id=p['remote_id'],manifest_sidecar=p.get('manifest_sidecar',False))for p in m['parts']]),sort_keys=True).encode()).hexdigest()
def context(rid):
 assert rid in RUNS
 r=C.read(A/'runs'/rid/'run.json');p=H.project_path(r['projectPath']);mp=H.manifest_path(p);m=H.read(mp)
 assert r['id']==rid and str(r['status']).startswith('PUBLISHED_VERIFIED') and r.get('producerPhaseActive',False)is False,'Only inactive verified publications'
 assert m['status']=='verified'and all(x.get('status')=='verified'and x.get('remote_id')for x in m['parts']),'No uncertain/incomplete archive transfer'
 assert H.publication(p,allow_offloaded=True)==m['publication'],'Publication binding changed'
 assert not H.pending_story_requires_final(m),'Verified Stories required'
 return r,p,mp,m
def keep_paths(p,m):
 # This explicit owner space-recovery scope cold-stores inactive media, including
 # inspection frames, with exact restore records; every text/code record remains.
 return {m['publication']['cover']}
def prepare():
 assert not(ROOT/'request.json').exists(),'Existing request must be resumed, not recreated'
 rows=[];total=0
 for rid in RUNS:
  r,p,mp,m=context(rid);keep=keep_paths(p,m);groups=collections.defaultdict(list)
  for row in m['files']:
   f=H.safe_member(p,row['path'])
   if row.get('offloaded_at')or row['path']in keep or not closed_media(row['path'])or not f.is_file()or f.is_symlink():continue
   s=f.stat()
   if s.st_uid==os.getuid():groups[(s.st_dev,s.st_ino)].append((row,H.signature(f),s.st_blocks*512))
  selected=[];allocated=0
  for group in groups.values():
   if len(group)!=group[0][1]['nlink']:continue # All aliases must be in this exact cold subset.
   amount=group[0][2]
   if total+amount>MAX_BYTES:continue
   if not all(H.hashes(p/z[0]['path'])==z[0]['hashes']and H.signature(p/z[0]['path'])==z[1]for z in group):continue
   selected.extend(dict(path=z[0]['path'],hashes=z[0]['hashes'],signature=z[1])for z in group);allocated+=amount;total+=amount
  plan=ROOT/(rid+'-plan.json');value=dict(schemaVersion=1,runId=rid,projectPath=str(p),manifestPath=str(mp),immutableArchiveSha256=immutable(m),files=selected,allocatedBytes=allocated,keptPaths=sorted(keep),createdAt=C.NOW().isoformat());exclusive(plan,value);rows.append(dict(runId=rid,planPath=str(plan),planSha256=sha(plan),allocatedBytes=allocated,files=len(selected),parts=[dict(index=x['index'],remote_id=x['remote_id'],remote_url=x['remote_url'],hashes=x['hashes'])for x in m['parts']]))
 request=dict(schemaVersion=1,kind='owner_requested_published_cold_history',authorized=True,threadId='01a08a03-13bf-79f3-bcc8-3b311d3759f4',ownerInstruction='make 10 gbs of space in vps any how',priorOwnerInstruction='Post man asap',priorStorageInstruction='fix space issue properly make space continue automation try to post more im sleeping complete',interpretation='Owner requests 10 GB free. Cold-store exact checksum-matching media in inactive published projects using only existing private verified backups, fresh full part readbacks and durable restore locators. Covers and all code/JSON/receipts stay local. No active work, Codex sessions, databases, remote deletion or new upload.',createdAt=C.NOW().isoformat(),expiresAt=(C.NOW()+datetime.timedelta(hours=8)).isoformat(),maximumBytes=MAX_BYTES,projects=rows,helperSha256=sha(Path(__file__)),archiveHelperSha256=sha(BASE/'archive.py'),allowNewUpload=False,allowRemoteDeletion=False,allowSharing=False,allowActiveProject=False,allowCodeOrQaJsonRemoval=False,allowProductionOrReserveChange=False)
 exclusive(ROOT/'request.json',request);print(json.dumps(dict(status='PREPARED',projects=[dict(runId=x['runId'],bytes=x['allocatedBytes'],files=x['files'],parts=len(x['parts']))for x in rows],totalAllocatedBytes=total,request=str(ROOT/'request.json'))),flush=True)
def release(rid):
 request=private(ROOT/'request.json');assert request['authorized']is True and request['kind']=='owner_requested_published_cold_history'and request['helperSha256']==sha(Path(__file__))and request['archiveHelperSha256']==sha(BASE/'archive.py');assert C.NOW()<datetime.datetime.fromisoformat(request['expiresAt'])
 row=next(x for x in request['projects']if x['runId']==rid);plan=private(row['planPath']);assert sha(row['planPath'])==row['planSha256'];r,p,mp,m=context(rid);assert str(p)==plan['projectPath']and immutable(m)==plan['immutableArchiveSha256'];H._verified_archive(m,fresh=True)
 kept=keep_paths(p,m);assert all(x['path']not in kept and closed_media(x['path'])for x in plan['files']);assert all(x['path']in plan.get('containerMediaOnly',{})for x in plan['files']if Path(x['path']).suffix.lower()in{'.xz','.zst'}),'Archive containers require media-only member inspection';folder=ROOT/(rid+'-release');assert not folder.exists(),'Existing release journal requires reconciliation';folder.mkdir(mode=0o700);fsync_dir(ROOT)
 with H.canonical_idle_guards(archive_lock_held=True):
  r,p,mp,m=context(rid)
  assert str(p)==plan['projectPath'] and str(mp)==plan['manifestPath'] and immutable(m)==plan['immutableArchiveSha256'],'Publication or archive changed before idle locks'
  paths=[H.safe_member(p,x['path'])for x in plan['files']]
  with H.guarded_files(paths)as guard:
   assert sha(row['planPath'])==row['planSha256'];m=H.read(mp);H._verified_archive(m,fresh=True);assert immutable(m)==plan['immutableArchiveSha256']
   for x,f in zip(plan['files'],paths):assert H.signature(f)==x['signature']and H.hashes(f)==x['hashes'],'Cold member changed'
   original=mp.read_bytes();exclusive_bytes(folder/'manifest-before.json',original);before=shutil.disk_usage(W).free;stamp=C.NOW().isoformat();audit=dict(schemaVersion=1,createdAt=stamp,runId=rid,ownerRequestSha256=sha(ROOT/'request.json'),planSha256=row['planSha256'],manifestBeforeSha256=hashlib.sha256(original).hexdigest(),archiveParts=[dict(index=x['index'],remote_id=x['remote_id'],hashes=x['hashes'],verified_at=x['verified_at'],verification=x['verification'])for x in m['parts']],files=plan['files'],keptPaths=sorted(kept),freeBeforeBytes=before,newUploads=0,sourceFilesEligibleForVerifiedOffload=True,qaJsonChanged=False,publicPostsChanged=False);exclusive(folder/'audit.json',audit);audit_sha=sha(folder/'audit.json')
   by={x['path']:x for x in m['files']};guard.check()
   for x in plan['files']:by[x['path']].update(offload_started_at=stamp,cold_history_audit_path=str(folder/'audit.json'),cold_history_audit_sha256=audit_sha)
   durable_save(mp,m);removed=[];aliases=collections.Counter()
   with (folder/'journal.jsonl').open('x')as journal:
    os.chmod(folder/'journal.jsonl',0o600);journal.flush();os.fsync(journal.fileno());fsync_dir(folder)
    try:
     for x,f in zip(plan['files'],paths):
      guard.check(f);actual=H.signature(f);expected=x['signature'];key=(expected['dev'],expected['ino']);assert all(actual[k]==expected[k]for k in ['dev','ino','size','mtime_ns','mode','uid'])and actual['nlink']==expected['nlink']-aliases[key],'Cold member identity changed'
      journal.write(json.dumps(dict(event='unlink-intent',path=x['path'],sha256=x['hashes']['sha256']))+'\n');journal.flush();os.fsync(journal.fileno());f.unlink();fsync_dir(f.parent);aliases[key]+=1;by[x['path']]['offloaded_at']=C.NOW().isoformat();removed.append(x['path']);journal.write(json.dumps(dict(event='unlinked',path=x['path']))+'\n');journal.flush();os.fsync(journal.fileno())
    finally:durable_save(mp,m)
   receipt=dict(schemaVersion=1,status='VERIFIED_COLD_HISTORY_OFFLOADED',runId=rid,finishedAt=C.NOW().isoformat(),auditPath=str(folder/'audit.json'),auditSha256=audit_sha,files=len(removed),allocatedBytesPlanned=plan['allocatedBytes'],freeBeforeBytes=before,freeAfterBytesWhileOwnReadLeasesOpen=shutil.disk_usage(W).free,actualFreeDeltaWhileOwnReadLeasesOpen=shutil.disk_usage(W).free-before,measurementNote='Final disk recovery is measured by the parent after this function returns and all owned read descriptors have closed.',newUploads=0,activeProjectChanged=False,productionPolicyChanged=False);exclusive(folder/'receipt.json',receipt)
   m.setdefault('cold_history_offloads',[]).append(dict(auditPath=receipt['auditPath'],auditSha256=audit_sha,receiptPath=str(folder/'receipt.json'),receiptSha256=sha(folder/'receipt.json')));durable_save(mp,m)
   pointer=p/'ARCHIVE.json'
   if pointer.exists():j=H.read(pointer);j['coldHistoryRecovery']=dict(receiptPath=str(folder/'receipt.json'),receiptSha256=sha(folder/'receipt.json'),restore='Use the existing verified TAR parts and original manifest sidecar; restore required exact members before any later editing/review.');durable_save(pointer,j)
   print(json.dumps(receipt),flush=True);return receipt
if __name__=='__main__':
 if sys.argv[1:] == ['prepare']:prepare()
 elif len(sys.argv)==3 and sys.argv[1]=='release':release(sys.argv[2])
 else:raise SystemExit('prepare | release exact-run-id')
