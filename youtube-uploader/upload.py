#!/usr/bin/env python3
"""Upload a video and thumbnail to YouTube using a reusable JSON manifest."""

from __future__ import annotations

import argparse
import json
import random
import re
import socket
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CLIENT_SECRET = ROOT / ".secrets" / "youtube-client-secret.json"
DEFAULT_TOKEN = ROOT / ".secrets" / "youtube-token.json"
YOUTUBE_UPLOAD_SCOPE = "https://www.googleapis.com/auth/youtube.upload"
RETRIABLE_STATUS_CODES = {500, 502, 503, 504}
MAX_RETRIES = 8
RFC3339_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


class ConfigurationError(ValueError):
    """Raised when an upload manifest or local asset is invalid."""


@dataclass(frozen=True)
class UploadConfig:
    manifest_path: Path
    video: Path
    thumbnail: Path | None
    title: str
    description: str
    tags: list[str]
    category_id: str
    default_language: str | None
    privacy_status: str
    publish_at: str | None
    notify_subscribers: bool
    made_for_kids: bool
    contains_synthetic_media: bool


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Upload a YouTube video from a reusable JSON manifest."
    )
    parser.add_argument(
        "manifest",
        type=Path,
        nargs="?",
        default=Path(__file__).with_name("kurt-cobain.json"),
        help="Upload manifest JSON (default: kurt-cobain.json).",
    )
    parser.add_argument(
        "--client-secret",
        type=Path,
        default=DEFAULT_CLIENT_SECRET,
        help="Downloaded desktop OAuth client JSON.",
    )
    parser.add_argument(
        "--token",
        type=Path,
        default=DEFAULT_TOKEN,
        help="Location for the generated OAuth token.",
    )
    parser.add_argument(
        "--authenticate-only",
        action="store_true",
        help="Complete OAuth and save the token without uploading.",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Print the authorization URL instead of opening a browser.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and display the upload plan without contacting YouTube.",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Skip the final confirmation before a real upload.",
    )
    return parser.parse_args()


def load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigurationError(f"File not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigurationError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ConfigurationError(f"Expected a JSON object in {path}")
    return value


def resolve_asset(manifest_path: Path, raw_path: str, field: str) -> Path:
    path = Path(raw_path).expanduser()
    if not path.is_absolute():
        path = manifest_path.parent / path
    path = path.resolve()
    if not path.is_file():
        raise ConfigurationError(f"{field} file not found: {path}")
    return path


def read_description(manifest_path: Path, data: dict[str, Any]) -> str:
    inline = data.get("description")
    description_file = data.get("description_file")
    if inline is not None and description_file is not None:
        raise ConfigurationError("Use description or description_file, not both")
    if description_file is not None:
        path = resolve_asset(manifest_path, str(description_file), "description")
        return path.read_text(encoding="utf-8").strip()
    if inline is None:
        return ""
    return str(inline).strip()


def validate_publish_at(value: str | None, privacy_status: str) -> str | None:
    if value is None:
        return None
    if privacy_status != "private":
        raise ConfigurationError("publish_at requires privacy_status to be private")
    if not RFC3339_UTC_RE.fullmatch(value):
        raise ConfigurationError(
            "publish_at must use UTC RFC 3339 format, e.g. 2026-08-31T17:00:00Z"
        )
    parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=timezone.utc
    )
    if parsed <= datetime.now(timezone.utc):
        raise ConfigurationError("publish_at must be in the future")
    return value


