#!/usr/bin/env python3
"""Bounded cleanup of explicitly completed, regenerable new autopilot scratch only.

Never scans old reel projects. Defaults to dry-run. A worker must hold .lease.lock
while writing and create .scratch.json only after releasing all media writers.
"""
import argparse
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import stat
import time

BASE = Path(__file__).resolve().parent
SCRATCH = BASE / 'worktemp'
ALLOWED_KINDS = {'render-cache', 'qa-frames', 'asr-temp', 'audio-premaster', 'download-partial'}
FORBIDDEN = {'source', 'sources', 'originals', 'final', 'finals', 'output', 'publish', '.secrets'}


def inspect_job(job, now, min_age):
    if job.is_symlink() or not job.is_dir() or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', job.name):
        return None
    marker = job / '.scratch.json'
    if marker.is_symlink() or not marker.is_file():
        return None
    try:
        contract = json.loads(marker.read_text())
        if (contract.get('status') != 'complete' or contract.get('regenerable') is not True or
                contract.get('kind') not in ALLOWED_KINDS or contract.get('job_id') != job.name):
            return None
        completed = float(contract['completed_unix'])
        if completed > now - min_age or marker.stat().st_mtime > now - min_age:
            return None
        if not (job / '.lease.lock').is_file() or (job / '.lease.lock').is_symlink():
            return None
    except (OSError, ValueError, TypeError, KeyError):
        return None
    total = 0
    fingerprints = []
    for root, dirs, files in os.walk(job, followlinks=False):
        for name in dirs + files:
            p = Path(root) / name
            s = p.lstat()
            if p.is_symlink() or name in FORBIDDEN or not (stat.S_ISREG(s.st_mode) or stat.S_ISDIR(s.st_mode)):
                return None
            if stat.S_ISREG(s.st_mode):
                if s.st_nlink > 1 or s.st_mtime > now - min_age:
                    return None
                total += s.st_blocks * 512
                fingerprints.append((str(p.relative_to(job)), s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns))
    return {'job_id': job.name, 'path': str(job), 'allocated_bytes': total,
            'kind': contract['kind'], 'completed_unix': completed, 'fingerprints': fingerprints}


def cleanup(root=SCRATCH, *, apply=False, min_age_seconds=86400, max_bytes=512*1024**2, now=None):
    now = time.time() if now is None else now
    if root.is_symlink():
        raise ValueError('Scratch root cannot be a symlink')
    if min_age_seconds < 3600 or not 1 <= max_bytes <= 2*1024**3:
        raise ValueError('Age must be >=1h and cleanup limit between1byte and2GiB')
    result = {'created_at_utc':dt.datetime.now(dt.timezone.utc).isoformat(), 'dry_run':not apply,
              'scope':str(root), 'actions':[], 'skipped':[], 'reclaimed_bytes':0}
    if not root.exists():
        return result
    for job in sorted(root.iterdir()):
        candidate = inspect_job(job, now, min_age_seconds)
        if not candidate:
            result['skipped'].append({'job':job.name,'reason':'not_explicitly_completed_eligible_scratch'}); continue
        if result['reclaimed_bytes'] + candidate['allocated_bytes'] > max_bytes:
            result['skipped'].append({'job':job.name,'reason':'per_run_byte_limit'}); continue
        # Lock before the final stat snapshot. Workers must retain this same lease.
        with (job / '.lease.lock').open('r') as lease:
            try:
                fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                result['skipped'].append({'job':job.name,'reason':'active_lease'}); continue
            verified = inspect_job(job, now, min_age_seconds)
            if verified != candidate:
                result['skipped'].append({'job':job.name,'reason':'changed_since_scan'}); continue
            if apply:
                # Renaming the owned scratch directory prevents path reuse during deletion.
                trash = root / ('.cleanup-' + job.name)
                if trash.exists():
                    result['skipped'].append({'job':job.name,'reason':'prior_cleanup_needs_reconciliation'}); continue
                job.rename(trash)
                shutil.rmtree(trash)
            result['actions'].append({k:v for k,v in candidate.items() if k!='fingerprints'})
            result['reclaimed_bytes'] += candidate['allocated_bytes']
    return result


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--min-age-hours',type=float,default=24)
    parser.add_argument('--max-mib',type=int,default=512)
    args=parser.parse_args()
    os.umask(0o077)
    result=cleanup(apply=args.apply,min_age_seconds=args.min_age_hours*3600,max_bytes=args.max_mib*1024**2)
    (BASE/'last-worktemp-cleanup.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))
