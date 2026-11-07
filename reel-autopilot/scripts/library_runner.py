#!/usr/bin/env python3
"""Bounded library maintenance owned by the existing archive coordinator.

This module installs no timer and starts no producer or publisher. Call only
while archive_runner owns the canonical archive lock. Workers transfer and
verify; lease-protected source eviction belongs to library_migration.
"""
from datetime import datetime, timezone
from pathlib import Path
import contextlib
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import threading

import control as C

MAX_ASSETS = 4
MAX_BYTES = 512 * 1024 ** 2
STATE = 'library-maintenance.json'
RAM_ROOT = Path('/dev/shm')
LOG_BYTES = 16 * 1024 ** 2
RAM_RESERVE_BYTES = 512 * 1024 ** 2


def modules():
    base = C.ROOT / 'storage'
    return (C.module('fls_runner_library', base / 'library.py'),
            C.module('fls_runner_migration', base / 'library_migration.py'))


def policy():
    path = C.ROOT / 'storage/library-config.json'
    if not path.is_file():
        return None
    value = C.read(path)
    if value.get('authorized') is not True or value.get('enabled') is not True:
        return None
    if (type(value.get('batch_assets')) is not int or not 1 <= value['batch_assets'] <= MAX_ASSETS
            or type(value.get('batch_bytes')) is not int or not 1 <= value['batch_bytes'] <= MAX_BYTES):
        raise ValueError('Library batch bounds exceed the authorized limit')
    if not isinstance(value.get('folder_id'), str) or not re.fullmatch(r'[A-Za-z0-9_-]{10,200}', value['folder_id']):
        raise ValueError('Library private destination is missing')
    return value


def saved():
    path = C.ROOT / 'state' / STATE
    return C.read(path) if path.is_file() else {'workerHolds': {}}


def remember(result, *, holds=None):
    old = saved()
    data = dict(result, updatedAt=C.NOW().isoformat(), workerHolds=holds if holds is not None else old.get('workerHolds', {}))
    if old.get('lastAttentionIdentity'):
        data['lastAttentionIdentity'] = old['lastAttentionIdentity']
    C.write(C.ROOT / 'state' / STATE, data)
    # Notify once per meaningful failure identity, never on every quiet batch.
    if result.get('status') == 'HELD':
        identity = hashlib.sha256(json.dumps({k: result.get(k) for k in ('status', 'scope', 'reason', 'assets')}, sort_keys=True).encode()).hexdigest()[:20]
        if old.get('lastAttentionIdentity') != identity:
            data['lastAttentionIdentity'] = identity
            C.write(C.ROOT / 'state' / STATE, data)
            C.notify('library-held-' + identity, 'attention',
                     'Private footage-library maintenance is held. Unverified originals remain on the VPS; no duplicate transfer or source deletion was attempted.',
                     reports=[str(C.ROOT / 'state' / STATE)])
    return result


def guarded_call(action, *args):
    try:
        return action(*args)
    except Exception as error:
        return remember({'status': 'HELD', 'scope': 'maintenance', 'assets': [],
                         'reason': 'Library maintenance preflight failed: ' + type(error).__name__})


def fingerprint(library, value):
    path = library.manifest_path(value)
    return C.sha(path) if path.is_file() else 'absent'


