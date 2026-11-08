#!/usr/bin/env python3
"""Owner metadata correction for run 20261107T213009Z (Freddie re-edit), 8 Nov 2026.

Owner: "Yes post asap". The independent review passed the real-cuts re-edit
(ffb1a905...) editorially and held it ONLY for two stale hash records:
  1. output/post-draft.json still bound videoSha256 to the held export aa443b93...
  2. qa/producer-gate-diagnostic.json was a stale gate for the held export.
Exactly as the reviewer asked: refresh the one videoSha256 field (no rerender,
no text change), move the stale diagnostic into history, then re-run the normal
independent review once. If it passes, post via post_when_ready.py after the
ordinary minimum gap.
"""
import importlib.util, json, os, shutil, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RID = '20261107T213009Z'
OLD, NEW = ('aa443b9329a834c6578ce329afab559365d0e975627e021d63f585c6544bbaa1',
            'ffb1a90574e0530524bb9c37b40b2d5f98df9c3bf24cd76319fe281e47d1d354')
NOT_BEFORE = '2026-11-08T04:53:00+00:00'  # Prince posted 03:06:46 UTC; minimum gap 105 min
spec = importlib.util.spec_from_file_location('fls_control_freddie_meta', ROOT / 'scripts/control.py')
C = importlib.util.module_from_spec(spec); spec.loader.exec_module(C)


def main():
    c = C.settings(); path = ROOT / 'runs' / RID / 'run.json'
    deadline = time.time() + 3 * 3600
    while True:
        with C.lock('producer') as acquired:
            if acquired:
                run = C.read(path); project = Path(run['projectPath'])
                assert run['status'] == 'BLOCKED' and str(run.get('failure', '')).startswith('Independent review held this reel:')
                assert not run.get('publishStartedAt') and not run.get('receipt')
                assert C.sha(project / 'output/reel.mp4') == NEW == C.read(project / 'delivery.json')['sha256']
                hist = project / 'qa/history/metadata-correction-20261108'; hist.mkdir(mode=0o700)
                draft = project / 'output/post-draft.json'; raw = draft.read_text()
                assert raw.count(OLD) == 1, 'Unexpected post-draft bindings'
                shutil.copy2(draft, hist / 'post-draft.json')
                draft.write_text(raw.replace(OLD, NEW))
                assert json.loads(draft.read_text())['videoSha256'] == NEW
                shutil.move(str(project / 'qa/producer-gate-diagnostic.json'), str(hist / 'producer-gate-diagnostic.json'))
                folder = ROOT / 'runs' / RID
                for name in ('reviewer-result.json', 'reviewer.log', 'reviewer-prompt.md'):
                    if (folder / name).exists(): shutil.copy2(folder / name, hist / name)
                if (project / 'qa/production-review.json').exists():
                    shutil.copy2(project / 'qa/production-review.json', hist / 'production-review.json')
                C.write(hist / 'correction.json', {'at': C.NOW().isoformat(), 'exactUserInstruction': 'Yes post asap',
                        'changes': ['output/post-draft.json videoSha256 ' + OLD + ' -> ' + NEW,
                                    'qa/producer-gate-diagnostic.json moved to history'],
                        'rerender': False, 'textChanged': False, 'reason': 'Reviewer-requested metadata-only correction'})
                run['ownerMetadataCorrection'] = {'at': C.NOW().isoformat(), 'history': str(hist), 'previousFailure': run.get('failure'),
                                                  'exactUserInstruction': 'Yes post asap'}
                run.update(status='REVIEWING', failure=None); C.put(run)
                print('reviewing', RID, flush=True)
                try:
                    C.review_project(run, c)
                except Exception as error:
                    run = C.read(path); run.update(status='BLOCKED', failure='Metadata-correction review: ' + C.failure_text(error, 1500)); C.put(run)
                    print('BLOCKED', run['failure'], flush=True); return 1
                run = C.read(path); run.update(status='READY', readyAt=C.NOW().isoformat()); C.put(run)
                print('READY', RID, flush=True)
                break
        if time.time() > deadline:
            print('gave up waiting for the producer lock', flush=True); return 1
        time.sleep(15)
    return subprocess.run([sys.executable, '-B', str(ROOT / 'scripts/post_when_ready.py'), RID, 'post', '4', NOT_BEFORE]).returncode


if __name__ == '__main__':
    sys.exit(main())
