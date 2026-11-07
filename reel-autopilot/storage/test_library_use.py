"""Producer materialization regression tests; temporary bytes only, no cloud."""
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile
import unittest
from unittest.mock import patch


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec); spec.loader.exec_module(result)
    return result


U = load_module('fls_library_use_tests', Path(__file__).with_name('library_use.py'))
L = load_module('fls_library_use_core_tests', Path(__file__).with_name('library.py'))


class LibraryUseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.w = Path(self.temp.name); self.a = self.w / 'reel-autopilot'; self.b = self.a / 'storage'
        self.b.mkdir(parents=True); (self.a / 'runs').mkdir(); (self.a / 'state').mkdir()
        self.patches = [patch.object(U, 'WORK', self.w), patch.object(U, 'AUTOPILOT', self.a), patch.object(U, 'BASE', self.b), patch.object(U, 'STATE', self.b / 'library-use'),
                        patch.object(L, 'WORK', self.w), patch.object(L, 'BASE', self.b), patch.object(L, 'STATE', self.b / 'library'), patch.object(L, 'CONFIG', self.b / 'library-config.json')]
        for p in self.patches: p.start()
        self.config = {'authorized': True, 'enabled': True, 'owner': L.OWNER, 'folder_id': 'folder123', 'cache_bytes': 64 * 1024 ** 2, 'disk_reserve_bytes': 1024 ** 2}
        L._save(L.CONFIG, self.config)
        self.old = self.w / 'remotion-old-source/source'; self.old.mkdir(parents=True)
        self.original = self.old / 'clip.mp4'; self.content = b'original-moving-footage' * 500
        self.original.write_bytes(self.content)
        registered = L.register(self.original, {'source_url': 'https://example.com/footage', 'title': 'Real archival source'})
        self.asset = registered['asset_id']; manifest = L._manifest(self.asset)
        for p in manifest['parts']:
            p.update(status='verified', remote_id='raw123', verification='Private identity and complete streamed SHA256/MD5 readback', verified_at=U.now())
        snapshot = {'asset_id': self.asset, 'hashes': manifest['hashes'], 'extension': manifest['extension'],
                    'owner': L.OWNER, 'folder_id': 'folder123', 'aliases': manifest['aliases']}
        sidecar_bytes = (json.dumps(snapshot, indent=2) + '\n').encode()
        manifest['parts'].append({'index': len(manifest['parts']) + 1, 'name': self.asset + '.restore.json', 'sidecar': True, 'hashes': L.archive.digest([sidecar_bytes]), 'snapshot': snapshot, 'status': 'verified', 'remote_id': 'meta123', 'verified_at': U.now()})
        manifest.update(status='verified', folder_id='folder123'); L._save(L.manifest_path(self.asset), manifest)
        self.cached = L.cached_path(self.asset); self.cached.parent.mkdir(parents=True)
        self.cached.write_bytes(self.content); self.cached.chmod(0o444)
        self.run_id = '20261004T120000Z'
        self.project = self.w / ('remotion-auto-new-story-' + self.run_id)
        (self.project / 'source').mkdir(parents=True); (self.project / 'research').mkdir()
        self.ledger = self.project / 'research/sources.json'; self.ledger.write_text('{"original":"untouched"}')
        self.target = self.project / 'source/reused.mp4'
        self.run_path = self.a / 'runs' / self.run_id / 'run.json'; self.run_path.parent.mkdir()
        self.run = {'id': self.run_id, 'status': 'PRODUCING', 'producerPhaseActive': True}
        self.save_run()

    def save_run(self): L._save(self.run_path, self.run)
    def use(self, **kwargs): return U.materialize(self.asset, self.target, library=L, **kwargs)
    def tearDown(self):
        for p in reversed(self.patches): p.stop()
        self.temp.cleanup()

    def test_materialize_current_unresolved_project_readonly_nohardlink_while_producer_lock_held(self):
        with (self.a / 'state/producer.lock').open('a+') as fd:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = self.use()
        self.assertEqual(result['status'], 'materialized_verified')
        self.assertEqual(self.target.read_bytes(), self.content)
        self.assertNotEqual(self.target.stat().st_ino, self.cached.stat().st_ino)
        self.assertEqual(self.target.stat().st_nlink, 1)
        self.assertEqual(stat.S_IMODE(self.target.stat().st_mode) & 0o222, 0)
        self.assertEqual(self.ledger.read_text(), '{"original":"untouched"}')
        usage = json.loads(Path(result['receipt']).read_text())
        self.assertEqual(usage['status'], 'MATERIALIZED')
        self.assertEqual(usage['sourceAliases'][0]['provenance']['source_url'], 'https://example.com/footage')

    def test_exact_registered_project_path_works(self):
        self.run['projectPath'] = str(self.project); self.save_run()
        self.assertEqual(self.use()['status'], 'materialized_verified')

    def test_pending_published_held_or_inactive_run_rejected(self):
        for status in ['READY', 'PUBLISHING', 'PUBLISHED_VERIFIED', 'PUBLICATION_HELD', 'BLOCKED']:
            self.run['status'] = status; self.save_run()
            with self.assertRaises(ValueError): self.use()
            self.assertFalse(self.target.exists())
        self.run.update(status='PRODUCING', producerPhaseActive=False); self.save_run()
        with self.assertRaises(ValueError): self.use()

    def test_reviewing_and_repairing_active_runs_allowed(self):
        for status in ['REVIEWING', 'REPAIRING']:
            self.run['status'] = status; self.save_run()
            self.assertEqual(self.use()['status'], 'materialized_verified'); self.target.unlink()

    def test_wrong_canonical_project_path_never_uses_timestamp_fallback(self):
        self.run['projectPath'] = str(self.w / 'different-project'); self.save_run()
        with self.assertRaises(ValueError): self.use()

    def test_existing_file_and_symlink_never_overwritten(self):
        self.target.write_bytes(b'existing')
        with self.assertRaises(ValueError): self.use()
        self.assertEqual(self.target.read_bytes(), b'existing')
        self.target.unlink(); self.target.symlink_to(self.cached)
        with self.assertRaises(ValueError): self.use()
        self.assertTrue(self.target.is_symlink())

    def test_symlinked_source_parent_and_output_targets_rejected(self):
        actual = self.project / 'real-source'; self.target.parent.rename(actual)
        (self.project / 'source').symlink_to(actual, target_is_directory=True)
        with self.assertRaises(ValueError): self.use()
        (self.project / 'source').unlink(); actual.rename(self.project / 'source')
        (self.project / 'output/source').mkdir(parents=True)
        with self.assertRaises(ValueError): U.materialize(self.asset, self.project / 'output/source/reused.mp4', library=L)

    def test_noncurrent_legacy_project_rejected(self):
        with self.assertRaises(ValueError): U.materialize(self.asset, self.old / 'reused.mp4', library=L)

    def test_library_disabled_or_unauthorized_rejected(self):
        for key in ['enabled', 'authorized']:
            config = dict(self.config); config[key] = False; L._save(L.CONFIG, config)
            with self.assertRaises(ValueError): self.use()
            self.assertFalse(self.target.exists())

    def test_unverified_cloud_manifest_or_wrong_folder_rejected(self):
        m = L._manifest(self.asset); original = json.loads(json.dumps(m))
        for key in ['status', 'folder_id']:
            m = json.loads(json.dumps(original)); m[key] = 'wrong'; L._save(L.manifest_path(self.asset), m)
            with self.assertRaises(ValueError): self.use()
            self.assertFalse(self.target.exists())

    def test_missing_writable_shared_or_corrupt_cache_rejected(self):
        self.cached.chmod(0o600)
        with self.assertRaises(ValueError): self.use()
        self.cached.chmod(0o444); alias = self.cached.with_name('alias.mp4'); os.link(self.cached, alias)
        with self.assertRaises(ValueError): self.use()
        alias.unlink(); self.cached.chmod(0o600); self.cached.write_bytes(b'corrupt'); self.cached.chmod(0o444)
        with self.assertRaises(ValueError): self.use()
        self.cached.unlink()
        with self.assertRaises(ValueError): self.use()
        self.assertFalse(self.target.exists())

    def test_wrong_extension_rejected(self):
        with self.assertRaises(ValueError): U.materialize(self.asset, self.target.with_suffix('.wav'), library=L)

    def test_low_disk_reserve_blocks_copy_before_any_target_write(self):
        with patch.object(U.shutil, 'disk_usage', return_value=shutil._ntuple_diskusage(100, 99, self.config['disk_reserve_bytes'])):
            with self.assertRaises(ValueError): self.use()
        self.assertFalse(self.target.exists())

    def test_current_run_state_rechecked_before_atomic_install(self):
        original = L.archive.hashes; changed = False
        def flip(path):
            nonlocal changed
            result = original(path)
            if not changed:
                changed = True; self.run['status'] = 'READY'; self.save_run()
            return result
        with patch.object(L.archive, 'hashes', side_effect=flip):
            with self.assertRaises(ValueError): self.use()
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.target.parent.glob('.*.library-use-*')), [])

    def test_optional_cache_release_only_after_verified_source_copy(self):
        result = self.use(release_cache=True)
        self.assertEqual(result['cache_release']['status'], 'verified_cache_released')
        self.assertFalse(self.cached.exists()); self.assertEqual(self.target.read_bytes(), self.content)

    def test_busy_library_lock_keeps_cache_and_target_untouched(self):
        with (L.STATE / '.lock').open('a+') as fd:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError): self.use()
        self.assertTrue(self.cached.exists()); self.assertFalse(self.target.exists())


if __name__ == '__main__': unittest.main()
