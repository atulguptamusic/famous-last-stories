"""Verified Story derivatives of an immutable approved reel; never publishes.

Video frame intervals are half-open and consecutive. Audio follows the same
boundaries, with the final part retaining any small encoded audio tail. The
returned durationSeconds is the probed container duration; mapped video timing
is separately recorded in startSeconds/endSeconds and exact frame counts.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
from fractions import Fraction

PROFILE = "story-full-reel-v1-crf18"
RAM_RESERVE = 512 * 1024 * 1024
SHM_RESERVE = 256 * 1024 * 1024


def _sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _run(args, timeout=1800):
    result = subprocess.run(args, check=False, capture_output=True, text=True,
                            timeout=timeout, stdin=subprocess.DEVNULL)
    if result.returncode:
        raise RuntimeError(f"Story media command failed ({Path(args[0]).name}, exit {result.returncode})")
    return result.stdout


def _probe(path):
    raw = json.loads(_run(["ffprobe", "-v", "error", "-threads", "1",
                           "-count_frames", "-show_streams", "-show_format",
                           "-of", "json", str(path)]))
    videos = [s for s in raw["streams"] if s.get("codec_type") == "video"]
    audios = [s for s in raw["streams"] if s.get("codec_type") == "audio"]
    if len(videos) != 1 or len(audios) != 1:
        raise ValueError("Story requires exactly one video and one audio stream")
    v, a = videos[0], audios[0]
    fps = Fraction(v["avg_frame_rate"])
    frames = int(v["nb_read_frames"])
    width, height = int(v["width"]), int(v["height"])
    if (fps <= 0 or fps > 120 or Fraction(v["r_frame_rate"]) != fps
            or frames < 1 or width < 2 or height < 2
            or width % 2 or height % 2 or width * 16 != height * 9
            or v.get("codec_name") != "h264"
            or v.get("pix_fmt") != "yuv420p"):
        raise ValueError("Story video must be portrait 9:16 H.264/yuv420p with constant frame rate")
    video_seconds = float(Fraction(frames, 1) / fps)
    duration = float(raw["format"]["duration"])
    audio_duration = float(a.get("duration", duration))
    sample_rate, channels = int(a["sample_rate"]), int(a["channels"])
    tolerance = max(0.08, float(2 / fps))
    if (not math.isfinite(duration) or not math.isfinite(audio_duration)
            or sample_rate < 8000 or channels < 1 or channels > 8
            or abs(float(v.get("start_time", 0))) > float(1 / fps)
            or abs(float(a.get("start_time", 0))) > tolerance
            or abs(duration - video_seconds) > tolerance
            or abs(audio_duration - video_seconds) > tolerance):
        raise ValueError("Story media duration, start time or audio parameters are inconsistent")
    return {"frames": frames, "fps": str(fps), "width": width,
            "height": height, "sampleRate": sample_rate, "channels": channels,
            "duration": duration, "audioDuration": audio_duration,
            "videoDuration": video_seconds}


def _decode(path):
    # -xerror/err_detect make corrupt or incomplete derivatives fail closed.
    _run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-xerror",
          "-err_detect", "explode", "-threads", "1", "-i", str(path),
          "-map", "0:v:0", "-map", "0:a:0", "-threads", "1",
          "-f", "null", "-"])


def _plan(source_meta, max_seconds):
    fps = Fraction(source_meta["fps"])
    frames = source_meta["frames"]
    # One second below the platform ceiling leaves room for encoded audio tail.
    frame_limit = max(1, int(fps * Fraction(str(max_seconds - 1))))
    part_count = (frames + frame_limit - 1) // frame_limit
    base_frames, extra_frames = divmod(frames, part_count)
    if base_frames < math.ceil(fps * 3):
        raise ValueError("Story cannot be split into parts meeting the three-second minimum")
    plan = []
    start = 0
    for number in range(part_count):
        end = start + base_frames + (1 if number < extra_frames else 0)
        plan.append({"index": len(plan) + 1, "startFrame": start,
                     "endFrame": end, "frameCount": end - start,
                     "startSeconds": float(Fraction(start, 1) / fps),
                     "endSeconds": float(Fraction(end, 1) / fps)})
        start = end
    _check_plan(plan, source_meta)
    return plan


def _check_plan(plan, source_meta):
    cursor = 0
    fps = Fraction(source_meta["fps"])
    for index, part in enumerate(plan, 1):
        if (part["index"] != index or part["startFrame"] != cursor
                or part["endFrame"] <= cursor
                or part["frameCount"] != part["endFrame"] - cursor
                or abs(part["startSeconds"] - float(Fraction(cursor, 1) / fps)) > 1e-9
                or abs(part["endSeconds"] - float(Fraction(part["endFrame"], 1) / fps)) > 1e-9):
            raise ValueError("Story frame map contains a gap, overlap or invalid interval")
        cursor = part["endFrame"]
    if cursor != source_meta["frames"]:
        raise ValueError("Story frame map loses the source tail")


def _validate_part(path, part, source_meta, max_seconds):
    actual = _probe(path)
    for key in ("fps", "width", "height", "sampleRate", "channels"):
        if actual[key] != source_meta[key]:
            raise ValueError(f"Story derivative changed approved media parameter: {key}")
    if actual["frames"] != part["frameCount"]:
        raise ValueError("Story derivative lost or duplicated video frames")
    if actual["duration"] > max_seconds + 0.001 or actual["duration"] < 3:
        raise ValueError("Story derivative violates the three-to-sixty-second duration limit")
    _decode(path)
    return dict(part, file=str(Path(path).resolve()), sha256=_sha(path),
                durationSeconds=actual["duration"])


def _source_binding(part, approved_sha, source_meta):
    return dict(part, approvedSha256=approved_sha, sourceFrameCount=source_meta["frames"],
                sourceDurationSeconds=source_meta["duration"], fps=source_meta["fps"])


def _save_manifest(path, inputs, parts, complete):
    temporary = path.parent / f"story-assets.{os.getpid()}.tmp"
    if temporary.is_symlink():
        raise ValueError("Story temporary manifest cannot be a symlink")
    inputs_sha = hashlib.sha256(json.dumps(inputs, sort_keys=True,
                                           separators=(",", ":")).encode()).hexdigest()
    with temporary.open("w") as f:
        json.dump({"schemaVersion": 1, "status": "COMPLETE" if complete else "PREPARING",
                   "inputsSha256": inputs_sha, "inputs": inputs, "parts": parts}, f, indent=2)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    temporary.replace(path)


def _staging(path, approved_sha):
    base = Path(path).resolve()
    shm = Path("/dev/shm").resolve()
    if base == shm or shm not in base.parents:
        raise ValueError("Story staging must be an owned directory beneath /dev/shm")
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    if base.stat().st_uid != os.getuid():
        raise ValueError("Story staging is not owned by the current user")
    own = base / ("story-parts-" + approved_sha[:16])
    if own.is_symlink():
        raise ValueError("Story staging cannot be a symlink")
    own.mkdir(exist_ok=True, mode=0o700)
    if own.stat().st_uid != os.getuid():
        raise ValueError("Story staging is not owned by the current user")
    return own


def _check_capacity(staging, source_size):
    required = max(16 * 1024 * 1024, source_size * 3)
    available = next(int(line.split()[1]) * 1024 for line in
                     Path("/proc/meminfo").read_text().splitlines()
                     if line.startswith("MemAvailable:"))
    if (shutil.disk_usage(staging).free < required + SHM_RESERVE
            or available < required + RAM_RESERVE):
        raise RuntimeError("Insufficient free RAM for verified Story derivatives; source preserved")
    return required


def _encode(source, destination, part, source_meta, byte_budget):
    last = part["endFrame"] == source_meta["frames"]
    audio_end = max(part["endSeconds"], source_meta["audioDuration"]) if last else part["endSeconds"]
    filters = (f"[0:v:0]trim=start_frame={part['startFrame']}:end_frame={part['endFrame']},"
               "setpts=PTS-STARTPTS[v];"
               f"[0:a:0]atrim=start={part['startSeconds']:.12f}:end={audio_end:.12f},"
               "asetpts=PTS-STARTPTS[a]")
    _run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-n",
          "-threads", "1", "-i", str(source), "-filter_complex_threads", "1",
          "-filter_complex", filters, "-map", "[v]", "-map", "[a]",
          "-map_metadata", "0", "-map_chapters", "-1", "-c:v", "libx264",
          "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
          "-r", source_meta["fps"], "-fps_mode", "cfr", "-threads", "1",
          "-c:a", "aac", "-b:a", "192k", "-ar", str(source_meta["sampleRate"]),
          "-ac", str(source_meta["channels"]), "-movflags", "+faststart",
          "-fs", str(byte_budget), "-f", "mp4", str(destination)])


def prepare_story_assets(source, approved_sha, staging_dir, max_seconds=60):
    """Return verified original or consecutive complete parts; no network calls.

    The original approved MP4 is never changed. Callers must upload returned
    parts in index order and preserve platform receipts before any continuation.
    A mismatched/invalid existing manifest fails closed rather than overwriting
    a possibly already-uploaded derivative. Partial temporary files created by
    this function alone are removed on a failed encoding attempt.
    """
    if (isinstance(max_seconds, bool) or not isinstance(max_seconds, (int, float))
            or not math.isfinite(max_seconds) or max_seconds <= 3 or max_seconds > 60):
        raise ValueError("Story duration ceiling must be greater than 3 and at most 60 seconds")
    if not isinstance(approved_sha, str) or not re.fullmatch(r"[0-9a-f]{64}", approved_sha):
        raise ValueError("An approved SHA-256 is required")
    max_seconds = float(max_seconds)
    source = Path(source).resolve(strict=True)
    if not source.is_file() or _sha(source) != approved_sha:
        raise ValueError("Approved Story source SHA-256 mismatch")
    source_meta = _probe(source)
    _decode(source)
    if source_meta["duration"] < 3:
        raise ValueError("Story source is shorter than the three-second platform minimum")
    if source_meta["duration"] <= max_seconds:
        part = {"index": 1, "startFrame": 0, "endFrame": source_meta["frames"],
                "frameCount": source_meta["frames"], "startSeconds": 0.0,
                "endSeconds": source_meta["videoDuration"], "file": str(source),
                "sha256": approved_sha, "durationSeconds": source_meta["duration"]}
        if _sha(source) != approved_sha:
            raise ValueError("Approved Story source changed during validation")
        return [_source_binding(part, approved_sha, source_meta)]

    plan = _plan(source_meta, max_seconds)
    staging = _staging(staging_dir, approved_sha)
    lock_path = staging / "prepare.lock"
    if lock_path.is_symlink():
        raise ValueError("Story lock cannot be a symlink")
    with lock_path.open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        inputs = {"profile": PROFILE, "source": str(source), "approvedSha256": approved_sha,
                  "maxSeconds": max_seconds, "sourceMedia": source_meta, "plan": plan}
        manifest_path = staging / "story-assets.json"
        if manifest_path.is_symlink():
            raise ValueError("Story manifest cannot be a symlink")
        parts = []
        if manifest_path.exists():
            saved = json.loads(manifest_path.read_text())
            inputs_sha = hashlib.sha256(json.dumps(inputs, sort_keys=True,
                                                   separators=(",", ":")).encode()).hexdigest()
            if (saved.get("inputs") != inputs or saved.get("inputsSha256") != inputs_sha
                    or saved.get("schemaVersion") != 1
                    or saved.get("status") not in ("PREPARING", "COMPLETE")
                    or len(saved.get("parts", [])) > len(plan)):
                raise ValueError("Story preparation manifest does not match approved inputs")
            verified = []
            for expected, part in zip(plan, saved["parts"]):
                output = Path(part["file"])
                if (output.is_symlink() or output.resolve().parent != staging
                        or str(output.resolve()) != str(output) or _sha(output) != part["sha256"]):
                    raise ValueError("Prepared Story derivative hash/path mismatch")
                verified.append(_source_binding(_validate_part(output, expected, source_meta, max_seconds),
                                                approved_sha, source_meta))
            if verified != saved["parts"] or _sha(source) != approved_sha:
                raise ValueError("Prepared Story assets changed during validation")
            parts = verified
            if saved["status"] == "COMPLETE":
                _check_plan(parts, source_meta)
                return parts
        else:
            _save_manifest(manifest_path, inputs, [], False)

        byte_budget = _check_capacity(staging, source.stat().st_size)
        for part in plan[len(parts):]:
            output = staging / f"part-{part['index']:03d}.mp4"
            # Unmanifested completed files are never silently replaced/reused.
            if output.exists() or output.is_symlink():
                raise ValueError("Unmanifested Story derivative requires reconciliation")
            partial = staging / f"part-{part['index']:03d}.{os.getpid()}.partial.mp4"
            try:
                remaining_bytes = byte_budget - sum(Path(p["file"]).stat().st_size for p in parts)
                if remaining_bytes < 1024:
                    raise RuntimeError("Story derivatives exhausted the reserved RAM byte budget")
                _check_capacity(staging, max(1, source.stat().st_size // len(plan)))
                _encode(source, partial, part, source_meta, remaining_bytes)
                result = _validate_part(partial, part, source_meta, max_seconds)
                partial.rename(output)
                result["file"] = str(output)
                parts.append(_source_binding(result, approved_sha, source_meta))
                _save_manifest(manifest_path, inputs, parts, False)
            except BaseException:
                if partial.is_file() and not partial.is_symlink():
                    partial.unlink()
                raise
        _check_plan(parts, source_meta)
        if _sha(source) != approved_sha:
            raise ValueError("Approved Story source changed during preparation")
        _save_manifest(manifest_path, inputs, parts, True)
        return parts
