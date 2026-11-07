import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('library', Path(__file__).with_name('library.py'))
library = importlib.util.module_from_spec(spec)
spec.loader.exec_module(library)


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.work = self.root / 'work'; self.work.mkdir()
        self.base = self.work / 'reel-autopilot' / 'storage'; self.base.mkdir(parents=True)
        self.state = self.base / 'library'
        self.ram = self.root / 'ram'; self.ram.mkdir()
        self.config = self.base / 'library-config.json'
        self.config.write_text(json.dumps({'folder_id': 'folder-library', 'owner': library.OWNER,
            'cache_bytes': 16 * library.MIB, 'disk_reserve_bytes': library.MIB}))
        self.patches = patch.multiple(library, WORK=self.work, BASE=self.base, STATE=self.state,
            RAM_ROOT=self.ram, CONFIG=self.config, PART_BYTES=8, RAM_RESERVE_BYTES=1024)
        self.patches.start()
        self.project = self.work / 'remotion-auto-probe'; self.project.mkdir()
        self.sources = self.project / 'source'; self.sources.mkdir()
        self.source = self.sources / 'original.mp4'
        self.data = b'01234567abcdefghXYZ'
        self.source.write_bytes(self.data)
        self.remote = {}

    def tearDown(self):
        self.patches.stop()
        self.temp.cleanup()

    def register(self):
        return library.register(self.source, {'artist': 'Example Artist', 'event': 'Exact event',
            'source_url': 'https://www.youtube.com/watch?v=abc', 'source_start': 5, 'source_end': 7})['asset_id']

    def payload(self, asset, index):
        m = library._manifest(asset); p = library._part(m, index)
        return {'metadata': {'id': p['remote_id'], 'name': p['name'], 'parent_ids': [m['folder_id']],
            'size': str(p['hashes']['size']), 'md5Checksum': p['hashes']['md5'], 'shared': False,
            'permissions': [{'type': 'user', 'role': 'owner', 'emailAddress': library.OWNER}]},
            'fetch': {'id': p['remote_id'], 'parent_ids': [m['folder_id']],
                'file_size_bytes': p['hashes']['size'],
                'file_uri': {'download_url': 'https://unit.oaiusercontent.com/read/' + p['remote_id'] + '?secret-ephemeral=never-save'}}}

    def chunks(self, url, maximum):
        rid = url.split('/read/')[1].split('?')[0]
        data = self.remote[rid]
        return [data[:2], data[2:]]

    def uploaded(self, asset, index, verify=True, release=True):
        result = library.prepare(asset, index)
        part = result['part']; data = Path(part['staging_path']).read_bytes()
        request = library.begin_upload(asset, index)
        rid = 'remote-part-' + str(index)
        self.remote[rid] = data
        library.record_upload(asset, index, {'success': True, 'id': rid,
            'name': request['file_name'], 'parent_id': request['parent_folder_id'],
            'url': 'https://drive.google.com/file/d/' + rid + '/view?usp=drivesdk'})
        if verify:
            library.verify(asset, index, self.payload(asset, index), self.chunks)
        if release:
            library.release_stage(asset, index)

    def verified(self):
        asset = self.register()
        count = len(library._manifest(asset)['parts'])
        for i in range(1, count + 1):
            self.uploaded(asset, i)
        self.uploaded(asset, count + 1)
        self.assertEqual(library._manifest(asset)['status'], 'verified')
        return asset

    def restored(self):
        asset = self.verified()
        for p in library._manifest(asset)['parts']:
            if not p.get('sidecar'):
                library.restore_part(asset, p['index'], self.payload(asset, p['index']), self.chunks)
        return asset, Path(library.finish_restore(asset)['path'])

    def test_multistage_private_upload_sidecar_full_readback_restore_and_dedup(self):
        asset, cached = self.restored()
        self.assertEqual(cached.read_bytes(), self.data)
        self.assertEqual(self.source.read_bytes(), self.data)
        self.assertEqual(cached.stat().st_mode & 0o777, 0o400)
        self.assertEqual(library.register(self.source)['status'], 'deduplicated_verified')
        self.assertEqual(library.lookup('Example Artist')['count'], 1)
        self.assertTrue(library.lookup(value=asset)['assets'][0]['remote_verified'])
        self.assertEqual(library.prepare(asset)['status'], 'already_verified')
        self.assertEqual(library.finish_restore(asset)['path'], str(cached))
        # The ephemeral signed transport reference never enters local metadata.
        for p in self.state.rglob('*.json'):
            self.assertNotIn('secret-ephemeral', p.read_text())

    def test_large_asset_is_split_and_only_one_part_ram_staged(self):
        asset = self.register()
        m = library._manifest(asset)
        self.assertEqual([p['hashes']['size'] for p in m['parts']], [8, 8, 3])
        self.assertEqual([p['offset'] for p in m['parts']], [0, 8, 16])
        first = library.prepare(asset, 1)
        self.assertEqual(Path(first['part']['staging_path']).read_bytes(), self.data[:8])
        with self.assertRaises(ValueError):
            library.prepare(asset, 2)
        with self.assertRaises(ValueError):
            library.release_stage(asset, 1)

    def test_ambiguous_attempt_never_retries(self):
        asset = self.register(); library.prepare(asset, 1)
        library.begin_upload(asset, 1)
        self.assertTrue(library._manifest(asset)['parts'][0]['upload_attempt_at'])
        for action in [lambda: library.begin_upload(asset, 1), lambda: library.prepare(asset, 1)]:
            with self.assertRaises(ValueError): action()
        self.assertEqual(self.source.read_bytes(), self.data)

    def test_record_requires_prior_attempt_and_exact_remote_identity(self):
        asset = self.register(); library.prepare(asset, 1)
        p = library._manifest(asset)['parts'][0]
        response = {'success': True, 'id': 'remote-part-1', 'name': p['name'],
            'parent_id': 'folder-library', 'url': 'https://drive.google.com/file/d/remote-part-1/view'}
        with self.assertRaises(ValueError): library.record_upload(asset, 1, response)
        library.begin_upload(asset, 1)
        for mutation in [{'parent_id': 'wrong-folder'}, {'name': 'wrong-name'}, {'id': '../bad'}, {'url': 'https://evil.example/file'}]:
            with self.assertRaises(ValueError): library.record_upload(asset, 1, {**response, **mutation})
        library.record_upload(asset, 1, response)
        with self.assertRaises(ValueError):
            library.record_upload(asset, 1, {**response, 'id': 'other-id', 'url': 'https://drive.google.com/file/d/other-id/view'})

    def test_private_identity_parent_size_hash_are_all_required(self):
        asset = self.register(); self.uploaded(asset, 1, verify=False, release=False)
        baseline = self.payload(asset, 1)
        for field, wrong in [('id', 'wrong-id'), ('parent_ids', ['wrong-folder']), ('size', '1'),
            ('md5Checksum', '0' * 32), ('shared', True),
            ('permissions', [{'type': 'anyone', 'role': 'reader'}])]:
            payload = json.loads(json.dumps(baseline)); payload['metadata'][field] = wrong
            with self.assertRaises(ValueError): library.verify(asset, 1, payload, self.chunks)
        with self.assertRaises(ValueError): library.verify(asset, 1, baseline, lambda u, s: [b'x' * s])
        self.assertEqual(library._manifest(asset)['parts'][0]['status'], 'uploaded')
        self.assertEqual(self.source.read_bytes(), self.data)

    def test_readback_of_short_or_oversized_content_fails(self):
        asset = self.register(); self.uploaded(asset, 1, verify=False, release=False)
        payload = self.payload(asset, 1)
        for chunk in [b'a', b'a' * 9]:
            with self.assertRaises(ValueError): library.verify(asset, 1, payload, lambda u, s: [chunk])

    def test_restore_sidecar_and_raw_must_all_be_verified(self):
        asset = self.register(); self.uploaded(asset, 1)
        with self.assertRaises(ValueError): library.restore_part(asset, 1, self.payload(asset, 1), self.chunks)
        with self.assertRaises(ValueError): library.prepare(asset, 4)
        self.assertEqual(library._manifest(asset)['status'], 'uploading')

    def test_restore_never_overwrites_existing_corrupt_final_or_part(self):
        asset = self.verified()
        final = library.cached_path(asset); final.parent.mkdir(parents=True); final.write_bytes(b'corrupt')
        with self.assertRaises(ValueError): library.restore_part(asset, 1, self.payload(asset, 1), self.chunks)
        with self.assertRaises(ValueError): library.finish_restore(asset)
        self.assertEqual(final.read_bytes(), b'corrupt')
        final.unlink()
        directory = final.parent / (asset + '.partial'); directory.mkdir()
        part = directory / 'part-0001'; part.write_bytes(b'wrong')
        with self.assertRaises(ValueError): library.restore_part(asset, 1, self.payload(asset, 1), self.chunks)
        self.assertEqual(part.read_bytes(), b'wrong')

    def test_restore_handles_remote_corruption_and_oversize_without_residual_downloads(self):
        asset = self.verified()
        for chunks in [lambda u, s: [b'wrong'], lambda u, s: [b'0' * (s + 1)]]:
            with self.assertRaises(ValueError): library.restore_part(asset, 1, self.payload(asset, 1), chunks)
        directory = library._cache() / (asset + '.partial')
        self.assertEqual(list(directory.iterdir()), [])

    def test_restore_checks_budget_and_disk_reserve(self):
        asset = self.verified()
        c = library.config(); c['disk_reserve_bytes'] = 1000 * 1024 ** 3
        self.config.write_text(json.dumps(c))
        with self.assertRaises(ValueError): library.restore_part(asset, 1, self.payload(asset, 1), self.chunks)
        c['disk_reserve_bytes'] = library.MIB; c['cache_bytes'] = library.MIB
        self.config.write_text(json.dumps(c))
        (library._cache() / 'another.mp4').write_bytes(b'0' * library.MIB)
        with self.assertRaises(ValueError): library.restore_part(asset, 1, self.payload(asset, 1), self.chunks)

    def test_final_asset_digest_is_checked_independent_of_part_hashes(self):
        asset = self.verified()
        for p in library._manifest(asset)['parts']:
            if not p.get('sidecar'): library.restore_part(asset, p['index'], self.payload(asset, p['index']), self.chunks)
        # A corrupt local raw part cannot become the final asset even if some
        # nominal local evidence is changed. Sidecar/fullasset is independently
        # sealed; preserve its original digest here and alter part byte content.
        directory = library._cache() / (asset + '.partial')
        changed = directory / 'part-0001'; os.chmod(changed, 0o600); changed.write_bytes(b'corrupt!')
        with self.assertRaises(ValueError): library.finish_restore(asset)
        self.assertFalse(library.cached_path(asset).exists())

    def test_source_symlink_traversal_outside_work_and_evidence_are_rejected(self):
        link = self.sources / 'link.mp4'; link.symlink_to(self.source)
        outside = self.root / 'outside.mp4'; outside.write_bytes(self.data)
        output = self.project / 'output'; output.mkdir(); exported = output / 'published.mp4'; exported.write_bytes(self.data)
        for candidate in [link, outside, self.sources / '..' / 'source' / 'original.mp4', exported]:
            with self.assertRaises((ValueError, OSError)): library.register(candidate)
        self.assertEqual(library.inventory()['files'][0]['path'], str(self.source))

    def test_source_modification_invalidates_preparation(self):
        asset = self.register(); self.source.write_bytes(b'changed source')
        with self.assertRaises(ValueError): library.prepare(asset, 1)

    def test_ram_bound_no_disk_fallback(self):
        asset = self.register()
        with patch.object(library.shutil, 'disk_usage', return_value=type('DU', (), {'free': 0})()):
            with self.assertRaises(ValueError): library.prepare(asset, 1)
        self.assertFalse(list(self.ram.iterdir()))
        self.assertEqual(self.source.read_bytes(), self.data)

    def test_signed_urls_credentials_and_opaque_tool_objects_not_provenance(self):
        for data in [{'source_url': 'https://download.oaiusercontent.com/signed'},
            {'source_url': 'https://example.com/a?access_token=secret'},
            {'source_url': 'http://user:password@example.com'}, {'connector_response': {}}]:
            with self.assertRaises(ValueError): library.register(self.source, data)

    def test_content_id_and_modified_extension_cannot_traverse_cache(self):
        for bad in ['../bad', 'a' * 63, 'A' * 64, 'a' * 64 + '/path']:
            with self.assertRaises(ValueError): library.manifest_path(bad)
        asset = self.register(); m = library._manifest(asset); m['extension'] = '/../outside'; library._save(library.manifest_path(asset), m)
        with self.assertRaises(ValueError): library.cached_path(asset)

    def test_cache_symlink_is_never_followed(self):
        asset = self.verified(); final = library.cached_path(asset)
        final.parent.mkdir(parents=True); final.symlink_to(self.source)
        with self.assertRaises(ValueError): library.finish_restore(asset)
        with self.assertRaises(ValueError): library.restore_part(asset, 1, self.payload(asset, 1), self.chunks)
        self.assertEqual(self.source.read_bytes(), self.data)

    def test_remote_folder_cannot_change_after_first_part_is_staged(self):
        asset = self.register(); library.prepare(asset, 1)
        c = library.config(); c['folder_id'] = 'other-parent'; self.config.write_text(json.dumps(c))
        with self.assertRaises(ValueError): library.prepare(asset, 1)

    def test_cache_release_requires_exact_separate_owned_materialized_copy(self):
        asset, cached = self.restored()
        wrong = self.sources / 'wrong.mp4'; wrong.write_bytes(b'wrong')
        with self.assertRaises(ValueError): library.release_cache(asset, wrong)
        linked = self.sources / 'linked.mp4'; os.link(cached, linked)
        with self.assertRaises(ValueError): library.release_cache(asset, linked)
        linked.unlink()
        materialized = self.sources / 'materialized.mp4'; shutil.copyfile(cached, materialized)
        self.assertEqual(library.release_cache(asset, materialized)['status'], 'verified_cache_released')
        self.assertFalse(cached.exists()); self.assertEqual(materialized.read_bytes(), self.data)
        self.assertEqual(library._manifest(asset)['status'], 'verified')
        self.assertEqual(library.release_cache(asset, materialized)['status'], 'cache_already_absent')

    def test_changed_stage_is_not_uploaded_or_released(self):
        asset = self.register(); p = library.prepare(asset, 1)['part']
        path = Path(p['staging_path']); os.chmod(path, 0o600); path.write_bytes(b'wrong')
        with self.assertRaises(ValueError): library.begin_upload(asset, 1)
        self.assertEqual(self.source.read_bytes(), self.data)

    def test_new_alias_and_new_provenance_are_not_claimed_as_cloud_backed(self):
        asset = self.verified()
        self.assertTrue(library.alias_covered(library._manifest(asset), library._manifest(asset)['aliases'][0]))
        duplicate = self.sources / 'duplicate.mp4'; duplicate.write_bytes(self.data)
        result = library.register(duplicate, {'artist': 'Another attribution', 'source_url': 'https://example.com/source'})
        self.assertFalse(result['alias_cloud_provenance_covered'])
        result = library.register(self.source, {'notes': 'New usage context'})
        self.assertFalse(result['alias_cloud_provenance_covered'])
        alias = next(a for a in library._manifest(asset)['aliases'] if a['path'] == str(self.source))
        self.assertEqual(alias['provenance']['artist'], 'Example Artist')
        self.assertEqual(alias['provenance_history'][0]['event'], 'Exact event')

    def test_sidecar_local_snapshot_must_match_remotely_verified_bytes(self):
        asset = self.verified(); m = library._manifest(asset)
        m['parts'][-1]['snapshot']['aliases'][0]['provenance']['artist'] = 'False attribution'
        library._save(library.manifest_path(asset), m)
        with self.assertRaises(ValueError): library._manifest(asset)

    def test_private_readback_proof_uses_actual_metadata_and_measured_digest(self):
        asset = self.verified()
        for p in library._manifest(asset)['parts']:
            proof = p['verification_proof']
            self.assertEqual(proof['method'], 'private_identity_and_complete_streamed_sha256_md5')
            self.assertEqual(proof['verified_at'], p['verified_at'])
            self.assertEqual(proof['readback'], p['hashes'])
            self.assertEqual(proof['metadata']['id'], p['remote_id'])
            self.assertEqual(proof['metadata']['parent_ids'], ['folder-library'])
            self.assertEqual(proof['metadata']['permissions'], [{'type': 'user', 'role': 'owner', 'emailAddress': library.OWNER}])
            self.assertNotIn('download_url', json.dumps(proof))
            self.assertNotIn('secret-ephemeral', json.dumps(proof))
        library.restore_part(asset, 1, self.payload(asset, 1), self.chunks)
        self.assertEqual(library._manifest(asset)['parts'][0]['verification_proof']['readback']['sha256'], hashlib.sha256(self.data[:8]).hexdigest())


if __name__ == '__main__':
    unittest.main()
