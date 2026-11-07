#!/usr/bin/env python3
"""One-time owner recovery for run 20261107T213009Z (Freddie / Montserrat Caballé), 7 Nov 2026.

The producer finished a READY_FOR_REVIEW export, but the coordinator process that
had been running since 21:30 UTC still held the pre-migration review check in
memory and blocked the run with "Standing authorization changed after review
activation" (the owner-requested US-proxy exit-IP migration). The export, QA and
repair result are unchanged. This re-runs ONLY the normal independent review of
the exact same export with the current code, then hands the reel to the owner's
4:30 IST post-now helper. No production, new topic or quality exception.
"""
import importlib.util, json, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RID = '20261107T213009Z'
EXPECTED_SHA = 'aa443b9329a834c6578ce329afab559365d0e975627e021d63f585c6544bbaa1'
BLOCK_REASON = 'Standing authorization changed after review activation'

spec = importlib.util.spec_from_file_location('fls_control_recovery', ROOT / 'scripts/control.py')
C = importlib.util.module_from_spec(spec); spec.loader.exec_module(C)


def main():
    c = C.settings()
    path = ROOT / 'runs' / RID / 'run.json'
    run = C.read(path)
    assert run['status'] == 'BLOCKED' and run.get('failure') == BLOCK_REASON, 'Run is not in the expected migration-blocked state'
    assert run.get('videoSha256') == EXPECTED_SHA, 'Run export changed'
    project = Path(run['projectPath'])
    assert C.sha(project / 'output/reel.mp4') == EXPECTED_SHA, 'Export bytes changed'
    d = C.read(project / 'delivery.json')
    assert d.get('status') == 'READY_FOR_REVIEW' and d.get('sha256') == EXPECTED_SHA, 'Delivery differs'
    assert not run.get('publishStartedAt') and not run.get('receipt'), 'Publication already started'
    assert not any(x.get('id') == RID for x in C.publications()), 'Ledger already reserves this run'
    assert C.REVIEW_ACTIVATION.validate_run(C.ROOT, c, run, C.NOW()), 'Review lock still fails with current code'
    run['ownerRouteMigrationReviewRecovery'] = {
        'at': C.NOW().isoformat(), 'previousFailure': BLOCK_REASON,
        'exactUserInstruction': 'use US proxy for everything even freddie / Force Freddie on US',
        'scope': 'Re-run the normal independent review of the unchanged export once; no production or quality exception.'}
    run.update(status='REVIEWING', failure=None); C.put(run)
    print('reviewing', RID, flush=True)
    try:
        C.review_project(run, c)
    except Exception as error:
        run = C.read(path)
        run.update(status='BLOCKED', failure='Recovery review: ' + C.failure_text(error, 1500)); C.put(run)
        print('BLOCKED', run['failure'], flush=True)
        return 1
    run = C.read(path)
    run.update(status='READY', readyAt=C.NOW().isoformat()); C.put(run)
    print('READY', RID, flush=True)
    return subprocess.run([sys.executable, '-B', str(ROOT / 'scripts/post_when_ready.py'), RID,
                           'release at 4:30 cool / use US proxy for everything even freddie', '2',
                           '2026-11-07T23:00:00+00:00']).returncode


if __name__ == '__main__':
    sys.exit(main())
