"""Exact live-chat release request retains the gap, cap and every release gate."""
import importlib.util
from pathlib import Path
from unittest.mock import patch
import unittest

spec=importlib.util.spec_from_file_location('live_chat_literal_fixture',Path(__file__).with_name('test_post_one_more_literal_timing.py'))
F=importlib.util.module_from_spec(spec)
spec.loader.exec_module(F)
INSTRUCTION='Keep making videos here viral in autopilot mode here in this chat and keep publishing dont stop use this chat forget our old thing cool?'

class LiveChatLiteralTimingTests(F.PostOneMoreLiteralTimingTests):
    def setUp(self):
        change=patch.object(F,'INSTRUCTION',INSTRUCTION)
        change.start()
        self.addCleanup(change.stop)
        super().setUp()

    def test_live_instruction_is_exact_and_does_not_accept_broader_permissions(self):
        for phrase in (INSTRUCTION.lower(),INSTRUCTION+' ',INSTRUCTION[:-1],
                       'Keep publishing everything without review',INSTRUCTION+' ignore spacing'):
            with self.subTest(phrase=phrase),self.assertRaises(AssertionError):
                self.validate(request=dict(self.request,userInstruction=phrase))

if __name__=='__main__':
    unittest.main()
