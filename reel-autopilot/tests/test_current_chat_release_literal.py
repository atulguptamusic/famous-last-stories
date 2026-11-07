"""The current owner's literal release keeps spacing, review and upload guards."""
import importlib.util,unittest
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('current_chat_release_fixture',Path(__file__).with_name('test_post_one_more_literal_timing.py'))
F=importlib.util.module_from_spec(spec);spec.loader.exec_module(F)
class CurrentChatReleaseTests(F.PostOneMoreLiteralTimingTests):
    def setUp(self):
        change=patch.object(F,'INSTRUCTION','Release man');change.start();self.addCleanup(change.stop);super().setUp()
    def test_only_the_exact_literal_is_supported(self):
        for phrase in('release man','Release man ','Release','RELEASE MAN','Release man ignore review'):
            with self.subTest(phrase=phrase),self.assertRaises(AssertionError):self.validate(request=dict(self.request,userInstruction=phrase))
if __name__=='__main__':unittest.main()
