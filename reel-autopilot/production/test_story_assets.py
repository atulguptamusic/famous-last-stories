"""Offline frame-map and derivative integrity tests; no uploads or services."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location(
    "story_assets_under_test", Path(__file__).resolve().parents[1] / "scripts/story_assets.py")
assets = importlib.util.module_from_spec(spec)
spec.loader.exec_module(assets)


def metadata(frames=4050, fps="30"):
    seconds = float(frames / assets.Fraction(fps))
    return {"frames": frames, "fps": fps, "width": 1080, "height": 1920,
            "sampleRate": 48000, "channels": 2, "duration": seconds,
            "audioDuration": seconds, "videoDuration": seconds}


class StoryFrameMapTests(unittest.TestCase):
    def test_balanced_exact_frames_without_short_tail(self):
        for count in (1801, 1803, 1830, 3543, 4050):
            with self.subTest(frames=count):
                meta = metadata(count)
                parts = assets._plan(meta, 60)
                self.assertEqual(sum(p["frameCount"] for p in parts), count)
                self.assertEqual(parts[0]["startFrame"], 0)
                self.assertEqual(parts[-1]["endFrame"], count)
                self.assertTrue(all(3 <= p["frameCount"] / 30 <= 59 for p in parts))
                for left, right in zip(parts, parts[1:]):
                    self.assertEqual(left["endFrame"], right["startFrame"])
                    self.assertEqual(left["endSeconds"], right["startSeconds"])
        self.assertEqual([p["frameCount"] for p in assets._plan(metadata(4050), 60)],
                         [1350, 1350, 1350])

    def test_fractional_frame_rate_uses_exact_integral_frame_mapping(self):
        meta = metadata(4050, "30000/1001")
        parts = assets._plan(meta, 60)
        assets._check_plan(parts, meta)
        self.assertEqual(parts[-1]["endSeconds"], meta["videoDuration"])

    def test_missing_tail_and_gap_are_rejected(self):
        meta = metadata()
        parts = assets._plan(meta, 60)
        with self.assertRaisesRegex(ValueError, "tail"):
            assets._check_plan(parts[:-1], meta)
        parts[1]["startFrame"] += 1
        with self.assertRaisesRegex(ValueError, "gap"):
            assets._check_plan(parts, meta)


class StoryPreparationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="offline-story-assets-")
        self.root = Path(self.tmp.name)
        self.source = self.root / "approved.mp4"
        self.source.write_bytes(b"immutable approved reel bytes")
        self.approved_sha = assets._sha(self.source)
        self.stage = self.root / "staging"
        self.stage.mkdir()
        self.meta = metadata()
        self.encode_calls = []
        self.probe_patch = patch.object(assets, "_probe", side_effect=self.probe)
        self.decode_patch = patch.object(assets, "_decode")
        self.stage_patch = patch.object(assets, "_staging", return_value=self.stage)
        self.capacity_patch = patch.object(assets, "_check_capacity", return_value=16 * 1024 * 1024)
        self.encode_patch = patch.object(assets, "_encode", side_effect=self.encode)
        self.probe_mock = self.probe_patch.start()
        self.decode_mock = self.decode_patch.start()
        self.stage_mock = self.stage_patch.start()
        self.capacity_mock = self.capacity_patch.start()
        self.encode_mock = self.encode_patch.start()
        self.addCleanup(self.tmp.cleanup)
        for p in (self.probe_patch, self.decode_patch, self.stage_patch,
                  self.capacity_patch, self.encode_patch):
            self.addCleanup(p.stop)

    def probe(self, path):
        if Path(path) == self.source:
            return dict(self.meta)
        return json.loads(Path(path).read_text())

    def encode(self, source, destination, part, source_meta, byte_budget):
        self.encode_calls.append(part["index"])
        destination.write_text(json.dumps(metadata(part["frameCount"], source_meta["fps"])))

    def prepare(self):
        return assets.prepare_story_assets(self.source, self.approved_sha, self.stage)

    def test_sixty_seconds_returns_original_without_host_mutation(self):
        self.meta = metadata(1800)
        result = self.prepare()
        self.assertEqual(result[0]["file"], str(self.source))
        self.assertEqual(result[0]["sha256"], self.approved_sha)
        self.assertEqual(result[0]["frameCount"], 1800)
        self.assertEqual(result[0]["approvedSha256"], self.approved_sha)
        self.encode_mock.assert_not_called()
        self.stage_mock.assert_not_called()
        self.capacity_mock.assert_not_called()
        self.decode_mock.assert_called_once_with(self.source)
        self.assertEqual(assets._sha(self.source), self.approved_sha)

    def test_long_video_is_bound_to_original_and_manifest_resumes_without_encode(self):
        parts = self.prepare()
        self.assertEqual(self.encode_calls, [1, 2, 3])
        self.assertEqual([p["frameCount"] for p in parts], [1350] * 3)
        self.assertTrue(all(p["approvedSha256"] == self.approved_sha for p in parts))
        saved = json.loads((self.stage / "story-assets.json").read_text())
        self.assertEqual(saved["status"], "COMPLETE")
        self.assertEqual(len(saved["inputsSha256"]), 64)
        self.encode_calls.clear()
        self.assertEqual(self.prepare(), parts)
        self.assertEqual(self.encode_calls, [])
        self.assertEqual(assets._sha(self.source), self.approved_sha)

    def test_interrupted_derivation_resumes_only_after_verified_prefix(self):
        def interrupt(source, destination, part, source_meta, budget):
            if part["index"] == 2:
                destination.write_bytes(b"incomplete")
                raise RuntimeError("mock interruption")
            self.encode(source, destination, part, source_meta, budget)
        self.encode_mock.side_effect = interrupt
        with self.assertRaisesRegex(RuntimeError, "interruption"):
            self.prepare()
        saved = json.loads((self.stage / "story-assets.json").read_text())
        self.assertEqual(saved["status"], "PREPARING")
        self.assertEqual(len(saved["parts"]), 1)
        self.assertEqual(list(self.stage.glob("*.partial.mp4")), [])
        self.encode_calls.clear()
        self.encode_mock.side_effect = self.encode
        parts = self.prepare()
        self.assertEqual(self.encode_calls, [2, 3])
        self.assertEqual(sum(p["frameCount"] for p in parts), 4050)

    def test_approved_hash_mismatch_has_no_media_or_filesystem_effects(self):
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            assets.prepare_story_assets(self.source, "f" * 64, self.stage)
        self.probe_mock.assert_not_called()
        self.decode_mock.assert_not_called()
        self.encode_mock.assert_not_called()
        self.stage_mock.assert_not_called()
        self.assertEqual(list(self.stage.iterdir()), [])

    def test_saved_derivative_hash_mismatch_cannot_trigger_reencode(self):
        parts = self.prepare()
        Path(parts[0]["file"]).write_bytes(b"tampered")
        self.encode_calls.clear()
        with self.assertRaisesRegex(ValueError, "hash/path mismatch"):
            self.prepare()
        self.assertEqual(self.encode_calls, [])

    def test_complete_manifest_missing_tail_fails_closed(self):
        self.prepare()
        path = self.stage / "story-assets.json"
        saved = json.loads(path.read_text())
        saved["parts"] = saved["parts"][:-1]
        path.write_text(json.dumps(saved))
        self.encode_calls.clear()
        with self.assertRaisesRegex(ValueError, "tail"):
            self.prepare()
        self.assertEqual(self.encode_calls, [])

    def test_wrong_dimensions_fails_before_return_or_manifest_commit(self):
        def wrong(source, destination, part, source_meta, budget):
            self.encode(source, destination, part, source_meta, budget)
            meta = json.loads(destination.read_text())
            meta["width"] = 720
            destination.write_text(json.dumps(meta))
        self.encode_mock.side_effect = wrong
        with self.assertRaisesRegex(ValueError, "width"):
            self.prepare()
        saved = json.loads((self.stage / "story-assets.json").read_text())
        self.assertEqual(saved["parts"], [])
        self.assertFalse((self.stage / "part-001.mp4").exists())

    def test_lost_frames_fails_before_return(self):
        def missing(source, destination, part, source_meta, budget):
            self.encode(source, destination, part, source_meta, budget)
            destination.write_text(json.dumps(metadata(part["frameCount"] - 1)))
        self.encode_mock.side_effect = missing
        with self.assertRaisesRegex(ValueError, "lost or duplicated"):
            self.prepare()


class StorySafetyTests(unittest.TestCase):
    def test_low_ram_or_shared_memory_fails_without_starting_media_process(self):
        for ram_kib, shm_bytes in ((64 * 1024, 2 * 1024 ** 3),
                                   (2 * 1024 ** 2, 64 * 1024 ** 2)):
            with self.subTest(ram_kib=ram_kib, shm_bytes=shm_bytes):
                with patch.object(assets.Path, "read_text", return_value=f"MemAvailable: {ram_kib} kB\n"), \
                     patch.object(assets.shutil, "disk_usage", return_value=Mock(free=shm_bytes)), \
                     patch.object(assets, "_run") as run:
                    with self.assertRaisesRegex(RuntimeError, "Insufficient free RAM"):
                        assets._check_capacity(Path("/dev/shm/mock-owned-staging"), 1024)
                    run.assert_not_called()

    def test_disk_staging_is_rejected_without_creating_directory(self):
        with tempfile.TemporaryDirectory(prefix="offline-story-safety-") as tmp:
            path = Path(tmp) / "not-created"
            with self.assertRaisesRegex(ValueError, "beneath /dev/shm"):
                assets._staging(path, "a" * 64)
            self.assertFalse(path.exists())

    def test_cpu_commands_have_thread_one_and_no_network(self):
        source, dest = Path("/tmp/mock-source.mp4"), Path("/tmp/mock-part.mp4")
        part = assets._plan(metadata(), 60)[0]
        with patch.object(assets, "_run") as run:
            assets._encode(source, dest, part, metadata(), 1024)
            args = run.call_args.args[0]
            self.assertEqual(args[args.index("-filter_complex_threads") + 1], "1")
            self.assertEqual(args[args.index("-threads") + 1], "1")
            self.assertIn("start_frame=0:end_frame=1350", args[args.index("-filter_complex") + 1])
            self.assertNotIn("-shortest", args)
            self.assertFalse(any("https://" in a or "http://" in a for a in args))
            run.assert_called_once()

    def test_probe_rejects_invalid_source_parameters(self):
        base = {"streams": [
            {"codec_type": "video", "codec_name": "h264", "pix_fmt": "yuv420p",
             "avg_frame_rate": "30/1", "r_frame_rate": "30/1", "nb_read_frames": "1800",
             "width": 1080, "height": 1920, "duration": "60"},
            {"codec_type": "audio", "codec_name": "aac", "sample_rate": "48000",
             "channels": 2, "duration": "60"}], "format": {"duration": "60"}}
        for field, value in (("width", 1920), ("r_frame_rate", "60/1"), ("pix_fmt", "yuv444p")):
            with self.subTest(field=field):
                bad = json.loads(json.dumps(base))
                bad["streams"][0][field] = value
                with patch.object(assets, "_run", return_value=json.dumps(bad)):
                    with self.assertRaisesRegex(ValueError, "portrait"):
                        assets._probe(Path("/tmp/mock-source.mp4"))
        bad = json.loads(json.dumps(base))
        bad["streams"][1]["duration"] = "57"
        with patch.object(assets, "_run", return_value=json.dumps(bad)):
            with self.assertRaisesRegex(ValueError, "inconsistent"):
                assets._probe(Path("/tmp/mock-source.mp4"))


if __name__ == "__main__":
    unittest.main()
