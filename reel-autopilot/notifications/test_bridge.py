import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("bridge", Path(__file__).with_name("bridge.py"))
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


class BridgeTests(unittest.TestCase):
    def test_verified_jordan_gate_records_event_without_codex_send(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);binary=root/'codex';binary.touch();gate=root/'channel.json';config=root/'config.json'
            config.write_text(json.dumps({'enabled':True,'thread_id':'01a10121-33f4-71d2-a803-a2b4f65bcac9','codex_binary':str(binary),'reporting_channel_file':str(gate)}))
            gate.write_text(json.dumps({'primary':'jordan','jordanDeliveryEnabled':True,'confirmedScheduleIds':['verified-fixture-only'],'verifiedAt':'2026-10-03T10:00:00+00:00','jordanThreadId':'jordan-fixture'}))
            def must_not_send(*a,**k):raise AssertionError('Duplicate Codex notification must not be sent')
            event={'event_id':'jordan-fixture','kind':'daily_summary','summary':'Verified fixture report'}
            with patch.object(bridge,'BASE',root):
                result=bridge.enqueue(event,config,root/'state',runner=must_not_send)
                second=bridge.enqueue(event,config,root/'state',runner=must_not_send)
            self.assertEqual(result['status'],'pending_jordan');self.assertFalse(result['delivery_confirmed'])
            self.assertEqual(json.loads(Path(result['receipt']).read_text())['event'],dict(event,links=[],reports=[]))
            self.assertEqual(second['status'],'duplicate_suppressed')
    def test_unverified_jordan_gate_preserves_codex_reporting(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);binary=root/'codex';binary.touch();gate=root/'channel.json';config=root/'config.json'
            config.write_text(json.dumps({'enabled':True,'thread_id':'01a10121-33f4-71d2-a803-a2b4f65bcac9','codex_binary':str(binary),'reporting_channel_file':str(gate)}))
            gate.write_text(json.dumps({'primary':'jordan','jordanDeliveryEnabled':True,'confirmedScheduleIds':[],'verifiedAt':None}))
            calls=[]
            def send(args,**k):calls.append(args);return subprocess.CompletedProcess(args,0,'','')
            with patch.object(bridge,'BASE',root):
                result=bridge.enqueue({'event_id':'not-verified','kind':'attention','summary':'Fixture'},config,root/'state',runner=send)
            self.assertEqual(result['status'],'queued');self.assertEqual(len(calls),1)
    def test_rejects_credentials_and_remote_destinations(self):
        base = {"event_id": "test", "kind": "attention", "summary": "A publication needs review."}
        for value in [dict(base, summary="access_token=secret"), dict(base, links=["https://evil.test/upload"]),
                      dict(base, links=["https://www.youtube.com/watch?v=token"]), dict(base, reports=["/etc/passwd"])]:
            with self.assertRaises(ValueError):
                bridge.validate_event(value)

    def test_suppresses_repeat_and_ambiguous_queue(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            binary = root / "codex"
            binary.touch()
            config = root / "config.json"
            config.write_text(json.dumps({"enabled": True, "thread_id": "01a10121-33f4-71d2-a803-a2b4f65bcac9", "codex_binary": str(binary)}))
            event = {"event_id": "one", "kind": "daily_summary", "summary": "Two reels published."}
            calls = []
            def ambiguous(*args, **kwargs):
                calls.append(args)
                raise subprocess.TimeoutExpired(args[0], 45)
            with patch.object(bridge, "BASE", root):
                first = bridge.enqueue(event, config, root / "state", runner=ambiguous)
                second = bridge.enqueue(event, config, root / "state", runner=ambiguous)
            self.assertEqual(first["status"], "unknown")
            self.assertEqual(second["status"], "duplicate_suppressed")
            self.assertEqual(len(calls), 1)

    def test_success_means_queued_not_delivered(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            binary = root / "codex"
            binary.touch()
            config = root / "config.json"
            config.write_text(json.dumps({"enabled": True, "thread_id": "01a10121-33f4-71d2-a803-a2b4f65bcac9", "codex_binary": str(binary)}))
            event = {"event_id": "two", "kind": "setup", "summary": "Notification transport test."}
            captured = []
            def successful(args, **kwargs):
                captured.append(args)
                return subprocess.CompletedProcess(args, 0, "", "")
            with patch.object(bridge, "BASE", root):
                result = bridge.enqueue(event, config, root / "state", runner=successful)
            self.assertEqual(result["status"], "queued")
            self.assertFalse(result["delivery_confirmed"])
            self.assertIn("Do not create, render, upload, repost", captured[0][-1])
            self.assertEqual(captured[0][1], "queue")


if __name__ == "__main__":
    unittest.main()
