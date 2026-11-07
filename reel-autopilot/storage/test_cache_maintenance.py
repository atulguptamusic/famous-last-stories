import contextlib
import errno
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('cache_maintenance_test', Path(__file__).with_name('cache_maintenance.py'))
B = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(B)


class CacheMaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.base = self.root / '.npm/_cacache'
        (self.base / 'content-v2').mkdir(parents=True)
        self.file = self.base / 'content-v2/a'
        self.file.write_bytes(b'regenerable download cache')
        self.real_now = time.time()
        self.clock = self.real_now + 3 * 86400
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        for name, value in [('BASE', self.base), ('AUDIT_DIR', self.root / 'audits')]:
            self.stack.enter_context(patch.object(B, name, value))
        self.stack.enter_context(patch.object(B.time, 'time', side_effect=lambda: self.clock))
        self.stack.enter_context(patch.object(B.H, 'canonical_idle_guards', side_effect=contextlib.nullcontext))
        self.process = self.stack.enter_context(patch.object(B, 'process_check', return_value={'idle': True}))

    def result(self, **kwargs):
        value = B.run(**kwargs)
        self.assertEqual(value, json.loads(Path(value['receipt']).read_text()))
        return value

    def test_default_dry_run_has_fresh_audit_and_no_replay(self):
        first, second = self.result(), self.result()
        self.assertEqual(first['status'], 'DRY_RUN')
        self.assertNotEqual(first['receipt'], second['receipt'])
        proposal = json.loads(Path(first['proposal']).read_text())
        self.assertEqual(proposal['files'][0]['signature']['ino'], self.file.stat().st_ino)
        self.assertEqual(self.file.read_bytes(), b'regenerable download cache')
        self.assertEqual(first['removedFileCount'], 0)

    def test_only_download_files_removed_and_directory_roots_retained(self):
        protected = []
        for rel in ['node_modules/package.js', '.npm/_npx/cli.js', '.npm/auth/token', 'sessions/state', 'oldQA/proof', 'rawmedia/source.mp4']:
            p = self.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b'protected')
            protected.append(p)
        for name in ('index-v5', 'tmp'):
            (self.base / name).mkdir()
        value = self.result(apply=True)
        self.assertEqual(value['status'], 'REMOVED')
        self.assertEqual(value['removedFileCount'], 1)
        self.assertFalse(self.file.exists())
        self.assertTrue(all((self.base / name).is_dir() for name in B.DATA_ROOTS))
        self.assertTrue(all(p.read_bytes() == b'protected' for p in protected))

    def test_recent_mtime_or_ctime_skipped(self):
        self.clock = self.real_now
        os.utime(self.file, (self.real_now - 864000, self.real_now - 864000))
        self.assertEqual(self.result(apply=True)['status'], 'SKIPPED')
        self.assertTrue(self.file.exists())
        self.clock = self.real_now + 3 * 86400
        os.utime(self.file, (self.clock, self.clock))
        self.assertEqual(self.result(apply=True)['status'], 'SKIPPED')

    def test_hardlink_and_symlink_hold(self):
        os.link(self.file, self.root / 'alias')
        self.assertEqual(self.result(apply=True)['status'], 'HOLD')
        (self.root / 'alias').unlink()
        (self.base / 'content-v2/link').symlink_to(self.file)
        self.assertEqual(self.result(apply=True)['status'], 'HOLD')
        self.assertTrue(self.file.exists())

    def test_batch_limits_bound_count_and_bytes(self):
        for i in range(5):
            (self.base / 'content-v2' / str(i)).write_bytes(b'x' * 100)
        with patch.object(B, 'MAX_FILES', 2):
            value = self.result()
            self.assertEqual(len(json.loads(Path(value['proposal']).read_text())['files']), 2)
        with patch.object(B, 'MAX_BYTES', 4096):
            rows = B.inventory()
            self.assertLessEqual(sum(r['allocatedBytes'] for r in rows), 4096)
            self.assertLessEqual(sum(r['signature']['size'] for r in rows), 4096)

    def test_existing_writer_blocks_whole_set(self):
        other = self.base / 'content-v2/b'
        other.write_bytes(b'other')
        with other.open('ab'):
            value = self.result(apply=True)
        self.assertEqual(value['status'], 'HOLD')
        self.assertIn('existing writer', value['reason'])
        self.assertEqual(value['removedFileCount'], 0)
        self.assertTrue(self.file.exists() and other.exists())

    def test_real_writer_lease_break_prevents_first_unlink(self):
        original, children = B._check_row, []
        attempted = False
        def writer_attempt(row, guard):
            nonlocal attempted
            if not attempted:
                attempted = True
                child = subprocess.Popen([sys.executable, '-c',
                    'import os,sys; fd=os.open(sys.argv[1],os.O_WRONLY); os.close(fd)', str(self.file)])
                children.append(child)
                deadline = time.monotonic() + 5
                while not guard.break_requested and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertTrue(guard.break_requested, 'Real writer must request a kernel lease break')
            return original(row, guard)
        try:
            with patch.object(B, '_check_row', side_effect=writer_attempt):
                value = self.result(apply=True)
            self.assertEqual(value['status'], 'HOLD')
            self.assertIn('lease break', value['reason'])
            self.assertEqual(value['removedFileCount'], 0)
            self.assertEqual(self.file.read_bytes(), b'regenerable download cache')
        finally:
            for child in children:
                child.wait(timeout=5)

    def test_replaced_snapshot_path_is_preserved(self):
        original, displaced = B.H.guarded_files, self.root / 'displaced'
        @contextlib.contextmanager
        def replace_before_leases(paths):
            paths = list(paths)
            self.file.rename(displaced)
            self.file.write_bytes(b'replacement, never selected')
            with original(paths) as guard:
                yield guard
        with patch.object(B.H, 'guarded_files', replace_before_leases):
            value = self.result(apply=True)
        self.assertEqual(value['status'], 'HOLD')
        self.assertEqual(value['removedFileCount'], 0)
        self.assertEqual(self.file.read_bytes(), b'replacement, never selected')
        self.assertEqual(displaced.read_bytes(), b'regenerable download cache')

    def test_replacement_during_inventory_stat_cannot_authorize_recent_file(self):
        original = B.Path.lstat
        replaced = False
        displaced = self.root / 'displaced-during-inventory'
        def replace_after_stat(path, *args, **kwargs):
            nonlocal replaced
            s = original(path, *args, **kwargs)
            if path == self.file and not replaced:
                replaced = True
                self.file.rename(displaced)
                self.file.write_bytes(b'recent replacement must survive')
                os.utime(self.file, (self.clock, self.clock))
            return s
        with patch.object(B.Path, 'lstat', replace_after_stat):
            value = self.result(apply=True)
        self.assertEqual(value['status'], 'HOLD')
        self.assertEqual(value['removedFileCount'], 0)
        self.assertEqual(self.file.read_bytes(), b'recent replacement must survive')
        self.assertTrue(displaced.exists())

    def test_parent_symlink_swap_is_preserved(self):
        original, moved, outside = B.save, self.base / 'moved', self.root / 'outside'
        outside.mkdir()
        victim = outside / 'a'
        victim.write_bytes(b'outside protected')
        def swap(path, value, **kwargs):
            original(path, value, **kwargs)
            if Path(path).name == 'proposal.json':
                (self.base / 'content-v2').rename(moved)
                (self.base / 'content-v2').symlink_to(outside, target_is_directory=True)
        with patch.object(B, 'save', side_effect=swap):
            value = self.result(apply=True)
        self.assertEqual(value['status'], 'HOLD')
        self.assertEqual(victim.read_bytes(), b'outside protected')
        self.assertTrue((moved / 'a').exists())

    def test_partial_unlink_failure_keeps_durable_progress_and_remaining_files(self):
        other = self.base / 'content-v2/b'
        other.write_bytes(b'second')
        original = B.os.unlink
        def fail_second(path, *args, **kwargs):
            if path == 'b' and 'dir_fd' in kwargs:
                raise OSError(errno.EIO, 'injected second unlink failure')
            return original(path, *args, **kwargs)
        with patch.object(B.os, 'unlink', side_effect=fail_second):
            value = self.result(apply=True)
        self.assertEqual(value['status'], 'HOLD')
        self.assertEqual(value['removedFileCount'], 1)
        self.assertEqual([p['status'] for p in value['paths']], ['REMOVED', 'UNLINK_STARTED'])
        self.assertFalse(self.file.exists())
        self.assertEqual(other.read_bytes(), b'second')
        self.assertTrue(Path(value['proposal']).is_file())

    def test_package_activity_after_leases_blocks_all_unlinks(self):
        self.process.side_effect = [{'idle': True}, ValueError('Visible package manager is active')]
        value = self.result(apply=True)
        self.assertEqual(value['status'], 'HOLD')
        self.assertEqual(value['removedFileCount'], 0)
        self.assertTrue(self.file.exists())

    def test_proposal_write_failure_preserves_every_cache_file(self):
        original = B.save
        def fail_proposal(path, value, **kwargs):
            if Path(path).name == 'proposal.json':
                raise OSError(errno.ENOSPC, 'injected audit full')
            return original(path, value, **kwargs)
        with patch.object(B, 'save', side_effect=fail_proposal):
            value = self.result(apply=True)
        self.assertEqual(value['status'], 'HOLD')
        self.assertEqual(value['removedFileCount'], 0)
        self.assertTrue(self.file.exists())

    def test_busy_canonical_guard_preserves_files(self):
        with patch.object(B.H, 'canonical_idle_guards', side_effect=ValueError('Canonical producer lock is busy')):
            value = self.result(apply=True)
        self.assertEqual(value['status'], 'HOLD')
        self.assertEqual(value['removedFileCount'], 0)
        self.assertTrue(self.file.exists())
        self.process.assert_not_called()

    def test_package_start_after_proposal_preserves_files(self):
        self.process.side_effect = [{'idle': True}, {'idle': True}, ValueError('npm started before unlink')]
        value = self.result(apply=True)
        self.assertEqual(value['status'], 'HOLD')
        self.assertEqual(value['paths'][0]['status'], 'UNLINK_STARTED')
        self.assertTrue(self.file.exists())

    def test_caller_lock_fds_are_exact_and_retain_all_four_locks(self):
        state = self.root / 'state'
        state.mkdir()
        handles = {}
        with contextlib.ExitStack() as stack:
            for name in B.LOCK_NAMES:
                handle = stack.enter_context((state / (name + '.lock')).open('a+'))
                handles[name] = handle.fileno()
            with patch.object(B, 'A', self.root), B.idle_guards(handles):
                for name in B.LOCK_NAMES:
                    with (state / (name + '.lock')).open('a+') as competitor:
                        with self.assertRaises(BlockingIOError):
                            B.fcntl.flock(competitor, B.fcntl.LOCK_EX | B.fcntl.LOCK_NB)
            with patch.object(B, 'A', self.root):
                with self.assertRaisesRegex(ValueError, 'All four'):
                    with B.idle_guards({'producer': handles['producer']}):
                        pass


class ProcessCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.proc = Path(self.tmp.name)
        self.pid = self.proc / '999999'
        (self.pid / 'fd').mkdir(parents=True)
        (self.pid / 'fdinfo').mkdir()
        self.patch = patch.object(B, 'PROC_ROOT', self.proc)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.metadata(['node', '/srv/worker.js'], 'node')

    def metadata(self, args, comm):
        (self.pid / 'cmdline').write_bytes(b'\0'.join(s.encode() for s in args) + b'\0')
        (self.pid / 'comm').write_text(comm + '\n')

    def test_package_titles_and_node_scripts_hold(self):
        for args, comm in [(['npm install'], 'node'), (['node', '/srv/worker.js'], 'npm install'),
                           (['node', '--no-warnings', '/usr/bin/npx'], 'node'),
                           (['node', '-r', 'dotenv/config', '/opt/pnpm/pnpm.cjs'], 'node'),
                           (['yarn', 'install'], 'yarn')]:
            with self.subTest(args=args):
                self.metadata(args, comm)
                with self.assertRaisesRegex(ValueError, 'package manager'):
                    B.process_check()

    def test_unreadable_same_uid_metadata_holds(self):
        original = B._read_bounded
        def unreadable(path, *args):
            if path.name == 'cmdline':
                raise PermissionError('injected unreadable same-UID process')
            return original(path, *args)
        with patch.object(B, '_read_bounded', side_effect=unreadable):
            with self.assertRaisesRegex(ValueError, 'Unreadable same-UID'):
                B.process_check()

    def test_cache_writer_and_unreadable_fdinfo_hold(self):
        (self.pid / 'fd/3').symlink_to(B.BASE / 'content-v2/blob')
        (self.pid / 'fdinfo/3').write_text('flags:\t0100001\n')
        with self.assertRaisesRegex(ValueError, 'cache writer'):
            B.process_check()
        original = B._read_bounded
        def unreadable(path, *args):
            if path.parent.name == 'fdinfo':
                raise PermissionError('unreadable')
            return original(path, *args)
        with patch.object(B, '_read_bounded', side_effect=unreadable):
            with self.assertRaisesRegex(ValueError, 'Unreadable same-UID cache descriptor'):
                B.process_check()

    def test_unrelated_mentions_are_not_package_titles(self):
        for args in [['bash', '-c', 'echo npm install'], ['node', '-e', 'console.log("npm install")'],
                     ['node', '/srv/npm-helper.js', '/usr/bin/npm']]:
            self.metadata(args, Path(args[0]).name)
            self.assertEqual(B.process_check()['visiblePackageManagers'], 0)


if __name__ == '__main__':
    unittest.main()