def remote_manifest(library, row, *, fresh=False, covered=False, indexed=True):
    """Read actual core evidence; a model's result is never backup proof."""
    m = library._manifest(row['sha256'])
    library._verified(m)
    p = policy()
    if not p or m.get('folder_id') != p['folder_id'] or m.get('owner') != p['owner']:
        raise ValueError('Library object destination or owner differs')
    if m['hashes']['sha256'] != row['sha256'] or m['hashes']['size'] != row['size']:
        raise ValueError('Library original identity differs')
    aliases = [a for a in m.get('aliases', []) if a.get('path') == row['originalPath']
               and a.get('provenance') == row['libraryProvenance']]
    if indexed and not aliases:
        raise ValueError('The exact source provenance is not indexed')
    if covered and (not aliases or not library.alias_covered(m, aliases[-1])):
        raise ValueError('The verified sidecar does not cover this source provenance')
    for part in m['parts']:
        if (not isinstance(part.get('remote_id'), str) or not part['remote_id'] or not part.get('verified_at')
                or part.get('verification') != 'Private identity and complete streamed SHA256/MD5 readback'):
            raise ValueError('Verified remote part identity is incomplete')
        proof = part.get('verification_proof', {})
        metadata, fetched = proof.get('metadata', {}), proof.get('fetch_identity', {})
        permissions = {(item.get('type'), item.get('role'), str(item.get('emailAddress', '')).lower())
                       for item in metadata.get('permissions', [])}
        if (proof.get('schema_version') != 1
                or proof.get('method') != 'private_identity_and_complete_streamed_sha256_md5'
                or proof.get('verified_at') != part['verified_at']
                or proof.get('owner') != p['owner'] or proof.get('folder_id') != p['folder_id']
                or metadata.get('id') != part['remote_id'] or metadata.get('name') != part['name']
                or metadata.get('parent_ids') != [p['folder_id']] or metadata.get('size') != part['hashes']['size']
                or permissions != {('user', 'owner', p['owner'].lower())}
                or metadata.get('shared') is True or metadata.get('source_visibility_status') in {'public', 'shared'}
                or fetched.get('id') != part['remote_id'] or fetched.get('parent_ids') != [p['folder_id']]
                or fetched.get('file_size_bytes') != part['hashes']['size']
                or proof.get('readback') != part['hashes'] or proof.get('expected') != part['hashes']
                or metadata.get('md5Checksum') not in (None, part['hashes']['md5'])):
            raise ValueError('Measured private complete-readback proof differs')
        if fresh:
            at = datetime.fromisoformat(part['verified_at'].replace('Z', '+00:00'))
            if at.tzinfo is None or not 0 <= (C.NOW() - at).total_seconds() <= 1800:
                raise ValueError('Fresh complete remote readback is required')
    return m


def cleanup_available():
    """A busy producer is a defer, not a reason to repeatedly stream backups."""
    with contextlib.ExitStack() as stack:
        for name in ('producer', 'publisher', 'maintenance'):
            if not stack.enter_context(C.lock(name)):
                return False
        return True


def batch(rows, p):
    selected, unique, size, oversized = [], set(), 0, []
    for row in rows:
        if row['sha256'] in unique:
            continue
        if type(row.get('size')) is not int or row['size'] <= 0:
            raise ValueError('Invalid original source byte count')
        if row['size'] > p['batch_bytes']:
            oversized.append(row['id']); continue
        if len(selected) >= p['batch_assets'] or size + row['size'] > p['batch_bytes']:
            continue
        selected.append(row); unique.add(row['sha256']); size += row['size']
    return selected, oversized


def validate_worker(result, selected, library):
    if result.get('status') != 'verified' or result.get('mode') != 'ingest_batch':
        raise ValueError('Library worker did not complete the exact ingestion batch')
    by_sha = {row['sha256']: row for row in selected}
    assets = result.get('assets')
    if not isinstance(assets, list) or len(assets) != len(by_sha) or {a.get('sha256') for a in assets} != set(by_sha):
        raise ValueError('Worker result identifies another or incomplete batch')
    total = 0
    for item in assets:
        row = by_sha[item['sha256']]
        m = remote_manifest(library, row, fresh=True)
        path = library.manifest_path(row['sha256'])
        if path.resolve() != path or item.get('manifestPath') != str(path):
            raise ValueError('Worker manifest path differs')
        ids = [part['remote_id'] for part in m['parts']]
        if (item.get('status') != 'verified' or item.get('cachePath') != ''
                or type(item.get('verifiedParts')) is not int or item['verifiedParts'] != len(m['parts'])
                or item.get('remoteIds') is None or len(item['remoteIds']) != len(ids)
                or len(set(item['remoteIds'])) != len(ids) or set(item['remoteIds']) != set(ids)
                or type(item.get('verifiedBytes')) is not int or item['verifiedBytes'] != row['size']):
            raise ValueError('Worker counts, remote identities or complete byte verification differ')
        total += row['size']
    if (type(result.get('verifiedBytes')) is not int or result['verifiedBytes'] != total
            or type(result.get('restoredBytes')) is not int or result['restoredBytes'] != 0):
        raise ValueError('Worker total original byte count differs')
    return total


