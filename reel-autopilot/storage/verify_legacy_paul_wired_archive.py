#!/usr/bin/env python3
"""Read-only fresh integrity proof for one grounded existing archive; never deletes."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,importlib.util,os,shutil
A=Path(__file__).resolve().parent.parent;W=A.parent
spec=importlib.util.spec_from_file_location('archive_guard',A/'storage/archive.py');a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
marker=W/'remotion-paul-yesterday-dream-20260817/DRIVE-ARCHIVED-SOURCES.json'
row=json.loads(marker.read_text())['files']['a23e688d2dfbfd158c95'];paths=[Path(p)for p in row['shared_original_paths']];canonical=paths[0]
payload=a.read_payload();assert len(payload['parts'])==len(row['parts'])==3
whole_sha=hashlib.sha256();whole_md5=hashlib.md5();whole_size=0;verified=[]
with a.guarded_files([canonical])as guard:
 signatures={str(p):a.signature(p)for p in paths};local=a.hashes(canonical)
 assert local==row['hashes'];assert all(s['ino']==signatures[str(canonical)]['ino']and s['dev']==signatures[str(canonical)]['dev']and s['nlink']==3 for s in signatures.values())
 for part,data in zip(row['parts'],payload['parts']):
  expected={'remote_id':part['remote_id'],'name':part['remote_name'],'hashes':part['hashes']};a.check_metadata(data['metadata'],expected)
  fetched=data['fetch'];assert fetched['id']==part['remote_id'];assert fetched['parent_ids']==[a.FOLDER_ID];assert int(fetched['file_size_bytes'])==part['length']
  url=fetched['file_uri']['download_url'];ph=hashlib.sha256();pm=hashlib.md5();count=0
  for chunk in a.streamed_chunks(url,part['length']):
   count+=len(chunk);ph.update(chunk);pm.update(chunk);whole_sha.update(chunk);whole_md5.update(chunk);whole_size+=len(chunk)
  got={'size':count,'sha256':ph.hexdigest(),'md5':pm.hexdigest()};assert got==part['hashes'];guard.check(canonical)
  verified.append({'index':part['index'],'remote_id':part['remote_id'],'name':part['remote_name'],'hashes':got,'privateOwner':a.OWNER,'parentFolder':a.FOLDER_ID,'verifiedAt':datetime.now(timezone.utc).isoformat()})
  print(json.dumps({'verifiedPart':part['index'],'bytes':count}),flush=True)
 whole={'size':whole_size,'sha256':whole_sha.hexdigest(),'md5':whole_md5.hexdigest()};assert whole==row['hashes'];assert a.hashes(canonical)==local
 for p in paths:assert a.signature(p)==signatures[str(p)]
 now=datetime.now(timezone.utc);receipt={'status':'fresh_full_archive_integrity_verified_proposal_only','createdAt':now.isoformat(),'marker':str(marker),'authorization':'Parent delegated read-only archive audit; no removal requested by this script','canonical':str(canonical),'paths':list(signatures),'signatures':signatures,'wholeHashes':whole,'parts':verified,'allocatedReclaimBytes':canonical.lstat().st_blocks*512,'restoration':row['restore'],'guards':['Only existing exact grounded threepart archive read','Private existing owner and exact existing archivefolder verified','Fullstreamed SHA256/MD5 of everypart and entire orderedsource','Ownedcanonical kernelreadlease throughout remoteverification','Whole hardlinkgroup identity/nlink/hash unchanged'],'freeBytes':shutil.disk_usage(A).free}
 out=A/'storage/cleanup-receipts'/f'{now.strftime("%Y%m%dT%H%M%S.%fZ")}-legacy-paul-wired-fresh-readback.json';a.save(out,receipt);print(json.dumps({'receipt':str(out),'status':receipt['status'],'reclaimMiB':receipt['allocatedReclaimBytes']/1048576,'freeMiB':receipt['freeBytes']/1048576}),flush=True)
