"""Local pre-reservation checks and generated publisher authorization; no APIs."""
import ast
import contextlib
import io
import json
import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import test_publisher_asset_paths as asset_fixtures

P = asset_fixtures.P


class PublisherRuntimeTests(unittest.TestCase):
    prepare_from_foreign_cwd = asset_fixtures.PublisherAssetPathTests.prepare_from_foreign_cwd

    def setUp(self):
        asset_fixtures.PublisherAssetPathTests.setUp(self)
        template = self.work / 'templates'
        (template / 'scripts').mkdir(parents=True)
        for name in P.PUBLISHER_SCRIPT_NAMES:
            (template / 'scripts' / name).write_text((P.TEMPLATE / 'scripts' / name).read_text())
        mock = patch.object(P, 'TEMPLATE', template)
        mock.start()
        self.addCleanup(mock.stop)
        for relative in P.RUNTIME_HELPERS:
            path = self.work / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('"""Offline helper fixture, never executed."""\n')
        imports = patch.object(P.importlib, 'import_module', return_value=types.SimpleNamespace())
        self.imports = imports.start()
        self.addCleanup(imports.stop)
        binaries = patch.object(P.shutil, 'which', side_effect=lambda name: '/usr/bin/' + name)
        self.binaries = binaries.start()
        self.addCleanup(binaries.stop)

    def snapshot(self):
        return {str(path.relative_to(self.work)): path.read_bytes()
                for path in self.work.rglob('*') if path.is_file()}

    def test_runtime_pass_is_read_only_and_imports_no_helpers(self):
        before = self.snapshot()
        bytecode = sys.dont_write_bytecode
        result = P.pre_reservation_runtime(self.project)
        self.assertEqual(result['status'], 'PASS')
        self.assertEqual(result['checks']['compiledScripts'], 12)
        self.assertEqual([call.args[0] for call in self.imports.call_args_list], list(P.RUNTIME_IMPORTS))
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(sys.dont_write_bytecode, bytecode)
        self.assertFalse((self.project / 'publish').exists())

    def test_missing_runtime_helper_fails_without_preparation(self):
        (self.work / P.RUNTIME_HELPERS[0]).unlink()
        before = self.snapshot()
        with self.assertRaisesRegex(RuntimeError, 'runtime helper is missing'):
            P.pre_reservation_runtime(self.project)
        self.assertEqual(self.snapshot(), before)
        self.imports.assert_not_called()

    def test_invalid_helper_or_generated_template_syntax_fails_read_only(self):
        for path in (self.work / P.RUNTIME_HELPERS[0], P.TEMPLATE / 'scripts/verify-covers.py'):
            with self.subTest(path=path):
                original = path.read_text()
                path.write_text('def SECRET_SENTINEL(\n')
                before = self.snapshot()
                with self.assertRaisesRegex(RuntimeError, 'SyntaxError') as error:
                    P.pre_reservation_runtime(self.project)
                self.assertNotIn('SECRET_SENTINEL', str(error.exception))
                self.assertEqual(self.snapshot(), before)
                path.write_text(original)

    def test_missing_import_has_sanitized_error_and_restores_bytecode(self):
        self.imports.side_effect = ModuleNotFoundError('SECRET_SENTINEL transport details')
        before = self.snapshot()
        bytecode = sys.dont_write_bytecode
        with self.assertRaisesRegex(RuntimeError, 'ModuleNotFoundError') as error:
            P.pre_reservation_runtime(self.project)
        self.assertNotIn('SECRET_SENTINEL', str(error.exception))
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(sys.dont_write_bytecode, bytecode)

    def test_missing_binary_is_held_before_import_or_preparation(self):
        self.binaries.side_effect = lambda name: None if name == 'ffprobe' else '/usr/bin/ffmpeg'
        with self.assertRaisesRegex(RuntimeError, 'executable is missing: ffprobe'):
            P.pre_reservation_runtime(self.project)
        self.imports.assert_not_called()
        self.assertFalse((self.project / 'publish').exists())

    def test_existing_attempt_is_preserved_and_requires_reconciliation(self):
        folder = self.project / 'publish'
        folder.mkdir()
        (folder / 'youtube-upload-attempt.json').write_text('{"state":"starting"}')
        before = self.snapshot()
        with self.assertRaisesRegex(RuntimeError, 'Existing upload requires reconciliation'):
            P.pre_reservation_runtime(self.project)
        self.assertEqual(self.snapshot(), before)
        self.imports.assert_not_called()

    def test_unwritable_project_is_held_read_only(self):
        with patch.object(P.os, 'access', return_value=False):
            with self.assertRaisesRegex(RuntimeError, 'not writable'):
                P.pre_reservation_runtime(self.project)
        self.assertFalse((self.project / 'publish').exists())

    def generated_namespace(self):
        folder = self.prepare_from_foreign_cwd()
        (self.root / 'config/settings.json').write_text('{"enabled":true}')
        source = (self.project / 'scripts/publish.py').read_text()
        tree = ast.parse(source)
        names = {'AUTHORIZATION_SHA256', 'check_assets', 'attempt_authorization',
                 'facebook_copyright_state', 'start_attempt', 'verify'}
        nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names
                 or isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id in names
                                                         for target in node.targets)]
        manifest = json.loads((folder / 'youtube-upload.json').read_text())
        config = types.SimpleNamespace(video=self.video, thumbnail=self.cover,
                                       title=manifest['title'], privacy_status='private', publish_at=None)
        helper = types.SimpleNamespace(PUBLISH=folder, MANIFEST=folder / 'youtube-upload.json',
                                       CHANNEL=self.auth['youtubeChannelId'], PAGE=self.auth['facebookPageId'],
                                       yt=types.SimpleNamespace(load_config=lambda path: config),
                                       read=lambda path: json.loads(Path(path).read_text()), now=lambda: 'fixture-time',
                                       save=lambda name, value: (folder / name).write_text(json.dumps(value)))
        namespace = {'PROJECT': self.project, 'p': helper, 'sha': P.sha, 'DIGEST': P.sha(self.video),
                     'VIDEO': self.video, 'TITLE': manifest['title'], 'Path': Path, 'os': os, 'json': json,
                     'contextlib': contextlib, 'io': io}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), '<isolated generated functions>', 'exec'), namespace)
        return folder, namespace

    def route_environment(self):
        return patch.dict(os.environ, {key: 'http://offline.invalid' for key in
                          ['HTTPS_PROXY', 'HTTP_PROXY', 'http_proxy', 'https_proxy']} |
                          {'NO_PROXY': '', 'no_proxy': ''})

    def test_generated_attempt_records_standing_mode_and_sealed_hash(self):
        folder, namespace = self.generated_namespace()
        with self.route_environment():
            attempt = namespace['start_attempt']('youtube', P.sha(self.video))
        self.assertEqual(attempt['authorizationProvenance']['mode'], 'standing_autonomous')
        self.assertEqual(attempt['authorizationProvenance']['authorizationSha256'], P.sha(folder / 'authorization.json'))
        self.assertNotIn('preview', attempt['authorization'].lower())
        self.assertEqual(json.loads((folder / 'youtube-upload-attempt.json').read_text()), attempt)
        with self.route_environment(), self.assertRaises(FileExistsError):
            namespace['start_attempt']('youtube', P.sha(self.video))

    def test_changed_authorization_fails_before_attempt(self):
        folder, namespace = self.generated_namespace()
        approval = json.loads((folder / 'authorization.json').read_text())
        approval['instruction'] = 'owner_approved_post'
        (folder / 'authorization.json').write_text(json.dumps(approval))
        with self.route_environment(), self.assertRaisesRegex(AssertionError, 'authorization changed'):
            namespace['start_attempt']('youtube', P.sha(self.video))
        self.assertFalse((folder / 'youtube-upload-attempt.json').exists())

    def test_future_clone_contains_unknown_copyright_reporting(self):
        _, namespace = self.generated_namespace()
        self.assertEqual(namespace['facebook_copyright_state']({})['result'], 'UNKNOWN')
        verification = (self.project / 'scripts/publish.py').read_text()
        metadata = (self.project / 'scripts/verify-metadata.py').read_text()
        self.assertIn("result['facebook']['copyrightCheck'] = facebook_copyright_state", verification)
        self.assertIn("result['facebook']['copyrightCheck']=m.facebook_copyright_state(status)", metadata)

    def test_cloned_verify_preserves_and_rejects_explicit_copyright_match(self):
        folder, namespace = self.generated_namespace()
        observation = {'both_published': True, 'covers_and_playlist_verified': True,
                       'facebook': {'status': {'copyright_check_status': {'status': 'complete', 'matches_found': True}}},
                       'youtube': {'region_restriction': None}}
        namespace['base_verify'] = lambda: namespace['p'].save('verification.json', observation)
        with self.assertRaisesRegex(RuntimeError, 'copyright match observed'):
            namespace['verify']()
        recorded = json.loads((folder / 'verification.json').read_text())
        self.assertEqual(recorded['facebook']['copyrightCheck']['result'], 'MATCHES_REPORTED')
        self.assertFalse(recorded['both_published'])
        self.assertEqual(recorded['status'], 'PUBLICATION_INCOMPLETE')

    def test_later_unknown_metadata_cannot_erase_an_earlier_copyright_match(self):
        folder = self.prepare_from_foreign_cwd()
        earlier = {'both_published': True, 'covers_and_playlist_verified': True,
                   'facebook': {'status': {'copyright_check_status': {'status': 'complete', 'matches_found': True}}}}
        later = {'status': 'PASS', 'facebook': {'status': {}, 'copyrightCheck': P.facebook_copyright_state({})}}
        for name, value in [('verification.json', earlier), ('metadata-verification.json', later)]:
            (folder / name).write_text(json.dumps(value))
        with patch.object(P, 'prepare', return_value=folder), patch.object(P, 'action'), \
                patch.object(P, 'check_remote_covers'), \
                self.assertRaisesRegex(AssertionError, 'copyright match was reported'):
            P.publish_project(self.project, {'id': 'fixture', 'title': 'Offline fixture'})
        self.assertFalse((folder / 'final-receipt.json').exists())
        self.assertFalse(json.loads((self.project / 'delivery.json').read_text()).get('published', False))


if __name__ == '__main__':
    unittest.main()
