#!/usr/bin/env python3
from __future__ import annotations

import asyncio
import json
import re
import subprocess
from pathlib import Path

import edge_tts


PROJECT = Path(__file__).resolve().parents[1]
AUDIO = PROJECT / "public" / "audio"
SOURCE = PROJECT / "public" / "source" / "brian-may-interview.mp4"
COMMENTARY_A = PROJECT / "commentary-a.txt"
COMMENTARY_B = PROJECT / "commentary-b.txt"
VOICE = "en-US-AndrewMultilingualNeural"
RATE = "+15%"
PITCH = "-1Hz"
QUOTE_SOURCE_START = 106.22
QUOTE_SOURCE_END = 109.44
QUOTE_SPEED = 1.12
GAP_MS = 90
TAIL_MS = 950


QUOTE_WORDS = [
    ("We", 106.22, 106.48),
    ("thought", 106.48, 106.66),
    ("it", 106.66, 106.80),
    ("wasn't", 106.80, 107.06),
    ("right,", 107.06, 107.30),
    ("because", 107.30, 107.58),
    ("we", 107.60, 108.02),
    ("tend", 108.02, 108.24),
    ("to", 108.24, 108.40),
    ("be", 108.40, 108.52),
    ("very", 108.52, 108.72),
    ("human-based.", 108.72, 109.44),
]


def run(command: list[str]) -> None:
    subprocess.run(command, check=True)


def duration_ms(path: Path) -> int:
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
    return round(float(result.stdout.strip()) * 1000)


async def render_commentary(label: str, text: str) -> tuple[Path, int, list[dict[str, object]]]:
    raw = AUDIO / f"{label}-raw.mp3"
    final = AUDIO / f"{label}.m4a"
    words: list[dict[str, object]] = []
    communicator = edge_tts.Communicate(
        text,
        voice=VOICE,
        rate=RATE,
        pitch=PITCH,
        boundary="WordBoundary",
    )
    with raw.open("wb") as sink:
        async for chunk in communicator.stream():
            if chunk["type"] == "audio":
                sink.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = round(float(chunk["offset"]) / 10_000)
                length = max(70, round(float(chunk["duration"]) / 10_000))
                words.append(
                    {
                        "text": str(chunk["text"]),
                        "startMs": start,
                        "endMs": start + length,
                    }
                )

    run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(raw),
            "-af",
            "highpass=f=70,lowpass=f=15000,"
            "acompressor=threshold=-18dB:ratio=2.2:attack=15:release=140,"
            "loudnorm=I=-15:TP=-1.5:LRA=6",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(final),
        ]
    )
    raw.unlink(missing_ok=True)
    tokens = re.findall(r"\S+", text)
    if len(tokens) == len(words):
        for word, token in zip(words, tokens, strict=True):
            word["text"] = token
    return final, duration_ms(final), words


def build_quote() -> tuple[Path, int]:
    output = AUDIO / "brian-quote.m4a"
    run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{QUOTE_SOURCE_START:.3f}",
            "-i",
            str(SOURCE),
            "-t",
            f"{(QUOTE_SOURCE_END - QUOTE_SOURCE_START) / QUOTE_SPEED:.3f}",
            "-vn",
            "-af",
            f"atempo={QUOTE_SPEED},highpass=f=70,lowpass=f=15000,"
            "acompressor=threshold=-20dB:ratio=2.2:attack=15:release=140,"
            "loudnorm=I=-15:TP=-1.5:LRA=6",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(output),
        ]
    )
    return output, duration_ms(output)


def combine_dialogue(a: Path, quote: Path, b: Path) -> None:
    filter_graph = (
        "anullsrc=r=48000:cl=stereo,atrim=duration=0.09[s0];"
        "anullsrc=r=48000:cl=stereo,atrim=duration=0.09[s1];"
        "[0:a][s0][1:a][s1][2:a]concat=n=5:v=0:a=1,"
        "loudnorm=I=-15:TP=-1.5:LRA=6[out]"
    )
    run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(a),
            "-i",
            str(quote),
            "-i",
            str(b),
            "-filter_complex",
            filter_graph,
            "-map",
            "[out]",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "aac",
            "-b:a",
            "256k",
            str(AUDIO / "dialogue.m4a"),
        ]
    )


