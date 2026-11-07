"""Offline durable Paul Simon creation/release proof; no media or APIs."""
import copy
import importlib.util
import stat
import sys
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch


BASE = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    sys.modules[name] = value
    spec.loader.exec_module(value)
    return value


F = load('creation_intent_asap_fixture', BASE / 'tests/test_asap_release_intent.py')
R = load('creation_intent_under_test', BASE / 'scripts/creation_release_intent.py')
C, P = F.C, F.P


class CreationReleaseIntentTests(unittest.TestCase):
    def setUp(self):
        self.f = F.ASAPReleaseIntentTests('runTest')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.root, self.project, self.run, self.control = self.f.root, self.f.project, self.f.run, self.f.control
        self.f.intent_path.unlink()
        self.request_path = self.f.request_path
        self.request_id = 'paul-simon-owner-offline'
        self.brief = self.root / 'requests/paul-simon.md'
        self.brief.parent.mkdir(mode=0o700)
        self.brief.write_text('Offline exact Paul Simon archival story and complete footage plan.\n')
        self.brief.chmod(0o600)
        owner = F.A.parsed_time(self.run['createdAt']) - timedelta(minutes=1)
        self.production = {
            'id': self.request_id, 'artist': 'Paul Simon', 'briefPath': str(self.brief),
            'briefSha256': C.sha(self.brief), 'requestedAt': owner.isoformat(),
            'exactUserInstruction': R.INSTRUCTION, 'runId': self.run['id'],
            'reservedAt': self.run['createdAt'],
        }
        self.queue_path = self.root / 'state/user-production-requests.json'
        self.queue = {'schemaVersion': 1, 'requests': [dict(
            self.production, status='COMPLETED_READY', finishedAt=(self.f.clock - timedelta(minutes=1)).isoformat(),
            audit=[{'offlineHistory': True}]) ]}
        self.save_queue()
        self.run['productionRequest'] = copy.deepcopy(self.production)
        C.put(self.run)
        self.intent = {
            'schemaVersion': 1, 'kind': 'owner_creation_release_intent', 'status': 'PENDING',
            'authorized': True, 'authorizedBy': F.A.OWNER, 'publishNow': True,
            'maximumReleases': 1, 'overrideMinimumGapForThisRun': False,
            'productionRequestId': self.request_id, 'artist': 'Paul Simon',
            'briefPath': str(self.brief), 'briefSha256': C.sha(self.brief),
            'exactUserInstruction': R.INSTRUCTION, 'requestedAt': owner.isoformat(),
            'expiresAt': (owner + timedelta(hours=12)).isoformat(),
            'authorizationSha256': C.sha(self.root / 'config/authorization.json'),
        }
        self.intent_path = self.root / 'state/creation-release-intents' / (self.request_id + '.json')
        self.save_intent()

    def save_queue(self):
        C.write(self.queue_path, self.queue)
        self.queue_path.chmod(0o600)

    def save_intent(self):
        C.write(self.intent_path, self.intent)
        self.intent_path.chmod(0o600)
        self.intent_path.parent.chmod(0o700)

    def select(self, records=None):
        result = R.select(self.f.cfg, [self.run] if records is None else records, self.control)
        self.f.worker.assert_not_called()
        self.f.api.assert_not_called()
        return result

    def request(self):
        self.assertEqual(self.select(), (self.run['id'], str(self.request_path)))
        return C.read(self.request_path)

    def timing(self, request=None, run=None):
        return C.TIMING_AUTHORIZATION.validate(self.root, self.run if run is None else run,
                                             C.read(self.request_path) if request is None else request, self.f.clock)

    def test_completed_request_registers_exact_cut_without_history_or_intent_rewrite(self):
        history, intent, run = self.queue_path.read_bytes(), self.intent_path.read_bytes(), copy.deepcopy(self.run)
        request = self.request()
        self.assertEqual(request['userInstruction'], R.INSTRUCTION)
        self.assertEqual(request['productionRequest'], self.production)
        self.assertIs(request['overrideMinimumGapForThisRun'], False)
        self.assertEqual(request['ownerRequestedAt'], self.production['requestedAt'])
        self.assertEqual(request['creationIntentSha256'], C.sha(self.intent_path))
        self.assertEqual(F.A.parsed_time(request['expiresAt']), self.f.clock + timedelta(hours=2))
        self.assertEqual(stat.S_IMODE(self.request_path.stat().st_mode), 0o600)
        proof = self.timing(request)
        self.assertEqual(proof['productionRequest'], self.production)
        self.assertEqual(proof['evidenceSha256'], {str(self.brief): C.sha(self.brief), str(self.intent_path): C.sha(self.intent_path)})
        self.assertEqual(self.queue_path.read_bytes(), history)
        self.assertEqual(self.intent_path.read_bytes(), intent)
        self.assertEqual(self.run, run)
        self.f.check_request.assert_called_once()
        self.assertFalse((self.project / 'publish').exists())

    def test_pending_reserved_busy_and_blocked_are_quiet_without_workers(self):
        for status in ('PENDING', 'RESERVED', 'BLOCKED'):
            with self.subTest(status=status):
                self.queue['requests'][0]['status'] = status; self.save_queue()
                self.assertIsNone(self.select())
                self.assertFalse(self.request_path.exists())
        self.queue['requests'][0]['status'] = 'COMPLETED_READY'; self.save_queue()
        for status, active in (('PRODUCING', True), ('REVIEWING', False), ('READY', True)):
            with self.subTest(status=status):
                self.run.update(status=status, producerPhaseActive=active)
                self.assertIsNone(self.select())
                self.assertFalse(self.request_path.exists())
        self.f.check_request.assert_not_called()

    def test_completed_queue_and_run_production_bindings_must_match(self):
        for key in R.T.PRODUCTION_FIELDS:
            with self.subTest(key=key):
                old = self.run['productionRequest'][key]
                self.run['productionRequest'][key] += '-changed'
                self.assertIsNone(self.select())
                self.assertFalse(self.request_path.exists())
                self.run['productionRequest'][key] = old
        self.assertIsNone(self.select([]))
        self.assertIsNone(self.select([self.run, self.run]))

    def test_all_original_intent_scope_and_authority_fields_are_required(self):
        baseline = self.intent.copy()
        for changes in ({'authorized': False}, {'authorizedBy': 'another owner'}, {'publishNow': False},
                        {'artist': 'The Beatles'}, {'exactUserInstruction': R.INSTRUCTION + ' '},
                        {'briefSha256': '0' * 64}, {'authorizationSha256': '0' * 64},
                        {'maximumReleases': 2}, {'overrideMinimumGapForThisRun': True},
                        {'schemaVersion': True}, {'status': 'FINISHED'}):
            with self.subTest(changes=changes):
                self.intent = dict(baseline, **changes); self.save_intent()
                self.assertIsNone(self.select()); self.assertFalse(self.request_path.exists())
        self.f.check_request.assert_not_called()
        self.assertTrue(list((self.root / 'state/creation-release-holds').glob('*.json')))

    def test_expired_future_or_unbounded_owner_window_cannot_release(self):
        baseline = self.intent.copy()
        for changes in ({'expiresAt': self.f.clock.isoformat()},
                        {'expiresAt': (self.f.clock + timedelta(hours=13)).isoformat()},
                        {'requestedAt': (self.f.clock + timedelta(seconds=1)).isoformat()}):
            with self.subTest(changes=changes):
                self.intent = dict(baseline, **changes); self.save_intent()
                self.assertIsNone(self.select()); self.assertFalse(self.request_path.exists())

    def test_gate_hash_qa_and_original_brief_are_required(self):
        original = self.brief.read_bytes(); self.brief.write_bytes(original + b'changed')
        self.assertIsNone(self.select()); self.assertFalse(self.request_path.exists())
        self.brief.write_bytes(original)
        self.f.gate_path.write_bytes(self.f.gate_path.read_bytes() + b' ')
        self.assertIsNone(self.select()); self.assertFalse(self.request_path.exists())
        self.f.check_request.assert_not_called()

    def test_existing_publication_or_upload_evidence_never_registers_again(self):
        baseline = copy.deepcopy(self.run)
        for changes in ({'status': 'PUBLISHING'}, {'status': 'PUBLISHED_VERIFIED'},
                        {'publishStartedAt': self.f.clock.isoformat()}, {'receipt': {'status': 'PUBLISHED_VERIFIED'}}):
            with self.subTest(changes=changes):
                self.run.clear(); self.run.update(baseline); self.run.update(changes)
                self.assertIsNone(self.select()); self.assertFalse(self.request_path.exists())
        self.run.clear(); self.run.update(baseline)
        folder = self.project / 'publish'; folder.mkdir()
        C.write(folder / 'youtube-upload-attempt.json', {'priorAttempt': True})
        self.assertIsNone(self.select()); self.assertFalse(self.request_path.exists())
        self.f.check_request.assert_not_called()

    def test_registered_request_is_frozen_and_not_refreshed_or_replayed(self):
        self.request(); original = self.request_path.read_bytes()
        self.f.clock += timedelta(minutes=15)
        self.assertIsNotNone(self.select()); self.assertEqual(self.request_path.read_bytes(), original)
        self.run.update(status='PUBLISHING', publishStartedAt=self.f.clock.isoformat())
        self.assertIsNone(self.select()); self.assertEqual(self.request_path.read_bytes(), original)
        self.assertEqual(self.f.check_request.call_count, 2)

    def test_tampered_intent_and_changed_cut_do_not_replace_registered_request(self):
        self.request(); original = self.request_path.read_bytes()
        self.intent['expiresAt'] = (self.f.clock + timedelta(hours=8)).isoformat(); self.save_intent()
        self.assertIsNone(self.select()); self.assertEqual(self.request_path.read_bytes(), original)
        self.f.video.write_bytes(self.f.video.read_bytes() + b'changed cut')
        self.assertIsNone(self.select()); self.assertEqual(self.request_path.read_bytes(), original)

    def test_shared_timing_quote_requires_completed_request_intent_and_false_gap(self):
        request = self.request()
        for changes in ({'userInstruction': R.INSTRUCTION.lower()}, {'overrideMinimumGapForThisRun': True},
                        {'creationIntentSha256': '0' * 64}, {'creationIntentPath': None},
                        {'ownerRequestedAt': self.f.clock.isoformat()}, {'productionRequest': {}},
                        {'runReleasePolicySha256': '0' * 64}):
            with self.subTest(changes=changes), self.assertRaises((AssertionError, ValueError, OSError)):
                self.timing(dict(request, **changes))
        self.queue['requests'][0]['status'] = 'RESERVED'; self.save_queue()
        with self.assertRaises(AssertionError): self.timing(request)

    def test_shared_timing_seals_current_policy_and_no_quality_or_spacing_exception(self):
        request = self.request()
        for changes in ({'ownerPublication': {'approved': True}}, {'immediateSpacingOverride': {'approved': True}},
                        {'releaseReviewPolicy': None}, {'createdAt': '2026-10-11T12:40:00+00:00'}):
            with self.subTest(changes=changes), self.assertRaises(AssertionError):
                self.timing(request, dict(self.run, **changes))
        original = self.intent_path.read_bytes(); self.intent_path.write_bytes(original + b' ')
        with self.assertRaises(AssertionError): self.timing(request)
        self.intent_path.write_bytes(original)
        self.f.clock += timedelta(hours=2)
        with self.assertRaises(AssertionError): self.timing(request)

    def test_private_intent_brief_and_request_are_required(self):
        self.intent_path.chmod(0o644)
        self.assertIsNone(self.select()); self.assertFalse(self.request_path.exists())
        self.intent_path.chmod(0o600); self.brief.chmod(0o644)
        self.assertIsNone(self.select()); self.assertFalse(self.request_path.exists())
        self.brief.chmod(0o600); self.request()
        self.request_path.chmod(0o644)
        self.assertIsNone(self.select())

    def test_publisher_selector_falls_back_only_to_existing_creation_intent(self):
        self.f.intent_path.parent.rmdir()
        selector = Mock(return_value=(self.run['id'], str(self.request_path)))
        with patch.object(C, 'module', return_value=types.SimpleNamespace(select=selector)) as modules:
            self.assertEqual(C._queued_asap_timing(self.f.cfg, [self.run]), (self.run['id'], str(self.request_path)))
        modules.assert_called_once_with('fls_creation_release_intent', self.root / 'scripts/creation_release_intent.py')
        selector.assert_called_once()

    def test_new_finish_reason_does_not_rewrite_past_audit(self):
        original = copy.deepcopy(self.queue['requests'][0]['audit'])
        C._finish_production_request(self.run)
        saved = C.read(self.queue_path)['requests'][0]
        self.assertEqual(saved['audit'][:-1], original)
        self.assertEqual(saved['audit'][-1]['reason'], 'Producer release checks complete; independent review not performed')

    def test_existing_publisher_seals_creation_intent_and_brief_without_independent_claim(self):
        self.request()
        self.run['immediatePublicationRequest'] = C._immediate_request(str(self.request_path), self.run)
        fixture = self
        class FrozenDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                return fixture.f.clock.astimezone(tz) if tz else fixture.f.clock.replace(tzinfo=None)
        with patch.object(P, 'datetime', FrozenDateTime), patch.object(P, '_publisher_scripts', return_value={}):
            folder = P.prepare(self.project, self.run)
        sealed = P.read(folder / 'gate-inputs.json')
        self.assertEqual(sealed[str(self.intent_path)], C.sha(self.intent_path))
        self.assertEqual(sealed[str(self.brief)], C.sha(self.brief))
        self.assertEqual(sealed[str(self.request_path)], C.sha(self.request_path))
        approval = P.read(folder / 'authorization.json')
        self.assertEqual(approval['productionRequest'], self.production)
        self.assertEqual(approval['originalInstruction'], R.INSTRUCTION)
        self.assertIs(approval['overrideMinimumGapForThisRun'], False)
        self.assertIs(approval['qualityExceptionUsed'], False)
        self.assertNotIn('independentReviewStatus', approval)
        self.f.api.assert_not_called()


if __name__ == '__main__':
    unittest.main()
