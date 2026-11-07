"""Contract tests with explicitly synthetic temp fixtures, never release QA.

The media inspector is mocked for fast deterministic unit cases; a separate
real ffmpeg test proves the CLI's actual media inspector detects invalid media.
"""
import base64
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
import subprocess

from validate import digest, inspect_media, validate


PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j0V0AAAAASUVORK5CYII=')


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='production-gate-test-')
        self.w = Path(self.temp.name); self.p = self.w/'synthetic-test-project'; self.p.mkdir()
        self.now = datetime.now(timezone.utc)
        self.auth = self.w/'authorization.json'
        self.auth.write_text(json.dumps(dict(authorized=True, autonomousCreation=True, autonomousReview=True,
            autonomousPublishing=True, platforms=['facebook','youtube'],requiredUploadCountry='US',directFallbackAllowed=False,
            facebookSchedulingAllowed=False,publicationMode='immediate_at_vps_slot',maximumDailyReels=8,userInstruction='TEST FIXTURE ONLY')))
        self.file('output/reel.mp4', b'NOT A REAL VIDEO; TEST INSPECTOR IS MOCKED')
        self.file('source/original.mp4', b'TEST SOURCE'); self.file('public/audio/final-mix.m4a', b'TEST AUDIO')
        self.file('public/audio/narration.mp3', b'TEST NARRATION')
        for path in ['qa/final-contact.jpg','qa/inspect-opening.jpg','qa/inspect-middle.jpg','qa/inspect-ending.jpg','output/cover.jpg']:
            self.file(path, PNG)
        self.save('research/source-map.json', {'clauses':['TEST ONLY']})
        self.save('qa/production-provenance.json', {'lockedMap':{'file':'research/source-map.json','sha256':self.sha('research/source-map.json'),
            'lockedAt':(self.now-timedelta(seconds=5)).isoformat()},'narrationArtifacts':[{'file':'public/audio/narration.mp3',
            'sha256':self.sha('public/audio/narration.mp3'),'createdAt':self.now.isoformat()}]})
        self.save('research/sources.json', {'sources':[{'key':'original','file':'source/original.mp4','url':'https://example.test/source',
            'description':'TEST ONLY','sha256':self.sha('source/original.mp4')}]})
        t=[]; cursor=0
        for i, length in enumerate([30]+[66]*10+[30]):
            self.file(f'public/clips/{i}.mp4', b'TEST CLIP')
            t.append(dict(id=i,startFrame=cursor,endFrame=cursor+length,src=f'clips/{i}.mp4',sourceKey='original',sourceStart=i*3,
                sourceFile='source/original.mp4',sourceUrl='https://example.test/source',reason='TEST SUPPORT',claim='TEST CLAIM',movingFootage=True,native=False))
            cursor+=length
        self.save('src/timeline.json', t)
        self.save('research/final-edit-plan.json', dict(shots=t,durationFrames=720,durationSeconds=24,fps=30,
            native=[{'start':3,'duration':3,'sourceKey':'original','sourceStart':3}]))
        self.save('src/caption-pages.json', [{'text':'TEST'}])
        self.save('qa/caption-layout.json',dict(status='PASS',captionPagesSha256=self.sha('src/caption-pages.json'),
            pages=[dict(text='TEST',startMs=0,endMs=1000,lineCount=1,widths=[200])]))
        self.save('qa/source-audit.json', dict(status='PASS',sourceHashesVerified=True,timelineSha256=self.sha('src/timeline.json'),
            planSha256=self.sha('research/final-edit-plan.json'),clauses=[dict(text='TEST',support='TEST',shots=[0])],
            exactSubjectCoverage=1,narrationCreatedAfterMap=True))
        self.save('qa/speech-verification.json', dict(status='PASS',audioSha256=self.sha('public/audio/final-mix.m4a'),
            spokenWordsMatched=1,nativeWaveformChecks=[dict(correlation=.99,synchronizedToArchivalSource=True)]))
        self.save('qa/audio-plan.json',dict(musicFromOpening=True,musicUnderNarration=True,noNarrationOverNativeWindows=True))
        self.save('qa/style-validation.json',dict(status='PASS_WITH_USER_APPROVED_CAPTION_EXCEPTION',captionOnlyText=True,endScreen=False,
            decorativeTextLayers=0,graphicCards=0,contactSheetReviewed=True,sourceMapBeforeNarration=True,artistMusicFromOpening=True,
            artistMusicUnderNarration=True,nativeAudioSynchronized=True,kineticTypography=True,exception='user-approved compact gold captions'))
        self.save('qa/export-verification.json',dict(status='PASS',sha256=self.sha('output/reel.mp4'),fullDecode=True,
            sourceInputsUnchanged=True,audioPacketIdentity=True,blackIntervals=[],silentIntervals=[],audioLUFS=-16,truePeakDbTP=-2))
        self.save('qa/browser-playback.json',dict(status='PASS',videoSha256=self.sha('output/reel.mp4'),
            silentOpening=dict(muted=True,time=3,error=None),completed=dict(ended=True,muted=False,error=None,time=24)))
        self.save('qa/visual-review.json',dict(status='PASS',videoSha256=self.sha('output/reel.mp4'),contactSheet='qa/final-contact.jpg'))
        self.save('qa/cover-selection.json',dict(frameSeconds=1,sha256=self.sha('output/cover.jpg'),visuallyReviewed=True,reason='TEST natural frame'))
        self.save('output/post-draft.json',dict(title='TEST',youtubeTitle='TEST',youtubeDescription='TEST https://example.test/source',
            facebookDescription='TEST https://example.test/source'))
        self.save('delivery.json',dict(status='READY_FOR_REVIEW',published=False,video=str(self.p/'output/reel.mp4'),
            sha256=self.sha('output/reel.mp4'),bytes=(self.p/'output/reel.mp4').stat().st_size,durationSeconds=24,width=1080,height=1920,fps=30,
            compositionId='Test',title='TEST',sources='research/sources.json',draftMetadata='output/post-draft.json',cover='output/cover.jpg',
            coverFrameSeconds=1,audio=dict(artistMusic='TEST ONLY'),qa=dict(technical='qa/export-verification.json',browser='qa/browser-playback.json',
            source='qa/source-audit.json',style='qa/style-validation.json',captionFit='qa/caption-layout.json',audio='qa/speech-verification.json',
            visual='qa/visual-review.json')))
        self.save('research/owner-inventory.json',{'TEST_ONLY':True})
        self.save('research/novelty.json',dict(checkedAt=self.now.isoformat(),checks=[dict(platform=platform,
            inventory='research/owner-inventory.json',inventorySha256=self.sha('research/owner-inventory.json'),exactStoryMatches=[]) for platform in ['facebook','youtube']]))
        images=[('contact_sheet','qa/final-contact.jpg'),('opening','qa/inspect-opening.jpg'),('middle','qa/inspect-middle.jpg'),
                ('ending','qa/inspect-ending.jpg'),('cover','output/cover.jpg')]
        self.save('qa/production-review.json',dict(schemaVersion=1,status='PASS',reviewedAt=self.now.isoformat(),
            reviewer=dict(role='independent_codex_reviewer',runId='TEST ONLY'),videoSha256=self.sha('output/reel.mp4'),
            artifactReviews=[dict(role=role,file=f,sha256=self.sha(f),observations='TEST ONLY synthetic assertion') for role,f in images],
            evidenceHashes={k:self.sha(f) for k,f in dict(sourceAudit='qa/source-audit.json',speechAudit='qa/speech-verification.json',
                captionLayout='qa/caption-layout.json',postDraft='output/post-draft.json').items()},
            claimsReviewed=True,sourceMapReviewed=True,captionsReviewed=True,audioEvidenceReviewed=True,metadataReviewed=True,
            unresolvedIssues=[],limitations=['TEST ONLY'],summary='SYNTHETIC UNIT TEST, never publish'))

    def tearDown(self): self.temp.cleanup()
    def sha(self, f): return digest(self.p/f)
    def file(self, f, value):
        p=self.p/f;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(value)
    def save(self,f,value): self.file(f,(json.dumps(value)+'\n').encode())
    def edit(self,f,fn):
        value=json.loads((self.p/f).read_text());fn(value);self.save(f,value)
    def result(self):
        return validate(self.p,self.auth,self.w,media_inspector=lambda _:dict(streams=[dict(codec_type='video',codec_name='h264',width=1080,height=1920,avg_frame_rate='30/1'),
            dict(codec_type='audio',codec_name='aac')],format=dict(duration='24.0'),decodePassed=True))
    def blocked(self,code):
        r=self.result();self.assertEqual(r['status'],'BLOCKED');self.assertIn(code,[x['code'] for x in r['blockedReasons']])

    def test_complete_bound_contract_accepts(self): self.assertEqual(self.result()['blockedReasons'],[])
    def test_final_video_mutation_rejected(self): self.file('output/reel.mp4',b'changed');self.blocked('VIDEO_HASH')
    def test_source_mutation_rejected(self): self.file('source/original.mp4',b'changed');self.blocked('SOURCE_HASH')
    def test_missing_independent_review_rejected(self): (self.p/'qa/production-review.json').unlink();self.blocked('EDITORIAL_REVIEW')
    def test_unresolved_review_rejected(self): self.edit('qa/production-review.json',lambda x:x.update(unresolvedIssues=['Wrong song']));self.blocked('REVIEW_ISSUES')
    def test_unseen_artifact_rejected(self): self.edit('qa/production-review.json',lambda x:x['artifactReviews'].pop());self.blocked('REVIEW_ARTIFACTS')
    def test_audio_sync_rejected(self): self.edit('qa/speech-verification.json',lambda x:x['nativeWaveformChecks'][0].update(correlation=.5));self.blocked('NATIVE_SYNC')
    def test_post_review_metadata_mutation_rejected(self): self.edit('output/post-draft.json',lambda x:x.update(title='Changed'));self.blocked('REVIEW_EVIDENCE_CHANGED')
    def test_existing_upload_attempt_rejected(self): self.save('publish/youtube-upload-attempt.json',{});self.blocked('RECONCILE_EXISTING_UPLOAD')
    def test_published_duplicate_hash_rejected(self):
        q=self.w/'old-project';q.mkdir();(q/'delivery.json').write_text(json.dumps(dict(sha256=self.sha('output/reel.mp4'),published=True)))
        self.blocked('DUPLICATE_VIDEO')
    def test_ongoing_auth_no_manual_post_required(self):
        self.edit('output/post-draft.json',lambda x:x.update(publicationAuthorized=False))
        self.edit('qa/production-review.json',lambda x:x['evidenceHashes'].update(postDraft=self.sha('output/post-draft.json')))
        self.assertEqual(self.result()['status'],'READY_TO_PUBLISH')
    def test_fb_scheduling_rejected(self): self.edit('output/post-draft.json',lambda x:x.update(scheduled_publish_time=123));self.blocked('SCHEDULE_FORBIDDEN')
    def test_stale_inventory_rejected(self):
        self.edit('research/novelty.json',lambda x:x.update(checkedAt=(self.now-timedelta(days=2)).isoformat()));self.blocked('NOVELTY_AGE')
    def test_map_changed_after_narration_rejected(self): self.save('research/source-map.json',{'changed':True});self.blocked('LOCKED_MAP_HASH')
    def test_narration_precedes_map_rejected(self):
        self.edit('qa/production-provenance.json',lambda x:x['narrationArtifacts'][0].update(createdAt=(self.now-timedelta(days=1)).isoformat()))
        self.blocked('SOURCE_BEFORE_NARRATION')
    def change_shots(self, mutation):
        t=json.loads((self.p/'src/timeline.json').read_text());mutation(t)
        self.save('src/timeline.json',t)
        self.edit('research/final-edit-plan.json',lambda x:x.update(shots=t))
        self.edit('qa/source-audit.json',lambda x:x.update(timelineSha256=self.sha('src/timeline.json'),planSha256=self.sha('research/final-edit-plan.json')))
        self.edit('qa/production-review.json',lambda x:x['evidenceHashes'].update(sourceAudit=self.sha('qa/source-audit.json')))
    def test_source_tracked_supporting_stills_below_ten_percent_allowed(self):
        def mutation(t):
            for i in [0,-1]: t[i].update(kind='photo',movingFootage=False)
        self.change_shots(mutation)
        self.assertEqual(self.result()['status'],'READY_TO_PUBLISH')
    def test_supporting_stills_cannot_replace_moving_footage(self):
        def mutation(t):
            for i in [1,2]: t[i].update(kind='photo',movingFootage=False)
        self.change_shots(mutation)
        self.blocked('REAL_FOOTAGE')
    def test_panned_photo_cannot_be_counted_as_real_moving_footage(self):
        self.change_shots(lambda t:t[0].update(kind='photo',movingFootage=True))
        self.blocked('STILL_CLASSIFICATION')
    def test_real_media_inspector_rejects_synthetic_fixture(self):
        with self.assertRaises(Exception): inspect_media(self.p/'output/reel.mp4')
    def test_real_media_probe_and_decode_accept_valid_media(self):
        clip=self.p/'output/real-test-only.mp4'
        subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i','color=c=blue:s=160x240:r=30:d=1',
            '-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-shortest','-c:v','libx264','-threads','1',
            '-preset','ultrafast','-pix_fmt','yuv420p','-c:a','aac',str(clip)],check=True,capture_output=True)
        inspected=inspect_media(clip)
        self.assertTrue(inspected['decodePassed'])
        self.assertEqual(inspected['streams'][0]['width'],160)
    def test_missing_audio_stream_returns_blocked_not_crash(self):
        r=validate(self.p,self.auth,self.w,media_inspector=lambda _:dict(streams=[dict(codec_type='video')],format={}))
        self.assertEqual(r['status'],'BLOCKED')
        self.assertIn('TECHNICAL',[x['code'] for x in r['blockedReasons']])


if __name__=='__main__': unittest.main()
