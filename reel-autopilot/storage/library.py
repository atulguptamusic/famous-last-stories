#!/usr/bin/env python3
"""Private content-addressed Drive media library, using documented connector tools.

This module makes no remote mutations. A caller uploads the local URI returned
by begin-upload with the existing Drive connector, then supplies its result.
Signed connector download URLs are accepted only through stdin and never saved.
Source originals are never removed by this module. CLI operations use one lock.
"""
from __future__ import annotations

import argparse
import contextlib
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
from urllib.parse import parse_qsl, urlsplit

_spec = importlib.util.spec_from_file_location('fls_library_archive', Path(__file__).with_name('archive.py'))
archive = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(archive)

BASE = Path(__file__).resolve().parent
WORK = BASE.parent.parent
STATE = BASE / 'library'
CONFIG = BASE / 'library-config.json'
RAM_ROOT = Path('/dev/shm')
MIB = 1024 ** 2
PART_BYTES = 90 * MIB
RAM_RESERVE_BYTES = 512 * MIB
DEFAULT_CACHE_BYTES = 2 * 1024 ** 3
DEFAULT_DISK_RESERVE_BYTES = 2 * 1024 ** 3
OWNER = archive.OWNER
HEX = re.compile(r'[0-9a-f]{64}')
REMOTE_ID = re.compile(r'[A-Za-z0-9_-]{3,180}')
MEDIA_SUFFIXES = archive.MEDIA_SUFFIXES
EXCLUDED_DIRS = archive.EXCLUDED_DIRS | {
    'reel-autopilot', 'output', 'outputs', 'publish', 'exports', 'export',
    'qa', 'review', 'render', 'inspection', 'inspections', 'evidence',
    'remotion-toolchain', 'repair', '.secrets', '.Trash',
}
SECRET_WORD = re.compile(r'(?i)(?:token|secret|password|credential|signature|authorization|access_key|api_key)')


def now():
    return datetime.now(timezone.utc).isoformat()


def _owned_directory(path, create=False):
    path = Path(path)
    if not path.is_absolute() or '..' in path.parts or path.resolve() != path:
        raise ValueError('Unsafe directory')
    if create:
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
    s = path.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid != os.geteuid():
        raise ValueError('Owned directory required')
    return path


def _regular(path, owner=True):
    p = Path(path)
    if not p.is_absolute() or '..' in p.parts or p.resolve() != p:
        raise ValueError('Unsafe or symlinked file')
    s = p.lstat()
    if not stat.S_ISREG(s.st_mode) or (owner and s.st_uid != os.geteuid()):
        raise ValueError('Owned regular file required')
    return p


def _read(path):
    p = _regular(path)
    if p.stat().st_size > 32 * MIB:
        raise ValueError('Oversized library metadata')
    return json.loads(p.read_text())


