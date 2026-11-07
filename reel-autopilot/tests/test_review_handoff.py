"""Saved timeout handoff tests with synthetic artifacts and offline reviewer/gate.

Never launches Codex, ffmpeg, a renderer, a service or an account client.
"""
import importlib.util
from datetime import datetime,timezone,timedelta
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('review_handoff_control',BASE/'scripts/control.py')
C=importlib.util.module_from_spec(spec);spec.loader.exec_module(C)


class ReviewHandoffTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.work=Path(self.temp.name);self.root=self.work/'reel-autopilot'
        for name in ('runs','state','production'):(self.root/name).mkdir(parents=True)
        (self.root/'production/reviewer-prompt.md').write_text('Synthetic independent reviewer contract')
        self.clock=datetime(2026,10,3,16,tzinfo=timezone.utc)
        self.cfg={'timezone':'UTC','producerQueueTarget':2,'minFreeDiskMB':1500,
                  'maximumProductionAttemptsPerDay':1,'maxProductionMinutes':95,
                  'maxReviewMinutes':20,'reviewModel':'fixture','reviewReasoningEffort':'high'}
        self.workers=[];self.gates=[];self.notices=[];self.before_gate=None
        for p in (patch.object(C,'ROOT',self.root),patch.object(C,'WORK',self.work),
                  patch.object(C,'NOW',lambda:self.clock),patch.object(C,'assert_enabled',lambda:self.cfg),
                  patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=2000*1024**2)),
                  patch.object(C,'notify',lambda *a,**k:self.notices.append((a,k))),
                  patch.object(C,'worker',side_effect=self.reviewer),
                  patch.object(C,'module',side_effect=self.validation_module)):
            p.start();self.addCleanup(p.stop)
        self.run,self.project,self.checkpoint=self.record()

    def file(self,path,content=b'Synthetic fixture; never publish'):
        path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(content);return path

    def record(self,rid='20261003T140305Z'):
        project=self.work/('remotion-auto-fixture-'+rid);(project/'publish').mkdir(parents=True)
        video=self.file(project/'output/reel.mp4');cover=self.file(project/'output/cover.jpg',b'fixture cover')
        for role,path in C.REVIEW_ROLES.items():
            if role!='cover':self.file(project/path,('fixture '+role).encode())
        source=self.file(project/'source/original.mp4',b'fixture retained source')
        inventory=self.file(self.work/'fixture-inventory.json',b'{"synthetic":true}')
        qa={'technical':'qa/export-verification.json','browser':'qa/browser-playback.json',
            'source':'qa/source-audit.json','audio':'qa/speech-verification.json',
            'captionFit':'qa/caption-layout.json','style':'qa/style-validation.json',
            'visual':'qa/visual-review.json','audioPlan':'qa/audio-plan.json','cover':'qa/cover-selection.json'}
        for path in qa.values():C.write(project/path,{'synthetic':True})
        for path in ('research/source-map.json','research/final-edit-plan.json',
                     'src/timeline.json','src/caption-pages.json','output/post-draft.json',
                     'research/repair-song-identification.json'):C.write(project/path,{'synthetic':True})
        self.file(project/'public/audio/final-mix.m4a',b'fixture mix')
        narration=self.file(project/'public/audio/narration.mp3',b'fixture narration')
        C.write(project/'qa/production-provenance.json',{
            'lockedMap':{'file':'research/source-map.json','sha256':C.sha(project/'research/source-map.json')},
            'narrationArtifacts':[{'file':'public/audio/narration.mp3','sha256':C.sha(narration)}]})
        C.write(project/'research/novelty.json',{'checks':[{'inventory':str(inventory),'inventorySha256':C.sha(inventory)}]})
        C.write(project/'research/sources.json',{'sources':[{'file':'source/original.mp4','sha256':C.sha(source)}]})
        C.write(project/'delivery.json',{'status':'READY_FOR_REVIEW','published':False,'projectPath':str(project),
            'video':str(video),'cover':str(cover),'coverSha256':C.sha(cover),'sha256':C.sha(video),
            'bytes':video.stat().st_size,'title':'Synthetic repaired fixture','qa':qa,
            'sources':'research/sources.json','draftMetadata':'output/post-draft.json'})
        C.write(project/'qa/production-review.json',{'status':'BLOCKED','videoSha256':'a'*64,'syntheticOldReview':True})
        C.write(project/'qa/autopilot-gate.json',{'status':'BLOCKED','videoSha256':'a'*64,'syntheticOldGate':True})
        run={'id':rid,'status':'BLOCKED','createdAt':(self.clock-timedelta(hours=2)).isoformat(),
             'projectPath':str(project),'title':'Original fixture','videoSha256':'a'*64,'repairAttempts':1,
             'repairReason':'Original independent review: repair facial clipping and exact-song evidence',
             'repairWorkerGrantSeconds':2100,'remainingWorkerSeconds':0,
             'failure':'Bounded Codex worker timed out; no upload attempted'}
        C.put(run);checkpoint=self.root/'runs'/rid/'review-handoff-audit.json'
        audit={'schemaVersion':1,'action':'review_only','runId':rid,'projectPath':str(project),
               'repairAttempt':1,'blockedFailure':run['failure'],'previousVideoSha256':run['videoSha256'],
               'userAuthorized':True,'workerTimedOut':True,'workerStopped':True,'producerHandoffReady':True,
               'auditedAt':self.clock.isoformat(),'handoffEvidenceSha256':C._review_handoff_evidence(project)}
        C.write(checkpoint,audit)
        run.update(reviewHandoffRequested=True,reviewHandoffCheckpoint=str(checkpoint),
                   reviewHandoffCheckpointSha256=C.sha(checkpoint));C.put(run)
        return run,project,checkpoint

    def saved(self):return C.read(self.root/'runs'/self.run['id']/'run.json')

    def change_audit(self,**changes):
        audit=C.read(self.checkpoint);audit.update(changes);C.write(self.checkpoint,audit)
        run=self.saved();run['reviewHandoffCheckpointSha256']=C.sha(self.checkpoint);C.put(run)

    def reviewer(self,prompt,out,log,model,effort,minutes,schema=None,images=(),readonly=False):
        run=self.saved();self.workers.append({'out':Path(out).name,'minutes':minutes,'readonly':readonly,'images':images})
        self.assertEqual(Path(out).name,'reviewer-handoff-result.json','A producer/repair must never launch')
        self.assertEqual(run['status'],'REVIEWING');self.assertFalse(run['reviewHandoffRequested'])
        self.assertEqual(run['repairAttempts'],1);self.assertEqual(run['repairWorkerGrantSeconds'],2100)
        self.assertEqual(run['remainingWorkerSeconds'],0);self.assertEqual(run['videoSha256'],'a'*64)
        self.assertEqual(run['reviewHandoffReservation']['checkpointSha256'],C.sha(self.checkpoint))
        self.assertTrue(readonly);self.assertEqual(len(images),5);self.assertEqual(minutes,20)
        with C.lock('producer') as available:self.assertFalse(available)
        for name in ('production-review.json','autopilot-gate.json'):
            self.assertEqual((self.root/'runs'/run['id']/'review-handoff-history'/name).read_bytes(),
                             (self.project/'qa'/name).read_bytes())
        review={'schemaVersion':1,'status':'PASS','videoSha256':C.sha(self.project/'output/reel.mp4'),
                'reviewedAt':self.clock.isoformat(),'reviewer':{'role':'independent_codex_reviewer',
                'runId':run['id']+'-independent-review-handoff'},'unresolvedIssues':[],'synthetic':True}
        C.write(out,review);return review

    def validation_module(self,name,path):
        self.assertEqual(name,'fls_validation','Only the release gate may load; no uploader')
        def validate(project,authorization,workspace):
            self.gates.append(str(project))
            self.assertEqual(C.read(project/'qa/production-review.json')['status'],'PASS')
            if self.before_gate:self.before_gate()
            return {'status':'READY_TO_PUBLISH','videoSha256':C.sha(project/'output/reel.mp4'),'blockedReasons':[]}
        return types.SimpleNamespace(validate=validate)

    def test_consumes_audited_handoff_reviews_then_gates_without_repair_or_budget_reset(self):
        result=C.produce()
        self.assertEqual(result['status'],'READY');self.assertEqual(result['id'],self.run['id'])
        self.assertEqual(result['projectPath'],str(self.project));self.assertEqual(len(C.runs()),1)
        self.assertEqual(result['videoSha256'],C.sha(self.project/'output/reel.mp4'))
        self.assertEqual(result['repairAttempts'],1);self.assertEqual(result['remainingWorkerSeconds'],0)
        self.assertEqual(result['repairWorkerGrantSeconds'],2100);self.assertNotIn('failure',result)
        self.assertEqual(result['reviewHandoffReservation']['outcome'],'ready')
        self.assertEqual(len(self.workers),1);self.assertEqual(self.gates,[str(self.project)])
        self.assertFalse((self.root/'runs'/self.run['id']/'repair-result.json').exists())
        self.assertEqual(C.publications(),[]);self.assertEqual(list((self.project/'publish').iterdir()),[])

    def test_queue_disk_and_lock_guards_preserve_unconsumed_request(self):
        with C.lock('producer') as held:
            self.assertTrue(held);self.assertEqual(C.produce()['status'],'ALREADY_RUNNING')
        with patch.object(C.shutil,'disk_usage',return_value=types.SimpleNamespace(free=1499*1024**2)):
            self.assertEqual(C.produce()['status'],'LOW_DISK')
        self.cfg['producerQueueTarget']=0;self.assertEqual(C.produce()['status'],'QUEUE_SUFFICIENT')
        self.assertTrue(self.saved()['reviewHandoffRequested']);self.assertNotIn('reviewHandoffReservation',self.saved())
        self.assertEqual(self.workers,[])

    def test_without_explicit_request_blocked_timeout_is_never_recovered(self):
        run=self.saved();run['reviewHandoffRequested']=False;C.put(run)
        self.assertEqual(C.produce()['status'],'DAILY_PRODUCTION_BOUND');self.assertEqual(self.workers,[])

    def test_checkpoint_tampering_and_incomplete_evidence_hold_before_launch(self):
        self.checkpoint.write_text(self.checkpoint.read_text()+' ')
        result=C.produce();self.assertIn('checkpoint changed',result['reviewHandoffHoldReason'])
        self.change_audit(handoffEvidenceSha256={})
        result=C.produce();self.assertIn('incomplete',result['reviewHandoffHoldReason'])
        self.assertTrue(result['reviewHandoffRequested']);self.assertEqual(self.workers,[])

    def test_mismatched_or_unauthorized_audits_never_launch(self):
        original=C.read(self.checkpoint)
        for changes in ({'runId':'other'},{'projectPath':str(self.work/'other')},{'repairAttempt':2},
                        {'repairAttempt':True},{'action':'repair'},{'schemaVersion':True},
                        {'blockedFailure':'Different failure'},{'previousVideoSha256':'b'*64},
                        {'workerStopped':False},{'workerTimedOut':False},{'userAuthorized':False},
                        {'producerHandoffReady':False},{'auditedAt':(self.clock+timedelta(seconds=1)).isoformat()}):
            with self.subTest(changes=changes):
                C.write(self.checkpoint,original);self.change_audit(**changes)
                result=C.produce();self.assertEqual(result['status'],'BLOCKED')
                self.assertTrue(result['reviewHandoffRequested']);self.assertNotIn('reviewHandoffReservation',result)
        self.assertEqual(self.workers,[])

    def test_owned_regular_checkpoint_is_required(self):
        self.checkpoint.chmod(0o666)
        self.assertIn('owned locally',C.produce()['reviewHandoffHoldReason']);self.checkpoint.chmod(0o600)
        original_stat=Path.stat
        def other_owner(path,*args,**kwargs):
            stat=original_stat(path,*args,**kwargs)
            if path==self.checkpoint:return types.SimpleNamespace(st_uid=stat.st_uid+1,st_mode=stat.st_mode)
            return stat
        with patch.object(Path,'stat',other_owner):self.assertIn('owned locally',C.produce()['reviewHandoffHoldReason'])
        link=self.checkpoint.with_name('linked-audit.json');link.symlink_to(self.checkpoint)
        run=self.saved();run['reviewHandoffCheckpoint']=str(link);C.put(run)
        self.assertIn('regular local file',C.produce()['reviewHandoffHoldReason']);self.assertEqual(self.workers,[])

    def test_all_changed_handoff_evidence_is_rejected_before_launch(self):
        for relative in ('qa/inspect-opening.jpg','research/repair-song-identification.json','output/post-draft.json',
                         'source/original.mp4','public/audio/narration.mp3','src/timeline.json'):
            with self.subTest(file=relative):
                path=self.project/relative;original=path.read_bytes();path.write_bytes(original+b' ')
                result=C.produce();self.assertEqual(result['status'],'BLOCKED')
                self.assertTrue(result['reviewHandoffRequested']);path.write_bytes(original)
        video=self.project/'output/reel.mp4';video.write_bytes(b'changed export')
        self.assertIn('hash mismatch',C.produce()['reviewHandoffHoldReason']);self.assertEqual(self.workers,[])

    def test_delivery_must_be_ready_unpublished_and_exactly_hash_bound(self):
        path=self.project/'delivery.json';original=C.read(path)
        for changes in ({'published':True},{'status':'PRODUCING'},{'youtubeUrl':'https://example.test/upload'},
                        {'sha256':'b'*64},{'bytes':1},{'projectPath':str(self.work/'other')}):
            with self.subTest(changes=changes):
                C.write(path,dict(original,**changes));self.assertEqual(C.produce()['status'],'BLOCKED')
        self.assertEqual(self.workers,[])

    def test_publication_evidence_run_receipts_and_ledger_prevent_review(self):
        run=self.saved();run['publishStartedAt']=self.clock.isoformat();C.put(run)
        self.assertIn('Publication already started',C.produce()['reviewHandoffHoldReason'])
        run.pop('publishStartedAt');C.put(run)
        for name in ('facebook-upload-attempt.json','youtube-upload-receipt.json','final-receipt.json'):
            path=self.project/'publish'/name;C.write(path,{'syntheticExistingAttempt':True})
            self.assertIn('Publication evidence',C.produce()['reviewHandoffHoldReason']);path.unlink()
        C.write(self.root/'state/publications.json',[{'id':run['id'],'projectPath':str(self.project)}])
        self.assertIn('ledger reserves',C.produce()['reviewHandoffHoldReason']);self.assertEqual(self.workers,[])

    def test_attempt_or_other_request_cannot_start_another_repair(self):
        for changes in ({'repairAttempts':0},{'repairAttempts':2},{'repairAttempts':True},
                        {'repairRequested':True},{'repairResumeRequested':True},{'failure':'Unknown interruption'}):
            with self.subTest(changes=changes):
                run=dict(self.run,**changes);C.put(run)
                self.assertEqual(C.produce()['status'],'BLOCKED')
        self.assertEqual(self.workers,[])

    def test_reservation_write_failure_does_not_launch_or_consume_request(self):
        original=C.put
        def failed_write(run):
            if run['status']=='REVIEWING':raise OSError('Synthetic atomic reservation failure')
            return original(run)
        with patch.object(C,'put',side_effect=failed_write):result=C.produce()
        self.assertTrue(result['reviewHandoffRequested']);self.assertNotIn('reviewHandoffReservation',result)
        self.assertEqual(self.workers,[])

    def test_review_timeout_retains_old_reviews_and_cannot_automatically_repeat(self):
        old={name:(self.project/'qa'/name).read_bytes() for name in ('production-review.json','autopilot-gate.json')}
        with patch.object(C,'worker',side_effect=RuntimeError(self.run['failure'])) as worker:
            result=C.produce();second=C.produce()
        self.assertEqual(worker.call_count,1);self.assertEqual(result['status'],'BLOCKED')
        self.assertFalse(result['reviewHandoffRequested']);self.assertEqual(result['repairAttempts'],1)
        self.assertEqual(result['reviewHandoffReservation']['outcome'],'failed')
        self.assertEqual(second['status'],'DAILY_PRODUCTION_BOUND')
        for name,content in old.items():self.assertEqual((self.project/'qa'/name).read_bytes(),content)
        run=self.saved();run['reviewHandoffRequested']=True;C.put(run)
        self.assertIn('already reserved',C.produce()['reviewHandoffHoldReason']);self.assertEqual(self.workers,[])

    def test_crash_after_reservation_leaves_durable_consumption(self):
        with patch.object(C,'worker',side_effect=KeyboardInterrupt('Synthetic process crash')):
            with self.assertRaises(KeyboardInterrupt):C.produce()
        run=self.saved();self.assertEqual(run['status'],'REVIEWING');self.assertFalse(run['reviewHandoffRequested'])
        self.assertIn('reviewHandoffReservation',run);self.assertNotIn('finishedAt',run['reviewHandoffReservation'])
        run.update(status='BLOCKED',reviewHandoffRequested=True);C.put(run)
        self.assertIn('already reserved',C.produce()['reviewHandoffHoldReason']);self.assertEqual(self.workers,[])

    def test_stale_or_different_export_review_never_replaces_old_review(self):
        original=(self.project/'qa/production-review.json').read_bytes()
        for changes in ({'videoSha256':'a'*64},{'reviewedAt':(self.clock-timedelta(seconds=1)).isoformat()},
                        {'reviewer':{'role':'producer','runId':'old'}}):
            with self.subTest(changes=changes):
                run=self.saved();run.pop('reviewHandoffReservation',None);run.update(status='BLOCKED',reviewHandoffRequested=True,failure=self.run['failure']);C.put(run)
                history=self.root/'runs'/run['id']/'review-handoff-history'
                for p in history.glob('*'):p.unlink()
                def stale(*a,**k):
                    return {'status':'PASS','videoSha256':C.sha(self.project/'output/reel.mp4'),
                            'reviewedAt':self.clock.isoformat(),'reviewer':{'role':'independent_codex_reviewer',
                            'runId':run['id']+'-independent-review-handoff'},**changes}
                with patch.object(C,'worker',side_effect=stale):result=C.produce()
                self.assertEqual(result['status'],'BLOCKED');self.assertEqual((self.project/'qa/production-review.json').read_bytes(),original)
        self.assertEqual(self.gates,[])

    def test_failed_gate_or_changed_evidence_after_review_cannot_mark_ready(self):
        self.before_gate=lambda:self.file(self.project/'research/repair-song-identification.json',b'changed after review')
        result=C.produce();self.assertEqual(result['status'],'BLOCKED')
        self.assertIn('changed during review',result['failure']);self.assertNotIn('readyAt',result)
        self.assertEqual(result['videoSha256'],'a'*64);self.assertEqual(result['repairAttempts'],1)

    def test_gate_block_remains_blocked_with_fresh_review_evidence(self):
        fake=types.SimpleNamespace(validate=lambda *a:{'status':'BLOCKED','videoSha256':C.sha(self.project/'output/reel.mp4'),
                                                        'blockedReasons':[{'code':'SOURCE','detail':'Synthetic failed gate'}]})
        with patch.object(C,'module',return_value=fake):result=C.produce()
        self.assertEqual(result['status'],'BLOCKED');self.assertIn('Release gate',result['failure'])
        self.assertEqual(C.read(self.project/'qa/production-review.json')['status'],'PASS')
        self.assertFalse(result['reviewHandoffRequested']);self.assertEqual(result['repairAttempts'],1)


class WorkerDeadlineTests(unittest.TestCase):
    def test_prompt_states_actual_deadline_without_extending_worker_timeout(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);out=root/'result.json';log=root/'worker.log'
            C.write(out,{'status':'BLOCKED','reason':'Synthetic test output'})
            captured={}
            def communicate(data,timeout):captured.update(prompt=data.decode(),timeout=timeout)
            process=types.SimpleNamespace(returncode=0,communicate=communicate)
            now=datetime(2026,10,3,16,tzinfo=timezone.utc)
            with patch.object(C,'NOW',lambda:now),patch.object(C.subprocess,'Popen',return_value=process):
                result=C.worker('Synthetic bounded producer',out,log,'fixture','high',35)
            self.assertEqual(captured['timeout'],2100)
            self.assertIn('"hardDeadlineUtc": "2026-10-03T16:35:00+00:00"',captured['prompt'])
            self.assertIn('"handoffByUtc": "2026-10-03T16:33:00+00:00"',captured['prompt'])
            self.assertIn('do not launch or wait',captured['prompt'])
            self.assertIn('does not permit skipping required checks',captured['prompt'])
            self.assertEqual(result['status'],'BLOCKED')


if __name__=='__main__':unittest.main()
