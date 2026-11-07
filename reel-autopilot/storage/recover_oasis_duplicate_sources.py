#!/usr/bin/env python3
"""Exact-scope manual consolidation of frozen Oasis raw sources; never a scheduler.

All three source paths remain. Their shared inode is made read-only. Future
source changes must atomically replace the edited path with a new copied inode;
never chmod shared sources writable or overwrite them in place. Finals and QA
are not rewritten. Default is inspection only.
"""
from pathlib import Path
from datetime import datetime, timezone
import argparse, contextlib, hashlib, importlib.util, json, os, shutil, stat, sys

BASE = Path(__file__).resolve().parent
A = BASE.parent
W = A.parent
NAME = 'remotion-auto-oasis-masterplan-bside-regret-20261003T224414Z'
ROOTS = [W / NAME, W / (NAME + '-v2'), W / (NAME + '-v3')]
NAMES = ('candidate-live-introduction.m4a', 'lockbox-masterplan.mp4',
         'masterplan-live-hd.mp4', 'unplugged-masterplan.mp4')
spec = importlib.util.spec_from_file_location('storage_archive_guards', BASE / 'archive.py')
archive = importlib.util.module_from_spec(spec)
spec.loader.exec_module(archive)
sys.path.insert(0, str(A / 'scripts'))
import control as C

def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        while chunk := f.read(1048576):
            h.update(chunk)
    return h.hexdigest()

def fingerprint(path):
    s = path.lstat()
    if (not stat.S_ISREG(s.st_mode) or s.st_uid != os.geteuid() or
            s.st_nlink != 1 or path.resolve() != path):
        raise ValueError('Expected owned, unique regular source: ' + str(path))
    return {k: getattr(s, 'st_' + k) for k in
            ('dev', 'ino', 'uid', 'nlink', 'mode', 'size', 'mtime_ns', 'ctime_ns', 'blocks')}