def _save(path, data):
    p = Path(path)
    _owned_directory(p.parent, create=True)
    if p.exists() or p.is_symlink():
        _regular(p)
    # Exclusive random temporary file; no predictable symlink target.
    fd, temporary = tempfile.mkstemp(prefix='.library-write-', dir=p.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, 'w') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, p)
        directory_fd = os.open(p.parent, os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def config(require_remote=False):
    c = _read(CONFIG) if CONFIG.exists() else {}
    if c.get('owner', OWNER).lower() != OWNER:
        raise ValueError('Library owner must match existing private archive owner')
    c.setdefault('owner', OWNER)
    c.setdefault('cache_bytes', DEFAULT_CACHE_BYTES)
    c.setdefault('disk_reserve_bytes', DEFAULT_DISK_RESERVE_BYTES)
    for key in ('cache_bytes', 'disk_reserve_bytes'):
        if type(c[key]) is not int or c[key] < MIB:
            raise ValueError('Positive bounded cache and reserve are required')
    if require_remote and not REMOTE_ID.fullmatch(str(c.get('folder_id', ''))):
        raise ValueError('Verified private library folder must be configured')
    return c


def asset_id(value):
    if not isinstance(value, str) or not HEX.fullmatch(value):
        raise ValueError('Expected full content SHA256 asset ID')
    return value


def manifest_path(value):
    return STATE / 'objects' / asset_id(value) / 'manifest.json'


def _manifest(value):
    m = _read(manifest_path(value))
    if m.get('schema_version') != 1 or m.get('asset_id') != value or m.get('hashes', {}).get('sha256') != value:
        raise ValueError('Invalid content manifest')
    if m.get('owner') != OWNER or m.get('extension') not in MEDIA_SUFFIXES or type(m['hashes'].get('size')) is not int or m['hashes']['size'] < 1 or not re.fullmatch(r'[0-9a-f]{32}', str(m['hashes'].get('md5', ''))):
        raise ValueError('Invalid media identity or extension')
    parts = m.get('parts', [])
    if not parts or [p.get('index') for p in parts] != list(range(1, len(parts) + 1)):
        raise ValueError('Invalid contiguous part index')
    offset = 0
    for p in parts:
        h = p.get('hashes', {})
        if type(h.get('size')) is not int or h['size'] < 1 or not HEX.fullmatch(str(h.get('sha256', ''))) or not re.fullmatch(r'[0-9a-f]{32}', str(h.get('md5', ''))):
            raise ValueError('Invalid part digest')
        if p.get('sidecar'):
            if p is not parts[-1] or h['size'] > MIB:
                raise ValueError('Invalid restore sidecar')
            snapshot = p.get('snapshot')
            if not isinstance(snapshot, dict) or snapshot.get('asset_id') != value or snapshot.get('hashes') != m['hashes'] or snapshot.get('extension') != m['extension'] or snapshot.get('owner') != OWNER or snapshot.get('folder_id') != m.get('folder_id'):
                raise ValueError('Restore sidecar content identity differs')
            encoded = (json.dumps(snapshot, indent=2, ensure_ascii=False) + '\n').encode()
            if archive.digest([encoded]) != h:
                raise ValueError('Restore sidecar metadata differs from remotely sealed bytes')
        else:
            if p.get('offset') != offset or h['size'] > PART_BYTES:
                raise ValueError('Invalid bounded part offset')
            offset += h['size']
        if not re.fullmatch(re.escape(value) + r'(?:\.raw\.part-[0-9]{4}|\.restore\.json)', str(p.get('name', ''))):
            raise ValueError('Unsafe content object name')
    if offset != m['hashes'].get('size'):
        raise ValueError('Part sizes do not match asset size')
    if m.get('folder_id') and not REMOTE_ID.fullmatch(m['folder_id']):
        raise ValueError('Invalid private parent ID')
    return m


def _part(m, index):
    if type(index) is not int or index < 1:
        raise ValueError('Positive part index required')
    matches = [p for p in m['parts'] if p['index'] == index]
    if len(matches) != 1:
        raise ValueError('Unknown library part')
    return matches[0]


def source_path(value):
    p = Path(value)
    if not p.is_absolute():
        p = WORK / p
    p = _regular(p)
    relative = p.relative_to(WORK)
    if any(segment in EXCLUDED_DIRS or segment.startswith('.') for segment in relative.parts[:-1]):
        raise ValueError('Evidence, exports, dependencies and hidden paths are protected')
    if p.suffix.lower() not in MEDIA_SUFFIXES or p.name.lower().startswith(('cover', 'final-', 'final.', 'contact-sheet')) or SECRET_WORD.search(p.name):
        raise ValueError('Only source media may enter the reusable library')
    if p.stat().st_size < 1:
        raise ValueError('Empty source media')
    return p


def provenance(data):
    if not isinstance(data, dict):
        raise ValueError('Source provenance object required')
    if len(json.dumps(data, ensure_ascii=False)) > 64 * 1024:
        raise ValueError('Oversized provenance')
    # Only provenance fields, never arbitrary opaque connector/tool responses.
    allowed = {'source_url', 'artist', 'event', 'title', 'source_start', 'source_end', 'usage_context', 'project', 'ledger_path', 'downloaded_at', 'notes', 'original_filename'}
    if set(data) - allowed:
        raise ValueError('Unsupported provenance field')
    out = dict(data)
    for key, value in out.items():
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            raise ValueError('Provenance values must be scalar source facts')
        if isinstance(value, str) and (len(value) > 8192 or archive.POTENTIAL_SECRET.search(value.encode()) or re.search(r'https?://[^\s/]+\.oaiusercontent\.com', value, re.I)):
            raise ValueError('Unsafe provenance value')
    if out.get('source_url'):
        u = urlsplit(str(out['source_url']))
        if u.scheme not in {'http', 'https'} or not u.hostname or u.username or u.password or u.hostname.endswith('.oaiusercontent.com') or any(SECRET_WORD.search(k) for k, _ in parse_qsl(u.query)):
            raise ValueError('Public source URL required; no signed transport URLs')
    return out


def _seal(path):
    before = archive.signature(path)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    full_sha, full_md5 = hashlib.sha256(), hashlib.md5()
    parts, offset = [], 0
    try:
        with os.fdopen(fd, 'rb') as f:
            while True:
                remaining, sha, md5, count = PART_BYTES, hashlib.sha256(), hashlib.md5(), 0
                while remaining:
                    chunk = f.read(min(MIB, remaining))
                    if not chunk:
                        break
                    full_sha.update(chunk); full_md5.update(chunk)
                    sha.update(chunk); md5.update(chunk)
                    count += len(chunk); remaining -= len(chunk)
                if not count:
                    break
                parts.append({'index': len(parts) + 1, 'offset': offset, 'hashes': {'size': count, 'sha256': sha.hexdigest(), 'md5': md5.hexdigest()}, 'status': 'registered'})
                offset += count
            if archive.signature(path) != before:
                raise ValueError('Source changed while being sealed')
        full = {'size': offset, 'sha256': full_sha.hexdigest(), 'md5': full_md5.hexdigest()}
        if offset != before['size']:
            raise ValueError('Source bytes changed')
        return before, full, parts
    finally:
        # fdopen normally closes it; close only if conversion itself failed.
        try:
            os.close(fd)
        except OSError:
            pass


def register(value, source_provenance=None):
    p = source_path(value)
    source_provenance = provenance(source_provenance or {})
    sig, h, parts = _seal(p)
    mp = manifest_path(h['sha256'])
    alias = {'path': str(p), 'signature': sig, 'registered_at': now(), 'provenance': source_provenance}
    if mp.exists():
        m = _manifest(h['sha256'])
        if m['hashes'] != h:
            raise ValueError('Content identity collision')
        previous = next((a for a in m.get('aliases', []) if a['path'] == str(p)), None)
        if previous:
            alias['provenance'] = {**previous.get('provenance', {}), **source_provenance}
            if alias['provenance'] != previous.get('provenance', {}):
                alias['provenance_history'] = previous.get('provenance_history', []) + [previous.get('provenance', {})]
            elif previous.get('provenance_history'):
                alias['provenance_history'] = previous['provenance_history']
        m['aliases'] = [a for a in m.get('aliases', []) if a['path'] != str(p)] + [alias]
        _save(mp, m)
        return {'status': 'deduplicated_verified' if m['status'] == 'verified' else 'deduplicated_pending', 'asset_id': h['sha256'], 'manifest': str(mp), 'hashes': h, 'parts': len(m['parts']), 'alias_cloud_provenance_covered': alias_covered(m, alias)}
    for part in parts:
        part['name'] = h['sha256'] + '.raw.part-' + str(part['index']).zfill(4)
    m = {'schema_version': 1, 'asset_id': h['sha256'], 'status': 'registered', 'created_at': now(), 'hashes': h, 'extension': p.suffix.lower(), 'owner': OWNER, 'aliases': [alias], 'parts': parts, 'format': 'Concatenate raw parts in index order; verify complete asset SHA256 and MD5 before use.'}
    _save(mp, m)
    return {'status': 'registered', 'asset_id': h['sha256'], 'manifest': str(mp), 'hashes': h, 'parts': len(parts)}


def alias_covered(m, alias):
    """Cloud sidecar covers only the source facts present when it was sealed.

    Identical media content can be deduplicated without pretending that a new
    source attribution or usage context was included in the prior cloud copy.
    """
    if m['status'] != 'verified' or not m['parts'][-1].get('sidecar'):
        return False
    keys = ('path', 'signature', 'provenance', 'provenance_history')
    return any(all(a.get(k) == alias.get(k) for k in keys)
               for a in m['parts'][-1].get('snapshot', {}).get('aliases', []))


def inventory(root=None, limit=10000):
    root = _owned_directory(Path(root or WORK))
    root.relative_to(WORK)
    rows, skipped = [], 0
    for directory, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in EXCLUDED_DIRS and not d.startswith('.') and not (Path(directory) / d).is_symlink())
        for name in sorted(files):
            p = Path(directory) / name
            if p.suffix.lower() not in MEDIA_SUFFIXES:
                continue
            try:
                p = source_path(p)
                rows.append({'path': str(p), 'signature': archive.signature(p)})
            except (OSError, ValueError):
                skipped += 1
            if len(rows) >= limit:
                return {'status': 'inventory', 'files': rows, 'total_bytes': sum(r['signature']['size'] for r in rows), 'truncated': True, 'skipped': skipped}
    return {'status': 'inventory', 'files': rows, 'total_bytes': sum(r['signature']['size'] for r in rows), 'truncated': False, 'skipped': skipped}


