#!/usr/bin/env python3
"""Upload local vertical videos to a Facebook Page as Reels."""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TOKEN = ROOT / ".secrets" / "facebook-access-token"
DEFAULT_BATCH = Path(__file__).with_name("shorts-batch.json")
DEFAULT_API_VERSION = "v24.0"
RECEIPT_NAME = "facebook-upload-receipt.json"


class UploadError(RuntimeError):
    """Raised when local validation or a Meta API operation fails."""


@dataclass(frozen=True)
class Reel:
    source_manifest: Path
    video: Path
    thumbnail: Path | None
    title: str
    description: str
    publish_at: str | None
    receipt: Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Upload a batch of local videos to a Facebook Page as Reels."
    )
    parser.add_argument(
        "batch",
        type=Path,
        nargs="?",
        default=DEFAULT_BATCH,
        help="Batch manifest JSON.",
    )
    parser.add_argument(
        "--token-file",
        type=Path,
        default=DEFAULT_TOKEN,
        help="File containing the Page access token.",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--publish-now",
        action="store_true",
        help="Publish each Reel as soon as its upload finishes.",
    )
    mode.add_argument(
        "--schedule-start",
        help="Schedule the first Reel in UTC, e.g. 2026-07-24T08:30:00Z.",
    )
    mode.add_argument(
        "--schedule-from-manifests",
        action="store_true",
        help="Schedule every Reel at the publish_at time in its source manifest.",
    )
    mode.add_argument(
        "--draft",
        action="store_true",
        help="Upload the Reels as Facebook drafts.",
    )
    parser.add_argument(
        "--interval-minutes",
        type=int,
        default=60,
        help="Minutes between scheduled Reels (default: 60).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        help="Process only the first N entries.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Upload even when a completed receipt already exists.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and display the batch without contacting Meta.",
    )
    return parser.parse_args()


def load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise UploadError(f"File not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise UploadError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise UploadError(f"Expected a JSON object in {path}")
    return value


def resolve_path(base: Path, raw: str) -> Path:
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = base / path
    return path.resolve()


def facebook_description(description: str) -> str:
    lines: list[str] = []
    for line in description.splitlines():
        stripped = line.strip()
        if stripped.startswith("Watch the verified full documentary:"):
            continue
        lines.append(line.replace("#Shorts", "#Reels"))
    cleaned = "\n".join(lines).strip()
    while "\n\n\n" in cleaned:
        cleaned = cleaned.replace("\n\n\n", "\n\n")
    if "#FamousLastStories" not in cleaned:
        cleaned = f"{cleaned}\n\n#FamousLastStories".strip()
    return cleaned


def load_reel(batch_path: Path, raw_manifest: str) -> Reel:
    source_manifest = resolve_path(batch_path.parent, raw_manifest)
    data = load_json(source_manifest)
    video_raw = str(data.get("video", "")).strip()
    thumbnail_raw = str(
        data.get("facebook_thumbnail") or data.get("thumbnail", "")
    ).strip()
    title = str(data.get("title", "")).strip().removesuffix(" #Shorts")
    description_file = str(data.get("description_file", "")).strip()
    if not video_raw or not title or not description_file:
        raise UploadError(
            f"{source_manifest} requires video, title, and description_file"
        )

    video = resolve_path(source_manifest.parent, video_raw)
    description_path = resolve_path(source_manifest.parent, description_file)
    if not video.is_file():
        raise UploadError(f"Video not found: {video}")
    if not description_path.is_file():
        raise UploadError(f"Description not found: {description_path}")
    if video.suffix.lower() != ".mp4":
        raise UploadError(f"Facebook Reel must be an MP4: {video}")
    if video.stat().st_size == 0:
        raise UploadError(f"Video is empty: {video}")

    thumbnail = (
        resolve_path(source_manifest.parent, thumbnail_raw)
        if thumbnail_raw
        else None
    )
    if thumbnail is not None:
        if not thumbnail.is_file():
            raise UploadError(f"Thumbnail not found: {thumbnail}")
        if thumbnail.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
            raise UploadError(f"Thumbnail must be JPEG or PNG: {thumbnail}")
        if thumbnail.stat().st_size == 0:
            raise UploadError(f"Thumbnail is empty: {thumbnail}")

    return Reel(
        source_manifest=source_manifest,
        video=video,
        thumbnail=thumbnail,
        title=title,
        description=facebook_description(
            description_path.read_text(encoding="utf-8")
        ),
        publish_at=str(data.get("publish_at", "")).strip() or None,
        receipt=source_manifest.parent / RECEIPT_NAME,
    )


def load_batch(path: Path) -> tuple[str, str, list[Reel]]:
    path = path.expanduser().resolve()
    data = load_json(path)
    page_id = str(data.get("page_id", "")).strip()
    api_version = str(data.get("api_version", DEFAULT_API_VERSION)).strip()
    items = data.get("items")
    if not page_id:
        raise UploadError("page_id is required")
    if not api_version.startswith("v"):
        raise UploadError("api_version must look like v24.0")
    if not isinstance(items, list) or not items:
        raise UploadError("items must be a non-empty array")

    reels: list[Reel] = []
    for item in items:
        if not isinstance(item, dict) or not str(item.get("manifest", "")).strip():
            raise UploadError("Each item requires a manifest path")
        reels.append(load_reel(path, str(item["manifest"])))
    return page_id, api_version, reels


def parse_schedule(value: str | None) -> datetime | None:
    if value is None:
        return None
    try:
        parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc
        )
    except ValueError as exc:
        raise UploadError(
            "Scheduled times must use UTC RFC 3339 format, "
            "e.g. 2026-07-24T08:30:00Z"
        ) from exc
    if parsed <= datetime.now(timezone.utc) + timedelta(minutes=10):
        raise UploadError("Scheduled times must be more than 10 minutes in the future")
    return parsed


