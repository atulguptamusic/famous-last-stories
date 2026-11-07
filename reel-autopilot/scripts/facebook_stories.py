"""One immediate Facebook Page Story per verified reel, with durable mutation guards.

Invoke through the verified US route, or the exact separately authorized
one-run normal-route wrapper. This publishes a fresh Story container; it never
republishes or edits the source Reel. Existing attempts are
reconciled using GET requests only, including after an interrupted HTTP call.
"""
from __future__ import annotations

import argparse
import contextlib
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlparse

import requests

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT.parent
PAGE_ID = '106862918927256'
API_VERSION = 'v24.0'
VERIFIED = {'PUBLISHED_VERIFIED', 'PUBLISHED_VERIFIED_WITH_REGIONAL_RESTRICTIONS'}
STORY_FIELDS = 'post_id,status,creation_time,media_type,media_id,url'
REASONS = {
    'DISABLED': 'Facebook Stories authorization is disabled or does not cover this reel.',
    'ROUTE_REQUIRED': 'The required verified route environment is missing; no unapproved fallback is allowed.',
    'SOURCE_EVIDENCE_MISMATCH': 'The verified Reel receipts, ownership or source hash do not agree.',
    'SOURCE_UNAVAILABLE': 'The approved source is unavailable; restore it without changing the video.',
    'SOURCE_CHANGED': 'The approved source changed; no Story publication is allowed.',
    'NEEDS_STORY_CUT': 'The verified Reel exceeds the 60-second Story limit and needs an approved Story cut.',
    'UNSUPPORTED_VIDEO': 'The source video does not meet the required Story specifications.',
    'TOKEN_UNAVAILABLE': 'The existing owned Facebook Page token is unavailable.',
    'WRONG_PAGE': 'The authenticated Facebook Page does not match the authorized Page.',
    'UNCERTAIN_MUTATION': 'A Story mutation may have started; reconcile the saved attempt without repeating it.',
    'REMOTE_ERROR': 'Meta rejected the request; reconcile any saved attempt before another action.',
    'REMOTE_RESPONSE': 'Meta returned an unexpected response; reconcile the saved attempt.',
    'REMOTE_VIDEO_ERROR': 'The Story video reported a processing or publication error.',
    'REMOTE_NOT_VERIFIED': 'The Story has not yet been verified through the Page Stories endpoint.',
    'ATTEMPT_MISMATCH': 'The existing Story attempt belongs to different source evidence.',
    'DEADLINE': 'The bounded Story operation ended; reconcile the saved attempt without repeating uploads.',
    'BUSY': 'The Story operation for this run is already running.',
    'INTERNAL_ERROR': 'The Story operation stopped safely; inspect the durable evidence before continuing.',
}


def now():
    return datetime.now(timezone.utc).isoformat()


def read(path):
    return json.loads(Path(path).read_text())


def digest_file(file):
    file.seek(0)
    result = hashlib.file_digest(file, 'sha256').hexdigest()
    file.seek(0)
    return result


