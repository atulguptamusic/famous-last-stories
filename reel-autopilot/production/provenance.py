#!/usr/bin/env python3
"""Record production chronology honestly; never backdate source-map locks."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

from validate import digest


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='command', required=True)
    seal = sub.add_parser('seal'); seal.add_argument('--project', type=Path, required=True); seal.add_argument('--map', required=True)
    nar = sub.add_parser('narration'); nar.add_argument('--project', type=Path, required=True); nar.add_argument('--file', required=True)
    a = p.parse_args(); root = a.project.resolve(); out = root/'qa/production-provenance.json'
    now = datetime.now(timezone.utc).isoformat()
    def checked(relative):
        f = (root/relative).resolve()
        if not f.is_relative_to(root) or not f.is_file():
            raise ValueError('Path must be an existing file inside project')
        return f
    if a.command == 'seal':
        f = checked(a.map)
        j = json.loads(f.read_text())
        if not j:
            raise ValueError('Source map is empty')
        if out.exists():
            previous = json.loads(out.read_text())
            if previous.get('narrationArtifacts'):
                raise ValueError('Already narrated: do not rewrite history; retain old provenance and create a new project/version')
        result = {'schemaVersion':1,'lockedMap':{'file':str(f.relative_to(root)),'sha256':digest(f),'lockedAt':now},'narrationArtifacts':[]}
    else:
        result = json.loads(out.read_text()); f = checked(a.file)
        lock = result['lockedMap']
        if digest(checked(lock['file'])) != lock['sha256']:
            raise ValueError('Locked source map changed')
        created = datetime.fromtimestamp(f.stat().st_mtime, timezone.utc)
        if created < datetime.fromisoformat(lock['lockedAt']):
            raise ValueError('Narration file predates source map; regenerate after genuine source lock')
        entry={'file':str(f.relative_to(root)),'sha256':digest(f),'createdAt':created.isoformat(),'recordedAt':now}
        if any(x['file']==entry['file'] for x in result['narrationArtifacts']):
            raise ValueError('Narration already recorded; do not overwrite provenance')
        result['narrationArtifacts'].append(entry)
    out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({'status':'RECORDED','file':str(out)}))


if __name__ == '__main__':
    try: main()
    except (OSError, ValueError, KeyError) as e:
        print(json.dumps({'status':'BLOCKED','reason':str(e)}));sys.exit(2)
