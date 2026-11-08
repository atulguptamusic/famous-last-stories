#!/usr/bin/env python3
"""Remove stale producer scratch from the RAM disk before each production (8 Nov 2026).

Producer workers stage Remotion bundles/renders in /dev/shm/fls-* and do not
clean them up. That RAM is charged to fls-autopilot-produce.service (MemoryMax
3G), and a 1.5 GB leftover caused the 06:05 UTC oom-kill of run 20261108T050005Z.

Only runs while the producer lock is free (so no worker is using scratch).
Never touches Story staging, archive staging, the Whisper model cache, files,
symlinks, other users' entries, or anything modified in the last 30 minutes.
Always exits 0 so it can never block production.
"""
import importlib.util, json, os, shutil, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHM = Path('/dev/shm')
KEEP_PREFIXES = ('fls-facebook-stories-', 'fls-auto-archive-', 'fls-model-')
QUIET_SECONDS = 30 * 60


def newest_mtime(path):
    newest = path.lstat().st_mtime
    for base, dirs, files in os.walk(path):
        for name in dirs + files:
            try: newest = max(newest, os.lstat(os.path.join(base, name)).st_mtime)
            except OSError: pass
    return newest


def main():
    spec = importlib.util.spec_from_file_location('fls_shm_cleanup_control', ROOT / 'scripts/control.py')
    C = importlib.util.module_from_spec(spec); spec.loader.exec_module(C)
    removed, kept = [], []
    with C.lock('producer') as acquired:
        if not acquired:
            print(json.dumps({'status': 'SKIPPED_PRODUCER_ACTIVE'})); return
        now = time.time()
        for entry in sorted(SHM.iterdir()):
            name = entry.name
            if not name.startswith('fls-') or name.startswith(KEEP_PREFIXES): continue
            info = entry.lstat()
            if entry.is_symlink() or not entry.is_dir() or info.st_uid != os.getuid(): continue
            if now - newest_mtime(entry) < QUIET_SECONDS:
                kept.append(name); continue
            size = sum(f.stat().st_size for f in entry.rglob('*') if f.is_file() and not f.is_symlink())
            shutil.rmtree(entry)
            removed.append({'name': name, 'bytes': size})
    print(json.dumps({'status': 'DONE', 'removed': removed, 'keptRecent': kept}))


if __name__ == '__main__':
    try: main()
    except Exception as error: print(json.dumps({'status': 'ERROR', 'error': repr(error)[:500]}))
    sys.exit(0)
