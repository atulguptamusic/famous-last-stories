"""Offline tests of the one bounded child scope; no workers/state/platform calls."""
import copy, hashlib, importlib.util, json, math, os, tempfile, unittest
from array import array
from datetime import datetime, timezone, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
A=Path(__file__).resolve().parents[1]
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path); mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod
M=load('boundary_test',A/'scripts/revolution_boundary_completion.py')
P=load('boundary_parent_test',A/'scripts/revolution_post_review_correction.py')
NOW=datetime(2026,10,11,11,30,tzinfo=timezone.utc)
LOG='\nCOORDINATOR WORKER TIME BOUND:\n'+json.dumps({'hardDeadlineUtc':'2026-10-11T11:31:10.000101+00:00','handoffByUtc':'2026-10-11T11:29:10.000101+00:00','maximumWorkerSeconds':1231.0})+'\n'
def stopped():
    return {'id':M.RUN,'status':'BLOCKED','producerPhaseActive':False,'productionAttempt':1,'repairAttempts':1,'remainingRevolutionCorrectionSeconds':0,'revolutionCorrectionRequested':False,'updatedAt':'2026-10-11T11:13:32.119072+00:00',
      'producerPhase':{'runId':M.RUN,'phase':'revolution_correction_worker','runStatus':'REVIEWING','workerGrantSeconds':1231.0,'phaseStartedAt':'2026-10-11T11:10:38.998416+00:00','serviceMainPID':759434,'invocationId':'7545527ccbac4856ad65b69b9ccfae92'},
      'revolutionCorrectionReservation':{'reservedAt':'2026-10-11T11:10:38.894617+00:00','workerSeconds':1231,'reviewSeconds':616,'budget':{'remainingRepairWorkerSeconds':1231,'remainingSecondReviewSeconds':616},'normalReturn':True,'interruptionClaimed':False,'newGrantSeconds':0,'publicationAuthorized':False,'qualityExceptionUsed':False,'workerReturnedAt':'2026-10-11T11:13:32.116556+00:00','finishedAt':'2026-10-11T11:13:32.119049+00:00','outcome':'failed'}}
class BudgetTests(unittest.TestCase):
    def test_real_normal_return_remainder(self):
        b=M.measured_budget(stopped(),LOG,NOW);self.assertEqual((b['remainingParentWorkerSeconds'],b['remainingOriginalSecondReviewSeconds']),(1057,616));self.assertEqual(b['newGrantSeconds'],0);self.assertFalse(b['interruptionClaimed'])
    def reject(self,change):
        r=stopped();change(r)
        with self.assertRaises(AssertionError):M.measured_budget(r,LOG,NOW)
    def test_active_parent_rejected(self): self.reject(lambda r:r.update(producerPhaseActive=True))
    def test_reset_parent_remaining_rejected(self): self.reject(lambda r:r.update(remainingRevolutionCorrectionSeconds=1231))
    def test_unfinished_parent_rejected(self): self.reject(lambda r:r['revolutionCorrectionReservation'].pop('finishedAt'))
    def test_ready_parent_rejected(self): self.reject(lambda r:r.update(status='READY'))
    def test_new_attempt_rejected(self): self.reject(lambda r:r.update(productionAttempt=2))
    def test_review_grant_reset_rejected(self): self.reject(lambda r:r['revolutionCorrectionReservation'].update(reviewSeconds=1200))
    def test_exporting_parent_rejected(self): self.reject(lambda r:r['revolutionCorrectionReservation'].update(videoSha256='different'))
    def test_earlier_end_cannot_inflate_remainder(self): self.reject(lambda r:r.update(updatedAt='2026-10-11T11:13:00+00:00'))
    def test_missing_or_duplicated_header_rejected(self):
        for log in ('',LOG+LOG):
            with self.assertRaises(AssertionError):M.measured_budget(stopped(),log,NOW)
    def test_foreign_phase_rejected(self): self.reject(lambda r:r['producerPhase'].update(phase='independent_review'))
    def test_later_end_cannot_renew_remainder(self): self.reject(lambda r:r.update(updatedAt='2026-10-11T11:40:00+00:00'))
