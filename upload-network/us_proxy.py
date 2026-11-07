#!/usr/bin/env python3
"""Opt-in proxy launcher. Checks only unless an explicit command follows --."""

from __future__ import annotations

import argparse
import ipaddress
import importlib
import json
import os
from pathlib import Path
import re
import stat
import ssl
import subprocess
import sys
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = ROOT / ".secrets" / "us-upload-proxy.json"
TRACE_URL = "https://www.cloudflare.com/cdn-cgi/trace"
# Retry only temporary HTTP responses and proven timeouts from the read-only
# location service. TLS, authentication, identity and other failures stop.
EXIT_CHECK_ATTEMPTS = 3
EXIT_CHECK_RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
EXIT_CHECK_RETRY_DELAYS = (1, 2)


class RoutingError(Exception):
    pass


def configure_proxy_transport():
    """Process-local compatibility: Webshare rejects PySocks' lowercase basic.

    The installed httplib2 adapter emits Basic and passes the live CONNECT test.
    Do not edit site-packages or replace the separate socks module requests uses.
    """
    try:
        import httplib2
        httplib2.socks = importlib.import_module("httplib2.socks")
        return httplib2
    except ImportError:
        raise RoutingError("Compatible httplib2 proxy adapter is unavailable; stopped.") from None


def publisher_command(command: list[str]) -> list[str]:
    if len(command) < 2 or not re.fullmatch(r"python(?:\d+(?:\.\d+)*)?", Path(command[0]).name) or command[1].startswith("-"):
        raise RoutingError("Use an explicit Python publisher: -- python3 /path/to/script.py [arguments].")
    return [command[0], str(Path(__file__).with_name("python_entrypoint.py")), *command[1:]]


