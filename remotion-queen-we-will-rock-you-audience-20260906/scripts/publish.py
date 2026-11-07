"""One approved Queen reel only: identity/file/duplicate guards and immediate ID receipts."""
import argparse,hashlib,importlib.util,json,re,sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
from pathlib import Path

PROJECT=Path(__file__).resolve().parents[1];WORKSPACE=PROJECT.parent;PUBLISH=PROJECT/'publish'
CHANNEL='UCRkGptwmCfQzKp_wDEYHNzQ';PAGE='106862918927256';PLAYLIST='PLS_rpAVR3Tsw'
MANIFEST=PUBLISH/'youtube-upload.json'
def now():return datetime.now(timezone.utc).isoformat()
def read(path):return json.loads(path.read_text())
def save(name,data):
    (PUBLISH/name).write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n')
def module(name,path):
    spec=importlib.util.spec_from_file_location(name,WORKSPACE/path);m=importlib.util.module_from_spec(spec)
    sys.modules[name]=m;spec.loader.exec_module(m);return m
sys.path.insert(0,str(WORKSPACE/'youtube-uploader'))
import upload as yt

def credentials(*unused):
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    path=WORKSPACE/'.secrets/youtube-manage-token.json'
    if not path.is_file():raise RuntimeError('YouTube manage token is missing; no interactive authorization or alternate account attempted')
    value=Credentials.from_authorized_user_file(str(path))
    if value.expired and value.refresh_token:value.refresh(Request())
    if not value.valid:raise RuntimeError('YouTube manage token is invalid; reconnect the Famous Last Stories account')
    return value
def service():return yt.youtube_service(credentials())
def related(title):
    title=title.casefold()
    return any(s in title for s in ['audience into the band','audience into a band','crowd became the rhythm','two stomps','stomp stomp clap'])
def scanner():
    scan=module('queen_audience_scanner','remotion-queen-freddie-hologram-20260825/scripts/reconcile_before_publish.py')
    scan.PROJECT=PROJECT;scan.MANIFEST=MANIFEST;scan.related=related;scan.build_credentials=credentials
    return scan
def check_assets():
    config=yt.load_config(MANIFEST);qa=read(PROJECT/'review/technical-qa.json');delivery=read(PROJECT/'output/delivery-receipt.json')
    with config.video.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
    assert digest==qa['sha256']==delivery['sha256'],'Delivery no longer matches reviewed file'
    assert config.privacy_status=='public' and config.publish_at is None
    style=qa['style'];contract=read(WORKSPACE/'FAMOUS_LAST_STORIES_REEL_STYLE_V2.json')
    assert qa['status']=='READY_FOR_USER_REVIEW' and not qa['blackIntervals'] and not qa['silenceDetections']
    assert all(style[k]==v for k,v in contract['required_flags'].items()),'Style flags do not pass'
    assert style['movingFootageFraction']>=.9 and style['openingShotSeconds']<=1.5 and style['medianShotSeconds']<=2.2 and style['maxShotSeconds']<=2.8
    assert style['decorativeTextLayers']==0 and style['graphicCards']==0
    assert all(p['estimatedLines']<=2 and p['finalWordCovered'] for p in qa['captionChecks'])
    return config,digest
def preflight():
    config,digest=check_assets();scan=scanner()
    with ThreadPoolExecutor(max_workers=2) as pool:
        yf=pool.submit(scan.youtube_scan,config.title);ff=pool.submit(scan.facebook_scan,config.title.removesuffix(' #Shorts'))
        youtube=yf.result();facebook=ff.result()
    assert youtube['channel_id']==CHANNEL,'Wrong authenticated YouTube channel'
    assert facebook['page']['id']==PAGE,'Wrong Facebook Page'
    identity=service().playlists().list(part='snippet',id=PLAYLIST).execute().get('items',[])
    assert identity and identity[0]['snippet']['channelId']==CHANNEL,'Shorts playlist identity could not be verified'
    safe=not any(p[k] for p in [youtube,facebook] for k in ['exact_title_matches','topic_matches'])
    result=dict(title=config.title,sha256=digest,checked_at=now(),youtube=youtube,facebook=facebook,shorts_playlist=PLAYLIST,safe_to_upload=safe)
    save('preflight.json',result);print(json.dumps(result,indent=2),flush=True)
    assert safe,'Existing title/topic match: stop for reconciliation, do not modify any existing video'
