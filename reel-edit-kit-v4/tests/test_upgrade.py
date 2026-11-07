import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from layout import make_pages
FONT=Path(__file__).resolve().parents[1]/'public/fonts/NotoSans-Bold.ttf'

class CaptionUpgradeTests(unittest.TestCase):
    def pages(self,words):
        return make_pages(words,[dict(startFrame=0,endFrame=120,protectedOutputRegions=[])],FONT,30,4000)

    def test_complete_hook_keeps_original_word_clocks(self):
        text='Who told Prince to dress like Bryant Gumbel?'.split()
        words=[dict(text=w,startMs=100+i*250,endMs=280+i*250,part='hook',captionGroup='opening')for i,w in enumerate(text)]
        pages=self.pages(words)
        self.assertEqual(len(pages),1)
        self.assertLessEqual(len(pages[0]['lines']),2)
        self.assertEqual(pages[0]['words'],words)

    def test_group_cannot_join_different_speakers(self):
        with self.assertRaises(ValueError):
            self.pages([dict(text='Yes',startMs=100,endMs=400,part='one',captionGroup='a'),dict(text='Indeed',startMs=500,endMs=900,part='two',captionGroup='a')])

    def test_invisible_fade_origin_token_fails(self):
        with self.assertRaisesRegex(ValueError,'invisible'):
            self.pages([dict(text='End.',startMs=100,endMs=1000,part='one'),dict(text='I',startMs=1000,endMs=1020,part='two'),dict(text='agree',startMs=1100,endMs=1400,part='two')])

    def test_noncontiguous_tag_rejected(self):
        with self.assertRaisesRegex(ValueError,'contiguous'):
            self.pages([dict(text=t,startMs=100+i*400,endMs=400+i*400,part='one',captionGroup=g)for i,(t,g)in enumerate([('One','a'),('Two','b'),('Three','a')])])

if __name__=='__main__':unittest.main()
