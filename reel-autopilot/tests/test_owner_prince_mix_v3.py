"""A new Prince selection preserves older artist-focus records and limits."""
import unittest
from pathlib import Path
import test_owner_artist_mix as F

C=F.C


class PrinceMixTests(unittest.TestCase):
    def setUp(self):
        self.f=F.OwnerArtistMixTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
        old=self.f.mixed()
        self.v2=self.f.root/'state/owner-artist-focus-v2.json';C.write(self.v2,old)
        self.old_bytes=self.v2.read_bytes()
        self.v3=self.f.root/'state/owner-artist-focus-v3.json'
        self.focus=dict(old,id='prince-new-focus',startingArtist='Prince',
            artists=[{'artist':'Prince','aliases':['The Artist Formerly Known As Prince']},*old['artists']],
            selectionSequence=['Prince','Freddie Mercury','The Beatles','The Beatles'])
        C.write(self.v3,self.focus)

    def test_new_sidecar_prioritizes_prince_and_preserves_legacy_bytes(self):
        run=C.produce()
        self.assertEqual(run['status'],'READY')
        self.assertEqual(run['artistFocus']['artist'],'Prince')
        self.assertEqual(run['artistFocus']['focusPath'],str(self.v3))
        self.assertEqual(self.v2.read_bytes(),self.old_bytes)

    def test_explicit_prince_request_remains_exact_artist_and_single_attempt(self):
        queue=self.f.explicit_request();run=C.produce()
        self.assertEqual(run['status'],'READY')
        self.assertEqual(run['productionRequest']['artist'],'Prince')
        self.assertEqual(run['artistFocus']['artist'],'Prince')
        self.assertEqual(C.read(queue)['requests'][0]['status'],'COMPLETED_READY')
        self.assertEqual(run['productionAttempt'],1)

    def test_invalid_new_sidecar_never_falls_back_to_older_mix(self):
        C.write(self.v3,dict(self.focus,authorized=False))
        self.assertEqual(C.produce()['status'],'ARTIST_FOCUS_HELD')
        self.assertEqual(C.runs(),[])
        self.assertEqual(self.v2.read_bytes(),self.old_bytes)

    def test_old_beatles_binding_remains_eligible_without_rewrite(self):
        run,_=self.f.project_run('20261005T050000Z','The Beatles')
        run['artistFocus']={'artist':'The Beatles','focusSha256':'a'*64};C.put(run)
        before=(self.f.root/'runs'/run['id']/'run.json').read_bytes()
        focus,_=C._owner_artist_focus()
        self.assertIsNone(C._artist_focus_publication_hold(run,focus))
        self.assertEqual((self.f.root/'runs'/run['id']/'run.json').read_bytes(),before)


if __name__=='__main__':unittest.main()