def load_config(manifest_path: Path) -> UploadConfig:
    manifest_path = manifest_path.expanduser().resolve()
    data = load_json(manifest_path)

    video_raw = data.get("video")
    title = str(data.get("title", "")).strip()
    if not video_raw:
        raise ConfigurationError("video is required")
    if not title:
        raise ConfigurationError("title is required")
    if len(title) > 100:
        raise ConfigurationError("title must be 100 characters or fewer")

    description = read_description(manifest_path, data)
    if len(description) > 5000:
        raise ConfigurationError("description must be 5,000 characters or fewer")

    tags_raw = data.get("tags", [])
    if not isinstance(tags_raw, list) or not all(
        isinstance(tag, str) for tag in tags_raw
    ):
        raise ConfigurationError("tags must be an array of strings")
    tags = [tag.strip() for tag in tags_raw if tag.strip()]
    if len(",".join(tags)) > 500:
        raise ConfigurationError("combined tags must be 500 characters or fewer")

    privacy_status = str(data.get("privacy_status", "private"))
    if privacy_status not in {"private", "unlisted", "public"}:
        raise ConfigurationError("privacy_status must be private, unlisted, or public")

    thumbnail = None
    if data.get("thumbnail"):
        thumbnail = resolve_asset(manifest_path, str(data["thumbnail"]), "thumbnail")
        if thumbnail.stat().st_size > 2 * 1024 * 1024:
            raise ConfigurationError("thumbnail must be 2 MB or smaller")

    publish_at_raw = data.get("publish_at")
    publish_at = validate_publish_at(
        str(publish_at_raw) if publish_at_raw else None, privacy_status
    )

    return UploadConfig(
        manifest_path=manifest_path,
        video=resolve_asset(manifest_path, str(video_raw), "video"),
        thumbnail=thumbnail,
        title=title,
        description=description,
        tags=tags,
        category_id=str(data.get("category_id", "22")),
        default_language=(
            str(data["default_language"]) if data.get("default_language") else None
        ),
        privacy_status=privacy_status,
        publish_at=publish_at,
        notify_subscribers=bool(data.get("notify_subscribers", False)),
        made_for_kids=bool(data.get("made_for_kids", False)),
        contains_synthetic_media=bool(data.get("contains_synthetic_media", False)),
    )


def validate_client_secret(path: Path) -> None:
    data = load_json(path)
    installed = data.get("installed")
    if not isinstance(installed, dict):
        raise ConfigurationError(
            "OAuth JSON must be a Desktop app credential with an installed object"
        )
    missing = {"client_id", "client_secret", "auth_uri", "token_uri"} - installed.keys()
    if missing:
        raise ConfigurationError(
            "OAuth JSON is missing required fields: " + ", ".join(sorted(missing))
        )


def build_credentials(
    client_secret_path: Path, token_path: Path, no_browser: bool
) -> Any:
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError as exc:
        raise ConfigurationError(
            "Google dependencies are missing. Run: "
            ".venv/bin/pip install -r youtube-uploader/requirements.txt"
        ) from exc

    credentials = None
    if token_path.exists():
        credentials = Credentials.from_authorized_user_file(str(token_path))
    if credentials and credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
    if not credentials or not credentials.valid:
        flow = InstalledAppFlow.from_client_secrets_file(
            str(client_secret_path), [YOUTUBE_UPLOAD_SCOPE]
        )
        credentials = flow.run_local_server(
            host="127.0.0.1",
            port=0,
            authorization_prompt_message=(
                "Open this URL in your browser to authorize Famous Last Stories:\n{url}"
            ),
            success_message=(
                "Authorization complete. You can close this browser tab and return "
                "to Codex."
            ),
            open_browser=not no_browser,
        )
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(credentials.to_json(), encoding="utf-8")
    token_path.chmod(0o600)
    return credentials


def youtube_service(credentials: Any) -> Any:
    try:
        from googleapiclient.discovery import build
    except ImportError as exc:
        raise ConfigurationError("google-api-python-client is not installed") from exc
    return build("youtube", "v3", credentials=credentials, cache_discovery=False)


def video_body(config: UploadConfig) -> dict[str, Any]:
    snippet: dict[str, Any] = {
        "title": config.title,
        "description": config.description,
        "tags": config.tags,
        "categoryId": config.category_id,
    }
    if config.default_language:
        snippet["defaultLanguage"] = config.default_language

    status: dict[str, Any] = {
        "privacyStatus": config.privacy_status,
        "selfDeclaredMadeForKids": config.made_for_kids,
        "containsSyntheticMedia": config.contains_synthetic_media,
    }
    if config.publish_at:
        status["publishAt"] = config.publish_at
    return {"snippet": snippet, "status": status}