def storage_worker(prompt, folder, c, selected, library):
    """Raw connector transcripts/results stay in owned, bounded RAM scratch."""
    if shutil.disk_usage(RAM_ROOT).free < RAM_RESERVE_BYTES + LOG_BYTES + 1024**2:
        raise ValueError('Library worker RAM reserve is unavailable')
    available = next((int(line.split()[1]) * 1024 for line in Path('/proc/meminfo').read_text().splitlines()
                      if line.startswith('MemAvailable:')), None)
    if available is None or available < RAM_RESERVE_BYTES + LOG_BYTES + 1024**2:
        raise ValueError('Library worker physical RAM reserve is unavailable')
    stage = Path(tempfile.mkdtemp(prefix='fls-library-worker-', dir=RAM_ROOT))
    stage.chmod(0o700)
    log, output = stage / 'worker.log', stage / 'result.json'
    fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    stopped = threading.Event()
    # The existing worker appends to this inode. Bound only our own disposable
    # log; old transcript bytes are not needed for durable diagnostics.
    def limit_log():
        while not stopped.wait(.2):
            try:
                if os.fstat(fd).st_size > LOG_BYTES:
                    os.ftruncate(fd, 0)
            except OSError:
                return
    limiter = threading.Thread(target=limit_log, name='fls-library-ram-log', daemon=True)
    limiter.start()
    try:
        result = C.worker(prompt, output, log, c['model'], 'high', 20,
                          C.ROOT / 'storage/library-worker-output.schema.json')
        total = validate_worker(result, selected, library)
        # Discard freeform model reasons and all fields not actually grounded
        # by validate_worker. Never copy a raw failed result or private URL.
        safe_assets = []
        for item in result['assets']:
            safe_assets.append({key: item[key] for key in
                                ('sha256', 'manifestPath', 'status', 'remoteIds', 'verifiedParts', 'verifiedBytes', 'cachePath')})
            safe_assets[-1]['reason'] = 'Complete measured private readback verified'
        safe = {'status': 'verified', 'mode': 'ingest_batch', 'assets': safe_assets,
                'verifiedBytes': total, 'restoredBytes': 0,
                'reason': 'Complete measured private raw objects and sidecars verified'}
        C.write(folder / 'result.json', safe)
        return safe, total
    finally:
        stopped.set(); limiter.join(timeout=1); os.close(fd)
        # No recursive removal: a worker-created unknown file is retained for
        # reconciliation, and only our two exact private scratch files qualify.
        if stage.resolve() == stage and stage.parent == RAM_ROOT and stage.stat().st_uid == os.geteuid():
            for path in (log, output):
                if path.exists() and not path.is_symlink():
                    value = path.lstat()
                    if stat.S_ISREG(value.st_mode) and value.st_uid == os.geteuid():
                        path.unlink()
            try: stage.rmdir()
            except OSError: pass


def ingest(selected, scope, library, c):
    if not selected:
        raise ValueError('No exact source batch was selected')
    stamp = C.NOW().strftime('%Y%m%dT%H%M%S%fZ')
    folder = C.ROOT / 'storage/library-runs' / stamp
    folder.mkdir(parents=True)
    candidates = []
    for index, row in enumerate(selected):
        provenance = folder / ('provenance-' + str(index) + '.json')
        C.write(provenance, row['libraryProvenance'])
        candidates.append({'path': row['originalPath'], 'expectedSha256': row['sha256'], 'size': row['size'],
                           'provenancePath': str(provenance), 'rowId': row['id'], 'projectPath': row['projectPath']})
    context = {'mode': 'ingest_batch', 'scope': scope, 'candidates': candidates,
               'maximumAssets': MAX_ASSETS, 'maximumOriginalBytes': MAX_BYTES,
               'sourceEvictionAllowed': False, 'requireFreshReadback': True,
               'readbackMaximumAgeSeconds': 1800, 'requireMeasuredPrivateReadbackProof': True,
               'libraryConfig': str(C.ROOT / 'storage/library-config.json')}
    prompt = (C.ROOT / 'storage/library-worker-prompt.md').read_text() + '\n\nPARENT CONTEXT:\n' + json.dumps(context, indent=2)
    C.write(folder / 'context.json', context)
    remember({'status': 'RUNNING', 'scope': scope,
              'assets': [row['sha256'] for row in selected],
              'selectedBytes': sum(row['size'] for row in selected),
              'workerContext': str(folder / 'context.json'),
              'reason': 'The existing archive coordinator is transferring and verifying this bounded batch'})
    result, total = storage_worker(prompt, folder, c, selected, library)
    return {'status': 'VERIFIED', 'scope': scope, 'assets': [row['sha256'] for row in selected],
            'verifiedBytes': total, 'workerResult': str(folder / 'result.json'), 'reason': 'Complete raw objects and restore sidecars verified'}


