"""Exact base.en cache relocation and pre-producer RAM hydration.

No Torch import/model initialization, worker, schedule, source or QA changes.
Direct ASR invocations outside C.produce must call ensure(C) themselves first.
"""
from contextlib import ExitStack, contextmanager
from pathlib import Path
import ast
import fcntl
import hashlib
import importlib.util
import json
import os
import re
import secrets
import shutil
import signal
import stat
import tempfile
import time
import urllib.request

CACHE = Path('/home/codexmobile/.cache/whisper/base.en.pt')
RAM = Path('/dev/shm')
MODEL_SHA = '25a8566e1d0c1e2231d1c762132cd20e0f96a85d16145c3a00adf5d1ac670ead'
MODEL_BYTES = 145261783
RESERVE = 512 * 1024 ** 2
DOWNLOAD_SECONDS = 120
CATALOGUE_HOST = 'openaipublic.azureedge.net'


def _sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda: f.read(1024 ** 2), b''): h.update(b)
    return h.hexdigest()


def _stat_signature(s):
    return tuple(getattr(s, 'st_' + k) for k in ('dev', 'ino', 'size', 'mtime_ns', 'ctime_ns', 'mode', 'uid', 'nlink'))


def _signature(path): return _stat_signature(Path(path).lstat())


def _regular(path, *, private=False):
    p = Path(path); s = p.lstat()
    assert p == p.resolve() and stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid() and s.st_nlink == 1 and not s.st_mode & 0o002, 'Unsafe model artifact'
    if private: assert stat.S_IMODE(s.st_mode) == 0o600, 'Private model authority required'
    return p


def _catalogue():
    source = Path(importlib.util.find_spec('whisper').origin)
    tree = ast.parse(source.read_text())
    models = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == '_MODELS' for t in n.targets))
    url = models['base.en']
    assert url == f'https://{CATALOGUE_HOST}/main/whisper/models/{MODEL_SHA}/base.en.pt', 'Installed catalogue changed'
    return url


def _resources(additional):
    mem = {line.split(':', 1)[0]: int(line.split()[1]) * 1024 for line in Path('/proc/meminfo').read_text().splitlines() if line.startswith('MemAvailable:')}
    assert mem['MemAvailable'] >= additional + RESERVE and shutil.disk_usage(RAM).free >= additional + RESERVE, 'RAM model reserve unavailable'
    relative = next(x.split(':', 2)[2].strip() for x in Path('/proc/self/cgroup').read_text().splitlines() if x.startswith('0::'))
    p = Path('/sys/fs/cgroup') / relative.lstrip('/')
    while p.is_relative_to('/sys/fs/cgroup'):
        for name in ('memory.max', 'memory.high'):
            limit = p / name
            if limit.exists() and limit.read_text().strip() != 'max':
                assert int(limit.read_text()) - int((p / 'memory.current').read_text()) >= additional + RESERVE, 'Cgroup model reserve unavailable'
        if p == Path('/sys/fs/cgroup'): break
        p = p.parent
    return {'memAvailableBytes': mem['MemAvailable'], 'tmpfsFreeBytes': shutil.disk_usage(RAM).free}


def _record_path(C): return C.ROOT / 'state/whisper-ram-cache/base-en-migration.json'


def _write_once(path, value, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    raw = (json.dumps(value, indent=2) + '\n').encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    with os.fdopen(fd, 'wb') as f: f.write(raw); f.flush(); os.fsync(f.fileno())
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try: os.fsync(directory)
    finally: os.close(directory)
    return hashlib.sha256(raw).hexdigest()


def _target(record):
    target = Path(record['ramTarget'])
    assert target.parent == RAM and target.is_absolute() and re.fullmatch(r'fls-model-[a-f0-9]{32}\.pt', target.name), 'Unsafe flat RAM target'
    assert RAM == RAM.resolve() and RAM.is_dir(), 'Canonical RAM mount required'
    return target


def _link_identity(C):
    rp = _regular(_record_path(C), private=True); raw = rp.read_bytes(); record = json.loads(raw)
    assert record.get('schemaVersion') == 1 and record.get('kind') == 'owner_base_en_ram_cache' and record.get('cachePath') == str(CACHE) and record.get('modelSha256') == MODEL_SHA and record.get('modelBytes') == MODEL_BYTES and record.get('catalogueUrl') == _catalogue(), 'Model migration authority differs'
    audit_path = _regular(rp.with_name('migration-before.json'))
    assert record.get('beforeAuditPath') == str(audit_path) and record.get('beforeAuditSha256') == _sha(audit_path), 'Migration audit binding differs'
    original_record = json.loads(audit_path.read_text()).get('record')
    assert original_record == {k: v for k, v in record.items() if k not in ('beforeAuditPath', 'beforeAuditSha256')}, 'Migration target differs from original audit'
    before = CACHE.lstat()
    assert stat.S_ISLNK(before.st_mode) and before.st_uid == os.getuid() and before.st_nlink == 1, 'Owned exact cache symlink required'
    target = _target(record)
    assert os.readlink(CACHE) == str(target), 'Cache symlink differs from migration record'
    return target, _signature(CACHE), hashlib.sha256(raw).hexdigest()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs): raise RuntimeError('Catalogue redirects are not authorized')