def offset_words(words: list[dict[str, object]], offset: int) -> list[dict[str, object]]:
    return [
        {
            "text": str(word["text"]),
            "startMs": int(word["startMs"]) + offset,
            "endMs": int(word["endMs"]) + offset,
        }
        for word in words
    ]


def quote_words(offset: int) -> list[dict[str, object]]:
    result = []
    for text, start, end in QUOTE_WORDS:
        result.append(
            {
                "text": text,
                "startMs": offset
                + round(((start - QUOTE_SOURCE_START) / QUOTE_SPEED) * 1000),
                "endMs": offset
                + round(((end - QUOTE_SOURCE_START) / QUOTE_SPEED) * 1000),
            }
        )
    return result


def build_pages(words: list[dict[str, object]]) -> list[dict[str, object]]:
    pages: list[dict[str, object]] = []
    index = 0
    while index < len(words):
        remaining = len(words) - index
        count = min(5, remaining)
        for candidate in range(4, min(6, remaining) + 1):
            token = str(words[index + candidate - 1]["text"])
            if token.endswith((".", "—", ";", ":")):
                count = candidate
                break
        chunk = words[index : index + count]
        pages.append(
            {
                "text": " ".join(str(word["text"]) for word in chunk),
                "startMs": int(chunk[0]["startMs"]),
                "endMs": int(chunk[-1]["endMs"]) + 95,
                "words": chunk,
            }
        )
        index += count
    return pages


def build_music(total_ms: int) -> None:
    run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(AUDIO / "love-of-my-life-source.m4a"),
            "-t",
            f"{total_ms / 1000:.3f}",
            "-af",
            "highpass=f=45,lowpass=f=17000,loudnorm=I=-16:TP=-1.5:LRA=8",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(AUDIO / "love-of-my-life-bed.m4a"),
        ]
    )


async def main() -> None:
    AUDIO.mkdir(parents=True, exist_ok=True)
    a_text = COMMENTARY_A.read_text(encoding="utf-8").strip()
    b_text = COMMENTARY_B.read_text(encoding="utf-8").strip()
    a_path, a_ms, a_words = await render_commentary("commentary-a", a_text)
    b_path, b_ms, b_words = await render_commentary("commentary-b", b_text)
    quote_path, quote_ms = build_quote()

    quote_start_ms = a_ms + GAP_MS
    b_start_ms = quote_start_ms + quote_ms + GAP_MS
    dialogue_ms = b_start_ms + b_ms
    total_ms = dialogue_ms + TAIL_MS

    combine_dialogue(a_path, quote_path, b_path)
    build_music(total_ms)

    a_words_offset = offset_words(a_words, 0)
    quote_words_offset = quote_words(quote_start_ms)
    b_words_offset = offset_words(b_words, b_start_ms)
    timing = {
        "commentaryAMs": a_ms,
        "gapMs": GAP_MS,
        "quoteStartMs": quote_start_ms,
        "quoteMs": quote_ms,
        "quoteSpeed": QUOTE_SPEED,
        "commentaryBStartMs": b_start_ms,
        "commentaryBMs": b_ms,
        "dialogueMs": dialogue_ms,
        "tailMs": TAIL_MS,
        "totalMs": total_ms,
        "voice": VOICE,
        "rate": RATE,
        "pitch": PITCH,
    }
    (PROJECT / "src" / "timing.json").write_text(
        json.dumps(timing, indent=2) + "\n", encoding="utf-8"
    )
    (PROJECT / "src" / "captions.json").write_text(
        json.dumps(
            [
                *build_pages(a_words_offset),
                *build_pages(quote_words_offset),
                *build_pages(b_words_offset),
            ],
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    print(json.dumps(timing, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
