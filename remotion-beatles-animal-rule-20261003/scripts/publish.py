"""Publish the approved The Beatles animal-sounds rule reel once per established account."""
import argparse
import time
import contextlib
import hashlib
import importlib.util
import io
import os
import re
import sys
import json
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('fls_base_publisher', PROJECT.parent / 'remotion-queen-we-will-rock-you-audience-20260906/scripts/publish.py')
p = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = p
spec.loader.exec_module(p)
p.PROJECT = PROJECT
p.PUBLISH = PROJECT / 'publish'
p.MANIFEST = p.PUBLISH / 'youtube-upload.json'
p.yt.MAX_RETRIES = 3
TITLE = 'The Beatles’ Animal Sounds Had One Strange Rule #Shorts'
DIGEST = '209eaf509d954f185b4135017f7269d04b3c259db5342b5c83c5357f86ab81cb'
VIDEO = (PROJECT / 'output/beatles-animal-rule.mp4').resolve()

def sha(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()

def related(title):
    t=title.casefold()
    return ('beatles' in t or 'lennon' in t or 'george martin' in t) and any(k in t for k in ['animal sounds', 'animal sound', 'animals take over', 'good morning good morning', 'good morning, good morning', 'animal-effects', 'animal effects', 'devouring', 'animal rule'])


def check_assets():
    route=os.environ.get('HTTPS_PROXY')
    assert route and all(os.environ.get(k)==route for k in ['HTTP_PROXY','http_proxy','https_proxy'])
    assert os.environ.get('NO_PROXY')==os.environ.get('no_proxy')==''
    config=p.yt.load_config(p.MANIFEST);digest=sha(config.video)
    delivery=p.read(PROJECT/'delivery.json');export=p.read(PROJECT/'qa/export-verification.json')
    approval=p.read(p.PUBLISH/'authorization.json');cover=p.read(p.PUBLISH/'cover-selection.json')
    assert config.video==VIDEO and config.thumbnail==(PROJECT/'output/cover.jpg').resolve()
    assert config.title==TITLE and config.privacy_status=='private' and config.publish_at is None
    assert digest==DIGEST==delivery['sha256']==export['sha256']==approval['approvedSha256']
    assert export['status']=='PASS' and abs(export['duration']-28.2)<.01
    assert (export['width'],export['height'],export['fps'])==(1080,1920,'30/1')
    assert export['fullDecode'] and export['audioPacketIdentity'] and not export['blackIntervals'] and not export['silentIntervals']
    playback=p.read(PROJECT/'qa/browser-playback.json')
    assert playback['videoSha256']==digest and playback['completed']['ended'] and not playback['completed']['error']
    assert playback['silentOpening']['muted'] and cover['visuallyReviewed']
    style=p.read(PROJECT/'qa/style-validation.json')
    assert style['status']=='PASS_WITH_USER_APPROVED_CAPTION_EXCEPTION' and style['captionOnlyText'] and not style['endScreen']
    assert style['exception']=='Retain the user-approved compact gold word highlighting and modest voice-synced scale/slide animation.'
    assert style['decorativeTextLayers']==0 and style['graphicCards']==0 and style['contactSheetReviewed']
    assert style['realMovingFootageCoverage']>=.9 and style['openingShotSeconds']<=1.5 and style['medianShotSeconds']<=2.2 and style['maximumOrdinaryShotSeconds']<=2.8
    assert p.read(PROJECT/'qa/caption-layout.json')['status']=='PASS'
    assert (PROJECT/'qa/mix-asr.json').is_file()
    for file,h in p.read(PROJECT/'qa/render-inputs.json').items():assert sha(PROJECT/file)==h,file
    assert sha(config.thumbnail)==cover['sha256']==approval['approvedCoverSha256']
    assert approval['instruction']=='post' and approval['approvedComposition']=='BeatlesAnimalRule'
    assert approval['platforms']==['youtube','facebook'] and approval['publishNow']
    assert approval['maximumNewUploadsPerPlatform']==1 and not approval['modifyExistingUploads']
    assert approval['requiredUploadCountry']=='US' and not approval['directFallbackAllowed']
    for file,h in approval['approvedMetadata'].items():assert sha(p.PUBLISH/file)==h
    assert approval['youtubeChannelId']==p.CHANNEL and approval['facebookPageId']==p.PAGE
    assert p.read(PROJECT/'qa/speech-verification.json')['status']=='PASS'
    audit=p.read(PROJECT/'qa/source-audit.json');assert audit['status']=='PASS'
    assert audit['timelineSha256']==sha(PROJECT/'src/timeline.json')
    assert audit['planSha256']==sha(PROJECT/'research/final-edit-plan.json')
    assert delivery['compositionId']=='BeatlesAnimalRule'
    assert p.read(PROJECT/'qa/visual-review.json')['status']=='PASS'
    return config,digest

base_facebook_client = p.facebook_client
def facebook_client():
    helper, client = base_facebook_client()
    original_load = helper.load_reel
    original_inspect = helper.inspect_until_ready
    def approved_load(batch, unused):
        reel = original_load(batch, 'facebook-upload.json')
        assert reel.video == VIDEO and reel.thumbnail == (PROJECT / 'output/cover.jpg').resolve() and reel.publish_at is None
        return reel
    def inspect(client, video_id, *args, **kwargs):
        result = original_inspect(client, video_id, *args, **kwargs)
        if result.get('status', {}).get('copyright_check_status', {}).get('matches_found') is True:
            p.save('facebook-processing-alert.json', dict(video_id=video_id, inspection=result, at=p.now(), new_upload_retry_allowed=False))
            raise RuntimeError('Facebook copyright match on ' + video_id + '; inspect this existing upload without creating another copy')
        return result
    helper.load_reel = approved_load
    helper.inspect_until_ready = inspect
    return helper, client

def scanner():
    scan = p.module('ed_tour_fallout_scanner', PROJECT/'scripts/reconcile_before_publish.py')
    scan.PROJECT = PROJECT
    scan.MANIFEST = p.MANIFEST
    scan.related = related
    scan.build_credentials = p.credentials
    # The completed, account-wide preflight is sufficient for this immediate
    # single-upload release. Avoid rescanning hundreds of posts a second time.
    if sys.argv[-1] in ['facebook', 'youtube']:
        from datetime import datetime, timezone
        check = p.read(p.PUBLISH / 'preflight.json')
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(check['checked_at'])).total_seconds()
        if check['safe_to_upload'] and check['sha256'] == DIGEST and 0 <= age < 600:
            def fresh_youtube(title):
                assert title == check['title']
                return check['youtube']
            def fresh_facebook(title):
                assert title == check['title'].removesuffix(' #Shorts')
                return check['facebook']
            scan.youtube_scan = fresh_youtube
            scan.facebook_scan = fresh_facebook
    return scan

