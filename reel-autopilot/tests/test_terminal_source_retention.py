"""Real temporary files, locks, leases and restore copies; no cloud actions."""
import contextlib
import errno
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
import mmap
import os
import sys
import signal
import subprocess
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import fcntl

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


T = load('terminal_retention_test_adapter', ROOT / 'scripts/terminal_source_retention.py')
H = load('terminal_retention_existing_fixtures', ROOT / 'storage/test_library_migration.py')
M = H.M
A = M.ARCHIVE
CORE = load('terminal_retention_core_provenance', ROOT / 'storage/library.py')


class TerminalRetentionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.work = Path(self.temporary.name)
        self.root = self.work / 'reel-autopilot'
        self.storage = self.root / 'storage'
        self.storage.mkdir(parents=True, mode=0o700)
        self.rid = '20261015T000000Z'
        self.project = self.work / ('remotion-auto-terminal-test-' + self.rid)
        (self.project / 'public/source').mkdir(parents=True)
        self.source = self.project / 'public/source/original.mp4'
        self.content = b'original-source-with-real-byte-identity' * 250
        self.source.write_bytes(self.content)
        self.run_path = self.root / 'runs' / self.rid / 'run.json'
        self.run = {'id': self.rid, 'status': 'BLOCKED', 'producerPhaseActive': False,
                    'projectPath': str(self.project), 'failure': 'Unfinished producer QA',
                    'producerPhase': {'serviceMainPID': 2147483647}}
        M.save(self.run_path, self.run)
        M.save(self.project / 'research/sources.json', {'sources': [
            {'file': 'public/source/original.mp4', 'url': 'https://example.com/actual-source', 'sha256': M.sha(self.source)}]})
        M.save(self.root / 'state/publications.json', [])
        M.save(self.project / 'qa/original-blocked-review.json', {'status': 'BLOCKED', 'reason': 'Unresolved original concern'})
        (self.project / 'output').mkdir()
        (self.project / 'output/reel.mp4').write_bytes(b'protected final bytes')
        (self.project / 'output/cover.jpg').write_bytes(b'protected selected cover')
        (self.project / 'qa/partial-history.mp4').write_bytes(b'protected historical export')
        M.save(self.root / 'config/authorization.json', {'authorized': True, 'authorizedBy': 'Owner in test'})
        self.library_config = {'authorized': True, 'enabled': True, 'owner': 'owner@example.com',
            'folder_id': 'folder123', 'workspace': str(self.work), 'source_eviction_enabled': True,
            'direct_api_credentials_allowed': False, 'remote_deletion_allowed': False,
            'part_bytes': 90 * T.MIB, 'ram_reserve_bytes': 512 * T.MIB,
            'disk_reserve_bytes': 2 * T.MIB,
            'batch_assets': 4, 'batch_bytes': 512 * T.MIB}
        M.save(self.storage / 'library-config.json', self.library_config)
        self.control = SimpleNamespace(ROOT=self.root, WORK=self.work, NOW=lambda: datetime.now(timezone.utc),
            sha=M.sha, read=M.read,
            runs=lambda: [M.read(f) for f in sorted((self.root / 'runs').glob('*/run.json'))],
            publications=lambda: M.read(self.root / 'state/publications.json'))
        self.settings = {'enabled': True, 'terminalSourceRetentionEnabled': True}
        self.policy_record = {'schemaVersion': 1, 'kind': 'owner_terminal_source_retention', 'authorized': True,
            'authorizedBy': 'Owner in test', 'exactUserInstruction': 'Fix storage and continue Beatles automation',
            'requestedAt': datetime.now(timezone.utc).isoformat(), 'workspace': str(self.work), 'scope': T.SCOPE,
            'authorizationSha256': M.sha(self.root / 'config/authorization.json'),
            'libraryConfigSha256': M.sha(self.storage / 'library-config.json'),
            'maximumAssets': 4, 'maximumOriginalBytes': 512 * T.MIB, 'maximumPartBytes': 90 * T.MIB,
            'ramReserveBytes': 512 * T.MIB, 'allowSourceEviction': True,
            'allowPublication': False, 'allowQaChanges': False}
        self.save_policy()
        self.patches = [patch.object(M, 'WORK', self.work), patch.object(M, 'AUTOPILOT', self.root),
            patch.object(M, 'BASE', self.storage), patch.object(M, 'STATE', self.storage / 'library-migrations'),
            patch.object(A, 'WORK', self.work), patch.object(A, 'BASE', self.storage)]
        for item in self.patches:
            item.start(); self.addCleanup(item.stop)
        self.runner = SimpleNamespace(modules=lambda: (SimpleNamespace(provenance=CORE.provenance,
            manifest_path=lambda value: self.storage / 'test-verified-library' / value / 'manifest.json'), M),
            work_batch=Mock(return_value={'status': 'HELD', 'reason': 'offline test transfer hold'}),
            policy=lambda: self.library_config)
        rows, held = T.discover(self.control, self.runner, self.settings)
        self.assertEqual(len(rows), 1, held)
        self.row = rows[0]
        self.library = H.FakeLibrary(self.storage / 'test-verified-library', self.row, self.content)
        self.library.provenance = CORE.provenance
        self.library.alias_covered = CORE.alias_covered
        self.library.config = lambda require_remote=False: self.library_config
        self.library.manifest['hashes'] = self.row['hashes']
        self.refresh_proof()
        self.runner.modules = lambda: (self.library, M)
        self.original_preserved = {str(f): M.sha(f) for f in [self.run_path,
            self.project / 'research/sources.json', self.project / 'qa/original-blocked-review.json',
            self.project / 'output/reel.mp4', self.project / 'output/cover.jpg', self.project / 'qa/partial-history.mp4']}

    def save_policy(self):
        path = self.root / 'state/terminal-source-retention-policy.json'
        M.save(path, self.policy_record)
        self.settings['terminalSourceRetentionPolicySha256'] = M.sha(path)

    def refresh_proof(self):
        m = self.library.manifest
        sidecar = m['parts'][-1]
        sidecar['snapshot']['hashes'] = m['hashes']
        sidecar['hashes'] = A.digest([(json.dumps(sidecar['snapshot'], indent=2, ensure_ascii=False) + '\n').encode()])
        for part in m['parts']:
            proof = part['verification_proof']
            proof['metadata']['size'] = part['hashes']['size']
            proof['fetch_identity']['file_size_bytes'] = part['hashes']['size']
            proof['readback'] = proof['expected'] = dict(part['hashes'])
        self.library.write()

    def reject(self):
        with self.assertRaises((ValueError, OSError)):
            T.evict(self.control, self.runner, self.settings, self.row)
        self.assertEqual(self.source.read_bytes(), self.content)

    def test_default_off_never_discovers_or_starts_worker(self):
        self.assertEqual(T.maintenance(self.control, self.runner, {})['status'], 'DISABLED')
        self.runner.work_batch.assert_not_called()
        self.assertTrue(self.source.exists())

    def test_policy_must_be_private_exact_hash_bound_and_bounded(self):
        path = self.root / 'state/terminal-source-retention-policy.json'
        path.chmod(0o644)
        with self.assertRaises(ValueError):
            T.policy(self.control, self.settings)
        path.chmod(0o600)
        self.settings['terminalSourceRetentionPolicySha256'] = '0' * 64
        with self.assertRaises(ValueError):
            T.policy(self.control, self.settings)
        self.policy_record['maximumAssets'] = 5; self.save_policy()
        with self.assertRaises(ValueError):
            T.policy(self.control, self.settings)

    def test_verified_evict_and_exact_restore_preserve_all_evidence(self):
        out = T.evict(self.control, self.runner, self.settings, self.row)
        self.assertEqual(out['status'], 'SOURCE_OFFLOADED')
        self.assertFalse(out['publicationVerified'])
        self.assertFalse(self.source.exists())
        pointer = T._pointer(self.control, self.row)
        self.assertEqual(pointer.stat().st_mode & 0o777, 0o600)
        self.assertEqual(M.read(pointer)['libraryVerification']['sha256'], self.row['sha256'])
        restored = T.restore(self.control, self.runner, self.row)
        self.assertEqual(restored['status'], 'SOURCE_RESTORED')
        self.assertEqual(self.source.read_bytes(), self.content)
        self.assertEqual(self.source.stat().st_nlink, 1)
        self.assertEqual(self.source.stat().st_mode & 0o222, 0)
        for path, digest in self.original_preserved.items():
            self.assertEqual(M.sha(Path(path)), digest)
        self.assertEqual(M.read(self.run_path)['status'], 'BLOCKED')

    def test_source_absence_never_changes_failed_review_to_pass(self):
        T.evict(self.control, self.runner, self.settings, self.row)
        self.assertEqual(M.read(self.project / 'qa/original-blocked-review.json')['status'], 'BLOCKED')
        self.assertFalse((self.project / 'qa/autopilot-gate.json').exists())

    def test_active_ready_publishing_held_or_active_flag_protects_source(self):
        for status in ['READY', 'PRODUCING', 'REVIEWING', 'PUBLISHING', 'PUBLICATION_HELD', 'EDITORIAL_DEFERRED']:
            M.save(self.run_path, dict(self.run, status=status)); self.reject()
        M.save(self.run_path, dict(self.run, producerPhaseActive=True)); self.reject()

    def test_pending_owner_request_or_repair_protects_source(self):
        M.save(self.run_path, dict(self.run, repairRequested=True)); self.reject()
        M.save(self.run_path, self.run)
        M.save(self.root / 'state/owner-completion-requests' / (self.rid + '.json'),
               {'runId': self.rid, 'requestedAt': self.control.NOW().isoformat(),
                'expiresAt': (self.control.NOW() + timedelta(hours=1)).isoformat()})
        self.reject()

    def test_any_publication_reservation_or_attempt_protects_source(self):
        M.save(self.root / 'state/publications.json', [{'id': self.rid, 'status': 'PUBLICATION_HELD'}]); self.reject()
        M.save(self.root / 'state/publications.json', [])
        M.save(self.project / 'publish/facebook-upload-attempt.json', {'state': 'starting'}); self.reject()

    def test_story_or_archive_evidence_protects_source(self):
        f = self.root / 'runs' / self.rid / 'facebook-stories/attempt.json'
        M.save(f, {'state': 'starting'}); self.reject()
        f.unlink(); f.parent.rmdir()
        M.save(self.project / 'ARCHIVE.json', {'status': 'unknown'}); self.reject()

    def test_source_mutation_or_provenance_change_is_rejected(self):
        self.source.write_bytes(self.content + b'changed')
        with self.assertRaises(ValueError):
            T.evict(self.control, self.runner, self.settings, self.row)
        self.assertTrue(self.source.exists())
        self.source.write_bytes(self.content)
        M.save(self.project / 'research/sources.json', {'sources': []}); self.reject()

    def test_hardlink_and_symlink_are_never_candidates(self):
        alias = self.project / 'public/source/alias.mp4'
        os.link(self.source, alias)
        rows, _ = T.discover(self.control, self.runner, self.settings)
        self.assertEqual(rows, [])
        self.reject()
        alias.unlink()
        moved = self.project / 'public/source/moved.mp4'
        self.source.rename(moved); self.source.symlink_to(moved)
        rows, _ = T.discover(self.control, self.runner, self.settings)
        self.assertEqual(rows, [])

    def test_other_project_reference_or_retained_pin_protects_source(self):
        other = self.work / 'remotion-auto-other-20261015T010000Z'
        M.save(other / 'research/sources.json', {'sources': [{'file': str(self.source)}]})
        self.reject()
        (other / 'research/sources.json').unlink()
        M.save(self.root / 'state/retained-production-inputs.json', {'schemaVersion': 1, 'sources': [{'path': str(self.source)}]})
        self.reject()

    def test_manual_remotion_and_hyperframes_consumers_protect_source(self):
        for name in ['remotion-preserved-manual-project', 'hyperframes-preserved-manual-project']:
            with self.subTest(name=name):
                ledger = self.work / name / 'research/sources.json'
                M.save(ledger, {'sources': [{'file': str(self.source)}]})
                self.reject()
                ledger.unlink()

    def test_malformed_consumer_ledger_paths_or_collections_fail_closed(self):
        ledger = self.work / 'remotion-other-project/research/sources.json'
        for value in [{'sources': None}, {'sources': {'unknown': 23}}, {'sources': [23]},
                      {'sources': [{'file': 42}]}, 'unknown-ledger']:
            with self.subTest(value=value):
                M.save(ledger, value); self.reject()

    def test_ordinary_ledger_research_metadata_remains_discoverable(self):
        ledger = self.work / 'remotion-other-project/research/sources.json'
        M.save(ledger, {'sources': {'legacy-key': {'file': None, 'url': 'https://example.com/research-only'}},
                        'limitations': ['External film attribution is documented']})
        rows, held = T.discover(self.control, self.runner, self.settings)
        self.assertEqual(len(rows), 1, held)

    def test_protected_root_owned_consumer_is_read_only_inventory_only(self):
        other = self.work / 'remotion-root-owned-legacy'
        ledger = other / 'research/sources.json'
        M.save(ledger, {'sources': []}); other.chmod(0o755); ledger.chmod(0o644)
        original = Path.lstat
        def root_owned(path, *args, **kwargs):
            value = original(path, *args, **kwargs)
            if path in {other, ledger}:
                fields = list(value); fields[4] = 0; return os.stat_result(fields)
            return value
        with patch.object(Path, 'lstat', root_owned):
            T._no_references(self.control, self.source, self.project)
            M.save(ledger, {'sources': [{'file': str(self.source)}]}); ledger.chmod(0o644)
            self.reject()
            M.save(ledger, {'sources': []}); ledger.chmod(0o646)
            self.reject()
            ledger.chmod(0o644); other.chmod(0o775)
            self.reject()

    def test_partial_stale_private_owner_or_sidecar_proof_fails_closed(self):
        original = json.loads(json.dumps(self.library.manifest))
        changes = [lambda m: m['parts'][0].update(status='uploaded'),
                   lambda m: m['parts'][0].update(verified_at=(self.control.NOW() - timedelta(hours=2)).isoformat()),
                   lambda m: m.update(owner='another@example.com'),
                   lambda m: m['parts'][0]['verification_proof']['metadata'].update(shared=True),
                   lambda m: m['parts'][-1]['snapshot'].update(aliases=[])]
        for change in changes:
            with self.subTest(change=change):
                self.library.manifest = json.loads(json.dumps(original))
                change(self.library.manifest); self.library.write(); self.reject()

    def test_existing_writer_or_busy_canonical_lock_prevents_unlink(self):
        with self.source.open('r+b'):
            self.reject()
        for name in ['producer', 'publisher', 'archive', 'maintenance']:
            with self.subTest(name=name), (self.root / 'state' / (name + '.lock')).open('a+') as handle:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB); self.reject()

    def test_existing_reader_or_mmap_with_closed_descriptor_prevents_unlink(self):
        with self.source.open('rb'):
            self.reject()
        descriptor = os.open(self.source, os.O_RDONLY)
        mapping = mmap.mmap(descriptor, 0, access=mmap.ACCESS_READ)
        os.close(descriptor)
        try:
            self.reject()
            self.assertEqual(mapping[:len(self.content)], self.content)
        finally:
            mapping.close()

    def test_new_reader_breaks_exclusive_lease_and_preserves_prepared_pointer(self):
        saved = T._save
        previous = signal.getsignal(signal.SIGIO)
        def save_and_request_reader(path, value):
            saved(path, value)
            if value.get('status') == 'EVICTION_PREPARED':
                code = ('import os,sys\ntry: os.open(sys.argv[1],os.O_RDONLY|os.O_NONBLOCK)\n'
                        'except BlockingIOError: sys.exit(0)\nsys.exit(3)')
                result = subprocess.run([sys.executable, '-c', code, str(self.source)], capture_output=True, timeout=5)
                self.assertEqual(result.returncode, 0)
        with patch.object(T, '_save', side_effect=save_and_request_reader):
            self.reject()
        self.assertEqual(M.read(T._pointer(self.control, self.row))['status'], 'EVICTION_PREPARED')
        self.assertNotIn('reclaimedBytes', M.read(T._pointer(self.control, self.row)))
        self.assertEqual(signal.getsignal(signal.SIGIO), previous)
        self.assertFalse(A._LEASE_GUARD_ACTIVE)

    def test_replaced_source_path_is_not_unlinked_under_old_inode_lease(self):
        saved = T._save
        moved = self.source.with_name('preserved-original.mp4')
        def save_and_replace(path, value):
            saved(path, value)
            if value.get('status') == 'EVICTION_PREPARED':
                self.source.rename(moved); self.source.write_bytes(b'replacement must survive')
        with patch.object(T, '_save', side_effect=save_and_replace):
            with self.assertRaises((ValueError, OSError)):
                T.evict(self.control, self.runner, self.settings, self.row)
        self.assertEqual(moved.read_bytes(), self.content)
        self.assertEqual(self.source.read_bytes(), b'replacement must survive')
        self.assertEqual(M.read(T._pointer(self.control, self.row))['status'], 'EVICTION_PREPARED')

    def test_unsupported_exclusive_lease_or_changed_owner_keeps_source(self):
        original = fcntl.fcntl
        def unsupported(fd, operation, *args):
            if operation == fcntl.F_SETLEASE and args == (fcntl.F_WRLCK,):
                raise OSError(errno.EOPNOTSUPP, 'Exclusive source lease unsupported')
            return original(fd, operation, *args)
        with patch.object(T.fcntl, 'fcntl', side_effect=unsupported):
            self.reject()
        def owner_changed(fd, operation, *args):
            return 0 if operation == fcntl.F_GETOWN else original(fd, operation, *args)
        with patch.object(T.fcntl, 'fcntl', side_effect=owner_changed):
            self.reject()
        self.assertFalse(A._LEASE_GUARD_ACTIVE)

    def test_parent_archive_lock_is_supported_without_releasing_it(self):
        with (self.root / 'state/archive.lock').open('a+') as handle:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = T.evict(self.control, self.runner, self.settings, self.row, archive_lock_held=True)
            self.assertEqual(result['status'], 'SOURCE_OFFLOADED')
            with (self.root / 'state/archive.lock').open('a+') as other:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_unknown_run_or_uninspectable_process_protects_sources(self):
        unknown = self.root / 'runs/20261015T010000Z/run.json'
        M.save(unknown, {'id': '20261015T010000Z', 'status': 'UNKNOWN'})
        with self.assertRaises(ValueError):
            T.discover(self.control, self.runner, self.settings)
        self.reject()
        unknown.unlink()
        with patch.object(T, '_no_process', side_effect=ValueError('process table unavailable')):
            self.reject()

    def test_unbound_project_requires_original_result_and_explicit_run_provenance(self):
        unbound = dict(self.run); unbound.pop('projectPath')
        M.save(self.run_path, unbound)
        result_path = self.run_path.parent / 'producer-result.json'
        result = {'status': 'BLOCKED', 'reason': unbound['failure'], 'projectPath': str(self.project)}
        M.save(result_path, result)
        self.assertEqual(T.discover(self.control, self.runner, self.settings)[0], [])
        result['provenance'] = {'runId': self.rid}; M.save(result_path, result)
        rows, held = T.discover(self.control, self.runner, self.settings)
        self.assertEqual(len(rows), 1, held)
        self.assertEqual(rows[0]['producerResultSha256'], M.sha(result_path))

    def test_uncovered_large_aliases_do_not_starve_other_unique_sources(self):
        self.library.manifest['parts'][-1]['snapshot']['aliases'] = []
        self.refresh_proof()
        extra = self.project / 'public/source/second.mp4'; extra.write_bytes(b'smaller-unique-source')
        ledger = M.read(self.project / 'research/sources.json')
        ledger['sources'].append({'file': 'public/source/second.mp4', 'url': 'https://example.com/second-source', 'sha256': M.sha(extra)})
        M.save(self.project / 'research/sources.json', ledger)
        rows, held = T.discover(self.control, self.runner, self.settings)
        self.assertEqual([row['originalPath'] for row in rows], [str(extra)])
        self.assertTrue(any(row['reason'] == 'LIBRARY_RECONCILIATION_REQUIRED' for row in held))

    def test_backup_only_never_unlinks_and_records_real_proof(self):
        self.policy_record['allowSourceEviction'] = False; self.save_policy()
        result = T.maintenance(self.control, self.runner, self.settings)
        self.assertEqual(result['reclaimedBytes'], 0)
        self.assertEqual(M.read(T._pointer(self.control, self.row))['status'], 'BACKUP_VERIFIED')
        self.assertTrue(self.source.exists())
        self.runner.work_batch.assert_not_called()

    def test_canonical_state_mode_does_not_lose_successful_reclamation_receipt(self):
        (self.root / 'state').chmod(0o775)
        result = T.maintenance(self.control, self.runner, self.settings)
        self.assertEqual(result['status'], 'TERMINAL_SOURCES_MAINTAINED')
        self.assertGreater(result['reclaimedBytes'], 0)
        recorded = self.root / 'state/terminal-source-retention/last.json'
        self.assertEqual(M.read(recorded)['reclaimedBytes'], result['reclaimedBytes'])
        self.assertEqual(recorded.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.root / 'state').stat().st_mode & 0o777, 0o775)

    def test_uncovered_immutable_sidecar_is_durably_held_without_worker_replay(self):
        self.library.manifest['parts'][-1]['snapshot']['aliases'] = []
        self.refresh_proof()
        self.assertFalse(CORE.alias_covered(self.library.manifest, self.library.manifest['aliases'][0]))
        for _ in range(2):
            result = T.maintenance(self.control, self.runner, self.settings)
            self.assertEqual(result['status'], 'TERMINAL_SOURCE_RETENTION_HELD')
            self.assertEqual(result['reclaimedBytes'], 0)
            self.assertEqual(M.read(T._pointer(self.control, self.row))['status'], 'BACKUP_RECONCILIATION_HELD')
        self.runner.work_batch.assert_not_called()
        self.assertEqual(self.source.read_bytes(), self.content)

    def test_transfer_hold_never_becomes_verified_or_replays_itself(self):
        self.library.manifest['parts'][0]['status'] = 'uploaded'; self.library.write()
        result = T.maintenance(self.control, self.runner, self.settings)
        self.assertEqual(result['status'], 'HELD')
        self.assertEqual(self.runner.work_batch.call_count, 1)
        self.assertEqual(M.read(T._pointer(self.control, self.row))['status'], 'BACKUP_PENDING')
        self.assertTrue(self.source.exists())

    def test_restore_never_overwrites_existing_bytes(self):
        T.evict(self.control, self.runner, self.settings, self.row)
        self.source.write_bytes(b'new bytes must survive')
        with self.assertRaises(ValueError):
            T.restore(self.control, self.runner, self.row)
        self.assertEqual(self.source.read_bytes(), b'new bytes must survive')

    def test_restore_destination_copy_preserves_configured_disk_reserve(self):
        T.evict(self.control, self.runner, self.settings, self.row)
        free = self.row['size'] + self.library_config['disk_reserve_bytes'] - 1
        with patch.object(T.shutil, 'disk_usage', return_value=SimpleNamespace(free=free)):
            with self.assertRaisesRegex(ValueError, 'disk reserve'):
                T.restore(self.control, self.runner, self.row)
        self.assertFalse(self.source.exists())
        self.assertEqual(list(self.source.parent.glob('.terminal-source-*')), [])
        self.assertEqual(M.read(T._pointer(self.control, self.row))['status'], 'SOURCE_OFFLOADED')