def upload_video(service: Any, config: UploadConfig) -> str:
    try:
        from googleapiclient.errors import HttpError
        from googleapiclient.http import MediaFileUpload
    except ImportError as exc:
        raise ConfigurationError("google-api-python-client is not installed") from exc

    media = MediaFileUpload(
        str(config.video),
        chunksize=8 * 1024 * 1024,
        resumable=True,
        mimetype="video/mp4",
    )
    request = service.videos().insert(
        part="snippet,status",
        body=video_body(config),
        media_body=media,
        notifySubscribers=config.notify_subscribers,
    )

    response = None
    retry = 0
    while response is None:
        try:
            progress, response = request.next_chunk()
            if progress:
                print(f"Upload progress: {progress.progress() * 100:.1f}%", flush=True)
        except HttpError as exc:
            if exc.resp.status not in RETRIABLE_STATUS_CODES:
                raise
            retry += 1
            if retry > MAX_RETRIES:
                raise
            sleep_with_backoff(retry, f"YouTube returned HTTP {exc.resp.status}")
        except (OSError, socket.timeout) as exc:
            retry += 1
            if retry > MAX_RETRIES:
                raise
            sleep_with_backoff(retry, str(exc))

    video_id = response.get("id") if response else None
    if not video_id:
        raise RuntimeError("YouTube upload completed without returning a video ID")
    return str(video_id)


def sleep_with_backoff(retry: int, reason: str) -> None:
    delay = random.uniform(0, min(2**retry, 64))
    print(f"Temporary upload error ({reason}); retrying in {delay:.1f}s", flush=True)
    time.sleep(delay)


def upload_thumbnail(service: Any, video_id: str, thumbnail: Path) -> None:
    try:
        from googleapiclient.http import MediaFileUpload
    except ImportError as exc:
        raise ConfigurationError("google-api-python-client is not installed") from exc
    request = service.thumbnails().set(
        videoId=video_id,
        media_body=MediaFileUpload(str(thumbnail), resumable=False),
    )
    request.execute()


def print_plan(config: UploadConfig) -> None:
    print("YouTube upload plan")
    print(f"  Title:       {config.title}")
    print(f"  Video:       {config.video}")
    print(f"  Video size:  {config.video.stat().st_size / (1024 * 1024):.1f} MB")
    print(f"  Thumbnail:   {config.thumbnail or 'none'}")
    print(f"  Visibility:  {config.privacy_status}")
    print(f"  Publish at:  {config.publish_at or 'not scheduled'}")
    print(f"  Tags:        {len(config.tags)}")
    print(f"  Description: {len(config.description)} characters")
    print(f"  AI label:    {config.contains_synthetic_media}")


def confirm_upload() -> bool:
    answer = input("Upload this video to YouTube now? Type UPLOAD to continue: ")
    return answer.strip() == "UPLOAD"


def main() -> int:
    args = parse_args()
    try:
        config = load_config(args.manifest)
        print_plan(config)
        if args.dry_run:
            print("Dry run passed. No network request was made.")
            return 0

        client_secret = args.client_secret.expanduser().resolve()
        token = args.token.expanduser().resolve()
        validate_client_secret(client_secret)
        credentials = build_credentials(client_secret, token, args.no_browser)
        print(f"OAuth token saved securely at {token}")
        if args.authenticate_only:
            return 0

        if not args.yes and not confirm_upload():
            print("Upload cancelled.")
            return 0

        service = youtube_service(credentials)
        video_id = upload_video(service, config)
        print(f"Video uploaded: https://youtu.be/{video_id}")
        if config.thumbnail:
            upload_thumbnail(service, video_id, config.thumbnail)
            print("Custom thumbnail uploaded.")
        print(
            "Reminder: uploads from unaudited API projects may remain private until "
            "the project passes YouTube's API compliance audit."
        )
        return 0
    except (ConfigurationError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

