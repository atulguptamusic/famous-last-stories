#!/usr/bin/env python3
"""Fail-closed, read-only release gate. Never uploads or fabricates QA results.

Run with --help. READY_TO_PUBLISH is a local evidence gate, not proof of rights,
reach, monetization, or platform availability. The publisher still performs its
fresh identity, duplicate, proxy, quota, copyright and upload-receipt checks.
"""
from __future__ import annotations

import importlib.util, types
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import statistics
import subprocess
import sys
import tempfile


# Exact colour-grade presets emitted by reel-edit-kit-v4/scripts/compile.py
# (owner edit upgrade, 7 Nov 2026). Keep in sync with that kit's GRADES map.
KIT_V4_GRADES = {'none': 'none', 'fls-warm': 'contrast(1.06) saturate(1.08) sepia(0.06) brightness(1.01)'}

def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def timestamp(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(timezone.utc)


def inspect_media(path):
    """Independent probe + whole-file decode; there is no CLI skip flag."""
    p = subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-show_format',
                        '-of', 'json', str(path)], check=True, capture_output=True,
                       text=True, timeout=90)
    result = json.loads(p.stdout)
    decoded = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-xerror',
                              '-i', str(path), '-map', '0:v:0', '-map', '0:a:0',
                              '-f', 'null', '-'], capture_output=True, text=True,
                             timeout=600)
    result['decodePassed'] = decoded.returncode == 0 and not decoded.stderr.strip()
    result['decodeError'] = decoded.stderr[-2000:]
    return result


def frame_rgb_digest(path, frame=None):
    """Decode one exact frame, without scaling; lossless evidence must match it.

    Comparing decoded pixels avoids depending on PNG encoder settings. A PNG
    hash and a claimed export hash alone cannot prove where an image came from.
    """
    command = ['ffmpeg', '-nostdin', '-v', 'error', '-threads', '1', '-i', str(path)]
    if frame is not None:
        command += ['-vf', f'select=eq(n\\,{frame})']
    command += ['-frames:v', '1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-']
    decoded = subprocess.run(command, check=True, capture_output=True, timeout=90)
    if len(decoded.stdout) != 1080 * 1920 * 3:
        raise ValueError('Pacing evidence must be one full-size 1080x1920 export frame')
    return hashlib.sha256(decoded.stdout).hexdigest()


def frame_rgb_digests(path, frames):
    """Fresh exact export frames, in bounded batches; never cache their pixels."""
    requested = list(frames)
    if any(type(frame) is not int or frame < 0 for frame in requested):
        raise ValueError('Pacing export frames must be nonnegative integers')
    selected = sorted(set(requested))
    frame_bytes = 1080 * 1920 * 3
    result = {}
    # At most 21 output frames (one extra detects surplus) are allowed per
    # batch: less than 128 MiB. An anonymous temporary buffer avoids retaining
    # the entire batch in RAM; hashing holds only one frame at a time.
    for offset in range(0, len(selected), 20):
        batch = selected[offset:offset + 20]
        expression = '+'.join(f'eq(n\\,{frame})' for frame in batch)
        command = ['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-threads', '1',
                   '-i', str(path), '-map', '0:v:0', '-vf', f'select={expression}',
                   '-vsync', '0', '-frames:v', str(len(batch) + 1), '-pix_fmt', 'rgb24',
                   '-threads', '1', '-f', 'rawvideo', '-']
        with tempfile.TemporaryFile() as pixels:
            decoded = subprocess.run(command, check=True, stdout=pixels, stderr=subprocess.PIPE, timeout=90)
            if decoded.stderr.strip() or pixels.tell() != frame_bytes * len(batch):
                raise ValueError('Pacing export batch must contain exactly the requested full-size frames')
            pixels.seek(0)
            for frame in batch:
                result[frame] = hashlib.sha256(pixels.read(frame_bytes)).hexdigest()
    return result


def continuous_source_boundary(left, right, sources):
    """Identify potentially continuous views, not claim a visual-cut detector.

    Source aliases with the same content hash cannot conceal a split. Missing
    crop fields and changed crop fields both remain ambiguous: only actual
    exported-frame evidence can establish a meaningful source cut/reframe.
    """
    same_source = sources[left['sourceKey']]['sha256'] == sources[right['sourceKey']]['sha256']
    source_end = float(left['sourceStart']) + (left['endFrame'] - left['startFrame']) / 30
    return same_source and abs(source_end - float(right['sourceStart'])) <= 1 / 30 + 1e-6


def native_listening_ranges(g, delivery, plan, timeline, audit):
    """Derive supported native passages from the existing evidence schemas.

    A native boolean alone is insufficient. The current source/speech audits
    are sealed by the selected release-review path elsewhere in validate(); this checks
    their source clocks, natural speed, waveform ranges and narration overlap.
    """
    audited = audit.get('nativeWindows', [])
    speech = g.read(delivery['qa']['audio'])
    audio = g.read('qa/audio-plan.json')
    narration = audio.get('speechWindows')
    if not isinstance(audited, list) or not isinstance(narration, list) or \
            audio.get('noNarrationOverNativeWindows') is not True or \
            speech.get('videoSha256') != delivery['sha256'] or \
            (audit.get('videoSha256') is not None and audit['videoSha256'] != delivery['sha256']) or \
            (audio.get('videoSha256') is not None and audio['videoSha256'] != delivery['sha256']):
        return []
    narration_ranges = []
    for window in narration:
        if not isinstance(window, list) or len(window) != 2 or \
                not all(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
                        for value in window) or not 0 <= window[0] < window[1] <= delivery['durationSeconds'] + .04:
            return []
        narration_ranges.append(window)
    checks = speech.get('nativeWaveformChecks', [])
    result = []
    for native in plan.get('native', []):
        start_seconds = float(native['start']); duration = float(native['duration'])
        end_seconds = start_seconds + duration
        start = round(start_seconds * 30); end = round(end_seconds * 30)
        if abs(start / 30 - start_seconds) > 1e-6 or abs(end / 30 - end_seconds) > 1e-6 or \
                not native.get('label') or any(max(start_seconds, left) < min(end_seconds, right)
                                               for left, right in narration_ranges):
            continue
        covered = [shot for shot in timeline if shot['endFrame'] > start and shot['startFrame'] < end]
        exact_visual_clock = bool(covered) and covered[0]['startFrame'] == start and covered[-1]['endFrame'] == end and \
            all(shot.get('native') is True and shot['sourceKey'] == native['sourceKey'] and
                abs(float(shot['sourceStart']) - (float(native['sourceStart']) + shot['startFrame'] / 30 - start_seconds)) <= 1 / 30 + 1e-6
                for shot in covered)
        if any(shot.get('native') is True for shot in covered):
            g.require(exact_visual_clock, 'NATIVE_VISUAL_CLOCK',
                      f'Native passage {native["label"]} does not preserve its mapped visual source clock')
        if not exact_visual_clock:
            continue
        ids = [shot['id'] for shot in covered]
        matches = [record for record in audited if record.get('label') == native['label'] and
                   abs(float(record.get('duration', -1)) - duration) <= 1 / 30 + 1e-6]
        supported = False
        for record in matches:
            natural = (record.get('speed') == 1 and record.get('matchingVideoClock') is True and
                       record.get('continuousWithinSelectedWindow') is True) or \
                      (record.get('naturalSpeed') == 1 and record.get('originalOrderPreserved') is True)
            recorded_ids = record.get('shotIds', record.get('shots'))
            exact_ids = recorded_ids == ids
            exact_clocks = record.get('sourceKey') == native['sourceKey'] and \
                abs(float(record.get('start', -1)) - start_seconds) <= 1 / 30 + 1e-6 and \
                abs(float(record.get('sourceStart', -1)) - float(native['sourceStart'])) <= 1 / 30 + 1e-6
            if natural and (exact_ids or exact_clocks):
                supported = True
                break
        if not supported:
            continue
        for check in checks:
            output_range = check.get('outputRangeSeconds')
            source_range = check.get('sourceRangeSeconds')
            output_start = output_range[0] if output_range else check.get('outputStart', -1)
            source_start = source_range[0] if source_range else check.get('sourceStart', -1)
            output_duration = output_range[1] - output_range[0] if output_range else check.get('duration', -1)
            source_duration = source_range[1] - source_range[0] if source_range else check.get('duration', -1)
            if check.get('sourceKey') == native['sourceKey'] and check.get('synchronizedToArchivalSource') is True and \
                    math.isfinite(float(check.get('correlation', 0))) and float(check.get('correlation', 0)) >= .95 and \
                    abs(float(output_start) - start_seconds) <= 1 / 30 + 1e-6 and \
                    abs(float(source_start) - float(native['sourceStart'])) <= 1 / 30 + 1e-6 and \
                    abs(float(output_duration) - duration) <= 1 / 30 + 1e-6 and \
                    abs(float(source_duration) - duration) <= 1 / 30 + 1e-6:
                result.append((start, end))
                break
    return result