def work_batch(rows, scope, library, c, p):
    holds = saved().get('workerHolds', {})
    available, held = [], []
    for row in rows:
        value = row['sha256']
        if holds.get(value, {}).get('fingerprint') == fingerprint(library, value):
            held.append(value); continue
        path = library.manifest_path(value)
        if path.is_file():
            m = library._manifest(value)
            if any(part.get('upload_attempt_at') and not part.get('remote_id') for part in m['parts']):
                holds[value] = {'fingerprint': fingerprint(library, value), 'at': C.NOW().isoformat(), 'reason': 'Ambiguous upload attempt'}
                held.append(value); continue
        available.append(row)
    selected, oversized = batch(available, p)
    if not selected:
        if held:
            return remember({'status': 'HELD', 'scope': scope, 'assets': sorted(set(held)),
                             'reason': 'An unchanged or ambiguous incomplete transfer needs reconciliation; no worker or upload replay'}, holds=holds)
        return remember({'status': 'NO_BOUNDED_BATCH', 'scope': scope, 'assets': [], 'oversizedRows': oversized,
                         'reason': 'No asset fits this bounded intake; larger originals remain protected by project archives'}, holds=holds)
    try:
        result = ingest(selected, scope, library, c)
        if held: result['heldAssets'] = sorted(set(held))
        for row in selected: holds.pop(row['sha256'], None)
        return remember(result, holds=holds)
    except Exception as error:
        for row in selected:
            holds[row['sha256']] = {'fingerprint': fingerprint(library, row['sha256']), 'at': C.NOW().isoformat(), 'reason': type(error).__name__}
        # Do not serialize tool/transport exception text: it may contain URLs.
        return remember({'status': 'HELD', 'scope': scope, 'assets': [row['sha256'] for row in selected],
                         'reason': 'Library worker or its exact evidence failed: ' + type(error).__name__}, holds=holds)


def prearchive(project, c):
    """One library batch per archive tick, before a new project archive seals."""
    p = policy()
    if p is None:
        return {'status': 'DISABLED'}
    library, migration = modules()
    project = Path(project)
    if list(project.glob('*ARCHIVE*json')):
        return {'status': 'PREARCHIVE_READY', 'reason': 'Existing project archives retain their independent contract'}
    manifest = project / 'research/sources.json'
    if not manifest.is_file():
        return {'status': 'PREARCHIVE_READY', 'reason': 'No exact raw source ledger; ordinary project archive remains authoritative'}
    rows, seen, skipped = [], set(), []
    for entry in migration.entries(C.read(manifest)):
        value = entry.get('file')
        if not isinstance(value, str): continue
        path = Path(value)
        path = path if path.is_absolute() else project / path
        if str(path) in seen: continue
        seen.add(str(path))
        try:
            migration.safe_source(path)
            row = migration.seal(path)
            if row['size'] > p['batch_bytes']:
                skipped.append({'path': str(path), 'reason': 'Outside bounded raw intake; retain project archive'}); continue
            try: remote_manifest(library, row)
            except (OSError, ValueError, KeyError, TypeError): rows.append(row)
        except (OSError, ValueError, KeyError, TypeError) as error:
            # Unsupported derivatives, shared originals and archived/missing
            # media never cause an unbounded discovery or weaker archive gate.
            skipped.append({'path': str(path), 'reason': type(error).__name__})
    if not rows:
        return remember({'status': 'PREARCHIVE_READY', 'scope': 'prearchive', 'projectPath': str(project),
                         'assets': [], 'skipped': skipped[:20], 'reason': 'Eligible source bytes are indexed; preserve raws until the project archive verifies'})
    return work_batch(rows, 'prearchive', library, c, p)


