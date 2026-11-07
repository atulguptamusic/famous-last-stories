# FLS Edit Kit V4

New projects use Remotion4.0.540 and the owner update in
../FAMOUS_LAST_STORIES_EDIT_UPGRADE_20261103.md. V3 and old projects stay intact.
This kit edits inspected plans; it does not source stories, detect faces, approve
quality, schedule or upload posts.

Bootstrap a NEW sibling remotion-* project with scripts/bootstrap.py --project
/absolute/new/path. It links the exact versioned4.0.540 node_modules, copies clean
code/font/profile and never copies generated timelines, old media or PASS files.
After actual source inspection, provide research/edit-plan.json with contiguous
30fps shots, verified source/audio bytes, real word clocks and full-motion
protected subject rectangles. Crop is [x,y,width,height]; regions are
[left,top,right,bottom]. Read the previous V3 README for the base schema; V4 adds
captionGroup, inspectionLocalFrames, bounded inspected crop tracking and optional
evidence-backed source seek. It automatically binds the exact runtime timeline.

Inside the existing producer/archive foreground locks:

    python3 -B scripts/compile.py --plan research/edit-plan.json --project "$PWD" --scratch /dev/shm/fls-REAL-RUN
    node scripts/render.mjs --probe
    python3 -B scripts/render-inspection.py
    python3 -B scripts/motion-study.py --shot SHOT_ID

Open the whole preview, all difficult-shot galleries and fullsize critical
frames. The latter command is optional for easy shots and mandatory when a
moving face/action approaches a border. No script claims actual face detection.
After actual approval, record the matching renderInputKey and inspected hashes
in audit/preflight-inspection.json. Then node scripts/render.mjs --final, inspect
the fresh export and finish the normal producer QA and independent review.
Existing finals must be preserved before a repair. Do not copy a smoke PASS.

Use68px white/gold captions,64px minimum, one/two measured lines and65ms opacity.
An explicit contiguous captionGroup preserves a complete short hook at most
12words/3seconds/one audio part; all original clocks remain intact. Each caption
phrase stays clear of the declared whole movement. Actual alpha checks include
stroke/shadow and the280..1600 safe vertical region. Foreground technical limits
and publication gates have not been relaxed.

Acceptance uses an8.5second unpublished real-footage test, H264/AAC at1080x1920,
actual caption alpha, full decode and source-clock/crop inspection. The render
measured31.377seconds on this VPS; this is not an old/new speed comparison or a
production-time guarantee. Fifteen regression tests cover semantic grouping,
visibility, overlap, source clocks, enlargement and protected regions.
# Early production checks — kit 4.0.1, 5 November 2026

New projects now fail before encoding if the source descriptions, source/shot
bindings, canonical audio mix, current Facebook/YouTube novelty inventories or
full-screen framing prerequisites are missing or inconsistent. Compile runs
these checks automatically for production; final rendering repeats them and
the existing coordinator disk admission before opening the browser. An existing
final export is rejected before rendering rather than after it. Current edit
plan bytes must match the compiled plan.

Run explicitly while preparing the edit:

```bash
python3 -B scripts/production_preflight.py --project "$PWD" --plan research/final-edit-plan.json
```

This is read-only prerequisite validation, **not** producer QA, independent
review or publication approval. Do not fabricate missing research, copy old
PASS evidence or rename an unrelated audio mix to satisfy it. The actual plan
mix and `public/audio/final-mix.m4a` must contain identical approved bytes.
Novelty inventories must be genuinely checked within the existing 24-hour
window; the canonical publisher still performs its own current checks.

Full-screen portrait framing is the default. Where the owner's applicable
instruction permits wider framing, record `fullScreenRequired: false` and the
actual `framingRationale` in the plan. These fields record the instruction;
they do not authorize overriding it.

Inspect the source's entire moving subject and complete native music endpoint
before writing narration. Resolve the hook, narration intelligibility, caption
grouping, crop tracking and cover in the rough-cut inspection. Aim for one
approved preview followed by one final export. Metadata-only corrections do
not require a new video encode; preserve previous records and refresh affected
evidence bindings truthfully. Actual visual/audio changes still need inspection
and a corrected export. No runtime, quality or reach guarantee is implied.

This patch applies through bootstrap to new projects only. Historical projects,
their renderers, sealed evidence, dependencies and release gates stay intact.

