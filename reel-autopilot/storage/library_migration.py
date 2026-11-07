#!/usr/bin/env python3
"""Explicit, lease-protected migration of inactive, source-tracked media.

Contract: queue_audit() seals source identity/provenance without moving media.
evict() asks library core for a fresh COMPLETE remote readback immediately before
unlink and persists the restoration pointer outside the old project. restore()
copies verified materialized content back to the exact original path, read-only,
without overwriting anything. No project receipts/QA/code, services or cloud
objects are modified here. Nothing executes on import.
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
import stat
import sys
import uuid

BASE = Path(__file__).resolve().parent
WORK = BASE.parent.parent
AUTOPILOT = BASE.parent
STATE = BASE / 'library-migrations'
MEDIA = {'.mp4', '.mov', '.mkv', '.webm', '.avi', '.mp3', '.m4a', '.aac', '.wav', '.flac', '.ogg', '.opus'}
TERMINAL = {'PUBLISHED_VERIFIED', 'PUBLISHED_VERIFIED_WITH_REGIONAL_RESTRICTIONS'}


def now(): return datetime.now(timezone.utc).isoformat()
def read(path): return json.loads(Path(path).read_text())
def sha(path):
    with Path(path).open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    sys.modules[name] = result
    spec.loader.exec_module(result)
    return result


ARCHIVE = module('fls_migration_archive', BASE / 'archive.py')


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.parent.resolve() != path.parent or path.parent.stat().st_uid != os.geteuid():
        raise ValueError('Migration metadata directory must be owned and not symlinked')
    temp = path.with_name('.' + path.name + '.' + uuid.uuid4().hex + '.tmp')
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, 'w') as handle:
            json.dump(value, handle, indent=2, ensure_ascii=False)
            handle.write('\n'); handle.flush(); os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def signature(path):
    value = Path(path).lstat()
    if not stat.S_ISREG(value.st_mode) or value.st_uid != os.geteuid() or value.st_nlink != 1:
        raise ValueError('Migration source must be owned, regular and uniquely linked')
    return {name: getattr(value, 'st_' + name) for name in ('dev', 'ino', 'size', 'mode', 'uid', 'nlink', 'mtime_ns', 'ctime_ns')}


def safe_source(path, allow_absent=False):
    path = Path(path)
    try: rel = path.relative_to(WORK)
    except ValueError as exc: raise ValueError('Source lies outside the workspace') from exc
    if not path.is_absolute() or '..' in path.parts or len(rel.parts) < 3:
        raise ValueError('Unsafe source path')
    project = WORK / rel.parts[0]
    if not re.fullmatch(r'(?:remotion|hyperframes)-[A-Za-z0-9-]+', project.name):
        raise ValueError('Not a direct-child reel project')
    member = Path(*rel.parts[1:])
    if not {'source', 'sources', 'raw'}.intersection(member.parts) or {'clips', 'output', 'out', 'qa', 'publish', 'exports'}.intersection(member.parts):
        raise ValueError('Only original source media are migration candidates')
    if path.suffix.lower() not in MEDIA:
        raise ValueError('Unsupported source media extension')
    if project.resolve() != project or not project.is_dir() or project.stat().st_uid != os.geteuid():
        raise ValueError('Project must be owned and not symlinked')
    if path.parent.resolve() != path.parent or not path.parent.is_dir():
        raise ValueError('Source parent must already exist without symlinks')
    if path.exists() or path.is_symlink():
        signature(path)
    elif not allow_absent:
        raise ValueError('Original source is absent')
    return project, str(member)


def guarded_project(project):
    # Do not invalidate either archive mechanism's byte-bound local manifest.
    if list(project.glob('*ARCHIVE*json')):
        raise ValueError('Project has an existing archive marker; reconcile separately')
    receipt = project / 'publish/final-receipt.json'
    if receipt.resolve() != receipt or not receipt.is_file() or read(receipt).get('status') not in TERMINAL:
        raise ValueError('An old verified publication receipt is required')
    for path in sorted((AUTOPILOT / 'runs').glob('*/run.json')):
        run = read(path)
        names = [run.get(key) for key in ('projectPath', 'projectDirectory', 'projectDir')]
        matches = str(project) in names or path.parent.name in project.name
        if matches and (run.get('status') not in TERMINAL or run.get('producerPhaseActive')):
            raise ValueError('Active, pending, held or nonpublished run protects this project')
    delivery = project / 'delivery.json'
    if delivery.exists():
        data = read(delivery)
        protected = []
        for key in ('video', 'cover', 'audio', 'audioFile'):
            value = data.get(key)
            if isinstance(value, str):
                candidate = Path(value)
                protected.append(str(candidate if candidate.is_absolute() else project / candidate))
        return receipt, set(protected)
    return receipt, set()


@contextlib.contextmanager
def guards(archive_lock_held=False, queue_only=False):
    # Own independent descriptors: never reuse/release another worker's lock.
    with contextlib.ExitStack() as stack:
        names = ('archive', 'maintenance') if queue_only else ('producer', 'publisher', 'archive', 'maintenance')
        for name in names:
            if name == 'archive' and archive_lock_held:
                continue
            path = AUTOPILOT / 'state' / (name + '.lock')
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.resolve() != path:
                raise ValueError('Canonical lock must not be symlinked')
            fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
            handle = stack.enter_context(os.fdopen(fd, 'a+'))
            try: fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc: raise ValueError('Canonical ' + name + ' lock is busy; no migration') from exc
        yield


def entries(value):
    if isinstance(value, dict):
        if 'file' in value: yield value
        for child in value.values(): yield from entries(child)
    elif isinstance(value, list):
        for child in value: yield from entries(child)


def library_provenance(source, project, relative, manifest):
    """Core-compatible scalar facts, while retaining the complete old row locally."""
    result = {'source_url': source['url'], 'project': project.name,
              'ledger_path': str(manifest), 'original_filename': relative,
              'usage_context': 'Reusable original source from this completed reel project'}
    for key in ('artist', 'event', 'title'):
        if isinstance(source.get(key), (str, int, float)) and not isinstance(source[key], bool):
            result[key] = source[key]
    for key in ('notes', 'description', 'evidence'):
        if isinstance(source.get(key), str):
            result['notes'] = source[key]; break
    for key in ('sourceOffsetSeconds', 'originalFileOffsetSeconds', 'sourceOffset', 'excerptOriginalStartSeconds'):
        if isinstance(source.get(key), (int, float)) and not isinstance(source[key], bool):
            result['source_start'] = source[key]; break
    for key in ('duration', 'durationSeconds'):
        if 'source_start' in result and isinstance(source.get(key), (int, float)) and not isinstance(source[key], bool):
            result['source_end'] = result['source_start'] + source[key]; break
    return result


def seal(path):
    path = Path(path)
    project, relative = safe_source(path)
    receipt, protected = guarded_project(project)
    if str(path) in protected:
        raise ValueError('Published delivery is protected')
    manifest = project / 'research/sources.json'
    if manifest.resolve() != manifest or not manifest.is_file():
        raise ValueError('Exact source provenance manifest is missing')
    provenance = next((entry for entry in entries(read(manifest)) if entry['file'] == relative), None)
    if not provenance or not isinstance(provenance.get('url'), str) or not provenance['url'].startswith('https://'):
        raise ValueError('Source URL and exact path provenance are required')
    initial = signature(path)
    digest = sha(path)
    if provenance.get('sha256') != digest or signature(path) != initial:
        raise ValueError('Source changed or differs from its provenance hash')
    identity = hashlib.sha256(str(path).encode()).hexdigest()
    return {'schemaVersion': 1, 'id': identity, 'status': 'QUEUED', 'queuedAt': now(),
            'originalPath': str(path), 'projectPath': str(project), 'projectRelativePath': relative,
            'signature': initial, 'sha256': digest, 'size': initial['size'],
            'sourceManifest': str(manifest), 'sourceManifestSha256': sha(manifest), 'provenance': provenance,
            'libraryProvenance': library_provenance(provenance, project, relative, manifest),
            'publicationReceipt': str(receipt), 'publicationReceiptSha256': sha(receipt),
            'allocatedBytes': path.stat().st_blocks * 512}


def row_path(row_id):
    if not isinstance(row_id, str) or not re.fullmatch(r'[a-f0-9]{64}', row_id):
        raise ValueError('Invalid migration row ID')
    return STATE / (row_id + '.json')


def load(row_id):
    path = row_path(row_id)
    info = path.lstat()
    if (path.resolve() != path or not stat.S_ISREG(info.st_mode) or
            info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o077 or info.st_size > 256 * 1024):
        raise ValueError('Migration row must be private, owned and regular')
    result = read(path)
    if (result.get('id') != row_id or type(result.get('schemaVersion')) is not int or
            result.get('schemaVersion') != 1 or
            hashlib.sha256(str(result.get('originalPath')).encode()).hexdigest() != row_id):
        raise ValueError('Migration row identity differs')
    return result


def queue_audit(audit_path, *, archive_lock_held=False):
    data = read(audit_path)
    candidates = data.get('files', [])
    if not candidates:
        candidates = [item for project in data.get('legacySourceCandidates', []) for item in project.get('files', [])]
    queued, skipped = [], []
    with guards(archive_lock_held, queue_only=True):
        for candidate in candidates:
            try:
                row = seal(candidate['path'])
                if candidate.get('sha256') and candidate['sha256'] != row['sha256']:
                    raise ValueError('Audit hash no longer matches source')
                destination = row_path(row['id'])
                if destination.exists():
                    old = load(row['id'])
                    if old['sha256'] != row['sha256'] or old['originalPath'] != row['originalPath']:
                        raise ValueError('Existing source pointer differs; reconcile manually')
                    queued.append(old); continue
                save(destination, row); queued.append(row)
            except (OSError, ValueError, KeyError) as exc:
                skipped.append({'path': candidate.get('path'), 'reason': str(exc)})
    return {'status': 'QUEUED', 'rows': queued, 'skipped': skipped}


def check_row(row, absent=False):
    path = Path(row['originalPath'])
    project, relative = safe_source(path, allow_absent=absent)
    if str(project) != row['projectPath'] or relative != row['projectRelativePath']:
        raise ValueError('Original source scope differs')
    receipt, protected = guarded_project(project)
    if str(path) in protected or str(receipt) != row['publicationReceipt'] or sha(receipt) != row['publicationReceiptSha256']:
        raise ValueError('Publication evidence changed or delivery path protected')
    manifest = project / 'research/sources.json'
    if str(manifest) != row['sourceManifest'] or manifest.resolve() != manifest or sha(manifest) != row['sourceManifestSha256']:
        raise ValueError('Source provenance evidence changed')
    if not absent and (signature(path) != row['signature'] or sha(path) != row['sha256']):
        raise ValueError('Original source identity/content changed')
    return path


def core(): return module('fls_migration_library', BASE / 'library.py')


def fresh_verification(library, row):
    """Only core.verify() writes these fields after full streamed readback.

    The parent connector worker must refresh every raw part AND exact restoration
    sidecar before calling eviction. Upload acknowledgements are not proof.
    """
    manifest = library._manifest(row['sha256'])
    config = library.config(require_remote=True)
    if (manifest.get('status') != 'verified' or manifest.get('asset_id') != row['sha256'] or
            manifest.get('hashes', {}).get('sha256') != row['sha256'] or
            manifest['hashes'].get('size') != row['size'] or
            manifest.get('owner') != config.get('owner') or
            manifest.get('folder_id') != config.get('folder_id')):
        raise ValueError('Private verified library asset identity differs')
    parts = manifest.get('parts', [])
    if not parts or not parts[-1].get('sidecar'):
        raise ValueError('Verified restore sidecar is required')
    snapshot = parts[-1].get('snapshot', {})
    sidecar_bytes = (json.dumps(snapshot, indent=2, ensure_ascii=False) + '\n').encode()
    if ARCHIVE.digest([sidecar_bytes]) != parts[-1].get('hashes'):
        raise ValueError('Local restore snapshot differs from the remotely read-back sidecar bytes')
    if (snapshot.get('asset_id') != row['sha256'] or snapshot.get('hashes') != manifest['hashes'] or
            snapshot.get('owner') != manifest.get('owner') or snapshot.get('folder_id') != manifest.get('folder_id')):
        raise ValueError('Cloud restoration snapshot identity differs')
    verified = []
    for part in parts:
        if (part.get('status') != 'verified' or
                part.get('verification') != 'Private identity and complete streamed SHA256/MD5 readback' or
                not re.fullmatch(r'[A-Za-z0-9_-]{3,180}', str(part.get('remote_id', '')))):
            raise ValueError('Every raw object and sidecar needs full private readback')
        proof = part.get('verification_proof', {})
        metadata, fetched = proof.get('metadata', {}), proof.get('fetch_identity', {})
        permissions = {(q.get('type'), q.get('role'), str(q.get('emailAddress', '')).lower())
                       for q in metadata.get('permissions', []) if isinstance(q, dict)}
        if (type(proof.get('schema_version')) is not int or proof.get('schema_version') != 1 or
                proof.get('method') != 'private_identity_and_complete_streamed_sha256_md5' or
                proof.get('verified_at') != part.get('verified_at') or
                proof.get('owner') != config.get('owner') or proof.get('folder_id') != config.get('folder_id') or
                metadata.get('id') != part.get('remote_id') or metadata.get('name') != part.get('name') or
                metadata.get('parent_ids') != [config['folder_id']] or metadata.get('size') != part['hashes']['size'] or
                permissions != {('user', 'owner', config['owner'].lower())} or
                metadata.get('shared') is True or metadata.get('source_visibility_status') in {'public', 'shared'} or
                metadata.get('md5Checksum') not in (None, part['hashes'].get('md5')) or
                fetched.get('id') != part.get('remote_id') or fetched.get('parent_ids') != [config['folder_id']] or
                fetched.get('file_size_bytes') != part['hashes']['size'] or
                proof.get('readback') != part['hashes'] or proof.get('expected') != part['hashes']):
            raise ValueError('Actual measured private complete-readback proof is missing or differs')
        when = datetime.fromisoformat(part['verified_at'].replace('Z', '+00:00'))
        if when.tzinfo is None:
            raise ValueError('Remote readback time must include timezone')
        age = (datetime.now(timezone.utc) - when).total_seconds()
        if not 0 <= age <= 1800:
            raise ValueError('Remote readback evidence is stale')
        verified.append({'index': part['index'], 'remoteId': part['remote_id'],
                         'hashes': part['hashes'], 'verifiedAt': part['verified_at'],
                         'sidecar': bool(part.get('sidecar'))})
    alias = next((a for a in manifest.get('aliases', []) if a.get('path') == row['originalPath']), None)
    if not alias or alias.get('signature') != row['signature']:
        raise ValueError('Exact local source alias has not been registered to this asset')
    expected_provenance = row.get('libraryProvenance')
    if not expected_provenance or any(alias.get('provenance', {}).get(k) != v for k, v in expected_provenance.items()):
        raise ValueError('Registered source attribution differs from the sealed source ledger')
    keys = ('path', 'signature', 'provenance', 'provenance_history')
    cloud_aliases = snapshot.get('aliases', [])
    if not any(all(item.get(key) == alias.get(key) for key in keys) for item in cloud_aliases):
        raise ValueError('Exact alias/provenance is absent from the verified cloud restore sidecar')
    manifest_path = Path(library.manifest_path(row['sha256']))
    return {'status': 'VERIFIED', 'sha256': row['sha256'], 'size': row['size'],
            'completeReadback': True, 'allPartsVerified': True,
            'manifest': str(manifest_path), 'manifestSha256': sha(manifest_path),
            'parts': verified, 'checkedAt': now()}


@contextlib.contextmanager
def asset_guard(library, row):
    # Core's shared lock prevents register/restore/verify races; this additional
    # per-object lock prevents a second migration operation on the same asset.
    with library.locked():
        object_dir = Path(library.manifest_path(row['sha256'])).parent
        if object_dir.resolve() != object_dir or object_dir.stat().st_uid != os.geteuid():
            raise ValueError('Library object directory must be owned and nonsymlinked')
        fd = os.open(object_dir / '.migration.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        try:
            try: fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc: raise ValueError('Library asset migration lock is busy') from exc
            yield
        finally: os.close(fd)


def evict(row_id, *, library=None, archive_lock_held=False):
    policy = read(BASE / 'library-config.json')
    if policy.get('authorized') is not True or policy.get('source_eviction_enabled') is not True:
        raise ValueError('Source eviction is not enabled by the owner-authorized library policy')
    library = library or core()
    if isinstance(row_id, Path) or (isinstance(row_id, str) and row_id.startswith('/')):
        row_id = hashlib.sha256(str(row_id).encode()).hexdigest()
    with guards(archive_lock_held):
        row = load(row_id)
        if row['status'] not in {'QUEUED', 'RESTORED'}:
            raise ValueError('Only a queued, locally present source may be evicted')
        path = check_row(row)
        with asset_guard(library, row), ARCHIVE.guarded_files([path]) as lease:
            verification = fresh_verification(library, row)
            # Save durable restore metadata before the first destructive action.
            row.update(status='EVICTION_PREPARED', libraryVerification=verification, evictionPreparedAt=now())
            save(row_path(row_id), row)
            check_row(row); lease.check(path)
            path.unlink()
            row.update(status='OFFLOADED', offloadedAt=now(), reclaimedBytes=row['allocatedBytes'])
            save(row_path(row_id), row)
    return row


def restore(row_id, *, library=None, archive_lock_held=False):
    library = library or core()
    with guards(archive_lock_held):
        row = load(row_id)
        if row['status'] not in {'OFFLOADED', 'EVICTION_PREPARED'}:
            raise ValueError('Only an offloaded source pointer can be restored')
        destination = check_row(row, absent=True)
        if destination.exists() or destination.is_symlink():
            raise ValueError('Restoration never overwrites an existing path')
        # The connector worker downloads verified raw parts first. This call
        # assembles or verifies that cache; it does not fetch via secret APIs.
        with asset_guard(library, row):
            materialized = library.finish_restore(row['sha256'])
        if materialized.get('status') != 'cached_verified' or materialized.get('asset_id') != row['sha256']:
            raise ValueError('Library materialization has not passed content verification')
        cached = Path(materialized['path'])
        if cached.resolve() != cached or not cached.is_file() or cached.stat().st_uid != os.geteuid():
            raise ValueError('Restored cache must be an owned regular file without symlinks')
        parent = destination.parent
        parent_stat = parent.stat()
        parent_fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        temporary = '.' + destination.name + '.library-restore-' + uuid.uuid4().hex
        created = False
        try:
            with ARCHIVE.guarded_files([cached]) as lease:
                if sha(cached) != row['sha256'] or cached.stat().st_size != row['size']:
                    raise ValueError('Materialized source hash differs')
                fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o444, dir_fd=parent_fd)
                created = True
                digest = hashlib.sha256()
                with os.fdopen(fd, 'wb') as output, cached.open('rb') as source:
                    for chunk in iter(lambda: source.read(1024 ** 2), b''):
                        digest.update(chunk); output.write(chunk)
                    output.flush(); os.fsync(output.fileno())
                if digest.hexdigest() != row['sha256']:
                    raise ValueError('Restoration copy differs')
                lease.check(cached); check_row(row, absent=True)
                current = parent.lstat()
                if parent.resolve() != parent or (current.st_dev, current.st_ino) != (parent_stat.st_dev, parent_stat.st_ino):
                    raise ValueError('Restoration parent was replaced')
                # Atomic no-clobber install; no os.replace and no symlink writes.
                os.link(temporary, destination.name, src_dir_fd=parent_fd, dst_dir_fd=parent_fd, follow_symlinks=False)
                os.unlink(temporary, dir_fd=parent_fd); created = False
                os.fsync(parent_fd)
                restored_signature = signature(destination)
                row.setdefault('originalSignature', row['signature'])
                row.update(status='RESTORED', restoredAt=now(), restoredSignature=restored_signature,
                           signature=restored_signature)
                save(row_path(row_id), row)
        finally:
            if created: os.unlink(temporary, dir_fd=parent_fd)
            os.close(parent_fd)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['queue-audit', 'status', 'evict', 'restore'])
    parser.add_argument('value')
    args = parser.parse_args()
    result = queue_audit(args.value) if args.command == 'queue-audit' else load(args.value) if args.command == 'status' else evict(args.value) if args.command == 'evict' else restore(args.value)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__': main()