def preserved():
    paths = [A / 'runs/20261003T224414Z/run.json']
    paths += [p for p in ROOTS[-1].rglob('*') if p.is_file() and
              not p.is_symlink() and 'source' not in p.relative_to(ROOTS[-1]).parts]
    return {str(p): sha(p) for p in paths}

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()
    os.umask(0o077)
    with contextlib.ExitStack() as stack:
        for name in ('producer', 'publisher', 'archive'):
            if not stack.enter_context(C.lock(name)):
                raise ValueError('Canonical ' + name + ' lock is active; no mutation')
        run = C.read(A / 'runs/20261003T224414Z/run.json')
        if (run['status'] != 'BLOCKED' or run.get('producerPhaseActive') or
                run.get('publishStartedAt') or run.get('receipt') or
                Path(run['projectPath']) != ROOTS[-1]):
            raise ValueError('Exact terminal, unpublished, inactive Oasis run required')
        rows = []
        for name in NAMES:
            files = []
            for root in ROOTS:
                path = root / 'source' / name
                files.append({'path': str(path), 'identity': fingerprint(path), 'sha256': sha(path)})
            if len({f['sha256'] for f in files}) != 1 or len({f['identity']['dev'] for f in files}) != 1:
                raise ValueError('Source copies differ or are on different filesystems')
            rows.append({'canonical': files[-1]['path'], 'files': files,
                         'releasedAllocatedBytes': sum(f['identity']['blocks'] * 512 for f in files[:-1])})
        unchanged = preserved()
        now = datetime.now(timezone.utc)
        receipt = BASE / 'cleanup-receipts' / (now.strftime('%Y%m%dT%H%M%S.%fZ') + '-oasis-source-consolidation.json')
        report = {'createdAt': now.isoformat(), 'status': 'proposal_only',
                  'authorization': 'Parent explicitly authorized immutable exact-duplicate raw-source consolidation with all paths/content/seals preserved.',
                  'guards': ['Canonical producer, publisher and archive locks', 'Whole-set kernel read leases',
                             'Fresh source identity and full SHA256 equality', 'Read-only shared inodes',
                             'Atomic replacement and post-link full hash checks', 'Current non-source artifacts unchanged'],
                  'groups': rows, 'preservedArtifactHashes': unchanged, 'actions': [],
                  'freeBeforeBytes': shutil.disk_usage(W).free,
                  'releasedAllocatedBytes': 0,
                  'copyOnWriteRequired': 'To edit one shared source, copy it to a new inode and atomically replace only that path. Never chmod a shared inode writable or write in place.',
                  'archiveLimitation': 'Existing archiver skips multi-link members. Future offload of these sources must verify all relevant version backups and reconcile the complete alias set before removing any link.'}
        archive.save(receipt, report)
        if args.apply:
            try:
                paths = [Path(f['path']) for g in rows for f in g['files']]
                with archive.guarded_files(paths) as guard:
                    for group in rows:
                        for f in group['files']:
                            p = Path(f['path']); guard.check(p)
                            if fingerprint(p) != f['identity'] or sha(p) != f['sha256']:
                                raise ValueError('A source changed after sealing')
                    report['status'] = 'applying'; archive.save(receipt, report)
                    for group in rows:
                        canonical = Path(group['canonical'])
                        guard.check(canonical)
                        canonical.chmod(stat.S_IMODE(canonical.stat().st_mode) & ~0o222)
                        for f in group['files'][:-1]:
                            old = Path(f['path']); guard.check(old); guard.check(canonical)
                            if fingerprint(old) != f['identity'] or sha(old) != f['sha256']:
                                raise ValueError('Duplicate changed immediately before replacement')
                            temp = old.with_name('.' + old.name + '.source-consolidation-' + str(os.getpid()))
                            if temp.exists():
                                raise ValueError('Prior temporary link requires reconciliation')
                            os.link(canonical, temp)
                            try:
                                guard.check(old); guard.check(canonical)
                                os.replace(temp, old)
                            finally:
                                if temp.exists(): temp.unlink()
                            if (old.stat().st_ino != canonical.stat().st_ino or
                                    sha(old) != f['sha256'] or old.stat().st_mode & 0o222):
                                raise ValueError('Post-link identity/hash/read-only verification failed')
                            report['actions'].append({'path': str(old), 'canonical': str(canonical),
                                                      'sha256': f['sha256'], 'releasedAllocatedBytes': f['identity']['blocks'] * 512})
                            report['releasedAllocatedBytes'] += f['identity']['blocks'] * 512
                            archive.save(receipt, report)
                        for f in group['files']:
                            p = Path(f['path'])
                            if sha(p) != f['sha256'] or p.stat().st_ino != canonical.stat().st_ino or p.stat().st_mode & 0o222:
                                raise ValueError('Final source group verification failed')
                        directory = os.open(canonical.parent, os.O_RDONLY | os.O_DIRECTORY)
                        try: os.fsync(directory)
                        finally: os.close(directory)
                    if preserved() != unchanged:
                        raise ValueError('A protected current artifact changed')
                report.update(status='complete_exact_source_consolidation', finishedAt=datetime.now(timezone.utc).isoformat(),
                              freeAfterBytes=shutil.disk_usage(W).free,
                              currentSourceHashesPreserved=True, protectedArtifactHashesPreserved=True)
                archive.save(receipt, report)
            except Exception as exc:
                report.update(status='held_partial_preserved_paths', reason=type(exc).__name__ + ': ' + str(exc),
                              freeAfterBytes=shutil.disk_usage(W).free)
                archive.save(receipt, report)
                raise
        print(json.dumps({'receipt': str(receipt), 'status': report['status'],
                          'reclaimedBytes': report['releasedAllocatedBytes'],
                          'freeMiB': shutil.disk_usage(W).free / 1048576}))

if __name__ == '__main__':
    main()
