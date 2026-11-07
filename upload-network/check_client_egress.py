"""Read-only smoke test of the actual child environment; loads no account tokens."""
import json
from datetime import datetime, timezone
from pathlib import Path

from googleapiclient.http import build_http
import httplib2
import requests
from us_proxy import TRACE_URL, parse_trace


def main():
    # Do not initialize the compatibility fix here: the parent entrypoint must do it.
    if httplib2.socks.__name__ != "httplib2.socks":
        raise RuntimeError("Run this check through us_proxy.py so the compatibility adapter is active.")
    response = requests.get(TRACE_URL, timeout=(10, 15), verify=True, allow_redirects=False)
    if response.status_code != 200:
        raise RuntimeError("Requests egress check failed.")
    requests_ip = parse_trace(response.text)
    transport = build_http()
    transport.timeout = 15
    transport.follow_redirects = False
    try:
        response, body = transport.request(TRACE_URL, "GET")
        if response.status != 200:
            raise RuntimeError("Google client egress check failed.")
        google_ip = parse_trace(body.decode())
    finally:
        transport.close()
    if google_ip != requests_ip:
        raise RuntimeError("Client exit IPs differ; not ready.")
    result = {"checked_at": datetime.now(timezone.utc).isoformat(), "status": "PASS",
              "country": "US", "requests_exit_ip": requests_ip, "google_client_exit_ip": google_ip,
              "tls_verification": True, "social_tokens_loaded": False, "uploads_started": False,
              "scope": "Explicit wrapper child only; existing jobs unchanged"}
    Path(__file__).with_name("client-egress-smoke-test.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Library errors may contain an authenticated URL. Report type only.
        print(json.dumps({"status":"FAILED", "error_type":type(exc).__name__, "uploads_started":False}), flush=True)
        raise SystemExit(2)
