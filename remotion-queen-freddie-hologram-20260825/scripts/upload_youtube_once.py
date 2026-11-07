#!/usr/bin/env python3
"""Publish the approved Queen/Freddie hologram reel exactly once."""

from __future__ import annotations

import importlib.util
from pathlib import Path


PROJECT = Path(__file__).resolve().parents[1]
WORKSPACE = PROJECT.parent
BASE_SCRIPT = WORKSPACE / "remotion-elvis-way-down" / "scripts" / "upload_youtube_once.py"

spec = importlib.util.spec_from_file_location("fls_guarded_youtube_upload", BASE_SCRIPT)
if spec is None or spec.loader is None:
    raise RuntimeError(f"Could not load guarded uploader: {BASE_SCRIPT}")

uploader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(uploader)

uploader.PROJECT = PROJECT
uploader.WORKSPACE = WORKSPACE
uploader.MANIFEST = PROJECT / "publish" / "youtube-upload.json"
uploader.RECEIPT = PROJECT / "publish" / "youtube-upload-receipt.json"
uploader.TOKEN = WORKSPACE / ".secrets" / "youtube-manage-token.json"
uploader.PLAYLISTS = {
    "Famous Last Stories Shorts": "PLS_rpAVR3Tsw",
}

raise SystemExit(uploader.main())
