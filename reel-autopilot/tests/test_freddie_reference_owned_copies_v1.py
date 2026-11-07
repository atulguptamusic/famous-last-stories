"""Real temporary files/read leases; no media render, service or network calls."""
from contextlib import ExitStack
from datetime import datetime,timezone
import copy,hashlib,importlib.util,json,os,shutil,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
BASE=Path(__file__).resolve().parents[1]
def load(n,p):
 s=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
S=load('freddie_copies_tests_helper',BASE/'scripts/freddie_reference_owned_copies_v1.py')
C=load('freddie_copies_tests_control',BASE/'scripts/control.py')
B=load('freddie_copies_tests_base',BASE/'scripts/creative_repair_continuation.py')

class CopiesTests(unittest.TestCase):
 def setUp(self):
  self.stack=ExitStack();self.addCleanup(self.stack.close);self.work=Path(self.stack.enter_context(tempfile.TemporaryDirectory()));self.root=self.work/'reel-autopilot';self.project=self.work/S.PROJECT;self.target=self.work/S.TARGET_PROJECT;self.clock=datetime(2026,10,20,5,0,tzinfo=timezone.utc)
  for n,v in [('ROOT',self.root),('WORK',self.work),('NOW',lambda:self.clock)]:self.stack.enter_context(patch.object(C,n,v))
  self.stack.enter_context(patch.object(C,'assert_enabled',return_value={'enabled':True}));self.stack.enter_context(patch.object(S,'peer',return_value=B));self.disk=self.stack.enter_context(patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=10**10)))
  self.bytes(self.root/'scripts/control.py',b'unchanged control');self.run=dict(id=S.RUN_ID,status='BLOCKED',producerPhaseActive=False,projectPath=str(self.project));self.write(self.root/'runs'/S.RUN_ID/'run.json',self.run)
  expected={}
  for i,name in enumerate(S.EXPECTED):
   target=self.target/name;raw=('Exact immutable target '+str(i)).encode();self.bytes(target,raw);link=self.project/name;link.parent.mkdir(parents=True,exist_ok=True);link.symlink_to(target);expected[name]=hashlib.sha256(raw).hexdigest()
  self.stack.enter_context(patch.object(S,'EXPECTED',expected));self.before={str(p):S.signature(p.stat())for p in self.target.rglob('*')if p.is_file()}
 def bytes(self,p,raw):p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw);p.chmod(0o600)
 def write(self,p,v):self.bytes(p,(json.dumps(v,indent=2)+'\n').encode())
 def request(self):
  req=S.prepare_request(C);p,_=S.paths(C);p.parent.mkdir(parents=True,mode=0o700,exist_ok=True);self.write(p,req);return p,req
 def test_actual_read_leased_copy_success_has_separate_inodes_and_unchanged_targets(self):
  p,req=self.request();record=S.apply(C,p);self.assertEqual(record['status'],'COMPLETE');self.assertEqual(record['regularCopies'],8)
  for r in req['snapshot']['rows']:
   link,target=Path(r['linkPath']),Path(r['targetPath']);self.assertFalse(link.is_symlink());self.assertEqual(link.stat().st_nlink,1);self.assertNotEqual(link.stat().st_ino,target.stat().st_ino);self.assertEqual(C.sha(link),r['sha256']);self.assertEqual(S.signature(target.stat()),r['targetStat'])
  with self.assertRaisesRegex(AssertionError,'prevents replay'):S.apply(C,p)
 def test_changed_target_or_link_is_refused_before_any_intent(self):
  p,req=self.request();r=req['snapshot']['rows'][0];self.bytes(Path(r['targetPath']),b'Changed protected target')
  with self.assertRaises(AssertionError):S.apply(C,p)
  self.assertFalse(S.paths(C)[1].exists());self.assertTrue(Path(r['linkPath']).is_symlink())
 def test_insufficient_space_holds_without_copy_or_receipt(self):
  p,req=self.request();self.disk.return_value=types.SimpleNamespace(free=S.RESERVE+S.SCOPED_HEADROOM)
  with self.assertRaisesRegex(AssertionError,'Insufficient'):S.apply(C,p)
  self.assertFalse(S.paths(C)[1].exists());self.assertTrue(all(Path(r['linkPath']).is_symlink()for r in req['snapshot']['rows']))
 def test_partial_atomic_replace_failure_is_durable_hold_and_never_replayed(self):
  p,req=self.request();second=req['snapshot']['rows'][1]['linkPath'];real=os.replace
  def fail_second(src,dst,*a,**kw):
   if str(dst)==second:raise OSError('Simulated exact second replacement failure')
   return real(src,dst,*a,**kw)
  with patch.object(S.os,'replace',side_effect=fail_second):
   with self.assertRaises(OSError):S.apply(C,p)
  record=C.read(S.paths(C)[1]);self.assertEqual(record['status'],'HOLD');self.assertEqual(record['items'][0]['state'],'REPLACED_VERIFIED');self.assertEqual(record['items'][1]['state'],'REPLACE_INTENT');self.assertFalse(record['replayAllowed']);self.assertTrue(Path(second).is_symlink())
  with self.assertRaisesRegex(AssertionError,'prevents replay'):S.apply(C,p)
  self.assertEqual({str(x):S.signature(x.stat())for x in self.target.rglob('*')if x.is_file()},self.before)
 def test_active_producer_publication_or_extra_symlink_refuses_intake(self):
  self.run['status']='PRODUCING';self.write(self.root/'runs'/S.RUN_ID/'run.json',self.run)
  with self.assertRaises(AssertionError):S.prepare_request(C)
  self.run['status']='BLOCKED';self.write(self.root/'runs'/S.RUN_ID/'run.json',self.run);self.write(self.root/'state/publications.json',[{'id':S.RUN_ID}])
  with self.assertRaises(AssertionError):S.prepare_request(C)
  self.write(self.root/'state/publications.json',[]);(self.project/'extra-link').symlink_to(next(self.target.rglob('*.deb')))
  with self.assertRaises(AssertionError):S.prepare_request(C)
 def test_busy_canonical_lock_and_authority_tamper_refused(self):
  with C.lock('archive')as held:
   self.assertTrue(held)
   with self.assertRaises(AssertionError):S.prepare_request(C)
  p,req=self.request();req['allowRender']=True;self.write(p,req)
  with self.assertRaises(AssertionError):S.apply(C,p)
  self.assertFalse(S.paths(C)[1].exists())
if __name__=='__main__':unittest.main()
