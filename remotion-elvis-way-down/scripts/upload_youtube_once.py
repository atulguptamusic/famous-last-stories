#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from googleapiclient.errors import HttpError
from googleapiclient.http import ResumableUploadError

PROJECT = Path(__file__).resolve().parents[1]
WORKSPACE = PROJECT.parent
sys.path.insert(0, str(WORKSPACE / "youtube-uploader"))

from upload import (  # noqa: E402
    DEFAULT_CLIENT_SECRET,
    build_credentials,
    load_config,
    upload_thumbnail,
    upload_video,
    youtube_service,
)

MANIFEST = PROJECT / "publish" / "youtube-upload.json"
RECEIPT = PROJECT / "publish" / "youtube-upload-receipt.json"
TOKEN = WORKSPACE / ".secrets" / "youtube-manage-token.json"
PLAYLISTS = {
    "Famous Last Stories Shorts": "PLS_rpAVR3Tsw",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def completed() -> bool:
    if not RECEIPT.is_file():
        return False
    try:
        data = json.loads(RECEIPT.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return bool(data.get("success") and data.get("video_id"))


def uploads_playlist_id(service: Any) -> str:
    items = (
        service.channels()
        .list(part="contentDetails", mine=True)
        .execute()
        .get("items", [])
    )
    if not items:
        raise RuntimeError("YouTube did not return the authenticated channel")
    return items[0]["contentDetails"]["relatedPlaylists"]["uploads"]


def recent_uploads(service: Any) -> list[dict[str, Any]]:
    response = (
        service.playlistItems()
        .list(
            part="snippet,contentDetails",
            playlistId=uploads_playlist_id(service),
            maxResults=20,
        )
        .execute()
    )
    uploads: list[dict[str, Any]] = []
    for item in response.get("items", []):
        timestamp = item.get("contentDetails", {}).get("videoPublishedAt")
        if not timestamp:
            continue
        uploads.append(
            {
                "video_id": item.get("contentDetails", {}).get("videoId"),
                "title": str(item.get("snippet", {}).get("title", "")).strip(),
                "published_at": datetime.fromisoformat(
                    timestamp.replace("Z", "+00:00")
                ),
            }
        )
    return sorted(uploads, key=lambda item: item["published_at"], reverse=True)



def existing_video_id(service: Any, title: str) -> str | None:
    for upload in recent_uploads(service):
        if upload["title"] == title:
            return str(upload["video_id"])
    return None


def inspect_video(service: Any, video_id: str) -> dict[str, Any]:
    items = (
        service.videos()
        .list(part="snippet,status,processingDetails", id=video_id)
        .execute()
        .get("items", [])
    )
    if not items:
        raise RuntimeError(f"YouTube did not return video {video_id}")
    return items[0]


def wait_until_processed(
    service: Any, video_id: str, attempts: int = 90, delay_seconds: int = 10
) -> dict[str, Any]:
    latest: dict[str, Any] = {}
    for attempt in range(attempts):
        latest = inspect_video(service, video_id)
        processing = latest.get("processingDetails", {}).get("processingStatus")
        upload_status = latest.get("status", {}).get("uploadStatus")
        if processing == "succeeded" and upload_status == "processed":
            return latest
        if processing in {"failed", "terminated"} or upload_status in {
            "failed",
            "rejected",
            "deleted",
        }:
            raise RuntimeError(
                f"YouTube processing failed for {video_id}: "
                f"{json.dumps(latest, ensure_ascii=True)}"
            )
        if attempt < attempts - 1:
            time.sleep(delay_seconds)
    raise RuntimeError(
        f"YouTube did not finish processing {video_id} within "
        f"{attempts * delay_seconds} seconds"
    )


def playlist_contains(service: Any, playlist_id: str, video_id: str) -> bool:
    page_token: str | None = None
    while True:
        response = (
            service.playlistItems()
            .list(
                part="contentDetails",
                playlistId=playlist_id,
                maxResults=50,
                pageToken=page_token,
            )
            .execute()
        )
        if any(
            item.get("contentDetails", {}).get("videoId") == video_id
            for item in response.get("items", [])
        ):
            return True
        page_token = response.get("nextPageToken")
        if not page_token:
            return False


def add_to_playlists(service: Any, video_id: str) -> None:
    for playlist_id in PLAYLISTS.values():
        if playlist_contains(service, playlist_id, video_id):
            continue
        (
            service.playlistItems()
            .insert(
                part="snippet",
                body={
                    "snippet": {
                        "playlistId": playlist_id,
                        "resourceId": {
                            "kind": "youtube#video",
                            "videoId": video_id,
                        },
                    }
                },
            )
            .execute()
        )


def write_receipt(
    service: Any, video_id: str, remote: dict[str, Any], source: str
) -> None:
    config = load_config(MANIFEST)
    add_to_playlists(service, video_id)
    receipt = {
        "success": True,
        "video_id": video_id,
        "url": f"https://youtu.be/{video_id}",
        "shorts_url": f"https://www.youtube.com/shorts/{video_id}",
        "title": remote.get("snippet", {}).get("title", config.title),
        "privacy_status": remote.get("status", {}).get("privacyStatus"),
        "upload_status": remote.get("status", {}).get("uploadStatus"),
        "processing_status": remote.get("processingDetails", {}).get(
            "processingStatus"
        ),
        "thumbnail_uploaded": config.thumbnail is not None,
        "playlists": PLAYLISTS,
        "source": source,
        "recorded_at": utc_now(),
    }
    RECEIPT.write_text(
        json.dumps(receipt, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(receipt, indent=2), flush=True)


def upload_limit_reached(exc: HttpError) -> bool:
    return exc.resp.status == 400 and "uploadLimitExceeded" in str(exc)


def main() -> int:
    if completed():
        print("Elvis Way Down upload already completed; nothing to do.")
        return 0

    config = load_config(MANIFEST)
    credentials = build_credentials(DEFAULT_CLIENT_SECRET, TOKEN, True)
    service = youtube_service(credentials)

    existing_id = existing_video_id(service, config.title)
    if existing_id:
        print(f"Found existing title: https://youtu.be/{existing_id}", flush=True)
        if config.thumbnail:
            upload_thumbnail(service, existing_id, config.thumbnail)
        remote = wait_until_processed(service, existing_id)
        write_receipt(service, existing_id, remote, "channel-reconciliation")
        return 0
    print(f"Uploading public Elvis reel: {config.title}", flush=True)
    try:
        video_id = upload_video(service, config)
    except (HttpError, ResumableUploadError) as exc:
        if upload_limit_reached(exc):
            print(
                "YouTube upload limit is active; no automatic same-day retry "
                "is scheduled.",
                flush=True,
            )
            return 75
        raise

    print(f"Video uploaded: https://youtu.be/{video_id}", flush=True)
    if config.thumbnail:
        upload_thumbnail(service, video_id, config.thumbnail)
        print("Custom thumbnail uploaded.", flush=True)
    remote = wait_until_processed(service, video_id)
    write_receipt(service, video_id, remote, "uploaded")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