def ensure(C):
    """Called while the existing producer owns its lock, before model workers."""
    if not CACHE.is_symlink():
        if not CACHE.exists():
            assert not _record_path(C).exists(), 'Managed model cache link is missing'
            return {'status': 'UNMANAGED_CACHE_UNCHANGED'}
        assert not _record_path(C).exists() and not _record_path(C).is_symlink(), 'Managed cache transaction needs reconciliation'
        p = _regular(CACHE)
        assert p.stat().st_size == MODEL_BYTES and _sha(p) == MODEL_SHA, 'Regular model cache differs'
        return {'status': 'REGULAR_CACHE_UNCHANGED'}
    target, link_signature, record_sha = _link_identity(C)
    _resources(0)
    if target.exists() or target.is_symlink():
        p = _regular(target, private=True)
        assert p.stat().st_size == MODEL_BYTES and _sha(p) == MODEL_SHA, 'RAM model target differs'
        assert _link_identity(C) == (target, link_signature, record_sha), 'Cache authority changed during verification'
        return {'status': 'RAM_CACHE_VERIFIED'}
    _resources(MODEL_BYTES)
    fd, name = tempfile.mkstemp(prefix='.fls-model-download-', suffix='.pt', dir=RAM)
    temp = Path(name); started = time.monotonic(); deadline = started + DOWNLOAD_SECONDS
    try:
        os.fchmod(fd, 0o600); digest = hashlib.sha256(); size = 0; url = _catalogue()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
        with os.fdopen(fd, 'wb') as output, opener.open(url, timeout=15) as response:
            assert response.geturl() == url and response.status == 200, 'Unexpected catalogue response'
            declared = response.headers.get('Content-Length')
            assert declared is None or int(declared) == MODEL_BYTES, 'Unexpected model length'
            while True:
                assert time.monotonic() <= deadline, 'Model warm-up deadline exceeded'
                chunk = response.read(1024 ** 2)
                if not chunk: break
                size += len(chunk); assert size <= MODEL_BYTES, 'Oversized model response'
                digest.update(chunk); output.write(chunk)
            output.flush(); os.fsync(output.fileno())
        assert size == MODEL_BYTES and digest.hexdigest() == MODEL_SHA and _sha(temp) == MODEL_SHA, 'Downloaded model checksum differs'
        assert time.monotonic() <= deadline, 'Model warm-up deadline exceeded'
        _resources(0)
        assert _link_identity(C) == (target, link_signature, record_sha), 'Cache authority changed during hydration'
        os.link(temp, target, follow_symlinks=False)  # Atomic no-clobber install.
        temp.unlink()
        assert _regular(target, private=True).stat().st_size == MODEL_BYTES and _sha(target) == MODEL_SHA, 'Installed RAM model differs'
        return {'status': 'RAM_CACHE_HYDRATED', 'bytes': size, 'elapsedSeconds': time.monotonic() - started}
    finally:
        if temp.exists(): temp.unlink()


@contextmanager
def _exclusive_source(path):
    """A write lease excludes all readers/writers on the exact named inode."""
    fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC)
    broken = [False]; acquired = False; old_handler = signal.getsignal(signal.SIGIO)
    def on_break(*args): broken[0] = True
    signal.signal(signal.SIGIO, on_break)
    try:
        fcntl.fcntl(fd, fcntl.F_SETOWN, os.getpid())
        fcntl.fcntl(fd, fcntl.F_SETLEASE, fcntl.F_WRLCK); acquired = True
        original = _stat_signature(os.fstat(fd))
        def check():
            assert not broken[0] and signal.SIGIO not in signal.sigpending() and fcntl.fcntl(fd, fcntl.F_GETLEASE) == fcntl.F_WRLCK and fcntl.fcntl(fd, fcntl.F_GETOWN) == os.getpid() and _stat_signature(os.fstat(fd)) == original and _signature(path) == original, 'Exclusive model lease changed'
        check(); yield fd, original, check
    finally:
        try:
            if acquired: fcntl.fcntl(fd, fcntl.F_SETLEASE, fcntl.F_UNLCK)
        finally: os.close(fd); signal.signal(signal.SIGIO, old_handler)