def _source(m):
    for alias in m.get('aliases', []):
        try:
            p = source_path(alias['path'])
            # Registration sealed the complete asset against this inode/time
            # identity. Each prepared range is independently hashed below;
            # avoid rereading a many-GB source for every 90-MiB part.
            if archive.signature(p) == alias['signature']:
                return p
        except (OSError, ValueError):
            continue
    raise ValueError('No unchanged registered local source; restore from verified cloud object')


def _stage_path(m, p):
    path = Path(p.get('staging_path', ''))
    if not path.is_absolute() or path.parent.parent != RAM_ROOT or not path.parent.name.startswith('fls-library-') or path.name != p['name']:
        raise ValueError('Unexpected RAM staging path')
    _owned_directory(path.parent)
    _regular(path)
    if archive.hashes(path) != p['hashes']:
        raise ValueError('RAM staging bytes changed')
    return path


def _ram_admit(size):
    if shutil.disk_usage(RAM_ROOT).free < size + RAM_RESERVE_BYTES:
        raise ValueError('Insufficient RAM staging reserve; no disk fallback')
    mem = Path('/proc/meminfo')
    if mem.exists():
        available = next((int(line.split()[1]) * 1024 for line in mem.read_text().splitlines() if line.startswith('MemAvailable:')), 0)
        if available < size + RAM_RESERVE_BYTES:
            raise ValueError('Insufficient available memory for bounded staging')


