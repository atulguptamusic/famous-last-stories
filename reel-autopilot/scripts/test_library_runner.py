"""Offline coordinator tests; no Drive, workers, services or live media."""
import contextlib
import copy
from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path: sys.path.insert(0, str(SCRIPTS))
import control as C
import library_runner as L
import archive_runner as A


class LibraryRunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'autopilot'
        self.root.mkdir()
        self.clock = datetime(2026, 10, 4, 12, 0, tzinfo=timezone.utc)
        self.enter = contextlib.ExitStack()
        self.addCleanup(self.enter.close)
        self.enter.enter_context(patch.object(C, 'ROOT', self.root))
        self.enter.enter_context(patch.object(C, 'NOW', lambda: self.clock))
        self.worker = self.enter.enter_context(patch.object(C, 'worker'))
        self.notify = self.enter.enter_context(patch.object(C, 'notify'))
        self.config = {'authorized': True, 'enabled': True, 'batch_assets': 4,
                       'batch_bytes': 512 * 1024**2, 'folder_id': 'privateFolder1234',
                       'owner': 'owner@example.test', 'source_eviction_enabled': True}
        self.write_policy()
        storage = self.root / 'storage'
        (storage / 'library-worker-prompt.md').write_text('Offline synthetic prompt')
        C.write(storage / 'library-worker-output.schema.json', {})
        self.row = {'id': 'b'*64, 'sha256': 'a'*64, 'size': 123,
                    'originalPath': str(Path(self.temp.name) / 'old/source/raw.mp4'),
                    'projectPath': str(Path(self.temp.name) / 'old'),
                    'libraryProvenance': {'source_url': 'https://example.test/original'}}
        self.manifest = {'status': 'verified', 'owner': self.config['owner'],
                         'folder_id': self.config['folder_id'],
                         'hashes': {'sha256': self.row['sha256'], 'size': self.row['size']},
                         'aliases': [{'path': self.row['originalPath'], 'provenance': self.row['libraryProvenance']}],
                         'parts': [{'remote_id': 'rawRemoteId123', 'status': 'verified', 'verified_at': self.clock.isoformat(), 'verification': 'Private identity and complete streamed SHA256/MD5 readback'},
                                   {'remote_id': 'sidecarRemoteId123', 'sidecar': True, 'status': 'verified', 'verified_at': self.clock.isoformat(), 'verification': 'Private identity and complete streamed SHA256/MD5 readback'}]}
        for index, part in enumerate(self.manifest['parts']):
            part.update(name='offline-' + str(index), hashes={'size': 123 if index == 0 else 22, 'sha256': 'd'*64, 'md5': 'e'*32})
            part['verification_proof'] = {
                'schema_version': 1, 'method': 'private_identity_and_complete_streamed_sha256_md5',
                'verified_at': part['verified_at'], 'owner': self.config['owner'], 'folder_id': self.config['folder_id'],
                'metadata': {'id': part['remote_id'], 'name': part['name'], 'parent_ids': [self.config['folder_id']],
                             'size': part['hashes']['size'], 'permissions': [{'type': 'user', 'role': 'owner', 'emailAddress': self.config['owner']}]},
                'fetch_identity': {'id': part['remote_id'], 'parent_ids': [self.config['folder_id']], 'file_size_bytes': part['hashes']['size']},
                'readback': dict(part['hashes']), 'expected': dict(part['hashes'])}
        self.library = SimpleNamespace(
            _manifest=lambda value: copy.deepcopy(self.manifest),
            _verified=self.verify_manifest,
            alias_covered=Mock(return_value=True),
            manifest_path=lambda value: self.root / 'storage/library/objects' / value / 'manifest.json')
        C.write(self.library.manifest_path(self.row['sha256']), self.manifest)
        self.output = {'status': 'verified', 'mode': 'ingest_batch', 'assets': [self.asset_result()],
                       'verifiedBytes': 123, 'restoredBytes': 0, 'reason': 'Synthetic verification'}
        self.worker.return_value = copy.deepcopy(self.output)
        self.settings = {'model': 'offline-model'}

    def write_policy(self): C.write(self.root / 'storage/library-config.json', self.config)

    @staticmethod
    def verify_manifest(m):
        if m['status'] != 'verified' or not m['parts'][-1].get('sidecar') or any(p['status'] != 'verified' for p in m['parts']):
            raise ValueError('Incomplete synthetic manifest')

    def asset_result(self):
        return {'sha256': self.row['sha256'], 'manifestPath': str(self.library.manifest_path(self.row['sha256'])),
                'status': 'verified', 'remoteIds': ['rawRemoteId123', 'sidecarRemoteId123'],
                'verifiedParts': 2, 'verifiedBytes': 123, 'cachePath': '', 'reason': 'Synthetic'}

    def test_disabled_config_starts_no_worker(self):
        self.config['enabled'] = False; self.write_policy()
        self.assertEqual(L.maintenance(self.settings)['status'], 'DISABLED')
        self.worker.assert_not_called()

    def test_missing_authorization_starts_no_worker(self):
        self.config['authorized'] = False; self.write_policy()
        self.assertEqual(L.prearchive(Path(self.temp.name), self.settings)['status'], 'DISABLED')
        self.worker.assert_not_called()

    def test_hard_asset_and_byte_limits(self):
        for key, value in [('batch_assets', 5), ('batch_assets', True), ('batch_bytes', 512*1024**2 + 1)]:
            with self.subTest(key=key, value=value):
                prior = self.config[key]; self.config[key] = value; self.write_policy()
                with self.assertRaises(ValueError): L.policy()
                self.config[key] = prior

    def test_batch_deduplicates_and_never_exceeds_bounds(self):
        rows = [dict(self.row, id=str(i), sha256=str(i)*64, size=180*1024**2) for i in range(1, 7)]
        selected, oversized = L.batch(rows + [rows[0]], self.config)
        self.assertEqual(len(selected), 2)
        self.assertEqual(sum(r['size'] for r in selected), 360*1024**2)
        self.assertEqual(oversized, [])

    def test_oversized_original_is_not_selected(self):
        selected, oversized = L.batch([dict(self.row, size=513*1024**2)], self.config)
        self.assertEqual(selected, [])
        self.assertEqual(oversized, [self.row['id']])

    def test_success_is_bound_to_actual_complete_manifest(self):
        self.assertEqual(L.validate_worker(self.output, [self.row], self.library), 123)

    def test_forged_worker_evidence_rejected(self):
        variants = [('sha256', 'c'*64), ('manifestPath', '/unrelated/manifest.json'),
                    ('verifiedParts', 1), ('verifiedBytes', 122), ('cachePath', '/unrelated'),
                    ('remoteIds', ['inventedId']), ('status', 'held')]
        for key, value in variants:
            with self.subTest(key=key):
                result = copy.deepcopy(self.output); result['assets'][0][key] = value
                with self.assertRaises(ValueError): L.validate_worker(result, [self.row], self.library)

    def test_forged_top_level_bytes_rejected(self):
        for changes in ({'verifiedBytes': 124}, {'restoredBytes': 1}, {'restoredBytes': False}, {'mode': 'restore_asset'}, {'assets': []}):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError): L.validate_worker(dict(self.output, **changes), [self.row], self.library)

    def test_stale_or_future_readback_rejected(self):
        for minutes in (-31, 1):
            with self.subTest(minutes=minutes):
                self.manifest['parts'][0]['verified_at'] = (self.clock + timedelta(minutes=minutes)).isoformat()
                self.manifest['parts'][0]['verification_proof']['verified_at'] = self.manifest['parts'][0]['verified_at']
                with self.assertRaises(ValueError): L.validate_worker(self.output, [self.row], self.library)

    def test_wrong_owner_parent_or_incomplete_sidecar_rejected(self):
        original = copy.deepcopy(self.manifest)
        for key, value in [('owner', 'other@example.test'), ('folder_id', 'otherPrivateFolder'), ('status', 'uploaded')]:
            with self.subTest(key=key):
                self.manifest = dict(original, **{key: value})
                with self.assertRaises(ValueError): L.validate_worker(self.output, [self.row], self.library)
        self.manifest = copy.deepcopy(original); self.manifest['parts'][-1]['status'] = 'uploaded'
        with self.assertRaises(ValueError): L.validate_worker(self.output, [self.row], self.library)

    def test_missing_cloud_provenance_blocks_cleanup(self):
        self.library.alias_covered.return_value = False
        with self.assertRaises(ValueError): L.remote_manifest(self.library, self.row, fresh=True, covered=True)

    def test_missing_or_forged_measured_remote_proof_is_rejected(self):
        original = copy.deepcopy(self.manifest)
        mutations = [lambda part: part.pop('verification_proof'),
                     lambda part: part['verification_proof']['metadata'].update(shared=True),
                     lambda part: part['verification_proof']['metadata'].update(permissions=[]),
                     lambda part: part['verification_proof']['readback'].update(sha256='f'*64),
                     lambda part: part['verification_proof'].update(method='size_only'),
                     lambda part: part.update(verification='Upload response only')]
        for change in mutations:
            self.manifest = copy.deepcopy(original)
            change(self.manifest['parts'][0])
            with self.assertRaises(ValueError): L.validate_worker(self.output, [self.row], self.library)

    def test_worker_receives_one_bounded_allowance_and_exact_provenance(self):
        result = L.ingest([self.row], 'legacy_migration', self.library, self.settings)
        self.assertEqual(result['status'], 'VERIFIED')
        args = self.worker.call_args.args
        self.assertEqual(args[3:6], ('offline-model', 'high', 20))
        self.assertEqual(args[6], self.root / 'storage/library-worker-output.schema.json')
        context = json.loads(args[0].split('PARENT CONTEXT:\n')[1])
        self.assertEqual(context['candidates'][0]['expectedSha256'], self.row['sha256'])
        self.assertEqual(C.read(context['candidates'][0]['provenancePath']), self.row['libraryProvenance'])
        self.assertFalse(context['sourceEvictionAllowed'])
        self.assertTrue(context['requireFreshReadback'])
        self.assertTrue(context['requireMeasuredPrivateReadbackProof'])

    def test_raw_private_log_and_result_are_ram_only_and_removed(self):
        paths = []
        def worker(prompt, output, log, *args):
            paths.extend([output, log])
            self.assertEqual(output.parent.parent, L.RAM_ROOT)
            log.write_text('https://private-transient-download.example.test/?token=secret')
            result = copy.deepcopy(self.output)
            result['reason'] = 'https://private-transient-download.example.test/?token=secret'
            result['assets'][0]['reason'] = result['reason']
            C.write(output, result)
            return result
        self.worker.side_effect = worker
        result = L.ingest([self.row], 'legacy_migration', self.library, self.settings)
        durable = C.read(result['workerResult'])
        self.assertNotIn('private-transient', json.dumps(durable))
        self.assertTrue(all(not path.exists() for path in paths))
        self.assertFalse((Path(result['workerResult']).parent / 'worker.log').exists())

    def test_failed_private_result_is_never_persisted(self):
        paths = []
        def worker(prompt, output, log, *args):
            paths.extend([output, log])
            result = dict(self.output, status='held', reason='https://private-download.example.test')
            C.write(output, result)
            return result
        self.worker.side_effect = worker
        result = L.work_batch([self.row], 'legacy_migration', self.library, self.settings, self.config)
        self.assertEqual(result['status'], 'HELD')
        self.assertTrue(all(not path.exists() for path in paths))
        self.assertEqual(list((self.root / 'storage/library-runs').glob('*/result.json')), [])
        self.assertNotIn('private-download', json.dumps(C.read(self.root / 'state/library-maintenance.json')))

    def test_insufficient_ram_holds_before_worker(self):
        with patch.object(L.shutil, 'disk_usage', return_value=SimpleNamespace(free=1)):
            result = L.work_batch([self.row], 'legacy_migration', self.library, self.settings, self.config)
        self.assertEqual(result['status'], 'HELD')
        self.worker.assert_not_called()

    def test_owned_ram_log_is_bounded_while_worker_runs(self):
        def worker(prompt, output, log, *args):
            with log.open('ab') as handle: handle.truncate(L.LOG_BYTES + 1024)
            time.sleep(.4)
            self.assertLessEqual(log.stat().st_size, L.LOG_BYTES)
            return copy.deepcopy(self.output)
        self.worker.side_effect = worker
        self.assertEqual(L.ingest([self.row], 'legacy_migration', self.library, self.settings)['status'], 'VERIFIED')

    def test_ambiguous_attempt_holds_without_worker(self):
        self.manifest['parts'][0].update(upload_attempt_at=self.clock.isoformat(), remote_id=None)
        result = L.work_batch([self.row], 'legacy_migration', self.library, self.settings, self.config)
        self.assertEqual(result['status'], 'HELD')
        self.worker.assert_not_called()
        self.notify.assert_called_once()
        again = L.work_batch([self.row], 'legacy_migration', self.library, self.settings, self.config)
        self.assertEqual(again['status'], 'HELD')
        L.work_batch([self.row], 'legacy_migration', self.library, self.settings, self.config)
        self.notify.assert_called_once()

    def test_failed_worker_retains_hold_and_never_blindly_replays(self):
        self.worker.side_effect = RuntimeError('Private transport URL should not be reported')
        result = L.work_batch([self.row], 'legacy_migration', self.library, self.settings, self.config)
        self.assertEqual(result['status'], 'HELD')
        self.assertNotIn('Private transport', json.dumps(result))
        L.work_batch([self.row], 'legacy_migration', self.library, self.settings, self.config)
        self.worker.assert_called_once()

    def test_maintenance_eviction_uses_canonical_migration_guard(self):
        directory = self.root / 'storage/library-migrations'; directory.mkdir()
        C.write(directory / (self.row['id'] + '.json'), {})
        migration = SimpleNamespace(STATE=directory, load=lambda value: dict(self.row, status='QUEUED'),
                                    check_row=Mock(), evict=Mock(return_value={'reclaimedBytes': 123}))
        with patch.object(L, 'modules', return_value=(self.library, migration)):
            result = L.maintenance(self.settings)
        self.assertEqual(result['status'], 'LIBRARY_MAINTAINED')
        self.assertEqual(result['reclaimedBytes'], 123)
        migration.evict.assert_called_once_with(self.row['id'], archive_lock_held=True)
        self.worker.assert_not_called()

    def test_busy_migration_defers_without_transfer_or_unlink(self):
        directory = self.root / 'storage/library-migrations'; directory.mkdir()
        C.write(directory / (self.row['id'] + '.json'), {})
        migration = SimpleNamespace(STATE=directory, load=lambda value: dict(self.row, status='QUEUED'),
                                    check_row=Mock(), evict=Mock(side_effect=ValueError('producer busy')))
        with patch.object(L, 'modules', return_value=(self.library, migration)):
            result = L.maintenance(self.settings)
        self.assertEqual(result['status'], 'DEFERRED')
        self.assertEqual(result['reclaimedBytes'], 0)
        self.worker.assert_not_called()

    def test_busy_canonical_work_does_not_refresh_completed_objects(self):
        directory = self.root / 'storage/library-migrations'; directory.mkdir()
        C.write(directory / (self.row['id'] + '.json'), {})
        self.manifest['parts'][0]['verified_at'] = (self.clock - timedelta(hours=1)).isoformat()
        self.manifest['parts'][0]['verification_proof']['verified_at'] = self.manifest['parts'][0]['verified_at']
        migration = SimpleNamespace(STATE=directory, load=lambda value: dict(self.row, status='QUEUED'),
                                    check_row=Mock(), evict=Mock())
        with patch.object(L, 'modules', return_value=(self.library, migration)), patch.object(L, 'cleanup_available', return_value=False):
            result = L.maintenance(self.settings)
        self.assertEqual(result['status'], 'DEFERRED')
        self.worker.assert_not_called()
        migration.evict.assert_not_called()

    def test_uncaptured_objects_take_priority_over_busy_completed_queue(self):
        directory = self.root / 'storage/library-migrations'; directory.mkdir()
        next_row = dict(self.row, id='c'*64, sha256='d'*64, originalPath='/offline/second/source.mp4')
        for row in [self.row, next_row]: C.write(directory / (row['id'] + '.json'), {})
        rows = {self.row['id']: dict(self.row, status='QUEUED'), next_row['id']: dict(next_row, status='QUEUED')}
        first = self.library._manifest
        def manifest(value):
            if value == next_row['sha256']: raise FileNotFoundError('Synthetic unregistered object')
            return first(value)
        self.library._manifest = manifest
        migration = SimpleNamespace(STATE=directory, load=lambda value: rows[value], check_row=Mock(), evict=Mock())
        with patch.object(L, 'modules', return_value=(self.library, migration)), patch.object(L, 'cleanup_available', return_value=False), \
                patch.object(L, 'work_batch', return_value={'status': 'HELD'}) as transfer:
            L.maintenance(self.settings)
        self.assertEqual(transfer.call_args.args[0], [dict(next_row, status='QUEUED')])
        migration.evict.assert_not_called()

    def test_immutable_sidecar_provenance_hold_never_replays_worker(self):
        directory = self.root / 'storage/library-migrations'; directory.mkdir()
        C.write(directory / (self.row['id'] + '.json'), {})
        self.library.alias_covered.return_value = False
        migration = SimpleNamespace(STATE=directory, load=lambda value: dict(self.row, status='QUEUED'),
                                    check_row=Mock(), evict=Mock())
        with patch.object(L, 'modules', return_value=(self.library, migration)):
            for _ in range(3):
                self.assertEqual(L.maintenance(self.settings)['status'], 'HELD')
        self.worker.assert_not_called()
        migration.evict.assert_not_called()
        self.notify.assert_called_once()

    def test_existing_project_archive_does_not_change_capture_contract(self):
        project = Path(self.temp.name) / 'remotion-auto-offline'; project.mkdir()
        C.write(project / 'ARCHIVE.json', {'synthetic': True})
        with patch.object(L, 'modules', return_value=(self.library, SimpleNamespace())):
            result = L.prearchive(project, self.settings)
        self.assertEqual(result['status'], 'PREARCHIVE_READY')
        self.worker.assert_not_called()

    def test_unsupported_derivatives_do_not_block_independent_project_archive(self):
        project = Path(self.temp.name) / 'remotion-auto-offline'; project.mkdir()
        C.write(project / 'research/sources.json', [{'file': 'public/clip.mp4'}])
        migration = SimpleNamespace(entries=lambda value: iter(value), safe_source=Mock(side_effect=ValueError('Unsupported derivative')), seal=Mock())
        with patch.object(L, 'modules', return_value=(self.library, migration)):
            result = L.prearchive(project, self.settings)
        self.assertEqual(result['status'], 'PREARCHIVE_READY')
        migration.seal.assert_not_called()
        self.worker.assert_not_called()

    def test_guarded_preflight_error_is_sanitized_and_notifies_once(self):
        action = Mock(side_effect=RuntimeError('https://private-signed-url.example.test'))
        for _ in range(3):
            result = L.guarded_call(action)
            self.assertEqual(result['status'], 'HELD')
            self.assertNotIn('private-signed', json.dumps(result))
        self.notify.assert_called_once()

    def test_worker_failure_never_calls_migration_eviction(self):
        directory = self.root / 'storage/library-migrations'; directory.mkdir()
        C.write(directory / (self.row['id'] + '.json'), {})
        self.manifest['parts'][0]['verified_at'] = (self.clock - timedelta(hours=1)).isoformat()
        self.manifest['parts'][0]['verification_proof']['verified_at'] = self.manifest['parts'][0]['verified_at']
        self.worker.side_effect = RuntimeError('Offline fail')
        migration = SimpleNamespace(STATE=directory, load=lambda value: dict(self.row, status='QUEUED'),
                                    check_row=Mock(), evict=Mock())
        with patch.object(L, 'modules', return_value=(self.library, migration)):
            result = L.maintenance(self.settings)
        self.assertEqual(result['status'], 'HELD')
        migration.evict.assert_not_called()

    def test_new_archive_waits_one_tick_after_library_transfer(self):
        project = Path(self.temp.name) / 'remotion-auto-offline'; project.mkdir()
        run = {'id': 'offline', 'projectPath': str(project), 'status': 'PUBLISHED_VERIFIED'}
        C.write(self.root / 'storage/policy.json', {})
        @contextlib.contextmanager
        def acquired(name): yield True
        with patch.object(C, 'assert_enabled', return_value=self.settings), patch.object(C, 'lock', acquired), \
                patch.object(C, 'runs', return_value=[run]), patch.object(A, 'eligible', return_value=True), \
                patch.object(L, 'prearchive', return_value={'status': 'VERIFIED'}) as prearchive:
            result = A.run_archive()
        self.assertEqual(result['status'], 'VERIFIED')
        prearchive.assert_called_once_with(project, self.settings)
        self.worker.assert_not_called()
        self.assertNotIn('archive', run)

    def test_legacy_maintenance_uses_existing_archive_invocation(self):
        C.write(self.root / 'storage/policy.json', {})
        @contextlib.contextmanager
        def acquired(name): yield True
        with patch.object(C, 'assert_enabled', return_value=self.settings), patch.object(C, 'lock', acquired), \
                patch.object(C, 'runs', return_value=[]), patch.object(L, 'maintenance', return_value={'status': 'LIBRARY_MAINTAINED'}) as maintenance:
            result = A.run_archive()
        self.assertEqual(result['status'], 'LIBRARY_MAINTAINED')
        maintenance.assert_called_once_with(self.settings)
        self.worker.assert_not_called()

    def test_stable_held_prearchive_does_not_block_independent_project_gate(self):
        first=Path(self.temp.name)/'remotion-auto-held';first.mkdir()
        second=Path(self.temp.name)/'remotion-auto-ready';second.mkdir()
        runs=[{'id':'held','projectPath':str(first),'status':'PUBLISHED_VERIFIED'},
              {'id':'ready','projectPath':str(second),'status':'PUBLISHED_VERIFIED'}]
        C.write(self.root/'storage/policy.json',{})
        (self.root/'storage/archive-worker-prompt.md').write_text('Offline exact archive')
        C.write(self.root/'storage/archive-worker-output.schema.json',{})
        held={'status':'HELD','reason':'An unchanged or ambiguous incomplete transfer needs reconciliation; no worker or upload replay'}
        @contextlib.contextmanager
        def acquired(name):yield True
        def completed(*args):
            mp=self.root/'storage/archives'/second.name/'manifest.json'
            C.write(mp,{'status':'verified','parts':[{'status':'verified','remote_id':'known','verified_at':self.clock.isoformat()}],
                        'publication':{'video':'output/reel.mp4'},'files':[{'path':'output/reel.mp4','offloaded_at':self.clock.isoformat()}],
                        'cleanup':{'performed':True}})
            return {'status':'offloaded','projectPath':str(second),'manifestPath':str(mp),'remoteIds':['known'],
                    'verifiedParts':1,'releasedLocalBytes':10}
        self.worker.side_effect=completed
        with patch.object(C,'assert_enabled',return_value=self.settings),patch.object(C,'lock',acquired), \
                patch.object(C,'runs',return_value=runs),patch.object(A,'eligible',return_value=True), \
                patch.object(L,'prearchive',side_effect=[held,{'status':'PREARCHIVE_READY'}]) as intake:
            result=A.run_archive()
        self.assertEqual(result['status'],'complete');self.assertNotIn('archive',runs[0])
        self.assertEqual(intake.call_args_list[0].args[0],first)
        self.assertEqual(intake.call_args_list[1].args[0],second)
        self.worker.assert_called_once();self.assertIn('canonicalArchiveLockHeld',self.worker.call_args.args[0])

    def test_second_project_library_transfer_still_consumes_tick(self):
        projects=[Path(self.temp.name)/('remotion-auto-'+str(i)) for i in range(2)]
        for p in projects:p.mkdir()
        runs=[{'id':str(i),'projectPath':str(p),'status':'PUBLISHED_VERIFIED'} for i,p in enumerate(projects)]
        C.write(self.root/'storage/policy.json',{})
        @contextlib.contextmanager
        def acquired(name):yield True
        held={'status':'HELD','reason':'An unchanged or ambiguous incomplete transfer needs reconciliation; no worker or upload replay'}
        with patch.object(C,'assert_enabled',return_value=self.settings),patch.object(C,'lock',acquired), \
                patch.object(C,'runs',return_value=runs),patch.object(A,'eligible',return_value=True), \
                patch.object(L,'prearchive',side_effect=[held,{'status':'VERIFIED'}]):
            self.assertEqual(A.run_archive()['status'],'VERIFIED')
        self.worker.assert_not_called()
        self.assertTrue(all('archive' not in r for r in runs))

    def test_new_unknown_library_failure_is_not_skipped_or_replayed(self):
        projects=[Path(self.temp.name)/('remotion-auto-'+str(i)) for i in range(2)]
        for p in projects:p.mkdir()
        runs=[{'id':str(i),'projectPath':str(p),'status':'PUBLISHED_VERIFIED'} for i,p in enumerate(projects)]
        C.write(self.root/'storage/policy.json',{})
        @contextlib.contextmanager
        def acquired(name):yield True
        with patch.object(C,'assert_enabled',return_value=self.settings),patch.object(C,'lock',acquired), \
                patch.object(C,'runs',return_value=runs),patch.object(A,'eligible',return_value=True), \
                patch.object(L,'prearchive',return_value={'status':'HELD','reason':'Library worker exact evidence failed'}) as intake:
            self.assertEqual(A.run_archive()['status'],'HELD')
        intake.assert_called_once();self.worker.assert_not_called()

    def test_all_stable_held_projects_keep_own_requirements_no_archive_worker(self):
        project=Path(self.temp.name)/'remotion-auto-held';project.mkdir()
        run={'id':'held','projectPath':str(project),'status':'PUBLISHED_VERIFIED'}
        C.write(self.root/'storage/policy.json',{})
        @contextlib.contextmanager
        def acquired(name):yield True
        held={'status':'HELD','reason':'An unchanged or ambiguous incomplete transfer needs reconciliation; no worker or upload replay'}
        with patch.object(C,'assert_enabled',return_value=self.settings),patch.object(C,'lock',acquired), \
                patch.object(C,'runs',return_value=[run]),patch.object(A,'eligible',return_value=True), \
                patch.object(L,'prearchive',return_value=held):
            result=A.run_archive()
        self.assertEqual(result['status'],'HELD_PREARCHIVE');self.assertEqual(result['runIds'],['held'])
        self.assertNotIn('archive',run);self.worker.assert_not_called()

    def test_only_verified_measured_ctime_drift_can_reenter_held_archive(self):
        project=Path(self.temp.name)/'remotion-auto-ctime';project.mkdir()
        run={'id':'ctime','projectPath':str(project),'status':'PUBLISHED_VERIFIED','archive':{'status':'held','reason':'unchanged prior hold'}}
        mp=self.root/'storage/archives'/project.name/'manifest.json'
        C.write(mp,{'status':'verified','files':[{'path':'output/reel.mp4'}],
                    'publication':{'video':'output/reel.mp4','published_at':(self.clock-timedelta(days=3)).isoformat()},'cleanup':{'performed':True}})
        policy={'retain_final_hours':48,'pressure_offload_enabled':False}
        helper=SimpleNamespace(ctime_reconciliation_plan=Mock())
        with patch.object(C,'WORK',Path(self.temp.name)),patch.object(C,'module',return_value=helper):
            helper.ctime_reconciliation_plan.return_value={'status':'CTIME_ONLY_DRIFT'}
            self.assertTrue(A.eligible(run,policy))
            helper.ctime_reconciliation_plan.assert_called_with(project,C.read(mp),require_fresh=False)
            helper.ctime_reconciliation_plan.return_value={'status':'UNCHANGED'}
            self.assertFalse(A.eligible(run,policy))
            helper.ctime_reconciliation_plan.side_effect=ValueError('actual byte/identity change')
            self.assertFalse(A.eligible(run,policy))
        self.assertEqual(run['archive'],{'status':'held','reason':'unchanged prior hold'})


if __name__ == '__main__': unittest.main()
