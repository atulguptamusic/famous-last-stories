"""Offline regression tests; fixture archives only, no real media or network."""
import copy
import json
import os
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch

import archive_runner as R
import archive_storage_continuity_v1 as S
import control as C
import test_archive_runner_pressure_derivatives as F


class StorageContinuityTests(unittest.TestCase):
    def setUp(self):
        self.fx = F.DerivedPressureTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.fx.c['archiveStorageContinuityV1Enabled'] = True
        C.write(self.fx.root / 'config/settings.json', self.fx.c)

    def normal_route(self, key='normalRoutePolicy'):
        f = self.fx
        binding = {'path': str(f.root / ('state/' + key + '.json')), 'sha256': '1' * 64}
        proof = {'mode': 'direct', 'proxyUsed': False, 'country': 'IN', 'ip': '72.60.99.153',
                 'expected_ip_matched': True, 'transports': 'requests + httplib2', key + 'Sha256': binding['sha256']}
        final = C.read(f.project / 'publish/final-receipt.json')
        final.update({key: binding, 'uploadRoutes': {'facebook': proof, 'youtube': proof}})
        C.write(f.project / 'publish/final-receipt.json', final)
        f.run.update({key: binding, 'receipt': final, 'videoSha256': f.final_sha})
        C.write(f.root / 'runs/pressure/run.json', f.run)
        f.story.update({key: binding, 'uploadRoute': proof, 'sourceReelVideoId': '123'})
        C.write(f.root / 'runs/pressure/facebook-stories/receipt.json', f.story)
        f.reseal()
        verifier = self.enterContext(patch.object(S, '_recorded_route_ok',
            side_effect=lambda c, p, value, bound: p == f.project and value == proof and bound == binding))
        return binding, proof, verifier

    def history(self):
        f = self.fx
        self.enterContext(patch.object(S, 'CONTINUATION_RUN', f.run['id']))
        self.enterContext(patch.object(S, 'CONTINUATION_PROJECT', f.project.name))
        directory = f.project / S.HISTORY_DIRECTORY
        directory.mkdir(mode=0o700)
        originals = {}
        preserved = {}
        media = [
            ('qa/old.png', b'old-image' * 40000, 'same_filesystem_rename'),
            ('output/held.mp4', b'old-video' * 40000, 'same_filesystem_rename'),
            ('qa/old-report.json', b'{' + b' ' * 300000 + b'}', 'verified_small_baseline_copy'),
            ('public/audio/final-mix.m4a', b'old-audio' * 40000, 'same_filesystem_rename'),
            ('qa/small.wav', b'small', 'same_filesystem_rename'),
        ]
        for index, (original, content, kind) in enumerate(media):
            path = f.write(S.HISTORY_DIRECTORY + '/artifact-' + str(index), content)
            row = {'sha256': C.sha(path), 'bytes': len(content)}
            originals[str(f.project / original)] = row
            preserved[str(f.project / original)] = dict(row, preservedPath=str(path), preservation=kind,
                                                       state='PRESERVED_VERIFIED')
        source = f.project / 'public/source/source.mp4'
        snapshot = {'preserve': originals, 'originalSourcesSha256': {str(source): C.sha(source)},
                    'originalWorkerGrantSeconds': 2100, 'remainingWorkerSeconds': 1949}
        request = {'kind': 'standing_creative_repair_clarification', 'authorized': True,
                   'allowPublication': False, 'qualityExceptionUsed': False,
                   'runId': f.run['id'], 'projectPath': str(f.project), 'snapshot': snapshot}
        request_path = f.root / 'state/creative-repair-continuations/pressure.json'
        request_path.parent.mkdir(parents=True, mode=0o700)
        C.write(request_path, request)
        audit = {'schemaVersion': 1, 'status': 'PRESERVED', 'normalReturn': True,
                 'interruptionClaimed': False, 'newGrantSeconds': 0,
                 'requestSha256': C.sha(request_path),
                 'originalSnapshot': dict(snapshot, preserve=preserved)}
        audit_path = directory / 'audit.json'
        C.write(audit_path, audit)
        f.run['creativeRepairContinuation'] = {'requestPath': str(request_path),
            'requestSha256': C.sha(request_path), 'auditPath': str(audit_path), 'auditSha256': C.sha(audit_path),
            'normalReturn': True, 'interruptionClaimed': False, 'newProductionAttempts': 0,
            'newRepairAttempts': 0, 'newGrantSeconds': 0}
        C.write(f.root / 'runs/pressure/run.json', f.run)
        f.reseal()
        return audit_path, request_path

    def bind_audit(self, path):
        f = self.fx
        f.run['creativeRepairContinuation']['auditSha256'] = C.sha(path)
        C.write(f.root / 'runs/pressure/run.json', f.run)
        f.reseal()

    def technical_history(self):
        self.history()
        f = self.fx
        directory = f.project / S.TECHNICAL_HISTORY_DIRECTORY
        directory.mkdir(mode=0o700)
        originals, entries = {}, {}
        for index, (name, content, operation) in enumerate([
                ('qa/previous.png', b'previous-image' * 30000, 'rename'),
                ('output/previous.mp4', b'previous-video' * 30000, 'rename'),
                ('qa/previous-report.json', b'{' + b' ' * 300000 + b'}', 'copy')]):
            path = f.write(S.TECHNICAL_HISTORY_DIRECTORY + '/artifact-' + str(index), content)
            original = str(f.project / name)
            row = {'sha256': C.sha(path), 'bytes': len(content)}
            originals[original] = row
            entries[original] = dict(row, preservedPath=str(path), operation=operation,
                                     state='PRESERVED_VERIFIED')
        timing = {'policy': S.TECHNICAL_POLICY, 'allocatedTechnicalSeconds': 3177,
                  'interruptionClaimed': False, 'originalAggregateCeilingSeconds': 7800}
        immutable_path = f.project / S.HISTORY_DIRECTORY / 'artifact-0'
        snapshot = {'preserve': originals, 'immutableSha256': {str(immutable_path): C.sha(immutable_path)},
                    'timing': timing}
        request = {'schemaVersion': 1, 'kind': S.TECHNICAL_POLICY, 'authorized': True,
            'runId': f.run['id'], 'projectPath': str(f.project), 'maximumCompletions': 1,
            'allocatedTechnicalSeconds': 3177, 'newProductionAttempts': 0, 'newAutomaticRepairAttempts': 0,
            'allowPublication': False, 'qualityExceptionUsed': False, 'snapshot': snapshot}
        request_path = f.root / 'state/initial-technical-completions/pressure.json'
        request_path.parent.mkdir(parents=True, mode=0o700)
        C.write(request_path, request)
        audit = {'kind': S.TECHNICAL_POLICY, 'requestSha256': C.sha(request_path),
            'status': 'PRESERVED', 'originalSnapshot': snapshot, 'entries': entries}
        audit_path = directory / 'audit.json'
        C.write(audit_path, audit)
        f.run['initialTechnicalCompletion'] = dict(timing, requestPath=str(request_path),
            requestSha256=C.sha(request_path), auditPath=str(audit_path), auditSha256=C.sha(audit_path),
            newProductionAttempts=0, newAutomaticRepairAttempts=0, publicationAuthorized=False,
            outcome='READY', allocatedTechnicalSecondsRemaining=0)
        C.write(f.root / 'runs/pressure/run.json', f.run)
        f.reseal()
        return audit_path, request_path

    def bind_technical_audit(self, audit, request):
        f = self.fx
        reservation = f.run['initialTechnicalCompletion']
        reservation.update(auditSha256=C.sha(audit), requestSha256=C.sha(request))
        C.write(f.root / 'runs/pressure/run.json', f.run)
        f.reseal()

    def test_normal_and_one_test_routes_use_frozen_recorded_validator(self):
        for key in ('normalRoutePolicy', 'oneRunDirectRoute'):
            with self.subTest(key=key):
                # Separate fixture ownership and route-specific three-proof validation.
                if key == 'oneRunDirectRoute':
                    f = self.fx
                    f.run.pop('normalRoutePolicy', None)
                    f.story.pop('normalRoutePolicy', None)
                    final = C.read(f.project / 'publish/final-receipt.json')
                    final.pop('normalRoutePolicy', None)
                    C.write(f.project / 'publish/final-receipt.json', final)
                _, _, check = self.normal_route(key)
                plan = self.fx.plan()
                self.assertEqual(plan['authority']['storyRoute']['mode'], key)
                self.assertEqual(check.call_count, 3)

    def test_direct_route_requires_matching_run_story_final_and_all_transport_proofs(self):
        binding, proof, _ = self.normal_route()
        f = self.fx
        original_story = copy.deepcopy(f.story)
        for change in ({'normalRoutePolicy': dict(binding, sha256='2' * 64)},
                       {'uploadRoute': dict(proof, country='US')},
                       {'sourceReelVideoId': '456'},
                       {'oneRunDirectRoute': binding}):
            C.write(f.root / 'runs/pressure/facebook-stories/receipt.json', dict(original_story, **change))
            with self.subTest(change=change), self.assertRaises(ValueError):
                f.plan()
        C.write(f.root / 'runs/pressure/facebook-stories/receipt.json', original_story)
        final = C.read(f.project / 'publish/final-receipt.json')
        final['uploadRoutes']['youtube'] = dict(proof, proxyUsed=True)
        C.write(f.project / 'publish/final-receipt.json', final)
        f.run['receipt'] = final
        C.write(f.root / 'runs/pressure/run.json', f.run)
        f.reseal()
        with self.assertRaises(ValueError):
            f.plan()

    def test_direct_route_requires_exact_canonical_run_and_sealed_receipt(self):
        self.normal_route()
        f = self.fx
        changed = dict(f.run, videoSha256='0' * 64)
        C.write(f.root / 'runs/pressure/run.json', changed)
        with self.assertRaises(ValueError):
            f.plan()

    def test_sealed_0664_data_receipt_uses_stable_reader_without_chmod_or_authority_weakening(self):
        self.normal_route()
        f = self.fx
        path = f.project / 'publish/final-receipt.json'
        path.chmod(0o664)
        f.reseal()
        before = path.stat()
        with self.assertRaises((ValueError, AssertionError)):
            C._owned_request_bytes(path, f.project, 512 * 1024, 'Private authority stays strict')
        self.assertTrue(f.plan()['files'])
        after = path.stat()
        self.assertEqual((before.st_mode, before.st_ino, before.st_ctime_ns),
                         (after.st_mode, after.st_ino, after.st_ctime_ns))

    def test_data_receipt_world_write_and_hash_drift_are_rejected(self):
        self.normal_route()
        f = self.fx
        path = f.project / 'publish/final-receipt.json'
        path.chmod(0o666)
        f.reseal()
        with self.assertRaisesRegex(ValueError, 'ownership'):
            f.plan()
        path.chmod(0o664)
        f.reseal()
        with path.open('ab') as output:
            output.write(b' ')
        with self.assertRaisesRegex(ValueError, 'archive seal'):
            S._published_receipt_data(C, path, f.project, f.m)
        with self.assertRaises(ValueError):
            f.plan()

    def test_real_frozen_normal_validator_accepts_only_actual_historical_binding(self):
        f = self.fx
        scripts = f.root / 'scripts'
        scripts.mkdir()
        for name in ('normal_route_policy.py', 'one_run_direct_route.py'):
            shutil.copyfile(Path(S.__file__).with_name(name), scripts / name)
        activation = f.root / 'state/normal-route-policy/activation.json'
        record = {'schemaVersion': 1, 'kind': 'owner_future_normal_route_policy', 'authorized': True,
            'authorizedBy': 'User in Codex thread 01a08a03-13bf-79f3-bcc8-3b311d3759f4',
            'exactUserInstruction': 'post another in same way make somehting prince related and then keep posting in same way',
            'effectiveAt': '2026-10-19T14:31:51+00:00', 'requiredMode': 'direct',
            'expectedExitIp': '72.60.99.153', 'expectedExitCountry': 'IN', 'facebookStories': True,
            'qualityExceptionUsed': False, 'overrideMinimumGapForThisRun': False, 'modifyExistingUploads': False,
            'authorizationSha256': 'a' * 64, 'storiesAuthorizationSha256': 'b' * 64}
        C.write(activation, record)
        binding = {'path': str(activation), 'sha256': C.sha(activation)}
        proof = {'mode': 'direct', 'proxyUsed': False, 'country': 'IN', 'ip': '72.60.99.153',
            'expected_ip_matched': True, 'transports': 'requests + httplib2',
            'normalRoutePolicySha256': binding['sha256']}
        (f.root / 'runs/pressure/run.json').unlink()  # Temporary fixture only.
        C.write(f.root / 'runs/20261019T161506Z/run.json', dict(f.run,
            id='20261019T161506Z', createdAt='2026-10-19T16:15:06+00:00', normalRoutePolicy=binding))
        self.assertTrue(S._recorded_route_ok(C, f.project, proof, binding))
        self.assertFalse(S._recorded_route_ok(C, f.project, dict(proof, country='US'), binding))
        self.assertFalse(S._recorded_route_ok(C, f.project, proof, dict(binding, sha256='0' * 64)))

    def test_history_selects_only_map_bound_historical_media(self):
        self.history()
        f = self.fx
        selected = {row['path'] for row in f.plan()['files']}
        expected = {S.HISTORY_DIRECTORY + '/artifact-' + str(i) for i in (0, 1, 3)}
        self.assertTrue(expected <= selected)
        self.assertNotIn(S.HISTORY_DIRECTORY + '/artifact-2', selected)
        self.assertNotIn(S.HISTORY_DIRECTORY + '/artifact-4', selected)
        self.assertNotIn('public/source/source.mp4', selected)

    def test_staged_extension_cannot_select_history_without_live_opt_in(self):
        self.history()
        f = self.fx
        f.c.pop('archiveStorageContinuityV1Enabled')
        C.write(f.root / 'config/settings.json', f.c)
        self.assertFalse(any(row['path'].startswith(S.HISTORY_DIRECTORY + '/') for row in f.plan()['files']))
        with self.assertRaises(ValueError):
            R.derived_pressure_plan(f.run, f.project, f.m,
                dict(f.c, archiveStorageContinuityV1Enabled=True))

    def test_current_gate_referenced_extensionless_evidence_stays_local(self):
        self.history()
        f = self.fx
        relative = S.HISTORY_DIRECTORY + '/artifact-0'
        C.write(f.project / 'qa/current-report.json', {'requiredImage': relative})
        C.write(f.project / 'qa/autopilot-gate.json', {'status': 'READY_TO_PUBLISH',
            'projectPath': str(f.project), 'videoSha256': f.final_sha,
            'evidenceSha256': {'qa/current-report.json': C.sha(f.project / 'qa/current-report.json')}})
        f.reseal()
        plan = f.plan()
        self.assertIn(relative, plan['retainedImagePaths'])
        self.assertNotIn(relative, {row['path'] for row in plan['files']})

    def test_history_requires_private_directory_and_hash_bound_audit(self):
        audit, _ = self.history()
        audit.parent.chmod(0o755)
        with self.assertRaises(ValueError):
            self.fx.plan()
        audit.parent.chmod(0o700)
        value = C.read(audit)
        value['status'] = 'PRESERVING'
        C.write(audit, value)
        with self.assertRaises(ValueError):
            self.fx.plan()

    def test_history_rejects_metadata_reclassification_and_original_source_alias(self):
        audit, _ = self.history()
        value = C.read(audit)
        original = copy.deepcopy(value)
        rows = value['originalSnapshot']['preserve']
        rows[str(self.fx.project / 'qa/old-report.json')]['preservation'] = 'same_filesystem_rename'
        C.write(audit, value)
        self.bind_audit(audit)
        with self.assertRaises(ValueError):
            self.fx.plan()
        value = copy.deepcopy(original)
        value['originalSnapshot']['originalSourcesSha256'][str(self.fx.project / 'qa/old.png')] = '0' * 64
        C.write(audit, value)
        self.bind_audit(audit)
        with self.assertRaises(ValueError):
            self.fx.plan()

    def test_history_rejects_manifest_mapping_or_media_changes(self):
        self.history()
        f = self.fx
        path = f.project / S.HISTORY_DIRECTORY / 'artifact-0'
        path.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            f.plan()
        self.assertTrue(path.exists())

    def test_history_apply_is_idempotent_retains_journal_metadata_and_current_evidence(self):
        audit, request = self.history()
        f = self.fx
        protected = {path: C.sha(path) for path in (audit, request,
            f.project / S.HISTORY_DIRECTORY / 'artifact-2', f.project / 'qa/contact.jpg')}
        result = R.release_derived_pressure(f.run, f.project, f.c, apply=True)
        self.assertEqual(result['status'], 'VERIFIED_DERIVED_PRESSURE_OFFLOADED')
        self.assertTrue(all(C.sha(path) == sha for path, sha in protected.items()))
        self.assertEqual(result['remoteUploadsStarted'], 0)
        self.assertEqual(result['socialApiMutations'], 0)
        self.assertEqual(R.release_derived_pressure(f.run, f.project, f.c, apply=True)['releasedLocalBytes'], 0)

    def test_history_stale_remote_readback_never_removes_local_artifacts(self):
        self.history()
        f = self.fx
        for part in f.m['parts']:
            part['verified_at'] = '2026-01-01T00:00:00+00:00'
        C.write(f.mp, f.m)
        with self.assertRaises(ValueError):
            R.release_derived_pressure(f.run, f.project, f.c, apply=True)
        self.assertTrue((f.project / S.HISTORY_DIRECTORY / 'artifact-0').exists())

    def test_technical_history_adds_only_second_exact_journal_media(self):
        self.technical_history()
        plan = self.fx.plan()
        selected = {row['path'] for row in plan['files']}
        self.assertIn(S.TECHNICAL_HISTORY_DIRECTORY + '/artifact-0', selected)
        self.assertIn(S.TECHNICAL_HISTORY_DIRECTORY + '/artifact-1', selected)
        self.assertNotIn(S.TECHNICAL_HISTORY_DIRECTORY + '/artifact-2', selected)
        self.assertEqual(plan['authority']['historicalTechnicalCompletion']['runId'], 'pressure')

    def test_technical_history_current_evidence_and_failed_completion_remain_protected(self):
        self.technical_history()
        f = self.fx
        relative = S.TECHNICAL_HISTORY_DIRECTORY + '/artifact-0'
        C.write(f.project / 'qa/autopilot-gate.json', {'status': 'READY_TO_PUBLISH',
            'projectPath': str(f.project), 'videoSha256': f.final_sha,
            'evidenceSha256': {relative: C.sha(f.project / relative)}})
        f.reseal()
        self.assertNotIn(relative, {row['path'] for row in f.plan()['files']})
        f.run['initialTechnicalCompletion']['outcome'] = 'BLOCKED'
        with self.assertRaises(ValueError):
            f.plan()

    def test_technical_history_rejects_immutable_alias_even_with_consistent_journal(self):
        audit, request = self.technical_history()
        f = self.fx
        value = C.read(request)
        value['snapshot']['immutableSha256'][str(f.project / 'qa/previous.png')] = '0' * 64
        C.write(request, value)
        evidence = C.read(audit)
        evidence.update(originalSnapshot=value['snapshot'], requestSha256=C.sha(request))
        C.write(audit, evidence)
        self.bind_technical_audit(audit, request)
        with self.assertRaisesRegex(ValueError, 'immutable'):
            f.plan()

    def test_technical_history_rejects_wrong_mapping_and_private_directory_drift(self):
        audit, request = self.technical_history()
        f = self.fx
        audit.parent.chmod(0o755)
        with self.assertRaisesRegex(ValueError, 'private'):
            f.plan()
        audit.parent.chmod(0o700)
        value = C.read(audit)
        first = next(iter(value['entries'].values()))
        first['preservedPath'] = str(audit.parent / 'artifact-1')
        C.write(audit, value)
        self.bind_technical_audit(audit, request)
        with self.assertRaisesRegex(ValueError, 'mapping'):
            f.plan()

    def test_technical_history_apply_preserves_all_journals_metadata_and_frozen_originals(self):
        audit, request = self.technical_history()
        f = self.fx
        paths = [audit, request, f.project / S.TECHNICAL_HISTORY_DIRECTORY / 'artifact-2',
                 f.project / 'public/source/source.mp4', f.project / 'qa/contact.jpg']
        before = {path: C.sha(path) for path in paths}
        result = R.release_derived_pressure(f.run, f.project, f.c, apply=True)
        self.assertIn(S.TECHNICAL_HISTORY_DIRECTORY + '/artifact-0', result['files'])
        self.assertEqual({path: C.sha(path) for path in paths}, before)
        self.assertEqual(result['remoteUploadsStarted'], 0)
        self.assertEqual(result['socialApiMutations'], 0)
        self.assertEqual(R.release_derived_pressure(f.run, f.project, f.c, apply=True)['releasedLocalBytes'], 0)

    def test_technical_history_stale_backup_proof_never_unlinks(self):
        self.technical_history()
        f = self.fx
        for part in f.m['parts']:
            part['verified_at'] = '2026-01-01T00:00:00+00:00'
        C.write(f.mp, f.m)
        with self.assertRaises(ValueError):
            R.release_derived_pressure(f.run, f.project, f.c, apply=True)
        self.assertTrue((f.project / S.TECHNICAL_HISTORY_DIRECTORY / 'artifact-0').exists())


if __name__ == '__main__':
    unittest.main()
