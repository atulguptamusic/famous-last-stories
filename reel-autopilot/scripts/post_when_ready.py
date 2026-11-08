#!/usr/bin/env python3
"""Owner "post now" helper (7 Nov 2026): wait until ONE exact run is READY, then
register the owner's immediate-publication request for those exact artifacts and
call the canonical `control.py post-now`. All release gates still run inside the
coordinator; this only removes the wait for the next slot.

Usage: post_when_ready.py RUN_ID "exact owner instruction" [max_hours] [not_before_utc_iso]
"""
import hashlib, json, os, subprocess, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN_ID, INSTRUCTION = sys.argv[1], sys.argv[2]
MAX_HOURS = float(sys.argv[3]) if len(sys.argv) > 3 else 3.0
NOT_BEFORE = datetime.fromisoformat(sys.argv[4]) if len(sys.argv) > 4 else None
RUN = ROOT / 'runs' / RUN_ID / 'run.json'
LOG = ROOT / 'runs' / RUN_ID / 'post-when-ready.log'


def log(msg):
    line = f"{datetime.now(timezone.utc).isoformat()} {msg}"
    print(line, flush=True)
    with LOG.open('a') as f:
        f.write(line + '\n')


def sha(p):
    with Path(p).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def asset(project, value):
    p = Path(value)
    return p if p.is_absolute() else project / p


def main():
    deadline = time.time() + MAX_HOURS * 3600
    log(f'watching {RUN_ID}; posting not before {NOT_BEFORE}')
    while True:
        run = json.loads(RUN.read_text())
        status = run.get('status')
        ready = status == 'READY' and run.get('producerPhaseActive') is not True
        if ready and (NOT_BEFORE is None or datetime.now(timezone.utc) >= NOT_BEFORE):
            break
        if status in {'BLOCKED', 'PUBLISHED_VERIFIED', 'PUBLISHED_VERIFIED_WITH_REGIONAL_RESTRICTIONS', 'PUBLICATION_HELD'}:
            log(f'stopping: run status is {status}; nothing posted by this helper')
            return 1
        if time.time() > deadline:
            log('stopping: run did not become READY in time; ordinary slot publishing still applies')
            return 1
        time.sleep(30)

    while True:
        rc, out = post_once(run)
        # 8 Nov 2026: wait out the ordinary minimum gap instead of giving up.
        try:
            result = json.loads(out[out.index('{'):]) if '{' in out else {}
        except ValueError:
            result = {}
        if result.get('status') != 'WAITING_FOR_GAP' or not result.get('nextEligibleAt'):
            return rc
        eligible = datetime.fromisoformat(result['nextEligibleAt']) + timedelta(seconds=45)
        if eligible.timestamp() > deadline:
            log('stopping: minimum gap ends after this helper\'s deadline; ordinary slot publishing still applies')
            return rc
        log(f'waiting for the minimum gap until {eligible.isoformat()}')
        time.sleep(max(30, eligible.timestamp() - time.time()))
        run = json.loads(RUN.read_text())
        if run.get('status') != 'READY':
            log(f"stopping: run status is {run.get('status')} after waiting")
            return 1


def post_once(run):
    project = Path(run['projectPath'])
    d = json.loads((project / 'delivery.json').read_text())
    now = datetime.now(timezone.utc)
    req = {
        'schemaVersion': 1, 'authorized': True, 'publishNow': True,
        'runId': RUN_ID, 'projectPath': str(project),
        'userInstruction': INSTRUCTION,
        'requestedAt': now.isoformat(), 'expiresAt': (now + timedelta(hours=1)).isoformat(),
        'authorizationSha256': sha(ROOT / 'config/authorization.json'),
        'videoSha256': sha(asset(project, d['video'] if isinstance(d['video'], str) else d['video']['path'])),
        'coverSha256': sha(asset(project, d['cover'] if isinstance(d['cover'], str) else d['cover']['path'])),
        'deliverySha256': sha(project / 'delivery.json'),
        'postDraftSha256': sha(project / 'output/post-draft.json'),
        'overrideMinimumGapForThisRun': False,
        'scope': 'One exact reel the owner asked to post now instead of waiting for the next slot. Every quality, duplicate, route, daily-cap and spacing gate still applies.',
    }
    if (project / 'qa/production-review.json').exists() and run.get('independentReviewActivation'):
        req['independentReviewSha256'] = sha(project / 'qa/production-review.json')
    else:
        policy = ROOT / 'runs' / RUN_ID / 'release-policy.json'
        req['releaseGateSha256'] = sha(project / 'qa/autopilot-gate.json')
        req['runReleasePolicySha256'] = sha(policy)
    folder = ROOT / 'state/immediate-publication-requests'
    path = folder / f'{RUN_ID}.json'
    tmp = folder / f'.{RUN_ID}.tmp'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(req, f, indent=1)
        f.write('\n')
    os.replace(tmp, path)
    log(f'registered immediate request {path}; calling post-now')
    p = subprocess.run([sys.executable, '-B', str(ROOT / 'scripts/control.py'), 'post-now', '--run-id', RUN_ID,
                        '--immediate-request', str(path)], capture_output=True, text=True, timeout=3600)
    log(f'post-now exit {p.returncode}')
    log((p.stdout or '')[-4000:])
    if p.stderr:
        log('stderr: ' + p.stderr[-2000:])
    return p.returncode, p.stdout or ''


if __name__ == '__main__':
    sys.exit(main())
