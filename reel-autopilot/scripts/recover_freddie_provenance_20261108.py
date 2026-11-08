#!/usr/bin/env python3
"""Owner recovery for run 20261107T213009Z (Freddie), 8 Nov 2026. Owner: "Yes post asap".

The 06:44 UTC post-now passed the US route and full duplicate preflight, then the
generated publish.py stopped in attempt_authorization() BEFORE writing any
*-upload-attempt.json: "Conflicting independent review activation provenance".
Cause: the run's review activation records the pre-migration authorization hash;
the only change since is the exit IP (route_migration.accepts proves it). The
publisher now accepts that proven migration. No upload or API mutation occurred.
This archives all publish evidence, removes only the files the stopped attempt
added, and restores READY under the canonical read-only recovery record.
"""
import importlib.util, json, os, shutil, stat, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RID = '20261107T213009Z'
VIDEO_SHA = 'ffb1a90574e0530524bb9c37b40b2d5f98df9c3bf24cd76319fe281e47d1d354'
ADDED = {'facebook-error.json', 'facebook-run.log', 'facebook-enumeration-proof.json', 'facebook-inventory.json', 'preflight.json'}
spec = importlib.util.spec_from_file_location('fls_control_freddie_prov', ROOT / 'scripts/control.py')
C = importlib.util.module_from_spec(spec); spec.loader.exec_module(C)


def main():
    with C.lock('publisher') as acquired:
        assert acquired, 'Publisher is busy; try again in a minute'
        path = ROOT / 'runs' / RID / 'run.json'; run = C.read(path)
        project = Path(run['projectPath']); pub = project / 'publish'
        assert run['status'] == 'PUBLICATION_HELD' and run['videoSha256'] == VIDEO_SHA and str(run.get('failure', '')).startswith('facebook failed;')
        assert not run.get('receipt') and len(run.get('preflightRecoveryHistory', [])) == 1
        names = {p.name for p in pub.iterdir()}
        assert not any('attempt' in n or n.startswith('youtube-run') or n.startswith('youtube-result') for n in names), 'Upload attempt evidence exists'
        assert ADDED <= names
        err = C.read(pub / 'facebook-error.json')
        assert err.get('type') == 'AssertionError' and err.get('message') == 'Conflicting independent review activation provenance'
        log = [json.loads(l) for l in (pub / 'facebook-run.log').read_text().splitlines() if l.strip()]
        assert len(log) == 2 and log[0]['exit_check']['country'] == 'US' and log[1] == {'error': 'AssertionError', 'message': err['message']}
        stories = ROOT / 'runs' / RID / 'facebook-stories'
        assert not stories.exists() or not any(stories.iterdir())
        ledger = C.publications(); entries = [x for x in ledger if x.get('id') == RID]
        assert len(entries) == 1 and entries[0]['status'] == 'PUBLICATION_HELD' and entries[0]['sha256'] == VIDEO_SHA
        assert C.sha(project / 'output/reel.mp4') == VIDEO_SHA
        gate = C.module('fls_freddie_prov_validation', ROOT / 'production/validate.py').validate(project, ROOT / 'config/authorization.json', C.WORK)
        assert gate['status'] == 'READY_TO_PUBLISH', json.dumps(gate.get('blockedReasons'))[:1200]

        stamp = C.NOW().strftime('%Y%m%dT%H%M%S.%fZ'); at = C.NOW().isoformat()
        archive = ROOT / 'runs' / RID / ('preflight-recovery-evidence-' + stamp); archive.mkdir(mode=0o700)
        preparation, preserved = {}, {}
        for item in sorted(pub.iterdir()):
            assert stat.S_ISREG(item.lstat().st_mode) and not item.is_symlink()
            preparation[item.name] = C.sha(item); dest = archive / item.name
            shutil.copy2(item, dest); os.chmod(dest, 0o600); assert C.sha(dest) == preparation[item.name]
            preserved[str(dest)] = preparation[item.name]
        for name in ADDED: (pub / name).unlink()
        report = ROOT / 'runs' / RID / ('preupload-recovery-' + stamp + '.json')
        audit = {'status': 'READ_ONLY_PREFLIGHT_ABORTED_VERIFIED', 'runId': RID, 'at': at, 'runSha256': C.sha(path),
                 'projectPath': str(project), 'originalSlot': run.get('slot'), 'originalPublishStartedAt': run['publishStartedAt'],
                 'originalFailure': run.get('failure'), 'originalLedger': dict(entries[0]), 'currentGate': gate, 'videoSha256': VIDEO_SHA,
                 'publicationDirectoryEmpty': False, 'networkActions': 0, 'apiMutationAttempts': 0, 'previousNetworkReadActions': True,
                 'originalPreparationSha256': preparation, 'preservedPreparationSha256': preserved,
                 'recoveryKind': 'facebook_inventory_read_only',
                 'failureKind': 'pre_attempt_review_provenance_after_route_migration',
                 'removedAttemptFiles': sorted(ADDED), 'earlierPreflightRecovery': run['preflightRecoveryHistory'][0],
                 'exactUserInstruction': 'Yes post asap', 'newUploadAuthorizedByRecovery': False,
                 'nextAction': 'Canonical publisher only; fresh complete US account and duplicate inventory preflight required'}
        C.write(report, audit); os.chmod(report, 0o600)
        attempt = {'slot': run.get('slot'), 'publishStartedAt': run['publishStartedAt'], 'status': audit['status'],
                   'auditPath': str(report), 'auditSha256': C.sha(report), 'recoveredAt': at}
        run['earlierPreflightRecoveryHistory'] = run['preflightRecoveryHistory']
        run['preflightRecoveryHistory'] = [attempt]
        run.update(status='READY', readyAt=at)
        for key in ('slot', 'publishStartedAt', 'failure', 'finishedAt'): run.pop(key, None)
        C.put(run)
        entries[0]['earlierPreflightRecovery'] = entries[0].get('preflightRecovery')
        entries[0].update(status=audit['status'], preflightRecovery=attempt)
        C.write(ROOT / 'state/publications.json', ledger)
        print('READY', RID, flush=True)


if __name__ == '__main__':
    main()
