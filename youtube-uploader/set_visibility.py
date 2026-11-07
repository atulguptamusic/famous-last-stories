#!/usr/bin/env python3
"""Change an uploaded YouTube video's visibility with the required OAuth scope."""

from __future__ import annotations

import argparse
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build


ROOT = Path(__file__).resolve().parents[1]
CLIENT_SECRET = ROOT / ".secrets" / "youtube-client-secret.json"
TOKEN = ROOT / ".secrets" / "youtube-manage-token.json"
SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]


def credentials(no_browser: bool) -> Credentials:
    value = None
    if TOKEN.exists():
        value = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
    if value and value.expired and value.refresh_token:
        value.refresh(Request())
    if not value or not value.valid or not value.has_scopes(SCOPES):
        flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET), SCOPES)
        value = flow.run_local_server(
            host="127.0.0.1",
            port=0,
            open_browser=not no_browser,
            authorization_prompt_message="Open this URL to authorize YouTube visibility changes:\n{url}",
            success_message="Authorization complete. You can close this tab.",
        )
    TOKEN.write_text(value.to_json(), encoding="utf-8")
    TOKEN.chmod(0o600)
    return value


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("video_id")
    parser.add_argument("visibility", choices=("private", "unlisted", "public"))
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    service = build(
        "youtube",
        "v3",
        credentials=credentials(args.no_browser),
        cache_discovery=False,
    )
    response = service.videos().update(
        part="status",
        body={
            "id": args.video_id,
            "status": {
                "privacyStatus": args.visibility,
                "selfDeclaredMadeForKids": False,
                "containsSyntheticMedia": False,
                "embeddable": True,
                "publicStatsViewable": True,
                "license": "youtube",
            },
        },
    ).execute()
    status = response["status"]
    print(
        {
            "videoId": response["id"],
            "privacyStatus": status["privacyStatus"],
            "selfDeclaredMadeForKids": status.get("selfDeclaredMadeForKids"),
            "containsSyntheticMedia": status.get("containsSyntheticMedia"),
        }
    )


if __name__ == "__main__":
    main()
