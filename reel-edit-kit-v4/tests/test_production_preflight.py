import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone, timedelta

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT / 'scripts'))
from production_preflight import check, sha


class EarlyPreflightTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.p = Path(self.temp.name)
        self.now = datetime.now(timezone.utc)
        self.write('public/audio/final-mix.m4a', b'test audio bytes, not production media')
        self.write('public/source.mp4', b'test source')
        self.source = {'key': 'performance', 'file': 'public/source.mp4',
                       'sha256': sha(self.p/'public/source.mp4'),
                       'url': 'https://example.com/source', 'description': 'Test fixture'}
        self.dump('research/sources.json', {'sources': [self.source]})
        checks = []
        for platform in ['facebook', 'youtube']:
            file = f'research/{platform}.json'
            self.dump(file, {'fixture': platform})
            checks.append(dict(platform=platform, inventory=file,
                               inventorySha256=sha(self.p/file), exactStoryMatches=[]))
        self.novelty = {'checkedAt': self.now.isoformat(), 'checks': checks}
        self.dump('research/novelty.json', self.novelty)
        self.plan = dict(audioFile='public/audio/final-mix.m4a',
                         audioSha256=sha(self.p/'public/audio/final-mix.m4a'),
                         shots=[dict(id='s01', sourceKey='performance', sourceFile=self.source['file'],
                                     sourceSha256=self.source['sha256'], mode='portrait')])

    def write(self, relative, content):
        file = self.p/relative
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)

    def dump(self, relative, data):
        self.write(relative, json.dumps(data).encode())

    def errors(self):
        return '\n'.join(check(self.p, self.plan, self.now))

    def test_complete_prerequisites(self):
        self.assertEqual(self.errors(), '')

    def test_all_missing_metadata_reported_together(self):
        (self.p/'research/sources.json').unlink()
        (self.p/'research/novelty.json').unlink()
        (self.p/'public/audio/final-mix.m4a').unlink()
        errors = self.errors()
        for code in ['SOURCES', 'NOVELTY', 'AUDIO']:
            self.assertIn(code, errors)

    def test_title_does_not_replace_description(self):
        self.source.pop('description')
        self.source['title'] = 'A title'
        self.dump('research/sources.json', {'sources': [self.source]})
        self.assertIn('missing description', self.errors())

    def test_wrong_canonical_mix(self):
        self.write('public/audio/approved.m4a', (self.p/self.plan['audioFile']).read_bytes())
        self.plan['audioFile'] = 'public/audio/approved.m4a'
        self.write('public/audio/final-mix.m4a', b'old mix')
        self.assertIn('Canonical', self.errors())

    def test_source_binding_mismatch(self):
        self.plan['shots'][0]['sourceSha256'] = '0'*64
        self.assertIn('source hash mismatch', self.errors())

    def test_stale_novelty(self):
        self.novelty['checkedAt'] = (self.now-timedelta(hours=25)).isoformat()
        self.dump('research/novelty.json', self.novelty)
        self.assertIn('24 hours', self.errors())

    def test_changed_inventory(self):
        self.dump('research/facebook.json', {'changed': True})
        self.assertIn('inventory bytes changed', self.errors())

    def test_duplicate_story(self):
        self.novelty['checks'][0]['exactStoryMatches'] = ['existing']
        self.dump('research/novelty.json', self.novelty)
        self.assertIn('duplicate story', self.errors())

    def test_context_conflicts_with_default_full_screen(self):
        self.plan['shots'][0]['mode'] = 'context'
        self.assertIn('s01', self.errors())
        self.plan.update(fullScreenRequired=False, framingRationale='Fixture explicit wide brief')
        self.assertEqual(self.errors(), '')

    def test_cli_fails_without_writing_or_encoding(self):
        self.dump('plan.json', self.plan)
        (self.p/'research/novelty.json').unlink()
        before = {str(f.relative_to(self.p)): sha(f) for f in self.p.rglob('*') if f.is_file()}
        result = subprocess.run([sys.executable, '-B', str(KIT/'scripts/production_preflight.py'),
                                 '--project', str(self.p), '--plan', str(self.p/'plan.json')], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertFalse(json.loads(result.stdout)['releaseApproval'])
        after = {str(f.relative_to(self.p)): sha(f) for f in self.p.rglob('*') if f.is_file()}
        self.assertEqual(before, after)


if __name__ == '__main__':
    unittest.main()