def durable(path, value, exclusive=False):
    """Write owned evidence and sync it before each non-idempotent API call."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    raw = (json.dumps(value, indent=2, ensure_ascii=False) + '\n').encode()
    if exclusive:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'wb') as file:
            file.write(raw)
            file.flush()
            os.fsync(file.fileno())
    else:
        fd, temporary = tempfile.mkstemp(prefix='.story-', dir=path.parent)
        try:
            with os.fdopen(fd, 'wb') as file:
                file.write(raw)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


class StoryHold(Exception):
    def __init__(self, code, **safe_details):
        super().__init__(code)
        self.code = code
        self.safe_details = safe_details


def require(condition, code):
    if not condition:
        raise StoryHold(code)


def _direct_route_module():
    """Load only the fixed sibling validator; ordinary proxy checks stay lazy."""
    spec = importlib.util.spec_from_file_location(
        'fls_story_owner_normal_route', Path(__file__).with_name('normal_route_policy.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _direct_route_binding(project):
    module = _direct_route_module()
    binding = module.exception_for(Path(project))
    if binding is None:
        return module, None
    return module, {'path': str(binding['path']), 'sha256': binding['sha256']}


def direct_route_evidence(project, route, final, prepared=None):
    """The one owner-approved test keeps its separate, hash-bound provenance."""
    try:
        module, binding = _direct_route_binding(project)
        key='normalRoutePolicy' if final.get('normalRoutePolicy') else 'oneRunDirectRoute'
        require(binding is not None and final.get(key) == binding, 'SOURCE_EVIDENCE_MISMATCH')
        if prepared is None:
            prepared = read(Path(project) / 'publish/authorization.json')
        require(prepared.get(key) == binding, 'SOURCE_EVIDENCE_MISMATCH')
        require(module.route_ok(Path(project), route) is True, 'ROUTE_REQUIRED')
        return binding
    except StoryHold:
        raise
    except Exception:
        raise StoryHold('ROUTE_REQUIRED') from None


def proxy_environment(project=None):
    if project is not None:
        try:
            module, binding = _direct_route_binding(project)
            if binding is not None:
                module.assert_environment(Path(project))
                return
        except Exception:
            raise StoryHold('ROUTE_REQUIRED') from None
    route = os.environ.get('HTTPS_PROXY', '')
    parsed = urlparse(route)
    require(bool(route) and parsed.scheme in {'http', 'https'} and bool(parsed.hostname), 'ROUTE_REQUIRED')
    require(all(os.environ.get(key) == route for key in ('HTTP_PROXY', 'http_proxy', 'https_proxy')), 'ROUTE_REQUIRED')
    require(os.environ.get('NO_PROXY') == os.environ.get('no_proxy') == '', 'ROUTE_REQUIRED')


def load_context(root, work, project, run_id):
    require(bool(re.fullmatch(r'[A-Za-z0-9_-]+', run_id)), 'SOURCE_EVIDENCE_MISMATCH')
    project = Path(project).absolute()
    require(not project.is_symlink() and project.parent == work and project.is_dir(), 'SOURCE_EVIDENCE_MISMATCH')
    authorization = read(root / 'config/facebook-stories-authorization.json')
    require(authorization.get('authorized') is True and authorization.get('enabled') is True, 'DISABLED')
    require(authorization.get('facebookPageId') == PAGE_ID, 'DISABLED')
    require(authorization.get('requiredUploadCountry') == 'US' and authorization.get('directFallbackAllowed') is False, 'DISABLED')
    require(authorization.get('schedulingAllowed') is False and authorization.get('modifyExistingReels') is False, 'DISABLED')
    require((authorization.get('maxNewStoryContainersPerSegment') == 1 or authorization.get('maxNewStoryContainersPerRun') == 1) and authorization.get('uncertainMutationRetryAllowed') is False, 'DISABLED')
    require(authorization.get('maxStoryDurationSeconds') == 60, 'DISABLED')
    run = read(root / 'runs' / run_id / 'run.json')
    final = read(project / 'publish/final-receipt.json')
    facebook = read(project / 'publish/facebook-upload-receipt.json')
    delivery = read(project / 'delivery.json')
    require(run.get('id') == run_id and run.get('status') in VERIFIED and Path(run.get('projectPath', '')).absolute() == project, 'SOURCE_EVIDENCE_MISMATCH')
    require(final.get('status') in VERIFIED and final.get('runId') == run_id, 'SOURCE_EVIDENCE_MISMATCH')
    require(run.get('receipt') == final, 'SOURCE_EVIDENCE_MISMATCH')
    allowed = run_id in authorization.get('existingRunIds', [])
    if not allowed and authorization.get('futureReels') is True:
        try:
            allowed = datetime.fromisoformat(final['verifiedAt']) >= datetime.fromisoformat(authorization['enabledAt'])
        except (KeyError, TypeError, ValueError):
            allowed = False
    require(allowed, 'DISABLED')
    sha = final.get('sha256')
    require(isinstance(sha, str) and bool(re.fullmatch(r'[0-9a-f]{64}', sha)), 'SOURCE_EVIDENCE_MISMATCH')
    require(sha == facebook.get('sha256') == delivery.get('sha256') == run.get('videoSha256'), 'SOURCE_EVIDENCE_MISMATCH')
    require(facebook.get('success') is True and facebook.get('page_id') == PAGE_ID, 'SOURCE_EVIDENCE_MISMATCH')
    video_id = str(facebook.get('video_id', ''))
    require(bool(re.fullmatch(r'\d+', video_id)), 'SOURCE_EVIDENCE_MISMATCH')
    require(final.get('facebook') == f'https://www.facebook.com/reel/{video_id}/', 'SOURCE_EVIDENCE_MISMATCH')
    inspection = facebook.get('inspection', {})
    require(str(inspection.get('id')) == video_id and inspection.get('status', {}).get('publishing_phase', {}).get('publish_status', '').lower() == 'published', 'SOURCE_EVIDENCE_MISMATCH')
    route = final.get('uploadRoutes', {}).get('facebook', {})
    direct_binding = None
    if not (route.get('country') == 'US' and route.get('expected_ip_matched') is True and route.get('ip') == authorization.get('requiredExitIp')):
        direct_binding = direct_route_evidence(project, route, final)
    require(delivery.get('published') is True and delivery.get('status') in VERIFIED, 'SOURCE_EVIDENCE_MISMATCH')
    duration = delivery.get('durationSeconds')
    require(isinstance(duration, (int, float)) and not isinstance(duration, bool) and math.isfinite(duration) and duration >= 3, 'UNSUPPORTED_VIDEO')
    evidence = root / 'runs' / run_id / 'facebook-stories'
    context = dict(project=project, runId=run_id, pageId=PAGE_ID, sha256=sha,
                sourceReelVideoId=video_id, durationSeconds=duration,
                video=Path(delivery['video']).absolute(), evidence=evidence,
                splitLongReels=authorization.get('splitLongReels') is True,
                authorizationSha256=hashlib.sha256((root / 'config/facebook-stories-authorization.json').read_bytes()).hexdigest())
    if direct_binding is not None:
        context['normalRoutePolicy' if final.get('normalRoutePolicy') else 'oneRunDirectRoute'] = direct_binding
    return context


def token_value(work):
    path = work / '.secrets/facebook-access-token'
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, 'r') as file:
            st = os.fstat(file.fileno())
            require(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and stat.S_IMODE(st.st_mode) == 0o600, 'TOKEN_UNAVAILABLE')
            token = file.read().strip()
            require(bool(token), 'TOKEN_UNAVAILABLE')
            return token
    except OSError:
        raise StoryHold('TOKEN_UNAVAILABLE') from None


@contextlib.contextmanager
def approved_source(context):
    source = context.get('segmentFile', context['video'])
    expected_sha = context.get('segmentSha256', context['sha256'])
    if 'segmentFile' in context:
        staging = Path('/dev/shm') / f"fls-facebook-stories-{context['runId']}" / 'segments' / ('story-parts-' + context['sha256'][:16])
        require(source.parent == staging and not staging.is_symlink(), 'SOURCE_EVIDENCE_MISMATCH')
        staging_stat = staging.lstat()
        require(stat.S_ISDIR(staging_stat.st_mode) and staging_stat.st_uid == os.getuid() and stat.S_IMODE(staging_stat.st_mode) == 0o700, 'SOURCE_EVIDENCE_MISMATCH')
    else:
        require(source.is_relative_to(context['project']), 'SOURCE_EVIDENCE_MISMATCH')
    if not source.exists() and 'segmentFile' not in context:
        reservation = context['evidence'] / 'source-reservation.json'
        try:
            reserved_stat = reservation.lstat()
            require(stat.S_ISREG(reserved_stat.st_mode) and reserved_stat.st_uid == os.getuid() and stat.S_IMODE(reserved_stat.st_mode) == 0o600, 'SOURCE_EVIDENCE_MISMATCH')
            info = read(reservation)
            require(info.get('runId') == context['runId'] and info.get('sha256') == context['sha256'], 'SOURCE_EVIDENCE_MISMATCH')
            source = Path(info['sourceVideo']).absolute()
            allowed_directory = Path('/dev/shm') / f"fls-facebook-stories-{context['runId']}"
            directory_stat = allowed_directory.lstat()
            require(source.parent == allowed_directory and stat.S_ISDIR(directory_stat.st_mode) and directory_stat.st_uid == os.getuid() and stat.S_IMODE(directory_stat.st_mode) == 0o700, 'SOURCE_EVIDENCE_MISMATCH')
        except (OSError, KeyError, ValueError):
            raise StoryHold('SOURCE_UNAVAILABLE') from None
    try:
        fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        raise StoryHold('SOURCE_UNAVAILABLE') from None
    with os.fdopen(fd, 'rb') as file:
        st = os.fstat(file.fileno())
        require(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid(), 'SOURCE_EVIDENCE_MISMATCH')
        require(digest_file(file) == expected_sha, 'SOURCE_CHANGED')
        context['_sourcePath'] = source
        yield file


def probe_source(file):
    try:
        result = subprocess.run(['ffprobe', '-v', 'error', '-show_format', '-show_streams', '-of', 'json', f'/proc/self/fd/{file.fileno()}'],
                                pass_fds=(file.fileno(),), capture_output=True, text=True, timeout=20, check=True)
        data = json.loads(result.stdout)
        video = next(s for s in data['streams'] if s['codec_type'] == 'video')
        duration = float(data['format']['duration'])
        numerator, denominator = video['avg_frame_rate'].split('/')
        fps = float(numerator) / float(denominator)
        require(math.isfinite(duration) and duration >= 3 and video['width'] >= 540 and video['height'] >= 960 and abs(video['width'] / video['height'] - 9 / 16) < .002 and 24 <= fps <= 60, 'UNSUPPORTED_VIDEO')
        return duration
    except (OSError, subprocess.SubprocessError, KeyError, ValueError, ZeroDivisionError, StopIteration):
        raise StoryHold('UNSUPPORTED_VIDEO') from None


class Meta:
    def __init__(self, token, seconds=580):
        self.session = requests.Session()
        self.session.headers.update({'Authorization': f'Bearer {token}'})
        self.token = token
        self.graph = f'https://graph.facebook.com/{API_VERSION}'
        self.deadline = time.monotonic() + seconds

    def remaining(self):
        remaining = self.deadline - time.monotonic()
        require(remaining > 0, 'DEADLINE')
        return remaining

    def request(self, method, path, **kwargs):
        endpoint = path if path.startswith('https://') else f'{self.graph}/{path}'
        try:
            response = self.session.request(method, endpoint, timeout=(10, min(60, self.remaining())), **kwargs)
        except requests.RequestException:
            raise StoryHold('UNCERTAIN_MUTATION' if method == 'POST' else 'REMOTE_ERROR', transportError=True) from None
        return self.response(response)

    @staticmethod
    def response(response):
        try:
            data = response.json()
        except ValueError:
            raise StoryHold('REMOTE_RESPONSE', httpStatus=response.status_code) from None
        if not response.ok:
            error = data.get('error', {}) if isinstance(data, dict) else {}
            safe = {'httpStatus': response.status_code}
            for source, target in [('code', 'metaCode'), ('error_subcode', 'metaSubcode')]:
                value = error.get(source)
                if isinstance(value, int) and not isinstance(value, bool):
                    safe[target] = value
            raise StoryHold('REMOTE_ERROR', **safe)
        require(isinstance(data, dict), 'REMOTE_RESPONSE')
        return data

    def identity(self):
        data = self.request('GET', PAGE_ID, params={'fields': 'id,name'})
        require(str(data.get('id')) == PAGE_ID, 'WRONG_PAGE')

    def stories(self):
        result = []
        after = None
        for _ in range(10):
            params = {'fields': STORY_FIELDS, 'limit': 100, 'since': int(time.time()) - 86400}
            if after:
                params['after'] = after
            data = self.request('GET', f'{PAGE_ID}/stories', params=params)
            require(isinstance(data.get('data'), list), 'REMOTE_RESPONSE')
            result.extend(data['data'])
            paging = data.get('paging', {})
            if not paging.get('next'):
                return result
            after = paging.get('cursors', {}).get('after')
            require(bool(after), 'REMOTE_RESPONSE')
        raise StoryHold('REMOTE_RESPONSE', paginationLimit=True)

    def start(self):
        data = self.request('POST', f'{PAGE_ID}/video_stories', data={'upload_phase': 'start'})
        video_id, upload_url = str(data.get('video_id', '')), data.get('upload_url', '')
        parsed = urlparse(upload_url)
        require(bool(re.fullmatch(r'\d+', video_id)) and parsed.scheme == 'https' and parsed.hostname == 'rupload.facebook.com' and not parsed.username and not parsed.password and parsed.path.endswith('/' + video_id), 'REMOTE_RESPONSE')
        return video_id, upload_url

    def transfer(self, upload_url, file):
        headers = {'Authorization': f'OAuth {self.token}', 'offset': '0', 'file_size': str(os.fstat(file.fileno()).st_size), 'Content-Type': 'application/octet-stream'}
        file.seek(0)
        try:
            response = self.session.post(upload_url, headers=headers, data=file, timeout=(10, min(180, self.remaining())))
        except requests.RequestException:
            raise StoryHold('UNCERTAIN_MUTATION', transportError=True) from None
        require(self.response(response).get('success') is True, 'REMOTE_RESPONSE')

    def inspect(self, video_id):
        return self.request('GET', video_id, params={'fields': 'id,status'})

    def ready(self, video_id, sleep=time.sleep):
        for _ in range(36):
            data = self.inspect(video_id)
            require(str(data.get('id')) == video_id, 'REMOTE_RESPONSE')
            status = data.get('status', {})
            require(status.get('video_status') not in {'error', 'expired'} and not any(status.get(phase, {}).get('status') == 'error' for phase in ('uploading_phase', 'processing_phase', 'publishing_phase')), 'REMOTE_VIDEO_ERROR')
            # The finish call starts publication/processing. Transfer completion,
            # rather than processing completion, is its prerequisite.
            if status.get('video_status') == 'ready' or status.get('uploading_phase', {}).get('status') == 'complete':
                return data
            self.remaining()
            sleep(min(5, self.remaining()))
        raise StoryHold('REMOTE_NOT_VERIFIED')

    def finish(self, video_id):
        data = self.request('POST', f'{PAGE_ID}/video_stories', data={'video_id': video_id, 'upload_phase': 'finish'})
        require(data.get('success') is True and bool(re.fullmatch(r'\d+(?:_\d+)?', str(data.get('post_id', '')))), 'REMOTE_RESPONSE')
        return str(data['post_id'])


def matching_story(stories, video_id, post_id=None):
    found = [s for s in stories if str(s.get('media_id')) == str(video_id) and (post_id is None or str(s.get('post_id')) == str(post_id)) and str(s.get('status', '')).lower() == 'published']
    require(len(found) <= 1, 'REMOTE_RESPONSE')
    if not found:
        return None
    story = found[0]
    url = urlparse(story.get('url', ''))
    require(url.scheme == 'https' and url.hostname in {'facebook.com', 'www.facebook.com'} and url.path.startswith('/stories/'), 'REMOTE_RESPONSE')
    require(bool(re.fullmatch(r'\d+(?:_\d+)?', str(story.get('post_id', '')))), 'REMOTE_RESPONSE')
    return story


def base_receipt(context):
    result = {key: context[key] for key in ('runId', 'pageId', 'sha256', 'sourceReelVideoId', 'authorizationSha256')}
    for key in ('segmentSha256', 'index', 'startSeconds', 'endSeconds', 'startFrame', 'endFrame', 'oneRunDirectRoute', 'normalRoutePolicy'):
        if key in context:
            result[key] = context[key]
    return result


def verified(context, attempt, story):
    receipt = base_receipt(context)
    receipt.update(status='PUBLISHED_VERIFIED', success=True, storyVideoId=str(story['media_id']), postId=str(story['post_id']), url=story['url'], verifiedAt=now(), facebookSchedulingUsed=False, newStoryContainers=0 if attempt.get('adoptedExistingStory') else 1)
    durable(context['evidence'] / 'receipt.json', receipt)
    attempt.update(state='verified', storyVideoId=receipt['storyVideoId'], postId=receipt['postId'], verifiedAt=receipt['verifiedAt'])
    durable(context['evidence'] / 'attempt.json', attempt)
    return receipt


def execute(context, api, probe=probe_source, sleep=time.sleep):
    evidence = context['evidence']
    attempt_path = evidence / 'attempt.json'
    api.identity()
    stories = api.stories()
    durable(evidence / 'stories-preflight.json', {'checkedAt': now(), 'stories': stories})
    if attempt_path.exists():
        attempt = read(attempt_path)
        checked = ('runId', 'pageId', 'sha256', 'sourceReelVideoId') + (('segmentSha256', 'index', 'startFrame', 'endFrame') if 'segmentFile' in context else ())
        require(all(attempt.get(key) == context[key] for key in checked), 'ATTEMPT_MISMATCH')
        require(attempt.get('oneRunDirectRoute') == context.get('oneRunDirectRoute') and attempt.get('normalRoutePolicy') == context.get('normalRoutePolicy'), 'ATTEMPT_MISMATCH')
        story_id = attempt.get('storyVideoId')
        if story_id:
            story = matching_story(stories, story_id, attempt.get('postId'))
            if story:
                return verified(context, attempt, story)
            inspection = api.inspect(str(story_id))
            durable(evidence / 'reconciliation-video-status.json', {'checkedAt': now(), 'inspection': inspection})
        raise StoryHold('UNCERTAIN_MUTATION', existingAttemptState=attempt.get('state', 'unknown'))
    existing = None if 'segmentFile' in context else matching_story(stories, context['sourceReelVideoId'])
    if existing:
        attempt = dict(base_receipt(context), state='existing-story-observed', adoptedExistingStory=True, recordedAt=now())
        durable(attempt_path, attempt, exclusive=True)
        return verified(context, attempt, existing)
    require(context['durationSeconds'] <= 60, 'NEEDS_STORY_CUT')
    with approved_source(context) as file:
        duration = probe(file)
        require(duration <= 60, 'NEEDS_STORY_CUT')
        require(abs(duration - context['durationSeconds']) < .2, 'SOURCE_EVIDENCE_MISMATCH')
        attempt = dict(base_receipt(context), state='start-requested', startedAt=now(), durationSeconds=duration)
        durable(attempt_path, attempt, exclusive=True)
        story_id, upload_url = api.start()
        require(story_id != context['sourceReelVideoId'], 'REMOTE_RESPONSE')
        attempt.update(state='container-created', storyVideoId=story_id, recordedAt=now())
        durable(attempt_path, attempt)
        attempt.update(state='transfer-requested', recordedAt=now())
        durable(attempt_path, attempt)
        api.transfer(upload_url, file)
        attempt.update(state='transferred', recordedAt=now())
        durable(attempt_path, attempt)
        require(digest_file(file) == context.get('segmentSha256', context['sha256']), 'SOURCE_CHANGED')
        inspection = api.ready(story_id, sleep=sleep)
        durable(evidence / 'processing-status.json', {'checkedAt': now(), 'inspection': inspection})
        attempt.update(state='finish-requested', recordedAt=now())
        durable(attempt_path, attempt)
        post_id = api.finish(story_id)
        attempt.update(state='publish-finalized', postId=post_id, recordedAt=now())
        durable(attempt_path, attempt)
    for _ in range(24):
        stories = api.stories()
        durable(evidence / 'stories-verification.json', {'checkedAt': now(), 'stories': stories})
        story = matching_story(stories, story_id, post_id)
        if story:
            return verified(context, attempt, story)
        api.remaining()
        sleep(min(5, api.remaining()))
    raise StoryHold('REMOTE_NOT_VERIFIED', storyVideoId=story_id, postId=post_id)


def prepare_assets(source, approved_sha, staging):
    # Lazy import keeps ordinary short Story publication independent of FFmpeg
    # derivative preparation. The original short MP4 is always uploaded intact.
    from story_assets import prepare_story_assets
    return prepare_story_assets(source, approved_sha, staging, max_seconds=60)


def validate_plan(context, plan):
    require(plan.get('runId') == context['runId'] and plan.get('approvedSha256') == context['sha256'], 'SOURCE_EVIDENCE_MISMATCH')
    assets = plan.get('parts')
    require(isinstance(assets, list) and 1 < len(assets) <= 32, 'UNSUPPORTED_VIDEO')
    previous = 0
    source_frames = assets[0].get('sourceFrameCount')
    staging = Path('/dev/shm') / f"fls-facebook-stories-{context['runId']}" / 'segments' / ('story-parts-' + context['sha256'][:16])
    for index, asset in enumerate(assets, 1):
        require(asset.get('approvedSha256') == context['sha256'] and asset.get('index') == index, 'SOURCE_EVIDENCE_MISMATCH')
        require(asset.get('sourceFrameCount') == source_frames and isinstance(source_frames, int), 'SOURCE_EVIDENCE_MISMATCH')
        start, end = asset.get('startFrame'), asset.get('endFrame')
        require(isinstance(start, int) and isinstance(end, int) and start == previous and end > start, 'SOURCE_EVIDENCE_MISMATCH')
        require(asset.get('frameCount') == end - start, 'SOURCE_EVIDENCE_MISMATCH')
        duration = asset.get('durationSeconds')
        require(isinstance(duration, (int, float)) and math.isfinite(duration) and 3 <= duration <= 60, 'UNSUPPORTED_VIDEO')
        require(abs(asset.get('sourceDurationSeconds', -1) - context['durationSeconds']) < .2, 'SOURCE_EVIDENCE_MISMATCH')
        require(bool(re.fullmatch(r'[0-9a-f]{64}', asset.get('sha256', ''))), 'SOURCE_EVIDENCE_MISMATCH')
        require(Path(asset.get('file', '')).absolute().parent == staging, 'SOURCE_EVIDENCE_MISMATCH')
        previous = end
    require(previous == source_frames, 'SOURCE_EVIDENCE_MISMATCH')
    return assets


def execute_all(context, api, probe=probe_source, sleep=time.sleep):
    """Preserve legacy one-part attempts; publish longer approved reels in order."""
    if context['durationSeconds'] <= 60 or (context['evidence'] / 'attempt.json').exists():
        receipt = execute(context, api, probe=probe, sleep=sleep)
        receipt.update(parts=[{key: receipt[key] for key in ('storyVideoId', 'postId', 'url', 'status', 'success')}], partCount=1, completeCoverage=True)
        durable(context['evidence'] / 'receipt.json', receipt)
        return receipt
    require(context.get('splitLongReels') is True, 'NEEDS_STORY_CUT')
    plan_path = context['evidence'] / 'parts-plan.json'
    if plan_path.exists():
        plan = read(plan_path)
    else:
        require(not list(context['evidence'].glob('part-*/attempt.json')), 'ATTEMPT_MISMATCH')
        # The same approved MP4, baked captions and audio are split into complete
        # consecutive frame ranges. No narrative/content edits are introduced.
        with approved_source(context) as file:
            duration = probe(file)
            require(abs(duration - context['durationSeconds']) < .2, 'SOURCE_EVIDENCE_MISMATCH')
            staging_parent = Path('/dev/shm') / f"fls-facebook-stories-{context['runId']}"
            staging_parent.mkdir(exist_ok=True, mode=0o700)
            parent_stat = staging_parent.lstat()
            require(stat.S_ISDIR(parent_stat.st_mode) and parent_stat.st_uid == os.getuid() and stat.S_IMODE(parent_stat.st_mode) == 0o700, 'SOURCE_EVIDENCE_MISMATCH')
            assets = prepare_assets(context['_sourcePath'], context['sha256'], staging_parent / 'segments')
            assets = [dict(asset, size=Path(asset['file']).stat().st_size) for asset in assets]
            require(digest_file(file) == context['sha256'], 'SOURCE_CHANGED')
            plan = dict(runId=context['runId'], approvedSha256=context['sha256'], createdAt=now(), parts=assets, fullOriginalCoverage=True)
            validate_plan(context, plan)
            durable(plan_path, plan, exclusive=True)
    assets = validate_plan(context, plan)
    context['partialParts'] = []
    for asset in assets:
        child = dict(context)
        child.update(evidence=context['evidence'] / f"part-{asset['index']:03d}",
                     segmentFile=Path(asset['file']).absolute(), segmentSha256=asset['sha256'],
                     durationSeconds=asset['durationSeconds'])
        for key in ('index', 'startSeconds', 'endSeconds', 'startFrame', 'endFrame'):
            child[key] = asset[key]
        context['activePartIndex'] = asset['index']
        # Stop between parts before reserving a fresh mutation if this invocation
        # has exhausted its budget. A later run can safely begin the unstarted part.
        if not (child['evidence'] / 'attempt.json').exists():
            require(api.remaining() >= 30, 'DEADLINE')
        part = execute(child, api, probe=probe, sleep=sleep)
        context['partialParts'].append(part)
        durable(context['evidence'] / 'partial-progress.json', {
            'runId': context['runId'], 'sha256': context['sha256'],
            'checkedAt': now(), 'parts': context['partialParts'], 'plannedPartCount': len(assets)})
    receipt = base_receipt(context)
    receipt.update(status='PUBLISHED_VERIFIED', success=True, partCount=len(assets),
                   parts=context['partialParts'], completeCoverage=True, verifiedAt=now(),
                   facebookSchedulingUsed=False, newStoryContainers=sum(p['newStoryContainers'] for p in context['partialParts']),
                   storyVideoId=context['partialParts'][0]['storyVideoId'],
                   postId=context['partialParts'][0]['postId'], url=context['partialParts'][0]['url'])
    durable(context['evidence'] / 'receipt.json', receipt)
    return receipt


def held_status(context, hold):
    if hold.code == 'NEEDS_STORY_CUT':
        return 'NEEDS_STORY_CUT'
    if not context or hold.code not in {'DEADLINE', 'UNCERTAIN_MUTATION', 'REMOTE_NOT_VERIFIED', 'REMOTE_ERROR'}:
        return 'HELD'
    evidence = context['evidence']
    if 'activePartIndex' in context:
        evidence = evidence / f"part-{context['activePartIndex']:03d}"
    attempt_path = evidence / 'attempt.json'
    if not attempt_path.exists():
        return 'PENDING' if context.get('partialParts') else 'HELD'
    attempt = read(attempt_path)
    # An accepted/uncertain finish can become visible after this bounded run.
    # Re-running will perform GET-only reconciliation of that same container.
    if attempt.get('storyVideoId') and attempt.get('state') in {'finish-requested', 'publish-finalized', 'verified'}:
        return 'RECONCILE_REQUIRED'
    return 'HELD'


def cleanup_success_assets(root: Path, run_id: str) -> dict:
    """Remove only hash-bound owned RAM media after verified, authorized-route Stories.

    Evidence and unknown files/directories are always retained. This function is
    called by the parent only after it has durably stamped the actual route proof.
    """
    root = Path(root)
    require(bool(re.fullmatch(r'[A-Za-z0-9_-]+', run_id)), 'SOURCE_EVIDENCE_MISMATCH')
    evidence = root / 'runs' / run_id / 'facebook-stories'
    result = dict(runId=run_id, checkedAt=now(), status='HELD', removed=[], missing=[], held=[])

    def owned_json(path):
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, 'r') as file:
            st = os.fstat(file.fileno())
            require(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_nlink == 1 and stat.S_IMODE(st.st_mode) == 0o600, 'SOURCE_EVIDENCE_MISMATCH')
            return json.load(file)

    try:
        receipt = owned_json(evidence / 'receipt.json')
        authorization = read(root / 'config/facebook-stories-authorization.json')
        run = read(root / 'runs' / run_id / 'run.json')
        sha = receipt.get('sha256')
        require(authorization.get('authorized') is True and authorization.get('facebookPageId') == PAGE_ID and authorization.get('requiredUploadCountry') == 'US' and authorization.get('directFallbackAllowed') is False, 'DISABLED')
        require(receipt.get('success') is True and receipt.get('status') == 'PUBLISHED_VERIFIED' and receipt.get('runId') == run_id and receipt.get('pageId') == PAGE_ID, 'SOURCE_EVIDENCE_MISMATCH')
        require(isinstance(sha, str) and bool(re.fullmatch(r'[0-9a-f]{64}', sha)) and run.get('videoSha256') == sha and run.get('receipt', {}).get('sha256') == sha and run.get('status') in VERIFIED, 'SOURCE_EVIDENCE_MISMATCH')
        require(run.get('receipt', {}).get('facebook') == f"https://www.facebook.com/reel/{receipt.get('sourceReelVideoId')}/", 'SOURCE_EVIDENCE_MISMATCH')
        scoped = run_id in authorization.get('existingRunIds', [])
        if not scoped and authorization.get('futureReels') is True:
            scoped = datetime.fromisoformat(run['receipt']['verifiedAt']) >= datetime.fromisoformat(authorization['enabledAt'])
        require(scoped, 'DISABLED')
        route = receipt.get('uploadRoute', {})
        if not (route.get('country') == 'US' and route.get('expected_ip_matched') is True and route.get('ip') == authorization.get('requiredExitIp')):
            project = Path(run.get('projectPath', '')).absolute()
            binding = direct_route_evidence(project, route, run.get('receipt', {}))
            require(receipt.get('normalRoutePolicy' if run.get('receipt', {}).get('normalRoutePolicy') else 'oneRunDirectRoute') == binding, 'SOURCE_EVIDENCE_MISMATCH')
        plan_path = evidence / 'parts-plan.json'
        if plan_path.exists():
            require(receipt.get('completeCoverage') is True, 'SOURCE_EVIDENCE_MISMATCH')
            plan = owned_json(plan_path)
            assets = validate_plan(dict(runId=run_id, sha256=sha, durationSeconds=run.get('receipt', {}).get('durationSeconds', plan['parts'][0]['sourceDurationSeconds'])), plan)
            parts = receipt.get('parts')
            require(isinstance(parts, list) and len(parts) == len(assets) and receipt.get('partCount') == len(assets), 'SOURCE_EVIDENCE_MISMATCH')
            for asset, part in zip(assets, parts):
                require(part.get('success') is True and part.get('status') == 'PUBLISHED_VERIFIED' and part.get('sha256') == sha and part.get('segmentSha256') == asset['sha256'] and part.get('index') == asset['index'], 'SOURCE_EVIDENCE_MISMATCH')
        else:
            require(receipt.get('completeCoverage', True) is True and receipt.get('partCount', 1) == 1 and not list(evidence.glob('part-*/attempt.json')), 'SOURCE_EVIDENCE_MISMATCH')
            legacy = owned_json(evidence / 'attempt.json')
            require(legacy.get('state') == 'verified' and legacy.get('sha256') == sha and legacy.get('storyVideoId') == receipt.get('storyVideoId') and legacy.get('postId') == receipt.get('postId'), 'SOURCE_EVIDENCE_MISMATCH')
            require(all(legacy.get(key) == receipt.get(key) for key in ('runId', 'pageId', 'sourceReelVideoId')), 'SOURCE_EVIDENCE_MISMATCH')
            require(legacy.get('oneRunDirectRoute') == receipt.get('oneRunDirectRoute') and legacy.get('normalRoutePolicy') == receipt.get('normalRoutePolicy'), 'SOURCE_EVIDENCE_MISMATCH')
            duration = legacy.get('durationSeconds')
            require(isinstance(duration, (int, float)) and math.isfinite(duration) and 3 <= duration <= 60, 'SOURCE_EVIDENCE_MISMATCH')
            assets = []
        result['sha256'] = sha
        candidates = [dict(file=asset['file'], sha256=asset['sha256'], size=asset.get('size'), kind='story-segment') for asset in assets]
        reservation_path = evidence / 'source-reservation.json'
        if reservation_path.exists():
            reservation = owned_json(reservation_path)
            expected = Path('/dev/shm') / f'fls-facebook-stories-{run_id}' / 'reel.mp4'
            require(reservation.get('runId') == run_id and reservation.get('sha256') == sha and reservation.get('sourceVideo') == str(expected), 'SOURCE_EVIDENCE_MISMATCH')
            candidates.append(dict(file=str(expected), sha256=sha, size=reservation.get('size'), kind='reserved-source'))
        for candidate in candidates:
            path = Path(candidate['file'])
            row = dict(candidate)
            try:
                expected_parent = Path('/dev/shm') / f'fls-facebook-stories-{run_id}'
                if candidate['kind'] == 'story-segment':
                    expected_parent = expected_parent / 'segments' / ('story-parts-' + sha[:16])
                    require(bool(re.fullmatch(r'part-\d{3}\.mp4', path.name)), 'SOURCE_EVIDENCE_MISMATCH')
                require(path.parent == expected_parent and path.is_absolute(), 'SOURCE_EVIDENCE_MISMATCH')
                ancestor = path.parent
                while ancestor != Path('/dev/shm'):
                    st = ancestor.lstat()
                    require(stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and stat.S_IMODE(st.st_mode) == 0o700, 'SOURCE_EVIDENCE_MISMATCH')
                    ancestor = ancestor.parent
                if not path.exists() and not path.is_symlink():
                    result['missing'].append(row)
                    continue
                require(isinstance(candidate['size'], int) and not isinstance(candidate['size'], bool) and candidate['size'] > 0, 'SOURCE_EVIDENCE_MISMATCH')
                fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
                with os.fdopen(fd, 'rb') as file:
                    fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    before = os.fstat(file.fileno())
                    require(stat.S_ISREG(before.st_mode) and before.st_uid == os.getuid() and before.st_nlink == 1 and before.st_size == candidate['size'], 'SOURCE_EVIDENCE_MISMATCH')
                    require(digest_file(file) == candidate['sha256'], 'SOURCE_CHANGED')
                    after = os.fstat(file.fileno())
                    current = path.lstat()
                    require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns), 'SOURCE_CHANGED')
                    require((current.st_dev, current.st_ino, current.st_nlink) == (after.st_dev, after.st_ino, 1), 'SOURCE_CHANGED')
                    path.unlink()
                    row['removedAt'] = now()
                    result['removed'].append(row)
            except (StoryHold, OSError) as exc:
                row['code'] = exc.code if isinstance(exc, StoryHold) else 'RAM_FILE_GUARD'
                result['held'].append(row)
        result['status'] = 'HELD' if result['held'] else 'COMPLETE'
    except (StoryHold, OSError, KeyError, ValueError, TypeError) as exc:
        result['held'].append({'code': exc.code if isinstance(exc, StoryHold) else 'CLEANUP_EVIDENCE_GUARD'})
    durable(evidence / 'cleanup.json', result)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, required=True)
    parser.add_argument('--run-id', required=True)
    args = parser.parse_args(argv)
    context = None
    lock_file = None
    try:
        proxy_environment(args.project)
        context = load_context(ROOT, WORK, args.project, args.run_id)
        evidence = context['evidence']
        evidence.mkdir(parents=True, exist_ok=True, mode=0o700)
        lock_file = (evidence / 'stories.lock').open('a')
        try:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise StoryHold('BUSY') from None
        api = Meta(token_value(WORK))
        receipt = execute_all(context, api)
        print(json.dumps(receipt), flush=True)
        return 0
    except Exception as exc:
        hold = exc if isinstance(exc, StoryHold) else StoryHold('INTERNAL_ERROR', errorType=type(exc).__name__)
        receipt = base_receipt(context) if context else {'runId': args.run_id}
        receipt.update(status=held_status(context, hold), success=False, code=hold.code, reason=REASONS[hold.code], checkedAt=now(), **hold.safe_details)
        if context and 'partialParts' in context:
            receipt.update(parts=context['partialParts'], activePartIndex=context.get('activePartIndex'), completeCoverage=False)
        if context and hold.code != 'BUSY':
            old = context['evidence'] / 'receipt.json'
            # A disabled/reconciliation failure must not erase already verified evidence.
            if not old.exists() or read(old).get('success') is not True:
                durable(old, receipt)
        print(json.dumps(receipt), flush=True)
        return 2
    finally:
        if lock_file is not None:
            lock_file.close()


if __name__ == '__main__':
    sys.exit(main())
