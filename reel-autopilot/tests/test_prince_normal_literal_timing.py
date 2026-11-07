"""The exact Prince release instruction preserves normal publication limits."""
import importlib.util
from pathlib import Path
from unittest.mock import patch
import unittest

spec=importlib.util.spec_from_file_location('prince_normal_literal_fixture',Path(__file__).with_name('test_post_one_more_literal_timing.py'))
F=importlib.util.module_from_spec(spec);spec.loader.exec_module(F)
INSTRUCTION='post another in same way make somehting prince related and then keep posting in same way'


class PrinceNormalLiteralTimingTests(F.PostOneMoreLiteralTimingTests):
    def setUp(self):
        change=patch.object(F,'INSTRUCTION',INSTRUCTION);change.start();self.addCleanup(change.stop)
        super().setUp()

    def test_edited_instructions_are_not_fabricated_authority(self):
        for phrase in (INSTRUCTION+' ',INSTRUCTION.upper(),INSTRUCTION.replace('somehting','something'), 'try one', ''):
            with self.subTest(phrase=phrase),self.assertRaises(AssertionError):
                self.validate(request=dict(self.request,userInstruction=phrase))


if __name__=='__main__':unittest.main()
