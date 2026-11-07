import fcntl
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import time
import unittest

spec=importlib.util.spec_from_file_location('cleanup_worktemp',Path(__file__).with_name('cleanup_worktemp.py'))
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)


class CleanupTests(unittest.TestCase):
    def make_job(self,root,name='job1'):
        job=root/name;job.mkdir()
        (job/'frame.jpg').write_bytes(b'generated-frame')
        (job/'.lease.lock').touch()
        (job/'.scratch.json').write_text(json.dumps({'job_id':name,'status':'complete','regenerable':True,'kind':'qa-frames','completed_unix':time.time()-90000}))
        for p in job.iterdir():os.utime(p,(time.time()-90000,time.time()-90000))
        return job

    def test_only_marked_old_regenerable_job_is_removed(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);job=self.make_job(root);other=root/'unmarked';other.mkdir();(other/'important.mp4').write_bytes(b'keep')
            result=module.cleanup(root,apply=False)
            self.assertEqual(len(result['actions']),1);self.assertTrue(job.exists())
            result=module.cleanup(root,apply=True)
            self.assertFalse(job.exists());self.assertTrue((other/'important.mp4').exists())

    def test_active_lease_is_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);job=self.make_job(root)
            with (job/'.lease.lock').open('r') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                result=module.cleanup(root,apply=True)
            self.assertTrue(job.exists());self.assertEqual(result['skipped'][0]['reason'],'active_lease')

    def test_symlink_protected_names_and_byte_bound(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);one=self.make_job(root,'one');two=self.make_job(root,'two');three=self.make_job(root,'three')
            (one/'linked').symlink_to('/tmp');(two/'source').mkdir()
            result=module.cleanup(root,apply=True,max_bytes=1)
            self.assertFalse(result['actions']);self.assertTrue(one.exists());self.assertTrue(two.exists());self.assertTrue(three.exists())


if __name__=='__main__':unittest.main()
