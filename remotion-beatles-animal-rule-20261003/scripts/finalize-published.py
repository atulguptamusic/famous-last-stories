from pathlib import Path
import json,hashlib,datetime
r=Path(__file__).resolve().parents[1];p=r/'publish'
read=lambda q:json.loads(q.read_text())
write=lambda q,v:q.write_text(json.dumps(v,indent=2,ensure_ascii=False)+'\n')
sha=lambda q:hashlib.sha256(q.read_bytes()).hexdigest()
d=read(r/'delivery.json');v=read(p/'verification.json');m=read(p/'metadata-verification.json');c=read(p/'remote-cover-check.json');a=read(p/'authorization.json')
assert v['both_published'] and v['covers_and_playlist_verified'] and m['status']=='PASS'
assert c['status']=='VISUALLY_VERIFIED' and c['approvedCoverSha256']==a['approvedCoverSha256']
assert sha(Path(d['video']))==d['sha256']==a['approvedSha256']==m['sha256']
assert sha(Path(d['cover']))==a['approvedCoverSha256']
routes={}
for platform in ['facebook','youtube']:
    receipt=read(p/f'{platform}-upload-receipt.json');assert receipt['success'] and receipt['sha256']==d['sha256']
    route=next(json.loads(line)['exit_check']for line in (p/f'{platform}-run.log').read_text().splitlines()if line.startswith('{')and 'exit_check'in line)
    assert route['country']=='US';routes[platform]=route
    if read(p/f'job-{platform}.json')['state']!='SUCCEEDED':
        assert platform=='facebook' and receipt.get('reconciledExistingUpload')
        assert read(p/'job-finish_facebook.json')['state']=='SUCCEEDED'
for k in ['metadata','covers','verify']:assert read(p/f'job-{k}.json')['state']=='SUCCEEDED'
now=datetime.datetime.now(datetime.timezone.utc).isoformat()
final=dict(status=v['status'],composition='BeatlesAnimalRule',title=d['title'],sha256=d['sha256'],coverSha256=a['approvedCoverSha256'],youtube=v['youtube']['url'],facebook=v['facebook']['url'],verifiedAt=now,uploadRoutes=routes,publicAndProcessed=True,exactMetadataVerified=True,remoteCoversVisuallyVerified=True,youtubeShortsPlaylistMembershipCount=m['youtube']['shortsPlaylistMembershipCount'],youtubeRegionRestrictions=v['youtube']['region_restriction'],facebookCopyrightCheck=m['facebook']['status'].get('copyright_check_status'),newUploadsPerPlatform=1,directFallbackUsed=False,modifiedPriorUploads=False,animatedCaptionStyleUserAuthorized=True)
write(p/'final-receipt.json',final)
d.update(status=final['status'],published=True,publishedAt=now,facebookUrl=final['facebook'],youtubeUrl=final['youtube'],publicationReceipt=str(p/'final-receipt.json'));write(r/'delivery.json',d)
review=r/'output/review.html';html=review.read_text()
html=html.replace('FAMOUS LAST STORIES · REVIEW CUT','FAMOUS LAST STORIES · PUBLISHED').replace('Ready for your review. Not posted.','Published to Facebook and YouTube.')
if 'id="published-links"' not in html:
    links=f'<p id="published-links">Published · <a href="{final["facebook"]}">Facebook</a> · <a href="{final["youtube"]}">YouTube</a></p>'
    html=html.replace('<details>',links+'<details>',1)
review.write_text(html)
draft=read(r/'output/post-draft.json');draft.update(status=final['status'],published=True,publicationAuthorized=True,privacyStatus='public',facebookUrl=final['facebook'],youtubeUrl=final['youtube']);write(r/'output/post-draft.json',draft)
experiment_path=r.parent/'editorial-test-20261001.json'
experiment=read(experiment_path)
entry=next(x for x in experiment['entries'] if x['project']==r.name)
entry.update(status=final['status'],publicationAuthorized=True,authorizationInstruction=a['instruction'],publishedVerifiedAt=now,facebook={'id':v['facebook']['id'],'url':final['facebook'],'publishedAt':m['facebook']['status']['publishing_phase']['publish_time']},youtube={'id':v['youtube']['id'],'url':final['youtube'],'publishedAt':m['youtube']['publishedAt']})
write(experiment_path,experiment)
notes=r/'research/measurement-notes.md'
text=notes.read_text().replace('No publication yet; the scorecard is deliberately empty. Populate with owner\nmetrics after the user approves posting. Do not synthesize performance data.',f"Published and verified {now}. The scorecard remains empty until owner metrics\nare collected. Platform IDs and links are saved in ../publish/final-receipt.json.\nDo not synthesize performance data.")
notes.write_text(text)
print(json.dumps(final,indent=2,ensure_ascii=False))
