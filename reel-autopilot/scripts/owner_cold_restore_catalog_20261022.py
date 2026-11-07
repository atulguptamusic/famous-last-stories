"""Create new restore discovery records for completed owner cold-media backups.

No media operations or network calls. Does not change old evidence or originals.
Writes once after validating the actual manifests and complete restoration proof.
"""
import hashlib
import json
import os
import shutil
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

A = Path(__file__).resolve().parents[1]
W = A.parent
B = A / 'state/storage-owner-20261022'
CATALOG = B / 'RESTORE-CATALOG-20261022.json'
SIDECAR = 'COLD-MEDIA-RESTORE-20261022.json'


def sha(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def read(p):
    assert p.is_file() and not p.is_symlink(), str(p)
    return json.loads(p.read_text())


def write_new(p, data):
    assert p.parent.is_dir() and p.parent.resolve() == p.parent
    blob = (json.dumps(data, sort_keys=True, indent=2) + '\n').encode()
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as out:
        out.write(blob)
        out.flush()
        os.fsync(out.fileno())


def main(check_only=False):
    assert not CATALOG.exists(), 'Existing catalog is retained; never overwrite it.'
    request = read(B / 'cold-storage-request.json')
    state = read(B / 'cold-storage-state.json')
    grouped = defaultdict(list)
    batches, unresolved, removed = [], [], set()
    for n in state['batches']:
        path = B / f'batch-{n:03d}.json'
        batch = read(path)
        assert batch['requestSha256'] == sha(B / 'cold-storage-request.json')
        if batch['status'] != 'OFFLOADED':
            if n == 28:
                assert batch['status'] == 'STAGED'
                assert all(p['status'] == 'VERIFIED' for p in batch['parts'])
                assert not batch.get('restoreProof')
                prior = read(B / 'batch-027.json')
                assert {r['path'] for r in batch['files']} == {r['path'] for r in prior['files']}
                hold = 'SELECTION_OVERLAP_WITH_BATCH_27; executor closed before restore or removal; no retry permitted.'
            else:
                assert batch['status'] == 'QUARANTINED_UNRESOLVED_UPLOAD'
                hold = 'UNCERTAIN_UPLOAD; no retry or restore from a partial archive permitted.'
            assert not any(r.get('offloadedAt') for r in batch['files'])
            assert all((W / r['path']).is_file() for r in batch['files'])
            unresolved.append({'batch': n, 'status': batch['status'],
                               'manifest': str(path), 'manifestSha256': sha(path),
                               'localOriginalsRetained': len(batch['files']),
                               'assessment': hold,
                               'actualPartIds': [p['remote_id'] for p in batch['parts'] if p.get('remote_id')],
                               'retryOrRestoreFromPartialAllowed': False})
            continue
        proof = batch['restoreProof']
        assert proof['status'] == 'PASS'
        assert proof['indexSha256'] == batch['restoreIndexSha256']
        restored = {r['path']: r['hashes'] for r in proof['files']}
        parts = []
        for part in batch['parts']:
            assert part['status'] == 'VERIFIED'
            v = part['verification']
            assert v['hashes'] == part['hashes']
            m = v['metadata']
            assert m['id'] == part['remote_id'] and m['shared'] is False
            assert request['folderId'] in m['parent_ids']
            assert len(m['permissions']) == 1
            assert m['permissions'][0]['role'] == 'owner'
            assert m['permissions'][0]['emailAddress'] == request['owner']
            parts.append({'index': part['index'], 'name': part['name'],
                          'remoteId': part['remote_id'], 'url': part['remote_url'],
                          'hashes': part['hashes'], 'sidecar': part.get('sidecar', False),
                          'verifiedAt': part['verifiedAt']})
        locator = Path(batch['restoreLocator'])
        assert sha(locator) == batch['restoreLocatorSha256']
        current = []
        for row in batch['files']:
            assert restored[row['path']] == row['hashes']
            local = W / row['path']
            assert local.is_relative_to(W) and not local.is_symlink()
            if row.get('offloadedAt'):
                assert not local.exists(), 'Removed path reappeared: ' + str(local)
                assert row['path'] not in removed
                removed.add(row['path'])
                record = {'path': row['path'], 'hashes': row['hashes'],
                          'batch': n, 'restoreLocator': str(locator),
                          'restoreLocatorSha256': batch['restoreLocatorSha256'],
                          'offloadedAt': row['offloadedAt']}
                current.append(record)
                grouped[Path(row['path']).parts[0]].append(record)
            else:
                assert row['path'] in state.get('retainedPaths', [])
                assert local.stat().st_size == row['size'] and sha(local) == row['hashes']['sha256']
        batches.append({'batch': n, 'manifest': str(path), 'manifestSha256': sha(path),
                        'restoreLocator': str(locator),
                        'restoreLocatorSha256': batch['restoreLocatorSha256'],
                        'parts': parts, 'removedFiles': current,
                        'fullMemberRestoreTest': {'status': 'PASS',
                            'checkedAt': proof['checkedAt'], 'memberCount': len(proof['files'])}})
    assert removed == set(state['offloadedPaths']), 'Actual removal inventory differs.'
    protected = []
    for master in request['protectedMasters']:
        p = Path(master['file'])
        assert p.stat().st_size == master['size'] and sha(p) == master['sha256']
        protected.append(master)
    data = {'schemaVersion': 1, 'kind': 'verified_legacy_media_restore_catalog',
            'createdAt': datetime.now(timezone.utc).isoformat(),
            'ownerInstruction': request['ownerInstruction'],
            'request': str(B / 'cold-storage-request.json'),
            'requestSha256': sha(B / 'cold-storage-request.json'),
            'root': str(W), 'privateDriveFolderId': request['folderId'],
            'owner': request['owner'], 'scope': 'Legacy audiovisual files only; not a whole-project backup or publishing approval.',
            'restore': 'Download every required batch part by its recorded actual ID; verify size, SHA256 and MD5; concatenate TAR data parts in numeric order. Read the matching restore index, stream only listed regular members into an empty directory, and verify each member size/SHA256/MD5. Restore only absent destinations; never overwrite existing work, follow links, or treat restored media as new source/QA approval.',
            'batches': batches, 'unresolvedLocalBatches': unresolved,
            'removedFiles': len(removed), 'releasedAllocatedBytes': state['releasedAllocatedBytes'],
            'freeBytesAtCatalogCreation': shutil.disk_usage(W).free,
            'protectedMastersVerifiedUnchanged': protected,
            'localRetainedPaths': state.get('retainedPaths', [])}
    if check_only:
        print(json.dumps({'status': 'CHECKED_WITHOUT_WRITES', 'completedBatches': len(batches),
                          'removedFiles': len(removed), 'projectCount': len(grouped),
                          'protectedMastersVerifiedUnchanged': len(protected),
                          'freeBytes': shutil.disk_usage(W).free}))
        return
    write_new(CATALOG, data)
    digest = sha(CATALOG)
    written, held = [], []
    for project, records in sorted(grouped.items()):
        target = W / project / SIDECAR
        try:
            write_new(target, {'schemaVersion': 1, 'kind': 'legacy_cold_media_locator',
                              'catalog': str(CATALOG), 'catalogSha256': digest,
                              'restore': data['restore'], 'files': records})
            written.append(str(target))
        except (PermissionError, FileExistsError) as e:
            held.append({'path': str(target), 'reason': type(e).__name__,
                         'allRecordsRemainInCatalog': True})
    receipt = {'status': 'CATALOG_CREATED', 'catalog': str(CATALOG),
               'catalogSha256': digest, 'removedFiles': len(removed),
               'completedBatches': len(batches), 'unresolvedBatches': len(unresolved),
               'projectSidecars': written, 'sidecarsRetainedOrHeld': held,
               'protectedMastersVerifiedUnchanged': len(protected),
               'freeBytes': shutil.disk_usage(W).free}
    write_new(B / 'restore-catalog-creation-receipt.json', receipt)
    print(json.dumps({k: v for k, v in receipt.items() if k != 'projectSidecars'}, sort_keys=True))


if __name__ == '__main__':
    assert sys.argv[1:] in ([], ['--check']), 'Only an optional --check is supported.'
    main(sys.argv[1:] == ['--check'])