def pacing_check(g, delivery, plan, timeline, audit, sources):
    """Conservatively merge nominal splits; preserve reviewed native listening.

    Pixels establish that evidence belongs to this export. They cannot establish
    that a cut is editorially meaningful; the selected artifact inspector must view it.
    """
    pacing = audit.get('shotPacing', {})
    if not isinstance(pacing, dict):
        raise ValueError('shotPacing must be an object')
    records = pacing.get('boundaries', [])
    merges = pacing.get('sameViewMerges', [])
    if not isinstance(records, list) or not isinstance(merges, list):
        raise ValueError('Pacing boundaries must be an array')
    if records or merges:
        g.require(pacing.get('videoSha256') == delivery['sha256'], 'SHOT_PACING_EVIDENCE',
                  'Pacing evidence is not bound to the current export')
    pairs = {(left['id'], right['id']): (left, right) for left, right in zip(timeline, timeline[1:])}
    cuts = set()
    same_views = set()
    seen = set()
    pixels = {}
    export_frames = set()
    for record in records + merges:
        pair = (record['beforeShotId'], record['afterShotId'])
        if pair in pairs:
            boundary = pairs[pair][1]['startFrame']
            export_frames.update((boundary - 1, boundary))
    for record, merge in [(record, False) for record in records] + [(record, True) for record in merges]:
        pair = (record['beforeShotId'], record['afterShotId'])
        valid = g.require(pair in pairs and pair not in seen, 'SHOT_PACING_EVIDENCE',
                          'Pacing boundary is absent or duplicated')
        seen.add(pair)
        if not valid:
            continue
        left, right = pairs[pair]; boundary = right['startFrame']
        valid &= g.require(record.get('boundaryFrame') == boundary and
                           record.get('kind') in (('same_view',) if merge else ('source_cut', 'motivated_reframe')) and
                           bool(record.get('reason')) and bool(record.get('observations')),
                           'SHOT_PACING_EVIDENCE', f'Boundary {pair} lacks a specific actual-view observation')
        if merge:
            valid &= g.require(sources[left['sourceKey']]['sha256'] == sources[right['sourceKey']]['sha256'],
                               'SHOT_PACING_EVIDENCE', 'Same-view merge must retain the original source identity')
        for key, expected in [('before', boundary - 1), ('after', boundary)]:
            frame = record[key]
            valid &= g.require(type(frame.get('frame')) is int and frame['frame'] == expected,
                               'SHOT_PACING_EVIDENCE', f'Wrong {key} export frame for {pair}')
            image = g.bound(frame['file'], frame['sha256'], 'SHOT_PACING_FRAME_HASH')
            valid &= g.require(image.suffix.lower() == '.png', 'SHOT_PACING_EVIDENCE',
                               'Use lossless PNG evidence, not a contact sheet or JPEG')
            if valid:
                if not pixels:
                    pixels = frame_rgb_digests(g.path(delivery['video']), export_frames)
                valid &= g.require(frame_rgb_digest(image) == pixels[expected], 'SHOT_PACING_FRAME_EXPORT',
                                   f'{key} image is not exact current-export frame {expected}')
        if valid and not merge:
            valid &= g.require(pixels[boundary - 1] != pixels[boundary], 'SHOT_PACING_EVIDENCE',
                               'Identical exported frames cannot demonstrate a visual cut')
        if valid and pacing.get('videoSha256') == delivery['sha256']:
            (same_views if merge else cuts).add(pair)

    groups = []
    for shot in timeline:
        # A discontinuous source-time edit can retain the same actual view.
        # Evidence-backed merges only tighten pacing; they never create a cut.
        if groups and (continuous_source_boundary(groups[-1][-1], shot, sources) or
                       (groups[-1][-1]['id'], shot['id']) in same_views) and \
                (groups[-1][-1]['id'], shot['id']) not in cuts:
            groups[-1].append(shot)
        else:
            groups.append([shot])

    listening = native_listening_ranges(g, delivery, plan, timeline, audit)
    accounting = audit.get('actualShotAccounting', {})
    valid_accounting = g.require(isinstance(accounting, dict), 'SHOT_PACING_EVIDENCE',
                                 'actualShotAccounting must be an object')
    non_waiver_key = 'ordinaryNativeSpeechNotListeningWaiver'
    declarations = [item[non_waiver_key] for item in (audit, accounting)
                    if isinstance(item, dict) and non_waiver_key in item]
    valid_non_waiver = g.require(all(type(value) is bool for value in declarations),
                                'SHOT_PACING_EVIDENCE', non_waiver_key + ' must be a boolean')
    valid_non_waiver &= g.require(not declarations or all(value is declarations[0] for value in declarations),
                                 'SHOT_PACING_EVIDENCE', non_waiver_key + ' declarations conflict')
    non_waiver = declarations[0] if declarations else False
    if not valid_accounting or not valid_non_waiver:
        non_waiver = None
    # Verified source/audio clocks do not override an audited decision to count
    # ordinary native speech under the ordinary cap. Invalid declarations also
    # grant no exception; the verification above must still run in every case.
    ordinary_exclusions = listening if non_waiver is False else []
    lengths = [(group[-1]['endFrame'] - group[0]['startFrame']) / 30 for group in groups]
    ordinary_groups = [group for group in groups if not any(
        start <= group[0]['startFrame'] and group[-1]['endFrame'] <= end for start, end in ordinary_exclusions)]
    ordinary = [(group[-1]['endFrame'] - group[0]['startFrame']) / 30 for group in ordinary_groups]
    maximum_ordinary = max(ordinary, default=0)
    g.require(lengths[0] <= 1.5 and statistics.median(lengths) <= 2.2 and maximum_ordinary <= 2.8,
              'SHOT_PACING', 'Opening/median/ordinary actual view exceeds approved limits; '
              f'conservative durations={lengths}, maximum ordinary={maximum_ordinary:.3f}s')
    style = g.read(delivery['qa']['style'])
    expected_metrics = {'openingShotSeconds': lengths[0], 'medianShotSeconds': statistics.median(lengths),
                        'maximumShotSeconds': max(lengths), 'maximumOrdinaryShotSeconds': maximum_ordinary}
    nominal = [(shot['endFrame'] - shot['startFrame']) / 30 for shot in timeline]
    legacy_metrics = {'openingShotSeconds': nominal[0], 'medianShotSeconds': statistics.median(nominal),
                      'maximumShotSeconds': max(nominal)}
    # Older QA called timeline-segment durations "shots". Preserve an existing
    # independently reviewed native passage when that is the entire difference;
    # never let this compatibility path conceal an ordinary continuous hold.
    legacy_allowed = 'shotPacing' not in audit and bool(ordinary_exclusions) and \
        all(len(group) == 1 for group in ordinary_groups)
    legacy = []
    for key, expected in expected_metrics.items():
        if key in style:
            value = float(style[key]); matches = math.isfinite(value) and abs(value - expected) <= 1 / 30 + 1e-6
            if not matches and legacy_allowed and key in legacy_metrics and \
                    math.isfinite(value) and abs(value - legacy_metrics[key]) <= 1 / 30 + 1e-6:
                legacy.append(key)
                continue
            g.require(matches,
                      'SHOT_PACING_METRICS', f'{key} counts nominal segments instead of actual views')
    return {'visualShots': len(groups), **expected_metrics, 'verifiedNativeListeningWindows': listening,
            'legacyNativeSegmentMetrics': legacy,
            'actualViewGroups': [{'shotIds': [shot['id'] for shot in group],
                                  'startFrame': group[0]['startFrame'], 'endFrame': group[-1]['endFrame'],
                                  'durationSeconds': length}
                                 for group, length in zip(groups, lengths)]}