def migrate(C):
    """Explicit separately reviewed operator action; never called by ensure."""
    with ExitStack() as guards:
        for name in ('producer', 'publisher', 'archive', 'maintenance'):
            assert guards.enter_context(C.lock(name)), 'Existing ' + name + ' owns workflow'
        source = _regular(CACHE); assert source.stat().st_size == MODEL_BYTES and _sha(source) == MODEL_SHA, 'Exact catalogue checkpoint required'
        assert not _record_path(C).exists() and not _record_path(C).is_symlink(), 'Existing migration requires reconciliation'
        _catalogue(); resources = _resources(MODEL_BYTES)
        target = RAM / ('fls-model-' + secrets.token_hex(16) + '.pt')
        assert not target.exists() and not target.is_symlink(), 'RAM target already exists'
        record = {'schemaVersion': 1, 'kind': 'owner_base_en_ram_cache', 'cachePath': str(CACHE), 'ramTarget': str(target), 'modelSha256': MODEL_SHA, 'modelBytes': MODEL_BYTES, 'catalogueUrl': _catalogue(), 'createdAt': C.NOW().isoformat()}
        audit_path = _record_path(C).with_name('migration-before.json'); receipt_path = _record_path(C).with_name('migration-after.json')
        free_before = shutil.disk_usage(CACHE.parent).free
        with _exclusive_source(source) as (fd, original, check):
            source_allocated = os.fstat(fd).st_blocks * 512
            target_fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            target_identity = _signature(target)[:2]
            try:
                digest = hashlib.sha256(); offset = 0
                with os.fdopen(target_fd, 'wb') as output:
                    while chunk := os.pread(fd, 1024 ** 2, offset):
                        check(); digest.update(chunk); output.write(chunk); offset += len(chunk)
                    output.flush(); os.fsync(output.fileno())
                assert offset == MODEL_BYTES and digest.hexdigest() == MODEL_SHA and _sha(target) == MODEL_SHA, 'RAM checkpoint copy differs'
                check(); _resources(0)
                audit_sha = _write_once(audit_path, {'kind': 'exact_model_cache_migration_before', 'createdAt': C.NOW().isoformat(), 'sourceSignature': original, 'record': record, 'resources': resources, 'allFourGuardsHeld': True, 'exclusiveWriteLeaseHeld': True, 'noModelWorker': True}, 0o400)
                record.update(beforeAuditPath=str(audit_path), beforeAuditSha256=audit_sha)
                _write_once(_record_path(C), record)
                temporary_link = CACHE.with_name('.base.en.pt-ram-link-' + secrets.token_hex(16))
                try:
                    os.symlink(target, temporary_link); check()
                    os.replace(temporary_link, CACHE)
                    directory = os.open(CACHE.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                    try: os.fsync(directory)
                    finally: os.close(directory)
                finally:
                    if temporary_link.is_symlink(): temporary_link.unlink()
            except BaseException:
                if not _record_path(C).exists() and not _record_path(C).is_symlink() and not CACHE.is_symlink():
                    try:
                        own = target.lstat()
                        if (own.st_dev, own.st_ino) == target_identity and stat.S_ISREG(own.st_mode) and own.st_uid == os.getuid() and own.st_nlink == 1:
                            target.unlink()
                    except FileNotFoundError: pass
                raise
        # Original inode allocation is released when the exclusive source FD closes.
        assert ensure(C)['status'] == 'RAM_CACHE_VERIFIED', 'Post-migration cache lookup failed'
        receipt = {'kind': 'exact_model_cache_migration_after', 'status': 'MIGRATED', 'at': C.NOW().isoformat(), 'recordPath': str(_record_path(C)), 'recordSha256': _sha(_record_path(C)), 'beforeAuditSha256': audit_sha, 'cachePath': str(CACHE), 'ramTarget': str(target), 'modelSha256': MODEL_SHA, 'modelBytes': MODEL_BYTES, 'originalAllocatedBytes': source_allocated, 'freeBeforeBytes': free_before, 'freeAfterBytes': shutil.disk_usage(CACHE.parent).free, 'noModelWorker': True, 'schedulerWarmupRequiredBeforeExplicitPathAsr': True, 'manualDirectAsrRequiresEnsure': True, 'rollback': 'Under all four idle guards, verify the RAM model catalogue hash, copy it to a private temporary regular file in the original cache directory, verify bytes, restore original recorded mode, and atomically replace only the documented symlink. If RAM is absent, explicitly hydrate through ensure first. No model/source/QA or session files are disposable.'}
        _write_once(receipt_path, receipt, 0o400)
        return receipt
