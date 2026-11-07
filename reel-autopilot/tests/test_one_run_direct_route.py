"""Offline authority, transport and no-replay checks for the one normal-route test."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[1] / 'scripts/one_run_direct_route.py'
SPEC = importlib.util.spec_from_file_location('fls_test_direct_route', PATH)
D = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(D)


class DirectRouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = Path(self.tmp.name)
        self.root = self.work / 'reel-autopilot'
        self.project = self.work / D.PROJECT_NAME
        self.project.mkdir()
        self.root.mkdir()
        self.patch = patch.multiple(D, ROOT=self.root, WORK=self.work)
        self.patch.start()
        self.now = datetime.now(timezone.utc)
        self.authority = dict(authorized=True, autonomousPublishing=True, authorizedBy=D.OWNER,
                              requiredUploadCountry='US', directFallbackAllowed=False,
                              facebookSchedulingAllowed=False)
        self.save(self.root / 'config/authorization.json', self.authority)
        self.save(self.root / 'config/facebook-stories-authorization.json', dict(authorized=True))
        self.save(self.root / 'config/settings.json', dict(enabled=True))
        self.video = self.project / 'output/reel.mp4'
        self.video.parent.mkdir()
        self.video.write_bytes(b'approved actual cut')
        self.cover = self.project / 'output/cover.jpg'
        self.cover.write_bytes(b'approved portrait')
        self.run = dict(id=D.RUN, projectPath=str(self.project), status='READY', producerPhaseActive=False,
                        videoSha256=D._sha(self.video))
        self.save(self.root / 'runs' / D.RUN / 'run.json', self.run)
        self.save(self.project / 'delivery.json', dict(video='output/reel.mp4', cover='output/cover.jpg',
                                                      sha256=D._sha(self.video), published=False))
        self.save(self.project / 'output/post-draft.json', dict(title='George Harrison'))
        self.save(self.project / 'qa/production-review.json', dict(status='PASS', videoSha256=D._sha(self.video)))
        self.record = dict(schemaVersion=1, kind='owner_one_run_direct_route', authorized=True,
                           authorizedBy=D.OWNER, runId=D.RUN, projectPath=str(self.project),
                           exactUserInstruction='try one', questionContext=D.QUESTION,
                           requestedAt=(self.now-timedelta(minutes=1)).isoformat(),
                           expiresAt=(self.now+timedelta(hours=1)).isoformat(), maximumReleases=1,
                           maximumNewUploadsPerPlatform=1, facebookStories=True, qualityExceptionUsed=False,
                           overrideMinimumGapForThisRun=False, futureRouteChange=False,
                           expectedExitIp='72.60.99.153', expectedExitCountry='IN')
        for key, path in (
                ('authorizationSha256', self.root / 'config/authorization.json'),
                ('storiesAuthorizationSha256', self.root / 'config/facebook-stories-authorization.json'),
                ('settingsSha256', self.root / 'config/settings.json'), ('videoSha256', self.video),
                ('coverSha256', self.cover), ('independentReviewSha256', self.project / 'qa/production-review.json'),
                ('deliverySha256', self.project / 'delivery.json'),
                ('postDraftSha256', self.project / 'output/post-draft.json')):
            self.record[key] = D._sha(path)
        self.manifest = self.root / 'state/one-run-direct-route' / (D.RUN+'.json')
        self.save(self.manifest, self.record)

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def save(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=2)+'\n')
        path.chmod(0o600)

    def update_record(self, **values):
        self.record.update(values)
        self.save(self.manifest, self.record)

    def binding(self):
        return {'path': str(self.manifest), 'sha256': D._sha(self.manifest)}

    def proof(self, **values):
        result = dict(mode='direct', proxyUsed=False, country='IN', ip='72.60.99.153',
                      expected_ip_matched=True, transports='requests + httplib2',
                      exceptionSha256=self.binding()['sha256'])
        result.update(values)
        return result

    def reserve(self):
        self.run.update(status='PUBLISHING', publishStartedAt=self.now.isoformat())
        self.save(self.root / 'runs' / D.RUN / 'run.json', self.run)

    def prepared(self):
        self.save(self.project / 'publish/authorization.json', dict(oneRunDirectRoute=self.binding(),
                  runId=D.RUN, approvedSha256=self.record['videoSha256'],
                  standingAuthorizationSha256=self.record['authorizationSha256']))

    def test_other_project_has_no_exception(self):
        self.assertIsNone(D.exception_for(self.work / 'another-reel'))

    def test_absent_manifest_keeps_us_default(self):
        self.manifest.unlink()
        self.assertIsNone(D.exception_for(self.project))

    def test_exact_reviewed_ready_reel_is_authorized(self):
        binding = D.exception_for(self.project, new=True, now=self.now)
        self.assertEqual(binding['record']['expectedExitCountry'], 'IN')
        self.assertEqual(binding['sha256'], self.binding()['sha256'])

    def test_expired_new_reservation_is_rejected(self):
        self.update_record(requestedAt=(self.now-timedelta(hours=1)).isoformat(), expiresAt=(self.now-timedelta(seconds=1)).isoformat())
        with self.assertRaises(AssertionError):
            D.exception_for(self.project, new=True, now=self.now)

    def test_existing_reservation_may_complete_after_expiry(self):
        self.reserve()
        self.assertIsNotNone(D.exception_for(self.project, now=self.now+timedelta(hours=2)))

    def test_reservation_outside_authority_window_is_rejected(self):
        self.reserve()
        self.run['publishStartedAt'] = (self.now+timedelta(hours=2)).isoformat()
        self.save(self.root / 'runs' / D.RUN / 'run.json', self.run)
        with self.assertRaises(AssertionError):
            D.exception_for(self.project, now=self.now+timedelta(hours=3))

    def test_existing_upload_cannot_be_replayed(self):
        self.save(self.project / 'publish/facebook-upload-attempt.json', dict(state='starting'))
        with self.assertRaises(AssertionError):
            D.exception_for(self.project, new=True, now=self.now)

    def test_existing_ledger_reservation_cannot_be_replayed(self):
        self.save(self.root / 'state/publications.json', [dict(id=D.RUN, projectPath=str(self.project))])
        with self.assertRaises(AssertionError):
            D.exception_for(self.project, new=True, now=self.now)

    def test_modified_media_is_rejected(self):
        self.video.write_bytes(b'a different cut')
        with self.assertRaises(AssertionError):
            D.exception_for(self.project, now=self.now)

    def test_modified_standing_configuration_is_rejected(self):
        self.save(self.root / 'config/settings.json', dict(enabled=True, anotherSetting=True))
        with self.assertRaises(AssertionError):
            D.exception_for(self.project, now=self.now)

    def test_unsealed_metadata_mutation_is_rejected(self):
        self.save(self.project / 'delivery.json', dict(video='output/reel.mp4', cover='output/cover.jpg', published=True))
        with self.assertRaises(AssertionError):
            D.exception_for(self.project, now=self.now)

    def test_published_metadata_update_needs_original_prepared_binding(self):
        self.reserve()
        self.prepared()
        self.save(self.project / 'delivery.json', dict(video='output/reel.mp4', cover='output/cover.jpg', published=True))
        self.assertIsNotNone(D.exception_for(self.project, now=self.now+timedelta(hours=2)))
        prepared = json.loads((self.project / 'publish/authorization.json').read_text())
        prepared['oneRunDirectRoute']['sha256'] = '0'*64
        self.save(self.project / 'publish/authorization.json', prepared)
        with self.assertRaises(AssertionError):
            D.exception_for(self.project, now=self.now)

    def test_conflicting_prepared_authorization_is_rejected_before_metadata_changes(self):
        self.save(self.project / 'publish/authorization.json', dict(runId=D.RUN))
        with self.assertRaises(AssertionError):
            D.exception_for(self.project, now=self.now)

    def test_no_quality_or_future_route_expansion(self):
        for field in ('qualityExceptionUsed', 'futureRouteChange', 'overrideMinimumGapForThisRun'):
            self.update_record(**{field: True})
            with self.assertRaises(AssertionError):
                D.exception_for(self.project, now=self.now)
            self.update_record(**{field: False})

    def test_only_exact_owner_answer_and_context_are_supported(self):
        self.update_record(exactUserInstruction='always direct')
        with self.assertRaises(AssertionError):
            D.exception_for(self.project, now=self.now)

    def test_approval_must_remain_private(self):
        self.manifest.chmod(0o644)
        with self.assertRaises(AssertionError):
            D.exception_for(self.project, now=self.now)

    def test_process_binding_and_all_proxy_environment_variants(self):
        environment = {D.MARKER_RUN: D.RUN, D.MARKER_SHA: self.binding()['sha256']}
        with patch.dict(os.environ, environment, clear=True):
            self.assertIsNotNone(D.assert_environment(self.project))
            for key in D.PROXY_KEYS:
                os.environ[key] = 'http://do-not-use.invalid:9999'
                with self.assertRaises(AssertionError):
                    D.assert_environment(self.project)
                del os.environ[key]
            os.environ[D.MARKER_SHA] = '0'*64
            with self.assertRaises(AssertionError):
                D.assert_environment(self.project)

    def test_truthful_direct_route_proof_never_labels_exit_us(self):
        self.assertTrue(D.route_ok(self.project, self.proof()))
        for changed in ({'country':'US'}, {'ip':'23.27.60.34'}, {'proxyUsed':True}, {'mode':'proxy'}, {'exceptionSha256':'0'*64}, {'transports':'requests'}):
            self.assertFalse(D.route_ok(self.project, self.proof(**changed)))

    def test_check_uses_explicit_unproxied_tls_transports(self):
        response = types.SimpleNamespace(status_code=200, text=json.dumps({'ip':'72.60.99.153', 'country':'IN'}), close=lambda:None)
        session = unittest.mock.MagicMock()
        session.__enter__.return_value = session
        session.get.return_value = response
        requests = types.SimpleNamespace(Session=unittest.mock.Mock(return_value=session))
        transport = unittest.mock.Mock()
        transport.request.return_value = (types.SimpleNamespace(status=200), response.text.encode())
        httplib2 = types.SimpleNamespace(Http=unittest.mock.Mock(return_value=transport))
        with patch.dict(sys.modules, {'requests':requests, 'httplib2':httplib2}):
            result = D.check(self.project)
        self.assertEqual(result['status'], 'PASS')
        self.assertEqual(result['exit_check']['country'], 'IN')
        self.assertFalse(session.trust_env)
        self.assertEqual(session.get.call_args.kwargs['proxies'], {})
        self.assertTrue(session.get.call_args.kwargs['verify'])
        self.assertEqual(httplib2.Http.call_args.kwargs['proxy_info'], None)
        self.assertFalse(httplib2.Http.call_args.kwargs['disable_ssl_certificate_validation'])

    def test_completed_historical_proof_survives_offload_and_configuration_changes(self):
        binding, proof = self.binding(), self.proof()
        self.video.unlink()
        self.save(self.root / 'config/settings.json', dict(enabled=False, changedLater=True))
        self.assertTrue(D.recorded_route_ok(self.project, proof, binding))
        with self.assertRaises(AssertionError):
            D.exception_for(self.project)

    def test_completed_historical_proof_survives_expiry_but_cannot_authorize_new_work(self):
        self.update_record(requestedAt=(self.now-timedelta(days=2)).isoformat(),
                           expiresAt=(self.now-timedelta(days=2)+timedelta(hours=1)).isoformat())
        self.assertTrue(D.recorded_route_ok(self.project, self.proof(), self.binding()))
        with self.assertRaises(AssertionError):
            D.exception_for(self.project, new=True, now=self.now)

    def test_completed_historical_proof_rejects_wrong_binding_and_actual_route(self):
        self.assertFalse(D.recorded_route_ok(self.project, self.proof(), dict(path=str(self.manifest), sha256='0'*64)))
        self.assertFalse(D.recorded_route_ok(self.project, self.proof(country='US'), self.binding()))
        self.assertFalse(D.recorded_route_ok(self.project, self.proof(ip='23.27.60.34'), self.binding()))
        self.assertFalse(D.recorded_route_ok(self.work / 'another-reel', self.proof(), self.binding()))

    def test_completed_historical_proof_still_requires_exact_immutable_owner_scope(self):
        self.update_record(futureRouteChange=True)
        self.assertFalse(D.recorded_route_ok(self.project, self.proof(), self.binding()))
        self.update_record(futureRouteChange=False, maximumReleases=2)
        self.assertFalse(D.recorded_route_ok(self.project, self.proof(), self.binding()))

    def test_command_rejects_arbitrary_python_and_wrong_story_run(self):
        good = self.project / 'scripts/publish.py'
        good.parent.mkdir()
        good.write_text('pass\n')
        self.assertEqual(D._command(self.project, [sys.executable, str(good), 'preflight'])[-1], 'preflight')
        other = self.work / 'unrelated.py'
        other.write_text('pass\n')
        with self.assertRaises(AssertionError):
            D._command(self.project, [sys.executable, str(other)])
        story = self.root / 'scripts/facebook_stories.py'
        story.parent.mkdir()
        story.write_text('pass\n')
        with self.assertRaises(AssertionError):
            D._command(self.project, [sys.executable, str(story), '--project', str(self.project), '--run-id', 'another'])


if __name__ == '__main__':
    unittest.main()
