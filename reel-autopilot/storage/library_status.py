#!/usr/bin/env python3
"""Bounded, read-only, allowlisted media-library status; never a cloud recheck."""
from collections import Counter
from datetime import datetime
import hashlib
import itertools
import json
import os
from pathlib import Path
import re
import stat

ROOT = Path(__file__).resolve().parent.parent
MAX_RECORDS = 4000
MAX_FILE_BYTES = 2 * 1024 ** 2
MAX_TOTAL_BYTES = 32 * 1024 ** 2
HEX = re.compile(r'[a-f0-9]{64}')
ID = re.compile(r'[A-Za-z0-9_-]{3,200}')
OBJECT_STATUSES = {'registered', 'uploading', 'verified'}
MIGRATION_STATUSES = {'QUEUED', 'EVICTION_PREPARED', 'OFFLOADED', 'RESTORED', 'ACCEPTANCE_RETAINED'}
MAINTENANCE_STATUSES = {'DISABLED', 'HELD', 'RUNNING', 'VERIFIED', 'DEFERRED', 'LIBRARY_MAINTAINED', 'NO_LIBRARY_DUE', 'NO_BOUNDED_BATCH', 'PREARCHIVE_READY'}
MAINTENANCE_SCOPES = {'maintenance', 'legacy_migration', 'prearchive'}
MEDIA = {'.mp4', '.mov', '.mkv', '.webm', '.avi', '.mp3', '.m4a', '.aac', '.wav', '.flac', '.ogg', '.opus', '.png', '.jpg', '.jpeg', '.webp'}


def natural(value, maximum=2 ** 50):
    return type(value) is int and 0 <= value <= maximum


def enum(value, allowed, fallback):
    return value if isinstance(value, str) and value in allowed else fallback


