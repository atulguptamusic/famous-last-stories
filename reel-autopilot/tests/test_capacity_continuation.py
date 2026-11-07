"""Offline capacity evidence, one-shot budget and real-review handoff checks."""
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import tempfile
import types
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('capacity_continuation_under_test', BASE / 'scripts/capacity_continuation.py')
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class CapacityFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.root = self.work / 'reel-autopilot'
        self.rid = '20261012T064503Z'
        self.folder = self.root / 'runs' / self.rid
        self.project = self.work / ('remotion-auto-fixture-' + self.rid)
        self.session_id = '01a12edb-93a3-7e23-9c0e-94dee622361e'
        self.sessions = self.work / 'sessions'
        for folder in (self.folder, self.root / 'config', self.root / 'production',
                       self.root / 'state/capacity-continuations', self.sessions / '2026/10/12',
                       self.project / 'public/source', self.project / 'research',
                       self.project / 'src', self.project / 'output'):
            folder.mkdir(parents=True, mode=0o700)
        self.cfg = {'model': 'gpt-6.1-sol', 'reasoningEffort': 'high', 'maxProductionMinutes': 95,
                    'maxReviewMinutes': 20, 'enabled': True}
        self.clock = datetime(2026, 10, 12, 10, tzinfo=timezone.utc)
        self.binding = {'mode': 'independent', 'maxReviewMinutes': 20,
                        'fixture': 'unchanged actual review contract'}
        self.locks = set()
        self.lock_busy = None
        self.process_stopped = True
        self.disk_ok = True
        self.worker_failure = None
        self.worker_result = 'READY_FOR_REVIEW'
        self.worker_source_change = False
        self.worker_session_change = False
        self.worker_activation_change = False
        self.review_failure = None
        self.workers = []
        self.reviews = []
        self.notices = []
        self.disk_checks = []
        self.write(self.root / 'config/settings.json', self.cfg)
        self.write(self.root / 'config/authorization.json', {'authorized': True, 'fixture': 'standing authorization'})
        self.write(self.root / 'production/worker-output.schema.json', {'fixture': True})
        self.write_bytes(self.root / 'production/worker-prompt.md', b'Offline real producer contract\n')
        self.write_bytes(self.project / 'public/source/original.mp4', b'offline immutable archival source')
        self.write_bytes(self.project / 'output/reel.mp4', b'offline current final export')
        self.write(self.project / 'research/sources.json', {'sources': [
            {'key': 'official', 'file': 'public/source/original.mp4',
             'url': 'https://example.test/official', 'sha256': digest(self.project / 'public/source/original.mp4')}]})
        for name in ('research/source-map.json', 'research/final-edit-plan.json', 'src/timeline.json'):
            self.write(self.project / name, {'fixture': 'actual retained input'})
        self.original = {'id': self.rid, 'status': 'BLOCKED', 'productionAttempt': 1,
                         'createdAt': '2026-10-12T06:45:03.765637+00:00',
                         'updatedAt': '2026-10-12T08:04:16.425628+00:00',
                         'productionWorkerGrantSeconds': 5700, 'producerModel': 'gpt-6.1-sol',
                         'independentReviewActivation': self.binding,
                         'failure': 'Codex worker failed (1); inspect local run log'}
        self.write(self.folder / 'run.json', self.original)
        self.phase = {'runId': self.rid, 'invocationId': '5b29877747b842a9bb9cf901e6b904c6',
                      'serviceMainPID': 989854, 'phase': 'production_worker',
                      'phaseStartedAt': '2026-10-12T06:45:03.789815+00:00',
                      'workerGrantSeconds': 5700, 'runStatus': 'PRODUCING'}
        self.write(self.root / 'state/producer-service-phase.json', self.phase)
        self.log = ('OpenAI Codex v0.162.1\n--------\nworkdir: ' + str(self.work)
                    + '\nmodel: gpt-6.1-sol\nsession id: ' + self.session_id
                    + '\n--------\nuser\nOriginal worker prompt\nERROR: Selected model is at capacity.\n')
        self.write_bytes(self.folder / 'producer.log', self.log.encode())
        self.rollout = self.sessions / '2026/10/12' / ('rollout-2026-10-12T06-45-04-' + self.session_id + '.jsonl')
        self.records = [
            {'timestamp': '2026-10-12T06:45:05.018Z', 'type': 'session_meta',
             'payload': {'id': self.session_id, 'session_id': self.session_id,
                         'cwd': str(self.work), 'source': 'exec', 'originator': 'codex_exec'}},
            {'timestamp': '2026-10-12T06:45:05.020Z', 'type': 'event_msg',
             'payload': {'type': 'task_started', 'turn_id': 'original-turn'}},
            {'timestamp': '2026-10-12T08:04:15.961Z', 'type': 'event_msg',
             'payload': {'type': 'task_complete', 'turn_id': 'original-turn',
                         'last_agent_message': None,
                         'error': {'codex_error_info': 'server_overloaded',
                                   'message': 'Selected model is at capacity.'}}},
        ]
        self.write_rollout()
        self.path = self.root / 'state/capacity-continuations' / (self.rid + '.json')
        self.req = {'schemaVersion': 1, 'kind': 'owner_capacity_continuation', 'authorized': True,
                    'exactUserInstruction': 'fix bro', 'runId': self.rid,
                    'projectPath': str(self.project), 'requestedAt': '2026-10-12T09:50:00+00:00',
                    'expiresAt': '2026-10-12T21:50:00+00:00', 'maximumContinuations': 1,
                    'allowPublication': False, 'qualityExceptionUsed': False,
                    'runSha256': digest(self.folder / 'run.json'), 'logSha256': digest(self.folder / 'producer.log'),
                    'rolloutPath': str(self.rollout), 'rolloutSha256': digest(self.rollout),
                    'sessionId': self.session_id, 'phasePath': str(self.root / 'state/producer-service-phase.json'),
                    'phaseSha256': digest(self.root / 'state/producer-service-phase.json'),
                    'grantedWorkerSeconds': 5700, 'elapsedWorkerSeconds': 4753, 'remainingWorkerSeconds': 947,
                    'retainedEvidenceSha256': self.evidence(self.project),
                    'retainedVideoSha256': digest(self.project / 'output/reel.mp4'),
                    'originalSourcesSha256': {str(self.project / 'research/sources.json'): digest(self.project / 'research/sources.json'),
                                              str(self.project / 'public/source/original.mp4'): digest(self.project / 'public/source/original.mp4')},
                    'authorizationSha256': digest(self.root / 'config/authorization.json'),
                    'settingsSha256': digest(self.root / 'config/settings.json')}
        self.write(self.path, self.req)
        self.C = types.SimpleNamespace(
            ROOT=self.root, WORK=self.work, NOW=lambda: self.clock,
            sha=digest, read=self.read, put=self.put, lock=self.lock,
            assert_enabled=lambda: self.cfg if self.cfg['enabled'] else self.fail('disabled automation'),
            _owned_request_bytes=self.owned, _production_resume_evidence=self.evidence,
            runs=lambda: [self.read(self.folder / 'run.json')], publications=lambda: [],
            _owner_artist_focus=lambda: (None, None), _check_requested_artist=lambda *a: None,
            REVIEW_ACTIVATION=types.SimpleNamespace(validate_run=self.validate_review),
            _blocked_project_process_snapshot=self.processes, _require_production_disk=self.disk,
            worker=self.worker, _adopt_producer_phase=self.adopt,
            review_project=self.review, _finish_production_request=lambda run: None,
            failure_text=lambda error, limit: (str(error) or type(error).__name__)[:limit],
            notify=lambda *args, **kw: self.notices.append((args, kw)))
        sessions_patch = patch.object(M, 'SESSIONS_ROOT', self.sessions)
        sessions_patch.start(); self.addCleanup(sessions_patch.stop)

    def write_bytes(self, path, raw):
        Path(path).write_bytes(raw); Path(path).chmod(0o600)

    def write(self, path, value):
        self.write_bytes(path, (json.dumps(value, indent=2) + '\n').encode())

    def write_rollout(self):
        self.write_bytes(self.rollout, b''.join((json.dumps(j) + '\n').encode() for j in self.records))

    def read(self, path):
        return json.loads(Path(path).read_text())

    def owned(self, path, root, maximum, label):
        path, root = Path(path), Path(root)
        assert path.is_absolute() and path == path.resolve() and path.is_relative_to(root), label + ' unsafe path'
        st = path.lstat()
        assert stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and not st.st_mode & 0o022, label + ' ownership/mode differs'
        assert 0 < st.st_size <= maximum, label + ' size differs'
        return path.read_bytes()

    def evidence(self, project):
        project = Path(project)
        for name in ('output/reel.mp4', 'research/sources.json', 'research/source-map.json',
                     'research/final-edit-plan.json', 'src/timeline.json'):
            assert (project / name).is_file(), 'retained required input missing'
        return {str(path): digest(path) for path in project.rglob('*') if path.is_file()}

    def put(self, run):
        if run['status'] not in {'PRODUCING', 'REVIEWING'} and 'producerPhaseActive' in run:
            run['producerPhaseActive'] = False
        run['updatedAt'] = self.clock.isoformat()
        self.write(self.folder / 'run.json', run)

    @contextmanager
    def lock(self, name):
        if name in self.locks or name == self.lock_busy:
            yield False; return
        self.locks.add(name)
        try:
            yield True
        finally:
            self.locks.remove(name)

    def validate_review(self, root, cfg, run, now):
        assert run.get('independentReviewActivation') == self.binding, 'independent binding changed'

    def processes(self, project, run):
        assert self.process_stopped, 'worker/project remains active'
        assert run['producerPhase'] == self.phase
        return {'stoppedProducerAndProjectProcesses': True}

    def disk(self, cfg, project):
        self.disk_checks.append(str(project))
        assert self.disk_ok, 'disk reserve unavailable'
        return {'fixture': 'existing project headroom, unchanged reserve'}

    def worker(self, prompt, out, log, model, effort, minutes, schema, resume_session=None):
        run = self.read(self.folder / 'run.json')
        self.workers.append({'seconds': minutes * 60, 'session': resume_session,
                             'run': run, 'prompt': prompt})
        assert run['status'] == 'PRODUCING' and run['produceCapacityResumeRequested'] is False
        assert run['productionAttempt'] == 1 and not run.get('repairAttempts')
        assert run['capacityContinuationReservation']['workerSeconds'] == 947
        assert resume_session == self.session_id
        phase = dict(self.phase, phase=M.PHASE, phaseStartedAt=self.clock.isoformat(),
                     workerGrantSeconds=947, invocationId='f' * 32)
        run.update(producerPhase=phase, producerPhaseActive=True)
        self.put(run)
        if self.worker_failure:
            raise RuntimeError(self.worker_failure)
        if self.worker_source_change:
            self.write_bytes(self.project / 'public/source/original.mp4', b'changed source')
        if self.worker_session_change:
            self.write_bytes(self.rollout, b'changed history')
        else:
            with self.rollout.open('ab') as target:
                target.write(b'{"type":"event_msg","payload":{"type":"task_started"}}\n')
        if self.worker_activation_change:
            run['independentReviewActivation'] = {'mode': 'fake'}
            self.put(run)
        self.write(self.project / 'delivery.json', {'status': 'READY_FOR_REVIEW', 'published': False,
                   'projectPath': str(self.project), 'title': 'Same supported story',
                   'video': str(self.project / 'output/reel.mp4'),
                   'sha256': digest(self.project / 'output/reel.mp4')})
        result = {'status': self.worker_result, 'projectPath': str(self.project)}
        self.write(out, result)
        return result

    def adopt(self, run):
        current = self.read(self.folder / 'run.json')
        for key in ('producerPhase', 'producerPhaseActive', 'productionWorkerStartedAt'):
            if key in current:
                run[key] = current[key]
        if self.worker_activation_change:
            run['independentReviewActivation'] = current['independentReviewActivation']

    def review(self, run, cfg):
        assert run['status'] == 'REVIEWING' and (self.project / 'delivery.json').exists()
        self.reviews.append(run['id'])
        if self.review_failure:
            raise RuntimeError(self.review_failure)

    def change_request(self, **updates):
        self.req.update(updates); self.write(self.path, self.req)

    def change_run(self, **updates):
        r = self.read(self.folder / 'run.json'); r.update(updates)
        self.write(self.folder / 'run.json', r)
        self.change_request(runSha256=digest(self.folder / 'run.json'))

    def bind(self):
        return M.request(self.C, self.rid, self.path, self.cfg)

    def continue_run(self):
        with self.lock('producer') as acquired:
            self.assertTrue(acquired)
            return M.continue_locked(self.C, self.rid, self.cfg)


