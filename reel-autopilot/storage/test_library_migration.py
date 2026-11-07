"""Safety regressions using real local locks/leases, no cloud or public actions."""
import contextlib
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('fls_library_migration_tests', Path(__file__).with_name('library_migration.py'))
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)


class FakeLibrary:
    def __init__(self, root, row, content):
        self.root, self.row, self.content = root, row, content
        self.object = root / row['sha256']
        self.object.mkdir(parents=True)
        self.cache = root / 'cache.mp4'
        self.cache.write_bytes(content); self.cache.chmod(0o444)
        stamp = datetime.now(timezone.utc).isoformat()
        part = {'index': 1, 'name': 'raw', 'status': 'verified', 'remote_id': 'raw123', 'hashes': {'size': len(content), 'sha256': row['sha256'], 'md5': hashlib.md5(content).hexdigest()}, 'verified_at': stamp, 'verification': 'Private identity and complete streamed SHA256/MD5 readback'}
        sidecar = dict(part, index=2, sidecar=True, remote_id='meta123', hashes={'size': 123, 'sha256': 'a' * 64})
        aliases = [{'path': row['originalPath'], 'signature': row['signature'], 'provenance': row['libraryProvenance']}]
        sidecar['snapshot'] = {'asset_id': row['sha256'], 'hashes': {'sha256': row['sha256'], 'size': row['size']}, 'owner': 'owner@example.com', 'folder_id': 'folder123', 'aliases': json.loads(json.dumps(aliases))}
        sidecar['hashes'] = M.ARCHIVE.digest([(json.dumps(sidecar['snapshot'], indent=2, ensure_ascii=False) + '\n').encode()])
        self.manifest = {'status': 'verified', 'asset_id': row['sha256'], 'hashes': {'sha256': row['sha256'], 'size': row['size']}, 'owner': 'owner@example.com', 'folder_id': 'folder123', 'parts': [part, sidecar], 'aliases': aliases}
        for p in self.manifest['parts']:
            p['verification_proof'] = {'schema_version': 1, 'method': 'private_identity_and_complete_streamed_sha256_md5',
                'verified_at': p['verified_at'], 'owner': 'owner@example.com', 'folder_id': 'folder123',
                'metadata': {'id': p['remote_id'], 'name': p['name'], 'parent_ids': ['folder123'], 'size': p['hashes']['size'], 'shared': False,
                             'permissions': [{'type': 'user', 'role': 'owner', 'emailAddress': 'owner@example.com'}]},
                'fetch_identity': {'id': p['remote_id'], 'parent_ids': ['folder123'], 'file_size_bytes': p['hashes']['size']},
                'readback': p['hashes'], 'expected': p['hashes']}
        self.write()

    def write(self): M.save(self.manifest_path(self.row['sha256']), self.manifest)
    def _manifest(self, value): return M.read(self.manifest_path(value))
    def manifest_path(self, value): return self.root / value / 'manifest.json'
    def config(self, require_remote=False): return {'owner': 'owner@example.com', 'folder_id': 'folder123'}
    @contextlib.contextmanager
    def locked(self):
        with (self.root / '.lock').open('a+') as handle:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield
    def finish_restore(self, value): return {'status': 'cached_verified', 'asset_id': value, 'path': str(self.cache)}


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.work = Path(self.temp.name)
        self.a = self.work / 'reel-autopilot'
        self.base = self.a / 'storage'
        self.base.mkdir(parents=True)
        (self.a / 'state').mkdir(); (self.a / 'runs').mkdir()
        self.patches = [patch.object(M, 'WORK', self.work), patch.object(M, 'AUTOPILOT', self.a), patch.object(M, 'BASE', self.base), patch.object(M, 'STATE', self.base / 'library-migrations')]
        for p in self.patches: p.start()
        self.project = self.work / 'remotion-old-story-20260901'
        (self.project / 'source').mkdir(parents=True)
        (self.project / 'research').mkdir(); (self.project / 'publish').mkdir(); (self.project / 'qa').mkdir()
        self.path = self.project / 'source/native.mp4'
        self.content = b'actual-original-source-bytes' * 300
        self.path.write_bytes(self.content)
        M.save(self.project / 'research/sources.json', {'sources': [{'file': 'source/native.mp4', 'url': 'https://example.com/original', 'sourceOffsetSeconds': 99, 'sha256': M.sha(self.path)}]})
        M.save(self.project / 'publish/final-receipt.json', {'status': 'PUBLISHED_VERIFIED', 'sha256': 'f' * 64})
        (self.project / 'qa/preserved.txt').write_text('unchanged evidence')
        M.save(self.base / 'library-config.json', {'authorized': True, 'source_eviction_enabled': True})
        self.row = M.seal(self.path)
        M.save(M.row_path(self.row['id']), self.row)
        self.library = FakeLibrary(self.base / 'remote-library', self.row, self.content)

    def tearDown(self):
        for p in reversed(self.patches): p.stop()
        self.temp.cleanup()

    def run_record(self, status='READY', **fields):
        folder = self.a / 'runs/20261004T000000Z'; folder.mkdir(exist_ok=True)
        M.save(folder / 'run.json', dict(id=folder.name, status=status, projectPath=str(self.project), **fields))

    def rejects(self, operation=None):
        with self.assertRaises((ValueError, OSError)):
            (operation or (lambda: M.evict(self.row['id'], library=self.library)))()
        self.assertTrue(self.path.exists())
        self.assertEqual(self.path.read_bytes(), self.content)

    def test_verified_evict_and_exact_readonly_restore_preserve_evidence(self):
        receipt_before = M.sha(self.project / 'publish/final-receipt.json')
        result = M.evict(self.path, library=self.library)
        self.assertEqual(result['status'], 'OFFLOADED'); self.assertFalse(self.path.exists())
        pointer = M.load(self.row['id'])
        self.assertEqual(pointer['libraryVerification']['sha256'], self.row['sha256'])
        restored = M.restore(self.row['id'], library=self.library)
        self.assertEqual(restored['status'], 'RESTORED')
        self.assertEqual(self.path.read_bytes(), self.content)
        self.assertEqual(self.path.stat().st_nlink, 1)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode) & 0o222, 0)
        self.assertEqual(M.sha(self.project / 'publish/final-receipt.json'), receipt_before)
        self.assertEqual((self.project / 'qa/preserved.txt').read_text(), 'unchanged evidence')

    def test_active_ready_publishing_and_held_runs_protect_sources(self):
        for status in ['PRODUCING', 'REVIEWING', 'READY', 'PUBLISHING', 'PUBLICATION_HELD', 'BLOCKED']:
            with self.subTest(status=status):
                self.run_record(status); self.rejects()

    def test_active_producer_flag_protects_even_published_run(self):
        self.run_record('PUBLISHED_VERIFIED', producerPhaseActive=True); self.rejects()

    def test_changed_local_content_identity_is_never_evicted(self):
        self.path.write_bytes(self.content + b'changed')
        with self.assertRaises(ValueError): M.evict(self.row['id'], library=self.library)
        self.assertEqual(self.path.read_bytes(), self.content + b'changed')

    def test_changed_source_provenance_is_never_evicted(self):
        M.save(self.project / 'research/sources.json', {'sources': []}); self.rejects()

    def test_changed_publication_receipt_is_never_evicted(self):
        M.save(self.project / 'publish/final-receipt.json', {'status': 'PUBLISHED_VERIFIED', 'extra': 1}); self.rejects()

    def test_hardlinked_source_is_protected(self):
        os.link(self.path, self.project / 'source/alias.mp4'); self.rejects()

    def test_nonowned_project_is_protected(self):
        with patch.object(M.os, 'geteuid', return_value=os.geteuid() + 1):
            self.rejects()

    def test_source_symlink_is_protected(self):
        target = self.project / 'source/target.mp4'
        self.path.rename(target); self.path.symlink_to(target)
        self.rejects()

    def test_symlinked_source_parent_is_protected(self):
        actual = self.project / 'real-source'; self.path.parent.rename(actual)
        (self.project / 'source').symlink_to(actual, target_is_directory=True); self.rejects()

    def test_busy_canonical_lock_protects_source(self):
        for name in ['producer', 'publisher', 'archive', 'maintenance']:
            with self.subTest(name=name), (self.a / 'state' / (name + '.lock')).open('a+') as fd:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB); self.rejects()

    def test_parent_owned_archive_lock_option_avoids_relocking(self):
        with (self.a / 'state/archive.lock').open('a+') as fd:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(M.evict(self.row['id'], library=self.library, archive_lock_held=True)['status'], 'OFFLOADED')

    def test_busy_library_or_object_lock_protects_source(self):
        for path in [self.library.root / '.lock', self.library.object / '.migration.lock']:
            with self.subTest(path=path), path.open('a+') as fd:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB); self.rejects()

    def test_existing_writer_prevents_kernel_lease_and_unlink(self):
        with self.path.open('r+b'):
            self.rejects()

    def test_unverified_raw_sidecar_and_wrong_folder_protect_sources(self):
        original = json.loads(json.dumps(self.library.manifest))
        for mutation in ['raw', 'sidecar', 'missing_sidecar', 'wrong_folder', 'wrong_owner', 'missing_readback', 'alias']:
            with self.subTest(mutation=mutation):
                self.library.manifest = json.loads(json.dumps(original))
                if mutation == 'raw': self.library.manifest['parts'][0]['status'] = 'uploaded'
                elif mutation == 'sidecar': self.library.manifest['parts'][-1]['status'] = 'uploaded'
                elif mutation == 'missing_sidecar': self.library.manifest['parts'] = self.library.manifest['parts'][:1]
                elif mutation == 'wrong_folder': self.library.manifest['folder_id'] = 'different'
                elif mutation == 'wrong_owner': self.library.manifest['owner'] = 'other@example.com'
                elif mutation == 'missing_readback': self.library.manifest['parts'][0]['verification'] = 'upload response only'
                else: self.library.manifest['aliases'] = []
                self.library.write(); self.rejects()

    def test_stale_future_and_naive_remote_verification_are_rejected(self):
        for delta in [-1801, 60]:
            self.library.manifest['parts'][0]['verified_at'] = (datetime.now(timezone.utc) + timedelta(seconds=delta)).isoformat()
            self.library.write(); self.rejects()
        self.library.manifest['parts'][0]['verified_at'] = datetime.now().isoformat()
        self.library.write(); self.rejects()

    def test_deduplicated_new_alias_not_in_verified_sidecar_is_protected(self):
        self.library.manifest['parts'][-1]['snapshot']['aliases'] = []
        self.library.write(); self.rejects()

    def test_missing_measured_readback_or_actual_private_metadata_is_protected(self):
        original = json.loads(json.dumps(self.library.manifest))
        for mutation in ['missing', 'readback', 'public_permission', 'wrong_fetch']:
            self.library.manifest = json.loads(json.dumps(original))
            proof = self.library.manifest['parts'][0]['verification_proof']
            if mutation == 'missing': self.library.manifest['parts'][0].pop('verification_proof')
            elif mutation == 'readback': proof['readback'] = {}
            elif mutation == 'public_permission': proof['metadata']['permissions'].append({'type': 'anyone', 'role': 'reader'})
            else: proof['fetch_identity']['id'] = 'different'
            self.library.write(); self.rejects()

    def test_cloud_alias_changed_provenance_or_signature_is_protected(self):
        original = json.loads(json.dumps(self.library.manifest))
        for key in ['signature', 'provenance']:
            self.library.manifest = json.loads(json.dumps(original))
            self.library.manifest['parts'][-1]['snapshot']['aliases'][0][key] = {}
            self.library.write(); self.rejects()

    def test_existing_archive_marker_is_preserved_and_source_skipped(self):
        (self.project / 'DRIVE-ARCHIVED-SOURCES-20261004.json').write_text('private old archive')
        self.rejects()

    def test_final_delivery_even_in_source_directory_is_protected(self):
        M.save(self.project / 'delivery.json', {'video': 'source/native.mp4'}); self.rejects()

    def test_no_eviction_until_policy_enabled(self):
        M.save(self.base / 'library-config.json', {'authorized': True, 'source_eviction_enabled': False}); self.rejects()

    def test_run_state_rechecked_immediately_before_unlink(self):
        original = self.library._manifest
        def changed(value):
            result = original(value); self.run_record('READY'); return result
        self.library._manifest = changed; self.rejects()
        self.assertEqual(M.load(self.row['id'])['status'], 'EVICTION_PREPARED')

    def test_restore_never_overwrites_existing_file_or_symlink(self):
        M.evict(self.row['id'], library=self.library)
        self.path.write_bytes(b'new unrelated file')
        with self.assertRaises(ValueError): M.restore(self.row['id'], library=self.library)
        self.assertEqual(self.path.read_bytes(), b'new unrelated file')
        self.path.unlink(); self.path.symlink_to(self.library.cache)
        with self.assertRaises(ValueError): M.restore(self.row['id'], library=self.library)
        self.assertTrue(self.path.is_symlink())

    def test_restore_checks_materialized_bytes_before_installation(self):
        M.evict(self.row['id'], library=self.library)
        self.library.cache.chmod(0o600); self.library.cache.write_bytes(b'wrong')
        with self.assertRaises(ValueError): M.restore(self.row['id'], library=self.library)
        self.assertFalse(self.path.exists())

    def test_queue_registers_valid_sources_skips_qa_and_no_provenance(self):
        qa = self.project / 'qa/inspection.mp4'; qa.write_bytes(b'inspection')
        missing = self.project / 'source/untracked.mp4'; missing.write_bytes(b'untracked')
        audit = self.base / 'input-audit.json'
        M.save(audit, {'files': [{'path': str(x)} for x in [self.path, qa, missing]]})
        result = M.queue_audit(audit)
        self.assertEqual(len(result['rows']), 1); self.assertEqual(len(result['skipped']), 2)
        self.assertEqual(result['rows'][0]['originalPath'], str(self.path))

    def test_queue_inactive_source_while_producer_busy_but_skip_active_source(self):
        audit = self.base / 'input-audit.json'
        M.save(audit, {'files': [{'path': str(self.path)}]})
        with (self.a / 'state/producer.lock').open('a+') as fd:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(len(M.queue_audit(audit)['rows']), 1)
            self.run_record('PRODUCING', producerPhaseActive=True)
            result = M.queue_audit(audit)
            self.assertEqual(result['rows'], []); self.assertEqual(len(result['skipped']), 1)


if __name__ == '__main__': unittest.main()