class Gate:
    def __init__(self, project, workspace):
        self.project = Path(project).resolve()
        self.workspace = Path(workspace).resolve()
        self.errors = []
        self.evidence = {}

    def require(self, condition, code, detail):
        if not condition:
            self.errors.append({'code': code, 'detail': detail})
        return bool(condition)

    def path(self, value, outside_project=False):
        if not isinstance(value, str) or not value:
            raise ValueError('Empty artifact path')
        p = Path(value)
        p = (self.project / p).resolve() if not p.is_absolute() else p.resolve()
        root = self.workspace if outside_project else self.project
        if not p.is_relative_to(root):
            raise ValueError(f'Artifact escapes permitted root: {value}')
        if not p.is_file():
            raise ValueError(f'Missing artifact: {value}')
        return p

    def read(self, value, outside_project=False):
        p = self.path(value, outside_project)
        result = json.loads(p.read_text())
        self.evidence[str(p)] = digest(p)
        return result

    def bound(self, value, claimed, code, outside_project=False):
        p = self.path(value, outside_project)
        actual = digest(p)
        self.evidence[str(p)] = actual
        self.require(isinstance(claimed, str) and actual == claimed, code, str(p))
        return p

    def section(self, name, fn):
        try:
            fn()
        except (ValueError, TypeError, KeyError, IndexError, OSError,
                ZeroDivisionError, StopIteration, OverflowError, subprocess.SubprocessError) as e:
            self.require(False, name, str(e))


PRODUCER_OBJECTIVE_INSTRUCTION = 'bro remove these long independent review we have to post 5-6 daily'


