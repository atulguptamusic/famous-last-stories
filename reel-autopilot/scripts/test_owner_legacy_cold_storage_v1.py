import unittest, copy
from unittest.mock import patch
import owner_legacy_cold_storage_v1 as M

class GuardTests(unittest.TestCase):
    def test_auto_projects_are_never_eligible(self):
        with self.assertRaises(ValueError):M.member({'path':'remotion-auto-test/public/source/x.mp4'})
    def test_path_traversal_is_rejected(self):
        with self.assertRaises(ValueError):M.member({'path':'remotion-test/public/../../x.mp4'})
    def test_images_and_masters_are_protected(self):
        for p in ['remotion-test/qa/frame.png','remotion-test/output/reel.mp4','remotion-test/public/final.mp4']:
            with self.subTest(path=p),self.assertRaises(ValueError):M.member({'path':p})
    def test_unknown_upload_outcome_is_not_replayed(self):
        m={'parts':[{'index':1,'uploadAttemptAt':'already reserved'}]}
        with patch.object(M,'authority'),patch.object(M,'batch',return_value=m),patch.object(M,'commit')as save:
            with self.assertRaises(ValueError):M.begin(1,1)
            save.assert_not_called()
    def test_incomplete_backup_never_releases(self):
        m={'status':'STAGED'}
        with patch.object(M,'authority'),patch.object(M,'batch',return_value=m),patch.object(M,'member')as path:
            with self.assertRaises(ValueError):M.apply(1)
            path.assert_not_called()
    def test_provider_identity_must_be_private_and_exact(self):
        p={'remote_id':'1234567890123','name':'a.tar','hashes':{'size':7,'md5':'abcdef'}}
        d={'id':p['remote_id'],'title':'a.tar','size':7,'parent_ids':[M.H.FOLDER_ID],'shared':False,'permissions':[{'type':'user','role':'owner','emailAddress':M.H.OWNER}]}
        M.H.check_metadata(d,p)
        for change in [{'shared':True},{'id':'another'},{'size':8},{'md5Checksum':'wrong'}]:
            bad=copy.deepcopy(d);bad.update(change)
            with self.assertRaises(ValueError):M.H.check_metadata(bad,p)

if __name__=='__main__':unittest.main()