class ScopeTests(unittest.TestCase):
    def test_fifteen_frames_leave_source_and_crop_unchanged(self):
        old=[{'id':'s'+str(i),'startFrame':210+20*i,'endFrame':230+20*i,'sourceStart':i,'cropX':500}for i in range(11)];old[2].update(id='native-variation-john',startFrame=75,endFrame=210)
        new=M.expected_timeline(old);self.assertEqual(new[2]['endFrame'],195);self.assertEqual(new[3]['startFrame'],old[3]['startFrame']-15)
        for a,b in zip(old,new):self.assertEqual((a['cropX'],a['sourceStart']),(b['cropX'],b['sourceStart']))
        self.assertEqual(old[2]['endFrame'],210)
    def test_captions_keep_words_design_and_exact500ms(self):
        old=[{'startMs':0,'endMs':2300,'text':'live'},{'startMs':7369,'endMs':7994,'fontSize':68,'words':[{'startMs':7369,'endMs':7994,'text':'promo'}]}];new=M.shifted(old)
        self.assertEqual(new[0],old[0]);self.assertEqual(new[1]['startMs'],6869);self.assertEqual(new[1]['words'][0]['text'],'promo');self.assertEqual(new[1]['fontSize'],68)
    def test_original_parent_scope_stays_three_frames(self):
        old=[{'id':'s'+str(i),'startFrame':210,'endFrame':230}for i in range(11)];old[2].update(id='native-variation-john',startFrame=75,endFrame=210)
        self.assertEqual(P.expected_timeline(old)[2]['endFrame'],207);self.assertEqual(M.expected_timeline(old)[2]['endFrame'],195)
    def test_reservation_digest_is_order_independent_but_change_sensitive(self):
        a={'finishedAt':'real','outcome':'failed','remaining':0};self.assertEqual(M.reservation_digest(a),M.reservation_digest(dict(reversed(list(a.items())))));b=dict(a,remaining=1231);self.assertNotEqual(M.reservation_digest(a),M.reservation_digest(b))
class AudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old=array('f',(math.sin(i*.007)+.3*math.sin(i*.019)for i in range(648000)));cls.cut=cls.old[:156000]+cls.old[168000:648000]
    def check(self,data,fail=False):
        reports=[];c=SimpleNamespace(NOW=lambda:NOW,sha=lambda p:'hash',write=lambda p,v:reports.append(v))
        with patch.object(M.subprocess,'run',side_effect=[SimpleNamespace(stdout=self.old.tobytes()),SimpleNamespace(stdout=data.tobytes())]):
            if fail:
                with self.assertRaises(AssertionError):M.verify_audio_cut(c,Path('/project'),Path('/old'))
            else:M.verify_audio_cut(c,Path('/project'),Path('/old'))
        return reports
    def test_exact500ms_cut_preserves_final12s_and_is_not_approval(self):
        r=self.check(self.cut)[0];self.assertEqual(r['removedOriginalSeconds'],[6.5,7.0]);self.assertEqual(r['measurements'][-1]['endSeconds'],26.5);self.assertFalse(r['independentApproval']);self.assertFalse(r['producerQaApproval']);self.assertFalse(r['directAuditoryPerception'])
    def test_old100ms_scope_is_not_new_scope(self):self.check(self.old[:165600]+self.old[168000:648000],True)
    def test_untrimmed_audio_rejected(self):self.check(self.old,True)
    def test_changed_gain_rejected(self):self.check(array('f',(x*1.5 for x in self.cut)),True)
    def test_truncated_final_phrase_rejected(self):self.check(self.cut[:-24000],True)
def active_state(phase='revolution_boundary_completion_worker'):
    r=stopped();old=copy.deepcopy(r['revolutionCorrectionReservation']);b=M.measured_budget(r,LOG,NOW);start=NOW-timedelta(seconds=10)
    r.update(status='REVIEWING',producerPhaseActive=True,remainingRevolutionBoundaryCompletionSeconds=1057)
    r['revolutionBoundaryCompletionReservation']={'reservedAt':start.isoformat(),'workerSeconds':1057,'reviewSeconds':616,'budget':b,'scope':M.SCOPE,'normalReturn':True,'interruptionClaimed':False,'newGrantSeconds':0,'publicationAuthorized':False,'qualityExceptionUsed':False,'parentReservationSha256':M.reservation_digest(old)}
    r['producerPhase']={'runId':M.RUN,'phase':phase,'runStatus':'REVIEWING','workerGrantSeconds':1057,'phaseStartedAt':start.isoformat(),'serviceMainPID':os.getpid(),'invocationId':'a'*32};return r