def read_proxy(path: Path) -> str:
    """Do not print proxy credentials, including in parser exceptions."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        raise RoutingError("Private proxy configuration is missing or unreadable.") from None
    with os.fdopen(fd) as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            raise RoutingError("Proxy configuration must be a regular file owned by this user.")
        if stat.S_IMODE(info.st_mode) != 0o600:
            raise RoutingError("Proxy configuration must have file permissions 600.")
        if info.st_size > 16384:
            raise RoutingError("Proxy configuration is too large.")
        try:
            config = json.load(source)
        except (ValueError, UnicodeError):
            raise RoutingError("Proxy configuration is not valid JSON.") from None
    if not isinstance(config, dict) or set(config) != {"proxy_url"}:
        raise RoutingError("Configuration must contain only a proxy_url string.")
    url = config["proxy_url"]
    if not isinstance(url, str) or not url or any(c.isspace() for c in url):
        raise RoutingError("Proxy URL is invalid.")
    try:
        parts = urlsplit(url)
        valid = (
            parts.scheme == "http" and parts.hostname and parts.port
            and parts.path in ("", "/") and not parts.query and not parts.fragment
        )
    except ValueError:
        valid = False
    if not valid:
        raise RoutingError("Both uploaders require an HTTP CONNECT proxy with an explicit port.")
    # requests unquotes URL authentication but the installed httplib2 does not.
    # Reject incompatible values rather than routing only one platform correctly.
    for value in (parts.username, parts.password):
        if value is not None and not re.fullmatch(r"[A-Za-z0-9._~-]+", value):
            raise RoutingError("Proxy authentication must use URL-safe unencoded characters.")
    if (parts.username is None) != (parts.password is None):
        raise RoutingError("Supply both proxy username and password, or neither.")
    return url


def proxy_environment(proxy_url: str, current: dict[str, str]) -> dict[str, str]:
    env = dict(current)
    for key in ("ALL_PROXY", "all_proxy"):
        env.pop(key, None)
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        env[key] = proxy_url
    # No bypass for Facebook transfer hosts, Google uploads, or OAuth refresh.
    env["NO_PROXY"] = env["no_proxy"] = ""
    return env


def parse_trace(body: str) -> str:
    fields = dict(line.split("=", 1) for line in body.splitlines() if "=" in line)
    if fields.get("loc") != "US":
        raise RoutingError("Exit location was not verified as US; no command was started.")
    try:
        address = ipaddress.ip_address(fields.get("ip", ""))
    except ValueError:
        raise RoutingError("Exit check did not return a valid IP address.") from None
    if not address.is_global:
        raise RoutingError("Exit check did not return a public IP address.")
    return str(address)


def _proven_timeout(error):
    """Recognize timeout causes without logging exception text or proxy URLs."""
    import requests
    from urllib3.exceptions import ConnectTimeoutError, ReadTimeoutError, SSLError

    if not isinstance(error, (TimeoutError, requests.exceptions.Timeout, requests.exceptions.ProxyError)):
        return False
    stack, seen, timed_out = [(error, 0)], set(), False
    while stack:
        current, depth = stack.pop()
        if id(current) in seen:
            continue
        if depth > 8 or len(seen) >= 32:
            return False
        seen.add(id(current))
        if isinstance(current, (ssl.SSLError, requests.exceptions.SSLError, SSLError)):
            return False
        response = getattr(current, 'response', None)
        if response is not None and getattr(response, 'status_code', None) == 407:
            return False
        # CONNECT authentication failures can be wrapped in ProxyError with
        # only an OSError payload. They must never inherit a stale timeout
        # context and become retryable.
        if isinstance(current, OSError) and not isinstance(current, (TimeoutError, requests.exceptions.RequestException)):
            return False
        if isinstance(current, (TimeoutError, ConnectTimeoutError, ReadTimeoutError)):
            timed_out = True
        for name in ('__cause__', '__context__', 'reason', 'original_error'):
            value = getattr(current, name, None)
            if isinstance(value, BaseException):
                stack.append((value, depth + 1))
        stack.extend((value, depth + 1) for value in getattr(current, 'args', ())
                     if isinstance(value, BaseException))
    return timed_out


def checked_exit_body(fetch, transport_name: str):
    """Bound read-only location retries; never retry an uploader command."""
    for attempt in range(1, EXIT_CHECK_ATTEMPTS + 1):
        try:
            status, body = fetch()
        except Exception as error:
            if not _proven_timeout(error) or attempt == EXIT_CHECK_ATTEMPTS:
                raise
            time.sleep(EXIT_CHECK_RETRY_DELAYS[attempt - 1])
            continue
        if status == 200:
            return body
        if status not in EXIT_CHECK_RETRY_STATUSES or attempt == EXIT_CHECK_ATTEMPTS:
            # Only numeric status and our own label are safe to log. Neither
            # response bodies nor transport exception text may reveal secrets.
            raise RoutingError(
                f"{transport_name} exit check returned HTTP {status} after "
                f"{attempt} attempt(s); no command was started."
            )
        time.sleep(EXIT_CHECK_RETRY_DELAYS[attempt - 1])


def check_exit(proxy_url: str) -> dict[str, str]:
    """No social tokens loaded. Test both actual uploader HTTP libraries."""
    try:
        httplib2 = configure_proxy_transport()
        import requests

        with requests.Session() as session:
            session.trust_env = False
            def requests_fetch():
                response = session.get(
                    TRACE_URL,
                    proxies={"http": proxy_url, "https": proxy_url},
                    timeout=(10, 15), verify=True, allow_redirects=False,
                )
                try:
                    status = int(response.status_code)
                    return status, response.text if status == 200 else ""
                finally:
                    response.close()
            requests_ip = parse_trace(checked_exit_body(requests_fetch, "Requests"))

        transport = httplib2.Http(
            proxy_info=httplib2.proxy_info_from_url(proxy_url, noproxy=""),
            timeout=15, disable_ssl_certificate_validation=False,
        )
        transport.follow_redirects = False
        try:
            def youtube_fetch():
                response, body = transport.request(TRACE_URL, "GET")
                return int(response.status), body
            body = checked_exit_body(youtube_fetch, "YouTube transport")
            youtube_ip = parse_trace(body.decode("utf-8"))
        finally:
            transport.close()
        if requests_ip != youtube_ip:
            raise RoutingError("Proxy exit changed between checks; use a stable US endpoint.")
        return {"country": "US", "ip": requests_ip, "transports": "requests + httplib2"}
    except RoutingError:
        raise
    except Exception:
        # Network exception messages can contain authenticated proxy URLs.
        raise RoutingError("Proxy connection or TLS check failed; no direct fallback was used.") from None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proxy-file", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = args.command
    if command[:1] == ["--"]:
        command = command[1:]
    try:
        prepared_command = publisher_command(command) if command else None
        proxy_url = read_proxy(args.proxy_file)
        result = check_exit(proxy_url)
        print(json.dumps({"exit_check": result, "command_requested": bool(command)}), flush=True)
        if not command:
            return 0
        # Only this explicitly requested child gets proxy settings. No system changes.
        return subprocess.run(prepared_command, env=proxy_environment(proxy_url, os.environ)).returncode
    except RoutingError as exc:
        print(f"US routing inactive: {exc}", file=sys.stderr)
        return 2
    except OSError:
        print("Could not start the requested command.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
