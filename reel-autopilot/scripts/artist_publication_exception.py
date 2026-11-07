"""One protected Knopfler publication instruction; never a focus or QA waiver."""
from __future__ import annotations

import hashlib
import json
import stat
from datetime import datetime, timedelta
from pathlib import Path

RUN = '20261006T050241Z'
PROJECT = 'remotion-auto-knopfler-thumb-fingers-20261006T050241Z'
VIDEO_SHA = '59900d890521ffa1ef843f786c5000188165b2071ac048481cf17cd2ed3676dd'
KEYS = {
    'schemaVersion', 'kind', 'authorized', 'actor', 'runId', 'projectPath',
    'artist', 'exactUserInstruction', 'questionContext', 'requestedAt',
    'expiresAt', 'currentArtistFocusSha256', 'immediateRequestPath',
    'immediateRequestSha256', 'topicSha256', 'videoSha256', 'coverSha256',
    'deliverySha256', 'postDraftSha256', 'independentReviewSha256',
    'gatePath', 'gateSha256', 'qualityExceptionUsed',
    'futureArtistFocusChange', 'maximumPublications',
}


def _protected(C, path, root, label, maximum=32768):
    path = Path(path)
    raw = C._owned_request_bytes(path, root, maximum, label)
    info = path.stat()
    assert stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1, label + ' must be private and singly linked'
    return raw


def _timestamp(value):
    assert isinstance(value, str), 'Artist exception timestamp must be text'
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    assert parsed.tzinfo is not None, 'Artist exception timestamp must include timezone'
    return parsed


