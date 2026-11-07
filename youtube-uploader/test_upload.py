import json
import tempfile
import unittest
from pathlib import Path

from upload import ConfigurationError, load_config, validate_client_secret


class UploadConfigTests(unittest.TestCase):
    def test_loads_minimal_private_upload(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            video = root / "video.mp4"
            video.write_bytes(b"video")
            manifest = root / "upload.json"
            manifest.write_text(
                json.dumps(
                    {
                        "video": "video.mp4",
                        "title": "A valid title",
                        "privacy_status": "private",
                    }
                ),
                encoding="utf-8",
            )

            config = load_config(manifest)

            self.assertEqual(config.video, video)
            self.assertEqual(config.privacy_status, "private")
            self.assertFalse(config.notify_subscribers)

    def test_rejects_non_private_scheduled_upload(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "video.mp4").write_bytes(b"video")
            manifest = root / "upload.json"
            manifest.write_text(
                json.dumps(
                    {
                        "video": "video.mp4",
                        "title": "A valid title",
                        "privacy_status": "public",
                        "publish_at": "2099-01-01T00:00:00Z",
                    }
                ),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ConfigurationError, "requires"):
                load_config(manifest)

    def test_requires_desktop_client_secret(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "client.json"
            path.write_text(json.dumps({"web": {}}), encoding="utf-8")

            with self.assertRaisesRegex(ConfigurationError, "Desktop app"):
                validate_client_secret(path)


if __name__ == "__main__":
    unittest.main()

