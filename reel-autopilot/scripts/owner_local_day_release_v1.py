"""Read-only timing selection for one owner's 20 October local-day request.

Called only by the existing coordinator while holding its publisher lock. This
module neither changes a request nor starts production, a scheduler or an API.
The canonical publisher still owns every review, route, account, duplicate,
reservation, upload and Stories gate. Historical timing helpers remain intact.
"""
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import re
import stat
from zoneinfo import ZoneInfo

INSTRUCTION = 'post 6 reels today man make pro reels viral start and then post'
OWNER = 'User in Codex thread 01a08a03-13bf-79f3-bcc8-3b311d3759f4'
DATE = '2026-10-20'
TZ = 'Asia/Kolkata'
PLAN_RELATIVE = 'state/owner-local-day-release-plans/2026-10-20.json'
FIELDS = {'schemaVersion', 'kind', 'id', 'authorized', 'authorizedBy',
          'exactUserInstruction', 'requestedAt', 'expiresAt', 'timezone',
          'localDate', 'maximumDailyReels', 'minimumGapMinutes',
          'eligibleExistingRunIds', 'baselineVerifiedRunIds',
          'authorizationSha256', 'normalRoutePolicy',
          'independentReviewActivation', 'helperSha256', 'status'}


def _time(value):
    assert isinstance(value, str), 'Local-day timestamp is missing'
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    assert parsed.tzinfo is not None, 'Local-day timestamp is not timezone aware'
    return parsed


def _private(control, path, parent, label):
    raw = control._owned_request_bytes(path, parent, 32768, label)
    info = Path(path).lstat()
    assert stat.S_IMODE(info.st_mode) == 0o600, label + ' is not private'
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def _binding(control, value, expected_path, label):
    assert isinstance(value, dict) and set(value) == {'path', 'sha256'}, label + ' binding is invalid'
    assert value['path'] == str(expected_path) and re.fullmatch(r'[a-f0-9]{64}', value['sha256']), label + ' path/hash is invalid'
    raw = control._owned_request_bytes(expected_path, Path(control.ROOT) / 'state', 32768, label)
    assert hashlib.sha256(raw).hexdigest() == value['sha256'], label + ' changed'


def load(control, c, now):
    """Return an active frozen plan or None. A malformed plan fails closed."""
    root = Path(control.ROOT)
    path = root / PLAN_RELATIVE
    if not path.exists() and not path.is_symlink():
        return None
    plan, digest = _private(control, path, path.parent, 'Owner local-day release plan')
    assert isinstance(plan, dict) and set(plan) == FIELDS, 'Local-day plan scope is invalid'
    assert type(plan['schemaVersion']) is int and plan['schemaVersion'] == 1 and plan['kind'] == 'owner_local_day_release_plan', 'Local-day plan schema is invalid'
    assert plan['id'] == 'owner-six-20261020' and plan['authorized'] is True and plan['authorizedBy'] == OWNER and plan['exactUserInstruction'] == INSTRUCTION and plan['status'] == 'ACTIVE', 'Local-day owner authority is invalid'
    assert plan['timezone'] == TZ and plan['localDate'] == DATE, 'Local-day scope differs from the owner day'
    requested, expires = _time(plan['requestedAt']), _time(plan['expiresAt'])
    end = datetime(2026, 10, 21, tzinfo=ZoneInfo(TZ))
    assert now.tzinfo is not None and requested <= now and requested.astimezone(ZoneInfo(TZ)).date().isoformat() == DATE and expires == end, 'Local-day plan time scope is invalid'
    assert type(plan['maximumDailyReels']) is int and plan['maximumDailyReels'] == 6 and type(plan['minimumGapMinutes']) is int and plan['minimumGapMinutes'] == 105, 'Local-day plan cannot raise count or lower spacing'
    if now >= expires:
        return None
    helper_path = root / 'scripts/owner_local_day_release_v1.py'
    helper_raw = control._owned_request_bytes(helper_path, root / 'scripts', 32768, 'Local-day timing helper')
    assert hashlib.sha256(helper_raw).hexdigest() == plan['helperSha256'] == hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'Local-day timing helper changed'
    assert c.get('enabled') is True and c.get('targetDailyReels') == 6 and c.get('minimumGapMinutes') == 105, 'Ordinary publication policy changed'
    auth_path = root / 'config/authorization.json'
    auth, auth_sha = _private(control, auth_path, auth_path.parent, 'Standing authorization')
    assert plan['authorizationSha256'] == auth_sha and auth.get('authorized') is True and auth.get('autonomousPublishing') is True and auth.get('authorizedBy') == OWNER and auth.get('targetDailyReels') == auth.get('maximumDailyReels') == 6 and auth.get('facebookSchedulingAllowed') is False, 'Standing local-day authority changed'
    _binding(control, plan['normalRoutePolicy'], root / 'state/normal-route-policy/activation.json', 'Normal route policy')
    _binding(control, plan['independentReviewActivation'], root / 'state/review-policy-activations/independent-20261012.json', 'Independent review activation')
    assert plan['eligibleExistingRunIds'] == ['20261019T195643Z'] and plan['baselineVerifiedRunIds'] == ['20261019T161506Z'], 'Existing-run scope changed'
    return {'plan': plan, 'path': str(path), 'sha256': digest}