def prepare(value, index=None):
    m = _manifest(value)
    c = config(require_remote=True)
    if m['status'] == 'verified':
        _verified(m)
        return {'status': 'already_verified', 'asset_id': value, 'parts': len(m['parts'])}
    if m.get('folder_id') not in (None, c['folder_id']):
        raise ValueError('Content upload parent cannot change')
    if index is None:
        index = next((p['index'] for p in m['parts'] if p['status'] != 'verified'), len(m['parts']) + 1)
    if index == len(m['parts']) + 1 and not m['parts'][-1].get('sidecar'):
        if not all(p['status'] == 'verified' for p in m['parts']):
            raise ValueError('Raw parts must be verified before sealing restore sidecar')
        snapshot = {'schema_version': 1, 'asset_id': value, 'hashes': m['hashes'], 'extension': m['extension'], 'owner': OWNER, 'folder_id': c['folder_id'], 'aliases': m['aliases'], 'parts': [{k: p[k] for k in ('index', 'offset', 'name', 'hashes', 'remote_id', 'remote_url')} for p in m['parts']], 'format': m['format']}
        raw = (json.dumps(snapshot, indent=2, ensure_ascii=False) + '\n').encode()
        if len(raw) > MIB:
            raise ValueError('Restore sidecar exceeds metadata bound')
        p = {'index': index, 'name': value + '.restore.json', 'hashes': archive.digest([raw]), 'status': 'registered', 'sidecar': True, 'snapshot': snapshot}
        m['parts'].append(p)
    p = _part(m, index)
    if p['status'] == 'verified':
        return {'status': 'already_verified', 'asset_id': value, 'part': index}
    if p.get('upload_attempt_at'):
        raise ValueError('Attempted upload requires reconciliation, not another upload')
    if p.get('staging_path') and Path(p['staging_path']).exists():
        _stage_path(m, p)
        return {'status': 'staged', 'asset_id': value, 'part': p}
    # A single RAM part per content asset, and no wholesale large-file copy.
    if any(q is not p and q.get('staging_path') and Path(q['staging_path']).exists() for q in m['parts']):
        raise ValueError('Release the prior verified RAM stage before preparing another part')
    _ram_admit(p['hashes']['size'])
    stage = Path(tempfile.mkdtemp(prefix='fls-library-', dir=RAM_ROOT))
    target = stage / p['name']
    try:
        if p.get('sidecar'):
            raw = (json.dumps(p['snapshot'], indent=2, ensure_ascii=False) + '\n').encode()
            with target.open('xb') as f:
                f.write(raw); f.flush(); os.fsync(f.fileno())
        else:
            original = _source(m)
            identity = archive.signature(original)
            with original.open('rb') as source, target.open('xb') as f:
                source.seek(p['offset']); remaining = p['hashes']['size']
                while remaining:
                    chunk = source.read(min(MIB, remaining))
                    if not chunk:
                        raise ValueError('Source ended during part preparation')
                    f.write(chunk); remaining -= len(chunk)
                f.flush(); os.fsync(f.fileno())
            if archive.signature(original) != identity:
                raise ValueError('Source changed during part preparation')
        os.chmod(target, 0o400)
        if archive.hashes(target) != p['hashes']:
            raise ValueError('Part differs from sealed content bytes')
        p.update(staging_path=str(target), status='staged', staged_at=now())
        m.update(folder_id=c['folder_id'], status='uploading')
        _save(manifest_path(value), m)
        return {'status': 'staged', 'asset_id': value, 'part': p}
    except Exception:
        if target.exists() and target.resolve() == target:
            target.unlink()
        stage.rmdir()
        raise


