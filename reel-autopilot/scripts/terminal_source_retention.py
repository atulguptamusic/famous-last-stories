"""Default-off source-only retention for exact inactive BLOCKED drafts.

The existing archive coordinator owns transfer scheduling. This adapter never
changes a run, a release gate, QA, source ledger, final, cover or public upload.
An absent source remains absent to the existing validators until restored.
"""
import contextlib
from datetime import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import tempfile

SCOPE = 'inactive_registered_blocked_raw_sources_only'
POLICY_FIELDS = {'schemaVersion', 'kind', 'authorized', 'authorizedBy', 'exactUserInstruction',
                 'requestedAt', 'workspace', 'scope', 'authorizationSha256', 'libraryConfigSha256',
                 'maximumAssets', 'maximumOriginalBytes', 'maximumPartBytes', 'ramReserveBytes',
                 'allowSourceEviction', 'allowPublication', 'allowQaChanges'}
KNOWN_STATES = {'BLOCKED', 'READY', 'PRODUCING', 'REVIEWING', 'PUBLISHING', 'PUBLICATION_HELD',
                'EDITORIAL_DEFERRED', 'PUBLISHED_VERIFIED', 'PUBLISHED_VERIFIED_WITH_REGIONAL_RESTRICTIONS'}
TERMINAL_REQUESTS = {'BLOCKED', 'COMPLETED_READY', 'COMPLETED', 'FULFILLED', 'EXPIRED', 'CANCELLED', 'SUPERSEDED'}
MIB = 1024 ** 2


