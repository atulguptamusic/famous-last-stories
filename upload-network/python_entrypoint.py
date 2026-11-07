"""Run one existing Python publisher with a process-local proxy compatibility fix."""
import os
from pathlib import Path
import runpy
import sys

from us_proxy import RoutingError, configure_proxy_transport


def main(args=None):
    args = list(sys.argv[1:] if args is None else args)
    if not args or args[0].startswith("-"):
        raise RoutingError("An explicit Python script is required.")
    proxy = os.environ.get("HTTPS_PROXY")
    if not proxy or any(os.environ.get(k) != proxy for k in ("https_proxy", "HTTP_PROXY", "http_proxy")):
        raise RoutingError("Proxy environment is incomplete; no publisher was started.")
    if any(os.environ.get(k) != "" for k in ("NO_PROXY", "no_proxy")):
        raise RoutingError("Proxy bypass is not permitted; no publisher was started.")
    configure_proxy_transport()
    script = str(Path(args[0]).resolve())
    sys.argv = [script, *args[1:]]
    # Match `python3 script.py ...` import behavior for existing project helpers.
    sys.path[0] = str(Path(script).parent)
    runpy.run_path(script, run_name="__main__")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RoutingError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2)
