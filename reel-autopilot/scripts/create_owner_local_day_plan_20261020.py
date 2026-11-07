"""Register the reviewed one-day owner timing authority; never start work."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import sys

ROOT = Path(__file__).resolve().parents[1]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    sys.modules[name] = value
    spec.loader.exec_module(value)
    return value


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--instruction', required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    helper = module('owner_day_registration_policy', ROOT / 'scripts/owner_local_day_release_v1.py')
    assert args.instruction == helper.INSTRUCTION, 'Original owner quote is required'
    control = module('owner_day_registration_control', ROOT / 'scripts/control.py')
    now = datetime.now(timezone.utc)
    assert now.astimezone(helper.ZoneInfo(helper.TZ)).date().isoformat() == helper.DATE, 'Owner day has ended or not started'
    c = control.assert_enabled()
    assert c['minimumGapMinutes'] == 105 and c['targetDailyReels'] == 6
    path = ROOT / helper.PLAN_RELATIVE
    assert not path.exists() and not path.is_symlink(), 'One-day authority is already registered; never replace or renew it'
    records, ledger = control.runs(), control.publications()
    local_ids, _ = helper._accounting(now, ledger, records)
    baseline = [run for run in records if run['id'] == '20261019T161506Z']
    assert len(baseline) == 1 and baseline[0]['status'].startswith('PUBLISHED_VERIFIED') and baseline[0].get('receipt', {}).get('facebook') and baseline[0].get('receipt', {}).get('youtube') and baseline[0]['id'] in local_ids, 'Measured Prince baseline is not verified today'
    assert len(local_ids) < 6, 'Owner local-day target already reserved'
    auth_path = ROOT / 'config/authorization.json'
    route = ROOT / 'state/normal-route-policy/activation.json'
    review = ROOT / 'state/review-policy-activations/independent-20261012.json'
    value = {'schemaVersion': 1, 'kind': 'owner_local_day_release_plan',
             'id': 'owner-six-20261020', 'authorized': True, 'authorizedBy': helper.OWNER,
             'exactUserInstruction': args.instruction, 'requestedAt': now.isoformat(),
             'expiresAt': '2026-10-20T18:30:00+00:00', 'timezone': helper.TZ,
             'localDate': helper.DATE, 'maximumDailyReels': 6,
             'minimumGapMinutes': 105, 'eligibleExistingRunIds': ['20261019T195643Z'],
             'baselineVerifiedRunIds': ['20261019T161506Z'],
             'authorizationSha256': control.sha(auth_path),
             'normalRoutePolicy': {'path': str(route), 'sha256': control.sha(route)},
             'independentReviewActivation': {'path': str(review), 'sha256': control.sha(review)},
             'helperSha256': control.sha(ROOT / 'scripts/owner_local_day_release_v1.py'),
             'status': 'ACTIVE'}
    if not args.apply:
        print(json.dumps({'status': 'PREVIEW_ONLY', 'path': str(path), 'plan': value,
                          'networkActions': 0, 'newWorkers': 0}, indent=2))
        return
    with control.lock('publisher') as acquired:
        assert acquired, 'Existing publisher owns its lock; retry registration when idle'
        # Recheck the unchanged data while owning the single publisher lock.
        current_ids, _ = helper._accounting(now, control.publications(), control.runs())
        assert current_ids == local_ids, 'Publication accounting changed before registration'
        path.parent.mkdir(mode=0o700, exist_ok=True)
        info = path.parent.lstat()
        assert path.parent == path.parent.resolve() and stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700, 'Owner-day authority directory is not private'
        raw = (json.dumps(value, indent=2) + '\n').encode()
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'wb') as target:
            os.fchmod(target.fileno(), 0o600)
            target.write(raw)
            target.flush()
            os.fsync(target.fileno())
        directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        decision = helper.select(control, c, control.runs(), control.publications(), datetime.now(timezone.utc))
        print(json.dumps({'status': 'REGISTERED', 'path': str(path),
                          'sha256': hashlib.sha256(raw).hexdigest(), 'decision': decision,
                          'networkActions': 0, 'newWorkers': 0}, indent=2))


if __name__ == '__main__':
    main()
