#!/usr/bin/env python3
"""Read-only exact superseded export archive proof; never releases local media."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,importlib.util,os,shutil,tarfile,io
A=Path(__file__).resolve().parent.parent;W=A.parent;name='remotion-auto-paul-lucy-bass-later-20261003T140305Z';P=W/name
spec=importlib.util.spec_from_file_location('archive_guard',A/'storage/archive.py');a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
mp=A/'storage/archives'/name/'manifest.json';m=json.loads(mp.read_text());wanted={'output/repair-attempt-1.mp4','output/versions/reel-attempt-1.mp4'};rows=[r for r in m['files']if r['path']in wanted];assert len(rows)==2
payload=a.read_payload();assert len(payload['parts'])==len(m['parts'])==3;verified=[];found={}
class Reader:
 def __init__(self,gen):self.gen=iter(gen);self.buf=b''
 def read(self,n=-1):
  if n<0:raise ValueError('Unbounded tar read')
  while len(self.buf)<n:
   try:self.buf+=next(self.gen)
   except StopIteration:break
  b=self.buf[:n];self.buf=self.buf[n:];return b
 def drain(self):
  self.buf=b''
  for chunk in self.gen:pass

def chunks():
 for part,data in zip(m['parts'],payload['parts']):
  if part.get('manifest_sidecar'):continue
  a.check_metadata(data['metadata'],part);f=data['fetch'];assert f['id']==part['remote_id']and f['parent_ids']==[a.FOLDER_ID]and int(f['file_size_bytes'])==part['hashes']['size']
  sh=hashlib.sha256();md=hashlib.md5();size=0
  for b in a.streamed_chunks(f['file_uri']['download_url'],part['hashes']['size']):size+=len(b);sh.update(b);md.update(b);yield b
  hs={'size':size,'sha256':sh.hexdigest(),'md5':md.hexdigest()};assert hs==part['hashes'];verified.append({'index':part['index'],'remote_id':part['remote_id'],'name':part['name'],'hashes':hs,'verifiedAt':datetime.now(timezone.utc).isoformat()});print(json.dumps({'verifiedPart':part['index']}),flush=True)
with a.guarded_files([P/r['path']for r in rows])as guard:
 for r in rows:assert a.signature(P/r['path'])==r['signature']and a.hashes(P/r['path'])==r['hashes'];guard.check(P/r['path'])
 assert P/m['publication']['video']not in [P/r['path']for r in rows];assert all(r['hashes']['sha256']!=m['publication']['video_sha256']for r in rows)
 current=json.loads((P/'delivery.json').read_text());assert current['video']==str(P/m['publication']['video'])and current['published']is True
 for gate in [P/'qa/autopilot-gate.json',P/'publish/gate-inputs.json']:
  assert all(r['path']not in gate.read_text()for r in rows)
 reader=Reader(chunks())
 with tarfile.open(fileobj=reader,mode='r|')as tf:
  for member in tf:
   rel=member.name.removeprefix(name+'/')
   if rel in wanted:
    assert member.isfile()
    f=tf.extractfile(member);hs=a.digest(iter(lambda:f.read(a.MIB),b''));expected=next(r for r in rows if r['path']==rel);assert hs==expected['hashes'];found[rel]=hs
 reader.drain();assert set(found)==wanted
 part=m['parts'][-1];data=payload['parts'][-1];assert part['manifest_sidecar'];a.check_metadata(data['metadata'],part);f=data['fetch'];assert f['id']==part['remote_id']and f['parent_ids']==[a.FOLDER_ID]and int(f['file_size_bytes'])==part['hashes']['size'];raw=b''.join(a.streamed_chunks(f['file_uri']['download_url'],part['hashes']['size']));assert a.digest([raw])==part['hashes'];side=json.loads(raw);assert {r['path']:r['hashes']for r in side['files']if r['path']in wanted}==found
 verified.append({'index':part['index'],'remote_id':part['remote_id'],'name':part['name'],'hashes':part['hashes'],'verifiedAt':datetime.now(timezone.utc).isoformat()})
 for r in rows:guard.check(P/r['path']);assert a.signature(P/r['path'])==r['signature']and a.hashes(P/r['path'])==r['hashes']
 now=datetime.now(timezone.utc);receipt={'status':'superseded_export_fresh_archive_proof_proposal_only','createdAt':now.isoformat(),'authorization':'Parent delegated read-only fresh archive proof; no local or remote media changed','project':str(P),'archiveManifest':str(mp),'publication':m['publication'],'files':rows,'remoteParts':verified,'exactTarMemberHashes':found,'restore':'Concatenate verified tar.part objects by index, then extract only these exact regular members; retain all code/evidence/cover/approved current-export pointer','protected':['Current approved finalexport and publicationhash','Everycode/sourceledger/caption/QAcontact/evidence/receipt/cover','Allremotearchiveobjects'],'reclaimAllocatedBytes':sum((P/r['path']).lstat().st_blocks*512 for r in rows),'freeBytes':shutil.disk_usage(A).free};out=A/'storage/cleanup-receipts'/f'{now.strftime("%Y%m%dT%H%M%S.%fZ")}-lucy-superseded-fresh-archive-proof.json';a.save(out,receipt);print(json.dumps({'receipt':str(out),'status':receipt['status'],'reclaimMiB':receipt['reclaimAllocatedBytes']/1048576,'freeMiB':receipt['freeBytes']/1048576}),flush=True)
