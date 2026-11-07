#!/usr/bin/env python3
"""Read-only prerequisites before expensive production encoding; never release QA."""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def check(project, plan, now=None):
    project = Path(project).resolve()
    errors = []

    def resolve(name):
        return project / name

    def section(label, fn):
        try:
            fn()
        except (OSError, ValueError, KeyError, TypeError, AssertionError) as exc:
            errors.append(f'{label}: {exc}')

    def sources():
        rows = json.loads((project / 'research/sources.json').read_text())['sources']
        assert rows, 'Source manifest is empty'
        by_key = {}
        for row in rows:
            key = row['key']
            assert key and key not in by_key, 'Source keys must be unique'
            assert isinstance(row.get('description'), str) and row['description'].strip(), f'{key}: missing description'
            assert isinstance(row.get('url'), str) and row['url'].startswith(('http://', 'https://')), f'{key}: missing source URL'
            by_key[key] = row
        for shot in plan['shots']:
            row = by_key[shot['sourceKey']]
            assert resolve(row['file']).resolve() == resolve(shot['sourceFile']).resolve(), f"{shot['id']}: source file mismatch"
            assert row['sha256'] == shot['sourceSha256'], f"{shot['id']}: source hash mismatch"

    def audio():
        expected = plan['audioSha256']
        assert sha(resolve(plan['audioFile'])) == expected, 'Plan mix bytes changed'
        assert sha(project / 'public/audio/final-mix.m4a') == expected, 'Canonical final-mix.m4a differs from the approved plan mix'

    def novelty():
        data = json.loads((project / 'research/novelty.json').read_text())
        checked = datetime.fromisoformat(data['checkedAt'].replace('Z', '+00:00'))
        assert checked.tzinfo is not None, 'Novelty timestamp needs timezone'
        age = ((now or datetime.now(timezone.utc)) - checked).total_seconds()
        assert -60 <= age <= 86400, 'Novelty inventory check must be within 24 hours'
        assert {r['platform'] for r in data['checks']} == {'facebook', 'youtube'}, 'Both owner inventories required'
        for row in data['checks']:
            assert row.get('exactStoryMatches') == [], f"{row['platform']}: duplicate story or missing assessment"
            assert sha(resolve(row['inventory'])) == row['inventorySha256'], f"{row['platform']}: inventory bytes changed"

    def framing():
        required = plan.get('fullScreenRequired', True)
        assert type(required) is bool, 'fullScreenRequired must be a boolean'
        if required:
            context = [s['id'] for s in plan['shots'] if s['mode'] != 'portrait']
            assert not context, f'Full-screen brief conflicts with shots: {context}'
        else:
            assert isinstance(plan.get('framingRationale'), str) and plan['framingRationale'].strip(), 'Document the applicable framing instruction'

    for label, fn in [('SOURCES', sources), ('AUDIO', audio), ('NOVELTY', novelty), ('FRAMING', framing)]:
        section(label, fn)
    return errors


def require_ready(project, plan):
    errors = check(project, plan)
    if errors:
        raise ValueError('Before encoding, correct:\n' + '\n'.join(errors))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', required=True)
    parser.add_argument('--plan', required=True)
    parser.add_argument('--check-resources', action='store_true')
    args = parser.parse_args()
    project = Path(args.project).resolve()
    try:
        errors = check(project, json.loads(Path(args.plan).read_text()))
        if args.check_resources:
            sys.path.insert(0, str(project.parent / 'reel-autopilot/scripts'))
            import control as coordinator
            try:
                coordinator._require_production_disk(coordinator.settings(), project)
            except AssertionError as exc:
                errors.append(f'RESOURCES: {exc}')
    except (OSError, ValueError, KeyError, TypeError) as exc:
        errors = [str(exc)]
    print(json.dumps({'status': 'BLOCKED' if errors else 'PREREQUISITES_COMPLETE',
                      'errors': errors, 'releaseApproval': False}, indent=2))
    return 2 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