def begin_upload(value, index):
    m = _manifest(value); p = _part(m, index)
    if p.get('upload_attempt_at') or p.get('remote_id'):
        raise ValueError('Upload already attempted; reconcile instead of retrying')
    path = _stage_path(m, p)
    p.update(status='upload_attempted', upload_attempt_at=now())
    _save(manifest_path(value), m)
    return {'file_uri': str(path), 'file_name': p['name'], 'mime_type': 'application/json' if p.get('sidecar') else 'application/octet-stream', 'parent_folder_id': m['folder_id']}


def record_upload(value, index, response):
    m = _manifest(value); p = _part(m, index)
    rid = response.get('id')
    if not p.get('upload_attempt_at') or not response.get('success') or not REMOTE_ID.fullmatch(str(rid or '')) or response.get('title', response.get('name')) != p['name'] or response.get('parent_id', response.get('parent_folder_id')) != m['folder_id']:
        raise ValueError('Durable attempted upload and exact response identity required')
    if p.get('remote_id') not in (None, rid):
        raise ValueError('Different remote response already recorded')
    u = urlsplit(response.get('url', ''))
    if u.scheme != 'https' or u.netloc != 'drive.google.com' or u.path != '/file/d/' + rid + '/view' or u.fragment:
        raise ValueError('Unexpected private Drive file URL')
    if p.get('status') == 'verified':
        return {'status': 'verified', 'remote_id': rid}
    p.update(status='uploaded', remote_id=rid, remote_url='https://drive.google.com' + u.path, uploaded_at=now())
    _save(manifest_path(value), m)
    return {'status': 'uploaded', 'remote_id': rid}


def _payload(m, p, payload):
    if not p.get('remote_id'):
        raise ValueError('Durable remote file ID required')
    meta = payload['metadata']
    permissions = {(q.get('type'), q.get('role'), q.get('emailAddress', '').lower()) for q in meta.get('permissions', [])}
    if permissions != {('user', 'owner', OWNER)} or meta.get('shared') is True or meta.get('source_visibility_status') in {'public', 'shared'}:
        raise ValueError('Media must remain private to the existing owner')
    if meta.get('id') != p['remote_id'] or meta.get('title', meta.get('name')) != p['name'] or meta.get('parent_ids') != [m['folder_id']] or int(meta.get('size', -1)) != p['hashes']['size']:
        raise ValueError('Remote metadata identity, parent or size mismatch')
    if meta.get('md5Checksum') and meta['md5Checksum'] != p['hashes']['md5']:
        raise ValueError('Remote metadata MD5 differs')
    fetched = payload['fetch']
    if fetched.get('id') != p['remote_id'] or fetched.get('parent_ids') != [m['folder_id']] or int(fetched.get('file_size_bytes', -1)) != p['hashes']['size']:
        raise ValueError('Fetched media identity mismatch')
    url = fetched.get('file_uri', {}).get('download_url')
    if not url:
        raise ValueError('Transient streamed connector download reference missing')
    return url


def _verification_proof(m, p, payload, readback, checked_at):
    """Persist only bounded actual identity/privacy and byte-digest evidence.

    Never persist the fetch's file_uri, signed URL, connector payload, or any
    credential. Expected hashes are not relabeled as measured readback hashes.
    """
    meta, fetched = payload['metadata'], payload['fetch']
    permissions = [{'type': q.get('type'), 'role': q.get('role'),
                    'emailAddress': q.get('emailAddress', '').lower()}
                   for q in meta['permissions']]
    return {'schema_version': 1,
            'method': 'private_identity_and_complete_streamed_sha256_md5',
            'verified_at': checked_at,
            'metadata': {'id': meta['id'], 'name': meta.get('title', meta.get('name')),
                         'parent_ids': list(meta['parent_ids']), 'size': int(meta['size']),
                         'md5Checksum': meta.get('md5Checksum'),
                         'shared': meta.get('shared'), 'permissions': permissions,
                         'source_visibility_status': meta.get('source_visibility_status')},
            'fetch_identity': {'id': fetched['id'], 'parent_ids': list(fetched['parent_ids']),
                               'file_size_bytes': int(fetched['file_size_bytes'])},
            'readback': dict(readback), 'expected': dict(p['hashes']),
            'owner': OWNER, 'folder_id': m['folder_id']}


