from pathlib import Path
from datetime import datetime, timezone
import json, hashlib, shutil, re, py_compile
r=Path(__file__).resolve().parents[1]; template=r.parent/'remotion-brian-may-three-guitars-20261002'; p=r/'publish'; p.mkdir(exist_ok=True)
assert not list(p.glob('*-upload-attempt.json')) and not list(p.glob('*-upload-receipt.json')), 'Reconcile existing upload first'
read=lambda f:json.loads(f.read_text())
save=lambda f,x:f.write_text(json.dumps(x,indent=2,ensure_ascii=False)+'\n')
sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
d=read(r/'delivery.json'); draft=read(r/'output/post-draft.json')
assert d['status']=='READY_FOR_REVIEW' and not d['published']
assert sha(Path(d['video']))==d['sha256']=='209eaf509d954f185b4135017f7269d04b3c259db5342b5c83c5357f86ab81cb'
yt=dict(title=draft['youtubeTitle'],description=draft['youtubeDescription'],tags=draft['tags'],video='../output/beatles-animal-rule.mp4',thumbnail='../output/cover.jpg',category_id='10',default_language='en',privacy_status='private',notify_subscribers=True,made_for_kids=False,contains_synthetic_media=False)
assert len(yt['title'])<=100; save(p/'youtube-upload.json',yt)
save(p/'facebook-upload.json',dict(video=yt['video'],thumbnail=yt['thumbnail'],facebook_thumbnail=yt['thumbnail'],title=draft['title'],description_file='facebook-description.txt'))
(p/'facebook-description.txt').write_text(draft['facebookDescription']+'\n')
save(p/'facebook-batch.json',dict(page_id='106862918927256',reels=['facebook-upload.json']))
shutil.copy2(r/'qa/cover-selection.json',p/'cover-selection.json')
files=['youtube-upload.json','facebook-upload.json','facebook-batch.json','facebook-description.txt']
a=dict(instruction='post',originalInstruction='post',authorizedAt=datetime.now(timezone.utc).isoformat(),approvedComposition=d['compositionId'],approvedSha256=d['sha256'],approvedCoverSha256=sha(Path(d['cover'])),platforms=['youtube','facebook'],publishNow=True,maximumNewUploadsPerPlatform=1,modifyExistingUploads=False,requiredUploadCountry='US',directFallbackAllowed=False,youtubeChannelId='UCRkGptwmCfQzKp_wDEYHNzQ',facebookPageId='106862918927256',approvedMetadata={f:sha(p/f) for f in files})
save(p/'authorization.json',a)
related="""def related(title):
    t=title.casefold()
    return ('beatles' in t or 'lennon' in t or 'george martin' in t) and any(k in t for k in ['animal sounds', 'animal sound', 'animals take over', 'good morning good morning', 'good morning, good morning', 'animal-effects', 'animal effects', 'devouring', 'animal rule'])
"""
for file in ['publish.py','publish-job.py','us-route.py','reconcile_before_publish.py','verify-metadata.py','verify-covers.py','finalize-published.py']:
 s=(template/'scripts'/file).read_text().replace('Brian May’s twin-delay guitar demonstration','The Beatles animal-sounds rule').replace('BrianMayThreeGuitars','BeatlesAnimalRule').replace('brian-may-three-guitars.mp4','beatles-animal-rule.mp4').replace('0b6fe2d4fdd6e0be54caed80bb22a1f44d94216b2f5fee02159b8f612eb9ca54',d['sha256']).replace('26.0','28.2')
 s=re.sub(r'^TITLE = .*$',lambda m:'TITLE = '+repr(yt['title']),s,flags=re.M)
 s=re.sub(r'def related\(title\):\n.*?(?=\n\ndef )',lambda m:related,s,flags=re.S)
 s=s.replace("style['exception'].startswith('Continue user-approved compact gold word highlighting')", "style['exception']=='Retain the user-approved compact gold word highlighting and modest voice-synced scale/slide animation.'")
 if file=='finalize-published.py':
  s=s.replace('FAMOUS LAST STORIES · READY FOR REVIEW','FAMOUS LAST STORIES · REVIEW CUT').replace('Not published yet.','Ready for your review. Not posted.')
 (r/'scripts'/file).write_text(s)
 py_compile.compile(str(r/'scripts'/file),doraise=True)
notes=r/'research/measurement-notes.md'
if not notes.exists():notes.write_text('# Beatles animal-sounds rule — editorial test\n\nNo publication yet; the scorecard is deliberately empty. Populate with owner\nmetrics after the user approves posting. Do not synthesize performance data.\n\nCompare Facebook shares per 1,000 initial plays and attributed follows, and YouTube first three complete reporting dates, separately. Do not infer a causal proxy or caption effect.\n')
print(json.dumps(dict(composition=d['compositionId'],sha256=d['sha256'],duration=d['durationSeconds'],youtubeTitle=yt['title'],authorizedPlatforms=a['platforms']),indent=2))
