"""Offline storage-observer tests: no cache, service, cloud or publisher actions."""
import contextlib
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import Mock, patch


spec = importlib.util.spec_from_file_location(
    'automatic_storage_tests', Path(__file__).with_name('automatic_maintenance.py'))
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)
C = S.C
MIB = 1024 ** 2
GIB = 1024 ** 3


class Fixture(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.temp = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.work = Path(self.temp)
        self.root = self.work / 'reel-autopilot'
        for name in ('storage', 'state', 'config', 'runs'):
            (self.root / name).mkdir(parents=True)
        self.clock = datetime(2026, 10, 19, 8, 0, tzinfo=timezone.utc)
        self.free = 5 * GIB
        self.settings = {'enabled': True, 'minFreeDiskMB': 1500,
                         'maxDiskMBPerProject': 350}
        self.cache_path = self.root / 'storage/cache_maintenance.py'
        self.cache_path.write_bytes(b'# Offline reviewed helper fixture.\n')
        self.cache_path.chmod(0o644)
        self.cfg = {
            'schemaVersion': 1, 'authorized': True, 'enabled': True,
            'ownerInstruction': S.OWNER_INSTRUCTION, 'workspace': str(self.work),
            'pressureBelowFreeBytes': 4 * GIB, 'archiveCooldownSeconds': 900,
            'unresolvedAlertAfterSeconds': 7200,
            'cacheModuleSha256': hashlib.sha256(self.cache_path.read_bytes()).hexdigest(),
        }
        for name, value in (('ROOT', self.root), ('CONFIG', self.root / 'storage/automatic-maintenance.json'),
                            ('STATE', self.root / 'state/automatic-storage.json'),
                            ('LOCK', self.root / 'state/automatic-storage.lock')):
            self.stack.enter_context(patch.object(S, name, value))
        self.stack.enter_context(patch.object(
            S, 'NOTICES', self.root / 'state/automatic-storage-notices', create=True))
        self.stack.enter_context(patch.object(C, 'ROOT', self.root))
        self.stack.enter_context(patch.object(C, 'WORK', self.work))
        self.stack.enter_context(patch.object(C, 'NOW', lambda: self.clock))
        self.stack.enter_context(patch.object(S, 'now', lambda: self.clock))
        self.real_free = S.free_bytes
        self.stack.enter_context(patch.object(S, 'free_bytes', lambda: self.free))
        self.real_cache = S.clean_cache
        self.clean = self.stack.enter_context(patch.object(
            S, 'clean_cache', return_value={'status': 'NO_CACHE_DUE', 'removedAllocatedBytes': 0}))
        self.archive = self.stack.enter_context(patch.object(
            S, 'request_archive', return_value={'status': 'EXISTING_ARCHIVE_REQUESTED',
                                               'reclaimedBytesClaimed': 0}))
        self.idle = self.stack.enter_context(patch.object(S, 'idle_available', return_value=True))
        self.notify = self.stack.enter_context(patch.object(C, 'notify'))
        self.notify.side_effect = lambda event_id, *args, **kwargs: {
            'status': 'queued', 'event_id': event_id, 'delivery_confirmed': False}
        self.process = self.stack.enter_context(patch.object(
            S.subprocess, 'run', side_effect=AssertionError('Unexpected real subprocess dispatch')))
        for name in ('worker', 'publish', 'produce', 'repair_existing'):
            self.stack.enter_context(patch.object(
                C, name, side_effect=AssertionError('Storage observer must not call ' + name)))
        self.module = self.stack.enter_context(patch.object(C, 'module', side_effect=self.module_fixture))
        self.policy = {'pressure_below_free_bytes': 4 * GIB}
        self.archive_evidence = {'authorized': True, 'fixture': 'Existing reviewed archive policy'}
        self.store(S.CONFIG, self.cfg)
        self.store(self.root / 'config/settings.json', self.settings)
        self.store(self.root / 'storage/policy.json', self.policy)
        self.store(self.root / 'storage/library-config.json', {
            'schema_version': 1, 'authorized': True, 'enabled': True,
            'workspace': str(self.work), 'disk_reserve_bytes': 2000 * MIB})
        self.old_run = self.root / 'runs/20261018T111503Z/run.json'
        self.store(self.old_run, {'id': '20261018T111503Z', 'status': 'PUBLICATION_HELD',
                                 'failure': 'Preserve unknown upload outcome',
                                 'publishStartedAt': '2026-10-18T12:00:00+00:00'})
        self.old_ledger = self.root / 'state/publications.json'
        self.store(self.old_ledger, [{'id': '20261018T111503Z', 'status': 'PUBLICATION_HELD'}])
        self.before = {p: p.read_bytes() for p in (self.old_run, self.old_ledger)}

    def tearDown(self):
        for path, original in self.before.items():
            self.assertEqual(path.read_bytes(), original, 'Historical hold/ledger was changed')

    def module_fixture(self, name, path):
        if name == 'fls_auto_storage_archive':
            self.assertEqual(path, self.root / 'storage/archive.py')
            return types.SimpleNamespace(cleanup_policy=lambda evidence: (self.policy, self.archive_evidence))
        raise AssertionError('Unexpected module or worker loading: ' + name)

    def store(self, path, value):
        C.write(path, value)
        path.chmod(0o600)

    def state(self):
        return S.owned_json(S.STATE)

    def configure(self, **changes):
        self.cfg.update(changes)
        self.store(S.CONFIG, self.cfg)

    def pause(self):
        self.settings['enabled'] = False
        self.store(self.root / 'config/settings.json', self.settings)

    def assert_no_storage_actions(self):
        self.clean.assert_not_called()
        self.archive.assert_not_called()
        self.process.assert_not_called()

    def cli(self, action):
        out = io.StringIO()
        with patch.object(S.sys, 'argv', ['automatic_maintenance.py', action]), contextlib.redirect_stdout(out):
            code = S.main()
        return code, json.loads(out.getvalue())


class ObserverTests(Fixture):
    def test_healthy_ticks_are_quiet_and_do_not_dispatch_or_change_historical_holds(self):
        for _ in range(2):
            result = S.tick()
            self.assertEqual(result['status'], 'HEALTHY')
            self.clock += timedelta(minutes=15)
        self.assert_no_storage_actions()
        self.idle.assert_not_called()
        self.notify.assert_not_called()
        state = self.state()
        self.assertEqual(state['actualFreeBytes'], self.free)
        self.assertEqual(state['minimumProductionFreeBytes'], 2350 * MIB)
        self.assertNotIn('episodeId', state)
        self.assertEqual(S.STATE.stat().st_mode & 0o777, 0o600)

    def test_busy_worker_defers_all_cleanup_and_archive_dispatch(self):
        self.free = 3 * GIB
        self.idle.return_value = False
        result = S.tick()
        self.assertEqual(result['status'], 'RECOVERING')
        self.assertEqual(result['cleanupStatus'], 'DEFERRED_ACTIVE_WORK')
        self.assertEqual(result['archiveStatus'], 'WAIT_FOR_NATURAL_IDLE_WINDOW')
        self.assert_no_storage_actions()
        self.notify.assert_not_called()

    def test_low_idle_requests_only_existing_archive_and_records_cooldown_before_dispatch(self):
        self.free = 3 * GIB
        def dispatch():
            self.assertEqual(self.state()['lastArchiveRequestAttemptAt'], self.clock.isoformat())
            self.assertEqual(S.STATE.stat().st_mode & 0o777, 0o600)
            return {'status': 'EXISTING_ARCHIVE_REQUESTED', 'reclaimedBytesClaimed': 0}
        self.archive.side_effect = dispatch
        first = S.tick()
        self.assertEqual(first['archiveStatus'], 'EXISTING_ARCHIVE_REQUESTED')
        self.clock += timedelta(seconds=899)
        self.assertEqual(S.tick()['archiveStatus'], 'COOLDOWN')
        self.archive.assert_called_once_with()
        self.clock += timedelta(seconds=1)
        self.assertEqual(S.tick()['archiveStatus'], 'EXISTING_ARCHIVE_REQUESTED')
        self.assertEqual(self.archive.call_count, 2)
        self.process.assert_not_called()
        self.notify.assert_not_called()

    def test_dispatch_and_cache_claims_are_not_treated_as_reclaimed_bytes(self):
        self.free = 2200 * MIB
        self.clean.return_value = {'status': 'APPLIED', 'removedAllocatedBytes': 9 * GIB}
        self.archive.return_value = {'status': 'EXISTING_ARCHIVE_REQUESTED', 'reclaimedBytesClaimed': 9 * GIB}
        allowed, result = S.admission()
        self.assertFalse(allowed)
        self.assertEqual(result['actualFreeBytes'], 2200 * MIB)
        self.assertEqual(result['measuredFreeDeltaBytes'], 0)
        self.assertEqual(result['status'], 'PRODUCTION_SPACE_WAIT')
        self.assertFalse(result['productionAdmitted'])

    def test_cache_recovery_skips_archive_and_records_actual_free_delta(self):
        self.free = 3 * GIB
        def cleanup(cfg):
            self.free = 5 * GIB
            return {'status': 'APPLIED', 'removedAllocatedBytes': 1}
        self.clean.side_effect = cleanup
        result = S.tick()
        self.assertEqual(result['status'], 'HEALTHY')
        self.assertEqual(result['actualFreeBytes'], 5 * GIB)
        self.assertEqual(self.state()['measuredFreeDeltaBytes'], 2 * GIB)
        self.archive.assert_not_called()
        self.assertEqual(self.notify.call_count, 1)
        self.assertEqual(self.notify.call_args.args[1], 'recovered')
        S.tick()
        self.assertEqual(self.notify.call_count, 1)

    def test_failed_cleanup_can_only_request_existing_archive_without_claiming_space(self):
        self.free = 3 * GIB
        self.clean.side_effect = ValueError('Reviewed helper changed')
        self.archive.side_effect = TimeoutError('Existing archive request timed out')
        result = S.tick()
        self.assertEqual(result['cleanupStatus'], 'HELD')
        self.assertEqual(result['archiveStatus'], 'ARCHIVE_REQUEST_FAILED')
        self.assertEqual(result['measuredFreeDeltaBytes'], 0)
        self.assertEqual(self.state()['cleanup']['errorType'], 'ValueError')
        self.assertNotIn('Reviewed helper', json.dumps(self.state()))
        self.clock += timedelta(minutes=1)
        self.assertEqual(S.tick()['archiveStatus'], 'COOLDOWN')
        self.archive.assert_called_once_with()

    def test_production_space_notice_is_durable_once_even_during_busy_worker(self):
        self.free = 2200 * MIB
        self.idle.return_value = False
        def notified(event_id, kind, summary, **kwargs):
            event = S.owned_json(S.NOTICES / ('pending-' + event_id + '.json'))
            self.assertEqual(event['eventId'], event_id)
            self.assertEqual(event['status'], 'PENDING')
            self.assertTrue(event_id.endswith('-space-wait'))
            self.assertEqual(kwargs['reports'], [str(S.STATE)])
            return {'status': 'queued', 'event_id': event_id, 'delivery_confirmed': False}
        self.notify.side_effect = notified
        for _ in range(3):
            self.assertEqual(S.tick()['status'], 'PRODUCTION_SPACE_WAIT')
            self.clock += timedelta(minutes=15)
        self.notify.assert_called_once()
        self.assert_no_storage_actions()

    def test_after_two_hours_one_unresolved_notice_and_one_healthy_recovery(self):
        self.free = 3 * GIB
        self.idle.return_value = False
        S.tick()
        episode = self.state()['episodeId']
        self.clock += timedelta(seconds=7199)
        S.tick()
        self.notify.assert_not_called()
        self.clock += timedelta(seconds=1)
        S.tick()
        self.clock += timedelta(minutes=15)
        S.tick()
        self.assertEqual(self.notify.call_count, 1)
        self.assertEqual(self.notify.call_args.args[0], 'automatic-storage-' + episode + '-unresolved')
        self.free = 5 * GIB
        self.assertEqual(S.tick()['status'], 'HEALTHY')
        self.assertEqual(self.notify.call_count, 2)
        self.assertEqual(self.notify.call_args.args[0], 'automatic-storage-' + episode + '-recovered')
        self.assertNotIn('episodeId', self.state())
        S.tick()
        self.assertEqual(self.notify.call_count, 2)

    def test_small_pressure_fluctuation_does_not_emit_recovery_noise(self):
        self.free = 4 * GIB - MIB
        self.idle.return_value = False
        S.tick()
        self.free = 4 * GIB
        self.assertEqual(S.tick()['status'], 'HEALTHY')
        self.notify.assert_not_called()

    def test_existing_observer_lock_prevents_duplicate_work(self):
        self.free = 3 * GIB
        with S.LOCK.open('w') as lock:
            S.LOCK.chmod(0o600)
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(S.tick()['status'], 'OBSERVER_ALREADY_RUNNING')
        self.assert_no_storage_actions()
        self.assertFalse(S.STATE.exists())

    def test_future_or_naive_cooldown_timestamps_fail_before_dispatch(self):
        self.free = 3 * GIB
        for timestamp in ((self.clock + timedelta(seconds=1)).isoformat(), '2026-10-19T08:00:00'):
            with self.subTest(timestamp=timestamp):
                self.store(S.STATE, {'lastArchiveRequestAttemptAt': timestamp})
                with self.assertRaises(ValueError):
                    S.tick()
                self.archive.assert_not_called()


class AdmissionTests(Fixture):
    def test_exact_canonical_reserve_admitted_below_proactive_pressure_floor(self):
        self.free = 2350 * MIB
        allowed, result = S.admission()
        self.assertTrue(allowed)
        self.assertEqual(result['minimumProductionFreeBytes'], C._production_disk_budget(self.settings)['minimumFreeBytes'])
        self.assertEqual(result['status'], 'DISK_ADMITTED')
        self.assert_no_storage_actions()
        self.assertFalse(S.STATE.exists())

    def test_one_byte_below_actual_budget_is_held_then_automatically_clears(self):
        self.free = 2350 * MIB - 1
        self.idle.return_value = False
        allowed, result = S.admission()
        self.assertFalse(allowed)
        self.assertFalse(result['productionAdmitted'])
        self.free += 1
        allowed, result = S.admission()
        self.assertTrue(allowed)
        self.assertEqual(result['status'], 'DISK_ADMITTED')
        self.assert_no_storage_actions()

    def test_low_disk_recovery_can_admit_same_tick_without_pause_or_resume(self):
        self.free = 2200 * MIB
        def cleanup(cfg):
            self.free = 2350 * MIB
            return {'status': 'APPLIED', 'removedAllocatedBytes': 150 * MIB}
        self.clean.side_effect = cleanup
        allowed, result = S.admission()
        self.assertTrue(allowed)
        self.assertTrue(result['productionAdmitted'])
        self.assertEqual(result['actualFreeBytes'], 2350 * MIB)
        self.assertTrue(C.settings()['enabled'])
        self.process.assert_not_called()

    def test_budget_preserves_existing_project_remaining_allocation(self):
        project = self.work / 'remotion-auto-repair'
        project.mkdir()
        (project / 'retained.mp4').write_bytes(b'x' * MIB)
        with patch.object(C, '_pending_repair_project', return_value=project):
            expected = C._production_disk_budget(self.settings, project)
            self.assertEqual(S.budget(self.settings), expected)
            self.assertLess(expected['minimumFreeBytes'], 2350 * MIB)
            self.free = expected['minimumFreeBytes']
            allowed, result = S.admission()
        self.assertTrue(allowed)
        self.assertEqual(result['minimumProductionFreeBytes'], expected['minimumFreeBytes'])
        self.assert_no_storage_actions()

    def test_higher_existing_owner_minimum_is_not_lowered(self):
        self.settings['minFreeDiskMB'] = 3000
        self.store(self.root / 'config/settings.json', self.settings)
        self.free = 2999 * MIB
        self.idle.return_value = False
        allowed, result = S.admission()
        self.assertFalse(allowed)
        self.assertEqual(result['minimumProductionFreeBytes'], 3000 * MIB)

    def test_global_pause_is_preserved_without_storage_actions(self):
        self.free = MIB
        self.pause()
        self.assertEqual(S.tick()['status'], 'PAUSED')
        allowed, result = S.admission()
        self.assertFalse(allowed)
        self.assertEqual(result['status'], 'PAUSED')
        self.assert_no_storage_actions()
        self.assertFalse(S.STATE.exists())

    def test_disabled_observer_still_enforces_original_canonical_budget(self):
        self.free = MIB
        self.configure(enabled=False)
        self.assertEqual(S.tick()['status'], 'PAUSED')
        allowed, result = S.admission()
        self.assertFalse(allowed)
        self.assertEqual(result['status'], 'CANONICAL_DISK_BUDGET_WAIT_AUTOMATIC_RECOVERY_DISABLED')
        self.free = 2350 * MIB
        self.assertTrue(S.admission()[0])
        self.assert_no_storage_actions()

    def test_healthy_canonical_budget_cannot_be_blocked_by_observer_config_or_policy_drift(self):
        self.free = 2350 * MIB
        S.CONFIG.write_bytes(b'Invalid observer JSON')
        self.policy = {'pressure_below_free_bytes': 3 * GIB}
        allowed, result = S.admission()
        self.assertTrue(allowed)
        self.assertEqual(result['status'], 'DISK_ADMITTED')
        self.assert_no_storage_actions()
        self.module.assert_not_called()

    def test_statvfs_counts_available_unprivileged_blocks_not_free_reserved_blocks(self):
        fs = types.SimpleNamespace(f_bavail=123, f_bfree=10000, f_frsize=4096)
        with patch.object(S.os, 'statvfs', return_value=fs) as probe:
            self.assertEqual(self.real_free(), 123 * 4096)
        probe.assert_called_once_with(self.work)


class MetadataAndBoundaryTests(Fixture):
    def test_invalid_authorization_or_pressure_and_bool_bounds_fail_closed(self):
        for field, value in (('authorized', False), ('ownerInstruction', 'Unrelated request'),
                             ('workspace', '/elsewhere'), ('pressureBelowFreeBytes', 3 * GIB),
                             ('archiveCooldownSeconds', 899), ('enabled', 1), ('schemaVersion', True)):
            with self.subTest(field=field):
                original = dict(self.cfg)
                self.configure(**{field: value})
                with self.assertRaises(ValueError):
                    S.config()
                self.cfg = original
                self.store(S.CONFIG, self.cfg)
        self.assert_no_storage_actions()

    def test_wrong_archive_pressure_or_missing_existing_authorization_is_held(self):
        for policy, evidence in (({'pressure_below_free_bytes': 3 * GIB}, self.archive_evidence),
                                 (self.policy, {})):
            with self.subTest(policy=policy, evidence=evidence):
                self.policy, self.archive_evidence = policy, evidence
                with self.assertRaises(ValueError):
                    S.tick()
        self.assert_no_storage_actions()

    def test_group_writable_symlink_hardlink_nonobject_and_oversized_metadata_rejected(self):
        original = S.CONFIG.read_bytes()
        S.CONFIG.chmod(0o660)
        with self.assertRaises(ValueError):
            S.config()
        S.CONFIG.chmod(0o600)
        alias = self.root / 'storage/config-alias.json'
        os.link(S.CONFIG, alias)
        with self.assertRaises(ValueError):
            S.config()
        alias.unlink()
        S.CONFIG.rename(alias)
        S.CONFIG.symlink_to(alias)
        with self.assertRaises(ValueError):
            S.config()
        S.CONFIG.unlink()
        alias.rename(S.CONFIG)
        for raw in (b'[]', b' ' * 32769):
            S.CONFIG.write_bytes(raw)
            with self.assertRaises(ValueError):
                S.config()
        S.CONFIG.write_bytes(original)
        self.assert_no_storage_actions()

    def test_unsafe_existing_state_or_lock_fails_before_cleanup(self):
        self.free = 3 * GIB
        self.store(S.STATE, {'status': 'RECOVERING'})
        S.STATE.chmod(0o660)
        with self.assertRaises(ValueError):
            S.tick()
        S.STATE.unlink()
        S.LOCK.write_bytes(b'')
        S.LOCK.chmod(0o660)
        with self.assertRaises(ValueError):
            S.tick()
        self.assert_no_storage_actions()

    def test_configuration_failure_skips_producer_but_keeps_regular_maintenance_alive(self):
        self.free = MIB
        self.configure(authorized=False)
        code, result = self.cli('admission')
        self.assertEqual(code, 1)
        self.assertEqual(result['status'], 'AUTOMATIC_STORAGE_HELD')
        self.assertFalse(result['storageActionsClaimed'])
        code, result = self.cli('tick')
        self.assertEqual(code, 0)
        self.assertEqual(result['status'], 'AUTOMATIC_STORAGE_HELD')
        event_ids = {call.args[0] for call in self.notify.call_args_list}
        self.assertEqual(len(event_ids), 1)
        self.assertRegex(next(iter(event_ids)), r'^automatic-storage-configuration-held-[0-9a-f]{24}$')
        self.assert_no_storage_actions()

    def test_unchanged_configuration_failure_identity_is_stable_and_excludes_exception_text(self):
        code = self.root / 'storage/observer-generation.py'
        code.write_bytes(b'# Reviewed temporary observer generation.\n')
        code.chmod(0o644)
        with patch.object(S, '__file__', str(code)):
            first = S.configuration_event_id(ValueError('private-token-secret-one'))
            self.clock += timedelta(hours=1)
            self.store(S.STATE, {'status': 'Other local check does not change configuration'})
            second = S.configuration_event_id(ValueError('private-token-secret-two'))
            self.assertEqual(first, second)
            self.assertNotEqual(first, S.configuration_event_id(RuntimeError('private-token-secret-one')))
        self.assertRegex(first, r'^automatic-storage-configuration-held-[0-9a-f]{24}$')
        self.assertNotIn('private-token', first)
        self.assert_no_storage_actions()
        self.notify.assert_not_called()

    def test_changed_configuration_permissions_or_code_generation_gets_a_new_failure_identity(self):
        code = self.root / 'storage/observer-generation.py'
        code.write_bytes(b'# Reviewed temporary observer generation one.\n')
        code.chmod(0o644)
        error = ValueError('Exception details must not appear in the identifier')
        with patch.object(S, '__file__', str(code)):
            first = S.configuration_event_id(error)
            self.configure(authorized=False)
            changed_config = S.configuration_event_id(error)
            self.assertNotEqual(first, changed_config)
            S.CONFIG.chmod(0o644)
            changed_permissions = S.configuration_event_id(error)
            self.assertNotEqual(changed_config, changed_permissions)
            code.write_bytes(b'# Reviewed temporary observer generation two.\n')
            changed_generation = S.configuration_event_id(error)
            self.assertNotEqual(changed_permissions, changed_generation)
            self.assertEqual(changed_generation, S.configuration_event_id(error))
        for event_id in (first, changed_config, changed_permissions, changed_generation):
            self.assertRegex(event_id, r'^automatic-storage-configuration-held-[0-9a-f]{24}$')
            self.assertNotIn('Exception details', event_id)
        self.assert_no_storage_actions()
        self.notify.assert_not_called()

    def test_corrupt_canonical_library_budget_is_not_bypassed(self):
        self.store(self.root / 'storage/library-config.json', {
            'schema_version': 1, 'authorized': True, 'enabled': True,
            'workspace': str(self.work), 'disk_reserve_bytes': True})
        code, result = self.cli('admission')
        self.assertEqual(code, 1)
        self.assertEqual(result['status'], 'AUTOMATIC_STORAGE_HELD')
        self.assert_no_storage_actions()

    def test_reviewed_cache_hash_is_checked_before_loading_and_audit_stays_compact(self):
        self.cache_path.write_bytes(b'# Changed helper.\n')
        with self.assertRaisesRegex(ValueError, 'helper changed'):
            self.real_cache(self.cfg)
        self.assertFalse(any(call.args[0] == 'fls_auto_storage_cache' for call in self.module.call_args_list))
        self.cfg['cacheModuleSha256'] = hashlib.sha256(self.cache_path.read_bytes()).hexdigest()
        runner = Mock(return_value={'status': 'APPLIED', 'removedAllocatedBytes': 123,
                                  'receiptPath': '/private/audit.json', 'actions': ['large'] * 10000})
        with patch.object(C, 'module', return_value=types.SimpleNamespace(run=runner)):
            result = self.real_cache(self.cfg)
        runner.assert_called_once_with(apply=True)
        self.assertEqual(result, {'status': 'APPLIED', 'removedAllocatedBytes': 123,
                                  'receiptPath': '/private/audit.json'})
        self.process.assert_not_called()


class NoticeSpoolTests(Fixture):
    def pending(self):
        return sorted(S.NOTICES.glob('pending-*.json'))

    def queued(self):
        return sorted(S.NOTICES.glob('queued-*.json'))

    def test_no_notify_result_retries_same_durable_event_then_stops_after_acceptance(self):
        self.free = 2200 * MIB
        self.idle.return_value = False
        self.notify.side_effect = None
        self.notify.return_value = None
        self.assertEqual(S.tick()['status'], 'PRODUCTION_SPACE_WAIT')
        self.assertEqual(len(self.pending()), 1)
        event = S.owned_json(self.pending()[0])
        self.assertEqual(event['status'], 'PENDING')
        self.assertEqual(event['bridgeStatus'], 'NO_RESULT')
        self.assertEqual(self.queued(), [])
        event_id = event['eventId']
        self.notify.return_value = {'status': 'queued', 'event_id': event_id, 'delivery_confirmed': False}
        self.clock += timedelta(minutes=15)
        S.tick()
        self.assertEqual([call.args[0] for call in self.notify.call_args_list], [event_id, event_id])
        self.assertEqual(self.pending(), [])
        queued = S.owned_json(self.queued()[0])
        self.assertEqual(queued['status'], 'ENQUEUED_NOT_DELIVERY_CONFIRMED')
        self.assertNotEqual(queued.get('delivery_confirmed'), True)
        S.tick()
        self.assertEqual(self.notify.call_count, 2)
        self.assert_no_storage_actions()

    def test_known_failed_or_ambiguous_attempt_is_retained_held_without_replay_or_delivery_claim(self):
        receipts = [{'status': 'failed'}, {'status': 'unknown'}] + [
            {'status': 'duplicate_suppressed', 'previous_status': previous}
            for previous in ('failed', 'unknown', 'attempting')]
        for result in receipts:
            with self.subTest(result=result):
                self.clock += timedelta(seconds=1)
                episode = self.clock.strftime('%Y%m%dT%H%M%S%fZ')
                state = {'episodeId': episode}
                event_id = 'automatic-storage-' + episode + '-unresolved'
                self.notify.side_effect = None
                self.notify.return_value = result
                self.assertFalse(S.notice(state, 'unresolved', 'Safe retained files', 'attention'))
                held = S.NOTICES / ('held-' + event_id + '.json')
                event = S.owned_json(held)
                self.assertEqual(event['status'], 'UNCONFIRMED_RECONCILIATION_REQUIRED')
                self.assertEqual(event['eventId'], event_id)
                self.assertNotEqual(event.get('delivery_confirmed'), True)
                count = self.notify.call_count
                self.notify.return_value = {'status': 'queued'}
                self.assertFalse(S.notice(state, 'unresolved', 'Safe retained files', 'attention'))
                self.assertEqual(self.notify.call_count, count)
        self.assertEqual(self.pending(), [])
        self.assertEqual(self.queued(), [])
        self.assert_no_storage_actions()

    def test_known_accepted_duplicate_and_jordan_queue_are_transport_acceptance_only(self):
        for result in ({'status': 'pending_jordan'},
                       {'status': 'duplicate_suppressed', 'previous_status': 'queued'},
                       {'status': 'duplicate_suppressed', 'previous_status': 'pending_jordan'}):
            with self.subTest(result=result):
                self.clock += timedelta(seconds=1)
                event_id = self.clock.strftime('%Y%m%dT%H%M%S%fZ')
                state = {'episodeId': event_id}
                self.notify.side_effect = None
                self.notify.return_value = result
                self.assertTrue(S.notice(state, 'unresolved', 'Existing safe storage hold', 'attention'))
                count = self.notify.call_count
                self.assertTrue(S.notice(state, 'unresolved', 'Existing safe storage hold', 'attention'))
                self.assertEqual(self.notify.call_count, count)
                path = S.NOTICES / ('queued-automatic-storage-' + event_id + '-unresolved.json')
                event = S.owned_json(path)
                self.assertEqual(event['status'], 'ENQUEUED_NOT_DELIVERY_CONFIRMED')
                self.assertNotEqual(event.get('delivery_confirmed'), True)

    def test_failed_recovery_retries_after_healthy_transition_closed_episode(self):
        self.free = 3 * GIB
        self.idle.return_value = False
        S.tick()
        episode = self.state()['episodeId']
        self.free = 5 * GIB
        self.notify.side_effect = None
        self.notify.return_value = None
        self.assertEqual(S.tick()['status'], 'HEALTHY')
        self.assertNotIn('episodeId', self.state())
        self.assertEqual(len(self.pending()), 1)
        event_id = 'automatic-storage-' + episode + '-recovered'
        self.assertEqual(S.owned_json(self.pending()[0])['eventId'], event_id)
        self.notify.return_value = {'status': 'queued'}
        S.tick()
        self.assertEqual([call.args[0] for call in self.notify.call_args_list], [event_id, event_id])
        self.assertEqual(self.pending(), [])
        S.tick()
        self.assertEqual(self.notify.call_count, 2)

    def test_pending_flush_is_bounded_to_three_and_preserves_each_stable_id(self):
        self.notify.side_effect = None
        self.notify.return_value = None
        event_ids = []
        for i in range(4):
            self.clock += timedelta(seconds=1)
            episode = self.clock.strftime('%Y%m%dT%H%M%S%fZ')
            event_ids.append('automatic-storage-' + episode + '-unresolved')
            self.assertFalse(S.notice({'episodeId': episode}, 'unresolved', 'Safe retained files', 'attention'))
        self.assertEqual(len(self.pending()), 4)
        self.notify.reset_mock()
        self.notify.return_value = {'status': 'queued'}
        S.tick()
        self.assertEqual(self.notify.call_count, 3)
        self.assertEqual(len(self.pending()), 1)
        self.assertEqual(len(self.queued()), 3)
        S.tick()
        self.assertEqual(self.notify.call_count, 4)
        self.assertEqual(self.pending(), [])
        self.assertEqual({call.args[0] for call in self.notify.call_args_list}, set(event_ids))
        self.assert_no_storage_actions()

    def test_three_permanent_unknown_receipts_cannot_starve_later_transient_notice(self):
        self.notify.side_effect = None
        self.notify.return_value = None
        event_ids = []
        for i in range(4):
            self.clock += timedelta(seconds=1)
            episode = self.clock.strftime('%Y%m%dT%H%M%S%fZ')
            event_ids.append('automatic-storage-' + episode + '-recovered')
            S.notice({'episodeId': episode}, 'recovered', 'Headroom recovered', 'recovered')
        def bridge(event_id, *args, **kwargs):
            if event_id in event_ids[:3]:
                return {'status': 'duplicate_suppressed', 'previous_status': 'unknown'}
            return {'status': 'queued', 'delivery_confirmed': False}
        self.notify.reset_mock()
        self.notify.side_effect = bridge
        for i in range(2):
            self.clock += timedelta(minutes=15)
            before = self.notify.call_count
            S.tick()
            self.assertLessEqual(self.notify.call_count - before, 3)
        self.assertIn(event_ids[-1], {call.args[0] for call in self.notify.call_args_list})
        last = S.NOTICES / ('queued-' + event_ids[-1] + '.json')
        self.assertEqual(S.owned_json(last)['status'], 'ENQUEUED_NOT_DELIVERY_CONFIRMED')
        self.assertEqual(self.pending(), [])
        held = sorted(S.NOTICES.glob('held-*.json'))
        self.assertEqual(len(held), 3)
        for path in held:
            self.assertEqual(S.owned_json(path)['status'], 'UNCONFIRMED_RECONCILIATION_REQUIRED')
        self.assert_no_storage_actions()

    def test_pending_pre_enqueue_disabled_retries_rotate_so_newer_notice_is_not_starved(self):
        self.notify.side_effect = None
        self.notify.return_value = {'status': 'disabled'}
        event_ids = []
        for i in range(4):
            self.clock += timedelta(seconds=1)
            episode = self.clock.strftime('%Y%m%dT%H%M%S%fZ')
            event_ids.append('automatic-storage-' + episode + '-recovered')
            S.notice({'episodeId': episode}, 'recovered', 'Headroom recovered', 'recovered')
        def bridge(event_id, *args, **kwargs):
            if event_id in event_ids[:3]:
                return {'status': 'disabled'}
            return {'status': 'queued', 'delivery_confirmed': False}
        self.notify.reset_mock()
        self.notify.side_effect = bridge
        for i in range(2):
            self.clock += timedelta(minutes=15)
            count = self.notify.call_count
            S.tick()
            self.assertLessEqual(self.notify.call_count - count, 3)
        self.assertIn(event_ids[-1], {call.args[0] for call in self.notify.call_args_list})
        self.assertEqual(len(self.queued()), 1)
        self.assertEqual(len(self.pending()), 3)
        self.assertEqual(list(S.NOTICES.glob('held-*.json')), [])
        self.assert_no_storage_actions()

    def test_unsafe_notice_spool_stops_before_cleanup_or_transport(self):
        self.free = 3 * GIB
        S.NOTICES.mkdir(mode=0o700)
        S.NOTICES.chmod(0o770)
        with self.assertRaises(ValueError):
            S.tick()
        self.notify.assert_not_called()
        self.assert_no_storage_actions()


# Save the real function outside fixture patching: every subprocess is still
# intercepted by Fixture.process; these tests exercise the exact unit/argv.
REAL_REQUEST_ARCHIVE = S.request_archive
REAL_IDLE_AVAILABLE = S.idle_available


class ExistingCoordinatorTests(Fixture):
    def test_only_original_loaded_idle_archive_service_is_requested_without_blocking(self):
        self.process.side_effect = [types.SimpleNamespace(stdout='LoadState=loaded\nActiveState=inactive\n'),
                                    types.SimpleNamespace(returncode=0)]
        result = REAL_REQUEST_ARCHIVE()
        self.assertEqual(result, {'status': 'EXISTING_ARCHIVE_REQUESTED', 'reclaimedBytesClaimed': 0})
        self.assertEqual([call.args[0] for call in self.process.call_args_list], [
            ['systemctl', '--user', 'show', 'fls-autopilot-archive.service', '--property=LoadState,ActiveState'],
            ['systemctl', '--user', 'start', 'fls-autopilot-archive.service', '--no-block']])

    def test_active_or_unloaded_original_service_does_not_start_another_worker(self):
        for active in ('active', 'activating', 'deactivating'):
            with self.subTest(active=active):
                self.process.reset_mock()
                self.process.side_effect = None
                self.process.return_value = types.SimpleNamespace(stdout='LoadState=loaded\nActiveState=' + active)
                self.assertEqual(REAL_REQUEST_ARCHIVE()['status'], 'EXISTING_ARCHIVE_ALREADY_RUNNING')
                self.process.assert_called_once()
        self.process.reset_mock()
        self.process.return_value = types.SimpleNamespace(stdout='LoadState=not-found\nActiveState=inactive')
        self.assertEqual(REAL_REQUEST_ARCHIVE()['status'], 'ARCHIVE_SERVICE_UNAVAILABLE')
        self.process.assert_called_once()

    def test_failed_original_service_start_reports_no_reclaimed_bytes(self):
        self.process.side_effect = [types.SimpleNamespace(stdout='LoadState=loaded\nActiveState=inactive'),
                                    types.SimpleNamespace(returncode=1)]
        self.assertEqual(REAL_REQUEST_ARCHIVE(), {'status': 'ARCHIVE_REQUEST_FAILED', 'reclaimedBytesClaimed': 0})

    def test_idle_probe_checks_existing_canonical_lock_context_and_propagates_other_errors(self):
        entered = []
        @contextlib.contextmanager
        def available():
            entered.append('entered')
            yield
            entered.append('released')
        def busy():
            raise ValueError('Canonical producer lock is busy')
        def invalid():
            raise ValueError('Untrusted archive lock ownership')
        for guard, expected in ((available, True), (busy, False)):
            with patch.object(C, 'module', return_value=types.SimpleNamespace(canonical_idle_guards=guard)):
                self.assertEqual(REAL_IDLE_AVAILABLE(), expected)
        self.assertEqual(entered, ['entered', 'released'])
        with patch.object(C, 'module', return_value=types.SimpleNamespace(canonical_idle_guards=invalid)):
            with self.assertRaisesRegex(ValueError, 'ownership'):
                REAL_IDLE_AVAILABLE()
        self.assert_no_storage_actions()


if __name__ == '__main__':
    unittest.main()