def validate(project, authorization, workspace=None, media_inspector=inspect_media, *, review_mode='independent'):
    """Read-only gate; an alternate review mode requires explicit owner scope.

    The default remains the independent-review contract, including for the
    existing exact-cut owner exceptions. The producer-objective path records
    that no independent review took place; it never writes a review artifact.
    """
    project = Path(project).resolve()
    workspace = Path(workspace).resolve() if workspace else project.parent
    g = Gate(project, workspace)
    state = {}

    def auth_check():
        a = json.loads(Path(authorization).read_text())
        for key in ('authorized', 'autonomousCreation', 'autonomousReview', 'autonomousPublishing'):
            g.require(a.get(key) is True, 'AUTHORIZATION', key)
        g.require(set(a.get('platforms', [])) == {'facebook', 'youtube'}, 'AUTHORIZATION', 'platforms')
        g.require(a.get('requiredUploadCountry') == 'US' and a.get('directFallbackAllowed') is False,
                  'AUTHORIZATION', 'US-only route without direct fallback')
        g.require(a.get('facebookSchedulingAllowed') is False and a.get('publicationMode') == 'immediate_at_vps_slot',
                  'AUTHORIZATION', 'Immediate publication only, no Facebook scheduled posts')
        g.require(isinstance(a.get('maximumDailyReels'), int) and 1 <= a['maximumDailyReels'] <= 8,
                  'AUTHORIZATION', 'daily ceiling must be 1–8')
        g.require(bool(a.get('userInstruction')), 'AUTHORIZATION', 'original user instruction absent')
        state['authorizationSha256'] = digest(authorization)
        g.require(review_mode in ('independent', 'producer_objective'), 'REVIEW_POLICY', 'Unknown release review mode')
        if review_mode == 'producer_objective':
            policy = a.get('reviewPolicy')
            if not g.require(isinstance(policy, dict), 'REVIEW_POLICY', 'Explicit owner review policy absent'):
                return
            g.require(policy.get('mode') == 'producer_objective' and
                      policy.get('independentReviewEnabled') is False,
                      'REVIEW_POLICY', 'Owner policy does not authorize producer-objective release')
            g.require(a.get('authorizedBy') == OWNER_THREAD and policy.get('authorizedBy') == OWNER_THREAD and
                      policy.get('exactUserInstruction') == PRODUCER_OBJECTIVE_INSTRUCTION,
                      'REVIEW_POLICY', 'Review policy is not bound to the existing owner instruction')
            g.require(type(a.get('targetDailyReels')) is int and a['targetDailyReels'] == 6 and
                      type(a.get('maximumDailyReels')) is int and a['maximumDailyReels'] == 6,
                      'REVIEW_POLICY', 'Owner-authorized target and daily ceiling must both be six')
            if not g.require(isinstance(policy.get('effectiveAt'), str) and bool(policy['effectiveAt'].strip()),
                             'REVIEW_POLICY', 'Review policy authorization time absent'):
                return
            try:
                effective = datetime.fromisoformat(policy['effectiveAt'].replace('Z', '+00:00'))
            except ValueError:
                g.require(False, 'REVIEW_POLICY', 'Malformed review policy authorization time')
                return
            g.require(effective.tzinfo is not None and effective.utcoffset().total_seconds() == 0 and
                      (datetime.now(timezone.utc) - effective).total_seconds() >= -60,
                      'REVIEW_POLICY', 'Review policy needs a nonfuture UTC authorization time')

    def delivery_check():
        d = g.read('delivery.json')
        state['delivery'] = d
        g.require(d.get('status') in ('READY_FOR_REVIEW', 'READY_TO_PUBLISH'), 'DELIVERY_STATE', 'Not a finished unpublished reel')
        g.require(d.get('published') is False and not d.get('facebookUrl') and not d.get('youtubeUrl'),
                  'ALREADY_PUBLISHED', 'Existing platform URL or published state')
        video = g.bound(d['video'], d['sha256'], 'VIDEO_HASH')
        g.require(video.stat().st_size == d.get('bytes'), 'VIDEO_SIZE', 'Export bytes changed')
        state['video'] = video
        duration_approval = None
        if float(d['durationSeconds']) < 24:
            spec = importlib.util.spec_from_file_location('fls_exact_owner_duration_105131', workspace / 'reel-autopilot/production/owner_duration_105131.py')
            duration_helper = importlib.util.module_from_spec(spec); spec.loader.exec_module(duration_helper)
            duration_approval = duration_helper.approved(project, workspace, d)
            if duration_approval:
                g.evidence[duration_approval['path']] = duration_approval['sha256']
        g.require(24 <= float(d['durationSeconds']) <= 45 or bool(duration_approval), 'DURATION', 'Current compact-story contract is 24–45 seconds unless this exact cut has owner approval')
        g.require((d.get('width'), d.get('height'), d.get('fps')) == (1080, 1920, 30), 'FORMAT', 'Expected 1080×1920 at 30fps')
        g.require(bool(d.get('compositionId')) and bool(d.get('title')), 'DELIVERY_METADATA', 'Missing title/composition')
        attempts = list((project / 'publish').glob('*upload-attempt.json')) + list((project / 'publish').glob('*upload-receipt.json'))
        g.require(not attempts, 'RECONCILE_EXISTING_UPLOAD', 'Existing upload attempt/receipt; reconcile, never upload again')
        for root in workspace.iterdir():
            if not root.is_dir() or root.resolve() == project:
                continue
            for other_path in (root / 'delivery.json', root / 'output/delivery.json'):
                if not other_path.is_file():
                    continue
                try:
                    other = json.loads(other_path.read_text())
                except (OSError, json.JSONDecodeError):
                    continue
                if other.get('sha256') == d['sha256']:
                    # Also prevent publishing another pending project under a second name.
                    g.require(False, 'DUPLICATE_VIDEO', str(other_path))

    def technical_check():
        d = state['delivery']; v = g.read(d['qa']['technical'])
        g.require(v.get('status') == 'PASS' and v.get('sha256') == d['sha256'], 'TECHNICAL_QA', 'Missing/stale export PASS')
        for key in ('fullDecode', 'sourceInputsUnchanged', 'audioPacketIdentity'):
            g.require(v.get(key) is True, 'TECHNICAL_QA', key)
        g.require(v.get('blackIntervals') == [] and v.get('silentIntervals') == [], 'AV_GAPS', 'Unexpected black/silent interval')
        g.require(-19 <= float(v['audioLUFS']) <= -12 and float(v['truePeakDbTP']) <= -1,
                  'LOUDNESS', 'Outside -19 to -12 LUFS or peak above -1 dBTP')
        m = media_inspector(state['video'])
        vs = next(x for x in m['streams'] if x['codec_type'] == 'video')
        au = next(x for x in m['streams'] if x['codec_type'] == 'audio')
        numerator, denominator = vs['avg_frame_rate'].split('/')
        g.require(vs['codec_name'] == 'h264' and au['codec_name'] == 'aac', 'ENCODING', 'Expected H264/AAC')
        g.require((vs['width'], vs['height']) == (1080, 1920) and abs(float(numerator) / float(denominator) - 30) < .001,
                  'PROBED_FORMAT', 'Actual media disagrees with contract')
        g.require(abs(float(m['format']['duration']) - d['durationSeconds']) <= .08, 'PROBED_DURATION', 'Actual media duration mismatch')
        g.require(m['decodePassed'] is True, 'INDEPENDENT_DECODE', m.get('decodeError', 'Decode failed'))
        b = g.read(d['qa']['browser'])
        g.require(b.get('status') == 'PASS' and b.get('videoSha256') == d['sha256'], 'BROWSER_QA', 'Missing/stale playback')
        g.require(b['silentOpening']['muted'] is True and b['silentOpening']['time'] >= 3 and b['silentOpening']['error'] is None,
                  'MUTED_OPENING', 'First 3 seconds not exercised muted')
        g.require(b['completed']['ended'] is True and b['completed']['muted'] is False and b['completed']['error'] is None,
                  'FULL_PLAYBACK', 'Full audio-enabled playback did not finish')
        g.require(abs(b['completed']['time'] - d['durationSeconds']) < .1, 'FULL_PLAYBACK', 'Playback stopped early')

    def source_check():
        d = state['delivery']; sources = g.read(d['sources'])['sources']
        by_key = {}
        for source in sources:
            g.require(source['key'] not in by_key, 'SOURCE_KEY', 'Duplicate source key')
            by_key[source['key']] = source
            # Retained original footage can be reused read-only from another
            # project under this workspace. Still hash it; never trust a name.
            g.bound(source['file'], source['sha256'], 'SOURCE_HASH', outside_project=True)
            g.require(source.get('url', '').startswith(('https://', 'http://')) and bool(source.get('description')),
                      'SOURCE_PROVENANCE', 'Source URL/description absent')
        p = g.read('research/final-edit-plan.json'); raw_timeline = g.read('src/timeline.json')
        # Kit V3 stores the compiled runtime envelope here. Legacy projects
        # retain their shot-list format. Normalize only this exact envelope;
        # every shot/source/pacing check below still runs on the actual list.
        if isinstance(raw_timeline, dict):
            # Owner edit upgrade 7 Nov 2026: reel-edit-kit-v4 compile.py adds a
            # top-level footage-only colour "grade". Accept it only as the exact
            # CSS filter of a known kit preset matching the plan's named grade.
            envelope_keys = {'fps', 'durationFrames', 'audio', 'shots'}
            if 'grade' in raw_timeline:
                envelope_keys = envelope_keys | {'grade'}
                plan_grade = p.get('grade', 'none')
                g.require(plan_grade in KIT_V4_GRADES and raw_timeline['grade'] == KIT_V4_GRADES[plan_grade],
                          'TIMELINE_PLAN', 'Compiled grade is not the exact kit preset named by the plan')
            g.require(set(raw_timeline) == envelope_keys and
                      raw_timeline.get('fps') == p.get('fps') == 30 and
                      raw_timeline.get('durationFrames') == p.get('durationFrames'),
                      'TIMELINE_PLAN', 'Invalid compiled timeline envelope')
            runtime_edit = g.read('src/edit.json')
            g.require(raw_timeline == runtime_edit, 'TIMELINE_PLAN',
                      'Compiled timeline differs from the rendered runtime edit')
            t = raw_timeline.get('shots', [])
            plan_shots = p['shots']
            # The compiler adds only the owned prepared clip path. Compare
            # every other source clock, framing, action and claim field exactly.
            comparison = t if t == plan_shots else [
                {key: value for key, value in shot.items() if key != 'src'}
                for shot in t]
        else:
            t = raw_timeline
            comparison = t
        s = g.read(d['qa']['source'])
        state['plan'] = p; state['timeline'] = t
        g.require(s.get('status') == 'PASS' and s.get('sourceHashesVerified') is True, 'SOURCE_AUDIT', 'Source audit incomplete')
        g.bound('src/timeline.json', s['timelineSha256'], 'TIMELINE_HASH')
        g.bound('research/final-edit-plan.json', s['planSha256'], 'PLAN_HASH')
        g.require(comparison == p['shots'], 'TIMELINE_PLAN', 'Timeline differs from source map')
        cursor = 0; lengths = []; moving_frames = 0
        for shot in t:
            start, end = shot['startFrame'], shot['endFrame']
            g.require(isinstance(start, int) and isinstance(end, int) and start == cursor and end > start,
                      'TIMELINE_COVERAGE', f'Gap/overlap/invalid frame at shot {shot.get("id")}')
            cursor = end; lengths.append((end - start) / 30)
            source = by_key[shot['sourceKey']]
            g.require(shot['sourceFile'] == source['file'] and shot['sourceUrl'] == source['url'], 'SHOT_SOURCE', str(shot['id']))
            g.require(float(shot['sourceStart']) >= 0 and bool(shot['reason'] if 'reason' in shot else shot.get('inspectionNote')) and bool(shot['claim']), 'SHOT_MATCH', str(shot['id']))
            g.path('public/' + shot['src'])
            still = str(shot.get('kind', '')).lower() in {'still', 'photo', 'image', 'document'} or Path(source['file']).suffix.lower() in {'.jpg', '.jpeg', '.png', '.webp', '.gif', '.avif', '.tif', '.tiff'}
            g.require(not still or shot.get('movingFootage') is False, 'STILL_CLASSIFICATION',
                      f'Shot {shot["id"]}: moving/panning a source image does not count as real moving footage')
            if shot.get('movingFootage') is True:
                moving_frames += end - start
        g.require(cursor == p['durationFrames'] and abs(cursor / 30 - d['durationSeconds']) < .02,
                  'TIMELINE_COVERAGE', 'Timeline end does not equal export duration')
        g.require(moving_frames / cursor >= .9, 'REAL_FOOTAGE', 'Less than 90% source-tracked moving footage')
        state['shotPacing'] = pacing_check(g, d, p, t, s, by_key)
        g.require(bool(s.get('clauses')) and s.get('exactSubjectCoverage') == 1, 'CLAIM_COVERAGE', 'Unmapped narration')
        for c in s['clauses']:
            g.require(bool(c.get('text')) and bool(c.get('support')) and bool(c.get('shots')) and
                      all(any(x['id'] == sid for x in t) for sid in c['shots']), 'CLAIM_MAP', 'Missing clause evidence')
        g.require(s.get('narrationCreatedAfterMap') is True, 'SOURCE_BEFORE_NARRATION', 'Narration preceded source map')
        provenance = g.read('qa/production-provenance.json')
        locked = provenance['lockedMap']
        g.bound(locked['file'], locked['sha256'], 'LOCKED_MAP_HASH')
        if s.get('mapRevision'):
            revision_record = s['mapRevision']
            g.bound(revision_record['file'], revision_record['sha256'], 'MAP_REVISION_HASH')
            revision = g.read(revision_record['file'])
            original_map = g.read(locked['file'])
            g.require(revision.get('originalSealedMapPreserved') is True and
                      revision.get('narrationChanged') is False and revision.get('newNarrationCreated') is False,
                      'MAP_REVISION_SCOPE', 'Visual repair must preserve the pre-narration map and speech')
            g.require(bool(revision.get('clauseVisualRevisions')) and all(
                any(c['text'] == r['text'] and c['shotIds'] == r['shotIds']
                    for c in original_map['clauses']) for r in revision['clauseVisualRevisions']),
                'MAP_REVISION_SCOPE', 'Visual repair introduced a new narration claim')
            g.bound('public/audio/final-mix.m4a', revision['approvedAudioMixSha256'], 'MAP_REVISION_AUDIO')
        locked_time = timestamp(locked['lockedAt'])
        g.require(bool(provenance.get('narrationArtifacts')), 'NARRATION_PROVENANCE', 'Missing narration file records')
        for narration in provenance['narrationArtifacts']:
            f = g.bound(narration['file'], narration['sha256'], 'NARRATION_HASH')
            g.require(timestamp(narration['createdAt']) >= locked_time and
                      datetime.fromtimestamp(f.stat().st_mtime, timezone.utc) >= locked_time,
                      'SOURCE_BEFORE_NARRATION', 'Narration artifact predates locked map')
        native = p.get('native', [])
        g.require(bool(native) and min(x['start'] for x in native) <= 7, 'EARLY_EVIDENCE', 'No original voice/performance by 7 seconds')
        for window in native:
            g.require(window['sourceKey'] in by_key and window['duration'] > 0 and
                      0 <= window['start'] < window['start'] + window['duration'] <= d['durationSeconds'] + .04,
                      'NATIVE_WINDOW', 'Invalid original audio window')

    def captions_audio_check():
        d = state['delivery']; style = g.read(d['qa']['style'])
        g.require(style.get('status') in ('PASS', 'PASS_WITH_USER_APPROVED_CAPTION_EXCEPTION'), 'STYLE_QA', 'Style not passed')
        for key, value in {'captionOnlyText': True, 'endScreen': False, 'decorativeTextLayers': 0, 'graphicCards': 0,
                           'contactSheetReviewed': True, 'sourceMapBeforeNarration': True,
                           'artistMusicFromOpening': True, 'artistMusicUnderNarration': True,
                           'nativeAudioSynchronized': True}.items():
            g.require(style.get(key) == value, 'STYLE_CONTRACT', key)
        # Existing user-approved compact gold captions are an explicit exception.
        if style.get('kineticTypography'):
            g.require('gold' in style.get('exception', '').lower() and 'user-approved' in style.get('exception', '').lower(),
                      'CAPTION_EXCEPTION', 'Only the approved compact gold voice-synced animation may bypass default')
        layout = g.read(d['qa']['captionFit'])
        g.require(layout.get('status') == 'PASS', 'CAPTION_LAYOUT', 'Missing fit check')
        g.bound('src/caption-pages.json', layout['captionPagesSha256'], 'CAPTION_HASH')
        g.require(bool(layout.get('pages')), 'CAPTION_LAYOUT', 'No measured caption pages')
        for page in layout['pages']:
            g.require(1 <= page['lineCount'] <= 2 and len(page['widths']) == page['lineCount'] and
                      all(0 < w <= 930 for w in page['widths']) and
                      0 <= page['startMs'] < page['endMs'] <= d['durationSeconds'] * 1000 + 80,
                      'CAPTION_LAYOUT', page.get('text', 'Invalid caption'))
        if review_mode == 'producer_objective':
            g.require(layout.get('videoSha256') == d['sha256'], 'CAPTION_EXPORT_BINDING',
                      'Full animated caption bounds must belong to the current export')
            g.require(layout.get('animatedInkIncludesStrokeAndShadow') is True and
                      isinstance(layout.get('measurement'), str) and bool(layout['measurement'].strip()),
                      'CAPTION_ANIMATED_INK', 'Caption measurement must include animated stroke and shadow extents')
            for page in layout['pages']:
                bounds = page.get('animatedInkBounds')
                finite = isinstance(bounds, dict) and all(
                    isinstance(bounds.get(key), (int, float)) and not isinstance(bounds.get(key), bool) and
                    math.isfinite(bounds[key]) for key in ('left', 'right', 'top', 'bottom'))
                safe = finite and 0 <= bounds['left'] < bounds['right'] <= 1000 and \
                    0 <= bounds['top'] < bounds['bottom'] <= 1620
                g.require(safe and type(page.get('sampledRenderedFrames')) is int and
                          page['sampledRenderedFrames'] > 0,
                          'CAPTION_ANIMATED_INK', page.get('text', 'Missing measured animated caption bounds'))
        speech = g.read(d['qa']['audio'])
        g.require(speech.get('status') == 'PASS', 'SPEECH_QA', 'Speech check missing')
        g.bound('public/audio/final-mix.m4a', speech['audioSha256'], 'AUDIO_HASH')
        g.require(float(speech.get('spokenWordsMatched', 0)) >= .94, 'SPEECH_MATCH', 'Spoken-word match below .94')
        if speech['spokenWordsMatched'] < 1:
            g.require(bool(speech.get('observedASRDifference')), 'ASR_DIFFERENCE', 'Unexplained transcription mismatch')
        native_checks = speech.get('nativeWaveformChecks', [])
        g.require(len(native_checks) == len(state['plan']['native']), 'NATIVE_SYNC', 'Not all source windows checked')
        for x in native_checks:
            g.require(x.get('synchronizedToArchivalSource') is True and float(x.get('correlation', 0)) >= .95,
                      'NATIVE_SYNC', x.get('label', 'Mismatch'))
        audio = g.read('qa/audio-plan.json')
        g.require(audio.get('musicFromOpening') is True and audio.get('musicUnderNarration') is True and
                  audio.get('noNarrationOverNativeWindows') is True, 'AUDIO_PLAN', 'Artist/music/native-window mix missing')
        g.require(bool(d.get('audio', {}).get('artistMusic')), 'ARTIST_MUSIC', 'No recognizable artist recording identified')

    def editorial_review_check():
        d = state['delivery']; visual = g.read(d['qa']['visual'])
        g.require(visual.get('status') == 'PASS' and visual.get('videoSha256') == d['sha256'], 'VISUAL_QA', 'Missing/stale visual review')
        if review_mode == 'producer_objective':
            if not g.require(isinstance(visual.get('reviewedAt'), str) and bool(visual['reviewedAt'].strip()),
                             'PRODUCER_VISUAL_AGE', 'Producer visual inspection time absent'):
                return
            try:
                inspected = datetime.fromisoformat(visual['reviewedAt'].replace('Z', '+00:00'))
            except ValueError:
                g.require(False, 'PRODUCER_VISUAL_AGE', 'Malformed producer visual inspection time')
                return
            if not g.require(inspected.tzinfo is not None and inspected.utcoffset().total_seconds() == 0,
                             'PRODUCER_VISUAL_AGE', 'Producer visual inspection time must be UTC'):
                return
            age = (datetime.now(timezone.utc) - inspected).total_seconds()
            g.require(-60 <= age <= 7 * 86400, 'PRODUCER_VISUAL_AGE', 'Future/stale producer visual inspection')
            g.require(visual.get('unresolvedIssues', []) == [], 'PRODUCER_VISUAL_ISSUES',
                      'Producer visual inspection has unresolved issues')
            artifacts = visual['artifactReviews']
            if not g.require(isinstance(artifacts, list), 'PRODUCER_VISUAL_ARTIFACTS',
                             'Actual producer image inspection records absent'):
                return
            roles = set()
            for artifact in artifacts:
                if not g.require(isinstance(artifact, dict), 'PRODUCER_VISUAL_ARTIFACTS',
                                 'Producer inspection record must be an object'):
                    continue
                roles.add(artifact['role'])
                image = g.bound(artifact['file'], artifact['sha256'], 'PRODUCER_VISUAL_ARTIFACT_HASH')
                with image.open('rb') as f:
                    signature = f.read(12)
                g.require(signature.startswith(b'\xff\xd8\xff') or signature.startswith(b'\x89PNG\r\n\x1a\n') or
                          (signature.startswith(b'RIFF') and signature[8:12] == b'WEBP'),
                          'PRODUCER_VISUAL_IMAGE', 'Inspected producer artifact is not a JPEG/PNG/WebP image')
                g.require(artifact.get('videoSha256') == d['sha256'] and artifact.get('actuallyOpened') is True and
                          isinstance(artifact.get('tool'), str) and bool(artifact['tool'].strip()) and
                          isinstance(artifact.get('observations'), str) and bool(artifact['observations'].strip()),
                          'PRODUCER_VISUAL_OBSERVATIONS', artifact['role'])
            g.require({'contact_sheet', 'opening', 'middle', 'ending', 'cover'} <= roles,
                      'PRODUCER_VISUAL_ARTIFACTS', 'Required producer-inspected image role missing')
            g.require(any(isinstance(a, dict) and a['role'] == 'contact_sheet' and
                          g.path(a['file']) == g.path(visual['contactSheet']) for a in artifacts), 'PRODUCER_CONTACT_SHEET',
                      'Producer did not inspect the final contact sheet')
            cover = g.read('qa/cover-selection.json')
            g.require(cover.get('visuallyReviewed') is True and bool(cover.get('reason')) and
                      0 <= cover['frameSeconds'] < d['durationSeconds'] and cover['frameSeconds'] == d['coverFrameSeconds'],
                      'COVER_SELECTION', 'Missing deliberate natural cover selection')
            cover_path = g.bound(d['cover'], cover['sha256'], 'COVER_HASH')
            g.require(any(isinstance(a, dict) and a['role'] == 'cover' and g.path(a['file']) == cover_path for a in artifacts),
                      'PRODUCER_COVER_REVIEW', 'Producer-inspected cover differs from selected cover')
            for key, relative in {'sourceAudit': d['qa']['source'], 'speechAudit': d['qa']['audio'],
                                  'captionLayout': d['qa']['captionFit'], 'postDraft': d['draftMetadata']}.items():
                g.bound(relative, visual['evidenceHashes'][key], 'PRODUCER_EVIDENCE_CHANGED')
            return
        review = g.read('qa/production-review.json')
        g.require(review.get('schemaVersion') == 1 and review.get('status') == 'PASS' and review.get('videoSha256') == d['sha256'],
                  'INDEPENDENT_REVIEW', 'Independent review missing, stale or blocked')
        g.require(review['reviewer'].get('role') == 'independent_codex_reviewer' and bool(review['reviewer'].get('runId')),
                  'INDEPENDENT_REVIEW', 'Reviewer identity missing')
        age = (datetime.now(timezone.utc) - timestamp(review['reviewedAt'])).total_seconds()
        g.require(-60 <= age <= 7 * 86400, 'REVIEW_AGE', 'Future/stale review')
        g.require(review.get('unresolvedIssues') == [] and bool(review.get('summary')), 'REVIEW_ISSUES', 'Review has unresolved issues')
        for key in ('claimsReviewed', 'sourceMapReviewed', 'captionsReviewed', 'audioEvidenceReviewed', 'metadataReviewed'):
            g.require(review.get(key) is True, 'REVIEW_SCOPE', key)
        roles = set()
        for artifact in review['artifactReviews']:
            roles.add(artifact['role'])
            image = g.bound(artifact['file'], artifact['sha256'], 'REVIEW_ARTIFACT_HASH')
            with image.open('rb') as f:
                signature = f.read(12)
            g.require(signature.startswith(b'\xff\xd8\xff') or signature.startswith(b'\x89PNG\r\n\x1a\n') or
                      (signature.startswith(b'RIFF') and signature[8:12] == b'WEBP'),
                      'REVIEW_IMAGE', 'Reviewed artifact is not a JPEG/PNG/WebP image')
            g.require(bool(artifact.get('observations')), 'REVIEW_OBSERVATIONS', artifact['role'])
        g.require({'contact_sheet', 'opening', 'middle', 'ending', 'cover'} <= roles, 'REVIEW_ARTIFACTS', 'Required inspected image role missing')
        g.require(any(a['role'] == 'contact_sheet' and g.path(a['file']) == g.path(visual['contactSheet'])
                      for a in review['artifactReviews']), 'CONTACT_SHEET_REVIEW', 'Independent review did not inspect final contact sheet')
        cover = g.read('qa/cover-selection.json')
        g.require(cover.get('visuallyReviewed') is True and bool(cover.get('reason')) and
                  0 <= cover['frameSeconds'] < d['durationSeconds'] and cover['frameSeconds'] == d['coverFrameSeconds'],
                  'COVER_SELECTION', 'Missing deliberate natural cover selection')
        cover_path = g.bound(d['cover'], cover['sha256'], 'COVER_HASH')
        g.require(any(a['role'] == 'cover' and g.path(a['file']) == cover_path for a in review['artifactReviews']),
                  'COVER_REVIEW', 'Reviewed cover differs from selected cover')
        # Seal the evidence the independent reviewer actually saw, not only its images.
        for key, relative in {'sourceAudit': d['qa']['source'], 'speechAudit': d['qa']['audio'],
                              'captionLayout': d['qa']['captionFit'], 'postDraft': d['draftMetadata']}.items():
            g.bound(relative, review['evidenceHashes'][key], 'REVIEW_EVIDENCE_CHANGED')

    def metadata_novelty_check():
        d = state['delivery']; draft = g.read(d['draftMetadata'])
        g.require(bool(draft.get('title')) and 1 <= len(draft.get('youtubeTitle', '')) <= 100,
                  'POST_METADATA', 'Missing title or YouTube title over 100 characters')
        g.require(1 <= len(draft.get('youtubeDescription', '')) <= 5000 and bool(draft.get('facebookDescription')),
                  'POST_METADATA', 'Descriptions missing/too long')
        for text in (draft['facebookDescription'], draft['youtubeDescription']):
            g.require('http' in text, 'SOURCE_CREDITS', 'Description requires source credits')
        forbidden = {'scheduled_publish_time', 'scheduledPublishTime', 'publishAt'}
        g.require(not any(key in draft for key in forbidden), 'SCHEDULE_FORBIDDEN', 'Platform scheduling must not be used')
        novelty = g.read('research/novelty.json')
        age = (datetime.now(timezone.utc) - timestamp(novelty['checkedAt'])).total_seconds()
        g.require(-60 <= age <= 86400, 'NOVELTY_AGE', 'Duplicate/topic inventories must be checked within 24 hours')
        checks = novelty['checks']
        g.require({x['platform'] for x in checks} == {'facebook', 'youtube'}, 'NOVELTY_PLATFORMS', 'Both owner inventories required')
        for check in checks:
            g.bound(check['inventory'], check['inventorySha256'], 'INVENTORY_HASH', outside_project=True)
            g.require(check.get('exactStoryMatches') == [], 'DUPLICATE_STORY', check['platform'])

    for name, fn in [('AUTHORIZATION', auth_check), ('DELIVERY', delivery_check), ('TECHNICAL', technical_check),
                     ('SOURCE', source_check), ('CAPTIONS_AUDIO', captions_audio_check),
                     ('EDITORIAL_REVIEW', editorial_review_check), ('METADATA_NOVELTY', metadata_novelty_check)]:
        g.section(name, fn)
    result = {'schemaVersion': 1, 'status': 'BLOCKED' if g.errors else 'READY_TO_PUBLISH',
            'checkedAt': datetime.now(timezone.utc).isoformat(), 'projectPath': str(project),
            'videoSha256': state.get('delivery', {}).get('sha256'),
            'authorizationSha256': state.get('authorizationSha256'),
            'shotPacing': state.get('shotPacing'),
            'blockedReasons': g.errors, 'evidenceSha256': g.evidence,
            'publication': {'platforms': ['facebook', 'youtube'], 'mode': 'immediate_at_vps_slot',
                            'country': 'US', 'directFallbackAllowed': False, 'facebookSchedulingAllowed': False},
            'limitations': ['A mechanical gate cannot establish subjective review honesty; the independent reviewer must inspect the actual artifacts.',
                            'Playback, ASR and waveform tests are automated audio evidence, not a claim of human listening.',
                            'This is not a reach, earnings, copyright-clearance or platform-availability guarantee.']}
    if review_mode == 'producer_objective':
        result['reviewPolicy'] = {'mode': 'producer_objective', 'independentReviewPerformed': False,
                                  'producerVisualInspectionRequired': True,
                                  'authorizationSha256': state.get('authorizationSha256')}
        result['limitations'][0] = (
            'The owner-authorized producer-objective mode uses producer artifact inspection and mechanical checks; '
            'no independent editorial review was performed. Mechanical checks cannot establish subjective inspection honesty.')
    return result


