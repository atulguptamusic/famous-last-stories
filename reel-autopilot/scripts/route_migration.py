"""Owner US-proxy migration, 7 Nov 2026 ("use US proxy for everything even freddie").

The old Webshare exit 23.27.60.34 stopped authenticating (HTTP 407). The owner
bought a dedicated replacement exit 45.56.143.125. The ONLY change to the
standing authorization files is that one IP string. Checks that seal the old
authorization hash (review activation, normal-route policy) accept the new file
only when this recorded migration proves exactly that one-string difference.
"""
import hashlib, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / 'state/route-migration-us-20261107/migration.json'
OLD_IP, NEW_IP = '23.27.60.34', '45.56.143.125'
FILES = {'authorization': 'config/authorization.json',
         'stories': 'config/facebook-stories-authorization.json'}


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def record(root=ROOT):
    path = Path(root) / 'state/route-migration-us-20261107/migration.json'
    if not path.is_file():
        return None
    return json.loads(path.read_text())


def accepts(kind, recorded_sha, current_raw, root=ROOT):
    """True when current bytes are the recorded old bytes with only the exit IP replaced."""
    try:
        rec = record(root)
        if not rec or kind not in rec.get('files', {}):
            return False
        entry = rec['files'][kind]
        old_raw = (Path(root) / entry['oldCopy']).read_bytes()
        return (recorded_sha == entry['oldSha256'] == _sha(old_raw)
                and _sha(current_raw) == entry['newSha256']
                and old_raw.count(OLD_IP.encode()) == 1
                and old_raw.replace(OLD_IP.encode(), NEW_IP.encode()) == current_raw)
    except Exception:
        return False


def us_uploads_active(root=ROOT):
    """Owner switch: publish every READY reel through the US proxy, not the direct route."""
    rec = record(root)
    return bool(rec and rec.get('usUploadsForAllReels') is True)
