"""Offline future-only output bindings; synthetic media never receives QA."""
import ast
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

BASE = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


C = load('initial_contract_real_coordinator', BASE / 'scripts/control.py')
H = load('initial_contract_helper_fixture', BASE / 'scripts/initial_producer_output_v1.py')
F = load('initial_contract_retention_fixtures', BASE / 'tests/test_terminal_source_retention.py')


class InitialProducerContractTests(unittest.TestCase):
    def setUp(self):
        self.fixture = F.TerminalRetentionTests(); self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root, self.work = self.fixture.root, self.fixture.work
        self.fixture.run['createdAt'] = '2026-10-15T00:00:00+00:00'
        F.M.save(self.fixture.run_path, self.fixture.run)
        (self.root / 'production').mkdir()
        (self.root / 'production/worker-prompt.md').write_text('Offline base contract stays unchanged')
        self.clock = datetime(2026, 10, 16, 1, 1, 1, tzinfo=timezone.utc)
        self.cfg = {'timezone': 'UTC', 'producerQueueTarget': 2, 'maxProductionMinutes': 95,
                    'maxDiskMBPerProject': 350, 'model': 'offline', 'reasoningEffort': 'high'}
        self.rid = self.clock.strftime('%Y%m%dT%H%M%SZ')
        self.result_status, self.reason = 'BLOCKED', 'Source and QA retained; precise crop correction remains incomplete.'
        self.provenance = {'runId': self.rid}
        self.review = Mock()
        self.observed = []
        self.after_worker = None
        self.temp_schema = None
        values = {'ROOT': self.root, 'WORK': self.work, 'NOW': lambda: self.clock}
        mocks = {'assert_enabled': self.cfg, 'lock': __import__('contextlib').nullcontext(True),
                 'recover_stale_production': None, '_production_disk_budget': {'minimumFreeBytes': 0},
                 '_pending_repair_project': None, '_owner_artist_focus': (None, None),
                 '_daily_editorial_focus': (None, None), '_production_requests': (None, None),
                 '_pending_production_request': (None, None, None), '_check_focus_selection': None,
                 '_production_capability_guard': None, '_production_resource_preflight': None,
                 '_bind_new_release_policy': None, '_finish_production_request': None, 'notify': None}
        for name, value in values.items():
            p = patch.object(C, name, value); p.start(); self.addCleanup(p.stop)
        for name, value in mocks.items():
            p = patch.object(C, name, return_value=value); p.start(); self.addCleanup(p.stop)
        for p in [patch.object(C, 'worker', side_effect=self.worker),
                  patch.object(C, 'review_project', self.review),
                  patch.dict(C.os.environ, {'INVOCATION_ID': 'b' * 32})]:
            p.start(); self.addCleanup(p.stop)

    def worker(self, prompt, output, log, model, effort, minutes, schema):
        run = C.read(Path(output).parent / 'run.json')
        binding = run[H.FIELD]
        self.assertEqual(binding['schemaPath'], str(schema))
        self.assertEqual(binding['schemaSha256'], C.sha(schema))
        self.assertEqual(binding['runId'], self.rid)
        context = json.loads(prompt.split('RUN CONTEXT:\n', 1)[1])
        self.assertEqual(context[H.FIELD], binding)
        self.assertIn('RUN CONTEXT.runId', prompt)
        C._track_producer_worker(output, minutes)
        project = self.work / ('remotion-auto-contract-fixture-' + self.rid)
        source = project / 'public/source/actual-original.mp4'
        source.parent.mkdir(parents=True); source.write_bytes(b'actual fixture original source bytes')
        C.write(project / 'research/sources.json', {'sources': [
            {'file': 'public/source/actual-original.mp4', 'url': 'https://example.com/original', 'sha256': C.sha(source)}]})
        C.write(project / 'delivery.json', {'title': 'Synthetic identity-only fixture', 'sha256': 'offline-not-release-proof'})
        result = {'status': self.result_status, 'projectPath': str(project), 'videoPath': '', 'title': '',
                  'durationSeconds': 0, 'videoSha256': '', 'blockedReasons': ['Unresolved truthful fixture concern'],
                  'reason': self.reason}
        if self.provenance is not None:
            result['provenance'] = self.provenance
        C.write(output, result)
        self.observed.append((run, binding, result))
        if self.after_worker:
            self.after_worker(schema)
        return result

    def test_future_blocked_run_records_schema_before_worker_and_retention_accepts_identity(self):
        before = {p: C.sha(Path(p)) for p in self.fixture.original_preserved}
        run = C.produce()
        self.assertEqual(run['status'], 'BLOCKED'); self.review.assert_not_called()
        self.assertNotIn('projectPath', run)
        saved_result = C.read(self.root / 'runs' / self.rid / 'producer-result.json')
        self.assertEqual(run['failure'], saved_result['reason'])
        self.assertEqual(C.failure_text(AssertionError(saved_result['reason']), 1000), saved_result['reason'])
        rows, held = F.T.discover(self.fixture.control, self.fixture.runner, self.fixture.settings)
        selected = [row for row in rows if row['runId'] == self.rid]
        self.assertEqual(len(selected), 1, held)
        self.assertEqual(selected[0]['producerResultSha256'], C.sha(self.root / 'runs' / self.rid / 'producer-result.json'))
        self.assertFalse(selected[0]['publicationVerified'])
        for path, digest in before.items():
            self.assertEqual(C.sha(Path(path)), digest)

    def test_future_ready_keeps_existing_review_admission(self):
        self.result_status = 'READY_FOR_REVIEW'
        run = C.produce()
        self.assertEqual(run['status'], 'READY')
        self.assertEqual(run[H.FIELD]['runId'], self.rid)
        self.review.assert_called_once()

    def test_missing_mismatched_or_extra_provenance_fails_before_status_handling(self):
        for provenance in [None, {'runId': '20261016T020202Z'}, {'runId': self.rid, 'approved': True}]:
            with self.subTest(provenance=provenance):
                self.provenance = provenance
                run = C.produce()
                self.assertEqual(run['status'], 'BLOCKED')
                self.assertIn('provenance', run['failure'])
                self.assertNotIn('projectPath', run); self.review.assert_not_called()
                # A new selection is not actually retried; advance this offline fixture's run identity.
                self.clock = self.clock.replace(second=self.clock.second + 1)
                self.rid = self.clock.strftime('%Y%m%dT%H%M%SZ')

    def test_nonpreservable_blocked_reasons_fail_closed_without_rewriting_result(self):
        self.reason = ' ' + 'x' * 1001 + ' '
        run = C.produce()
        result = C.read(self.root / 'runs' / self.rid / 'producer-result.json')
        self.assertEqual(result['reason'], self.reason)
        self.assertIn('exact bounded failure', run['failure'])
        rows, _ = F.T.discover(self.fixture.control, self.fixture.runner, self.fixture.settings)
        self.assertFalse(any(row['runId'] == self.rid for row in rows))

    def test_schema_byte_change_after_worker_cannot_admit_ready(self):
        self.result_status = 'READY_FOR_REVIEW'
        path = self.root / 'production/initial-producer-output-v1.schema.json'
        path.write_bytes(H.SCHEMA_PATH.read_bytes()); path.chmod(0o600)
        original_module = C.module
        def module(name, location):
            result = original_module(name, location)
            if name == 'fls_initial_producer_output_v1':
                result.SCHEMA_PATH = path
            return result
        self.after_worker = lambda schema: schema.write_bytes(schema.read_bytes() + b'\n')
        with patch.object(C, 'module', side_effect=module):
            run = C.produce()
        self.assertEqual(run['status'], 'BLOCKED'); self.review.assert_not_called()
        self.assertIn('schema or run binding changed', run['failure'])
        self.assertNotIn('projectPath', run)

    def test_legacy_schema_repair_contract_and_approved_base_prompt(self):
        self.assertEqual(C.sha(BASE / 'production/worker-output.schema.json'),
                         '9633a4cbb338b859160f939e06183f03e0f8503a7c83cd901b5198f0e341a990')
        # Owner-authorized 18 October Remotion adoption changes only the future
        # toolchain guidance. Existing runs retain their saved producer prompts.
        self.assertEqual(C.sha(BASE / 'production/worker-prompt.md'),
                         'b84e8e9dcc8fcdb856f17fa2515ffe366f7396e35687121de9a572043c079266')
        old = json.loads((BASE / 'production/worker-output.schema.json').read_text())
        new = json.loads(H.SCHEMA_PATH.read_text()); new['properties'].pop('provenance'); new['required'].remove('provenance')
        self.assertEqual(new, old)
        tree = ast.parse((BASE / 'scripts/control.py').read_text())
        produce = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'produce')
        calls = [node for node in ast.walk(produce) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'worker']
        self.assertEqual(len(calls), 2)
        self.assertTrue(any('worker-output.schema.json' in ast.unparse(call.args[-1]) for call in calls))


if __name__ == '__main__':
    unittest.main()