def validate(C, run, focus, immediate_request):
    """Return True for this exact user-approved immediate exception only.

    An ordinary timer, another run, or an absent marker has no exception.
    Invalid present authority raises and therefore holds publication. No writes,
    locks, focus changes, upload actions, workers or quality exceptions occur.
    """
    marker = run.get('artistPublicationException')
    if run.get('id') != RUN or not marker or not immediate_request:
        return False
    project = C.WORK / PROJECT
    folder = C.ROOT / 'runs' / RUN
    expected = C.ROOT / 'state/artist-publication-exceptions' / (RUN + '.json')
    timing_path = C.ROOT / 'state/immediate-publication-requests' / (RUN + '.json')
    assert isinstance(marker, dict) and set(marker) == {'path', 'sha256'}, 'Malformed one-time artist marker'
    assert marker['path'] == str(expected) and Path(immediate_request) == timing_path, 'One-time artist or timing path differs'
    raw = _protected(C, expected, expected.parent, 'One-time artist approval')
    assert hashlib.sha256(raw).hexdigest() == marker['sha256'], 'One-time artist approval changed'
    approval = json.loads(raw)
    assert isinstance(approval, dict) and set(approval) == KEYS, 'Unsupported one-time artist approval schema'
    assert type(approval['schemaVersion']) is int and approval['schemaVersion'] == 1 and approval['kind'] == 'owner_artist_publication_exception', 'Unsupported one-time artist approval'
    assert approval['authorized'] is True and approval['actor'] == 'user_thread' and approval['exactUserInstruction'] == 'Post it now', 'Exact current user instruction is missing'
    assert approval['runId'] == RUN and approval['projectPath'] == run.get('projectPath') == str(project) and project == project.resolve(), 'One-time artist project differs'
    assert approval['artist'] == 'Mark Knopfler' and approval['videoSha256'] == run.get('videoSha256') == VIDEO_SHA, 'One-time artist or export differs'
    assert run.get('status') == 'READY' and run.get('producerPhaseActive') is not True and not run.get('ownerPublication') and not run.get('publishStartedAt') and not run.get('receipt'), 'One-time artist approval requires an unpublished normal READY run'
    assert approval['qualityExceptionUsed'] is False and approval['futureArtistFocusChange'] is False and type(approval['maximumPublications']) is int and approval['maximumPublications'] == 1, 'One-time approval cannot grant quality exceptions or future focus changes'
    context = approval['questionContext']
    assert isinstance(context, str) and 1 <= len(context) <= 2000, 'One-time question context is missing'
    lowered = context.casefold()
    assert 'knopfler' in lowered and 'beatles' in lowered and any(term in lowered for term in ('one-off', 'one-time', 'just this')), 'Question context must identify the one-time Knopfler exception and Beatles future focus'
    requested, expires, now = _timestamp(approval['requestedAt']), _timestamp(approval['expiresAt']), C.NOW()
    assert requested <= now < expires <= requested + timedelta(hours=2), 'One-time artist approval is stale, future or unbounded'
    assert isinstance(focus, dict) and focus.get('artist') == 'The Beatles', 'Persistent Beatles focus differs'
    focus_path = C.ROOT / 'state/owner-artist-focus.json'
    assert approval['currentArtistFocusSha256'] == focus.get('focusSha256') == C.sha(focus_path), 'Persistent owner focus changed'
    topic_path = project / 'research/autopilot-topic.json'
    assert approval['topicSha256'] == C.sha(topic_path), 'Approved artist topic changed'
    terms = C.read(topic_path).get('artistTerms')
    assert isinstance(terms, list) and 'mark knopfler' in {term.strip().casefold() for term in terms if isinstance(term, str)}, 'Approved topic is not Mark Knopfler'
    artifacts = {
        'videoSha256': project / 'output/reel.mp4',
        'coverSha256': project / 'output/cover.jpg',
        'deliverySha256': project / 'delivery.json',
        'postDraftSha256': project / 'output/post-draft.json',
        'independentReviewSha256': project / 'qa/production-review.json',
    }
    assert all(approval[key] == C.sha(path) for key, path in artifacts.items()), 'Approved artist artifacts changed'
    review = C.read(artifacts['independentReviewSha256'])
    assert review.get('status') == 'PASS' and review.get('videoSha256') == VIDEO_SHA and review.get('unresolvedIssues') == [] and review.get('reviewer') == {'role': 'independent_codex_reviewer', 'runId': RUN + '-independent-review'}, 'Normal independent review is missing or differs'
    gate_path = Path(approval['gatePath'])
    gate_raw = _protected(C, gate_path, folder, 'Current stored normal gate', 8 * 1024**2)
    assert hashlib.sha256(gate_raw).hexdigest() == approval['gateSha256'], 'Stored full gate changed'
    gate = json.loads(gate_raw)
    assert gate.get('status') == 'READY_TO_PUBLISH' and gate.get('videoSha256') == VIDEO_SHA and gate.get('blockedReasons') == [], 'Stored normal gate does not approve this exact export'
    assert gate.get('projectPath') == str(project) and gate.get('authorizationSha256') == C.sha(C.ROOT / 'config/authorization.json'), 'Stored gate project or standing authorization differs'
    assert requested - timedelta(minutes=5) <= _timestamp(gate.get('checkedAt')) <= now + timedelta(seconds=60), 'Stored normal gate is stale or future'
    timing_raw = _protected(C, timing_path, timing_path.parent, 'Exact current immediate request')
    timing_sha = hashlib.sha256(timing_raw).hexdigest()
    assert approval['immediateRequestPath'] == str(timing_path) and approval['immediateRequestSha256'] == timing_sha, 'Approved immediate timing request changed'
    timing = json.loads(timing_raw)
    assert expires <= _timestamp(timing['expiresAt']), 'Artist exception outlives its immediate timing request'
    binding = C._immediate_request(timing_path, run)
    assert binding.get('path') == str(timing_path) and binding.get('sha256') == timing_sha, 'Canonical timing validation identifies another request'
    current_gate = binding.get('currentGate', {})
    assert current_gate.get('status') == 'READY_TO_PUBLISH' and current_gate.get('videoSha256') == VIDEO_SHA and current_gate.get('blockedReasons') == [], 'Current canonical normal release gate held this export'
    return True