def guard(platform):
    config,digest=check_assets();check=read(PUBLISH/'preflight.json')
    assert check['safe_to_upload'] and check['title']==config.title and check['sha256']==digest
    assert check['youtube']['channel_id']==CHANNEL and check['facebook']['page']['id']==PAGE
    assert 0<=(datetime.now(timezone.utc)-datetime.fromisoformat(check['checked_at'])).total_seconds()<2700,'Stale duplicate check'
    assert not (PUBLISH/f'{platform}-upload-attempt.json').exists(),'Upload attempt exists: reconcile the recorded ID, never create a second upload'
    assert not (PUBLISH/f'{platform}-upload-receipt.json').exists(),'Receipt already exists'
    return config,digest
def start_attempt(platform,digest):
    data=dict(state='starting',sha256=digest,started_at=now(),authorization='User requested post after approving the exact preview')
    with (PUBLISH/f'{platform}-upload-attempt.json').open('x') as f:json.dump(data,f,indent=2)
    return data
def youtube():
    config,digest=guard('youtube');s=service()
    scan=scanner().youtube_scan(config.title)
    assert scan['channel_id']==CHANNEL and not scan['exact_title_matches'] and not scan['topic_matches']
    attempt=start_attempt('youtube',digest)
    video_id=yt.upload_video(s,config)
    attempt.update(state='uploaded',video_id=video_id,recorded_at=now());save('youtube-upload-attempt.json',attempt)
    receipt=dict(success=False,video_id=video_id,shorts_url=f'https://www.youtube.com/shorts/{video_id}',title=config.title,sha256=digest,thumbnail_uploaded=False,recorded_at=now())
    save('youtube-upload-receipt.json',receipt);print(json.dumps(receipt),flush=True)
    yt.upload_thumbnail(s,video_id,config.thumbnail);receipt['thumbnail_uploaded']=True;save('youtube-upload-receipt.json',receipt)
    helper=module('queen_audience_yt_helpers','remotion-elvis-way-down/scripts/upload_youtube_once.py')
    remote=helper.wait_until_processed(s,video_id)
    assert remote['snippet']['channelId']==CHANNEL
    if not helper.playlist_contains(s,PLAYLIST,video_id):
        s.playlistItems().insert(part='snippet',body={'snippet':{'playlistId':PLAYLIST,'resourceId':{'kind':'youtube#video','videoId':video_id}}}).execute()
    receipt.update(success=True,privacy_status=remote['status']['privacyStatus'],upload_status=remote['status']['uploadStatus'],processing_status=remote['processingDetails']['processingStatus'],playlists={'Famous Last Stories Shorts':PLAYLIST},recorded_at=now())
    save('youtube-upload-receipt.json',receipt);print(json.dumps(receipt,indent=2),flush=True)
def facebook_client():
    helper=module('queen_audience_fb_helpers','facebook-uploader/upload_reels.py')
    path=WORKSPACE/'.secrets/facebook-access-token'
    if not path.is_file():raise RuntimeError('Facebook Page token is missing')
    return helper,helper.FacebookReelsClient(PAGE,'v24.0',path.read_text().strip())