def _accounting(now, ledger, records):
    """Count every reservation, including accepted/partial/ambiguous uploads."""
    assert isinstance(ledger, list) and isinstance(records, list), 'Publication accounting is unavailable'
    unique, local_ids = {}, set()
    for entry in ledger:
        assert isinstance(entry, dict) and isinstance(entry.get('id'), str) and entry['id'] not in unique, 'Publication ledger IDs are invalid or duplicated'
        at = _time(entry.get('at'))
        assert at <= now, 'Publication ledger time is in the future'
        unique[entry['id']] = at
        if at.astimezone(ZoneInfo(TZ)).date().isoformat() == DATE:
            local_ids.add(entry['id'])
    record_ids = set()
    for run in records:
        rid = run.get('id')
        assert isinstance(rid, str) and rid not in record_ids, 'Run IDs are invalid or duplicated'
        record_ids.add(rid)
        if run.get('publishStartedAt'):
            started = _time(run['publishStartedAt'])
            assert started <= now, 'Publication reservation is in the future'
            # Completion and reservation can straddle midnight. Count the ID
            # once if either timestamp touches the owner day, and retain the
            # later timestamp for the normal minimum-gap calculation.
            unique[rid] = max(started, unique.get(rid, started))
            if started.astimezone(ZoneInfo(TZ)).date().isoformat() == DATE:
                local_ids.add(rid)
    return sorted(local_ids), max(unique.values()) if unique else None


def select(control, c, records, ledger, now=None):
    """Return timing intent, never release approval or a durable reservation.

    None means absent/expired: use unchanged ordinary NY slots. ACTIVE decisions
    retain the IST six-attempt ceiling as well as the existing NY ceiling. The
    caller must return WAITING/DAILY_LIMIT without falling through to NY slots.
    Only ELIGIBLE chooses a run and a new logical VPS publication slot.
    """
    now = now or control.NOW()
    bound = load(control, c, now)
    if bound is None:
        return None
    plan = bound['plan']
    local_ids, latest = _accounting(now, ledger, records)
    baseline = {run['id']: run for run in records if run.get('id') in plan['baselineVerifiedRunIds']}
    for rid in plan['baselineVerifiedRunIds']:
        run = baseline.get(rid, {})
        receipt = run.get('receipt', {})
        assert run.get('status', '').startswith('PUBLISHED_VERIFIED') and rid in local_ids and receipt.get('status', '').startswith('PUBLISHED_VERIFIED') and receipt.get('facebook') and receipt.get('youtube'), 'Measured baseline release is not verified'
    common = {'planPath': bound['path'], 'planSha256': bound['sha256'],
              'helperPath': str(Path(control.ROOT) / 'scripts/owner_local_day_release_v1.py'),
              'helperSha256': plan['helperSha256'],
              'localDate': DATE, 'timezone': TZ, 'countedReservationRunIds': local_ids,
              'maximumDailyReels': 6, 'minimumGapMinutes': 105,
              'newWorkers': 0, 'networkActions': 0}
    if len(local_ids) >= 6:
        return dict(common, status='OWNER_LOCAL_DAY_LIMIT')
    # Existing NY daily cap is an additional limit, never reinterpreted as IST.
    ny_day = now.astimezone(ZoneInfo(c['timezone'])).date().isoformat()
    ny_count = sum(_time(entry['at']).astimezone(ZoneInfo(c['timezone'])).date().isoformat() == ny_day for entry in ledger)
    if ny_count >= c['targetDailyReels']:
        return dict(common, status='DAILY_LIMIT')
    if latest and now < latest + timedelta(minutes=105):
        return dict(common, status='WAITING_FOR_GAP', nextEligibleAt=(latest + timedelta(minutes=105)).isoformat())
    eligible = []
    for run in records:
        if run.get('status') != 'READY' or run.get('producerPhaseActive') is True or any(run.get(key) for key in ('publishStartedAt', 'receipt', 'ownerPublication', 'immediateSpacingOverride')):
            continue
        if run.get('normalRoutePolicy') != plan['normalRoutePolicy']:
            continue
        created = _time(run.get('createdAt'))
        assert created <= now, 'READY run creation is in the future'
        if run['id'] not in plan['eligibleExistingRunIds'] and created < _time(plan['requestedAt']):
            continue
        activation = run.get('independentReviewActivation', {})
        if {key: activation.get(key) for key in ('path', 'sha256')} != plan['independentReviewActivation'] or activation.get('mode') != 'independent' or run.get('releaseReviewPolicy'):
            continue
        eligible.append(run)
    if not eligible:
        return dict(common, status='WAITING_FOR_READY')
    run = sorted(eligible, key=lambda item: (_time(item['createdAt']), item['id']))[0]
    return dict(common, status='ELIGIBLE', runId=run['id'],
                slot=DATE + 'Towner-IST-' + str(len(local_ids) + 1),
                ownerInstruction=INSTRUCTION, qualityExceptionUsed=False,
                overrideMinimumGapForThisRun=False, selectedAt=now.isoformat())


