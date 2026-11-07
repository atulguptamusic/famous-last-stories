"""Read-only local status tests: bounded scans, proof counts and redaction."""
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('fls_library_status_tests', Path(__file__).with_name('library_status.py'))
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)


class LibraryStatusTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.work = Path(self.temp.name)
        self.root = self.work / 'reel-autopilot'; (self.root / 'storage').mkdir(parents=True)
        self.owner, self.folder = 'private-owner@example.com', 'folder1234567'
        self.config = {'authorized': True, 'enabled': True, 'source_eviction_enabled': True,
                       'owner': self.owner, 'folder_id': self.folder, 'cache_bytes': 2 * 1024 ** 3,
                       'disk_reserve_bytes': 2 * 1024 ** 3, 'user_instruction': 'password=NOT_FOR_STATUS',
                       'folder_url': 'https://signed.invalid/download?access_token=VERY_PRIVATE'}
        self.save(self.root / 'storage/library-config.json', self.config)
        self.content = b'footage-bytes'; self.asset = hashlib.sha256(self.content).hexdigest()
        h = {'size': len(self.content), 'sha256': self.asset, 'md5': hashlib.md5(self.content).hexdigest()}
        snapshot = {'asset_id': self.asset, 'hashes': h, 'extension': '.mp4', 'owner': self.owner,
                    'folder_id': self.folder, 'aliases': [{'provenance': {'notes': 'password=PRIVATE_NOTE'}}]}
        raw = (json.dumps(snapshot, indent=2, ensure_ascii=False) + '\n').encode()
        sh = {'size': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(), 'md5': hashlib.md5(raw).hexdigest()}
        self.manifest = {'schema_version': 1, 'asset_id': self.asset, 'status': 'verified', 'extension': '.mp4',
                         'hashes': h, 'owner': self.owner, 'folder_id': self.folder, 'parts': []}
        for index, values in enumerate([h, sh], 1):
            part = {'index': index, 'offset': 0, 'name': self.asset + ('.raw.part-0001' if index == 1 else '.restore.json'),
                    'hashes': values, 'status': 'verified', 'remote_id': 'remote' + str(index),
                    'verified_at': datetime.now(timezone.utc).isoformat()}
            if index == 2: part.update(sidecar=True, snapshot=snapshot)
            part['verification_proof'] = {'schema_version': 1, 'method': 'private_identity_and_complete_streamed_sha256_md5',
                'verified_at': part['verified_at'], 'owner': self.owner, 'folder_id': self.folder,
                'metadata': {'id': part['remote_id'], 'name': part['name'], 'size': values['size'], 'parent_ids': [self.folder],
                             'shared': False, 'permissions': [{'type': 'user', 'role': 'owner', 'emailAddress': self.owner}]},
                'fetch_identity': {'id': part['remote_id'], 'parent_ids': [self.folder], 'file_size_bytes': values['size']},
                'readback': values, 'expected': values, 'download_url': 'https://signed.invalid/?SECRET_TOKEN=secret'}
            self.manifest['parts'].append(part)
        self.manifest_path = self.root / 'storage/library/objects' / self.asset / 'manifest.json'
        self.save(self.manifest_path, self.manifest)

    def save(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True); path.write_text(json.dumps(value)); path.chmod(0o600)

    def migration(self, status='OFFLOADED', present=False):
        original = self.work / 'remotion-old-story/source/clip.mp4'; original.parent.mkdir(parents=True, exist_ok=True)
        if present: original.write_bytes(self.content)
        row_id = hashlib.sha256(str(original).encode()).hexdigest()
        row = {'schemaVersion': 1, 'id': row_id, 'status': status, 'originalPath': str(original),
               'sha256': self.asset, 'size': len(self.content), 'signature': {'size': len(self.content), 'uid': os.geteuid()},
               'allocatedBytes': 4096, 'reclaimedBytes': 4096, 'libraryVerification': {'downloadURL': 'DO_NOT_DISPLAY'}}
        self.save(self.root / 'storage/library-migrations' / (row_id + '.json'), row)
        return row, original

    def tearDown(self): self.temp.cleanup()

    def test_verified_local_objects_and_cloud_independent_labels(self):
        value = S.summary(self.root)
        self.assertTrue(value['enabled']); self.assertTrue(value['sourceEvictionEnabled'])
        self.assertEqual(value['objects']['verifiedUniqueCount'], 1)
        self.assertEqual(value['objects']['verifiedUniqueBytes'], len(self.content))
        self.assertEqual(value['privateFolderUrl'], 'https://drive.google.com/drive/folders/' + self.folder)
        self.assertIn('no fresh cloud verification', value['evidence'])

    def test_secrets_signed_urls_raw_reasons_provenance_and_owner_never_output(self):
        self.save(self.root / 'state/library-maintenance.json', {'status': 'HELD', 'scope': 'legacy_migration', 'reclaimedBytes': 0,
                  'reason': 'Bearer SUPER_SECRET https://signed.invalid/download?token=PRIVATE', 'updatedAt': 'CLOCK_POLL',
                  'workerPrompt': 'PRIVATE_PROMPT'})
        self.migration()
        encoded = json.dumps(S.summary(self.root))
        for secret in ['password=', 'SUPER_SECRET', 'signed.invalid', 'PRIVATE_PROMPT', 'CLOCK_POLL', self.owner, 'SECRET_TOKEN', 'DO_NOT_DISPLAY']:
            self.assertNotIn(secret, encoded)

    def test_offloaded_reclamation_requires_original_still_absent(self):
        row, original = self.migration()
        self.assertEqual(S.summary(self.root)['migrations']['currentlyReclaimedBytes'], 4096)
        original.write_bytes(self.content)
        self.assertEqual(S.summary(self.root)['migrations']['currentlyReclaimedBytes'], 0)

    def test_restored_and_queued_sources_not_counted_as_currently_reclaimed(self):
        for state in ['RESTORED', 'QUEUED', 'EVICTION_PREPARED']:
            self.migration(state)
            value = S.summary(self.root)
            self.assertEqual(value['migrations']['currentlyReclaimedBytes'], 0)
            self.assertEqual(value['migrations']['statusCounts'][state], 1)

    def test_upload_acknowledgements_or_changed_private_proof_not_verified(self):
        original = json.loads(json.dumps(self.manifest))
        for mutation in ['status', 'readback', 'permissions', 'snapshot']:
            m = json.loads(json.dumps(original))
            if mutation == 'status': m['parts'][0]['status'] = 'uploaded'
            elif mutation == 'readback': m['parts'][0]['verification_proof']['readback'] = {}
            elif mutation == 'permissions': m['parts'][0]['verification_proof']['metadata']['permissions'].append({'type': 'anyone', 'role': 'reader'})
            else: m['parts'][-1]['snapshot']['aliases'] = []
            self.save(self.manifest_path, m)
            value = S.summary(self.root)
            self.assertEqual(value['objects']['verifiedUniqueCount'], 0)
            self.assertEqual(value['objects']['unvalidatedVerifiedCount'], 1)

    def test_malformed_metadata_is_ignored_without_echoing_values(self):
        invalid = self.root / 'storage/library/objects' / ('a' * 64) / 'manifest.json'
        self.save(invalid, {'schema_version': 1, 'asset_id': 'a' * 64, 'hashes': {'size': True}, 'status': 'password=LEAK'})
        self.save(self.root / 'state/library-maintenance.json', {'status': ['SECRET'], 'scope': {'secret': 'SECRET'}, 'reclaimedBytes': True})
        (self.root / 'storage/library-migrations/bad.json').parent.mkdir(exist_ok=True)
        (self.root / 'storage/library-migrations/bad.json').write_text('{broken')
        value = S.summary(self.root)
        self.assertEqual(value['objects']['indexedUniqueCount'], 1)
        self.assertEqual(value['lastMaintenance'], {'status': 'NOT_RECORDED', 'scope': None, 'reclaimedBytes': 0})
        self.assertNotIn('LEAK', json.dumps(value))

    def test_strict_boolean_flags_not_strings_or_integers(self):
        config = dict(self.config); config.update(authorized=1, enabled='true', source_eviction_enabled='true')
        self.save(self.root / 'storage/library-config.json', config)
        value = S.summary(self.root)
        self.assertFalse(value['authorized']); self.assertFalse(value['enabled']); self.assertFalse(value['sourceEvictionEnabled'])

    def test_cache_counts_allocated_bytes_without_reading_hashing_or_following_symlinks(self):
        cache = self.root / 'storage/library/cache'; cache.mkdir(parents=True)
        asset = cache / 'clip.mp4'; asset.write_bytes(b'a' * 10000)
        os.link(asset, cache / 'alias.mp4'); (cache / 'link.mp4').symlink_to(asset)
        expected = asset.stat().st_blocks * 512
        original_open = S.os.open
        def no_asset_open(path, *args, **kwargs):
            if str(path).startswith(str(cache)): raise AssertionError('Status must never open cache assets')
            return original_open(path, *args, **kwargs)
        with patch.object(S.os, 'open', side_effect=no_asset_open):
            value = S.summary(self.root)
        self.assertEqual(value['cache']['regularFileCount'], 1)
        self.assertEqual(value['cache']['allocatedBytes'], expected)

    def test_status_readonly_no_file_mutations_and_clock_updates_keep_fingerprint_stable(self):
        state = self.root / 'state/library-maintenance.json'
        self.save(state, {'status': 'DEFERRED', 'scope': 'legacy_migration', 'reclaimedBytes': 0, 'updatedAt': 'before'})
        before = {str(p): (p.stat().st_size, p.stat().st_mtime_ns, p.read_bytes()) for p in self.root.rglob('*') if p.is_file()}
        first = S.summary(self.root)
        after = {str(p): (p.stat().st_size, p.stat().st_mtime_ns, p.read_bytes()) for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(before, after)
        self.save(state, {'status': 'DEFERRED', 'scope': 'legacy_migration', 'reclaimedBytes': 0, 'updatedAt': 'after'})
        self.assertEqual(S.meaningful(first), S.meaningful(S.summary(self.root)))

    def test_bounded_record_scan_and_metadata_byte_budget(self):
        self.migration()
        with patch.object(S, 'MAX_TOTAL_BYTES', 2):
            value = S.summary(self.root)
        self.assertTrue(value['scan']['truncated'])
        self.assertEqual(value['objects']['verifiedUniqueCount'], 0)
        with patch.object(S, 'MAX_RECORDS', 0):
            value = S.summary(self.root)
        self.assertTrue(value['scan']['truncated']); self.assertEqual(value['objects']['indexedUniqueCount'], 0)

    def test_symlinked_metadata_not_followed(self):
        self.manifest_path.unlink(); self.manifest_path.symlink_to(self.root / 'storage/library-config.json')
        value = S.summary(self.root)
        self.assertEqual(value['objects']['indexedUniqueCount'], 0)
        self.assertGreater(value['scan']['skippedMetadataCount'], 0)


if __name__ == '__main__': unittest.main()