def facebook():
    config,digest=guard('facebook');scan=scanner().facebook_scan(config.title.removesuffix(' #Shorts'))
    assert scan['page']['id']==PAGE and not scan['exact_title_matches'] and not scan['topic_matches']
    helper,client=facebook_client();reel=helper.load_reel(PUBLISH/'facebook-batch.json','youtube-upload.json')
    attempt=start_attempt('facebook',digest);video_id,upload_url=client.start()
    attempt.update(state='container-created',video_id=video_id,recorded_at=now());save('facebook-upload-attempt.json',attempt)
    print(json.dumps({'facebook_video_id':video_id,'state':'container-created'}),flush=True)
    client.transfer(upload_url,reel.video);attempt['state']='transferred';save('facebook-upload-attempt.json',attempt)
    client.finish(video_id,reel,'PUBLISHED',None);attempt['state']='publish-finalized';save('facebook-upload-attempt.json',attempt)
    receipt=dict(success=False,page_id=PAGE,video_id=video_id,url=f'https://www.facebook.com/reel/{video_id}/',state='PUBLISHED',publish_at=None,title=reel.title,sha256=digest,thumbnail_applied=False,recorded_at=now())
    save('facebook-upload-receipt.json',receipt)
    inspection=helper.inspect_until_ready(client,video_id)
    client.set_thumbnail(video_id,reel.thumbnail)
    receipt.update(success=True,thumbnail_applied=True,inspection=inspection,recorded_at=now())
    save('facebook-upload-receipt.json',receipt);print(json.dumps(receipt,indent=2),flush=True)
def verify():
    result={'verified_at':now()}
    yp=PUBLISH/'youtube-upload-receipt.json';fp=PUBLISH/'facebook-upload-receipt.json'
    if yp.exists():
        receipt=read(yp);s=service();video_id=receipt['video_id']
        videos=s.videos().list(part='snippet,status,processingDetails,contentDetails',id=video_id).execute().get('items',[])
        assert len(videos)==1 and videos[0]['snippet']['channelId']==CHANNEL
        v=videos[0];playlist=s.playlistItems().list(part='contentDetails',playlistId=PLAYLIST,videoId=video_id,maxResults=50).execute().get('items',[])
        result['youtube']=dict(id=video_id,url=receipt['shorts_url'],title=v['snippet']['title'],status=v['status'],processing=v.get('processingDetails',{}),duration=v.get('contentDetails',{}).get('duration'),region_restriction=v.get('contentDetails',{}).get('regionRestriction'),thumbnail_api_succeeded=receipt.get('thumbnail_uploaded',False),in_shorts_playlist=bool(playlist))
    if fp.exists():
        receipt=read(fp);helper,client=facebook_client();video_id=receipt['video_id']
        response=client.session.get(f'{client.graph_base}/{video_id}',params={'fields':'id,title,status,permalink_url,thumbnails'},timeout=60)
        v=helper.api_response(response)
        result['facebook']=dict(id=video_id,url=receipt['url'],title=v.get('title'),status=v.get('status'),permalink_url=v.get('permalink_url'),thumbnail_api_succeeded=receipt.get('thumbnail_applied',False),preferred_thumbnail_count=sum(bool(x.get('is_preferred')) for x in v.get('thumbnails',{}).get('data',[])))
    y=result.get('youtube',{});f=result.get('facebook',{})
    result['both_published']=bool(y.get('status',{}).get('privacyStatus')=='public' and y.get('status',{}).get('uploadStatus')=='processed' and y.get('processing',{}).get('processingStatus')=='succeeded' and f.get('status',{}).get('video_status')=='ready' and f.get('status',{}).get('publishing_phase',{}).get('publish_status')=='published')
    result['covers_and_playlist_verified']=bool(y.get('thumbnail_api_succeeded') and y.get('in_shorts_playlist') and f.get('thumbnail_api_succeeded') and f.get('preferred_thumbnail_count',0)>0)
    result['copyright_note']='YouTube Data API status is not a complete Studio copyright check. Report any returned region restriction and Facebook copyright state; do not promise permanent clearance.'
    save('verification.json',result);print(json.dumps(result,indent=2),flush=True)
    return 0 if result['both_published'] and result['covers_and_playlist_verified'] else 4
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=['preflight','youtube','facebook','verify']);args=parser.parse_args()
    try:raise SystemExit(globals()[args.action]() or 0)
    except Exception as exc:
        message=re.sub(r'(access_token=|Bearer |OAuth )[A-Za-z0-9._%~-]+',r'\1[REDACTED]',str(exc))
        save(f'{args.action}-error.json',{'type':type(exc).__name__,'message':message,'at':now(),'new_upload_retry_allowed':False})
        print(json.dumps({'error':type(exc).__name__,'message':message,'action':args.action}),flush=True)
        raise SystemExit(75 if 'uploadLimitExceeded' in message else 2)
