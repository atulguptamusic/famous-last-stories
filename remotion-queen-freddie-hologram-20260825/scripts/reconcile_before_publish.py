#!/usr/bin/env python3
"""Read-only YouTube and Facebook duplicate scan before publishing."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import requests


PROJECT = Path(__file__).resolve().parents[1]
WORKSPACE = PROJECT.parent
MANIFEST = PROJECT / "publish" / "youtube-upload.json"
YOUTUBE_TOKEN = WORKSPACE / ".secrets" / "youtube-manage-token.json"
FACEBOOK_TOKEN = WORKSPACE / ".secrets" / "facebook-access-token"
PAGE_ID = "106862918927256"

sys.path.insert(0, str(WORKSPACE / "youtube-uploader"))
from upload import DEFAULT_CLIENT_SECRET, build_credentials, load_config, youtube_service  # noqa: E402


def normalized(value: str) -> str:
    return (
        value.casefold()
        .replace("‘", "'")
        .replace("’", "'")
        .replace("“", '"')
        .replace("”", '"')
        .strip()
    )


def related(title: str) -> bool:
    value = normalized(title)
    has_subject = any(term in value for term in ("queen", "freddie", "brian"))
    has_hologram = "hologram" in value
    has_bring_back_angle = any(
        phrase in value
        for phrase in ("bring freddie back", "brought freddie back")
    )
    return (has_subject and has_hologram) or has_bring_back_angle


def youtube_scan(title: str) -> dict[str, Any]:
    service = youtube_service(build_credentials(DEFAULT_CLIENT_SECRET, YOUTUBE_TOKEN, True))
    channels = service.channels().list(part="snippet,contentDetails", mine=True).execute()
    items = channels.get("items", [])
    if not items:
        raise RuntimeError("YouTube did not return the authenticated channel")
    channel = items[0]
    uploads_id = channel["contentDetails"]["relatedPlaylists"]["uploads"]
    uploads: list[dict[str, str]] = []
    page_token: str | None = None
    while True:
        response = service.playlistItems().list(
            part="snippet,contentDetails",
            playlistId=uploads_id,
            maxResults=50,
            pageToken=page_token,
        ).execute()
        for item in response.get("items", []):
            uploads.append(
                {
                    "video_id": str(item.get("contentDetails", {}).get("videoId", "")),
                    "title": str(item.get("snippet", {}).get("title", "")).strip(),
                }
            )
        page_token = response.get("nextPageToken")
        if not page_token:
            break
    return {
        "channel_id": channel["id"],
        "channel_title": channel["snippet"]["title"],
        "scanned": len(uploads),
        "exact_title_matches": [
            item for item in uploads if normalized(item["title"]) == normalized(title)
        ],
        "topic_matches": [item for item in uploads if related(item["title"])],
    }


def facebook_scan(title: str) -> dict[str, Any]:
    token = FACEBOOK_TOKEN.read_text(encoding="utf-8").strip()
    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {token}"})
    profile = session.get(
        f"https://graph.facebook.com/v24.0/{PAGE_ID}",
        params={"fields": "id,name,username"},
        timeout=60,
    )
    profile.raise_for_status()
    videos: list[dict[str, str]] = []
    url: str | None = f"https://graph.facebook.com/v24.0/{PAGE_ID}/videos"
    params: dict[str, str] | None = {
        "fields": "id,title,created_time,permalink_url",
        "limit": "100",
    }
    while url:
        response = session.get(url, params=params, timeout=60)
        response.raise_for_status()
        data = response.json()
        for item in data.get("data", []):
            videos.append(
                {
                    "video_id": str(item.get("id", "")),
                    "title": str(item.get("title", "")).strip(),
                    "permalink_url": str(item.get("permalink_url", "")),
                }
            )
        url = data.get("paging", {}).get("next")
        params = None
    return {
        "page": profile.json(),
        "scanned": len(videos),
        "exact_title_matches": [
            item for item in videos if normalized(item["title"]) == normalized(title)
        ],
        "topic_matches": [item for item in videos if related(item["title"])],
    }


def main() -> int:
    config = load_config(MANIFEST)
    facebook_title = config.title.removesuffix(" #Shorts")
    result = {
        "title": config.title,
        "youtube": youtube_scan(config.title),
        "facebook": facebook_scan(facebook_title),
    }
    result["safe_to_upload"] = not (
        result["youtube"]["exact_title_matches"]
        or result["youtube"]["topic_matches"]
        or result["facebook"]["exact_title_matches"]
        or result["facebook"]["topic_matches"]
    )
    (PROJECT / "publish" / "preflight.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(result, indent=2, ensure_ascii=True))
    return 0 if result["safe_to_upload"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
