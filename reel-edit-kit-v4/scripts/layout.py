"""Deterministic caption layout. Measured TTF widths; never invent speech clocks."""
from pathlib import Path
import math
from PIL import ImageFont

STYLE = dict(width=1080, height=1920, left=84, captionWidth=828,
             fontSize=68, minimumFontSize=64, lineHeight=1.16, inkPadding=14,
             anchors=[1340, 1500, 1140, 350], safeTop=280, safeBottom=1600,
             maxWords=6, maxPageMs=2700, gapMs=400, holdMs=160)


def intersects(a, b):
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def contains(outer, inner, padding=0):
    return (outer[0] <= inner[0]-padding and outer[1] <= inner[1]-padding
            and outer[2] >= inner[2]+padding and outer[3] >= inner[3]+padding)


def split_lines(words, font, max_width):
    """Prefer one line; otherwise balanced two lines, without splitting a word."""
    text = ' '.join(w['text'].strip() for w in words)
    if font.getlength(text) <= max_width:
        return [list(range(len(words)))]
    choices = []
    for cut in range(1, len(words)):
        lines = [list(range(cut)), list(range(cut, len(words)))]
        widths = [font.getlength(' '.join(words[i]['text'].strip() for i in line)) for line in lines]
        if max(widths) <= max_width:
            orphan_penalty = 120 if len(words) > 3 and min(map(len, lines)) == 1 else 0
            choices.append((abs(widths[0]-widths[1])+orphan_penalty, lines))
    return min(choices, default=(0, None), key=lambda x: x[0])[1]


def validate_words(words, fps, duration_ms):
    last_start = -1
    for i, word in enumerate(words):
        start, end = word['startMs'], word['endMs']
        if (not isinstance(word['text'], str) or not word['text'].strip()
                or not all(isinstance(v, (int,float)) and math.isfinite(v) for v in (start,end))
                or not 0 <= start < end <= duration_ms + 0.01 or start < last_start):
            raise ValueError(f'Invalid caption token {i}; repair from actual audio evidence')
        if math.ceil(start*fps/1000-1e-8)*1000/fps >= end-1e-8:
            raise ValueError(f'Token {i} has no visible composition frame; do not clamp timestamps')
        if i and start < words[i-1]['endMs']-0.01:
            raise ValueError(f'Overlapping caption tokens {i-1}/{i}; resolve from evidence')
        last_start = start


def make_pages(words, shots, font_path, fps, duration_ms, style=None):
    cfg = {**STYLE, **(style or {})}
    validate_words(words, fps, duration_ms)
    font = ImageFont.truetype(str(font_path), cfg['fontSize'])
    groups, group = [], []
    for word in words:
        tagged = word.get('captionGroup')
        same_group = bool(group and tagged is not None and tagged == group[-1].get('captionGroup'))
        boundary = group and not same_group and (tagged != group[-1].get('captionGroup') or len(group) >= cfg['maxWords']
            or word['endMs']-group[0]['startMs'] > cfg['maxPageMs']
            or word['startMs']-group[-1]['endMs'] > cfg['gapMs']
            or group[-1]['text'].rstrip().endswith(('.', '?', '!'))
            or group[-1].get('pageBreakAfter') is True
            or word.get('part') != group[-1].get('part')
            or split_lines(group+[word], font, cfg['captionWidth']-2*cfg['inkPadding']) is None)
        if boundary:
            groups.append(group); group=[]
        group.append(dict(word))
    if group: groups.append(group)
    seen_groups=set()
    for group in groups:
        tag=group[0].get('captionGroup')
        if tag is not None:
            if not isinstance(tag,str) or not tag or tag in seen_groups:
                raise ValueError('Caption group must be a unique contiguous phrase')
            seen_groups.add(tag)
            if len(group)>12 or group[-1]['endMs']-group[0]['startMs']>3000 or len({w.get('part') for w in group})>1:
                raise ValueError('Explicit caption phrase exceeds readable limits or crosses audio parts')
    pages=[]
    starts=[max(0, g[0]['startMs']-100, groups[i-1][-1]['endMs'] if i else 0)
            for i,g in enumerate(groups)]
    # Display the opening phrase on frame one when speech starts immediately.
    # The active-word clocks remain the original measured intervals.
    if groups and groups[0][0]['startMs'] <= 120:
        starts[0] = 0
    for i, group in enumerate(groups):
        size=cfg['fontSize']
        while True:
            group_font=ImageFont.truetype(str(font_path),size)
            lines=split_lines(group,group_font,cfg['captionWidth']-2*cfg['inkPadding'])
            if lines is not None or size<=cfg['minimumFontSize']: break
            size-=2
        if lines is None:
            raise ValueError('Caption cannot fit at readable font size; revise phrase grouping')
        start = starts[i]
        end = min(duration_ms, group[-1]['endMs']+cfg['holdMs'])
        if i+1 < len(groups): end=min(end, starts[i+1])
        for word in group:
            visible=math.ceil(word['startMs']*fps/1000-1e-8)
            if start>0 and abs(visible*1000/fps-start)<1e-7:
                visible+=1
            if visible*1000/fps>=word['endMs']-1e-8:
                raise ValueError('Caption token is invisible during its fade; repair the actual phrase/timing evidence')
        # A phrase keeps one position through all intersecting cuts. Regions are
        # manually inspected full-motion envelopes, not inferred face detections.
        regions=[]
        for shot in shots:
            if shot['startFrame']*1000/fps < end and shot['endFrame']*1000/fps > start:
                regions += shot.get('protectedOutputRegions', [])
        h=len(lines)*size*cfg['lineHeight']
        p=cfg['inkPadding']; candidates=[]
        for y in cfg['anchors']:
            ink=[cfg['left']-p,y-p,cfg['left']+cfg['captionWidth']+p,y+h+p]
            if ink[1]>=cfg['safeTop'] and ink[3]<=cfg['safeBottom'] and not any(intersects(ink,r) for r in regions):
                candidates.append((y,ink))
        if not candidates: raise ValueError(f'No clear caption position for page {i}; reframe the shot, not the face')
        y, ink=candidates[0]
        pages.append(dict(id=f'p{i:03}',startMs=start,endMs=end,words=group,lines=lines,
                          x=cfg['left'],y=y,width=cfg['captionWidth'],fontSize=size,
                          lineHeight=cfg['lineHeight'],inkEnvelope=ink))
    return pages
