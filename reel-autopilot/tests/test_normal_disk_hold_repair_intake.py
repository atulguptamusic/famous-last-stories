"""Offline exact-run intake tests; no renderer, reviewer, API or live run mutation."""
import importlib.util
import os
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module
C = load('disk_hold_fixture_control', BASE / 'scripts/control.py')
I = load('disk_hold_intake_fixture', BASE / 'scripts/disk_hold_repair_intake.py')


class NormalDiskHoldRepairTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.work = Path(temp.name); self.root = self.work / 'reel-autopilot'
        self.folder = self.root / 'runs' / I.RUN_ID; self.folder.mkdir(parents=True)
        for name in ('config', 'state', 'production', 'storage'):
            (self.root / name).mkdir()
        self.project = self.work / I.PROJECT
        self.clock = datetime(2026, 10, 17, 18, tzinfo=timezone.utc)
        self.cfg = {'enabled': True, 'maxDiskMBPerProject': 350, 'minFreeDiskMB': 1500}
        self.focus = {'artist': 'The Beatles', 'focusSha256': 'f' * 64}
        for item in (patch.object(C, 'ROOT', self.root), patch.object(C, 'WORK', self.work),
                     patch.object(C, 'NOW', lambda: self.clock), patch.object(C, 'assert_enabled', return_value=self.cfg),
                     patch.object(C, '_owner_artist_focus', return_value=(self.focus, 'Beatles only')),
                     patch.object(C, '_check_requested_artist', return_value=None),
                     patch.object(C.REVIEW_ACTIVATION, 'validate_run', return_value=True),
                     patch.object(C, '_blocked_project_process_snapshot', return_value={'stoppedProducerAndProjectProcesses': True}),
                     patch.object(C.shutil, 'disk_usage', return_value=types.SimpleNamespace(free=4 * 1024 ** 3)),
                     patch.object(C, 'worker', side_effect=AssertionError('No worker may start in intake'))):
            item.start(); self.addCleanup(item.stop)
        self.save(self.root / 'config/settings.json', self.cfg)
        self.save(self.root / 'config/authorization.json', {'authorized': True})
        self.file(self.root / 'scripts/disk_hold_repair_intake.py', (BASE / 'scripts/disk_hold_repair_intake.py').read_bytes())
        for name in ('src/index.ts', 'src/Root.tsx', 'src/Video.tsx', 'src/Captions.tsx',
                     'public/audio/final-mix.m4a', 'scripts/render.py', 'package.json', 'package-lock.json',
                     'tsconfig.json', 'public/source/original.mp4', 'public/clips/s01.mp4', 'public/audio/voice.mp3'):
            self.file(self.project / name, name.encode())
        source = {'key': 'film', 'file': 'public/source/original.mp4', 'url': 'https://example.com/actual-film',
                  'sha256': C.sha(self.project / 'public/source/original.mp4')}
        self.save(self.project / 'research/sources.json', {'sources': [source]})
        source_map = {'clauses': [{'text': 'Paul in the tree', 'support': 'Exact original film',
                      'shotIds': ['s01'], 'uncertainties': [], 'sourceUrl': source['url']}]}
        for name in ('source-map.json', 'source-map-final.json'):
            self.save(self.project / 'research' / name, source_map)
        shot = {'id': 's01', 'startFrame': 0, 'endFrame': 60, 'sourceKey': 'film',
                'sourceFile': source['file'], 'sourceUrl': source['url'], 'src': 'clips/s01.mp4'}
        self.save(self.project / 'research/final-edit-plan.json', {'fps': 30, 'durationFrames': 60,
                  'durationSeconds': 2, 'shots': [shot]})
        self.save(self.project / 'src/timeline.json', [shot])
        for name in ('captions.json', 'caption-pages.json'):
            self.save(self.project / 'src' / name, [])
        self.save(self.project / 'research/autopilot-topic.json', {'artistTerms': ['The Beatles']})
        self.save(self.project / 'qa/production-provenance.json', {'schemaVersion': 1,
                  'lockedMap': {'file': 'research/source-map-final.json',
                                'sha256': C.sha(self.project / 'research/source-map-final.json'),
                                'lockedAt': (self.clock - timedelta(hours=3)).isoformat()},
                  'narrationArtifacts': [{'file': 'public/audio/voice.mp3',
                                        'sha256': C.sha(self.project / 'public/audio/voice.mp3'),
                                        'createdAt': (self.clock - timedelta(hours=2)).isoformat(),
                                        'recordedAt': (self.clock - timedelta(hours=2)).isoformat()}]})
        self.result = {'status': 'BLOCKED', 'projectPath': str(self.project), 'title': 'Paul tree',
                       'videoPath': '', 'videoSha256': '', 'durationSeconds': 0,
                       'blockedReasons': ['CAPACITY_HOLD: measured size exceeds disk headroom'],
                       'reason': 'Capacity hold before full export: actual disk reserve unavailable',
                       'provenance': {'runId': I.RUN_ID}}
        self.save(self.folder / 'producer-result.json', self.result)
        os.utime(self.folder / 'producer-result.json', (self.clock.timestamp() - 1,) * 2)
        self.file(self.folder / 'producer.log', b'Original normal disk hold')
        self.file(self.folder / 'producer-prompt.md', b'Original production prompt')
        self.run = {'id': I.RUN_ID, 'status': 'BLOCKED', 'createdAt': (self.clock - timedelta(hours=4)).isoformat(),
                    'updatedAt': self.clock.isoformat(), 'productionAttempt': 1,
                    'productionWorkerGrantSeconds': 5700, 'producerPhaseActive': False,
                    'producerPhase': {'runId': I.RUN_ID, 'phase': 'production_worker', 'workerGrantSeconds': 5700},
                    'artistFocus': self.focus, 'independentReviewActivation': {'mode': 'independent'},
                    'producerBlockedReasons': self.result['blockedReasons'], 'failure': self.result['reason']}
        self.save(self.folder / 'run.json', self.run)
        self.path = self.root / 'state/disk-hold-repair-requests' / (I.RUN_ID + '.json')
        evidence, immutable = I.inventory(C, self.project)
        self.request = {'schemaVersion': 1, 'kind': 'owner_normal_disk_hold_repair', 'authorized': True,
                        'exactUserInstruction': I.INSTRUCTION, 'runId': I.RUN_ID,
                        'projectPath': str(self.project), 'requestedAt': self.clock.isoformat(),
                        'expiresAt': (self.clock + timedelta(hours=2)).isoformat(),
                        'runSha256': C.sha(self.folder / 'run.json'),
                        'producerResultSha256': C.sha(self.folder / 'producer-result.json'),
                        'historicalRecordsSha256': I.history(C, self.folder),
                        'evidenceSha256': evidence, 'immutableInputsSha256': immutable,
                        'settingsSha256': C.sha(self.root / 'config/settings.json'),
                        'authorizationSha256': C.sha(self.root / 'config/authorization.json'),
                        'artistFocusSha256': self.focus['focusSha256'], 'maximumAdoptions': 1,
                        'requestSameRunRepair': True, 'allowPublication': False, 'qualityExceptionUsed': False}
        self.refresh()

    def file(self, path, raw):
        path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(raw); path.chmod(0o600)
    def save(self, path, value):
        C.write(path, value); path.chmod(0o600)
    def refresh(self): self.save(self.path, self.request)
    def invoke(self): return C.request_disk_hold_repair(I.RUN_ID, self.path)
    def refused(self, rid=None, path=None):
        before = (self.folder / 'run.json').read_bytes()
        with self.assertRaises((AssertionError, KeyError, ValueError)):
            C.request_disk_hold_repair(rid or I.RUN_ID, path or self.path)
        self.assertEqual((self.folder / 'run.json').read_bytes(), before)
        self.assertFalse((self.folder / 'disk-hold-intake-audit.json').exists())

    def test_binds_only_project_and_queues_unused_repair_without_launch(self):
        before = {p: p.read_bytes() for p in self.folder.glob('producer*')}
        outcome = self.invoke(); saved = C.read(self.folder / 'run.json')
        self.assertEqual(saved['status'], 'BLOCKED'); self.assertTrue(saved['repairRequested'])
        self.assertEqual(saved['productionAttempt'], 1); self.assertNotIn('repairAttempts', saved)
        self.assertEqual(saved['productionWorkerGrantSeconds'], 5700)
        self.assertEqual(saved['failure'], self.run['failure']); self.assertEqual(saved['producerPhase'], self.run['producerPhase'])
        self.assertNotIn('videoSha256', saved); self.assertNotIn('readyAt', saved)
        self.assertFalse(outcome['workerStarted']); self.assertFalse(outcome['publicationAuthorized'])
        for p, raw in before.items(): self.assertEqual(p.read_bytes(), raw)
        text = I.repair_instruction(C, saved, self.project, self.folder)
        self.assertIn('normally returned BLOCKED, not interrupted', text)
        audit = C.read(self.folder / 'disk-hold-intake-audit.json')
        self.assertEqual(audit['originalRun'], self.run); self.assertFalse(audit['interruptionClaimed'])

    def test_wrong_run_and_request_path_reject_without_mutation(self):
        self.refused(rid='20261017T000000Z')
        self.refused(path=self.root / 'state/unregistered.json')
    def test_wrong_project_rejects(self):
        self.request['projectPath'] = str(self.work / 'remotion-auto-other'); self.refresh(); self.refused()
    def test_mutated_history_and_normal_result_reject(self):
        self.file(self.folder / 'producer.log', b'Changed'); self.refused()
    def test_changed_result_rejects(self):
        self.result['reason'] = 'worker interrupted'; self.save(self.folder / 'producer-result.json', self.result); self.refused()
    def test_changed_run_rejects(self):
        self.run['updatedAt'] = (self.clock + timedelta(seconds=1)).isoformat()
        self.save(self.folder / 'run.json', self.run); self.refused()
    def test_source_and_narration_seals_reject_changed_content(self):
        self.file(self.project / 'public/audio/voice.mp3', b'different words'); self.refused()
    def test_existing_repair_attempt_rejects_even_with_new_outer_hash(self):
        self.run['repairAttempts'] = 1; self.save(self.folder / 'run.json', self.run)
        self.request['runSha256'] = C.sha(self.folder / 'run.json'); self.refresh(); self.refused()
    def test_existing_upload_evidence_rejects(self):
        self.file(self.project / 'publish/facebook-upload-attempt.json', b'{}'); self.refused()
    def test_existing_final_cannot_be_adopted_as_incomplete(self):
        self.file(self.project / 'output/reel.mp4', b'Final'); self.refused()
    def test_expired_request_rejects(self):
        self.request['expiresAt'] = self.clock.isoformat(); self.refresh(); self.refused()
    def test_disk_guard_failure_does_not_consume_repair(self):
        with patch.object(C.shutil, 'disk_usage', return_value=types.SimpleNamespace(free=1024)):
            self.refused()
    def test_active_project_rejects(self):
        with patch.object(C, '_blocked_project_process_snapshot', side_effect=AssertionError('active worker')):
            self.refused()
    def test_replay_cannot_allocate_a_second_grant(self):
        self.invoke(); before = (self.folder / 'run.json').read_bytes()
        with self.assertRaises(AssertionError): self.invoke()
        self.assertEqual((self.folder / 'run.json').read_bytes(), before)
    def test_post_intake_mutation_rejects_before_repair(self):
        self.invoke(); saved = C.read(self.folder / 'run.json')
        self.file(self.project / 'src/timeline.json', b'[]')
        with self.assertRaises(AssertionError): I.repair_instruction(C, saved, self.project, self.folder)
    def test_completion_checks_frozen_inputs_and_history(self):
        self.invoke(); saved = C.read(self.folder / 'run.json')
        I.verify_completed(C, saved, self.folder)
        self.file(self.project / 'public/audio/final-mix.m4a', b'changed')
        with self.assertRaises(AssertionError): I.verify_completed(C, saved, self.folder)


if __name__ == '__main__': unittest.main()
