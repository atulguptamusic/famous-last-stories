"""Fixed safe archive CLI diagnostics; no Drive, filesystem mutations or URLs."""
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch


spec = importlib.util.spec_from_file_location('archive_safe_diagnostics', Path(__file__).with_name('archive.py'))
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)


class ArchiveSafeFailureTests(unittest.TestCase):
    def test_allowlisted_value_errors_emit_only_fixed_codes(self):
        for message, code in A.SAFE_VALUE_ERROR_CODES.items():
            with self.subTest(code=code):
                value = A.safe_failure(ValueError(message))
                self.assertEqual(value, {'status': 'held', 'error_type': 'ValueError',
                    'local_originals_preserved_unless_already_verified': True, 'error_code': code})
                self.assertNotIn(message, json.dumps(value))

    def test_unknown_transport_messages_and_signed_urls_are_never_serialized(self):
        secret = 'https://private.example.oaiusercontent.com/file?signature=SECRET_DOWNLOAD_TOKEN'
        for error in (ValueError(secret), RuntimeError(secret), ValueError('Connector readback unavailable ' + secret),
                      ValueError('Connector readback unavailable', secret), KeyError(secret)):
            with self.subTest(type=type(error).__name__):
                value = A.safe_failure(error)
                self.assertNotIn('error_code', value)
                serialized = json.dumps(value)
                self.assertNotIn('SECRET_DOWNLOAD_TOKEN', serialized)
                self.assertNotIn('https://', serialized)
                self.assertEqual(value['status'], 'held')

    def test_exact_exception_type_is_required_to_map_known_message(self):
        class UntrustedValueError(ValueError):
            def __str__(self):
                raise AssertionError('Exception text must never be evaluated')
        self.assertNotIn('error_code', A.safe_failure(UntrustedValueError('Connector readback unavailable')))

    def test_actual_unexpected_host_guard_has_safe_code_and_no_network_call(self):
        with patch('requests.get') as network:
            with self.assertRaises(ValueError) as error:
                next(A.streamed_chunks('https://external.invalid/file?signature=SECRET', 32))
        network.assert_not_called()
        value = A.safe_failure(error.exception)
        self.assertEqual(value['error_code'], 'UNEXPECTED_DOWNLOAD_HOST')
        self.assertNotIn('SECRET', json.dumps(value))

    def test_actual_connector_status_guard_has_safe_code_without_request_details(self):
        response = Mock(status_code=403)
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        url = 'https://materialized.example.oaiusercontent.com/file?signature=SECRET'
        with patch('requests.get', return_value=response):
            with self.assertRaises(ValueError) as error:
                next(A.streamed_chunks(url, 32))
        value = A.safe_failure(error.exception)
        self.assertEqual(value['error_code'], 'CONNECTOR_READBACK_UNAVAILABLE')
        self.assertNotIn('SECRET', json.dumps(value))

    def test_actual_remote_identity_guard_is_distinguished_from_transient_transport(self):
        part = {'remote_id': 'offline-correct-id', 'name': 'offline-part.tar', 'hashes': {'size': 32, 'md5': 'a' * 32}}
        metadata = {'permissions': [{'type': 'user', 'role': 'owner', 'emailAddress': A.OWNER}],
                    'shared': False, 'id': 'wrong-id', 'name': part['name'], 'parent_ids': [A.FOLDER_ID], 'size': 32}
        with self.assertRaises(ValueError) as error:
            A.check_metadata(metadata, part)
        self.assertEqual(A.safe_failure(error.exception)['error_code'], 'REMOTE_IDENTITY_MISMATCH')

    def test_actual_hash_mismatch_never_saves_verification_or_changes_original_part(self):
        part = {'remote_id': 'offline-id', 'name': 'offline-part.tar', 'status': 'verified',
                'verified_at': '2026-10-07T00:00:00+00:00', 'hashes': {'size': 3, 'sha256': 'a' * 64, 'md5': 'b' * 32}}
        manifest = {'parts': [part], 'status': 'verified'}
        before = json.dumps(manifest, sort_keys=True)
        payload = {'metadata': {'permissions': [{'type': 'user', 'role': 'owner', 'emailAddress': A.OWNER}],
                    'id': part['remote_id'], 'name': part['name'], 'parent_ids': [A.FOLDER_ID], 'size': 3},
                   'fetch': {'id': part['remote_id'], 'parent_ids': [A.FOLDER_ID], 'file_size_bytes': 3,
                             'file_uri': {'download_url': 'https://offline.example.oaiusercontent.com/file?SECRET'}}}
        with patch.object(A, 'project_path', return_value=Path('/offline/project')), \
             patch.object(A, 'manifest_path', return_value=Path('/offline/manifest')), \
             patch.object(A, 'read', return_value=manifest), patch.object(A, 'part_for', return_value=part), \
             patch.object(A, 'save') as save:
            with self.assertRaises(ValueError) as error:
                A.verify('/offline/project', 1, payload, chunks=lambda *a: iter([b'bad']))
        save.assert_not_called()
        self.assertEqual(json.dumps(manifest, sort_keys=True), before)
        self.assertEqual(A.safe_failure(error.exception)['error_code'], 'REMOTE_READBACK_HASH_MISMATCH')


if __name__ == '__main__':
    unittest.main()
