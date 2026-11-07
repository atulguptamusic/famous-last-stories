"""Offline Story checks for the single normal-route experiment; no API calls."""
import hashlib
import importlib.util
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch


BASE = Path(__file__).resolve().parents[1]


def module(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


S = module('one_direct_stories_under_test', BASE / 'scripts/facebook_stories.py')
D = module('one_direct_stories_route_validator', BASE / 'scripts/one_run_direct_route.py')


class OneDirectStoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='offline-one-direct-stories-')
        self.addCleanup(self.tmp.cleanup)
        self.work = Path(self.tmp.name)
        self.root = self.work / 'reel-autopilot'
        self.project = self.work / D.PROJECT_NAME
        self.rid = D.RUN
        self.video = self.project / 'output/reel.mp4'
        self.video.parent.mkdir(parents=True)
        self.video.write_bytes(b'approved source video')
        self.cover = self.project / 'output/cover.jpg'
        self.cover.write_bytes(b'approved cover')
        self.sha = self.digest(self.video)
        self.evidence = self.root / 'runs' / self.rid / 'facebook-stories'
        self.auth = dict(authorized=True, enabled=True, facebookPageId=S.PAGE_ID,
            requiredUploadCountry='US', requiredExitIp='23.27.60.34', directFallbackAllowed=False,
            schedulingAllowed=False, modifyExistingReels=False, maxNewStoryContainersPerRun=1,
            uncertainMutationRetryAllowed=False, maxStoryDurationSeconds=60,
            existingRunIds=[self.rid], futureReels=True, enabledAt='2026-10-03T18:01:00+00:00')
        self.standing = dict(authorized=True, autonomousPublishing=True, authorizedBy=D.OWNER,
            requiredUploadCountry='US', directFallbackAllowed=False, facebookSchedulingAllowed=False)
        self.write(self.root / 'config/authorization.json', self.standing)
        self.write(self.root / 'config/facebook-stories-authorization.json', self.auth)
        self.write(self.root / 'config/settings.json', {'enabled': True})
        self.write(self.project / 'qa/production-review.json', {'status': 'PASS', 'videoSha256': self.sha})
        self.write(self.project / 'output/post-draft.json', {'title': 'fixture'})
        self.delivery = dict(published=True, status='PUBLISHED_VERIFIED', sha256=self.sha,
            durationSeconds=26.3, video=str(self.video), cover=str(self.cover))
        self.write(self.project / 'delivery.json', self.delivery)
        self.final = dict(status='PUBLISHED_VERIFIED', runId=self.rid, sha256=self.sha,
            facebook='https://www.facebook.com/reel/8001/', verifiedAt=datetime.now(timezone.utc).isoformat())
        self.run = dict(id=self.rid, status='PUBLISHED_VERIFIED', projectPath=str(self.project),
            videoSha256=self.sha, receipt=self.final)
        self.write(self.project / 'publish/facebook-upload-receipt.json',
            dict(success=True, page_id=S.PAGE_ID, video_id='8001', sha256=self.sha,
                 inspection={'id': '8001', 'status': {'publishing_phase': {'publish_status': 'published'}}}))
        self.clock = datetime.now(timezone.utc)
        self.record = dict(schemaVersion=1, kind='owner_one_run_direct_route', authorized=True,
            authorizedBy=D.OWNER, runId=self.rid, projectPath=str(self.project), exactUserInstruction='try one',
            questionContext=D.QUESTION, requestedAt=(self.clock-timedelta(minutes=5)).isoformat(),
            expiresAt=(self.clock+timedelta(hours=1)).isoformat(), maximumReleases=1,
            maximumNewUploadsPerPlatform=1, facebookStories=True, qualityExceptionUsed=False,
            overrideMinimumGapForThisRun=False, futureRouteChange=False,
            expectedExitIp='72.60.99.153', expectedExitCountry='IN',
            authorizationSha256=self.digest(self.root / 'config/authorization.json'),
            storiesAuthorizationSha256=self.digest(self.root / 'config/facebook-stories-authorization.json'),
            settingsSha256=self.digest(self.root / 'config/settings.json'), videoSha256=self.sha,
            coverSha256=self.digest(self.cover), independentReviewSha256=self.digest(self.project / 'qa/production-review.json'),
            deliverySha256=self.digest(self.project / 'delivery.json'),
            postDraftSha256=self.digest(self.project / 'output/post-draft.json'))
        self.record_path = self.root / 'state/one-run-direct-route' / (self.rid + '.json')
        self.write(self.record_path, self.record)
        self.binding = {'path': str(self.record_path), 'sha256': self.digest(self.record_path)}
        self.prepared = dict(runId=self.rid, approvedSha256=self.sha,
            standingAuthorizationSha256=self.record['authorizationSha256'], oneRunDirectRoute=self.binding)
        self.write(self.project / 'publish/authorization.json', self.prepared)
        self.proof = dict(mode='direct', proxyUsed=False, country='IN', ip='72.60.99.153',
            expected_ip_matched=True, transports='requests + httplib2', exceptionSha256=self.binding['sha256'])
        self.final.update(oneRunDirectRoute=self.binding, uploadRoutes={'facebook': self.proof})
        self.sync_final()
        self.addCleanup(patch.stopall)
        patch.object(D, 'ROOT', self.root).start()
        patch.object(D, 'WORK', self.work).start()
        patch.object(S, '_direct_route_module', return_value=D).start()

    @staticmethod
    def digest(path):
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    def write(self, path, value):
        S.durable(path, value)

    def sync_final(self):
        self.run['receipt'] = self.final
        self.write(self.root / 'runs' / self.rid / 'run.json', self.run)
        self.write(self.project / 'publish/final-receipt.json', self.final)

    def context(self):
        return S.load_context(self.root, self.work, self.project, self.rid)

    def test_exact_test_context_preserves_standing_auth_and_binds_story_evidence(self):
        before = (self.root / 'config/facebook-stories-authorization.json').read_bytes()
        context = self.context()
        self.assertEqual(context['oneRunDirectRoute'], self.binding)
        self.assertEqual(S.base_receipt(context)['oneRunDirectRoute'], self.binding)
        self.assertEqual((self.root / 'config/facebook-stories-authorization.json').read_bytes(), before)

    def test_prepared_and_final_bindings_must_both_match(self):
        for document in ['prepared', 'final']:
            with self.subTest(document=document):
                original = dict(self.prepared if document == 'prepared' else self.final)
                if document == 'prepared':
                    self.write(self.project / 'publish/authorization.json', dict(self.prepared, oneRunDirectRoute={'path': 'wrong', 'sha256': '0'*64}))
                else:
                    self.final['oneRunDirectRoute'] = {'path': 'wrong', 'sha256': '0'*64}
                    self.sync_final()
                with self.assertRaises(S.StoryHold):
                    self.context()
                if document == 'prepared':
                    self.write(self.project / 'publish/authorization.json', original)
                else:
                    self.final = original
                    self.sync_final()

    def test_route_claims_are_checked_against_actual_bound_exit(self):
        for change in ({'country': 'US'}, {'ip': '8.8.8.8'}, {'proxyUsed': True},
                       {'mode': 'proxy'}, {'expected_ip_matched': False},
                       {'exceptionSha256': '0'*64}, {'transports': 'requests'}):
            with self.subTest(change=change):
                self.final['uploadRoutes']['facebook'] = dict(self.proof, **change)
                self.sync_final()
                with self.assertRaises(S.StoryHold):
                    self.context()

    def test_direct_environment_requires_exact_markers_and_no_proxy_keys(self):
        good = {D.MARKER_RUN: self.rid, D.MARKER_SHA: self.binding['sha256']}
        with patch.dict(os.environ, good, clear=True):
            S.proxy_environment(self.project)
        for extra in ({}, {D.MARKER_SHA: '0'*64}, {'ALL_PROXY': 'http://example.test:8114'},
                      {'HTTPS_PROXY': 'http://example.test:8114'}, {'NO_PROXY': 'facebook.com'}):
            env = dict(good, **extra) if extra else {}
            with self.subTest(extra=extra), patch.dict(os.environ, env, clear=True):
                with self.assertRaises(S.StoryHold):
                    S.proxy_environment(self.project)

    def test_ordinary_projects_and_default_call_cannot_use_normal_connection(self):
        with patch.dict(os.environ, {}, clear=True):
            for project in [None, self.work / 'another-project']:
                with self.subTest(project=project), self.assertRaises(S.StoryHold):
                    S.proxy_environment(project)
        self.record_path.unlink()
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(S.StoryHold):
            S.proxy_environment(self.project)

    def test_expired_unreserved_exception_is_held_without_any_mutation(self):
        self.record['requestedAt'] = (self.clock-timedelta(hours=2)).isoformat()
        self.record['expiresAt'] = (self.clock-timedelta(minutes=1)).isoformat()
        self.write(self.record_path, self.record)
        with self.assertRaises(S.StoryHold):
            self.context()
        self.assertFalse(self.evidence.exists())

    def test_changed_existing_attempt_exception_cannot_reconcile_or_repeat(self):
        context = self.context()
        attempt = dict(S.base_receipt(context), state='finish-requested', storyVideoId='9002')
        attempt['oneRunDirectRoute'] = dict(self.binding, sha256='0'*64)
        self.write(self.evidence / 'attempt.json', attempt)
        api = Mock()
        api.stories.return_value = []
        with self.assertRaises(S.StoryHold) as caught:
            S.execute(context, api, probe=lambda file: 26.3, sleep=lambda seconds: None)
        self.assertEqual(caught.exception.code, 'ATTEMPT_MISMATCH')
        api.start.assert_not_called()
        api.transfer.assert_not_called()
        api.finish.assert_not_called()

    def cleanup_fixture(self):
        context = self.context()
        receipt = dict(S.base_receipt(context), success=True, status='PUBLISHED_VERIFIED',
            uploadRoute=self.proof, storyVideoId='9002', postId='7003', completeCoverage=True)
        self.write(self.evidence / 'receipt.json', receipt)
        self.write(self.evidence / 'attempt.json', dict(S.base_receipt(context), state='verified',
            storyVideoId='9002', postId='7003', durationSeconds=26.3))
        return receipt

    def test_verified_direct_story_cleanup_uses_exact_bound_route(self):
        self.cleanup_fixture()
        cleaned = S.cleanup_success_assets(self.root, self.rid)
        self.assertEqual(cleaned['status'], 'COMPLETE')
        self.assertEqual(cleaned['removed'], [])

    def test_cleanup_retains_assets_when_exception_proof_or_binding_missing(self):
        receipt = self.cleanup_fixture()
        receipt.pop('oneRunDirectRoute')
        self.write(self.evidence / 'receipt.json', receipt)
        self.assertEqual(S.cleanup_success_assets(self.root, self.rid)['status'], 'HELD')
        receipt = self.cleanup_fixture()
        self.record_path.unlink()
        self.assertEqual(S.cleanup_success_assets(self.root, self.rid)['status'], 'HELD')
        self.assertTrue(self.video.exists())


if __name__ == '__main__':
    unittest.main()
