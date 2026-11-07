from pathlib import Path
import sys,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from layout import make_pages, validate_words, contains, intersects
from compile import validate_plan

FONT=Path(__file__).resolve().parents[1]/'public/fonts/NotoSans-Bold.ttf'
def words(text):
    return [dict(text=w,startMs=i*300,endMs=i*300+250,part='voice') for i,w in enumerate(text.split())]

class CaptionRegressionTests(unittest.TestCase):
    def test_no_visible_frame_is_rejected(self):
        with self.assertRaises(ValueError):validate_words([dict(text='a',startMs=1,endMs=10)],30,1000)
    def test_zero_and_overlapping_clocks_rejected(self):
        for ws in [[dict(text='a',startMs=50,endMs=50)],[dict(text='a',startMs=0,endMs=100),dict(text='b',startMs=90,endMs=150)]]:
            with self.assertRaises(ValueError):validate_words(ws,30,1000)
    def test_caption_avoids_full_motion_face_region(self):
        shots=[dict(startFrame=0,endFrame=90,protectedOutputRegions=[[0,900,1080,1700]])]
        ps=make_pages(words('George Harrison got a free guitar'),shots,FONT,30,3000)
        self.assertTrue(all(p['y']==350 for p in ps))
        self.assertTrue(all(not intersects(p['inkEnvelope'],shots[0]['protectedOutputRegions'][0])for p in ps))
    def test_no_clear_region_is_a_real_failure(self):
        with self.assertRaises(ValueError):make_pages(words('A clear phrase'),[dict(startFrame=0,endFrame=90,protectedOutputRegions=[[0,0,1080,1920]])],FONT,30,3000)
    def test_pages_keep_words_and_never_overlap(self):
        ws=words('George Harrison got a free guitar. That was a generous gift.');ws[2]['pageBreakAfter']=True
        ps=make_pages(ws,[],FONT,30,5000)
        self.assertEqual([w['text']for p in ps for w in p['words']],[w['text']for w in ws])
        self.assertTrue(all(a['endMs']<=b['startMs']for a,b in zip(ps,ps[1:])))
        self.assertTrue(all(len(p['lines'])<=2 and p['fontSize']>=64 and p['inkEnvelope'][3]<=1600 for p in ps))
    def test_long_name_is_not_shrunk_to_tiny_type(self):
        with self.assertRaises(ValueError):make_pages(words('X'*90),[],FONT,30,1000)
    def test_crop_must_contain_entire_inspected_envelope(self):
        self.assertFalse(contains([650,0,1258,1080],[800,500,1290,1000],16))
        self.assertTrue(contains([740,0,1348,1080],[800,500,1290,1000],16))
    def test_opening_phrase_visible_without_changing_speech_clock(self):
        ws=[dict(text='George',startMs=106,endMs=508)]
        page=make_pages(ws,[],FONT,30,1000)[0]
        self.assertEqual(page['startMs'],0)
        self.assertEqual(page['words'][0]['startMs'],106)
    def test_small_crop_rejected_before_encoding(self):
        shot=dict(startFrame=0,endFrame=30,sourceStart=0,sourceEnd=1,
            mode='portrait',crop=[460,540,300,534],sourceSize=[1920,1080],
            protectedOutputRegions=[[0,0,200,200]],inspectionNote='Test fixture',deinterlace=False)
        with self.assertRaisesRegex(AssertionError,'enlargement'):
            validate_plan(dict(fps=30,durationFrames=30,shots=[shot]))
    def test_landscape_context_rejects_overflow(self):
        shot=dict(startFrame=0,endFrame=30,sourceStart=0,sourceEnd=1,
            mode='context',crop=[0,0,608,1080],sourceSize=[1920,1080],
            protectedOutputRegions=[[0,0,200,200]],inspectionNote='Test fixture',deinterlace=False)
        with self.assertRaisesRegex(AssertionError,'wide'):
            validate_plan(dict(fps=30,durationFrames=30,shots=[shot]))
    def test_source_clock_cannot_claim_unexported_time(self):
        shot=dict(startFrame=0,endFrame=30,sourceStart=0,sourceEnd=4,
            mode='portrait',crop=[0,0,608,1080],sourceSize=[1920,1080],
            protectedOutputRegions=[[0,0,200,200]],inspectionNote='Test fixture',deinterlace=False)
        with self.assertRaisesRegex(AssertionError,'Source clock'):
            validate_plan(dict(fps=30,durationFrames=30,shots=[shot]))

if __name__=='__main__':unittest.main()