class Reader:
    def __init__(self, root):
        self.root = root
        self.used = 0
        self.skipped = 0
        self.exhausted = False

    def read(self, path):
        try:
            path = Path(path)
            if not path.is_relative_to(self.root) or path.resolve() != path:
                raise ValueError('Unsafe metadata path')
            before = path.lstat()
            if not stat.S_ISREG(before.st_mode) or before.st_uid != os.geteuid() or before.st_size > MAX_FILE_BYTES:
                raise ValueError('Unbounded or unowned metadata')
            if self.used + before.st_size > MAX_TOTAL_BYTES:
                self.exhausted = True; return None
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
            with os.fdopen(fd, 'rb') as handle:
                opened = os.fstat(handle.fileno())
                if not stat.S_ISREG(opened.st_mode) or (opened.st_dev, opened.st_ino, opened.st_size) != (before.st_dev, before.st_ino, before.st_size):
                    raise ValueError('Metadata changed')
                raw = handle.read(MAX_FILE_BYTES + 1)
            self.used += len(raw)
            after = path.lstat()
            unchanged = all(getattr(after, key) == getattr(before, key) for key in ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns'))
            if len(raw) > MAX_FILE_BYTES or not unchanged:
                raise ValueError('Metadata changed or exceeded its bound')
            result = json.loads(raw)
            return result if isinstance(result, dict) else None
        except (OSError, ValueError, TypeError, RuntimeError):
            self.skipped += 1; return None


def timestamp(value):
    try:
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return stamp.tzinfo is not None
    except (AttributeError, TypeError, ValueError): return False


def hashes(value):
    return (isinstance(value, dict) and natural(value.get('size')) and value['size'] > 0 and
            isinstance(value.get('sha256'), str) and HEX.fullmatch(value['sha256']) and
            isinstance(value.get('md5'), str) and re.fullmatch(r'[a-f0-9]{32}', value['md5']))


def proof_valid(part, owner, folder):
    proof = part.get('verification_proof')
    if not isinstance(proof, dict): return False
    metadata, fetched = proof.get('metadata'), proof.get('fetch_identity')
    if not isinstance(metadata, dict) or not isinstance(fetched, dict): return False
    permissions = metadata.get('permissions')
    if not isinstance(permissions, list) or any(not isinstance(item, dict) for item in permissions): return False
    identity = {(q.get('type'), q.get('role'), str(q.get('emailAddress', '')).lower()) for q in permissions}
    return (type(proof.get('schema_version')) is int and proof.get('schema_version') == 1 and
            proof.get('method') == 'private_identity_and_complete_streamed_sha256_md5' and
            proof.get('verified_at') == part.get('verified_at') and timestamp(part.get('verified_at')) and
            proof.get('owner') == owner and proof.get('folder_id') == folder and
            metadata.get('id') == part.get('remote_id') and metadata.get('name') == part.get('name') and
            metadata.get('parent_ids') == [folder] and metadata.get('size') == part['hashes']['size'] and
            identity == {('user', 'owner', owner.lower())} and metadata.get('shared') is not True and
            metadata.get('source_visibility_status') not in {'public', 'shared'} and
            metadata.get('md5Checksum') in (None, part['hashes']['md5']) and
            fetched.get('id') == part.get('remote_id') and fetched.get('parent_ids') == [folder] and
            fetched.get('file_size_bytes') == part['hashes']['size'] and
            proof.get('readback') == part['hashes'] and proof.get('expected') == part['hashes'])


def verified_object(value, owner, folder):
    if (not isinstance(owner, str) or not isinstance(folder, str) or
            value.get('status') != 'verified' or value.get('owner') != owner or value.get('folder_id') != folder or
            enum(value.get('extension'), MEDIA, None) is None):
        return False
    parts = value.get('parts')
    if not isinstance(parts, list) or not parts or len(parts) > MAX_RECORDS or not isinstance(parts[-1], dict) or parts[-1].get('sidecar') is not True:
        return False
    offset = 0
    for index, part in enumerate(parts, 1):
        if (not isinstance(part, dict) or part.get('index') != index or part.get('status') != 'verified' or
                not hashes(part.get('hashes')) or not isinstance(part.get('remote_id'), str) or
                not ID.fullmatch(part['remote_id']) or not proof_valid(part, owner, folder)):
            return False
        if part.get('sidecar'):
            if index != len(parts) or part['hashes']['size'] > 1024 ** 2: return False
            snapshot = part.get('snapshot')
            if (not isinstance(snapshot, dict) or snapshot.get('asset_id') != value.get('asset_id') or
                    snapshot.get('hashes') != value.get('hashes') or snapshot.get('owner') != owner or snapshot.get('folder_id') != folder):
                return False
            raw = (json.dumps(snapshot, indent=2, ensure_ascii=False) + '\n').encode()
            if {'size': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(), 'md5': hashlib.md5(raw).hexdigest()} != part['hashes']:
                return False
        else:
            if part.get('offset') != offset or part['hashes']['size'] > 90 * 1024 ** 2: return False
            offset += part['hashes']['size']
    return offset == value['hashes']['size']


def paths(pattern):
    result = list(itertools.islice(pattern, MAX_RECORDS + 1))
    return sorted(result[:MAX_RECORDS]), len(result) > MAX_RECORDS


def cache_summary(path):
    result = {'allocatedBytes': 0, 'regularFileCount': 0, 'truncated': False}
    try:
        if path.resolve() != path or not path.is_dir(): return result
    except (OSError, RuntimeError): return result
    inodes, visited, directories_seen = set(), 0, 0
    for directory, dirs, files in os.walk(path, followlinks=False):
        directories_seen += 1
        if directories_seen > MAX_RECORDS:
            result['truncated'] = True; return result
        dirs[:] = [name for name in dirs if not (Path(directory) / name).is_symlink()]
        for name in files:
            visited += 1
            if visited > MAX_RECORDS:
                result['truncated'] = True; return result
            item = Path(directory) / name
            try:
                value = item.lstat()
                inode = (value.st_dev, value.st_ino)
                if not stat.S_ISREG(value.st_mode) or value.st_uid != os.geteuid() or inode in inodes: continue
                inodes.add(inode); result['regularFileCount'] += 1; result['allocatedBytes'] += value.st_blocks * 512
            except OSError: continue
    return result


def summary(root=ROOT):
    root = Path(root)
    if not root.is_absolute() or root.resolve() != root:
        raise ValueError('Nonsymlinked absolute coordinator root required')
    reader = Reader(root)
    config = reader.read(root / 'storage/library-config.json') or {}
    authorized = config.get('authorized') is True
    enabled = authorized and config.get('enabled') is True
    folder = config.get('folder_id')
    folder_url = ('https://drive.google.com/drive/folders/' + folder) if isinstance(folder, str) and ID.fullmatch(folder) else None
    object_counts, verified_count, verified_bytes, unvalidated = Counter(), 0, 0, 0
    object_paths, object_truncated = paths((root / 'storage/library/objects').glob('*/manifest.json'))
    known = set()
    for path in object_paths:
        value = reader.read(path)
        if (not value or type(value.get('schema_version')) is not int or value.get('schema_version') != 1 or
                value.get('asset_id') != path.parent.name or not HEX.fullmatch(path.parent.name) or
                not hashes(value.get('hashes')) or value['hashes']['sha256'] != path.parent.name):
            continue
        asset = value['asset_id']
        if asset in known: continue
        known.add(asset)
        state = value.get('status'); object_counts[enum(state, OBJECT_STATUSES, 'other')] += 1
        try: valid = verified_object(value, config.get('owner'), folder)
        except (ValueError, TypeError, KeyError, AttributeError): valid = False
        if valid:
            verified_count += 1; verified_bytes += value['hashes']['size']
        elif state == 'verified': unvalidated += 1
    migration_counts, reclaimed = Counter(), 0
    migration_paths, migration_truncated = paths((root / 'storage/library-migrations').glob('*.json'))
    for path in migration_paths:
        value = reader.read(path)
        if not value or type(value.get('schemaVersion')) is not int or value.get('schemaVersion') != 1 or value.get('id') != path.stem or not HEX.fullmatch(path.stem): continue
        if (not isinstance(value.get('sha256'), str) or not HEX.fullmatch(value['sha256']) or
                not natural(value.get('size')) or value['size'] < 1 or
                not isinstance(value.get('signature'), dict) or value['signature'].get('size') != value['size'] or
                value['signature'].get('uid') != os.geteuid()): continue
        original = value.get('originalPath')
        if not isinstance(original, str) or hashlib.sha256(original.encode()).hexdigest() != path.stem: continue
        original_path = Path(original)
        try:
            if not original_path.is_absolute() or not original_path.is_relative_to(root.parent) or original_path.resolve() != original_path: continue
        except (OSError, RuntimeError): continue
        try: relative = original_path.relative_to(root.parent)
        except ValueError: continue
        if (len(relative.parts) < 3 or not re.fullmatch(r'(?:remotion|hyperframes)-[A-Za-z0-9-]+', relative.parts[0]) or
                not {'source', 'sources', 'raw'}.intersection(relative.parts[1:])): continue
        status = value.get('status'); migration_counts[enum(status, MIGRATION_STATUSES, 'other')] += 1
        size, released = value.get('size'), value.get('reclaimedBytes')
        if (status == 'OFFLOADED' and not original_path.exists() and not original_path.is_symlink() and
                natural(size) and natural(released) and released <= size + 1024 ** 2 and released == value.get('allocatedBytes')):
            reclaimed += released
    maintenance = reader.read(root / 'state/library-maintenance.json') or {}
    last = {'status': enum(maintenance.get('status'), MAINTENANCE_STATUSES, 'NOT_RECORDED'),
            'scope': enum(maintenance.get('scope'), MAINTENANCE_SCOPES, None),
            'reclaimedBytes': maintenance.get('reclaimedBytes') if natural(maintenance.get('reclaimedBytes')) else 0}
    return {'enabled': enabled, 'authorized': authorized,
            'sourceEvictionEnabled': enabled and config.get('source_eviction_enabled') is True,
            'privateFolderUrl': folder_url,
            'cacheBudgetBytes': config.get('cache_bytes') if natural(config.get('cache_bytes')) else None,
            'diskReserveBytes': config.get('disk_reserve_bytes') if natural(config.get('disk_reserve_bytes')) else None,
            'evidence': 'Sanitized local verified evidence only; no fresh cloud verification, asset hashing, network or writes',
            'objects': {'indexedUniqueCount': len(known), 'verifiedUniqueCount': verified_count, 'verifiedUniqueBytes': verified_bytes,
                        'unvalidatedVerifiedCount': unvalidated, 'statusCounts': dict(object_counts)},
            'migrations': {'queuedCount': migration_counts.get('QUEUED', 0), 'offloadedCount': migration_counts.get('OFFLOADED', 0),
                           'currentlyReclaimedBytes': reclaimed, 'statusCounts': dict(migration_counts)},
            'cache': cache_summary(root / 'storage/library/cache'), 'lastMaintenance': last,
            'scan': {'bounded': True, 'truncated': object_truncated or migration_truncated or reader.exhausted,
                     'skippedMetadataCount': reader.skipped}}


def meaningful(value):
    """Only stable counts/current state; never timestamps, paths or free-text data."""
    return {key: value.get(key) for key in ('enabled', 'authorized', 'sourceEvictionEnabled', 'cacheBudgetBytes',
                                           'objects', 'migrations', 'cache', 'lastMaintenance', 'scan')}


if __name__ == '__main__': print(json.dumps(summary(), indent=2))
