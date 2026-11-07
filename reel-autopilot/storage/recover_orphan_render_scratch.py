#!/usr/bin/env python3
"""Manual, exact-scope orphan render/model-cache recovery; no scheduling changes."""
from pathlib import Path
from datetime import datetime,timezone
import json,os,hashlib,stat,importlib.util,ast,shutil,argparse
BASE=Path(__file__).resolve().parent
W=BASE.parent.parent
spec=importlib.util.spec_from_file_location('archive_guards',BASE/'archive.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
RECEIPTS=BASE/'cleanup-receipts'

def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  while b:=f.read(1048576):h.update(b)
 return h.hexdigest()

def ident(p):
 s=p.lstat()
 if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.geteuid() or s.st_nlink!=1:raise ValueError('Not owned single-link regular file: '+str(p))
 return {k:getattr(s,'st_'+k)for k in ['dev','ino','uid','nlink','mode','size','mtime_ns','ctime_ns','blocks']}

def model_urls():
 s=importlib.util.find_spec('whisper');t=ast.parse(Path(s.origin).read_text())
 for n in t.body:
  if isinstance(n,ast.Assign)and any(isinstance(k,ast.Name)and k.id=='_MODELS'for k in n.targets):return ast.literal_eval(n.value)
 raise ValueError('No installed Whisper model table')

def candidates():
 rows=[];kept=[]
 def add(p,kind,canonical=None,source=None,expected=None):
  if not p.exists():return
  row={'path':str(p),'kind':kind,'identity':ident(p),'sha256':sha(p)}
  if canonical is not None:
   cs=canonical.lstat()
   if not stat.S_ISREG(cs.st_mode) or cs.st_uid!=os.geteuid():raise ValueError('Bad canonical '+str(canonical))
   ch=sha(canonical)
   if row['sha256']!=ch:kept.append({'path':str(p),'reason':'different_from_retained_canonical'});return
   row.update(canonical=str(canonical),canonical_identity=a.signature(canonical),canonical_sha256=ch)
  if source is not None:
   if row['sha256']!=expected:raise ValueError('Official model checksum mismatch')
   row.update(official_model_url=source,expected_official_sha256=expected)
  rows.append(row)
 for n in ['fls-beatles-animals-kn1naka1','fls-beatles-animals-rhhqy1zl']:
  root=Path('/dev/shm')/n
  for d in root.iterdir():
   if d.name.startswith(('remotion-webpack-bundle-','react-motion-render','remotion-v4.0.529-assets')):
    for p in d.rglob('*'):
     if p.is_file()and not p.is_symlink():add(p,'regenerable_orphan_render_cache')
  for p in (root/'public').rglob('*'):
   if p.is_file()and not p.is_symlink():add(p,'exact_duplicate_render_public_copy',W/'remotion-auto-paul-lucy-bass-later-20261003T140305Z/public'/p.relative_to(root/'public'))
 root=Path('/dev/shm/fls-queen-riff-j0y4cv8b')
 for p in (root/'public').rglob('*'):
  if p.is_file()and not p.is_symlink():add(p,'exact_duplicate_render_public_copy',W/'remotion-auto-queen-one-vision-riff-20261003T110010Z/public'/p.relative_to(root/'public'))
 kept.append({'path':str(root/'picture.mp4'),'reason':'unique_previous_render_intermediate_preserved'})
 urls=model_urls()
 add(Path('/dev/shm/codex-whisper/base.en.pt'),'exact_duplicate_downloaded_model_cache',Path('/home/codexmobile/.cache/whisper/base.en.pt'))
 add(Path('/dev/shm/codex-whisper/small.en.pt'),'verified_regenerable_official_downloaded_model_cache',source=urls['small.en'],expected=urls['small.en'].split('/')[-2])
 return rows,kept

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--apply',type=Path);args=ap.parse_args()
 now=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
 if not args.apply:
  rows,kept=candidates();out=RECEIPTS/(now+'-orphan-render-scratch-proposal.json')
  d={'createdAt':datetime.now(timezone.utc).isoformat(),'authorization':'Root delegated exact-scope orphan render/model-cache cleanup. Producer trigger held with no producer PID. Unique media, source/QA/finals/code/auth/installed dependencies protected.','status':'proposal_only','scope':'Enumerated /dev/shm render scratch and RAM-only downloaded model caches','guards':['Owned single-link regular files','Sealed dev/inode/uid/mode/size/timestamps/hash snapshot','Whole-set kernel read leases exclude existing/new writers','Canonical identity and hashes retained under same leases','No process-inventory proof substituted for lease guards'],'files':rows,'preserved':kept,'fileCount':len(rows),'releasedAllocatedBytes':sum(r['identity']['blocks']*512 for r in rows),'diskReleasedBytes':0}
  out.write_text(json.dumps(d,indent=2)+'\n');out.chmod(0o600);print(json.dumps({'proposal':str(out),'fileCount':d['fileCount'],'allocatedMiB':d['releasedAllocatedBytes']/1048576,'diskReleasedBytes':0,'preservedCount':len(kept)}));return
 d=json.loads(args.apply.read_text());rows=d['files'];paths=[Path(r['path'])for r in rows];paths+=list(dict.fromkeys(Path(r['canonical'])for r in rows if 'canonical'in r))
 before={'diskFreeBytes':shutil.disk_usage(W).free,'shmFreeBytes':shutil.disk_usage('/dev/shm').free,'meminfo':Path('/proc/meminfo').read_text()}
 removed=[]
 with a.guarded_files(paths)as guard:
  for r in rows:
   p=Path(r['path']);guard.check(p)
   if ident(p)!=r['identity']or sha(p)!=r['sha256']:raise ValueError('Changed candidate '+str(p))
   if 'canonical'in r:
    c=Path(r['canonical']);guard.check(c)
    if a.signature(c)!=r['canonical_identity']or sha(c)!=r['canonical_sha256']:raise ValueError('Changed canonical '+str(c))
  # Every member was checked before the first mutation. Re-check each immediately.
  for r in rows:
   p=Path(r['path']);guard.check(p)
   if ident(p)!=r['identity']or sha(p)!=r['sha256']:raise ValueError('Candidate changed before unlink '+str(p))
   if 'canonical'in r:
    c=Path(r['canonical']);guard.check(c)
    if a.signature(c)!=r['canonical_identity']or sha(c)!=r['canonical_sha256']:raise ValueError('Canonical changed before unlink '+str(c))
   p.unlink();removed.append(r['path'])
 after={'diskFreeBytes':shutil.disk_usage(W).free,'shmFreeBytes':shutil.disk_usage('/dev/shm').free,'meminfo':Path('/proc/meminfo').read_text()}
 d.update(status='complete_owned_orphan_render_cache_cleanup',appliedAt=datetime.now(timezone.utc).isoformat(),proposal=str(args.apply),removed=removed,before=before,after=after)
 out=RECEIPTS/(now+'-orphan-render-scratch-cleanup.json');out.write_text(json.dumps(d,indent=2)+'\n');out.chmod(0o600)
 print(json.dumps({'receipt':str(out),'removedFiles':len(removed),'releasedAllocatedMiB':d['releasedAllocatedBytes']/1048576,'diskReleasedBytes':0,'diskFreeMiB':after['diskFreeBytes']/1048576,'shmFreeMiB':after['shmFreeBytes']/1048576}))
if __name__=='__main__':main()