def youtube():
    config, digest = p.guard('youtube')
    s = p.service()
    scan = scanner().youtube_scan(config.title)
    assert scan['channel_id'] == p.CHANNEL and not scan['exact_title_matches'] and not scan['topic_matches']
    attempt = p.start_attempt('youtube', digest)
    from googleapiclient.http import MediaFileUpload
    media = MediaFileUpload(str(config.video), mimetype='video/mp4', resumable=False)
    response = s.videos().insert(part='snippet,status', body=p.yt.video_body(config), media_body=media, notifySubscribers=config.notify_subscribers).execute(num_retries=0)
    video_id = response['id']
    attempt.update(state='uploaded', video_id=video_id, recorded_at=p.now())
    p.save('youtube-upload-attempt.json', attempt)
    receipt = dict(success=False, video_id=video_id, shorts_url=f'https://www.youtube.com/shorts/{video_id}', title=config.title, sha256=digest, thumbnail_uploaded=False, privacy_status='private', recorded_at=p.now())
    p.save('youtube-upload-receipt.json', receipt)
    print(json.dumps(receipt), flush=True)
    finish_youtube()

def yt_inspect(s, video_id):
    items=s.videos().list(part='snippet,status,processingDetails,contentDetails',id=video_id).execute().get('items',[])
    assert len(items)==1 and items[0]['snippet']['channelId']==p.CHANNEL
    return items[0]