# This is a deliberately narrow owner exception, not a general review override.
# These are the exact two capability limitations disclosed with the Prince
# export. A different issue, even if described as audio-related, is not covered.
OWNER_AUDIO_PERCEPTION_ISSUES = (
    "Final speech clarity needs adequate perceptual verification at approximately 7.86–8.11 seconds and 14.10–15.067 seconds. Export ASR recognizes 'had' instead of captioned 'hid', and 'That's him' instead of 'I miss him'. Synthesis alignment, contextual source transcription and waveform identity explain intended wording, but cannot independently settle whether these short phrases are clear in the final mix. Inspect these final-export windows perceptually and repair any indistinct delivery before release.",
    "Opening music recognizability and the musical ending remain unverified perceptually. Check that the processed, repeated Kiss passage is recognizable and audible from the opening and beneath narration, and inspect 22.267–30.267 seconds for a satisfying musical boundary and any audible lyrics. Empty lyric ASR and automated playback do not establish these listening requirements.",
)
OWNER_THREAD = 'User in Codex thread 01a08a03-13bf-79f3-bcc8-3b311d3759f4'
OWNER_ACCOUNT_SCOPE = {'facebookPageId': '106862918927256',
                       'youtubeChannelId': 'UCRkGptwmCfQzKp_wDEYHNzQ'}

