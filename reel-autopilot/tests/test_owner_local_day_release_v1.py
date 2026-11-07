import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import tempfile
import types
import unittest

SOURCE = Path(__file__).resolve().parents[1] / 'scripts/owner_local_day_release_v1.py'
spec = importlib.util.spec_from_file_location('owner_local_day_release_v1_test', SOURCE)
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)


class LocalDayReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.now = datetime(2026, 10, 20, 8, 15, tzinfo=timezone.utc)
        self.control = types.SimpleNamespace(ROOT=self.root, NOW=lambda: self.now,
                                             _owned_request_bytes=self.owned)
        self.c = {'enabled': True, 'timezone': 'America/New_York',
                  'targetDailyReels': 6, 'minimumGapMinutes': 105}
        auth = {'authorized': True, 'autonomousPublishing': True,
                'authorizedBy': M.OWNER, 'targetDailyReels': 6,
                'maximumDailyReels': 6, 'facebookSchedulingAllowed': False}
        auth_sha = self.save(self.root / 'config/authorization.json', auth)
        route_path = self.root / 'state/normal-route-policy/activation.json'
        route = {'path': str(route_path), 'sha256': self.save(route_path, {'authorized': True})}
        review_path = self.root / 'state/review-policy-activations/independent-20261012.json'
        review = {'path': str(review_path), 'sha256': self.save(review_path, {'mode': 'independent'})}
        helper_path = self.root / 'scripts/owner_local_day_release_v1.py'
        helper_path.parent.mkdir(mode=0o700)
        helper_path.write_bytes(SOURCE.read_bytes())
        helper_path.chmod(0o600)
        self.plan = {'schemaVersion': 1, 'kind': 'owner_local_day_release_plan',
                     'id': 'owner-six-20261020', 'authorized': True,
                     'authorizedBy': M.OWNER, 'exactUserInstruction': M.INSTRUCTION,
                     'requestedAt': '2026-10-20T07:07:00+00:00',
                     'expiresAt': '2026-10-20T18:30:00+00:00',
                     'timezone': M.TZ, 'localDate': M.DATE,
                     'maximumDailyReels': 6, 'minimumGapMinutes': 105,
                     'eligibleExistingRunIds': ['20261019T195643Z'],
                     'baselineVerifiedRunIds': ['20261019T161506Z'],
                     'authorizationSha256': auth_sha, 'normalRoutePolicy': route,
                     'independentReviewActivation': review,
                     'helperSha256': hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
                     'status': 'ACTIVE'}
        self.plan_path = self.root / M.PLAN_RELATIVE
        self.save_plan()
        self.baseline = {'id': '20261019T161506Z', 'status': 'PUBLISHED_VERIFIED',
                         'publishStartedAt': '2026-10-19T19:43:31+00:00',
                         'receipt': {'status': 'PUBLISHED_VERIFIED',
                                     'facebook': 'https://www.facebook.com/reel/1/',
                                     'youtube': 'https://www.youtube.com/shorts/1'}}
        self.ready = {'id': '20261020T071500Z', 'status': 'READY',
                      'createdAt': '2026-10-20T07:15:00+00:00',
                      'producerPhaseActive': False, 'normalRoutePolicy': route,
                      'independentReviewActivation': dict(review, mode='independent')}
        self.records = [self.baseline, self.ready]
        self.ledger = [{'id': self.baseline['id'], 'at': '2026-10-19T19:50:45+00:00',
                        'status': 'PUBLISHED_VERIFIED'}]

    def tearDown(self):
        self.temp.cleanup()

    def save(self, path, value):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        raw = (json.dumps(value, sort_keys=True) + '\n').encode()
        path.write_bytes(raw)
        path.chmod(0o600)
        return hashlib.sha256(raw).hexdigest()

    def save_plan(self):
        self.save(self.plan_path, self.plan)

    def owned(self, path, parent, maximum, label):
        path, parent = Path(path), Path(parent)
        assert path == path.resolve() and path.is_relative_to(parent)
        info = path.lstat()
        assert stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o022 and info.st_nlink == 1
        assert 0 < info.st_size <= maximum
        return path.read_bytes()

    def select(self):
        return M.select(self.control, self.c, self.records, self.ledger, self.now)

    def test_prince_is_today_ist_but_yesterday_new_york(self):
        value = self.select()
        self.assertEqual(value['status'], 'ELIGIBLE')
        self.assertEqual(value['countedReservationRunIds'], [self.baseline['id']])
        self.assertEqual(value['slot'], '2026-10-20Towner-IST-2')
        self.assertEqual(value['runId'], self.ready['id'])
        self.assertFalse(value['overrideMinimumGapForThisRun'])

    def test_exact_existing_freddie_can_finish_its_old_contract(self):
        self.ready.update(id='20261019T195643Z', createdAt='2026-10-19T19:56:43+00:00')
        self.assertEqual(self.select()['status'], 'ELIGIBLE')

    def test_no_alternate_old_ready_is_adopted(self):
        self.ready.update(id='20261019T141504Z', createdAt='2026-10-19T14:15:04+00:00')
        self.assertEqual(self.select()['status'], 'WAITING_FOR_READY')

    def test_actual_independent_policy_is_required(self):
        self.ready['releaseReviewPolicy'] = {'mode': 'producer_objective'}
        self.assertEqual(self.select()['status'], 'WAITING_FOR_READY')

    def test_failed_us_legacy_run_cannot_be_relabelled(self):
        self.ready.pop('normalRoutePolicy')
        self.assertEqual(self.select()['status'], 'WAITING_FOR_READY')

    def test_started_or_active_run_is_never_selected(self):
        for key, value in [('publishStartedAt', '2026-10-20T06:00:00+00:00'), ('receipt', {'status': 'PARTIAL'}), ('producerPhaseActive', True), ('ownerPublication', {'approved': True})]:
            with self.subTest(key=key):
                self.ready[key] = value
                self.assertEqual(self.select()['status'], 'WAITING_FOR_READY')
                self.ready.pop(key)

    def test_sixth_reservation_stops_even_partial_or_ambiguous(self):
        for i in range(5):
            self.ledger.append({'id': f'held-{i}', 'at': f'2026-10-20T0{i}:00:00+00:00', 'status': 'PUBLICATION_HELD'})
        self.assertEqual(self.select()['status'], 'OWNER_LOCAL_DAY_LIMIT')

    def test_started_run_missing_ledger_also_consumes_cap(self):
        for i in range(5):
            self.records.append({'id': f'pending-{i}', 'publishStartedAt': f'2026-10-20T0{i}:00:00+00:00'})
        self.assertEqual(self.select()['status'], 'OWNER_LOCAL_DAY_LIMIT')

    def test_gap_uses_latest_actual_completion_without_override(self):
        self.ledger.append({'id': 'prior', 'at': '2026-10-20T07:00:00+00:00', 'status': 'PUBLISHED_VERIFIED'})
        value = self.select()
        self.assertEqual(value['status'], 'WAITING_FOR_GAP')
        self.assertEqual(value['nextEligibleAt'], '2026-10-20T08:45:00+00:00')
        self.now = datetime(2026, 10, 20, 8, 45, tzinfo=timezone.utc)
        self.assertEqual(self.select()['status'], 'ELIGIBLE')

    def test_midnight_boundary_is_exclusive_and_does_not_need_old_policy(self):
        self.now = datetime(2026, 10, 20, 18, 30, tzinfo=timezone.utc)
        self.c['minimumGapMinutes'] = 120
        Path(self.plan['normalRoutePolicy']['path']).write_text('changed after expiry')
        self.assertIsNone(self.select())

    def test_missing_plan_preserves_old_slots(self):
        self.plan_path.unlink()
        self.assertIsNone(self.select())

    def test_changed_current_route_evidence_fails_closed(self):
        Path(self.plan['normalRoutePolicy']['path']).write_text('changed')
        with self.assertRaises(AssertionError):
            self.select()

    def test_daily_or_gap_exception_is_rejected(self):
        for key, value in [('maximumDailyReels', 7), ('minimumGapMinutes', 90)]:
            with self.subTest(key=key):
                old = self.plan[key]
                self.plan[key] = value
                self.save_plan()
                with self.assertRaises(AssertionError):
                    self.select()
                self.plan[key] = old

    def test_unverified_baseline_cannot_claim_one_done(self):
        self.baseline['receipt'].pop('youtube')
        with self.assertRaises(AssertionError):
            self.select()

    def test_duplicate_ledger_or_naive_time_fails_closed(self):
        self.ledger.append(copy.deepcopy(self.ledger[0]))
        with self.assertRaises(AssertionError):
            self.select()
        self.ledger.pop()
        self.ledger[0]['at'] = '2026-10-19T19:50:45'
        with self.assertRaises(AssertionError):
            self.select()

    def test_mode_0664_plan_is_not_authority(self):
        self.plan_path.chmod(0o664)
        with self.assertRaises(AssertionError):
            self.select()

    def test_selection_has_no_filesystem_or_request_mutation(self):
        before = {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        inputs = copy.deepcopy((self.c, self.records, self.ledger))
        self.select()
        after = {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(before, after)
        self.assertEqual(inputs, (self.c, self.records, self.ledger))

    def reserve(self):
        selection = self.select()
        self.ready.update(status='PUBLISHING', slot=selection['slot'],
                          publishStartedAt=self.now.isoformat(),
                          ownerLocalDayReleasePlan=selection)
        self.ledger.append({'id': self.ready['id'], 'at': self.now.isoformat(),
                            'slot': selection['slot'], 'status': 'PUBLISHING'})
        self.control.runs = lambda: self.records
        self.control.publications = lambda: self.ledger
        return selection

    def test_pre_reservation_rechecks_actual_count_without_renewal(self):
        selection = self.select()
        self.assertEqual(M.before_reservation(self.control, self.c, self.records, self.ledger, selection), selection)
        self.ledger.append({'id': 'another-reservation', 'at': '2026-10-20T06:00:00+00:00'})
        with self.assertRaises(AssertionError):
            M.before_reservation(self.control, self.c, self.records, self.ledger, selection)

    def test_reserved_publication_counts_itself_once(self):
        selected = self.reserve()
        proof = M.validate_reserved(self.control, self.c, self.ready)
        self.assertEqual(proof['binding'], selected)
        self.assertEqual(set(proof['evidenceSha256']), {str(self.plan_path), str(self.root / 'scripts/owner_local_day_release_v1.py')})

    def test_reserved_sixth_is_allowed_but_seventh_is_not(self):
        self.now = datetime(2026, 10, 20, 16, 0, tzinfo=timezone.utc)
        for i in range(4):
            self.ledger.append({'id': f'prior-{i}', 'at': f'2026-10-20T0{i}:00:00+00:00'})
        self.reserve()
        self.assertEqual(len(M.validate_reserved(self.control, self.c, self.ready)['binding']['countedReservationRunIds']), 5)
        self.ledger.append({'id': 'surprise-seventh', 'at': '2026-10-20T04:00:00+00:00'})
        with self.assertRaises(AssertionError):
            M.validate_reserved(self.control, self.c, self.ready)

    def test_reserved_plan_mutation_or_expiry_is_held(self):
        self.reserve()
        self.plan['requestedAt'] = '2026-10-20T07:08:00+00:00'
        self.save_plan()
        with self.assertRaises(AssertionError):
            M.validate_reserved(self.control, self.c, self.ready)
        self.now = datetime(2026, 10, 20, 18, 30, tzinfo=timezone.utc)
        with self.assertRaises(AssertionError):
            M.validate_reserved(self.control, self.c, self.ready)


if __name__ == '__main__':
    unittest.main()
