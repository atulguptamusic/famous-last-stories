# Famous Last Stories YouTube Uploader

This tool uploads a rendered video, metadata, and a custom thumbnail through the
YouTube Data API. Uploads default to private and require an explicit confirmation.

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r youtube-uploader/requirements.txt
```

Store the downloaded **Desktop app** OAuth JSON at:

```text
.secrets/youtube-client-secret.json
```

The OAuth token is written to `.secrets/youtube-token.json`. Both paths are
ignored by Git.

## Validate

```bash
.venv/bin/python youtube-uploader/upload.py --dry-run
```

## Authorize

```bash
.venv/bin/python youtube-uploader/upload.py --authenticate-only
```

For a terminal that cannot open a browser:

```bash
.venv/bin/python youtube-uploader/upload.py --authenticate-only --no-browser
```

Open the printed URL in a browser on the same computer, approve access with the
Google account that owns the intended YouTube channel, and return to the terminal.

## Upload

```bash
.venv/bin/python youtube-uploader/upload.py
```

Type `UPLOAD` at the confirmation prompt. To use another video, copy
`youtube-uploader/kurt-cobain.json`, update its paths and metadata, and pass it as
the first argument.

New unaudited API projects may be restricted to private uploads. Keep the
manifest set to `private` until the OAuth project has passed YouTube's API
compliance audit.