def completed_receipt(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        data = load_json(path)
    except UploadError:
        return False
    return bool(data.get("success") and data.get("video_id"))


def api_response(response: requests.Response) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError as exc:
        raise UploadError(
            f"Meta returned HTTP {response.status_code} with non-JSON content"
        ) from exc
    if not response.ok:
        error = data.get("error", data)
        raise UploadError(
            f"Meta returned HTTP {response.status_code}: "
            f"{json.dumps(error, ensure_ascii=True)}"
        )
    if not isinstance(data, dict):
        raise UploadError("Meta returned an unexpected response")
    return data


class FacebookReelsClient:
    def __init__(self, page_id: str, api_version: str, token: str) -> None:
        self.page_id = page_id
        self.api_version = api_version
        self.token = token
        self.graph_base = f"https://graph.facebook.com/{api_version}"
        self.session = requests.Session()
        self.session.headers.update({"Authorization": f"Bearer {token}"})

    def start(self) -> tuple[str, str]:
        response = self.session.post(
            f"{self.graph_base}/{self.page_id}/video_reels",
            data={"upload_phase": "start"},
            timeout=60,
        )
        data = api_response(response)
        video_id = str(data.get("video_id", "")).strip()
        upload_url = str(data.get("upload_url", "")).strip()
        if not video_id or not upload_url:
            raise UploadError("Meta did not return video_id and upload_url")
        return video_id, upload_url

    def transfer(self, upload_url: str, video: Path) -> None:
        headers = {
            "Authorization": f"OAuth {self.token}",
            "offset": "0",
            "file_size": str(video.stat().st_size),
            "Content-Type": "application/octet-stream",
        }
        with video.open("rb") as source:
            response = requests.post(
                upload_url,
                headers=headers,
                data=source,
                timeout=(60, 900),
            )
        data = api_response(response)
        if data.get("success") is not True:
            raise UploadError(f"Meta did not confirm the upload: {data}")

    def finish(
        self,
        video_id: str,
        reel: Reel,
        state: str,
        publish_at: datetime | None,
    ) -> None:
        payload: dict[str, Any] = {
            "video_id": video_id,
            "upload_phase": "finish",
            "video_state": state,
            "title": reel.title,
            "description": reel.description,
        }
        if publish_at is not None:
            payload["scheduled_publish_time"] = str(int(publish_at.timestamp()))
        response = self.session.post(
            f"{self.graph_base}/{self.page_id}/video_reels",
            data=payload,
            timeout=60,
        )
        data = api_response(response)
        if data.get("success") is not True:
            raise UploadError(f"Meta did not confirm Reel finalization: {data}")

    def inspect(self, video_id: str) -> dict[str, Any]:
        response = self.session.get(
            f"{self.graph_base}/{video_id}",
            params={"fields": "id,status,permalink_url,created_time,title"},
            timeout=60,
        )
        return api_response(response)

    def set_thumbnail(self, video_id: str, thumbnail: Path) -> None:
        mime_type = "image/png" if thumbnail.suffix.lower() == ".png" else "image/jpeg"
        with thumbnail.open("rb") as source:
            response = self.session.post(
                f"{self.graph_base}/{video_id}/thumbnails",
                data={"is_preferred": "true"},
                files={
                    "source": (
                        thumbnail.name,
                        source,
                        mime_type,
                    )
                },
                timeout=(60, 180),
            )
        data = api_response(response)
        if data.get("success") is not True:
            raise UploadError(f"Meta did not confirm the custom thumbnail: {data}")


def format_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_receipt(
    reel: Reel,
    page_id: str,
    api_version: str,
    video_id: str,
    state: str,
    publish_at: datetime | None,
    inspection: dict[str, Any] | None,
    thumbnail_applied: bool,
    thumbnail_error: str | None,
) -> None:
    receipt = {
        "success": True,
        "page_id": page_id,
        "video_id": video_id,
        "state": state,
        "publish_at": format_utc(publish_at),
        "title": reel.title,
        "source_video": str(reel.video),
        "source_thumbnail": str(reel.thumbnail) if reel.thumbnail else None,
        "thumbnail_applied": thumbnail_applied,
        "thumbnail_error": thumbnail_error,
        "api_version": api_version,
        "uploaded_at": format_utc(datetime.now(timezone.utc)),
        "inspection": inspection,
    }
    reel.receipt.write_text(
        json.dumps(receipt, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )


def inspect_until_ready(
    client: FacebookReelsClient,
    video_id: str,
    attempts: int = 60,
    delay_seconds: int = 5,
) -> dict[str, Any]:
    last_inspection: dict[str, Any] | None = None
    for attempt in range(attempts):
        last_inspection = client.inspect(video_id)
        status = last_inspection.get("status", {})
        video_status = status.get("video_status")
        processing = status.get("processing_phase", {}).get("status")
        copyright_check = status.get("copyright_check_status", {}).get("status")
        if (
            video_status == "ready"
            and processing == "complete"
            and copyright_check in {None, "complete"}
        ):
            return last_inspection
        if video_status in {"error", "expired"} or processing == "error":
            raise UploadError(
                f"Meta failed to process video {video_id}: "
                f"{json.dumps(status, ensure_ascii=True)}"
            )
        if attempt < attempts - 1:
            time.sleep(delay_seconds)
    raise UploadError(
        f"Meta did not finish processing video {video_id} within "
        f"{attempts * delay_seconds} seconds; last status: "
        f"{json.dumps(last_inspection, ensure_ascii=True)}"
    )


def upload_one(
    client: FacebookReelsClient,
    reel: Reel,
    state: str,
    publish_at: datetime | None,
    page_id: str,
    api_version: str,
) -> str:
    video_id, upload_url = client.start()
    print(f"  container: {video_id}", flush=True)
    client.transfer(upload_url, reel.video)
    print("  transfer: complete", flush=True)
    client.finish(video_id, reel, state, publish_at)
    print(f"  finalization: {state.lower()}", flush=True)

    inspection = inspect_until_ready(client, video_id)
    print("  verification: ready; copyright check complete", flush=True)
    thumbnail_applied = False
    thumbnail_error: str | None = None
    if reel.thumbnail is not None:
        try:
            client.set_thumbnail(video_id, reel.thumbnail)
            thumbnail_applied = True
            print("  thumbnail: custom image applied", flush=True)
        except UploadError as exc:
            thumbnail_error = str(exc)
            print(f"  thumbnail warning: {exc}", file=sys.stderr, flush=True)
    write_receipt(
        reel,
        page_id,
        api_version,
        video_id,
        state,
        publish_at,
        inspection,
        thumbnail_applied,
        thumbnail_error,
    )
    return video_id


def main() -> int:
    args = parse_args()
    if args.interval_minutes < 1:
        raise UploadError("--interval-minutes must be at least 1")
    if args.limit is not None and args.limit < 1:
        raise UploadError("--limit must be at least 1")

    page_id, api_version, reels = load_batch(args.batch)
    if args.limit is not None:
        reels = reels[: args.limit]
    schedule_start = parse_schedule(args.schedule_start)
    if args.publish_now:
        state = "PUBLISHED"
    elif args.draft:
        state = "DRAFT"
    else:
        state = "SCHEDULED"

    token_path = args.token_file.expanduser().resolve()
    try:
        token = token_path.read_text(encoding="utf-8").strip()
    except FileNotFoundError as exc:
        raise UploadError(f"Token file not found: {token_path}") from exc
    if not token:
        raise UploadError(f"Token file is empty: {token_path}")

    print(f"Page: {page_id}")
    print(f"Mode: {state}")
    print(f"Reels: {len(reels)}")
    print()

    pending: list[tuple[int, Reel, datetime | None]] = []
    for index, reel in enumerate(reels):
        if completed_receipt(reel.receipt) and not args.force:
            print(f"SKIP {reel.title}: receipt exists")
            continue
        if args.schedule_from_manifests:
            if reel.publish_at is None:
                raise UploadError(
                    f"{reel.source_manifest} requires publish_at when "
                    "--schedule-from-manifests is used"
                )
            publish_at = parse_schedule(reel.publish_at)
        else:
            publish_at = (
                schedule_start + timedelta(minutes=args.interval_minutes * index)
                if schedule_start is not None
                else None
            )
        pending.append((index, reel, publish_at))
        suffix = f" at {format_utc(publish_at)}" if publish_at else ""
        print(
            f"PLAN {reel.title}{suffix}\n"
            f"  {reel.video} ({reel.video.stat().st_size:,} bytes)\n"
            f"  thumbnail: {reel.thumbnail or 'automatic'}"
        )

    if args.dry_run or not pending:
        return 0

    client = FacebookReelsClient(page_id, api_version, token)
    failures: list[str] = []
    for _, reel, publish_at in pending:
        print(f"\nUPLOAD {reel.title}", flush=True)
        try:
            video_id = upload_one(
                client,
                reel,
                state,
                publish_at,
                page_id,
                api_version,
            )
            print(f"  receipt: {reel.receipt}", flush=True)
            print(f"  video_id: {video_id}", flush=True)
        except UploadError as exc:
            failures.append(f"{reel.title}: {exc}")
            print(f"  FAILED: {exc}", file=sys.stderr, flush=True)

    if failures:
        print("\nFailures:", file=sys.stderr)
        for failure in failures:
            print(f"- {failure}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except UploadError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(2)
