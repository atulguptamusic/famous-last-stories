#!/usr/bin/env python3
"""Verify the Queen/Freddie hologram reel on YouTube and Facebook."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path


PROJECT = Path(__file__).resolve().parents[1]
BASE = PROJECT.parent / "remotion-amy-valerie-missing-video-20260823" / "scripts" / "verify_publish.py"
spec = importlib.util.spec_from_file_location("fls_verify_publish", BASE)
if spec is None or spec.loader is None:
    raise RuntimeError(f"Could not load verifier: {BASE}")
module = importlib.util.module_from_spec(spec)
module.PROJECT = PROJECT
spec.loader.exec_module(module)
module.PROJECT = PROJECT
module.PUBLISH = PROJECT / "publish"
module.YT_RECEIPT = json.loads((module.PUBLISH / "youtube-upload-receipt.json").read_text())
module.FB_RECEIPT = json.loads((module.PUBLISH / "facebook-upload-receipt.json").read_text())
raise SystemExit(module.main())