# A second explicit owner instruction concerns the Ringo preview's unchanged
# soundtrack and the independently reviewed visual correction. It is bound to
# a single run and final export, rather than
# broadening the legacy Prince exception or the autonomous release path.
OWNER_RINGO_CUT = {'runId': '20261004T151953Z',
 'projectName': 'remotion-auto-beatles-ringo-ticket-shoulder-20261004T151953Z',
 'videoSha256': 'b37bc6bdec5f7a5a1bda4cfd9a9d96a67c7d877b3af0c96c3a4b17d3e6ea83ca',
 'styleQaSha256': '90732eb00c0afc208ee7e09289cbf9ba8f36b0ccc59ac9e692bd68cd8322ba49',
 'independentReviewSha256': '732423d713aba2e2713632e26ec23493bc5d9ecdf1cb2a4481956893b456b67c',
 'approvedPreviewVideoSha256': '322f05282ec3181d6f20a210da7c597b9a8434606c6ee023c5e05682e1fd55d1',
 'approvedAudioMixSha256': '102597ed489d2e93c14f4ec7acf81ae0536db175e60d5dc064768490f85880b4',
 'unresolvedIssues': ['Complete an audio-capable review of the original and current exported musical '
                      'passages. Recognizability and audibility of the Beatles recording from the opening '
                      'and under narration, clear musical presentation, and a complete, satisfying final '
                      'phrase at output 19.600–24.033333 seconds (source local 40.966667–45.400 seconds) '
                      'remain unverified perceptually. ASR, synchronized advancing source clocks, waveform '
                      'correlations and AAC-byte identity are technical evidence and do not establish those '
                      'listening judgments. The attempted ending audio input for the displayed 322 preview '
                      'was explicitly omitted as unsupported; the final b37 soundtrack is byte-identical. No '
                      'listening or musical-ending approval is claimed.']}


