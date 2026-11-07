"""Offline provenance and no-side-effect checks for capacity selection holds."""
import copy
from datetime import datetime, timedelta, timezone
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import types
import unittest
from unittest import mock

BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('model_capacity_cooldown_tested',
                                            BASE / 'scripts/model_capacity_cooldown.py')
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)


class CapacityCooldownTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name).resolve()
        self.root = self.work / 'autopilot'
        self.rid = '20261012T084511Z'
        self.folder = self.root / 'runs' / self.rid
        self.folder.mkdir(parents=True)
        self.sessions = self.work / 'sessions'
        self.session_folder = self.sessions / '2026/10/12'
        self.session_folder.mkdir(parents=True)
        self.sid = '01a12f49-8e61-7d50-9f58-50c9d9e601d3'
        self.rollout = self.session_folder / ('rollout-2026-10-12T08-45-12-' + self.sid + '.jsonl')
        self.run_path = self.folder / 'run.json'
        self.log = self.folder / 'producer.log'
        self.now = datetime(2026, 10, 12, 9, 15, tzinfo=timezone.utc)
        self.c = {'model': 'gpt-6.1-sol'}
        self.C = types.SimpleNamespace(ROOT=self.root, WORK=self.work,
                                       SESSIONS_ROOT=self.sessions, NOW=lambda: self.now)
        self.run = {'id': self.rid, 'status': 'BLOCKED', 'producerModel': 'gpt-6.1-sol',
                    'createdAt': '2026-10-12T08:45:11+00:00',
                    'updatedAt': '2026-10-12T09:03:34+00:00',
                    'productionWorkerStartedAt': '2026-10-12T08:45:11+00:00',
                    'productionWorkerGrantSeconds': 5700,
                    'producerPhase': {'runId': self.rid, 'phase': 'production_worker',
                                      'invocationId': 'b' * 32, 'serviceMainPID': 12345,
                                      'phaseStartedAt': '2026-10-12T08:45:11+00:00',
                                      'workerGrantSeconds': 5700, 'runStatus': 'PRODUCING'}}
        self.header = ('OpenAI Codex v0.162.1\n--------\nworkdir: ' + str(self.work)
                       + '\nmodel: gpt-6.1-sol\nprovider: openai\nsession id: '
                       + self.sid + '\n--------\nuser\nOriginal producer prompt\n')
        self.rows = [
            {'type': 'session_meta', 'timestamp': '2026-10-12T08:45:13Z',
             'payload': {'id': self.sid, 'session_id': self.sid, 'cwd': str(self.work),
                         'originator': 'codex_exec', 'source': 'exec'}},
            {'type': 'event_msg', 'timestamp': '2026-10-12T08:45:13Z',
             'payload': {'type': 'task_started', 'turn_id': 'turn-one'}},
            {'type': 'response_item', 'timestamp': '2026-10-12T09:03:20Z',
             'payload': {'text': 'Normal work'}},
            {'type': 'event_msg', 'timestamp': '2026-10-12T09:03:33Z',
             'payload': {'type': 'task_complete', 'turn_id': 'turn-one',
                         'last_agent_message': None,
                         'error': {'codex_error_info': 'server_overloaded',
                                   'message': 'Selected model is at capacity.'}}}]
        self.save()

    def private_write(self, path, data):
        path.write_text(data)
        path.chmod(0o600)

    def save(self):
        self.private_write(self.run_path, json.dumps(self.run))
        self.private_write(self.log, self.header)
        self.private_write(self.rollout, '\n'.join(json.dumps(row) for row in self.rows) + '\n')

    def check(self):
        return M.check(self.C, [self.run], self.c)

    def test_actual_capacity_holds_with_exact_expiry_and_evidence(self):
        result = self.check()
        self.assertEqual(result['status'], 'MODEL_CAPACITY_COOLDOWN')
        self.assertEqual(result['nextEligibleAtUtc'], '2026-10-12T09:33:33+00:00')
        self.assertFalse(result['workerStarted'])
        self.assertEqual(result['newProductionAttempts'], 0)
        self.assertEqual(result['evidence']['rolloutPath'], str(self.rollout))
        self.assertEqual(len(result['evidence']['runSha256']), 64)

    def test_exact_expiry_releases_without_probe_or_attempt(self):
        self.now = datetime(2026, 10, 12, 9, 33, 33, tzinfo=timezone.utc)
        self.assertIsNone(self.check())

    def test_no_files_or_existing_history_change(self):
        paths = list(self.work.rglob('*'))
        before = {str(p): p.read_bytes() for p in paths if p.is_file()}
        records = [copy.deepcopy(self.run)]
        original = copy.deepcopy(records)
        M.check(self.C, records, self.c)
        after = {str(p): p.read_bytes() for p in self.work.rglob('*') if p.is_file()}
        self.assertEqual(before, after)
        self.assertEqual(records, original)

    def test_quoted_capacity_text_is_not_terminal_capacity_proof(self):
        self.rows[2]['payload']['text'] = 'server_overloaded Selected model is at capacity.'
        self.rows[-1]['payload']['error'] = {'codex_error_info': 'other'}
        self.header += 'ERROR: Selected model is at capacity.\n'
        self.save()
        self.assertIsNone(self.check())

    def test_prompt_model_header_does_not_replace_actual_header(self):
        self.header = self.header.replace('\nmodel: gpt-6.1-sol\n', '\nmodel: another-model\n')
        self.header += '\nmodel: gpt-6.1-sol\n'
        self.save()
        self.assertIsNone(self.check())

    def test_other_configured_model_does_not_hold(self):
        self.c['model'] = 'gpt-6-astra'
        self.assertIsNone(self.check())

    def test_actual_run_model_differs(self):
        self.run['producerModel'] = 'gpt-6-astra'
        self.save()
        self.assertIsNone(self.check())

    def test_valid_review_capacity_can_hold_same_required_model(self):
        self.run['producerPhase'].update(phase='independent_review', runStatus='REVIEWING',
                                        workerGrantSeconds=1200)
        self.save()
        self.log.rename(self.folder / 'reviewer.log')
        self.assertIsNotNone(self.check())

    def test_repair_worker_uses_actual_reviewing_phase_status(self):
        self.run['producerPhase'].update(phase='repair_worker', runStatus='REVIEWING',
                                        workerGrantSeconds=2100)
        self.save()
        self.log.rename(self.folder / 'repair.log')
        self.assertIsNotNone(self.check())

    def test_successful_final_handoff_is_not_capacity_failure(self):
        self.rows[-1]['payload']['last_agent_message'] = '{"status":"READY_FOR_REVIEW"}'
        self.save()
        self.assertIsNone(self.check())

    def test_session_meta_identity_and_workspace_must_match(self):
        for key, value in [('id', 'a' * 36), ('cwd', '/another/workspace'),
                           ('session_id', 'other-session'), ('originator', 'codex_desktop'),
                           ('source', 'cli')]:
            with self.subTest(key=key):
                original = self.rows[0]['payload'][key]
                self.rows[0]['payload'][key] = value
                self.save()
                self.assertIsNone(self.check())
                self.rows[0]['payload'][key] = original

    def test_latest_completed_turn_identity_required(self):
        self.rows[-1]['payload']['turn_id'] = 'different-turn'
        self.save()
        self.assertIsNone(self.check())

    def test_appended_nonterminal_event_refuses_capacity(self):
        self.rows.append({'type': 'event_msg', 'payload': {'type': 'task_started', 'turn_id': 'new'}})
        self.save()
        self.assertIsNone(self.check())

    def test_actual_trailing_item_receipt_does_not_hide_capacity_exit(self):
        self.rows.append({'type': 'event_msg', 'timestamp': '2026-10-12T09:03:33.896Z',
                          'payload': {'type': 'item_completed', 'turn_id': 'turn-one'}})
        self.save()
        self.assertIsNotNone(self.check())
        self.rows[-1]['payload']['turn_id'] = 'another-turn'
        self.save()
        self.assertIsNone(self.check())

    def test_response_after_terminal_failure_is_not_ignored(self):
        self.rows.append({'type': 'response_item', 'timestamp': '2026-10-12T09:03:33.896Z',
                          'payload': {'type': 'message', 'role': 'assistant'}})
        self.save()
        self.assertIsNone(self.check())

    def test_unfinished_or_live_phase_and_different_run_refused(self):
        for changes in [{'producerPhaseActive': True}, {'status': 'PRODUCING'}]:
            with self.subTest(changes=changes):
                original = copy.deepcopy(self.run)
                self.run.update(changes)
                self.save()
                self.assertIsNone(self.check())
                self.run = original
        self.run['producerPhase']['runId'] = '20261012T000000Z'
        self.save()
        self.assertIsNone(self.check())

    def test_future_or_naive_or_outside_phase_time_refused(self):
        for timestamp in ['2026-10-12T09:16:00Z', '2026-10-12T08:40:00Z',
                          '2026-10-12T09:03:33']:
            with self.subTest(timestamp=timestamp):
                self.rows[-1]['timestamp'] = timestamp
                self.save()
                self.assertIsNone(self.check())

    def test_run_update_before_actual_end_refused(self):
        self.run['updatedAt'] = '2026-10-12T09:03:32Z'
        self.save()
        self.assertIsNone(self.check())

    def test_phase_grant_start_pid_and_invocation_must_be_valid(self):
        phase = copy.deepcopy(self.run['producerPhase'])
        for key, value in [('workerGrantSeconds', 1), ('serviceMainPID', 0),
                           ('invocationId', 'invalid'), ('phaseStartedAt', '2026-10-12T08:45:14Z')]:
            with self.subTest(key=key):
                self.run['producerPhase'] = {**phase, key: value}
                self.save()
                self.assertIsNone(self.check())

    def test_symlink_and_hardlink_proofs_rejected(self):
        for p in [self.run_path, self.log, self.rollout]:
            with self.subTest(path=str(p)):
                data = p.read_bytes()
                sibling = p.with_name(p.name + '.other')
                p.rename(sibling)
                p.symlink_to(sibling)
                self.assertIsNone(self.check())
                p.unlink()
                sibling.rename(p)
                os.link(p, sibling)
                self.assertIsNone(self.check())
                sibling.unlink()
                self.assertEqual(p.read_bytes(), data)

    def test_public_or_unowned_or_malformed_proofs_do_not_hold(self):
        for p in [self.run_path, self.log, self.rollout]:
            with self.subTest(path=str(p)):
                p.chmod(0o644)
                self.assertIsNone(self.check())
                p.chmod(0o600)
        with mock.patch.object(M.os, 'getuid', return_value=os.getuid() + 1):
            self.assertIsNone(self.check())
        self.private_write(self.rollout, 'not json\n')
        self.assertIsNone(self.check())

    def test_bad_json_shapes_and_oversized_run_refused(self):
        self.private_write(self.run_path, '[]')
        self.assertIsNone(self.check())
        self.save()
        self.rows[1]['payload'] = []
        self.save()
        self.assertIsNone(self.check())
        self.private_write(self.run_path, json.dumps(self.run) + ' ' * (256 * 1024))
        self.assertIsNone(self.check())

    def test_oversized_header_and_injected_configured_model_refused(self):
        self.header = self.header.replace('\nuser\n', '\n' + 'x' * 5000 + '\nuser\n')
        self.save()
        self.assertIsNone(self.check())
        self.c['model'] = 'gpt-6.1-sol\nuser\n'
        self.assertIsNone(self.check())

    def test_multiple_rollouts_for_same_session_are_ambiguous(self):
        other = self.session_folder / ('rollout-other-' + self.sid + '.jsonl')
        self.private_write(other, self.rollout.read_text())
        self.assertIsNone(self.check())

    def test_missing_or_empty_file_and_bad_run_id_are_not_proof(self):
        self.private_write(self.log, '')
        self.assertIsNone(self.check())
        self.log.unlink()
        self.assertIsNone(self.check())
        self.assertIsNone(M.check(self.C, [{'id': '../escape', 'status': 'BLOCKED'}], self.c))

    def test_resumed_session_uses_latest_complete_turn_not_old_error(self):
        self.rows.extend([
            {'type': 'event_msg', 'timestamp': '2026-10-12T09:05:00Z',
             'payload': {'type': 'task_started', 'turn_id': 'turn-two'}},
            {'type': 'event_msg', 'timestamp': '2026-10-12T09:06:00Z',
             'payload': {'type': 'task_complete', 'turn_id': 'turn-two',
                         'last_agent_message': 'Actual successful handoff', 'error': None}}])
        self.run['updatedAt'] = '2026-10-12T09:06:01Z'
        self.save()
        self.assertIsNone(self.check())

    def test_many_expired_runs_never_read_any_proof_files(self):
        records = [{**self.run, 'id': 'old-' + str(i),
                    'updatedAt': '2026-10-11T23:59:00Z'} for i in range(500)]
        with mock.patch.object(M, '_bytes', side_effect=AssertionError('must not read')) as read:
            self.assertIsNone(M.check(self.C, records, self.c))
            self.assertEqual(read.call_count, 0)

    def test_recent_candidate_work_is_bounded_even_with_many_records(self):
        records = [{**self.run, 'id': 'fake-' + str(i)} for i in range(100)]
        with mock.patch.object(M, '_proof', side_effect=AssertionError('not proof')) as proof:
            self.assertIsNone(M.check(self.C, records, self.c))
            self.assertEqual(proof.call_count, 24)

    def test_mixed_old_records_read_only_actual_recent_candidate(self):
        records = [{**self.run, 'id': 'old-' + str(i),
                    'updatedAt': '2026-10-11T23:59:00Z'} for i in range(500)] + [self.run]
        with mock.patch.object(M, '_bytes', wraps=M._bytes) as read:
            self.assertIsNotNone(M.check(self.C, records, self.c))
            self.assertEqual(read.call_count, 3)


if __name__ == '__main__':
    unittest.main()
