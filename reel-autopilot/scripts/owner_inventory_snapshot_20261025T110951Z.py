"""Exact one-run owner-approved inventory fallback; no uploader or scheduler."""
from pathlib import Path
from datetime import datetime,timezone
import json,hashlib,os,stat
RID='20261025T110951Z'
A=Path(__file__).resolve().parents[1]
P=A.parent/'remotion-auto-prince-larry-personal-20261025T110951Z'
APPROVAL=A/'state/owner-facebook-inventory-fallbacks'/f'{RID}.json'
VIDEO='44777d0ca5538b91c97aa1129926c865cb73cfa26698ed971559c022c0f70985'
def sha(f):
 with Path(f).open('rb')as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def read(f):return json.loads(Path(f).read_text())
def validate(project):
 assert Path(project)==P and P.resolve()==P
 s=APPROVAL.lstat();assert stat.S_ISREG(s.st_mode)and s.st_uid==os.getuid()and stat.S_IMODE(s.st_mode)==0o600 and s.st_nlink==1
 a=read(APPROVAL);assert a['schemaVersion']==1 and a['authorized']is True and a['runId']==RID and a['projectPath']==str(P) and a['ownerInstruction']=='post asap'
 assert a['approvalContext']=='Owner renewed Post after the explicit one-reel snapshot-fallback question and the final explanation of the blocked live-inventory rule.'
 now=datetime.now(timezone.utc);assert datetime.fromisoformat(a['recordedAt'])<=now<datetime.fromisoformat(a['expiresAt'])
 assert a['maximumNewUploadsPerPlatform']==1 and a['facebookOnlyInventoryException']is True and a['qualityExceptionUsed']is False and a['overrideMinimumGapForThisRun']is False and a['standingFuturePolicyChanged']is False
 assert sha(Path(__file__))==a['helperSha256']
 for name,digest in a['reviewedInputs'].items():assert sha(P/name)==digest,name
 assert read(P/'qa/production-review.json')['status']=='PASS'and read(P/'delivery.json')['sha256']==VIDEO
 snapshot=Path(a['snapshot']['file']);assert snapshot==A/'runs'/RID/'page-size-read-only-repair/original-preparation/facebook-inventory.json'and sha(snapshot)==a['snapshot']['sha256']
 rows=read(snapshot);assert len(rows)==593 and len({x['video_id']for x in rows})==593
 assert(now-datetime.fromisoformat(a['snapshot']['actualCaptureAt'])).total_seconds()<86400
 assert sha(A/'config/authorization.json')==a['authorizationSha256'];return a

def facebook_scan(project,title,session,page_id,normalized,related):
 a=validate(project);assert page_id==a['facebookPageId']=='106862918927256'
 r=session.get('https://graph.facebook.com/v24.0/'+page_id,params={'fields':'id,name,username'},timeout=30);r.raise_for_status();account=r.json();assert account.get('id')==page_id and 'error'not in account
 snapshot=read(a['snapshot']['file']);ids=[x['video_id']for x in snapshot];known=set(ids)
 r=session.get('https://graph.facebook.com/v24.0/'+page_id+'/videos',params={'fields':'id','limit':250},timeout=30)
 try:prefix=r.json()
 except ValueError:prefix={}
 prefix_proof={'HTTP':r.status_code,'count':len(prefix.get('data',[])),'hasNext':bool(prefix.get('paging',{}).get('next')),'completeCurrentEnumeration':False,'errorCode':prefix.get('error',{}).get('code')}
 if r.status_code==200 and 'error'not in prefix:
  assert isinstance(prefix.get('data'),list)
  for x in prefix['data']:
   i=x['id'];assert isinstance(i,str)and i.isdecimal()
   if i not in known:known.add(i);ids.append(i)
 else:raise RuntimeError('Approved fallback still requires a fresh available Facebook prefix')
 metadata={};unavailable={}
 for start in range(0,len(ids),25):
  batch=ids[start:start+25];r=session.get('https://graph.facebook.com/v24.0/',params={'ids':','.join(batch),'fields':'id,title,description'},timeout=30);r.raise_for_status();d=r.json();assert isinstance(d,dict)and 'error'not in d
  for i in batch:
   x=d.get(i)
   if isinstance(x,dict)and x.get('id')==i and 'error'not in x and all(k not in x or x[k]is None or isinstance(x[k],str)for k in ['title','description']):metadata[i]=x
   else:unavailable[i]={'type':x.get('error',{}).get('type')if isinstance(x,dict)else None,'code':x.get('error',{}).get('code')if isinstance(x,dict)else None}
 # Expired Story containers can be independently identified by their verified
 # receipt and fresh source-Reel metadata. Never silently replace an unknown ID.
 mappings=[]
 if unavailable:
  for f in (A/'runs').glob('*/facebook-stories/receipt.json'):
   receipt=read(f)
   if receipt.get('status')!='PUBLISHED_VERIFIED'or receipt.get('success')is not True:continue
   parent=receipt.get('sourceReelVideoId')
   if parent not in metadata:continue
   for part in receipt.get('parts',[]):
    i=part.get('storyVideoId')
    if i in unavailable:
     source=metadata[parent];metadata[i]={'id':i,'title':source.get('title',''),'description':source.get('description',''),'metadataBasis':'Verified exact Story receipt and freshly served source-Reel metadata; Story object was unavailable.'};mappings.append({'id':i,'sourceReelId':parent,'receipt':str(f),'receiptSha256':sha(f),'unavailable':unavailable.pop(i)})
 assert not unavailable,'Known Facebook IDs remain unresolved: '+','.join(unavailable)
 assert set(metadata)==set(ids)
 videos=[{'video_id':i,'title':str(metadata[i].get('title','')).strip(),'description':str(metadata[i].get('description','')),'permalink_url':''}for i in ids]
 evidence={'checkedAt':datetime.now(timezone.utc).isoformat(),'runId':RID,'approvalPath':str(APPROVAL),'approvalSha256':sha(APPROVAL),'snapshot':a['snapshot'],'freshPrefix':prefix_proof,'knownAndNewMetadataIds':len(ids),'currentMetadataDirectlyRead':len(ids)-len(mappings),'verifiedStoryMappings':mappings,'completeCurrentEnumeration':False,'retainedSnapshotEnumerationComplete':True,'scope':'Explicit owner-approved one-reel Facebook live-enumeration exception. Fresh metadata for every known/prefix ID, or exact verified Story/source-Reel mapping. No claim that the live full pagination succeeded.'}
 (P/'publish/facebook-inventory.json').write_text(json.dumps(videos,indent=2)+'\n');(P/'publish/facebook-snapshot-fallback-evidence.json').write_text(json.dumps(evidence,indent=2)+'\n')
 return {'page':account,'scanned':len(videos),'enumeratedIds':593,'complete':False,'method':'owner_approved_same_day_complete_snapshot_plus_fresh_prefix_and_all_known_metadata','snapshotFallback':evidence,'exact_title_matches':[x for x in videos if normalized(x['title'])==normalized(title)],'topic_matches':[x for x in videos if related(x['title']+'\n'+x['description'])]}
