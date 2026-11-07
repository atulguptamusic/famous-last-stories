import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('pressure_archive',Path(__file__).with_name('archive.py'))
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)

class LivePressureBudgetTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.base=self.root/'storage';self.base.mkdir()
        self.patcher=patch.object(a,'BASE',self.base);self.patcher.start();self.addCleanup(self.patcher.stop)
        self.policy={'retain_final_hours':48,'pressure_offload_enabled':True,'pressure_below_free_bytes':3*1024**3,
            'require_both_platform_publication_verified':True,'require_full_fresh_archive_readback':True,
            'skip_hardlinked_files':True,'preserve_cover_and_light_evidence':True,
            'pressurePolicyOwnerInstruction':'fix space issue properly make space continue automation try to post more im sleeping complete'}
        a.save(self.base/'policy.json',self.policy)
        a.save(self.root/'config/settings.json',{'enabled':True})
        a.save(self.root/'config/authorization.json',{'authorized':True,'autonomousPublishing':True,
            'facebookSchedulingAllowed':False,'directFallbackAllowed':False})
        row=lambda path:{'path':path,'signature':{'nlink':1},'hashes':{'size':2*a.MIB}}
        self.final=row('output/reel.mp4');self.raw=row('source/source.mp4');self.image=row('qa/frame.png')
        self.m={'publication':{'published_at':a.now(),'video':self.final['path'],'cover':'output/cover.jpg'},
            'cleanup':{'policy':{'retain_final_hours':48,'pressure_offload_enabled':True,'pressure_below_free_bytes':2*1024**3}},
            'files':[self.final,self.raw,self.image]}

    def test_current_budget_covers_production_deadzone_without_changing_archive_seal(self):
        original=json.dumps(self.m,sort_keys=True)
        rows=a.cleanup_candidates(self.m,free_bytes=int(2.5*1024**3))
        self.assertEqual(rows,[self.final,self.raw]);self.assertEqual(json.dumps(self.m,sort_keys=True),original)
        policy,proof=a.cleanup_policy(self.m)
        self.assertEqual(policy['pressure_below_free_bytes'],3*1024**3);self.assertEqual(len(proof['sha256']),64)
        self.assertNotIn(self.image,rows,'Image evidence stays protected')

    def test_story_requirement_still_protects_the_final(self):
        with patch.object(a,'pending_story_requires_final',return_value=True):
            self.assertEqual(a.cleanup_candidates(self.m,free_bytes=1),[self.raw])

    def test_unsafe_or_unbounded_policy_and_paused_authorization_fail_closed(self):
        for key,value in [('pressure_below_free_bytes',5*1024**3),('pressure_below_free_bytes',True),
            ('preserve_cover_and_light_evidence',False),('require_full_fresh_archive_readback',False),
            ('pressurePolicyOwnerInstruction','unknown')]:
            current=dict(self.policy);current[key]=value;a.save(self.base/'policy.json',current)
            with self.assertRaises(ValueError):a.cleanup_candidates(self.m,free_bytes=1)
        a.save(self.base/'policy.json',self.policy);a.save(self.root/'config/settings.json',{'enabled':False})
        with self.assertRaises(ValueError):a.cleanup_candidates(self.m,free_bytes=1)

    def test_writable_and_symlinked_policy_refuse(self):
        path=self.base/'policy.json';os.chmod(path,0o666)
        with self.assertRaises(ValueError):a.cleanup_candidates(self.m,free_bytes=1)
        os.chmod(path,0o600);other=self.base/'real-policy.json';path.rename(other);path.symlink_to(other)
        with self.assertRaises(ValueError):a.cleanup_candidates(self.m,free_bytes=1)

    def test_missing_explicit_override_preserves_original_policy(self):
        p=dict(self.policy);p.pop('pressurePolicyOwnerInstruction');a.save(self.base/'policy.json',p)
        self.assertEqual(a.cleanup_candidates(self.m,free_bytes=int(2.5*1024**3)),[self.raw])

if __name__=='__main__':unittest.main()
