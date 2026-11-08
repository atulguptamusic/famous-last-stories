#!/usr/bin/env python3
"""Direct Google Drive transport for the verified archive (owner choice, 8 Nov 2026).

Owner: "New Google sign-in". The archive used to depend on a Drive connector that
only Codex had; Claude workers stopped with MISSING_CONNECTOR. This does the same
steps with the owner's own Google sign-in (rclone config, .secrets/rclone-drive.conf),
without an LLM, and every safety decision stays in archive.py:
  prepare -> begin-upload -> one upload -> record-upload -> private-owner metadata and
  full SHA256/MD5 readback -> reconcile-ctime -> release.
It never deletes or changes anything on Drive, never re-uploads a part whose attempt
outcome is unknown, and uploads only into archive.FOLDER_ID.
"""
import argparse, contextlib, fcntl, importlib.util, json, os, re, subprocess, sys, time
from pathlib import Path
from urllib.parse import urlsplit
import requests

BASE = Path(__file__).resolve().parent
CONF = BASE.parents[1] / '.secrets/rclone-drive.conf'
API = 'https://www.googleapis.com'
GUARD_BUSY = 'CANONICAL_GUARD_BUSY'
MODES = {'initial_archive', 'retention_review'}
spec = importlib.util.spec_from_file_location('fls_archive_direct', BASE / 'archive.py')
A = importlib.util.module_from_spec(spec); spec.loader.exec_module(A)


def token():
    # rclone refreshes the stored sign-in when it is near expiry and saves it back.
    subprocess.run(['rclone', '--config', str(CONF), 'lsf', 'drive:', '--dirs-only', '--max-depth', '1'],
                   check=True, capture_output=True, timeout=180)
    match = re.search(r'^token = (\{.*\})$', CONF.read_text(), re.M)
    return json.loads(match.group(1))['access_token']


def get(path, **params):
    response = None
    for attempt in range(2):
        response = requests.get(API + path, params=params, headers={'Authorization': 'Bearer ' + token()}, timeout=(15, 60))
        if response.status_code != 401: break
        time.sleep(12)
    if response.status_code != 200: raise ValueError('Drive read failed: HTTP %d' % response.status_code)
    return response.json()


def check_destination():
    if get('/drive/v3/about', fields='user(emailAddress)')['user']['emailAddress'].lower() != A.OWNER:
        raise ValueError('Signed-in Google account is not the archive owner')
    folder = get('/drive/v3/files/' + A.FOLDER_ID, fields='id,ownedByMe,shared,trashed,mimeType')
    if (folder.get('ownedByMe') is not True or folder.get('shared') is not False or folder.get('trashed') is not False
            or folder.get('mimeType') != 'application/vnd.google-apps.folder'):
        raise ValueError('Archive folder is not the private owner folder')


class Refused(ValueError):
    """Drive declined before any upload session existed, so no file can have been created."""


def error_reason(response):
    try: return response.json()['error']['errors'][0]['reason']
    except Exception: return 'unknown'


def upload(ticket):
    path = Path(ticket['file_uri']); size = path.stat().st_size
    if ticket['parent_folder_id'] != A.FOLDER_ID: raise ValueError('Unexpected upload destination')
    start = None
    for wait in (5, 15, 30, 60, 90, 0):  # the sign-in's shared Google quota sometimes answers 403 rate-limit
        start = requests.post(API + '/upload/drive/v3/files', params={'uploadType': 'resumable', 'fields': 'id,name,parents'},
                              headers={'Authorization': 'Bearer ' + token(), 'X-Upload-Content-Type': ticket['mime_type'],
                                       'X-Upload-Content-Length': str(size)},
                              json={'name': ticket['file_name'], 'parents': [A.FOLDER_ID]}, timeout=(15, 60))
        if start.status_code == 200 and 'Location' in start.headers: break
        if start.status_code not in (403, 429) and start.status_code < 500: break
        print(json.dumps({'retry': start.status_code, 'reason': error_reason(start)}), flush=True); time.sleep(wait)
    if start.status_code != 200 or 'Location' not in start.headers:
        raise Refused('Drive refused the upload: HTTP %d %s' % (start.status_code, error_reason(start)))
    with path.open('rb') as handle:
        done = requests.put(start.headers['Location'], data=handle,
                            headers={'Content-Length': str(size), 'Content-Type': ticket['mime_type']}, timeout=(30, 900))
    if done.status_code not in (200, 201): raise ValueError('Drive upload outcome unknown: HTTP %d' % done.status_code)
    body = done.json()
    return {'success': True, 'id': body['id'], 'title': body['name'], 'parent_id': body['parents'][0] if body.get('parents') == [A.FOLDER_ID] else None,
            'url': 'https://drive.google.com/file/d/' + body['id'] + '/view'}


