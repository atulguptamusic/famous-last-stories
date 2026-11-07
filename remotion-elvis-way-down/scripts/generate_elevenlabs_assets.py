#!/usr/bin/env python3
"""Generate timestamped Chris narration, original music, and restrained SFX."""

from __future__ import annotations

import base64
import json
import math
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
ASSETS = ROOT / "public" / "assets"
AUDIO = ASSETS / "audio"
KEY_PATH = WORKSPACE / ".secrets" / "elevenlabs-api-key"
SCRIPT_PATH = ROOT / "script.txt"
VOICE_ID = "iP95p4xoKVk53GoZ742B"  # Chris - Charming, Down-to-Earth
API_ROOT = "https://api.elevenlabs.io"
FPS = 30
END_SCREEN_SECONDS = 2.2


def api_request(path: str, payload: dict, *, expect_json: bool) -> bytes | dict:
    key = KEY_PATH.read_text(encoding="utf-8").strip()
    body = json.dumps(payload).encode("utf-8")
    for attempt in range(4):
        request = urllib.request.Request(
            API_ROOT + path,
            data=body,
            headers={
                "xi-api-key": key,
                "Content-Type": "application/json",
                "Accept": "application/json" if expect_json else "audio/mpeg",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=900) as response:
                data = response.read()
            return json.loads(data) if expect_json else data
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            if exc.code not in {429, 500, 502, 503, 504} or attempt == 3:
                raise RuntimeError(
                    f"ElevenLabs returned HTTP {exc.code}: {detail}"
                ) from exc
            time.sleep(3 * (attempt + 1))
    raise RuntimeError("ElevenLabs request failed")


def probe_duration(path: Path) -> float:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return float(result.stdout.strip())


def make_pages(alignment: dict) -> list[dict]:
    characters = alignment["characters"]
    starts = alignment["character_start_times_seconds"]
    ends = alignment["character_end_times_seconds"]
    text = "".join(characters)
    words: list[dict] = []
    for match in re.finditer(r"\S+", text):
        words.append(
            {
                "text": match.group(0),
                "startMs": round(starts[match.start()] * 1000),
                "endMs": round(ends[match.end() - 1] * 1000),
            }
        )

    pages: list[dict] = []
    current: list[dict] = []
    for word in words:
        current.append(word)
        duration = current[-1]["endMs"] - current[0]["startMs"]
        sentence = bool(re.search(r"[.!?][\"']?$", word["text"]))
        clause = bool(re.search(r"[,;:][\"']?$", word["text"]))
        if (
            len(current) >= 5
            or duration >= 1450
            or (sentence and len(current) >= 3)
            or (clause and len(current) >= 4)
        ):
            pages.append(
                {
                    "text": " ".join(item["text"] for item in current),
                    "startMs": current[0]["startMs"],
                    "endMs": current[-1]["endMs"] + 120,
                    "words": current,
                }
            )
            current = []
    if current:
        pages.append(
            {
                "text": " ".join(item["text"] for item in current),
                "startMs": current[0]["startMs"],
                "endMs": current[-1]["endMs"] + 160,
                "words": current,
            }
        )
    return pages


def generate_narration() -> None:
    text = re.sub(r"\s+", " ", SCRIPT_PATH.read_text(encoding="utf-8")).strip()
    result = api_request(
        f"/v1/text-to-speech/{VOICE_ID}/with-timestamps"
        "?output_format=mp3_44100_128",
        {
            "text": text,
            "model_id": "eleven_multilingual_v2",
            "voice_settings": {
                "stability": 0.52,
                "similarity_boost": 0.81,
                "style": 0.3,
                "use_speaker_boost": True,
                "speed": 1.08,
            },
        },
        expect_json=True,
    )
    assert isinstance(result, dict)
    narration = AUDIO / "narration.mp3"
    narration.write_bytes(base64.b64decode(result["audio_base64"]))
    alignment = result.get("normalized_alignment") or result["alignment"]
    (ROOT / "src" / "captions.json").write_text(
        json.dumps(make_pages(alignment), indent=2), encoding="utf-8"
    )
    duration = probe_duration(narration)
    total = duration + END_SCREEN_SECONDS
    (ROOT / "src" / "meta.json").write_text(
        json.dumps(
            {
                "narrationDurationSeconds": round(duration, 3),
                "durationSeconds": round(total, 3),
                "durationFrames": math.ceil(total * FPS),
                "endScreenSeconds": END_SCREEN_SECONDS,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"Narration: {duration:.3f}s; total: {total:.3f}s", flush=True)


def generate_music() -> None:
    audio = api_request(
        "/v1/music?output_format=mp3_44100_128",
        {
            "prompt": (
                "Original upbeat 1970s documentary underscore for a short history "
                "reel. Warm electric bass, brushed drums, subtle Wurlitzer-style "
                "keys, muted guitar pulse and light tape texture. Immediate hook, "
                "steady forward motion, reflective final bars. Energetic and "
                "curious, never ominous or tragic. No vocals, no recognizable "
                "melody, and no resemblance to any Elvis Presley recording."
            ),
            "music_length_ms": 50000,
            "model_id": "music_v1",
            "force_instrumental": True,
        },
        expect_json=False,
    )
    assert isinstance(audio, bytes)
    (AUDIO / "music.mp3").write_bytes(audio)
    print("Music complete.", flush=True)


def generate_sfx() -> None:
    effects = [
        (
            "needle-drop.mp3",
            "One clean vintage vinyl needle drop with a short warm crackle tail, "
            "dry studio recording, no music, no voices",
            1.8,
        ),
        (
            "chart-hit.mp3",
            "Short restrained 1970s broadcast chart transition: one muted drum "
            "impact and paper ticker click, no boom, no voices, no music",
            1.2,
        ),
        (
            "tape-stop.mp3",
            "Subtle analog tape machine stop with a brief mechanical click, "
            "clean and restrained, no voices, no music",
            1.4,
        ),
    ]
    for filename, prompt, duration in effects:
        audio = api_request(
            "/v1/sound-generation?output_format=mp3_44100_128",
            {
                "text": prompt,
                "duration_seconds": duration,
                "prompt_influence": 0.45,
                "loop": False,
            },
            expect_json=False,
        )
        assert isinstance(audio, bytes)
        (AUDIO / filename).write_bytes(audio)
        print(f"SFX complete: {filename}", flush=True)


def main() -> None:
    AUDIO.mkdir(parents=True, exist_ok=True)
    requested = set(sys.argv[1:] or ["narration", "music", "sfx"])
    if "narration" in requested:
        generate_narration()
    if "music" in requested:
        generate_music()
    if "sfx" in requested:
        generate_sfx()


if __name__ == "__main__":
    main()
