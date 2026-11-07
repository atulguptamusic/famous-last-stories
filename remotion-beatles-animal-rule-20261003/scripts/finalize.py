from pathlib import Path
from datetime import datetime,timezone
import json,hashlib
r=Path(__file__).resolve().parents[1]
def read(f):return json.loads((r/f).read_text())
def save(f,j):(r/f).write_text(json.dumps(j,indent=2,ensure_ascii=False)+'\n')
sha=lambda f:hashlib.sha256((r/f).read_bytes()).hexdigest()
v=read('qa/export-verification.json');b=read('qa/browser-playback.json');p=read('research/final-edit-plan.json');layout=read('qa/caption-layout.json');visual=read('qa/visual-review.json');source=read('qa/source-audit.json');speech=read('qa/speech-verification.json')
video=r/'output/beatles-animal-rule.mp4';digest=sha('output/beatles-animal-rule.mp4')
assert v['status']=='TECHNICAL_PASS_PENDING_VISUAL_REVIEW'
assert all(x['status']=='PASS'for x in [b,layout,visual,source,speech,read('qa/test-render-verification.json')])
assert digest==v['sha256']==b['videoSha256']==visual['videoSha256']
assert source['timelineSha256']==sha('src/timeline.json')and source['planSha256']==sha('research/final-edit-plan.json')
assert layout['captionPagesSha256']==sha('src/caption-pages.json')and speech['audioSha256']==sha('public/audio/final-mix.m4a')
cover=read('qa/cover-selection.json');assert cover['visuallyReviewed']and cover['sha256']==sha('output/cover.jpg')
style=dict(status='PASS_WITH_USER_APPROVED_CAPTION_EXCEPTION',baseContract='../FAMOUS_LAST_STORIES_REEL_STYLE_V2.json',realMovingFootageCoverage=v['realMovingFootageCoverage'],openingShotSeconds=v['openingShotSeconds'],medianShotSeconds=v['medianShotSeconds'],maximumOrdinaryShotSeconds=v['maximumShotSeconds'],maximumCaptionLines=max(x['lineCount']for x in layout['pages']),captionOnlyText=True,decorativeTextLayers=0,graphicCards=0,endScreen=False,contactSheetReviewed=True,kineticTypography=True,exception='Retain the user-approved compact gold word highlighting and modest voice-synced scale/slide animation.',sourceMapBeforeNarration=True,artistMusicFromOpening=True,artistMusicUnderNarration=True,nativeAudioSynchronized=True,firstOriginalVoiceSeconds=p['firstOriginalVoiceSeconds'])
limits=read('../FAMOUS_LAST_STORIES_REEL_STYLE_V2.json')['limits']
for value,key in [('openingShotSeconds','maximum_opening_shot_seconds'),('medianShotSeconds','maximum_median_shot_seconds'),('maximumOrdinaryShotSeconds','maximum_ordinary_shot_seconds'),('maximumCaptionLines','maximum_caption_lines')]:assert style[value]<=limits[key]
assert style['realMovingFootageCoverage']>=limits['minimum_real_footage_coverage']
save('qa/style-validation.json',style);v['status']='PASS';save('qa/export-verification.json',v)
d=dict(status='READY_FOR_REVIEW',createdAt=datetime.now(timezone.utc).isoformat(),project=r.name,title='The Beatles’ Animal Sounds Had One Strange Rule',compositionId='BeatlesAnimalRule',video=str(video),previewUrl=(r/'output/review-url.txt').read_text().strip(),cover=str(r/'output/cover.jpg'),coverFrameSeconds=2.85,durationSeconds=p['durationSeconds'],width=1080,height=1920,fps=30,sha256=digest,bytes=video.stat().st_size,published=False,remotionVersion='4.0.529',sourceResolution='1080x720 archival documentary transfer; original SD visual quality, cropped to portrait',firstOriginalVoiceSeconds=3.4,audio=dict(integratedLUFS=v['audioLUFS'],truePeakDbTP=v['truePeakDbTP'],stockNarrator='Microsoft Andrew Multilingual',artistMusic='The Beatles — Good Morning Good Morning instrumental; original studio-documentary animal-effects playback',originalDialogueWords=13,lyricWordsMaximum=0),qa=dict(technical='qa/export-verification.json',style='qa/style-validation.json',captionFit='qa/caption-layout.json',browser='qa/browser-playback.json',visual='qa/visual-review.json',source='qa/source-audit.json',audio='qa/speech-verification.json'),sources='research/sources.json',draftMetadata='output/post-draft.json',editorialExperiment='../editorial-test-20261001.json',limitations=['Standard-definition archive footage retains its original softness.','This is George Martin’s retrospective 1992 studio demonstration, not film of the 1967 recording session.','Speech recognition, waveform comparison and full browser playback are automated checks, not human listening.','No reach guarantee; compare the two platforms at comparable post ages.'])
save('delivery.json',d)
e=read('../editorial-test-20261001.json');entry=next((x for x in e['entries']if x['project']==r.name),None)
if entry is None:
 entry=dict(slot=max(x['slot']for x in e['entries'])+1,project=r.name,bucket='BeatlesMusicalDiscovery',hook='These Beatles animal sounds had one bizarre rule.',angle='George Martin explains John Lennon’s animal-effects sequencing rule and plays the original passage',targetMixFamily='Beatles',format='Archival studio explanation and original sound playback',publicationAuthorized=False);e['entries'].append(entry)
entry.update(status='READY_FOR_REVIEW',deliverySha256=digest,durationSeconds=28.2,captionPages=len(read('src/caption-pages.json')),shots=len(p['shots']),firstOriginalAudioSeconds=0,firstForegroundPerformanceSeconds=15.2,firstOriginalVoiceSeconds=3.4,originalVoiceSeconds=172/30,originalPerformanceSeconds=13)
save('../editorial-test-20261001.json',e)
print(json.dumps(dict(status=d['status'],video=d['video'],previewUrl=d['previewUrl'],sha256=digest),indent=2))
