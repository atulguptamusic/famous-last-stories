#!/usr/bin/env python3
"""Materialize a verified library cache into the current owned reel project.

The producer already owns its canonical worker lock. This helper acquires only
the library/asset locks and a kernel read lease, then copies to a new read-only
regular file without overwriting or hardlinking. It makes no remote requests.
Provenance and use receipts live outside the project; sources.json is untouched.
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
import uuid

BASE = Path(__file__).resolve().parent
WORK = BASE.parent.parent
AUTOPILOT = BASE.parent
STATE = BASE / 'library-use'


def now(): return datetime.now(timezone.utc).isoformat()
def read(path): return json.loads(Path(path).read_text())


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    sys.modules[name] = result; spec.loader.exec_module(result)
    return result


def core(): return module('fls_producer_library', BASE / 'library.py')


def safe_target(value):
    path = Path(value)
    if not path.is_absolute() or '..' in path.parts:
        raise ValueError('Absolute current-project source path required')
    try: relative = path.relative_to(WORK)
    except ValueError as exc: raise ValueError('Target is outside the reel workspace') from exc
    if len(relative.parts) < 3:
        raise ValueError('Target must be a current reel source asset')
    project = WORK / relative.parts[0]
    if not re.fullmatch(r'remotion-auto-[A-Za-z0-9-]+', project.name):
        raise ValueError('Only current remotion-auto projects can use producer materialization')
    if project.resolve() != project or not project.is_dir() or project.stat().st_uid != os.geteuid():
        raise ValueError('Current project must be owned and nonsymlinked')
    parts = set(relative.parts[1:])
    if not parts.intersection({'source', 'sources', 'raw'}) or parts.intersection({'output', 'outputs', 'out', 'publish', 'qa', 'clips', 'exports', 'review', 'evidence'}):
        raise ValueError('Only a source/raw destination is allowed')
    if path.parent.resolve() != path.parent or not path.parent.is_dir() or path.parent.stat().st_uid != os.geteuid():
        raise ValueError('Owned existing source parent without symlinks required')
    if path.exists() or path.is_symlink():
        raise ValueError('Materialization never overwrites an existing file or symlink')
    return path, project


def current_run(project):
    # Before the initial producer handoff, projectPath has not yet been saved.
    # Its immutable timestamp suffix must then identify exactly the active run.
    matches = []
    for path in sorted((AUTOPILOT / 'runs').glob('*/run.json')):
        if path.resolve() != path or not path.is_file() or path.stat().st_uid != os.geteuid():
            raise ValueError('Canonical run metadata must be owned and nonsymlinked')
        run = read(path)
        run_id = run.get('id')
        if not isinstance(run_id, str) or run_id != path.parent.name:
            raise ValueError('Canonical run ID differs')
        exact = run.get('projectPath') == str(project)
        unresolved = (not run.get('projectPath') and re.fullmatch(r'[0-9]{8}T[0-9]{6}Z', run_id)
                      and project.name.endswith('-' + run_id))
        if exact or unresolved:
            if run.get('status') not in {'PRODUCING', 'REVIEWING', 'REPAIRING'} or run.get('producerPhaseActive') is not True:
                raise ValueError('Current active production/review/repair run required')
            matches.append((run, path))
    if len(matches) != 1:
        raise ValueError('Target must match exactly one current active run')
    return matches[0]


@contextlib.contextmanager
def asset_lock(library, asset_id):
    with library.locked():
        parent = Path(library.manifest_path(asset_id)).parent
        if parent.resolve() != parent or not parent.is_dir() or parent.stat().st_uid != os.geteuid():
            raise ValueError('Owned nonsymlinked library object directory required')
        fd = os.open(parent / '.use.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield
        finally: os.close(fd)


def materialize(asset_id, target, *, release_cache=False, library=None):
    library = library or core()
    asset_id = library.asset_id(asset_id)
    path, project = safe_target(target)
    run, run_path = current_run(project)
    with asset_lock(library, asset_id):
        config = library.config(require_remote=True)
        if config.get('authorized') is not True or config.get('enabled') is not True:
            raise ValueError('Owner-authorized media library is not enabled')
        manifest = library._manifest(asset_id)
        library._verified(manifest)
        if manifest.get('owner') != config['owner'] or manifest.get('folder_id') != config['folder_id']:
            raise ValueError('Library private owner/folder differs from current configuration')
        if path.suffix.lower() != manifest['extension']:
            raise ValueError('Target extension differs from verified source media')
        cached = Path(library.cached_path(asset_id))
        if cached.resolve() != cached or not cached.is_file():
            raise ValueError('Verified source is not in the owned cache; restore its raw parts first')
        info = cached.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or
                info.st_nlink != 1 or info.st_mode & 0o222):
            raise ValueError('Cache must be an owned, unique, read-only regular file')
        expected = manifest['hashes']
        reserve = config.get('disk_reserve_bytes')
        if type(reserve) is not int or reserve < 1024 ** 2 or shutil.disk_usage(project).free < expected['size'] + reserve:
            raise ValueError('Source copy would breach the unchanged local disk reserve')
        parent = path.parent; parent_info = parent.stat()
        parent_fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        temporary = '.' + path.name + '.library-use-' + uuid.uuid4().hex
        prepared = False
        receipt_path = STATE / (hashlib.sha256(str(path).encode()).hexdigest() + '.json')
        receipt = {'schemaVersion': 1, 'status': 'PREPARED', 'preparedAt': now(),
                   'assetId': asset_id, 'hashes': expected, 'target': str(path),
                   'projectPath': str(project), 'runId': run['id'],
                   'sourceManifest': str(library.manifest_path(asset_id)),
                   'sourceAliases': manifest.get('parts', [{}])[-1].get('snapshot', {}).get('aliases', []),
                   'currentLibraryAliases': manifest.get('aliases', [])}
        try:
            with library.archive.guarded_files([cached]) as lease:
                if library.archive.hashes(cached) != expected:
                    raise ValueError('Cached source full SHA256/MD5/size differs')
                library._save(receipt_path, receipt)
                fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o444, dir_fd=parent_fd)
                prepared = True
                sha256, md5, count = hashlib.sha256(), hashlib.md5(), 0
                with os.fdopen(fd, 'wb') as output, cached.open('rb') as source:
                    for chunk in iter(lambda: source.read(1024 ** 2), b''):
                        sha256.update(chunk); md5.update(chunk); count += len(chunk); output.write(chunk)
                    output.flush(); os.fsync(output.fileno())
                if {'size': count, 'sha256': sha256.hexdigest(), 'md5': md5.hexdigest()} != expected:
                    raise ValueError('Source copy bytes differ from verified library content')
                lease.check(cached)
                safe_target(path); current_run(project)
                current_parent = parent.lstat()
                if (current_parent.st_dev, current_parent.st_ino) != (parent_info.st_dev, parent_info.st_ino):
                    raise ValueError('Destination parent changed during materialization')
                os.link(temporary, path.name, src_dir_fd=parent_fd, dst_dir_fd=parent_fd, follow_symlinks=False)
                os.unlink(temporary, dir_fd=parent_fd); prepared = False
                os.fsync(parent_fd)
                installed = library.archive.signature(path)
                if (installed['nlink'] != 1 or installed['mode'] & 0o222 or
                        (installed['dev'], installed['ino']) == (info.st_dev, info.st_ino) or
                        library.archive.hashes(path) != expected):
                    raise ValueError('Installed source is not a verified independent read-only file')
                receipt.update(status='MATERIALIZED', materializedAt=now(), targetSignature=installed)
                library._save(receipt_path, receipt)
        finally:
            if prepared: os.unlink(temporary, dir_fd=parent_fd)
            os.close(parent_fd)
        if release_cache:
            # Core independently verifies both copies and leases them before
            # removing only its cache, after the source receipt is durable.
            try: receipt['cacheRelease'] = library.release_cache(asset_id, path)
            except (ValueError, OSError) as exc:
                receipt['cacheRelease'] = {'status': 'HELD', 'errorType': type(exc).__name__}
            library._save(receipt_path, receipt)
        return {'status': 'materialized_verified', 'asset_id': asset_id, 'path': str(path),
                'hashes': expected, 'receipt': str(receipt_path),
                'cache_release': receipt.get('cacheRelease')}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['materialize'])
    parser.add_argument('asset_id')
    parser.add_argument('--target', required=True)
    parser.add_argument('--release-cache', action='store_true')
    args = parser.parse_args()
    print(json.dumps(materialize(args.asset_id, args.target, release_cache=args.release_cache), ensure_ascii=False))


if __name__ == '__main__': main()
