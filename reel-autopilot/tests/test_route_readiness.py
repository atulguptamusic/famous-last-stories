"""Offline route readiness: never launch an API command or expose diagnostics."""
import copy
import importlib.util
import io
import json
import os
import signal
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch


spec = importlib.util.spec_from_file_location(
    'route_readiness_under_test', Path(__file__).resolve().parents[1] / 'scripts/route_readiness.py')
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)


class RouteReadinessTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.workspace = Path(folder.name)
        self.root = self.workspace / 'reel-autopilot'
        self.template = self.workspace / R.TEMPLATE_NAME
        for path in (self.root / 'config', self.template / 'scripts', self.workspace / 'upload-network'):
            path.mkdir(parents=True)
        self.authority = {'authorized': True, 'autonomousPublishing': True,
                          'requiredUploadCountry': 'US', 'requiredExitIp': '23.27.60.34',
                          'directFallbackAllowed': False}
        self.write_config('authorization.json', self.authority)
        self.write_config('settings.json', {'enabled': True, 'authorization': 'config/authorization.json'})
        self.route = self.template / 'scripts/us-route.py'
        self.route.write_text('raise RuntimeError("Offline fixture must never execute")\n')
        (self.workspace / 'upload-network/us_proxy.py').write_text('# offline helper\n')
        self.good = {'exit_check': {'country': 'US', 'ip': '23.27.60.34',
                                   'transports': 'requests + httplib2', 'expected_ip_matched': True},
                     'command_requested': False}
        self.child = Mock(pid=917231, returncode=0)
        self.child.communicate.return_value = (json.dumps(self.good).encode(), b'')
        self.spawn = patch.object(R.subprocess, 'Popen', return_value=self.child).start()
        self.addCleanup(patch.stopall)

    def write_config(self, name, value):
        path = self.root / 'config' / name
        path.write_text(json.dumps(value))
        path.chmod(0o600)

    def check(self, **options):
        return R.check(self.root, self.workspace, self.template, **options)

    def test_only_canonical_check_command_runs_and_no_credential_file_is_read(self):
        (self.workspace / '.secrets').mkdir()
        secret = self.workspace / '.secrets/us-upload-proxy.json'
        secret.write_text('not JSON; parent must never load it')
        result = self.check()
        self.assertEqual(result['status'], 'PASS')
        args, options = self.spawn.call_args
        self.assertEqual(args[0], [R.sys.executable, '-B', str(self.route)])
        self.assertNotIn('--', args[0])
        self.assertEqual(options['stdin'], subprocess.DEVNULL)
        self.assertTrue(options['start_new_session'])
        self.assertTrue(options['close_fds'])
        self.child.communicate.assert_called_once_with(timeout=60)
        self.assertIs(result['publicationReserved'], False)
        self.assertEqual(result['newUploads'], 0)
        self.assertIs(result['uploaderRouteCheckStillRequired'], True)
        self.assertEqual(set(result['exit_check']), set(self.good['exit_check']))
        self.assertEqual(secret.read_text(), 'not JSON; parent must never load it')

    def test_wrong_exit_or_missing_transport_proof_never_passes(self):
        for key, value in (('country', 'IN'), ('ip', '8.8.8.8'),
                           ('transports', 'requests'), ('expected_ip_matched', False)):
            for missing in (False, True):
                proof = copy.deepcopy(self.good)
                if missing:
                    del proof['exit_check'][key]
                else:
                    proof['exit_check'][key] = value
                self.child.communicate.return_value = (json.dumps(proof).encode(), b'')
                with self.subTest(key=key, missing=missing):
                    self.assertEqual(self.check()['reasonCode'], 'ROUTE_PROOF_INVALID')
        self.good['command_requested'] = True
        self.child.communicate.return_value = (json.dumps(self.good).encode(), b'')
        self.assertEqual(self.check()['status'], 'ROUTE_NOT_READY')

    def test_nonzero_tls_failure_and_malformed_output_never_expose_secrets(self):
        sensitive = b'http://user:SECRET-PASSWORD@proxy.invalid:8114/ token=SECRET-TOKEN'
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            self.child.returncode = 2
            self.child.communicate.return_value = (sensitive, b'SSLCertVerificationError ' + sensitive)
            nonzero = self.check()
            self.child.returncode = 0
            malformed = self.check()
        self.assertEqual(nonzero['reasonCode'], 'ROUTE_CHECK_FAILED')
        self.assertEqual(malformed['reasonCode'], 'ROUTE_PROOF_INVALID')
        self.assertEqual(out.getvalue() + err.getvalue(), '')
        self.assertNotIn('SECRET', json.dumps([nonzero, malformed]))

    def test_timeout_stops_the_whole_child_group_without_returning_raw_output(self):
        self.child.communicate.side_effect = [
            subprocess.TimeoutExpired(['private-command'], 60, output=b'SECRET', stderr=b'SECRET'),
            subprocess.TimeoutExpired(['private-command'], 2), (b'SECRET', b'SECRET')]
        with patch.object(R.os, 'killpg') as kill:
            result = self.check()
        self.assertEqual(result['reasonCode'], 'ROUTE_CHECK_TIMEOUT')
        self.assertEqual(kill.call_args_list, [unittest.mock.call(self.child.pid, signal.SIGTERM),
                                              unittest.mock.call(self.child.pid, signal.SIGKILL)])
        self.assertEqual(self.child.communicate.call_count, 3)
        self.assertNotIn('SECRET', json.dumps(result))

    def test_inactive_or_direct_fallback_authority_does_not_spawn(self):
        for key, value in (('authorized', False), ('autonomousPublishing', False),
                           ('requiredUploadCountry', 'IN'), ('directFallbackAllowed', True)):
            self.write_config('authorization.json', dict(self.authority, **{key: value}))
            with self.subTest(key=key):
                self.assertEqual(self.check()['reasonCode'], 'AUTHORIZATION_INACTIVE')
        self.spawn.assert_not_called()

    def test_symlinked_or_hardlinked_route_is_held_without_a_subprocess(self):
        real = self.route.with_name('actual.py')
        self.route.rename(real)
        self.route.symlink_to(real)
        self.assertEqual(self.check()['reasonCode'], 'LOCAL_SCOPE_INVALID')
        self.route.unlink()
        os.link(real, self.route)
        self.assertEqual(self.check()['reasonCode'], 'LOCAL_SCOPE_INVALID')
        self.spawn.assert_not_called()

    def test_local_inputs_are_rechecked_before_a_pass(self):
        def finish(**options):
            self.route.write_text('# changed while route checked\n')
            return json.dumps(self.good).encode(), b''
        self.child.communicate.side_effect = finish
        self.assertEqual(self.check()['reasonCode'], 'LOCAL_INPUT_CHANGED')


if __name__ == '__main__':
    unittest.main()
