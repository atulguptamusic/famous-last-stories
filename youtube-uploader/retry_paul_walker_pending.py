#!/usr/bin/env python3
"""Retry the Paul Walker Reels blocked by YouTube's daily upload limit."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from googleapiclient.errors import HttpError

from upload import (
    DEFAULT_CLIENT_SECRET,
    build_credentials,
    load_config,
    upload_thumbnail,
    upload_video,
    youtube_service,
)


ROOT = Path(__file__).resolve().parents[1]
MANAGE_TOKEN = ROOT / ".secrets" / "youtube-manage-token.json"
OUTPUT_ROOT = ROOT / "shorts-factory" / "output-v2" / "paul-walker-series"
PENDING_MANIFESTS = [
    ROOT
    / "shorts-factory"
    / "output-v2"
    / "27-club-myth"
    / "youtube-upload.json",
    OUTPUT_ROOT / "paul-walker-settlement-not-finding" / "youtube-upload.json",
    OUTPUT_ROOT / "paul-walker-mechanical-examination" / "youtube-upload.json",
]
RECEIPT_NAME = "youtube-upload-receipt.json"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def completed_receipt(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return bool(data.get("success") and data.get("video_id"))


def uploaded_videos(service: Any) -> dict[str, str]:
    channel_response = service.channels().list(
        part="contentDetails",
        mine=True,
    ).execute()
    channels = channel_response.get("items", [])
    if not channels:
        raise RuntimeError("YouTube did not return the authenticated channel")
    uploads_id = channels[0]["contentDetails"]["relatedPlaylists"]["uploads"]

    videos: dict[str, str] = {}
    page_token: str | None = None
    while True:
        response = service.playlistItems().list(
            part="snippet",
            playlistId=uploads_id,
            maxResults=50,
            pageToken=page_token,
        ).execute()
        for item in response.get("items", []):
            snippet = item.get("snippet", {})
            title = str(snippet.get("title", "")).strip()
            video_id = str(
                snippet.get("resourceId", {}).get("videoId", "")
            ).strip()
            if title and video_id:
                videos[title] = video_id
        page_token = response.get("nextPageToken")
        if not page_token:
            return videos


def inspect_video(service: Any, video_id: str) -> dict[str, Any]:
    response = service.videos().list(
        part="snippet,status,processingDetails",
        id=video_id,
    ).execute()
    items = response.get("items", [])
    if not items:
        raise RuntimeError(f"YouTube did not return uploaded video {video_id}")
    return items[0]


def write_receipt(
    manifest: Path,
    video_id: str,
    source: str,
    inspection: dict[str, Any],
) -> None:
    config = load_config(manifest)
    receipt = {
        "success": True,
        "video_id": video_id,
        "url": f"https://youtu.be/{video_id}",
        "title": config.title,
        "publish_at": config.publish_at,
        "source": source,
        "recorded_at": utc_now(),
        "inspection": inspection,
    }
    path = manifest.parent / RECEIPT_NAME
    path.write_text(
        json.dumps(receipt, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    print(f"  receipt: {path}", flush=True)


def upload_limit_reached(exc: HttpError) -> bool:
    return exc.resp.status == 400 and "uploadLimitExceeded" in str(exc)


def main() -> int:
    dry_run = "--dry-run" in sys.argv[1:]
    unexpected = [arg for arg in sys.argv[1:] if arg != "--dry-run"]
    if unexpected:
        print(f"Unsupported arguments: {' '.join(unexpected)}", file=sys.stderr)
        return 2

    configs = [(manifest, load_config(manifest)) for manifest in PENDING_MANIFESTS]
    credentials = build_credentials(DEFAULT_CLIENT_SECRET, MANAGE_TOKEN, True)
    service = youtube_service(credentials)
    existing = uploaded_videos(service)

    pending: list[tuple[Path, Any]] = []
    for manifest, config in configs:
        receipt = manifest.parent / RECEIPT_NAME
        if completed_receipt(receipt):
            print(f"SKIP {config.title}: receipt exists")
            continue
        existing_id = existing.get(config.title)
        if existing_id:
            inspection = inspect_video(service, existing_id)
            if dry_run:
                print(f"FOUND {config.title}: https://youtu.be/{existing_id}")
            else:
                write_receipt(manifest, existing_id, "channel-reconciliation", inspection)
            continue
        pending.append((manifest, config))
        print(f"PENDING {config.title} at {config.publish_at}")

    if dry_run or not pending:
        return 0

    for manifest, config in pending:
        print(f"UPLOAD {config.title}", flush=True)
        try:
            video_id = upload_video(service, config)
        except HttpError as exc:
            if upload_limit_reached(exc):
                print(
                    "YouTube daily upload limit is still active; a later cron run "
                    "will retry.",
                    flush=True,
                )
                return 75
            raise
        print(f"  video: https://youtu.be/{video_id}", flush=True)
        if config.thumbnail:
            upload_thumbnail(service, video_id, config.thumbnail)
            print("  thumbnail: uploaded", flush=True)
        inspection = inspect_video(service, video_id)
        write_receipt(manifest, video_id, "uploaded", inspection)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
