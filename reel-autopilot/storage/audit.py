#!/usr/bin/env python3
"""Read-only media/storage audit. Writes reports only beside this script."""
import collections
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import time

HERE = Path(__file__).resolve().parent
W = HERE.parent.parent
MEDIA = {'.mp4', '.webm', '.mkv', '.mov', '.mp3', '.wav', '.m4a', '.aac', '.flac', '.opus'}
SKIP = {'.git', '.secrets', 'node_modules', '__pycache__', 'reel-autopilot'}
MIN_BYTES = 1024**2
NOW = time.time()
CUTOFF = NOW - 24 * 3600


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while buf := f.read(4 * 1024**2):
            h.update(buf)
    return h.hexdigest()


def sig(s):
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def writable_files():
    found, skipped = {}, 0
    for proc in Path('/proc').iterdir():
        if not proc.name.isdecimal():
            continue
        try:
            for fd in (proc / 'fd').iterdir():
                try:
                    target = Path(os.readlink(fd))
                    if not target.is_absolute() or not target.is_relative_to(W):
                        continue
                    info = (proc / 'fdinfo' / fd.name).read_text()
                    flags = re.search(r'^flags:\s*(\d+)', info, re.M)
                    if flags and (int(flags.group(1), 8) & os.O_ACCMODE) != os.O_RDONLY:
                        found[str(target)] = {'pid': int(proc.name), 'fd': fd.name}
                except (FileNotFoundError, PermissionError, OSError):
                    pass
        except (PermissionError, FileNotFoundError):
            skipped += 1
    return found, skipped


def project_state(name):
    p = W / name
    for candidate in [p / 'publish/final-receipt.json', p / 'library-publication.json', p / 'delivery.json']:
        try:
            data = json.loads(candidate.read_text())
            status = data.get('status') or data.get('state')
            if status:
                return {'status': status, 'evidence': str(candidate.relative_to(W))}
        except (FileNotFoundError, ValueError, AttributeError):
            pass
    return {'status': 'unknown'}


def main():
    writers, unreadable = writable_files()
    candidates, excluded, dirs, cache_files, large_other = [], collections.Counter(), collections.Counter(), [], []
    states = {}
    for root, subdirs, files in os.walk(W, followlinks=False):
        subdirs[:] = [x for x in subdirs if x not in SKIP and not (Path(root)/x).is_symlink()]
        for name in files:
            p = Path(root) / name
            try:
                s = p.lstat()
                if not stat.S_ISREG(s.st_mode): continue
            except OSError:
                continue
            relative = p.relative_to(W)
            for n in [1, 2]:
                dirs['/'.join(relative.parts[:n])] += s.st_blocks * 512
            if p.suffix.lower() not in MEDIA:
                if s.st_size >= 50 * 1024**2:
                    large_other.append({'path': str(relative), 'bytes': s.st_size})
                if any(part in {'.cache', '.remotion', 'render-cache', '.remotion-cache', 'dist', 'build'} for part in relative.parts):
                    cache_files.append({'path': str(relative), 'bytes': s.st_size, 'mtime': s.st_mtime})
                continue
            if s.st_size < MIN_BYTES:
                excluded['under_1MiB'] += 1; continue
            if s.st_mtime > CUTOFF:
                excluded['newer_than_24h'] += 1; continue
            if str(p) in writers:
                excluded['open_for_write'] += 1; continue
            if s.st_nlink > 1:
                excluded['already_hardlinked'] += 1; continue
            project = relative.parts[0]
            if project not in states:
                states[project] = project_state(project)
            source_like = any(part in {'source', 'sources', 'public', 'assets'} for part in relative.parts[1:-1])
            candidates.append({'path': str(relative), 'bytes': s.st_size, 'allocated_bytes': s.st_blocks*512,
                               'signature': sig(s), 'mode': stat.S_IMODE(s.st_mode),
                               'source_like': source_like, 'project_status': states[project]})
    by_size = collections.defaultdict(list)
    for row in candidates:
        by_size[row['bytes']].append(row)
    candidates_to_hash = [r for rows in by_size.values() if len(rows)>1 for r in rows]
    print(json.dumps({'phase': 'hashing', 'candidate_count': len(candidates_to_hash), 'logical_gib': round(sum(r['bytes'] for r in candidates_to_hash)/1024**3,3)}), flush=True)
    groups = collections.defaultdict(list)
    errors = []
    for i, row in enumerate(candidates_to_hash):
        p = W / row['path']
        try:
            digest = sha(p)
            if tuple(row['signature']) != sig(p.stat()):
                errors.append({'path': row['path'], 'reason': 'changed_during_hash'}); continue
            row['sha256'] = digest
            groups[(row['bytes'], digest)].append(row)
        except OSError as error:
            errors.append({'path': row['path'], 'reason': type(error).__name__})
        if i%100 == 0:
            print(json.dumps({'phase': 'hashing', 'done': i+1, 'of':len(candidates_to_hash)}), flush=True)
    duplicates = []
    for (size, digest), rows in groups.items():
        if len(rows)<2: continue
        rows.sort(key=lambda r:(not r['source_like'], r['path']))
        sources = [r for r in rows if r['source_like']]
        duplicates.append({'sha256':digest, 'file_bytes':size, 'copies':len(rows),
                           'potential_reclaim_bytes': sum(r['allocated_bytes'] for r in rows[1:]),
                           'source_only_reclaim_bytes': sum(r['allocated_bytes'] for r in sources[1:]),
                           'members':rows})
    duplicates.sort(key=lambda r:r['potential_reclaim_bytes'], reverse=True)
    result = {'created_at_utc':dt.datetime.now(dt.timezone.utc).isoformat(), 'workspace':str(W),
              'read_only':True, 'policy':'Regular media >=1MiB, older than24h, no symlinks, nlink1, not currently observed writable',
              'excluded':dict(excluded), 'writer_paths':writers, 'proc_processes_unreadable':unreadable,
              'duplicate_groups':len(duplicates), 'reclaim_bytes':sum(r['potential_reclaim_bytes'] for r in duplicates),
              'source_only_reclaim_bytes':sum(r['source_only_reclaim_bytes'] for r in duplicates),
              'groups':duplicates, 'errors':errors,
              'largest_dirs':dict(dirs.most_common(100)),
              'large_nonmedia':sorted(large_other,key=lambda r:r['bytes'],reverse=True),
              'cache_files':cache_files}
    (HERE/'media-audit.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k in {'created_at_utc','excluded','duplicate_groups','reclaim_bytes','source_only_reclaim_bytes','errors'}}),flush=True)


if __name__=='__main__': main()