def _owner_exception_scope(approval, project):
    if approval.get('runId') != OWNER_RINGO_CUT['runId']:
        return 'post it na', list(OWNER_AUDIO_PERCEPTION_ISSUES), False
    if (project.name != OWNER_RINGO_CUT['projectName']
            or approval.get('videoSha256') != OWNER_RINGO_CUT['videoSha256']
            or approval.get('independentReviewSha256') != OWNER_RINGO_CUT['independentReviewSha256']
            or not OWNER_RINGO_CUT['unresolvedIssues']):
        raise ValueError('Owner Ringo exception identifies a different or unreviewed cut')
    return 'post', list(OWNER_RINGO_CUT['unresolvedIssues']), True


def _owner_file(path, workspace, *, max_bytes=None, mode=None):
    """Open only a regular owner file beneath real, non-symlink directories."""
    p = Path(path)
    root = Path(workspace)
    if not p.is_absolute() or p != p.resolve() or not p.is_relative_to(root):
        raise ValueError('Owner evidence path escapes workspace or follows a symlink')
    # Reject symlinked directories too; O_NOFOLLOW on the final file alone does
    # not protect against a redirected parent. Walk with directory descriptors.
    descriptor = os.open(p.anchor, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for component in p.parts[1:-1]:
            child = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                            dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        opened = os.open(p.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=descriptor)
    finally:
        os.close(descriptor)
    with os.fdopen(opened, 'rb') as f:
        metadata = os.fstat(f.fileno())
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.geteuid():
            raise ValueError('Owner evidence must be a regular file owned by this user')
        if mode is not None and (stat.S_IMODE(metadata.st_mode) != mode or metadata.st_nlink != 1):
            raise ValueError('Owner approval must have mode 0600 and exactly one hard link')
        if max_bytes is not None and metadata.st_size > max_bytes:
            raise ValueError('Owner evidence exceeds its size bound')
        if max_bytes is None:
            return hashlib.file_digest(f, 'sha256').hexdigest()
        content = f.read(max_bytes + 1)
        if len(content) > max_bytes:
            raise ValueError('Owner evidence grew beyond its size bound')
        return json.loads(content.decode('utf-8')), hashlib.sha256(content).hexdigest()


def validate_owner_release(project, authorization, workspace, owner_approval,
                           media_inspector=inspect_media):
    """Run every original check, accepting only an explicit exact-file hold.

    Neither delivery nor independent review is modified or represented as PASS.
    The default validate() path cannot consume this exception.
    """
    result = validate(project, authorization, workspace, media_inspector)
    original_errors = result['blockedReasons']
    p = Path(project).resolve(); w = Path(workspace).resolve()
    approval_evidence = {}
    try:
        supplied = Path(owner_approval)
        if Path(project) != p or not p.is_relative_to(w):
            raise ValueError('Owner project path escapes workspace or follows a symlink')
        approval, approval_hash = _owner_file(supplied, w, max_bytes=32768, mode=0o600)
        if not isinstance(approval, dict):
            raise ValueError('Owner approval must be an object')
        rid = approval.get('runId')
        if not isinstance(rid, str) or not re.fullmatch(r'\d{8}T\d{6}Z', rid):
            raise ValueError('Invalid owner approval run ID')
        expected = w / 'reel-autopilot/state/owner-publication-approvals' / (rid + '.json')
        if supplied != expected:
            raise ValueError('Owner approval is not in its exact run-bound location')
        if rid == '20261011T085734Z':
            spec = importlib.util.spec_from_file_location('fls_exact_revolution_owner_release', w / 'reel-autopilot/scripts/revolution_owner_release.py')
            adapter = importlib.util.module_from_spec(spec); spec.loader.exec_module(adapter)
            cs = importlib.util.spec_from_file_location('fls_exact_owner_readonly_control', w / 'reel-autopilot/scripts/control.py')
            control = importlib.util.module_from_spec(cs); cs.loader.exec_module(control)
            return adapter.validate(control, sys.modules[__name__] if __name__ in sys.modules else types.SimpleNamespace(_owner_file=_owner_file, OWNER_THREAD=OWNER_THREAD, OWNER_ACCOUNT_SCOPE=OWNER_ACCOUNT_SCOPE), result, approval, supplied, approval_hash)
        instruction, issues, ringo_cut = _owner_exception_scope(approval, p)
        if ringo_cut and p != w / OWNER_RINGO_CUT['projectName']:
            raise ValueError('Owner Ringo project differs from its displayed workspace cut')
        fields = {
            'schemaVersion': 1, 'authorized': True,
            'kind': 'owner_directed_audio_hold_release', 'projectPath': str(p),
            'authorizedBy': OWNER_THREAD, 'userInstruction': instruction,
            'publishNow': True, 'platforms': ['facebook', 'youtube'],
            'facebookStories': True, 'maximumNewUploadsPerPlatform': 1,
            'modifyExistingUploads': False,
            'acceptedExceptionCode': 'AUDIO_PERCEPTION_UNAVAILABLE',
            'perceptualListeningClaimed': False, 'requiredUploadCountry': 'US',
            'requiredExitIp': '23.27.60.34', 'directFallbackAllowed': False,
            'facebookSchedulingAllowed': False,
        }
        for key, expected_value in fields.items():
            if approval.get(key) != expected_value or type(approval.get(key)) is not type(expected_value):
                raise ValueError('Invalid owner approval scope: ' + key)
        approved_time = datetime.fromisoformat(approval['authorizedAt'].replace('Z', '+00:00'))
        if approved_time.tzinfo is None:
            raise ValueError('Owner approval time requires a timezone')
        age = (datetime.now(timezone.utc) - approved_time).total_seconds()
        if not 0 <= age <= 86400:
            raise ValueError('Owner approval is future-dated or expired')
        standing, standing_hash = _owner_file(Path(authorization), w, max_bytes=131072)
        if not isinstance(standing, dict):
            raise ValueError('Standing authorization must be an object')
        if approval.get('standingAuthorizationSha256') != standing_hash:
            raise ValueError('Standing authorization changed')
        for key, account in OWNER_ACCOUNT_SCOPE.items():
            if standing.get(key) != account or approval.get(key, account) != account:
                raise ValueError('Owner publication account differs: ' + key)
        if standing.get('requiredExitIp') != approval['requiredExitIp']:
            raise ValueError('Owner publication exit IP differs')
        run, _ = _owner_file(w / 'reel-autopilot/runs' / rid / 'run.json', w, max_bytes=131072)
        if not isinstance(run, dict):
            raise ValueError('Owner run must be an object')
        if (run.get('id') != rid or run.get('projectPath') != str(p)
                or run.get('videoSha256') != approval.get('videoSha256')
                or run.get('producerPhaseActive') is True
                or run.get('status') != 'BLOCKED'):
            raise ValueError('Owner run is mismatched or production/review is active')
        delivery, delivery_hash = _owner_file(p / 'delivery.json', w, max_bytes=131072)
        review, review_hash = _owner_file(p / 'qa/production-review.json', w, max_bytes=131072)
        if not isinstance(delivery, dict) or not isinstance(review, dict):
            raise ValueError('Delivery and review must be objects')
        bindings = {'deliverySha256': delivery_hash,
                    'independentReviewSha256': review_hash,
                    'videoSha256': _owner_file((p / delivery['video']).absolute(), w),
                    'coverSha256': _owner_file((p / delivery['cover']).absolute(), w),
                    'postDraftSha256': _owner_file((p / delivery['draftMetadata']).absolute(), w)}
        for key, actual in bindings.items():
            if approval.get(key) != actual or not isinstance(actual, str) or not re.fullmatch('[a-f0-9]{64}', actual):
                raise ValueError('Owner-bound artifact changed: ' + key)
        if (delivery.get('status') != 'BLOCKED' or delivery.get('sha256') != approval['videoSha256']
                or review.get('schemaVersion') != 1 or review.get('status') != 'BLOCKED'
                or review.get('videoSha256') != approval['videoSha256']
                or review.get('reviewer') != {'role': 'independent_codex_reviewer',
                                             'runId': rid + '-independent-review'}):
            raise ValueError('Owner exception requires the exact existing blocked delivery and independent review')
        if review.get('unresolvedIssues') != issues or approval.get('acceptedUnresolvedIssues') != issues:
            raise ValueError('Owner exception does not cover these unresolved issues')
        allowed = {'DELIVERY_STATE', 'INDEPENDENT_REVIEW', 'REVIEW_ISSUES'}
        if ringo_cut:
            preview = w / 'reel-autopilot/requests/beatles-ticket-to-ride-owner-20261004/audio-review-current-cut.mp4'
            audio_mix = p / 'public/audio/final-mix.m4a'
            for key, path in [('approvedPreviewVideoSha256', preview), ('approvedAudioMixSha256', audio_mix)]:
                actual = _owner_file(path, w)
                if actual != OWNER_RINGO_CUT[key] or approval.get(key) != actual:
                    raise ValueError('Owner Ringo visual repair changed the approved soundtrack or preview: ' + key)
                approval_evidence[str(path)] = actual
            style_path = p / delivery['qa']['style']
            style, style_hash = _owner_file(style_path, w, max_bytes=131072)
            if (style_hash != OWNER_RINGO_CUT['styleQaSha256']
                    or approval.get('styleQaSha256') != style_hash
                    or style.get('status') != 'BLOCKED'
                    or style.get('visualStyleStatus') != 'PASS_WITH_USER_APPROVED_CAPTION_EXCEPTION'
                    or style.get('videoSha256') != approval['videoSha256']
                    or style.get('unresolvedIssues') != [
                        'Audio input is unsupported in this worker. Recognizable/audible musical presentation and a complete, satisfying phrase ending remain unverified perceptually; ASR, waveform identity and automated browser playback do not resolve this hold.'
                    ]):
                raise ValueError('Owner Ringo exception cannot waive an objective style issue')
            # This exact style file retains its truthful overall audio hold;
            # every individual visual, pacing and caption check still runs.
            allowed.add('STYLE_QA')
            approval_evidence[str(style_path)] = style_hash
        # All three expected holds must exist. A missing hold is a state change,
        # and every additional objective or review failure remains blocking.
        codes = {error['code'] for error in original_errors}
        if not allowed <= codes:
            raise ValueError('Expected owner-disclosed review holds changed')
        result['blockedReasons'] = [error for error in original_errors if error['code'] not in allowed]
        approval_evidence.update({str(supplied): approval_hash, str(p / 'qa/production-review.json'): review_hash,
                                  str(p / 'delivery.json'): delivery_hash})
        result['ownerApproval'] = {
            'path': str(supplied), 'sha256': approval_hash, 'runId': rid,
            'userInstruction': approval['userInstruction'],
            'exceptionCode': approval['acceptedExceptionCode'],
            'independentReviewStatus': 'BLOCKED', 'perceptualListeningClaimed': False,
        }
        result['publication']['mode'] = 'explicit_owner_immediate'
        result['limitations'].append(
            ('Owner requested posting after the original preview and the audio-capability hold were disclosed. '
             'The independently reviewed visual correction preserves that preview’s exact soundtrack, narration and runtime. '
             if ringo_cut else
             'Owner explicitly requested this exact export after the audio-capability hold was disclosed. ')
            + 'Independent review remains BLOCKED; its sealed audio-perception issues were not '
            'resolved by listening. No perceptual listening approval is claimed.')
    except (OSError, ValueError, TypeError, KeyError, UnicodeError, AssertionError) as error:
        result['blockedReasons'] = original_errors + [{'code': 'OWNER_APPROVAL', 'detail': str(error)}]
    result['evidenceSha256'].update(approval_evidence)
    result['status'] = 'BLOCKED' if result['blockedReasons'] else 'READY_TO_PUBLISH'
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', required=True, type=Path)
    parser.add_argument('--authorization', required=True, type=Path)
    parser.add_argument('--workspace', type=Path)
    parser.add_argument('--review-mode', choices=('independent', 'producer_objective'), default='independent',
                        help='Producer-objective mode requires the explicit standing owner policy')
    parser.add_argument('--output', type=Path, help='Optional local JSON report; no delivery status is mutated')
    args = parser.parse_args()
    result = validate(args.project, args.authorization, args.workspace, review_mode=args.review_mode)
    rendered = json.dumps(result, indent=2, ensure_ascii=False) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered)
    print(rendered, end='')
    return 0 if result['status'] == 'READY_TO_PUBLISH' else 2


if __name__ == '__main__':
    sys.exit(main())