class ActiveTests(unittest.TestCase):
    def test_canonical_bounded_child_active(self):
        r=active_state();self.assertTrue(M.active(None,r,r['producerPhase'],NOW,{'maxReviewMinutes':20}))
    def reject(self,change):
        r=active_state();change(r);self.assertFalse(M.active(None,r,r['producerPhase'],NOW,{'maxReviewMinutes':20}))
    def test_finished_child_cannot_replay(self):self.reject(lambda r:r['revolutionBoundaryCompletionReservation'].update(finishedAt=NOW.isoformat()))
    def test_parent_reservation_change_rejected(self):self.reject(lambda r:r['revolutionCorrectionReservation'].update(outcome='ready'))
    def test_parent_remaining_reset_rejected(self):self.reject(lambda r:r.update(remainingRevolutionCorrectionSeconds=1231))
    def test_original_full_grant_rejected(self):self.reject(lambda r:r['producerPhase'].update(workerGrantSeconds=2100))
    def test_only_original_unstarted616_review(self):
        r=active_state('revolution_boundary_completion_review');r['revolutionBoundaryCompletionReservation']['workerReturnedAt']=NOW.isoformat();r['remainingRevolutionBoundaryCompletionSeconds']=0;r['producerPhase']['workerGrantSeconds']=616;self.assertTrue(M.active(None,r,r['producerPhase'],NOW,{'maxReviewMinutes':20}));r['producerPhase']['workerGrantSeconds']=1200;self.assertFalse(M.active(None,r,r['producerPhase'],NOW,{'maxReviewMinutes':20}))
    def test_elapsed_child_deadline_not_renewed(self):
        r=active_state();self.assertFalse(M.active(None,r,r['producerPhase'],NOW+timedelta(seconds=1057),{'maxReviewMinutes':20}))
class BoundPhaseTests(unittest.TestCase):
    def fixture(self):
        r=active_state();r['productionRequest']={'id':'real-original','runId':M.RUN};r['revolutionBoundaryCompletionRequest']={'requestPath':'/control/state/revolution-boundary-scope-completion-requests/request.json','requestSha256':hashlib.sha256(b'request').hexdigest(),'auditPath':'/control/runs/'+M.RUN+'/audit.json','auditSha256':hashlib.sha256(b'audit').hexdigest()};current=copy.deepcopy(r);queue={'requests':[{**r['productionRequest'],'status':'BLOCKED'}]}
        c=SimpleNamespace(ROOT=Path('/control'),WORK=Path('/work'),NOW=lambda:NOW,read=lambda p:current,sha=lambda p:'auth'if str(p).endswith('authorization.json')else'settings',_production_requests=lambda:(None,queue),_check_requested_artist=lambda *a:None,_revolution_correction_module=lambda:P)
        request={'authorizationSha256':'auth','settingsSha256':'settings','requestedAt':'2026-10-11T11:20:00+00:00','expiresAt':'2026-10-11T12:00:00+00:00'};return c,r,current,queue,{},request
    def check(self,f):
        c,r,cur,queue,audit,request=f
        with patch.dict(os.environ,{'INVOCATION_ID':'a'*32}),patch.object(P,'private',side_effect=[b'request',b'audit']),patch.object(M,'assert_retained'):
            M.bound_phase(c,r,Path('/control/runs')/M.RUN,'revolution_boundary_completion_worker',1057,audit,request)
    def test_canonical_service_phase_admitted(self):self.check(self.fixture())
    def test_attempt_mutation_rejected(self):
        f=self.fixture();f[2]['repairAttempts']=0
        with self.assertRaises(AssertionError):self.check(f)
    def test_service_identity_mutation_rejected(self):
        f=self.fixture();f[2]['producerPhase']['invocationId']='b'*32
        with self.assertRaises(AssertionError):self.check(f)
    def test_budget_reset_rejected(self):
        f=self.fixture();f[2]['producerPhase']['workerGrantSeconds']=1231
        with self.assertRaises(AssertionError):self.check(f)
    def test_queue_completion_before_review_rejected(self):
        f=self.fixture();f[3]['requests'][0]['status']='COMPLETED_READY'
        with self.assertRaises(AssertionError):self.check(f)
    def test_request_rewrite_rejected(self):
        f=self.fixture();f[1]['revolutionBoundaryCompletionRequest']['requestSha256']='0'*64;f[2]['revolutionBoundaryCompletionRequest']['requestSha256']='0'*64
        with self.assertRaises(AssertionError):self.check(f)
