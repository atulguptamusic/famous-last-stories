#!/usr/bin/env python3
"""Generic form of the 8 Nov 2026 Prince recovery: usage RUN_ID VIDEO_SHA256 [--post]. Owner: "Post" / "Yes post asap".

The 00:00 UTC slot reached the US proxy (45.56.143.125, US) and then stopped in
the read-only preflight: the producer saved the complete Facebook inventory as
research/inventory-facebook.json, but the publisher reads
research/facebook-inventory.json. No upload or API mutation happened. This is
the same failure as run 20261106T153929Z, which was recovered the same way.

The script verifies the stopped state, copies the identical inventory to the
expected name, preserves the preparation evidence, and records the same
READ_ONLY_PREFLIGHT_ABORTED_VERIFIED audit that the canonical publisher checks.
It does not upload anything. Publication then goes through post_when_ready.py.
"""
import importlib.util, json, os, shutil, stat, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RID, VIDEO_SHA = sys.argv[1], sys.argv[2]
spec = importlib.util.spec_from_file_location('fls_control_prince_inventory', ROOT / 'scripts/control.py')
C = importlib.util.module_from_spec(spec); spec.loader.exec_module(C)

EXPECTED = {'cover-selection.json', 'gate-inputs.json', 'preflight-run.log', 'facebook-description.txt',
            'facebook-upload.json', 'authorization.json', 'youtube-inventory.json', 'facebook-batch.json',
            'youtube-upload.json', 'preflight-error.json'}


def recover():
    with C.lock('publisher') as acquired:
        assert acquired, 'Publisher is busy; try again in a minute'
        path = ROOT / 'runs' / RID / 'run.json'; run = C.read(path)
        project = Path(run['projectPath']); publish_dir = project / 'publish'
        assert run.get('status') == 'PUBLICATION_HELD' and run.get('videoSha256') == VIDEO_SHA
        assert str(run.get('failure', '')).startswith('preflight failed;') and run.get('publishStartedAt')
        assert not run.get('receipt') and not run.get('preflightRecoveryHistory') and not run.get('archive')
        assert {p.name for p in publish_dir.iterdir()} == EXPECTED, 'Unexpected publication evidence; do not retry'
        error = C.read(publish_dir / 'preflight-error.json')
        missing = project / 'research/facebook-inventory.json'
        assert error.get('type') == 'FileNotFoundError' and error.get('message') == f"[Errno 2] No such file or directory: '{missing}'"
        assert error.get('new_upload_retry_allowed') is False
        log = [json.loads(l) for l in (publish_dir / 'preflight-run.log').read_text().splitlines() if l.strip()]
        assert len(log) == 2 and log[1] == {'error': error['type'], 'message': error['message']}
        route = log[0]['exit_check']
        assert route.get('country') == 'US' and route.get('expected_ip_matched') is True
        stories = ROOT / 'runs' / RID / 'facebook-stories'
        assert not stories.exists() or not any(stories.iterdir()), 'Story evidence exists'
        ledger = C.publications(); entries = [x for x in ledger if x.get('id') == RID or x.get('projectPath') == str(project)]
        assert len(entries) == 1 and entries[0].get('sha256') == VIDEO_SHA and entries[0].get('status') == 'PUBLICATION_HELD'
        assert C.sha(project / 'output/reel.mp4') == VIDEO_SHA, 'Export changed'

        source = project / 'research/inventory-facebook.json'; inv = C.read(source)
        approval = C.read(publish_dir / 'authorization.json')
        assert inv.get('complete') is True and str(inv.get('pageId')) == str(approval.get('facebookPageId')) and inv.get('rows')
        if not missing.exists():
            shutil.copy2(source, missing); os.chmod(missing, 0o664)
        assert C.sha(missing) == C.sha(source)

        validator = C.module('fls_prince_inventory_validation', ROOT / 'production/validate.py')
        mode = (run.get('releaseReviewPolicy') or {}).get('mode')
        gate = validator.validate(project, ROOT / 'config/authorization.json', C.WORK, review_mode='producer_objective') if mode == 'producer_objective' else validator.validate(project, ROOT / 'config/authorization.json', C.WORK)
        assert gate['status'] == 'READY_TO_PUBLISH', 'Current release gate: ' + json.dumps(gate.get('blockedReasons'))[:1200]

        stamp = C.NOW().strftime('%Y%m%dT%H%M%S.%fZ'); at = C.NOW().isoformat()
        archive = ROOT / 'runs' / RID / ('preflight-recovery-evidence-' + stamp); archive.mkdir(mode=0o700)
        preparation, preserved = {}, {}
        for item in sorted(publish_dir.iterdir()):
            info = item.lstat(); assert stat.S_ISREG(info.st_mode) and not item.is_symlink()
            preparation[item.name] = C.sha(item)
            dest = archive / item.name; shutil.copy2(item, dest); os.chmod(dest, 0o600)
            assert C.sha(dest) == preparation[item.name]; preserved[str(dest)] = preparation[item.name]
        report = ROOT / 'runs' / RID / ('preupload-recovery-' + stamp + '.json')
        audit = {'status': 'READ_ONLY_PREFLIGHT_ABORTED_VERIFIED', 'runId': RID, 'at': at, 'runSha256': C.sha(path),
                 'projectPath': str(project), 'originalSlot': run.get('slot'), 'originalPublishStartedAt': run['publishStartedAt'],
                 'originalFailure': run.get('failure'), 'originalLedger': entries[0], 'currentGate': gate,
                 'videoSha256': VIDEO_SHA, 'publicationDirectoryEmpty': False, 'networkActions': 0, 'apiMutationAttempts': 0,
                 'previousNetworkReadActions': True, 'originalPreparationSha256': preparation,
                 'preservedPreparationSha256': preserved, 'recoveryKind': 'facebook_inventory_read_only',
                 'baselineFix': {'copiedFrom': str(source), 'copiedTo': str(missing), 'sha256': C.sha(missing),
                                 'precedentRun': '20261106T153929Z'},
                 'exactUserInstruction': 'Yes post asap', 'newUploadAuthorizedByRecovery': False,
                 'nextAction': 'Canonical publisher only; fresh complete US account and duplicate inventory preflight required'}
        C.write(report, audit); os.chmod(report, 0o600)
        attempt = {'slot': run.get('slot'), 'publishStartedAt': run['publishStartedAt'], 'status': audit['status'],
                   'auditPath': str(report), 'auditSha256': C.sha(report), 'recoveredAt': at}
        run.update(status='READY', readyAt=at); run['preflightRecoveryHistory'] = [attempt]
        for key in ('slot', 'publishStartedAt', 'failure', 'finishedAt'): run.pop(key, None)
        C.put(run)
        entries[0].update(status=audit['status'], preflightRecovery=attempt)
        C.write(ROOT / 'state/publications.json', ledger)
        print('READY', RID, flush=True)


if __name__ == '__main__':
    recover()
    if '--post' in sys.argv:
        sys.exit(subprocess.run([sys.executable, '-B', str(ROOT / 'scripts/post_when_ready.py'), RID, 'post', '1']).returncode)