class CapacityTests(CapacityFixture):
    def test_binding_preserves_history_and_real_unused_budget(self):
        before = (self.folder / 'run.json').read_bytes()
        outcome = self.bind()
        self.assertEqual(outcome['remainingWorkerSeconds'], 947)
        self.assertFalse(outcome['workerStarted']); self.assertFalse(outcome['publicationAuthorized'])
        run = self.read(self.folder / 'run.json')
        self.assertEqual(run['failure'], self.original['failure'])
        self.assertEqual(run['producerPhase'], self.phase)
        self.assertFalse(run['producerPhaseActive']); self.assertEqual(run['productionAttempt'], 1)
        self.assertNotIn('repairAttempts', run)
        audit = self.read(self.folder / 'capacity-continuation-audit.json')
        self.assertEqual(audit['originalRunRaw'].encode(), before)
        self.assertEqual(audit['newProductionAttempts'], 0)
        self.assertEqual(audit['newRepairAttempts'], 0)
        self.assertEqual(self.workers, [])

    def test_exact_session_resume_then_real_independent_review(self):
        self.bind()
        result = self.continue_run()
        self.assertEqual(result['status'], 'READY')
        self.assertEqual(self.workers[0]['seconds'], 947)
        self.assertEqual(self.workers[0]['session'], self.session_id)
        self.assertEqual(self.reviews, [self.rid])
        self.assertEqual(result['remainingProductionSeconds'], 0)
        self.assertEqual(result['capacityContinuationReservation']['outcome'], 'ready')
        self.assertEqual(result['independentReviewActivation'], self.binding)
        self.assertNotIn('repairAttempts', result)
        self.assertNotIn('receipt', result)
        self.assertIn('BEFORE any new narration', self.workers[0]['prompt'])
        self.assertIn('specific raw Webb/web/Spudweb', self.workers[0]['prompt'])

    def test_pending_identity_is_read_only_and_accounts_existing_project(self):
        self.bind()
        before = {str(p): digest(p) for p in self.root.rglob('*') if p.is_file()}
        p = M.pending_project(self.C, self.C.runs(), self.cfg)
        self.assertEqual(p, self.project)
        after = {str(p): digest(p) for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(before, after); self.assertEqual(self.workers, [])

    def test_bound_pending_survives_later_legitimate_service_phase(self):
        self.bind()
        later = dict(self.phase, runId='20261012T100500Z', invocationId='1' * 32,
                     serviceMainPID=123456, phaseStartedAt='2026-10-12T10:05:00+00:00')
        self.write(self.root / 'state/producer-service-phase.json', later)
        self.assertEqual(M.pending_project(self.C, self.C.runs(), self.cfg), self.project)
        result = self.continue_run()
        self.assertEqual(result['status'], 'READY')
        self.assertEqual(len(self.workers), 1)
        self.assertEqual(self.workers[0]['seconds'], 947)

    def test_unbound_request_cannot_adopt_an_overwritten_live_phase(self):
        self.write(self.root / 'state/producer-service-phase.json', dict(self.phase, runId='20261012T100500Z'))
        with self.assertRaisesRegex(AssertionError, 'original service phase changed'):
            self.bind()
        self.assertFalse((self.folder / 'capacity-continuation-audit.json').exists())
        self.assertEqual(self.workers, [])

    def test_frozen_phase_tampering_is_rejected_even_if_audit_marker_is_resealed(self):
        self.bind()
        path = self.folder / 'capacity-continuation-audit.json'
        audit = self.read(path)
        audit['originalPhase']['phaseStartedAt'] = '2026-10-12T07:00:00+00:00'
        audit['originalPhaseRaw'] = json.dumps(audit['originalPhase'], indent=2) + '\n'
        self.write(path, audit)
        run = self.read(self.folder / 'run.json')
        run['capacityContinuationRequest']['auditSha256'] = digest(path)
        self.write(self.folder / 'run.json', run)
        with self.assertRaisesRegex(AssertionError, 'frozen original service phase changed'):
            self.continue_run()
        self.assertEqual(self.workers, [])

    def test_original_frozen_phase_compatibility_requires_exact_original_digest(self):
        self.bind()
        path = self.folder / 'capacity-continuation-audit.json'
        audit = self.read(path); audit.pop('originalPhaseRaw')
        self.write(path, audit)
        run = self.read(self.folder / 'run.json')
        run['capacityContinuationRequest']['auditSha256'] = digest(path)
        self.write(self.folder / 'run.json', run)
        self.write(self.root / 'state/producer-service-phase.json', dict(self.phase, runId='later-legitimate-run'))
        self.assertEqual(M.pending_project(self.C, self.C.runs(), self.cfg), self.project)

    def test_pending_absent_returns_none(self):
        self.assertIsNone(M.pending_project(self.C, self.C.runs(), self.cfg))

    def test_quoted_error_string_does_not_prove_server_capacity(self):
        self.records[-1]['payload']['error']['codex_error_info'] = 'other_error'
        self.records.insert(-1, {'type': 'response_item', 'payload': {'text': 'server_overloaded Selected model is at capacity.'}})
        self.write_rollout(); self.change_request(rolloutSha256=digest(self.rollout))
        with self.assertRaisesRegex(AssertionError, 'Actual CLI turn'):
            self.bind()
        self.assertEqual(self.workers, [])

    def test_another_session_turn_is_not_initial_interruption(self):
        self.records.append(self.records[1]); self.write_rollout()
        self.change_request(rolloutSha256=digest(self.rollout))
        with self.assertRaisesRegex(AssertionError, 'another turn'):
            self.bind()

    def test_session_identity_and_cwd_are_actual_metadata(self):
        for field, value in (('cwd', '/other/workspace'), ('session_id', 'wrong-session')):
            with self.subTest(field=field):
                saved = self.records[0]['payload'][field]
                self.records[0]['payload'][field] = value; self.write_rollout()
                self.change_request(rolloutSha256=digest(self.rollout))
                with self.assertRaisesRegex(AssertionError, 'identity/workspace'):
                    self.bind()
                self.records[0]['payload'][field] = saved

    def test_no_time_reset_or_second_grant(self):
        for key, value in (('remainingWorkerSeconds', 5700), ('remainingWorkerSeconds', 948),
                           ('elapsedWorkerSeconds', 4752), ('grantedWorkerSeconds', 5800)):
            with self.subTest(key=key, value=value):
                saved = self.req[key]; self.change_request(**{key: value})
                with self.assertRaises(AssertionError):
                    self.bind()
                self.change_request(**{key: saved})
        self.assertEqual(self.workers, [])

    def test_wrong_owner_instruction_expiry_and_publication_scope_rejected(self):
        for key, value in (('exactUserInstruction', 'another message'),
                           ('allowPublication', True), ('qualityExceptionUsed', True),
                           ('maximumContinuations', 2), ('expiresAt', '2026-10-12T09:59:00+00:00')):
            with self.subTest(key=key):
                old = self.req[key]; self.change_request(**{key: value})
                with self.assertRaises(AssertionError):
                    self.bind()
                self.change_request(**{key: old})

    def test_request_permissions_symlinks_and_aliases_fail_closed(self):
        self.path.chmod(0o644)
        with self.assertRaisesRegex(AssertionError, 'private'):
            self.bind()
        self.path.chmod(0o600)
        alias = self.path.with_suffix('.alias'); os.link(self.path, alias)
        with self.assertRaisesRegex(AssertionError, 'singly linked'):
            self.bind()
        alias.unlink()
        self.path.rename(alias); self.path.symlink_to(alias)
        with self.assertRaises(AssertionError):
            self.bind()

    def test_evidence_changes_before_request_are_held(self):
        self.write_bytes(self.project / 'output/reel.mp4', b'new unmatched bytes')
        with self.assertRaisesRegex(AssertionError, 'project changed'):
            self.bind()

    def test_legitimate_empty_optional_logs_remain_hash_bound_and_protected(self):
        (self.project / 'qa').mkdir()
        log = self.project / 'qa/typecheck.log'
        self.write_bytes(log, b'')
        self.change_request(retainedEvidenceSha256=self.evidence(self.project))
        self.bind()
        self.assertEqual(M.pending_project(self.C, self.C.runs(), self.cfg), self.project)
        self.assertEqual(self.req['retainedEvidenceSha256'][str(log)], hashlib.sha256(b'').hexdigest())
        self.write_bytes(log, b'added after binding')
        with self.assertRaisesRegex(AssertionError, 'project changed'):
            self.continue_run()
        self.assertEqual(self.workers, [])

    def test_empty_optional_logs_still_reject_aliases_and_writable_modes(self):
        (self.project / 'qa').mkdir()
        log = self.project / 'qa/typecheck.log'
        self.write_bytes(log, b'')
        self.change_request(retainedEvidenceSha256=self.evidence(self.project))
        log.chmod(0o666)
        with self.assertRaisesRegex(AssertionError, 'ownership/mode'):
            self.bind()
        log.chmod(0o600)
        alias = self.work / 'outside-alias.log'; os.link(log, alias)
        with self.assertRaisesRegex(AssertionError, 'aliased'):
            self.bind()

    def test_required_video_and_original_source_must_not_be_empty(self):
        for name in ('output/reel.mp4', 'public/source/original.mp4'):
            with self.subTest(name=name):
                file = self.project / name; previous = file.read_bytes()
                self.write_bytes(file, b'')
                if name.startswith('public/'):
                    manifest = self.read(self.project / 'research/sources.json')
                    manifest['sources'][0]['sha256'] = digest(file)
                    self.write(self.project / 'research/sources.json', manifest)
                self.change_request(retainedEvidenceSha256=self.evidence(self.project),
                                    retainedVideoSha256=digest(self.project / 'output/reel.mp4'),
                                    originalSourcesSha256={str(self.project / 'research/sources.json'): digest(self.project / 'research/sources.json'),
                                                          str(self.project / 'public/source/original.mp4'): digest(self.project / 'public/source/original.mp4')})
                with self.assertRaisesRegex(AssertionError, 'size differs'):
                    self.bind()
                self.write_bytes(file, previous)

    def test_empty_request_and_rollout_are_never_permitted(self):
        previous = self.path.read_bytes()
        self.write_bytes(self.path, b'')
        with self.assertRaisesRegex(AssertionError, 'size differs'):
            self.bind()
        self.write_bytes(self.path, previous)
        self.write_bytes(self.rollout, b'')
        self.change_request(rolloutSha256=digest(self.rollout))
        with self.assertRaisesRegex(AssertionError, 'size differs'):
            self.bind()

    def test_original_source_manifest_must_be_complete(self):
        self.change_request(originalSourcesSha256={})
        with self.assertRaisesRegex(AssertionError, 'source set'):
            self.bind()

    def test_stopped_worker_and_disk_reserve_are_mandatory(self):
        self.process_stopped = False
        with self.assertRaisesRegex(AssertionError, 'remains active'):
            self.bind()
        self.process_stopped = True; self.disk_ok = False
        with self.assertRaisesRegex(AssertionError, 'disk reserve'):
            self.bind()
        self.assertFalse((self.folder / 'capacity-continuation-audit.json').exists())

    def test_coordinator_mutation_locks_are_required(self):
        for name in ('producer', 'publisher', 'archive', 'maintenance'):
            with self.subTest(name=name):
                self.lock_busy = name
                with self.assertRaisesRegex(AssertionError, 'owns capacity binding'):
                    self.bind()
        self.assertFalse((self.folder / 'capacity-continuation-audit.json').exists())

    def test_no_finished_handoff_or_existing_publication_or_recovery(self):
        for field, value in (('repairAttempts', 1), ('produceResumeRequested', True),
                             ('publishStartedAt', 'today'), ('receipt', {'url': 'already public'})):
            with self.subTest(field=field):
                self.change_run(**{field: value})
                with self.assertRaisesRegex(AssertionError, 'conflicts'):
                    self.bind()
                self.write(self.folder / 'run.json', self.original)
                self.change_request(runSha256=digest(self.folder / 'run.json'))
        self.write(self.folder / 'producer-result.json', {'status': 'BLOCKED'})
        with self.assertRaisesRegex(AssertionError, 'returned a result'):
            self.bind()

    def test_binding_cannot_be_replayed_and_pending_tampering_held(self):
        self.bind()
        with self.assertRaises(AssertionError):
            self.bind()
        self.req['remainingWorkerSeconds'] = 948; self.write(self.path, self.req)
        with self.assertRaisesRegex(AssertionError, 'owner request changed'):
            self.continue_run()
        self.assertEqual(self.workers, [])

    def test_original_history_not_rewritten_after_binding(self):
        self.bind()
        r = self.read(self.folder / 'run.json'); r['failure'] = 'new history'
        self.write(self.folder / 'run.json', r)
        with self.assertRaisesRegex(AssertionError, 'rewrote original history'):
            self.continue_run()

    def test_launch_capacity_failure_consumes_remainder_once(self):
        self.bind(); self.worker_failure = 'Selected model is at capacity'
        result = self.continue_run()
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertEqual(result['remainingProductionSeconds'], 0)
        self.assertEqual(result['capacityContinuationReservation']['outcome'], 'failed')
        self.assertFalse(result['produceCapacityResumeRequested'])
        self.assertEqual(self.reviews, [])
        with self.assertRaises(AssertionError):
            self.continue_run()
        self.assertEqual(len(self.workers), 1)

    def test_returned_blocked_is_not_fabricated_ready_or_review(self):
        self.bind(); self.worker_result = 'BLOCKED'
        result = self.continue_run()
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertEqual(self.reviews, [])
        self.assertEqual(result['remainingProductionSeconds'], 0)

    def test_source_history_mutation_cannot_reach_review(self):
        self.bind(); self.worker_source_change = True
        result = self.continue_run()
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertIn('source identities', result['failure'])
        self.assertEqual(self.reviews, [])

    def test_session_history_mutation_cannot_reach_review(self):
        self.bind(); self.worker_session_change = True
        result = self.continue_run()
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertIn('rewrote original history', result['failure'])
        self.assertEqual(self.reviews, [])

    def test_independent_binding_changes_cannot_reach_review(self):
        self.bind(); self.worker_activation_change = True
        result = self.continue_run()
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertIn('independent binding changed', result['failure'])
        self.assertEqual(self.reviews, [])

    def test_actual_independent_review_failure_holds_publication(self):
        self.bind(); self.review_failure = 'actual independent caption issue'
        result = self.continue_run()
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertEqual(self.reviews, [self.rid])
        self.assertIn('actual independent', result['failure'])
        self.assertNotIn('receipt', result)

    def test_exact_active_capacity_phase_deadline_and_service_failure(self):
        self.bind()
        self.worker_failure = 'fixture failed launch'
        result = self.continue_run()
        reservation = result['capacityContinuationReservation']
        reservation.pop('finishedAt'); reservation.pop('workerReturnedAt', None)
        result.update(status='PRODUCING', producerPhaseActive=True, remainingProductionSeconds=947)
        phase = result['producerPhase']
        self.assertTrue(M.active(self.C, result, phase, self.clock, self.cfg))
        self.assertFalse(M.active(self.C, result, phase, self.clock + timedelta(seconds=947), self.cfg))
        phase_copy = dict(phase, invocationId='0' * 32)
        self.assertFalse(M.active(self.C, result, phase_copy, self.clock, self.cfg))
        M.service_failed(result, phase, 'oom-kill', self.clock)
        self.assertEqual(reservation['outcome'], 'service_failed')
        self.assertEqual(result['remainingProductionSeconds'], 0)
        self.assertFalse(M.active(self.C, result, phase, self.clock, self.cfg))

    def test_old_run_can_complete_its_unused_real_review_within_bound_deadline(self):
        self.bind()
        self.review_failure = 'fixture held real review'
        result = self.continue_run()
        reservation = result['capacityContinuationReservation']
        reservation.pop('finishedAt')
        phase = dict(result['producerPhase'], phase='independent_review',
                     runStatus='REVIEWING', workerGrantSeconds=1200,
                     phaseStartedAt=self.clock.isoformat())
        result.update(status='REVIEWING', producerPhase=phase, producerPhaseActive=True)
        self.assertTrue(M.active(self.C, result, phase, self.clock, self.cfg))
        self.assertFalse(M.active(self.C, result, phase, self.clock + timedelta(seconds=1200), self.cfg))
        phase['workerGrantSeconds'] = 1201
        self.assertFalse(M.active(self.C, result, phase, self.clock, self.cfg))
        phase['workerGrantSeconds'] = 1200
        M.service_failed(result, phase, 'signal', self.clock)
        self.assertEqual(reservation['outcome'], 'service_failed')
        self.assertFalse(M.active(self.C, result, phase, self.clock, self.cfg))


if __name__ == '__main__':
    unittest.main()
