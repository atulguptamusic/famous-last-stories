import fcntl
import importlib.util
from pathlib import Path
import unittest

sp=importlib.util.spec_from_file_location('ctime_fixture',Path(__file__).with_name('test_archive_ctime.py'))
fixture=importlib.util.module_from_spec(sp);sp.loader.exec_module(fixture)
a=fixture.a

class ReleaseGuardTests(unittest.TestCase):
    setUp=fixture.CtimeRecoveryTests.setUp
    def test_busy_producer_prevents_any_cleanup(self):
        path=self.base.parent/'state/producer.lock';path.parent.mkdir(exist_ok=True)
        with path.open('a+')as handle:
            fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaisesRegex(ValueError,'producer lock is busy'):a.release(self.project,apply=True)
        self.assertTrue(self.video.exists());self.assertEqual(self.mp.read_bytes(),self.original)

    def test_parent_archive_lock_is_supported_and_kept(self):
        path=self.base.parent/'state/archive.lock';path.parent.mkdir(exist_ok=True)
        with path.open('a+')as handle:
            fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
            result=a.release(self.project,apply=True,archive_lock_held=True)
            self.assertEqual(result['files'],['output/reel.mp4'])
            with path.open('a+')as probe:
                with self.assertRaises(BlockingIOError):fcntl.flock(probe,fcntl.LOCK_EX|fcntl.LOCK_NB)

    def test_retained_source_is_skipped_without_losing_backup_evidence(self):
        source=self.project/'source/source.mp4';source.parent.mkdir();source.write_bytes(b'x'*(2*a.MIB))
        self.manifest['files'].append({'path':'source/source.mp4','signature':a.signature(source),'hashes':a.hashes(source)})
        a.save(self.mp,self.manifest)
        a.save(self.base.parent/'state/retained-production-inputs.json',{'schemaVersion':1,'authorized':True,
            'sources':[{'path':str(source),'sha256':a.hashes(source)['sha256']}]})
        result=a.release(self.project,apply=True)
        self.assertNotIn('source/source.mp4',result['files']);self.assertTrue(source.exists())

if __name__=='__main__':unittest.main()
