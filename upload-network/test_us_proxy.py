import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, call, patch
from types import SimpleNamespace

import httplib2
import requests
import us_proxy as route

PROXY = "http://testuser:testpassword@127.0.0.1:19876"
TRACE = "ip=8.8.8.8\nloc=US\n"


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name) / "proxy.json"
        self.config.write_text(json.dumps({"proxy_url": PROXY}))
        self.config.chmod(0o600)

    def test_private_config(self):
        self.assertEqual(route.read_proxy(self.config), PROXY)

    def test_missing_config_stops(self):
        with self.assertRaises(route.RoutingError):
            route.read_proxy(Path(self.temp.name) / "missing")

    def test_permissions(self):
        self.config.chmod(0o644)
        with self.assertRaises(route.RoutingError):
            route.read_proxy(self.config)

    def test_symlink_rejected(self):
        link = Path(self.temp.name) / "link"
        link.symlink_to(self.config)
        with self.assertRaises(route.RoutingError):
            route.read_proxy(link)

    def test_invalid_urls_never_leak(self):
        for url in ["socks5h://secret:password@host:8080", "https://host:443",
                    "http://secret:p%40ss@host:8080", "http://host:bad",
                    "http://host", "http://host:80/path", "http://host:80\n"]:
            with self.subTest(url=url):
                self.config.write_text(json.dumps({"proxy_url": url}))
                with self.assertRaises(route.RoutingError) as caught:
                    route.read_proxy(self.config)
                self.assertNotIn(url, str(caught.exception))

    def test_parent_unchanged_and_bypass_removed(self):
        original = {"NO_PROXY": "*", "all_proxy": "untrusted", "KEEP": "yes"}
        env = route.proxy_environment(PROXY, original)
        self.assertEqual(original["NO_PROXY"], "*")
        self.assertEqual(env["NO_PROXY"], "")
        self.assertEqual(env["no_proxy"], "")
        self.assertNotIn("all_proxy", env)
        self.assertEqual(env["KEEP"], "yes")
        with patch.dict(os.environ, env, clear=True):
            proxies = requests.utils.get_environ_proxies("https://graph.facebook.com")
            self.assertEqual(proxies["https"], PROXY)
            proxy = httplib2.proxy_info_from_environment("https")
            self.assertEqual(proxy.proxy_host, "127.0.0.1")
            self.assertEqual(proxy.proxy_port, 19876)
            self.assertFalse(proxy.bypass_hosts)

    def test_reject_non_us_invalid_or_private_ip(self):
        for trace in ["ip=8.8.8.8\nloc=IN", "loc=US", "ip=127.0.0.1\nloc=US"]:
            with self.assertRaises(route.RoutingError):
                route.parse_trace(trace)

    def test_both_transports_verified_tls_no_bypass(self):
        with patch("requests.Session") as session_class, patch("httplib2.Http") as http_class:
            session = session_class.return_value.__enter__.return_value
            session.get.return_value = Mock(status_code=200, text=TRACE)
            http_class.return_value.request.return_value = (Mock(status=200), TRACE.encode())
            self.assertEqual(route.check_exit(PROXY)["country"], "US")
            self.assertFalse(session.trust_env)
            self.assertTrue(session.get.call_args.kwargs["verify"])
            self.assertFalse(session.get.call_args.kwargs["allow_redirects"])
            self.assertFalse(http_class.call_args.kwargs["disable_ssl_certificate_validation"])
            self.assertFalse(http_class.call_args.kwargs["proxy_info"].bypass_hosts)
            http_class.return_value.close.assert_called_once()

    def test_proxy_failure_redacted_no_direct_retry(self):
        with patch("requests.Session") as session_class, patch("httplib2.Http") as http_class:
            session = session_class.return_value.__enter__.return_value
            session.get.side_effect = requests.ConnectionError(PROXY)
            with self.assertRaises(route.RoutingError) as caught:
                route.check_exit(PROXY)
            self.assertNotIn("testpassword", str(caught.exception))
            self.assertEqual(session.get.call_count, 1)
            http_class.assert_not_called()

    def test_requests_transient_http_retries_keep_verified_proxy(self):
        for status in (429, 500, 502, 503, 504):
            with self.subTest(status=status), patch("requests.Session") as session_class, \
                 patch("httplib2.Http") as http_class, patch.object(route.time, "sleep") as sleep:
                session = session_class.return_value.__enter__.return_value
                rejected = Mock(status_code=status, text=PROXY)
                accepted = Mock(status_code=200, text=TRACE)
                session.get.side_effect = [rejected, accepted]
                http_class.return_value.request.return_value = (Mock(status=200), TRACE.encode())
                self.assertEqual(route.check_exit(PROXY)["ip"], "8.8.8.8")
                self.assertEqual(session.get.call_count, 2)
                for call in session.get.call_args_list:
                    self.assertEqual(call.kwargs["proxies"], {"http": PROXY, "https": PROXY})
                    self.assertTrue(call.kwargs["verify"])
                    self.assertFalse(call.kwargs["allow_redirects"])
                rejected.close.assert_called_once()
                accepted.close.assert_called_once()
                sleep.assert_called_once_with(1)

    def test_youtube_transient_http_retries_keep_tls_and_no_bypass(self):
        for status in (429, 500, 502, 503, 504):
            with self.subTest(status=status), patch("requests.Session") as session_class, \
                 patch("httplib2.Http") as http_class, patch.object(route.time, "sleep") as sleep:
                session = session_class.return_value.__enter__.return_value
                session.get.return_value = Mock(status_code=200, text=TRACE)
                transport = http_class.return_value
                transport.request.side_effect = [(Mock(status=status), PROXY.encode()),
                                                 (Mock(status=200), TRACE.encode())]
                self.assertEqual(route.check_exit(PROXY)["country"], "US")
                self.assertEqual(session.get.call_count, 1)
                self.assertEqual(transport.request.call_count, 2)
                self.assertFalse(http_class.call_args.kwargs["disable_ssl_certificate_validation"])
                self.assertFalse(http_class.call_args.kwargs["proxy_info"].bypass_hosts)
                self.assertFalse(transport.follow_redirects)
                transport.close.assert_called_once()
                sleep.assert_called_once_with(1)

    def test_permanent_http_failures_stop_without_retry_or_secret_details(self):
        for failed_transport in ("requests", "httplib2"):
            for status in (302, 402, 403, 404, 407):
                with self.subTest(transport=failed_transport, status=status), \
                     patch("requests.Session") as session_class, patch("httplib2.Http") as http_class, \
                     patch.object(route.time, "sleep") as sleep:
                    session = session_class.return_value.__enter__.return_value
                    session.get.return_value = Mock(
                        status_code=status if failed_transport == "requests" else 200,
                        text=PROXY if failed_transport == "requests" else TRACE,
                    )
                    http_class.return_value.request.return_value = (Mock(status=status), PROXY.encode())
                    with self.assertRaises(route.RoutingError) as caught:
                        route.check_exit(PROXY)
                    self.assertIn(f"HTTP {status} after 1 attempt", str(caught.exception))
                    self.assertNotIn("testpassword", str(caught.exception))
                    self.assertEqual(session.get.call_count, 1)
                    if failed_transport == "requests":
                        http_class.assert_not_called()
                    else:
                        self.assertEqual(http_class.return_value.request.call_count, 1)
                        http_class.return_value.close.assert_called_once()
                    sleep.assert_not_called()

    def test_temporary_http_exhaustion_never_starts_publisher(self):
        for failed_transport in ("requests", "httplib2"):
            with self.subTest(transport=failed_transport), patch("requests.Session") as session_class, \
                 patch("httplib2.Http") as http_class, patch.object(route.time, "sleep") as sleep, \
                 patch("subprocess.run") as run, contextlib.redirect_stderr(io.StringIO()) as stderr:
                session = session_class.return_value.__enter__.return_value
                session.get.return_value = Mock(
                    status_code=429 if failed_transport == "requests" else 200,
                    text=PROXY if failed_transport == "requests" else TRACE,
                )
                http_class.return_value.request.return_value = (Mock(status=429), PROXY.encode())
                result = route.main(["--proxy-file", str(self.config), "--", "python3", "publisher.py"])
                self.assertEqual(result, 2)
                self.assertIn("HTTP 429 after 3 attempt", stderr.getvalue())
                self.assertNotIn("testpassword", stderr.getvalue())
                self.assertEqual(sleep.call_args_list, [call(1), call(2)])
                run.assert_not_called()
                if failed_transport == "requests":
                    self.assertEqual(session.get.call_count, 3)
                    http_class.assert_not_called()
                else:
                    self.assertEqual(http_class.return_value.request.call_count, 3)
                    http_class.return_value.close.assert_called_once()

    def test_recovered_checks_launch_authorized_command_only_once(self):
        with patch("requests.Session") as session_class, patch("httplib2.Http") as http_class, \
             patch.object(route.time, "sleep") as sleep, patch("subprocess.run", return_value=Mock(returncode=0)) as run, \
             contextlib.redirect_stdout(io.StringIO()) as stdout:
            session = session_class.return_value.__enter__.return_value
            session.get.side_effect = [Mock(status_code=429), Mock(status_code=503),
                                       Mock(status_code=200, text=TRACE)]
            http_class.return_value.request.side_effect = [(Mock(status=502), b""),
                                                         (Mock(status=503), b""),
                                                         (Mock(status=200), TRACE.encode())]
            self.assertEqual(route.main(["--proxy-file", str(self.config), "--", "python3", "publisher.py"]), 0)
            self.assertEqual(session.get.call_count, 3)
            self.assertEqual(http_class.return_value.request.call_count, 3)
            self.assertEqual(sleep.call_args_list, [call(1), call(2), call(1), call(2)])
            self.assertEqual(json.loads(stdout.getvalue())["exit_check"]["country"], "US")
            run.assert_called_once()
            self.assertEqual(run.call_args.kwargs["env"]["HTTPS_PROXY"], PROXY)
            self.assertEqual(run.call_args.kwargs["env"]["NO_PROXY"], "")

    def test_successful_http_non_us_body_never_retries_or_starts_publisher(self):
        non_us = "ip=8.8.8.8\nloc=DE\n"
        for failed_transport in ("requests", "httplib2"):
            with self.subTest(transport=failed_transport), patch("requests.Session") as session_class, \
                 patch("httplib2.Http") as http_class, patch.object(route.time, "sleep") as sleep, \
                 patch("subprocess.run") as run, contextlib.redirect_stderr(io.StringIO()):
                session = session_class.return_value.__enter__.return_value
                session.get.return_value = Mock(status_code=200, text=non_us if failed_transport == "requests" else TRACE)
                http_class.return_value.request.return_value = (Mock(status=200), non_us.encode())
                self.assertEqual(route.main(["--proxy-file", str(self.config), "--", "python3", "publisher.py"]), 2)
                self.assertEqual(session.get.call_count, 1)
                sleep.assert_not_called()
                run.assert_not_called()

    def test_transport_exit_mismatch_never_retries_or_starts_publisher(self):
        with patch("requests.Session") as session_class, patch("httplib2.Http") as http_class, \
             patch.object(route.time, "sleep") as sleep, patch("subprocess.run") as run, \
             contextlib.redirect_stderr(io.StringIO()) as stderr:
            session = session_class.return_value.__enter__.return_value
            session.get.return_value = Mock(status_code=200, text=TRACE)
            other_exit = "ip=1.1.1.1\nloc=US\n"
            http_class.return_value.request.return_value = (Mock(status=200), other_exit.encode())
            self.assertEqual(route.main(["--proxy-file", str(self.config), "--", "python3", "publisher.py"]), 2)
            self.assertIn("Proxy exit changed", stderr.getvalue())
            sleep.assert_not_called()
            run.assert_not_called()

    def test_project_fixed_exit_validator_remains_binding_after_http_retry(self):
        original_parser = route.parse_trace
        def fixed_exit(body):
            address = original_parser(body)
            if address != "8.8.8.8":
                raise route.RoutingError("Expected US exit was not independently verified; no publisher was started.")
            return address
        with patch("requests.Session") as session_class, patch("httplib2.Http") as http_class, \
             patch.object(route.time, "sleep") as sleep, patch.object(route, "parse_trace", fixed_exit), \
             patch("subprocess.run") as run, contextlib.redirect_stderr(io.StringIO()) as stderr:
            session = session_class.return_value.__enter__.return_value
            session.get.return_value = Mock(status_code=200, text=TRACE)
            other_exit = "ip=1.1.1.1\nloc=US\n"
            http_class.return_value.request.side_effect = [(Mock(status=503), b""),
                                                         (Mock(status=200), other_exit.encode())]
            self.assertEqual(route.main(["--proxy-file", str(self.config), "--", "python3", "publisher.py"]), 2)
            self.assertIn("Expected US exit", stderr.getvalue())
            self.assertEqual(http_class.return_value.request.call_count, 2)
            sleep.assert_called_once_with(1)
            run.assert_not_called()

    def test_youtube_connection_or_tls_exception_stops_once_and_redacts(self):
        with patch("requests.Session") as session_class, patch("httplib2.Http") as http_class, \
             patch.object(route.time, "sleep") as sleep:
            session = session_class.return_value.__enter__.return_value
            session.get.return_value = Mock(status_code=200, text=TRACE)
            http_class.return_value.request.side_effect = OSError(PROXY)
            with self.assertRaises(route.RoutingError) as caught:
                route.check_exit(PROXY)
            self.assertNotIn("testpassword", str(caught.exception))
            self.assertEqual(http_class.return_value.request.call_count, 1)
            http_class.return_value.close.assert_called_once()
            sleep.assert_not_called()

    def test_non_us_never_starts_command(self):
        with patch.object(route, "check_exit", side_effect=route.RoutingError("Not US")), \
             patch("subprocess.run") as run, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(route.main(["--proxy-file", str(self.config), "--", "python3", "publisher.py"]), 2)
            run.assert_not_called()

    def test_no_command_is_check_only(self):
        with patch.object(route, "check_exit", return_value={"country": "US"}), \
             patch("subprocess.run") as run, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(route.main(["--proxy-file", str(self.config)]), 0)
            run.assert_not_called()

    def test_explicit_command_inherits_proxy_and_exit_code(self):
        with patch.object(route, "check_exit", return_value={"country": "US"}), \
             patch("subprocess.run", return_value=Mock(returncode=75)) as run, \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(route.main(["--proxy-file", str(self.config), "--", "python3", "publisher.py", "youtube"]), 75)
            self.assertEqual(run.call_args.args[0], ["python3", str(Path(route.__file__).with_name("python_entrypoint.py")), "publisher.py", "youtube"])
            self.assertEqual(run.call_args.kwargs["env"]["HTTPS_PROXY"], PROXY)

    def test_non_python_commands_and_flags_rejected(self):
        for command in [["curl", "https://example.com"], ["python3"], ["python3", "-c", "pass"]]:
            with self.assertRaises(route.RoutingError):
                route.publisher_command(command)

    def test_compatible_header_uses_capitalized_basic(self):
        transport = route.configure_proxy_transport()
        self.assertEqual(transport.socks.__name__, "httplib2.socks")
        fake = SimpleNamespace(_socksocket__proxy=(None, None, None, True, b"test", b"password"))
        header = transport.socks.socksocket._socksocket__getauthheader(fake)
        self.assertTrue(header.startswith("Proxy-Authorization: Basic "))

    def test_entrypoint_rejects_missing_environment(self):
        import python_entrypoint
        with patch.dict(os.environ, {}, clear=True), patch("runpy.run_path") as run:
            with self.assertRaises(route.RoutingError):
                python_entrypoint.main(["publisher.py"])
            run.assert_not_called()

    def test_entrypoint_rejects_bypass(self):
        import python_entrypoint
        env = route.proxy_environment(PROXY, {})
        env["NO_PROXY"] = "*"
        with patch.dict(os.environ, env, clear=True), patch("runpy.run_path") as run:
            with self.assertRaises(route.RoutingError):
                python_entrypoint.main(["publisher.py"])
            run.assert_not_called()

    def test_entrypoint_preserves_script_arguments_and_exit(self):
        import python_entrypoint
        import sys
        old_argv, old_path = sys.argv[:], sys.path[:]
        try:
            with patch.dict(os.environ, route.proxy_environment(PROXY, {}), clear=True), \
                 patch("runpy.run_path", side_effect=SystemExit(75)) as run:
                with self.assertRaises(SystemExit) as raised:
                    python_entrypoint.main(["publisher.py", "youtube"])
                self.assertEqual(raised.exception.code, 75)
                self.assertEqual(sys.argv, [str(Path("publisher.py").resolve()), "youtube"])
                run.assert_called_once_with(str(Path("publisher.py").resolve()), run_name="__main__")
        finally:
            sys.argv, sys.path = old_argv, old_path


if __name__ == "__main__":
    unittest.main()