def finish_youtube():
    config,digest=check_assets()
    receipt=p.read(p.PUBLISH/'youtube-upload-receipt.json')
    assert receipt['sha256']==digest
    video_id=receipt['video_id'];s=p.service()
    if not receipt['thumbnail_uploaded']:
        p.yt.upload_thumbnail(s,video_id,config.thumbnail)
        receipt['thumbnail_uploaded']=True;p.save('youtube-upload-receipt.json',receipt)
    helper=p.module('ed_tour_fallout_yt_processing','remotion-elvis-way-down/scripts/upload_youtube_once.py')
    helper.wait_until_processed(s,video_id)
    current=yt_inspect(s,video_id)
    duration=current['contentDetails']['duration']
    groups=re.fullmatch(r'PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?',duration)
    assert groups, 'Unexpected processed duration: '+duration
    seconds=sum(float(x or 0)*unit for x,unit in zip(groups.groups(),[3600,60,1]))
    assert abs(seconds-28.2)<=1.1, "Processed duration differs from approved 28.2-second export"
    checks=[]
    for i in range(7):
        v=yt_inspect(s,video_id);restriction=v.get('contentDetails',{}).get('regionRestriction')
        checks.append(dict(at=p.now(),regionRestriction=restriction,processing=v.get('processingDetails',{}).get('processingStatus')))
        p.save('youtube-prepublic-availability-checks.json',checks)
        if restriction:
            us_available='US' not in restriction.get('blocked',[]) and ('allowed' not in restriction or 'US' in restriction['allowed'])
            p.save('youtube-restriction-alert.json',dict(video_id=video_id,restriction=restriction,at=p.now(),usAvailable=us_available,new_upload_retry_allowed=False,decision='Publish existing approved video with platform regional restrictions retained' if us_available else 'Hold private because US distribution is blocked'))
            if not us_available:
                raise RuntimeError('YouTube restricts US distribution; keep this existing upload private. No new copy attempted.')
        if i<6:time.sleep(15)
    def membership():return s.playlistItems().list(part='contentDetails',playlistId=p.PLAYLIST,videoId=video_id,maxResults=50).execute().get('items',[])
    found=membership()
    if not found and not (p.PUBLISH/'youtube-playlist-insertion.json').exists():
        insertion=s.playlistItems().insert(part='snippet',body={'snippet':{'playlistId':p.PLAYLIST,'resourceId':{'kind':'youtube#video','videoId':video_id}}}).execute()
        p.save('youtube-playlist-insertion.json',dict(id=insertion['id'],video_id=video_id,at=p.now()))
    for i in range(12):
        found=membership()
        if found:break
        time.sleep(5)
    assert len(found)==1,'Reconcile recorded playlist insertion without another insert'
    if v['status']['privacyStatus']!='public':
        s.videos().update(part='status',body={'id':video_id,'status':{'privacyStatus':'public','selfDeclaredMadeForKids':False,'embeddable':True,'publicStatsViewable':True}}).execute()
    for i in range(12):
        v=yt_inspect(s,video_id)
        if v['status']['privacyStatus']=='public':
            break
        time.sleep(5)
    assert v['snippet']['title']==config.title and v['snippet']['description']==config.description
    assert v['status']['privacyStatus']=='public' and v['status']['uploadStatus']=='processed' and v['processingDetails']['processingStatus']=='succeeded'
    restriction=v.get('contentDetails',{}).get('regionRestriction') or {}
    assert 'US' not in restriction.get('blocked',[]) and ('allowed' not in restriction or 'US' in restriction['allowed'])
    receipt.update(regionRestriction=restriction or None,success=True,privacy_status='public',upload_status='processed',processing_status='succeeded',playlists={'Famous Last Stories Shorts':p.PLAYLIST},recorded_at=p.now())
    p.save('youtube-upload-receipt.json',receipt)
    print(json.dumps(receipt,indent=2),flush=True)

