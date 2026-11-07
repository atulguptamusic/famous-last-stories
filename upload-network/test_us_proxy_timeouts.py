"""Offline timeout retries preserve route identity, TLS and one command only."""
import contextlib
import io
import json
import socket
import ssl
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

import requests
from urllib3.exceptions import ConnectTimeoutError, MaxRetryError, ProxyError, ReadTimeoutError

import us_proxy as route


PROXY = 'http://testuser:SECRET-PASSWORD@127.0.0.1:19876'
TRACE = 'ip=8.8.8.8\nloc=US\n'


def proxy_timeout():
    cause = ConnectTimeoutError('private proxy endpoint')
    wrapped = ProxyError('private CONNECT diagnostic', cause)
    return requests.exceptions.ProxyError(MaxRetryError(None, 'https://ipinfo.io/json', wrapped))


class TimeoutRetryTests(unittest.TestCase):
    def test_only_proven_timeouts_are_retried(self):
        failures = [TimeoutError(PROXY), socket.timeout(PROXY), proxy_timeout(),
                    requests.exceptions.ReadTimeout(ReadTimeoutError(None, None, PROXY))]
        for error in failures:
            with self.subTest(type=type(error).__name__), patch.object(route.time, 'sleep') as sleep:
                fetch = Mock(side_effect=[error, (200, b'accepted')])
                self.assertEqual(route.checked_exit_body(fetch, 'test'), b'accepted')
                self.assertEqual(fetch.call_count, 2)
                sleep.assert_called_once_with(1)

    def test_timeout_exhaustion_is_three_reads_and_never_starts_a_command(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / 'proxy.json'
            config.write_text(json.dumps({'proxy_url': PROXY})); config.chmod(0o600)
            with patch('requests.Session') as sessions, patch('httplib2.Http') as youtube, \
                    patch.object(route.time, 'sleep') as sleep, patch('subprocess.run') as command, \
                    contextlib.redirect_stderr(io.StringIO()) as stderr:
                session = sessions.return_value.__enter__.return_value
                session.get.side_effect = proxy_timeout()
                result = route.main(['--proxy-file', str(config), '--', 'python3', 'publisher.py'])
            self.assertEqual(result, 2)
            self.assertEqual(session.get.call_count, 3)
            self.assertEqual(sleep.call_args_list, [call(1), call(2)])
            self.assertNotIn('SECRET', stderr.getvalue())
            youtube.assert_not_called(); command.assert_not_called()

    def test_tls_authentication_and_unproved_connection_failures_are_not_retried(self):
        auth = requests.exceptions.ProxyError(OSError('Tunnel connection failed: 407'))
        auth.__context__ = TimeoutError('previous unrelated timeout')
        errors = [ssl.SSLCertVerificationError(PROXY), requests.exceptions.SSLError(PROXY),
                  requests.exceptions.ProxyError(ssl.SSLError(PROXY)), auth,
                  requests.exceptions.ProxyError('407 Proxy Authentication Required'),
                  requests.exceptions.ConnectionError(PROXY), requests.exceptions.Timeout(PROXY)]
        for error in errors:
            with self.subTest(type=type(error).__name__), patch.object(route.time, 'sleep') as sleep:
                fetch = Mock(side_effect=error)
                with self.assertRaises(type(error)):
                    route.checked_exit_body(fetch, 'test')
                fetch.assert_called_once(); sleep.assert_not_called()

    def test_http_429_budget_and_delays_are_unchanged(self):
        with patch.object(route.time, 'sleep') as sleep:
            fetch = Mock(side_effect=[(429, b'SECRET'), (429, b'SECRET'), (200, b'ok')])
            self.assertEqual(route.checked_exit_body(fetch, 'test'), b'ok')
            self.assertEqual(fetch.call_count, 3)
            self.assertEqual(sleep.call_args_list, [call(1), call(2)])
        with patch.object(route.time, 'sleep') as sleep:
            fetch = Mock(return_value=(407, b'SECRET'))
            with self.assertRaises(route.RoutingError) as caught:
                route.checked_exit_body(fetch, 'test')
            fetch.assert_called_once(); sleep.assert_not_called()
            self.assertNotIn('SECRET', str(caught.exception))

    def test_both_transports_retry_reads_with_same_proxy_and_tls_before_one_command(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / 'proxy.json'
            config.write_text(json.dumps({'proxy_url': PROXY})); config.chmod(0o600)
            with patch('requests.Session') as sessions, patch('httplib2.Http') as youtube, \
                    patch.object(route.time, 'sleep') as sleep, \
                    patch('subprocess.run', return_value=Mock(returncode=0)) as command, \
                    contextlib.redirect_stdout(io.StringIO()) as stdout:
                session = sessions.return_value.__enter__.return_value
                session.get.side_effect = [proxy_timeout(), Mock(status_code=200, text=TRACE)]
                transport = youtube.return_value
                transport.request.side_effect = [socket.timeout(PROXY), (Mock(status=200), TRACE.encode())]
                result = route.main(['--proxy-file', str(config), '--', 'python3', 'publisher.py'])
            self.assertEqual(result, 0)
            self.assertEqual(session.get.call_count, 2)
            self.assertEqual(transport.request.call_count, 2)
            self.assertEqual(sleep.call_args_list, [call(1), call(1)])
            self.assertTrue(all(item.kwargs['verify'] for item in session.get.call_args_list))
            self.assertTrue(all(item.kwargs['proxies'] == {'http': PROXY, 'https': PROXY}
                                for item in session.get.call_args_list))
            self.assertFalse(youtube.call_args.kwargs['disable_ssl_certificate_validation'])
            self.assertFalse(youtube.call_args.kwargs['proxy_info'].bypass_hosts)
            command.assert_called_once()
            self.assertEqual(json.loads(stdout.getvalue())['exit_check']['transports'], 'requests + httplib2')

    def test_timeout_recovery_never_retries_wrong_country_or_fixed_exit(self):
        for trace in ('ip=8.8.8.8\nloc=IN\n', 'ip=1.1.1.1\nloc=US\n'):
            original = route.parse_trace
            def pinned(body):
                address = original(body)
                if address != '8.8.8.8':
                    raise route.RoutingError('Expected fixed exit was not verified')
                return address
            with self.subTest(trace=trace), patch('requests.Session') as sessions, \
                    patch('httplib2.Http') as youtube, patch.object(route.time, 'sleep') as sleep, \
                    patch.object(route, 'parse_trace', pinned):
                session = sessions.return_value.__enter__.return_value
                session.get.side_effect = [TimeoutError(PROXY), Mock(status_code=200, text=trace)]
                with self.assertRaises(route.RoutingError):
                    route.check_exit(PROXY)
                self.assertEqual(session.get.call_count, 2)
                sleep.assert_called_once_with(1)
                youtube.assert_not_called()


if __name__ == '__main__':
    unittest.main()
