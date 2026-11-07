"""Saved-session recovery must select one exact CLI session, offline."""
import importlib.util
from pathlib import Path
import unittest

BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('worker_resume_control', BASE / 'scripts/control.py')
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)


class WorkerCliResumeTests(unittest.TestCase):
    def test_resume_selects_exact_session_and_preserves_schema(self):
        session = '01a12edb-93a3-7e23-9c0e-94dee622361e'
        cmd = C._worker_command('gpt-6.1-sol', 'high', Path('/tmp/result.json'),
                                Path('/tmp/schema.json'), resume_session=session)
        self.assertEqual(cmd[-2:], [session, '-'])
        self.assertIn('resume', cmd)
        self.assertEqual(cmd[cmd.index('--output-schema') + 1], '/tmp/schema.json')
        # Resume's subparser does not accept workdir or sandbox options.
        self.assertLess(cmd.index('-C'), cmd.index('exec'))
        self.assertLess(cmd.index('--sandbox'), cmd.index('exec'))
        self.assertNotIn('--last', cmd)

    def test_ambiguous_or_injected_resume_targets_are_rejected(self):
        for target in ('--last', 'last', '', '01a12edb-93a3-7e23-9c0e-94dee622361e --last', None):
            if target is None:
                continue
            with self.subTest(target=target), self.assertRaises(AssertionError):
                C._worker_command('gpt-6.1-sol', 'high', '/tmp/result.json', resume_session=target)

    def test_normal_review_remains_read_only_without_resume(self):
        cmd = C._worker_command('gpt-6.1-sol', 'medium', '/tmp/review.json', readonly=True)
        self.assertEqual(cmd[cmd.index('--sandbox') + 1], 'read-only')
        self.assertNotIn('resume', cmd)
        self.assertEqual(cmd[-1], '-')


if __name__ == '__main__':
    unittest.main()
