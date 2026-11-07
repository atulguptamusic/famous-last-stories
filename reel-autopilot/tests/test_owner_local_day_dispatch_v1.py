"""Exercise the staged coordinator dispatch with local fake platform APIs."""
import copy
from datetime import datetime, timezone
import importlib.util
from pathlib import Path
import types
import unittest
from unittest.mock import Mock

BASE = Path(__file__).resolve().parents[1]
PROPOSAL = BASE / 'state/owner-six-20261020-proposal'
spec = importlib.util.spec_from_file_location('owner_day_dispatch_fixtures', BASE / 'tests/test_owner_local_day_release_v1.py')
F = importlib.util.module_from_spec(spec)
spec.loader.exec_module(F)


def staged(name, path, canonical):
    value = types.ModuleType(name)
    value.__file__ = str(canonical)
    exec(compile(path.read_text(), str(canonical), 'exec'), value.__dict__)
    return value


class DispatchTests(unittest.TestCase):
    save = F.LocalDayReleaseTests.save
    save_plan = F.LocalDayReleaseTests.save_plan
    owned = F.LocalDayReleaseTests.owned
    select = F.LocalDayReleaseTests.select
    reserve = F.LocalDayReleaseTests.reserve

    def setUp(self):
        F.LocalDayReleaseTests.setUp(self)
        self.ready.update(projectPath=str(self.root.parent / 'remotion-auto-offline-fixture'),
                          title='Offline dispatch fixture', videoSha256='a' * 64)
        self.C = staged('owner_day_staged_control_dispatch', PROPOSAL / 'control.py.staged', BASE / 'scripts/control.py')
        self.C.ROOT = self.root
        self.C.WORK = self.root.parent
        self.C.NOW = lambda: self.now
        self.C.assert_enabled = lambda: self.c
        self.C.settings = lambda: self.c
        self.C.runs = lambda: self.records
        self.C._queued_publisher_activation_recovery = lambda c: None
        self.C._queued_owner_publication = lambda c: None
        self.C._pending_story = lambda records: None
        self.C._owner_artist_focus = lambda: (None, None)
        self.C._normal_route_ready_priority = lambda ready: ready
        self.C.notify = Mock()
        self.C._queued_asap_timing = Mock(side_effect=AssertionError('Active plan must not use old intent'))
        self.C._queued_partial_publication_completion = Mock(side_effect=AssertionError('Active plan must not choose old slot'))
        self.C._publication_runtime_hold = Mock(return_value=None)
        self.pub = types.SimpleNamespace(publish_project=Mock(side_effect=self.fake_publish))
        original_module = self.C.module
        self.C.module = lambda name, path: self.pub if Path(path).name == 'publisher.py' else original_module(name, path)
        self.c.update(slots=[], publishNowFirstRun=False, missedSlotGraceMinutes=120)
        self.save(self.root / 'config/settings.json', self.c)
        self.save(self.root / 'state/publications.json', self.ledger)

    def tearDown(self):
        self.temp.cleanup()

    def fake_publish(self, project, run):
        self.assertEqual(run['status'], 'PUBLISHING')
        self.assertEqual(run['ownerLocalDayReleasePlan']['runId'], run['id'])
        self.assertEqual(self.C.publications()[-1]['id'], run['id'])
        return {'status': 'PUBLISHED_VERIFIED', 'facebook': 'https://www.facebook.com/reel/2/',
                'youtube': 'https://www.youtube.com/shorts/2'}

    def test_existing_minute_dispatch_selects_exact_normal_run_before_old_ringo(self):
        legacy = dict(self.ready, id='20261019T141504Z', createdAt='2026-10-19T14:15:04+00:00')
        legacy.pop('normalRoutePolicy')
        self.records.insert(1, legacy)
        result = self.C.publish()
        self.assertEqual(result['id'], self.ready['id'])
        self.assertEqual(result['status'], 'PUBLISHED_VERIFIED')
        self.assertEqual(result['slot'], '2026-10-20Towner-IST-2')
        self.pub.publish_project.assert_called_once()
        self.C._publication_runtime_hold.assert_called_once()
        self.C._queued_asap_timing.assert_not_called()
        self.assertEqual(legacy['status'], 'READY')

    def test_waiting_plan_does_not_fall_through_legacy_intent_or_slot(self):
        self.ready['status'] = 'REVIEWING'
        self.assertEqual(self.C.publish()['status'], 'WAITING_FOR_READY')
        self.pub.publish_project.assert_not_called()
        self.C._queued_asap_timing.assert_not_called()

    def test_count_and_gap_hold_before_any_publish_runtime(self):
        self.ledger.append({'id': 'latest', 'at': '2026-10-20T07:45:00+00:00'})
        self.save(self.root / 'state/publications.json', self.ledger)
        self.assertEqual(self.C.publish()['status'], 'WAITING_FOR_GAP')
        self.C._publication_runtime_hold.assert_not_called()
        self.pub.publish_project.assert_not_called()

    def test_cap_counts_every_accepted_held_or_ambiguous_reservation(self):
        for i in range(5):
            self.ledger.append({'id': f'held-{i}', 'at': f'2026-10-20T0{i}:00:00+00:00', 'status': 'PUBLICATION_HELD'})
        self.save(self.root / 'state/publications.json', self.ledger)
        self.assertEqual(self.C.publish()['status'], 'OWNER_LOCAL_DAY_LIMIT')
        self.pub.publish_project.assert_not_called()

    def test_explicit_old_immediate_cannot_bypass_active_owner_day(self):
        self.assertEqual(self.C.publish(('old-run', 'old-file'))['status'], 'OWNER_LOCAL_DAY_PLAN_ACTIVE')
        self.pub.publish_project.assert_not_called()

    def test_malformed_plan_never_falls_through_to_old_slots(self):
        self.plan_path.write_text('{}')
        self.assertEqual(self.C.publish()['status'], 'OWNER_LOCAL_DAY_PLAN_HELD')
        self.pub.publish_project.assert_not_called()
        self.C._queued_asap_timing.assert_not_called()

    def test_fresh_count_is_rechecked_after_read_only_runtime_before_reservation(self):
        def race(run):
            ledger = self.C.publications()
            ledger.append({'id': 'unexpected-other-reservation', 'at': '2026-10-20T05:00:00+00:00'})
            self.save(self.root / 'state/publications.json', ledger)
            return None
        self.C._publication_runtime_hold.side_effect = race
        with self.assertRaises(AssertionError):
            self.C.publish()
        self.pub.publish_project.assert_not_called()
        self.assertFalse(self.ready.get('publishStartedAt'))

    def test_publisher_prepare_reads_actual_reserved_plan_once_and_seals_hashes(self):
        self.reserve()
        self.save(self.root / 'state/publications.json', self.ledger)
        for run in self.records:
            self.save(self.root / 'runs' / run['id'] / 'run.json', run)
        P = staged('owner_day_staged_publisher_prepare', PROPOSAL / 'publisher.py.staged', BASE / 'scripts/publisher.py')
        P.ROOT = self.root
        P.datetime = types.SimpleNamespace(now=lambda tz: self.now)
        evidence = P._owner_local_day_prepare(self.ready)
        self.assertEqual(evidence['binding'], self.ready['ownerLocalDayReleasePlan'])
        self.assertEqual(evidence['evidenceSha256'][str(self.plan_path)], self.ready['ownerLocalDayReleasePlan']['planSha256'])
        self.assertEqual(len(evidence['evidenceSha256']), 2)
        self.plan_path.write_text('{}')
        with self.assertRaises(AssertionError):
            P._owner_local_day_prepare(self.ready)
        self.assertIsNone(P._owner_local_day_prepare({'id': 'historical-without-plan'}))


if __name__ == '__main__':
    unittest.main()
