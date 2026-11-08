"""Execute generated independent-review provenance locally, without upload APIs.

The attempt functions and constants come from the actual generated publisher;
the parent helper or its activation module are deliberately not injected.
Only temporary sealed fixture files and local attempt records are written.
"""
import ast
import copy
import importlib.util
import json
import types
import unittest
from pathlib import Path


BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'generated_review_activation_fixture', BASE / 'tests/test_review_policy_activation.py')
F = importlib.util.module_from_spec(spec)
spec.loader.exec_module(F)
P, C, A = F.P, F.C, F.A


class GeneratedReviewProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.fixture = F.ReviewPolicyActivationTests(
            'test_explicit_future_override_preserves_base_authority_and_old_bound_contract')
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.fixture.prepare_fixture()
        self.fixture.new['videoSha256'] = self.fixture.fixture.run['videoSha256']
        self.activation = self.fixture.bind_new()
        self.fixture.publish_gate()
        self.project = self.fixture.fixture.project
        self.folder = P.prepare(self.project, self.fixture.new)
        self.source = (self.project / 'scripts/publish.py').read_text()
        tree = ast.parse(self.source)
        names = {'AUTHORIZATION_SHA256', 'REVIEW_INSTRUCTION',
                 'check_assets', 'attempt_authorization', 'start_attempt',
                 '_route_migrated_authorization'}
        nodes = [node for node in tree.body
                 if isinstance(node, ast.FunctionDef) and node.name in names
                 or isinstance(node, ast.Assign) and any(
                     isinstance(target, ast.Name) and target.id in names
                     for target in node.targets)]
        manifest = P.read(self.folder / 'youtube-upload.json')
        video = self.project / 'output/reel.mp4'
        cover = self.project / 'output/cover.jpg'
        config = types.SimpleNamespace(
            video=video, thumbnail=cover, title=manifest['title'],
            privacy_status='private', publish_at=None)
        helper = types.SimpleNamespace(
            PUBLISH=self.folder, MANIFEST=self.folder / 'youtube-upload.json',
            CHANNEL=self.fixture.auth['youtubeChannelId'],
            PAGE=self.fixture.auth['facebookPageId'], read=P.read,
            now=lambda: 'offline-fixture-time',
            yt=types.SimpleNamespace(load_config=lambda _: config))
        route = {key: 'http://offline.invalid:1' for key in
                 ('HTTPS_PROXY', 'HTTP_PROXY', 'http_proxy', 'https_proxy')}
        route.update(NO_PROXY='', no_proxy='')
        self.namespace = dict(
            PROJECT=self.project, Path=Path, p=helper, sha=P.sha,
            DIGEST=P.sha(video), VIDEO=video, TITLE=config.title,
            os=types.SimpleNamespace(environ=route), json=json)
        exec(compile(ast.Module(body=nodes, type_ignores=[]),
                     '<actual generated independent-review boundary>', 'exec'),
             self.namespace)

    def test_actual_generated_attempts_bind_review_provenance_without_parent_module(self):
        self.assertNotIn('REVIEW_ACTIVATION', self.namespace)
        self.assertIsNot(self.namespace['attempt_authorization'], P.attempt_authorization)
        self.assertEqual(self.namespace['REVIEW_INSTRUCTION'], A.INSTRUCTION)
        approval_before = (self.folder / 'authorization.json').read_bytes()
        for platform in ('facebook', 'youtube'):
            with self.subTest(platform=platform):
                attempt = self.namespace['start_attempt'](platform, self.namespace['DIGEST'])
                provenance = attempt['authorizationProvenance']
                self.assertEqual(provenance['independentReviewActivation'], self.activation)
                self.assertEqual(provenance['ownerReviewInstruction'], A.INSTRUCTION)
                self.assertEqual(provenance['authorizationSha256'], P.sha(self.folder / 'authorization.json'))
                self.assertEqual(provenance['standingAuthorizationSha256'], P.sha(self.fixture.root / 'config/authorization.json'))
                self.assertEqual(provenance['videoSha256'], self.fixture.new['videoSha256'])
                self.assertEqual(P.read(self.folder / (platform + '-upload-attempt.json')), attempt)
                with self.assertRaises(FileExistsError):
                    self.namespace['start_attempt'](platform, self.namespace['DIGEST'])
        self.assertEqual((self.folder / 'authorization.json').read_bytes(), approval_before)
        self.assertEqual((self.fixture.root / 'config/authorization.json').read_bytes(), self.fixture.auth_before)

    def test_current_review_and_activation_hashes_remain_required_before_attempt(self):
        targets = (self.project / 'qa/production-review.json', self.fixture.path, self.fixture.prompt)
        for target in targets:
            with self.subTest(target=target):
                original = target.read_bytes()
                target.write_bytes(original + b'\n')
                try:
                    with self.assertRaisesRegex(AssertionError, 'Reviewed evidence changed'):
                        self.namespace['start_attempt']('facebook', self.namespace['DIGEST'])
                    self.assertFalse((self.folder / 'facebook-upload-attempt.json').exists())
                finally:
                    target.write_bytes(original)

    def test_generated_provenance_still_rejects_conflicting_review_authority(self):
        approval = P.read(self.folder / 'authorization.json')
        for extra in ({'releaseReviewPolicy': {'mode': 'producer_objective'}},
                      {'ownerApproval': '/offline/owner-exception.json'},
                      {'independentReviewActivation': dict(self.activation, authorizationSha256='0' * 64)}):
            with self.subTest(extra=extra):
                changed = copy.deepcopy(approval)
                changed.update(extra)
                with self.assertRaisesRegex(AssertionError, 'Conflicting independent review activation provenance'):
                    self.namespace['attempt_authorization'](changed, P.sha(self.folder / 'authorization.json'))
        self.assertFalse(list(self.folder.glob('*-upload-attempt.json')))


if __name__ == '__main__':
    unittest.main()