class RegeneratedMixTests(unittest.TestCase):
    def fixture(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup);base=Path(temporary.name);project=base/M.PROJECT;mix=project/'public/audio/final-mix.m4a';mix.parent.mkdir(parents=True);mix.write_bytes(b'regenerated scoped bytes')
        original='9f9e0faa5ce81be919599a28809d94648d2b3b2f80ee0fd9a62ec152a8231b49';scoped='a1b79e471ff24e4c52ea88e7aaa8042fd9a425f00f466412137814040404ab98';proof_hash='f1c0088a366b2c2417d988af2ba1e6dc8c9ad26e2f6459acbaf6b4f1fa747085'
        root=base/'reel-autopilot';old=root/'runs'/M.RUN/(M.PARENT_PREFIX+'-preserved')/'project/public/audio/final-mix.m4a';self.preserved=[]
        recorded={'retainedScopedInputs':{'originalMixSha256':original,'correctedMixSha256':scoped}}
        parent=SimpleNamespace(MUTABLE=P.MUTABLE,preserved_matches=lambda C,v:self.preserved.append(v))
        c=SimpleNamespace(ROOT=root,_revolution_correction_module=lambda:parent,read=lambda p:recorded,sha=lambda p:proof_hash if str(p).endswith('.json')else scoped)
        audit={'evidenceSha256':{},'originalRun':{'revolutionCorrectionReservation':{'preservedFailureSha256':{str(old):original}}}};return c,project,audit,{str(mix):scoped},recorded,old,parent
    def test_declared_mix_reappears_only_with_actual_scoped_hash_and_original_mapping(self):
        f=self.fixture();M.validate_new_artifacts(*f[:4]);self.assertEqual(self.preserved,[{str(f[5]):'9f9e0faa5ce81be919599a28809d94648d2b3b2f80ee0fd9a62ec152a8231b49'}])
    def test_other_new_audio_is_rejected(self):
        f=self.fixture();f[3][str(f[1]/'public/audio/extra-song.m4a')]='anything'
        with self.assertRaises(AssertionError):M.validate_new_artifacts(*f[:4])
    def test_changed_scoped_mix_is_rejected(self):
        f=self.fixture();f[3][str(f[1]/'public/audio/final-mix.m4a')]='different'
        with self.assertRaises(AssertionError):M.validate_new_artifacts(*f[:4])
    def test_changed_capacity_receipt_is_rejected(self):
        f=self.fixture();f[0].sha=lambda p:'altered-proof'
        with self.assertRaises(AssertionError):M.validate_new_artifacts(*f[:4])
    def test_changed_original_recorded_hash_is_rejected(self):
        f=self.fixture();f[4]['retainedScopedInputs']['originalMixSha256']='different'
        with self.assertRaises(AssertionError):M.validate_new_artifacts(*f[:4])
    def test_missing_audited_original_preservation_is_rejected(self):
        f=self.fixture();f[2]['originalRun']['revolutionCorrectionReservation']['preservedFailureSha256']={}
        with self.assertRaises(AssertionError):M.validate_new_artifacts(*f[:4])
    def test_changed_preserved_original_bytes_fail_existing_owner_hash_guard(self):
        f=self.fixture()
        def changed(C,v):raise AssertionError('actual preserved bytes changed')
        f[6].preserved_matches=changed
        with self.assertRaises(AssertionError):M.validate_new_artifacts(*f[:4])
    def test_symlink_mix_is_not_new_regular_audio(self):
        f=self.fixture();p=f[1]/'public/audio/final-mix.m4a';p.unlink();p.symlink_to('elsewhere')
        with self.assertRaises(AssertionError):M.validate_new_artifacts(*f[:4])
    def test_unlisted_new_source_path_stays_rejected(self):
        f=self.fixture();f[3][str(f[1]/'public/source/new-performance.mp4')]='new'
        with self.assertRaises(AssertionError):M.validate_new_artifacts(*f[:4])

if __name__=='__main__':unittest.main()
