from pathlib import Path
import importlib.util,json,sys
r=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('prince_publisher',r/'scripts/publish.py');m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)
config,digest=m.check_assets();p=m.p
receipt=p.read(p.PUBLISH/'youtube-upload-receipt.json');s=p.service();v=m.yt_inspect(s,receipt['video_id'])
assert v['snippet']['title']==config.title and v['snippet']['description']==config.description
assert v['status']['privacyStatus']=='public'
manifest_y=p.read(p.PUBLISH/'youtube-upload.json')
assert v['snippet'].get('categoryId')==manifest_y['category_id']
assert set(v['snippet'].get('tags',[]))==set(manifest_y['tags'])
assert v['status'].get('selfDeclaredMadeForKids') is False
items=s.playlistItems().list(part='contentDetails',playlistId=p.PLAYLIST,videoId=receipt['video_id'],maxResults=50).execute().get('items',[])
assert len(items)==1
f=p.read(p.PUBLISH/'facebook-upload-receipt.json');helper,c=p.facebook_client()
a=c.session.get(f'{c.graph_base}/{f["video_id"]}',params={'fields':'id,title,description,status,permalink_url,length'},timeout=60);data=helper.api_response(a)
manifest=p.read(p.PUBLISH/'facebook-upload.json');description=helper.facebook_description((p.PUBLISH/manifest['description_file']).read_text())
assert data['title']==manifest['title'] and data['description'].strip()==description
assert abs(float(data['length'])-28.2)<1.1
status=data['status'];assert status['video_status']=='ready' and status['publishing_phase']['publish_status']=='published'
assert status.get('copyright_check_status',{}).get('matches_found') is not True
result=dict(status='PASS',sha256=digest,youtube=dict(id=v['id'],publishedAt=v['snippet'].get('publishedAt'),titleExact=True,descriptionExact=True,tagsExact=True,categoryExact=True,notMadeForKidsVerified=True,shortsPlaylistMembershipCount=len(items)),facebook=dict(id=data['id'],titleExact=True,descriptionExact=True,descriptionNormalization='Existing uploader appends #FamousLastStories when missing',durationSeconds=data['length'],status=status),verifiedAt=p.now())
p.save('metadata-verification.json',result);print(json.dumps(result,indent=2))