def before_reservation(control, c, records, ledger, decision):
    """Recheck under the same publisher lock immediately before put(run)."""
    fresh = select(control, c, records, ledger)
    assert isinstance(fresh, dict) and fresh.get('status') == 'ELIGIBLE', 'Owner local-day release is no longer eligible'
    assert {key: value for key, value in fresh.items() if key != 'selectedAt'} == {key: value for key, value in decision.items() if key != 'selectedAt'}, 'Owner local-day selection changed before reservation'
    return fresh


def validate_reserved(control, c, run):
    """Bind the consumed timing decision to publisher gate-inputs, once.

    The current run is already durably reserved and counts toward the limit.
    Exclude it only when checking the prior gap, never from the total count.
    """
    decision = run.get('ownerLocalDayReleasePlan')
    assert isinstance(decision, dict) and decision.get('status') == 'ELIGIBLE', 'Reserved owner local-day timing is missing'
    now = control.NOW()
    bound = load(control, c, now)
    assert bound and decision.get('planPath') == bound['path'] and decision.get('planSha256') == bound['sha256'], 'Reserved owner local-day plan changed or expired'
    plan, rid = bound['plan'], run['id']
    expected_helper = str(Path(control.ROOT) / 'scripts/owner_local_day_release_v1.py')
    assert decision.get('helperPath') == expected_helper and decision.get('helperSha256') == plan['helperSha256'], 'Reserved owner local-day helper changed'
    assert run.get('status') == 'PUBLISHING' and decision.get('runId') == rid and run.get('slot') == decision.get('slot') and run.get('normalRoutePolicy') == plan['normalRoutePolicy'], 'Reserved owner local-day run changed'
    assert decision.get('ownerInstruction') == INSTRUCTION and decision.get('overrideMinimumGapForThisRun') is False and decision.get('qualityExceptionUsed') is False and not run.get('ownerPublication') and not run.get('immediatePublicationRequest') and not run.get('immediateSpacingOverride'), 'Reserved owner local-day scope changed'
    assert decision.get('localDate') == DATE and decision.get('timezone') == TZ and decision.get('maximumDailyReels') == 6 and decision.get('minimumGapMinutes') == 105 and decision.get('newWorkers') == decision.get('networkActions') == 0, 'Reserved owner local-day limits changed'
    selected, started = _time(decision.get('selectedAt')), _time(run.get('publishStartedAt'))
    assert _time(plan['requestedAt']) <= selected <= started <= now < _time(plan['expiresAt']), 'Reserved owner local-day time changed'
    ledger, records = control.publications(), control.runs()
    local_ids, _ = _accounting(now, ledger, records)
    old_ids = decision.get('countedReservationRunIds')
    assert isinstance(old_ids, list) and len(old_ids) == len(set(old_ids)) and rid not in old_ids and sorted(old_ids + [rid]) == local_ids and len(local_ids) <= 6, 'Reserved owner local-day quota changed'
    assert decision['slot'] == DATE + 'Towner-IST-' + str(len(old_ids) + 1), 'Reserved owner local-day slot changed'
    prior_ledger = [entry for entry in ledger if entry.get('id') != rid]
    prior_records = [record for record in records if record.get('id') != rid]
    _, latest = _accounting(now, prior_ledger, prior_records)
    assert latest is None or started >= latest + timedelta(minutes=105), 'Reserved owner local-day gap changed'
    ny_day = started.astimezone(ZoneInfo(c['timezone'])).date().isoformat()
    assert sum(_time(entry['at']).astimezone(ZoneInfo(c['timezone'])).date().isoformat() == ny_day for entry in ledger) <= 6, 'Reserved NY quota changed'
    matching = [entry for entry in ledger if entry.get('id') == rid]
    assert len(matching) == 1 and matching[0].get('status') == 'PUBLISHING' and matching[0].get('slot') == run['slot'] and matching[0].get('at') == run['publishStartedAt'], 'Reserved owner local-day ledger is missing or changed'
    return {'binding': dict(decision), 'evidenceSha256': {bound['path']: bound['sha256'], expected_helper: plan['helperSha256']}}
