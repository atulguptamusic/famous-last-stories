"""Offline ASAP evidence survives preparation and the real attempt boundary.

Only generated function definitions are executed; uploader imports, media,
workers and API clients are never started. All writable files are temporary.
"""
import ast
import importlib.util
import json
import os
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch


BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'asap_publisher_fixture', BASE / 'tests/test_producer_objective_coordinator.py')
F = importlib.util.module_from_spec(spec)
spec.loader.exec_module(F)
C, P = F.C, F.P
Fixture = F.ProducerObjectiveCoordinatorTests


class ASAPPublisherEvidenceTests(unittest.TestCase):
    save_authority = Fixture.save_authority
    bind = Fixture.bind
    gate = Fixture.gate
    run_checks = Fixture.run_checks
    prepare_fixture = Fixture.prepare_fixture
    timing_request = Fixture.timing_request
    check_timing = Fixture.check_timing

    def setUp(self):
        F.ProducerObjectiveCoordinatorTests.setUp(self)
        self.clock = datetime.now(timezone.utc)
        self.run['createdAt'] = (self.clock - timedelta(minutes=2)).isoformat()
        C.put(self.run)

    def asap_fixture(self, override=False):
        self.request_path, self.request = self.timing_request()
        self.intent_path = self.root / 'state/asap-release-intents' / (self.run['id'] + '.json')
        owner_time = (self.clock - timedelta(minutes=1)).isoformat()
        self.intent = {
            'schemaVersion': 1, 'kind': 'owner_asap_release_intent', 'status': 'PENDING',
            'authorized': True, 'authorizedBy': self.auth['authorizedBy'],
            'publishNow': True, 'exactUserInstruction': 'Post one now',
            'overrideMinimumGapForThisRun': override, 'runId': self.run['id'],
            'requestedAt': owner_time, 'expiresAt': self.request['expiresAt'],
            'authorizationSha256': self.request['authorizationSha256'],
            'runReleasePolicySha256': self.request['runReleasePolicySha256'],
        }
        C.write(self.intent_path, self.intent)
        self.intent_path.chmod(0o600)
        self.request.update(
            userInstruction='Post one now', overrideMinimumGapForThisRun=override,
            ownerRequestedAt=owner_time, intentPath=str(self.intent_path),
            intentSha256=P.sha(self.intent_path))
        C.write(self.request_path, self.request)
        self.request_path.chmod(0o600)
        self.run['immediatePublicationRequest'] = self.check_timing(self.request_path)
        C.put(self.run)

    def generated_boundary(self, folder):
        source = (self.project / 'scripts/publish.py').read_text()
        names = {'check_assets', 'start_attempt'}
        tree = ast.parse(source)
        functions = [node for node in tree.body
                     if isinstance(node, ast.FunctionDef) and node.name in names]
        self.assertEqual({node.name for node in functions}, names)
        config = types.SimpleNamespace(
            video=self.video, thumbnail=self.project / 'output/cover.jpg',
            title='Offline exact story #Shorts', privacy_status='private', publish_at=None)
        helper = types.SimpleNamespace(
            PUBLISH=folder, MANIFEST=folder / 'youtube-upload.json', read=P.read,
            yt=types.SimpleNamespace(load_config=lambda _: config),
            CHANNEL='offline-channel', PAGE='offline-page', now=lambda: self.clock.isoformat())
        env = dict(HTTPS_PROXY='http://offline.invalid:1', HTTP_PROXY='http://offline.invalid:1',
                   http_proxy='http://offline.invalid:1', https_proxy='http://offline.invalid:1',
                   NO_PROXY='', no_proxy='')
        namespace = dict(
            os=types.SimpleNamespace(environ=env), PROJECT=self.project, Path=Path,
            p=helper, sha=P.sha, AUTHORIZATION_SHA256=P.sha(folder / 'authorization.json'),
            DIGEST=P.sha(self.video), VIDEO=self.video, TITLE=config.title,
            attempt_authorization=P.attempt_authorization, json=json)
        exec(compile(ast.Module(body=functions, type_ignores=[]), '<offline generated boundary>', 'exec'),
             namespace)
        return namespace

    def prepare(self):
        # This generates and compiles the actual publisher scripts, but never
        # imports or executes their uploader modules or top-level statements.
        return P.prepare(self.project, self.run)

    def assert_sealed_and_startable(self):
        folder = self.prepare()
        inputs = P.read(folder / 'gate-inputs.json')
        self.assertEqual(inputs[str(self.intent_path)], self.request['intentSha256'])
        self.assertEqual(inputs[str(self.request_path)], P.sha(self.request_path))
        self.assertEqual(inputs[str(self.project / 'qa/autopilot-gate.json')],
                         self.run['releaseChecks']['gateSha256'])
        approval = P.read(folder / 'authorization.json')
        self.assertEqual(approval['originalInstruction'], 'Post one now')
        self.assertIs(approval['qualityExceptionUsed'], False)
        self.assertNotIn('independentReviewStatus', approval)
        boundary = self.generated_boundary(folder)
        self.assertEqual(boundary['check_assets']()[1], P.sha(self.video))
        attempt = boundary['start_attempt']('youtube', P.sha(self.video))
        self.assertEqual(attempt['authorizationProvenance']['mode'],
                         'explicit_owner_timing_producer_objective')
        self.assertTrue((folder / 'youtube-upload-attempt.json').is_file())
        self.assertFalse((self.project / 'qa/production-review.json').exists())

    def test_preserved_gap_intent_is_sealed_and_generated_attempt_boundary_accepts(self):
        self.asap_fixture(False)
        self.assert_sealed_and_startable()

    def test_exact_owner_gap_override_is_sealed_and_generated_attempt_boundary_accepts(self):
        self.asap_fixture(True)
        self.assert_sealed_and_startable()

    def test_intent_tamper_after_preparation_stops_generated_attempt_before_upload(self):
        self.asap_fixture(True)
        folder = self.prepare()
        boundary = self.generated_boundary(folder)
        self.intent_path.write_bytes(self.intent_path.read_bytes() + b'\n')
        with self.assertRaisesRegex(AssertionError, 'Reviewed evidence changed'):
            boundary['start_attempt']('youtube', P.sha(self.video))
        self.assertFalse(list(folder.glob('*-upload-attempt.json')))
        self.assertFalse(list(folder.glob('*-upload-receipt.json')))

    def test_changed_registered_intent_hash_rejected_before_script_generation(self):
        self.asap_fixture(False)
        self.request['intentSha256'] = '0' * 64
        C.write(self.request_path, self.request)
        self.run['immediatePublicationRequest']['sha256'] = P.sha(self.request_path)
        with patch.object(P, '_publisher_scripts') as generator, \
                self.assertRaisesRegex(AssertionError, 'ASAP owner intent changed'):
            self.prepare()
        generator.assert_not_called()
        self.assertFalse(list((self.project / 'publish').glob('*-upload-attempt.json')))

    def test_alternate_registered_intent_path_rejected_before_script_generation(self):
        self.asap_fixture(False)
        alternate = self.intent_path.with_name('alternate.json')
        alternate.write_bytes(self.intent_path.read_bytes())
        alternate.chmod(0o600)
        self.request['intentPath'] = str(alternate)
        C.write(self.request_path, self.request)
        self.run['immediatePublicationRequest']['sha256'] = P.sha(self.request_path)
        with patch.object(P, '_publisher_scripts') as generator, \
                self.assertRaisesRegex(AssertionError, 'protected exact-run file'):
            self.prepare()
        generator.assert_not_called()

    def test_nonprivate_intent_rejected_before_script_generation(self):
        self.asap_fixture(False)
        self.intent_path.chmod(0o644)
        with patch.object(P, '_publisher_scripts') as generator, \
                self.assertRaisesRegex(AssertionError, 'protected exact-run file'):
            self.prepare()
        generator.assert_not_called()

    def test_hardlinked_intent_rejected_before_script_generation(self):
        self.asap_fixture(False)
        os.link(self.intent_path, self.intent_path.with_name('intent-copy.json'))
        with patch.object(P, '_publisher_scripts') as generator, \
                self.assertRaisesRegex(AssertionError, 'protected exact-run file'):
            self.prepare()
        generator.assert_not_called()

    def test_symlinked_intent_rejected_before_script_generation(self):
        self.asap_fixture(False)
        original = self.intent_path.with_name('intent-original.json')
        self.intent_path.rename(original)
        self.intent_path.symlink_to(original)
        with patch.object(P, '_publisher_scripts') as generator, \
                self.assertRaisesRegex(AssertionError, 'protected exact-run file'):
            self.prepare()
        generator.assert_not_called()


# Avoid unittest discovering the imported fixture's separate test suite here.
del Fixture


if __name__ == '__main__':
    unittest.main()
