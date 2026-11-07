"""The owner's exact ASAP phrase changes timing, never release safeguards."""
import importlib.util
from pathlib import Path
from unittest.mock import patch
import unittest

spec = importlib.util.spec_from_file_location(
    'start_posting_literal_fixture', Path(__file__).with_name('test_post_one_more_literal_timing.py'))
F = importlib.util.module_from_spec(spec)
spec.loader.exec_module(F)


class StartPostingLiteralTimingTests(F.PostOneMoreLiteralTimingTests):
    def setUp(self):
        change = patch.object(F, 'INSTRUCTION', 'Start postin asap')
        change.start()
        self.addCleanup(change.stop)
        super().setUp()

    def test_new_instruction_variants_are_not_fabricated_authority(self):
        for phrase in ('start postin asap', 'Start postin asap ', ' Start postin asap',
                       'Start posting asap', 'Start postin', ''):
            with self.subTest(phrase=phrase), self.assertRaises(AssertionError):
                self.validate(request=dict(self.request, userInstruction=phrase))


if __name__ == '__main__':
    unittest.main()