def verify(value, index, payload, chunks=archive.streamed_chunks):
    m = _manifest(value); p = _part(m, index)
    url = _payload(m, p, payload)
    readback = archive.digest(chunks(url, p['hashes']['size']))
    if readback != p['hashes']:
        raise ValueError('Full remote content SHA256, MD5 or size mismatch')
    checked_at = now()
    p.update(status='verified', verified_at=checked_at, verification='Private identity and complete streamed SHA256/MD5 readback',
             verification_proof=_verification_proof(m, p, payload, readback, checked_at))
    if m['parts'][-1].get('sidecar') and all(q['status'] == 'verified' for q in m['parts']):
        m.update(status='verified', verified_at=now())
    _save(manifest_path(value), m)
    return {'status': 'verified', 'asset_id': value, 'all_parts_verified': m['status'] == 'verified', 'remote_id': p['remote_id']}


def release_stage(value, index):
    m = _manifest(value); p = _part(m, index)
    if p['status'] != 'verified':
        raise ValueError('Unverified staged bytes must be preserved')
    if not p.get('staging_path') or not Path(p['staging_path']).exists():
        return {'status': 'stage_already_absent', 'asset_id': value, 'part': index}
    path = _stage_path(m, p)
    with archive.guarded_files([path]) as guard:
        guard.check(path)
        if archive.hashes(path) != p['hashes']:
            raise ValueError('Staging identity changed before release')
        guard.check(path); path.unlink()
    path.parent.rmdir()
    p['stage_released_at'] = now(); _save(manifest_path(value), m)
    return {'status': 'verified_stage_released', 'asset_id': value, 'part': index}


def _cache():
    return _owned_directory(STATE / 'cache', create=True)


def _cache_size():
    cache = _cache(); total = 0
    for directory, dirs, files in os.walk(cache, followlinks=False):
        for d in dirs:
            _owned_directory(Path(directory) / d)
        for name in files:
            p = _regular(Path(directory) / name)
            total += p.stat().st_size
    return total


def _disk_admit(additional):
    c = config()
    if additional < 0 or _cache_size() + additional > c['cache_bytes']:
        raise ValueError('Owned media cache budget would be exceeded; no automatic eviction')
    if shutil.disk_usage(_cache()).free < additional + c['disk_reserve_bytes']:
        raise ValueError('Local disk reserve would be exceeded')


def _verified(m):
    if m['status'] != 'verified' or not m['parts'][-1].get('sidecar') or not all(p['status'] == 'verified' for p in m['parts']):
        raise ValueError('All raw objects and restore sidecar must be remotely verified')


def cached_path(value):
    m = _manifest(value)
    return STATE / 'cache' / (value + m['extension'])


