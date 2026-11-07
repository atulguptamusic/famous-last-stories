"""Route readiness failures must preserve READY and spend no upload slot."""
import types
import unittest
from unittest.mock import Mock, patch

import test_coordinator as fixtures


C = fixtures.C


class RouteReadinessHookTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.CoordinatorStateTests(
            'test_runtime_failure_keeps_ordinary_ready_without_slot_reservation')
        self.fixture.setUp(); self.addCleanup(self.fixture.doCleanups)
        self.run, self.project = self.fixture.run_record('route-fixture')
        scripts = self.fixture.root / 'scripts'; scripts.mkdir()
        (scripts / 'route_readiness.py').write_text('# Offline optional hook fixture.\n')
        self.calls = []
        self.publish = Mock(return_value={'status': 'PUBLISHED_VERIFIED'})
        self.route = Mock(return_value={'status': 'ROUTE_NOT_READY', 'reason': 'Verified US route is unavailable'})

        def runtime(project):
            self.assertEqual(project, self.project)
            self.calls.append('runtime')
            return {'status': 'PASS'}

        def route(*args, **kwargs):
            self.calls.append('route')
            return self.route(*args, **kwargs)

        self.pub = types.SimpleNamespace(pre_reservation_runtime=runtime,
                                         TEMPLATE=self.fixture.work / 'template',
                                         publish_project=self.publish)
        self.route_module = types.SimpleNamespace(check=route)
        mock = patch.object(C, 'module', side_effect=lambda name, path:
                            self.route_module if path.name == 'route_readiness.py' else self.pub)
        mock.start(); self.addCleanup(mock.stop)

    def test_route_failure_preserves_ready_run_empty_ledger_and_unspent_attempt(self):
        path = self.fixture.root / 'runs' / self.run['id'] / 'run.json'
        before = path.read_bytes()
        result = C.publish()
        self.assertEqual(result['status'], 'ROUTE_NOT_READY')
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(C.publications(), [])
        self.assertFalse((self.fixture.root / 'state/publications.json').exists())
        self.assertEqual(list((self.project / 'publish').iterdir()), [])
        self.assertEqual(self.calls, ['runtime', 'route'])
        self.publish.assert_not_called()
        self.route.assert_called_once_with(C.ROOT, C.WORK, self.pub.TEMPLATE, timeout_seconds=60)

    def test_route_pass_allows_the_existing_single_publisher_to_proceed(self):
        self.route.return_value = {'status': 'PASS'}
        self.assertEqual(C.publish()['status'], 'PUBLISHED_VERIFIED')
        self.assertEqual(self.calls, ['runtime', 'route'])
        self.publish.assert_called_once()
        self.assertEqual(len(C.publications()), 1)

    def test_local_runtime_failure_never_starts_the_route_check(self):
        self.pub.pre_reservation_runtime = Mock(side_effect=RuntimeError('Offline missing runtime'))
        self.assertEqual(C.publish()['status'], 'PUBLISHER_RUNTIME_HELD')
        self.route.assert_not_called(); self.publish.assert_not_called()
        self.assertEqual(C.publications(), [])


if __name__ == '__main__':
    unittest.main()