class ExistingArchiveHookTests(unittest.TestCase):
    def fixture(self, settings, outcome):
        terminal = SimpleNamespace(maintenance=Mock(return_value=outcome))
        control = SimpleNamespace(ROOT=Path('/offline/autopilot'), assert_enabled=lambda: settings,
            lock=lambda name: contextlib.nullcontext(True), read=lambda path: {}, runs=lambda: [],
            module=Mock(return_value=terminal))
        library = SimpleNamespace(guarded_call=Mock(return_value={'status': 'DISABLED'}), maintenance=Mock())
        with patch.dict(sys.modules, {'control': control, 'library_runner': library}):
            runner = load('terminal_retention_archive_hook_fixture', ROOT / 'scripts/archive_runner.py')
        return runner, control, library, terminal

    def test_existing_archive_path_remains_unchanged_when_default_off(self):
        runner, control, library, terminal = self.fixture({'enabled': True}, {'status': 'unexpected'})
        self.assertEqual(runner.run_archive(), {'status': 'NO_ARCHIVE_DUE'})
        control.module.assert_not_called(); terminal.maintenance.assert_not_called()
        library.guarded_call.assert_called_once_with(library.maintenance, {'enabled': True})

    def test_opted_in_adapter_uses_parent_archive_lock_and_same_worker_chain(self):
        settings = {'enabled': True, 'terminalSourceRetentionEnabled': True}
        outcome = {'status': 'TERMINAL_SOURCES_MAINTAINED', 'reclaimedBytes': 1024}
        runner, control, library, terminal = self.fixture(settings, outcome)
        self.assertEqual(runner.run_archive(), outcome)
        terminal.maintenance.assert_called_once_with(control, library, settings, archive_lock_held=True)
        library.guarded_call.assert_not_called()

    def test_guard_failure_does_not_fall_through_to_another_worker(self):
        runner, _, library, terminal = self.fixture({'terminalSourceRetentionEnabled': True}, {})
        terminal.maintenance.side_effect = ValueError('Offline guard rejection')
        self.assertEqual(runner.run_archive()['status'], 'TERMINAL_SOURCE_RETENTION_HELD')
        library.guarded_call.assert_not_called()


if __name__ == '__main__':
    unittest.main()