def restore_part(value, index, payload, chunks=archive.streamed_chunks):
    m = _manifest(value); _verified(m); p = _part(m, index)
    if p.get('sidecar'):
        raise ValueError('Sidecar is metadata, not raw media')
    final = cached_path(value)
    if final.exists() or final.is_symlink():
        _regular(final)
        if archive.hashes(final) != m['hashes']:
            raise ValueError('Cache target exists with different bytes; no overwrite')
        return {'status': 'already_cached', 'path': str(final), 'asset_id': value}
    directory = _owned_directory(_cache() / (value + '.partial'), create=True)
    target = directory / ('part-' + str(index).zfill(4))
    if target.exists() or target.is_symlink():
        _regular(target)
        if archive.hashes(target) != p['hashes']:
            raise ValueError('Partial target has different bytes; explicit reconciliation required')
        return {'status': 'part_already_cached', 'part': index, 'asset_id': value}
    # Reserve room for the complete asset AND its verified part assembly, not
    # just this first tiny part. Existing different cached assets remain intact.
    total_partial = sum(q.stat().st_size for q in directory.iterdir() if q.is_file())
    _disk_admit(2 * m['hashes']['size'] - total_partial)
    url = _payload(m, p, payload)
    fd, temporary = tempfile.mkstemp(prefix='.download-', dir=directory)
    temp = Path(temporary)
    try:
        sha, md5, size = hashlib.sha256(), hashlib.md5(), 0
        with os.fdopen(fd, 'wb') as f:
            for chunk in chunks(url, p['hashes']['size']):
                size += len(chunk)
                if size > p['hashes']['size']:
                    raise ValueError('Download exceeded sealed raw part size')
                sha.update(chunk); md5.update(chunk); f.write(chunk)
            f.flush(); os.fsync(f.fileno())
        if {'size': size, 'sha256': sha.hexdigest(), 'md5': md5.hexdigest()} != p['hashes']:
            raise ValueError('Restored remote part differs from sealed bytes')
        os.chmod(temp, 0o400)
        # link() atomically fails rather than overwriting a new target.
        os.link(temp, target); temp.unlink()
        checked_at = now()
        p['cached_part_at'] = checked_at
        p.update(verified_at=checked_at,
                 verification='Private identity and complete streamed SHA256/MD5 readback',
                 verification_proof=_verification_proof(m, p, payload,
                     {'size': size, 'sha256': sha.hexdigest(), 'md5': md5.hexdigest()}, checked_at))
        m['verified_at'] = checked_at
        _save(manifest_path(value), m)
        return {'status': 'part_cached_verified', 'asset_id': value, 'part': index, 'bytes': size}
    finally:
        if temp.exists() and temp.resolve() == temp:
            temp.unlink()


def finish_restore(value):
    m = _manifest(value); _verified(m)
    final = cached_path(value)
    if final.exists() or final.is_symlink():
        _regular(final)
        if archive.hashes(final) != m['hashes']:
            raise ValueError('Cache target differs; never overwrite')
        return {'status': 'cached_verified', 'asset_id': value, 'path': str(final), 'hashes': m['hashes']}
    directory = _owned_directory(_cache() / (value + '.partial'))
    raw = [p for p in m['parts'] if not p.get('sidecar')]
    paths = [directory / ('part-' + str(p['index']).zfill(4)) for p in raw]
    for p, path in zip(raw, paths):
        _regular(path)
        if archive.hashes(path) != p['hashes']:
            raise ValueError('Cached raw part changed')
    _disk_admit(m['hashes']['size'])
    fd, temporary = tempfile.mkstemp(prefix='.assemble-', dir=_cache())
    temp = Path(temporary)
    try:
        with archive.guarded_files(paths) as guard:
            with os.fdopen(fd, 'wb') as f:
                for p, path in zip(raw, paths):
                    guard.check(path)
                    with path.open('rb') as part_file:
                        shutil.copyfileobj(part_file, f, MIB)
                    guard.check(path)
                f.flush(); os.fsync(f.fileno())
            if archive.hashes(temp) != m['hashes']:
                raise ValueError('Complete restored media digest differs')
            os.chmod(temp, 0o400); os.link(temp, final); temp.unlink()
            m['cache'] = {'path': str(final), 'hashes': m['hashes'], 'signature': archive.signature(final), 'verified_at': now()}
            _save(manifest_path(value), m)
            for path in paths:
                guard.check(path); path.unlink()
        directory.rmdir()
        return {'status': 'cached_verified', 'asset_id': value, 'path': str(final), 'hashes': m['hashes']}
    finally:
        if temp.exists() and temp.resolve() == temp:
            temp.unlink()