def maintenance(c):
    """Drain only explicitly queued inactive legacy source pointers."""
    p = policy()
    if p is None: return {'status': 'DISABLED'}
    library, migration = modules()
    rows, skipped = [], []
    for path in sorted(migration.STATE.glob('*.json')):
        try:
            row = migration.load(path.stem)
            if row['status'] not in {'QUEUED', 'RESTORED'}: continue
            migration.check_row(row)
            rows.append(row)
        except (OSError, ValueError, KeyError, TypeError) as error:
            skipped.append({'rowId': path.stem, 'reason': type(error).__name__})
    incomplete, complete, provenance_holds = [], [], []
    for row in rows:
        try:
            m = remote_manifest(library, row, indexed=False)
        except (OSError, ValueError, KeyError, TypeError):
            incomplete.append(row); continue
        aliases = [alias for alias in m.get('aliases', [])
                   if alias.get('path') == row['originalPath'] and alias.get('provenance') == row['libraryProvenance']]
        if not aliases:
            # Adding an alias is local indexing only, never another cloud upload.
            # Its original facts cannot be represented as remotely protected by
            # a previously sealed sidecar.
            try:
                registered = library.register(row['originalPath'], row['libraryProvenance'])
                if registered['asset_id'] != row['sha256']:
                    raise ValueError('Current alias bytes changed')
                m = remote_manifest(library, row)
                aliases = [alias for alias in m['aliases'] if alias.get('path') == row['originalPath']
                           and alias.get('provenance') == row['libraryProvenance']]
            except (OSError, ValueError, KeyError, TypeError):
                provenance_holds.append(row['id']); continue
        if not aliases or not library.alias_covered(m, aliases[-1]):
            provenance_holds.append(row['id']); continue
        complete.append(row)
    # Back up fresh eligible originals even while rendering is active. Completed
    # objects do not sit ahead of the whole remaining cloud intake backlog.
    selected, oversized = batch(incomplete if incomplete else complete, p)
    if not selected:
        if provenance_holds:
            return remember({'status': 'HELD', 'scope': 'legacy_migration', 'assets': [],
                             'provenanceHoldRows': provenance_holds[:20],
                             'reason': 'A verified content sidecar predates this exact source attribution; retain originals until separate provenance protection is reconciled'})
        return remember({'status': 'NO_LIBRARY_DUE', 'scope': 'legacy_migration', 'assets': [],
                         'skipped': skipped[:20], 'oversizedRows': oversized, 'reason': 'No eligible bounded inactive source batch'})
    if not incomplete and not cleanup_available():
        return remember({'status': 'DEFERRED', 'scope': 'legacy_migration', 'assets': [row['sha256'] for row in selected],
                         'provenanceHoldRows': provenance_holds[:20], 'reason': 'Canonical production/publication is busy; verified objects need no repeated cloud readback yet'})
    needs = []
    for row in selected:
        try: remote_manifest(library, row, fresh=True, covered=True)
        except (OSError, ValueError, KeyError, TypeError): needs.append(row)
    if needs:
        result = work_batch(needs, 'legacy_migration', library, c, p)
        if result['status'] != 'VERIFIED': return result
    evicted, deferred = [], []
    if p.get('source_eviction_enabled') is True:
        for row in selected:
            try:
                remote_manifest(library, row, fresh=True, covered=True)
                result = migration.evict(row['id'], archive_lock_held=True)
                evicted.append({'rowId': row['id'], 'sha256': row['sha256'], 'reclaimedBytes': result['reclaimedBytes']})
            except (OSError, ValueError, KeyError, TypeError) as error:
                deferred.append({'rowId': row['id'], 'reason': type(error).__name__})
    return remember({'status': 'DEFERRED' if deferred else 'LIBRARY_MAINTAINED', 'scope': 'legacy_migration',
                     'assets': [row['sha256'] for row in selected], 'evicted': evicted, 'deferred': deferred,
                     'provenanceHoldRows': provenance_holds[:20],
                     'reclaimedBytes': sum(row['reclaimedBytes'] for row in evicted),
                     'reason': 'Complete library bytes retained; canonical guards own every original removal'})
