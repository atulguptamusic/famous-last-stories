#!/usr/bin/env python3
"""Owner-requested re-edit of run 20261107T213009Z (Freddie / Montserrat Caballé), 7 Nov 2026.

Owner instruction: "Re-edit with real cuts". The genuine independent review held
the export only for pacing: one static interview take with ~12% alternating crops
instead of real cuts. The run's single repair allowance was consumed at 22:09 UTC
by a no-op repair caused by the US-proxy migration (stale in-memory check), not by
an editorial attempt; this restores exactly that one allowance with an audit
record, waits for the producer lock (one worker at a time), and runs the normal
bounded same-project repair + independent review. Then it posts via the owner's
post-now helper as soon as all gates pass. No new topic, no quality exception.
"""
import importlib.util, json, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RID = '20261107T213009Z'
spec = importlib.util.spec_from_file_location('fls_control_freddie_cuts', ROOT / 'scripts/control.py')
C = importlib.util.module_from_spec(spec); spec.loader.exec_module(C)

ISSUES = (
    "OWNER RE-EDIT REQUEST (7 Nov 2026, exact words: 'Re-edit with real cuts'). The independent review held this export "
    "ONLY for pacing; story, sources, captions, audio and metadata passed. Problem: the whole reel is one static 1985 "
    "David Wigg interview take, and the 'cuts' are ~12% alternating crops every 63 frames (opening view ~6.1 s, native "
    "view ~23 s against the 1.5 s / 2.2 s median / 2.8 s limits). The self-granted 'ordinaryNativeSpeechNotListeningWaiver' "
    "is not authorised; remove it. Fix: keep the verified story, narration and Freddie's native answer audio at 1x, but "
    "build the PICTURE from genuinely different matching views: other camera angles/wides/interviewer reaction shots from "
    "the same Wigg interview if they exist, plus source-tracked Freddie footage that directly matches what is being said "
    "(e.g. the official Barcelona/Montserrat Caballé performance or studio footage when the answer names her, Mr Bad Guy era "
    "footage), as motivated cutaways while his real voice continues. Each actual view change must be a real source cut. "
    "Apply W/FAMOUS_LAST_STORIES_EDIT_UPGRADE_20261107.md (strongest frame first, punchIn on 2-3 reaction shots, grade "
    "fls-warm). Then re-run the full producer QA on the fresh export. Prior reviewer result: "
    + str(ROOT / 'runs' / RID / 'reviewer-result.json'))


def main():
    c = C.settings()
    deadline = time.time() + 4 * 3600
    while True:
        with C.lock('producer') as acquired:
            if acquired:
                run = C.read(ROOT / 'runs' / RID / 'run.json')
                assert run['status'] == 'BLOCKED' and str(run.get('failure', '')).startswith('Recovery review:'), 'Unexpected Freddie state'
                assert run.get('repairAttempts') == 1 and str(run.get('repairReason', '')).startswith('Standing authorization changed'), 'Repair allowance was not the migration no-op'
                run['ownerRepairAllowanceRestoration'] = {
                    'at': C.NOW().isoformat(), 'restoredAttempts': 1,
                    'reason': 'The 22:09 UTC repair was a no-op forced by the US-proxy migration (stale in-memory check), not an editorial attempt.',
                    'exactUserInstruction': 'Re-edit with real cuts'}
                run.update(repairAttempts=0, repairReason=ISSUES, failure=ISSUES[:1500]); C.put(run)
                print('repairing', RID, flush=True)
                run = C._repair_existing_locked(RID, c)
                print('result', run['status'], str(run.get('failure', ''))[:500], flush=True)
                break
        if time.time() > deadline:
            print('gave up waiting for the producer lock', flush=True)
            return 1
        time.sleep(15)
    if run['status'] != 'READY':
        return 1
    return subprocess.run([sys.executable, '-B', str(ROOT / 'scripts/post_when_ready.py'), RID,
                           'Re-edit with real cuts (owner: post when ready, US proxy)', '1']).returncode


if __name__ == '__main__':
    sys.exit(main())