def _time(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('Retention clock must be timezone aware')
    return parsed


def _owned(path, directory=False, private=False):
    path = Path(path)
    info = path.lstat()
    if path.resolve() != path or info.st_uid != os.geteuid() or private and info.st_mode & 0o022:
        raise ValueError('Retention metadata must be canonical, owned and protected')
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError('Retention directory required')
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError('Retention metadata must be regular and singly linked')
    if private and stat.S_IMODE(info.st_mode) != (0o700 if directory else 0o600):
        raise ValueError('Retention authority must be private')
    return path


def _read(path, private=False):
    path = _owned(path, private=private)
    if path.stat().st_size > 2 * MIB:
        raise ValueError('Oversized retention metadata')
    return json.loads(path.read_text())


def _save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    _owned(path.parent, directory=True, private=True)
    if path.exists() or path.is_symlink():
        _owned(path, private=True)
    fd, temporary = tempfile.mkstemp(prefix='.terminal-source-', dir=path.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, 'w') as output:
            json.dump(value, output, ensure_ascii=False, indent=2)
            output.write('\n'); output.flush(); os.fsync(output.fileno())
        os.replace(temporary, path)
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _route_migrated(C, recorded_sha):
    """7 Nov 2026 US-proxy migration: authorization.json changed only by the exit IP."""
    try:
        mig = C.module('fls_retention_route_migration', C.ROOT / 'scripts/route_migration.py')
        return mig.accepts('authorization', recorded_sha, (C.ROOT / 'config/authorization.json').read_bytes(), C.ROOT)
    except Exception:
        return False


def policy(C, c):
    if c.get('terminalSourceRetentionEnabled') is not True:
        return None
    path = C.ROOT / 'state/terminal-source-retention-policy.json'
    value = _read(path, private=True)
    if C.sha(path) != c.get('terminalSourceRetentionPolicySha256') or set(value) != POLICY_FIELDS:
        raise ValueError('Terminal retention authority changed or is incomplete')
    auth = _read(C.ROOT / 'config/authorization.json', private=True)
    library = _read(C.ROOT / 'storage/library-config.json', private=True)
    if (c.get('enabled') is not True or auth.get('authorized') is not True or
            value.get('schemaVersion') != 1 or value.get('kind') != 'owner_terminal_source_retention' or
            value.get('authorized') is not True or value.get('authorizedBy') != auth.get('authorizedBy') or
            not isinstance(value.get('exactUserInstruction'), str) or not value['exactUserInstruction'].strip() or
            value.get('workspace') != str(C.WORK) or value.get('scope') != SCOPE or
            (value.get('authorizationSha256') != C.sha(C.ROOT / 'config/authorization.json') and
             not _route_migrated(C, value.get('authorizationSha256'))) or
            value.get('libraryConfigSha256') != C.sha(C.ROOT / 'storage/library-config.json') or
            _time(value['requestedAt']) > C.NOW()):
        raise ValueError('Explicit current owner retention authorization required')
    if (value.get('maximumAssets') != 4 or value.get('maximumOriginalBytes') != 512 * MIB or
            value.get('maximumPartBytes') != 90 * MIB or value.get('ramReserveBytes') != 512 * MIB or
            type(value.get('allowSourceEviction')) is not bool or value.get('allowPublication') is not False or
            value.get('allowQaChanges') is not False):
        raise ValueError('Terminal retention cannot expand bounds or authorize release changes')
    if (library.get('authorized') is not True or library.get('enabled') is not True or
            library.get('source_eviction_enabled') is not True or library.get('workspace') != str(C.WORK) or
            library.get('direct_api_credentials_allowed') is not False or library.get('remote_deletion_allowed') is not False or
            library.get('part_bytes') != 90 * MIB or library.get('ram_reserve_bytes') != 512 * MIB):
        raise ValueError('Existing bounded private Drive library authority required')
    return dict(value, policyPath=str(path), policySha256=C.sha(path))


def _project(C, run):
    path = run.get('projectPath')
    result_path = C.ROOT / 'runs' / run['id'] / 'producer-result.json'
    result_sha = None
    if not path:
        result = _read(result_path)
        if (result.get('status') != 'BLOCKED' or result.get('reason') != run.get('failure') or
                not isinstance(result.get('provenance'), dict) or result['provenance'].get('runId') != run['id']):
            raise ValueError('Only the exact incorporated normal BLOCKED result may identify an unbound project')
        path, result_sha = result.get('projectPath'), C.sha(result_path)
    project = Path(path)
    if (not project.is_absolute() or project.parent != C.WORK or project.resolve() != project or
            not re.fullmatch(r'remotion-auto-[A-Za-z0-9-]+-' + re.escape(run['id']), project.name)):
        raise ValueError('Exact registered terminal project required')
    _owned(project, directory=True)
    return project, result_sha


def _pending_record(C, value, rid, project):
    if isinstance(value, list):
        return any(_pending_record(C, item, rid, project) for item in value)
    if not isinstance(value, dict):
        return False
    related = value.get('runId') == rid or value.get('projectPath') == str(project)
    if related:
        if value.get('status') in TERMINAL_REQUESTS or value.get('finishedAt') or value.get('consumedAt'):
            return False
        if value.get('expiresAt') and _time(value['expiresAt']) <= C.NOW():
            return False
        return True
    return any(_pending_record(C, child, rid, project) for child in value.values() if isinstance(child, (dict, list)))


def _no_pending(C, run, project):
    if (run.get('status') != 'BLOCKED' or run.get('producerPhaseActive') is not False or
            any(run.get(k) for k in ('publishStartedAt', 'receipt', 'ownerPublication', 'archive', 'artistPublicationException'))):
        raise ValueError('Only inactive unpublished BLOCKED runs are eligible')
    for name, value in run.items():
        if name.endswith('Requested') and value:
            raise ValueError('Pending repair or recovery protects terminal sources')
        if name.endswith('Reservation') and value and (not isinstance(value, dict) or not value.get('finishedAt')):
            raise ValueError('Pending repair or recovery protects terminal sources')
    if (project / 'publish').is_symlink() or (project / 'publish').exists() and any((project / 'publish').iterdir()):
        raise ValueError('Publication preparation or attempts protect terminal sources')
    for entry in C.publications():
        if not isinstance(entry, dict):
            raise ValueError('Unknown publication ledger record')
        if entry.get('id') == run['id'] or entry.get('projectPath') == str(project):
            raise ValueError('Any existing publication reservation requires reconciliation')
    if list(project.glob('*ARCHIVE*json')):
        raise ValueError('Existing archive identity requires separate reconciliation')
    story = C.ROOT / 'runs' / run['id'] / 'facebook-stories'
    if story.is_symlink() or story.exists() and any(story.iterdir()):
        raise ValueError('Story evidence protects terminal sources')
    paths = set((C.ROOT / 'state').glob('*requests/*.json')) | set((C.ROOT / 'state').glob('*intents/*.json'))
    queue = C.ROOT / 'state/user-production-requests.json'
    if queue.exists():
        paths.add(queue)
    if len(paths) > 512:
        raise ValueError('Recovery request discovery exceeded its bound')
    for path in paths:
        if _pending_record(C, _read(path), run['id'], project):
            raise ValueError('An owner or recovery request protects terminal sources')


def _no_process(C, project, run):
    """Fail closed if the same-user process table cannot be fully inspected."""
    for process in Path('/proc').iterdir():
        if not process.name.isdecimal() or int(process.name) == os.getpid():
            continue
        try:
            if process.stat().st_uid != os.geteuid():
                continue
            state = (process / 'status').read_text()
            if re.search(r'^State:\s+Z\b', state, re.M):
                continue
            argv = (process / 'cmdline').read_bytes().split(b'\0')
            if not any(argv):
                raise ValueError('A same-user process is not inspectable')
            text = b'\0'.join(argv).decode('utf-8', 'surrogateescape')
            if str(project) in text or project.name in text:
                raise ValueError('A process still references this terminal project')
            phase = run.get('producerPhase', {})
            if int(process.name) == phase.get('serviceMainPID'):
                raise ValueError('The recorded producer service has not exited')
            # Inspect cwd for executors that can use relative project files.
            # Non-dumpable user systemd infrastructure has readable argv but
            # intentionally unreadable cwd; it is not a relative media/helper
            # invocation. A potentially relevant unreadable executor holds.
            command = Path(argv[0].decode('utf-8', 'surrogateescape')).name
            relative_helper = any(not Path(arg.decode('utf-8', 'surrogateescape')).is_absolute() and
                                  Path(arg.decode('utf-8', 'surrogateescape')).suffix in {'.py', '.js', '.ts', '.tsx'}
                                  for arg in argv if arg)
            executor = command.startswith(('python', 'node', 'codex')) or command in {
                'bash', 'sh', 'zsh', 'ffmpeg', 'ffprobe', 'npm', 'npx', 'esbuild', 'tsx',
                'convert', 'magick', 'sox', 'yt-dlp', 'curl', 'wget', 'cp', 'mv', 'rm', 'tar', 'rsync'}
            if executor or relative_helper:
                # Kernel cwd links can name an already-deleted old plugin
                # directory. Its absolute identity is still inspectable; do
                # not require that unrelated historical directory to exist.
                cwd_text = os.readlink(process / 'cwd')
                if cwd_text.endswith(' (deleted)'):
                    cwd_text = cwd_text[:-10]
                cwd = Path(cwd_text)
                if not cwd.is_absolute() or '..' in cwd.parts:
                    raise ValueError('An executor cwd identity is unknown')
                if cwd == project or cwd.is_relative_to(project):
                    raise ValueError('An executor still uses this terminal project')
        except FileNotFoundError:
            if process.exists():
                raise ValueError('A same-user process cannot be inspected') from None


def _runs(C):
    runs = C.runs()
    if (not isinstance(runs, list) or any(not isinstance(row, dict) for row in runs) or
            len(runs) > 1024 or len({r.get('id') for r in runs}) != len(runs)):
        raise ValueError('Run discovery is incomplete or ambiguous')
    for run in runs:
        if not re.fullmatch(r'\d{8}T\d{6}Z', run.get('id', '')) or run.get('status') not in KNOWN_STATES:
            raise ValueError('Unknown registered run state')
    return runs


def _consumer_owned(path, directory=False):
    """Read-only inventory may include protected root-owned legacy consumers.

    This exception never applies to candidate sources or retention authority.
    Root-owned consumer paths must be canonical and not group/other writable.
    """
    path = Path(path); info = path.lstat()
    if info.st_uid == os.geteuid():
        return _owned(path, directory=directory)
    valid_kind = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    if info.st_uid != 0 or info.st_mode & 0o022 or path.resolve() != path or not valid_kind:
        raise ValueError('Consumer metadata must be canonical and owned or protected root-owned')
    return path


def _consumer_ledger(path):
    path = _consumer_owned(path)
    _consumer_owned(path.parent, directory=True)
    if path.stat().st_size > 2 * MIB:
        raise ValueError('Oversized consumer source ledger')
    return json.loads(path.read_text())


def _no_references(C, source, project):
    # Exact ledgers are authoritative; unknown/malformed ledgers fail closed.
    directories = sorted(set(C.WORK.glob('remotion-*')) | set(C.WORK.glob('hyperframes-*')))
    if len(directories) > 1024:
        raise ValueError('Project reference discovery exceeded its bound')
    for other in directories:
        if other == project:
            continue
        manifest = other / 'research/sources.json'
        if not manifest.exists():
            continue
        _consumer_owned(other, directory=True)
        for row in _validated_entries(_consumer_ledger(manifest)):
            value = row.get('file')
            if isinstance(value, str):
                path = Path(value)
                path = path if path.is_absolute() else other / path
                if path.resolve() == source:
                    raise ValueError('Another project references this source')
    pins = C.ROOT / 'state/retained-production-inputs.json'
    if pins.exists():
        record = _read(pins)
        if record.get('schemaVersion') != 1 or not isinstance(record.get('sources'), list):
            raise ValueError('Unknown retained-input registry')
        if any(Path(row['path']).resolve() == source for row in record['sources']):
            raise ValueError('A retained production input protects this source')


def _entries(value):
    if isinstance(value, dict):
        if 'file' in value:
            yield value
        for child in value.values():
            yield from _entries(child)
    elif isinstance(value, list):
        for child in value:
            yield from _entries(child)


def _validated_entries(value):
    if not isinstance(value, (dict, list)):
        raise ValueError('Unknown source ledger shape')
    if isinstance(value, dict):
        if 'sources' in value and not isinstance(value['sources'], (dict, list)):
            raise ValueError('Unknown source ledger collection')
        if 'sources' in value:
            collection = value['sources']
            if any(not isinstance(row, dict) for row in (collection.values() if isinstance(collection, dict) else collection)):
                raise ValueError('Unknown source ledger entry')
        # Legacy research-only URL records explicitly use file:null. They
        # claim no local path; non-null unknown path types remain a hold.
        if value.get('file') is not None and (not isinstance(value['file'], str) or not value['file'].strip()):
            raise ValueError('Unknown source ledger path')
        for child in value.values():
            if isinstance(child, (dict, list)):
                yield from _validated_entries(child)
        if 'file' in value:
            yield value
    else:
        for child in value:
            if isinstance(child, (dict, list)):
                yield from _validated_entries(child)


def _row(C, migration, library, run, project, entry, result_sha):
    value = entry.get('file')
    if not isinstance(value, str):
        raise ValueError('Exact source path required')
    source = Path(value)
    source = source if source.is_absolute() else project / source
    candidate, relative = migration.safe_source(source)
    if candidate != project:
        raise ValueError('Cross-project source cannot be retained here')
    before = migration.signature(source)
    if before['size'] > 512 * MIB:
        raise ValueError('Source exceeds bounded transfer size')
    measured = migration.ARCHIVE.hashes(source)
    if (entry.get('sha256') != measured['sha256'] or before != migration.signature(source) or
            not isinstance(entry.get('url'), str) or not entry['url'].startswith('https://')):
        raise ValueError('Original source identity or public provenance differs')
    _no_references(C, source, project)
    ledger = project / 'research/sources.json'
    provenance = library.provenance(migration.library_provenance(entry, project, relative, ledger))
    return {'schemaVersion': 1, 'kind': 'terminal_source_backup', 'publicationVerified': False,
            'id': hashlib.sha256(str(source).encode()).hexdigest(), 'runId': run['id'],
            'runSha256': C.sha(C.ROOT / 'runs' / run['id'] / 'run.json'),
            'producerResultSha256': result_sha, 'projectPath': str(project), 'originalPath': str(source),
            'projectRelativePath': relative, 'signature': before, 'sha256': measured['sha256'],
            'hashes': measured, 'size': measured['size'], 'allocatedBytes': source.stat().st_blocks * 512,
            'sourceManifest': str(ledger), 'sourceManifestSha256': C.sha(ledger), 'provenance': entry,
            'libraryProvenance': provenance}


def _pointer(C, row):
    return C.ROOT / 'storage/terminal-source-archives' / row['runId'] / (row['id'] + '.json')


def _check(C, migration, library, row, *, absent=False, restore=False, lease=None):
    run = _read(C.ROOT / 'runs' / row['runId'] / 'run.json')
    project, result_sha = _project(C, run)
    if not restore:
        _no_pending(C, run, project)
        if C.sha(C.ROOT / 'runs' / row['runId'] / 'run.json') != row['runSha256']:
            raise ValueError('Terminal run changed')
    elif run.get('status') != 'BLOCKED' or run.get('producerPhaseActive') is not False or run.get('publishStartedAt'):
        raise ValueError('Restoration requires the inactive original blocked run')
    _no_process(C, project, run)
    source = Path(row['originalPath'])
    if (str(project) != row['projectPath'] or result_sha != row.get('producerResultSha256') or
            row.get('kind') != 'terminal_source_backup' or row.get('publicationVerified') is not False or
            source != project / row['projectRelativePath'] or source.parent.resolve() != source.parent or
            C.sha(project / 'research/sources.json') != row['sourceManifestSha256']):
        raise ValueError('Terminal source scope or ledger changed')
    if not absent:
        _no_references(C, source, project)
        measured = lease.hashes() if lease else migration.ARCHIVE.hashes(source)
        if migration.signature(source) != row['signature'] or measured != row['hashes']:
            raise ValueError('Terminal source changed')
    elif source.exists() or source.is_symlink():
        raise ValueError('Restoration never overwrites existing source bytes')
    return source


def discover(C, L, c):
    """Local discovery only; never writes, transfers or removes a source."""
    authority = policy(C, c)
    if authority is None:
        return [], []
    library, migration = L.modules()
    rows, held, seen = [], [], set()
    for run in _runs(C):
        if run.get('status') != 'BLOCKED':
            continue
        try:
            project, result_sha = _project(C, run)
            _no_pending(C, run, project); _no_process(C, project, run)
            ledger = _read(project / 'research/sources.json')
            for entry in _validated_entries(ledger):
                try:
                    row = _row(C, migration, library, run, project, entry, result_sha)
                    if row['id'] in seen:
                        continue
                    seen.add(row['id'])
                    pointer = _pointer(C, row)
                    if pointer.exists():
                        old = _read(pointer, private=True)
                        if old.get('status') in {'SOURCE_OFFLOADED', 'EVICTION_PREPARED'}:
                            continue
                        if any(old.get(k) != row[k] for k in row):
                            raise ValueError('Existing source retention identity changed')
                    try:
                        _existing_alias_covered(library, row)
                    except (ValueError, OSError, KeyError, TypeError):
                        held.append({'runId': run['id'], 'reason': 'LIBRARY_RECONCILIATION_REQUIRED', 'row': row})
                        continue
                    rows.append(row)
                except (ValueError, OSError, KeyError, TypeError):
                    held.append({'runId': run['id'], 'reason': 'SOURCE_PROTECTED_OR_UNVERIFIED'})
        except (ValueError, OSError, KeyError, TypeError):
            held.append({'runId': run['id'], 'reason': 'RUN_PROTECTED_OR_UNDISCOVERABLE'})
    rows.sort(key=lambda row: (-row['size'], row['id']))
    selected, unique, total = [], set(), 0
    for row in rows:
        if row['sha256'] in unique or len(selected) >= 4 or total + row['size'] > 512 * MIB:
            continue
        selected.append(row); unique.add(row['sha256']); total += row['size']
    return selected, held


class _ExclusiveSourceGuard:
    """The kernel excludes every other open reader/writer and mapped source."""
    def __init__(self, path):
        self.path, self.fd, self.break_requested = path, None, False

    def on_break(self, signum, frame):
        self.break_requested = True

    def check(self, path=None):
        if (self.break_requested or signal.SIGIO in signal.sigpending() or
                fcntl.fcntl(self.fd, fcntl.F_GETLEASE) != fcntl.F_WRLCK or
                fcntl.fcntl(self.fd, fcntl.F_GETOWN) != os.getpid()):
            raise ValueError('Source consumer requested or forced an exclusive lease break')
        before, current = os.fstat(self.fd), self.path.lstat()
        if path is not None and Path(path) != self.path:
            raise ValueError('Unexpected source lease target')
        if (not stat.S_ISREG(current.st_mode) or current.st_uid != os.geteuid() or current.st_nlink != 1 or
                (before.st_dev, before.st_ino) != (current.st_dev, current.st_ino)):
            raise ValueError('Exclusive source lease identity changed')

    def hashes(self):
        # Reopening by pathname would itself request a read break. Hash the
        # sole held open-file description instead, with bounded pread buffers.
        self.check(); sha256, md5, offset = hashlib.sha256(), hashlib.md5(), 0
        while True:
            chunk = os.pread(self.fd, MIB, offset)
            if not chunk:
                break
            sha256.update(chunk); md5.update(chunk); offset += len(chunk)
        self.check()
        return {'sha256': sha256.hexdigest(), 'md5': md5.hexdigest(), 'size': offset}


@contextlib.contextmanager
def exclusive_source_lease(A, path):
    """No proc-visibility assumption or unguarded reader-consumer fallback.

    A write lease rejects existing readers, writers and mmap references. New
    opens signal SIGIO and downgrade F_GETLEASE immediately. Keep that lease
    through the unlink and abort on any break request, including our own opens.
    """
    if A._LEASE_GUARD_ACTIVE:
        raise ValueError('Source and archive lease guards cannot be nested')
    if not all(hasattr(fcntl, key) for key in ('F_SETLEASE', 'F_GETLEASE', 'F_SETOWN', 'F_GETOWN', 'F_WRLCK')):
        raise ValueError('Exclusive kernel source leases are unavailable')
    path = _owned(path)
    guard = _ExclusiveSourceGuard(path)
    previous = signal.signal(signal.SIGIO, guard.on_break)
    A._LEASE_GUARD_ACTIVE = True
    try:
        before = path.lstat()
        guard.fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
        opened = os.fstat(guard.fd)
        if (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino):
            raise ValueError('Source changed while acquiring exclusive lease')
        try:
            fcntl.fcntl(guard.fd, fcntl.F_SETOWN, os.getpid())
            fcntl.fcntl(guard.fd, fcntl.F_SETLEASE, fcntl.F_WRLCK)
        except OSError as error:
            raise ValueError('Existing reader, mmap, writer or unsupported exclusive source lease') from error
        guard.check(path)
        yield guard
    finally:
        try:
            if guard.fd is not None:
                os.close(guard.fd)
        finally:
            signal.signal(signal.SIGIO, previous)
            A._LEASE_GUARD_ACTIVE = False


def evict(C, L, c, row, *, archive_lock_held=False):
    authority = policy(C, c)
    if not authority or authority['allowSourceEviction'] is not True:
        raise ValueError('Source eviction is not enabled by the owner')
    library, migration = L.modules()
    A = migration.ARCHIVE
    with A.canonical_idle_guards(archive_lock_held=archive_lock_held):
        _runs(C)
        path = _check(C, migration, library, row)
        with migration.asset_guard(library, row), exclusive_source_lease(A, path) as lease:
            proof = migration.fresh_verification(library, row)
            if library._manifest(row['sha256'])['hashes'] != row['hashes']:
                raise ValueError('Verified original byte identity differs')
            _check(C, migration, library, row, lease=lease); lease.check(path)
            saved = dict(row, status='EVICTION_PREPARED', policyPath=authority['policyPath'],
                         policySha256=authority['policySha256'], libraryVerification=proof,
                         consumerGuard='Linux F_WRLCK lease excludes existing readers, mmap and writers across all UIDs; F_GETLEASE/F_GETOWN/SIGIO checked immediately before unlink',
                         evictionPreparedAt=C.NOW().isoformat(),
                         restore='Fetch the exact verified library raw parts and sidecar; finish-restore the SHA, then call terminal_source_retention.restore before any repair/gate. Never mark a missing source verified.')
            pointer = _pointer(C, row)
            _save(pointer, saved)  # Durable exact restoration pointer before unlink.
            _check(C, migration, library, row, lease=lease); lease.check(path)
            path.unlink()
            fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
            saved.update(status='SOURCE_OFFLOADED', offloadedAt=C.NOW().isoformat(), reclaimedBytes=row['allocatedBytes'])
            _save(pointer, saved)
            return saved


def restore(C, L, row, *, archive_lock_held=False):
    """Install already-downloaded verified raw content; no network or overwrite."""
    library, migration = L.modules()
    pointer = _pointer(C, row)
    row = _read(pointer, private=True)
    if row.get('status') not in {'SOURCE_OFFLOADED', 'EVICTION_PREPARED'}:
        raise ValueError('Only the original offloaded source pointer may be restored')
    A = migration.ARCHIVE
    with A.canonical_idle_guards(archive_lock_held=archive_lock_held):
        destination = _check(C, migration, library, row, absent=True, restore=True)
        with migration.asset_guard(library, row):
            materialized = library.finish_restore(row['sha256'])
        if materialized.get('status') != 'cached_verified' or materialized.get('asset_id') != row['sha256']:
            raise ValueError('Restore cache was not verified')
        cache = Path(materialized['path'])
        _owned(cache)
        with A.guarded_files([cache]) as lease:
            if A.hashes(cache) != row['hashes']:
                raise ValueError('Restore cache bytes differ')
            parent = destination.parent
            reserve = library.config(require_remote=True).get('disk_reserve_bytes')
            if type(reserve) is not int or reserve < MIB or shutil.disk_usage(parent).free < row['size'] + reserve:
                raise ValueError('Source restore copy would breach the unchanged disk reserve')
            before = parent.stat()
            fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            name = '.terminal-source-' + os.urandom(12).hex()
            created = False
            try:
                target = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o444, dir_fd=fd)
                created = True
                with os.fdopen(target, 'wb') as output, cache.open('rb') as source:
                    for chunk in iter(lambda: source.read(MIB), b''):
                        output.write(chunk)
                    output.flush(); os.fsync(output.fileno())
                if A.hashes(parent / name) != row['hashes']:
                    raise ValueError('Restore copy differs')
                _check(C, migration, library, row, absent=True, restore=True); lease.check(cache)
                current = parent.stat()
                if (before.st_dev, before.st_ino) != (current.st_dev, current.st_ino):
                    raise ValueError('Restore parent changed')
                os.link(name, destination.name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
                os.unlink(name, dir_fd=fd); created = False; os.fsync(fd)
                row.update(status='SOURCE_RESTORED', restoredAt=C.NOW().isoformat(), signature=migration.signature(destination))
                _save(pointer, row)
            finally:
                if created:
                    os.unlink(name, dir_fd=fd)
                os.close(fd)
    return row


def _existing_alias_covered(library, row):
    """A verified immutable sidecar cannot acquire a new source attribution.

    Core register/prepare can deduplicate such bytes but cannot revise that
    cloud snapshot. Hold before starting a transfer that would repeat forever.
    """
    path = Path(library.manifest_path(row['sha256']))
    if not path.exists() and not path.is_symlink():
        return
    manifest = library._manifest(row['sha256'])
    if manifest.get('status') != 'verified':
        return
    alias = next((item for item in manifest.get('aliases', [])
                  if item.get('path') == row['originalPath']), None)
    if (not alias or alias.get('signature') != row['signature'] or
            any(alias.get('provenance', {}).get(key) != value for key, value in row['libraryProvenance'].items()) or
            not library.alias_covered(manifest, alias)):
        raise ValueError('Existing immutable sidecar requires explicit source-attribution reconciliation')


def maintenance(C, L, c, *, archive_lock_held=False):
    authority = policy(C, c)
    if authority is None:
        return {'status': 'DISABLED'}
    library, migration = L.modules()
    with migration.ARCHIVE.canonical_idle_guards(archive_lock_held=archive_lock_held):
        selected, held = discover(C, L, c)
    reconciliations = [item['row'] for item in held if 'row' in item]
    for row in reconciliations:
        _save(_pointer(C, row), dict(row, status='BACKUP_RECONCILIATION_HELD',
              checkedAt=C.NOW().isoformat(), reason='Existing library object or immutable sidecar requires reconciliation; no worker replay'))
    if not selected:
        return {'status': 'TERMINAL_SOURCE_RETENTION_HELD' if reconciliations else 'NO_TERMINAL_SOURCE_DUE',
                'held': [{key: value for key, value in item.items() if key != 'row'} for item in held[:20]], 'reclaimedBytes': 0}
    for row in selected:
        pointer = _pointer(C, row)
        if not pointer.exists():
            _save(pointer, dict(row, status='BACKUP_PENDING', queuedAt=C.NOW().isoformat()))
    needs, eligible, deferred = [], [], []
    for row in selected:
        try:
            _existing_alias_covered(library, row)
        except (ValueError, OSError, KeyError, TypeError):
            deferred.append(row['id'])
            _save(_pointer(C, row), dict(row, status='BACKUP_RECONCILIATION_HELD',
                  checkedAt=C.NOW().isoformat(), reason='Existing library object or immutable sidecar requires reconciliation; no worker replay'))
            continue
        eligible.append(row)
        try:
            migration.fresh_verification(library, row)
        except (ValueError, OSError, KeyError, TypeError):
            needs.append(row)
    if needs:
        result = L.work_batch(needs, 'terminal_source_backup', library, c, L.policy())
        if result.get('status') != 'VERIFIED':
            return result
    evicted = []
    for row in eligible:
        try:
            proof = migration.fresh_verification(library, row)
            if authority['allowSourceEviction']:
                evicted.append(evict(C, L, c, row, archive_lock_held=archive_lock_held))
            else:
                _save(_pointer(C, row), dict(row, status='BACKUP_VERIFIED', verifiedAt=C.NOW().isoformat(),
                      policyPath=authority['policyPath'], policySha256=authority['policySha256'], libraryVerification=proof))
        except (ValueError, OSError, KeyError, TypeError):
            deferred.append(row['id'])
    result = {'status': 'TERMINAL_SOURCES_MAINTAINED' if not deferred else 'TERMINAL_SOURCE_RETENTION_HELD',
              'publicationVerified': False, 'sourceCount': len(selected), 'deferred': deferred,
              'reclaimedBytes': sum(row['reclaimedBytes'] for row in evicted),
              'independentReviewClaimed': False, 'runStatusChanged': False, 'socialApiMutations': 0}
    _save(C.ROOT / 'state/terminal-source-retention/last.json', dict(result, checkedAt=C.NOW().isoformat()))
    return result
