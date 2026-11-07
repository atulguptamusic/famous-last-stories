#!/usr/bin/env python3
"""Idle npm download-cache maintenance. Default is a fresh, audited dry run.

Only owned files below the three fixed _cacache data roots are eligible. Each
call makes a new proposal; there is deliberately no proposal/replay/apply CLI.
The caller decides whether disk pressure warrants a pass. No dependencies,
sessions, authentication, QA or media are included in this helper's authority.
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
import stat
import time
import uuid

A = Path(__file__).resolve().parent.parent
BASE = Path('/home/codexmobile/.npm/_cacache')
AUDIT_DIR = A / 'storage/cache-maintenance-audits'
PROC_ROOT = Path('/proc')
DATA_ROOTS = ('content-v2', 'index-v5', 'tmp')
LOCK_NAMES = ('producer', 'publisher', 'archive', 'maintenance')
MAX_BYTES = 512 * 1024**2
MAX_FILES = 256
MIN_AGE_SECONDS = 24 * 3600
FORBIDDEN = {'node_modules', '_npx', 'auth', 'sessions', 'oldQA', 'rawmedia'}
_SPEC = importlib.util.spec_from_file_location('fls_cache_archive_guards', A / 'storage/archive.py')
H = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(H)


def now():
    return datetime.now(timezone.utc).isoformat()


def _stat_signature(s):
    return {k: getattr(s, 'st_' + k) for k in
            ('dev', 'ino', 'size', 'mtime_ns', 'ctime_ns', 'mode', 'uid', 'nlink')}


def signature(value):
    return _stat_signature(os.fstat(value) if isinstance(value, int) else Path(value).lstat())


def _fsync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def save(path, value, *, exclusive=False):
    """Durable per-pass audit; publish progress atomically and fsync its parent."""
    path = Path(path)
    raw = (json.dumps(value, indent=2, sort_keys=True) + '\n').encode()
    target = path if exclusive else path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        if not exclusive:
            os.replace(target, path)
        _fsync_directory(path.parent)
    finally:
        if target != path:
            target.unlink(missing_ok=True)


def _owned_directory(path):
    s = path.lstat()
    if path.resolve() != path or not stat.S_ISDIR(s.st_mode) or s.st_uid != os.geteuid():
        raise ValueError('Exact owned real npm cache directory required')
    return s


def inventory():
    """Select at most one bounded batch; recent data and directory roots stay."""
    if not BASE.exists() and not BASE.is_symlink():
        return []
    _owned_directory(BASE)
    rows = []
    cutoff = time.time() - MIN_AGE_SECONDS
    for name in DATA_ROOTS:
        subtree = BASE / name
        if not subtree.exists() and not subtree.is_symlink():
            continue
        _owned_directory(subtree)
        for root, dirs, files in os.walk(subtree, followlinks=False):
            for leaf in sorted(dirs + files):
                path = Path(root) / leaf
                relative = path.relative_to(BASE)
                if FORBIDDEN.intersection(relative.parts):
                    raise ValueError('Protected cache subtree encountered')
                s = path.lstat()
                if path.resolve() != path or s.st_uid != os.geteuid() or stat.S_ISLNK(s.st_mode):
                    raise ValueError('Non-owned or redirected cache entry is protected')
                if stat.S_ISDIR(s.st_mode):
                    continue
                if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1:
                    raise ValueError('Only owned regular single-link cache data is eligible')
                # Include ctime: a newly replaced/touched old-mtime file is recent.
                if max(s.st_mtime, s.st_ctime) > cutoff:
                    continue
                rows.append({'path': str(path), 'signature': _stat_signature(s),
                             'allocatedBytes': s.st_blocks * 512})
    rows.sort(key=lambda row: (row['signature']['mtime_ns'], row['path']))
    chosen, allocated, logical = [], 0, 0
    for row in rows:
        if len(chosen) == MAX_FILES:
            break
        size = row['signature']['size']
        blocks = row['allocatedBytes']
        if allocated + blocks > MAX_BYTES or logical + size > MAX_BYTES:
            continue
        chosen.append(row)
        allocated += blocks
        logical += size
    return chosen


PACKAGE_NAMES = {'npm', 'npx', 'yarn', 'pnpm', 'corepack'}
NODE_PACKAGE_SCRIPTS = PACKAGE_NAMES | {'npm-cli.js', 'npx-cli.js', 'yarn.js', 'yarn.cjs',
                                      'yarn-cli.js', 'pnpm.js', 'pnpm.cjs', 'pnpm-cli.js',
                                      'corepack.js', 'corepack.cjs'}


def package_process(args, comm):
    def tokens(value):
        return value[:256].replace('\0', ' ').strip().split()
    title = tokens(args[0]) if args else []
    if any(Path(t[0]).name in PACKAGE_NAMES for t in (title, tokens(comm)) if t):
        return True
    if not title or Path(title[0]).name not in {'node', 'nodejs'}:
        return False
    skip_value = False
    for arg in (title[1:] + list(args[1:9]))[:10]:
        if skip_value:
            skip_value = False
            continue
        if arg in {'-e', '--eval', '-p', '--print', '-pe'}:
            return False
        if arg in {'-r', '--require', '--import', '--loader', '--experimental-loader', '-C', '--conditions'}:
            skip_value = True
            continue
        if not arg.startswith('-'):
            return Path(arg).name in NODE_PACKAGE_SCRIPTS
    return False


def _read_bounded(path, limit=65536):
    with path.open('rb') as src:
        data = src.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Unbounded process metadata; cleanup held')
    return data


def process_check():
    """Visible package consumers or writers hold; unreadable same-UID /proc holds."""
    for pr in PROC_ROOT.iterdir():
        if not pr.name.isdigit() or int(pr.name) == os.getpid():
            continue
        try:
            same_uid = pr.stat().st_uid == os.geteuid()
        except (FileNotFoundError, ProcessLookupError):
            continue
        except OSError as exc:
            raise ValueError('Cannot establish process ownership; cleanup held') from exc
        try:
            args = [x.decode(errors='replace') for x in _read_bounded(pr / 'cmdline').split(b'\0') if x]
            comm = _read_bounded(pr / 'comm', 4096).decode(errors='replace').strip()
            if package_process(args, comm):
                raise ValueError('Visible package manager is active; cleanup held')
            if not same_uid:
                continue
            for fd in (pr / 'fd').iterdir():
                try:
                    target = os.readlink(fd)
                    if not target.startswith(str(BASE) + '/'):
                        continue
                    info = _read_bounded(pr / 'fdinfo' / fd.name, 4096).decode()
                    flags = next(int(line.split()[1], 8) for line in info.splitlines() if line.startswith('flags:'))
                    if flags & os.O_ACCMODE != os.O_RDONLY:
                        raise ValueError('Visible npm cache writer is active; cleanup held')
                except (FileNotFoundError, ProcessLookupError):
                    continue
                except (OSError, StopIteration, UnicodeError) as exc:
                    raise ValueError('Unreadable same-UID cache descriptor; cleanup held') from exc
        except (FileNotFoundError, ProcessLookupError):
            continue
        except OSError as exc:
            if same_uid:
                raise ValueError('Unreadable same-UID process; cleanup held') from exc
    return {'visiblePackageManagers': 0, 'visibleCacheWriters': 0,
            'sameUidVisibility': 'complete at check; kernel leases exclude selected-file writers'}


@contextlib.contextmanager
def idle_guards(lock_fds=None):
    """Acquire all four canonical locks, or validate and retain caller-owned FDs.

    The descriptor mapping is for an in-process coordinator only, never a CLI
    assertion. flock also acquires any supplied FD not already held by its owner.
    The caller must retain those descriptors until this context exits.
    """
    if lock_fds is None:
        with H.canonical_idle_guards():
            yield
        return
    if set(lock_fds) != set(LOCK_NAMES):
        raise ValueError('All four canonical idle lock descriptors are required')
    for name in LOCK_NAMES:
        path = A / 'state' / (name + '.lock')
        fd = lock_fds[name]
        current, opened = path.lstat(), os.fstat(fd)
        if (path.resolve() != path or not stat.S_ISREG(current.st_mode)
                or current.st_uid != os.geteuid() or current.st_nlink != 1
                or (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino)):
            raise ValueError('Canonical idle lock descriptor changed')
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError('Canonical idle lock is busy') from exc
    yield


@contextlib.contextmanager
def _parent_fd(path):
    """Open only exact owned directories from the fixed cache anchor, no symlinks."""
    relative = path.relative_to(BASE)
    if len(relative.parts) < 2 or relative.parts[0] not in DATA_ROOTS or FORBIDDEN.intersection(relative.parts):
        raise ValueError('Path is outside the exact download-cache data roots')
    _owned_directory(BASE)
    fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        # O_NOFOLLOW on every component also excludes an ancestor-symlink swap.
        for part in BASE.parts[1:]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
            os.close(fd)
            fd = child
        if os.fstat(fd).st_uid != os.geteuid():
            raise ValueError('Cache anchor ownership changed')
        for part in relative.parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
            os.close(fd)
            fd = child
            if os.fstat(fd).st_uid != os.geteuid():
                raise ValueError('Cache parent ownership changed')
        yield fd
    finally:
        os.close(fd)


def _check_row(row, guard):
    path = Path(row['path'])
    guard.check(path)
    fd = guard.files[path]
    s = os.fstat(fd)
    if (not stat.S_ISREG(s.st_mode) or s.st_uid != os.geteuid() or s.st_nlink != 1
            or max(s.st_mtime, s.st_ctime) > time.time() - MIN_AGE_SECONDS):
        raise ValueError('Cache data eligibility changed under its lease')
    if signature(fd) != row['signature'] or signature(path) != row['signature']:
        raise ValueError('Cache inode or fresh signature changed')
    with _parent_fd(path) as parent:
        s = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
        if (s.st_dev, s.st_ino) != (row['signature']['dev'], row['signature']['ino']):
            raise ValueError('Cache path was replaced')


def run(*, apply=False, lock_fds=None):
    """Make one fresh bounded pass. Caller must skip this when storage is healthy."""
    AUDIT_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    if AUDIT_DIR.resolve() != AUDIT_DIR or AUDIT_DIR.stat().st_uid != os.geteuid():
        raise ValueError('Owned real cache audit directory required')
    _fsync_directory(AUDIT_DIR.parent)
    task = AUDIT_DIR / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ-') + uuid.uuid4().hex)
    task.mkdir(mode=0o700)
    _fsync_directory(AUDIT_DIR)
    receipt = {'schemaVersion': 1, 'status': 'CHECKING', 'startedAt': now(), 'apply': bool(apply),
               'proposal': str(task / 'proposal.json'), 'receipt': str(task / 'receipt.json'),
               'paths': [], 'removedFileCount': 0, 'removedAllocatedBytes': 0}
    save(task / 'receipt.json', receipt, exclusive=True)
    try:
        with idle_guards(lock_fds):
            evidence = process_check()
            rows = inventory()
            if not rows:
                receipt.update(status='SKIPPED', reason='No eligible old download-cache files')
            else:
                # Acquire leases on the entire bounded selection before hashing or unlinking.
                with H.guarded_files(Path(row['path']) for row in rows) as guard:
                    for row in rows:
                        _check_row(row, guard)
                        fd = guard.files[Path(row['path'])]
                        os.lseek(fd, 0, os.SEEK_SET)
                        digest = hashlib.sha256()
                        while chunk := os.read(fd, 1024**2):
                            digest.update(chunk)
                        row['sha256'] = digest.hexdigest()
                        _check_row(row, guard)
                    evidence = process_check()
                    for row in rows:
                        _check_row(row, guard)
                    proposal = {'schemaVersion': 1, 'kind': 'idle_npm_download_cache_only',
                                'createdAt': now(), 'base': str(BASE), 'files': rows,
                                'processEvidence': evidence, 'maxFiles': MAX_FILES,
                                'maxBytes': MAX_BYTES, 'minimumAgeSeconds': MIN_AGE_SECONDS,
                                'helperSha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                                'archiveHelperSha256': hashlib.sha256((A / 'storage/archive.py').read_bytes()).hexdigest()}
                    save(task / 'proposal.json', proposal, exclusive=True)
                    receipt['proposalSha256'] = hashlib.sha256((task / 'proposal.json').read_bytes()).hexdigest()
                    receipt['paths'] = [{'path': row['path'], 'status': 'PLANNED'} for row in rows]
                    receipt['status'] = 'REMOVAL_STARTED' if apply else 'DRY_RUN'
                    save(task / 'receipt.json', receipt)
                    if apply:
                        for row, progress in zip(rows, receipt['paths']):
                            progress['status'] = 'UNLINK_STARTED'
                            save(task / 'receipt.json', receipt)
                            process_check()
                            _check_row(row, guard)
                            path = Path(row['path'])
                            with _parent_fd(path) as parent:
                                guard.check(path)
                                current = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
                                if signature(guard.files[path]) != row['signature'] or _stat_signature(current) != row['signature']:
                                    raise ValueError('Cache signature changed immediately before unlink')
                                os.unlink(path.name, dir_fd=parent)
                                os.fsync(parent)
                            progress['status'] = 'REMOVED'
                            receipt['removedFileCount'] += 1
                            receipt['removedAllocatedBytes'] += row['allocatedBytes']
                            save(task / 'receipt.json', receipt)
                        guard.check()
                        receipt['status'] = 'REMOVED'
    except (ValueError, OSError) as exc:
        receipt.update(status='HOLD', reason=str(exc), errorType=type(exc).__name__)
    receipt['finishedAt'] = now()
    save(task / 'receipt.json', receipt)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    result = run(apply=args.apply)
    print(json.dumps(result))
    return 1 if result['status'] == 'HOLD' else 0


if __name__ == '__main__':
    raise SystemExit(main())