p.finish_youtube=finish_youtube

def finish_facebook():
    config,digest=check_assets()
    receipt=p.read(p.PUBLISH/'facebook-upload-receipt.json')
    attempt=p.read(p.PUBLISH/'facebook-upload-attempt.json')
    assert receipt['sha256']==digest==attempt['sha256']
    assert receipt['video_id']==attempt['video_id'] and attempt['state']=='publish-finalized'
    helper,client=facebook_client()
    for i in range(8):
        try:
            inspection=helper.inspect_until_ready(client,receipt['video_id'])
            break
        except helper.UploadError as error:
            if '"error_subcode": 33' not in str(error) or i==7:raise
            time.sleep(5)
    assert inspection['status']['publishing_phase']['publish_status']=='published'
    if not receipt['thumbnail_applied']:
        client.set_thumbnail(receipt['video_id'],config.thumbnail)
    receipt.update(success=True,thumbnail_applied=True,inspection=inspection,recorded_at=p.now(),reconciledExistingUpload=True)
    p.save('facebook-upload-receipt.json',receipt)
    print(json.dumps(receipt,indent=2),flush=True)

p.finish_facebook=finish_facebook

p.youtube = youtube

p.scanner = scanner
p.related = related
p.check_assets = check_assets
p.facebook_client = facebook_client

base_verify = p.verify
def verify():
    # A public privacy setting does not imply that viewers can play a video.
    with contextlib.redirect_stdout(io.StringIO()):
        base_verify()
    result = p.read(p.PUBLISH / 'verification.json')
    result['both_processed_and_public_setting'] = result['both_published']
    restriction = result.get('youtube', {}).get('region_restriction') or {}
    blocked = restriction.get('blocked', [])
    us_available = 'US' not in blocked and ('allowed' not in restriction or 'US' in restriction['allowed'])
    result['youtube']['worldwide_block'] = False if us_available else None
    result['youtube']['blocked_country_count'] = len(blocked)
    result['youtube']['unrestricted_distribution'] = not restriction
    result['youtube']['us_available'] = us_available
    result['youtube']['availability_basis'] = 'YouTube owner API contentDetails.regionRestriction; absence of US from blocked list, or presence in allowed list. This is not a global playback guarantee.'
    result['both_published'] = result['both_published'] and us_available
    result['status'] = ('PUBLISHED_VERIFIED_WITH_REGIONAL_RESTRICTIONS' if restriction else 'PUBLISHED_VERIFIED') if result['both_published'] else 'PUBLICATION_INCOMPLETE'
    p.save('verification.json', result)
    print(json.dumps({'status': result['status'], 'facebook': result.get('facebook', {}).get('url'), 'youtube': result.get('youtube', {}).get('url'), 'youtubeBlockedCountryCount': len(blocked), 'youtubeUSAvailable': us_available, 'coversAndPlaylistVerified': result['covers_and_playlist_verified']}, indent=2), flush=True)
    return 0 if result['both_published'] and result['covers_and_playlist_verified'] else 4

p.verify = verify

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['preflight', 'youtube', 'facebook', 'verify', 'finish_youtube', 'finish_facebook'])
    args = parser.parse_args()
    try:
        raise SystemExit(getattr(p, args.action)() or 0)
    except Exception as error:
        message = re.sub(r'(access_token=|Bearer |OAuth )[A-Za-z0-9._%~+/-]+', r'\1[REDACTED]', str(error))
        message = re.sub(r'(https?://)[^/@\s]+:[^/@\s]+@', r'\1[REDACTED]@', message)
        p.save(args.action + '-error.json', dict(type=type(error).__name__, message=message, at=p.now(), new_upload_retry_allowed=False))
        print(json.dumps(dict(error=type(error).__name__, message=message)), flush=True)
        raise SystemExit(75 if 'uploadLimitExceeded' in message else 2)