def release_cache(value, materialized_target):
    """Release only our restored cache after an exact separate source copy exists.

    Original media eviction is deliberately a different coordinator operation.
    This command neither removes nor mutates the materialized project copy.
    """
    m = _manifest(value); _verified(m)
    target = source_path(materialized_target)
    cache = cached_path(value)
    if target == cache or target.is_relative_to(STATE):
        raise ValueError('A separately materialized source copy is required')
    if not cache.exists() and not cache.is_symlink():
        if archive.hashes(target) != m['hashes']:
            raise ValueError('Materialized media differs from the verified object')
        return {'status': 'cache_already_absent', 'asset_id': value, 'materialized_target': str(target)}
    _regular(cache)
    before_cache, before_target = archive.signature(cache), archive.signature(target)
    if before_cache['nlink'] != 1 or (before_cache['dev'], before_cache['ino']) == (before_target['dev'], before_target['ino']):
        raise ValueError('Cache release requires a separate regular source copy')
    with archive.guarded_files([cache, target]) as guard:
        guard.check()
        if archive.signature(cache) != before_cache or archive.signature(target) != before_target or archive.hashes(cache) != m['hashes'] or archive.hashes(target) != m['hashes']:
            raise ValueError('Cache or separately materialized source changed')
        guard.check()
        # Durable reference survives a crash between unlink and final metadata.
        m['cache_release'] = {'status': 'started', 'started_at': now(), 'materialized_target': str(target), 'target_signature': before_target, 'hashes': m['hashes']}
        _save(manifest_path(value), m)
        guard.check(cache); cache.unlink()
        m['cache_release'].update(status='released', released_at=now())
        if m.get('cache'):
            m['cache']['released_at'] = now()
        _save(manifest_path(value), m)
    return {'status': 'verified_cache_released', 'asset_id': value, 'materialized_target': str(target), 'bytes': m['hashes']['size']}


def lookup(query=None, value=None):
    if value:
        manifests = [_manifest(asset_id(value))]
    else:
        root = STATE / 'objects'
        manifests = [_manifest(p.name) for p in sorted(root.iterdir()) if p.is_dir() and HEX.fullmatch(p.name)] if root.exists() else []
    rows = []
    for m in manifests:
        if query and query.casefold() not in json.dumps(m.get('aliases', []), ensure_ascii=False).casefold():
            continue
        local = []
        for a in m.get('aliases', []):
            try:
                if archive.signature(source_path(a['path'])) == a['signature']:
                    local.append(a['path'])
            except (OSError, ValueError):
                pass
        cached = cached_path(m['asset_id'])
        cache_valid = False
        if cached.exists() and not cached.is_symlink():
            cache_valid = archive.hashes(_regular(cached)) == m['hashes']
        rows.append({'asset_id': m['asset_id'], 'status': m['status'], 'hashes': m['hashes'], 'extension': m['extension'], 'aliases': [{**a, 'cloud_provenance_covered': alias_covered(m, a)} for a in m.get('aliases', [])], 'local_paths': local, 'cache_path': str(cached) if cache_valid else None, 'raw_parts': len([p for p in m['parts'] if not p.get('sidecar')]), 'remote_verified': m['status'] == 'verified', 'manifest': str(manifest_path(m['asset_id']))})
    return {'status': 'library_index', 'assets': rows, 'count': len(rows)}


@contextlib.contextmanager
def locked():
    _owned_directory(STATE, create=True)
    path = STATE / '.lock'
    if path.exists() or path.is_symlink():
        _regular(path)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['inventory', 'register', 'status', 'prepare', 'begin-upload', 'record-upload', 'verify', 'release-stage', 'restore-part', 'finish-restore', 'release-cache', 'lookup'])
    parser.add_argument('value', nargs='?')
    parser.add_argument('--part', type=int)
    parser.add_argument('--provenance')
    parser.add_argument('--root')
    parser.add_argument('--query')
    parser.add_argument('--materialized-target')
    args = parser.parse_args()
    os.umask(0o077)
    with locked():
        if args.command == 'inventory':
            result = inventory(args.root)
        elif args.command == 'lookup':
            result = lookup(args.query, args.value)
        elif args.command == 'register':
            result = register(args.value, _read(Path(args.provenance)) if args.provenance else {})
        elif args.command == 'status':
            result = _manifest(asset_id(args.value))
        elif args.command == 'prepare':
            result = prepare(asset_id(args.value), args.part)
        elif args.command == 'begin-upload':
            result = begin_upload(asset_id(args.value), args.part)
        elif args.command == 'record-upload':
            result = record_upload(asset_id(args.value), args.part, archive.read_payload())
        elif args.command == 'verify':
            result = verify(asset_id(args.value), args.part, archive.read_payload())
        elif args.command == 'release-stage':
            result = release_stage(asset_id(args.value), args.part)
        elif args.command == 'restore-part':
            result = restore_part(asset_id(args.value), args.part, archive.read_payload())
        elif args.command == 'release-cache':
            result = release_cache(asset_id(args.value), args.materialized_target)
        else:
            result = finish_restore(asset_id(args.value))
        print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        # Transport exceptions may include signed URLs. Persist neither exception
        # text nor payload; stdout contains only this safe failure classification.
        print(json.dumps({'status': 'held', 'error_type': type(exc).__name__, 'source_originals_untouched': True}))
        sys.exit(1)
