"""Fetch only the exact MP4 linked in Universal Music's public press release."""
import hashlib
import json
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse
import requests
from bs4 import BeautifulSoup

root = Path(__file__).resolve().parents[1]
target = root / 'public/source/queen-greatest-11-press.mp4'
target.parent.mkdir(parents=True, exist_ok=True)
public = 'https://www.dropbox.com/sh/kpwptlq2gbq07y8/AACq9L7_fo84cLRCZbYF9Ixha?dl=0&preview=QUEEN+THE+GREATEST+11+-+WE+WILL+ROCK+YOU+PART+ONE.mp4'
page = requests.get(public, timeout=30)
page.raise_for_status()
soup = BeautifulSoup(page.text, 'html.parser')
canonical = soup.select_one('meta[property="og:url"]')['content']
assert 'QUEEN%20THE%20GREATEST%2011' in canonical or 'QUEEN+THE+GREATEST+11' in canonical
parts = urlparse(canonical)
assert parts.hostname == 'www.dropbox.com'
query = parse_qs(parts.query)
query['dl'] = ['1']
download = urlunparse(parts._replace(query=urlencode(query, doseq=True)))
with requests.get(download, stream=True, timeout=60) as response:
    response.raise_for_status()
    assert 'text/html' not in response.headers.get('content-type', ''), 'Public file did not return a download'
    count = 0
    digest = hashlib.sha256()
    with target.open('wb') as handle:
        for chunk in response.iter_content(1024 * 1024):
            count += len(chunk)
            if count > 1500 * 1024 * 1024:
                raise RuntimeError('Unexpectedly large press asset')
            handle.write(chunk)
            digest.update(chunk)
            if count // (50 * 1024 * 1024) != (count - len(chunk)) // (50 * 1024 * 1024):
                print('Downloaded', count // (1024 * 1024), 'MiB', flush=True)
receipt = dict(sourcePage='https://www.universalmusic.ca/2021/05/28/queen-the-greatest-a-celebration-of-50-of-the-greatest-moments-from-the-queen-story-so-far-7/',
               publicFolder=public, canonicalAsset=canonical, file=str(target), bytes=count, sha256=digest.hexdigest(),
               rightsNote='Public press asset; no unrestricted republication license inferred.')
(root / 'research/press-asset-receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')
print('Exact public press asset downloaded:', count, 'bytes', flush=True)
