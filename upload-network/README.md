# Optional US upload routing — tested, opt-in only

First authorized real-upload test succeeded on 2026-09-09 at approximately
20:57 UTC: the new Paul Simon / The Boxer reel was published on YouTube
(`MJZTQMuOZms`) and Facebook (`1658019095836891`) through the verified US exit.
Both publishers reported successful processing and thumbnail application.
See `../remotion-simon-boxer-wordless-20260909/publish/us-route-test.json` and
the per-platform receipts. Existing jobs and global routes remain unchanged.
This establishes upload compatibility, not a reach or revenue improvement.

At the user's subsequent explicit request, that first Facebook post was deleted
and replaced through the same US route. The current Facebook ID is
`38213327251645241`, verified published at 21:14 UTC on 2026-09-09.
YouTube remained untouched. See the project's
`publish/facebook-repost-01/final-receipt.json` for the deletion and replacement
verification; original receipts remain historical evidence.

Initial connection-only verification on 2026-09-09: Webshare API authentication succeeded and the
account email matched the user-approved `atulguptamusic@gmail.com`. The account
listed 10 allocated proxies, including 3 valid US endpoints. The selected direct
endpoint and observed exit IP are `198.23.243.226`, labeled Los Angeles by Webshare
and independently classified `US` by Cloudflare's HTTPS trace.

Both the requests client and Google's actual `build_http()` client passed through
the full launcher with the same US exit and TLS verification enabled. See
`webshare-connection-test.json` and `client-egress-smoke-test.json`. No social
tokens were loaded, no video was posted, and no plan was purchased. Existing
uploader files, schedulers, VPS routes, firewalls, and published videos are unchanged.

The user's supplied general gateway returned HTTP 407. It is retained privately
for diagnosis but is **not** the configured route; the allocated direct proxy is.
These free-plan proxies are shared, not exclusive. One explicitly authorized
real-upload test has succeeded as noted above; ongoing platform acceptance and
better reach are not guaranteed by either that test or an IP connectivity check.

Earlier browser signup stopped at a human CAPTCHA. The user later supplied valid
proxy/API credentials and account access was reconciled through the read-only API.
The old candidate password in `.secrets/webshare-account.json` is **not confirmed
active**; do not use it or repeat signup. `.secrets/webshare-signup-state.json`
records only that earlier attempt, not the current API-access status.

This opt-in launcher works with the existing Facebook `requests` client and the
YouTube `httplib2` client, including their environment-aware OAuth refresh calls.
Existing commands continue using their existing connection unless explicitly
launched through this script. It is not installed into any scheduled job.

## Private configuration

1. Use the user-approved, assigned direct Webshare endpoint for this limited test.
   Do not substitute anonymous public proxy lists, a rotating pool, or a
   TLS-intercepting proxy.
2. Its URL is saved under the single JSON key `proxy_url` in
   `/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/.secrets/us-upload-proxy.json`.
   That file must be owned by the running user with permissions `600`.
   Do not paste credentials into chat, command arguments, logs, or source control.

The installed YouTube transport supports HTTP CONNECT proxies, not TLS-to-proxy
(`https://`) or SOCKS URLs through its environment parser. Google/Meta payloads
still use verified end-to-end HTTPS. An HTTP proxy's own Basic authentication is
not encrypted on the client-to-proxy link: use a private/encrypted tunnel if this
is a concern. This launcher does not create that tunnel. URL-auth characters are
restricted to letters, numbers, period, underscore, tilde, and hyphen because the
two installed libraries handle percent-encoded authentication differently.

## Process-local YouTube compatibility

Live handshake tests showed that Webshare rejected the installed external PySocks
adapter's lowercase `basic` scheme with HTTP 407, but accepted `Basic`. The local
httplib2 0.20.4 error handler then masked that rejection with an IndexError. The
bundled `httplib2.socks` adapter uses the accepted header and passed the same live
test. The launcher applies this adapter in its own process and in the Python
child via `python_entrypoint.py`. No installed package is edited or upgraded.

## Check only (does not load account tokens or publish)

```sh
python3 /home/codexmobile/Documents/Codex/2026-07-10/update-yourself/upload-network/us_proxy.py
```

The launcher queries Cloudflare's HTTPS trace through both transports. It requires
US country classification and the same public exit IP from both. Unreachable,
non-US, unstable, or TLS-invalid exits stop the launcher. There is no direct
connection retry. The real configured endpoint has now passed this check.

## Future authorized upload

Place the approved existing command in the form `python3 /absolute/script.py
[arguments]` after `--` when starting this launcher. Python interpreter options,
`-c`, `-m`, and non-Python commands are not supported. The entrypoint preserves
script arguments, script-directory imports, exit status, and the existing
duplicate/approval guards.
The exit checks must pass first. It does not itself authorize any upload or alter
visibility, metadata, receipts, account country, or monetization settings.

This is process-specific environment configuration, **not a firewall sandbox**:
it covers the current environment-aware uploader transports, not arbitrary
programs that ignore proxies or remove their environment. It checks location
immediately before launch, not continuously, so use a stable trusted endpoint.
Processes owned by the same OS user or root can inspect child environments.

For a token-free test of the actual child environment:

```sh
python3 /home/codexmobile/Documents/Codex/2026-07-10/update-yourself/upload-network/us_proxy.py -- python3 /home/codexmobile/Documents/Codex/2026-07-10/update-yourself/upload-network/check_client_egress.py
```

Turning it off means launching the normal publisher without this wrapper. A US
exit is not a promise of US recommendations, a US Page-management label, or higher
earnings. Never use this to evade account restrictions or misstate tax/residency.

## Offline tests

```sh
python3 -m unittest discover -s /home/codexmobile/Documents/Codex/2026-07-10/update-yourself/upload-network -p 'test_*.py' -v
```

## Replacement US route — 18 September 2026

The user supplied a new Webshare endpoint after the prior endpoint began returning
HTTP 402 Payment Required. The configured endpoint is now `23.27.60.34:8114`.
Webshare IPv4 testing and both uploader transports verified exit `23.27.60.34`;
Cloudflare classified it as `US`, with TLS verification enabled and no direct fallback.
See `dedicated-us-connection-test-20260918.json` and `current-route.json`.
This test verifies connectivity and country, not plan exclusivity or reach.
The previous credential configuration is backed up privately. No global route changed.

The replacement route subsequently completed the already-authorized Hendrix Lulu
uploads on 18 September 2026. YouTube `YIIPz3ZsMBU` and Facebook
`3251219165062428` both finished processing and were verified published;
selected covers and captions were checked. Both upload logs independently
record US exit `23.27.60.34`. See the Hendrix project `publish/final-receipt.json`.