def readback(url, maximum):
    parts = urlsplit(url)
    if parts.scheme != 'https' or parts.netloc != 'www.googleapis.com' or not parts.path.startswith('/drive/v3/files/'):
        raise ValueError('Unexpected connector download host')
    with requests.get(url, stream=True, timeout=(15, 120), allow_redirects=False,
                      headers={'Authorization': 'Bearer ' + token(), 'Accept-Encoding': 'identity'}) as response:
        if response.status_code != 200: raise ValueError('Connector readback unavailable')
        count = 0
        for chunk in response.iter_content(A.MIB):
            count += len(chunk)
            if count > maximum: raise ValueError('Readback exceeds sealed archive size')
            yield chunk


@contextlib.contextmanager
def state_lock():
    A.STATE.mkdir(parents=True, exist_ok=True)
    with (A.STATE / '.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def verify_part(project, part):
    remote = part['remote_id']
    row = get('/drive/v3/files/' + remote, fields='id,name,size,parents,shared,md5Checksum,permissions(type,role,emailAddress)')
    metadata = {'id': row['id'], 'title': row['name'], 'size': row['size'], 'parent_ids': row.get('parents'),
                'shared': row.get('shared'), 'md5Checksum': row.get('md5Checksum'), 'permissions': row.get('permissions', [])}
    fetched = {'id': row['id'], 'parent_ids': row.get('parents'), 'file_size_bytes': row['size'],
               'file_uri': {'download_url': API + '/drive/v3/files/' + remote + '?alt=media'}}
    with state_lock(): A.verify(project, part['index'], {'metadata': metadata, 'fetch': fetched}, chunks=readback)


def undo_refused_attempt(path, index):
    manifest = A.read(path); part = A.part_for(manifest, index)
    if part.get('remote_id') or part.get('status') != 'upload_attempted': raise ValueError('A part has an unknown upload outcome; reconcile it, never re-upload')
    part.setdefault('refused_attempts', []).append({'at': part.pop('upload_attempt_at'), 'recorded': A.now()})
    part['status'] = 'staged'; A.save(path, manifest)


def run(project, mode):
    if mode not in MODES: raise ValueError('This archive mode still needs its exact reviewed worker')
    os.umask(0o077)
    project = A.project_path(project); path = A.manifest_path(project)
    check_destination()
    if mode == 'initial_archive' or not path.exists() or A.read(path).get('status') != 'verified':
        with state_lock(): A.prepare(project)
        for part in A.read(path)['parts']:
            if part.get('remote_id'): continue
            if part.get('upload_attempt_at'): raise ValueError('A part has an unknown upload outcome; reconcile it, never re-upload')
            with state_lock(): ticket = A.begin_upload(project, part['index'], archive_lock_held=True)
            try: response = upload(ticket)
            except Refused:
                with state_lock(): undo_refused_attempt(path, part['index'])
                raise
            with state_lock(): A.record_upload(project, part['index'], response)
    manifest = A.read(path)
    if not manifest['parts'] or any(not p.get('remote_id') for p in manifest['parts']):
        raise ValueError('Durable upload response required')
    for part in manifest['parts']: verify_part(project, part)
    manifest = A.read(path)
    done = {'projectPath': str(project), 'manifestPath': str(path), 'verifiedParts': sum(p['status'] == 'verified' for p in manifest['parts']),
            'remoteIds': [p['remote_id'] for p in manifest['parts']]}
    if manifest['status'] != 'verified' or done['verifiedParts'] != len(manifest['parts']):
        raise ValueError('Fresh complete remote readback is required')
    try:
        with state_lock():
            A.reconcile_ctime(project, archive_lock_held=True)
            released = A.release(project, apply=True, archive_lock_held=True)
    except ValueError as error:
        if str(error).startswith('Canonical ') and str(error).endswith(' lock is busy'):
            return dict(done, status='held', releasedLocalBytes=0, reason=GUARD_BUSY)
        raise
    performed = A.read(path).get('cleanup', {}).get('performed') is True
    return dict(done, status='offloaded' if performed else 'verified', releasedLocalBytes=int(released.get('bytes', 0)) if performed else 0,
                reason=str(released.get('status', 'verified'))[:200])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project'); parser.add_argument('--mode', required=True); parser.add_argument('--result', required=True)
    args = parser.parse_args()
    result = run(args.project, args.mode)
    Path(args.result).write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result))


if __name__ == '__main__':
    try: main()
    except Exception as error:
        # Never serialize transport text: it can contain upload session URLs.
        reason = str(error)[:300] if type(error) is ValueError else type(error).__name__
        print(json.dumps({'status': 'held', 'reason': reason})); sys.exit(1)
